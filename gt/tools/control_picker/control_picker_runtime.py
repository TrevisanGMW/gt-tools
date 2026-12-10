"""
Control Picker Runtime

Small Maya helpers used by the tool controller: scene event jobs, selection queries, channel box and
time slider queries, rig root detection and viewport focus. Maya is imported lazily so the module can be
imported (and the tool UI smoke-tested) outside Maya.
"""

import logging

logger = logging.getLogger(__name__)


def get_cmds():
    """Gets maya.cmds when available.

    Returns:
        module or None: maya.cmds, or None outside Maya.
    """
    try:
        import maya.cmds as cmds

        if not hasattr(cmds, "ls"):
            return None
        return cmds
    except Exception:
        return None


def find_ui_control(control_type, preferred_name):
    """Finds a Maya UI control by type, preferring a known name.

    Args:
        control_type (str): UI type for ``cmds.lsUI`` (e.g. "channelBox", "timeControl").
        preferred_name (str): Name used by Maya's main window (e.g. "mainChannelBox").

    Returns:
        str: Control name or "".
    """
    cmds = get_cmds()
    if cmds is None:
        return ""
    try:
        controls = cmds.lsUI(type=control_type) or []
    except Exception:
        return ""
    for control in controls:
        if control.split("|")[-1] == preferred_name:
            return control
    return controls[0] if controls else ""


def create_scene_jobs(callbacks_by_event, parent=""):
    """Creates scriptJobs for scene events.

    Args:
        callbacks_by_event (dict): Event name -> callable.
        parent (str, optional): UI element that owns the jobs (they die with it).

    Returns:
        list: Job ids.
    """
    cmds = get_cmds()
    if cmds is None:
        return []
    job_ids = []
    for event_name, callback in callbacks_by_event.items():
        job_arguments = {"event": [event_name, callback]}
        if parent:
            job_arguments["parent"] = parent
        try:
            job_id = cmds.scriptJob(**job_arguments)
        except Exception as error:
            logger.warning(f'Unable to listen to "{event_name}". Issue: {error}')
            continue
        if isinstance(job_id, int):
            job_ids.append(job_id)
    return job_ids


def create_reference_callbacks(callback):
    """Listens to references and imports, which do not have scriptJob events.

    Covers creating, loading, unloading and removing references, and importing files.

    Args:
        callback (callable): Function without arguments. It can run several times per file operation.

    Returns:
        list: OpenMaya callback ids (remove them with remove_reference_callbacks).
    """
    if get_cmds() is None:
        return []
    try:
        import maya.api.OpenMaya as om
    except Exception:
        return []
    scene_message = om.MSceneMessage
    message_types = [
        scene_message.kAfterCreateReference,
        scene_message.kAfterLoadReference,
        scene_message.kAfterUnloadReference,
        scene_message.kAfterRemoveReference,
        scene_message.kAfterImport,
    ]
    callback_ids = []
    for message_type in message_types:
        try:
            callback_ids.append(scene_message.addCallback(message_type, lambda *args: callback()))
        except Exception as error:
            logger.warning(f"Unable to listen to reference changes. Issue: {error}")
    return callback_ids


def remove_reference_callbacks(callback_ids):
    """Removes callbacks created by create_reference_callbacks.

    Args:
        callback_ids (list): OpenMaya callback ids.
    """
    if not callback_ids:
        return
    try:
        import maya.api.OpenMaya as om

        for callback_id in callback_ids:
            om.MMessage.removeCallback(callback_id)
    except Exception as error:
        logger.debug(f"Unable to remove reference callbacks. Issue: {error}")


def kill_scene_jobs(job_ids):
    """Removes scriptJobs.

    Args:
        job_ids (list): Job ids.
    """
    cmds = get_cmds()
    if cmds is None:
        return
    for job_id in job_ids or []:
        if not isinstance(job_id, int):
            continue
        try:
            if cmds.scriptJob(exists=job_id):
                cmds.scriptJob(kill=job_id, force=True)
        except (RuntimeError, TypeError):
            continue


