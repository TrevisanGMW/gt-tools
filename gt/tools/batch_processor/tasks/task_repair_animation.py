"""
Batch Processor Repair Animation Task

Patches animation issues found by the motion evaluation checks (core.motion_eval) with the repairs
of core.motion_eval.repairs, and keeps only the repairs that raise the score.

Issues come from one of two sources:
    - Evaluate In Task: every file is evaluated here, with the task's skeleton and checks.
    - Validate Animation Report: a batch_report.json, <file>_report.json, or a folder of reports
      written by Validate Animation. Files outside the score limits are skipped without loading.

Each file in scope is loaded and scored (the baseline). Allowed checks are repaired one at a time
(or all at once), and the file is scored again after each repair: a repair that does not raise the
score, or that drops another check too far, is undone. When the file is still below the target
score, the fallback profiles (core.motion_eval.repairs.profiles) run more rounds with other
settings, each starting from the result before it, until the target or the time limit is reached.
The patched file is written to the task folder (or over the incoming file with Modify) only when
the whole result beats the baseline.

Files that are not patched (filtered, nothing to repair, or rejected) are copied unchanged to the
task folder by default, so the next tasks still receive every file.

The task reuses the Validate Animation settings (scene load, skeleton, frame range, nodes, checks,
score attribute) through inheritance.
"""

from gt.tools.batch_processor import batch_processor_constants as constants
from gt.tools.batch_processor import batch_processor_file_control as file_control
from gt.tools.batch_processor import batch_processor_task_base as task_base
from gt.tools.batch_processor.tasks import task_report
from gt.tools.batch_processor.tasks import task_utils
from gt.tools.batch_processor.tasks import task_validation_animation as validation_animation
from gt.core.motion_eval import checks_base
from gt.core.motion_eval.repairs import cleanup as cleanup_module
from gt.core.motion_eval.repairs import policy as policy_module
from gt.core.motion_eval.repairs import profiles as profiles_module
from gt.core.motion_eval.repairs import repair_summary
import gt.ui.resource_library as ui_res_lib
import json
import os
import shutil
import sys

SKELETON_AUTO = "auto"
ISSUE_SOURCE_EVALUATE = "evaluate"
ISSUE_SOURCE_REPORT = "report"
ISSUE_SOURCE_VALUES = [ISSUE_SOURCE_EVALUATE, ISSUE_SOURCE_REPORT]
MISSING_ENTRY_SKIP = "skip"
MISSING_ENTRY_EVALUATE = "evaluate"
MISSING_ENTRY_VALUES = [MISSING_ENTRY_SKIP, MISSING_ENTRY_EVALUATE]
UNPATCHED_COPY = "copy"
UNPATCHED_PASS = "pass"
UNPATCHED_STOP = "stop"
UNPATCHED_VALUES = [UNPATCHED_COPY, UNPATCHED_PASS, UNPATCHED_STOP]
OUTPUT_EXTENSION_SAME = "same"
OUTPUT_EXTENSION_VALUES = [OUTPUT_EXTENSION_SAME, ".ma", ".mb", ".fbx"]
WRITABLE_EXTENSIONS = (".ma", ".mb", ".fbx")
DEFAULT_REPORT_OUTPUT_PATH = "{project-dir}/{task-dir}/{task-sanitized-name}_reports"
PARTS_DIRECTORY_PREFIX = "_repair_animation_parts"
SUMMARY_FILE_NAME = "repair_summary.txt"
REPORT_FILE_NAME = "repair_report.json"
MANIFEST_FILE_NAME = "repair_patches.json"
COMPARISON_SUFFIX = "_before_after.png"
BATCH_COMPARISON_FILE_NAME = "repair_batch_comparison.png"
FILE_REPORT_SUFFIX = "_repair.json"
REPORT_SCORE_TOLERANCE = 1
VALIDATE_ONLY_KEYS = (
    "log_mode", "fail_on_failed", "report_warnings", "summary_batch", "summary_per_file", "report_batch",
    "report_per_file", "graphs_batch", "graphs_per_file", "graphs_only_on_failure", "file_folders", "output_path",
    "save_scene", "run_post_script", "post_script_text", "post_script_collapsed", "post_script_font_size",
    "post_script_pass_standard_arguments", "post_script_pass_environment_arguments", "run_once_before_multi_instance",
    "run_once_after_multi_instance", "output_collapsed",
)


