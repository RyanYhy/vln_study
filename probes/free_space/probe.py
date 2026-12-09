"""Call qwen3-vl-plus on five free-space presentations for selected steps."""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import requests
from PIL import Image

PROBE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PROBE_DIR.parents[1]
sys.path.insert(0, str(PROBE_DIR))
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import render
import restore
import truth as truth_mod
from api.dotenv_util import load_project_env

VARIANTS = ("rgb", "rgb_text", "rgb_map", "rgb_depth", "rgb_map_text")

QUESTION_BASE = (
    "You are standing in an indoor scene. Image 1 is your front view (120° wide). "
    "{extra}"
    "Answer only JSON:\n"
    '{{"forward_0_5m": "free" or "blocked", '
    '"open_directions": [angles in degrees among -60,-45,-30,-15,0,15,30,45,60 '
    "that you can walk at least 1 m; positive is left], "
    '"reason": "one sentence"}}'
)


def _b64_jpeg(rgb: np.ndarray, quality: int = 85) -> str:
    image = Image.fromarray(rgb.astype(np.uint8)).convert("RGB")
    buf = io.BytesIO()
    image.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def _content_parts(text: str, images: List[np.ndarray]) -> List[Dict[str, Any]]:
    parts: List[Dict[str, Any]] = [{"type": "text", "text": text}]
    for im in images:
        parts.append({
            "type": "image_url",
            "image_url": {"url": f"data:image/jpeg;base64,{_b64_jpeg(im)}"},
        })
    return parts


def build_variant_payload(variant: str, rgb: np.ndarray, depth: np.ndarray, sensor_info: Dict):
    grid = render.project(
        depth,
        hfov_deg=float(sensor_info["hfov_deg"]),
        camera_height_m=float(sensor_info["camera_height_m"]),
        max_depth_m=float(sensor_info.get("max_depth_m", 10.0)),
    )
    text_line = render.summary_text(grid)
    map_img = render.render_map(grid)
    depth_img = render.render_depth(depth, max_depth_m=float(sensor_info.get("max_depth_m", 10.0)))

    images = [rgb]
    extra = ""
    if variant == "rgb":
        extra = ""
    elif variant == "rgb_text":
        extra = f"Depth summary: {text_line} "
    elif variant == "rgb_map":
        images.append(map_img)
        extra = (
            "Image 2 is a depth free-space map: body at bottom center, facing up. "
            "Grey is walkable floor, dark is obstacle, blank is not seen. "
        )
    elif variant == "rgb_depth":
        images.append(depth_img)
        extra = (
            "Image 2 is a colorized depth image of the same view (near=warm, far=cold). "
        )
    elif variant == "rgb_map_text":
        images.append(map_img)
        extra = (
            "Image 2 is a depth free-space map: body at bottom center, facing up. "
            "Grey is walkable floor, dark is obstacle, blank is not seen. "
            f"Depth summary: {text_line} "
        )
    else:
        raise ValueError(variant)

    question = QUESTION_BASE.format(extra=extra)
    return {
        "question": question,
        "images": images,
        "grid_meta": {
            "free_ahead_m": render.free_ahead(grid),
            "openings": render.openings(grid),
            "summary_text": text_line,
            "depth_forward_ok": render.depth_forward_ok(grid),
        },
        "map_img": map_img,
        "depth_img": depth_img,
        "text_line": text_line,
    }


