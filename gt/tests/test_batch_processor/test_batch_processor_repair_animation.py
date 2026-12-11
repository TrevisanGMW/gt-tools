"""Repair Animation task: registration, settings, file scope, outputs, and execution without Maya."""

from unittest.mock import patch
import tempfile
import unittest
import json
import os

from gt.tools.batch_processor import batch_processor_constants as constants
from gt.tools.batch_processor import batch_processor_file_control as file_control
from gt.tools.batch_processor import batch_processor_framework as framework
from gt.tools.batch_processor import batch_processor_model
from gt.tools.batch_processor import batch_processor_run_state as run_state
from gt.tools.batch_processor import batch_processor_task_base as task_base
from gt.tools.batch_processor import batch_processor_tasks
from gt.tools.batch_processor.tasks import task_repair_animation as repair_animation
from gt.tools.batch_processor.tasks import task_repair_animation_scene as repair_scene
from gt.core.motion_eval.repairs import policy as policy_module


def build_report(score, status, check_score=None):
    """Builds a minimal evaluation report with one failing foot_slide check.

    Args:
        score (int): Overall score.
        status (str): Overall status.
        check_score (int, optional): foot_slide score. Defaults to the overall score.

    Returns:
        dict: Report.
    """
    check_score = score if check_score is None else check_score
    check_status = "passed" if check_score >= 90 else "failed"
    return {"score": score, "status": status, "roles": {"left_foot": "|l_foot"}, "fps": 30.0,
            "frame_range": [1, 10],
            "checks": [{"key": "foot_slide", "label": "Foot Slide", "score": check_score, "status": check_status,
                        "spans": [[2, 4]], "offenders": []}]}


def build_result(status, before, after, changed=True):
    """Builds an auto_repair result.

    Args:
        status (str): Loop status.
        before (int): Baseline score.
        after (int): Final score.
        changed (bool, optional): Whether repairs were kept.

    Returns:
        dict: Result.
    """
    steps = [{"fix": "foot_lock", "frames": [2, 4], "nodes": [], "params": {}, "check": "foot_slide"}]
    attempt = {"check": "foot_slide", "repair": "foot_lock/default", "label": "Foot Lock", "params": {},
               "steps": ["Foot Lock 2-4"], "step_count": 1, "status": "accepted" if changed else "rejected",
               "score_before": before, "score_after": after, "reason": "", "errors": [], "warnings": []}
    return {"status": status, "reason": "score went up" if changed else "no repair improved the score",
            "baseline": {"score": before, "status": "failed"}, "final": {"score": after, "status": "warning"},
            "rejected": None, "attempts": [attempt], "skipped_checks": {}, "steps": steps if changed else [],
            "changed": changed, "report": build_report(after, "warning"), "frame_range": [1, 10]}


