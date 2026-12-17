"""
Control Picker Scene

Maya runtime helpers for the control picker: namespace resolution, selection, keying,
attribute operations, FK/IK switching, scene bindings and rig instance discovery.

Maya is imported lazily so the module can be imported outside Maya, but every function that
touches the scene needs a running Maya session.
"""

import logging
import os

from gt.core.control_picker import picker_constants as constants
from gt.core.control_picker import picker_serialization
from gt.core.control_picker import picker_variables

logger = logging.getLogger(__name__)

TRS_ATTRIBUTES = [
    "translateX",
    "translateY",
    "translateZ",
    "rotateX",
    "rotateY",
    "rotateZ",
    "scaleX",
    "scaleY",
    "scaleZ",
]
IGNORED_NAMESPACES = {"UI", "shared"}


def get_cmds():
    """Gets maya.cmds lazily.

    Returns:
        module: maya.cmds.
    """
    import maya.cmds as cmds

    return cmds


def is_maya_available():
    """Checks whether maya.cmds can be used.

    Returns:
        bool: True inside Maya or an initialized mayapy session.
    """
    try:
        cmds = get_cmds()
        return hasattr(cmds, "ls")
    except Exception:
        return False


def get_scene_context():
    """Gets scene information used to build variables.

    Returns:
        dict: {"scene_path": str, "maya_project_dir": str}. Empty values outside Maya.
    """
    try:
        cmds = get_cmds()
        scene_path = cmds.file(query=True, sceneName=True) or ""
        maya_project_dir = cmds.workspace(query=True, rootDirectory=True) or ""
        return {"scene_path": scene_path, "maya_project_dir": maya_project_dir}
    except Exception:
        return {"scene_path": "", "maya_project_dir": ""}


# ------------------------------------------------------------------ Namespaces
def join_namespace(namespace, name):
    """Adds a namespace to a name. DAG paths get the namespace on every segment.

    Args:
        namespace (str): Namespace without trailing colon. Empty for the root namespace.
        name (str): Name without namespace.

    Returns:
        str: Namespaced name.
    """
    name = str(name or "").strip()
    namespace = str(namespace or "").strip().strip(":")
    if not namespace or not name:
        return name
    if "|" in name:
        segments = name.split("|")
        return "|".join(f"{namespace}:{segment}" if segment else "" for segment in segments)
    return f"{namespace}:{name}"


def strip_namespace(name):
    """Removes namespaces from a name or DAG path.

    Args:
        name (str): Node name.

    Returns:
        str: Name without namespaces.
    """
    return "|".join(segment.split(":")[-1] for segment in str(name or "").split("|"))


def get_node_namespace(node):
    """Gets the namespace of a node (last DAG segment).

    Args:
        node (str): Node name or DAG path.

    Returns:
        str: Namespace without trailing colon ("" for the root namespace).
    """
    last_segment = str(node or "").split("|")[-1]
    if ":" not in last_segment:
        return ""
    return last_segment.rsplit(":", 1)[0].lstrip(":")


def list_namespaces():
    """Lists every scene namespace, including nested ones and the root namespace.

    Returns:
        list: Namespaces ("" first for the root namespace).
    """
    cmds = get_cmds()
    namespaces = cmds.namespaceInfo(":", listOnlyNamespaces=True, recurse=True) or []
    cleaned_namespaces = [""]
    for namespace in namespaces:
        namespace = namespace.lstrip(":")
        if namespace and namespace.split(":")[0] not in IGNORED_NAMESPACES and namespace not in cleaned_namespaces:
            cleaned_namespaces.append(namespace)
    return cleaned_namespaces


