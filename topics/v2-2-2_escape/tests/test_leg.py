"""Handback rules, planner parsing, escape gate, and one fake episode."""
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
from planner_text import (
    format_leg, instruction_allows_turn_around, parse_escape, parse_planner,
)
from views import read_escape_views, read_views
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

    def test_turn_around_parse_and_gate(self):
        parsed = parse_planner({"choices": [{"message": {"content": json.dumps({
            "decision": "continue", "next_motion": 180, "reason": "instruction says turn around"})}}]})
        self.assertEqual(parsed["decision"], "turn_around")
        self.assertEqual(parsed["next_motion"], "turn_around")
        words = parse_planner({"choices": [{"message": {"content": json.dumps({
            "decision": "continue", "next_motion": "turn around", "reason": "the words say 180"})}}]})
        self.assertEqual(words["next_motion"], "turn_around")
        rejected = parse_planner({"choices": [{"message": {"content": json.dumps({
            "decision": "continue", "next_motion": "-90", "reason": "old face angle"})}}]})
        self.assertEqual(rejected["next_motion"], "")
        look = parse_planner({"choices": [{"message": {"content": json.dumps({
            "decision": "look_around", "reason": "the passage is not in front"})}}]})
        self.assertEqual(look["decision"], "look_around")
        self.assertEqual(look["next_motion"], "")
        self.assertTrue(instruction_allows_turn_around("Walk to the hall then turn around and go back."))
        self.assertTrue(instruction_allows_turn_around("Turn 180 degrees at the mirror."))
        self.assertFalse(instruction_allows_turn_around("Walk out of the bedroom and stop by the sofa."))

    def test_escape_parse_accepts_side_only(self):
        left = parse_escape({"choices": [{"message": {"content": json.dumps({
            "decision": "escape", "side": "left", "reason": "more floor left"})}}]})
        self.assertEqual(left["side"], "left")
        right = parse_escape({"choices": [{"message": {"content": json.dumps({
            "decision": "right", "reason": "right is open"})}}]})
        self.assertEqual(right["side"], "right")
        bad = parse_escape({"choices": [{"message": {"content": json.dumps({
            "decision": "continue", "next_motion": "forward", "reason": "no"})}}]})
        self.assertIsNone(bad)

    def test_read_views_keeps_front_separate_from_the_other_three(self):
        observation = {
            "rgb": np.zeros((2, 2, 3), dtype=np.uint8),
            "rgb_left": np.full((2, 2, 3), 1, dtype=np.uint8),
            "rgb_back": np.full((2, 2, 3), 2, dtype=np.uint8),
            "rgb_right": np.full((2, 2, 3), 3, dtype=np.uint8),
        }
        views = read_views(observation)
        self.assertEqual(list(views), ["front", "left", "back", "right"])
        self.assertEqual(int(views["back"][0, 0, 0]), 2)
        with self.assertRaises(KeyError):
            read_views({"rgb": observation["rgb"]})

    def test_read_escape_views(self):
        observation = {
            "rgb_escape_left": np.full((2, 2, 3), 60, dtype=np.uint8),
            "rgb_escape_right": np.full((2, 2, 3), 120, dtype=np.uint8),
        }
        views = read_escape_views(observation)
        self.assertEqual(list(views), ["escape_left", "escape_right"])
        self.assertEqual(int(views["escape_right"][0, 0, 0]), 120)


