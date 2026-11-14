"""Height-layered top-down maps for newly built reports.

At the start floor only that floor's walls and the connecting stairs are drawn.
As the agent changes height, the start floor blurs and the goal floor's walls
come in. The walked path is darker than the start-floor fill. Old report
snapshots are not rewritten.
"""
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
RESOLUTION = 1024
HEIGHT_GAP = 0.75
LOW = np.array([205, 212, 207], np.float32)
HIGH = np.array([158, 170, 163], np.float32)
WALL = (57, 72, 68, 255)
PAPER = (250, 248, 241, 255)
WALKED = (72, 104, 116, 255)
SHORTEST = (140, 167, 172, 255)
START = (37, 99, 235, 255)
GOAL_COLOR = (194, 65, 53, 255)
PAD = 16
MAX_BLUR = 8.0
FLOOR_LEFT = 0.18


def scene_glb(scene_id):
    path = ROOT / "data" / "scene_datasets" / "mp3d" / str(scene_id) / f"{scene_id}.glb"
    return path if path.is_file() else None


def _libraries():
    import habitat_sim
    from habitat.utils.visualizations.maps import get_topdown_map, to_grid
    from scipy import ndimage
    return habitat_sim, get_topdown_map, to_grid, ndimage


class SceneCache:
    def __init__(self):
        self._sims = {}

    def close(self):
        for sim in self._sims.values():
            sim.close()
        self._sims.clear()

    def pathfinder(self, glb):
        key = str(glb)
        if key not in self._sims:
            habitat_sim, _, _, _ = _libraries()
            config = habitat_sim.SimulatorConfiguration()
            config.scene_id = key
            config.enable_physics = False
            sim = habitat_sim.Simulator(habitat_sim.Configuration(
                config, [habitat_sim.agent.AgentConfiguration()]))
            settings = habitat_sim.NavMeshSettings()
            settings.set_defaults()
            settings.agent_radius = 0.1
            settings.agent_height = 1.5
            settings.agent_max_climb = 0.2
            if not sim.recompute_navmesh(sim.pathfinder, settings):
                sim.close()
                raise RuntimeError("navmesh was not rebuilt")
            self._sims[key] = sim
        return self._sims[key].pathfinder


def _floor_layer(grid, fill):
    rgba = np.zeros(grid.shape + (4,), np.uint8)
    rgba[grid == 1] = (*fill.astype(np.uint8), 255)
    rgba[grid == 2] = WALL
    return Image.fromarray(rgba, "RGBA")


def _stamp(base, layer, opacity, blur):
    if opacity <= 0.01:
        return
    image = layer
    if blur >= 0.35:
        image = image.filter(ImageFilter.GaussianBlur(radius=float(blur)))
    if opacity < 0.999:
        red, green, blue, alpha = image.split()
        alpha = alpha.point(lambda value, scale=opacity: int(value * scale))
        image = Image.merge("RGBA", (red, green, blue, alpha))
    base.alpha_composite(image)


def _square(image, row, col, color):
    r0, r1 = max(0, row - PAD), min(image.shape[0], row + PAD + 1)
    c0, c1 = max(0, col - PAD), min(image.shape[1], col + PAD + 1)
    if r0 < r1 and c0 < c1:
        image[r0:r1, c0:c1] = color


def _arrow(draw, col, row, angle):
    theta = math.pi / 2 - float(angle)
    cosine, sine = math.cos(theta), math.sin(theta)
    local = ((12, 0), (-5, 5), (-2, 1.4), (-8, 1.4), (-8, -1.4), (-2, -1.4), (-5, -5))
    points = [(col + x * cosine - y * sine, row + x * sine + y * cosine) for x, y in local]
    draw.polygon(points, fill=(224, 139, 35), outline=(255, 254, 250))


def _crop_box(mask):
    ys, xs = np.where(mask)
    if len(ys) == 0:
        return 0, mask.shape[0], 0, mask.shape[1]
    margin = 28
    y0, y1 = max(0, int(ys.min()) - margin), min(mask.shape[0], int(ys.max()) + margin)
    x0, x1 = max(0, int(xs.min()) - margin), min(mask.shape[1], int(xs.max()) + margin)
    return y0, y1, x0, x1


class FloorLayers:
    def __init__(self, lower, upper, stair, goal_rc, h0, h1, crop, split):
        self.lower = lower
        self.upper = upper
        self.stair = stair
        self.goal_rc = goal_rc
        self.h0 = h0
        self.h1 = h1
        self.y0, self.y1, self.x0, self.x1 = crop
        self.split = split

    def render(self, raw, height, row, col, angle):
        if raw.shape[:2] != self.lower.size[::-1]:
            return None
        span = self.h1 - self.h0
        climb = 0.0 if not self.split or abs(span) < 1e-6 else min(1.0, max(0.0, (height - self.h0) / span))
        base = Image.new("RGBA", self.lower.size, PAPER)
        _stamp(base, self.upper, climb, 0)
        _stamp(base, self.lower, 1 - (1 - FLOOR_LEFT) * climb, MAX_BLUR * climb)
        base.alpha_composite(self.stair)
        image = np.array(base)
        image[raw == 7] = SHORTEST
        image[raw >= 10] = WALKED
        image[raw == 4] = START
        _square(image, self.goal_rc[0], self.goal_rc[1], GOAL_COLOR)
        picture = Image.fromarray(image[self.y0:self.y1, self.x0:self.x1], "RGBA").convert("RGB")
        if row is not None and col is not None and angle is not None:
            _arrow(ImageDraw.Draw(picture), col - self.x0, row - self.y0, angle)
        return picture


