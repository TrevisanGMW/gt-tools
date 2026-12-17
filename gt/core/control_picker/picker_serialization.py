"""
Control Picker Serialization

Reading and writing ``.picker`` projects, ``.pickercomp`` components and action exports,
loading linked components, scene snapshot strings and project validation.

This module never imports Maya or Qt.
"""

import hashlib
import json
import logging
import os
import re
import tempfile

from gt.core.control_picker import picker_actions
from gt.core.control_picker import picker_constants as constants
from gt.core.control_picker import picker_variables
from gt.core.control_picker.picker_component import PickerComponent
from gt.core.control_picker.picker_project import PickerProject

logger = logging.getLogger(__name__)

# Schema migrations: {from_version: function(data) -> data}. Each function upgrades one version.
SCHEMA_MIGRATIONS = {}


def migrate_project_data(data):
    """Upgrades project data to the current schema.

    Args:
        data (dict): Raw project data.

    Returns:
        dict: Data using the current schema.

    Raises:
        ValueError: If the data is not a control picker project or uses a newer schema.
    """
    if not isinstance(data, dict):
        raise ValueError("Project data must be a dictionary.")
    data_type = data.get("type", constants.DATA_TYPE_PROJECT)
    if data_type != constants.DATA_TYPE_PROJECT:
        raise ValueError(f'Unexpected data type "{data_type}". Expected a control picker project.')
    schema_version = int(data.get("schema", constants.SCHEMA_VERSION))
    if schema_version > constants.SCHEMA_VERSION:
        raise ValueError(
            f"Project schema {schema_version} is newer than this tool supports ({constants.SCHEMA_VERSION}). "
            "Update gt-tools to open it."
        )
    while schema_version < constants.SCHEMA_VERSION:
        migration_function = SCHEMA_MIGRATIONS.get(schema_version)
        if not migration_function:
            raise ValueError(f"No migration available from project schema {schema_version}.")
        data = migration_function(data)
        schema_version += 1
        data["schema"] = schema_version
    return data


# ------------------------------------------------------------------ JSON helpers
def read_json_file(file_path):
    """Reads a JSON file using UTF-8.

    Args:
        file_path (str): File path.

    Returns:
        object: Parsed data.

    Raises:
        OSError: If the file cannot be read.
        ValueError: If the file is not valid JSON.
    """
    with open(file_path, "r", encoding="utf-8") as json_file:
        return json.load(json_file)