def get_workspace_control_name(widget):
    """Gets the workspace control of a dockable window, when it exists.

    Args:
        widget (QWidget): Window.

    Returns:
        str: Workspace control name or "".
    """
    cmds = get_cmds()
    if cmds is None:
        return ""
    # Maya can rename the docked widget (e.g. "...View1"), so the parents are checked as well.
    candidate_names = [f"{widget.objectName()}WorkspaceControl"]
    parent_widget = widget.parentWidget()
    while parent_widget is not None:
        parent_name = parent_widget.objectName()
        if parent_name.endswith("WorkspaceControl"):
            candidate_names.append(parent_name)
        parent_widget = parent_widget.parentWidget()
    for control_name in candidate_names:
        try:
            if cmds.workspaceControl(control_name, exists=True):
                return control_name
        except Exception:
            continue
    return ""


def set_workspace_control_label(widget, label):
    """Updates the label of a docked window's workspace control, when it exists.

    Args:
        widget (QWidget): Window.
        label (str): New label.
    """
    cmds = get_cmds()
    control_name = get_workspace_control_name(widget)
    if cmds is None or not control_name:
        return
    try:
        if cmds.workspaceControl(control_name, query=True, exists=True):
            cmds.workspaceControl(control_name, edit=True, label=label)
    except Exception as error:
        logger.debug(f'Unable to rename workspace control "{control_name}". Issue: {error}')


def write_maya_status(text, status="info", prefix="Control Picker"):
    """Writes a status message to Maya's output (command line result and Script Editor).

    Args:
        text (str): Message.
        status (str, optional): "info", "success", "warning" or "error" (StatusLine values).
        prefix (str, optional): Text placed before the message.
    """
    message = f"{prefix}: {text}" if prefix else str(text)
    try:
        import maya.OpenMaya as open_maya

        if status == "warning":
            open_maya.MGlobal.displayWarning(message)
        elif status == "error":
            open_maya.MGlobal.displayError(message)
        else:
            open_maya.MGlobal.displayInfo(message)
    except Exception:
        log_function = {"warning": logger.warning, "error": logger.error}.get(status, logger.info)
        log_function(message)


def eval_deferred(callback):
    """Runs a callable when Maya is idle (immediately outside Maya).

    Args:
        callback (callable): Function without arguments.
    """
    cmds = get_cmds()
    if cmds is None:
        callback()
        return
    cmds.evalDeferred(callback, lowestPriority=True)


def get_selected_names(strip_namespaces=True):
    """Gets selected node names.

    Args:
        strip_namespaces (bool, optional): Removes namespaces (picker targets are stored without them).

    Returns:
        list: Names.
    """
    cmds = get_cmds()
    if cmds is None:
        return []
    names = []
    for node in cmds.ls(selection=True) or []:
        short_name = node.split("|")[-1]
        if strip_namespaces:
            short_name = short_name.split(":")[-1]
        if short_name not in names:
            names.append(short_name)
    return names


def get_selected_transforms():
    """Gets selected transforms (full paths).

    Returns:
        list: Transform names.
    """
    cmds = get_cmds()
    if cmds is None:
        return []
    return cmds.ls(selection=True, type="transform", long=True) or []


def get_selection_namespace():
    """Gets the namespace of the first selected node.

    Returns:
        str or None: Namespace ("" for root), or None when nothing is selected.
    """
    cmds = get_cmds()
    if cmds is None:
        return None
    selection = cmds.ls(selection=True) or []
    if not selection:
        return None
    short_name = selection[0].split("|")[-1]
    return short_name.rpartition(":")[0]


def get_selection_namespaces():
    """Gets the namespaces of the selected nodes, in selection order, without duplicates.

    Returns:
        list: Namespaces ("" for the root namespace).
    """
    cmds = get_cmds()
    if cmds is None:
        return []
    namespaces = []
    for node in cmds.ls(selection=True) or []:
        namespace = node.split("|")[-1].rpartition(":")[0]
        if namespace not in namespaces:
            namespaces.append(namespace)
    return namespaces


