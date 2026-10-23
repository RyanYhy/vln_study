"""Topic-local evaluation loop: 100 navigation actions and human STOP.

Copied from src.evaluator.VLNEvaluator.eval_action to keep the running baseline
unchanged. Habitat setup, visualization, metrics and outputs remain inherited.
"""
import json
import os

from PIL import Image
from src.evaluator import VLNEvaluator, tqdm, save_turn_audit, images_to_video


class ManualLoopEvaluator(VLNEvaluator):
    max_navigation_steps = 100

    def eval_action(self, idx: int = 0):
        os.makedirs(self.output_path, exist_ok=True)
        self._write_meta()
        env = self.config_env()

        scene_episode_dict = {}
        for ep in env.episodes:
            scene_episode_dict.setdefault(ep.scene_id, []).append(ep)

        sucs, spls, oss, ones = [], [], [], []
        selected_ids = {str(ep_id) for ep_id in self.episode_ids}
        total_runs = sum(
            1
            for scene, episodes in scene_episode_dict.items()
            for ep in episodes[idx::self.env_num]
            if not selected_ids or str(ep.episode_id) in selected_ids
            for run in range(1, self.repeat + 1)
            if not self._should_skip_episode(scene.split("/")[-2], ep.episode_id, run)
        )
        global_bar = tqdm.tqdm(total=total_runs, desc="总进度")

        for scene in sorted(scene_episode_dict.keys()):
            episodes = scene_episode_dict[scene]
            scene_id = scene.split("/")[-2]

            for ep in episodes[idx::self.env_num]:
                if self.episode_ids:
                    try:
                        ep_id = int(ep.episode_id)
                    except (TypeError, ValueError):
                        ep_id = ep.episode_id
                    if ep_id not in self.episode_ids:
                        continue

                episode_instruction = (
                    ep.instruction.instruction_text
                    if "objectnav" not in self.config_path else ep.object_category
                )
                episode_id = ep.episode_id

                for run in range(1, self.repeat + 1):
                    if self._should_skip_episode(scene_id, episode_id, run):
                        continue
                    print("\n" + "=" * 80, flush=True)
                    print(
                        f"Episode {episode_id} | scene={scene_id} | "
                        f"run={run}/{self.repeat}",
                        flush=True,
                    )
                    print(f"instruction: {episode_instruction}", flush=True)
                    print("=" * 80, flush=True)

                    ep_dir = self._episode_dir(scene_id, episode_id, run)
                    os.makedirs(ep_dir, exist_ok=True)

                    env.current_episode = ep
                    observations = env.reset()

                    if self.save_steps:
                        Image.fromarray(observations["rgb"]).save(
                            os.path.join(ep_dir, "init_rgb.jpg"))

                    vis_frames = []
                    step_id = 0
                    action_seq = []
                    action_history = []
                    api_failures = 0
                    step_records = []
                    current_reason = ""

                    while not env.episode_over:
                        if step_id >= self.max_navigation_steps and not self.controller.stop_requested:
                            with self.controller.condition:
                                if self.controller.stop_requested:
                                    continue
                                self.controller.state["phase"] = "finishing"
                            print(f"[step {step_id}] max {self.max_navigation_steps}, STOP", flush=True)
                            action_history.append("STOP")
                            if self.save_steps:
                                step_dir = os.path.join(ep_dir, "steps", f"step_{step_id:03d}")
                                os.makedirs(step_dir, exist_ok=True)
                                try:
                                    frame = self._build_frame(
                                        observations["rgb"], env.get_metrics(),
                                        "STOP", "max steps reached",
                                        episode_id, episode_instruction,
                                    )
                                    if self.save_video:
                                        vis_frames.append(frame)
                                    Image.fromarray(frame).save(
                                        os.path.join(step_dir, "frame.jpg"))
                                except Exception as e:
                                    print(f"[step {step_id}] frame save error: {e}", flush=True)
                            observations = env.step(0)
                            step_id += 1
                            break

                        rgb = observations["rgb"]
                        info = env.get_metrics()
                        step_dir = None
                        if self.save_steps:
                            step_dir = os.path.join(ep_dir, "steps", f"step_{step_id:03d}")
                            os.makedirs(step_dir, exist_ok=True)

                        new_api_call = False
                        turn = None
                        if self.controller.stop_requested:
                            action_seq = [0]
                        if len(action_seq) == 0:
                            new_api_call = True
                            try:
                                turn = self.api_policy.predict_turn(
                                    instruction=episode_instruction,
                                    rgb=rgb,
                                    action_history=action_history[-self.api_history_len:],
                                    step_id=step_id,
                                )
                                new_api_call = turn.parse_method != "manual_stop"
                                action_seq = list(turn.action_ids or [0])
                            except Exception as e:
                                api_failures += 1
                                print(f"[step {step_id}] API error: {e}", flush=True)
                                action_seq = [0]
                                turn = None

                            if len(action_seq) == 0:
                                action_seq = [0]

                            if turn is not None:
                                if self._turn_failed(turn) and not self.controller.stop_requested:
                                    api_failures += 1
                                current_reason = turn.reason or ""
                                if self.save_steps and step_dir:
                                    save_turn_audit(
                                        os.path.join(step_dir, "turn"),
                                        turn,
                                        self.id_to_action_name,
                                    )
                                print(f"[step {step_id}] reason: {current_reason}", flush=True)

                        # Serialize accepting a human STOP with committing an action.
                        # Once accepted, no queued movement may run before STOP.
                        with self.controller.condition:
                            self.controller.check_cancelled()
                            if self.controller.stop_requested:
                                action_seq = [0]
                                current_reason = "人工强制 STOP"
                            action = action_seq.pop(0)
                            if isinstance(action, list):
                                action = action[0]
                            action = int(action)
                            action_name = self.id_to_action_name.get(action, str(action))
                            action_history.append(action_name)

                            if self.save_steps and step_dir:
                                try:
                                    frame = self._build_frame(
                                        rgb, info, action_name, current_reason,
                                        episode_id, episode_instruction,
                                    )
                                    if self.save_video:
                                        vis_frames.append(frame)
                                    Image.fromarray(frame).save(
                                        os.path.join(step_dir, "frame.jpg"))
                                except Exception as e:
                                    print(f"[step {step_id}] frame save error: {e}", flush=True)

                            record = {
                                "step": step_id,
                                "action": action_name,
                                "from_api_call": new_api_call,
                            }
                            if self.controller.stop_requested:
                                record["action_source"] = "manual_stop"
                            if new_api_call:
                                manual_input = (turn.extra or {}).get("manual_input") if turn is not None else None
                                if manual_input is None:
                                    submitted = self.controller.submission
                                    if submitted and submitted.get("step") == step_id:
                                        manual_input = submitted
                                record["instruction"] = manual_input["instruction"] if manual_input else None
                                record["reason"] = current_reason
                                record["actions_batch"] = list(action_seq)
                            step_records.append(record)

                            print(f"[step {step_id}] exec: {action_name}", flush=True)
                            observations = env.step(action)
                            step_id += 1
                            if env.episode_over:
                                self.controller.state["phase"] = "finishing"

                    metrics = env.get_metrics()
                    if self.save_video and vis_frames:
                        try:
                            images_to_video(vis_frames, ep_dir, "navigation", fps=6, quality=9)
                            print(f"[video] saved {os.path.join(ep_dir, 'navigation.mp4')} "
                                  f"({len(vis_frames)} frames)", flush=True)
                        except Exception as e:
                            print(f"[video] failed to write navigation.mp4: {e}", flush=True)
                    elif self.save_video and not vis_frames:
                        print("[video] skipped: no frames collected", flush=True)

                    success = metrics.get("success", 0)
                    spl = metrics.get("spl", 0)
                    os_ = metrics.get("oracle_success", 0)
                    ne = metrics.get("distance_to_goal", 0)
                    sucs.append(success)
                    spls.append(spl)
                    oss.append(os_)
                    ones.append(ne)

                    episode_summary = {
                        "scene_id": scene_id,
                        "episode_id": episode_id,
                        "repeat": run,
                        "instruction": episode_instruction,
                        "success": success,
                        "spl": spl,
                        "oracle_success": os_,
                        "distance_to_goal": ne,
                        "total_steps": step_id,
                        "api_failures": api_failures,
                        "actions": action_history,
                    }

                    detailed_summary = {**episode_summary, "step_details": step_records}
                    if self.save_steps:
                        detailed_summary.update(
                            start_position=ep.start_position,
                            goal_position=ep.goals[0].position,
                            geodesic_distance=ep.info.get("geodesic_distance"),
                        )
                    with open(os.path.join(ep_dir, "episode_summary.json"), "w",
                              encoding="utf-8") as f:
                        json.dump(detailed_summary, f, ensure_ascii=False, indent=2)

                    self._append_episode_jsonl(episode_summary)
                    print(
                        f"结果: succ={success} spl={spl} os={os_} "
                        f"dist={ne:.2f}m steps={step_id}",
                        flush=True,
                    )
                    global_bar.update(1)

        env.close()
        total = len(sucs)
        summary_all = {
            "split": self.split,
            "topic": self.topic_name,
            "episodes_completed": total,
            "success_rate": sum(sucs) / total if total > 0 else 0,
            "avg_spl": sum(spls) / total if total > 0 else 0,
            "avg_oracle_success": sum(oss) / total if total > 0 else 0,
            "avg_distance_to_goal": sum(ones) / total if total > 0 else 0,
        }
        summary_all = self._summarize_results(summary_all)
        with open(os.path.join(self.output_path, "summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary_all, f, ensure_ascii=False, indent=2)

        print("\n" + json.dumps(summary_all, ensure_ascii=False, indent=2))
        return summary_all
