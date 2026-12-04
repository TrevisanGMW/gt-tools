"""
Batch Processor Cascadeur Script Task

Runs a Python script inside Cascadeur for each work item. Each item starts a fresh,
minimized Cascadeur process that opens the input, runs the script, saves the output,
and quits. Quick mode lets Cascadeur quit as soon as the script returns. Session mode
keeps it open for deferred steps such as AutoPhysics. See gt/utils/cascadeur.py.
"""

from gt.tools.batch_processor import batch_processor_constants as constants
from gt.tools.batch_processor import batch_processor_task_base as task_base
from gt.tools.batch_processor.tasks.task_external_script import TaskExternalScript
from gt.tools.batch_processor.tasks.task_python_script import SCRIPT_MODE_INLINE
import gt.ui.resource_library as ui_res_lib
import gt.utils.cascadeur as utils_cascadeur
import sys

SAMPLE_SCRIPTS_DIRECTORY = "external_cascadeur"
DEFAULT_TIMEOUT_SECONDS = 600
JOB_FILE_PLACEHOLDER = "<job.json>"


class TaskCascadeurScript(TaskExternalScript):
    """Task that runs Python scripts inside a temporary Cascadeur process."""

    task_type = constants.TaskType.CASCADEUR_SCRIPT
    default_display_name = "Cascadeur"
    application_name = "Cascadeur"
    default_target_path_template = "{project-dir}/{task-dir}/{task-idx-padded}_cascadeur"
    icon = ui_res_lib.Icon.app_cascadeur
    category = "External"
    category_icon = ui_res_lib.Icon.batch_category_external
    metadata_scripts_key = "cascadeur_scripts"
    temporary_file_prefix = "cascadeur"
    process_log_name = "cascadeur"
    sample_scripts_directory = SAMPLE_SCRIPTS_DIRECTORY

    def get_default_settings(self):
        """Gets default Cascadeur script task settings.

        Returns:
            dict: Default settings.
        """
        settings = super().get_default_settings()
        settings.update(
            {
                "source_path": "{previous-task-path}",
                "target_path": self.default_target_path_template,
                "script_mode": SCRIPT_MODE_INLINE,
                "script_text": "",
                "script_path": "{project-dir}/scripts/cascadeur_process.py",
                "scripts_path": "{project-dir}/scripts/cascadeur",
                "cascadeur_executable": "",
                "open_input_mode": utils_cascadeur.OPEN_INPUT_AUTO,
                "run_mode": utils_cascadeur.RUN_MODE_QUICK,
                "save_output_scene": True,
                "start_minimized": True,
                "pass_standard_arguments": True,
                "pass_context_arguments": True,
                "pass_environment_arguments": True,
                "wait_for_completion": True,
                "timeout_seconds": DEFAULT_TIMEOUT_SECONDS,
                "require_output_file": True,
                "copy_input_if_output_missing": False,
                "write_process_log": True,
                "output_extension": ".casc",
                "overwrite": False,
            }
        )
        return settings

    def validate(self, project):
        """Validates Cascadeur task settings.

        Args:
            project (BatchProcessorModel): Project containing this task.

        Returns:
            ValidationResult: Collected validation result.
        """
        result = super().validate(project)
        if sys.platform != "win32":
            result.add_warning(
                "Cascadeur jobs are only isolated on Windows. Close other Cascadeur windows before running."
            )
        open_input_mode = self.settings.get("open_input_mode", utils_cascadeur.OPEN_INPUT_AUTO)
        if open_input_mode not in utils_cascadeur.OPEN_INPUT_MODES:
            result.add_error(f"Unknown Cascadeur open input mode: {open_input_mode}")
        run_mode = self.settings.get("run_mode", utils_cascadeur.RUN_MODE_QUICK)
        if run_mode not in utils_cascadeur.RUN_MODES:
            result.add_error(f"Unknown Cascadeur run mode: {run_mode}")
        return result

    def is_session_mode(self):
        """Checks whether jobs keep Cascadeur open for deferred steps.

        Returns:
            bool: True when the run mode is Session.
        """
        return self.settings.get("run_mode") == utils_cascadeur.RUN_MODE_SESSION

    def build_external_command(self, executable_path, script_path, work_item, output_path, project, context_path):
        """Builds a representative Cascadeur command for logs.

        The real command points at a temporary junction and job file created at run time.

        Args:
            executable_path (str): Cascadeur executable path.
            script_path (str): Python script path.
            work_item (WorkItem): Work item being processed.
            output_path (str): Expected output path.
            project (BatchProcessorModel): Active project model.
            context_path (str): JSON context path.

        Returns:
            list: Command arguments.
        """
        return utils_cascadeur.build_launch_command(executable_path, JOB_FILE_PLACEHOLDER)

    def build_job_data(self, script_path, work_item, output_path, project, context_path):
        """Builds the job dictionary read by the Cascadeur runner.

        Args:
            script_path (str): Python script path.
            work_item (WorkItem): Work item being processed.
            output_path (str): Expected output path.
            project (BatchProcessorModel): Active project model.
            context_path (str): JSON context path.

        Returns:
            dict: Job data.
        """
        pass_standard = self.settings.get(
            "pass_standard_arguments",
            self.settings.get("pass_context_arguments", True),
        )
        environment_variables = {}
        if self.settings.get("pass_environment_arguments", True):
            for key, value in self.get_environment_argument_pairs(project=project):
                environment_variables[key] = self.resolve_variable_value(value, project)
        return utils_cascadeur.build_job_data(
            script_path=script_path,
            input_path=work_item.current_path,
            output_path=output_path,
            open_input_mode=self.settings.get("open_input_mode", utils_cascadeur.OPEN_INPUT_AUTO),
            save_output_scene=bool(self.settings.get("save_output_scene", True)),
            session_mode=self.is_session_mode(),
            context_path=context_path if pass_standard else "",
            environment_variables=environment_variables,
            task_name=self.display_name,
            task_id=self.id,
            project_dir=project.get_project_dir() if project else "",
        )

    def resolve_variable_value(self, value, project):
        """Expands variable templates inside a variable value.

        Custom variables such as ``{project-dir}/rigs/hero.casc`` reach the script
        resolved, so scripts never need to know the template syntax.

        Args:
            value (object): Variable value.
            project (BatchProcessorModel): Active project model.

        Returns:
            object: Resolved text, or the original value when it has no template.
        """
        if not project or not isinstance(value, str) or "{" not in value:
            return value
        return project.resolve_template(value, task=self)

    def run_external_script(
        self,
        executable_path,
        script_path,
        work_item,
        output_path,
        project,
        context_path,
        process_log_path=None,
    ):
        """Runs one script in a fresh Cascadeur process and waits for it.

        Args:
            executable_path (str): Cascadeur executable path.
            script_path (str): Python script path.
            work_item (WorkItem): Work item being processed.
            output_path (str): Expected output path.
            project (BatchProcessorModel): Active project model.
            context_path (str): JSON context path.
            process_log_path (str, optional): Path used to capture output.
        """
        job_data = self.build_job_data(
            script_path=script_path,
            work_item=work_item,
            output_path=output_path,
            project=project,
            context_path=context_path,
        )
        timeout_seconds = int(self.settings.get("timeout_seconds") or 0)
        self.write_process_log(
            log_path=process_log_path,
            command=self.build_external_command(
                executable_path, script_path, work_item, output_path, project, context_path
            ),
            return_code="LAUNCH",
            input_path=work_item.current_path,
            output_path=output_path,
            script_path=script_path,
            context_path=context_path,
        )
        result = utils_cascadeur.run_cascadeur_job(
            executable_path=executable_path,
            job_data=job_data,
            timeout_seconds=timeout_seconds,
            start_minimized=bool(self.settings.get("start_minimized", True)),
        )
        self.write_process_log(
            log_path=process_log_path,
            command=result.get("command") or [],
            stdout_text=result.get("log_text", ""),
            stderr_text=format_result_details(result),
            return_code=result.get("status"),
            input_path=work_item.current_path,
            output_path=output_path,
            script_path=script_path,
            context_path=context_path,
        )
        status = result.get("status")
        if status == utils_cascadeur.STATUS_SUCCEEDED:
            return
        log_hint = f" See log: {process_log_path}" if process_log_path else ""
        raise RuntimeError(f"Cascadeur job {status}: {result.get('error') or 'unknown error'}.{log_hint}")

    def resolve_executable(self, project=None):
        """Resolves the configured Cascadeur executable path.

        Falls back to common install folders when the setting is empty.

        Args:
            project (BatchProcessorModel, optional): Active project model.

        Returns:
            str: Resolved executable path.
        """
        value = self.settings.get("cascadeur_executable") or ""
        if not str(value).strip():
            return task_base.normalize_path(utils_cascadeur.find_cascadeur_executable())
        if project:
            return project.resolve_template_path(value, task=self)
        return task_base.normalize_path(value)


def format_result_details(result):
    """Formats result details that do not belong in the script output.

    Args:
        result (dict): Result from run_cascadeur_job.

    Returns:
        str: Error, traceback, Cascadeur log errors, and license flags.
    """
    lines = []
    if result.get("error"):
        lines.append(f"Error: {result.get('error')}")
    if result.get("traceback"):
        lines.append(result.get("traceback").rstrip())
    for error_line in result.get("cascadeur_errors") or []:
        lines.append(f"Cascadeur log: {error_line}")
    if "export_available" in result:
        lines.append(
            f"Export available: {result.get('export_available')}, "
            f"Pro features: {result.get('pro_features_available')}"
        )
    lines.append(f"Elapsed: {result.get('elapsed_seconds')}s, process exit code: {result.get('return_code')}")
    return "\n".join(lines)


def find_cascadeur_executable():
    """Finds a Cascadeur executable in common install locations.

    Returns:
        str: Normalized executable path, or an empty string.
    """
    found_path = utils_cascadeur.find_cascadeur_executable()
    return task_base.normalize_path(found_path) if found_path else ""