class TestTaskRepairAnimation(unittest.TestCase):
    """Checks the task without Maya by patching scene access."""

    def setUp(self):
        """Creates a temporary project with one input file."""
        self.temp_dir = tempfile.TemporaryDirectory()
        self.input_dir = os.path.join(self.temp_dir.name, "input")
        os.makedirs(self.input_dir)
        self.input_path = os.path.join(self.input_dir, "walk.ma")
        with open(self.input_path, "w", encoding="utf-8") as file_stream:
            file_stream.write("//Maya ASCII")
        self.output_dir = os.path.join(self.temp_dir.name, "output")
        self.report_dir = os.path.join(self.temp_dir.name, "reports")
        self.project = batch_processor_model.BatchProcessorModel()
        run_state.initialize(self.project, "sample-run")

    def tearDown(self):
        """Removes the temporary project."""
        self.temp_dir.cleanup()

    def create_task(self, **settings):
        """Creates a task writing reports into the temporary folder.

        Args:
            **settings: Setting overrides.

        Returns:
            TaskRepairAnimation: Task.
        """
        task = batch_processor_tasks.create_task(constants.TaskType.ANIMATION_REPAIR)
        task.settings.update({"load_scene": False, "report_output_path": self.report_dir})
        task.settings.update(settings)
        return task

    def execute(self, task, baseline=None, result=None, work_item=None):
        """Executes the task with patched evaluation, repair loop, and file writing.

        Args:
            task (TaskRepairAnimation): Task.
            baseline (dict, optional): Report returned by the evaluation.
            result (dict, optional): Result returned by the repair loop.
            work_item (WorkItem, optional): Work item. Defaults to the input file.

        Returns:
            tuple: (returned work item, written scene paths, run_repairs mock).
        """
        work_item = work_item or task_base.WorkItem(source_path=self.input_path)
        written = []

        def write_scene(output_path):
            """Records a written scene.

            Args:
                output_path (str): Path.
            """
            written.append(output_path)
            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as stream:
                stream.write("patched")

        with patch.object(task, "evaluate_current_scene", return_value=baseline or build_report(40, "failed")), \
                patch.object(task, "run_repairs", return_value=result) as run_repairs, \
                patch.object(task, "print_report_summary"), \
                patch.object(repair_scene, "write_scene", side_effect=write_scene), \
                patch.object(repair_scene, "get_playback_range", return_value=[1, 10]):
            returned = task.execute(work_item, self.project, self.output_dir,
                                    context={"run_id": "run-a", "item_index": 1})
        return returned, written, run_repairs

    def read_batch_report(self):
        """Reads the batch repair report.

        Returns:
            dict: Report.
        """
        with open(os.path.join(self.report_dir, repair_animation.REPORT_FILE_NAME), "r", encoding="utf-8") as stream:
            return json.load(stream)

    def test_task_is_registered(self):
        task = batch_processor_tasks.create_task(constants.TaskType.ANIMATION_REPAIR)
        self.assertIsInstance(task, repair_animation.TaskRepairAnimation)
        self.assertIs(repair_animation.TaskRepairAnimation, framework.TaskRepairAnimation)
        self.assertEqual("Animation", task.category)
        self.assertEqual(task_base.OUTPUT_MODE_TARGET, task.settings["output_mode"])
        self.assertTrue(task.includes_task_index())
        self.assertNotIn("summary_batch", task.settings)
        self.assertNotIn("save_scene", task.settings)
        self.assertFalse(task.settings["write_score"])

    def test_saved_task_keeps_its_settings(self):
        task = self.create_task(skip_above_score=80, repair_checks={"jitter": {"enabled": False}})
        loaded = batch_processor_tasks.create_task_from_dict(task.to_dict())
        self.assertEqual(80, loaded.settings["skip_above_score"])
        self.assertEqual({"jitter": {"enabled": False}}, loaded.settings["repair_checks"])

    def test_default_settings_validate_with_a_skeleton_warning(self):
        result = self.create_task().validate(self.project)
        self.assertEqual([], result.errors)
        self.assertTrue(any("no skeleton" in warning for warning in result.warnings))

    def test_bad_repair_choice_is_an_error(self):
        task = self.create_task(repair_checks={"foot_slide": {"rung": "span_smooth/strong"}})
        self.assertTrue(task.validate(self.project).errors)

    def test_report_source_needs_a_path(self):
        task = self.create_task(issue_source=repair_animation.ISSUE_SOURCE_REPORT, report_path="")
        self.assertTrue(any("report path" in error for error in task.validate(self.project).errors))

    def test_policy_follows_settings(self):
        task = self.create_task(skip_above_enabled=False, skip_below_enabled=True, skip_below_score=30,
                                patch_warning=False, check_drop_guard=False)
        policy = task.build_policy()
        self.assertEqual(None, policy["skip_above"])
        self.assertEqual(30, policy["skip_below"])
        self.assertEqual(["failed"], policy["statuses"])
        self.assertEqual(None, policy["max_check_drop"])
        task.settings["revalidate"] = False
        self.assertEqual(policy_module.STRATEGY_ALL_AT_ONCE, task.build_policy()["strategy"])

    def test_profile_chain_follows_settings(self):
        task = self.create_task()
        self.assertEqual(["default", "alternate", "thorough", "staged"], task.build_profile_chain())
        self.assertEqual(95, task.get_target_score())
        self.assertEqual(600.0, task.get_time_limit())
        task.settings.update(fallback_profiles=["gentle"], time_limit_enabled=False)
        self.assertEqual(["default", "gentle"], task.build_profile_chain())
        self.assertEqual(None, task.get_time_limit())
        task.settings["revalidate"] = False
        self.assertEqual(["default"], task.build_profile_chain())
        task.settings.update(revalidate=True, fallback_profiles=["nope"])
        self.assertTrue(any("nope" in error for error in task.validate(self.project).errors))

    def test_cleanup_follows_settings(self):
        task = self.create_task()
        policy = task.build_policy()
        self.assertEqual("max", task.get_cleanup())
        task.settings.update(cleanup_enabled=False)
        self.assertIsNone(task.get_cleanup())
        self.assertFalse(task.cleans_out_of_scope(100, policy))
        task.settings.update(cleanup_enabled=True, cleanup_strength="strong")
        self.assertEqual("strong", task.get_cleanup())
        self.assertTrue(task.cleans_out_of_scope(100, policy))
        task.settings.update(skip_below_enabled=True, skip_below_score=20)
        self.assertFalse(task.cleans_out_of_scope(10, task.build_policy()))
        self.assertEqual("", task.check_report_entry({"score": 100, "status": "passed", "checks": []},
                                                     task.build_policy()))

    def test_output_paths(self):
        task = self.create_task()
        work_item = task_base.WorkItem(source_path=os.path.join(self.input_dir, "run.usd"))
        self.assertEqual("run.ma", os.path.basename(task.build_output_path(work_item, self.output_dir)))
        work_item = task_base.WorkItem(source_path=os.path.join(self.input_dir, "run.fbx"))
        self.assertEqual("run.fbx", os.path.basename(task.build_output_path(work_item, self.output_dir)))
        task.settings["output_extension"] = ".mb"
        self.assertEqual("run.mb", os.path.basename(task.build_output_path(work_item, self.output_dir)))
        task.settings["output_mode"] = task_base.OUTPUT_MODE_MODIFY
        self.assertEqual(work_item.current_path, task.build_output_path(work_item, self.output_dir))

    def test_accepted_repair_writes_the_patched_file(self):
        task = self.create_task()
        returned, written, _ = self.execute(task, result=build_result("accepted", 40, 70))
        expected_path = os.path.join(self.output_dir, "walk.ma")
        self.assertEqual([os.path.normcase(expected_path)], [os.path.normcase(path) for path in written])
        self.assertEqual(os.path.normcase(expected_path), os.path.normcase(returned.current_path))
        record = self.read_batch_report()["files"][0]
        self.assertEqual("patched", record["outcome"])
        self.assertEqual(30, record["gain"])
        with open(os.path.join(self.report_dir, repair_animation.SUMMARY_FILE_NAME), "r", encoding="utf-8") as stream:
            self.assertIn("40 -> 70 (+30)", stream.read())

    def test_manifest_lists_kept_steps(self):
        task = self.create_task(export_manifest=True)
        self.execute(task, result=build_result("accepted", 40, 70))
        with open(os.path.join(self.report_dir, repair_animation.MANIFEST_FILE_NAME), "r", encoding="utf-8") as stream:
            manifest = json.load(stream)
        self.assertEqual("motion_eval_patches", manifest["schema"])
        self.assertEqual("foot_lock", manifest["takes"]["walk"]["steps"][0]["fix"])
        self.assertEqual([1, 10], manifest["takes"]["walk"]["frame_range"])

    def test_high_score_is_copied_unchanged(self):
        task = self.create_task(cleanup_enabled=False)
        returned, written, run_repairs = self.execute(task, baseline=build_report(95, "warning", check_score=50))
        self.assertEqual([], written)
        run_repairs.assert_not_called()
        self.assertTrue(os.path.isfile(returned.current_path))
        self.assertEqual(os.path.normcase(os.path.join(self.output_dir, "walk.ma")),
                         os.path.normcase(returned.current_path))
        self.assertEqual("unpatched", self.read_batch_report()["files"][0]["outcome"])

    def test_rejected_repair_passes_the_incoming_file_when_asked(self):
        task = self.create_task(unpatched_action=repair_animation.UNPATCHED_PASS)
        returned, written, _ = self.execute(task, result=build_result("rejected", 40, 40, changed=False))
        self.assertEqual([], written)
        self.assertEqual(self.input_path, returned.current_path)
        self.assertEqual("rejected", self.read_batch_report()["files"][0]["outcome"])

    def test_rejected_repair_fails_when_asked(self):
        task = self.create_task(fail_on_rejected=True)
        with self.assertRaises(RuntimeError):
            self.execute(task, result=build_result("rejected", 40, 40, changed=False))

    def test_unpatched_file_can_stop(self):
        task = self.create_task(cleanup_enabled=False, unpatched_action=repair_animation.UNPATCHED_STOP)
        with self.assertRaises(file_control.FileFiltered):
            self.execute(task, baseline=build_report(95, "warning"))

    def test_dry_run_writes_only_reports(self):
        task = self.create_task(dry_run=True)
        returned, written, _ = self.execute(task, result=build_result("accepted", 40, 70))
        self.assertEqual([], written)
        self.assertEqual(self.input_path, returned.current_path)
        self.assertFalse(os.path.isdir(self.output_dir))
        self.assertEqual("preview", self.read_batch_report()["files"][0]["outcome"])

    def test_name_filters_leave_files_unpatched(self):
        task = self.create_task(filter_enabled=True, filter_exclude_patterns="walk")
        returned, written, run_repairs = self.execute(task)
        run_repairs.assert_not_called()
        self.assertIn("name filters", self.read_batch_report()["files"][0]["reason"])

    def test_report_source_skips_files_without_loading(self):
        report_path = os.path.join(self.temp_dir.name, "batch_report.json")
        with open(report_path, "w", encoding="utf-8") as stream:
            json.dump({"files": [dict(build_report(95, "warning"), source=self.input_path)]}, stream)
        task = self.create_task(cleanup_enabled=False, issue_source=repair_animation.ISSUE_SOURCE_REPORT,
                                report_path=report_path, load_scene=True)
        with patch.object(task, "load_scene") as load_scene:
            self.execute(task)
        load_scene.assert_not_called()
        self.assertIn("report score 95", self.read_batch_report()["files"][0]["reason"])

    def test_report_source_skips_files_it_does_not_list(self):
        report_path = os.path.join(self.temp_dir.name, "batch_report.json")
        with open(report_path, "w", encoding="utf-8") as stream:
            json.dump({"files": [dict(build_report(40, "failed"), source="D:/other/run.ma")]}, stream)
        task = self.create_task(issue_source=repair_animation.ISSUE_SOURCE_REPORT, report_path=report_path)
        _, _, run_repairs = self.execute(task)
        run_repairs.assert_not_called()
        self.assertEqual("no entry in the source report", self.read_batch_report()["files"][0]["reason"])

    def test_report_source_limits_repairs_to_flagged_checks(self):
        report_path = os.path.join(self.temp_dir.name, "batch_report.json")
        with open(report_path, "w", encoding="utf-8") as stream:
            json.dump({"files": [dict(build_report(40, "failed"), source=self.input_path)]}, stream)
        task = self.create_task(issue_source=repair_animation.ISSUE_SOURCE_REPORT, report_path=report_path)
        _, _, run_repairs = self.execute(task, result=build_result("accepted", 40, 70))
        self.assertEqual({"foot_slide"}, run_repairs.call_args[0][4])

    def test_modify_refuses_the_original_input(self):
        task = self.create_task(output_mode=task_base.OUTPUT_MODE_MODIFY)
        with self.assertRaises(RuntimeError):
            self.execute(task, result=build_result("accepted", 40, 70))
        task.settings["allow_source_overwrite"] = True
        returned, written, _ = self.execute(task, result=build_result("accepted", 40, 70))
        self.assertEqual([self.input_path], written)

    def test_existing_output_is_skipped_without_overwrite(self):
        os.makedirs(self.output_dir)
        with open(os.path.join(self.output_dir, "walk.ma"), "w", encoding="utf-8") as stream:
            stream.write("old")
        task = self.create_task()
        with self.assertRaises(task_base.TaskSkip):
            self.execute(task, result=build_result("accepted", 40, 70))

    def test_evaluation_error_fails_or_skips(self):
        task = self.create_task()
        work_item = task_base.WorkItem(source_path=self.input_path)
        with patch.object(task, "evaluate_current_scene", side_effect=ValueError("missing joints")):
            with self.assertRaises(RuntimeError):
                task.execute(work_item, self.project, self.output_dir, context={"run_id": "run-a"})
            task.settings["fail_on_error"] = False
            returned = task.execute(work_item, self.project, self.output_dir, context={"run_id": "run-a"})
        self.assertTrue(os.path.isfile(returned.current_path))

    def test_unsupported_file_is_skipped(self):
        task = self.create_task()
        work_item = task_base.WorkItem(source_path=os.path.join(self.input_dir, "notes.txt"))
        with self.assertRaises(task_base.TaskSkip):
            task.execute(work_item, self.project, self.output_dir, context={})


if __name__ == "__main__":
    unittest.main()