def call_model(
    api_url: str,
    api_key: str,
    model: str,
    question: str,
    images: List[np.ndarray],
    timeout: int = 120,
    retry: int = 2,
) -> Dict[str, Any]:
    payload = {
        "model": model,
        "messages": [{
            "role": "user",
            "content": _content_parts(question, images),
        }],
        "temperature": 0,
        "max_tokens": 512,
        "enable_thinking": False,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    last_err = None
    for attempt in range(retry + 1):
        try:
            resp = requests.post(api_url, headers=headers, json=payload, timeout=timeout)
            if not resp.ok:
                print(f"[probe] HTTP {resp.status_code}: {resp.text[:400]}", flush=True)
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            return {"text": text, "raw": data, "error": None}
        except Exception as e:
            last_err = e
            print(f"[probe] attempt {attempt} failed: {e}", flush=True)
            time.sleep(1.0)
    return {"text": "", "raw": {"error": str(last_err)}, "error": str(last_err)}


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _save_png(path: Path, arr: np.ndarray):
    Image.fromarray(arr.astype(np.uint8)).save(path)


def ensure_step_assets(
    env,
    step_entry: Dict[str, Any],
    out_step: Path,
    sensor_info: Dict[str, Any],
) -> Dict[str, Any]:
    out_step.mkdir(parents=True, exist_ok=True)
    truth_path = out_step / "truth.json"
    rgb_path = out_step / "rgb.png"
    depth_path = out_step / "depth.npy"

    if rgb_path.exists() and depth_path.exists() and truth_path.exists():
        with open(truth_path, encoding="utf-8") as f:
            t = json.load(f)
        depth = np.load(depth_path)
        rgb = np.array(Image.open(rgb_path).convert("RGB"))
        return {"rgb": rgb, "depth": depth, "truth": t}

    step_dir = Path(step_entry["step_dir"])
    restored = restore.restore_step(env, step_dir)
    t = truth_mod.measure_truth(env)
    restore.set_pose(env, restored["position"], restored["rotation_wxyz"])
    rgb, depth = restored["rgb"], restored["depth"]

    _save_png(rgb_path, rgb)
    np.save(depth_path, depth)
    with open(truth_path, "w", encoding="utf-8") as f:
        json.dump(t, f, ensure_ascii=False, indent=2)
    with open(out_step / "sensors.json", "w", encoding="utf-8") as f:
        json.dump(sensor_info, f, ensure_ascii=False, indent=2)
    with open(out_step / "meta_step.json", "w", encoding="utf-8") as f:
        json.dump({
            "episode": step_entry["episode"],
            "scene": step_entry["scene"],
            "step": step_entry["step"],
            "source_step_dir": step_entry["step_dir"],
            "rgb_mae": restored["mae"],
            "pick_reason": step_entry.get("pick_reason"),
        }, f, ensure_ascii=False, indent=2)

    # also save presentation images once
    grid = render.project(
        depth,
        hfov_deg=float(sensor_info["hfov_deg"]),
        camera_height_m=float(sensor_info["camera_height_m"]),
        max_depth_m=float(sensor_info.get("max_depth_m", 10.0)),
    )
    _save_png(out_step / "map.png", render.render_map(grid))
    _save_png(out_step / "depth_color.png", render.render_depth(depth))
    with open(out_step / "summary_text.txt", "w", encoding="utf-8") as f:
        f.write(render.summary_text(grid) + "\n")
    return {"rgb": rgb, "depth": depth, "truth": t}


def run_probe(
    steps_path: Path,
    variants: List[str],
    tag: str,
    run_dir: Optional[Path] = None,
):
    load_project_env()
    api_url = os.environ.get("API_URL", "")
    api_key = os.environ.get("API_KEY", "")
    model = os.environ.get("API_MODEL", "qwen3-vl-plus")
    if not api_url:
        raise SystemExit("API_URL missing in vln/.env")

    with open(steps_path, encoding="utf-8") as f:
        steps_doc = json.load(f)

    if run_dir is None:
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        run_dir = PROBE_DIR / "results" / f"{stamp}_{tag}"
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    meta_path = run_dir / "meta.json"
    if not meta_path.exists():
        meta = {
            "tag": tag,
            "model": model,
            "api_url": api_url,
            "command": " ".join(sys.argv),
            "steps_json": str(steps_path),
            "steps_sha256": _file_sha256(steps_path),
            "variants": variants,
            "created": datetime.now().isoformat(),
            "sensor_notes": {
                "depth_wide_hfov": 120,
                "depth_unit": "meters (normalize_depth=False)",
                "camera_height_m": 1.25,
            },
        }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

    # Group by episode
    by_ep: Dict[int, List[Dict]] = {}
    for s in steps_doc["steps"]:
        by_ep.setdefault(int(s["episode"]), []).append(s)

    for eid, group in by_ep.items():
        scene = group[0]["scene"]
        print(f"[probe] episode {eid} ({len(group)} steps)", flush=True)
        env, sensor_info = restore.make_env()
        try:
            restore.select_episode(env, eid, scene_hint=scene)
            for step_entry in group:
                step_id = f"{scene}_{eid}_step{int(step_entry['step']):03d}"
                out_step = run_dir / "steps" / step_id
                assets = ensure_step_assets(env, step_entry, out_step, sensor_info)
                rgb, depth = assets["rgb"], assets["depth"]

                for variant in variants:
                    vdir = out_step / f"variant_{variant}"
                    vdir.mkdir(parents=True, exist_ok=True)
                    resp_path = vdir / "response.json"
                    if resp_path.exists():
                        print(f"  skip {step_id}/{variant}", flush=True)
                        continue
                    built = build_variant_payload(variant, rgb, depth, sensor_info)
                    req = {
                        "variant": variant,
                        "model": model,
                        "question": built["question"],
                        "n_images": len(built["images"]),
                        "grid_meta": built["grid_meta"],
                    }
                    with open(vdir / "request.json", "w", encoding="utf-8") as f:
                        json.dump(req, f, ensure_ascii=False, indent=2)
                    # save attached images for inspection
                    for i, im in enumerate(built["images"]):
                        _save_png(vdir / f"image_{i+1}.png", im)

                    print(f"  call {step_id}/{variant} ...", flush=True)
                    result = call_model(api_url, api_key, model, built["question"], built["images"])
                    with open(resp_path, "w", encoding="utf-8") as f:
                        json.dump(result, f, ensure_ascii=False, indent=2)
                    if result.get("error"):
                        print(f"  ERROR {step_id}/{variant}: {result['error']}", flush=True)
        finally:
            env.close()

    print(f"[probe] done → {run_dir}", flush=True)
    return run_dir


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=Path, default=PROBE_DIR / "steps.json")
    ap.add_argument("--variants", type=str, default=",".join(VARIANTS))
    ap.add_argument("--tag", type=str, required=True)
    ap.add_argument("--run_dir", type=Path, default=None, help="resume into this dir")
    args = ap.parse_args()
    os.chdir(PROJECT_ROOT)
    variants = [v.strip() for v in args.variants.split(",") if v.strip()]
    for v in variants:
        if v not in VARIANTS:
            raise SystemExit(f"unknown variant {v}")
    run_probe(args.steps, variants, args.tag, args.run_dir)


if __name__ == "__main__":
    main()
