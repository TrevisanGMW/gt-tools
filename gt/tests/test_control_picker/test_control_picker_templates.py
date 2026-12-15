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
from gt.core.control_picker import picker_serialization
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

    def test_quadruped_body_control_coverage(self):
        """Checks dedicated buttons and Select All against the Quadruped rig."""
        paths = {entry["name"]: entry["path"] for entry in templates.list_package_templates()}
        project = picker_serialization.read_project_file(paths["Quadruped Body"])
        self.assertEqual([], picker_serialization.validate_project(project))
        buttons = [element for _, element in project.iter_effective_elements() if element.is_button()]
        center = (
            "global", "globalOffset", "root", "direction", "hips", "hips_IK", "spine01", "spine01_IK",
            "chest", "chest_IK", "neck01", "neck02", "head", "headOffset",
        )
        leg = (
            "Leg", "UpperLeg", "LowerLeg", "Paw", "Ball", "Toes",
            "LowerLeg_IK", "Paw_IK", "Ball_IK", "Toes_IK", "Toes_IKRotation",
        )
        expected = {f"C_{name}_CTRL" for name in center}
        expected.update(f"C_tail{index:02d}_CTRL" for index in range(1, 9))
        for side in ("L", "R"):
            expected.update((f"{side}_ear_CTRL", f"{side}_frontScapula_CTRL"))
            for region in ("front", "rear"):
                expected.update(f"{side}_{region}{suffix}_CTRL" for suffix in leg)

        dedicated = [button.targets[0] for button in buttons if len(button.targets) == 1]
        self.assertCountEqual(expected | {"controls"}, dedicated)
        select_all = next(button for button in buttons if button.text["content"] == "SELECT ALL")
        self.assertCountEqual(expected, select_all.targets)

    def test_quadruped_leg_switch_click(self):
        """Checks that a plain click toggles only the corresponding leg switch."""
        paths = {entry["name"]: entry["path"] for entry in templates.list_package_templates()}
        project = picker_serialization.read_project_file(paths["Quadruped Body"])
        switches = {
            element.name: element
            for _, element in project.iter_effective_elements()
            if element.text["content"] == "Switch"
        }
        self.assertCountEqual(["L_frontLeg", "R_frontLeg", "L_rearLeg", "R_rearLeg"], switches)
        for name, button in switches.items():
            with self.subTest(name=name):
                actions = button.get_actions_for_trigger("click")
                self.assertEqual(1, len(actions))
                action = actions[0]
                self.assertEqual("toggle_attribute", action.type)
                self.assertEqual("influenceSwitch", action.parameters["attribute"])
                self.assertEqual([f"{name}_CTRL"], action.parameters.get("targets") or button.targets)


if __name__ == "__main__":
    unittest.main()
