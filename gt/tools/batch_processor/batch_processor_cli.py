"""Command-line interface for Batch Processor projects and tracker results.

Run ``python -m gt.tools.batch_processor.batch_processor_cli --help`` to list commands.
"""
import argparse
import datetime
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import time

PACKAGE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if PACKAGE_ROOT not in sys.path:
    sys.path.insert(0, PACKAGE_ROOT)

from gt.tools.batch_processor import batch_processor_constants as constants  # noqa: E402
from gt.tools.batch_processor import batch_processor_model  # noqa: E402
from gt.tools.batch_processor import batch_processor_tasks as tasks  # noqa: E402
from gt.tools.batch_processor.batch_processor_projects import read_json  # noqa: E402
from gt.tools.batch_processor.tracker.tracker_constants import Status  # noqa: E402

TEXT_LIMIT = 160
NOTES_LIMIT = 400
SUMMARY_PATH_KEYS = ("source_mode", "source_path", "output_mode", "target_path")
SEGMENT_KEYS = ("segment_name",)
DRIVE_PATH_PATTERN = re.compile(r"(?<![\w{])[A-Za-z]:[\\/]")
USER_PATH_PATTERN = re.compile(r"[\\/]Users[\\/][^\\/{}]+", re.IGNORECASE)
LOCAL_URL_PATTERN = re.compile(r"\b(?:127\.0\.0\.1|localhost)\b", re.IGNORECASE)
BACKUP_FOLDER_NAME = "batch_processor_cli_backups"
PROJECT_DIR_LABEL = "<project>"
DEFAULT_INPUT_LIST_LIMIT = 5
SUCCESS_STATUSES = (Status.COMPLETED, Status.COMPLETED_WARNINGS, Status.SKIPPED)
ERROR_LEVEL = "Error"
MESSAGE_LIMIT = 240
DEFAULT_JOB_LIMIT = 10


def truncate_text(text, limit=TEXT_LIMIT):
    """Shortens text for compact output.

    Args:
        text (object): Value to print. Non-strings are converted with ``str``.
        limit (int): Maximum length before truncation.

    Returns:
        str: Single-line text no longer than ``limit`` plus a marker.
    """
    text = str(text).replace("\r", " ").replace("\n", " ")
    if len(text) <= limit:
        return text
    return f"{text[:limit]}... [{len(text)} chars]"


def load_project(project_path):
    """Loads a project file through the Batch Processor model.

    Args:
        project_path (str): ``.batch`` file path.

    Returns:
        BatchProcessorModel: Loaded model.
    """
    if not os.path.isfile(project_path):
        raise FileNotFoundError(f'Project not found: "{project_path}"')
    return batch_processor_model.BatchProcessorModel.from_file(project_path)


def backup_project_file(project_path):
    """Copies a project file to a temp backup folder before it is modified.

    Args:
        project_path (str): ``.batch`` file path.

    Returns:
        str: Backup file path.
    """
    backup_dir = os.path.join(tempfile.gettempdir(), BACKUP_FOLDER_NAME)
    if not os.path.isdir(backup_dir):
        os.makedirs(backup_dir)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    file_stem = os.path.splitext(os.path.basename(project_path))[0]
    backup_path = os.path.join(backup_dir, f"{file_stem}_{stamp}.batch")
    shutil.copy2(project_path, backup_path)
    return backup_path


def build_task_line(index, task):
    """Builds one compact summary line for a task.

    Args:
        index (int): Zero-based task index.
        task (BatchTask): Task to describe.

    Returns:
        str: Summary line.
    """
    settings = task.settings or {}
    enabled_mark = "x" if task.enabled else " "
    parts = [f"{index:>3} [{enabled_mark}] {task.task_type:<24} {task.display_name!r}"]
    source = settings.get("source_path")
    if source is not None:
        parts.append(f"src={settings.get('source_mode', '')}:{source}")
    target = settings.get("target_path")
    if target is not None:
        parts.append(f"out={settings.get('output_mode', '')}:{target}")
    for key in SEGMENT_KEYS:
        if settings.get(key):
            parts.append(f"{key}={settings.get(key)}")
    return "  ".join(parts)


