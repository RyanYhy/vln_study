"""Delegation loop for v2-2-2_escape.

Same as v2-2-2, plus a forced escape phase on blocked_forward:
±60° views → left|right → 60° turn + one forward → normal handback.
Cooldown and per-episode cap keep the gate from oscillating.

The walker prompt is new_baseline. Its STOP is not sent to the environment.
The planner conversation keeps every leg's images. Goal distance is not sent.
"""
import hashlib
import shutil
import time
from pathlib import Path

import numpy as np
import requests

from tools.experiment_io.recording import EpisodeRecorder, now, plain, write_json
from leg import (
    ACTION_BUDGET, REASON_TEXT, ZERO_ACTION_LEG_LIMIT, Leg, sample_indices,
)
from planner_text import (
    TURN_AROUND, escape_content, format_leg, four_content, front_rules, image_block,
    instruction_allows_turn_around, message_text, parse_escape, parse_planner,
)
from views import (
    ESCAPE_TURN_STEPS, TURN_STEPS, attach_views, read_escape_views, read_views,
)

TURN_AROUND_STEPS = 12
TURN_AROUND_ACTION = 2  # TURN_LEFT
FORWARD_ACTION = 1
ESCAPE_COOLDOWN_STEPS = 5
ESCAPE_MAX_PER_EPISODE = 5


def state(env):
    metrics = env.get_metrics()
    agent = env.sim.get_agent_state()
    rotation = agent.rotation
    if hasattr(rotation, "real") and hasattr(rotation, "imag"):
        rotation = [float(rotation.real)] + plain(rotation.imag)
    result = {"position": plain(agent.position), "rotation_wxyz": plain(rotation)}
    result["metrics"] = {k: plain(metrics[k]) for k in
        ("success", "spl", "oracle_success", "distance_to_goal", "collisions") if k in metrics}
    return result


def snapshot(evaluator):
    root = Path(evaluator.topic_dir).parents[1]
    folder = Path(evaluator.output_path) / "config_snapshot"
    folder.mkdir(exist_ok=True)
    relative_files = [
        "topics/v2-2-2_escape/" + name for name in (
            "run.py", "policy.py", "loop.py", "leg.py", "planner_text.py", "views.py",
            "evaluator.py", "resume.py")
    ]
    relative_files.append("topics/new_baseline/policy.py")
    relative_files += [
        "src/evaluator.py", "src/policy_base.py", "src/model_turn.py",
        "tools/experiment_io/recording.py", "tools/experiment_io/transport.py",
    ]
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


