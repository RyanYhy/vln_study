"""Freeze source evidence into standalone HTML + local display assets."""
import csv
import hashlib
import json
import math
import shutil
import tempfile
from pathlib import Path

from tools.experiment_io.recording import now, write_json
from .adapters import ADAPTERS, Assets, public_result, read_json

ROOT = Path(__file__).resolve().parents[2]
STATIC = Path(__file__).parent / "static"
EXPORT_VERSION = 2


def records(run):
    path = Path(run) / "episodes.jsonl"
    latest, warnings = {}, []
    if not path.exists():
        return [], ["未找到 episodes.jsonl。"]
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            if number == len(lines) - 1:
                warnings.append("已忽略中断留下的不完整 JSONL 末行。")
                continue
            raise ValueError(f"Invalid episodes.jsonl line {number + 1}")
        key = (str(row["scene_id"]), str(row["episode_id"]), int(row.get("repeat", 1)))
        latest[key] = row
    return sorted(latest.values(), key=episode_sort_key), warnings


def episode_sort_key(row):
    """Episode number first, so the report selector is 1, 4, 7, 10 rather than scene name."""
    try:
        number = int(row.get("episode_id"))
    except (TypeError, ValueError):
        number = 10**12
    return (number, str(row.get("scene_id", "")), int(row.get("repeat", 1)))


def verify_summary(summary, entries):
    valid = [r for r in entries if r.get("execution_status", "completed") == "completed"
             and not r.get("api_failures", 0) and r.get("total_steps", 0) > 0]
    if "episodes_completed" in summary and summary["episodes_completed"] != len(valid):
        raise ValueError("Source summary and episode completion count disagree")
    for target, key in (("success_rate", "success"), ("avg_spl", "spl"),
                        ("avg_oracle_success", "oracle_success"), ("avg_distance_to_goal", "distance_to_goal")):
        if target in summary and valid:
            expected = sum(float(r[key]) for r in valid) / len(valid)
            if not math.isclose(float(summary[target]), expected, rel_tol=1e-8, abs_tol=1e-8):
                raise ValueError("Source summary mismatch: " + target)