def build_summary_lines(model, project_path):
    """Builds a compact, human-readable project summary.

    Args:
        model (BatchProcessorModel): Loaded project.
        project_path (str): Project file path (for display only).

    Returns:
        list: Summary lines.
    """
    lines = [
        f"project: {model.project_name}  ({os.path.basename(project_path)})",
        f"notes: {truncate_text(model.notes or '', NOTES_LIMIT)}",
        f"environment: {json.dumps(model.environment_variables, sort_keys=True)}",
    ]
    custom_variables = model.get_custom_environment_variables()
    custom_lines = []
    for name in sorted(custom_variables):
        definition = custom_variables[name]
        query_text = "query" if definition.get("query") else "text"
        custom_lines.append(f"  {name} ({query_text}): {truncate_text(definition.get('value', ''), 80)}")
    lines.append(f"custom variables: {len(custom_lines)}")
    lines.extend(custom_lines)
    lines.append(f"run_settings: {json.dumps(model.run_settings, sort_keys=True)}")
    lines.append(f"tasks: {len(model.tasks)}")
    for index, task in enumerate(model.tasks):
        lines.append(build_task_line(index, task))
    return lines


def find_task(model, selector):
    """Finds a task by zero-based index, id, or display name.

    Args:
        model (BatchProcessorModel): Loaded project.
        selector (str): Index, task id, or display name (case-insensitive).

    Returns:
        BatchTask: Matching task.
    """
    if str(selector).isdigit():
        index = int(selector)
        if 0 <= index < len(model.tasks):
            return model.tasks[index]
        raise IndexError(f"Task index out of range: {index}")
    task_by_id = model.get_task(selector)
    if task_by_id:
        return task_by_id
    matches = [task for task in model.tasks if str(task.display_name).casefold() == str(selector).casefold()]
    if len(matches) > 1:
        raise ValueError(f'Multiple tasks match "{selector}". Use a task index or ID from summarize.')
    if matches:
        return matches[0]
    raise KeyError(f'No task matches "{selector}"')


def build_parameter_lines(task, full=False):
    """Builds one line per task parameter.

    Args:
        task (BatchTask): Task to describe.
        full (bool): Whether to print long values without truncation.

    Returns:
        list: Parameter lines.
    """
    lines = [f"task: {task.display_name!r}  type={task.task_type}  id={task.id}  enabled={task.enabled}"]
    for key in sorted(task.settings or {}):
        value = json.dumps(task.settings[key])
        lines.append(f"  {key} = {value if full else truncate_text(value)}")
    return lines


def parse_assignment(text):
    """Parses a ``key=value`` assignment where the value may be JSON.

    Args:
        text (str): Assignment text, for example ``overwrite=true`` or ``target_path={project-dir}/x``.

    Returns:
        tuple: (key, value). Values that are not valid JSON are kept as strings.
    """
    if "=" not in text:
        raise ValueError(f'Expected key=value, got "{text}"')
    key, raw_value = text.split("=", 1)
    try:
        value = json.loads(raw_value)
    except ValueError:
        value = raw_value
    return key.strip(), value


def iter_string_values(data, location=""):
    """Yields every string inside nested JSON-compatible data.

    Args:
        data (object): Dict, list, or scalar value.
        location (str): Dotted location of ``data``.

    Returns:
        generator: (location, string) pairs.
    """
    if isinstance(data, dict):
        for key, value in data.items():
            yield from iter_string_values(value, f"{location}.{key}" if location else str(key))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            yield from iter_string_values(value, f"{location}[{index}]")
    elif isinstance(data, str):
        yield location, data


def find_hardcoded_paths(project_data):
    """Finds absolute drive paths and user folders in serialized project data.

    Args:
        project_data (dict): Serialized project data.

    Returns:
        list: (location, line) pairs, one per value that holds a hardcoded path.
    """
    findings = []
    for location, text in iter_string_values(project_data):
        if location.startswith("runtime_options") or location.endswith(".id"):
            continue
        for line in text.splitlines() or [text]:
            if LOCAL_URL_PATTERN.search(line) and not DRIVE_PATH_PATTERN.search(line):
                continue
            if DRIVE_PATH_PATTERN.search(line) or USER_PATH_PATTERN.search(line):
                findings.append((location, truncate_text(line.strip(), 120)))
                break
    return findings


def is_script_text_location(location):
    """Checks whether a serialized location holds inline script text.

    Args:
        location (str): Dotted location from ``iter_string_values``.

    Returns:
        bool: True for inline script text, where paths are often comments or examples.
    """
    return location.split(".")[-1].endswith("script_text")


