import contextlib
import io
import json
import logging
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

# Import Tested Scripts
test_utils_dir = os.path.dirname(__file__)
tests_dir = os.path.dirname(test_utils_dir)
package_root_dir = os.path.dirname(tests_dir)
for to_append in [package_root_dir, tests_dir]:
    if to_append not in sys.path:
        sys.path.append(to_append)
from gt.tools.batch_processor import batch_processor_cli as cli
from gt.tools.batch_processor import batch_processor_model


class TestBatchProcessorCli(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.project_path = os.path.join(self.temp_dir, "sample.batch")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def run_cli(self, *arguments):
        """Runs the command line and captures stdout.

        Args:
            *arguments (str): Command-line arguments.

        Returns:
            tuple: (exit code, stdout text).
        """
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            exit_code = cli.main(list(arguments))
        return exit_code, output.getvalue()

    def write_json(self, file_name, data):
        """Writes JSON data to the temp folder.

        Args:
            file_name (str): File name.
            data (dict): Data to write.

        Returns:
            str: Written file path.
        """
        file_path = os.path.join(self.temp_dir, file_name)
        with open(file_path, "w", encoding="utf-8") as json_file:
            json.dump(data, json_file)
        return file_path

    def test_new_creates_project_named_after_file(self):
        exit_code, _output = self.run_cli("new", self.project_path, "--notes", "Test notes.")
        model = batch_processor_model.BatchProcessorModel.from_file(self.project_path)
        self.assertEqual(0, exit_code)
        self.assertEqual("sample", model.project_name)
        self.assertEqual("Test notes.", model.notes)
        self.assertEqual("{project-file-dir}", model.environment_variables.get("project-dir"))

    def test_new_refuses_to_overwrite(self):
        self.run_cli("new", self.project_path)
        exit_code, _output = self.run_cli("new", self.project_path)
        self.assertEqual(1, exit_code)

    def test_add_task_from_preset_gets_fresh_id(self):
        self.run_cli("new", self.project_path)
        preset_data = {
            "id": "preset-id",
            "task_type": "python_script",
            "display_name": "Sample Task",
            "enabled": True,
            "parameters": {"target_path": "{project-dir}/generated/{task-idx-padded}"},
        }
        preset_path = self.write_json("sample_preset.json", preset_data)
        exit_code, _output = self.run_cli("add-task", self.project_path, "--preset", preset_path)
        model = batch_processor_model.BatchProcessorModel.from_file(self.project_path)
        added_task = model.tasks[-1]
        self.assertEqual(0, exit_code)
        self.assertEqual("Sample Task", added_task.display_name)
        self.assertNotEqual("preset-id", added_task.id)
        self.assertEqual("{project-dir}/generated/{task-idx-padded}", added_task.settings["target_path"])

    def test_add_task_by_type_applies_overrides(self):
        self.run_cli("new", self.project_path)
        exit_code, _output = self.run_cli(
            "add-task", self.project_path, "--type", "python_script", "--name", "Custom Step",
            "--set", "overwrite=true", "--set", "target_path={project-dir}/{task-dir}/01_custom",
        )
        model = batch_processor_model.BatchProcessorModel.from_file(self.project_path)
        added_task = model.tasks[-1]
        self.assertEqual(0, exit_code)
        self.assertEqual("Custom Step", added_task.display_name)
        self.assertEqual(True, added_task.settings["overwrite"])
        self.assertEqual("{project-dir}/{task-dir}/01_custom", added_task.settings["target_path"])

    def test_add_vars_merges_custom_variables(self):
        self.run_cli("new", self.project_path)
        variable_path = self.write_json(
            "sample_variables.json",
            {"version": 1, "custom_environment_variables": {"sample-value": {"value": "10", "query": False}}},
        )
        exit_code, _output = self.run_cli("add-vars", self.project_path, variable_path)
        model = batch_processor_model.BatchProcessorModel.from_file(self.project_path)
        self.assertEqual(0, exit_code)
        self.assertEqual("10", model.get_custom_environment_variables()["sample-value"]["value"])

    def test_lint_flags_name_mismatch_and_drive_path(self):
        self.run_cli("new", self.project_path)
        self.run_cli("add-task", self.project_path, "--type", "python_script", "--set", "target_path=X:/example/output")
        renamed_path = os.path.join(self.temp_dir, "renamed.batch")
        os.rename(self.project_path, renamed_path)
        exit_code, output = self.run_cli("lint", renamed_path)
        self.assertEqual(1, exit_code)
        self.assertIn("does not match the file name", output)
        self.assertIn("hardcoded path", output)

    def test_find_hardcoded_paths_ignores_local_urls(self):
        project_data = {"tasks": [{"parameters": {"connection": "http://127.0.0.1:8000", "path": "{project-dir}/x"}}]}
        self.assertEqual([], cli.find_hardcoded_paths(project_data))

    def test_summarize_lists_tasks(self):
        self.run_cli("new", self.project_path)
        self.run_cli("add-task", self.project_path, "--type", "python_script", "--name", "Custom Step")
        exit_code, output = self.run_cli("summarize", self.project_path)
        self.assertEqual(0, exit_code)
        self.assertIn("project: sample", output)
        self.assertIn("'Custom Step'", output)

    def test_describe_prints_task_json(self):
        exit_code, output = self.run_cli("describe", "python_script")
        data = json.loads(output)
        self.assertEqual(0, exit_code)
        self.assertEqual("python_script", data["task_type"])
        self.assertNotIn("id", data)

    def add_typed_task(self, name, *assignments):
        """Adds a python_script task to the test project.

        Args:
            name (str): Display name.
            *assignments (str): Parameter overrides key=value.
        """
        set_arguments = []
        for assignment in assignments:
            set_arguments.extend(["--set", assignment])
        self.run_cli("add-task", self.project_path, "--type", "python_script", "--name", name, *set_arguments)

    def test_set_task_changes_parameters_name_and_state(self):
        self.run_cli("new", self.project_path)
        self.add_typed_task("Step A")
        exit_code, _output = self.run_cli(
            "set-task", self.project_path, "Step A", "overwrite=true", "--name", "Step B", "--disable",
        )
        task = batch_processor_model.BatchProcessorModel.from_file(self.project_path).tasks[-1]
        self.assertEqual(0, exit_code)
        self.assertEqual("Step B", task.display_name)
        self.assertEqual(False, task.enabled)
        self.assertEqual(True, task.settings["overwrite"])

    def test_set_task_rejects_unknown_key_without_force(self):
        self.run_cli("new", self.project_path)
        self.add_typed_task("Step A")
        rejected_code, _output = self.run_cli("set-task", self.project_path, "1", "not_a_real_key=1")
        forced_code, _output = self.run_cli("set-task", self.project_path, "1", "not_a_real_key=1", "--force")
        task = batch_processor_model.BatchProcessorModel.from_file(self.project_path).tasks[1]
        self.assertEqual(1, rejected_code)
        self.assertEqual(0, forced_code)
        self.assertEqual(1, task.settings["not_a_real_key"])

    def test_remove_and_move_task(self):
        self.run_cli("new", self.project_path)
        self.add_typed_task("Step A")
        self.add_typed_task("Step B")
        self.add_typed_task("Step C")
        self.run_cli("remove-task", self.project_path, "Step B")
        self.run_cli("move-task", self.project_path, "Step C", "1")
        names = [task.display_name for task in batch_processor_model.BatchProcessorModel.from_file(
            self.project_path).tasks]
        self.assertEqual(["Step C", "Step A"], names[1:])

    def test_ambiguous_task_name_leaves_project_intact(self):
        """Checks that duplicate display names require a unique selector for an edit."""
        self.run_cli("new", self.project_path)
        self.add_typed_task("Export")
        self.add_typed_task("Export")
        exit_code, _output = self.run_cli("remove-task", self.project_path, "export")
        self.assertEqual(1, exit_code)
        self.assertEqual(3, len(cli.load_project(self.project_path).tasks))

    def test_run_range_passes_enabled_task_ids_to_launcher(self):
        """Checks the IDs passed to the tracker for an inclusive run range."""
        self.run_cli("new", self.project_path)
        self.add_typed_task("Export")
        input_task, export_task = cli.load_project(self.project_path).tasks
        with mock.patch("gt.tools.batch_processor.launch_project") as launch_project:
            launch_project.return_value = mock.Mock(run_id="run", result_dir=self.temp_dir)
            exit_code, _output = self.run_cli("run", self.project_path, "--from", "0", "--to", "Export")
            self.assertEqual(0, exit_code)
            launch_project.assert_called_once_with(
                self.project_path, start_minimized=True, run_from_task_id=input_task.id,
                run_to_task_id=export_task.id, result_dir=None,
            )

    def test_invalid_run_ranges_never_launch(self):
        """Checks that reversed ranges and disabled endpoints are rejected before launch."""
        self.run_cli("new", self.project_path)
        self.add_typed_task("Export")
        with mock.patch("gt.tools.batch_processor.launch_project") as launch_project:
            exit_code, _output = self.run_cli("run", self.project_path, "--from", "1", "--to", "0")
            self.assertEqual(1, exit_code)
            self.run_cli("set-task", self.project_path, "1", "--disable")
            for option in ("--from", "--to"):
                exit_code, _output = self.run_cli("run", self.project_path, option, "1")
                self.assertEqual(1, exit_code)
            launch_project.assert_not_called()

    def test_set_project_updates_environment_run_settings_and_notes(self):
        self.run_cli("new", self.project_path)
        exit_code, _output = self.run_cli(
            "set-project", self.project_path, "--env", "task-dir=work", "--run", "worker_count=4",
            "--notes", "New notes.",
        )
        model = batch_processor_model.BatchProcessorModel.from_file(self.project_path)
        self.assertEqual(0, exit_code)
        self.assertEqual("work", model.environment_variables["task-dir"])
        self.assertEqual(4, model.run_settings["worker_count"])
        self.assertEqual("New notes.", model.notes)

    def test_set_project_rejects_unknown_run_setting(self):
        self.run_cli("new", self.project_path)
        exit_code, _output = self.run_cli("set-project", self.project_path, "--run", "workers=4")
        self.assertEqual(1, exit_code)

    def test_paths_resolves_task_folders(self):
        self.run_cli("new", self.project_path)
        self.add_typed_task("Step A", "target_path={project-dir}/{task-dir}/{task-idx-padded}_step_a")
        exit_code, output = self.run_cli("paths", self.project_path)
        self.assertEqual(0, exit_code)
        self.assertIn("out=<project>/02_tasks/01_step_a", output)

    def test_paths_respects_dynamic_modes_and_external_sibling(self):
        """Checks which folders are active when a task uses incoming items and edits in place."""
        self.run_cli("new", self.project_path)
        self.add_typed_task("Edit", "source_mode=incoming", "output_mode=modify_in_place")
        exit_code, output = self.run_cli("paths", self.project_path)
        self.assertEqual(0, exit_code)
        self.assertIn("src=<incoming items>  out=<in place>", output)
        sibling = self.temp_dir + "_sibling"
        self.assertEqual(sibling.replace("\\", "/"), cli.shorten_project_path(sibling, self.temp_dir))

    def test_inputs_lists_segment_files(self):
        self.run_cli("new", self.project_path)
        input_dir = os.path.join(self.temp_dir, "01_input")
        os.makedirs(input_dir)
        for file_name in ("a.ma", "b.ma"):
            open(os.path.join(input_dir, file_name), "w").close()
        self.run_cli("set-task", self.project_path, "0", "extensions=[\".ma\"]")
        exit_code, output = self.run_cli("inputs", self.project_path)
        self.assertEqual(0, exit_code)
        self.assertIn("2 file(s)", output)
        self.assertIn("<project>/01_input/a.ma", output)

    def test_result_reports_failed_jobs(self):
        session_dir = os.path.join(self.temp_dir, "session")
        os.makedirs(session_dir)
        result_dir = os.path.join(self.temp_dir, "result")
        os.makedirs(result_dir)
        self.write_json("result/result.json", {
            "finished": True, "outcome": "failed", "reason": "Project failed.",
            "counts": {"succeeded": 1, "failed": 1}, "session_dir": session_dir,
        })
        self.write_json("result/status.json", {"progress": 100})
        self.write_json("session/session.json", {"jobs": [
            {"name": "good.ma", "status": "Completed", "errors": 0,
             "tasks": [{"name": "Export", "status": "Completed"}]},
            {"name": "bad.ma", "status": "Failed", "errors": 1, "log_path": "job.log", "tasks": [
                {"name": "Export", "status": "Failed", "messages": [["Error", "Export exploded."]], "log_paths": []},
            ]},
        ]})
        exit_code, output = self.run_cli("result", result_dir)
        self.assertEqual(1, exit_code)
        self.assertIn("outcome: failed", output)
        self.assertIn("failed jobs: 1", output)
        self.assertIn("bad.ma [Failed] task: Export", output)
        self.assertIn("Export exploded.", output)
        self.assertNotIn("good.ma", output)

    def test_result_uses_embedded_job_details_without_session_folder(self):
        """Checks that an archived result keeps the job failure and exit status."""
        self.write_json("result.json", {
            "outcome": "failed", "finished": True, "counts": {"failed": 1, "skipped": 0},
            "jobs": [{"name": "bad.ma", "status": "Failed", "tasks": [
                {"name": "Export", "status": "Failed", "messages": [["Error", "Cannot write output"]]},
            ]}],
        })
        exit_code, output = self.run_cli("result", self.temp_dir)
        self.assertEqual(1, exit_code)
        self.assertIn("Cannot write output", output)
        self.assertIn("skipped 0", output)

    def test_result_distinguishes_no_launch_from_unknown_directory(self):
        """Checks an empty directory and a launch that needed no tracker."""
        self.assertEqual(1, self.run_cli("result", self.temp_dir)[0])
        self.write_json("launch.json", {"nothing_launched": True})
        exit_code, output = self.run_cli("result", self.temp_dir)
        self.assertEqual(0, exit_code)
        self.assertIn("outcome: succeeded", output)

    def test_result_reports_running_state(self):
        result_dir = os.path.join(self.temp_dir, "result")
        os.makedirs(result_dir)
        self.write_json("result/status.json", {"progress": 40, "active_workers": 2})
        exit_code, output = self.run_cli("result", result_dir)
        self.assertEqual(0, exit_code)
        self.assertIn("state: running  progress: 40%", output)

    def test_parse_assignment_reads_json_and_text(self):
        self.assertEqual(("overwrite", True), cli.parse_assignment("overwrite=true"))
        self.assertEqual(("path", "{project-dir}/a=b"), cli.parse_assignment("path={project-dir}/a=b"))


if __name__ == "__main__":
    unittest.main()
