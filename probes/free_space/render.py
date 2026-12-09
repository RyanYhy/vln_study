"""Depth free-space projection, text summary, and presentation images.

Pure numpy / Pillow. No Habitat dependency.
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw

# Grid: 0.25 m cells, 4 m forward, 2 m each side → 16 x 16
CELL_M = 0.25
FORWARD_M = 4.0
SIDE_M = 2.0
GRID_H = int(FORWARD_M / CELL_M)  # 16, rows: near (0) → far
GRID_W = int(2 * SIDE_M / CELL_M)  # 16, cols: left → right
GROUND_BAND_M = 0.10
OBSTACLE_Z_MIN = 0.10
OBSTACLE_Z_MAX = 1.50
BODY_HALF_WIDTH_M = 0.15
MAX_RANGE_M = 10.0

# Angles: positive = left (same sign as TURN_LEFT)
ANGLES_DEG = (-60, -45, -30, -15, 0, 15, 30, 45, 60)
FORWARD_OK_M = 0.5
OPENING_M = 1.0

UNKNOWN = 0
FREE = 1
OBSTACLE = 2

# Match floor_map.py palette
LOW = np.array([205, 212, 207], dtype=np.uint8)
WALL = np.array([57, 72, 68], dtype=np.uint8)
PAPER = np.array([250, 248, 241], dtype=np.uint8)


def _as_hw(depth: np.ndarray) -> np.ndarray:
    d = np.asarray(depth, dtype=np.float32)
    if d.ndim == 3:
        d = d[..., 0]
    return d


def _cell(forward: float, left: float):
    if forward < 0 or forward >= FORWARD_M or abs(left) >= SIDE_M:
        return None
    r = int(forward / CELL_M)
    c = int((SIDE_M - left) / CELL_M)
    if r < 0 or r >= GRID_H or c < 0 or c >= GRID_W:
        return None
    return r, c


def _carve_ray(grid: np.ndarray, forward: float, left: float, hit_obstacle: bool):
    """Mark cells from agent to the hit: free along the way; obstacle at hit if any."""
    dist = math.hypot(forward, left)
    if dist < 1e-6:
        return
    n_steps = max(1, int(dist / (CELL_M * 0.5)))
    last = None
    for i in range(1, n_steps + 1):
        t = i / n_steps
        cell = _cell(forward * t, left * t)
        if cell is None:
            break
        last = cell
        r, c = cell
        if hit_obstacle and i == n_steps:
            grid[r, c] = OBSTACLE
        elif grid[r, c] != OBSTACLE:
            grid[r, c] = FREE
    if hit_obstacle and last is not None:
        grid[last] = OBSTACLE


def project(
    depth: np.ndarray,
    hfov_deg: float,
    camera_height_m: float,
    max_depth_m: float = MAX_RANGE_M,
) -> np.ndarray:
    """Project depth into a top-down free/obstacle/unknown grid.

    Each depth pixel carves a ray from the agent to the hit: ground fills free
    up to the hit; obstacle fills free up to just before and marks the hit cell.
    Unknown = never carved. Grid row 0 is nearest; col 0 is left (+angle).
    """
    depth_hw = _as_hw(depth)
    h, w = depth_hw.shape
    fx = (w / 2.0) / math.tan(math.radians(hfov_deg) / 2.0)
    fy = fx
    cx = (w - 1) / 2.0
    cy = (h - 1) / 2.0

    grid = np.full((GRID_H, GRID_W), UNKNOWN, dtype=np.uint8)

    # Subsample for speed; still dense enough for 0.25 m cells
    v_step = max(1, h // 160)
    u_step = max(1, w // 160)
    for v in range(0, h, v_step):
        for u in range(0, w, u_step):
            z = float(depth_hw[v, u])
            if z <= 1e-4 or z >= max_depth_m - 1e-3:
                continue
            x_cam = (u - cx) * z / fx
            y_cam = (v - cy) * z / fy
            # Habitat/OpenCV: +X right, +Y up in cam after flipping image-y
            forward = z
            left = -x_cam
            height_world = camera_height_m + (-y_cam)
            if forward < 0 or forward >= FORWARD_M or abs(left) >= SIDE_M:
                continue
            if abs(height_world) <= GROUND_BAND_M:
                _carve_ray(grid, forward, left, hit_obstacle=False)
            elif OBSTACLE_Z_MIN <= height_world <= OBSTACLE_Z_MAX:
                _carve_ray(grid, forward, left, hit_obstacle=True)
    return grid


def _ray_free_m(grid: np.ndarray, angle_deg: float) -> float:
    """Walk along a ray from the agent; stop at obstacle / unknown / edge.

    Distance is meters of consecutive FREE cells along the ray, clipped by
    first non-free cell. Body half-width clears a corridor of FREE cells.
    """
    rad = math.radians(angle_deg)
    # +angle = left; forward along +row, left along -col in our indexing? 
    # row grows forward; col grows rightward (left decreases)
    # direction in (forward, left): (cos(rad)? wait)
    # angle 0 = forward; + = left → (forward, left) = (cos θ, sin θ) with θ in rad
    df = math.cos(rad)
    dl = math.sin(rad)

    free_m = 0.0
    step = CELL_M * 0.5
    t = step
    while t <= FORWARD_M + 1e-6:
        f = t * df
        l = t * dl
        if f < 0 or f >= FORWARD_M or abs(l) >= SIDE_M:
            break
        r = int(f / CELL_M)
        c = int((SIDE_M - l) / CELL_M)
        if r < 0 or r >= GRID_H or c < 0 or c >= GRID_W:
            break
        # corridor: check body half-width perpendicular to ray
        # perpendicular in (f,l) is (-dl, df) or (dl, -df)
        blocked = False
        for side in (-1.0, 0.0, 1.0):
            lf = l + side * BODY_HALF_WIDTH_M * df
            ff = f - side * BODY_HALF_WIDTH_M * dl
            if ff < 0 or ff >= FORWARD_M or abs(lf) >= SIDE_M:
                continue
            rr = int(ff / CELL_M)
            cc = int((SIDE_M - lf) / CELL_M)
            if rr < 0 or rr >= GRID_H or cc < 0 or cc >= GRID_W:
                blocked = True
                break
            cell = int(grid[rr, cc])
            if cell != FREE:
                blocked = True
                break
        if blocked:
            break
        free_m = t
        t += step
    return float(free_m)


def free_ahead(grid: np.ndarray) -> float:
    return _ray_free_m(grid, 0.0)


def openings(grid: np.ndarray, min_m: float = OPENING_M) -> List[int]:
    out = []
    for a in ANGLES_DEG:
        if _ray_free_m(grid, float(a)) >= min_m:
            out.append(int(a))
    return out


def angle_free_map(grid: np.ndarray) -> Dict[int, float]:
    return {int(a): _ray_free_m(grid, float(a)) for a in ANGLES_DEG}


def summary_text(grid: np.ndarray) -> str:
    ahead = free_ahead(grid)
    # What comes after clear stretch along forward ray
    after = "unknown"
    # peek one cell beyond
    r = int(ahead / CELL_M)
    if ahead >= FORWARD_M - 1e-6:
        after = "map edge"
    elif r < GRID_H:
        c = GRID_W // 2
        # sample a few cells around center at the stop
        cell = int(grid[min(r, GRID_H - 1), c])
        after = {FREE: "free", OBSTACLE: "obstacle", UNKNOWN: "unknown"}.get(cell, "unknown")

    opens = []
    for a in ANGLES_DEG:
        if a == 0:
            continue
        m = _ray_free_m(grid, float(a))
        if m >= OPENING_M:
            side = "left" if a > 0 else "right"
            opens.append(f"{abs(a)}° {side} {m:.2f} m".replace(".00", ""))
    open_str = ", ".join(opens) if opens else "none"
    return (
        f"Depth free space: {ahead:.2f} m clear straight ahead, then {after}. "
        f"Openings: {open_str}."
    )


def render_map(grid: np.ndarray, size: int = 256) -> np.ndarray:
    """Top-down map: agent at bottom center facing up."""
    h, w = grid.shape
    img = np.tile(PAPER, (h, w, 1))
    img[grid == FREE] = LOW
    img[grid == OBSTACLE] = WALL
    # flip so near (row 0) is at bottom
    img = np.flipud(img)
    pil = Image.fromarray(img, mode="RGB").resize((size, size), Image.NEAREST)
    draw = ImageDraw.Draw(pil)
    cx, cy = size // 2, size - 6
    draw.polygon([(cx, cy - 10), (cx - 6, cy + 2), (cx + 6, cy + 2)], fill=(37, 99, 235))
    return np.asarray(pil, dtype=np.uint8)


def render_depth(depth: np.ndarray, max_depth_m: float = MAX_RANGE_M) -> np.ndarray:
    """Colorize depth: near=warm, far=cold. Append a small legend strip."""
    d = _as_hw(depth).copy()
    valid = (d > 1e-4) & (d < max_depth_m - 1e-3)
    norm = np.zeros_like(d, dtype=np.float32)
    norm[valid] = np.clip(d[valid] / max_depth_m, 0.0, 1.0)
    # warm (near) → cold (far): red → blue
    rgb = np.zeros(d.shape + (3,), dtype=np.uint8)
    rgb[..., 0] = (255 * (1.0 - norm)).astype(np.uint8)  # R high when near
    rgb[..., 1] = (80 * (1.0 - np.abs(norm - 0.5) * 2)).astype(np.uint8)
    rgb[..., 2] = (255 * norm).astype(np.uint8)
    rgb[~valid] = PAPER
    pil = Image.fromarray(rgb, mode="RGB")
    # legend bar at bottom
    bar_h = 28
    canvas = Image.new("RGB", (pil.width, pil.height + bar_h), tuple(PAPER.tolist()))
    canvas.paste(pil, (0, 0))
    draw = ImageDraw.Draw(canvas)
    for x in range(pil.width):
        t = x / max(pil.width - 1, 1)
        color = (
            int(255 * (1.0 - t)),
            int(80 * (1.0 - abs(t - 0.5) * 2)),
            int(255 * t),
        )
        draw.line([(x, pil.height + 4), (x, pil.height + bar_h - 10)], fill=color)
    draw.text((4, pil.height + bar_h - 12), "near", fill=(40, 40, 40))
    draw.text((pil.width - 40, pil.height + bar_h - 12), "far", fill=(40, 40, 40))
    draw.text((pil.width // 2 - 30, pil.height + bar_h - 12), "depth (m)", fill=(40, 40, 40))
    return np.asarray(canvas, dtype=np.uint8)


def depth_forward_ok(grid: np.ndarray) -> bool:
    return free_ahead(grid) >= FORWARD_OK_M