class FakeEnv:
    def __init__(self):
        self.episode_over = False
        self.position = [0.0, 0.0, 0.0]
        self.rgb = np.zeros((8, 8, 3), dtype=np.uint8)
        self.actions = []
        self.current_episode = None

    def _obs(self):
        def solid(value):
            image = np.zeros((8, 8, 3), dtype=np.uint8)
            image[..., 0] = value
            return image

        return {
            "rgb": self.rgb.copy(),
            "rgb_left": solid(10),
            "rgb_back": solid(20),
            "rgb_right": solid(30),
            "rgb_escape_left": solid(60),
            "rgb_escape_right": solid(120),
        }

    def reset(self):
        return self._obs()

    def get_metrics(self):
        return {"success": 0, "spl": 0, "oracle_success": 0, "distance_to_goal": 5.0,
                "collisions": {"count": 0, "is_collision": False}}

    def step(self, action):
        self.actions.append(action)
        self.rgb = np.full((8, 8, 3), len(self.actions), dtype=np.uint8)
        if action == 0:
            self.episode_over = True
        observed = self._obs()
        observed["rgb"] = self.rgb.copy()
        return observed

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

    def planners(self, result):
        found = []
        for path in sorted((result["folder"] / "steps").glob("step_*/calls/call_*/call.json")):
            call = json.loads(path.read_text())
            if call.get("extra", {}).get("viewer", {}).get("role") == "planner":
                found.append((path, call))
        return found

    def test_walker_stop_then_planner_stop_ends_immediately(self):
        result = self.episode(
            lambda n: json.dumps({"actions": ["STOP"], "reason": "I think this is it"}),
            planner=[
                {"decision": "continue", "next_motion": "forward", "reason": "start walking"},
                {"decision": "stop", "reason": "end the episode"},
                {"decision": "stop", "reason": "should never be asked"},
            ])
        self.assertEqual(result["env_actions"], [0])
        episode = json.loads((result["folder"] / "episode.json").read_text())
        self.assertEqual(episode["termination_reason"], "planner_stop")
        planners = self.planners(result)
        self.assertEqual(planners[0][1]["extra"]["viewer"]["phase"], "start")
        self.assertEqual(planners[-1][1]["extra"]["viewer"]["phase"], "handback")
        self.assertEqual(planners[-1][1]["executable_actions"], ["STOP"])
        self.assertEqual(sum(1 for _p, call in planners
                             if call["extra"]["viewer"]["phase"] == "stop_check"), 0)

    def test_front_turn_left_is_two_program_turns(self):
        result = self.episode(
            lambda n: json.dumps({"actions": ["STOP"], "reason": "walker stop"}),
            planner=[
                {"decision": "continue", "target": "the open passage",
                 "next_motion": "turn_left", "reason": "a small adjustment"},
                {"decision": "stop", "reason": "end"},
            ])
        self.assertEqual(result["env_actions"], [2, 2, 0])
        opening = self.planners(result)[0]
        prompt = opening[0].parent.joinpath("prompt.txt").read_text()
        self.assertIn("look_around", prompt)
        self.assertIn("turn_around is not available", prompt)
        self.assertEqual(len(opening[1]["images"]), 1)

    def test_look_around_does_not_unlock_180(self):
        result = self.episode(
            lambda n: json.dumps({"actions": ["MOVE_FORWARD"], "reason": "walker should not run yet"}),
            planner=[
                {"decision": "look_around", "reason": "the passage is not in front"},
                {"decision": "continue", "target": "the loft door in the back view",
                 "next_motion": "180", "reason": "that door is in the back image"},
                {"decision": "stop", "reason": "end"},
            ])
        # 180 without instruction gate must not execute; fall through to walker then stop.
        self.assertEqual(result["env_actions"][-1], 0)
        self.assertNotEqual(result["env_actions"], [2] * 12 + [0])
        planners = self.planners(result)
        self.assertEqual(planners[0][1]["extra"]["viewer"]["decision"], "look_around")
        look = planners[1]
        self.assertEqual(look[1]["extra"]["viewer"]["phase"], "look")
        self.assertEqual(look[1]["extra"]["viewer"]["executed_motion"], "")
        self.assertEqual(
            [image["label"] for image in look[1]["images"][-4:]],
            ["前视", "左侧 90°", "后视 180°", "右侧 90°"])

    def test_instruction_gated_turn_around_once(self):
        class TurnAroundEpisode(Episode):
            def __init__(self):
                super().__init__()
                self.instruction = type("Instruction", (), {
                    "instruction_text": "Walk to the hall, turn around, and go back to the sofa."
                })()

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = FakeEnv()
        calls = {"n": 0, "p": 0}
        replies = [
            {"decision": "turn_around", "reason": "instruction says turn around"},
            {"decision": "turn_around", "reason": "try again"},
            {"decision": "stop", "reason": "end"},
        ]

        def post(url, headers=None, json=None, timeout=None):
            payload = json
            text = __import__("json").dumps(payload["messages"])
            if "You are the planner" in text or "Original instruction:" in text:
                item = replies[min(calls["p"], len(replies) - 1)]
                calls["p"] += 1
                return reply(__import__("json").dumps(item))
            calls["n"] += 1
            return reply(__import__("json").dumps({"actions": ["STOP"], "reason": "walker stop"}))

        policy = RecordedWalker("http://fake", "secret", "qwen3-vl-plus", retry=0, max_actions=2)
        policy.http_post = post

        class Checkpoint:
            def save(self, record):
                pass

            def write_summary(self):
                pass

        class Evaluator:
            api_policy = policy
            api_history_len = 10
            id_to_action_name = {0: "STOP", 1: "MOVE_FORWARD", 2: "TURN_LEFT", 3: "TURN_RIGHT"}
            save_video = False
            checkpoint = Checkpoint()

            def _append_episode_jsonl(self, record):
                pass

            def _build_frame(self, *args):
                raise AssertionError("video frame was not requested")

        result = run_episode(Evaluator(), env, TurnAroundEpisode(), "scene", 1, folder.name)
        self.assertEqual(env.actions[:12], [2] * 12)
        self.assertEqual(env.actions[-1], 0)
        self.assertTrue(result["turn_around_gate"])
        self.assertTrue(result["turn_around_used"])
        planners = []
        for path in sorted((Path(folder.name) / "steps").glob("step_*/calls/call_*/call.json")):
            call = json.loads(path.read_text())
            if call.get("extra", {}).get("viewer", {}).get("role") == "planner":
                planners.append(call)
        self.assertEqual(planners[0]["extra"]["viewer"]["executed_motion"], "turn_around")
        first_prompt = next(
            path.read_text()
            for path in sorted((Path(folder.name) / "steps").glob("step_*/calls/call_*/prompt.txt"))
            if "turn_around is available once" in path.read_text()
            or "turn_around is not available" in path.read_text()
        )
        self.assertIn("turn_around is available once", first_prompt)
        self.assertEqual(env.actions.count(2), 12)

    def test_turn_around_refused_without_instruction_words(self):
        result = self.episode(
            lambda n: json.dumps({"actions": ["STOP"], "reason": "walker stop"}),
            planner=[
                {"decision": "turn_around", "reason": "explore behind"},
                {"decision": "stop", "reason": "end"},
            ])
        self.assertEqual(result["env_actions"], [0])
        refused = self.planners(result)[0][1]["extra"]["viewer"]
        self.assertEqual(refused["executed_motion"], "")
        self.assertFalse(refused["turn_around_available"])

    def test_second_look_before_a_move_is_not_taken(self):
        result = self.episode(
            lambda n: json.dumps({"actions": ["STOP"], "reason": "walker stop"}),
            planner=[
                {"decision": "look_around", "reason": "need the other views"},
                {"decision": "look_around", "reason": "look again"},
                {"decision": "stop", "reason": "end"},
            ])
        self.assertEqual(result["env_actions"], [0])
        self.assertEqual(sum(1 for _path, call in self.planners(result)
                             if call["extra"]["viewer"]["phase"] == "look"), 1)

    def test_blocked_forward_enters_escape_then_handback(self):
        def scripts(n):
            return json.dumps({"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "forward"})

        result = self.episode(scripts, planner=[
            {"decision": "continue", "next_motion": "forward", "reason": "start"},
            {"decision": "escape", "side": "right", "reason": "right looks open"},
            {"decision": "stop", "reason": "end"},
        ])
        # 3 blocked forwards → escape right 60° (4 turns) + forward → planner stop
        self.assertEqual(result["env_actions"], [1, 1, 1, 3, 3, 3, 3, 1, 0])
        self.assertEqual(result["escape_count"], 1)
        planners = self.planners(result)
        escape = next(call for _path, call in planners if call["extra"]["viewer"]["phase"] == "escape")
        self.assertEqual(escape["extra"]["viewer"]["side"], "right")
        self.assertEqual(
            [image["label"] for image in escape["images"][-2:]],
            ["左侧 60°（脱困）", "右侧 60°（脱困）"])
        escape_prompt = next(
            path.read_text()
            for path, call in planners
            if call["extra"]["viewer"]["phase"] == "escape"
            for path in [path.parent.joinpath("prompt.txt")]
        )
        self.assertIn("escape phase", escape_prompt)
        self.assertNotIn("distance_to_goal", escape_prompt)
        after = next(
            call for _path, call in planners
            if call["extra"]["viewer"]["phase"] == "handback"
            and "脱困" in " ".join(call["extra"]["viewer"]["handback"])
        )
        self.assertEqual(after["extra"]["viewer"]["decision"], "stop")


if __name__ == "__main__":
    unittest.main()
