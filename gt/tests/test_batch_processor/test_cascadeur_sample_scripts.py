"""
Unit tests for the pure helpers in the Cascadeur sample scripts.

The samples run inside Cascadeur (they import csc, pycsc, and numpy at the top), so
only the helper functions and constants are compiled here, read from the script
source without running it.
"""

import ast
import os
import re
import sys
import unittest

# Import Tested Scripts
test_dir = os.path.dirname(__file__)
tests_dir = os.path.dirname(test_dir)
package_root_dir = os.path.dirname(tests_dir)
for to_append in [package_root_dir, tests_dir]:
    if to_append not in sys.path:
        sys.path.append(to_append)
from gt.tools.batch_processor.tasks import task_utils

PURE_FUNCTION_NAMES = (
    "pick_value",
    "parse_switch",
    "parse_strength",
    "check_frame_ranges",
    "parse_frame_ranges",
    "build_physics_settings",
    "get_apply_button",
    "get_physics_wait",
)


def load_pure_helpers(script_name):
    """Compiles the constants and pure helper functions of a Cascadeur sample script.

    Args:
        script_name (str): Script file name inside the external_cascadeur samples folder.

    Returns:
        dict: Namespace with the compiled constants and functions.
    """
    script_samples = task_utils.get_script_samples("external_cascadeur")
    sample_by_path = {sample["relative_path"].replace("\\", "/"): sample["path"] for sample in script_samples}
    script_text = task_utils.load_script_file(sample_by_path[script_name])
    module = ast.parse(script_text)
    kept_nodes = []
    for node in module.body:
        is_constant = isinstance(node, ast.Assign) and all(
            isinstance(target, ast.Name) and target.id.isupper() for target in node.targets
        )
        is_pure_function = isinstance(node, ast.FunctionDef) and node.name in PURE_FUNCTION_NAMES
        if is_constant or is_pure_function:
            kept_nodes.append(node)
    namespace = {"re": re}
    exec(compile(ast.Module(body=kept_nodes, type_ignores=[]), script_name, "exec"), namespace)
    return namespace


