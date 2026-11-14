"""V2 loop isolated to manual_prompt: 100 navigation actions, manual STOP."""
import hashlib
from pathlib import Path
import shutil

from tools.experiment_io.recording import EpisodeRecorder, plain, write_json


def state(env):
    metrics, agent = env.get_metrics(), env.sim.get_agent_state()
    rotation = agent.rotation
    if hasattr(rotation, "real") and hasattr(rotation, "imag"):
        rotation = [float(rotation.real)] + plain(rotation.imag)
    return dict(position=plain(agent.position), rotation_wxyz=plain(rotation),
        metrics={k:plain(metrics[k]) for k in ("success","spl","oracle_success","distance_to_goal","collisions") if k in metrics})


def snapshot(evaluator):
    root = Path(evaluator.topic_dir).parents[1]
    folder = Path(evaluator.output_path) / "config_snapshot"
    sources = list(Path(evaluator.topic_dir).glob("*.py")) + list((Path(evaluator.topic_dir) / "static").rglob("*"))
    sources += [root / name for name in ("src/evaluator.py","src/policy_base.py","src/model_turn.py",
                "tools/experiment_io/recording.py","tools/experiment_io/transport.py")]
    hashes = {}
    for source in sources:
        if not source.is_file():
            continue
        relative = source.relative_to(root)
        target = folder / "code" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        content = source.read_bytes()
        if target.exists() and target.read_bytes() != content:
            raise ValueError("记录代码或插件已改变，请使用新 tag")
        target.write_bytes(content)
        hashes[str(relative)] = hashlib.sha256(content).hexdigest()
    source, target = Path(evaluator.config_path), folder / "habitat_source.yaml"
    if target.exists() and target.read_bytes() != source.read_bytes():
        raise ValueError("环境配置已改变，请使用新 tag")
    shutil.copyfile(source, target)
    if evaluator.config is not None:
        try:
            from omegaconf import OmegaConf
            config = OmegaConf.to_container(evaluator.config, resolve=True)
            write_json(folder / "habitat_resolved.json", config)
            dataset = config["habitat"]["dataset"]["data_path"].format(split=evaluator.split)
            path = Path(dataset)
            if not path.is_absolute():
                path = root / path
            if path.is_file():
                hashes["dataset:" + dataset] = hashlib.sha256(path.read_bytes()).hexdigest()
        except ImportError:
            pass
    write_json(folder / "manifest.json", dict(format_version=2, code_sha256=hashes))


