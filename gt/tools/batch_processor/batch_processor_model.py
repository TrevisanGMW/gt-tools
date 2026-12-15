"""
Batch Processor Model

Project data, serialization, validation, and task ordering live here so the
tool remains usable without loading the UI.
"""

from gt.tools.batch_processor import batch_processor_constants as constants
from gt.tools.batch_processor import batch_processor_tasks as tasks
from gt.tools.batch_processor import batch_processor_projects as projects
from gt.tools.batch_processor import batch_processor_run_state as run_state
from gt.tools.batch_processor import batch_processor_input_metadata as input_metadata
import copy
import datetime
import json
import logging
import os
import re
import socket
import tempfile

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_ENVIRONMENT_PATTERN = re.compile(r"\{([a-zA-Z0-9_-]+)\}")
_CUSTOM_ENVIRONMENT_NAME_PATTERN = re.compile(r"^\{[a-zA-Z0-9_-]+\}$")
_LEGACY_INDEX_ENVIRONMENT_ALIASES = {
    "previous-task-idx": "previous-task-idx-padded",
    "previous-previous-task-idx": "previous-previous-task-idx-padded",
    "pre-previous-task-idx": "pre-previous-task-idx-padded",
    "next-task-idx": "next-task-idx-padded",
}
_RESERVED_ENVIRONMENT_KEYS = set(run_state.ENVIRONMENT_KEYS) | {
    "input-file",
    "input-string",
    "input-string-index",
    "project-name",
    "project-sanitized-name",
    "project-notes",
    "project-dir",
    "project-file-dir",
    "project-path",
    "project-parent-dir",
    "project-grandparent-dir",
    "input-dir",
    "task-dir",
    "output-dir",
    "temp-dir",
    "home-dir",
    "desktop-dir",
    "year",
    "month",
    "day",
    "time",
    "hostname",
    "worker-count",
    "multi-instance",
    "log-dir",
    "task-name",
    "task-sanitized-name",
    "task-type",
    "task-id",
    "task-idx-padded",
    "task-index",
    "seg-task-idx-padded",
    "seg-task-index",
    "previous-task-name",
    "previous-task-sanitized-name",
    "previous-task-path",
    "previous-previous-task-path",
    "pre-previous-task-path",
    "previous-previous-task-name",
    "previous-previous-task-sanitized-name",
    "previous-previous-task-idx",
    "previous-previous-task-index",
    "pre-previous-task-name",
    "pre-previous-task-sanitized-name",
    "pre-previous-task-idx",
    "pre-previous-task-index",
    "previous-task-idx",
    "previous-task-index",
    "next-task-name",
    "next-task-sanitized-name",
    "next-task-path",
    "future-task-path",
    "next-task-idx",
    "next-task-index",
}
_RESERVED_ENVIRONMENT_KEYS.update(
    f"{segment_prefix}{task_prefix}-{index_suffix}"
    for segment_prefix in ("", "seg-")
    for task_prefix in ("task", "previous-task", "previous-previous-task", "pre-previous-task", "next-task")
    for index_suffix in ("idx-padded", "index")
)


def _build_task_index_environment_variables(task_indices):
    """Builds consistently named project and segment index values.

    Args:
        task_indices (dict): Task variable prefixes mapped to project and
            segment index pairs. Missing or excluded tasks use zero.

    Returns:
        dict: Padded and unpadded index values for both scopes.
    """
    environment_variables = {}
    for task_prefix, index_pair in task_indices.items():
        project_index, segment_index = index_pair
        for segment_prefix, task_index in (("", project_index), ("seg-", segment_index)):
            task_index = int(task_index)
            environment_variables[f"{segment_prefix}{task_prefix}-idx-padded"] = f"{task_index:02d}"
            environment_variables[f"{segment_prefix}{task_prefix}-index"] = str(task_index)
    return environment_variables


def normalize_environment_key(key):
    """Normalizes an environment variable key.

    Args:
        key (str): Environment variable key with or without braces.

    Returns:
        str: Lowercase hyphen-separated key without braces.
    """
    key = str(key or "").strip()
    key = key.strip("{}")
    key = key.replace("_", "-")
    return key.lower()


def format_environment_key(key):
    """Formats an environment variable key using batch placeholder syntax.

    Args:
        key (str): Environment variable key.

    Returns:
        str: Key wrapped in braces.
    """
    return "{" + normalize_environment_key(key) + "}"


def is_valid_custom_environment_name(name):
    """Checks whether a custom environment variable name uses placeholder syntax.

    Args:
        name (str): Variable name to validate.

    Returns:
        bool: True if the name matches the required ``{name}`` pattern.
    """
    return bool(_CUSTOM_ENVIRONMENT_NAME_PATTERN.match(str(name or "").strip()))


def is_run_once_task(task):
    """Checks whether a task is set to run once before or after all jobs.

    Args:
        task (BatchTask): Task to inspect.

    Returns:
        bool: True when Run Once Before or Run Once After All Jobs is on and supported.
    """
    before = getattr(task, "supports_run_once_before_jobs", False) and task.settings.get(
        "run_once_before_multi_instance", False)
    after = getattr(task, "supports_run_once_after_jobs", False) and task.settings.get(
        "run_once_after_multi_instance", False)
    return bool(before or after)


def all_tasks_run_once(task_list):
    """Checks whether every processing task runs once, so the project needs no input files.

    Args:
        task_list (list): Enabled tasks.

    Returns:
        bool: True when there is at least one processing task and all of them run once.
    """
    processing_tasks = [task for task in task_list if tasks.is_processing_task(task)]
    return bool(processing_tasks) and all(is_run_once_task(task) for task in processing_tasks)


