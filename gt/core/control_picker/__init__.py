"""
Control Picker (backend)

Headless access to control pickers. Everything the picker UI does with a rig can also be done from
a script, for example from a shelf button or another tool:

    import gt.core.control_picker as core_picker

    project = core_picker.read_project(r"C:/pickers/humanoid.picker")
    core_picker.list_rig_instances(project)                       # [RigInstance("hero", ...), ...]
    core_picker.select(project, ["Body/L_hand", "Body/R_hand"], namespace="hero", mode="add")
    core_picker.run_action(project, "Body/L_arm", "Key TRS Only", namespace="hero")
    core_picker.bind_project(project, namespace="hero", storage_mode="linked_fallback")

Elements are addressed as "component/element" (names or ids) or by element id or name alone.
The data modules (constants, element, component, project, serialization, geometry, shapes, variables
and actions) never import Maya. The scene and curve modules import Maya lazily.
"""

import os

from gt.core.control_picker import picker_actions
from gt.core.control_picker import picker_constants as constants
from gt.core.control_picker import picker_serialization
from gt.core.control_picker import picker_variables
from gt.core.control_picker.picker_actions import ActionContext, PickerAction
from gt.core.control_picker.picker_component import PickerComponent
from gt.core.control_picker.picker_element import PickerElement
from gt.core.control_picker.picker_project import PickerProject

__all__ = [
    "ActionContext",
    "PickerAction",
    "PickerComponent",
    "PickerElement",
    "PickerProject",
    "bind_project",
    "build_context",
    "get_element_targets",
    "list_bindings",
    "list_rig_instances",
    "read_project",
    "read_scene_projects",
    "run_action",
    "save_project",
    "select",
]


def read_project(file_path):
    """Reads a ``.picker`` file. The path may contain variables such as ``{scene-dir}``.

    Args:
        file_path (str): Picker file path or template.

    Returns:
        PickerProject: Loaded project with linked components resolved.

    Raises:
        FileNotFoundError: If the resolved file does not exist.
    """
    scene_context = _get_scene_context()
    variables = picker_variables.build_builtin_variables(
        scene_path=scene_context.get("scene_path", ""),
        maya_project_dir=scene_context.get("maya_project_dir", ""),
    )
    resolved_path = picker_variables.resolve_path(file_path, variables) or str(file_path)
    if not os.path.isfile(resolved_path):
        raise FileNotFoundError(f'Picker file not found: "{file_path}"')
    return picker_serialization.read_project_file(resolved_path, scene_context=scene_context)


def save_project(project, file_path=None):
    """Saves a project to its file.

    Args:
        project (PickerProject): Project to save.
        file_path (str, optional): Destination. Defaults to the project's current file.

    Raises:
        ValueError: If no destination is known.
    """
    destination_path = file_path or project.file_path
    if not destination_path:
        raise ValueError("The project has no file path. Provide one to save it.")
    picker_serialization.write_project_file(project, destination_path)


def read_scene_projects(prefer_scene_copies=True):
    """Loads every picker bound in the scene.

    A rig that was referenced or imported brings its own picker (stored in the rig file). An animator can
    also store a changed copy of the same picker in the animation scene (not referenced). Results are
    ordered so the preferred copy comes first; tools that group pickers by id show the first one.

    Args:
        prefer_scene_copies (bool, optional): Lists copies stored in the open scene before copies that come
            from referenced rig files when True, and the other way around when False.

    Returns:
        list: Tuples (SceneBinding, PickerProject or None, str message).
    """
    from gt.core.control_picker import picker_scene

    results = []
    bindings = sorted(
        picker_scene.list_bindings(),
        key=lambda binding: binding.is_referenced if prefer_scene_copies else not binding.is_referenced,
    )
    for binding in bindings:
        project, message = picker_scene.load_binding_project(binding)
        results.append((binding, project, message))
    return results


def list_bindings():
    """Lists picker bindings in the scene.

    Returns:
        list: SceneBinding objects.
    """
    from gt.core.control_picker import picker_scene

    return picker_scene.list_bindings()