def lint_project(model, project_path):
    """Checks a project against the Batch Processor project conventions.

    Args:
        model (BatchProcessorModel): Loaded project.
        project_path (str): Project file path.

    Returns:
        tuple: (errors, warnings) lists of messages.
    """
    errors = []
    warnings = []
    file_stem = os.path.splitext(os.path.basename(project_path))[0]
    if model.project_name != file_stem:
        errors.append(f'project_name "{model.project_name}" does not match the file name "{file_stem}"')
    for location, line in find_hardcoded_paths(model.to_dict()):
        message = f"hardcoded path at {location}: {line}"
        if is_script_text_location(location):
            warnings.append(f"{message} (inline script; check it is only a comment or example)")
        else:
            errors.append(message)
    disabled_count = sum(1 for task in model.tasks if not task.enabled)
    if disabled_count:
        warnings.append(f"{disabled_count} disabled task(s)")
    try:
        model.set_suppress_custom_environment_query_errors(True)
        result = model.validate_project()
        errors.extend(f"validation: {message}" for message in result.errors)
        warnings.extend(f"validation: {message}" for message in result.warnings)
    except Exception as exception:  # Validation may need runtime context that is unavailable here.
        warnings.append(f"validation could not run: {exception}")
    return errors, warnings


def command_summarize(arguments):
    """Prints a compact project summary, or one task's parameters.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    model = load_project(arguments.project)
    if arguments.task is not None:
        task = find_task(model, arguments.task)
        if arguments.parameters:
            print("\n".join(build_parameter_lines(task, full=arguments.full)))
        else:
            print(build_task_line(model.tasks.index(task), task))
        return 0
    print("\n".join(build_summary_lines(model, arguments.project)))
    return 0


def command_task_types(arguments):
    """Prints registered task types grouped by category.

    Args:
        arguments (argparse.Namespace): Parsed arguments (unused).

    Returns:
        int: Exit code.
    """
    categories = tasks.get_task_categories()
    for category in sorted(categories):
        print(f"{category}:")
        for task_class in sorted(categories[category], key=lambda item: item.task_type):
            print(f"  {task_class.task_type:<28} {task_class.default_display_name}")
    return 0


def command_describe(arguments):
    """Prints the current default serialized data for a task type.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    task = tasks.create_task(arguments.task_type)
    data = task.to_dict()
    data.pop("id", None)
    print(json.dumps(data, indent=2, sort_keys=True))
    return 0


def command_new(arguments):
    """Creates a minimal valid project file.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    project_path = os.path.abspath(arguments.project)
    if os.path.exists(project_path):
        print(f'Refusing to overwrite existing project: "{project_path}"', file=sys.stderr)
        return 1
    model = batch_processor_model.BatchProcessorModel()
    model.project_name = os.path.splitext(os.path.basename(project_path))[0]
    model.notes = arguments.notes or ""
    saved_path = model.save_to_file(project_path)
    print(f'Created project: "{saved_path}"')
    return 0


def command_add_task(arguments):
    """Adds a task from a preset file or a task type, then saves the project.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    model = load_project(arguments.project)
    if arguments.preset:
        with open(arguments.preset, "r", encoding="utf-8") as preset_file:
            task_data = json.load(preset_file)
    else:
        task_data = tasks.create_task(arguments.type).to_dict()
    parameters = dict(task_data.get("parameters") or task_data.get("settings") or {})
    for assignment in arguments.set or []:
        key, value = parse_assignment(assignment)
        parameters[key] = value
    task_data["parameters"] = parameters
    task_data.pop("settings", None)
    if arguments.name:
        task_data["display_name"] = arguments.name
    if arguments.disabled:
        task_data["enabled"] = False
    backup_path = backup_project_file(arguments.project)
    task = model.add_task_from_dict(task_data, index=arguments.index, reinitialize_id=True)
    model.save_to_file(arguments.project)
    print(build_task_line(model.tasks.index(task), task))
    print(f'Backup: "{backup_path}"')
    return 0