class PlannerSession:
    def __init__(self, policy, original):
        self.policy = policy
        self.original = original
        self.messages = []
        self.labels = []
        self.recoveries = 0
        self.leg_number = 0
        self.asked = False
        self.last_phase = "start"
        self.turn_around_gate = instruction_allows_turn_around(original)
        self.turn_around_used = False

    @property
    def allow_turn_around(self):
        return self.turn_around_gate and not self.turn_around_used

    def front(self, recorder, step, current_instruction, leg, used, rgb, allow_look, phase):
        self.leg_number += 1
        self.asked = True
        rules = front_rules(allow_look, self.allow_turn_around)
        if phase == "start":
            text = rules + (
                f"\n\nOriginal instruction: {self.original}\n"
                "The body has not moved. The image is the front view."
            )
            status = {
                "reasons": ["start"], "action_names": [], "path_length_m": 0.0,
                "net_displacement_m": 0.0, "invalid_forwards": 0, "walker_stop": False,
            }
            content = [{"type": "text", "text": text}, image_block(self.policy, rgb)]
            self.labels.append({"slot_id": "view_front", "label": "前视"})
        else:
            frames = list(leg.frames)
            if leg.actions or not frames:
                frames.append(np.array(rgb, copy=True))
            picked = [(index, frames[index]) for index in sample_indices(len(frames))]
            status = leg.status()
            text = format_leg(self.original, current_instruction, status, used) + "\n\n" + rules
            content = [{"type": "text", "text": text}]
            for number, (index, image) in enumerate(picked, start=1):
                content.append(image_block(self.policy, image))
                self.labels.append({
                    "slot_id": f"leg_frame_{index}",
                    "label": f"第 {self.leg_number} 段新交回的前视 {number}/{len(picked)}",
                })
        return self._ask(recorder, step, content, status, used, phase=phase)

    def four(self, recorder, step, views, used, phase):
        self.leg_number += 1
        content, labels = four_content(self.policy, self.original, views, self.allow_turn_around)
        self.labels.extend(labels)
        status = {
            "reasons": ["look_around"],
            "action_names": [], "path_length_m": 0.0, "net_displacement_m": 0.0,
            "invalid_forwards": 0, "walker_stop": False,
        }
        return self._ask(recorder, step, content, status, used, phase=phase)

    def escape(self, recorder, step, current_instruction, leg, used, views):
        """Forced stuck gate: only left/right from ±60° cameras."""
        self.leg_number += 1
        self.asked = True
        status = leg.status()
        content, labels = escape_content(
            self.policy, self.original, current_instruction, status, used, views)
        self.labels.extend(labels)
        self.last_phase = "escape"
        self.messages.append({"role": "user", "content": content})
        data, error = self._post(recorder, step)
        parsed = parse_escape(data) if error is None else None
        raw = message_text(data) if error is None else ""
        if parsed is None:
            self.recoveries += 1
            side = "left"
            reason = error or "Escape 回复无法解析，默认左转脱困"
            status_name = "parse_error" if error is None else "api_error"
        else:
            side = parsed["side"]
            reason = parsed["reason"] or f"escape toward {side}"
            status_name = "completed"
            self.messages.append({"role": "assistant", "content": raw})
        turn_name = "TURN_LEFT" if side == "left" else "TURN_RIGHT"
        executable = [turn_name] * ESCAPE_TURN_STEPS + ["MOVE_FORWARD"]
        shown = ["ESCAPE_" + side.upper()]
        recorder.finish_call(
            self.policy.last_call_id, data if data is not None else {"error": error},
            shown, reason, "escape_json" if parsed else status_name, status=status_name,
            output_actions=["escape"], executable_actions=executable)
        call = recorder.calls[self.policy.last_call_id]
        call["extra"] = {"viewer": {
            "role": "planner",
            "leg_index": self.leg_number,
            "decision": "escape",
            "side": side,
            "target": "",
            "next_motion": side,
            "executed_motion": f"escape_{side}",
            "phase": "escape",
            "turn_around_available": self.allow_turn_around,
            "turn_around_used": self.turn_around_used,
            "instruction": "",
            "handback": [REASON_TEXT.get(item, item) for item in status["reasons"]],
            "leg_actions": status["action_names"],
            "path_length_m": status["path_length_m"],
            "net_displacement_m": status["net_displacement_m"],
            "invalid_forwards": status["invalid_forwards"],
            "actions_used": used,
        }}
        recorder._write_call(call)
        return side, reason

    def _ask(self, recorder, step, content, status, used, phase):
        self.last_phase = phase
        self.messages.append({"role": "user", "content": content})
        data, error = self._post(recorder, step)
        parsed = parse_planner(data) if error is None else None
        raw = message_text(data) if error is None else ""
        if parsed is None:
            self.recoveries += 1
            decision, instruction, reason = "continue", "", error or "Planner 回复无法解析，沿用当前指令"
            target, requested, motion = "", "", ""
            status_name = "parse_error" if error is None else "api_error"
            shown, executable = [], []
        else:
            decision = parsed["decision"]
            instruction = parsed["instruction"]
            reason = parsed["reason"]
            target = parsed["target"]
            requested = parsed["next_motion"]
            motion = requested
            if decision == TURN_AROUND:
                motion = TURN_AROUND
            if motion == TURN_AROUND and not self.allow_turn_around:
                motion = ""
            status_name = "completed"
            if decision == "stop":
                shown, executable = ["STOP"], ["STOP"]
            elif decision == "look_around":
                shown, executable = ["LOOK_AROUND"], []
            elif decision == TURN_AROUND or motion == TURN_AROUND:
                shown = ["TURN_AROUND"]
                if motion == TURN_AROUND:
                    executable = ["TURN_LEFT"] * TURN_AROUND_STEPS
                else:
                    executable = []
            else:
                shown = ["CONTINUE"]
                if motion == "turn_left":
                    executable = ["TURN_LEFT", "TURN_LEFT"]
                elif motion == "turn_right":
                    executable = ["TURN_RIGHT", "TURN_RIGHT"]
                else:
                    executable = []
            self.messages.append({"role": "assistant", "content": raw})
        recorder.finish_call(
            self.policy.last_call_id, data if data is not None else {"error": error},
            shown, reason, "planner_json" if parsed else status_name, status=status_name,
            output_actions=[decision], executable_actions=executable)
        call = recorder.calls[self.policy.last_call_id]
        call["extra"] = {"viewer": {
            "role": "planner",
            "leg_index": self.leg_number,
            "decision": decision,
            "target": target,
            "next_motion": requested if decision != TURN_AROUND else TURN_AROUND,
            "executed_motion": motion if decision in ("continue", TURN_AROUND) else "",
            "phase": phase,
            "turn_around_available": self.allow_turn_around,
            "turn_around_used": self.turn_around_used,
            "instruction": instruction,
            "handback": [REASON_TEXT.get(item, item) for item in status["reasons"]],
            "leg_actions": status["action_names"],
            "path_length_m": status["path_length_m"],
            "net_displacement_m": status["net_displacement_m"],
            "invalid_forwards": status["invalid_forwards"],
            "actions_used": used,
        }}
        recorder._write_call(call)
        return decision, instruction, reason, motion, target

    def _post(self, recorder, step):
        payload = {"model": self.policy.api_model, "messages": self.messages,
                   "temperature": 0, "max_tokens": 1280, "enable_thinking": False}
        self.policy.input_history = []
        call_id = recorder.begin_call(step, payload, [], "planner", self.labels)
        self.policy.last_call_id = call_id
        headers = {"Content-Type": "application/json"}
        if self.policy.api_key:
            headers["Authorization"] = "Bearer " + self.policy.api_key
        post = getattr(self.policy, "http_post", requests.post)
        last_error = "planner request failed"
        for attempt in range(self.policy.retry + 1):
            started, clock = now(), time.monotonic()
            response = data = None
            try:
                response = post(self.policy.api_url, headers=headers, json=payload, timeout=self.policy.timeout)
                try:
                    data = response.json()
                except ValueError:
                    data = None
                response.raise_for_status()
                if data is None:
                    raise ValueError("API response is not JSON")
            except Exception as error:
                last_error = str(error)
                recorder.http_attempt(call_id, attempt, started,
                    status_code=getattr(response, "status_code", None), response=data,
                    response_text=getattr(response, "text", None) if data is None else None,
                    error=last_error, duration_s=time.monotonic() - clock)
                if attempt < self.policy.retry:
                    time.sleep(1.0)
                continue
            recorder.http_attempt(call_id, attempt, started, status_code=response.status_code,
                                  response=data, duration_s=time.monotonic() - clock)
            return data, None
        return {"error": last_error}, last_error


