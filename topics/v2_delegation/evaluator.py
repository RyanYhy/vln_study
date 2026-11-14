"""Resumable evaluator. The navigation loop lives in this topic; shared evaluator code stays unchanged."""
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import shlex
import sys
import uuid

from src.evaluator import VLNEvaluator, get_git_commit
from topics.v2_delegation.resume import Checkpoint, run_settings, settings_match


class ResumableEvaluator(VLNEvaluator):
    def eval_action(self, idx=0):
        Path(self.output_path).mkdir(parents=True, exist_ok=True)
        with open(Path(self.output_path) / ".resume.lock", "a+") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("这个结果目录已有评测在运行，请等待该进程结束。")
            self.settings = run_settings(self.args, self.topic_dir)
            self.rerun_ids = set()
            spec = getattr(self.args, "rerun_episode_ids", "") or ""
            if spec:
                from topics.new_baseline.resume import parse_ids
                self.rerun_ids = parse_ids(spec)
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
                  f"待补跑 {summary['episodes_pending']}", flush=True)
            if summary["episodes_pending"] == 0 and not self.rerun_ids:
                result = self.checkpoint.write_summary()
                print("[resume] 全部已完成，无需再次调用模型。", flush=True)
                return result
            try:
                from topics.v2_delegation.loop import run
                return run(self, idx)
            finally:
                self.checkpoint.write_summary()

    def _write_meta(self):
        path = Path(self.output_path) / "meta.json"
        if path.exists():
            meta = json.loads(path.read_text())
        else:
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
            meta = dict(
                run_id=Path(self.output_path).name, topic=self.topic_name, command=shlex.join(command),
                git_commit=get_git_commit(), split=self.split, output_tier=self.output_tier,
                save_video=self.save_video, api_model=self.args.api_model, api_url=self.args.api_url,
                api_max_actions=self.args.api_max_actions, api_history_len=self.api_history_len,
                max_episodes=self.max_episodes, repeat=self.repeat, episode_ids=sorted(self.episode_ids))
        meta.update(self.settings)
        meta["tag"] = self.args.tag
        meta["save_video"] = self.save_video
        meta["output_tier"] = self.output_tier
        if getattr(self.args, "description", None) is not None:
            meta["description"] = self.args.description.strip()
        from tools.experiment_io.recording import now
        meta.update(format_version=2, timestamp_timezone="Asia/Shanghai", viewer_plugin="delegation")
        if path.exists():
            meta["last_resumed_at"] = now()
        else:
            meta["timestamp"] = now()
        from topics.new_baseline.resume import atomic_json
        atomic_json(path, meta)

    def _should_skip_episode(self, scene_id, episode_id, run):
        return int(episode_id) not in self.rerun_ids and self.checkpoint.done(scene_id, episode_id, run)

    def _episode_dir(self, scene_id, episode_id, run):
        folder = Path(super()._episode_dir(scene_id, episode_id, run))
        previous = self.checkpoint.records.get((str(scene_id), int(episode_id), run))
        from topics.new_baseline.resume import atomic_json
        self.checkpoint.save({
            "scene_id": scene_id, "episode_id": episode_id, "repeat": run,
            "execution_status": "running", "total_steps": 0, "api_failures": 0,
        })
        self.checkpoint.write_summary()
        if folder.exists():
            name = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
            archive = Path(self.output_path) / "attempts" / f"{scene_id}_{episode_id}" / f"repeat_{run:02d}" / name
            archive.parent.mkdir(parents=True, exist_ok=True)
            if previous:
                atomic_json(folder / "attempt_summary.json", previous)
            os.rename(folder, archive)
        return str(folder)

    def _append_episode_jsonl(self, record):
        self.checkpoint.save(record)
        self.checkpoint.write_summary()
