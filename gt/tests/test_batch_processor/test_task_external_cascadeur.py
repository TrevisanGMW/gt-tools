"""
Unit tests for the Batch Processor Cascadeur task.

Cascadeur itself is never launched: run_cascadeur_job is replaced by a fake that
returns canned results.
"""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

# Import Tested Scripts
test_dir = os.path.dirname(__file__)
tests_dir = os.path.dirname(test_dir)
package_root_dir = os.path.dirname(tests_dir)
for to_append in [package_root_dir, tests_dir]:
    if to_append not in sys.path:
        sys.path.append(to_append)
from gt.tools.batch_processor import batch_processor_constants as constants
from gt.tools.batch_processor import batch_processor_model
from gt.tools.batch_processor import batch_processor_task_base as task_base
from gt.tools.batch_processor import batch_processor_tasks as tasks
from gt.tools.batch_processor.tasks import task_external_cascadeur
from gt.tools.batch_processor.tasks.task_external_script import TaskExternalScript
import gt.utils.cascadeur as utils_cascadeur


class TestTaskCascadeurScript(unittest.TestCase):
    """Tests Cascadeur task registration, settings, and execution."""

    def setUp(self):
        """Creates a temporary project with a fake executable and script."""
        self.temp_dir = tempfile.mkdtemp(prefix="gt_test_cascadeur_task_")
        self.executable_path = os.path.join(self.temp_dir, "cascadeur.exe")
        with open(self.executable_path, "w", encoding="utf-8") as executable_file:
            executable_file.write("fake")
        self.script_path = os.path.join(self.temp_dir, "process.py")
        with open(self.script_path, "w", encoding="utf-8") as script_file:
            script_file.write("log('hi')\n")
        self.input_path = os.path.join(self.temp_dir, "input", "hero.casc")
        os.makedirs(os.path.dirname(self.input_path))
        with open(self.input_path, "w", encoding="utf-8") as input_file:
            input_file.write("scene")
        self.project = batch_processor_model.BatchProcessorModel()
        self.project.project_file_path = os.path.join(self.temp_dir, "project.batch")
        self.task = tasks.create_task(constants.TaskType.CASCADEUR_SCRIPT)
        self.task.settings["cascadeur_executable"] = self.executable_path
        self.task.settings["script_mode"] = "External File"
        self.task.set_external_script_entries([{"path": self.script_path, "enabled": True}])
        self.project.tasks = [tasks.create_task(constants.TaskType.INPUT), self.task]

    def tearDown(self):
        """Removes the temporary project."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def build_work_item(self):
        """Builds a work item for the temporary input.

        Returns:
            WorkItem: Work item pointing at the input scene.
        """
        return task_base.WorkItem(source_path=self.input_path, current_path=self.input_path, metadata={})

    def test_task_is_registered_as_external(self):
        task = tasks.create_task(constants.TaskType.CASCADEUR_SCRIPT)

        expected = "TaskCascadeurScript"
        self.assertEqual(expected, task.__class__.__name__)
        expected = "Cascadeur"
        self.assertEqual(expected, task.display_name)
        expected = "External"
        self.assertEqual(expected, task.category)
        self.assertTrue(isinstance(task, TaskExternalScript))

    def test_default_settings(self):
        task = tasks.create_task(constants.TaskType.CASCADEUR_SCRIPT)

        expected = ""
        self.assertEqual(expected, task.settings.get("script_text"))
        expected = ".casc"
        self.assertEqual(expected, task.settings.get("output_extension"))
        expected = utils_cascadeur.OPEN_INPUT_AUTO
        self.assertEqual(expected, task.settings.get("open_input_mode"))
        expected = True
        self.assertEqual(expected, task.settings.get("start_minimized"))
        self.assertEqual(expected, task.settings.get("save_output_scene"))
        expected = task_external_cascadeur.DEFAULT_TIMEOUT_SECONDS
        self.assertEqual(expected, task.settings.get("timeout_seconds"))

    def test_settings_round_trip_through_project_data(self):
        self.task.settings["open_input_mode"] = utils_cascadeur.OPEN_INPUT_NONE

        restored_task = tasks.create_task_from_dict(self.task.to_dict())

        expected = utils_cascadeur.OPEN_INPUT_NONE
        self.assertEqual(expected, restored_task.settings.get("open_input_mode"))
        expected = constants.TaskType.CASCADEUR_SCRIPT
        self.assertEqual(expected, restored_task.task_type)

    def test_validate_passes_with_executable_and_script(self):
        result = self.task.validate(self.project)

        expected = []
        self.assertEqual(expected, result.errors)

    def test_validate_reports_missing_executable(self):
        self.task.settings["cascadeur_executable"] = os.path.join(self.temp_dir, "missing.exe")

        result = self.task.validate(self.project)

        self.assertTrue(any("does not exist" in error for error in result.errors))

    def test_validate_rejects_unknown_open_input_mode(self):
        self.task.settings["open_input_mode"] = "Merge"

        result = self.task.validate(self.project)

        self.assertTrue(any("open input mode" in error for error in result.errors))

    def test_empty_executable_falls_back_to_found_install(self):
        self.task.settings["cascadeur_executable"] = ""
        with mock.patch.object(utils_cascadeur, "find_cascadeur_executable", return_value=self.executable_path):
            result = self.task.resolve_executable(self.project)

        expected = task_base.normalize_path(self.executable_path)
        self.assertEqual(expected, result)

    def test_job_data_carries_paths_options_and_environment(self):
        self.task.settings["save_output_scene"] = False
        output_path = os.path.join(self.temp_dir, "out", "hero.casc")

        job_data = self.task.build_job_data(
            script_path=self.script_path,
            work_item=self.build_work_item(),
            output_path=output_path,
            project=self.project,
            context_path=os.path.join(self.temp_dir, "context.json"),
        )

        expected = self.input_path.replace("\\", "/")
        self.assertEqual(expected, job_data["input_path"])
        expected = output_path.replace("\\", "/")
        self.assertEqual(expected, job_data["output_path"])
        expected = False
        self.assertEqual(expected, job_data["save_output_scene"])
        self.assertIn("project-dir", job_data["environment_variables"])
        self.assertTrue(job_data["context_path"].endswith("context.json"))

    def test_job_data_skips_context_when_disabled(self):
        self.task.settings["pass_standard_arguments"] = False
        self.task.settings["pass_environment_arguments"] = False

        job_data = self.task.build_job_data(
            script_path=self.script_path,
            work_item=self.build_work_item(),
            output_path="",
            project=self.project,
            context_path=os.path.join(self.temp_dir, "context.json"),
        )

        expected = ""
        self.assertEqual(expected, job_data["context_path"])
        expected = {}
        self.assertEqual(expected, job_data["environment_variables"])

    def test_execute_returns_output_work_item_and_writes_log(self):
        step_output_dir = os.path.join(self.temp_dir, "02_tasks", "01_cascadeur")

        def fake_run(executable_path, job_data, timeout_seconds=0, start_minimized=True, **kwargs):
            with open(job_data["output_path"], "w", encoding="utf-8") as output_file:
                output_file.write("saved")
            return {"status": utils_cascadeur.STATUS_SUCCEEDED, "log_text": "script said hi", "command": ["x"]}

        with mock.patch.object(utils_cascadeur, "run_cascadeur_job", side_effect=fake_run) as run_mock:
            result = self.task.execute(self.build_work_item(), self.project, step_output_dir)

        expected = os.path.join(step_output_dir, "hero.casc")
        self.assertEqual(os.path.normcase(expected), os.path.normcase(result.current_path))
        self.assertTrue(os.path.isfile(result.current_path))
        expected = 1
        self.assertEqual(expected, run_mock.call_count)
        log_paths = []
        for root_dir, _dir_names, file_names in os.walk(self.temp_dir):
            log_paths.extend(os.path.join(root_dir, name) for name in file_names if name.endswith("_cascadeur.log"))
        self.assertTrue(log_paths)
        with open(log_paths[0], "r", encoding="utf-8") as log_file:
            self.assertIn("script said hi", log_file.read())

    def test_execute_raises_with_runner_error(self):
        step_output_dir = os.path.join(self.temp_dir, "02_tasks", "01_cascadeur")
        failed_result = {
            "status": utils_cascadeur.STATUS_FAILED,
            "error": "JobFailure: no rig points",
            "cascadeur_errors": ["ERROR something broke"],
        }

        with mock.patch.object(utils_cascadeur, "run_cascadeur_job", return_value=failed_result):
            with self.assertRaises(RuntimeError) as context:
                self.task.execute(self.build_work_item(), self.project, step_output_dir)

        self.assertIn("no rig points", str(context.exception))

    def test_format_result_details_lists_errors_and_flags(self):
        result = task_external_cascadeur.format_result_details(
            {
                "error": "bad",
                "cascadeur_errors": ["ERROR one"],
                "export_available": False,
                "pro_features_available": False,
                "elapsed_seconds": 19.2,
                "return_code": 0,
            }
        )

        self.assertIn("Error: bad", result)
        self.assertIn("Cascadeur log: ERROR one", result)
        self.assertIn("Export available: False", result)

    def test_sample_scripts_compile(self):
        samples_dir = os.path.join(package_root_dir, "tools", "batch_processor", "tasks", "scripts", "external_cascadeur")
        sample_names = sorted(name for name in os.listdir(samples_dir) if name.endswith(".py"))
        move_sample_names = [
            f"{input_kind}_move_a_to_b_{mode}.py"
            for input_kind in ("casc", "fbx")
            for mode in ("ai", "ai_physics", "linear")
        ]

        expected = sorted(move_sample_names + ["apply_auto_physics.py", "inbetween_frame_ranges.py"])
        self.assertEqual(expected, sample_names)
        for sample_name in sample_names:
            sample_path = os.path.join(samples_dir, sample_name)
            with open(sample_path, "r", encoding="utf-8") as sample_file:
                sample_text = sample_file.read()
            compile(sample_text, sample_path, "exec")
            if sample_name in move_sample_names:
                self.assertIn("remove_extra_keys(", sample_text)
                self.assertIn("end_frame + 1", sample_text)
            else:
                self.assertIn("fit_timeline_to_animation()", sample_text)
                self.assertIn("turn_off_auto_physics()", sample_text)

    def test_run_mode_defaults_to_quick_and_maps_to_session_flag(self):
        expected = utils_cascadeur.RUN_MODE_QUICK
        self.assertEqual(expected, self.task.settings.get("run_mode"))
        job_data = self.task.build_job_data(self.script_path, self.build_work_item(), "", self.project, "")
        expected = False
        self.assertEqual(expected, job_data["session_mode"])

        self.task.settings["run_mode"] = utils_cascadeur.RUN_MODE_SESSION
        job_data = self.task.build_job_data(self.script_path, self.build_work_item(), "", self.project, "")

        expected = True
        self.assertEqual(expected, job_data["session_mode"])

    def test_validate_rejects_unknown_run_mode(self):
        self.task.settings["run_mode"] = "Background"

        result = self.task.validate(self.project)

        self.assertTrue(any("run mode" in error for error in result.errors))

    def test_variable_templates_are_resolved_for_scripts(self):
        self.project.set_custom_environment_variables({"cascadeur-rig-scene": "{project-dir}/rigs/hero.casc"})

        job_data = self.task.build_job_data(self.script_path, self.build_work_item(), "", self.project, "")

        expected = os.path.join(self.project.get_project_dir(), "rigs", "hero.casc")
        result = job_data["environment_variables"]["cascadeur-rig-scene"]
        self.assertEqual(os.path.normcase(os.path.normpath(expected)), os.path.normcase(os.path.normpath(result)))


if __name__ == "__main__":
    unittest.main()
