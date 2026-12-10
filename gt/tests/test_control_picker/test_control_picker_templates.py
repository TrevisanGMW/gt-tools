import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

# Import Tested Script
tools_root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
if tools_root_dir not in sys.path:
    sys.path.append(tools_root_dir)
from gt.tools.control_picker import control_picker_templates as templates


class TestControlPickerTemplates(unittest.TestCase):
    """Checks template discovery and naming."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="gt_control_picker_templates_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def create_file(self, file_name):
        file_path = os.path.join(self.temp_dir, file_name)
        with open(file_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("{}")
        return file_path

    def test_user_folders_are_absolute_and_normalized(self):
        maya_dir = "C:/Users/someone/Documents/maya/"
        with mock.patch("gt.utils.system.get_maya_preferences_dir", return_value=maya_dir):
            prefs_dir = templates.get_prefs_dir()
            template_dir = templates.get_user_template_dir()
            shape_dir = templates.get_default_shape_dir()
        expected_prefs_dir = os.path.normpath(os.path.join(maya_dir, "gt-tools", "prefs"))
        self.assertEqual(expected_prefs_dir, prefs_dir)
        self.assertEqual(os.path.join(expected_prefs_dir, "control_picker_templates"), template_dir)
        self.assertEqual(os.path.join(expected_prefs_dir, "control_picker_shapes"), shape_dir)
        self.assertEqual(os.path.normpath(shape_dir), shape_dir)

    def test_format_template_name(self):
        self.assertEqual("Biped Body", templates.format_template_name("Biped Body.picker"))
        self.assertEqual("Metahuman Face", templates.format_template_name("metahuman_face.picker"))

    def test_list_templates_in_dir(self):
        self.create_file("Quadruped Body.picker")
        self.create_file("biped_body.picker")
        self.create_file("notes.txt")
        listed = templates.list_templates_in_dir(self.temp_dir, templates.TEMPLATE_SOURCE_USER)
        self.assertEqual(["Biped Body", "Quadruped Body"], [template["name"] for template in listed])
        self.assertEqual({templates.TEMPLATE_SOURCE_USER}, {template["source"] for template in listed})

    def test_missing_dir_lists_nothing(self):
        self.assertEqual([], templates.list_templates_in_dir(os.path.join(self.temp_dir, "missing"), "user"))
        self.assertEqual([], templates.list_templates_in_dir("", "user"))

    def test_build_user_template_path_sanitizes_name(self):
        with mock.patch.object(templates, "get_user_template_dir", return_value=self.temp_dir):
            expected_path = os.path.join(self.temp_dir, "My Rig.picker")
            self.assertEqual(expected_path, templates.build_user_template_path("My: Rig?"))
            self.assertEqual("", templates.build_user_template_path("  "))

    def test_package_templates_dir_is_inside_tool(self):
        expected_dir = os.path.join(os.path.dirname(os.path.abspath(templates.__file__)), "templates")
        self.assertEqual(expected_dir, templates.get_package_template_dir())


if __name__ == "__main__":
    unittest.main()
