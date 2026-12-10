"""
Control Picker Variables

Builds the ``{token}`` variables available to picker paths and Python actions, and resolves
or collapses paths with them. Custom variables can be literal values or Python expressions
(evaluated at use time, like the batch processor custom variables).

This module never imports Maya. Scene information is passed in as a plain dictionary.
"""

import logging
import os

import gt.core.env_vars as core_env_vars
from gt.core.control_picker import picker_constants as constants

logger = logging.getLogger(__name__)


def get_user_picker_dir():
    """Gets the control picker folder inside the gt-tools preferences, without creating it.

    Returns:
        str: Folder path, or "" when the preferences folder cannot be determined.
    """
    try:
        from gt.utils.system import get_maya_preferences_dir, get_system

        preferences_dir = get_maya_preferences_dir(get_system())
    except Exception as error:
        logger.debug(f"Unable to resolve the Maya preferences folder: {error}")
        return ""
    if not preferences_dir:
        return ""
    picker_dir = os.path.join(preferences_dir, "gt-tools", "prefs", "control_picker")
    return os.path.normpath(picker_dir).replace("\\", "/")


def _to_folder_value(path):
    """Normalizes a folder path for variable values.

    Args:
        path (str): Folder path.

    Returns:
        str: Path using forward slashes, or "".
    """
    return str(path).replace("\\", "/").rstrip("/") if path else ""


def build_builtin_variables(
    project_path="", scene_path="", namespace="", maya_project_dir="", user_picker_dir=None, component_path=""
):
    """Builds the automatic variables.

    Args:
        project_path (str, optional): Path of the .picker file.
        scene_path (str, optional): Path of the open Maya scene.
        namespace (str, optional): Active rig namespace.
        maya_project_dir (str, optional): Maya workspace root.
        user_picker_dir (str, optional): User picker folder. Detected when None.
        component_path (str, optional): Linked component file that owns the value.

    Returns:
        dict: Values keyed by token name (no braces).
    """
    try:
        from gt.utils.system import get_desktop_path, get_home_dir, get_temp_dir

        home_dir = get_home_dir()
        desktop_dir = get_desktop_path()
        temp_dir = get_temp_dir()
    except Exception:
        home_dir = os.path.expanduser("~")
        desktop_dir = os.path.join(home_dir, "Desktop")
        temp_dir = os.environ.get("TEMP", "")
    project_dir = _to_folder_value(os.path.dirname(project_path)) if project_path else ""
    project_name = os.path.splitext(os.path.basename(project_path))[0] if project_path else ""
    scene_dir = _to_folder_value(os.path.dirname(scene_path)) if scene_path else ""
    scene_name = os.path.splitext(os.path.basename(scene_path))[0] if scene_path else ""
    component_dir = _to_folder_value(os.path.dirname(component_path)) if component_path else project_dir
    return {
        constants.TOKEN_PICKER_DIR: project_dir,
        constants.TOKEN_PICKER_NAME: project_name,
        constants.TOKEN_PICKER_PATH: str(project_path or "").replace("\\", "/"),
        constants.TOKEN_COMPONENT_DIR: component_dir,
        constants.TOKEN_SCENE_DIR: scene_dir,
        constants.TOKEN_SCENE_NAME: scene_name,
        constants.TOKEN_SCENE_PATH: str(scene_path or "").replace("\\", "/"),
        constants.TOKEN_MAYA_PROJECT_DIR: _to_folder_value(maya_project_dir),
        constants.TOKEN_NAMESPACE: namespace or "",
        constants.TOKEN_HOME_DIR: _to_folder_value(home_dir),
        constants.TOKEN_DESKTOP_DIR: _to_folder_value(desktop_dir),
        constants.TOKEN_TEMP_DIR: _to_folder_value(temp_dir),
        constants.TOKEN_USER_PICKER_DIR: _to_folder_value(
            get_user_picker_dir() if user_picker_dir is None else user_picker_dir
        ),
    }