def resolve_targets(names, namespaces=None):
    """Resolves stored target names in one or more namespaces.

    Args:
        names (list): Names without namespaces.
        namespaces (list, optional): Namespaces to use. Defaults to the root namespace.

    Returns:
        tuple: (existing node names, list of names missing in at least one namespace).
            Ambiguous short names resolve to every matching node.
    """
    cmds = get_cmds()
    found_nodes = []
    missing_names = []
    for namespace in namespaces or [""]:
        for name in names or []:
            if not str(name).strip():
                continue
            full_name = join_namespace(namespace, name)
            matches = cmds.ls(full_name) or []
            if not matches:
                if name not in missing_names:
                    missing_names.append(name)
                continue
            for match in matches:
                if match not in found_nodes:
                    found_nodes.append(match)
    return found_nodes, missing_names


def get_missing_target_names(target_names, namespace):
    """Gets the stored target names that do not exist in a namespace.

    Args:
        target_names (list): Names without namespaces.
        namespace (str): Rig namespace.

    Returns:
        set: Missing names.
    """
    cmds = get_cmds()
    return {name for name in target_names if not cmds.objExists(join_namespace(namespace, name))}


# ------------------------------------------------------------------ Selection / keys / attributes
def get_selection():
    """Gets the current selection.

    Returns:
        list: Selected node names.
    """
    return get_cmds().ls(selection=True) or []


def select_nodes(nodes, mode=constants.SELECT_REPLACE):
    """Changes the selection without creating empty undo steps.

    Args:
        nodes (list): Existing node names.
        mode (str, optional): replace, add, remove or toggle.
    """
    cmds = get_cmds()
    nodes = list(nodes or [])
    if mode == constants.SELECT_REPLACE:
        current_selection = cmds.ls(selection=True) or []
        if not nodes:
            if current_selection:
                cmds.select(clear=True)
            return
        if sorted(current_selection) == sorted(cmds.ls(nodes) or []):
            return
        cmds.select(nodes, replace=True)
        return
    if not nodes:
        return
    if mode == constants.SELECT_ADD:
        cmds.select(nodes, add=True)
    elif mode == constants.SELECT_REMOVE:
        cmds.select(nodes, deselect=True)
    elif mode == constants.SELECT_TOGGLE:
        cmds.select(nodes, toggle=True)


def key_nodes(nodes, trs_only=False):
    """Sets keys at the current time.

    Args:
        nodes (list): Existing node names.
        trs_only (bool, optional): Only keys keyable translate/rotate/scale channels when True.

    Returns:
        list: Keyed nodes.
    """
    cmds = get_cmds()
    nodes = [node for node in nodes or [] if cmds.objExists(node)]
    if not nodes:
        return []
    if not trs_only:
        cmds.setKeyframe(nodes)
        return nodes
    attribute_paths = []
    keyed_nodes = []
    for node in nodes:
        for attribute in TRS_ATTRIBUTES:
            attribute_path = f"{node}.{attribute}"
            if cmds.objExists(attribute_path) and cmds.getAttr(attribute_path, keyable=True):
                attribute_paths.append(attribute_path)
                if node not in keyed_nodes:
                    keyed_nodes.append(node)
    if attribute_paths:
        cmds.setKeyframe(attribute_paths)
    return keyed_nodes


def parse_attribute_value(value):
    """Converts text input into a Maya attribute value.

    Args:
        value (object): Value or text such as "1", "0.5", "true" or "left".

    Returns:
        object: bool, int, float or str.
    """
    if isinstance(value, (bool, int, float)):
        return value
    text = str(value or "").strip()
    if text.lower() in ("true", "on", "yes"):
        return True
    if text.lower() in ("false", "off", "no"):
        return False
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def set_attribute(nodes, attribute, value):
    """Sets an attribute on several nodes, skipping missing or locked ones.

    Args:
        nodes (list): Node names.
        attribute (str): Attribute name.
        value (object): Value or text.

    Returns:
        list: Attribute paths that were changed.
    """
    cmds = get_cmds()
    parsed_value = parse_attribute_value(value)
    changed_paths = []
    for node in nodes or []:
        attribute_path = f"{node}.{attribute}"
        if not cmds.objExists(attribute_path):
            logger.warning(f'Attribute not found: "{attribute_path}".')
            continue
        try:
            if isinstance(parsed_value, str):
                if cmds.getAttr(attribute_path, type=True) == "enum":
                    enum_names = cmds.attributeQuery(attribute, node=node, listEnum=True)[0].split(":")
                    cmds.setAttr(attribute_path, enum_names.index(parsed_value))
                else:
                    cmds.setAttr(attribute_path, parsed_value, type="string")
            else:
                cmds.setAttr(attribute_path, parsed_value)
            changed_paths.append(attribute_path)
        except Exception as error:
            logger.warning(f'Unable to set "{attribute_path}". Issue: {error}')
    return changed_paths


