"""Navmesh free-space ground truth by actually executing turns + forwards."""
from __future__ import annotations

from typing import Dict, List

import numpy as np

import render

MOVE_FORWARD = 1
TURN_LEFT = 2
TURN_RIGHT = 3

MAX_FORWARD_STEPS = 12  # 3.0 m at 0.25 m
MIN_STEP_M = 0.15


def _snapshot(env):
    st = env.sim.get_agent_state()
    return st.position, st.rotation


def _restore(env, position, rotation):
    env.sim.set_agent_state(position, rotation)


def free_distance_at_angle(env, angle_deg: float) -> float:
    """Turn to angle (positive=left), walk until blocked, restore pose. Returns meters."""
    pos0, rot0 = _snapshot(env)
    turns = int(round(abs(angle_deg) / 15.0))
    action = TURN_LEFT if angle_deg > 0 else TURN_RIGHT
    for _ in range(turns):
        env.sim.step(action)

    total = 0.0
    for _ in range(MAX_FORWARD_STEPS):
        p0 = np.array(env.sim.get_agent_state().position, dtype=np.float64)
        env.sim.step(MOVE_FORWARD)
        p1 = np.array(env.sim.get_agent_state().position, dtype=np.float64)
        d = float(np.linalg.norm(p1 - p0))
        if d < MIN_STEP_M:
            break
        total += d
    _restore(env, pos0, rot0)
    return total


def measure_truth(env) -> Dict:
    """Measure free_m at each angle from the current pose (pose restored after)."""
    free_m: Dict[str, float] = {}
    for a in render.ANGLES_DEG:
        free_m[str(int(a))] = round(free_distance_at_angle(env, float(a)), 4)
    forward = free_m["0"]
    open_angles: List[int] = [
        int(a) for a in render.ANGLES_DEG if free_m[str(int(a))] >= render.OPENING_M
    ]
    return {
        "forward_free_m": forward,
        "free_m": free_m,
        "forward_ok_0_5m": forward >= render.FORWARD_OK_M,
        "open_angles": open_angles,
        "angles_deg": list(render.ANGLES_DEG),
        "opening_threshold_m": render.OPENING_M,
        "forward_ok_threshold_m": render.FORWARD_OK_M,
    }
