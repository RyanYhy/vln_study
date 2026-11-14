"""Dependency-free checkpoint handling for the manual_prompt topic."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile


def parse_ids(spec):
    ids = set()
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = map(int, part.split("-", 1))
            ids.update(range(min(a, b), max(a, b) + 1))
        else:
            ids.add(int(part))
    return ids


def run_settings(args, topic_dir):
    ids = parse_ids(args.episode_ids)
    if args.episode_range:
        a, b = args.episode_range
        ids.update(range(min(a, b), max(a, b) + 1))
    settings = {
        "topic": "manual_prompt",
        "split": args.eval_split,
        "episode_ids": sorted(ids),
        "repeat": args.repeat,
        "api_model": args.api_model,
        "api_url": args.api_url,
        "api_max_actions": args.api_max_actions,
        "api_history_len": args.api_history_len,
        "navigation_step_limit": 100,
        "manual_force_stop": True,
        "policy_sha256": hashlib.sha256(b"".join(
            (Path(topic_dir) / name).read_bytes() for name in ("policy.py", "spatial_policy.py")
        )).hexdigest(),
        "config_sha256": hashlib.sha256(Path(args.habitat_config_path).read_bytes()).hexdigest(),
    }
    if getattr(args, "record_format", "legacy") == "v2":
        root = Path(topic_dir).parents[1]
        files = list(Path(topic_dir).glob("*.py")) + list((Path(topic_dir) / "static").rglob("*"))
        files += [root / name for name in ("tools/experiment_io/recording.py", "tools/experiment_io/transport.py",
                                           "src/evaluator.py", "src/policy_base.py", "src/model_turn.py")]
        settings.update(record_format="v2", format_version=2,
            input_editor_plugins=getattr(args, "editor_plugins", "instruction,prompt,images"),
            recording_sha256=hashlib.sha256(b"".join(str(p.relative_to(root)).encode() + p.read_bytes()
                for p in sorted(files) if p.is_file())).hexdigest())
    if getattr(args,"replay_from",None):
        if len(ids)!=1 or args.repeat!=1 or getattr(args,"record_format","legacy")!="v2":
            raise ValueError("指定 step 复跑仅支持 v2、单个 episode、repeat 1")
        from topics.manual_prompt.replay import ReplaySource
        source=ReplaySource(args.replay_from,next(iter(ids)),args.replay_step,getattr(args,"replay_repeat",1))
        source.validate(args)
        settings["replay"] = source.metadata
    return settings


def settings_match(meta, settings):
    # Earlier runs did not save these hashes; keep them resumable.
    return all(meta.get(k) == v for k, v in settings.items()
               if k not in {"policy_sha256", "config_sha256"} or k in meta)


def group_settings_match(meta, settings):
    """Episode selection may grow inside a tag; experiment settings stay fixed."""
    return settings_match(meta, {k: v for k, v in settings.items() if k != "episode_ids"})


def tag_output_path(results_dir, tag):
    if not tag or tag in {".", ".."} or "/" in tag or "\\" in tag:
        raise ValueError("tag 必须是单个文件夹名称，不能包含路径分隔符")
    return Path(results_dir) / tag


def find_previous_run(results_dir, tag, settings):
    candidates = []
    for path in Path(results_dir).glob("*/meta.json"):
        try:
            meta = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        match = re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{4}(?:_(.*))?", path.parent.name)
        old_tag = meta.get("tag", (match.group(1) or "") if match else None)
        if old_tag == tag and settings_match(meta, settings):
            candidates.append(path.parent)
    return max(candidates, key=lambda p: p.stat().st_mtime, default=None)


def atomic_json(path, value):
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".checkpoint_", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def record_key(record):
    return (str(record["scene_id"]), int(record["episode_id"]), int(record.get("repeat", 1)))


def completed(record):
    try:
        return (
            record.get("execution_status", "completed") == "completed"
            and record.get("api_failures", 0) == 0
            and record["total_steps"] > 0
            and all(math.isfinite(float(record[k])) for k in
                    ("success", "spl", "oracle_success", "distance_to_goal"))
        )
    except (KeyError, TypeError, ValueError):
        return False


class Checkpoint:
    def __init__(self, output_path, settings):
        self.path = Path(output_path)
        self.settings = settings
        self.records = {}
        source = self.path / "episodes.jsonl"
        if source.exists():
            lines = source.read_text().splitlines()
            for i, line in enumerate(lines):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                    key = record_key(record)
                except (ValueError, KeyError, TypeError):
                    if i == len(lines) - 1:
                        print("[resume] 忽略中断留下的不完整末行", flush=True)
                        continue
                    raise ValueError(f"检查点 {source} 第 {i + 1} 行损坏")
                if "execution_status" not in record:
                    record["execution_status"] = "completed" if completed(record) else "api_error"
                    # Legacy evaluator did not count API fallback STOP as an error.
                    folder = self.path / "episodes" / f"{key[0]}_{key[1]}"
                    if settings["repeat"] > 1:
                        folder /= f"repeat_{key[2]:02d}"
                    for manifest in folder.glob("steps/*/turn/manifest.json"):
                        data = json.loads(manifest.read_text())
                        if data.get("parse_method") == "api_error":
                            record["execution_status"] = "api_error"
                            break
                self.records[key] = record

    def done(self, scene_id, episode_id, repeat):
        return completed(self.records.get((str(scene_id), int(episode_id), repeat), {}))

    def save(self, record):
        record = dict(record)
        if record.get("execution_status") != "running":
            record["execution_status"] = "completed" if completed(record) else "api_error"
        self.records[record_key(record)] = record
        self.write_records()

    def write_records(self):
        atomic_text(self.path / "episodes.jsonl", "".join(
            json.dumps(r, ensure_ascii=False) + "\n" for _, r in sorted(self.records.items())
        ))

    def summary(self):
        selected = [r for key, r in self.records.items()
                    if key[1] in self.settings["episode_ids"] and 1 <= key[2] <= self.settings["repeat"]]
        valid = [r for r in selected if completed(r)]
        n = len(valid)
        expected = len(self.settings["episode_ids"]) * self.settings["repeat"]
        summary = {
            "split": self.settings["split"], "topic": "manual_prompt",
            "episodes_completed": n, "episodes_expected": expected,
            "episodes_pending": expected - n,
            "episodes_with_errors": sum(r.get("execution_status") == "api_error" for r in selected),
        }
        for target, source in (("success_rate", "success"), ("avg_spl", "spl"),
                               ("avg_oracle_success", "oracle_success"),
                               ("avg_distance_to_goal", "distance_to_goal")):
            summary[target] = sum(r[source] for r in valid) / n if n else 0
        return summary

    def write_summary(self):
        summary = self.summary()
        atomic_json(self.path / "summary.json", summary)
        return summary