def toggle_attribute(nodes, attribute):
    """Toggles a boolean or 0/1 attribute on several nodes.

    Args:
        nodes (list): Node names.
        attribute (str): Attribute name.

    Returns:
        list: Attribute paths that were toggled.
    """
    cmds = get_cmds()
    toggled_paths = []
    for node in nodes or []:
        attribute_path = f"{node}.{attribute}"
        if not cmds.objExists(attribute_path):
            logger.warning(f'Attribute not found: "{attribute_path}".')
            continue
        try:
            current_value = cmds.getAttr(attribute_path)
            cmds.setAttr(attribute_path, not bool(current_value))
            toggled_paths.append(attribute_path)
        except Exception as error:
            logger.warning(f'Unable to toggle "{attribute_path}". Issue: {error}')
    return toggled_paths


def cycle_enum(nodes, attribute):
    """Moves enum (or integer) attributes to their next value, wrapping at the end.

    Args:
        nodes (list): Node names.
        attribute (str): Attribute name.

    Returns:
        list: Attribute paths that were changed.
    """
    cmds = get_cmds()
    changed_paths = []
    for node in nodes or []:
        attribute_path = f"{node}.{attribute}"
        if not cmds.objExists(attribute_path):
            continue
        try:
            current_value = int(cmds.getAttr(attribute_path))
            if cmds.getAttr(attribute_path, type=True) == "enum":
                value_count = len(cmds.attributeQuery(attribute, node=node, listEnum=True)[0].split(":"))
            else:
                maximum = cmds.attributeQuery(attribute, node=node, maximum=True)
                value_count = int(maximum[0]) + 1 if maximum else current_value + 2
            cmds.setAttr(attribute_path, (current_value + 1) % max(1, value_count))
            changed_paths.append(attribute_path)
        except Exception as error:
            logger.warning(f'Unable to cycle "{attribute_path}". Issue: {error}')
    return changed_paths


def reset_to_default(nodes, attributes=None):
    """Resets attributes to their default values.

    Args:
        nodes (list): Node names.
        attributes (list, optional): Attribute names. Defaults to every keyable attribute.

    Returns:
        list: Attribute paths that were reset.
    """
    import gt.core.attr as core_attr

    return core_attr.reset_attributes_to_default(nodes, attr_list=attributes or None)


def show_viewport_message(message):
    """Shows a short in-view message.

    Args:
        message (str): Message text.
    """
    try:
        get_cmds().inViewMessage(
            assistMessage=f'<span style="color:#FFDD00;">{message}</span>',
            position="botLeft",
            fade=True,
            alpha=0.9,
            fadeStayTime=1500,
        )
    except Exception:
        pass


# ------------------------------------------------------------------ FK/IK
def get_timeline_range():
    """Gets the playback range.

    Returns:
        tuple: (start frame, end frame) as integers.
    """
    cmds = get_cmds()
    return (
        int(cmds.playbackOptions(query=True, minTime=True)),
        int(cmds.playbackOptions(query=True, maxTime=True)),
    )


def fk_ik_switch(switch_types, namespace="", direction="auto"):
    """Matches and switches FK/IK limbs at the current frame.

    Args:
        switch_types (list): Switch types defined in gt.core.rig_switch.
        namespace (str, optional): Rig namespace.
        direction (str, optional): auto, fk_to_ik or ik_to_fk.
    """
    import gt.core.rig_switch as core_rig_switch

    switch_data = core_rig_switch.get_switch_dictionaries_from_types(list(switch_types))
    if not switch_data:
        raise ValueError(f"Unknown FK/IK switch types: {', '.join(switch_types)}")
    core_rig_switch.fk_ik_switch(ik_fk_data=switch_data, direction=direction, namespace=namespace or "")