class TaskRepairAnimation(validation_animation.TaskValidationAnimation):
    """Task that patches animation issues and keeps only the repairs that raise the score."""

    task_type = constants.TaskType.ANIMATION_REPAIR
    default_display_name = "Repair Animation"
    default_target_path_template = "{project-dir}/{task-dir}/{task-idx-padded}_{task-sanitized-name}"
    default_task_path_template = default_target_path_template
    icon = ui_res_lib.Icon.batch_task_repair_animation
    category = "Animation"
    category_icon = ui_res_lib.Icon.root_animation
    is_indexless_task = False
    supports_run_once_after_jobs = False
    supports_run_once_before_jobs = False
    post_script_samples_directory = None

    def get_default_settings(self):
        """Gets default Repair Animation settings.

        Returns:
            dict: Default settings.
        """
        settings = super().get_default_settings()
        for key in VALIDATE_ONLY_KEYS:
            settings.pop(key, None)
        settings["preset"]["mode"] = checks_base.MODE_BIPED
        settings["preset"]["checks"].update({
            "planted_foot_drift": {"enabled": True, "parameters": {"report_only": False, "min_drift_seconds": 0.08}},
            "loss_of_support": {"enabled": True, "parameters": {"report_only": False}},
            "vertical_body_motion": {"enabled": True, "parameters": {"report_only": True}},
        })
        settings.update({
            "source_path": "{previous-task-path}",
            "skeleton_source": SKELETON_AUTO,
            "target_path": self.default_target_path_template,
            "output_mode": task_base.OUTPUT_MODE_TARGET,
            "overwrite": False,
            "output_extension": OUTPUT_EXTENSION_SAME,
            "allow_source_overwrite": False,
            "dry_run": False,
            "issue_source": ISSUE_SOURCE_EVALUATE,
            "report_path": "",
            "report_missing_action": MISSING_ENTRY_SKIP,
            "report_flagged_only": True,
            "patch_failed": True,
            "patch_warning": True,
            "acceptance_mode": "hybrid",
            "repair_high_confidence": True,
            "skip_above_enabled": True,
            "skip_above_score": 90,
            "skip_below_enabled": False,
            "skip_below_score": 20,
            "repair_checks": {},
            "strategy": policy_module.STRATEGY_ONE_AT_A_TIME,
            "try_fallbacks": True,
            "max_attempts": 5,
            "fallback_profiles": list(profiles_module.DEFAULT_CHAIN),
            "target_score": 95,
            "time_limit_enabled": True,
            "time_limit_minutes": 30,
            "cleanup_enabled": True,
            "cleanup_strength": "max",
            "cleanup_wrists": False,
            "cleanup_head": False,
            "cleanup_feet": False,
            "revalidate": True,
            "min_gain": 1,
            "min_step_gain": 1,
            "check_drop_guard": True,
            "max_check_drop": 10,
            "unpatched_action": UNPATCHED_COPY,
            "fail_on_rejected": False,
            "fail_on_error": True,
            "write_score": False,
            "report_output_path": DEFAULT_REPORT_OUTPUT_PATH,
            "repair_summary_batch": True,
            "repair_report_batch": True,
            "repair_report_per_file": False,
            "repair_comparison_graph": False,
            "repair_comparison_graph_batch": False,
            "export_manifest": False,
            "delete_parts": True,
            "issue_source_collapsed": False,
            "repairs_collapsed": False,
            "acceptance_collapsed": True,
            "reports_collapsed": True,
        })
        return settings

    def _normalize_common_settings(self, incoming_settings=None):
        """Normalizes settings (the Validate Animation migrations do not apply here).

        Args:
            incoming_settings (dict, optional): Raw settings supplied to the constructor.
        """
        task_base.BatchTask._normalize_common_settings(self, incoming_settings=incoming_settings)
        for key in VALIDATE_ONLY_KEYS:
            self.settings.pop(key, None)
        valid_sources = [SKELETON_AUTO] + validation_animation.SKELETON_SOURCE_VALUES
        if self.settings.get("skeleton_source") not in valid_sources:
            self.settings["skeleton_source"] = validation_animation.SKELETON_NONE
        if self.settings.get("issue_source") not in ISSUE_SOURCE_VALUES:
            self.settings["issue_source"] = ISSUE_SOURCE_EVALUATE
        if self.settings.get("unpatched_action") not in UNPATCHED_VALUES:
            self.settings["unpatched_action"] = UNPATCHED_COPY
        if self.settings.get("output_extension") not in OUTPUT_EXTENSION_VALUES:
            self.settings["output_extension"] = OUTPUT_EXTENSION_SAME
        if not isinstance(self.settings.get("repair_checks"), dict):
            self.settings["repair_checks"] = {}
        fallback_profiles = self.settings.get("fallback_profiles")
        if not isinstance(fallback_profiles, list):
            self.settings["fallback_profiles"] = list(profiles_module.DEFAULT_CHAIN)
        strength = self.settings.get("cleanup_strength")
        if strength in ("wrist", "max_wrist"):
            self.settings["cleanup_wrists"] = bool(self.settings.get("cleanup_enabled"))
            self.settings["cleanup_enabled"] = strength == "max_wrist" and self.settings["cleanup_wrists"]
            self.settings["cleanup_strength"] = "max" if strength == "max_wrist" else "default"
        elif strength not in cleanup_module.CLEANUP_PRESETS:
            self.settings["cleanup_strength"] = cleanup_module.CLEANUP_PRESETS[0]

    # ------------------------------------------------ Policy ------------------------------------------------
    def load_skeleton_template(self, project):
        """Resolves Auto against the current scene without changing the saved selection.

        Args:
            project (BatchProcessorModel): Active project.

        Returns:
            dict or None: Matched skeleton, or None for general evaluation.
        """
        if self.settings.get("skeleton_source") != SKELETON_AUTO:
            return super().load_skeleton_template(project)
        from gt.core.motion_eval import sampling, templates

        key, _resolution = templates.detect_builtin_template(sampling.list_template_candidates(), require_unique=True)
        if not key:
            return None
        return templates.get_builtin_template(key)

    def build_policy(self):
        """Builds the repair policy from the task settings.

        Returns:
            dict: Resolved policy.
        """
        settings = self.settings
        statuses = [status for status, key in (("failed", "patch_failed"), ("warning", "patch_warning"))
                    if settings.get(key, True)]
        strategy = settings.get("strategy") or policy_module.STRATEGY_ONE_AT_A_TIME
        if not self.revalidates():
            strategy = policy_module.STRATEGY_ALL_AT_ONCE
        return policy_module.resolve_policy({
            "checks": settings.get("repair_checks") or {},
            "acceptance_mode": settings.get("acceptance_mode", "score") if self.revalidates() else "score",
            "repair_high_confidence": self.revalidates() and bool(settings.get("repair_high_confidence")),
            "statuses": statuses,
            "skip_above": settings.get("skip_above_score") if settings.get("skip_above_enabled") else None,
            "skip_below": settings.get("skip_below_score") if settings.get("skip_below_enabled") else None,
            "strategy": strategy,
            "try_fallbacks": settings.get("try_fallbacks", True),
            "max_attempts": settings.get("max_attempts", 5),
            "min_step_gain": settings.get("min_step_gain", 1),
            "min_gain": settings.get("min_gain", 1),
            "max_check_drop": settings.get("max_check_drop") if settings.get("check_drop_guard") else None,
        })

    def build_profile_chain(self):
        """Builds the profiles a file runs: the task settings first, then the fallback profiles.

        Returns:
            list: Profile names. Only the task settings without Revalidate.
        """
        chain = [profiles_module.PROFILE_DEFAULT]
        if self.revalidates():
            chain.extend(name for name in self.settings.get("fallback_profiles") or []
                         if name != profiles_module.PROFILE_DEFAULT)
        return chain

    def get_target_score(self):
        """Gets the score at which no more fallback profiles run.

        Returns:
            float or None: Target score.
        """
        return policy_module.to_optional_number(self.settings.get("target_score"))

    def get_time_limit(self):
        """Gets the repair time limit of one file.

        Returns:
            float or None: Seconds, or None without a limit.
        """
        minutes = policy_module.to_optional_number(self.settings.get("time_limit_minutes"))
        if not self.settings.get("time_limit_enabled") or not minutes:
            return None
        return float(minutes) * 60.0

    def get_cleanup(self):
        """Collects independent glitch and joint cleanup stages.

        Returns:
            str, dict or None: Preset, combined stage options, or no cleanup.
        """
        strength = self.settings.get("cleanup_strength") or cleanup_module.CLEANUP_PRESETS[0]
        enabled = bool(self.settings.get("cleanup_enabled"))
        joints = [group for group in cleanup_module.JOINT_GROUPS if self.settings.get(f"cleanup_{group}")]
        if joints:
            return {"preset": strength, "glitches": enabled, "joints": joints}
        return strength if enabled else None

    def cleans_out_of_scope(self, score, policy):
        """Checks whether a file the repairs leave alone still gets the glitch cleanup.

        Files below Skip Below are left alone (they are meant to be regenerated).

        Args:
            score (float or None): File score.
            policy (dict): Resolved policy.

        Returns:
            bool: True when the cleanup runs on its own.
        """
        if not self.get_cleanup():
            return False
        floor = policy.get("skip_below")
        return score is None or floor is None or float(score) >= float(floor)

    def revalidates(self):
        """Checks whether patched files are scored again.

        Returns:
            bool: True when Revalidate is on.
        """
        return bool(self.settings.get("revalidate", True))

    def uses_report(self):
        """Checks whether issues come from a Validate Animation report.

        Returns:
            bool: True for the report source.
        """
        return self.settings.get("issue_source") == ISSUE_SOURCE_REPORT

    def is_dry_run(self):
        """Checks whether the task only previews repairs.

        Returns:
            bool: True when Dry Run is on.
        """
        return bool(self.settings.get("dry_run", False))

    # ------------------------------------------------ Validation ------------------------------------------------
    def validate(self, project):
        """Validates task settings before running.

        Args:
            project (BatchProcessorModel): Project containing this task.

        Returns:
            ValidationResult: Validation result.
        """
        result = task_base.ValidationResult()
        try:
            preset = self.load_preset(project)
        except (IOError, OSError, ValueError) as exception:
            result.add_error(f"Repair Animation preset could not be loaded: {exception}")
            return result
        from gt.core.motion_eval import presets
        from gt.core.motion_eval import templates

        for error in presets.validate_preset(preset):
            result.add_error(f"Repair Animation preset: {error}")
        if self.get_mode() == checks_base.MODE_GENERAL:
            result.add_warning(
                "Repair Animation has no skeleton: only repairs that work on reported joints (pops, jitter, "
                "hitches) can run. Choose a skeleton for foot, ground, and limb repairs."
            )
        elif self.settings.get("skeleton_source") != SKELETON_AUTO:
            # Auto detection needs the worker's open scene, unavailable during project validation.
            try:
                template = self.load_skeleton_template(project)
            except (IOError, OSError, ValueError) as exception:
                result.add_error(f"Repair Animation skeleton could not be loaded: {exception}")
                return result
            for error in templates.validate_template(template, require_biped=True):
                result.add_error(f"Repair Animation skeleton: {error}")
        for error in policy_module.validate_policy(self.build_policy()):
            result.add_error(f"Repair Animation: {error}")
        for error in profiles_module.validate_chain(self.build_profile_chain()):
            result.add_error(f"Repair Animation: {error}")
        for error in self.validate_ignore_settings():
            result.add_error(f"Repair Animation {error}")
        self.validate_io_settings(project, result)
        return result

    def validate_io_settings(self, project, result):
        """Validates the issue source, outputs, and acceptance settings.

        Args:
            project (BatchProcessorModel): Project.
            result (ValidationResult): Result to fill.
        """
        if self.uses_report() and not str(self.settings.get("report_path") or "").strip():
            result.add_error("Repair Animation uses a Validate Animation report but the report path is empty.")
        if self.has_report_outputs() and not str(self.settings.get("report_output_path") or "").strip():
            result.add_error("Repair Animation writes repair reports but the report folder is empty.")
        if not self.revalidates():
            result.add_warning(
                "Repair Animation does not revalidate: repairs are applied all at once and kept without checking "
                "that the score improved."
            )
        if self.settings.get("write_score") and not self.revalidates():
            result.add_warning("Repair Animation writes the score only for revalidated files.")
        if self.is_dry_run():
            result.add_warning("Repair Animation is a dry run: no file is written, only the repair reports.")

    def validate_work_items(self, work_items, project, step_output_dir, context=None):
        """Detects output collisions and files that cannot be written.

        Args:
            work_items (list): Work items entering this task.
            project (BatchProcessorModel): Active project model.
            step_output_dir (str): Output folder for this step.
            context (dict, optional): Runtime context.

        Returns:
            ValidationResult: Collected validation result.
        """
        result = task_base.ValidationResult()
        if self.is_dry_run():
            return result
        output_paths = {}
        for work_item in work_items:
            if not validation_animation.is_supported_file(work_item.current_path):
                continue
            output_path = self.build_output_path(work_item, step_output_dir)
            key = os.path.normcase(output_path)
            if key in output_paths:
                result.add_error(f"Repair Animation collision: {output_paths[key]} and {work_item.current_path} "
                                 f"both map to {output_path}")
            output_paths[key] = work_item.current_path
            if self.modifies_in_place() and os.path.splitext(output_path)[1].lower() not in WRITABLE_EXTENSIONS:
                result.add_error(f"Repair Animation can only modify .ma, .mb, or .fbx files in place: {output_path}")
            elif not self.modifies_in_place() and os.path.exists(output_path) and not self.settings.get("overwrite"):
                result.add_warning(f"Repair Animation output already exists and will be skipped: {output_path}")
        return result

    # ------------------------------------------------ Paths ------------------------------------------------
    def get_output_extension(self, source_path):
        """Gets the extension of a patched file.

        Args:
            source_path (str): Incoming file.

        Returns:
            str: ".ma", ".mb", or ".fbx". USD files become ".ma" when the setting is "same".
        """
        setting = str(self.settings.get("output_extension") or OUTPUT_EXTENSION_SAME).lower()
        if setting != OUTPUT_EXTENSION_SAME:
            return setting if setting.startswith(".") else f".{setting}"
        extension = os.path.splitext(source_path)[1].lower()
        return extension if extension in WRITABLE_EXTENSIONS else ".ma"

    def build_output_path(self, work_item, step_output_dir):
        """Builds the path of a patched file.

        Args:
            work_item (WorkItem): Work item.
            step_output_dir (str): Task folder.

        Returns:
            str: Output path (the incoming file itself with Modify).
        """
        if self.modifies_in_place():
            return work_item.current_path
        extension = self.get_output_extension(work_item.current_path)
        return task_utils.build_output_path(work_item, step_output_dir, extension=extension)

    def build_copy_path(self, work_item, step_output_dir):
        """Builds the path of an unpatched copy (same extension as the incoming file).

        Args:
            work_item (WorkItem): Work item.
            step_output_dir (str): Task folder.

        Returns:
            str: Copy path.
        """
        return task_utils.build_output_path(work_item, step_output_dir)

    def check_modify_allowed(self, work_item):
        """Protects the original input file when modifying in place.

        Args:
            work_item (WorkItem): Work item.

        Raises:
            RuntimeError: When Modify would overwrite the original input without permission.
        """
        if not self.modifies_in_place() or self.settings.get("allow_source_overwrite"):
            return
        current_path = os.path.normcase(os.path.abspath(work_item.current_path))
        if current_path == os.path.normcase(os.path.abspath(work_item.source_path or "")):
            raise RuntimeError(
                "Repair Animation will not modify the original input file. Save a copy first, turn off Modify, "
                f"or enable Allow Source Overwrite: {work_item.current_path}"
            )

    # ------------------------------------------------ Report Source ------------------------------------------------
    def get_report_index(self, project):
        """Loads the Validate Animation reports once per process (again when the file changes).

        Args:
            project (BatchProcessorModel): Active project.

        Returns:
            ReportIndex: Loaded reports.

        Raises:
            IOError, ValueError: When the report cannot be loaded.
        """
        from gt.core.motion_eval.repairs import report_index

        report_path = self.resolve_setting_path(project, "report_path")
        if not report_path:
            raise ValueError("The report path is empty.")
        stamp = os.path.getmtime(report_path) if os.path.exists(report_path) else None
        cached = getattr(self, "_report_index_cache", None)
        if cached and cached[0] == report_path and cached[1] == stamp:
            return cached[2]
        index = report_index.load_report_index(report_path)
        setattr(self, "_report_index_cache", (report_path, stamp, index))
        return index

    def find_report_entry(self, project, work_item):
        """Finds the report entry of a work item.

        Args:
            project (BatchProcessorModel): Active project.
            work_item (WorkItem): Work item.

        Returns:
            dict or None: Report or batch entry.
        """
        index = self.get_report_index(project)
        return index.find(work_item.current_path) or index.find(work_item.source_path)

    def check_report_entry(self, entry, policy):
        """Decides from a report entry, before loading, whether a file is patched.

        Args:
            entry (dict or None): Report entry.
            policy (dict): Resolved policy.

        Returns:
            str: Skip reason, or "" when the file should be loaded.
        """
        if entry is None:
            if self.settings.get("report_missing_action") == MISSING_ENTRY_EVALUATE:
                return ""
            return "no entry in the source report"
        if self.cleans_out_of_scope(entry.get("score"), policy):
            return ""
        in_scope, reason, policy = policy_module.scope_report(entry, policy)
        if not in_scope:
            return f"report {reason}"
        if not self.settings.get("report_flagged_only", True):
            return ""
        for check in entry.get("checks") or []:
            if policy_module.check_entry_scope(check, policy)[0]:
                return ""
        return "the report flags no check with an enabled repair"

    # ------------------------------------------------ Reports ------------------------------------------------
    def has_report_outputs(self):
        """Checks whether any repair report is written.

        Returns:
            bool: True when a report, graph or manifest is enabled.
        """
        return (self.has_batch_report_outputs() or bool(self.settings.get("repair_report_per_file"))
                or self.comparison_enabled())

    def comparison_enabled(self, batch=False):
        """Checks whether the requested comparison has both evaluations available.

        Args:
            batch (bool, optional): Check whole-batch output instead of per-file output.

        Returns:
            bool: True when comparison output and revalidation are enabled.
        """
        key = "repair_comparison_graph_batch" if batch else "repair_comparison_graph"
        return self.revalidates() and bool(self.settings.get(key))

    def write_comparison(self, project, work_item, before, after):
        """Writes the two verified summary timelines in one per-file PNG.

        Args:
            project (BatchProcessorModel): Active project.
            work_item (WorkItem): Input file and relative folder.
            before (dict): Initial evaluation.
            after (dict): Evaluation of the retained result.
        """
        if not self.comparison_enabled():
            return
        from gt.core.motion_eval import outputs, report_graphs

        try:
            root = self.resolve_setting_path(project, "report_output_path")
            if not root or not os.path.isabs(root):
                return
            directory = os.path.join(root, task_base.get_work_item_relative_dir(work_item) or "")
            os.makedirs(directory, exist_ok=True)
            name = f"{outputs.get_file_prefix(work_item.current_path)}{COMPARISON_SUFFIX}"
            path = os.path.join(directory, name)
            if not report_graphs.render_comparison_chart(before, after, path):
                raise IOError(f"Could not save {path}")
            sys.stdout.write(f"  Repair comparison: {path}\n")
        except Exception as exception:
            sys.stdout.write(f"  Unable to write repair comparison: {exception}\n")

    def has_batch_report_outputs(self):
        """Checks whether a whole-batch repair output is written.

        Returns:
            bool: True when any whole-batch report, graph or manifest is enabled.
        """
        keys = ("repair_summary_batch", "repair_report_batch", "export_manifest")
        return self.comparison_enabled(batch=True) or any(self.settings.get(key) for key in keys)

    def get_parts_dir(self, report_root):
        """Gets the temporary parts folder inside the report folder.

        Args:
            report_root (str): Report folder.

        Returns:
            str: Parts folder.
        """
        task_key = task_base.sanitize_filename(str(self.id or "task"))
        return task_base.normalize_path(os.path.join(report_root, f"{PARTS_DIRECTORY_PREFIX}_{task_key}"))

    def get_manifest_template(self, project):
        """Gets the skeleton reference stored in the patch manifest.

        Args:
            project (BatchProcessorModel): Active project.

        Returns:
            str: Built-in key, Custom Skeleton path, or "".
        """
        source = self.settings.get("skeleton_source") or validation_animation.SKELETON_NONE
        if source in (SKELETON_AUTO, validation_animation.SKELETON_NONE):
            return ""
        if source == validation_animation.SKELETON_CUSTOM:
            return self.resolve_setting_path(project, "custom_skeleton_path")
        return source

    def write_reports(self, project, work_item, record, context=None):
        """Writes the per-file and whole-batch repair reports, reporting problems without failing.

        Args:
            project (BatchProcessorModel): Active project.
            work_item (WorkItem): Work item.
            record (dict): File record.
            context (dict, optional): Runner context.

        Returns:
            list: Written file paths.
        """
        if not self.has_report_outputs():
            return []
        report_root = self.resolve_setting_path(project, "report_output_path")
        if not report_root or not os.path.isabs(report_root):
            sys.stdout.write("  Repair reports skipped: the report folder does not resolve to an absolute path "
                             f"({report_root or 'empty'}).\n")
            return []
        written = []
        try:
            if self.settings.get("repair_report_per_file"):
                written.append(self.write_file_report(report_root, work_item, record))
            if self.has_batch_report_outputs():
                written.extend(self.write_batch_reports(project, report_root, work_item, record, context or {}))
        except Exception as exception:
            sys.stdout.write(f"  Unable to write repair reports: {exception}\n")
        return written

    def write_file_report(self, report_root, work_item, record):
        """Writes the per-file repair report.

        Args:
            report_root (str): Report folder.
            work_item (WorkItem): Work item.
            record (dict): File record.

        Returns:
            str: Written path.
        """
        from gt.core.motion_eval import outputs

        relative_dir = task_base.get_work_item_relative_dir(work_item)
        directory = os.path.join(report_root, relative_dir) if relative_dir else report_root
        file_name = f"{outputs.get_file_prefix(work_item.current_path)}{FILE_REPORT_SUFFIX}"
        return outputs.write_json_file(os.path.join(directory, file_name), record)

    def write_batch_reports(self, project, report_root, work_item, record, context):
        """Adds this file to the batch outputs and rebuilds them from every part of the run.

        Args:
            project (BatchProcessorModel): Active project.
            report_root (str): Report folder.
            work_item (WorkItem): Work item.
            record (dict): File record.
            context (dict): Runner context.

        Returns:
            list: Written paths.
        """
        from gt.core.motion_eval import outputs
        from gt.core.motion_eval.repairs import manifest as manifest_module

        parts_dir = self.get_parts_dir(report_root)
        run_id = task_report.get_run_id(context)
        self.purge_stale_parts_once(parts_dir, run_id)
        task_report.write_report_part(parts_dir, {"path": work_item.current_path, "entry": record}, run_id)
        cleanup = bool(context.get("cleanup_report_parts") and context.get("is_last_item"))
        written = []
        with task_report.report_lock(parts_dir):
            records = validation_animation.read_batch_entries(parts_dir, run_id)
            title = self.display_name or self.default_display_name
            if self.settings.get("repair_summary_batch"):
                lines = repair_summary.build_summary_lines(records, title=title)
                written.append(outputs.write_text_file(os.path.join(report_root, SUMMARY_FILE_NAME),
                                                       "\n".join(lines)))
            if self.settings.get("repair_report_batch"):
                report = repair_summary.build_batch_report(records, settings=self.get_report_settings())
                written.append(outputs.write_json_file(os.path.join(report_root, REPORT_FILE_NAME), report))
            if self.settings.get("export_manifest"):
                manifest = repair_summary.build_manifest(records, template=self.get_manifest_template(project))
                manifest_path = os.path.join(report_root, MANIFEST_FILE_NAME)
                manifest_module.save_manifest(manifest, manifest_path)
                written.append(manifest_path)
            if self.comparison_enabled(batch=True):
                from gt.core.motion_eval import report_graphs

                path = os.path.join(report_root, BATCH_COMPARISON_FILE_NAME)
                try:
                    if not report_graphs.render_batch_comparison(repair_summary.sort_records(records), path):
                        raise IOError(f"Could not save {path}")
                    written.append(path)
                except Exception as exception:
                    sys.stdout.write(f"  Unable to write batch repair comparison: {exception}\n")
            if cleanup and self.settings.get("delete_parts", True):
                task_report.cleanup_report_parts(parts_dir, run_id)
        if cleanup and self.settings.get("delete_parts", True):
            task_report.remove_parts_directory_if_empty(parts_dir)
        return written

    def get_report_settings(self):
        """Gets the settings stored in the batch repair report.

        Returns:
            dict: Policy and run options.
        """
        settings = self.build_policy()
        settings.update({
            "issue_source": self.settings.get("issue_source"),
            "revalidate": self.revalidates(),
            "dry_run": self.is_dry_run(),
            "skeleton": self.settings.get("skeleton_source"),
        })
        return settings

    def cleanup_run_files(self, project, run_id):
        """Deletes this run's temporary parts after every worker finished (called by the tracker).

        Args:
            project (BatchProcessorModel): Active project.
            run_id (str): Identifier of the finished run.

        Returns:
            int: Number of deleted files.
        """
        if not self.settings.get("delete_parts", True) or not self.has_batch_report_outputs():
            return 0
        report_root = self.resolve_setting_path(project, "report_output_path")
        parts_dir = self.get_parts_dir(report_root) if report_root else ""
        if not parts_dir or not os.path.isdir(parts_dir):
            return 0
        with task_report.report_lock(parts_dir, timeout_seconds=0) as acquired:
            if not acquired:
                return 0
            deleted_count = task_report.cleanup_report_parts(parts_dir, run_id)
        task_report.remove_parts_directory_if_empty(parts_dir)
        return deleted_count

    # ------------------------------------------------ Execution ------------------------------------------------
    def execute(self, work_item, project, step_output_dir, context=None):
        """Repairs one incoming file.

        Args:
            work_item (WorkItem): Work item.
            project (BatchProcessorModel): Active project.
            step_output_dir (str): Task folder.
            context (dict, optional): Runtime context.

        Returns:
            WorkItem: Patched file, unpatched copy, or the incoming file.

        Raises:
            TaskSkip: Unsupported file, or the output already exists.
            RuntimeError: The file failed (error or rejected repair) and the task is set to fail.
        """
        context = context or {}
        item_label = os.path.basename(work_item.current_path)
        if not validation_animation.is_supported_file(work_item.current_path):
            message = (f"Repair Animation skipped {item_label}: not an animation file "
                       f"({', '.join(validation_animation.SCENE_EXTENSIONS)}).")
            sys.stdout.write(message + "\n")
            raise task_base.TaskSkip(message)
        self.check_modify_allowed(work_item)
        output_path = self.build_output_path(work_item, step_output_dir)
        self.skip_existing_output(work_item, output_path)
        policy = self.build_policy()
        try:
            return self.repair_item(work_item, project, step_output_dir, output_path, policy, context)
        except task_base.TaskSkip:
            raise
        except Exception as exception:
            message = f"Repair Animation could not repair {item_label}: {exception}"
            sys.stdout.write(message + "\n")
            sys.stdout.flush()
            record = repair_summary.build_file_record(None, work_item.current_path, repair_summary.OUTCOME_ERROR,
                                                      reason=str(exception))
            self.write_reports(project, work_item, record, context)
            if self.settings.get("fail_on_error", True):
                raise RuntimeError(message)
            return self.finish_unpatched(work_item, step_output_dir, str(exception), project, context, record=record)

    def skip_existing_output(self, work_item, output_path):
        """Skips a file whose output already exists when Overwrite is off.

        Args:
            work_item (WorkItem): Work item.
            output_path (str): Planned output path.

        Raises:
            TaskSkip: When the output exists and may not be replaced.
        """
        if self.is_dry_run() or self.modifies_in_place() or self.settings.get("overwrite", False):
            return
        if not os.path.exists(output_path):
            return
        raise task_base.TaskSkip(
            f"Output already exists and overwrite is disabled: {output_path}",
            output_path=output_path,
            work_item=task_base.WorkItem(source_path=work_item.source_path, current_path=output_path,
                                         metadata=dict(work_item.metadata)),
        )

    def repair_item(self, work_item, project, step_output_dir, output_path, policy, context):
        """Filters, loads, repairs, and writes one file.

        Args:
            work_item (WorkItem): Work item.
            project (BatchProcessorModel): Active project.
            step_output_dir (str): Task folder.
            output_path (str): Planned output path.
            policy (dict): Resolved policy.
            context (dict): Runtime context.

        Returns:
            WorkItem: Output work item.
        """
        item_label = os.path.basename(work_item.current_path)
        if not self.passes_name_filters(work_item.current_path):
            return self.finish_unpatched(work_item, step_output_dir, "excluded by the name filters", project, context)
        report_entry = None
        if self.uses_report():
            report_entry = self.find_report_entry(project, work_item)
            skip_reason = self.check_report_entry(report_entry, policy)
            if skip_reason:
                return self.finish_unpatched(work_item, step_output_dir, skip_reason, project, context)
        if self.settings.get("load_scene", True):
            self.load_scene(work_item.current_path)
        if report_entry is not None and not self.revalidates():
            stale_reason = self.get_stale_report_reason(report_entry)
            if stale_reason:
                return self.finish_unpatched(work_item, step_output_dir, stale_reason, project, context)
        baseline = self.get_baseline(project, report_entry, item_label)
        in_scope, reason, policy = policy_module.scope_report(baseline, policy)
        if not in_scope and self.cleans_out_of_scope(baseline.get("score"), policy):
            result = self.run_repairs(project, work_item, baseline, policy, allowed_checks=None, cleanup_only=True)
            return self.finish_repair(work_item, project, step_output_dir, output_path, result, context, baseline)
        if not in_scope:
            self.write_comparison(project, work_item, baseline, baseline)
            record = self.build_unpatched_record(work_item, baseline, reason)
            return self.finish_unpatched(work_item, step_output_dir, reason, project, context, record=record)
        allowed_checks = None
        if report_entry is not None and self.settings.get("report_flagged_only", True):
            allowed_checks = policy_module.get_flagged_checks(report_entry)
        result = self.run_repairs(project, work_item, baseline, policy, allowed_checks)
        return self.finish_repair(work_item, project, step_output_dir, output_path, result, context, baseline)

    @staticmethod
    def build_unpatched_record(work_item, baseline, reason):
        """Builds the record of a scored file that is left alone, keeping its score.

        Args:
            work_item (WorkItem): Work item.
            baseline (dict): Baseline report.
            reason (str): Why it is not patched.

        Returns:
            dict: File record.
        """
        summary = {"score": baseline.get("score"), "status": baseline.get("status")}
        result = {"status": "nothing", "reason": reason, "baseline": summary, "final": summary,
                  "changed": False, "report": baseline}
        sys.stdout.write(f"Repair Animation [not patched] {os.path.basename(work_item.current_path)}: {reason}\n")
        return repair_summary.build_file_record(result, work_item.current_path, repair_summary.OUTCOME_UNPATCHED)

    def get_baseline(self, project, report_entry, item_label):
        """Gets the report the repairs start from.

        With Revalidate on (or no report entry) the open scene is evaluated. Otherwise the report entry
        is used as is, with the skeleton roles resolved in the scene.

        Args:
            project (BatchProcessorModel): Active project.
            report_entry (dict or None): Source report entry.
            item_label (str): File name for messages.

        Returns:
            dict: Baseline report.
        """
        if self.revalidates() or report_entry is None:
            baseline = self.evaluate_current_scene(project, include_series=False)
            if self.settings.get("skeleton_source") == SKELETON_AUTO:
                if baseline.get("mode") == checks_base.MODE_BIPED:
                    sys.stdout.write(f"  Auto skeleton matched {baseline['template']} for {item_label}.\n")
                else:
                    sys.stdout.write(f"  Warning: no unique built-in skeleton matched {item_label}. "
                                     "Only general checks ran. Foot repairs require a mapped skeleton.\n")
            self.print_report_summary(item_label, baseline)
            if report_entry is not None:
                self.compare_with_report(report_entry, baseline)
            return baseline
        baseline = dict(report_entry)
        if not baseline.get("roles"):
            baseline["roles"] = self.resolve_scene_roles(project)
        return baseline

    @staticmethod
    def compare_with_report(report_entry, baseline):
        """Warns when the source report scored the file differently than this task.

        Args:
            report_entry (dict): Source report entry.
            baseline (dict): Fresh evaluation.
        """
        report_score, score = report_entry.get("score"), baseline.get("score")
        if report_score is None or score is None or abs(report_score - score) <= REPORT_SCORE_TOLERANCE:
            return
        sys.stdout.write(f"  Note: the source report scored {report_score}, this task scored {score}. "
                         "The file or the check settings differ; this task's score is used.\n")

    def resolve_scene_roles(self, project):
        """Resolves the skeleton roles in the open scene.

        Args:
            project (BatchProcessorModel): Active project.

        Returns:
            dict: Role key to node path (empty without a skeleton).
        """
        template = self.load_skeleton_template(project)
        if not template:
            return {}
        from gt.core.motion_eval import sampling

        return dict(sampling.resolve_template_in_scene(template).get("roles") or {})

    def get_stale_report_reason(self, report_entry):
        """Checks that a report entry was made on the loaded file's playback range.

        Args:
            report_entry (dict): Source report entry.

        Returns:
            str: Why the report is stale, or "" when it matches.
        """
        from gt.core.motion_eval import sampling
        from gt.tools.batch_processor.tasks import task_repair_animation_scene as scene_module

        report_range = report_entry.get("frame_range")
        if not report_range or self.settings.get("range_mode") != sampling.RANGE_PLAYBACK:
            return ""
        scene_range = scene_module.get_playback_range()
        if [int(round(value)) for value in report_range[:2]] != scene_range:
            return (f"the source report covers frames {list(report_range)} but the file plays {scene_range}; "
                    "the report is stale (turn on Revalidate to score the file again)")
        return ""

    def run_repairs(self, project, work_item, baseline, policy, allowed_checks, cleanup_only=False):
        """Runs the repair loop on the open scene.

        Args:
            project (BatchProcessorModel): Active project.
            work_item (WorkItem): Work item.
            baseline (dict): Baseline report.
            policy (dict): Resolved policy.
            allowed_checks (set or None): Checks flagged by the source report.
            cleanup_only (bool, optional): Run only the glitch cleanup (a file the repairs leave alone).

        Returns:
            dict: auto_repair result plus "frame_range".
        """
        from gt.core.motion_eval.repairs import auto_repair
        from gt.tools.batch_processor.tasks import task_repair_animation_scene as scene_module

        def log(text):
            """Prints a repair message.

            Args:
                text (str): Message.
            """
            sys.stdout.write(f"  {text}\n")

        def evaluate():
            """Scores the open scene, or returns None without revalidation.

            Returns:
                dict or None: Report.
            """
            if not self.revalidates():
                return None
            return self.evaluate_current_scene(project, include_series=False)

        def reload_scene():
            """Loads the unpatched file again (revert fallback when undo is not available).

            Raises:
                RuntimeError: When Load Scene is off (the open scene came from an earlier task).
            """
            if not self.settings.get("load_scene", True):
                raise RuntimeError("a repair could not be undone and Load Scene is off, so the file cannot be "
                                   "loaded again")
            self.load_scene(work_item.current_path)

        template = self.load_skeleton_template(project)
        with scene_module.RepairSceneSession(template, reload_scene, log=log) as session:
            if cleanup_only:
                result = auto_repair.run_cleanup_only(baseline, evaluate, session.apply_steps, session.revert,
                                                      policy, self.get_cleanup(), log=log)
            else:
                result = auto_repair.run_profiles(baseline, evaluate, session.apply_steps, session.revert, policy,
                                                  profiles=self.build_profile_chain(),
                                                  target_score=self.get_target_score(),
                                                  time_limit=self.get_time_limit(), allowed_checks=allowed_checks,
                                                  log=log, cleanup=self.get_cleanup())
        if self.settings.get("skeleton_source") == SKELETON_AUTO and template:
            from gt.core.motion_eval import templates

            result["detected_template"] = next(key for key, value in templates.BUILTIN_TEMPLATES.items()
                                               if value == template)
        result["frame_range"] = scene_module.get_playback_range()
        return result

    def finish_repair(self, work_item, project, step_output_dir, output_path, result, context, baseline=None):
        """Writes a patched file, or handles a file whose repairs were not kept.

        Args:
            work_item (WorkItem): Work item.
            project (BatchProcessorModel): Active project.
            step_output_dir (str): Task folder.
            output_path (str): Planned output path.
            result (dict): Repair loop result.
            context (dict): Runtime context.
            baseline (dict, optional): Initial evaluation for graph comparison.

        Returns:
            WorkItem: Output work item.

        Raises:
            RuntimeError: When a rejected file should fail the item.
        """
        item_label = os.path.basename(work_item.current_path)
        kept = result["status"] in ("accepted", "unverified") and result.get("changed")
        if baseline:
            self.write_comparison(project, work_item, baseline, result.get("report") if kept else baseline)
        if not kept:
            outcome = repair_summary.OUTCOME_REJECTED if result["status"] == "rejected" else \
                repair_summary.OUTCOME_UNPATCHED
            record = repair_summary.build_file_record(result, work_item.current_path, outcome,
                                                      frame_range=result.get("frame_range"))
            sys.stdout.write(f"Repair Animation [{outcome}] {item_label}: {result['reason']}\n")
            if outcome == repair_summary.OUTCOME_REJECTED and self.settings.get("fail_on_rejected"):
                self.write_reports(project, work_item, record, context)
                raise RuntimeError(f"Repair Animation rejected the repairs of {item_label}: {result['reason']}")
            return self.finish_unpatched(work_item, step_output_dir, result["reason"], project, context,
                                         record=record)
        if self.is_dry_run():
            record = repair_summary.build_file_record(result, work_item.current_path, repair_summary.OUTCOME_PREVIEW,
                                                      frame_range=result.get("frame_range"))
            self.print_record(record)
            self.write_reports(project, work_item, record, context)
            return work_item
        self.write_final_score(result)
        from gt.tools.batch_processor.tasks import task_repair_animation_scene as scene_module

        scene_module.write_scene(output_path)
        record = repair_summary.build_file_record(result, work_item.current_path, repair_summary.OUTCOME_PATCHED,
                                                  output_path=output_path, frame_range=result.get("frame_range"))
        self.print_record(record)
        self.write_reports(project, work_item, record, context)
        return task_base.WorkItem(source_path=work_item.source_path, current_path=output_path,
                                  metadata=task_utils.build_metadata(self, work_item))

    def write_final_score(self, result):
        """Writes the patched score attribute when enabled and the result was scored.

        Args:
            result (dict): Repair loop result.
        """
        report = result.get("report") or {}
        if not self.settings.get("write_score") or result["status"] != "accepted" or not report.get("checks"):
            return
        outcome = self.write_score_if_needed(report)
        if outcome.get("message"):
            sys.stdout.write(f"  {outcome['message']}\n")

    @staticmethod
    def print_record(record):
        """Prints the outcome of a file.

        Args:
            record (dict): File record.
        """
        for line in repair_summary.build_file_lines(record):
            sys.stdout.write(f"Repair Animation {line}\n" if not line.startswith(" ") else f"{line}\n")
        sys.stdout.flush()

    def finish_unpatched(self, work_item, step_output_dir, reason, project, context, record=None):
        """Handles a file that is not patched: copy it, pass it on, or stop it.

        Args:
            work_item (WorkItem): Work item.
            step_output_dir (str): Task folder.
            reason (str): Why it was not patched.
            project (BatchProcessorModel): Active project.
            context (dict): Runtime context.
            record (dict, optional): File record (built here when missing).

        Returns:
            WorkItem: Copied file, or the incoming file.

        Raises:
            FileFiltered: When unpatched files stop here.
        """
        item_label = os.path.basename(work_item.current_path)
        if record is None:
            record = repair_summary.build_file_record(None, work_item.current_path, repair_summary.OUTCOME_UNPATCHED,
                                                      reason=reason)
            sys.stdout.write(f"Repair Animation [not patched] {item_label}: {reason}\n")
        action = self.settings.get("unpatched_action") or UNPATCHED_COPY
        if self.is_dry_run() or self.modifies_in_place() or action == UNPATCHED_PASS:
            self.write_reports(project, work_item, record, context)
            return work_item
        if action == UNPATCHED_STOP:
            self.write_reports(project, work_item, record, context)
            raise file_control.FileFiltered(f"[FILTERED] {self.display_name}: {item_label} not patched ({reason})")
        copy_path = self.copy_unpatched(work_item, step_output_dir)
        record["output"] = copy_path
        self.write_reports(project, work_item, record, context)
        return task_base.WorkItem(source_path=work_item.source_path, current_path=copy_path,
                                  metadata=task_utils.build_metadata(self, work_item))

    def copy_unpatched(self, work_item, step_output_dir):
        """Copies an unpatched file unchanged into the task folder.

        Args:
            work_item (WorkItem): Work item.
            step_output_dir (str): Task folder.

        Returns:
            str: Copy path (the existing file when Overwrite is off).
        """
        copy_path = self.build_copy_path(work_item, step_output_dir)
        same_file = os.path.normcase(os.path.abspath(copy_path)) == os.path.normcase(
            os.path.abspath(work_item.current_path))
        if same_file or (os.path.exists(copy_path) and not self.settings.get("overwrite", False)):
            return copy_path
        copy_dir = os.path.dirname(copy_path)
        if copy_dir and not os.path.isdir(copy_dir):
            os.makedirs(copy_dir)
        shutil.copy2(work_item.current_path, copy_path)
        sys.stdout.write(f"  Copied unchanged: {copy_path}\n")
        return copy_path

    # ------------------------------------------------ Current Scene ------------------------------------------------
    def preview_on_current_scene(self, project):
        """Runs the repairs on the open scene, reports the result, and reverts every change.

        Nothing is loaded, written, saved, or logged.

        Args:
            project (BatchProcessorModel): Active project.

        Returns:
            dict: Repair loop result (the scene is left as it was).
        """
        policy = self.build_policy()
        baseline = self.evaluate_current_scene(project, include_series=False)
        in_scope, reason, policy = policy_module.scope_report(baseline, policy)
        cleanup_only = not in_scope and self.cleans_out_of_scope(baseline.get("score"), policy)
        if not in_scope and not cleanup_only:
            return {"status": "nothing", "reason": reason, "baseline": {"score": baseline.get("score")},
                    "final": {"score": baseline.get("score")}, "attempts": [], "steps": [], "changed": False,
                    "skipped_checks": {}}

        def reload_scene():
            """Refuses to reload: the open scene may not be saved.

            Raises:
                RuntimeError: Always.
            """
            raise RuntimeError("Undo is needed to preview repairs on the open scene. Turn on undo and try again.")

        return self.run_repairs_with_reload(project, baseline, policy, reload_scene, cleanup_only=cleanup_only)

    def run_repairs_with_reload(self, project, baseline, policy, reload_scene, cleanup_only=False):
        """Runs the repair loop on the open scene, then reverts every kept repair.

        Args:
            project (BatchProcessorModel): Active project.
            baseline (dict): Baseline report.
            policy (dict): Resolved policy.
            reload_scene (callable): Revert fallback.
            cleanup_only (bool, optional): Run only the glitch cleanup.

        Returns:
            dict: Repair loop result.
        """
        from gt.core.motion_eval.repairs import auto_repair
        from gt.tools.batch_processor.tasks import task_repair_animation_scene as scene_module

        def evaluate():
            """Scores the open scene.

            Returns:
                dict: Report.
            """
            return self.evaluate_current_scene(project, include_series=False)

        template = self.load_skeleton_template(project)
        messages = []
        with scene_module.RepairSceneSession(template, reload_scene, log=messages.append) as session:
            if cleanup_only:
                result = auto_repair.run_cleanup_only(baseline, evaluate, session.apply_steps, session.revert,
                                                      policy, self.get_cleanup(), log=messages.append)
            else:
                result = auto_repair.run_profiles(baseline, evaluate, session.apply_steps, session.revert, policy,
                                                  profiles=self.build_profile_chain(),
                                                  target_score=self.get_target_score(),
                                                  time_limit=self.get_time_limit(), log=messages.append,
                                                  cleanup=self.get_cleanup())
            for item in reversed(list(session.applied)):
                session.revert(item["label"])
        result["messages"] = messages
        return result


def format_preview_lines(task, result):
    """Builds the lines shown after a preview on the open scene.

    Args:
        task (TaskRepairAnimation): Task.
        result (dict): Repair loop result.

    Returns:
        list: Text lines.
    """
    outcome = repair_summary.OUTCOME_PREVIEW if result.get("changed") else (
        repair_summary.OUTCOME_REJECTED if result.get("status") == "rejected" else repair_summary.OUTCOME_UNPATCHED)
    record = repair_summary.build_file_record(result, "current scene", outcome)
    lines = [f"Task: {task.display_name}", "The scene was restored; nothing was saved.", ""]
    lines.extend(repair_summary.build_file_lines(record))
    for check_key, reason in sorted((result.get("skipped_checks") or {}).items()):
        lines.append(f"    left alone: {check_key} ({reason})")
    lines.extend(["", "Attempts:", json.dumps(result.get("attempts") or [], indent=4)])
    return lines

