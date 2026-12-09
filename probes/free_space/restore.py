"""Restore Habitat pose from a saved step.json and re-render RGB + depth_wide."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

RGB_MAE_LIMIT = 8.0
DEPTH_UUID = "depth_wide"
DEFAULT_CONFIG = "config/vln_r2r.yaml"


def attach_depth_wide(config) -> Dict[str, Any]:
    """Add depth_wide: same pose as rgb, hfov 120, meters (not normalized)."""
    from omegaconf import OmegaConf
    from habitat.config import read_write

    with read_write(config):
        sensors = config.habitat.simulator.agents.main_agent.sim_sensors
        rgb = sensors.rgb_sensor
        info = {
            "hfov_deg": float(rgb.hfov),
            "camera_height_m": float(rgb.position[1]),
            "max_depth_m": 10.0,
            "normalize_depth": False,
            "position": list(rgb.position),
            "orientation": list(rgb.orientation),
        }
        if DEPTH_UUID in sensors:
            return info
        base = OmegaConf.to_container(sensors.depth_sensor, resolve=True)
        node = OmegaConf.create(base)
        OmegaConf.set_struct(node, False)
        node.uuid = DEPTH_UUID
        node.hfov = float(rgb.hfov)
        node.normalize_depth = False
        node.max_depth = 10.0
        node.min_depth = 0.0
        node.position = list(rgb.position)
        node.orientation = list(rgb.orientation)
        sensors[DEPTH_UUID] = node
        return info


def make_env(split: str = "val_unseen", config_path: str = DEFAULT_CONFIG):
    import habitat_extensions.measures  # noqa: F401
    import habitat
    from habitat import Env
    from habitat.config import read_write
    from habitat_baselines.config.default import get_config as get_habitat_config

    # habitat_baselines get_config resolves data paths relative to cwd
    cwd = Path.cwd()
    try:
        os.chdir(PROJECT_ROOT)
        config = get_habitat_config(config_path)
        with read_write(config):
            config.habitat.dataset.split = split
        sensor_info = attach_depth_wide(config)
        env = Env(config=config)
    finally:
        os.chdir(cwd)
    return env, sensor_info


def _quat_from_wxyz(wxyz):
    from habitat_sim.utils.common import quat_from_coeffs

    w, x, y, z = [float(v) for v in wxyz]
    return quat_from_coeffs([x, y, z, w])


def select_episode(env, episode_id: int, scene_hint: Optional[str] = None):
    eid = int(episode_id)
    matches = [e for e in env.episodes if int(e.episode_id) == eid]
    if scene_hint:
        hint = scene_hint.replace("\\", "/")
        narrowed = [e for e in matches if hint in e.scene_id.replace("\\", "/")]
        if narrowed:
            matches = narrowed
    if not matches:
        raise ValueError(f"episode_id={eid} not found")
    env.episodes = matches
    env.reset()
    return matches[0]


def set_pose(env, position, rotation_wxyz):
    q = _quat_from_wxyz(rotation_wxyz)
    env.sim.set_agent_state(position, q)


def get_rgb_depth(env) -> Tuple[np.ndarray, np.ndarray]:
    obs = env.sim.get_sensor_observations()
    rgb = np.array(obs["rgb"][..., :3], copy=True)
    depth = np.array(obs[DEPTH_UUID], copy=True)
    if depth.ndim == 2:
        depth = depth[..., None]
    return rgb, depth.astype(np.float32)


def rgb_mae(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean(np.abs(a.astype(np.float32) - b.astype(np.float32))))


def load_step_json(step_dir: Path) -> Dict[str, Any]:
    with open(step_dir / "step.json", encoding="utf-8") as f:
        return json.load(f)


def restore_step(
    env,
    step_dir: Path,
    observation_jpg: Optional[Path] = None,
    mae_limit: float = RGB_MAE_LIMIT,
) -> Dict[str, Any]:
    """Set pose from step.json before-state; return rgb, depth, mae."""
    step_dir = Path(step_dir)
    data = load_step_json(step_dir)
    before = data["before"]
    set_pose(env, before["position"], before["rotation_wxyz"])
    rgb, depth = get_rgb_depth(env)

    jpg = Path(observation_jpg) if observation_jpg else step_dir / "observation.jpg"
    mae = None
    if jpg.exists():
        orig = np.array(Image.open(jpg).convert("RGB"))
        if orig.shape != rgb.shape:
            raise ValueError(f"RGB shape mismatch: restored {rgb.shape} vs {orig.shape}")
        mae = rgb_mae(rgb, orig)
        if mae > mae_limit:
            raise RuntimeError(
                f"RGB MAE {mae:.3f} > {mae_limit} for {step_dir}; refusing to continue"
            )
    return {
        "rgb": rgb,
        "depth": depth,
        "mae": mae,
        "position": list(before["position"]),
        "rotation_wxyz": list(before["rotation_wxyz"]),
        "step": int(data["step"]),
    }