def fk_ik_bake(switch_types, namespace, direction, start_frame, end_frame):
    """Bakes FK/IK matching over a frame range with viewport refresh suspended.

    Args:
        switch_types (list): Switch types defined in gt.core.rig_switch.
        namespace (str): Rig namespace.
        direction (str): auto, fk_to_ik or ik_to_fk.
        start_frame (int): First frame.
        end_frame (int): Last frame.
    """
    import gt.core.rig_switch as core_rig_switch

    cmds = get_cmds()
    switch_data = core_rig_switch.get_switch_dictionaries_from_types(list(switch_types))
    if not switch_data:
        raise ValueError(f"Unknown FK/IK switch types: {', '.join(switch_types)}")
    logger.info(f"FK/IK bake {', '.join(switch_types)} ({direction}) on '{namespace}' frames {start_frame}-{end_frame}")
    cmds.refresh(suspend=True)
    try:
        core_rig_switch.fk_ik_switch(
            ik_fk_data=switch_data,
            direction=direction,
            namespace=namespace or "",
            keyframe=True,
            start_time=start_frame,
            end_time=end_frame,
            method="bake",
        )
    finally:
        cmds.refresh(suspend=False)


# ------------------------------------------------------------------ Bindings
class SceneBinding:
    """A picker bound to a rig in the scene (stored on a node with string attributes)."""

    def __init__(self, node):
        """Reads binding data from a node.

        Args:
            node (str): Node holding the binding attributes.
        """
        cmds = get_cmds()
        self.node = node
        self.namespace = get_node_namespace(node)
        self.is_referenced = bool(cmds.referenceQuery(node, isNodeReferenced=True))
        self.project_path = _get_string_attr(node, constants.ATTR_PROJECT_PATH)
        self.snapshot = _get_string_attr(node, constants.ATTR_SNAPSHOT)
        self.storage_mode = _get_string_attr(node, constants.ATTR_STORAGE_MODE) or constants.DEFAULT_STORAGE_MODE
        self.project_id = _get_string_attr(node, constants.ATTR_PROJECT_ID)
        self.project_name = _get_string_attr(node, constants.ATTR_PROJECT_NAME)
        self.rig_root = ""
        if cmds.attributeQuery(constants.ATTR_RIG_ROOT, node=node, exists=True):
            connections = cmds.listConnections(f"{node}.{constants.ATTR_RIG_ROOT}", source=True, destination=False)
            self.rig_root = connections[0] if connections else ""

    def get_label(self):
        """Gets a readable label.

        Returns:
            str: Project name and namespace.
        """
        namespace_label = self.namespace or "No Namespace"
        return f"{self.project_name or 'Picker'} ({namespace_label})"


def _get_string_attr(node, attribute):
    """Reads a string attribute safely.

    Args:
        node (str): Node name.
        attribute (str): Attribute name.

    Returns:
        str: Value or "".
    """
    cmds = get_cmds()
    if not cmds.attributeQuery(attribute, node=node, exists=True):
        return ""
    return cmds.getAttr(f"{node}.{attribute}") or ""


def _ensure_string_attr(node, attribute):
    """Adds a string attribute when missing.

    Args:
        node (str): Node name.
        attribute (str): Attribute name.
    """
    cmds = get_cmds()
    if not cmds.attributeQuery(attribute, node=node, exists=True):
        cmds.addAttr(node, longName=attribute, dataType="string")