def write_json_file(file_path, data):
    """Writes JSON safely through a temporary file in the same folder.

    Args:
        file_path (str): Destination path. Missing folders are created.
        data (object): JSON-compatible data.
    """
    folder = os.path.dirname(os.path.abspath(file_path))
    os.makedirs(folder, exist_ok=True)
    file_descriptor, temp_path = tempfile.mkstemp(prefix=".picker_", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8", newline="\n") as temp_file:
            json.dump(data, temp_file, indent=2, ensure_ascii=False)
            temp_file.write("\n")
        os.replace(temp_path, file_path)
    except Exception:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise


# ------------------------------------------------------------------ Projects
def project_from_data(data):
    """Creates a project from raw data (migrated first).

    Args:
        data (dict): Raw project data.

    Returns:
        PickerProject: Project. Linked components only contain their cached content.
    """
    return PickerProject.from_dict(migrate_project_data(data))


def read_project_file(file_path, scene_context=None, load_links=True):
    """Reads a ``.picker`` file.

    Args:
        file_path (str): File path.
        scene_context (dict, optional): Scene info used to resolve linked component paths.
        load_links (bool, optional): Loads linked components when True.

    Returns:
        PickerProject: Loaded project.
    """
    project = project_from_data(read_json_file(file_path))
    project.file_path = os.path.normpath(os.path.abspath(file_path))
    if load_links:
        load_linked_components(project, scene_context=scene_context)
    return project


def write_project_file(project, file_path):
    """Writes a project to a ``.picker`` file and remembers the path.

    Args:
        project (PickerProject): Project to save.
        file_path (str): Destination path.
    """
    write_json_file(file_path, project.to_dict(include_cache=False))
    project.file_path = os.path.normpath(os.path.abspath(file_path))


def project_to_snapshot_string(project):
    """Serializes a project for scene storage (linked components embedded as caches).

    Args:
        project (PickerProject): Project.

    Returns:
        str: Compact JSON text.
    """
    return json.dumps(project.to_dict(include_cache=True), separators=(",", ":"), ensure_ascii=False)


def project_from_snapshot_string(text):
    """Reads a project stored in the scene.

    Args:
        text (str): JSON text.

    Returns:
        PickerProject or None: Project, or None for empty text.
    """
    if not text:
        return None
    return project_from_data(json.loads(text))


UUID_PATTERN = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _normalize_signature_value(value):
    """Removes ids and rounding noise from serialized data before comparing it.

    Args:
        value (object): JSON-compatible value.

    Returns:
        object: Normalized value. Dictionaries lose "id" keys, uuid strings become "<id>" and floats are rounded.
    """
    if isinstance(value, dict):
        return {key: _normalize_signature_value(item) for key, item in value.items() if key != "id"}
    if isinstance(value, list):
        return [_normalize_signature_value(item) for item in value]
    if isinstance(value, float):
        return round(value, 3)
    if isinstance(value, str) and UUID_PATTERN.match(value):
        return "<id>"
    return value


def get_project_content_signature(project):
    """Gets a fingerprint of a picker's content, ignoring ids and the picker name.

    Two pickers with the same signature have the same views, layers, buttons, targets and actions, even
    when they were saved as different pickers (different ids).

    Args:
        project (PickerProject): Project.

    Returns:
        str: SHA-1 hex digest.
    """
    data = project.to_dict(include_cache=True)
    data.pop("name", None)
    normalized_data = _normalize_signature_value(data)
    text = json.dumps(normalized_data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def load_linked_components(project, scene_context=None):
    """Loads the content of every linked component, keeping caches when a file is missing.

    Args:
        project (PickerProject): Project to update.
        scene_context (dict, optional): Scene info used to resolve paths.

    Returns:
        list: Readable messages for components that could not be loaded from their file.
    """
    messages = []
    variables = picker_variables.build_variables(project=project, scene_context=scene_context)
    for component in project.components:
        if not component.is_linked():
            continue
        message = load_linked_component(component, variables)
        if message:
            messages.append(message)
    return messages


def load_linked_component(component, variables):
    """Loads one linked component from its file.

    Args:
        component (PickerComponent): Linked component.
        variables (dict): Variables used to resolve the path.

    Returns:
        str: Message describing a problem, or "" on success.
    """
    path_status = picker_variables.get_path_status(component.path, variables)
    resolved_path = path_status["resolved_path"]
    component.resolved_path = resolved_path
    if path_status["status"] == picker_variables.PATH_STATUS_FOUND:
        try:
            component.load_component_file_dict(read_json_file(resolved_path))
            return ""
        except Exception as error:
            component.load_error = f'Unable to read "{resolved_path}": {error}'
    elif path_status["status"] == picker_variables.PATH_STATUS_MISSING:
        component.load_error = f'Component file not found: "{resolved_path}" (from "{component.path}")'
    else:
        component.load_error = f'Component path "{component.path}" cannot be resolved. {path_status["message"]}'
    # Content already in memory (scene copy or an earlier load) stays visible until the file is found.
    component.loaded_from_cache = component.loaded_from_cache or bool(component.elements)
    if component.loaded_from_cache:
        component.load_error += " (using the copy stored with the picker)"
    logger.warning(f'Control picker component "{component.name}": {component.load_error}')
    return f'"{component.name}": {component.load_error}'


# ------------------------------------------------------------------ Components
def read_component_file(file_path):
    """Reads a ``.pickercomp`` file into a local component.

    Args:
        file_path (str): File path.

    Returns:
        PickerComponent: Local component holding the file content.

    Raises:
        ValueError: If the file is not a component export.
    """
    data = read_json_file(file_path)
    if not isinstance(data, dict) or data.get("type") != constants.DATA_TYPE_COMPONENT:
        raise ValueError(f'"{os.path.basename(file_path)}" is not a control picker component.')
    component = PickerComponent(name=data.get("name") or os.path.splitext(os.path.basename(file_path))[0])
    component.load_component_file_dict(data)
    return component


def write_component_file(component, file_path):
    """Writes a component to a ``.pickercomp`` file.

    Args:
        component (PickerComponent): Component to export.
        file_path (str): Destination path.
    """
    write_json_file(file_path, component.to_component_file_dict())


def build_linked_component(file_path, stored_path=None, name=None):
    """Creates a linked component instance from a component file.

    Args:
        file_path (str): Absolute component file path.
        stored_path (str, optional): Path stored in the project (may contain tokens). Defaults to file_path.
        name (str, optional): Instance name. Defaults to the name stored in the file.

    Returns:
        PickerComponent: Linked component with loaded content.
    """
    file_component = read_component_file(file_path)
    component = PickerComponent(name=name or file_component.name, source=constants.SOURCE_LINKED)
    component.path = stored_path or str(file_path).replace("\\", "/")
    component.resolved_path = os.path.normpath(file_path)
    component.elements = file_component.elements
    component.palette = file_component.palette
    component.variables = file_component.variables
    return component


# ------------------------------------------------------------------ Actions
def export_actions_file(actions, file_path):
    """Exports actions to a JSON file, or a single Python action to a ``.py`` file.

    Args:
        actions (list): PickerAction objects.
        file_path (str): Destination path. A ``.py`` extension writes the code of the first Python action.

    Raises:
        ValueError: If a ``.py`` export is requested without a Python action.
    """
    if str(file_path).lower().endswith(constants.PYTHON_EXTENSION):
        python_actions = [action for action in actions if action.type == constants.ACTION_RUN_PYTHON]
        if not python_actions:
            raise ValueError("Only Python actions can be exported as .py files.")
        folder = os.path.dirname(os.path.abspath(file_path))
        os.makedirs(folder, exist_ok=True)
        with open(file_path, "w", encoding="utf-8", newline="\n") as python_file:
            python_file.write(python_actions[0].parameters.get("code", ""))
        return
    write_json_file(file_path, picker_actions.export_actions_data(actions))


def import_actions_file(file_path):
    """Imports actions from a JSON export or a ``.py`` file.

    Args:
        file_path (str): File path.

    Returns:
        list: PickerAction objects with fresh ids.
    """
    if str(file_path).lower().endswith(constants.PYTHON_EXTENSION):
        with open(file_path, "r", encoding="utf-8") as python_file:
            code = python_file.read()
        label = os.path.splitext(os.path.basename(file_path))[0].replace("_", " ").title()
        return [picker_actions.build_python_action_from_code(code, label=label)]
    return picker_actions.import_actions_data(read_json_file(file_path))


# ------------------------------------------------------------------ Palettes
def clean_palette_entries(entries):
    """Keeps valid palette entries (a key and a color), with every expected field.

    Args:
        entries (list): Palette entries {"key", "label", "color", "mirror"}.

    Returns:
        list: Clean entries, without duplicated keys (first one wins).
    """
    clean_entries = []
    seen_keys = set()
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("key") or "").strip().lstrip(constants.PALETTE_PREFIX)
        color = str(entry.get("color") or "").strip()
        if not key or not color or key in seen_keys:
            continue
        seen_keys.add(key)
        clean_entries.append(
            {
                "key": key,
                "label": str(entry.get("label") or key),
                "color": color,
                "mirror": str(entry.get("mirror") or ""),
            }
        )
    return clean_entries


def write_palette_file(palette, file_path):
    """Writes palette colors to a ``.pickerpalette`` file.

    Args:
        palette (list): Palette entries.
        file_path (str): Destination path.
    """
    data = {
        "type": constants.DATA_TYPE_PALETTE,
        "schema": constants.SCHEMA_VERSION,
        "palette": clean_palette_entries(palette),
    }
    write_json_file(file_path, data)


def read_palette_file(file_path):
    """Reads palette colors from a ``.pickerpalette`` file (a ``.picker`` or ``.pickercomp`` file also works).

    Args:
        file_path (str): File path.

    Returns:
        list: Palette entries.

    Raises:
        ValueError: If the file has no palette.
    """
    data = read_json_file(file_path)
    entries = clean_palette_entries(data.get("palette") if isinstance(data, dict) else None)
    if not entries:
        raise ValueError(f'"{os.path.basename(file_path)}" has no palette colors.')
    return entries


def merge_palettes(current_palette, imported_palette, replace=False):
    """Combines palettes.

    Args:
        current_palette (list): Current entries.
        imported_palette (list): Imported entries.
        replace (bool, optional): Keeps only the imported entries when True. Otherwise imported colors
            update entries with the same key and new keys are added at the end.

    Returns:
        list: New palette entries.
    """
    imported_entries = clean_palette_entries(imported_palette)
    if replace:
        return imported_entries
    merged_entries = clean_palette_entries(current_palette)
    index_by_key = {entry["key"]: index for index, entry in enumerate(merged_entries)}
    for entry in imported_entries:
        if entry["key"] in index_by_key:
            merged_entries[index_by_key[entry["key"]]] = entry
        else:
            index_by_key[entry["key"]] = len(merged_entries)
            merged_entries.append(entry)
    return merged_entries


# ------------------------------------------------------------------ Validation
def build_issue(level, message, component=None, element=None):
    """Builds a validation issue.

    Args:
        level (str): error, warning or info.
        message (str): Readable message.
        component (PickerComponent, optional): Related component.
        element (PickerElement, optional): Related element.

    Returns:
        dict: Issue data.
    """
    return {
        "level": level,
        "message": message,
        "component_id": component.id if component else "",
        "element_id": element.id if element else "",
    }


def validate_project(project, variables=None, missing_targets=None):
    """Validates a project and returns readable issues.

    Args:
        project (PickerProject): Project to validate.
        variables (dict, optional): Variables used to check image and script paths.
        missing_targets (set, optional): Target names missing in the active rig (scene check).

    Returns:
        list: Issue dictionaries sorted errors first.
    """
    issues = []
    view_ids = {view["id"] for view in project.views}
    layer_ids = {layer["id"] for layer in project.layers}
    seen_component_ids = set()
    for component in project.components:
        if component.id in seen_component_ids:
            issues.append(build_issue(constants.ISSUE_ERROR, f'Duplicate component id "{component.id}".', component))
        seen_component_ids.add(component.id)
        if component.view not in view_ids:
            issues.append(build_issue(constants.ISSUE_WARNING, f'"{component.name}" uses a missing view.', component))
        if component.load_error:
            issues.append(build_issue(constants.ISSUE_WARNING, component.load_error, component))
        issues.extend(_validate_component_elements(project, component, layer_ids, variables, missing_targets))
    for action in project.menu_actions:
        for issue_text in picker_actions.validate_action(action):
            issues.append(build_issue(constants.ISSUE_ERROR, f'Canvas menu "{action.get_label()}": {issue_text}'))
    level_order = {constants.ISSUE_ERROR: 0, constants.ISSUE_WARNING: 1, constants.ISSUE_INFO: 2}
    return sorted(issues, key=lambda issue: level_order.get(issue["level"], 3))


def _validate_component_elements(project, component, layer_ids, variables, missing_targets):
    """Validates the elements of one component.

    Args:
        project (PickerProject): Project.
        component (PickerComponent): Component to check.
        layer_ids (set): Existing layer ids.
        variables (dict or None): Variables for path checks.
        missing_targets (set or None): Target names missing in the active rig.

    Returns:
        list: Issue dictionaries.
    """
    issues = []
    element_ids = set()
    element_names = set()
    for element in component.elements:
        label = f"{component.name}/{element.get_label()}"
        if element.id in element_ids:
            issues.append(build_issue(constants.ISSUE_ERROR, f'Duplicate element id in "{label}".', component, element))
        element_ids.add(element.id)
        if element.name:
            if element.name in element_names:
                issues.append(
                    build_issue(constants.ISSUE_WARNING, f'Duplicate element name "{label}".', component, element)
                )
            element_names.add(element.name)
        if element.layer and element.layer not in layer_ids:
            issues.append(build_issue(constants.ISSUE_WARNING, f'"{label}" uses a missing layer.', component, element))
        for color_value in (element.style.get("fill"), element.style.get("border"), element.text.get("color")):
            if str(color_value or "").startswith(constants.PALETTE_PREFIX) and not project.get_palette_entry(
                color_value
            ):
                issues.append(
                    build_issue(
                        constants.ISSUE_WARNING,
                        f'"{label}" uses unknown palette color "{color_value}".',
                        component,
                        element,
                    )
                )
        if element.is_button() and not element.targets and not element.actions:
            issues.append(
                build_issue(constants.ISSUE_INFO, f'"{label}" has no targets and no actions.', component, element)
            )
        image_path = element.image.get("path")
        if image_path and variables is not None:
            resolved_image = picker_variables.resolve_path(image_path, variables)
            if not resolved_image or not os.path.isfile(resolved_image):
                issues.append(
                    build_issue(
                        constants.ISSUE_WARNING, f'"{label}" image not found: "{image_path}".', component, element
                    )
                )
        if missing_targets:
            element_missing = [target for target in element.targets if target in missing_targets]
            if element_missing:
                issues.append(
                    build_issue(
                        constants.ISSUE_WARNING,
                        f'"{label}" targets missing in the active rig: {", ".join(element_missing)}.',
                        component,
                        element,
                    )
                )
        for action in element.actions:
            for issue_text in picker_actions.validate_action(action):
                issues.append(
                    build_issue(
                        constants.ISSUE_ERROR,
                        f'"{label}" action "{action.get_label()}": {issue_text}',
                        component,
                        element,
                    )
                )
    for element in component.elements:
        if element.parent and element.parent not in element_ids:
            issues.append(
                build_issue(
                    constants.ISSUE_WARNING,
                    f'"{component.name}/{element.get_label()}" has a missing parent.',
                    component,
                    element,
                )
            )
    return issues
