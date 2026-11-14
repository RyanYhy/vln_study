"""Resumable adapter; navigation decisions use the unchanged spatial policy."""
from datetime import datetime
import fcntl
import json
import os
import shlex
import sys
from pathlib import Path
import uuid

from src.evaluator import VLNEvaluator, get_git_commit
from topics.new_baseline.resume import Checkpoint, atomic_json, parse_ids, run_settings, settings_match


class ResumableEvaluator(VLNEvaluator):
    def eval_action(self, idx=0):
        Path(self.output_path).mkdir(parents=True, exist_ok=True)
        with open(Path(self.output_path) / ".resume.lock", "a+") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("这个结果目录已有评测在运行，请等待该进程结束。")
            self.settings = run_settings(self.args, self.topic_dir)
            self.rerun_ids = parse_ids(self.args.rerun_episode_ids)
            if not self.rerun_ids.issubset(self.episode_ids):
                raise ValueError("--rerun_episode_ids 必须属于本次选择的 episode 列表")
            meta_path = Path(self.output_path) / "meta.json"
            if meta_path.exists():
                meta = json.loads(meta_path.read_text())
                if not self.args.resume:
                    raise ValueError("--no-resume 需要一个新的结果目录")
                if not settings_match(meta, self.settings):
                    raise ValueError("结果目录的模型、episode 或策略配置与本次不同，请使用新目录或新 tag")
            self.checkpoint = Checkpoint(self.output_path, self.settings)
            summary = self.checkpoint.summary()
            print(f"[resume] 结果目录: {self.output_path}", flush=True)
            print(f"[resume] 已完成 {summary['episodes_completed']}/{summary['episodes_expected']}，"
                  f"待补跑 {summary['episodes_pending']}；强制重跑 {sorted(self.rerun_ids)}", flush=True)
            if summary["episodes_pending"] == 0 and not self.rerun_ids:
                result = self.checkpoint.write_summary()
                print("[resume] 全部已完成，无需再次调用模型。", flush=True)
                return result
            try:
                if self.settings.get("record_format") == "v2":
                    if self.output_tier == "minimal":
                        raise ValueError("v2 需要逐步证据；仅指标模式请使用 --record_format legacy")
                    from topics.new_baseline.recorded_loop import run
                    return run(self, idx)
                return super().eval_action(idx)
            except BaseException:
                if self.settings.get("record_format") != "v2" and hasattr(self, "_resume_env"):
                    self._resume_env.close()
                raise
            finally:
                # Keep cumulative metrics useful even after Ctrl+C or a simulator error.
                self.checkpoint.write_summary()

    def config_env(self):
        self._resume_env = super().config_env()
        return self._resume_env

    def _write_meta(self):
        path = Path(self.output_path) / "meta.json"
        if path.exists():
            meta = json.loads(path.read_text())
            meta["last_resumed_at"] = datetime.now().isoformat()
        else:
            if self.settings.get("record_format") == "v2":
                command, hide_next = [], False
                for value in sys.argv:
                    if hide_next:
                        command.append("<redacted>")
                        hide_next = False
                    elif value == "--api_key":
                        command.append(value)
                        hide_next = True
                    elif value.startswith("--api_key="):
                        command.append("--api_key=<redacted>")
                    else:
                        command.append(value)
                meta = dict(run_id=Path(self.output_path).name, topic=self.topic_name,
                    command=shlex.join(command), git_commit=get_git_commit(), split=self.split,
                    output_tier=self.output_tier, save_video=self.save_video,
                    api_model=self.args.api_model, api_url=self.args.api_url,
                    api_max_actions=self.args.api_max_actions, api_history_len=self.api_history_len,
                    max_episodes=self.max_episodes, repeat=self.repeat, episode_ids=sorted(self.episode_ids))
            else:
                super()._write_meta()
                meta = json.loads(path.read_text())
        meta.update(self.settings)
        meta["tag"] = self.args.tag
        meta["save_video"] = self.save_video
        meta["output_tier"] = self.output_tier
        if getattr(self.args, "description", None) is not None:
            meta["description"] = self.args.description.strip()
        if self.settings.get("record_format") == "v2":
            from tools.experiment_io.recording import now
            meta.update(format_version=2, timestamp_timezone="Asia/Shanghai")
            meta.setdefault("viewer_plugin", "baseline")
            if "last_resumed_at" in meta:
                meta["last_resumed_at"] = now()
            else:
                meta["timestamp"] = now()
        atomic_json(path, meta)

    def _should_skip_episode(self, scene_id, episode_id, run):
        return int(episode_id) not in self.rerun_ids and self.checkpoint.done(scene_id, episode_id, run)

    def _episode_dir(self, scene_id, episode_id, run):
        folder = Path(super()._episode_dir(scene_id, episode_id, run))
        previous_record = self.checkpoint.records.get((str(scene_id), int(episode_id), run))
        # Invalidate an earlier result before starting a forced retry.
        self.checkpoint.save({
            "scene_id": scene_id, "episode_id": episode_id, "repeat": run,
            "execution_status": "running", "total_steps": 0, "api_failures": 0,
        })
        self.checkpoint.write_summary()
        if folder.exists():
            name = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
            archive = Path(self.output_path) / "attempts" / f"{scene_id}_{episode_id}" / f"repeat_{run:02d}" / name
            archive.parent.mkdir(parents=True, exist_ok=True)
            if previous_record:
                atomic_json(folder / "attempt_summary.json", previous_record)
            os.rename(folder, archive)
        return str(folder)

    def _turn_failed(self, turn):
        if super()._turn_failed(turn):
            return True
        actions, _, _ = self.api_policy.parse_api_response(turn.raw_response)
        return not any(self.api_policy.normalize_action(action) for action in actions)

    def _append_episode_jsonl(self, record):
        self.checkpoint.save(record)
        self.checkpoint.write_summary()

    def _summarize_results(self, summary):
        return self.checkpoint.summary()