class CascadeurSampleHelperTests:
    """Shared tests for the helpers that both AutoPhysics samples define."""

    script_name = ""
    ranges_setting_name = ""

    def setUp(self):
        """Compiles the helpers of the script under test."""
        self.helpers = load_pure_helpers(self.script_name)

    def test_parse_frame_ranges_from_list(self):
        """Ensures (start, end) pairs from the SETTINGS block are sorted."""
        expected = [(5, 9), (100, 140)]
        result = self.helpers["parse_frame_ranges"]([(100, 140), [5, 9]])

        self.assertEqual(expected, result)

    def test_parse_frame_ranges_from_text(self):
        """Ensures project variable text is read with commas, semicolons, and colons."""
        expected = [(5, 9), (20, 45), (90, 120)]
        result = self.helpers["parse_frame_ranges"]("90 - 120; 20-45, 5:9")

        self.assertEqual(expected, result)

    def test_parse_frame_ranges_allows_shared_end_frames(self):
        """Ensures neighbouring ranges may share their end frame."""
        expected = [(10, 20), (20, 30)]
        result = self.helpers["parse_frame_ranges"]("20-30, 10-20")

        self.assertEqual(expected, result)

    def test_parse_frame_ranges_empty(self):
        """Ensures an empty list or blank text gives no ranges."""
        expected = [[], []]
        result = [self.helpers["parse_frame_ranges"]([]), self.helpers["parse_frame_ranges"]("  ")]

        self.assertEqual(expected, result)

    def test_parse_frame_ranges_rejects_bad_ranges(self):
        """Ensures reversed, overlapping, single-frame, negative, and malformed ranges fail."""
        for value in ("30-10", "10-10", "10-30, 20-40", "12", "a-b", "-5-10",
                      [(30, 10)], [(-5, 10)], [(1, 2, 3)], ["10-20"], [("a", 4)]):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.helpers["parse_frame_ranges"](value)

    def test_build_physics_settings_defaults(self):
        """Ensures the SETTINGS block values (Cascadeur's defaults) are written."""
        expected = {
            "MainSettings": {
                "is_need_physics_corrector": True,
                "physics_main_alpha": 100.0,
                "is_need_compensation_motion": True,
                "compensation_main_alpha": 50.0,
                "is_need_separation_of_motion": True,
                "separation_main_alpha": 50.0,
                "is_need_secondary_motion": True,
                "secondary_main_alpha": 50.0,
                "is_need_rotation_smoothness": True,
                "rotation_main_alpha": 50.0,
                "is_need_trajectory_smoothness": True,
                "trajectory_main_alpha": 50.0,
                "is_need_fix_collisions": True,
            },
            "PhysicsSettings": {"work_on_interval": False},
        }
        result = self.helpers["build_physics_settings"]({"cascadeur-physics-strength": " "})

        self.assertEqual(expected, result)

    def test_build_physics_settings_project_variables_override(self):
        """Ensures non-empty project variables replace the SETTINGS block values."""
        expected = {
            "is_need_trajectory_smoothness": True,
            "trajectory_main_alpha": 0.0,
            "is_need_secondary_motion": False,
            "is_need_fix_collisions": False,
            "work_on_interval": True,
        }
        settings = self.helpers["build_physics_settings"](
            {
                "cascadeur-physics-trajectory-smoothness": "0",
                "cascadeur-physics-secondary-motion": "off",
                "cascadeur-physics-fix-collisions": "false",
                "cascadeur-physics-work-on-interval": "yes",
            }
        )
        main_settings = settings["MainSettings"]
        result = {
            "is_need_trajectory_smoothness": main_settings["is_need_trajectory_smoothness"],
            "trajectory_main_alpha": main_settings["trajectory_main_alpha"],
            "is_need_secondary_motion": main_settings["is_need_secondary_motion"],
            "is_need_fix_collisions": main_settings["is_need_fix_collisions"],
            "work_on_interval": settings["PhysicsSettings"]["work_on_interval"],
        }

        self.assertEqual(expected, result)
        self.assertNotIn("secondary_main_alpha", main_settings)

    def test_parse_strength_values(self):
        """Ensures numbers set a strength, and False or off turn that part off."""
        expected = [(True, 80.0), (True, 1.0), (False, None), (False, None), (True, None)]
        result = [
            self.helpers["parse_strength"](value, "PHYSICS_STRENGTH") for value in (80, "1", False, "off", True)
        ]

        self.assertEqual(expected, result)

    def test_parse_strength_rejects_bad_values(self):
        """Ensures out-of-range and unknown strengths fail."""
        for value in (120, -1, "strong"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.helpers["parse_strength"](value, "PHYSICS_STRENGTH")

    def test_build_physics_settings_rejects_bad_switch(self):
        """Ensures an unknown on/off value fails."""
        with self.assertRaises(ValueError):
            self.helpers["build_physics_settings"]({"cascadeur-physics-fix-collisions": "maybe"})

    def test_get_apply_button(self):
        """Ensures apply-to values map to the dialog button labels."""
        expected = ["All Frames", "Only keys", "Only keys"]
        result = [self.helpers["get_apply_button"](value) for value in ("All Frames", "only_keys", "only-keys")]

        self.assertEqual(expected, result)

    def test_get_apply_button_rejects_unknown_value(self):
        """Ensures an unknown apply-to value fails."""
        with self.assertRaises(ValueError):
            self.helpers["get_apply_button"]("selected frames")

    def test_get_physics_wait(self):
        """Ensures the wait is read from numbers or text and is at least one second."""
        expected = [10.0, 2.5, 1.0]
        result = [self.helpers["get_physics_wait"](value) for value in (10, "2.5", 0)]

        self.assertEqual(expected, result)

    def test_settings_block_defaults_are_valid(self):
        """Ensures the values shipped in the SETTINGS block pass their own checks."""
        expected = "All Frames"
        result = self.helpers["get_apply_button"](self.helpers["PHYSICS_APPLY_TO"])

        self.assertEqual(expected, result)
        self.helpers["parse_frame_ranges"](self.helpers[self.ranges_setting_name])


class TestInbetweenFrameRangesHelpers(CascadeurSampleHelperTests, unittest.TestCase):
    """Tests the helpers of inbetween_frame_ranges.py."""

    script_name = "inbetween_frame_ranges.py"
    ranges_setting_name = "FRAME_RANGES"


class TestApplyAutoPhysicsHelpers(CascadeurSampleHelperTests, unittest.TestCase):
    """Tests the helpers of apply_auto_physics.py."""

    script_name = "apply_auto_physics.py"
    ranges_setting_name = "PHYSICS_RANGES"


if __name__ == "__main__":
    unittest.main()
