import ast
import base64
from datetime import datetime
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import shutil
import subprocess
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener

import numpy as np
from PIL import Image

from src.model_turn import save_turn_audit
from topics.new_baseline.policy import EvalSpatialPolicy
from topics.manual_prompt.controller import Conflict, ManualAbort, ManualController
from topics.manual_prompt.policy import ManualPromptPolicy
from topics.manual_prompt.web import LocalUI

ROOT = Path(__file__).resolve().parents[3]


class ClientTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node unavailable; client checks are optional")
    def test_actual_page_script(self):
        result = subprocess.run(["node", str(Path(__file__).with_name("test_client.js")),
                                 str(ROOT / "topics/manual_prompt/index.html")],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def waiting(controller):
    with controller.condition:
        if not controller.condition.wait_for(lambda: controller.state["phase"] == "waiting", timeout=3):
            raise AssertionError("controller did not wait for human input")
    return controller.snapshot()


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.controller = ManualController("branch", self.tmp.name)
        self.controller.begin_episode(self.tmp.name, "scene", 17, 1, "Original", 2)
        self.addCleanup(self.controller.abort)

    def prepare(self, step=0):
        result = {}
        def choose():
            try:
                result["value"] = self.controller.choose("Original", b"jpeg bytes", [], step,
                                                          lambda text: "fixed rules\nInstruction: " + text)
            except BaseException as e:
                result["error"] = e
        thread = threading.Thread(target=choose, daemon=True)
        thread.start()
        return thread, result, waiting(self.controller)

    def test_draft_submit_records_and_duplicate_protection(self):
        thread, result, state = self.prepare()
        text = "Stage 1\n朝对面的窗前进。"
        self.controller.save_draft(state["request_id"], text, "不传给模型", 2)
        self.controller.save_draft(state["request_id"], "outdated", "", 1)
        restored = self.controller.snapshot()
        self.assertEqual(restored["draft_instruction"], text)
        persisted = json.loads((Path(self.tmp.name) / "manual_state.json").read_text())
        self.assertEqual(persisted["draft_instruction"], text)
        self.controller.submit(state["request_id"], text, "不传给模型")
        thread.join(3)
        self.assertFalse(thread.is_alive())
        with self.assertRaises(Conflict):
            self.controller.submit(state["request_id"], "duplicate", "")
        edit = result["value"]
        prompt = (Path(self.tmp.name) / edit["prompt_file"]).read_text()
        self.assertEqual(prompt, "fixed rules\nInstruction: " + text)
        self.assertNotIn("不传给模型", prompt)
        self.assertEqual((Path(self.tmp.name) / edit["image_file"]).read_bytes(), b"jpeg bytes")
        self.assertEqual(len((Path(self.tmp.name) / "manual_edits.jsonl").read_text().splitlines()), 1)
        thread, result, next_state = self.prepare(step=2)
        self.assertEqual(next_state["draft_instruction"], text)
        self.assertEqual(next_state["previous_instruction"], text)
        with self.assertRaises(Conflict):
            self.controller.submit(state["request_id"], "stale", "")
        self.controller.submit(next_state["request_id"], "Original", "恢复原文")
        thread.join(3)
        self.assertFalse(result["value"]["changed_from_original"])

    def test_cancel_does_not_submit_or_inject_stop(self):
        thread, result, state = self.prepare()
        self.controller.abort()
        thread.join(3)
        self.assertIsInstance(result["error"], ManualAbort)
        self.assertFalse((Path(self.tmp.name) / "manual_edits.jsonl").exists())

    def test_stop_wakes_waiting_round_without_instruction_submission(self):
        thread, result, state = self.prepare()
        with self.assertRaises(Conflict):
            self.controller.request_stop("old request")
        self.controller.request_stop(state["request_id"], "无须继续")
        thread.join(3)
        self.assertEqual(result["value"], {"manual_stop": True})
        self.assertTrue(self.controller.stop_requested)
        with self.assertRaises(Conflict):
            self.controller.request_stop(state["request_id"])
        self.assertFalse((Path(self.tmp.name) / "manual_edits.jsonl").exists())
        self.assertEqual(json.loads((Path(self.tmp.name) / "manual_stop.json").read_text())["note"], "无须继续")

    def test_next_episode_requires_confirmation_and_clears_diagnostics(self):
        result = {"total_steps": 4, "termination_source": "model_stop", "success": 0,
                  "distance_to_goal": 8.0}
        thread = threading.Thread(target=self.controller.finish_episode,
                                  args=(result, b"final", b"map", True), daemon=True)
        thread.start()
        with self.controller.condition:
            self.assertTrue(self.controller.condition.wait_for(
                lambda: self.controller.state["phase"] == "episode_finished", timeout=3))
        state = self.controller.snapshot()
        self.assertTrue(thread.is_alive())
        self.assertIsNotNone(state["diagnostic_image"])
        with self.assertRaises(Conflict):
            self.controller.next_episode("old page")
        self.controller.next_episode(state["request_id"])
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.controller.begin_episode(self.tmp.name, "scene", 19, 1, "Next original", 2)
        state = self.controller.snapshot()
        self.assertIsNone(state["result"])
        self.assertIsNone(state["diagnostic_image"])
        self.assertEqual(state["draft_instruction"], "Next original")

    def test_local_http_state_and_stale_submission(self):
        ui = LocalUI(self.controller, port=0)
        url = ui.start()
        self.addCleanup(ui.close)
        opener = build_opener(ProxyHandler({}))
        thread, result, state = self.prepare()
        def request(path, payload=None, token=None):
            headers = {"X-Manual-Token": ui.token if token is None else token,
                       "Content-Type": "application/json"}
            req = Request(url + path, headers=headers,
                          data=None if payload is None else json.dumps(payload).encode())
            with opener.open(req, timeout=3) as response:
                return json.load(response)
        visible = request("/state")
        self.assertIsNone(visible["result"])
        self.assertIsNone(visible["diagnostic_image"])
        self.assertNotIn("distance_to_goal", visible)
        self.assertNotIn("goal_position", visible)
        with self.assertRaises(HTTPError) as error:
            request("/state", token="wrong")
        self.assertEqual(error.exception.code, 403)
        draft = {"request_id": state["request_id"], "instruction": "Edited", "note": "memo", "revision": 1}
        request("/draft", draft)
        self.assertEqual(request("/state")["draft_instruction"], "Edited")
        request("/submit", draft)
        thread.join(3)
        with self.assertRaises(HTTPError) as error:
            request("/submit", draft)
        self.assertEqual(error.exception.code, 409)
        thread, result, next_state = self.prepare(step=2)
        request("/stop", {"request_id": next_state["request_id"], "note": "人工结束"})
        thread.join(3)
        self.assertEqual(result["value"], {"manual_stop": True})
        self.assertEqual(request("/state")["phase"], "stopping")


class PolicyTests(unittest.TestCase):
    def test_unedited_prompt_api_payload_and_exact_image_match_baseline(self):
        with tempfile.TemporaryDirectory() as folder:
            controller = ManualController("same", folder)
            controller.begin_episode(folder, "scene", 1, 1, "Original", 2)
            manual = ManualPromptPolicy("fake", "key", "model", max_actions=2)
            manual.controller = controller
            baseline = EvalSpatialPolicy("fake", "key", "model", max_actions=2)
            rgb = np.arange(9 * 12 * 3, dtype=np.uint8).reshape(9, 12, 3)
            payloads = []
            def fake_post(url, **kwargs):
                self.assertTrue((Path(folder) / "manual_edits.jsonl").exists())
                self.assertTrue((Path(folder) / "steps/step_002/turn/prompt.txt").exists())
                payloads.append(kwargs["json"])
                return SimpleNamespace(ok=True, raise_for_status=lambda: None,
                    json=lambda: {"actions": ["MOVE_FORWARD", "TURN_LEFT"], "reason": "test"})
            def submit():
                state = waiting(controller)
                controller.submit(state["request_id"], "Original", "PRIVATE NOTE")
            human = threading.Thread(target=submit, daemon=True)
            human.start()
            with patch("src.policy_base.requests.post", side_effect=fake_post):
                manual_turn = manual.predict_turn("Original", rgb, ["TURN_LEFT"], 2)
                baseline_turn = baseline.predict_turn("Original", rgb, ["TURN_LEFT"], 2)
            human.join(3)
            self.assertEqual(manual_turn.text, baseline_turn.text)
            self.assertEqual(payloads[0], payloads[1])
            self.assertNotIn("PRIVATE NOTE", json.dumps(payloads[0]))
            sent = payloads[0]["messages"][0]["content"][1]["image_url"]["url"]
            image = (Path(folder) / "steps/step_002/turn/inputs/api_current.jpg").read_bytes()
            self.assertEqual(base64.b64decode(sent.split(",", 1)[1]), image)
            self.assertEqual(base64.b64decode(controller.snapshot()["image"].split(",", 1)[1]), image)
            self.assertTrue((Path(folder) / "steps/step_002/turn/response.json").exists())


class FakeEnv:
    def __init__(self):
        self.episodes = [SimpleNamespace(episode_id=17, scene_id="data/scene/scene.glb",
            instruction=SimpleNamespace(instruction_text="Original"))]
        self.closed = False
        self.actions = []
        self._sim = SimpleNamespace(get_sensor_observations=lambda: {"rgb": self.rgb()})

    def rgb(self):
        return np.full((9, 12, 3), len(self.actions), dtype=np.uint8)

    def reset(self):
        self.episode_over = False
        return {"rgb": self.rgb()}

    def step(self, action):
        self.actions.append(action)
        self.episode_over = action == 0
        return {"rgb": self.rgb()}

    def get_metrics(self):
        return {"success": 0, "spl": 0, "oracle_success": 0, "distance_to_goal": 8.0}

    def close(self):
        self.closed = True


class ManualLoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = ROOT / "src/evaluator.py"
        tree = ast.parse(source.read_text())
        definition = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "VLNEvaluator")
        shared = ModuleType("src.evaluator")
        shared.__dict__.update(json=json, os=__import__("os"), sys=sys, datetime=datetime,
            Image=Image, save_turn_audit=save_turn_audit, images_to_video=lambda *args, **kw: None,
            get_git_commit=lambda: "test", Env=lambda **kwargs: cls.env,
            tqdm=SimpleNamespace(tqdm=lambda **kwargs: SimpleNamespace(update=lambda n: None)))
        exec(compile(ast.Module(body=[definition], type_ignores=[]), str(source), "exec"), shared.__dict__)
        # Load both adapters against the actual loop class without importing Habitat.
        with patch.dict(sys.modules, {"src.evaluator": shared}):
            spec = importlib.util.spec_from_file_location("topics.manual_prompt.resumable", ROOT / "topics/manual_prompt/resumable.py")
            resumable = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(resumable)
            with patch.dict(sys.modules, {"topics.manual_prompt.resumable": resumable}):
                spec = importlib.util.spec_from_file_location("manual_evaluator_test", ROOT / "topics/manual_prompt/evaluator.py")
                manual = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(manual)
        cls.evaluator_cls = manual.ManualEvaluator

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output = patch("sys.stdout", new=io.StringIO())
        self.output.start()
        self.addCleanup(self.output.stop)
        type(self).env = FakeEnv()
        self.controller = ManualController("test", self.tmp.name)

    def evaluator(self):
        evaluator = object.__new__(self.evaluator_cls)
        args = SimpleNamespace(episode_ids="17", episode_range=None, repeat=1,
            eval_split="val_unseen", api_model="fake", api_url="fake", api_max_actions=2,
            api_history_len=10, habitat_config_path=str(ROOT / "config/vln_r2r.yaml"),
            rerun_episode_ids="", resume=True, tag="test")
        evaluator.__dict__.update(args=args, output_path=self.tmp.name, topic_name="manual_prompt",
            topic_dir=str(ROOT / "topics/manual_prompt"), config_path=args.habitat_config_path,
            config=None, split="val_unseen", output_tier="minimal", save_steps=False,
            save_video=False, max_episodes=1, repeat=1, episode_ids={17}, env_num=1,
            api_history_len=10, id_to_action_name={0:"STOP",1:"MOVE_FORWARD",2:"TURN_LEFT",3:"TURN_RIGHT"},
            controller=self.controller, active_attempt=False, current_folder=None)
        evaluator.api_policy = ManualPromptPolicy("fake", "key", "fake", max_actions=2, retry=0)
        evaluator.api_policy.controller = self.controller
        evaluator._build_frame = lambda rgb, *args: rgb
        return evaluator

    def human(self, stop, instructions=None):
        while not stop.is_set():
            with self.controller.condition:
                ready = self.controller.condition.wait_for(
                    lambda: self.controller.state["phase"] in {"waiting", "finished", "interrupted"}, timeout=.1)
                if not ready:
                    continue
                state = self.controller.snapshot()
                if state["phase"] != "waiting":
                    return
                instruction = (instructions[min(state["round"] - 1, len(instructions) - 1)]
                               if instructions else state["draft_instruction"])
                self.controller.submit(state["request_id"], instruction, "test note")

    def run_with_actions(self, batches, on_response=None, instructions=None):
        stop = threading.Event()
        watchdog = threading.Timer(5, self.controller.abort)
        watchdog.daemon = True
        watchdog.start()
        human = threading.Thread(target=self.human, args=(stop, instructions), daemon=True)
        human.start()
        self.addCleanup(stop.set)
        payloads = []
        def response(url, **kwargs):
            payloads.append(kwargs["json"])
            if on_response:
                on_response()
            actions = batches[min(len(payloads)-1, len(batches)-1)]
            return SimpleNamespace(ok=True, raise_for_status=lambda: None,
                                   json=lambda: {"actions": actions, "reason": "test"})
        try:
            with patch("src.policy_base.requests.post", side_effect=response):
                summary = self.evaluator().eval_action()
            return summary, payloads
        finally:
            watchdog.cancel()
            stop.set()
            human.join(3)

    def test_waits_at_model_rounds_and_stop_finishes(self):
        result, calls = self.run_with_actions([["MOVE_FORWARD","MOVE_FORWARD"],["TURN_LEFT"],["STOP"]])
        folder = Path(self.tmp.name) / "episodes/scene_17"
        edits = [json.loads(line) for line in (folder / "manual_edits.jsonl").read_text().splitlines()]
        self.assertEqual([r["step"] for r in edits], [0,2,3])
        self.assertEqual(self.env.actions, [1,1,2,0])
        self.assertEqual(result["episodes_completed"], 1)
        self.assertEqual(self.controller.snapshot()["result"]["termination_source"], "model_stop")
        self.assertEqual(self.controller.snapshot()["result"]["distance_to_goal"], 8.0)
        self.assertIsNotNone(self.controller.snapshot()["diagnostic_image"])
        self.assertEqual(base64.b64decode(self.controller.snapshot()["image"].split(",",1)[1]),
                         (folder / "final_rgb.jpg").read_bytes())

    def test_step_limit_does_not_request_a_51st_human_confirmation(self):
        result, calls = self.run_with_actions([["MOVE_FORWARD","MOVE_FORWARD"]])
        self.assertEqual(len(calls), 50)
        self.assertEqual(len(self.env.actions), 101)
        self.assertEqual(self.controller.snapshot()["result"]["termination_source"], "step_limit")

    def test_step_details_include_exact_instruction_only_at_model_calls(self):
        instructions = ["Turn right past the table.\nThen go forward.", "Stop beside the doorway."]
        result, calls = self.run_with_actions([["TURN_RIGHT", "MOVE_FORWARD"], ["STOP"]],
                                              instructions=instructions)
        path = Path(self.tmp.name) / "episodes/scene_17/episode_summary.json"
        summary = json.loads(path.read_text())
        steps = summary["step_details"]
        self.assertEqual(summary["instruction"], "Original")
        self.assertEqual([r["step"] for r in steps if r["from_api_call"]], [0, 2])
        self.assertEqual(steps[0]["instruction"], instructions[0])
        self.assertNotIn("instruction", steps[1])
        self.assertEqual(steps[2]["instruction"], instructions[1])
        for text, payload in zip(instructions, calls):
            self.assertIn("Instruction: " + text, payload["messages"][0]["content"][0]["text"])
        self.assertNotIn("test note", steps[0]["instruction"])

    def test_manual_stop_while_waiting_executes_stop_without_model_request(self):
        def force():
            state = waiting(self.controller)
            self.controller.request_stop(state["request_id"], "结束测试")
        human = threading.Thread(target=force, daemon=True)
        human.start()
        with patch("src.policy_base.requests.post") as post:
            result = self.evaluator().eval_action()
        human.join(3)
        post.assert_not_called()
        self.assertEqual(self.env.actions, [0])
        self.assertEqual(result["episodes_completed"], 1)
        self.assertEqual(self.controller.snapshot()["result"]["termination_source"], "manual_stop")
        self.assertEqual(self.controller.snapshot()["result"]["api_failures"], 0)
        summary = json.loads((Path(self.tmp.name) / "episodes/scene_17/episode_summary.json").read_text())
        self.assertFalse(summary["step_details"][0]["from_api_call"])
        self.assertNotIn("instruction", summary["step_details"][0])

    def test_manual_stop_during_model_call_discards_returned_movement(self):
        result, calls = self.run_with_actions([["MOVE_FORWARD", "MOVE_FORWARD"]],
            on_response=lambda: self.controller.request_stop(self.controller.snapshot()["request_id"]))
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.env.actions, [0])
        self.assertEqual(result["episodes_completed"], 1)
        self.assertEqual(self.controller.snapshot()["result"]["termination_source"], "manual_stop")
        raw = json.loads((Path(self.tmp.name) / "episodes/scene_17/steps/step_000/turn/response.json").read_text())
        self.assertEqual(raw["actions"], ["MOVE_FORWARD", "MOVE_FORWARD"])

    def test_manual_stop_between_batch_actions_discards_second_action(self):
        record_action = self.controller.action_executed
        def request_after_first(action, total_steps):
            record_action(action, total_steps)
            if total_steps == 1:
                self.controller.request_stop(self.controller.snapshot()["request_id"])
        self.controller.action_executed = request_after_first
        result, calls = self.run_with_actions([["MOVE_FORWARD", "MOVE_FORWARD"]])
        self.assertEqual(self.env.actions, [1, 0])
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["episodes_completed"], 1)
        self.assertEqual(self.controller.snapshot()["result"]["termination_source"], "manual_stop")

    def test_invalid_model_response_is_retried_and_human_logs_are_archived(self):
        result, calls = self.run_with_actions([[]])
        self.assertEqual(result["episodes_pending"], 1)
        self.assertEqual(self.controller.snapshot()["result"]["termination_source"], "api_error")
        type(self).env = FakeEnv()
        self.controller = ManualController("test", self.tmp.name)
        result, calls = self.run_with_actions([["STOP"]])
        self.assertEqual(result["episodes_completed"], 1)
        self.assertEqual(result["episodes_pending"], 0)
        archives = list((Path(self.tmp.name) / "attempts").glob("*/*/*/manual_edits.jsonl"))
        self.assertEqual(len(archives), 1)
        self.assertEqual(len((Path(self.tmp.name) / "episodes.jsonl").read_text().splitlines()), 1)

    def test_interrupt_wait_is_pending_and_never_moves(self):
        errors = []
        def run():
            try:
                self.evaluator().eval_action()
            except BaseException as e:
                errors.append(e)
        runner = threading.Thread(target=run, daemon=True)
        runner.start()
        waiting(self.controller)
        self.controller.abort()
        runner.join(3)
        self.assertFalse(runner.is_alive())
        self.assertIsInstance(errors[0], ManualAbort)
        self.assertEqual(self.env.actions, [])
        summary = json.loads((Path(self.tmp.name) / "summary.json").read_text())
        self.assertEqual(summary["episodes_pending"], 1)
        record = json.loads((Path(self.tmp.name) / "episodes.jsonl").read_text())
        self.assertEqual(record["termination_source"], "human_interrupted")
        self.assertTrue(self.env.closed)


if __name__ == "__main__":
    unittest.main()