def command_add_vars(arguments):
    """Merges custom environment variables from variable files into a project.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    model = load_project(arguments.project)
    custom_variables = model.get_custom_environment_variables()
    added_names = []
    for variable_path in arguments.files:
        with open(variable_path, "r", encoding="utf-8") as variable_file:
            variable_data = json.load(variable_file)
        definitions = variable_data.get("custom_environment_variables", variable_data)
        for name, definition in definitions.items():
            custom_variables[name] = definition
            added_names.append(name)
    backup_path = backup_project_file(arguments.project)
    model.set_custom_environment_variables(custom_variables)
    model.save_to_file(arguments.project)
    print(f"Set custom variables: {', '.join(added_names)}")
    print(f'Backup: "{backup_path}"')
    return 0


def command_lint(arguments):
    """Prints convention problems in a project.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: 1 when errors were found, otherwise 0.
    """
    model = load_project(arguments.project)
    errors, warnings = lint_project(model, arguments.project)
    for message in errors:
        print(f"ERROR: {message}")
    for message in warnings:
        print(f"WARNING: {message}")
    if not errors and not warnings:
        print("OK")
    return 1 if errors else 0


def command_run(arguments):
    """Launches a project in the standalone tracker and optionally waits for it.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: 0 on launch (and success when waiting), otherwise 1.
    """
    import gt.tools.batch_processor as batch_processor

    first_task = None
    last_task = None
    if arguments.run_from or arguments.run_to:
        model = load_project(arguments.project)
        first_task = find_task(model, arguments.run_from) if arguments.run_from else None
        last_task = find_task(model, arguments.run_to) if arguments.run_to else None
        for endpoint in (first_task, last_task):
            if endpoint and not endpoint.enabled:
                raise ValueError(f'Run range includes a disabled endpoint: "{endpoint.display_name}"')
        if first_task and last_task and model.tasks.index(first_task) > model.tasks.index(last_task):
            raise ValueError("--from must precede or match --to in project order.")
    run = batch_processor.launch_project(
        os.path.abspath(arguments.project),
        start_minimized=not arguments.show,
        run_from_task_id=first_task.id if first_task else None,
        run_to_task_id=last_task.id if last_task else None,
        result_dir=arguments.result_dir or None,
    )
    print(json.dumps({"run_id": run.run_id, "result_dir": run.result_dir}), flush=True)
    if not arguments.wait:
        return 0
    result = run.wait(timeout=arguments.timeout) or {}
    run.close()
    print(json.dumps({"outcome": result.get("outcome"), "result_dir": run.result_dir}), flush=True)
    return 0 if result.get("outcome") in ("succeeded", "warning") else 1


def save_with_backup(model, project_path):
    """Backs up the project file, then saves the model over it.

    Args:
        model (BatchProcessorModel): Model to save.
        project_path (str): ``.batch`` file path.

    Returns:
        str: Backup file path.
    """
    backup_path = backup_project_file(project_path)
    model.save_to_file(project_path)
    return backup_path


def get_known_parameter_keys(task):
    """Gets the parameter keys a task type supports.

    Args:
        task (BatchTask): Task to inspect.

    Returns:
        set: Keys from a fresh task of the same type plus the task's current keys.
    """
    known_keys = set(task.settings or {})
    try:
        known_keys.update(tasks.create_task(task.task_type).settings or {})
    except ValueError:
        pass
    return known_keys


def parse_assignments(assignments, known_keys=None, force=False, label="parameter"):
    """Parses ``key=value`` assignments and rejects unknown keys unless forced.

    Args:
        assignments (list): Assignment strings.
        known_keys (set, optional): Allowed keys. When omitted, every key is allowed.
        force (bool): Whether unknown keys are allowed.
        label (str): Name used in error messages.

    Returns:
        dict: Parsed values keyed by name.
    """
    parsed = {}
    for assignment in assignments or []:
        key, value = parse_assignment(assignment)
        if known_keys is not None and key not in known_keys and not force:
            raise ValueError(f'Unknown {label} "{key}" (use --force to set it anyway)')
        parsed[key] = value
    return parsed


def shorten_project_path(path, project_dir):
    """Replaces the project folder prefix of a resolved path with a short label.

    Args:
        path (str): Resolved path.
        project_dir (str): Resolved project folder.

    Returns:
        str: Shortened path.
    """
    if not path:
        return ""
    normalized_path = os.path.normpath(path)
    normalized_root = os.path.normpath(project_dir) if project_dir else ""
    if normalized_root:
        root_prefix = os.path.join(normalized_root, "")
        if os.path.normcase(normalized_path) == os.path.normcase(normalized_root):
            return PROJECT_DIR_LABEL
        if os.path.normcase(normalized_path).startswith(os.path.normcase(root_prefix)):
            relative_path = normalized_path[len(root_prefix):].replace("\\", "/")
            return f"{PROJECT_DIR_LABEL}/{relative_path}"
    return normalized_path.replace("\\", "/")


def resolve_task_paths(model, task):
    """Resolves a task's source and target templates.

    Args:
        model (BatchProcessorModel): Loaded project.
        task (BatchTask): Task to resolve.

    Returns:
        tuple: (source path, target path); empty strings when a template is not set or cannot resolve.
    """
    task_index = model.get_task_environment_index(task)
    resolved = []
    source = "" if task.uses_incoming_files() else task.get_source_path_template()
    target = task.get_target_path_template() if not task.is_input_task and task.writes_to_target_path() else ""
    for template in (source, target):
        if not template:
            resolved.append("")
            continue
        try:
            resolved.append(model.resolve_template_path(template, task=task, task_index=task_index))
        except Exception as exception:  # Custom variable queries can need a scene.
            resolved.append(f"<unresolved: {exception}>")
    return tuple(resolved)


def build_path_lines(model):
    """Builds one line per task with resolved source and target paths.

    Args:
        model (BatchProcessorModel): Loaded project.

    Returns:
        list: Path lines.
    """
    project_dir = model.get_project_dir()
    lines = [f"{PROJECT_DIR_LABEL} = {project_dir}"]
    for index, task in enumerate(model.tasks):
        source_path, target_path = resolve_task_paths(model, task)
        enabled_mark = "x" if task.enabled else " "
        parts = [f"{index:>3} [{enabled_mark}] {task.display_name!r}"]
        if source_path:
            source_text = shorten_project_path(source_path, project_dir)
            if not source_text.startswith("<unresolved") and not os.path.exists(source_path):
                source_text += " (missing)"
            parts.append(f"src={source_text}")
        elif task.uses_incoming_files():
            parts.append("src=<incoming items>")
        if target_path:
            parts.append(f"out={shorten_project_path(target_path, project_dir)}")
        elif not task.is_input_task and not task.writes_to_target_path():
            parts.append("out=<in place>" if task.modifies_in_place() else "out=<pass through>")
        lines.append("  ".join(parts))
    return lines


def get_segment_label(segment, segment_number):
    """Builds a display label for a task segment.

    Args:
        segment (list): Tasks in the segment.
        segment_number (int): One-based segment number.

    Returns:
        str: Segment label.
    """
    for task in segment:
        segment_name = (task.settings or {}).get("segment_name")
        if segment_name:
            return f"segment {segment_number}: {segment_name}"
    return f"segment {segment_number}: {segment[0].display_name}"


def build_input_lines(model, list_limit=DEFAULT_INPUT_LIST_LIMIT):
    """Builds a report of the files each input segment will process.

    Args:
        model (BatchProcessorModel): Loaded project.
        list_limit (int): Files to list per segment; 0 or less lists all.

    Returns:
        list: Report lines.
    """
    project_dir = model.get_project_dir()
    lines = []
    for segment_number, segment in enumerate(model.get_task_segments(), start=1):
        input_tasks = [task for task in segment if getattr(task, "is_input_task", False)]
        if not input_tasks:
            continue
        try:
            input_files = model.discover_segment_input_files(segment)
        except Exception as exception:  # Discovery can fail on folders created by earlier segments.
            lines.append(f"{get_segment_label(segment, segment_number)}: could not list inputs ({exception})")
            continue
        names = ", ".join(repr(task.display_name) for task in input_tasks)
        lines.append(f"{get_segment_label(segment, segment_number)}: {len(input_files)} file(s) from {names}")
        if not input_files:
            lines.append("    none found (the folder may be created by an earlier segment at run time)")
        shown_files = input_files if list_limit <= 0 else input_files[:list_limit]
        for file_path in shown_files:
            lines.append(f"    {shorten_project_path(file_path, project_dir)}")
        if len(shown_files) < len(input_files):
            lines.append(f"    ... {len(input_files) - len(shown_files)} more (use --all)")
    return lines or ["No enabled input tasks."]


def command_set_task(arguments):
    """Changes parameters, name, or enabled state of an existing task.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    model = load_project(arguments.project)
    task = find_task(model, arguments.task)
    values = parse_assignments(arguments.assignments, get_known_parameter_keys(task), arguments.force)
    if not values and not arguments.name and arguments.enabled is None:
        raise ValueError("Nothing to change: pass key=value pairs, --name, --enable, or --disable")
    task.settings.update(values)
    if arguments.name:
        task.display_name = arguments.name
    if arguments.enabled is not None:
        task.enabled = arguments.enabled
    backup_path = save_with_backup(model, arguments.project)
    print(build_task_line(model.tasks.index(task), task))
    for key in sorted(values):
        print(f"  {key} = {truncate_text(json.dumps(task.settings.get(key)))}")
    print(f'Backup: "{backup_path}"')
    return 0