def bind_project(
    project,
    namespace="",
    rig_root="",
    storage_mode=constants.DEFAULT_STORAGE_MODE,
    stored_path=None,
    binding_target=constants.BINDING_TARGET_NODE,
):
    """Binds a picker to a rig in the scene.

    Args:
        project (PickerProject): Project to bind.
        namespace (str, optional): Rig namespace.
        rig_root (str, optional): Rig root node.
        storage_mode (str, optional): linked, embedded or linked_fallback.
        stored_path (str, optional): Path stored in the scene. Defaults to the project file path collapsed
            into variables (e.g. ``{maya-project-dir}/pickers/hero.picker``) when possible.
        binding_target (str, optional): network_node or rig_root.

    Returns:
        str: Binding node.
    """
    from gt.core.control_picker import picker_scene

    if stored_path is None:
        stored_path = ""
        if project.file_path:
            scene_context = picker_scene.get_scene_context()
            variables = picker_variables.build_builtin_variables(
                scene_path=scene_context.get("scene_path", ""),
                maya_project_dir=scene_context.get("maya_project_dir", ""),
            )
            stored_path = picker_variables.collapse_path(
                project.file_path,
                variables,
                token_order=[constants.TOKEN_SCENE_DIR, constants.TOKEN_MAYA_PROJECT_DIR],
            )
    return picker_scene.create_binding(
        project,
        project_path=stored_path,
        storage_mode=storage_mode,
        namespace=namespace,
        rig_root=rig_root,
        binding_target=binding_target,
    )


def list_rig_instances(project, include_unbound=True):
    """Finds rigs the picker can drive.

    Args:
        project (PickerProject): Project.
        include_unbound (bool, optional): Also lists namespaces without a binding that contain targets.

    Returns:
        list: RigInstance objects.
    """
    from gt.core.control_picker import picker_scene

    return picker_scene.find_rig_instances(project, include_unbound=include_unbound)


def build_context(project, element_path=None, namespace="", namespaces=None, layer_state=None, ui_hooks=None):
    """Builds an action context for an element.

    Args:
        project (PickerProject): Project.
        element_path (str, optional): Element address. None builds a canvas-level context.
        namespace (str, optional): Active namespace.
        namespaces (list, optional): Several namespaces (broadcast). Overrides ``namespace``.
        layer_state (dict, optional): Layer visibility state.
        ui_hooks (dict, optional): UI callbacks.

    Returns:
        ActionContext: Context.

    Raises:
        KeyError: If the element cannot be found.
    """
    component, element = (None, None)
    if element_path:
        component, element = project.find_element(element_path)
        if element is None:
            raise KeyError(f'Element "{element_path}" not found in "{project.name}".')
    namespaces = list(namespaces) if namespaces else [namespace or ""]
    variables = picker_variables.build_variables(
        project=project,
        scene_context=_get_scene_context(),
        namespace=namespaces[0],
        component=component,
    )
    return ActionContext(
        project=project,
        component=component,
        element=element,
        namespaces=namespaces,
        variables=variables,
        layer_state=layer_state,
        ui_hooks=ui_hooks,
    )


def get_element_targets(project, element_path, namespace=""):
    """Gets existing, namespaced targets of an element.

    Args:
        project (PickerProject): Project.
        element_path (str): Element address.
        namespace (str, optional): Rig namespace.

    Returns:
        list: Node names.
    """
    return build_context(project, element_path, namespace=namespace).targets


def select(project, element_paths, namespace="", mode=constants.SELECT_REPLACE, namespaces=None):
    """Selects the targets of one or more elements.

    Args:
        project (PickerProject): Project.
        element_paths (list or str): Element addresses.
        namespace (str, optional): Rig namespace.
        mode (str, optional): replace, add, remove or toggle.
        namespaces (list, optional): Several namespaces (broadcast).

    Returns:
        list: Selected nodes.
    """
    from gt.core.control_picker import picker_scene

    if isinstance(element_paths, str):
        element_paths = [element_paths]
    nodes = []
    for element_path in element_paths:
        context = build_context(project, element_path, namespace=namespace, namespaces=namespaces)
        for node in context.targets:
            if node not in nodes:
                nodes.append(node)
    picker_scene.select_nodes(nodes, mode=mode)
    return nodes


def run_action(project, element_path, action_key, namespace="", namespaces=None):
    """Runs an element action (or a canvas menu action when element_path is None).

    Args:
        project (PickerProject): Project.
        element_path (str or None): Element address. None uses the canvas menu actions.
        action_key (str): Action label or id.
        namespace (str, optional): Rig namespace.
        namespaces (list, optional): Several namespaces (broadcast).

    Returns:
        dict: {"status": str, "message": str}

    Raises:
        KeyError: If the element or action cannot be found.
    """
    context = build_context(project, element_path, namespace=namespace, namespaces=namespaces)
    actions = context.element.actions if context.element else project.menu_actions
    for action in actions:
        if action.id == action_key or action.get_label() == action_key:
            return picker_actions.run_action(action, context)
    raise KeyError(f'Action "{action_key}" not found.')


def _get_scene_context():
    """Gets scene context when Maya is available.

    Returns:
        dict: Scene context (empty values outside Maya).
    """
    try:
        from gt.core.control_picker import picker_scene

        return picker_scene.get_scene_context()
    except Exception:
        return {"scene_path": "", "maya_project_dir": ""}
