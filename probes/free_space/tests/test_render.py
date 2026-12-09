"""Unit tests for free-space projection (no Habitat)."""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import render  # noqa: E402


def _flat_ground_depth(h=480, w=640, hfov=120.0, cam_h=1.25, max_depth=10.0):
    """Synthetic depth of an infinite flat floor at z=0."""
    fx = (w / 2.0) / math.tan(math.radians(hfov) / 2.0)
    fy = fx
    cx = (w - 1) / 2.0
    cy = (h - 1) / 2.0
    depth = np.full((h, w), max_depth, dtype=np.float32)
    for v in range(h):
        for u in range(w):
            # ray dir with Z forward, Y up
            dx = (u - cx) / fx
            dy = -(v - cy) / fy
            dz = 1.0
            # intersect y = -cam_h (floor in camera frame)
            if dy >= -1e-6:
                continue
            t = cam_h / (-dy)  # distance along ray if dir not normalized... 
            # Using Z-depth (optical axis): z = t * dz / ||d|| * ||d|| wait
            # Parametric: point = t * (dx, dy, dz) with ||(dx,dy,dz)|| not 1.
            # Better: point = s * normalize. Z-depth = s * dz_hat.
            norm = math.sqrt(dx * dx + dy * dy + dz * dz)
            diry = dy / norm
            dirz = dz / norm
            if diry >= -1e-6:
                continue
            s = cam_h / (-diry)  # Euclidean distance along ray
            z_depth = s * dirz
            if 0.05 < z_depth < max_depth - 0.05:
                depth[v, u] = z_depth
    return depth


def _wall_at(depth, dist_m, hfov=120.0, cam_h=1.25, wall_half_w=2.0, max_depth=10.0):
    """Overwrite depth with a vertical wall at forward distance dist_m."""
    h, w = depth.shape
    fx = (w / 2.0) / math.tan(math.radians(hfov) / 2.0)
    fy = fx
    cx = (w - 1) / 2.0
    cy = (h - 1) / 2.0
    out = depth.copy()
    for v in range(h):
        for u in range(w):
            dx = (u - cx) / fx
            dy = -(v - cy) / fy
            dz = 1.0
            norm = math.sqrt(dx * dx + dy * dy + dz * dz)
            dirx, diry, dirz = dx / norm, dy / norm, dz / norm
            if dirz <= 1e-6:
                continue
            s = dist_m / dirz  # hit plane z=dist_m
            y = cam_h + s * diry
            x = s * dirx
            if 0.05 <= y <= 1.5 and abs(x) <= wall_half_w:
                z_depth = s * dirz
                if z_depth < out[v, u]:
                    out[v, u] = z_depth
    return out


def _left_opening_depth(cam_h=1.25, hfov=120.0):
    """Wall ahead with a gap on the left (+angle / camera -X)."""
    base = _flat_ground_depth(cam_h=cam_h, hfov=hfov)
    # wall at 0.8 m covering center+right; leave left open (x < -0.5)
    h, w = base.shape
    fx = (w / 2.0) / math.tan(math.radians(hfov) / 2.0)
    fy = fx
    cx = (w - 1) / 2.0
    cy = (h - 1) / 2.0
    out = base.copy()
    dist_m = 0.8
    for v in range(h):
        for u in range(w):
            dx = (u - cx) / fx
            dy = -(v - cy) / fy
            dz = 1.0
            norm = math.sqrt(dx * dx + dy * dy + dz * dz)
            dirx, diry, dirz = dx / norm, dy / norm, dz / norm
            if dirz <= 1e-6:
                continue
            s = dist_m / dirz
            y = cam_h + s * diry
            x = s * dirx
            if 0.05 <= y <= 1.5 and x > -0.5:
                z_depth = s * dirz
                if z_depth < out[v, u]:
                    out[v, u] = z_depth
    return out


class TestRender(unittest.TestCase):
    def test_flat_ground_free_ahead(self):
        depth = _flat_ground_depth()
        grid = render.project(depth, hfov_deg=120.0, camera_height_m=1.25)
        ahead = render.free_ahead(grid)
        self.assertGreater(ahead, 3.5, msg=f"ahead={ahead}")
        self.assertTrue(render.depth_forward_ok(grid))

    def test_wall_at_1m(self):
        depth = _wall_at(_flat_ground_depth(), dist_m=1.0)
        grid = render.project(depth, hfov_deg=120.0, camera_height_m=1.25)
        ahead = render.free_ahead(grid)
        self.assertGreater(ahead, 0.4)
        self.assertLess(ahead, 1.3)
        # beyond wall should not be treated as free (unknown or obstacle)
        far_row = int(2.0 / render.CELL_M)
        center = render.GRID_W // 2
        self.assertNotEqual(int(grid[far_row, center]), render.FREE)

    def test_left_opening(self):
        depth = _left_opening_depth()
        grid = render.project(depth, hfov_deg=120.0, camera_height_m=1.25)
        opens = render.openings(grid)
        self.assertTrue(any(a > 0 for a in opens), msg=f"opens={opens}")
        self.assertLess(render.free_ahead(grid), 0.9)

    def test_summary_text(self):
        depth = _flat_ground_depth()
        grid = render.project(depth, hfov_deg=120.0, camera_height_m=1.25)
        text = render.summary_text(grid)
        self.assertIn("Depth free space:", text)
        self.assertIn("Openings:", text)

    def test_render_shapes(self):
        depth = _flat_ground_depth()
        grid = render.project(depth, hfov_deg=120.0, camera_height_m=1.25)
        m = render.render_map(grid)
        self.assertEqual(m.shape, (256, 256, 3))
        d = render.render_depth(depth)
        self.assertEqual(d.shape[0], 480 + 28)
        self.assertEqual(d.shape[1], 640)
        self.assertEqual(d.shape[2], 3)


class TestScoreHelpers(unittest.TestCase):
    def test_score_metrics(self):
        sys.path.insert(0, str(ROOT))
        import score  # noqa: E402

        truth = {"forward_ok_0_5m": False, "open_angles": [30, 45]}
        pred_ok = {"forward_0_5m": "blocked", "open_directions": [30, 45]}
        row = score.score_one(truth, pred_ok)
        self.assertTrue(row["forward_correct"])
        self.assertFalse(row["false_free"])
        self.assertEqual(row["open_precision"], 1.0)
        self.assertEqual(row["open_recall"], 1.0)

        pred_bad = {"forward_0_5m": "free", "open_directions": [0]}
        row2 = score.score_one(truth, pred_bad)
        self.assertTrue(row2["false_free"])
        self.assertFalse(row2["forward_correct"])

        row3 = score.score_one(truth, None)
        self.assertTrue(row3["parse_fail"])


if __name__ == "__main__":
    unittest.main()