class BatchProcessorModel:
    """Data model for a batch processing project."""

    def __init__(self):
        """Initializes a new batch processor model."""
        self.project_file_path = None
        self.project_name = constants.Project.DEFAULT_NAME
        self.notes = ""
        self.environment_variables = dict(constants.Project.DEFAULT_ENVIRONMENT_VARIABLES)
        self.custom_environment_variables = {}
        self._suppress_custom_environment_query_errors = False
        self.run_settings = dict(constants.Project.DEFAULT_RUN_SETTINGS)
        self.tasks = []
        self.extra_data = {}
        self.reset_project()

    @property
    def paths(self):
        """Gets legacy path values for backward compatibility.

        Returns:
            dict: Legacy path key mapping.
        """
        return {
            "project_dir": self.environment_variables.get("project-dir", ""),
            "input_dir": self.environment_variables.get("input-dir", ""),
            "process_dir": self.environment_variables.get("task-dir", ""),
            "output_dir": self.environment_variables.get("output-dir", ""),
        }

    @paths.setter
    def paths(self, value):
        """Sets environment variables from legacy path values.

        Args:
            value (dict): Legacy path mapping.
        """
        self.environment_variables = self._environment_from_legacy_paths(value or {})

    @property
    def modules(self):
        """Gets tasks using the old module attribute name.

        Returns:
            list: Batch processor tasks.
        """
        return self.tasks

    @modules.setter
    def modules(self, value):
        """Sets tasks using the old module attribute name.

        Args:
            value (list): Batch processor tasks.
        """
        self.tasks = value

    def reset_project(self):
        """Resets this model to a new default project."""
        self.project_file_path = None
        self.recovered_snapshot_path = None
        self.recovered_source_path = None
        self.project_name = constants.Project.DEFAULT_NAME
        self.notes = ""
        self.environment_variables = dict(constants.Project.DEFAULT_ENVIRONMENT_VARIABLES)
        self.custom_environment_variables = {}
        self.run_settings = dict(constants.Project.DEFAULT_RUN_SETTINGS)
        self.tasks = [tasks.TaskInput()]
        self.extra_data = {}

    def get_custom_environment_variables(self):
        """Gets a copy of the project custom environment-variable definitions.

        Returns:
            dict: Custom variables keyed by normalized, unbraced name.
        """
        return {
            key: dict(value)
            for key, value in self.custom_environment_variables.items()
        }

    def set_custom_environment_variables(self, custom_environment_variables):
        """Stores normalized project custom environment-variable definitions.

        Args:
            custom_environment_variables (dict): Variable data keyed by a
                braced or unbraced variable name.
        """
        self.custom_environment_variables = self._normalize_custom_environment_variables(
            custom_environment_variables
        )

    def set_suppress_custom_environment_query_errors(self, suppress_errors):
        """Sets whether custom query failures are silent during editing and runs.

        This preference is excluded from saved project data, but carried in
        temporary worker snapshots so standalone processes honor the UI setting.

        Args:
            suppress_errors (bool): Whether query failures should omit console errors and tracebacks.
        """
        self._suppress_custom_environment_query_errors = bool(suppress_errors)

    @staticmethod
    def is_custom_environment_name_available(name):
        """Checks whether a variable name can be used by a custom definition.

        Args:
            name (str): Variable name using the required ``{name}`` syntax.

        Returns:
            bool: True if the name is valid and does not replace a built-in
            environment variable.
        """
        if not is_valid_custom_environment_name(name):
            return False
        normalized_name = normalize_environment_key(name)
        return (normalized_name not in _RESERVED_ENVIRONMENT_KEYS
                and not input_metadata.is_metadata_variable_key(normalized_name))

    @staticmethod
    def get_reserved_environment_keys():
        """Gets names reserved for built-in batch environment variables.

        Returns:
            set: Normalized environment variable names that cannot be custom.
        """
        return set(_RESERVED_ENVIRONMENT_KEYS)

    @property
    def project_reference_path(self):
        """Gets the source used to resolve project tokens independently of saving.

        Returns:
            str or None: Saved path or original location of a detached snapshot.
        """
        return self.project_file_path or self.recovered_source_path

    def get_project_dir(self):
        """Gets the project folder used to resolve relative paths.

        Returns:
            str: Configured project directory, directory containing the project file, or an empty string.
        """
        configured_project_dir = self.environment_variables.get("project-dir")
        if configured_project_dir:
            configured_project_dir = str(configured_project_dir).strip()
            project_file_dir_token = format_environment_key("project-file-dir")
            if project_file_dir_token in configured_project_dir:
                project_file_dir = self.get_project_file_dir()
                if not project_file_dir:
                    if (
                        configured_project_dir == project_file_dir_token
                        and self.project_reference_path
                    ):
                        return os.path.dirname(os.path.abspath(self.project_reference_path))
                    return ""
                configured_project_dir = configured_project_dir.replace(
                    project_file_dir_token, project_file_dir
                )
            if os.path.isabs(str(configured_project_dir)):
                return tasks.normalize_path(configured_project_dir)
            if self.project_reference_path:
                project_file_dir = os.path.dirname(os.path.abspath(self.project_reference_path))
                return tasks.normalize_path(os.path.join(project_file_dir, str(configured_project_dir)))
            return ""
        if self.project_reference_path:
            return os.path.dirname(os.path.abspath(self.project_reference_path))
        return ""

    def get_project_file_dir(self):
        """Gets the directory containing the current project file.

        Returns:
            str: Directory of the saved project or original snapshot source.
                Returns an empty string when no location is available.
        """
        if not self.project_reference_path:
            return ""

        project_file_path = os.path.abspath(str(self.project_reference_path))
        if not self.recovered_source_path and not os.path.isfile(project_file_path):
            return ""

        return tasks.normalize_path(os.path.dirname(project_file_path))

    def resolve_path(self, path):
        """Resolves a project-relative, template-based, or absolute path.

        Args:
            path (str): Path to resolve.

        Returns:
            str: Normalized absolute path.
        """
        return self.resolve_template_path(path)

    def resolve_template(self, template, task=None, task_index=None, include_neighbor_paths=True):
        """Resolves a string containing batch environment variables.

        Args:
            template (str): Template string containing variables such as "{project-dir}".
            task (BatchTask, optional): Task used to resolve task-specific variables.
            task_index (int, optional): One-based task index.
            include_neighbor_paths (bool, optional): Whether previous/next task path variables should resolve.

        Returns:
            str: Template with known variables replaced.
        """
        if template is None:
            return ""
        resolved = str(template)
        for _ in range(10):
            environment_variables = self.get_environment_variables(
                task=task,
                task_index=task_index,
                include_braces=False,
                include_neighbor_paths=include_neighbor_paths,
            )

            def replace_variable(match):
                """Replaces one environment variable match.

                Args:
                    match (re.Match): Regex match object.

                Returns:
                    str: Replacement value.
                """
                key = normalize_environment_key(match.group(1))
                key = _LEGACY_INDEX_ENVIRONMENT_ALIASES.get(key, key)
                if key in ("input-file", "input-string") or input_metadata.is_metadata_variable_key(key):
                    return match.group(0)
                if key not in environment_variables:
                    return match.group(0)
                return str(environment_variables.get(key) or "")

            new_resolved = _ENVIRONMENT_PATTERN.sub(replace_variable, resolved)
            if new_resolved == resolved:
                break
            resolved = new_resolved
        runtime_values = getattr(self, "_input_string_environment", {})
        resolved = re.sub(
            r"\{input[-_](file|string)\}",
            lambda match: str(runtime_values.get(f"input-{match.group(1).lower()}", "")),
            resolved,
            flags=re.IGNORECASE,
        )
        return input_metadata.replace_metadata_variables(resolved, runtime_values)

    def resolve_template_path(self, path, task=None, task_index=None, include_neighbor_paths=True):
        """Resolves a path after expanding batch environment variables.

        Args:
            path (str): Path or path template to resolve.
            task (BatchTask, optional): Task used to resolve task-specific variables.
            task_index (int, optional): One-based task index.
            include_neighbor_paths (bool, optional): Whether previous/next task path variables should resolve.

        Returns:
            str: Normalized absolute path, or an empty string for empty input.
        """
        if not path:
            return ""
        if self.path_uses_project_dir(path) and not self.get_project_dir():
            return ""
        if (
            format_environment_key("project-file-dir") in str(path)
            and not self.get_project_file_dir()
        ):
            return ""
        path = self.resolve_template(
            path,
            task=task,
            task_index=task_index,
            include_neighbor_paths=include_neighbor_paths,
        )
        if not path:
            return ""
        if os.path.isabs(str(path)):
            return tasks.normalize_path(path)
        project_dir = self.get_project_dir()
        if not project_dir:
            return ""
        return tasks.normalize_path(os.path.join(project_dir, str(path)))

    def add_task(self, task):
        """Adds a process task to this project.

        Args:
            task (BatchTask): Task to add.

        Returns:
            BatchTask: Added task.
        """
        self.tasks.append(task)
        return task

    def insert_task(self, task, index=None):
        """Inserts a process task into this project.

        Args:
            task (BatchTask): Task to insert.
            index (int, optional): Zero-based insertion index. Appends when omitted or out of range.

        Returns:
            BatchTask: Inserted task.
        """
        if index is None:
            self.tasks.append(task)
            return task
        index = max(0, min(int(index), len(self.tasks)))
        self.tasks.insert(index, task)
        return task

    def add_task_from_dict(self, data, index=None, reinitialize_id=True):
        """Creates and inserts a task from serialized data.

        Args:
            data (dict): Serialized task data.
            index (int, optional): Zero-based insertion index.
            reinitialize_id (bool, optional): Whether to generate a fresh task identifier.

        Returns:
            BatchTask: Inserted task.
        """
        task_data = dict(data or {})
        if reinitialize_id:
            task_data.pop("id", None)
        task = tasks.create_task_from_dict(task_data)
        return self.insert_task(task=task, index=index)

    def add_task_by_type(self, task_type):
        """Creates and adds a process task by type key.

        Args:
            task_type (str): Task type key.

        Returns:
            BatchTask: Added task.
        """
        task = tasks.create_task(task_type=task_type)
        return self.add_task(task)

    def duplicate_task(self, task_id):
        """Duplicates a task and inserts the duplicate after the original.

        Args:
            task_id (str): Identifier for the task to duplicate.

        Returns:
            BatchTask or None: Duplicated task, if the source was found.
        """
        source_task = self.get_task(task_id)
        if not source_task:
            return None
        source_index = self.tasks.index(source_task)
        task_data = source_task.to_dict()
        task_data.pop("id", None)
        task_data["display_name"] = "{0} Copy".format(source_task.display_name)
        return self.add_task_from_dict(data=task_data, index=source_index + 1, reinitialize_id=True)

    def remove_task(self, task_id):
        """Removes a task by identifier.

        Args:
            task_id (str): Task id to remove.

        Returns:
            bool: True when a task was removed.
        """
        for index, task in enumerate(self.tasks):
            if task.id == task_id:
                del self.tasks[index]
                return True
        return False

    def get_task(self, task_id):
        """Gets a task by identifier.

        Args:
            task_id (str): Task id to find.

        Returns:
            BatchTask or None: Matching task, if found.
        """
        for task in self.tasks:
            if task.id == task_id:
                return task
        return None

    def get_input_task(self):
        """Gets the first input task in this project.

        Returns:
            InputTask or None: First input task, if present.
        """
        for task in self.tasks:
            if task.is_input_task:
                return task
        return None

    def get_enabled_tasks(self):
        """Gets enabled tasks in project order.

        Returns:
            list: Enabled process tasks.
        """
        return [task for task in self.tasks if task.enabled]

    def get_input_tasks(self, enabled_only=True):
        """Gets input tasks in project order.

        Args:
            enabled_only (bool, optional): If True, only enabled input tasks are returned.

        Returns:
            list: Input tasks.
        """
        input_tasks = [task for task in self.tasks if task.is_input_task]
        if enabled_only:
            input_tasks = [task for task in input_tasks if task.enabled]
        return input_tasks

    def get_task_segments(self, task_list=None):
        """Splits tasks into ordered segments at input segment boundaries.

        A new segment begins at every input task that starts a new input list.
        Input tasks without that flag join the current segment, preserving the
        merge behavior used to combine multiple input folders. Tasks before the
        first input task form a leading segment of their own.

        Args:
            task_list (list, optional): Tasks to segment. Defaults to the
                enabled tasks in project order.

        Returns:
            list: List of task lists, one per segment, in project order.
        """
        tasks = task_list if task_list is not None else self.get_enabled_tasks()
        segments = []
        current_segment = []
        for task in tasks:
            if task.starts_new_input_list() and current_segment:
                segments.append(current_segment)
                current_segment = []
            current_segment.append(task)
        if current_segment:
            segments.append(current_segment)
        return segments

    def get_separator_tasks(self, start_task_id):
        """Gets all tasks from a visible separator up to the next separator.

        Disabled tasks remain part of the group. These visual boundaries are
        independent of the input boundaries used during execution.

        Args:
            start_task_id (str): Identifier of the task carrying the separator.

        Returns:
            list: Ordered tasks in the group, or an empty list for a stale marker.
        """
        start_task = self.get_task(start_task_id)
        if not start_task or not start_task.shows_segment_separator():
            return []
        segment_tasks = []
        for task in self.tasks[self.tasks.index(start_task):]:
            if segment_tasks and task.shows_segment_separator():
                break
            segment_tasks.append(task)
        return segment_tasks

    def set_separator_tasks_enabled(self, start_task_id, enabled):
        """Sets the enabled state of every task in a separator group.

        Args:
            start_task_id (str): Identifier of the task carrying the separator.
            enabled (bool): Enabled state to apply to all tasks in the group.

        Returns:
            list: Tasks whose enabled state was set.
        """
        segment_tasks = self.get_separator_tasks(start_task_id)
        for task in segment_tasks:
            task.enabled = bool(enabled)
        return segment_tasks

    def create_separator_project(self, start_task_id):
        """Copies a separator group into an independent, importable project.

        The copy keeps task settings and enabled states. Importing it through
        Import Project uses the destination project's settings and fresh IDs.

        Args:
            start_task_id (str): Identifier of the task carrying the separator.

        Returns:
            BatchProcessorModel or None: Segment project, or None for a stale marker.
        """
        segment_tasks = self.get_separator_tasks(start_task_id)
        if not segment_tasks:
            return None
        segment_project = type(self)()
        segment_project.read_data_from_dict({
            "project_name": segment_tasks[0].get_segment_display_name(),
            "tasks": copy.deepcopy([task.to_dict() for task in segment_tasks]),
        })
        return segment_project

    def has_input_segments(self, task_list=None):
        """Checks whether tasks split into more than one input segment.

        Args:
            task_list (list, optional): Tasks to inspect. Defaults to enabled tasks.

        Returns:
            bool: True when at least one segment boundary is present.
        """
        return len(self.get_task_segments(task_list=task_list)) > 1

    def build_run_settings_plan(self, selected_tasks, excluded_task_ids=None):
        """Builds when run settings change during a multi-instance run.

        Enabled "Settings Override" tasks before the first selected task
        (shortened runs) are folded into the initial settings, so a partial run
        uses the same settings it would have reached in a full run. Selected
        Settings Override tasks are scheduled at segment barriers.

        Args:
            selected_tasks (list): Enabled tasks selected for the run, in order.
            excluded_task_ids (list, optional): Task ids that do not run as segment
                work, such as run-once before/after tasks.

        Returns:
            dict: "initial" holds the effective starting run settings, "segments"
                one override dictionary per processing segment, and "final" the
                overrides applied before the run-once finalization phase.
        """
        from gt.tools.batch_processor import batch_processor_run_settings as run_settings

        selected_tasks = list(selected_tasks or [])
        excluded_task_ids = set(excluded_task_ids or [])
        preceding_tasks = []
        if selected_tasks:
            first_task_id = selected_tasks[0].id
            for task in self.get_enabled_tasks():
                if task.id == first_task_id:
                    break
                preceding_tasks.append(task)
        content_tasks = [task for task in selected_tasks if task.id not in excluded_task_ids]
        schedule = run_settings.build_run_settings_schedule(self.get_task_segments(task_list=content_tasks))
        base_settings = {key: self.run_settings.get(key) for key in run_settings.RUNTIME_SETTING_KEYS}
        first_segment = schedule["segments"][0] if schedule["segments"] else {}
        initial = run_settings.merge_overrides(
            base_settings,
            run_settings.collect_overrides(preceding_tasks),
            first_segment,
        )
        initial = {key: run_settings.normalize_setting_value(key, value) for key, value in initial.items()}
        return {"initial": initial, "segments": schedule["segments"], "final": schedule["final"]}

    def discover_segment_input_files(self, segment_tasks):
        """Discovers input files for a single segment's input tasks.

        Unlike discover_input_files, which merges every input task in the
        project, this only considers the input tasks that belong to the given
        segment. It is used by multi-instance runs to fan out one segment at a
        time, discovering later-segment files only once earlier segments have
        produced their outputs.

        Args:
            segment_tasks (list): Tasks that make up one segment.

        Returns:
            list: Sorted discovered input file paths for the segment.
        """
        discovered = []
        for task in segment_tasks or []:
            if getattr(task, "is_input_task", False) and task.enabled:
                discovered.extend(task.discover_files(self))
        return sorted(set(discovered))

    def get_segment_for_task(self, task, task_list=None):
        """Gets the segment that contains a task.

        Args:
            task (BatchTask): Task to locate.
            task_list (list, optional): Tasks to segment. Defaults to enabled tasks.

        Returns:
            list or None: Tasks in the segment containing the task, or None.
        """
        if not task:
            return None
        for segment in self.get_task_segments(task_list=task_list):
            if any(segment_task.id == task.id for segment_task in segment):
                return segment
        return None

    def discover_incoming_files_for_task(self, task):
        """Discovers the incoming input files available to a task in its segment.

        Only the input tasks in the same segment as the given task are used, so a
        task placed after a "Start New Input List" boundary no longer reports the
        earlier segments' files.

        Args:
            task (BatchTask): Task requesting its incoming files.

        Returns:
            list: Sorted discovered incoming file paths for the task's segment.
        """
        segment = self.get_segment_for_task(task)
        if segment is None:
            segment = self.get_segment_for_task(task, task_list=list(self.tasks))
        if segment is None:
            return self.discover_input_files()
        return self.discover_segment_input_files(segment)

    def get_task_environment_index(self, task, enabled_only=None):
        """Gets the one-based task index used by path environment variables.

        Args:
            task (BatchTask): Task to index.
            enabled_only (bool, optional): Whether disabled tasks should be ignored. When
                omitted, the project automation setting determines the behavior.

        Returns:
            int: One-based task index. Tasks excluded from index variables return 0.
        """
        if not task:
            return 0
        if enabled_only is None:
            enabled_only = bool(self.run_settings.get("ignore_disabled_tasks_for_task_index", False))
        task_list = self.get_enabled_tasks() if enabled_only else list(self.tasks)
        task_index = 0
        for current_task in task_list:
            if not current_task.includes_task_index():
                if current_task.id == task.id:
                    return 0
                continue
            task_index += 1
            if current_task.id == task.id:
                return task_index
        return 0

    def get_segment_task_environment_index(self, task, enabled_only=None):
        """Gets the one-based task index within the task's segment.

        Visible separators and new input lists reset the counter before their
        task is counted. Boundaries remain in project order even when disabled
        tasks are ignored, keeping segment numbering stable for partial runs.

        Args:
            task (BatchTask): Task to index.
            enabled_only (bool, optional): Whether to ignore disabled tasks in
                the count. Defaults to the project's index automation setting.

        Returns:
            int: Segment task index, or 0 for excluded, ignored, or missing tasks.
        """
        if not task:
            return 0
        if enabled_only is None:
            enabled_only = bool(self.run_settings.get("ignore_disabled_tasks_for_task_index", False))
        segment_task_index = 0
        for current_task in self.tasks:
            if current_task.starts_new_input_list() or current_task.shows_segment_separator():
                segment_task_index = 0
            if not current_task.includes_task_index() or (enabled_only and not current_task.enabled):
                if current_task.id == task.id:
                    return 0
                continue
            segment_task_index += 1
            if current_task.id == task.id:
                return segment_task_index
        return 0

    def get_previous_task(self, task, enabled_only=True):
        """Gets the previous task in project order.

        Args:
            task (BatchTask): Task used as the lookup point.
            enabled_only (bool, optional): Whether disabled tasks should be ignored.

        Returns:
            BatchTask or None: Previous task, if available.
        """
        if not task:
            return None
        task_list = self.get_enabled_tasks() if enabled_only else list(self.tasks)
        previous_task = None
        for current_task in task_list:
            if current_task.id == task.id:
                return previous_task
            previous_task = current_task
        return None

    def get_next_task(self, task, enabled_only=True):
        """Gets the next task in project order.

        Args:
            task (BatchTask): Task used as the lookup point.
            enabled_only (bool, optional): Whether disabled tasks should be ignored.

        Returns:
            BatchTask or None: Next task, if available.
        """
        if not task:
            return None
        task_list = self.get_enabled_tasks() if enabled_only else list(self.tasks)
        for index, current_task in enumerate(task_list):
            if current_task.id == task.id:
                next_index = index + 1
                if next_index < len(task_list):
                    return task_list[next_index]
                return None
        return None

    def get_previous_task_path(self, task, enabled_only=True):
        """Gets the resolved path produced or represented by the previous task.

        Args:
            task (BatchTask): Task used as the lookup point.
            enabled_only (bool, optional): Whether disabled tasks should be ignored.

        Returns:
            str: Resolved previous task path, or an empty string.
        """
        previous_task = self.get_previous_task(task=task, enabled_only=enabled_only)
        if not previous_task:
            return ""
        previous_index = self.get_task_environment_index(previous_task)
        return self.resolve_task_path_without_neighbor_paths(previous_task, previous_index)

    def get_previous_previous_task_path(self, task, enabled_only=True):
        """Gets the resolved path produced by the task before the previous task.

        Args:
            task (BatchTask): Task used as the lookup point.
            enabled_only (bool, optional): Whether disabled tasks should be ignored.

        Returns:
            str: Resolved path, or an empty string.
        """
        previous_task = self.get_previous_task(task=task, enabled_only=enabled_only)
        before_previous_task = self.get_previous_task(task=previous_task, enabled_only=enabled_only)
        if not before_previous_task:
            return ""
        task_index = self.get_task_environment_index(before_previous_task)
        return self.resolve_task_path_without_neighbor_paths(before_previous_task, task_index)

    def get_next_task_path(self, task, enabled_only=True):
        """Gets the resolved path produced or represented by the next task.

        Args:
            task (BatchTask): Task used as the lookup point.
            enabled_only (bool, optional): Whether disabled tasks should be ignored.

        Returns:
            str: Resolved next task path, or an empty string.
        """
        next_task = self.get_next_task(task=task, enabled_only=enabled_only)
        if not next_task:
            return ""
        next_index = self.get_task_environment_index(next_task)
        return self.resolve_task_path_without_neighbor_paths(next_task, next_index)

    def resolve_task_path_without_neighbor_paths(self, task, task_index=None):
        """Resolves a task path without expanding previous/next task path variables.

        Args:
            task (BatchTask): Task to resolve.
            task_index (int, optional): One-based task index.

        Returns:
            str: Resolved task path.
        """
        if not task:
            return ""
        if getattr(task, "is_task_path_passthrough", False):
            previous_task = self.get_previous_task(task=task, enabled_only=True)
            previous_index = self.get_task_environment_index(previous_task)
            return self.resolve_task_path_without_neighbor_paths(previous_task, previous_index)
        return self.resolve_template_path(
            task.get_task_path_template(),
            task=task,
            task_index=task_index,
            include_neighbor_paths=False,
        )

    def discover_input_files(self):
        """Discovers input files using all enabled input tasks.

        Returns:
            list: Discovered input file paths.
        """
        discovered = []
        for input_task in self.get_input_tasks(enabled_only=True):
            discovered.extend(input_task.discover_files(self))
        return sorted(set(discovered))

    def discover_input_work_items(self):
        """Discovers input work items using all enabled input tasks.

        Returns:
            list: Discovered input work items.
        """
        discovered = {}
        for input_task in self.get_input_tasks(enabled_only=True):
            for work_item in input_task.prepare(self):
                discovered.setdefault(work_item.source_path, work_item)
        return [discovered[key] for key in sorted(discovered.keys())]

    def get_logs_dir(self):
        """Gets the resolved run log directory.

        Returns:
            str: Resolved log directory path.
        """
        log_path = self.run_settings.get("log_path") or constants.Project.DEFAULT_RUN_SETTINGS.get("log_path")
        if self.path_uses_project_dir(log_path) and not self.get_project_dir():
            return ""
        resolved = str(log_path or "")
        basic_variables = {
            "project-dir": self.get_project_dir(),
            "input-dir": self.environment_variables.get("input-dir", ""),
            "task-dir": self.environment_variables.get("task-dir", ""),
            "output-dir": self.environment_variables.get("output-dir", ""),
            "home-dir": os.path.expanduser("~"),
            "desktop-dir": os.path.join(os.path.expanduser("~"), "Desktop"),
        }
        for _ in range(10):
            def replace_variable(match):
                """Replaces one log-path environment variable match.

                Args:
                    match (re.Match): Regex match object.

                Returns:
                    str: Replacement value.
                """
                key = normalize_environment_key(match.group(1))
                if key not in basic_variables:
                    return match.group(0)
                return str(basic_variables.get(key) or "")

            new_resolved = _ENVIRONMENT_PATTERN.sub(replace_variable, resolved)
            if new_resolved == resolved:
                break
            resolved = new_resolved
        if os.path.isabs(resolved):
            return tasks.normalize_path(resolved)
        project_dir = self.get_project_dir()
        if not project_dir:
            return ""
        return tasks.normalize_path(os.path.join(project_dir, resolved))

    def validate_project(self, task_list=None):
        """Validates project paths and task settings.

        Args:
            task_list (list, optional): Specific enabled task range to validate. When omitted, all enabled tasks
                are validated.

        Returns:
            ValidationResult: Collected validation result.
        """
        result = tasks.ValidationResult()
        if not self.tasks:
            result.add_warning("Project has no tasks.")
            return result
        validating_full_project = task_list is None
        task_list = self.get_enabled_tasks() if task_list is None else list(task_list)
        if (validating_full_project and not self.get_input_tasks(enabled_only=True)
                and not all_tasks_run_once(task_list)):
            result.add_warning("Project has no enabled input tasks.")

        for task in task_list:
            result.extend(task.validate_common_settings(self))
            result.extend(task.validate(self))
        return result

    def to_dict(self):
        """Serializes this project.

        Returns:
            dict: Serializable project data.
        """
        data = dict(self.extra_data)
        run_settings = dict(self.run_settings)
        run_settings.pop("force_recook", None)
        run_settings.pop("stop_on_error", None)
        run_settings = self._filter_current_run_settings(run_settings)
        data.update(
            {
                "version": constants.Project.VERSION,
                "project_name": self.project_name,
                "notes": self.notes,
                "environment_variables": dict(self.environment_variables),
                "custom_environment_variables": self.get_custom_environment_variables(),
                "run_settings": run_settings,
                "tasks": [task.to_dict() for task in self.tasks],
            }
        )
        return data

    def read_data_from_dict(self, data):
        """Updates this model from serialized project data.

        Args:
            data (dict): Serialized project data.
        """
        data = data or {}
        known_keys = set(
            [
                "version",
                "project_name",
                "notes",
                "paths",
                "environment_variables",
                "custom_environment_variables",
                "runtime_options",
                "run_settings",
                "tasks",
                "modules",
            ]
        )
        self.extra_data = {}
        for key, value in data.items():
            if key not in known_keys:
                self.extra_data[key] = value
        self.project_name = data.get("project_name") or constants.Project.DEFAULT_NAME
        self.notes = data.get("notes") or ""
        runtime_options = data.get("runtime_options") or {}
        if "suppress_custom_environment_query_errors" in runtime_options:
            self.set_suppress_custom_environment_query_errors(
                runtime_options["suppress_custom_environment_query_errors"]
            )
        self.environment_variables = dict(constants.Project.DEFAULT_ENVIRONMENT_VARIABLES)
        self.environment_variables.update(self._environment_from_legacy_paths(data.get("paths") or {}))
        self.environment_variables.update(
            self._normalize_environment_variables(data.get("environment_variables") or {})
        )
        legacy_custom_variables = self._get_legacy_custom_environment_variables(
            self.environment_variables
        )
        for key in legacy_custom_variables:
            self.environment_variables.pop(key, None)
        self.set_custom_environment_variables(legacy_custom_variables)
        self.custom_environment_variables.update(
            self._normalize_custom_environment_variables(data.get("custom_environment_variables") or {})
        )
        self.run_settings = dict(constants.Project.DEFAULT_RUN_SETTINGS)
        self.run_settings.update(self._filter_current_run_settings(data.get("run_settings") or {}))
        self.run_settings.pop("force_recook", None)
        self.run_settings.pop("stop_on_error", None)
        task_data = data.get("tasks")
        if task_data is None:
            task_data = data.get("modules", [])
        self.tasks = [tasks.create_task_from_dict(item) for item in task_data]
        if not self.tasks:
            self.tasks = [tasks.TaskInput()]

    def get_environment_variables(self, task=None, task_index=None, include_braces=True,
                                  include_neighbor_paths=True, evaluate_queries=True, include_legacy_aliases=False):
        """Gets project-level and optional task-level environment variables.

        Args:
            task (BatchTask, optional): Task used to add task-specific variables.
            task_index (int, optional): One-based task index.
            include_braces (bool, optional): If True, keys are formatted as "{variable-name}".
            include_neighbor_paths (bool, optional): Whether previous/next task path values should resolve.
            evaluate_queries (bool, optional): Whether to evaluate custom queries. False keeps their placeholders.
            include_legacy_aliases (bool, optional): Whether to include older padded
                neighbor index names for Python script runtime dictionaries.

        Returns:
            dict: Environment variable names and resolved values.
        """
        now = datetime.datetime.now()
        project_name = self.project_name or constants.Project.DEFAULT_NAME
        project_dir = self.get_project_dir()
        project_path = tasks.normalize_path(self.project_reference_path) if self.project_reference_path else ""
        project_parent_dir = os.path.dirname(project_dir) if project_dir else ""
        environment_variables = {
            "input-file": "",
            "input-string": "",
            "input-string-index": "",
            "project-name": project_name,
            "project-sanitized-name": tasks.sanitize_filename(project_name.lower().replace(" ", "_")),
            "project-notes": self.notes,
            "project-dir": project_dir,
            "project-file-dir": self.get_project_file_dir(),
            "project-path": project_path,
            "project-parent-dir": project_parent_dir,
            "project-grandparent-dir": os.path.dirname(project_parent_dir) if project_parent_dir else "",
            "input-dir": self.environment_variables.get("input-dir", ""),
            "task-dir": self.environment_variables.get("task-dir", ""),
            "output-dir": self.environment_variables.get("output-dir", ""),
            "temp-dir": tempfile.gettempdir(),
            "home-dir": os.path.expanduser("~"),
            "desktop-dir": os.path.join(os.path.expanduser("~"), "Desktop"),
            "year": now.strftime("%Y"),
            "month": now.strftime("%m"),
            "day": now.strftime("%d"),
            "time": now.strftime("%H-%M-%S"),
            "hostname": socket.gethostname(),
            "worker-count": self.run_settings.get("worker_count"),
            "multi-instance": self.run_settings.get("multi_instance"),
            "log-dir": self.get_logs_dir(),
        }
        for key, value in self.environment_variables.items():
            normalized_key = normalize_environment_key(key)
            if normalized_key and normalized_key not in environment_variables:
                environment_variables[normalized_key] = value
        if task:
            task_name = task.display_name or task.default_display_name
            if task_index is None:
                task_index = self.get_task_environment_index(task)
            task_index = task_index or 0
            segment_task_index = self.get_segment_task_environment_index(task)
            previous_task = self.get_previous_task(task=task, enabled_only=True)
            previous_task_name = ""
            previous_task_path = ""
            previous_task_index = 0
            previous_segment_task_index = 0
            previous_previous_task = None
            previous_previous_task_name = ""
            previous_previous_task_path = ""
            previous_previous_task_index = 0
            previous_previous_segment_task_index = 0
            next_task = self.get_next_task(task=task, enabled_only=True)
            next_task_name = ""
            next_task_path = ""
            next_task_index = 0
            next_segment_task_index = 0
            if previous_task:
                previous_task_name = previous_task.display_name or previous_task.default_display_name
                previous_task_index = self.get_task_environment_index(previous_task)
                previous_segment_task_index = self.get_segment_task_environment_index(previous_task)
                previous_previous_task = self.get_previous_task(task=previous_task, enabled_only=True)
                if include_neighbor_paths:
                    previous_task_path = self.get_previous_task_path(task=task, enabled_only=True)
                    previous_previous_task_path = self.get_previous_previous_task_path(task=task, enabled_only=True)
            if previous_previous_task:
                previous_previous_task_name = (
                    previous_previous_task.display_name or previous_previous_task.default_display_name
                )
                previous_previous_task_index = self.get_task_environment_index(previous_previous_task)
                previous_previous_segment_task_index = self.get_segment_task_environment_index(
                    previous_previous_task
                )
            if next_task:
                next_task_name = next_task.display_name or next_task.default_display_name
                next_task_index = self.get_task_environment_index(next_task)
                next_segment_task_index = self.get_segment_task_environment_index(next_task)
                if include_neighbor_paths:
                    next_task_path = self.get_next_task_path(task=task, enabled_only=True)
            environment_variables.update(
                {
                    "task-name": task_name,
                    "task-sanitized-name": tasks.sanitize_filename(task_name.lower().replace(" ", "_")),
                    "task-type": task.task_type,
                    "task-id": task.id,
                    "previous-task-name": previous_task_name,
                    "previous-task-sanitized-name": tasks.sanitize_filename(
                        previous_task_name.lower().replace(" ", "_"), fallback=""
                    ),
                    "previous-task-path": previous_task_path,
                    "previous-previous-task-path": previous_previous_task_path,
                    "pre-previous-task-path": previous_previous_task_path,
                    "previous-previous-task-name": previous_previous_task_name,
                    "previous-previous-task-sanitized-name": tasks.sanitize_filename(
                        previous_previous_task_name.lower().replace(" ", "_"),
                        fallback="",
                    ),
                    "pre-previous-task-name": previous_previous_task_name,
                    "pre-previous-task-sanitized-name": tasks.sanitize_filename(
                        previous_previous_task_name.lower().replace(" ", "_"),
                        fallback="",
                    ),
                    "next-task-name": next_task_name,
                    "next-task-sanitized-name": tasks.sanitize_filename(
                        next_task_name.lower().replace(" ", "_"), fallback=""
                    ),
                    "next-task-path": next_task_path,
                    "future-task-path": next_task_path,
                }
            )
            environment_variables.update(
                _build_task_index_environment_variables(
                    {
                        "task": (task_index, segment_task_index),
                        "previous-task": (previous_task_index, previous_segment_task_index),
                        "previous-previous-task": (
                            previous_previous_task_index, previous_previous_segment_task_index
                        ),
                        "pre-previous-task": (
                            previous_previous_task_index, previous_previous_segment_task_index
                        ),
                        "next-task": (next_task_index, next_segment_task_index),
                    }
                )
            )
        environment_variables.update(getattr(self, "_input_string_environment", {}))
        environment_variables.update(run_state.get_environment_variables(self, task))
        environment_variables.update(
            self._resolve_custom_environment_variables(
                task=task,
                environment_variables=environment_variables,
                evaluate_queries=evaluate_queries,
            )
        )
        if include_legacy_aliases:
            environment_variables.update(
                {
                    legacy_key: environment_variables[current_key]
                    for legacy_key, current_key in _LEGACY_INDEX_ENVIRONMENT_ALIASES.items()
                    if current_key in environment_variables
                }
            )
        if include_braces:
            return {format_environment_key(key): value for key, value in environment_variables.items()}
        return environment_variables

    @staticmethod
    def path_uses_project_dir(path):
        """Checks whether a path template directly references the project directory variable.

        Args:
            path (str): Path template to inspect.

        Returns:
            bool: True if the template contains a project-dir token.
        """
        for match in _ENVIRONMENT_PATTERN.finditer(str(path or "")):
            if normalize_environment_key(match.group(1)) == "project-dir":
                return True
        return False

    @staticmethod
    def _normalize_environment_variables(environment_variables):
        """Normalizes serialized environment variable keys.

        Args:
            environment_variables (dict): Environment variable mapping.

        Returns:
            dict: Normalized environment variable mapping.
        """
        return {
            normalize_environment_key(key): value
            for key, value in (environment_variables or {}).items()
            if normalize_environment_key(key)
        }

    @staticmethod
    def _normalize_custom_environment_variables(custom_environment_variables):
        """Normalizes serialized custom environment-variable definitions.

        Args:
            custom_environment_variables (dict): Variable definitions keyed by
                braced or unbraced names.

        Returns:
            dict: Normalized custom variable definitions.
        """
        normalized_variables = {}
        for raw_name, raw_definition in (custom_environment_variables or {}).items():
            normalized_name = normalize_environment_key(raw_name)
            formatted_name = format_environment_key(normalized_name)
            if (
                not _CUSTOM_ENVIRONMENT_NAME_PATTERN.match(formatted_name)
                or normalized_name in _RESERVED_ENVIRONMENT_KEYS
                or input_metadata.is_metadata_variable_key(normalized_name)
            ):
                continue
            if isinstance(raw_definition, dict):
                value = raw_definition.get("value", "")
                is_query = raw_definition.get("query", False)
            else:
                value = raw_definition
                is_query = False
            if isinstance(is_query, str):
                is_query = is_query.strip().lower() in {"1", "true", "yes", "on"}
            normalized_variables[normalized_name] = {
                "value": "" if value is None else str(value),
                "query": bool(is_query),
            }
        return normalized_variables

    @staticmethod
    def _get_legacy_custom_environment_variables(environment_variables):
        """Extracts pre-schema custom variables from the legacy mapping.

        Args:
            environment_variables (dict): Existing environment variable data.

        Returns:
            dict: Custom variable definitions migrated from legacy values.
        """
        legacy_variables = {}
        for key, value in (environment_variables or {}).items():
            normalized_key = normalize_environment_key(key)
            if normalized_key and normalized_key not in _RESERVED_ENVIRONMENT_KEYS:
                legacy_variables[normalized_key] = {"value": value, "query": False}
        return legacy_variables

    def _resolve_custom_environment_variables(self, task, environment_variables, evaluate_queries=True):
        """Resolves all custom environment variables for the current context.

        Args:
            task (BatchTask or None): Task currently requesting environment data.
            environment_variables (dict): Built-in and task environment data.
            evaluate_queries (bool, optional): Whether queries run or remain as placeholders.

        Returns:
            dict: Custom environment values keyed by normalized name.
        """
        resolved_variables = {}
        query_environment = dict(environment_variables)
        for name, definition in self.custom_environment_variables.items():
            if definition.get("query") and not evaluate_queries:
                resolved_variables[name] = format_environment_key(name)
                continue
            value = self._resolve_custom_environment_variable(
                name=name,
                definition=definition,
                task=task,
                environment_variables=query_environment,
            )
            resolved_variables[name] = value
            query_environment[name] = value
        return resolved_variables

    def _resolve_custom_environment_variable(
        self, name, definition, task, environment_variables, raise_errors=False, suppress_errors=None
    ):
        """Resolves one custom environment-variable definition.

        Query definitions are intentionally evaluated at request time so scene
        queries reflect the current file and selection. Errors are logged and
        resolve as an empty value to keep batch execution running.

        Args:
            name (str): Normalized variable name.
            definition (dict): Stored value and query state.
            task (BatchTask or None): Task requesting environment data.
            environment_variables (dict): Values available to the query.
            raise_errors (bool, optional): Whether to propagate failures for explicit query tests.
            suppress_errors (bool or None, optional): Whether to silence query error output.
                None uses the project preference outside explicit query tests.

        Returns:
            object: Literal value or a query result. Failed queries return an
            empty string.

        Raises:
            Exception: If a query fails and raise_errors is True.
        """
        definition = definition or {}
        value = definition.get("value", "")
        if not definition.get("query"):
            return value
        query = str(value or "").strip()
        if not query:
            return ""
        if suppress_errors is None:
            suppress_errors = self._suppress_custom_environment_query_errors and not raise_errors
        try:
            from gt.tools.batch_processor import batch_processor_maya

            query_environment = dict(environment_variables)
            for legacy_key, current_key in _LEGACY_INDEX_ENVIRONMENT_ALIASES.items():
                if current_key in query_environment:
                    query_environment[legacy_key] = query_environment[current_key]
            return batch_processor_maya.evaluate_custom_environment_query(
                query, query_environment, project=self, task=task,
                suppress_errors=suppress_errors,
            )
        except Exception as exception:
            if raise_errors:
                raise
            if suppress_errors:
                return ""
            logger.error(
                f'Unable to evaluate custom environment variable "{{{name}}}": {exception}',
                exc_info=True,
            )
            return ""

    @staticmethod
    def _filter_current_run_settings(run_settings):
        """Filters run settings down to keys supported by the current project schema.

        Args:
            run_settings (dict): Run settings to filter.

        Returns:
            dict: Run settings containing only current keys.
        """
        allowed_keys = set(constants.Project.DEFAULT_RUN_SETTINGS.keys())
        return {key: value for key, value in (run_settings or {}).items() if key in allowed_keys}

    @staticmethod
    def _environment_from_legacy_paths(paths):
        """Converts legacy path settings into environment variables.

        Args:
            paths (dict): Legacy path data.

        Returns:
            dict: Environment variable mapping.
        """
        paths = paths or {}
        environment_variables = {}
        key_map = {
            "project_dir": "project-dir",
            "input_dir": "input-dir",
            "process_dir": "task-dir",
            "output_dir": "output-dir",
        }
        for old_key, new_key in key_map.items():
            if old_key in paths:
                environment_variables[new_key] = paths.get(old_key)
        return environment_variables

    def is_tracker_snapshot(self, file_path):
        """Checks if a destination would replace the active worker snapshot.

        Args:
            file_path (str): Destination including the project extension.

        Returns:
            bool: True for the launch snapshot during recovery.
        """
        return bool(self.recovered_snapshot_path) and (
            projects.canonical_path(self.recovered_snapshot_path) == projects.canonical_path(file_path)
        )

    def save_to_file(self, file_path=None):
        """Saves this project to disk using an atomic JSON write.

        Args:
            file_path (str, optional): Destination project file path.

        Returns:
            str: Saved project file path.
        """
        target_path = file_path or self.project_file_path
        if not target_path:
            raise ValueError("A project file path is required.")
        if not target_path.lower().endswith(constants.Project.EXTENSION):
            target_path += constants.Project.EXTENSION
        target_path = tasks.normalize_path(target_path)
        if self.is_tracker_snapshot(target_path):
            raise ValueError("Choose a different file to preserve the launch snapshot.")
        target_dir = os.path.dirname(target_path)
        if target_dir and not os.path.isdir(target_dir):
            os.makedirs(target_dir)
        self._atomic_write_json(target_path, self.to_dict())
        self.project_file_path = target_path
        self.recovered_source_path = None
        self.recovered_snapshot_path = None
        logger.info('Saved batch project: "%s"', target_path)
        return target_path

    def load_from_file(self, file_path, recover_snapshot=False):
        """Loads project data from a .batch file.

        Args:
            file_path (str): Project file path to load.
            recover_snapshot (bool): Detach a tracker snapshot from its source and restore its directory setting.

        Returns:
            BatchProcessorModel: This model after loading data.
        """
        file_path = tasks.normalize_path(file_path)
        with open(file_path, "r", encoding="utf-8") as project_file:
            data = json.load(project_file)
        runtime_options = data.get("runtime_options") or {}
        source_path = runtime_options.get("source_project_file")
        self.read_data_from_dict(data)
        self.recovered_snapshot_path = file_path if recover_snapshot else None
        self.recovered_source_path = source_path if recover_snapshot else None
        self.project_file_path = None if recover_snapshot else (source_path or file_path)
        if recover_snapshot and "configured_project_dir" in runtime_options:
            self.environment_variables["project-dir"] = runtime_options["configured_project_dir"]
        logger.info('Loaded batch project: "%s"', file_path)
        return self

    @classmethod
    def from_file(cls, file_path, recover_snapshot=False):
        """Creates a model by loading a project file.

        Args:
            file_path (str): Project file path to load.
            recover_snapshot (bool): Detach a tracker snapshot from its source and restore its directory setting.

        Returns:
            BatchProcessorModel: Loaded model.
        """
        model = cls()
        return model.load_from_file(file_path, recover_snapshot=recover_snapshot)

    @staticmethod
    def _atomic_write_json(file_path, data, sort_keys=True):
        """Writes a JSON file atomically.

        Args:
            file_path (str): Destination file path.
            data (dict): Serializable data to write.
            sort_keys (bool, optional): Whether to sort dictionary keys.
        """
        file_dir = os.path.dirname(file_path)
        file_handle, temp_path = tempfile.mkstemp(prefix=".batch_tmp_", suffix=".json", dir=file_dir)
        try:
            with os.fdopen(file_handle, "w", encoding="utf-8") as temp_file:
                json.dump(data, temp_file, indent=4, sort_keys=sort_keys)
            os.replace(temp_path, file_path)
        except Exception:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise

    def add_module(self, module):
        """Adds a task using the old module method name.

        Args:
            module (BatchTask): Task to add.

        Returns:
            BatchTask: Added task.
        """
        return self.add_task(module)

    def add_module_by_type(self, module_type):
        """Adds a task using the old module factory method name.

        Args:
            module_type (str): Legacy module type key.

        Returns:
            BatchTask: Added task.
        """
        return self.add_task_by_type(task_type=module_type)

    def remove_module(self, module_id):
        """Removes a task using the old module method name.

        Args:
            module_id (str): Legacy module id.

        Returns:
            bool: True when a task was removed.
        """
        return self.remove_task(task_id=module_id)

    def get_module(self, module_id):
        """Gets a task using the old module method name.

        Args:
            module_id (str): Legacy module id.

        Returns:
            BatchTask or None: Matching task, if found.
        """
        return self.get_task(task_id=module_id)

    def get_input_module(self):
        """Gets the input task using the old module method name.

        Returns:
            InputTask or None: Input task, if present.
        """
        return self.get_input_task()

    def get_enabled_modules(self):
        """Gets enabled tasks using the old module method name.

        Returns:
            list: Enabled tasks.
        """
        return self.get_enabled_tasks()