def _stairs(pathfinder, get_topdown_map, ndimage, h0, h1, low_walk, high_walk, shape):
    stair = np.zeros(shape + (4,), np.uint8)
    span = h1 - h0
    if abs(span) < HEIGHT_GAP:
        return Image.fromarray(stair, "RGBA")
    bottom, top = (h0, h1) if h0 < h1 else (h1, h0)
    for height in np.arange(bottom + 0.3, top - 0.2, 0.18):
        grid = get_topdown_map(pathfinder, float(height), RESOLUTION, draw_border=False)
        if grid.shape != shape:
            continue
        tread = (grid == 1) & ~low_walk & ~high_walk & (stair[:, :, 3] == 0)
        if not tread.any():
            continue
        blend = float((height - h0) / span)
        color = LOW * (1 - blend) + HIGH * blend
        stair[tread, :3] = color.astype(np.uint8)
        stair[tread, 3] = 255
    mask = stair[:, :, 3] > 0
    if not mask.any():
        return Image.fromarray(stair, "RGBA")
    labeled, _ = ndimage.label(ndimage.binary_dilation(mask, iterations=2))
    low_ids = set(np.unique(labeled[ndimage.binary_dilation(low_walk, iterations=3)]).tolist()) - {0}
    high_ids = set(np.unique(labeled[ndimage.binary_dilation(high_walk, iterations=3)]).tolist()) - {0}
    keep = np.isin(labeled, list(low_ids & high_ids)) & mask
    stair[~keep, 3] = 0
    return Image.fromarray(stair, "RGBA")


def _content_mask(folder, shape, lower, upper, stair, goal_rc):
    mask = np.zeros(shape, bool)
    mask[np.array(lower)[:, :, 3] > 0] = True
    mask[np.array(upper)[:, :, 3] > 0] = True
    mask[np.array(stair)[:, :, 3] > 0] = True
    for path in (folder / "map").glob("*.png"):
        raw = np.array(Image.open(path))
        if raw.shape == shape:
            mask[raw > 0] = True
    row, col = goal_rc
    r0, r1 = max(0, row - PAD), min(shape[0], row + PAD + 1)
    c0, c1 = max(0, col - PAD), min(shape[1], col + PAD + 1)
    mask[r0:r1, c0:c1] = True
    return mask


def build_layers(folder, episode, pathfinder):
    _, get_topdown_map, to_grid, ndimage = _libraries()
    h0 = float(episode["start_position"][1])
    h1 = float(episode["goal_position"][1])
    lower_grid = get_topdown_map(pathfinder, h0, RESOLUTION, draw_border=True)
    split = abs(h1 - h0) >= HEIGHT_GAP
    upper_grid = get_topdown_map(pathfinder, h1, RESOLUTION, draw_border=True) if split else np.zeros_like(lower_grid)
    if upper_grid.shape != lower_grid.shape:
        return None
    shape = lower_grid.shape
    sample = next((folder / "map").glob("*.png"), None)
    if sample is None or np.array(Image.open(sample)).shape != shape:
        return None
    start = episode["start_position"]
    goal = episode["goal_position"]
    start_rc = [int(v) for v in to_grid(float(start[2]), float(start[0]), shape, pathfinder=pathfinder)]
    goal_rc = [int(v) for v in to_grid(float(goal[2]), float(goal[0]), shape, pathfinder=pathfinder)]
    recorded = _recorded_start(folder)
    if recorded is not None and recorded != start_rc:
        return None
    lower = _floor_layer(lower_grid, LOW)
    upper = _floor_layer(upper_grid, HIGH) if split else Image.new("RGBA", (shape[1], shape[0]), (0, 0, 0, 0))
    stair = _stairs(pathfinder, get_topdown_map, ndimage, h0, h1, lower_grid == 1, upper_grid == 1, shape)
    mask = _content_mask(folder, shape, lower, upper, stair, goal_rc)
    return FloorLayers(lower, upper, stair, goal_rc, h0, h1, _crop_box(mask), split)


def _recorded_start(folder):
    path = folder / "steps" / "step_000" / "step.json"
    if not path.is_file():
        return None
    import json
    step = json.loads(path.read_text(encoding="utf-8"))
    coord = ((step.get("before") or {}).get("map") or {}).get("agent_map_coord")
    if not coord or len(coord) < 2:
        return None
    return [int(coord[0]), int(coord[1])]
