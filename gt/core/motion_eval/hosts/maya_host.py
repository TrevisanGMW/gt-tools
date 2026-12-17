"""
Motion Evaluation Maya Host - Reads and loads scenes with maya.cmds and OpenMaya.

Maya is imported lazily, so this module imports anywhere; its methods need Maya
(inside Maya, or mayapy with session()).
"""

from .host_base import SceneHost
from .. import console
import contextlib
import os

METERS_PER_LINEAR_UNIT = {
    "mm": 0.001,
    "millimeter": 0.001,
    "cm": 0.01,
    "centimeter": 0.01,
    "m": 1.0,
    "meter": 1.0,
    "km": 1000.0,
    "kilometer": 1000.0,
    "in": 0.0254,
    "inch": 0.0254,
    "ft": 0.3048,
    "foot": 0.3048,
    "yd": 0.9144,
    "yard": 0.9144,
    "mi": 1609.344,
    "mile": 1609.344,
}
SCORE_NODE_TYPE = "network"


def get_maya_cmds():
    """Imports maya.cmds lazily.

    Returns:
        module: maya.cmds.
    """
    import maya.cmds as cmds

    return cmds


class MayaHost(SceneHost):
    """Scene host for Autodesk Maya (GUI, mayapy, or maya.standalone)."""

    name = "maya"
    label = "Maya"
    scene_extensions = (".ma", ".mb", ".fbx", ".usd", ".usda", ".usdc")
    copy_extension = ".ma"
    joint_label = "joint"
    supports_selection = True
    supports_score_write = True

    # ------------------------------------------------ Session ------------------------------------------------
    def is_available(self):
        """Checks whether Maya's Python modules can be imported.

        Returns:
            bool: True inside Maya or mayapy.
        """
        import importlib.util

        try:
            return importlib.util.find_spec("maya") is not None
        except (ImportError, ValueError):
            return False

    def is_running(self):
        """Checks whether Maya is already running in this process (GUI or maya.standalone).

        Returns:
            bool: True when maya.cmds is usable.
        """
        try:
            cmds = get_maya_cmds()
            return hasattr(cmds, "about") and bool(cmds.about(version=True))
        except Exception:
            return False

    @contextlib.contextmanager
    def session(self, quiet=False):
        """Initializes maya.standalone when not already inside Maya, and uninitializes it afterwards.

        Args:
            quiet (bool): Hide Maya's startup and shutdown messages.

        Yields:
            bool: True when this context started maya.standalone.
        """
        started = False
        if not self.is_running():
            import maya.standalone

            with console.quiet_output(quiet):
                maya.standalone.initialize(name="python")
            started = True
        try:
            yield started
        finally:
            if started:
                import maya.standalone

                with console.quiet_output(quiet):
                    maya.standalone.uninitialize()

    def get_unavailable_message(self):
        """Explains how to run Maya evaluations.

        Returns:
            str: Message for the user.
        """
        return "Maya is not available in this Python. Run the script with Maya's Python (mayapy)."

    # ------------------------------------------------ Files ------------------------------------------------
    def load_scene(self, file_path, load_mode="open", align_up_axis=True):
        """Opens or imports a scene file, discarding the current scene.

        Args:
            file_path (str): Scene path (.ma, .mb, .fbx, .usd, .usda, .usdc, ...).
            load_mode (str): "open" or "import" (into a new empty scene). USD files are always imported.
            align_up_axis (bool): USD only: rotate and scale the file into the scene's up axis and unit
                (see usd_scene.load_usd_scene).

        Returns:
            dict: USD stage info for USD files, otherwise an empty dictionary.
        """
        from .. import usd_scene

        cmds = get_maya_cmds()
        if usd_scene.is_usd_file(file_path):
            return usd_scene.load_usd_scene(file_path, align_up_axis=align_up_axis)
        if file_path.lower().endswith(".fbx") and not cmds.pluginInfo("fbxmaya", query=True, loaded=True):
            cmds.loadPlugin("fbxmaya", quiet=True)
        if load_mode == "import" or not file_path.lower().endswith((".ma", ".mb")):
            cmds.file(new=True, force=True)
            cmds.file(file_path, i=True, force=True)
        else:
            cmds.file(file_path, open=True, force=True, prompt=False)
        return {}

    def save_scene_copy(self, target_path):
        """Saves the open scene as Maya ASCII under a new name.

        Args:
            target_path (str): Destination .ma path.
        """
        cmds = get_maya_cmds()
        cmds.file(rename=target_path)
        cmds.file(save=True, force=True, type="mayaAscii")

    def get_scene_path(self):
        """Gets the path of the open scene.

        Returns:
            str: Scene path, or "" for unsaved scenes.
        """
        return get_maya_cmds().file(query=True, sceneName=True) or ""

    # ------------------------------------------------ Scene Info ------------------------------------------------
    def get_fps(self):
        """Gets the scene frame rate.

        Returns:
            float: Frames per second.
        """
        import maya.api.OpenMaya as om2

        return float(om2.MTime(1.0, om2.MTime.kSeconds).asUnits(om2.MTime.uiUnit()))

    def get_meters_per_unit(self):
        """Gets the size of one scene linear unit in meters.

        Returns:
            float: Meters per scene unit.
        """
        unit = str(get_maya_cmds().currentUnit(query=True, linear=True) or "cm").lower()
        return METERS_PER_LINEAR_UNIT.get(unit, 0.01)

    def get_up_axis(self):
        """Gets the scene up axis.

        Returns:
            str: "y" or "z".
        """
        return str(get_maya_cmds().upAxis(query=True, axis=True) or "y").lower()

    def get_time_range(self, kind):
        """Gets the playback (inner) or animation (outer) time slider range.

        Args:
            kind (str): "playback" or "animation".

        Returns:
            tuple: (start, end) frames.
        """
        cmds = get_maya_cmds()
        if kind == "animation":
            return (cmds.playbackOptions(query=True, animationStartTime=True),
                    cmds.playbackOptions(query=True, animationEndTime=True))
        return cmds.playbackOptions(query=True, minTime=True), cmds.playbackOptions(query=True, maxTime=True)

    def get_key_range(self, node_paths):
        """Gets the first and last keyframe on some nodes.

        Args:
            node_paths (list): Node paths.

        Returns:
            tuple or None: (start, end) frames, or None without keys.
        """
        key_times = get_maya_cmds().keyframe(list(node_paths), query=True, timeChange=True) or []
        if not key_times:
            return None
        return min(key_times), max(key_times)

    # ------------------------------------------------ Nodes ------------------------------------------------
    def list_joints(self):
        """Lists every joint.

        Returns:
            list: Long joint paths.
        """
        return get_maya_cmds().ls(type="joint", long=True) or []

    def list_transforms(self):
        """Lists transforms that are not joints.

        Returns:
            list: Long transform paths.
        """
        cmds = get_maya_cmds()
        joint_set = set(self.list_joints())
        return [path for path in (cmds.ls(type="transform", long=True) or []) if path not in joint_set]

    def list_animated_nodes(self):
        """Lists transforms driven directly by animation curves.

        Returns:
            list: Sorted long transform paths.
        """
        cmds = get_maya_cmds()
        curves = cmds.ls(type=["animCurveTL", "animCurveTA", "animCurveTU"]) or []
        if not curves:
            return []
        connected = cmds.listConnections(curves, source=False, destination=True, type="transform") or []
        return sorted(set(cmds.ls(connected, long=True) or []))

    def find_nodes(self, pattern):
        """Finds transforms (joints included) matching a name or wildcard, with Maya's ls.

        Args:
            pattern (str): Name or wildcard such as "*:root".

        Returns:
            list: Long node paths.
        """
        return get_maya_cmds().ls(str(pattern).strip(), long=True, type="transform") or []

    def get_selected_nodes(self):
        """Gets the selected transforms (joints included).

        Returns:
            list: Long node paths.
        """
        return get_maya_cmds().ls(selection=True, long=True, type="transform") or []

    def get_parents(self, node_paths):
        """Gets the DAG parent of each node.

        Args:
            node_paths (list): Long node paths.

        Returns:
            dict: Node path to parent path (or None).
        """
        cmds = get_maya_cmds()
        parents = {}
        for node_path in node_paths:
            parent = cmds.listRelatives(node_path, parent=True, fullPath=True) or []
            parents[node_path] = parent[0] if parent else None
        return parents

    def sample_world_matrices(self, node_paths, start_frame, end_frame):
        """Samples world matrices for every node at every frame.

        The current time is restored afterwards and viewport refresh is suspended while sampling.

        Args:
            node_paths (list): Long node paths.
            start_frame (int): First frame.
            end_frame (int): Last frame.

        Returns:
            dict: Node path to a list of flat 16-value matrices.
        """
        import maya.api.OpenMaya as om2

        cmds = get_maya_cmds()
        # A selection list drops repeated nodes, so repeated paths would shift every later node.
        node_paths = list(dict.fromkeys(node_paths))
        selection = om2.MSelectionList()
        for node_path in node_paths:
            selection.add(node_path)
        dag_paths = [selection.getDagPath(index) for index in range(selection.length())]
        matrices = {node_path: [] for node_path in node_paths}
        original_time = cmds.currentTime(query=True)
        is_batch = cmds.about(batch=True)
        if not is_batch:
            cmds.refresh(suspend=True)
        # Stepping through time is not an edit: keep it out of the undo queue so one Undo still
        # reverts the last real change (a repair, for example) after an evaluation.
        undo_enabled = cmds.undoInfo(query=True, state=True)
        if undo_enabled:
            cmds.undoInfo(stateWithoutFlush=False)
        try:
            for frame in range(int(start_frame), int(end_frame) + 1):
                cmds.currentTime(frame, update=True)
                for node_path, dag_path in zip(node_paths, dag_paths):
                    matrix = dag_path.inclusiveMatrix()
                    matrices[node_path].append([matrix[index] for index in range(16)])
        finally:
            cmds.currentTime(original_time, update=True)
            if undo_enabled:
                cmds.undoInfo(stateWithoutFlush=True)
            if not is_batch:
                cmds.refresh(suspend=False)
        return matrices

    # ------------------------------------------------ Keying (repairs) ---------------------------------------
    supports_keying = True

    @contextlib.contextmanager
    def edit_block(self, label="motion_eval_repair"):
        """Groups scene edits into one undo step.

        Args:
            label (str): Undo chunk name.

        Yields:
            None: Nothing.
        """
        cmds = get_maya_cmds()
        cmds.undoInfo(openChunk=True, chunkName=label)
        try:
            yield
        finally:
            cmds.undoInfo(closeChunk=True)

    @contextlib.contextmanager
    def undo_session(self):
        """Turns undo on with an unlimited queue inside the block, restoring it afterwards.

        Yields:
            None: Nothing.
        """
        cmds = get_maya_cmds()
        state = cmds.undoInfo(query=True, state=True)
        infinity = cmds.undoInfo(query=True, infinity=True)
        length = cmds.undoInfo(query=True, length=True)
        cmds.undoInfo(state=True, infinity=True)
        try:
            yield
        finally:
            if infinity:
                cmds.undoInfo(infinity=True)
            else:
                cmds.undoInfo(infinity=False, length=max(1, int(length or 1)))
            if not state:
                cmds.undoInfo(state=False)

    def undo_edit_block(self, label):
        """Undoes the last edit block when it is the next undo item.

        Args:
            label (str): Label given to edit_block.

        Returns:
            bool: True when it was undone.
        """
        cmds = get_maya_cmds()
        if not cmds.undoInfo(query=True, state=True) or cmds.undoInfo(query=True, undoName=True) != label:
            return False
        cmds.undo()
        return True

    def prepare_bounded_keying(self, node_paths, start_frame, end_frame):
        """Inserts shape-preserving guard keys inside an accepted edit interval.

        This also protects sparse animation curves, whose nearest existing keys
        may otherwise be outside the interval being repaired.

        Args:
            node_paths (list): Nodes whose rotation channels will be keyed.
            start_frame (int): First permitted edit frame.
            end_frame (int): Last permitted edit frame.
        """
        import maya.cmds as cmds

        guards = sorted({start_frame, start_frame + 1, end_frame - 1, end_frame})
        for node_path in node_paths:
            for axis in "XYZ":
                attribute = f"{node_path}.rotate{axis}"
                if (cmds.getAttr(attribute, lock=True)
                        or not cmds.getAttr(attribute, settable=True)
                        and not cmds.listConnections(attribute, source=True, destination=False, type="animCurve")):
                    continue
                for frame in guards:
                    if cmds.keyframe(attribute, query=True, keyframeCount=True):
                        cmds.setKeyframe(attribute, time=(frame, frame), insert=True)
                    else:
                        cmds.setKeyframe(attribute, time=(frame, frame),
                                         value=cmds.getAttr(attribute, time=frame))

    def key_local_transforms(self, node_path, frames, local_matrices, channels=("rotate",)):
        """Keys a node's rotate and/or translate channels from local matrices.

        Joint orient and rotate axis are taken out of the rotation, the node's rotate order is
        kept, and each Euler solution is the one closest to the previous frame (no flips). Scale
        is ignored. Channels driven by something other than keys are skipped with a warning.

        Args:
            node_path (str): Node path.
            frames (list): Whole frame numbers.
            local_matrices (list): Flat 16-value local matrices, one per frame.
            channels (tuple): "rotate" and/or "translate".

        Returns:
            dict: {"keys": int, "warnings": list}.
        """
        import math

        import maya.api.OpenMaya as om2

        cmds = get_maya_cmds()
        warnings = []
        writable = {}
        for channel in channels:
            for axis in "XYZ":
                attribute = f"{node_path}.{channel}{axis}"
                if cmds.getAttr(attribute, lock=True) or not cmds.getAttr(attribute, settable=True) and \
                        not cmds.listConnections(attribute, source=True, destination=False, type="animCurve"):
                    warnings.append(f"Skipped {attribute}: it is locked or driven by a connection.")
                    continue
                writable[attribute] = (channel, "XYZ".index(axis))
        if not writable:
            return {"keys": 0, "warnings": warnings}
        rotate_order = int(cmds.getAttr(f"{node_path}.rotateOrder"))
        rotate_axis = om2.MEulerRotation(*[math.radians(value) for value in cmds.getAttr(f"{node_path}.rotateAxis")[0]])
        joint_orient = om2.MMatrix()
        if cmds.nodeType(node_path) == "joint":
            orient_values = cmds.getAttr(f"{node_path}.jointOrient")[0]
            joint_orient = om2.MEulerRotation(*[math.radians(value) for value in orient_values]).asMatrix()
        rotate_axis_inverse = rotate_axis.asMatrix().inverse()
        joint_orient_inverse = joint_orient.inverse()
        start_values = cmds.getAttr(f"{node_path}.rotate", time=frames[0])[0] if frames else (0.0, 0.0, 0.0)
        previous = om2.MEulerRotation(*[math.radians(value) for value in start_values], order=rotate_order)
        key_count = 0
        for frame, local_matrix in zip(frames, local_matrices):
            transform = om2.MTransformationMatrix(om2.MMatrix([float(value) for value in local_matrix]))
            rotation_matrix = rotate_axis_inverse * transform.rotation(asQuaternion=True).asMatrix() * \
                joint_orient_inverse
            euler = om2.MTransformationMatrix(rotation_matrix).rotation().reorder(rotate_order)
            euler = euler.closestSolution(previous)
            previous = euler
            values = {
                "rotate": [math.degrees(euler.x), math.degrees(euler.y), math.degrees(euler.z)],
                "translate": [float(local_matrix[12]), float(local_matrix[13]), float(local_matrix[14])],
            }
            for attribute, (channel, axis_index) in writable.items():
                cmds.setKeyframe(attribute, time=(frame, frame), value=values[channel][axis_index])
                key_count += 1
        return {"keys": key_count, "warnings": warnings}

    def get_channel_values(self, node_path, channel, start_frame, end_frame):
        """Reads a node's local channel values per frame.

        Args:
            node_path (str): Node path.
            channel (str): "translate", "rotate" (degrees), or "scale".
            start_frame (int): First frame.
            end_frame (int): Last frame.

        Returns:
            list: (x, y, z) per frame; values may be NaN or infinite.
        """
        cmds = get_maya_cmds()
        return [tuple(cmds.getAttr(f"{node_path}.{channel}", time=frame)[0])
                for frame in range(int(start_frame), int(end_frame) + 1)]

    def get_channel_driver(self, attribute):
        """Gets the plug that drives an attribute when it is not an animation curve.

        Args:
            attribute (str): Attribute such as "node.scaleX".

        Returns:
            tuple: (source plug, destination plug), or (None, None) when keyed or free.
        """
        cmds = get_maya_cmds()
        for plug in (attribute, attribute[:-1]):
            sources = cmds.listConnections(plug, source=True, destination=False, plugs=True,
                                           skipConversionNodes=True) or []
            if not sources:
                continue
            source_node = sources[0].split(".")[0]
            if cmds.nodeType(source_node).startswith("animCurve"):
                return None, None
            real_sources = cmds.listConnections(plug, source=True, destination=False, plugs=True) or sources
            return real_sources[0], plug
        return None, None

    def key_channel_values(self, node_path, channel, frames, values, replace_driver=False):
        """Keys a node's local channel values on the given frames.

        Args:
            node_path (str): Node path.
            channel (str): "translate", "rotate" (degrees), or "scale".
            frames (list): Whole frame numbers.
            values (list): (x, y, z) per frame.
            replace_driver (bool): Bake a driven channel over the playback range into keys and
                disconnect its driver before keying. Otherwise driven channels are skipped.

        Returns:
            dict: {"keys": int, "warnings": list}.
        """
        import math

        cmds = get_maya_cmds()
        warnings = []
        attributes = [f"{node_path}.{channel}{axis}" for axis in "XYZ"]
        drivers = {}
        for attribute in attributes:
            source, destination = self.get_channel_driver(attribute)
            if source:
                drivers[destination] = source
        if drivers and not replace_driver:
            warnings.append(f"Skipped {node_path}.{channel}: driven by {', '.join(sorted(set(drivers.values())))}.")
            return {"keys": 0, "warnings": warnings}
        if drivers:
            start_frame, end_frame = (int(round(value)) for value in self.get_time_range("playback"))
            baked = self.get_channel_values(node_path, channel, start_frame, end_frame)
            for destination, source in drivers.items():
                cmds.disconnectAttr(source, destination)
            driver_names = ", ".join(sorted(set(drivers.values())))
            warnings.append(f"Replaced the driver of {node_path}.{channel} ({driver_names}) with keys.")
            for axis_index, attribute in enumerate(attributes):
                for frame, frame_values in zip(range(start_frame, end_frame + 1), baked):
                    if math.isfinite(frame_values[axis_index]):
                        cmds.setKeyframe(attribute, time=(frame, frame), value=frame_values[axis_index])
        key_count = 0
        for axis_index, attribute in enumerate(attributes):
            if cmds.getAttr(attribute, lock=True):
                warnings.append(f"Skipped {attribute}: it is locked.")
                continue
            for frame, frame_values in zip(frames, values):
                cmds.setKeyframe(attribute, time=(frame, frame), value=float(frame_values[axis_index]))
                key_count += 1
        return {"keys": key_count, "warnings": warnings}

    # ------------------------------------------------ Score Storage ------------------------------------------
    def find_score_holder(self, target_mode, node_name, roles=None, create=True):
        """Resolves (and optionally creates) the node that stores the score.

        Args:
            target_mode (str): "dedicated_node", "role", or "named_node".
            node_name (str): Network node name, role key, or node name depending on the mode.
            roles (dict, optional): Resolved role to node path mapping (role mode).
            create (bool): Create the dedicated network node when missing.

        Returns:
            str or None: Node name, or None when it does not exist and was not created.

        Raises:
            ValueError: If the target cannot be used.
        """
        cmds = get_maya_cmds()
        if target_mode == "role":
            role_path = (roles or {}).get(node_name)
            if not role_path or not cmds.objExists(role_path):
                raise ValueError(f'Score target role "{node_name}" was not resolved in this scene.')
            return role_path
        if target_mode == "named_node":
            matches = cmds.ls(node_name, long=True) or []
            if not matches:
                raise ValueError(f'Score target node "{node_name}" does not exist.')
            if len(matches) > 1:
                raise ValueError(f'Score target name "{node_name}" matches {len(matches)} nodes. Use a unique name.')
            return matches[0]
        if cmds.objExists(node_name):
            if cmds.nodeType(node_name) != SCORE_NODE_TYPE:
                raise ValueError(f'Score node "{node_name}" exists but is a {cmds.nodeType(node_name)} node.')
            return node_name
        if not create:
            return None
        return cmds.createNode(SCORE_NODE_TYPE, name=node_name, skipSelect=True)

    def ensure_attribute(self, node, attribute_name, is_string):
        """Adds an integer (0-100) or string attribute when missing.

        Args:
            node (str): Node name.
            attribute_name (str): Attribute name.
            is_string (bool): Create a string attribute instead of an integer.

        Raises:
            ValueError: If the attribute is locked.
        """
        cmds = get_maya_cmds()
        if not cmds.attributeQuery(attribute_name, node=node, exists=True):
            if is_string:
                cmds.addAttr(node, longName=attribute_name, dataType="string")
            else:
                cmds.addAttr(node, longName=attribute_name, attributeType="long", minValue=0, maxValue=100)
            cmds.setAttr(f"{node}.{attribute_name}", channelBox=False)
        if cmds.getAttr(f"{node}.{attribute_name}", lock=True):
            raise ValueError(f'Attribute "{node}.{attribute_name}" is locked.')

    def read_score_value(self, holder, attribute_name):
        """Reads an integer score attribute.

        Args:
            holder (str): Node name.
            attribute_name (str): Attribute name.

        Returns:
            int or None: Stored score, or None when missing.
        """
        cmds = get_maya_cmds()
        if not holder or not cmds.attributeQuery(attribute_name, node=holder, exists=True):
            return None
        return int(cmds.getAttr(f"{holder}.{attribute_name}"))

    def write_score_values(self, holder, score_attribute, score, report_attribute="", report_text=""):
        """Writes the score attribute and optionally the report attribute.

        Args:
            holder (str): Node name.
            score_attribute (str): Integer attribute name.
            score (int): Score 0-100.
            report_attribute (str, optional): String attribute name; empty skips the report.
            report_text (str, optional): Compact report JSON.

        Raises:
            ValueError: If an attribute is locked.
        """
        cmds = get_maya_cmds()
        self.ensure_attribute(holder, score_attribute, is_string=False)
        cmds.setAttr(f"{holder}.{score_attribute}", int(score))
        if report_attribute:
            self.ensure_attribute(holder, report_attribute, is_string=True)
            cmds.setAttr(f"{holder}.{report_attribute}", report_text, type="string")

    # ------------------------------------------------ Optional Dependencies ------------------------------------
    def get_python_executable(self):
        """Gets mayapy (next to maya.exe when running inside the Maya GUI).

        Returns:
            str: Python executable path.
        """
        import sys

        executable = sys.executable
        if os.path.basename(executable).lower().startswith("maya") and "mayapy" not in executable.lower():
            candidate = os.path.join(os.path.dirname(executable), "mayapy.exe" if os.name == "nt" else "mayapy")
            if os.path.isfile(candidate):
                return candidate
        return executable
