import fcntl
import json
from pathlib import Path
import tempfile
import unittest

from topics.manual_prompt.reorganize import merge_runs, directory_digests
from topics.manual_prompt.resume import atomic_json, group_settings_match, tag_output_path


class GroupingTests(unittest.TestCase):
    def test_same_tag_uses_one_folder_and_episode_selection_can_grow(self):
        self.assertEqual(tag_output_path("results", "p1"), Path("results/p1"))
        self.assertTrue(group_settings_match({"episode_ids": [10], "api_model": "model"},
                                            {"episode_ids": [16], "api_model": "model"}))
        self.assertFalse(group_settings_match({"api_model": "model"}, {"api_model": "other"}))
        for tag in ["", ".", "..", "../p1", "p1/child", "p1\\child"]:
            with self.assertRaises(ValueError):
                tag_output_path("results", tag)

    def source(self, root, name, ep, model="model"):
        source = root / name
        atomic_json(source / "meta.json", {"tag": "p1", "topic": "manual_prompt", "split": "val_unseen",
                                          "episode_ids": [ep], "repeat": 1, "api_model": model})
        record = {"scene_id": "scene", "episode_id": ep, "repeat": 1, "execution_status": "completed",
                  "total_steps": 3, "api_failures": 0, "success": int(ep == 10),
                  "spl": .5 if ep == 10 else 0, "oracle_success": 1, "distance_to_goal": float(ep)}
        (source / "episodes.jsonl").write_text(json.dumps(record) + "\n")
        folder = source / "episodes" / f"scene_{ep}"
        folder.mkdir(parents=True)
        (folder / "manual_edits.jsonl").write_text('final instruction\n')
        (folder / "final_rgb.jpg").write_bytes(bytes([ep, 1, 2]))
        (source / ".resume.lock").touch()
        return source

    def test_merge_preserves_original_files_and_recalculates_summary(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sources = [self.source(root, "2026-10-13_2220_p1", 10), self.source(root, "2026-10-14_1213_p1", 16)]
            before = {p.name: directory_digests(p) for p in sources}
            result = merge_runs(sources, root, "p1")
            target = root / "p1"
            self.assertEqual(result["episode_ids"], [10, 16])
            self.assertEqual(result["summary"]["episodes_completed"], 2)
            self.assertEqual(result["summary"]["success_rate"], .5)
            self.assertEqual(result["summary"]["avg_distance_to_goal"], 13)
            for source in sources:
                self.assertFalse(source.exists())
                archive = target / "source_runs" / source.name
                self.assertEqual(directory_digests(archive), before[source.name])
            self.assertEqual(len((target / "episodes.jsonl").read_text().splitlines()), 2)
            self.assertTrue((target / "episodes/scene_10/manual_edits.jsonl").exists())
            self.assertTrue((target / "episodes/scene_16/final_rgb.jpg").exists())

    def test_incompatible_or_active_sources_are_not_moved(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            a = self.source(root, "a", 10)
            b = self.source(root, "b", 16, model="other")
            with self.assertRaises(ValueError):
                merge_runs([a, b], root, "p1")
            self.assertTrue(a.exists() and b.exists())
            self.assertFalse((root / "p1").exists())
            with open(a / ".resume.lock") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaises(RuntimeError):
                    merge_runs([a, b], root, "p1")
            self.assertTrue(a.exists() and b.exists())