def build_variables(
    project=None,
    scene_context=None,
    namespace="",
    component=None,
    evaluate_queries=True,
    raise_errors=False,
):
    """Builds every variable available to a project.

    Resolution order: built-in values, project variables (stored in the picker) and finally the variables
    of a linked component. Later definitions can read earlier ones. Operating system environment variables
    are used as a fallback when paths are resolved (see expand_environment_tokens).

    Args:
        project (PickerProject, optional): Project providing the file path and custom variables.
        scene_context (dict, optional): {"scene_path": str, "maya_project_dir": str}.
        namespace (str, optional): Active rig namespace.
        component (PickerComponent, optional): Linked component owning the value.
        evaluate_queries (bool, optional): Evaluates Python query variables when True.
            Otherwise query variables resolve to their braced token.
        raise_errors (bool, optional): Raises query errors instead of logging them.

    Returns:
        dict: Values keyed by token name (no braces).
    """
    scene_context = scene_context or {}
    component_path = component.resolved_path if component is not None and component.is_linked() else ""
    variables = build_builtin_variables(
        project_path=project.file_path if project is not None else "",
        scene_path=scene_context.get("scene_path", ""),
        namespace=namespace,
        maya_project_dir=scene_context.get("maya_project_dir", ""),
        component_path=component_path,
    )
    definition_groups = []
    if project is not None:
        definition_groups.append(project.settings.get("variables") or {})
    if component is not None and component.is_linked():
        definition_groups.append(component.variables or {})
    extra_namespace = {"project": project, "namespace": namespace}
    for definitions in definition_groups:
        if not evaluate_queries:
            definitions = {
                name: (
                    definition
                    if not (isinstance(definition, dict) and definition.get("query"))
                    else {"value": core_env_vars.format_key(name), "query": False}
                )
                for name, definition in definitions.items()
            }
        variables.update(
            core_env_vars.resolve_custom_variables(
                definitions,
                base_variables=variables,
                raise_errors=raise_errors,
                extra_namespace=extra_namespace,
            )
        )
    return variables


def resolve_path(path, variables):
    """Resolves a path template into a normalized absolute path.

    Relative paths are resolved against ``{picker-dir}`` when it is known. They are never resolved
    against the current working directory.

    Args:
        path (str): Path that may contain tokens.
        variables (dict): Variable values.

    Returns:
        str: Normalized path, or "" when the path is empty, tokens remain unresolved, or a relative
            path has no project folder.
    """
    if not path:
        return ""
    resolved_path = expand_path_text(path, variables).strip()
    if not resolved_path or core_env_vars.find_unresolved_tokens(resolved_path, {}):
        return ""
    resolved_path = os.path.expandvars(os.path.expanduser(resolved_path))
    if not os.path.isabs(resolved_path):
        project_dir = (variables or {}).get(constants.TOKEN_PICKER_DIR)
        if not project_dir:
            return ""
        resolved_path = os.path.join(project_dir, resolved_path)
    return os.path.normpath(resolved_path)


def expand_environment_tokens(text, variables=None):
    """Replaces ``{NAME}`` tokens that are not picker variables with operating system environment variables.

    This lets a pipeline define folders once (e.g. ``{RIG_COMPONENTS}/arm.pickercomp`` with a RIG_COMPONENTS
    environment variable set by the studio launcher). ``$NAME`` and ``%NAME%`` also work in paths.

    Args:
        text (str): Text that may contain tokens.
        variables (dict, optional): Picker variables (they win over environment variables with the same name).

    Returns:
        str: Text with environment tokens replaced.
    """
    known_keys = {core_env_vars.normalize_key(key) for key in (variables or {})}

    def replace_token(match):
        """Replaces one token when an environment variable matches it.

        Args:
            match (re.Match): Token match.

        Returns:
            str: Environment value or the original token.
        """
        token_name = match.group(1)
        if core_env_vars.normalize_key(token_name) in known_keys:
            return match.group(0)
        value = os.environ.get(token_name)
        return match.group(0) if value is None else value.replace("\\", "/")

    return core_env_vars.TOKEN_PATTERN.sub(replace_token, str(text or ""))


def expand_path_text(path, variables):
    """Replaces picker variables and environment tokens in a path (environment tokens may come from values).

    Args:
        path (str): Path template.
        variables (dict): Variable values.

    Returns:
        str: Expanded text. Unknown tokens are kept.
    """
    expanded_text = core_env_vars.resolve_template(expand_environment_tokens(path, variables), variables)
    return expand_environment_tokens(expanded_text, variables)


PATH_STATUS_EMPTY = "empty"
PATH_STATUS_UNRESOLVED = "unresolved"
PATH_STATUS_MISSING = "missing"
PATH_STATUS_FOUND = "found"


def get_path_status(path, variables):
    """Resolves a path template and checks whether the file exists.

    Args:
        path (str): Path that may contain tokens.
        variables (dict): Variable values.

    Returns:
        dict: {"status": "empty", "unresolved", "missing" or "found", "resolved_path": str,
            "unresolved_tokens": list, "message": str}.
    """
    result = {"status": PATH_STATUS_EMPTY, "resolved_path": "", "unresolved_tokens": [], "message": "No path."}
    if not str(path or "").strip():
        return result
    expanded_text = expand_path_text(path, variables)
    unresolved_tokens = core_env_vars.find_unresolved_tokens(expanded_text, {})
    if unresolved_tokens:
        token_text = ", ".join(core_env_vars.format_key(token) for token in unresolved_tokens)
        result.update(
            status=PATH_STATUS_UNRESOLVED,
            unresolved_tokens=unresolved_tokens,
            message=f"Unknown variable(s): {token_text}. Define them in Picker Variables or as environment variables.",
        )
        return result
    resolved_path = resolve_path(path, variables)
    if not resolved_path:
        result.update(status=PATH_STATUS_UNRESOLVED, message="Relative path, but the picker was never saved.")
        return result
    result["resolved_path"] = resolved_path
    if os.path.isfile(resolved_path):
        result.update(status=PATH_STATUS_FOUND, message=f"Found: {resolved_path}")
    else:
        result.update(status=PATH_STATUS_MISSING, message=f"Not found: {resolved_path}")
    return result


