"""Evidence and loop integration tests using a simulated environment and fake HTTP."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import requests

from tools.experiment_io.recording import EpisodeRecorder, jpeg_bytes
from topics.new_baseline.recorded_policy import RecordedSpatialPolicy
from topics.new_baseline.recorded_loop import run_episode
from tools.experiment_viewer.adapters import Assets


def response(actions=None, status=200, text=None):
    data = {"id": "recorded-response", "choices": [{"message": {
        "role": "assistant", "content": json.dumps({"actions": actions or ["STOP"], "reason": "test reason"})}}],
        "usage": {"total_tokens": 10}}
    result = SimpleNamespace(status_code=status, text=text or json.dumps(data))
    result.json = lambda: data
    def raise_for_status():
        if status >= 400:
            raise requests.HTTPError("HTTP " + str(status))
    result.raise_for_status = raise_for_status
    return result


class FakeEnv:
    def __init__(self, fail_at=None):
        self.sim = self
        self.position = np.zeros(3)
        self.episode_over = False
        self.count = 0
        self.fail_at = fail_at

    def reset(self):
        self.position[:] = 0
        self.episode_over = False
        return {"rgb": np.zeros((12, 16, 3), dtype=np.uint8)}

    def step(self, action):
        if self.fail_at == self.count:
            raise KeyboardInterrupt()
        if action == 1:
            self.position[0] += 0.25
        self.count += 1
        self.episode_over = action == 0
        return {"rgb": np.full((12, 16, 3), self.count, dtype=np.uint8)}

    def get_agent_state(self):
        return SimpleNamespace(position=self.position.copy(), rotation=SimpleNamespace(real=1, imag=np.zeros(3)))

    def get_metrics(self):
        return dict(success=0, spl=0, oracle_success=0, distance_to_goal=max(0, 10 - self.position[0]),
                    collisions={"is_collision": False, "count": 0})


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.policy = RecordedSpatialPolicy(api_url="http://fake", api_key="do-not-save-this", api_model="fake", retry=0, max_actions=2)

    def evaluator(self):
        self.saved = []
        checkpoint = SimpleNamespace(save=self.saved.append)
        return SimpleNamespace(api_policy=self.policy, api_history_len=10, save_video=False,
            id_to_action_name={0: "STOP", 1: "MOVE_FORWARD", 2: "TURN_LEFT", 3: "TURN_RIGHT"},
            checkpoint=checkpoint, _append_episode_jsonl=self.saved.append,
            _turn_failed=lambda t: t.parse_method == "api_error" or
                not any(self.policy.normalize_action(a) for a in self.policy.parse_api_response(t.raw_response)[0]))

    def episode(self):
        return SimpleNamespace(episode_id=1, instruction=SimpleNamespace(instruction_text="Go forward."),
            start_position=[0, 0, 0], start_rotation=[0, 0, 0, 1],
            goals=[SimpleNamespace(position=[10, 0, 0])], info={"geodesic_distance": 10})

    def test_batch_alignment_and_exact_input_bytes(self):
        replies = iter([response(["MOVE_FORWARD", "MOVE_FORWARD"]), response()])
        captured = []
        def post(url, **kwargs):
            captured.append(kwargs["json"])
            return next(replies)
        self.policy.http_post = post
        result = run_episode(self.evaluator(), FakeEnv(), self.episode(), "scene", 1, self.path)
        self.assertEqual(result["actions"], ["MOVE_FORWARD", "MOVE_FORWARD", "STOP"])
        steps = [json.loads(p.read_text()) for p in sorted(self.path.glob("steps/*/step.json"))]
        self.assertEqual([s["action_index_in_call"] for s in steps], [0, 1, 0])
        self.assertEqual([s["call_id"] for s in steps], ["call_0000", "call_0000", "call_0001"])
        self.assertTrue(all((p.parent / "observation.jpg").exists() for p in self.path.glob("steps/*/step.json")))
        request = captured[0]["messages"][0]["content"][1]["image_url"]["url"]
        image = self.path / "steps/step_000/calls/call_0000/inputs/image_000.jpg"
        self.assertEqual(image.read_bytes(), base64.b64decode(request.split(",", 1)[1]))
        first = json.loads((image.parents[1] / "request.json").read_text())
        self.assertIn("file", first["messages"][0]["content"][1]["image_url"])
        second_call = json.loads((self.path / "steps/step_002/calls/call_0001/call.json").read_text())
        self.assertEqual(second_call["input_history"], ["MOVE_FORWARD", "MOVE_FORWARD"])
        self.assertEqual(steps[0]["after"]["position"], [0.25, 0, 0])
        for p in self.path.rglob("*.json"):
            self.assertNotIn("do-not-save-this", p.read_text())
        self.assertFalse(list(self.path.rglob("frame.jpg")))
        self.assertFalse(list(self.path.rglob("navigation.mp4")))

    def test_system_stop_is_full_step_and_unexecuted_batch_is_retained(self):
        count = [0]
        def post(*args, **kwargs):
            count[0] += 1
            return response(["MOVE_FORWARD"] if count[0] == 1 else ["MOVE_FORWARD", "MOVE_FORWARD"])
        self.policy.http_post = post
        result = run_episode(self.evaluator(), FakeEnv(), self.episode(), "scene", 1, self.path)
        self.assertEqual(result["total_steps"], 51)
        last = json.loads((self.path / "steps/step_050/step.json").read_text())
        self.assertEqual((last["action"], last["action_source"], last["call_id"]), ("STOP", "system", None))
        self.assertEqual(len(list(self.path.glob("steps/*/step.json"))), 51)
        self.assertEqual(json.loads((self.path / "episode.json").read_text())["termination_reason"], "max_steps")
        last_model = json.loads((self.path / "steps/step_049/step.json").read_text())
        call = json.loads((self.path / f"steps/step_049/calls/{last_model['call_id']}/call.json").read_text())
        self.assertEqual(call["actions"], ["MOVE_FORWARD", "MOVE_FORWARD"])
        self.assertEqual(last_model["action_index_in_call"], 0)

    def test_multi_round_same_observation_and_multiple_images(self):
        recorder = EpisodeRecorder(self.path, {})
        rgb = np.zeros((12, 16, 3), dtype=np.uint8)
        recorder.observe(0, rgb, {})
        self.policy.recorder = recorder
        self.policy.http_post = lambda *a, **kw: response(["MOVE_FORWARD"])
        data = base64.b64encode(jpeg_bytes(rgb)).decode()
        content = [{"type": "text", "text": "first"}] + [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + data}} for _ in range(3)]
        messages = [{"role": "user", "content": content}]
        self.policy.execute_messages(messages, 0, conversation_id="conversation_test")
        messages += [{"role": "assistant", "content": "MOVE_FORWARD"}, {"role": "user", "content": "review"}]
        self.policy.execute_messages(messages, 0, conversation_id="conversation_test")
        conversations = json.loads((self.path / "conversations.json").read_text())
        self.assertEqual(len(conversations), 1)
        self.assertEqual(len(conversations[0]["calls"]), 2)
        for c in recorder.calls.values():
            self.assertEqual(len(c["images"]), 3)
        second = json.loads((self.path / recorder.calls["call_0001"]["path"] / "request.json").read_text())
        self.assertEqual([m["role"] for m in second["messages"]], ["user", "assistant", "user"])
        self.assertEqual(len(recorder.steps[0]["calls"]), 2)

    def test_retries_and_api_error_fallback_are_audited(self):
        self.policy.retry = 1
        self.policy.http_post = lambda *a, **kw: response(status=500)
        with patch("tools.experiment_io.transport.time.sleep"):
            result = run_episode(self.evaluator(), FakeEnv(), self.episode(), "scene", 1, self.path)
        self.assertEqual(result["api_failures"], 1)
        call = json.loads(next(self.path.glob("steps/*/calls/*/call.json")).read_text())
        self.assertEqual(call["status"], "api_error")
        self.assertEqual(len(call["http_attempts"]), 2)
        self.assertEqual(call["actions"], [])
        step = json.loads((self.path / "steps/step_000/step.json").read_text())
        self.assertEqual(step["action_source"], "api_error_fallback")
        self.assertEqual(json.loads((self.path / "episode.json").read_text())["execution_status"], "api_error")

    def test_output_batch_keeps_actions_beyond_execution_limit(self):
        recorder = EpisodeRecorder(self.path, {})
        recorder.observe(0, np.zeros((12, 16, 3), dtype=np.uint8), {})
        self.policy.recorder = recorder
        self.policy.http_post = lambda *a, **kw: response(["MOVE_FORWARD", "TURN_LEFT", "TURN_RIGHT"])
        self.policy.execute_messages([{"role": "user", "content": "test"}], 0)
        call = recorder.calls["call_0000"]
        self.assertEqual(call["actions"], ["MOVE_FORWARD", "TURN_LEFT", "TURN_RIGHT"])
        self.assertEqual(call["executable_actions"], ["MOVE_FORWARD", "TURN_LEFT"])

    def test_interruption_keeps_partial_step_and_marks_execution_uncertain(self):
        self.policy.http_post = lambda *a, **kw: response(["MOVE_FORWARD"])
        with self.assertRaises(KeyboardInterrupt):
            run_episode(self.evaluator(), FakeEnv(fail_at=0), self.episode(), "scene", 1, self.path)
        episode = json.loads((self.path / "episode.json").read_text())
        self.assertEqual((episode["execution_status"], episode["total_steps"]), ("interrupted", 0))
        step = json.loads((self.path / "steps/step_000/step.json").read_text())
        self.assertEqual(step["execution_status"], "executing")
        self.assertNotIn("after", step)

    def test_habitat_nested_map_coordinates_and_marker(self):
        recorder = EpisodeRecorder(self.path / "episode", {})
        info = {"top_down_map": {"map": np.ones((20, 24), dtype=np.uint8),
            "fog_of_war_mask": np.ones((20, 24), dtype=np.uint8),
            "agent_map_coord": np.array([[10, 12]]), "agent_angle": np.array([0.0])}}
        value = recorder.save_map(0, info)
        self.assertEqual(value["agent_map_coord"], [10, 12])
        self.assertEqual(value["agent_angle"], 0.0)
        assets = Assets(self.path / "report")
        image = assets.map_image(recorder.folder, value)
        from PIL import Image
        with Image.open(assets.destination / image) as picture:
            self.assertEqual(picture.getpixel((12, 10)), (224, 139, 35))

    def test_successful_retry_references_one_canonical_response(self):
        recorder = EpisodeRecorder(self.path, {})
        recorder.observe(0, np.zeros((12, 16, 3), dtype=np.uint8), {})
        self.policy.recorder, self.policy.retry = recorder, 1
        replies = iter([response(status=500), response()])
        self.policy.http_post = lambda *a, **kw: next(replies)
        with patch("tools.experiment_io.transport.time.sleep"):
            self.policy.execute_messages([{"role": "user", "content": "test"}], 0)
        call = recorder.calls["call_0000"]
        self.assertEqual(call["status"], "completed")
        folder = self.path / call["path"]
        first = json.loads((folder / "http_attempts/attempt_00.json").read_text())
        last = json.loads((folder / "http_attempts/attempt_01.json").read_text())
        self.assertIn("response", first)
        self.assertNotIn("response", last)
        self.assertEqual(last["response_file"], "../response.json")
        self.assertEqual(json.loads((folder / "response.json").read_text())["id"], "recorded-response")


if __name__ == "__main__":
    unittest.main()
