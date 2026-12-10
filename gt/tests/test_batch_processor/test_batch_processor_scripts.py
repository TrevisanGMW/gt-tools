"""Tests for Batch Processor task script samples."""

import unittest

from gt.tools.batch_processor.tasks import task_utils


class TestBatchProcessorScripts(unittest.TestCase):
    """Tests that task sample scripts are dynamically discoverable."""

    def test_task_sample_scripts_are_discoverable_and_readable(self):
        """Ensures each initial example is located in its task sample directory."""
        expected_samples = (
            ("external_blender", "import_file_export_fbx.py", "open_input_file(input_path)"),
            ("external_cascadeur", "casc_move_a_to_b_linear.py", "Interpolation.LINEAR"),
            ("external_cascadeur", "casc_move_a_to_b_ai.py", "Interpolation.AI"),
            ("external_cascadeur", "casc_move_a_to_b_ai_physics.py", "trajectory_main_alpha"),
            ("external_cascadeur", "fbx_move_a_to_b_linear.py", "import_animation_to_selected_objects(input_path)"),
            ("external_cascadeur", "inbetween_frame_ranges.py", "Interpolation.AI"),
            ("external_cascadeur", "apply_auto_physics.py", "work_on_interval"),
            ("external_cascadeur", "fbx_move_a_to_b_ai.py", "Interpolation.AI"),
            ("external_cascadeur", "fbx_move_a_to_b_ai_physics.py", "trajectory_main_alpha"),
            ("external_mobu", "strip_geometry_export_fbx.py", "BATCH_INPUT"),
            ("external_unreal", "import_fbx_export_fbx.py", "import unreal"),
            ("hik_retarget", "print_post_retarget_context.py", "import maya.cmds as cmds"),
            ("hik_retarget", "print_pre_bake_context.py", "import maya.cmds as cmds"),
            ("hik_retarget", "smooth_rotation_pops.py", "def smooth_rotation_pops("),
            ("maya_import", "print_import_context.py", "import maya.cmds as cmds"),
            ("python_script", "print_batch_context.py", "environment_variables"),
            ("export_fbx", "select_root_joints_and_hierarchy.py", "hierarchy=True"),
            ("validate_scene", "print_pre_validation_context.py", "validation_scope"),
            ("validate_scene", "select_geometry_under_group.py", "cmds.select"),
        )

        for sample_directory, expected_relative_path, expected_content in expected_samples:
            script_samples = task_utils.get_script_samples(sample_directory)
            sample_by_path = {
                sample["relative_path"].replace("\\", "/"): sample["path"]
                for sample in script_samples
            }

            self.assertIn(expected_relative_path, sample_by_path)
            script_text = task_utils.load_script_file(sample_by_path[expected_relative_path])
            self.assertIn(expected_content, script_text)

    def test_task_sample_directories_do_not_escape_scripts_root(self):
        """Ensures task sample lookup stays inside the packaged scripts directory."""
        expected = ""
        result = task_utils.get_script_samples_directory("../outside")

        self.assertEqual(expected, result)


if __name__ == "__main__":
    unittest.main()
