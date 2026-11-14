"""V2 output loop isolated to new_baseline; shared evaluator stays unchanged."""
import hashlib
import json
import shutil
from pathlib import Path

from tools.experiment_io.recording import EpisodeRecorder, now, plain, write_json


def state(env):
    metrics = env.get_metrics()
    agent = env.sim.get_agent_state()
    rotation = agent.rotation
    if hasattr(rotation, "real") and hasattr(rotation, "imag"):
        # Habitat uses quaternion w + xyz; keep convention explicit.
        rotation = [float(rotation.real)] + plain(rotation.imag)
    result = {"position": plain(agent.position), "rotation_wxyz": plain(rotation)}
    result["metrics"] = {k: plain(metrics[k]) for k in
        ("success", "spl", "oracle_success", "distance_to_goal", "collisions") if k in metrics}
    return result


def snapshot(evaluator):
    root = Path(evaluator.topic_dir).parents[1]
    folder = Path(evaluator.output_path) / "config_snapshot"
    folder.mkdir(exist_ok=True)
    relative_files = ["topics/new_baseline/" + n for n in
                     ("run.py", "policy.py", "recorded_policy.py", "recorded_loop.py", "evaluator.py", "resume.py")]
    relative_files += ["src/evaluator.py", "src/policy_base.py", "src/model_turn.py",
                       "tools/experiment_io/recording.py", "tools/experiment_io/transport.py"]
    files = {}
    for relative in relative_files:
        source = root / relative
        dest = folder / "code" / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and dest.read_bytes() != source.read_bytes():
            raise ValueError("Recorded code changed; start a new run")
        shutil.copyfile(source, dest)
        files[relative] = hashlib.sha256(source.read_bytes()).hexdigest()
    config = Path(evaluator.config_path)
    config_dest = folder / "habitat_source.yaml"
    if config_dest.exists() and config_dest.read_bytes() != config.read_bytes():
        raise ValueError("Recorded config changed; start a new run")
    shutil.copyfile(config, config_dest)
    try:
        from omegaconf import OmegaConf
        resolved = OmegaConf.to_container(evaluator.config, resolve=True)
        write_json(folder / "habitat_resolved.json", resolved)
        dataset = resolved["habitat"]["dataset"]["data_path"].format(split=evaluator.split)
        dataset_path = Path(dataset)
        if not dataset_path.is_absolute():
            dataset_path = root / dataset_path
        if dataset_path.is_file():
            files["dataset:" + dataset] = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    except ImportError:
        pass
    write_json(folder / "manifest.json", {"code_sha256": files, "format_version": 2})


def run_episode(evaluator, env, episode, scene_id, repeat, folder):
    instruction = episode.instruction.instruction_text
    recorder = EpisodeRecorder(folder, dict(scene_id=scene_id, episode_id=int(episode.episode_id),
        repeat=repeat, instruction=instruction, start_position=plain(episode.start_position),
        start_rotation_xyzw=plain(episode.start_rotation), goal_position=plain(episode.goals[0].position),
        geodesic_distance=episode.info.get("geodesic_distance")))
    evaluator.api_policy.recorder = recorder
    actions, frames, queue = [], [], []
    call_id, batch_index, reason, failures, termination = None, 0, "", 0, None
    observation = None
    try:
        env.current_episode = episode
        observation = env.reset()
        step = 0
        while not env.episode_over:
            before = state(env)
            before["map"] = recorder.save_map(step, env.get_metrics())
            recorder.observe(step, observation["rgb"], before)
            if step >= 50:
                action, source, call_id, action_index = 0, "system", None, None
                termination, reason = "max_steps", "max steps reached"
            else:
                if not queue:
                    evaluator.api_policy.input_history = list(actions[-evaluator.api_history_len:])
                    turn = evaluator.api_policy.predict_turn(instruction=instruction, rgb=observation["rgb"],
                        action_history=evaluator.api_policy.input_history, step_id=step)
                    queue = list(turn.action_ids or [0])
                    call_id = evaluator.api_policy.last_call_id
                    batch_index, reason = 0, turn.reason or ""
                    if evaluator._turn_failed(turn):
                        failures += 1
                action = int(queue.pop(0))
                action_index, batch_index = batch_index, batch_index + 1
                source = "api_error_fallback" if recorder.calls[call_id]["status"] != "completed" else "model"
                if source != "model":
                    action_index = None
                if action == 0:
                    termination = "model_stop" if source == "model" else source
            name = evaluator.id_to_action_name[action]
            recorder.executing(step, name, source, call_id, action_index)
            if evaluator.save_video:
                frames.append(evaluator._build_frame(observation["rgb"], env.get_metrics(),
                    name, reason, episode.episode_id, instruction))
            observation = env.step(action)
            actions.append(name)
            recorder.executed(step, state(env))
            print(f"[step {step}] {name} | source={source} call={call_id}", flush=True)
            step += 1
        termination = termination or "environment_done"
        metrics = env.get_metrics()
        result = dict(scene_id=scene_id, episode_id=int(episode.episode_id), repeat=repeat,
            instruction=instruction, success=metrics.get("success", 0), spl=metrics.get("spl", 0),
            oracle_success=metrics.get("oracle_success", 0), distance_to_goal=metrics.get("distance_to_goal", 0),
            total_steps=len(actions), api_failures=failures, actions=actions)
        recorder.finish(result, termination, "api_error" if failures else "completed", observation["rgb"])
        evaluator._append_episode_jsonl(result)
        if evaluator.save_video and frames:
            try:
                from habitat.utils.visualizations.utils import images_to_video
                images_to_video(frames, str(folder), "navigation", fps=6, quality=9)
            except Exception as error:
                print(f"[video] export failed (episode evidence retained): {error}", flush=True)
        return result
    except BaseException as error:
        partial = dict(total_steps=len(actions), actions=actions, api_failures=failures,
                       error=type(error).__name__ + ": " + str(error))
        recorder.finish(partial, "interrupted", status="interrupted")
        evaluator.checkpoint.save(dict(scene_id=scene_id, episode_id=int(episode.episode_id), repeat=repeat,
            instruction=instruction, execution_status="running", **partial))
        raise
    finally:
        evaluator.api_policy.recorder = None


def run(evaluator, idx=0):
    evaluator._write_meta()
    snapshot(evaluator)
    env = evaluator.config_env()
    try:
        scenes = {}
        for episode in env.episodes:
            scenes.setdefault(episode.scene_id, []).append(episode)
        for scene in sorted(scenes):
            scene_id = scene.split("/")[-2]
            for episode in scenes[scene][idx::evaluator.env_num]:
                if evaluator.episode_ids and int(episode.episode_id) not in evaluator.episode_ids:
                    continue
                for repeat in range(1, evaluator.repeat + 1):
                    if evaluator._should_skip_episode(scene_id, episode.episode_id, repeat):
                        continue
                    folder = evaluator._episode_dir(scene_id, episode.episode_id, repeat)
                    run_episode(evaluator, env, episode, scene_id, repeat, folder)
        return evaluator.checkpoint.write_summary()
    finally:
        env.close()