def list_bindings():
    """Lists every picker binding in the scene, including referenced and nested namespaces.

    Returns:
        list: SceneBinding objects.
    """
    cmds = get_cmds()
    nodes = cmds.ls(f"*.{constants.ATTR_BINDING_MARKER}", recursive=True, objectsOnly=True) or []
    bindings = []
    for node in sorted(set(nodes)):
        try:
            bindings.append(SceneBinding(node))
        except Exception as error:
            logger.warning(f'Unable to read control picker binding "{node}". Issue: {error}')
    return bindings


def find_binding(node):
    """Gets the binding stored on a node.

    Args:
        node (str): Node name.

    Returns:
        SceneBinding or None: Binding, or None when the node has no binding.
    """
    cmds = get_cmds()
    if not cmds.objExists(node) or not cmds.attributeQuery(constants.ATTR_BINDING_MARKER, node=node, exists=True):
        return None
    return SceneBinding(node)


def create_binding(
    project,
    project_path="",
    storage_mode=constants.DEFAULT_STORAGE_MODE,
    namespace="",
    rig_root="",
    binding_target=constants.BINDING_TARGET_NODE,
):
    """Binds a picker to a rig.

    With the "rig_root" target the attributes are added to the rig root node, so the binding travels
    with the rig. Otherwise a network node is created in the rig namespace.

    Args:
        project (PickerProject): Project to bind.
        project_path (str, optional): Path stored in the scene (may contain tokens).
        storage_mode (str, optional): linked, embedded or linked_fallback.
        namespace (str, optional): Rig namespace for the new network node.
        rig_root (str, optional): Rig root node (connected through a message attribute).
        binding_target (str, optional): network_node or rig_root.

    Returns:
        str: Node holding the binding.

    Raises:
        ValueError: If the rig root is missing or referenced (a referenced node cannot be changed safely).
    """
    cmds = get_cmds()
    if binding_target == constants.BINDING_TARGET_RIG_ROOT:
        if not rig_root or not cmds.objExists(rig_root):
            raise ValueError("A rig root node is required to store the binding on the rig.")
        if cmds.referenceQuery(rig_root, isNodeReferenced=True):
            raise ValueError("The rig root is referenced. Bind the picker in the rig file instead.")
        binding_node = rig_root
        stored_project_id = _get_string_attr(rig_root, constants.ATTR_PROJECT_ID)
        if stored_project_id and stored_project_id != project.id:
            # The rig root already holds another picker (e.g. body and face): keep it and use a linked node.
            binding_target = constants.BINDING_TARGET_NODE
            namespace = get_node_namespace(rig_root)
            logger.info(f'"{rig_root}" already stores a picker. "{project.name}" uses a network node linked to it.')
    if binding_target != constants.BINDING_TARGET_RIG_ROOT:
        node_name = join_namespace(namespace, constants.BINDING_NODE_NAME)
        if namespace and not cmds.namespace(exists=f":{namespace}"):
            raise ValueError(f'Namespace "{namespace}" does not exist.')
        binding_node = cmds.createNode(constants.BINDING_NODE_TYPE, name=node_name, skipSelect=True)
    if not cmds.attributeQuery(constants.ATTR_BINDING_MARKER, node=binding_node, exists=True):
        cmds.addAttr(binding_node, longName=constants.ATTR_BINDING_MARKER, attributeType="bool", defaultValue=True)
    for attribute in constants.BINDING_STRING_ATTRIBUTES:
        _ensure_string_attr(binding_node, attribute)
    if not cmds.attributeQuery(constants.ATTR_RIG_ROOT, node=binding_node, exists=True):
        cmds.addAttr(binding_node, longName=constants.ATTR_RIG_ROOT, attributeType="message")
    if rig_root and rig_root != binding_node and cmds.objExists(rig_root):
        cmds.connectAttr(f"{rig_root}.message", f"{binding_node}.{constants.ATTR_RIG_ROOT}", force=True)
    write_binding(binding_node, project, project_path=project_path, storage_mode=storage_mode)
    return binding_node