def command_remove_task(arguments):
    """Removes a task from a project.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    model = load_project(arguments.project)
    task = find_task(model, arguments.task)
    index = model.tasks.index(task)
    model.remove_task(task.id)
    backup_path = save_with_backup(model, arguments.project)
    print(f"Removed task {index}: {task.display_name!r} ({task.task_type})")
    print(f'Backup: "{backup_path}"')
    return 0


def command_move_task(arguments):
    """Moves a task to a new zero-based position.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    model = load_project(arguments.project)
    task = find_task(model, arguments.task)
    model.tasks.remove(task)
    model.insert_task(task, index=arguments.index)
    backup_path = save_with_backup(model, arguments.project)
    print(build_task_line(model.tasks.index(task), task))
    print(f'Backup: "{backup_path}"')
    return 0


def command_set_project(arguments):
    """Changes project environment variables, run settings, or notes.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    model = load_project(arguments.project)
    known_environment = set(constants.Project.DEFAULT_ENVIRONMENT_VARIABLES) | set(model.environment_variables)
    known_run_settings = set(constants.Project.DEFAULT_RUN_SETTINGS) | set(model.run_settings)
    environment_values = parse_assignments(arguments.env, known_environment, arguments.force, "environment variable")
    run_values = parse_assignments(arguments.run, known_run_settings, arguments.force, "run setting")
    if not environment_values and not run_values and arguments.notes is None:
        raise ValueError("Nothing to change: pass --env, --run, or --notes")
    model.environment_variables.update({key: str(value) for key, value in environment_values.items()})
    model.run_settings.update(run_values)
    if arguments.notes is not None:
        model.notes = arguments.notes
    backup_path = save_with_backup(model, arguments.project)
    for key in sorted(environment_values):
        print(f"env {key} = {model.environment_variables.get(key)}")
    for key in sorted(run_values):
        print(f"run {key} = {json.dumps(model.run_settings.get(key))}")
    if arguments.notes is not None:
        print(f"notes = {truncate_text(model.notes)}")
    print(f'Backup: "{backup_path}"')
    return 0


def command_paths(arguments):
    """Prints every task's resolved source and target paths.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    model = load_project(arguments.project)
    model.set_suppress_custom_environment_query_errors(True)
    print("\n".join(build_path_lines(model)))
    return 0