def get_custom_folder_tokens(definitions, variables):
    """Gets custom variables whose value is a folder, longest (most specific) first.

    Args:
        definitions (dict): Custom variable definitions (picker variables).
        variables (dict): Resolved variable values.

    Returns:
        list: Variable names usable to collapse paths.
    """
    folder_names = []
    for name in definitions or {}:
        value = (variables or {}).get(core_env_vars.normalize_key(name))
        if isinstance(value, str) and value.strip() and os.path.isdir(value):
            folder_names.append(name)
    return sorted(
        folder_names, key=lambda name: len(str(variables.get(core_env_vars.normalize_key(name)))), reverse=True
    )


def collapse_path(path, variables, token_order=None, custom_tokens=None):
    """Replaces the start of a browsed absolute path with the most specific folder token.

    Args:
        path (str): Absolute path.
        variables (dict): Variable values.
        token_order (list, optional): Tokens to try. Defaults to COLLAPSE_TOKEN_ORDER.
        custom_tokens (list, optional): Custom variable names tried first (picker variables pointing to folders).

    Returns:
        str: Tokenized path, or the original path (forward slashes) when outside known folders.
    """
    tokens = list(custom_tokens or []) + list(token_order or constants.COLLAPSE_TOKEN_ORDER)
    return core_env_vars.collapse_path(path, variables, tokens)


def get_variable_descriptions(include_braces=True):
    """Gets descriptions of the built-in tokens.

    Args:
        include_braces (bool, optional): Keys as "{token}" when True, "token" otherwise.

    Returns:
        dict: Token -> description.
    """
    if not include_braces:
        return dict(constants.BUILTIN_TOKEN_DESCRIPTIONS)
    return {core_env_vars.format_key(key): text for key, text in constants.BUILTIN_TOKEN_DESCRIPTIONS.items()}


def build_definition_sources(definitions, owner_label):
    """Builds reference sources for custom variable definitions (so indirect uses are found).

    Args:
        definitions (dict): Variable name -> value or expression.
        owner_label (str): Where the variables are defined, e.g. "picker" or a component name.

    Returns:
        list: Source dictionaries for ``gt.core.env_vars.find_references``.
    """
    sources = []
    for variable_name, definition in (definitions or {}).items():
        sources.append(
            {
                "kind": "variable",
                "id": variable_name,
                "label": f"{core_env_vars.format_key(variable_name)} ({owner_label} variable)",
                "data": {"value": definition},
                "defines": variable_name,
            }
        )
    return sources


def build_reference_sources(project):
    """Builds the sources scanned for variable references in a picker.

    Args:
        project (PickerProject): Picker project.

    Returns:
        list: Source dictionaries for ``gt.core.env_vars.find_references``.
    """
    settings = dict(project.settings or {})
    sources = build_definition_sources(settings.pop("variables", {}), "picker")
    sources.append({"kind": "project", "id": "settings", "label": "Picker settings", "data": settings})
    sources.append(
        {
            "kind": "project",
            "id": "menu_actions",
            "label": "Canvas menu actions",
            "data": [action.to_dict() for action in project.menu_actions],
        }
    )
    for component in project.components:
        component_data = {"path": component.path, "remap": component.remap}
        sources.append(
            {
                "kind": "component",
                "id": component.id,
                "label": f"Component: {component.name}",
                "enabled": component.enabled,
                "data": component_data,
            }
        )
        sources.extend(build_definition_sources(component.variables, component.name))
        for element in component.elements:
            element_data = element.to_dict()
            element_data.pop("id", None)
            sources.append(
                {
                    "kind": "element",
                    "id": element.id,
                    "label": f"{component.name} / {element.get_label()}",
                    "enabled": component.enabled,
                    "data": element_data,
                }
            )
    return sources


def find_project_references(project):
    """Finds where each variable is used in a picker.

    Element references also get "component_id" and "element_id" so tools can select the element.

    Args:
        project (PickerProject): Picker project.

    Returns:
        dict: Unbraced token -> list of reference dictionaries.
    """
    component_id_by_element_id = {
        element.id: component.id for component in project.components for element in component.elements
    }
    references_by_token = core_env_vars.find_references(
        build_reference_sources(project),
        normalize_key=core_env_vars.normalize_key,
        code_names=constants.CODE_VARIABLE_NAMES,
    )
    for references in references_by_token.values():
        for reference in references:
            if reference.get("source_kind") == "element":
                reference["element_id"] = reference.get("source_id", "")
                reference["component_id"] = component_id_by_element_id.get(reference["element_id"], "")
    return references_by_token