def fingerprint(run):
    result = {}
    for path in sorted(Path(run).rglob("*")):
        if path.relative_to(run).parts[0] in {"web", "logs"}:
            # Browser drafts and engine diagnostics do not change canonical experiment evidence.
            continue
        if path.is_file() and path.name != ".resume.lock" and not path.name.endswith(".tmp"):
            result[path.relative_to(run).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def code_fingerprint():
    files = list(STATIC.rglob("*")) + [Path(__file__), Path(__file__).with_name("adapters.py"),
                                     Path(__file__).with_name("floor_map.py")]
    return {str(p.relative_to(Path(__file__).parent)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in files if p.is_file()}


def safe_name(value):
    import re
    value = str(value)
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", value) or value in (".", ".."):
        raise ValueError("Invalid report identifier: " + value)
    return value


def build_report(run, output=None, adapter_name=None, plugin=None, description=None):
    run = Path(run).resolve()
    output = Path(output or ROOT / "reports").resolve()
    if output == run or run in output.parents or output in run.parents:
        raise ValueError("Reports must be outside raw run directories")
    meta, summary = read_json(run / "meta.json"), read_json(run / "summary.json", {})
    if not meta:
        raise ValueError("Missing run meta.json: " + str(run))
    if description is None:
        description = meta.get("description")
    if description is None:
        notes = read_json(Path(__file__).with_name("run_descriptions.json"), {})
        description = notes.get(f"{meta.get('topic')}/{run.name}", "")
    description = description.strip()
    adapter_name = adapter_name or ("v2" if meta.get("format_version") == 2 else "legacy")
    adapter = ADAPTERS[adapter_name]()
    plugin = safe_name(plugin or meta.get("viewer_plugin", "baseline"))
    if not (STATIC / "plugins" / (plugin + ".js")).exists():
        raise ValueError("Unknown viewer plugin: " + plugin)
    entries, warnings = records(run)
    verify_summary(summary, entries)
    sources = fingerprint(run)
    evidence = dict(files=sources, exporter_version=EXPORT_VERSION, code=code_fingerprint(),
                    adapter=adapter_name, adapter_version=adapter.version, plugin=plugin,
                    description=description)
    digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    parent = output / "runs" / safe_name(meta.get("topic", "unknown")) / safe_name(run.name)
    destination = parent / digest[:16]
    if destination.exists():
        return destination
    parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".report-", dir=str(parent)))
    assets = None
    try:
        shutil.copytree(STATIC, staging, dirs_exist_ok=True)
        assets = Assets(staging)
        report = dict(format_version=2, topic=meta.get("topic"), run_id=run.name,
            timestamp=meta.get("timestamp"), timestamp_timezone=meta.get("timestamp_timezone", "unrecorded"),
            model=meta.get("api_model"), split=meta.get("split"), tag=meta.get("tag"),
            git_commit=meta.get("git_commit"), generated_at=now(), revision=digest[:16],
            plugin=plugin, source_format=adapter_name, description=description,
            summary=summary, warnings=warnings, episodes=[])
        rows, step_rows = [], []
        for number, record in enumerate(entries):
            episode = adapter.load(run, record, assets)
            episode["display_id"] = number
            relative = f"episodes/episode_{number:04d}.json"
            write_json(staging / relative, episode)
            index = public_result(episode)
            index.update(file=relative, display_id=number, saved_steps=len(episode["steps"]))
            report["episodes"].append(index)
            rows.append(public_result(episode))
            for step in episode["steps"]:
                state = step.get("after") or {}
                metrics = state.get("metrics") or {}
                step_rows.append(dict(scene_id=record["scene_id"], episode_id=record["episode_id"],
                    repeat=record.get("repeat", 1), step=step["step"], action=step.get("action"),
                    action_source=step.get("action_source"), call_id=step.get("call_id"),
                    execution_status=step.get("execution_status"), distance_to_goal=metrics.get("distance_to_goal"),
                    position=json.dumps(state.get("position")) if state.get("position") is not None else ""))
        write_json(staging / "report.json", report)
        write_json(staging / "evidence.json", dict(evidence, source_sha256=digest))
        for filename, data, fields in [
            ("episodes.csv", rows, ["scene_id", "episode_id", "repeat", "instruction", "execution_status", "success", "spl", "oracle_success", "distance_to_goal", "total_steps", "api_failures"]),
            ("steps.csv", step_rows, ["scene_id", "episode_id", "repeat", "step", "action", "action_source", "call_id", "execution_status", "distance_to_goal", "position"])]:
            with (staging / filename).open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(data)
        # A live/resumed run must never produce a snapshot combining two source states.
        if fingerprint(run) != sources:
            raise RuntimeError("Source changed during export; retry after the run stops")
        if assets is not None:
            assets.close()
            assets = None
        staging.rename(destination)
        return destination
    finally:
        if assets is not None:
            assets.close()
        if staging.exists():
            shutil.rmtree(staging)


def update_catalog(output=None):
    output = Path(output or ROOT / "reports").resolve()
    output.mkdir(parents=True, exist_ok=True)
    items = []
    for path in sorted((output / "runs").glob("*/*/*/report.json")):
        report = read_json(path)
        items.append({k: report.get(k) for k in ("topic", "run_id", "timestamp", "model", "split", "revision", "summary", "generated_at", "episodes", "description")})
        items[-1]["url"] = str(path.parent.relative_to(output)) + "/index.html"
    write_json(output / "catalog.json", items)
    for source, name in (("library.html", "index.html"), ("library.js", "library.js"), ("style.css", "style.css")):
        shutil.copyfile(STATIC / source, output / name)
    return output / "index.html"