def write_binding(node, project, project_path=None, storage_mode=None):
    """Updates a binding. The snapshot is only stored for embedded storage modes.

    Args:
        node (str): Binding node.
        project (PickerProject): Project to store.
        project_path (str, optional): New stored path. Keeps the current one when None.
        storage_mode (str, optional): New storage mode. Keeps the current one when None.

    Raises:
        ValueError: If the binding node is referenced.
    """
    cmds = get_cmds()
    if cmds.referenceQuery(node, isNodeReferenced=True):
        raise ValueError(f'"{node}" is referenced. Save the picker to its file or update the source rig.')
    if storage_mode is None:
        storage_mode = _get_string_attr(node, constants.ATTR_STORAGE_MODE) or constants.DEFAULT_STORAGE_MODE
    if project_path is None:
        project_path = _get_string_attr(node, constants.ATTR_PROJECT_PATH)
    snapshot = ""
    if storage_mode in (constants.STORAGE_EMBEDDED, constants.STORAGE_LINKED_FALLBACK):
        snapshot = picker_serialization.project_to_snapshot_string(project)
    values = {
        constants.ATTR_PROJECT_PATH: project_path or "",
        constants.ATTR_SNAPSHOT: snapshot,
        constants.ATTR_STORAGE_MODE: storage_mode,
        constants.ATTR_PROJECT_ID: project.id,
        constants.ATTR_PROJECT_NAME: project.name,
    }
    for attribute, value in values.items():
        _ensure_string_attr(node, attribute)
        cmds.setAttr(f"{node}.{attribute}", value, type="string")


def delete_binding(node):
    """Removes a binding. Network nodes are deleted; rig roots only lose the binding attributes.

    Args:
        node (str): Binding node.

    Raises:
        ValueError: If the node is referenced.
    """
    cmds = get_cmds()
    if cmds.referenceQuery(node, isNodeReferenced=True):
        raise ValueError(f'"{node}" is referenced and cannot be changed.')
    if cmds.nodeType(node) == constants.BINDING_NODE_TYPE:
        cmds.delete(node)
        return
    for attribute in [constants.ATTR_BINDING_MARKER, constants.ATTR_RIG_ROOT] + constants.BINDING_STRING_ATTRIBUTES:
        if cmds.attributeQuery(attribute, node=node, exists=True):
            cmds.deleteAttr(f"{node}.{attribute}")


def load_binding_project(binding):
    """Loads the project of a binding following its storage mode.

    Args:
        binding (SceneBinding): Binding to load.

    Returns:
        tuple: (PickerProject or None, str message). The message explains fallbacks or failures.
    """
    scene_context = get_scene_context()
    if binding.storage_mode != constants.STORAGE_EMBEDDED and binding.project_path:
        variables = picker_variables.build_builtin_variables(
            scene_path=scene_context.get("scene_path", ""),
            namespace=binding.namespace,
            maya_project_dir=scene_context.get("maya_project_dir", ""),
        )
        resolved_path = picker_variables.resolve_path(binding.project_path, variables)
        if resolved_path and os.path.isfile(resolved_path):
            try:
                project = picker_serialization.read_project_file(resolved_path, scene_context=scene_context)
                return project, ""
            except Exception as error:
                message = f'Unable to read "{resolved_path}": {error}'
        else:
            message = f'Picker file not found: "{binding.project_path}"'
        if binding.storage_mode == constants.STORAGE_LINKED or not binding.snapshot:
            return None, message
        project = picker_serialization.project_from_snapshot_string(binding.snapshot)
        return project, f"{message}. Using the copy stored in the scene."
    if not binding.snapshot:
        return None, f'Binding "{binding.node}" has no stored picker.'
    project = picker_serialization.project_from_snapshot_string(binding.snapshot)
    if project is not None and binding.project_path:
        scene_variables = picker_variables.build_builtin_variables(
            scene_path=scene_context.get("scene_path", ""),
            maya_project_dir=scene_context.get("maya_project_dir", ""),
        )
        resolved_path = picker_variables.resolve_path(binding.project_path, scene_variables)
        project.file_path = resolved_path if resolved_path and os.path.isfile(resolved_path) else ""
    return project, ""