def get_channel_box_attributes():
    """Gets attributes selected in the main channel box.

    Returns:
        list: Attribute long names.
    """
    cmds = get_cmds()
    channel_box = find_ui_control("channelBox", "mainChannelBox")
    if cmds is None or not channel_box:
        return []
    attributes = []
    for flag in ("selectedMainAttributes", "selectedShapeAttributes", "selectedHistoryAttributes"):
        attributes.extend(cmds.channelBox(channel_box, query=True, **{flag: True}) or [])
    selection = cmds.ls(selection=True) or []
    long_names = []
    for attribute in attributes:
        long_name = attribute
        if selection:
            try:
                long_name = cmds.attributeQuery(attribute, node=selection[0], longName=True)
            except Exception:
                long_name = attribute
        if long_name not in long_names:
            long_names.append(long_name)
    return long_names


def get_selected_time_range():
    """Gets the range selected on the time slider.

    Returns:
        tuple or None: (start, end) frames, or None when no range is highlighted.
    """
    cmds = get_cmds()
    time_slider = find_ui_control("timeControl", "timeControl1")
    if cmds is None or not time_slider:
        return None
    if not cmds.timeControl(time_slider, query=True, rangeVisible=True):
        return None
    start_frame, end_frame = cmds.timeControl(time_slider, query=True, rangeArray=True)
    return int(start_frame), int(end_frame) - 1


def get_timeline_range():
    """Gets the playback range.

    Returns:
        tuple: (start, end) frames ((1, 120) outside Maya).
    """
    cmds = get_cmds()
    if cmds is None:
        return 1, 120
    return int(cmds.playbackOptions(query=True, minTime=True)), int(cmds.playbackOptions(query=True, maxTime=True))


def find_rig_root(namespace, target_names):
    """Finds the rig root for a binding: a selected top node in the namespace or the common top node of the targets.

    Args:
        namespace (str): Rig namespace.
        target_names (list): Picker targets (without namespace).

    Returns:
        str: Rig root node or "".
    """
    cmds = get_cmds()
    if cmds is None:
        return ""
    for node in cmds.ls(selection=True, long=True, type="transform") or []:
        short_name = node.split("|")[-1]
        if short_name.rpartition(":")[0] == (namespace or ""):
            return node.split("|")[1] if node.count("|") > 1 else node
    for target_name in target_names:
        node_name = f"{namespace}:{target_name}" if namespace else target_name
        matches = cmds.ls(node_name, long=True) or []
        if matches:
            return "|" + matches[0].split("|")[1]
    return ""


def focus_maya_viewport():
    """Gives keyboard focus back to the active model panel so Maya hotkeys work."""
    cmds = get_cmds()
    if cmds is None:
        return
    try:
        panel = cmds.getPanel(withFocus=True)
        if not panel or cmds.getPanel(typeOf=panel) != "modelPanel":
            visible_panels = cmds.getPanel(visiblePanels=True) or []
            model_panels = [name for name in visible_panels if cmds.getPanel(typeOf=name) == "modelPanel"]
            panel = model_panels[0] if model_panels else ""
        if panel:
            cmds.setFocus(panel)
    except Exception as error:
        logger.debug(f"Unable to focus the viewport. Issue: {error}")


def clear_selection():
    """Clears the Maya selection."""
    cmds = get_cmds()
    if cmds is not None and cmds.ls(selection=True):
        cmds.select(clear=True)


def select_nodes(nodes, replace=True):
    """Selects nodes.

    Args:
        nodes (list): Node names.
        replace (bool, optional): Replaces the selection when True.
    """
    cmds = get_cmds()
    if cmds is None:
        return
    existing_nodes = [node for node in nodes if cmds.objExists(node)]
    if existing_nodes:
        cmds.select(existing_nodes, replace=replace, add=not replace)
