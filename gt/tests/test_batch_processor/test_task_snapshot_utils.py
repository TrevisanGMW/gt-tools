"""Pure Python checks for snapshot key matching shared by the snapshot tasks."""

import unittest

from gt.tools.batch_processor.tasks import task_anim_layer
from gt.tools.batch_processor.tasks import task_annotation
from gt.tools.batch_processor.tasks import task_clip
from gt.tools.batch_processor.tasks import task_snapshot_utils


class TestSnapshotKeyMatching(unittest.TestCase):
    def test_get_maya_extension_fallback_path(self):
        expected = "walk/walk.mb"
        result = task_snapshot_utils.get_maya_extension_fallback_path("walk/walk.ma")
        self.assertEqual(expected, result)
        expected = "D:/scenes/WALK.MA"
        result = task_snapshot_utils.get_maya_extension_fallback_path("D:/scenes/WALK.MB")
        self.assertEqual(expected, result)
        expected = ""
        result = task_snapshot_utils.get_maya_extension_fallback_path("walk/walk.fbx")
        self.assertEqual(expected, result)
        expected = ""
        result = task_snapshot_utils.get_maya_extension_fallback_path("")
        self.assertEqual(expected, result)

    def test_exact_extension_wins_over_fallback(self):
        keys = ["walk/walk.ma", "walk/walk.mb"]
        expected = "walk/walk.mb"
        result = task_snapshot_utils.find_snapshot_key("D:/out/walk/walk.mb", keys)
        self.assertEqual(expected, result)
        expected = "walk/walk.ma"
        result = task_snapshot_utils.find_snapshot_key("D:/out/walk/walk.ma", keys)
        self.assertEqual(expected, result)

    def test_fallback_matches_other_maya_extension(self):
        expected = "walk/walk.ma"
        result = task_snapshot_utils.find_snapshot_key("D:\\out\\walk\\walk.mb", ["walk/walk.ma", "run.mb"])
        self.assertEqual(expected, result)
        expected = "run.mb"
        result = task_snapshot_utils.find_snapshot_key("D:/out/run.ma", ["walk/walk.ma", "run.mb"])
        self.assertEqual(expected, result)

    def test_fallback_respects_folder_boundary(self):
        expected = None
        result = task_snapshot_utils.find_snapshot_key("D:/out/slow_walk.mb", ["walk.ma"])
        self.assertEqual(expected, result)

    def test_fallback_is_limited_to_maya_scenes(self):
        expected = None
        result = task_snapshot_utils.find_snapshot_key("D:/out/walk.fbx", ["walk.ma"])
        self.assertEqual(expected, result)
        expected = None
        result = task_snapshot_utils.find_snapshot_key("D:/out/walk.ma", ["walk.fbx"])
        self.assertEqual(expected, result)

    def test_fallback_uses_entry_key(self):
        expected = "Walk/Walk.ma"
        result = task_snapshot_utils.find_snapshot_key(
            "D:/elsewhere/file.mb", ["Walk/Walk.ma"], entry_key="walk/walk.mb"
        )
        self.assertEqual(expected, result)

    def test_is_maya_extension_fallback_key(self):
        expected = True
        result = task_snapshot_utils.is_maya_extension_fallback_key("D:/out/walk.mb", "walk.ma")
        self.assertEqual(expected, result)
        expected = False
        result = task_snapshot_utils.is_maya_extension_fallback_key("D:/out/walk.MA", "walk.ma")
        self.assertEqual(expected, result)
        expected = False
        result = task_snapshot_utils.is_maya_extension_fallback_key("D:/out/walk.fbx", "walk.ma")
        self.assertEqual(expected, result)

    def test_build_extension_fallback_message(self):
        expected = 'Clip Snapshot: matched "walk/walk.ma" for walk.mb (Maya ASCII/binary fallback)'
        result = task_snapshot_utils.build_extension_fallback_message(
            "Clip Snapshot", "walk/walk.ma", "D:/out/walk/walk.mb"
        )
        self.assertEqual(expected, result)

    def test_report_info_uses_tracker_reporter(self):
        messages = []
        task_snapshot_utils.report_info({"report_message": messages.append}, "matched")
        expected = ["[INFO] matched"]
        self.assertEqual(expected, messages)


class TestSnapshotTaskKeyLookup(unittest.TestCase):
    def test_clip_and_annotation_respect_folder_boundary(self):
        snapshot_data = {"walk.ma": {}, "slow_walk.ma": {}}
        for module in [task_clip, task_annotation]:
            expected = "walk.ma"
            result = module.find_snapshot_key("D:/out/walk.ma", snapshot_data)
            self.assertEqual(expected, result)
            expected = "slow_walk.ma"
            result = module.find_snapshot_key("D:/out/slow_walk.ma", snapshot_data)
            self.assertEqual(expected, result)
            expected = None
            result = module.find_snapshot_key("D:/out/fast_walk.ma", {"walk.ma": {}})
            self.assertEqual(expected, result)

    def test_clip_and_annotation_use_extension_fallback(self):
        snapshot_data = {"walk/walk.ma": {}}
        for module in [task_clip, task_annotation]:
            expected = "walk/walk.ma"
            result = module.find_snapshot_key("D:/out/walk/walk.mb", snapshot_data)
            self.assertEqual(expected, result)

    def test_anim_layer_uses_extension_fallback(self):
        entries = {"walk/walk.mb": "D:/snapshots/walk/walk.mb.json"}
        expected = "walk/walk.mb"
        result = task_anim_layer.find_snapshot_entry_key("walk/walk.ma", "D:/out/walk/walk.ma", entries)
        self.assertEqual(expected, result)


if __name__ == "__main__":
    unittest.main()