# ------------------------------------------------------------------ Rig instances
class RigInstance:
    """One rig in the scene that a picker can drive."""

    def __init__(self, namespace, found_count=0, total_count=0, binding=None):
        """Initializes a rig instance.

        Args:
            namespace (str): Rig namespace ("" for the root namespace).
            found_count (int, optional): Number of picker targets found in this namespace.
            total_count (int, optional): Number of picker targets.
            binding (SceneBinding, optional): Binding that declared the instance.
        """
        self.namespace = namespace or ""
        self.found_count = found_count
        self.total_count = total_count
        self.binding = binding

    @property
    def match_ratio(self):
        """Gets the fraction of picker targets that exist in this namespace.

        Returns:
            float: Value between 0 and 1 (1 when the picker has no targets).
        """
        if not self.total_count:
            return 1.0
        return self.found_count / float(self.total_count)

    @property
    def missing_count(self):
        """Gets the number of missing targets.

        Returns:
            int: Missing target count.
        """
        return max(0, self.total_count - self.found_count)

    def get_display_name(self):
        """Gets the rig name shown to users.

        Returns:
            str: Namespace, or "No Namespace" for controls in the root namespace.
        """
        return self.namespace or "No Namespace"

    def get_label(self):
        """Gets a label for the rig selector.

        Returns:
            str: Namespace, match percentage and binding marker.
        """
        namespace_label = self.get_display_name()
        percentage = int(round(self.match_ratio * 100))
        bound_marker = "  (bound)" if self.binding else ""
        return f"{namespace_label}   {percentage}%{bound_marker}"


def count_found_targets(target_names, namespace):
    """Counts how many targets exist in a namespace.

    Args:
        target_names (list): Names without namespaces.
        namespace (str): Namespace.

    Returns:
        int: Number of existing targets.
    """
    cmds = get_cmds()
    return sum(1 for name in target_names if cmds.objExists(join_namespace(namespace, name)))


def find_rig_instances(project, bindings=None, include_unbound=True, minimum_ratio=0.01, project_ids=None):
    """Finds the rigs a picker can drive.

    Bound rigs (bindings with the same project id) are always listed. Other namespaces are listed when
    at least ``minimum_ratio`` of the targets exist there.

    Args:
        project (PickerProject): Picker project.
        bindings (list, optional): Scene bindings. Queried when None.
        include_unbound (bool, optional): Also scans namespaces without bindings.
        minimum_ratio (float, optional): Minimum match ratio for unbound namespaces.
        project_ids (set, optional): Picker ids treated as this picker (identical pickers merged into one tab).
            Defaults to the project id only.

    Returns:
        list: RigInstance objects, bound first, then by match ratio.
    """
    project_ids = set(project_ids or []) | {project.id}
    target_names = project.get_all_target_names()
    total_count = len(target_names)
    if bindings is None:
        bindings = list_bindings()
    instances = []
    seen_namespaces = set()
    for binding in bindings:
        if binding.project_id not in project_ids or binding.namespace in seen_namespaces:
            continue
        seen_namespaces.add(binding.namespace)
        found_count = count_found_targets(target_names, binding.namespace)
        instances.append(RigInstance(binding.namespace, found_count, total_count, binding=binding))
    unbound_instances = []
    if include_unbound and target_names:
        for namespace in list_namespaces():
            if namespace in seen_namespaces:
                continue
            found_count = count_found_targets(target_names, namespace)
            if found_count / float(total_count) >= minimum_ratio:
                unbound_instances.append(RigInstance(namespace, found_count, total_count))
    unbound_instances.sort(key=lambda instance: (-instance.match_ratio, instance.namespace))
    return instances + unbound_instances


def get_selected_names_by_namespace():
    """Groups the current selection by namespace.

    Returns:
        dict: Namespace -> set of short names (without namespace).
    """
    selected_names = {}
    for node in get_selection():
        selected_names.setdefault(get_node_namespace(node), set()).add(strip_namespace(node).split("|")[-1])
    return selected_names