def command_inputs(arguments):
    """Prints the files each input segment would process, without running anything.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: Exit code.
    """
    model = load_project(arguments.project)
    model.set_suppress_custom_environment_query_errors(True)
    list_limit = 0 if arguments.all else arguments.limit
    print("\n".join(build_input_lines(model, list_limit=list_limit)))
    return 0


def shorten_message(text, limit=MESSAGE_LIMIT):
    """Collapses a message to one line of limited length.

    Args:
        text (object): Message text.
        limit (int): Maximum length.

    Returns:
        str: Single-line message.
    """
    text = " ".join(str(text).split())
    return text if len(text) <= limit else f"{text[:limit]}..."


def is_failed_job(job):
    """Checks whether a serialized tracker job did not finish cleanly.

    Args:
        job (dict): Job entry from ``session.json``.

    Returns:
        bool: True for failed, timed out, canceled, or blocked jobs, or jobs with errors.
    """
    if job.get("status") not in SUCCESS_STATUSES:
        return True
    if job.get("errors"):
        return True
    return any(task.get("status") not in SUCCESS_STATUSES for task in job.get("tasks") or [])


def get_first_error(job):
    """Finds the first failing task of a job and its first error message.

    Args:
        job (dict): Job entry from ``session.json``.

    Returns:
        tuple: (task name, message, log path). Empty strings when unknown.
    """
    for task in job.get("tasks") or []:
        messages = task.get("messages") or []
        error_messages = [entry[1] for entry in messages if isinstance(entry, (list, tuple)) and len(entry) > 1
                          and entry[0] == ERROR_LEVEL]
        if task.get("status") in SUCCESS_STATUSES and not error_messages:
            continue
        message = error_messages[0] if error_messages else (messages[-1][1] if messages else "")
        log_paths = task.get("log_paths") or []
        return task.get("name", ""), shorten_message(message), log_paths[0] if log_paths else job.get("log_path", "")
    return "", "", job.get("log_path", "")


