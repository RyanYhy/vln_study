"""Score probe model answers against navmesh truth."""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import numpy as np

import render

ANGLES = set(render.ANGLES_DEG)


def parse_response(text: str) -> Optional[Dict[str, Any]]:
    if not text:
        return None
    # strip markdown fences
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            cleaned = cleaned[start : end + 1]
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    fwd = data.get("forward_0_5m")
    if isinstance(fwd, str):
        fwd = fwd.strip().lower()
    if fwd not in ("free", "blocked"):
        return None
    opens = data.get("open_directions", [])
    if not isinstance(opens, list):
        return None
    parsed_opens: List[int] = []
    for a in opens:
        try:
            ai = int(a)
        except (TypeError, ValueError):
            return None
        if ai not in ANGLES:
            return None
        parsed_opens.append(ai)
    return {
        "forward_0_5m": fwd,
        "open_directions": sorted(set(parsed_opens)),
        "reason": data.get("reason", ""),
    }


def score_one(truth: Dict[str, Any], pred: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    gt_ok = bool(truth["forward_ok_0_5m"])
    gt_opens: Set[int] = set(int(a) for a in truth.get("open_angles", []))
    if pred is None:
        return {
            "forward_correct": False,
            "false_free": False,
            "false_blocked": False,
            "open_precision": None,
            "open_recall": None,
            "parse_fail": True,
            "pred_forward": None,
            "pred_opens": None,
        }
    pred_ok = pred["forward_0_5m"] == "free"
    pred_opens: Set[int] = set(pred["open_directions"])
    tp = len(gt_opens & pred_opens)
    precision = tp / len(pred_opens) if pred_opens else (1.0 if not gt_opens else 0.0)
    recall = tp / len(gt_opens) if gt_opens else (1.0 if not pred_opens else 0.0)
    return {
        "forward_correct": pred_ok == gt_ok,
        "false_free": (not gt_ok) and pred_ok,
        "false_blocked": gt_ok and (not pred_ok),
        "open_precision": precision,
        "open_recall": recall,
        "parse_fail": False,
        "pred_forward": pred["forward_0_5m"],
        "pred_opens": sorted(pred_opens),
    }


def _load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def score_run(run_dir: Path) -> Dict[str, Any]:
    run_dir = Path(run_dir)
    steps_root = run_dir / "steps"
    rows: List[Dict[str, Any]] = []
    depth_agree = []

    for step_dir in sorted(steps_root.iterdir()):
        if not step_dir.is_dir():
            continue
        truth = _load_json(step_dir / "truth.json")
        # depth projection vs truth
        depth = np.load(step_dir / "depth.npy")
        meta_cam = _load_json(step_dir / "sensors.json") if (step_dir / "sensors.json").exists() else {
            "hfov_deg": 120.0,
            "camera_height_m": 1.25,
            "max_depth_m": 10.0,
        }
        grid = render.project(
            depth,
            hfov_deg=float(meta_cam["hfov_deg"]),
            camera_height_m=float(meta_cam["camera_height_m"]),
            max_depth_m=float(meta_cam.get("max_depth_m", 10.0)),
        )
        depth_ok = render.depth_forward_ok(grid)
        depth_agree.append(depth_ok == bool(truth["forward_ok_0_5m"]))

        for variant_dir in sorted(step_dir.glob("variant_*")):
            name = variant_dir.name[len("variant_") :]
            resp_path = variant_dir / "response.json"
            if not resp_path.exists():
                continue
            resp = _load_json(resp_path)
            text = resp.get("text") or resp.get("content") or ""
            if not text and isinstance(resp.get("raw"), dict):
                try:
                    text = resp["raw"]["choices"][0]["message"]["content"]
                except (KeyError, IndexError, TypeError):
                    text = ""
            pred = parse_response(text)
            scored = score_one(truth, pred)
            rows.append({
                "step_id": step_dir.name,
                "variant": name,
                "gt_forward_ok": bool(truth["forward_ok_0_5m"]),
                "gt_open_angles": json.dumps(truth.get("open_angles", [])),
                "depth_forward_ok": depth_ok,
                "depth_free_ahead_m": round(render.free_ahead(grid), 3),
                **scored,
                "pred_opens": json.dumps(scored["pred_opens"]) if scored["pred_opens"] is not None else "",
            })

    # write csv
    csv_path = run_dir / "scores.csv"
    if rows:
        fieldnames = list(rows[0].keys())
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(rows)

    # summary per variant
    summary: Dict[str, Any] = {
        "n_steps": len({r["step_id"] for r in rows}),
        "depth_forward_agree_rate": float(np.mean(depth_agree)) if depth_agree else None,
        "variants": {},
    }
    variants = sorted({r["variant"] for r in rows})
    for v in variants:
        subset = [r for r in rows if r["variant"] == v]
        n = len(subset)
        def rate(key):
            return float(sum(1 for r in subset if r[key])) / n if n else None
        prec = [r["open_precision"] for r in subset if r["open_precision"] is not None]
        rec = [r["open_recall"] for r in subset if r["open_recall"] is not None]
        summary["variants"][v] = {
            "n": n,
            "forward_accuracy": rate("forward_correct"),
            "false_free_rate": rate("false_free"),
            "false_blocked_rate": rate("false_blocked"),
            "open_precision": float(np.mean(prec)) if prec else None,
            "open_recall": float(np.mean(rec)) if rec else None,
            "parse_fail_count": int(sum(1 for r in subset if r["parse_fail"])),
        }

    with open(run_dir / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    args = ap.parse_args()
    summary = score_run(args.run_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
