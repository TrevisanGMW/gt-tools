"""Pure Python checks for the Anim Layer Snapshot task and shared snapshot helpers."""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from gt.tools.batch_processor import batch_processor_constants as constants
from gt.tools.batch_processor import batch_processor_modules as modules
from gt.tools.batch_processor import batch_processor_task_base as task_base
from gt.tools.batch_processor.tasks import task_anim_layer
from gt.tools.batch_processor.tasks import task_snapshot_utils


def write_snapshot(file_path, layer_count=1, key_count=2):
    """Writes a minimal snapshot file for summary tests.

    Args:
        file_path (str): Destination snapshot path.
        layer_count (int, optional): Number of layers to store.
        key_count (int, optional): Number of keys stored on each layer.
    """
    layers = [
        {"name": f"fix_{index}", "plugs": [{"node": "ctrl", "attribute": "tx", "curve": {"keys": [{}] * key_count}}]}
        for index in range(layer_count)
    ]
    payload = task_anim_layer.build_snapshot_payload("walk.ma", {}, {}, layers, {})
    task_snapshot_utils.write_json_atomically(file_path, payload)


class TestTaskAnimLayerSnapshot(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="gt_anim_layer_snapshot_test_")
        self.addCleanup(shutil.rmtree, self.temp_dir)
        self.project = mock.MagicMock()
        self.project.resolve_template_path.side_effect = lambda path, task=None: path

    def test_task_is_registered_with_folder_default(self):
        task = modules.create_task(constants.TaskType.ANIM_LAYER_SNAPSHOT)
        expected = "{project-dir}/data/anim_layer_snapshots"
        self.assertEqual(expected, task.settings.get("snapshot_dir"))
        expected = task_anim_layer.ANIM_LAYER_SEVERITY_IGNORE
        self.assertEqual(expected, task.settings.get("missing_snapshot_severity"))

    def test_validate_rejects_json_file_path(self):
        task = task_anim_layer.TaskAnimLayerSnapshot(settings={"snapshot_dir": f"{self.temp_dir}/snapshot.json"})
        result = task.validate(self.project)
        expected = False
        self.assertEqual(expected, result.is_valid())

    def test_validate_load_requires_existing_folder(self):
        missing_dir = os.path.join(self.temp_dir, "missing")
        task = task_anim_layer.TaskAnimLayerSnapshot(
            settings={"snapshot_dir": missing_dir, "mode": task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_LOAD}
        )
        expected = False
        self.assertEqual(expected, task.validate(self.project).is_valid())
        task.settings["mode"] = task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_SAVE
        expected = True
        self.assertEqual(expected, task.validate(self.project).is_valid())

    def test_build_snapshot_file_path_stays_inside_folder(self):
        result = task_anim_layer.build_snapshot_file_path(self.temp_dir, "../C:/walk/./walk_01.ma")
        expected = os.path.join(self.temp_dir, "C_", "walk", "walk_01.ma.json")
        self.assertEqual(expected, result)

    def test_list_and_find_snapshot_entries(self):
        for entry_key in ["walk/walk.ma", "run.ma", "slow_walk.ma"]:
            write_snapshot(task_anim_layer.build_snapshot_file_path(self.temp_dir, entry_key))
        with open(os.path.join(self.temp_dir, ".walk.ma.json.tmp"), "w") as temp_file:
            temp_file.write("{}")
        entries = task_anim_layer.list_snapshot_entries(self.temp_dir)
        expected = ["run.ma", "slow_walk.ma", "walk/walk.ma"]
        self.assertEqual(expected, sorted(entries))
        expected = "walk/walk.ma"
        result = task_anim_layer.find_snapshot_entry_key("WALK/walk.ma", "D:/out/walk/walk.ma", entries)
        self.assertEqual(expected, result)
        expected = "run.ma"
        result = task_anim_layer.find_snapshot_entry_key("other/run.ma", "D:/out/other/run.ma", entries)
        self.assertEqual(expected, result)
        expected = None
        result = task_anim_layer.find_snapshot_entry_key("fast_run.ma", "D:/out/fast_run.ma", entries)
        self.assertEqual(expected, result)

    def test_find_snapshot_key_on_path_boundary_prefers_longest_key(self):
        keys = ["walk.ma", "a/walk.ma", "slow_walk.ma"]
        expected = "a/walk.ma"
        result = task_snapshot_utils.find_snapshot_key_on_path_boundary("X:\\b\\a\\walk.ma", keys)
        self.assertEqual(expected, result)
        expected = "slow_walk.ma"
        result = task_snapshot_utils.find_snapshot_key_on_path_boundary("X:/slow_walk.ma", keys)
        self.assertEqual(expected, result)
        expected = None
        result = task_snapshot_utils.find_snapshot_key_on_path_boundary("X:/a_walk.ma", ["walk.ma"])
        self.assertEqual(expected, result)

    def test_summary_and_status(self):
        task = task_anim_layer.TaskAnimLayerSnapshot(settings={"snapshot_dir": self.temp_dir})
        expected = task_anim_layer.SNAPSHOT_STATUS_EMPTY_FOLDER
        self.assertEqual(expected, task.get_snapshot_status(self.project).get("text"))
        write_snapshot(os.path.join(self.temp_dir, "walk.ma.json"), layer_count=2, key_count=3)
        write_snapshot(os.path.join(self.temp_dir, "sub", "run.ma.json"), layer_count=1, key_count=1)
        expected = {"file_count": 2, "layer_count": 3, "key_count": 7, "unreadable_count": 0}
        self.assertEqual(expected, task.read_snapshot_metadata(self.project))
        expected = task_anim_layer.SNAPSHOT_STATUS_READY
        self.assertEqual(expected, task.get_snapshot_status(self.project).get("text"))
        with open(os.path.join(self.temp_dir, "broken.ma.json"), "w") as broken_file:
            broken_file.write("not json")
        expected = task_anim_layer.SNAPSHOT_STATUS_UNREADABLE_FILES
        self.assertEqual(expected, task.get_snapshot_status(self.project).get("text"))
        task.settings["snapshot_dir"] = os.path.join(self.temp_dir, "missing")
        expected = task_anim_layer.SNAPSHOT_STATUS_NO_FOLDER
        self.assertEqual(expected, task.get_snapshot_status(self.project).get("text"))

    def test_get_time_offset(self):
        expected = [0.0, 9.0, 0.0]
        result = [
            task_anim_layer.get_time_offset({"start": 1, "end": 24}, 10, False),
            task_anim_layer.get_time_offset({"start": 1, "end": 24}, 10, True),
            task_anim_layer.get_time_offset({}, 10, True),
        ]
        self.assertEqual(expected, result)

    def test_report_issue_follows_severity(self):
        warnings = []
        context = {"report_warning": warnings.append}
        task_anim_layer.report_issue(context, task_anim_layer.ANIM_LAYER_SEVERITY_IGNORE, "ignored")
        task_anim_layer.report_issue(context, task_anim_layer.ANIM_LAYER_SEVERITY_WARNING, "warned")
        expected = ["Anim Layer Snapshot: warned"]
        self.assertEqual(expected, warnings)
        with self.assertRaises(RuntimeError):
            task_anim_layer.report_issue(context, task_anim_layer.ANIM_LAYER_SEVERITY_ERROR, "failed")

    def test_snapshot_payload_round_trips_through_json(self):
        snapshot_file = os.path.join(self.temp_dir, "walk.ma.json")
        write_snapshot(snapshot_file, layer_count=1, key_count=4)
        result = task_anim_layer.load_snapshot_file(snapshot_file)
        expected = {"layer_count": 1, "plug_count": 1, "key_count": 4}
        self.assertEqual(expected, result.get("metadata"))
        with open(snapshot_file, "w", encoding="utf-8") as json_file:
            json.dump({"layers": "invalid"}, json_file)
        with self.assertRaises(ValueError):
            task_anim_layer.load_snapshot_file(snapshot_file)

    def test_snapshot_payload_stores_no_absolute_path(self):
        payload = task_anim_layer.build_snapshot_payload("walk/walk.ma", {}, {"start": 1, "end": 24}, [], {})
        expected = False
        self.assertEqual(expected, "source_scene" in payload)
        expected = "walk/walk.ma"
        self.assertEqual(expected, payload.get("entry_key"))

    def test_bypass_mode_skips(self):
        bypass_mode = task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_BYPASS
        task = task_anim_layer.TaskAnimLayerSnapshot(settings={"mode": bypass_mode})
        with self.assertRaises(task_base.TaskSkip):
            task.execute(None, self.project, self.temp_dir, context={"work_items": []})


if __name__ == "__main__":
    unittest.main()
