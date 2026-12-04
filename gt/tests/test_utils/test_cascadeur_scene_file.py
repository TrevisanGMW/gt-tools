"""
Unit tests for editing JSON entries inside Cascadeur scene files.

Real scenes compress entries with Zstandard, which these tests cannot create, so
they use deflate and stored entries and fake an unreadable entry where needed.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

# Import Tested Scripts
tools_root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
if tools_root_dir not in sys.path:
    sys.path.append(tools_root_dir)
import gt.utils.cascadeur_scene_file as scene_file

AUTO_PHYSICS_TEXT = json.dumps(
    {
        "Header": {"Type": "AutoPhysics"},
        "Data": {"MainSettings": {"trajectory_main_alpha": 30.0, "rotation_main_alpha": 20.0}},
    }
)


class TestCascadeurSceneFile(unittest.TestCase):
    """Tests zip entry replacement, settings merges, and entry copying."""

    def setUp(self):
        """Creates a temporary folder with a small scene archive."""
        self.temp_dir = tempfile.mkdtemp(prefix="gt_test_casc_file_")
        self.scene_path = os.path.join(self.temp_dir, "scene.casc")
        with zipfile.ZipFile(self.scene_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("scene/scene.json", '{"objects": [1, 2, 3]}')
            archive.writestr(scene_file.AUTO_PHYSICS_ENTRY, AUTO_PHYSICS_TEXT)
            archive.writestr("project_manifest.json", '{"name": "test"}')

    def tearDown(self):
        """Removes the temporary folder."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def read_entry(self, scene_path, entry_name):
        """Reads an entry with the standard library.

        Args:
            scene_path (str): Archive path.
            entry_name (str): Entry name.

        Returns:
            str: Entry text.
        """
        with zipfile.ZipFile(scene_path) as archive:
            return archive.read(entry_name).decode("utf-8")

    def test_update_merges_settings_and_keeps_other_entries(self):
        output_path = os.path.join(self.temp_dir, "patched.casc")
        updates = {scene_file.AUTO_PHYSICS_ENTRY: {"MainSettings": {"trajectory_main_alpha": 80.0}}}

        result = scene_file.update_scene_json_entries(self.scene_path, updates, output_path)

        expected = []
        self.assertEqual(expected, result["used_defaults"])
        settings = json.loads(self.read_entry(output_path, scene_file.AUTO_PHYSICS_ENTRY))["Data"]["MainSettings"]
        expected = {"trajectory_main_alpha": 80.0, "rotation_main_alpha": 20.0}
        self.assertEqual(expected, settings)
        expected = '{"objects": [1, 2, 3]}'
        self.assertEqual(expected, self.read_entry(output_path, "scene/scene.json"))
        with zipfile.ZipFile(output_path) as archive:
            expected = None
            self.assertEqual(expected, archive.testzip())
            expected = ["scene/scene.json", scene_file.AUTO_PHYSICS_ENTRY, "project_manifest.json"]
            self.assertEqual(expected, archive.namelist())

    def test_update_leaves_source_untouched_when_writing_elsewhere(self):
        with open(self.scene_path, "rb") as scene_handle:
            original_bytes = scene_handle.read()
        updates = {scene_file.AUTO_PHYSICS_ENTRY: {"MainSettings": {"trajectory_main_alpha": 80.0}}}

        scene_file.update_scene_json_entries(self.scene_path, updates, os.path.join(self.temp_dir, "out.casc"))

        with open(self.scene_path, "rb") as scene_handle:
            self.assertEqual(original_bytes, scene_handle.read())

    def test_unreadable_entry_falls_back_to_defaults(self):
        updates = {scene_file.AUTO_PHYSICS_ENTRY: {"MainSettings": {"trajectory_main_alpha": 80.0}}}
        output_path = os.path.join(self.temp_dir, "defaults.casc")

        with mock.patch.object(scene_file, "read_entry_text", return_value=""):
            result = scene_file.update_scene_json_entries(self.scene_path, updates, output_path)

        expected = [scene_file.AUTO_PHYSICS_ENTRY]
        self.assertEqual(expected, result["used_defaults"])
        settings = json.loads(self.read_entry(output_path, scene_file.AUTO_PHYSICS_ENTRY))["Data"]["MainSettings"]
        expected = 80.0
        self.assertEqual(expected, settings["trajectory_main_alpha"])
        expected = 50.0
        self.assertEqual(expected, settings["rotation_main_alpha"])

    def test_missing_entry_raises(self):
        with self.assertRaises(KeyError):
            scene_file.replace_zip_entries(open(self.scene_path, "rb").read(), {"tool/missing.json": b"{}"})

    def test_copy_missing_entries_adds_only_new_entries(self):
        target_path = os.path.join(self.temp_dir, "saved.casc")
        with zipfile.ZipFile(target_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("scene/scene.json", '{"objects": ["new"]}')

        copied = scene_file.copy_missing_entries(self.scene_path, target_path)

        expected = [scene_file.AUTO_PHYSICS_ENTRY, "project_manifest.json"]
        self.assertEqual(expected, copied)
        expected = '{"objects": ["new"]}'
        self.assertEqual(expected, self.read_entry(target_path, "scene/scene.json"))
        self.assertEqual(AUTO_PHYSICS_TEXT, self.read_entry(target_path, scene_file.AUTO_PHYSICS_ENTRY))
        with zipfile.ZipFile(target_path) as archive:
            expected = None
            self.assertEqual(expected, archive.testzip())

    def test_copy_missing_entries_returns_empty_when_complete(self):
        target_path = os.path.join(self.temp_dir, "copy.casc")
        shutil.copy2(self.scene_path, target_path)

        result = scene_file.copy_missing_entries(self.scene_path, target_path)

        expected = []
        self.assertEqual(expected, result)

    def test_merge_settings_merges_nested_dictionaries(self):
        target = {"MainSettings": {"a": 1, "b": 2}, "Other": 5}

        result = scene_file.merge_settings(target, {"MainSettings": {"b": 3}, "New": {"c": 4}})

        expected = {"MainSettings": {"a": 1, "b": 3}, "Other": 5, "New": {"c": 4}}
        self.assertEqual(expected, result)

    def test_not_a_zip_raises_value_error(self):
        with self.assertRaises(ValueError):
            scene_file.read_zip_entries(b"not a zip archive")


if __name__ == "__main__":
    unittest.main()
