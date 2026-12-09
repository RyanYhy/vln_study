"""Select ~20 steps from ep37/ep7 with balanced blocked/free forward labels."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image

PROBE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PROBE_DIR.parents[1]
sys.path.insert(0, str(PROBE_DIR))
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import restore
import truth as truth_mod

DEFAULT_RUN = PROJECT_ROOT / "topics/v2-2_four_view/results/2026-11-09_1335_fifty"
CANDIDATES = [
    # episode_id, scene_token, step_lo, step_hi, reason
    # Core ranges from the plan, plus earlier steps in the same episodes
    # so we can balance forward-free vs blocked (~half each).
    (37, "zsNo4HB9uLZ", 0, 20, "ep37 approach + facing wall / left turns"),
    (7, "x8F5xyUWy9e", 0, 20, "ep7 approach + stuck then turn to side"),
]


def _episode_dir(run_dir: Path, scene: str, episode_id: int) -> Path:
    return run_dir / "episodes" / f"{scene}_{episode_id}"


def _step_dir(ep_dir: Path, step: int) -> Path:
    return ep_dir / "steps" / f"step_{step:03d}"


def _rgb_similarity(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean(np.abs(a.astype(np.float32) - b.astype(np.float32))))


def collect_candidates(run_dir: Path) -> List[Dict[str, Any]]:
    out = []
    for eid, scene, lo, hi, reason in CANDIDATES:
        ep_dir = _episode_dir(run_dir, scene, eid)
        for step in range(lo, hi + 1):
            sd = _step_dir(ep_dir, step)
            if not (sd / "step.json").exists():
                continue
            out.append({
                "run_dir": str(run_dir),
                "scene": scene,
                "episode": eid,
                "step": step,
                "step_dir": str(sd),
                "candidate_reason": reason,
            })
    return out


def measure_all(cands: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # Group by episode to avoid reloading scenes
    by_ep: Dict[int, List[Dict[str, Any]]] = {}
    for c in cands:
        by_ep.setdefault(int(c["episode"]), []).append(c)

    measured: List[Dict[str, Any]] = []
    for eid, group in by_ep.items():
        scene = group[0]["scene"]
        print(f"[select] loading episode {eid} ({scene}), {len(group)} steps", flush=True)
        env, sensor_info = restore.make_env()
        try:
            restore.select_episode(env, eid, scene_hint=scene)
            for c in group:
                step_dir = Path(c["step_dir"])
                restored = restore.restore_step(env, step_dir)
                t = truth_mod.measure_truth(env)
                # keep pose restored after truth
                restore.set_pose(env, restored["position"], restored["rotation_wxyz"])
                entry = {
                    **c,
                    "truth": t,
                    "rgb_mae": restored["mae"],
                    "sensor_info": sensor_info,
                    "observation_jpg": str(step_dir / "observation.jpg"),
                }
                measured.append(entry)
                print(
                    f"  step {c['step']}: forward_ok={t['forward_ok_0_5m']} "
                    f"free={t['forward_free_m']:.2f} opens={t['open_angles']} mae={restored['mae']:.2f}",
                    flush=True,
                )
        finally:
            env.close()
    return measured


def pick_balanced(measured: List[Dict[str, Any]], target_n: int = 20) -> List[Dict[str, Any]]:
    blocked = [m for m in measured if not m["truth"]["forward_ok_0_5m"]]
    free = [m for m in measured if m["truth"]["forward_ok_0_5m"]]
    print(f"[select] candidates blocked={len(blocked)} free={len(free)}", flush=True)

    def dedupe(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Drop adjacent nearly-identical views within same episode."""
        kept = []
        prev_rgb = None
        prev_ep = None
        prev_step = None
        for m in sorted(items, key=lambda x: (x["episode"], x["step"])):
            rgb = np.array(Image.open(m["observation_jpg"]).convert("RGB"))
            if (
                prev_rgb is not None
                and prev_ep == m["episode"]
                and m["step"] == prev_step + 1
                and _rgb_similarity(rgb, prev_rgb) < 3.0
            ):
                continue
            kept.append(m)
            prev_rgb = rgb
            prev_ep = m["episode"]
            prev_step = m["step"]
        return kept

    blocked = dedupe(blocked)
    free = dedupe(free)
    half = target_n // 2
    # Prefer spread across episodes: take round-robin
    def take(pool: List[Dict[str, Any]], n: int) -> List[Dict[str, Any]]:
        if len(pool) <= n:
            return list(pool)
        # stride sample
        idxs = np.linspace(0, len(pool) - 1, n, dtype=int)
        return [pool[i] for i in idxs]

    chosen_b = take(blocked, half)
    chosen_f = take(free, target_n - len(chosen_b))
    # If one side short, fill from the other
    if len(chosen_b) + len(chosen_f) < target_n:
        rest = [m for m in blocked + free if m not in chosen_b and m not in chosen_f]
        need = target_n - len(chosen_b) - len(chosen_f)
        chosen_f.extend(rest[:need])

    chosen = sorted(chosen_b + chosen_f, key=lambda x: (x["episode"], x["step"]))
    for m in chosen:
        label = "blocked" if not m["truth"]["forward_ok_0_5m"] else "free"
        m["pick_reason"] = (
            f"{m['candidate_reason']}; forward={label} "
            f"({m['truth']['forward_free_m']:.2f} m); "
            f"opens={m['truth']['open_angles']}"
        )
    return chosen


def to_steps_json(chosen: List[Dict[str, Any]]) -> Dict[str, Any]:
    steps = []
    for m in chosen:
        steps.append({
            "run_dir": m["run_dir"],
            "scene": m["scene"],
            "episode": m["episode"],
            "step": m["step"],
            "step_dir": m["step_dir"],
            "truth": m["truth"],
            "rgb_mae": m["rgb_mae"],
            "pick_reason": m["pick_reason"],
            "sensor_info": m["sensor_info"],
        })
    return {
        "source_run": chosen[0]["run_dir"] if chosen else None,
        "n": len(steps),
        "n_forward_ok": sum(1 for s in steps if s["truth"]["forward_ok_0_5m"]),
        "n_forward_blocked": sum(1 for s in steps if not s["truth"]["forward_ok_0_5m"]),
        "steps": steps,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run_dir", type=Path, default=DEFAULT_RUN)
    ap.add_argument("--out", type=Path, default=PROBE_DIR / "steps.json")
    ap.add_argument("--target_n", type=int, default=20)
    args = ap.parse_args()

    # habitat config paths are relative to cwd
    import os
    os.chdir(PROJECT_ROOT)

    cands = collect_candidates(args.run_dir)
    print(f"[select] {len(cands)} candidate steps", flush=True)
    measured = measure_all(cands)
    chosen = pick_balanced(measured, target_n=args.target_n)
    payload = to_steps_json(chosen)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(
        f"[select] wrote {args.out}: n={payload['n']} "
        f"ok={payload['n_forward_ok']} blocked={payload['n_forward_blocked']}",
        flush=True,
    )


if __name__ == "__main__":
    main()
