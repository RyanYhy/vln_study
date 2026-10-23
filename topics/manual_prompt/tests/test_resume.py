"""Checkpoint and evaluation-loop tests without Habitat, GPU or model calls."""
import ast
from datetime import datetime
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from topics.manual_prompt.resume import (
    Checkpoint, atomic_json, completed, find_previous_run, settings_match,
)

ROOT = Path(__file__).resolve().parents[3]


def record(ep=1, success=0, failures=0):
    return {"scene_id": "scene", "episode_id": ep, "repeat": 1,
            "success": success, "spl": success * 0.5, "oracle_success": success,
            "distance_to_goal": 4.0, "total_steps": 1, "api_failures": failures}


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        output = patch("sys.stdout", new=io.StringIO())
        output.start()
        self.addCleanup(output.stop)
        self.settings = {"topic": "manual_prompt", "split": "val_unseen",
                         "episode_ids": [1, 4], "repeat": 1}

    def test_navigation_failure_is_completed(self):
        self.assertTrue(completed(record(success=0)))
        self.assertFalse(completed(record(failures=1)))

    def test_retry_replaces_record_and_cumulative_metrics(self):
        checkpoint = Checkpoint(self.path, self.settings)
        checkpoint.save(record(1, success=1))
        checkpoint.save(record(4, failures=1))
        self.assertEqual(checkpoint.summary()["episodes_pending"], 1)
        checkpoint = Checkpoint(self.path, self.settings)
        self.assertTrue(checkpoint.done("scene", 1, 1))
        self.assertFalse(checkpoint.done("scene", 4, 1))
        checkpoint.save(record(4, success=0))
        self.assertEqual(checkpoint.summary()["episodes_completed"], 2)
        self.assertEqual(checkpoint.summary()["success_rate"], 0.5)
        self.assertEqual(len((self.path / "episodes.jsonl").read_text().splitlines()), 2)

    def test_partial_tail_and_duplicate_legacy_records(self):
        source = self.path / "episodes.jsonl"
        source.write_text(json.dumps(record(failures=1)) + "\n" +
                          json.dumps(record()) + '\n{"episode_id":')
        checkpoint = Checkpoint(self.path, self.settings)
        self.assertTrue(checkpoint.done("scene", 1, 1))
        checkpoint.save(record(4))
        self.assertEqual(len(source.read_text().splitlines()), 2)

    def test_legacy_api_fallback_stop_is_retried(self):
        (self.path / "episodes.jsonl").write_text(json.dumps(record()) + "\n")
        atomic_json(self.path / "episodes/scene_1/steps/step_000/turn/manifest.json",
                    {"parse_method": "api_error"})
        self.assertFalse(Checkpoint(self.path, self.settings).done("scene", 1, 1))

    def test_repeat_results_are_separate(self):
        settings = dict(self.settings, episode_ids=[1], repeat=2)
        checkpoint = Checkpoint(self.path, settings)
        checkpoint.save(record())
        self.assertEqual(checkpoint.summary()["episodes_pending"], 1)
        checkpoint.save(dict(record(), repeat=2))
        self.assertEqual(checkpoint.summary()["episodes_completed"], 2)

    def test_find_matching_legacy_tag_and_reject_changed_settings(self):
        path = self.path / "2026-10-13_1200_first_instruction_50"
        atomic_json(path / "meta.json", self.settings)
        self.assertEqual(find_previous_run(self.path, "first_instruction_50", self.settings), path)
        self.assertIsNone(find_previous_run(self.path, "other", self.settings))
        self.assertIsNone(find_previous_run(self.path, "first_instruction_50",
                                            dict(self.settings, episode_ids=[1])))
        self.assertFalse(settings_match(dict(self.settings, policy_sha256="old"),
                                        dict(self.settings, policy_sha256="new")))


class FakeEnv:
    def __init__(self, interrupt_ep=None):
        self.episodes = [SimpleNamespace(episode_id=ep, scene_id="data/scene/scene.glb",
                        instruction=SimpleNamespace(instruction_text=f"instruction {ep}"))
                         for ep in (1, 4)]
        self.started = []
        self.interrupt_ep = interrupt_ep
        self.closed = False

    def reset(self):
        self.started.append(self.current_episode.episode_id)
        if self.current_episode.episode_id == self.interrupt_ep:
            raise KeyboardInterrupt()
        self.episode_over = False
        return {"rgb": None}

    def step(self, action):
        self.episode_over = True
        return {"rgb": None}

    def get_metrics(self):
        return {"success": 0, "spl": 0, "oracle_success": 0, "distance_to_goal": 4.0}

    def close(self):
        self.closed = True


class LoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Execute the actual shared class, omitting imports that require Habitat.
        source = ROOT / "src/evaluator.py"
        tree = ast.parse(source.read_text())
        definition = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "VLNEvaluator")
        cls.shared = ModuleType("src.evaluator")
        cls.shared.__dict__.update(json=json, os=__import__("os"), sys=sys, datetime=datetime,
                                   get_git_commit=lambda: "test", Env=lambda **kw: cls.env,
                                   tqdm=SimpleNamespace(tqdm=lambda **kw: SimpleNamespace(update=lambda n: None)))
        exec(compile(ast.Module(body=[definition], type_ignores=[]), str(source), "exec"),
             cls.shared.__dict__)
        spec = importlib.util.spec_from_file_location("resume_adapter_test", ROOT / "topics/manual_prompt/resumable.py")
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"src.evaluator": cls.shared}):
            spec.loader.exec_module(module)
        cls.evaluator_cls = module.ResumableEvaluator

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        output = patch("sys.stdout", new=io.StringIO())
        output.start()
        self.addCleanup(output.stop)

    def evaluator(self, errors=False, invalid=False, rerun=""):
        evaluator = object.__new__(self.evaluator_cls)
        args = SimpleNamespace(episode_ids="1,4", episode_range=None, repeat=1,
                               eval_split="val_unseen", api_model="fake", api_url="fake",
                               api_max_actions=2, api_history_len=10,
                               habitat_config_path=str(ROOT / "config/vln_r2r.yaml"),
                               rerun_episode_ids=rerun, resume=True, tag="test")
        evaluator.__dict__.update(args=args, output_path=self.tmp.name, topic_name="manual_prompt",
            topic_dir=str(ROOT / "topics/manual_prompt"), config_path=args.habitat_config_path,
            config=None, split="val_unseen", output_tier="minimal", save_steps=False,
            save_video=False, max_episodes=50, repeat=1, episode_ids={1, 4}, env_num=1,
            api_history_len=10, id_to_action_name={0: "STOP"})
        turn = SimpleNamespace(action_ids=[0], reason="", parse_method="api_error" if errors else "json",
                               raw_response={"actions": [] if invalid else ["STOP"]})
        evaluator.api_policy = SimpleNamespace(predict_turn=lambda **kw: turn,
            parse_api_response=lambda data: (data["actions"], "", "json"),
            normalize_action=lambda action: action if action == "STOP" else "")
        return evaluator

    def test_interrupt_resume_skip_completed_and_noop(self):
        type(self).env = FakeEnv(interrupt_ep=4)
        with self.assertRaises(KeyboardInterrupt):
            self.evaluator().eval_action()
        self.assertTrue(self.env.closed)
        self.assertEqual(json.loads((Path(self.tmp.name) / "summary.json").read_text())["episodes_completed"], 1)
        type(self).env = FakeEnv()
        result = self.evaluator().eval_action()
        self.assertEqual(self.env.started, [4])
        self.assertEqual(result["episodes_completed"], 2)
        type(self).env = FakeEnv()
        self.evaluator().eval_action()
        self.assertEqual(self.env.started, [])

    def test_api_errors_and_invalid_actions_are_retried(self):
        type(self).env = FakeEnv()
        result = self.evaluator(errors=True).eval_action()
        self.assertEqual(result["episodes_pending"], 2)
        type(self).env = FakeEnv()
        result = self.evaluator(invalid=True).eval_action()
        self.assertEqual(result["episodes_pending"], 2)
        type(self).env = FakeEnv()
        result = self.evaluator().eval_action()
        self.assertEqual(self.env.started, [1, 4])
        self.assertEqual(result["episodes_pending"], 0)
        self.assertTrue(list((Path(self.tmp.name) / "attempts").glob("*/*/*")))

    def test_interrupted_forced_retry_becomes_pending(self):
        type(self).env = FakeEnv()
        self.evaluator().eval_action()
        type(self).env = FakeEnv(interrupt_ep=1)
        with self.assertRaises(KeyboardInterrupt):
            self.evaluator(rerun="1").eval_action()
        type(self).env = FakeEnv()
        result = self.evaluator().eval_action()
        self.assertEqual(self.env.started, [1])
        self.assertEqual(result["episodes_completed"], 2)

    def test_new_episode_in_same_tag_keeps_previous_results(self):
        type(self).env = FakeEnv()
        first = self.evaluator()
        first.args.episode_ids = "1"
        first.episode_ids = {1}
        first.eval_action()
        type(self).env = FakeEnv()
        second = self.evaluator()
        second.args.episode_ids = "4"
        second.episode_ids = {4}
        result = second.eval_action()
        self.assertEqual(self.env.started, [4])
        self.assertEqual(result["episodes_completed"], 2)
        self.assertEqual(result["episodes_expected"], 2)
        meta = json.loads((Path(self.tmp.name) / "meta.json").read_text())
        self.assertEqual(meta["episode_ids"], [1, 4])

    def test_completed_selection_skips_other_pending_episodes(self):
        type(self).env = FakeEnv(interrupt_ep=4)
        with self.assertRaises(KeyboardInterrupt):
            self.evaluator().eval_action()
        type(self).env = FakeEnv()
        selected = self.evaluator()
        selected.args.episode_ids = "1"
        selected.episode_ids = {1}
        result = selected.eval_action()
        self.assertEqual(self.env.started, [])
        self.assertEqual(result["episodes_pending"], 1)

    def test_no_resume_reruns_only_selected_episode_and_archives_it(self):
        type(self).env = FakeEnv()
        self.evaluator().eval_action()
        type(self).env = FakeEnv()
        selected = self.evaluator()
        selected.args.episode_ids = "4"
        selected.episode_ids = {4}
        selected.args.resume = False
        result = selected.eval_action()
        self.assertEqual(self.env.started, [4])
        self.assertEqual(result["episodes_completed"], 2)
        self.assertTrue(list((Path(self.tmp.name) / "attempts/scene_4").glob("*/*")))


if __name__ == "__main__":
    unittest.main()
