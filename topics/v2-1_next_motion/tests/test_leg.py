"""Handback rules, planner parsing, and one fake episode. No Habitat and no network."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

TOPIC_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = TOPIC_DIR.parents[1]
sys.path.insert(0, str(TOPIC_DIR))
sys.path.insert(0, str(PROJECT_ROOT))

from leg import Leg, sample_indices, yaw_oscillation
from loop import run_episode
from planner_text import format_leg, parse_planner
from policy import RecordedWalker


def reply(content, status=200):
    class Response:
        status_code = status
        text = content

        def json(self):
            return {"choices": [{"message": {"content": content}}]}

        def raise_for_status(self):
            if status >= 400:
                raise RuntimeError("http " + str(status))

    return Response()


class RuleTests(unittest.TestCase):
    def test_yaw_needs_two_direction_changes(self):
        self.assertTrue(yaw_oscillation(["TURN_LEFT", "TURN_LEFT", "TURN_RIGHT", "TURN_RIGHT", "TURN_LEFT"]))
        self.assertFalse(yaw_oscillation(["TURN_RIGHT", "TURN_RIGHT", "TURN_LEFT", "TURN_LEFT"]))
        self.assertFalse(yaw_oscillation(["TURN_RIGHT", "MOVE_FORWARD"] * 6))

    def test_blocked_streak_resets_on_a_turn(self):
        leg = Leg([0, 0, 0])
        for _ in range(2):
            leg.add_action("MOVE_FORWARD", [0, 0, 0], [0, 0, 0])
        leg.add_action("TURN_LEFT", [0, 0, 0], [0, 0, 0])
        self.assertNotIn("blocked_forward", leg.reasons())
        leg.add_action("MOVE_FORWARD", [0, 0, 0], [0, 0, 0.01])
        self.assertNotIn("blocked_forward", leg.reasons())

    def test_three_blocked_forwards_and_ten_steps(self):
        leg = Leg([0, 0, 0])
        for i in range(3):
            leg.add_action("MOVE_FORWARD", [0, 0, 0], [0, 0, 0])
        self.assertIn("blocked_forward", leg.reasons())
        moving = Leg([0, 0, 0])
        for i in range(10):
            moving.add_action("MOVE_FORWARD", [0, 0, i], [0, 0, i + 0.25])
        self.assertEqual(moving.reasons(), ["leg_step_limit"])

    def test_sample_keeps_ends(self):
        self.assertEqual(sample_indices(11, 4)[0], 0)
        self.assertEqual(sample_indices(11, 4)[-1], 10)
        self.assertEqual(len(sample_indices(11, 4)), 4)
        self.assertEqual(sample_indices(2, 4), [0, 1])

    def test_heading_counts_are_not_written_as_an_action_list(self):
        text = format_leg("turn left at the couch", "turn left at the couch", {
            "action_names": ["MOVE_FORWARD", "MOVE_FORWARD", "TURN_LEFT", "MOVE_FORWARD"],
            "reasons": ["leg_step_limit"], "path_length_m": 0.75, "net_displacement_m": 0.5,
            "invalid_forwards": 0, "walker_stop": False,
        }, 4)
        self.assertIn("1 left × 15°, 0 right × 15°", text)
        self.assertIn("Net heading change: 15° left", text)
        self.assertNotIn("MOVE_FORWARD MOVE_FORWARD TURN_LEFT", text)

    def test_planner_parse_ignores_stop_inside_a_sentence(self):
        parsed = parse_planner({"choices": [{"message": {"content": json.dumps({
            "decision": "continue", "instruction": "stop by the sofa", "reason": "not there yet"})}}]})
        self.assertEqual(parsed["decision"], "continue")
        self.assertIsNone(parse_planner({"choices": [{"message": {"content": "STOP"}}]}))


class FakeEnv:
    def __init__(self):
        self.episode_over = False
        self.position = [0.0, 0.0, 0.0]
        self.rgb = np.zeros((8, 8, 3), dtype=np.uint8)
        self.actions = []
        self.current_episode = None

    def reset(self):
        return {"rgb": self.rgb.copy()}

    def get_metrics(self):
        return {"success": 0, "spl": 0, "oracle_success": 0, "distance_to_goal": 5.0,
                "collisions": {"count": 0, "is_collision": False}}

    def step(self, action):
        self.actions.append(action)
        self.rgb = np.full((8, 8, 3), len(self.actions), dtype=np.uint8)
        if action == 0:
            self.episode_over = True
        return {"rgb": self.rgb.copy()}

    @property
    def sim(self):
        return self

    def get_agent_state(self):
        class Rotation:
            real = 1.0
            imag = [0.0, 0.0, 0.0]

        class Agent:
            pass

        agent = Agent()
        agent.position = list(self.position)
        agent.rotation = Rotation()
        return agent

    def close(self):
        pass


class Episode:
    def __init__(self):
        self.episode_id = 1
        self.scene_id = "scenes/scene/scene.glb"
        self.start_position = [0, 0, 0]
        self.start_rotation = [0, 0, 0, 1]
        self.info = {"geodesic_distance": 3}
        self.instruction = type("Instruction", (), {"instruction_text": "Walk out of the bedroom and stop by the sofa."})()
        self.goals = [type("Goal", (), {"position": [1, 0, 1]})()]


class LoopTests(unittest.TestCase):
    def episode(self, scripts, planner=None):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = FakeEnv()
        calls = {"n": 0, "p": 0}
        replies = planner or [{"decision": "stop", "reason": "end the episode"}]

        def post(url, headers=None, json=None, timeout=None):
            payload = json
            text = __import__("json").dumps(payload["messages"])
            if "You are the planner" in text or "Original instruction:" in text:
                self.assertNotIn("distance_to_goal", text)
                item = replies[min(calls["p"], len(replies) - 1)]
                calls["p"] += 1
                return reply(__import__("json").dumps(item))
            calls["n"] += 1
            return reply(scripts(calls["n"]))

        policy = RecordedWalker("http://fake", "secret", "qwen3-vl-plus", retry=0, max_actions=2)
        policy.http_post = post
        saved = {}

        class Checkpoint:
            def save(self, record):
                saved["record"] = record

            def write_summary(self):
                pass

        class Evaluator:
            api_policy = policy
            api_history_len = 10
            id_to_action_name = {0: "STOP", 1: "MOVE_FORWARD", 2: "TURN_LEFT", 3: "TURN_RIGHT"}
            save_video = False
            checkpoint = Checkpoint()

            def _append_episode_jsonl(self, record):
                self.checkpoint.save(record)

            def _build_frame(self, *args):
                raise AssertionError("video frame was not requested")

        episode = Episode()
        result = run_episode(Evaluator(), env, episode, "scene", 1, folder.name)
        result["env_actions"] = env.actions
        result["folder"] = Path(folder.name)
        result["saved"] = saved["record"]
        return result

    def test_walker_stop_is_not_executed_before_the_planner(self):
        result = self.episode(lambda n: json.dumps({"actions": ["STOP"], "reason": "I think this is it"}))
        self.assertEqual(result["env_actions"], [0])
        self.assertEqual(result["termination_reason"] if "termination_reason" in result else
                         json.loads((result["folder"] / "episode.json").read_text())["termination_reason"],
                         "planner_stop")
        planner = json.loads((result["folder"] / "steps/step_000/calls/call_0001/call.json").read_text())
        self.assertEqual(planner["extra"]["viewer"]["decision"], "stop")
        self.assertEqual(planner["extra"]["viewer"]["role"], "planner")

    def test_left_side_is_two_program_turns_before_the_walker(self):
        result = self.episode(
            lambda n: json.dumps({"actions": ["STOP"], "reason": "walker stop"}),
            planner=[
                {"decision": "continue", "target": "the open passage on the left",
                 "next_motion": "turn_left", "reason": "take the left opening"},
                {"decision": "stop", "reason": "end"},
            ])
        self.assertEqual(result["env_actions"], [2, 2, 0])

    def test_second_action_is_dropped_when_three_forwards_are_blocked(self):
        def scripts(n):
            return json.dumps({"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "forward"})

        result = self.episode(scripts)
        self.assertEqual(result["env_actions"], [1, 1, 1, 0])
        episode = json.loads((result["folder"] / "episode.json").read_text())
        self.assertEqual(episode["termination_reason"], "planner_stop")
        prompt = (result["folder"] / "steps/step_003/calls/call_0002/prompt.txt").read_text()
        self.assertIn("连续 3 次前进", prompt)
        self.assertNotIn("distance_to_goal", prompt)


if __name__ == "__main__":
    unittest.main()