def build_result_lines(result_dir, job_limit=DEFAULT_JOB_LIMIT, now=None):
    """Builds a compact report for a launch result folder.

    Args:
        result_dir (str): Folder holding ``result.json`` and ``status.json``.
        job_limit (int): Maximum failed jobs to list; 0 or less lists all.
        now (float, optional): Current time for heartbeat age, for tests.

    Returns:
        tuple: Report lines and CLI exit code. A published failure or an unknown directory returns 1.
    """
    result = read_json(os.path.join(result_dir, "result.json"))
    if not result.get("finished"):
        launch = read_json(os.path.join(result_dir, "launch.json"))
        if launch.get("nothing_launched"):
            return ["outcome: succeeded (no worker jobs needed)"], 0
        status = read_json(os.path.join(result_dir, "status.json"))
        if not status:
            if launch:
                return ["state: waiting for tracker status"], 0
            return ["state: unknown (no published run in this folder)"], 1
        lines = [f"state: running  progress: {int(status.get('progress') or 0)}%"
                 f"  active_workers: {int(status.get('active_workers') or 0)}"]
        heartbeat = status.get("heartbeat")
        if heartbeat:
            current_time = time.time() if now is None else now
            lines.append(f"seconds since heartbeat: {round(current_time - float(heartbeat), 1)}")
        return lines, 0

    counts = result.get("counts") or {}
    count_text = ", ".join(f"{key} {value}" for key, value in sorted(counts.items()))
    lines = [
        f"outcome: {result.get('outcome', '')}  ({result.get('reason', '')})",
        f"counts: {count_text or 'none'}",
        f"project: {result.get('source_project_file', '')}",
        f"project log: {result.get('project_log_path', '')}",
    ]
    exit_code = 0 if result.get("outcome") in ("succeeded", "warning") else 1
    jobs = result.get("jobs")
    if jobs is None and result.get("session_dir"):
        jobs = read_json(os.path.join(result["session_dir"], "session.json")).get("jobs")
    if jobs is None:
        lines.append("job details unavailable")
        return lines, exit_code
    failed_jobs = [job for job in jobs if is_failed_job(job)]
    lines.append(f"failed jobs: {len(failed_jobs)}")
    shown_jobs = failed_jobs if job_limit <= 0 else failed_jobs[:job_limit]
    for job in shown_jobs:
        task_name, message, log_path = get_first_error(job)
        lines.append(f"  - {job.get('name', '')} [{job.get('status', '')}] task: {task_name or '?'}")
        if message:
            lines.append(f"    {message}")
        if log_path:
            lines.append(f"    log: {log_path}")
    if len(shown_jobs) < len(failed_jobs):
        lines.append(f"  ... {len(failed_jobs) - len(shown_jobs)} more (use --all)")
    return lines, exit_code


def command_result(arguments):
    """Prints a compact report for a run result folder.

    Args:
        arguments (argparse.Namespace): Parsed arguments.

    Returns:
        int: 0 when finished successfully or still running, 1 for failed, canceled, or missing results.
    """
    if not os.path.isdir(arguments.result_dir):
        raise FileNotFoundError(f'Result folder not found: "{arguments.result_dir}"')
    job_limit = 0 if arguments.all else DEFAULT_JOB_LIMIT
    lines, exit_code = build_result_lines(arguments.result_dir, job_limit=job_limit)
    print("\n".join(lines))
    return exit_code


