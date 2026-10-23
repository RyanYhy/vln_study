"""Merge compatible legacy runs into a tag directory without discarding originals."""
from contextlib import ExitStack
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from topics.manual_prompt.resume import Checkpoint, atomic_json, group_settings_match, tag_output_path

CONFIG_KEYS = {
    "topic", "split", "repeat", "api_model", "api_url", "api_max_actions", "api_history_len",
    "navigation_step_limit", "manual_force_stop", "policy_sha256", "config_sha256",
}


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def directory_digests(path):
    return {str(p.relative_to(path)): file_digest(p) for p in path.rglob("*") if p.is_file()}


def copy_without_overwrite(source, destination):
    for path in source.rglob("*"):
        if path.is_file():
            other = destination / path.relative_to(source)
            if other.exists() and file_digest(path) != file_digest(other):
                raise ValueError(f"文件冲突，未覆盖: {other}")
    shutil.copytree(source, destination, dirs_exist_ok=True)


def merge_runs(sources, results_dir, tag):
    sources = [Path(p).resolve() for p in sources]
    target = tag_output_path(results_dir, tag).resolve()
    if len(sources) < 2 or len(set(sources)) != len(sources) or len({p.name for p in sources}) != len(sources):
        raise ValueError("需要至少两个不同的源跑次")
    if target.exists():
        raise ValueError(f"目标已存在，未修改: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as locks:
        metas, digests = [], {}
        for source in sorted(sources):
            if source == target or source in target.parents or target in source.parents:
                raise ValueError("源目录与目标目录不能相互包含")
            lock = locks.enter_context(open(source / ".resume.lock", "a+"))
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError(f"源跑次仍在执行，未移动: {source}")
            meta = json.loads((source / "meta.json").read_text())
            if meta.get("tag") != tag:
                raise ValueError(f"源跑次 tag 不匹配: {source}")
            metas.append((source, meta))
            digests[source.name] = directory_digests(source)
        first = metas[0][1]
        settings = {k: v for k, v in first.items() if k in CONFIG_KEYS}
        for source, meta in metas[1:]:
            if not group_settings_match(meta, settings):
                raise ValueError(f"实验配置不同，未合并: {source}")
        stage = Path(tempfile.mkdtemp(prefix=f".merge_{tag}_", dir=target.parent))
        published = False
        try:
            lock = locks.enter_context(open(stage / ".resume.lock", "a+"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            records, episode_ids = {}, set()
            for source, meta in metas:
                episode_ids.update(meta.get("episode_ids") or [])
                checkpoint = Checkpoint(source, meta)
                for key, record in checkpoint.records.items():
                    episode_ids.add(key[1])
                    if key in records and records[key] != record:
                        raise ValueError(f"同一任务有不同当前结果，未覆盖: {key}")
                    records[key] = record
                for name in ("episodes", "attempts"):
                    if (source / name).exists():
                        copy_without_overwrite(source / name, stage / name)
            meta = dict(first, run_id=tag, tag=tag, layout="tag_group_v1",
                        episode_ids=sorted(episode_ids), merged_from=[p.name for p, _ in metas])
            atomic_json(stage / "meta.json", meta)
            checkpoint = Checkpoint(stage, meta)
            checkpoint.records = records
            checkpoint.write_records()
            summary = checkpoint.write_summary()
            atomic_json(stage / "merge_manifest.json", {
                "tag": tag, "merged_at": datetime.now().astimezone().isoformat(),
                "source_runs": [p.name for p, _ in metas], "episode_ids": sorted(episode_ids),
                "original_file_sha256": digests,
            })
            (stage / "source_runs").mkdir()
            if target.exists():
                raise ValueError("目标目录在合并期间被创建，未覆盖")
            os.rename(stage, target)
            published = True
            for source, _ in metas:
                archive = target / "source_runs" / source.name
                os.rename(source, archive)
                if directory_digests(archive) != digests[source.name]:
                    raise RuntimeError(f"原始档案校验失败，请检查: {archive}")
            return {"target": str(target), "episode_ids": sorted(episode_ids), "summary": summary}
        finally:
            # Only disposable copies are cleaned up; originals move after publication.
            if not published and stage.exists():
                shutil.rmtree(stage)
