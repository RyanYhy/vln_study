"""Manual UI around the unchanged shared Habitat evaluation loop."""
import base64
import io
import json
from pathlib import Path

from PIL import Image
from src.policy_base import BaseVLNPolicy
from topics.manual_prompt.resume import atomic_json
from topics.manual_prompt.resumable import ResumableEvaluator
from topics.manual_prompt.loop import ManualLoopEvaluator


class ManualEvaluator(ResumableEvaluator, ManualLoopEvaluator):
    def __init__(self, *args, controller, **kwargs):
        super().__init__(*args, **kwargs)
        self.controller = controller
        self.api_policy.controller = controller
        self.active_attempt = False
        self.current_folder = None

    def config_env(self):
        env = super().config_env()
        original_step = env.step
        self._manual_raw_step = original_step

        def recorded_step(action):
            self.controller.check_cancelled()
            observations = original_step(action)
            name = self.id_to_action_name.get(int(action), str(action))
            self.executed_actions.append(name)
            self.controller.action_executed(name, len(self.executed_actions))
            return observations

        env.step = recorded_step
        self.episode_lookup = {
            (ep.scene_id.split("/")[-2], int(ep.episode_id)): ep for ep in env.episodes
        }
        available = {int(ep.episode_id) for ep in env.episodes}
        missing = self.episode_ids - available
        if missing:
            raise ValueError(f"数据集中找不到 episode: {sorted(missing)}")
        self.remaining_attempts = {
            (scene, episode_id, run)
            for scene, episode_id in self.episode_lookup
            if episode_id in self.episode_ids
            for run in range(1, self.repeat + 1)
            if not self._should_skip_episode(scene, episode_id, run)
        }
        return env

    def _write_meta(self):
        super()._write_meta()
        path = Path(self.output_path) / "meta.json"
        meta = json.loads(path.read_text())
        meta.update(intervention_mode="full_context" if getattr(self.args, "record_format", "legacy") == "v2" else "instruction_only", pause_at="before_model_call",
                    oracle_information="after_episode_only", manual_stop_override=True,
                    navigation_step_limit=self.max_navigation_steps,
                    human_wait_counts_as_steps=False)
        if getattr(self.args, "record_format", "legacy") == "v2":
            meta.update(input_editor_version=3, step_comparison=False, system_prompt=False,
                        input_fields=["instruction", "prompt", "images"])
        atomic_json(path, meta)

    def _episode_dir(self, scene_id, episode_id, run):
        with self.controller.condition:
            self.controller.check_cancelled()
            folder = super()._episode_dir(scene_id, episode_id, run)
            ep = self.episode_lookup[(scene_id, int(episode_id))]
            self.current_folder = Path(folder)
            self.active_attempt = True
            self.executed_actions = []
            self.controller.begin_episode(folder, scene_id, episode_id, run,
                                          ep.instruction.instruction_text, self.args.api_max_actions)
            return folder

    def _append_episode_jsonl(self, record):
        record = dict(record)
        is_v2 = getattr(self.args, "record_format", "legacy") == "v2"
        if is_v2:
            # The recorded loop knows which STOP actually executed. A late human
            # request must not relabel an already executed model STOP.
            if record["termination_source"] == "manual_stop":
                record["manual_stop"] = self.controller.state["manual_stop"]
        elif self.controller.stop_requested:
            record["termination_source"] = "manual_stop"
            record["manual_stop"] = self.controller.state["manual_stop"]
        elif record["api_failures"]:
            record["termination_source"] = "api_error"
        elif record["total_steps"] > self.max_navigation_steps:
            record["termination_source"] = "step_limit"
        elif record["actions"] and record["actions"][-1] == "STOP":
            record["termination_source"] = "model_stop"
        else:
            record["termination_source"] = "environment_limit"
        edits = self.current_folder / ("interventions/edits.jsonl" if is_v2 else "manual_edits.jsonl")
        rows = [json.loads(line) for line in edits.read_text().splitlines()] if edits.exists() else []
        record.update(manual_rounds=len(rows), manual_instruction_changes=sum(r["changed_from_previous"] for r in rows),
                      human_wait_seconds=sum(r["human_wait_seconds"] for r in rows), branch=self.args.tag)
        if is_v2:
            record["manual_context_edited_rounds"] = sum(bool(r.get("edited_plugins")) for r in rows)
        summary_path = self.current_folder / ("episode.json" if is_v2 else "episode_summary.json")
        detailed = json.loads(summary_path.read_text()) if summary_path.exists() else {}
        atomic_json(summary_path, {**detailed, **record})
        super()._append_episode_jsonl(record)
        self.active_attempt = False
        self.remaining_attempts.discard((record["scene_id"], int(record["episode_id"]), record["repeat"]))
        jpeg, diagnostic = None, None
        try:
            rgb = self.terminal_observation["rgb"] if is_v2 else self._resume_env._sim.get_sensor_observations()["rgb"]
            jpeg = base64.b64decode(BaseVLNPolicy.rgb2base64(self.api_policy, rgb))
            visual_folder = self.controller.web_folder if is_v2 else self.current_folder
            (visual_folder / "final_rgb.jpg").write_bytes(jpeg)
            frame = self._build_frame(rgb, self._resume_env.get_metrics(), "STOP",
                                      record["termination_source"], record["episode_id"], record["instruction"])
            output = io.BytesIO()
            Image.fromarray(frame).save(output, format="JPEG", quality=85)
            diagnostic = output.getvalue()
            (visual_folder / "final_frame.jpg").write_bytes(diagnostic)
        except Exception as e:
            record["final_visualization_error"] = str(e)
            visual_folder = self.controller.web_folder if is_v2 else self.current_folder
            atomic_json(visual_folder / "final_visualization_error.json", {"error": str(e)})
            print(f"[manual] 最终画面保存失败: {e}", flush=True)
        self.controller.finish_episode(record, jpeg, diagnostic, bool(self.remaining_attempts))

    def eval_action(self, idx=0):
        try:
            summary = super().eval_action(idx)
            if getattr(self.args, "record_format", "legacy") == "v2" and not getattr(self.args, "no_report", False):
                try:
                    from tools.experiment_viewer.build import build_report, update_catalog, ROOT
                    report = build_report(self.output_path)
                    update_catalog(ROOT / "reports")
                    self.report_path = report / "index.html"
                    print(f"[manual] HTML 报告: {self.report_path}", flush=True)
                except Exception as error:
                    self.report_error = str(error)
                    print(f"[manual] 报告生成失败，原始证据保留：{error}", flush=True)
            self.controller.finished(summary)
            return summary
        except BaseException as e:
            if self.active_attempt:
                source = "human_interrupted" if isinstance(e, KeyboardInterrupt) else "execution_error"
                self.controller.interrupted(source, str(e) or source)
                if hasattr(self, "checkpoint"):
                    key = (str(self.controller.state["scene_id"]), int(self.controller.state["episode_id"]),
                           self.controller.state["repeat"])
                    pending = dict(self.checkpoint.records.get(key, {}))
                    pending.update(execution_status="running", termination_source=source,
                                   total_steps=len(self.executed_actions), actions=list(self.executed_actions))
                    self.checkpoint.save(pending)
                    self.checkpoint.write_summary()
            raise

    def _turn_failed(self, turn):
        if turn.parse_method == "manual_stop":
            return False
        return super()._turn_failed(turn)