def _finish_action(evaluator, recorder, env, step, action, source, call_id, action_index, frames, reason):
    name = evaluator.id_to_action_name[action]
    recorder.executing(step, name, source, call_id, action_index)
    if evaluator.save_video:
        frames.append(evaluator._build_frame(
            env._delegation_rgb, env.get_metrics(), name, reason, env.current_episode.episode_id,
            env.current_episode.instruction.instruction_text))
    observation = env.step(action)
    env._delegation_rgb = observation["rgb"]
    recorder.executed(step, state(env))
    print(f"[step {step}] {name} | source={source} call={call_id}", flush=True)
    return observation


def run_episode(evaluator, env, episode, scene_id, repeat, folder):
    instruction = episode.instruction.instruction_text
    recorder = EpisodeRecorder(folder, dict(
        scene_id=scene_id, episode_id=int(episode.episode_id), repeat=repeat,
        instruction=instruction, start_position=plain(episode.start_position),
        start_rotation_xyzw=plain(episode.start_rotation), goal_position=plain(episode.goals[0].position),
        geodesic_distance=episode.info.get("geodesic_distance"), navigation_step_limit=ACTION_BUDGET))
    policy = evaluator.api_policy
    policy.recorder = recorder
    planner = PlannerSession(policy, instruction)
    actions, frames, pending = [], [], []
    failures = 0
    termination = None
    current = instruction
    observation = None
    zero_legs = 0
    escapes_used = 0
    last_escape_step = None
    try:
        env.current_episode = episode
        observation = env.reset()
        env._delegation_rgb = observation["rgb"]
        leg = Leg(state(env)["position"])
        need_planner = True
        from_walker = False
        looked_since_move = False
        walker_call_id, walker_reason, walker_batch = None, "", []
        action_source = "model"
        planned_turns = 0
        pending_forced = None
        step = 0
        while not env.episode_over:
            before = state(env)
            before["map"] = recorder.save_map(step, env.get_metrics())
            recorder.observe(step, observation["rgb"], before)
            if step >= ACTION_BUDGET:
                termination = "max_steps"
                observation = _finish_action(
                    evaluator, recorder, env, step, 0, "system", None, None, frames, "max steps reached")
                actions.append("STOP")
                break
            while True:
                if pending[:1] == [0]:
                    pending.clear()
                    leg.walker_stop = True
                    need_planner = True
                    from_walker = True
                if need_planner:
                    if from_walker:
                        zero_legs = 0 if leg.actions else zero_legs + 1
                    if from_walker and zero_legs >= ZERO_ACTION_LEG_LIMIT:
                        termination = "walker_stop_loop"
                        observation = _finish_action(
                            evaluator, recorder, env, step, 0, "system", None, None, frames,
                            REASON_TEXT["zero_action_loop"])
                        actions.append("STOP")
                        break
                    room = ACTION_BUDGET - step
                    blocked = "blocked_forward" in leg.reasons()
                    cooled = (
                        last_escape_step is None
                        or step - last_escape_step >= ESCAPE_COOLDOWN_STEPS
                    )
                    escape_ready = (
                        from_walker
                        and blocked
                        and cooled
                        and escapes_used < ESCAPE_MAX_PER_EPISODE
                        and room >= ESCAPE_TURN_STEPS + 1
                    )
                    from_walker = False
                    if escape_ready:
                        side, reason = planner.escape(
                            recorder, step, current, leg, len(actions),
                            read_escape_views(observation))
                        print(f"[planner] escape {side} | {reason}", flush=True)
                        need_planner = False
                        leg = Leg(state(env)["position"])
                        turn_id = 2 if side == "left" else 3
                        pending = [turn_id] * ESCAPE_TURN_STEPS + [FORWARD_ACTION]
                        pending_forced = "escape_maneuver"
                        walker_batch = list(pending)
                        walker_call_id = policy.last_call_id
                        walker_reason = reason
                        action_source = "escape"
                        planned_turns = len(pending)
                        escapes_used += 1
                        last_escape_step = step
                        break
                    phase = "start" if not planner.asked else "handback"
                    decision, revised, reason, motion, target = planner.front(
                        recorder, step, current, leg, len(actions), observation["rgb"],
                        allow_look=not looked_since_move, phase=phase)
                    while True:
                        print(f"[planner] {decision} {motion or '-'} | {target} | {reason}", flush=True)
                        if revised:
                            current = revised
                        if decision == "look_around":
                            if looked_since_move:
                                motion = ""
                                break
                            looked_since_move = True
                            decision, revised, reason, motion, target = planner.four(
                                recorder, step, read_views(observation), len(actions), phase="look")
                            continue
                        # stop ends immediately — no stop_check
                        break
                    need_planner = False
                    pending = []
                    if decision == "stop":
                        termination = "planner_stop"
                        observation = _finish_action(
                            evaluator, recorder, env, step, 0, "model", policy.last_call_id, 0, frames, reason)
                        actions.append("STOP")
                        break
                    leg = Leg(state(env)["position"])
                    room = ACTION_BUDGET - step
                    if motion == TURN_AROUND:
                        if not planner.allow_turn_around or room < TURN_AROUND_STEPS:
                            motion = ""
                            call = recorder.calls[policy.last_call_id]
                            call["extra"]["viewer"]["executed_motion"] = ""
                            recorder._write_call(call)
                        else:
                            pending = [TURN_AROUND_ACTION] * TURN_AROUND_STEPS
                            pending_forced = "planner_turn_around"
                            planner.turn_around_used = True
                    elif motion in ("turn_left", "turn_right") and room > 0:
                        turn_id = 2 if motion == "turn_left" else 3
                        pending = [turn_id] * min(TURN_STEPS, room)
                        pending_forced = "planner_turn"
                    else:
                        pending = []
                    if pending:
                        walker_batch = list(pending)
                        walker_call_id = policy.last_call_id
                        walker_reason = target or reason
                        action_source = "planner"
                        planned_turns = len(pending)
                        break
                    action_source = "model"
                    continue
                if not pending:
                    policy.input_history = list(actions[-evaluator.api_history_len:])
                    seen = np.array(observation["rgb"], copy=True)
                    turn = policy.predict_turn(
                        instruction=current, rgb=seen, action_history=policy.input_history, step_id=step)
                    call = recorder.calls[policy.last_call_id]
                    call.setdefault("extra", {})["viewer"] = {"role": "walker", "instruction": current}
                    recorder._write_call(call)
                    if call["status"] != "completed":
                        failures += 1
                        leg.call_failed = True
                        need_planner = True
                        from_walker = True
                        continue
                    walker_call_id = policy.last_call_id
                    walker_reason = turn.reason or ""
                    walker_batch = list(turn.action_ids or [0])
                    pending = list(walker_batch)
                    continue
                break
            if termination:
                break
            action = int(pending.pop(0))
            action_index = len(walker_batch) - len(pending) - 1
            before_pos = state(env)["position"]
            leg.add_frame(np.array(observation["rgb"], copy=True))
            observation = _finish_action(
                evaluator, recorder, env, step, action, action_source, walker_call_id, action_index, frames, walker_reason)
            name = evaluator.id_to_action_name[action]
            actions.append(name)
            leg.add_action(name, before_pos, state(env)["position"])
            looked_since_move = False
            step += 1
            if planned_turns:
                planned_turns -= 1
                if planned_turns == 0:
                    leg.forced = pending_forced or "planner_turn"
                    pending.clear()
                    need_planner = True
                    from_walker = False
                    action_source = "model"
            elif leg.reasons():
                pending.clear()
                need_planner = True
                from_walker = True
        termination = termination or "environment_done"
        metrics = env.get_metrics()
        result = dict(
            scene_id=scene_id, episode_id=int(episode.episode_id), repeat=repeat,
            instruction=instruction, success=metrics.get("success", 0), spl=metrics.get("spl", 0),
            oracle_success=metrics.get("oracle_success", 0),
            distance_to_goal=metrics.get("distance_to_goal", 0), total_steps=len(actions),
            api_failures=failures, actions=actions, planner_recoveries=planner.recoveries,
            final_instruction=current,
            turn_around_gate=planner.turn_around_gate,
            turn_around_used=planner.turn_around_used,
            escape_count=escapes_used)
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
        evaluator.checkpoint.save(dict(
            scene_id=scene_id, episode_id=int(episode.episode_id), repeat=repeat,
            instruction=instruction, execution_status="running", **partial))
        raise
    finally:
        policy.recorder = None


def run(evaluator, idx=0):
    evaluator._write_meta()
    attach_views(evaluator.config)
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
