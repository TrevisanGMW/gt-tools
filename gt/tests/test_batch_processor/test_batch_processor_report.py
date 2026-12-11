"""Unit tests for the Batch Processor report task."""

import logging
import os
import shutil
import sys
import tempfile
import types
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
from gt.tools.batch_processor import batch_processor_constants as constants
from gt.tools.batch_processor import batch_processor_model
from gt.tools.batch_processor import batch_processor_run_state as run_state
from gt.tools.batch_processor import batch_processor_task_base as task_base
from gt.tools.batch_processor import batch_processor_tasks as tasks
from gt.tools.batch_processor.tasks import task_report
from gt.tools.batch_processor.tracker import tracker_model
from gt.tools.batch_processor.tracker import tracker_scheduler


class TestBatchProcessorReport(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="gt_batch_processor_report_test_")
        self.task = task_report.TaskSceneReport()

    def tearDown(self):
        if os.path.isdir(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_report_task_is_registered(self):
        expected = task_report.TaskSceneReport
        result = tasks.get_task_class(constants.TaskType.SCENE_REPORT)
        self.assertEqual(expected, result)

    def test_variable_only_report_captures_item_values_and_warns_for_missing_data(self):
        """Writes distinct totals and file details with real runtime variable resolution."""
        from gt.tools.batch_processor.batch_processor_item_context import execute_work_item

        project = batch_processor_model.BatchProcessorModel()
        project.tasks = [self.task]
        project.set_custom_environment_variables({"sample-field": {"value": "3.1"}})
        self.task.settings.update({
            "report_metrics": [], "report_file_name": "results", "report_notes": "",
            "report_detail_mode": task_report.REPORT_DETAIL_LIST_AND_TOTAL,
            "report_variables": [
                {"variable": "{sample-field}", "title": "Sample Field:"},
                {"variable": "input-file", "title": "Source"},
                {"variable": "missing", "title": "Missing"},
                {"variable": "unused", "enabled": False},
            ],
        })
        self.assertFalse(self.task.requires_scene_load())
        self.assertFalse(self.task.validate(project).warnings)
        warnings = []
        for name in ("walk", "run"):
            item = task_base.WorkItem(source_path=f"{name}.ma")
            execute_work_item(self.task, item, project, self.temp_dir, {"report_warning": warnings.append})
        with open(os.path.join(self.temp_dir, "results.txt"), encoding="utf-8") as report:
            text = report.read()
        self.assertIn("Sample Field : 3.1", text.splitlines())
        self.assertNotIn("::", text)
        self.assertIn("Source       : run, walk", text.splitlines())
        self.assertIn("    Source: walk", text)
        self.assertIn("    Missing: Unavailable", text)
        self.assertNotIn("unused", text)
        self.assertNotIn("No report items selected", text)
        self.assertEqual(2, len(warnings))
        self.assertTrue(all("{missing}" in message for message in warnings))

    def test_validation_line_respects_each_independent_switch(self):
        """Shows cumulative validation outcomes once, including zero and unrun states."""
        project = batch_processor_model.BatchProcessorModel()
        self.task.settings.update(report_metrics=["validation"], report_notes="")
        run_state.initialize(project, "example")
        summary = self.task.build_report_data([], project)["totals"][0]["text"]
        self.assertEqual("Not run | Passed: 0 | Failed: 0 | Warnings: 0", summary)
        for passed, outcome in [(True, "passed"), (True, "warning"), (False, "failed")]:
            run_state.record_validation(project, passed, outcome=outcome)
        self.assertEqual("Failed | Passed: 1 | Failed: 1 | Warnings: 1",
                         self.task.build_report_data([], project)["totals"][0]["text"])
        self.task.settings["report_item_settings"] = {"validation": {"state": False, "failed": False}}
        self.assertEqual("Passed: 1 | Warnings: 1", self.task.build_report_data([], project)["totals"][0]["text"])
        self.task.settings["report_item_settings"]["validation"].update(passed=False, warning=False)
        self.assertEqual([], self.task.build_report_data([], project)["totals"])

    def test_empty_variable_is_unavailable_but_zero_and_false_are_values(self):
        """Keeps valid falsy query results and emits one warning per missing key per file."""
        self.task.settings.update(report_metrics=[], report_variables=[
            {"variable": "{zero}"}, {"variable": "flag"}, {"variable": "empty"},
            {"variable": "empty", "title": "Second title"}, {"variable": "disabled", "enabled": False},
        ])
        project = mock.Mock()
        project.get_environment_variables.return_value = {"zero": 0, "flag": False, "empty": ""}
        entry = self.task.collect_entry("walk.ma", project=project)
        self.assertEqual({"zero": "0", "flag": "False", "empty": "Unavailable"}, entry["environment"])
        self.assertEqual(1, len(entry["warnings"]))
        project.get_environment_variables.assert_called_once_with(task=self.task, include_braces=False)

    def test_workers_share_preflight_validation_without_counting_it_twice(self):
        """Merges report parts across workers while retaining their common validation history."""
        project = batch_processor_model.BatchProcessorModel()
        self.task.settings.update(report_metrics=["validation"], report_notes="", report_file_name="results")
        seed = run_state.initialize(project, "example")
        run_state.record_validation(project, True)
        for name, outcome in [("first", "passed"), ("second", "warning")]:
            run_state.initialize(project, "example", scope="worker", seed=seed)
            run_state.record_validation(project, True, outcome)
            self.task.execute(task_base.WorkItem(source_path=name), project, self.temp_dir, {"run_id": "example"})
        with open(os.path.join(self.temp_dir, "results.txt"), encoding="utf-8") as report:
            self.assertIn("Validation : Passed | Passed: 2 | Failed: 0 | Warnings: 1", report.read())

    def test_report_task_default_settings(self):
        expected = {
            "source_mode": task_base.SOURCE_MODE_PATH,
            "include_in_task_index": False,
            "source_include_subdirectories": True,
            "overwrite": True,
            "report_metrics": ["frame_count", "file_size", "time"],
            "report_detail_mode": task_report.REPORT_DETAIL_TOTAL_ONLY,
            "report_timestamp_format": task_report.DEFAULT_REPORT_TIMESTAMP_FORMAT,
            "report_skip_condition": task_report.REPORT_SKIP_CONDITION_NONE,
            "report_file_name": "{project-name}_report.txt",
            "report_notes": task_report.DEFAULT_REPORT_NOTES,
            "run_once_after_multi_instance": True,
            "target_path": task_report.REPORT_LOG_TARGET_PATH_TEMPLATE,
        }
        result = {key: self.task.settings.get(key) for key in expected}
        self.assertEqual(expected, result)

    def test_normalize_metric_keys_uses_registry_order(self):
        expected = ["frame_count", "file_size", "scene_units"]
        result = task_report.normalize_metric_keys(["scene_units", "file_size", "unknown_item", "frame_count"])
        self.assertEqual(expected, result)

    def test_normalize_metric_keys_expands_legacy_node_counts(self):
        expected = ["mesh_count", "joint_count", "transform_count"]
        result = task_report.normalize_metric_keys(["node_counts"])
        self.assertEqual(expected, result)

    def test_metrics_require_scene(self):
        self.assertFalse(task_report.metrics_require_scene(["file_size"]))
        self.assertTrue(task_report.metrics_require_scene(["file_size", "frame_count"]))

    def test_get_frame_rate_from_time_unit(self):
        expected = [24.0, 30.0, 23.976, 0.0]
        result = [task_report.get_frame_rate_from_time_unit(value) for value in ["film", "ntsc", "23.976fps", "bad"]]
        self.assertEqual(expected, result)

    def test_aggregate_entries_sums_and_collects_distinct_values(self):
        entries = [
            {"path": "a.ma", "values": {"frame_count": 10, "frame_rate": 24.0}, "errors": []},
            {"path": "b.ma", "values": {"frame_count": 5, "frame_rate": 30.0}, "errors": []},
            {"path": "c.ma", "values": {"frame_count": 5, "frame_rate": 24.0}, "errors": []},
        ]

        totals = task_report.aggregate_entries(entries, ["frame_count", "frame_rate"])

        expected = [("Total Frames", 20), ("Frame Rates", [24.0, 30.0])]
        result = [(total.get("label"), total.get("value")) for total in totals]
        self.assertEqual(expected, result)

    def test_aggregate_entries_ignores_missing_values(self):
        entries = [
            {"path": "a.ma", "values": {"file_size_bytes": 100}, "errors": []},
            {"path": "b.ma", "values": {"file_size_bytes": None}, "errors": []},
        ]

        totals = task_report.aggregate_entries(entries, ["file_size"])

        expected = 100
        self.assertEqual(expected, totals[0].get("value"))

    def test_build_report_lines_total_only_omits_file_list(self):
        self.task.settings["report_metrics"] = ["frame_count"]
        entries = [{"path": "a.ma", "values": {"frame_count": 12}, "errors": []}]

        report_lines = task_report.build_report_lines(self.task.build_report_data(entries))

        self.assertIn("Total Frames : 12", report_lines)
        self.assertNotIn("Files", [line.strip() for line in report_lines if line.strip() == "Files"])

    def test_build_report_lines_formats_timestamp_readably_by_default(self):
        report_data = self.task.build_report_data(entries=[])
        report_data["created_at"] = "2026-08-26T20:42:49.242589"

        report_lines = task_report.build_report_lines(report_data)

        self.assertIn("Created: August 26, 2026 at 8:42 PM", report_lines)

    def test_build_report_lines_can_use_iso_timestamp_format(self):
        self.task.settings["report_timestamp_format"] = task_report.REPORT_TIMESTAMP_FORMAT_ISO_8601
        report_data = self.task.build_report_data(entries=[])
        report_data["created_at"] = "2026-08-26T20:42:49.242589"

        report_lines = task_report.build_report_lines(report_data)

        self.assertIn("Created: 2026-08-26T20:42:49.242589", report_lines)

    def test_timestamp_format_options_show_lettered_examples(self):
        timestamp = "2026-08-26T20:42:49.242589"
        expected = [
            "August 26, 2026 at 8:42 PM",
            "Aug 26, 2026 at 8:42 PM",
            "26 Aug 2026, 20:42",
            "2026-08-26 20:42",
            "2026-08-26T20:42:49.242589",
        ]

        result = [task_report.format_timestamp(timestamp, value) for value in task_report.REPORT_TIMESTAMP_FORMATS]

        self.assertEqual(expected, result)
        self.assertTrue(all(value[:1].isalpha() and " - " in value for value in task_report.REPORT_TIMESTAMP_FORMATS))

    def test_timestamp_format_reads_legacy_setting_names(self):
        self.task.settings["report_timestamp_format"] = "Readable"

        result = self.task.get_timestamp_format()

        self.assertEqual(task_report.REPORT_TIMESTAMP_FORMAT_LONG, result)

    def test_report_task_skips_when_previous_task_was_skipped(self):
        project = batch_processor_model.BatchProcessorModel()
        previous_task = task_report.TaskSceneReport()
        project.tasks = [previous_task, self.task]
        run_state.initialize(project, "sample-run")
        run_state.record_task(project, previous_task, "skipped")
        self.task.settings["report_skip_condition"] = task_report.REPORT_SKIP_CONDITION_PREVIOUS_TASK_SKIPPED
        work_item = task_base.WorkItem(source_path="sample.ma")

        with self.assertRaisesRegex(task_base.TaskSkip, "previous task was skipped"):
            self.task.execute(work_item, project, self.temp_dir)

    def test_report_skip_condition_does_not_trigger_after_previous_task_succeeds(self):
        project = batch_processor_model.BatchProcessorModel()
        previous_task = task_report.TaskSceneReport()
        project.tasks = [previous_task, self.task]
        run_state.initialize(project, "sample-run")
        run_state.record_task(project, previous_task, "succeeded")
        self.task.settings["report_skip_condition"] = task_report.REPORT_SKIP_CONDITION_PREVIOUS_TASK_SKIPPED

        self.assertFalse(self.task.should_skip(project))

    def test_report_skip_condition_defaults_to_none(self):
        expected = task_report.REPORT_SKIP_CONDITION_NONE

        result = self.task.get_skip_condition()

        self.assertEqual(expected, result)

    def test_format_duration_uses_readable_units(self):
        expected = "55m 31s 433ms"

        result = task_report.format_duration(3331.433)

        self.assertEqual(expected, result)

    def test_format_duration_rounds_before_splitting_units(self):
        expected = "1m"

        result = task_report.format_duration(59.9998)

        self.assertEqual(expected, result)

    def test_format_duration_supports_clock_and_seconds_formats(self):
        expected = ["00:55:31.433", "3,331.433s"]
        result = [
            task_report.format_duration(3331.433, task_report.REPORT_DURATION_FORMAT_CLOCK),
            task_report.format_duration(3331.433, task_report.REPORT_DURATION_FORMAT_SECONDS),
        ]

        self.assertEqual(expected, result)

    def test_time_duration_format_applies_to_totals_and_file_details(self):
        self.task.settings["report_metrics"] = ["time"]
        self.task.settings["report_detail_mode"] = task_report.REPORT_DETAIL_LIST_AND_TOTAL
        self.task.settings["report_item_settings"] = {
            "time": {"duration_format": task_report.REPORT_DURATION_FORMAT_CLOCK}
        }
        entries = [{"path": "a.ma", "values": {"duration_seconds": 3331.433}, "errors": []}]

        report_lines = task_report.build_report_lines(self.task.build_report_data(entries))

        self.assertIn("Total Duration : 00:55:31.433", report_lines)
        self.assertIn("    Duration: 00:55:31.433", report_lines)

    def test_report_item_list_defaults_to_selected_metrics_for_legacy_tasks(self):
        self.task.settings["report_metrics"] = ["file_size", "time"]

        result = self.task.get_report_item_keys()

        self.assertEqual(["file_size", "time"], result)

    def test_build_report_lines_list_and_total_includes_file_list(self):
        self.task.settings["report_metrics"] = ["frame_count"]
        self.task.settings["report_detail_mode"] = task_report.REPORT_DETAIL_LIST_AND_TOTAL
        entries = [{"path": "a.ma", "values": {"frame_count": 12}, "errors": []}]

        report_lines = task_report.build_report_lines(self.task.build_report_data(entries))

        self.assertIn("Files", report_lines)
        self.assertIn("1. a.ma", report_lines)
        self.assertIn("    Frames: 12", report_lines)

    def test_build_report_lines_reports_collection_errors(self):
        self.task.settings["report_metrics"] = ["frame_count"]
        self.task.settings["report_detail_mode"] = task_report.REPORT_DETAIL_LIST_AND_TOTAL
        entries = [{"path": "a.ma", "values": {}, "errors": ["Frame Count: broken scene"]}]

        report_lines = task_report.build_report_lines(self.task.build_report_data(entries))

        self.assertIn("    Error: Frame Count: broken scene", report_lines)

    def test_build_report_lines_appends_non_empty_notes(self):
        project = mock.Mock()
        project.resolve_template.return_value = "Project feedback."
        report_data = self.task.build_report_data(entries=[], project=project)

        report_lines = task_report.build_report_lines(report_data)

        self.assertIn("Notes", report_lines)
        self.assertIn("Project feedback.", report_lines)

    def test_build_report_lines_omits_empty_notes(self):
        project = mock.Mock()
        project.resolve_template.return_value = ""
        report_data = self.task.build_report_data(entries=[], project=project)

        report_lines = task_report.build_report_lines(report_data)

        self.assertNotIn("Notes", report_lines)

    def test_collect_report_entry_reads_file_size_without_maya(self):
        file_path = os.path.join(self.temp_dir, "sample.ma")
        with open(file_path, "w", encoding="utf-8") as sample_file:
            sample_file.write("12345")

        entry = task_report.collect_report_entry(file_path=file_path, metric_keys=["file_size"])

        expected = 5
        self.assertEqual(expected, entry.get("values").get("file_size_bytes"))
        self.assertEqual([], entry.get("errors"))

    def test_collect_entry_reports_source_scene_load_failure(self):
        file_path = os.path.join(self.temp_dir, "broken.ma")
        self.task.settings["report_metrics"] = ["frame_count"]

        with mock.patch.object(
            task_report.task_utils,
            "load_source_scene",
            side_effect=RuntimeError("Unreadable Maya data."),
        ):
            with self.assertRaisesRegex(RuntimeError, "failed to load the Maya scene") as context_manager:
                self.task.collect_entry(file_path)

        self.assertIn(file_path, str(context_manager.exception))
        self.assertIn("Unreadable Maya data.", str(context_manager.exception))

    def test_get_no_source_files_error_describes_source_and_search_scope(self):
        project = mock.Mock()
        project.resolve_template_path.return_value = self.temp_dir
        self.task.settings["source_include_subdirectories"] = False

        result = self.task.get_no_source_files_error(project=project, task_index=1)

        self.assertIn(self.temp_dir, result)
        self.assertIn("top-level files only", result)

    def test_execute_errors_when_report_file_is_missing_after_write(self):
        file_path = os.path.join(self.temp_dir, "scene.ma")
        missing_report_path = os.path.join(self.temp_dir, "missing_report.txt")
        with open(file_path, "w", encoding="utf-8") as scene_file:
            scene_file.write("// synthetic scene")
        self.task.settings["report_metrics"] = ["file_size"]
        work_item = task_base.WorkItem(source_path=file_path)

        with mock.patch.object(self.task, "write_report", return_value=missing_report_path):
            with self.assertRaisesRegex(RuntimeError, "expected report file was not found"):
                self.task.execute(work_item, project=None, step_output_dir=self.temp_dir)

    def test_build_report_path_resolves_project_name(self):
        project = batch_processor_model.BatchProcessorModel()
        project.project_name = "Shot Cleanup"

        result = task_report.build_report_path(self.task, self.temp_dir, project=project)

        expected = "Shot_Cleanup_report.txt"
        self.assertEqual(expected, os.path.basename(result))

    def test_build_report_path_without_project_uses_fallback_name(self):
        result = task_report.build_report_path(self.task, self.temp_dir)

        expected = "project_report.txt"
        self.assertEqual(expected, os.path.basename(result))

    def test_build_report_path_uses_custom_file_name(self):
        self.task.settings["report_file_name"] = "shot_report"

        result = task_report.build_report_path(self.task, self.temp_dir)

        expected = "shot_report.txt"
        self.assertEqual(expected, os.path.basename(result))

    def test_get_unused_report_path_avoids_existing_files(self):
        report_path = os.path.join(self.temp_dir, "report_report.txt")
        with open(report_path, "w", encoding="utf-8") as report_file:
            report_file.write("previous run")

        result = task_report.get_unused_report_path(report_path)

        expected = "report_report_001.txt"
        self.assertEqual(expected, os.path.basename(result))

    def test_write_report_overwrites_when_overwrite_is_enabled(self):
        self.task.settings["report_metrics"] = ["file_size"]
        entries = [{"path": "a.ma", "values": {"file_size_bytes": 2048}, "errors": []}]

        first_path = self.task.write_report(self.temp_dir, entries, context={"item_index": 1})
        second_path = self.task.write_report(self.temp_dir, entries, context={"item_index": 1})

        self.assertEqual(first_path, second_path)
        with open(second_path, "r", encoding="utf-8") as report_file:
            report_text = report_file.read()
        self.assertIn("Total File Size : 2.00 KB", report_text)

    def test_parts_from_parallel_workers_merge_into_one_report(self):
        self.task.settings["report_metrics"] = ["file_size"]
        self.task.settings["report_detail_mode"] = task_report.REPORT_DETAIL_LIST_AND_TOTAL
        base_report_path = task_report.build_report_path(self.task, self.temp_dir)
        parts_dir = task_report.get_parts_dir(base_report_path)
        run_id = "shared_run"
        for file_name, file_size in [("a.ma", 1024), ("b.ma", 2048)]:
            entry = {"path": file_name, "values": {"file_size_bytes": file_size}, "errors": []}
            task_report.write_report_part(parts_dir, entry, run_id)

        entries = task_report.read_report_parts(parts_dir, run_id)
        report_path = self.task.write_report(self.temp_dir, entries, context={"run_id": run_id})

        expected = ["a.ma", "b.ma"]
        self.assertEqual(expected, [entry.get("path") for entry in entries])
        with open(report_path, "r", encoding="utf-8") as report_file:
            report_text = report_file.read()
        self.assertIn("Files: 2", report_text)
        self.assertIn("Total File Size : 3.00 KB", report_text)

    def test_reprocessing_a_file_replaces_its_part(self):
        parts_dir = os.path.join(self.temp_dir, "report_parts")
        run_id = "shared_run"
        task_report.write_report_part(parts_dir, {"path": "a.ma", "values": {"file_size_bytes": 1}}, run_id)
        task_report.write_report_part(parts_dir, {"path": "a.ma", "values": {"file_size_bytes": 2}}, run_id)

        entries = task_report.read_report_parts(parts_dir, run_id)

        expected = [{"path": "a.ma", "values": {"file_size_bytes": 2}, "errors": []}]
        self.assertEqual(expected, entries)

    def test_parts_from_other_runs_are_ignored_and_purged(self):
        parts_dir = os.path.join(self.temp_dir, "report_parts")
        task_report.write_report_part(parts_dir, {"path": "old.ma", "values": {}}, "previous_run")
        task_report.write_report_part(parts_dir, {"path": "new.ma", "values": {}}, "current_run")

        entries = task_report.read_report_parts(parts_dir, "current_run")
        deleted_count = task_report.purge_stale_parts(parts_dir, "current_run")

        expected = ["new.ma"]
        self.assertEqual(expected, [entry.get("path") for entry in entries])
        self.assertEqual(1, deleted_count)
        self.assertEqual(1, len(task_report.list_part_paths(parts_dir)))

    def test_cleanup_report_parts_removes_completed_run_files_and_empty_directory(self):
        """Ensures a completed report run does not leave its temporary folder behind."""
        parts_dir = os.path.join(self.temp_dir, "report_parts")
        run_id = "current_run"
        task_report.write_report_part(parts_dir, {"path": "a.ma", "values": {}}, run_id)
        task_report.write_file_atomically(
            os.path.join(parts_dir, task_report.REPORT_TARGET_MARKER_NAME),
            '{"run_id": "current_run", "report_path": "report.txt"}',
        )

        expected = 2
        result = task_report.cleanup_report_parts(parts_dir, run_id)
        self.assertEqual(expected, result)
        expected = True
        result = task_report.remove_parts_directory_if_empty(parts_dir)
        self.assertEqual(expected, result)

    def test_execute_cleans_parts_after_runner_confirms_last_report_entry(self):
        """Ensures runner completion removes report parts after the final entry writes."""
        file_path = os.path.join(self.temp_dir, "sample.ma")
        with open(file_path, "w", encoding="utf-8") as sample_file:
            sample_file.write("12345")
        self.task.settings["report_metrics"] = ["file_size"]
        run_id = "completed_run"
        work_item = task_base.WorkItem(source_path=file_path)

        report_item = self.task.execute(
            work_item,
            project=None,
            step_output_dir=self.temp_dir,
            context={
                "run_id": run_id,
                "is_last_item": True,
                "cleanup_report_parts": True,
            },
        )

        expected = file_path
        result = report_item.current_path
        self.assertEqual(expected, result)
        expected = False
        result = os.path.isdir(task_report.get_parts_dir(task_report.build_report_path(self.task, self.temp_dir)))
        self.assertEqual(expected, result)

    def test_tracker_cleanup_removes_parts_after_regular_multi_worker_reports_finish(self):
        """Ensures the scheduler cleans shared report parts after all workers stop."""
        project = batch_processor_model.BatchProcessorModel()
        project.project_file_path = os.path.join(self.temp_dir, "project.batch")
        project.get_input_tasks()[0].enabled = False
        report_task = project.add_task(
            task_report.TaskSceneReport(settings={"target_path": self.temp_dir})
        )
        session_dir = os.path.join(self.temp_dir, "tracker_session")
        session = tracker_model.TrackerSession(
            "Report Cleanup",
            self.temp_dir,
            1,
            [],
            session_dir,
        )
        scheduler = tracker_scheduler.TrackerScheduler(
            session=session,
            options=types.SimpleNamespace(no_log=True, task_time_logs=False),
            project=project,
        )
        task_index = project.get_task_environment_index(report_task)
        step_output_dir = report_task.resolve_task_path(project, task_index=task_index)
        base_report_path = task_report.build_report_path(report_task, step_output_dir, project=project)
        parts_dir = task_report.get_parts_dir(base_report_path)
        run_id = task_base.build_run_id(scheduler.get_events_dir())
        task_report.write_report_part(parts_dir, {"path": "a.ma", "values": {}}, run_id)

        scheduler.cleanup_report_parts()

        expected = False
        result = os.path.isdir(parts_dir)
        self.assertEqual(expected, result)

    def test_workers_share_one_numbered_report_when_overwrite_is_disabled(self):
        self.task.settings["overwrite"] = False
        base_report_path = task_report.build_report_path(self.task, self.temp_dir)
        with open(base_report_path, "w", encoding="utf-8") as report_file:
            report_file.write("previous run")

        first_path = task_report.resolve_report_path(base_report_path, run_id="shared_run", overwrite=False)
        with open(first_path, "w", encoding="utf-8") as report_file:
            report_file.write("current run")
        second_path = task_report.resolve_report_path(base_report_path, run_id="shared_run", overwrite=False)

        self.assertEqual(first_path, second_path)
        self.assertNotEqual(base_report_path, first_path)

    def test_next_run_reserves_a_new_report_when_overwrite_is_disabled(self):
        base_report_path = task_report.build_report_path(self.task, self.temp_dir)
        with open(base_report_path, "w", encoding="utf-8") as report_file:
            report_file.write("previous run")

        first_run_path = task_report.resolve_report_path(base_report_path, run_id="run_one", overwrite=False)
        with open(first_run_path, "w", encoding="utf-8") as report_file:
            report_file.write("first run")
        second_run_path = task_report.resolve_report_path(base_report_path, run_id="run_two", overwrite=False)

        self.assertNotEqual(first_run_path, second_run_path)

    def test_report_lock_is_exclusive_until_released(self):
        lock_path = os.path.join(self.temp_dir, "parts", task_report.REPORT_LOCK_NAME)

        first_attempt = task_report.acquire_report_lock(lock_path, timeout_seconds=0)
        second_attempt = task_report.acquire_report_lock(lock_path, timeout_seconds=0)
        task_report.release_report_lock(lock_path)
        third_attempt = task_report.acquire_report_lock(lock_path, timeout_seconds=0)
        task_report.release_report_lock(lock_path)

        self.assertTrue(first_attempt)
        self.assertFalse(second_attempt)
        self.assertTrue(third_attempt)
        self.assertFalse(os.path.exists(lock_path))

    def test_get_run_id_falls_back_to_a_process_value(self):
        expected = task_report.FALLBACK_RUN_ID
        self.assertEqual(expected, task_report.get_run_id({}))
        self.assertEqual("worker_run", task_report.get_run_id({"run_id": "worker_run"}))

    def test_validate_warns_when_no_report_items_are_selected(self):
        self.task.settings["report_metrics"] = []

        result = self.task.validate(project=None)

        expected = 1
        self.assertEqual(expected, len(result.warnings))
        self.assertEqual([], result.errors)


if __name__ == "__main__":
    unittest.main()
