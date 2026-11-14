"""Stage grouping and the pictures attached to one planner question."""
import sys
import unittest
from pathlib import Path

import numpy as np

TOPIC_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOPIC_DIR))

from stages import (
    StageRoute, apply_place_sentence, directional_images, split_stages, stop_images,
)


def view(value):
    image = np.zeros((2, 2, 3), dtype=np.uint8)
    image[..., 0] = value
    return image


class StageTests(unittest.TestCase):
    def test_wait_sentence_joins_the_stop(self):
        stages = split_stages(
            "Go straight past the pool. Walk between the bar and chairs. "
            "Stop when you get to the corner of the bar. That's where you will wait.")
        self.assertEqual(stages, [
            "Go straight past the pool.",
            "Walk between the bar and chairs.",
            "Stop when you get to the corner of the bar. That's where you will wait.",
        ])

    def test_a_new_turn_stays_its_own_stage(self):
        stages = split_stages(
            "Turn around 180 degrees. Go through the open door to the loft. "
            "Once through the doorway, turn to the left and walk towards the far side of the loft. "
            "Stop once you are just past the opening to the stairs.")
        self.assertEqual(len(stages), 4)
        self.assertIn("turn to the left", stages[2])

    def test_later_stage_text_is_not_given_to_the_walker(self):
        stages = split_stages(
            "Go straight past the pool. Walk between the bar and chairs. "
            "Stop when you get to the corner of the bar.")
        index, sentence, advanced, rejected = apply_place_sentence(
            stages, 1, "Walk between the bar and chairs.",
            "Stop when you get to the corner of the bar.", False, False)
        self.assertEqual(index, 1)
        self.assertEqual(sentence, "Walk between the bar and chairs.")
        self.assertFalse(advanced)
        self.assertTrue(rejected)

    def test_a_visible_place_can_replace_the_walker_sentence(self):
        stages = split_stages("Go past the pool. Stop at the bar.")
        index, sentence, advanced, rejected = apply_place_sentence(
            stages, 0, stages[0],
            "the open passage between the bar on the left and the chairs on the right",
            False, False)
        self.assertEqual(index, 0)
        self.assertFalse(rejected)
        self.assertFalse(advanced)
        self.assertIn("chairs", sentence)

    def test_clause_done_moves_one_stage_after_walking(self):
        stages = split_stages("Go past the pool. Walk between the bar and chairs. Stop at the bar.")
        index, sentence, advanced, rejected = apply_place_sentence(
            stages, 0, stages[0], "the space just past the pool", True, True)
        self.assertTrue(advanced)
        self.assertFalse(rejected)
        self.assertEqual(index, 1)
        self.assertEqual(sentence, "the space just past the pool")

    def test_four_views_cannot_advance_the_stage(self):
        stages = split_stages("Go past the pool. Stop at the bar.")
        index, _sentence, advanced, _rejected = apply_place_sentence(
            stages, 0, stages[0], "past the pool edge", True, False)
        self.assertFalse(advanced)
        self.assertEqual(index, 0)

    def test_stop_review_keeps_two_frames_from_each_finished_stage(self):
        finished = [(view(1), view(2)), (view(3), view(4))]
        fronts = [view(5), view(6), view(7), view(8)]
        views = {"front": view(8), "left": view(9), "back": view(10), "right": view(11)}
        images, labels = stop_images(finished, fronts, views)
        self.assertEqual(len(images), 11)
        self.assertEqual(labels[-4:], ["前视", "左侧 90°", "后视 180°", "右侧 90°"])
        self.assertEqual(len(directional_images(fronts, views)[0]), 7)

    def test_current_stage_sample_stays_at_four(self):
        route = StageRoute()
        for value in range(10):
            route.note(view(value))
        self.assertEqual(len(route.sample(4)), 4)
        self.assertTrue(np.array_equal(route.sample(4)[0], view(0)))
        self.assertTrue(np.array_equal(route.sample(4)[-1], view(9)))


if __name__ == "__main__":
    unittest.main()
