"""Resumable adapter; navigation decisions use the unchanged spatial policy."""
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import shlex
import sys
import uuid

from src.evaluator import VLNEvaluator, get_git_commit
from topics.manual_prompt.resume import Checkpoint, atomic_json, parse_ids, run_settings, group_settings_match


def safe_command():
    command, redact = [], False
    for value in sys.argv:
        if redact:
            command.append("<redacted>")
            redact = False
        elif value == "--api_key":
            command.append(value)
            redact = True
        elif value.startswith("--api_key="):
            command.append("--api_key=<redacted>")
        else:
            command.append(value)
    return shlex.join(command)


class ResumableEvaluator(VLNEvaluator):
    def eval_action(self, idx=0):
        Path(self.output_path).mkdir(parents=True, exist_ok=True)
        with open(Path(self.output_path) / ".resume.lock", "a+") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError("这个结果目录已有评测在运行，请等待该进程结束。")
            self.settings = run_settings(self.args, self.topic_dir)
            self.replay_source = None
            if getattr(self.args,"replay_from",None):
                from topics.manual_prompt.replay import ReplaySource
                self.replay_source=ReplaySource(self.args.replay_from,next(iter(self.episode_ids)),self.args.replay_step,self.args.replay_repeat)
                self.replay_source.validate(self.args)
            self.rerun_ids = parse_ids(self.args.rerun_episode_ids)
            if not self.rerun_ids.issubset(self.episode_ids):
                raise ValueError("--rerun_episode_ids 必须属于本次选择的 episode 列表")
            if not self.args.resume:
                self.rerun_ids.update(self.episode_ids)
            meta_path = Path(self.output_path) / "meta.json"
            if meta_path.exists():
                meta = json.loads(meta_path.read_text())
                if (meta.get("format_version") == 2) != (self.settings.get("format_version") == 2):
                    raise ValueError("v2 与旧格式不能混合续跑；请用新 tag，或用 --record_format legacy 续跑旧目录")
                if meta.get("tag", self.args.tag) != self.args.tag or not group_settings_match(meta, self.settings):
                    raise ValueError("这个 tag 的模型或策略配置与本次不同，请使用新 tag")
                self.settings["episode_ids"] = sorted(set(meta.get("episode_ids") or []) | self.episode_ids)
            self.checkpoint = Checkpoint(self.output_path, self.settings)
            summary = self.checkpoint.summary()
            requested_expected = len(self.episode_ids) * self.repeat
            requested_completed = sum(
                self.checkpoint.done(scene, episode_id, run)
                for scene, episode_id, run in self.checkpoint.records
                if episode_id in self.episode_ids and 1 <= run <= self.repeat
            )
            self._write_meta()
            print(f"[resume] 结果目录: {self.output_path}", flush=True)
            print(f"[resume] tag 累计完成 {summary['episodes_completed']}/{summary['episodes_expected']}；"
                  f"本次选择已完成 {requested_completed}/{requested_expected}；强制重跑 {sorted(self.rerun_ids)}", flush=True)
            if requested_completed == requested_expected and not self.rerun_ids:
                result = self.checkpoint.write_summary()
                print("[resume] 本次选择已完成，无需再次调用模型。", flush=True)
                return result
            try:
                if self.settings.get("record_format") == "v2":
                    from topics.manual_prompt.recorded_loop import run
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
                meta = dict(topic="manual_prompt", split=self.split, command=safe_command(),
                    git_commit=get_git_commit(), save_video=self.save_video, output_tier=self.output_tier)
            else:
                super()._write_meta()
                meta = json.loads(path.read_text())
        meta.update(self.settings)
        meta["run_id"] = os.path.basename(self.output_path.rstrip("/"))
        meta["tag"] = self.args.tag
        meta["layout"] = "tag_group_v1"
        meta["last_requested_episode_ids"] = sorted(self.episode_ids)
        if self.settings.get("record_format") == "v2":
            from tools.experiment_io.recording import now
            meta.setdefault("timestamp", now())
            if "last_resumed_at" in meta:
                meta["last_resumed_at"] = now()
            meta.update(timestamp_timezone="Asia/Shanghai", viewer_plugin="manual", layout="tag_group_v2")
            if getattr(self.args, "description", None) is not None:
                meta["description"] = self.args.description.strip()
            if not getattr(self, "launch_id", None):
                self.launch_id = uuid.uuid4().hex
                launch = dict(id=self.launch_id, started_at=now(), description=meta.get("description", ""),
                    selected_episode_ids=sorted(self.episode_ids), repeat=self.repeat, record_format="v2",
                    command=safe_command(), recording_sha256=self.settings["recording_sha256"])
                with open(Path(self.output_path) / "launches.jsonl", "a", encoding="utf-8") as stream:
                    stream.write(json.dumps(launch, ensure_ascii=False) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
            meta["last_launch_id"] = self.launch_id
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
