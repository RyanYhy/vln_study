import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from tools.experiment_io.recording import EpisodeRecorder, write_json
from tools.experiment_viewer.build import build_report, records, update_catalog
from tools.experiment_viewer.__main__ import ReportHandler
from topics.new_baseline.resume import settings_match


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.run = self.base / "run"
        self.output = self.base / "reports"
        self.record = dict(scene_id="scene", episode_id=1, repeat=1, instruction="test", success=0,
            spl=0, oracle_success=0, distance_to_goal=4, total_steps=1, api_failures=0, execution_status="completed")
        write_json(self.run / "meta.json", dict(topic="new_baseline", api_model="fake", split="val_unseen", timestamp="2026-10-23T12:00:00+08:00"))
        write_json(self.run / "summary.json", dict(episodes_completed=1, episodes_expected=1, success_rate=0,
            avg_spl=0, avg_oracle_success=0, avg_distance_to_goal=4))
        (self.run / "episodes.jsonl").write_text(json.dumps(self.record) + "\n")
        self.folder = self.run / "episodes/scene_1"

    def legacy(self):
        write_json(self.folder / "episode_summary.json", dict(self.record, actions=["STOP"], step_details=[dict(step=0, action="STOP", from_api_call=True)]))
        step = self.folder / "steps/step_000"
        step.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (28, 12), "red").save(step / "frame.jpg")
        Image.new("RGB", (16, 12), "red").save(self.folder / "init_rgb.jpg")
        return step

    def test_old_export_is_frozen_private_and_deterministic(self):
        step = self.legacy()
        write_json(step / "turn/manifest.json", dict(parsed_actions=["STOP"], reason="public reason", parse_method="json", images=[]))
        (step / "turn/prompt.txt").write_text("secret full prompt\nAction History: []\n")
        write_json(step / "turn/response.json", {"raw_response": "secret raw response"})
        first = build_report(self.run, self.output)
        self.assertEqual(build_report(self.run, self.output), first)
        episode = json.loads((first / "episodes/episode_0000.json").read_text())
        self.assertEqual(episode["calls"][0]["reason"], "public reason")
        self.assertEqual(episode["calls"][0]["input_history"], [])
        self.assertTrue(episode["steps"][0]["observation"])
        for path in first.rglob("*"):
            if path.is_file() and path.suffix in (".json", ".html", ".csv"):
                self.assertNotIn("secret full prompt", path.read_text(encoding="utf-8-sig"))
                self.assertNotIn("secret raw response", path.read_text(encoding="utf-8-sig"))
        (step / "turn/prompt.txt").write_text("changed")
        second = build_report(self.run, self.output)
        self.assertNotEqual(first, second)
        update_catalog(self.output)
        self.assertEqual(len(json.loads((self.output / "catalog.json").read_text())), 2)
        self.assertTrue(first.exists())

    def test_summary_mismatch_is_rejected(self):
        self.legacy()
        write_json(self.run / "summary.json", {"episodes_completed": 2})
        with self.assertRaisesRegex(ValueError, "completion count"):
            build_report(self.run, self.output)

    def test_description_is_visible_in_catalog_and_override_keeps_source_unchanged(self):
        self.legacy()
        meta = json.loads((self.run / "meta.json").read_text())
        meta["description"] = "只将历史 action 改为历史图片"
        write_json(self.run / "meta.json", meta)
        original = (self.run / "meta.json").read_bytes()
        first = build_report(self.run, self.output)
        self.assertEqual(json.loads((first / "report.json").read_text())["description"], meta["description"])
        second = build_report(self.run, self.output, description="补充本轮对照条件")
        self.assertNotEqual(first, second)
        self.assertEqual((self.run / "meta.json").read_bytes(), original)
        update_catalog(self.output)
        descriptions = {e["description"] for e in json.loads((self.output / "catalog.json").read_text())}
        self.assertEqual(descriptions, {meta["description"], "补充本轮对照条件"})

    def test_v2_repeated_images_stay_in_each_step(self):
        write_json(self.run / "meta.json", dict(topic="new_baseline", format_version=2))
        recorder = EpisodeRecorder(self.folder, self.record)
        image = Image.new("RGB", (16, 12), "red")
        for step in (0, 1):
            recorder.observe(step, image, {})
            recorder.executing(step, "STOP", "system")
            recorder.executed(step, {})
        recorder.finish(self.record, "model_stop")
        self.assertEqual((self.folder / "steps/step_000/observation.jpg").read_bytes(),
                         (self.folder / "steps/step_001/observation.jpg").read_bytes())
        dest = build_report(self.run, self.output, plugin="multi-image")
        data = json.loads((dest / "episodes/episode_0000.json").read_text())
        self.assertEqual(len(data["steps"]), 2)
        self.assertNotEqual(data["steps"][0]["observation"], data["steps"][1]["observation"])

    def test_report_output_cannot_overwrite_source(self):
        with self.assertRaisesRegex(ValueError, "outside raw"):
            build_report(self.run, self.run / "report")

    def test_format_boundary_prevents_legacy_run_resume(self):
        self.assertFalse(settings_match({}, {"record_format": "v2"}))
        self.assertFalse(settings_match({"record_format": "v2"}, {}))

    def test_records_follow_episode_number(self):
        folder = self.base / "order"
        folder.mkdir()
        lines = [
            dict(scene_id="b", episode_id=10, repeat=1),
            dict(scene_id="a", episode_id=4, repeat=1),
            dict(scene_id="c", episode_id=115, repeat=1),
        ]
        (folder / "episodes.jsonl").write_text("".join(json.dumps(row) + "\n" for row in lines))
        ordered = [row["episode_id"] for row in records(folder)[0]]
        self.assertEqual(ordered, [4, 10, 115])

    def test_server_rejects_escape_and_directory_listing(self):
        handler = object.__new__(ReportHandler)
        handler.directory = str(self.base)
        handler.send_error = lambda status, *args: self.status.append(status)
        for path in ("/../secret", "/%2e%2e/secret", "/run/"):
            self.status = []
            handler.path = path
            self.assertIsNone(handler.send_head())
            self.assertIn(self.status[0], [403, 404])
        secret = self.base.parent / "outside.html"
        (self.base / "linked").mkdir()
        (self.base / "linked/index.html").symlink_to(secret)
        # Even a directory-index symlink must never escape the report root.
        handler.path = "/linked/"
        self.status = []
        handler.send_head()
        self.assertIn(self.status[0], [403, 404])


if __name__ == "__main__":
    unittest.main()