def build_parser():
    """Builds the argument parser.

    Returns:
        argparse.ArgumentParser: Parser with one sub-command per action.
    """
    parser = argparse.ArgumentParser(description="Batch Processor project command line.")
    parser.add_argument("--verbose", action="store_true", help="Show Batch Processor info logs.")
    sub_parsers = parser.add_subparsers(dest="command")
    sub_parsers.required = True

    summarize_parser = sub_parsers.add_parser("summarize", help="Compact project summary.")
    summarize_parser.add_argument("project")
    summarize_parser.add_argument("--task", help="Task index, id, or display name.")
    summarize_parser.add_argument("--parameters", action="store_true", help="Print the task's parameters.")
    summarize_parser.add_argument("--full", action="store_true", help="Do not truncate long parameter values.")
    summarize_parser.set_defaults(handler=command_summarize)

    task_types_parser = sub_parsers.add_parser("task-types", help="List registered task types.")
    task_types_parser.set_defaults(handler=command_task_types)

    describe_parser = sub_parsers.add_parser("describe", help="Default data for a task type.")
    describe_parser.add_argument("task_type")
    describe_parser.set_defaults(handler=command_describe)

    new_parser = sub_parsers.add_parser("new", help="Create a minimal project file.")
    new_parser.add_argument("project")
    new_parser.add_argument("--notes", default="")
    new_parser.set_defaults(handler=command_new)

    add_task_parser = sub_parsers.add_parser("add-task", help="Add a task from a preset or a type.")
    add_task_parser.add_argument("project")
    source_group = add_task_parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--preset", help="Preset task JSON file.")
    source_group.add_argument("--type", help="Task type key (see task-types).")
    add_task_parser.add_argument("--index", type=int, default=None, help="Zero-based insert position.")
    add_task_parser.add_argument("--name", default="", help="Display name.")
    add_task_parser.add_argument("--set", action="append", help="Parameter override key=value (JSON values).")
    add_task_parser.add_argument("--disabled", action="store_true", help="Add the task disabled.")
    add_task_parser.set_defaults(handler=command_add_task)

    add_vars_parser = sub_parsers.add_parser("add-vars", help="Merge custom variable files.")
    add_vars_parser.add_argument("project")
    add_vars_parser.add_argument("files", nargs="+")
    add_vars_parser.set_defaults(handler=command_add_vars)

    set_task_parser = sub_parsers.add_parser("set-task", help="Change an existing task.")
    set_task_parser.add_argument("project")
    set_task_parser.add_argument("task", help="Task index, id, or display name.")
    set_task_parser.add_argument("assignments", nargs="*", help="Parameter changes key=value (JSON values).")
    set_task_parser.add_argument("--name", default="", help="New display name.")
    enabled_group = set_task_parser.add_mutually_exclusive_group()
    enabled_group.add_argument("--enable", dest="enabled", action="store_const", const=True, default=None)
    enabled_group.add_argument("--disable", dest="enabled", action="store_const", const=False)
    set_task_parser.add_argument("--force", action="store_true", help="Allow parameter keys the task type lacks.")
    set_task_parser.set_defaults(handler=command_set_task)

    remove_task_parser = sub_parsers.add_parser("remove-task", help="Remove a task.")
    remove_task_parser.add_argument("project")
    remove_task_parser.add_argument("task", help="Task index, id, or display name.")
    remove_task_parser.set_defaults(handler=command_remove_task)

    move_task_parser = sub_parsers.add_parser("move-task", help="Move a task to a new position.")
    move_task_parser.add_argument("project")
    move_task_parser.add_argument("task", help="Task index, id, or display name.")
    move_task_parser.add_argument("index", type=int, help="New zero-based position.")
    move_task_parser.set_defaults(handler=command_move_task)

    set_project_parser = sub_parsers.add_parser("set-project", help="Change environment, run settings, or notes.")
    set_project_parser.add_argument("project")
    set_project_parser.add_argument("--env", action="append", help="Environment variable key=value.")
    set_project_parser.add_argument("--run", action="append", help="Run setting key=value (JSON values).")
    set_project_parser.add_argument("--notes", default=None, help="Replace the project notes.")
    set_project_parser.add_argument("--force", action="store_true", help="Allow unknown keys.")
    set_project_parser.set_defaults(handler=command_set_project)

    paths_parser = sub_parsers.add_parser("paths", help="Resolved source and target path per task.")
    paths_parser.add_argument("project")
    paths_parser.set_defaults(handler=command_paths)

    inputs_parser = sub_parsers.add_parser("inputs", help="Files each input segment would process.")
    inputs_parser.add_argument("project")
    inputs_parser.add_argument("--limit", type=int, default=DEFAULT_INPUT_LIST_LIMIT, help="Files to list per segment.")
    inputs_parser.add_argument("--all", action="store_true", help="List every file.")
    inputs_parser.set_defaults(handler=command_inputs)

    lint_parser = sub_parsers.add_parser("lint", help="Check project conventions.")
    lint_parser.add_argument("project")
    lint_parser.set_defaults(handler=command_lint)

    run_parser = sub_parsers.add_parser("run", help="Launch the project in the standalone tracker.")
    run_parser.add_argument("project")
    run_parser.add_argument("--wait", action="store_true", help="Block until the run finishes.")
    run_parser.add_argument("--timeout", type=float, default=None, help="Seconds to wait.")
    run_parser.add_argument("--result-dir", default="", help="Folder for result files.")
    run_parser.add_argument("--show", action="store_true", help="Show the tracker window.")
    run_parser.add_argument("--from", dest="run_from", default="", help="First task to run (index, id, or name).")
    run_parser.add_argument("--to", dest="run_to", default="", help="Last task to run (index, id, or name).")
    run_parser.set_defaults(handler=command_run)

    result_parser = sub_parsers.add_parser("result", help="Compact report for a run result folder.")
    result_parser.add_argument("result_dir")
    result_parser.add_argument("--all", action="store_true", help="List every failed job.")
    result_parser.set_defaults(handler=command_result)
    return parser


def quiet_batch_processor_logs():
    """Raises gt logger levels to WARNING so command output stays compact."""
    for logger_name in list(logging.root.manager.loggerDict):
        if logger_name == "gt" or logger_name.startswith("gt."):
            logging.getLogger(logger_name).setLevel(logging.WARNING)


def main(argv=None):
    """Runs the command line.

    Args:
        argv (list, optional): Arguments without the program name.

    Returns:
        int: Exit code.
    """
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    arguments = build_parser().parse_args(argv)
    if not arguments.verbose:
        quiet_batch_processor_logs()
    try:
        return arguments.handler(arguments)
    except (FileNotFoundError, KeyError, IndexError, ValueError) as exception:
        print(f"ERROR: {exception}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
