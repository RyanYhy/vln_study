import unittest

import numpy as np
from PIL import Image

from tools.experiment_viewer.floor_map import (
    HIGH, LOW, FloorLayers, _floor_layer,
)


class FloorMapTests(unittest.TestCase):
    def layers(self):
        lower = np.zeros((80, 90), np.uint8)
        lower[40, 11] = 1
        upper = np.zeros_like(lower)
        upper[10, 70] = 1
        raw = np.zeros_like(lower)
        raw[40, 12] = 10
        raw[40, 20] = 7
        stair = Image.new("RGBA", (90, 80), (0, 0, 0, 0))
        return FloorLayers(
            _floor_layer(lower, LOW), _floor_layer(upper, HIGH), stair,
            (70, 10), 1.0, 3.0, (0, 80, 0, 90), True), raw

    def test_start_floor_hides_the_goal_floor(self):
        layers, raw = self.layers()
        picture = np.array(layers.render(raw, 1.0, None, None, None))
        self.assertEqual(tuple(picture[10, 70]), (250, 248, 241))
        self.assertEqual(tuple(picture[40, 11]), tuple(LOW.astype(int)))
        self.assertEqual(tuple(picture[40, 12]), (72, 104, 116))
        self.assertEqual(tuple(picture[40, 20]), (140, 167, 172))

    def test_goal_floor_is_visible_after_the_climb(self):
        layers, raw = self.layers()
        picture = np.array(layers.render(raw, 3.0, None, None, None))
        self.assertEqual(tuple(picture[10, 70]), tuple(HIGH.astype(int)))
        self.assertEqual(tuple(picture[70, 10]), (194, 65, 53))
        self.assertNotEqual(tuple(picture[40, 11]), tuple(LOW.astype(int)))


if __name__ == "__main__":
    unittest.main()