def run_episode(evaluator, env, episode, scene_id, repeat, folder):
    instruction = episode.instruction.instruction_text
    replay = getattr(evaluator, "replay_source", None)
    controller, policy = evaluator.controller, evaluator.api_policy
    recorder = EpisodeRecorder(folder, dict(scene_id=scene_id, episode_id=int(episode.episode_id), repeat=repeat,
        instruction=instruction, launch_id=evaluator.launch_id, start_position=plain(episode.start_position),
        start_rotation_xyzw=plain(episode.start_rotation), goal_position=plain(episode.goals[0].position),
        geodesic_distance=episode.info.get("geodesic_distance"), intervention_mode="full_context",
        navigation_step_limit=evaluator.max_navigation_steps))
    policy.recorder = recorder
    actions, queue, frames = [], [], []
    call_id, batch_index, reason, failures, termination = None, 0, "", 0, None
    replay_checks = []
    try:
        if replay:
            replay.assert_unchanged()
            write_json(recorder.folder / "interventions/replay.json", dict(replay.metadata, status="replaying", checks=[]))
            controller.state["replay"] = dict(start_step=replay.step, source_run=replay.run.name, status="replaying")
        env.current_episode = episode
        observation = env.reset()
        evaluator.terminal_observation = observation
        while not env.episode_over:
            controller.check_cancelled()
            step = len(actions)
            before = state(env)
            before["map"] = recorder.save_map(step, env.get_metrics())
            recorder.observe(step, observation["rgb"], before)
            controller.observe(step, recorder.step_folder(step) / "observation.jpg")
            if replay and step <= replay.step:
                check = replay.verify(step, observation["rgb"], before)
                check["checks"]["elapsed_steps"] = getattr(env,"_elapsed_steps",step) == step
                check["verified"] = all(check["checks"].values())
                replay_checks.append(check)
                write_json(recorder.folder / "interventions/replay.json", dict(replay.metadata,
                    status="verified" if step == replay.step and check["verified"] else "replaying" if check["verified"] else "failed",
                    checks=replay_checks))
                if not check["verified"]:
                    raise ValueError(f"源 step {step} 的画面或状态重放核对失败，未调用模型")
                if step == replay.step:
                    replay.assert_unchanged()
                    replay.seed_editor(controller)
                    controller.state["replay"].update(status="verified")
            is_prefix = replay is not None and step < replay.step
            with controller.condition:
                needs_call = not is_prefix and not controller.stop_requested and step < evaluator.max_navigation_steps and not queue
            if needs_call:
                turn = policy.predict_turn(instruction, observation["rgb"], actions[-evaluator.api_history_len:], step)
                if turn.parse_method != "manual_stop":
                    call_id, batch_index, reason = policy.last_call_id, 0, turn.reason or ""
                    queue = list(turn.action_ids or [0])
                    if not controller.stop_requested and evaluator._turn_failed(turn):
                        failures += 1
            # Choose and execute atomically with respect to manual STOP.
            # Neither HTTP calls nor human editing hold this lock.
            with controller.condition:
                controller.check_cancelled()
                if controller.stop_requested:
                    action, source, origin, action_index = 0, "manual", None, None
                    termination, reason = "manual_stop", "人工强制 STOP"
                elif is_prefix:
                    action, source, origin, action_index = int({"STOP":0,"MOVE_FORWARD":1,"TURN_LEFT":2,"TURN_RIGHT":3}[replay.rows[step]["action"]]), "replay", None, None
                    reason = "重放源跑次已执行动作，未调用模型"
                elif step >= evaluator.max_navigation_steps:
                    action, source, origin, action_index = 0, "system", None, None
                    termination, reason = "step_limit", "达到 100 步导航动作预算"
                else:
                    action, origin = int(queue.pop(0)), call_id
                    source = "model" if recorder.calls[call_id]["status"] == "completed" else "api_error_fallback"
                    action_index = batch_index if source == "model" else None
                    batch_index += 1
                    if action == 0:
                        termination = "model_stop" if source == "model" else "api_error"
                name = evaluator.id_to_action_name[action]
                recorder.executing(step, name, source, origin, action_index)
                if source == "replay":
                    recorder.steps[step]["replay_origin"] = dict(source_step=step, source_sha256=replay.metadata["source_sha256"])
                if evaluator.save_video:
                    frames.append(evaluator._build_frame(observation["rgb"], env.get_metrics(),
                        name, reason, episode.episode_id, instruction))
                observation = env.step(action)
                evaluator.terminal_observation = observation
                actions.append(name)
                recorder.executed(step, state(env))
            print(f"[manual step {step}] {name} | source={source} call={origin}", flush=True)
        if replay and not any(c["step"] == replay.step and c["verified"] for c in replay_checks) and not controller.stop_requested:
            raise ValueError("环境在指定 step 前终止，不能继续复跑")
        termination = termination or "environment_limit"
        metrics = env.get_metrics()
        result = dict(scene_id=scene_id, episode_id=int(episode.episode_id), repeat=repeat, instruction=instruction,
            success=metrics.get("success",0), spl=metrics.get("spl",0), oracle_success=metrics.get("oracle_success",0),
            distance_to_goal=metrics.get("distance_to_goal",0), total_steps=len(actions), api_failures=failures,
            actions=actions, termination_source=termination, launch_id=evaluator.launch_id)
        if replay:
            prefix_count=sum(row.get("action_source")=="replay" for row in recorder.steps.values())
            result["replay"] = dict(replay.metadata, verified=any(c["step"]==replay.step and c["verified"] for c in replay_checks),
                                    prefix_steps=prefix_count, new_steps=len(actions)-prefix_count)
        recorder.finish(result, termination, "api_error" if failures else "completed", observation["rgb"])
        if evaluator.save_video and frames:
            try:
                from habitat.utils.visualizations.utils import images_to_video
                images_to_video(frames, str(controller.web_folder), "navigation", fps=6, quality=9)
            except Exception as error:
                print(f"[manual] 视频导出失败，原始证据保留：{error}", flush=True)
        evaluator._append_episode_jsonl(result)
        return result
    except BaseException as error:
        if evaluator.active_attempt:
            recorder.finish(dict(total_steps=len(actions), actions=actions, api_failures=failures,
                error=type(error).__name__ + ": " + str(error)),
                "human_interrupted" if isinstance(error, KeyboardInterrupt) else "execution_error", "interrupted")
        raise
    finally:
        policy.recorder = None


def run(evaluator, idx=0):
    snapshot(evaluator)
    env = evaluator.config_env()
    try:
        scenes = {}
        for episode in env.episodes:
            scenes.setdefault(episode.scene_id, []).append(episode)
        for scene in sorted(scenes):
            scene_id = scene.split("/")[-2]
            for episode in scenes[scene][idx::evaluator.env_num]:
                if int(episode.episode_id) not in evaluator.episode_ids:
                    continue
                replay = getattr(evaluator, "replay_source", None)
                if replay and scene_id != replay.episode["scene_id"]:
                    continue
                for repeat in range(1, evaluator.repeat + 1):
                    if not evaluator._should_skip_episode(scene_id, episode.episode_id, repeat):
                        folder = evaluator._episode_dir(scene_id, episode.episode_id, repeat)
                        run_episode(evaluator, env, episode, scene_id, repeat, folder)
        return evaluator.checkpoint.write_summary()
    finally:
        env.close()
