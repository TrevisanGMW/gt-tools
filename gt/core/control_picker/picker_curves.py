"""
Control Picker Curves

Maya runtime helpers that turn NURBS curves into picker shapes and back, and that project rig controls
through a camera to lay out buttons. Users author shapes with Maya's own curve tools; this module only
reads and writes them.

Maya is imported lazily; every function needs a running Maya session.
"""

import logging

from gt.core.control_picker import picker_constants as constants
from gt.core.control_picker import picker_geometry
from gt.core.control_picker import picker_shapes

logger = logging.getLogger(__name__)

TEMP_CURVE_GROUP = "controlPicker_shapeEdit_grp"


def get_cmds():
    """Gets maya.cmds lazily.

    Returns:
        module: maya.cmds.
    """
    import maya.cmds as cmds

    return cmds


def get_curve_shapes(node):
    """Gets the NURBS curve shapes under a transform (or the node itself when it is a shape).

    Args:
        node (str): Transform or curve shape.

    Returns:
        list: Curve shape names (long names).
    """
    cmds = get_cmds()
    if not cmds.objExists(node):
        return []
    if cmds.nodeType(node) == "nurbsCurve":
        return cmds.ls(node, long=True) or []
    shapes = cmds.listRelatives(node, shapes=True, fullPath=True, noIntermediate=True) or []
    return [shape for shape in shapes if cmds.nodeType(shape) == "nurbsCurve"]


def sample_curve_shape(shape, samples_per_span=constants.CURVE_SAMPLES_PER_SPAN, world_space=True):
    """Samples a NURBS curve shape into 3D points with OpenMaya (handles every degree and form).

    Args:
        shape (str): nurbsCurve shape name.
        samples_per_span (int, optional): Samples generated per span.
        world_space (bool, optional): Samples in world space when True, object space otherwise.

    Returns:
        list: Points as [x, y, z].
    """
    import maya.api.OpenMaya as om

    selection_list = om.MSelectionList()
    selection_list.add(shape)
    dag_path = selection_list.getDagPath(0)
    curve_function = om.MFnNurbsCurve(dag_path)
    space = om.MSpace.kWorld if world_space else om.MSpace.kObject
    if curve_function.degree == 1:
        return [[point.x, point.y, point.z] for point in curve_function.cvPositions(space)]
    start_parameter, end_parameter = curve_function.knotDomain
    sample_count = max(8, curve_function.numSpans * samples_per_span)
    points = []
    for sample_index in range(sample_count + 1):
        parameter = start_parameter + (end_parameter - start_parameter) * sample_index / float(sample_count)
        point = curve_function.getPointAtParam(parameter, space)
        points.append([point.x, point.y, point.z])
    return points


def capture_curve(node, plane=constants.PLANE_TOP, world_space=True):
    """Captures a curve transform as flattened canvas subpaths.

    Args:
        node (str): Curve transform (all of its curve shapes are used).
        plane (str, optional): Authoring plane.
        world_space (bool, optional): Uses world-space positions when True.

    Returns:
        tuple: (canvas subpaths, largest discarded coordinate).

    Raises:
        ValueError: If the node has no NURBS curve shapes.
    """
    shapes = get_curve_shapes(node)
    if not shapes:
        raise ValueError(f'"{node}" is not a NURBS curve.')
    subpaths = []
    largest_dropped_value = 0.0
    for shape in shapes:
        points = sample_curve_shape(shape, world_space=world_space)
        if len(points) < 2:
            continue
        largest_dropped_value = max(largest_dropped_value, picker_geometry.get_max_dropped_value(points, plane))
        subpaths.append(picker_geometry.flatten_points(points, plane))
    return subpaths, largest_dropped_value


def capture_selected_curve(plane=constants.PLANE_TOP):
    """Captures the first selected curve as a normalized picker shape.

    Args:
        plane (str, optional): Authoring plane.

    Returns:
        dict: Shape info ({"name", "subpaths", "width", "height", "dropped"}).

    Raises:
        ValueError: If no curve is selected.
    """
    cmds = get_cmds()
    for node in cmds.ls(selection=True, long=True) or []:
        if get_curve_shapes(node):
            subpaths, dropped_value = capture_curve(node, plane=plane)
            shape_info = picker_shapes.build_shape_from_subpaths(subpaths, name=node.split("|")[-1].split(":")[-1])
            shape_info["dropped"] = dropped_value
            shape_info["node"] = node
            return shape_info
    raise ValueError("Select a NURBS curve first. Create or edit it with Maya's curve tools.")


def build_curve(shape_subpaths, width, height, name="pickerShape_crv", plane=constants.PLANE_TOP):
    """Creates a Maya curve from normalized subpaths so it can be edited with Maya's tools.

    The curve is created under a helper group, flat on the authoring plane.

    Args:
        shape_subpaths (list): Normalized subpaths.
        width (float): Width in scene units.
        height (float): Height in scene units.
        name (str, optional): Transform name.
        plane (str, optional): Authoring plane.

    Returns:
        str: Created transform name.
    """
    cmds = get_cmds()
    curve_data = picker_shapes.subpaths_to_curve_data(shape_subpaths, name, width=width, height=height, plane=plane)
    transform = None
    for shape_data in curve_data["shapes"]:
        new_curve = cmds.curve(point=shape_data["points"], degree=1, name=name)
        if transform is None:
            transform = new_curve
            continue
        curve_shape = cmds.listRelatives(new_curve, shapes=True, fullPath=True)[0]
        cmds.parent(curve_shape, transform, relative=True, shape=True)
        cmds.delete(new_curve)
    if transform is None:
        raise ValueError("The shape has no points.")
    if not cmds.objExists(TEMP_CURVE_GROUP):
        cmds.createNode("transform", name=TEMP_CURVE_GROUP, skipSelect=True)
    transform = cmds.parent(transform, TEMP_CURVE_GROUP)[0]
    for index, curve_shape in enumerate(cmds.listRelatives(transform, shapes=True, fullPath=True) or []):
        cmds.rename(curve_shape, f"{transform.split('|')[-1]}Shape{index + 1 if index else ''}")
    cmds.select(transform, replace=True)
    return transform


def get_camera_view_matrix(camera):
    """Gets the inverse world matrix of a camera transform.

    Args:
        camera (str): Camera transform or shape.

    Returns:
        MMatrix: World-to-camera matrix.
    """
    import maya.api.OpenMaya as om

    cmds = get_cmds()
    if cmds.nodeType(camera) == "camera":
        camera = cmds.listRelatives(camera, parent=True, fullPath=True)[0]
    selection_list = om.MSelectionList()
    selection_list.add(camera)
    return selection_list.getDagPath(0).inclusiveMatrixInverse()


def project_point_through_camera(world_point, view_matrix, is_orthographic=True):
    """Projects a world point into 2D camera coordinates (x right, y down).

    Args:
        world_point (list): [x, y, z] world position.
        view_matrix (MMatrix): World-to-camera matrix.
        is_orthographic (bool, optional): Skips perspective division when True.

    Returns:
        list: [x, y] coordinates.
    """
    import maya.api.OpenMaya as om

    camera_point = om.MPoint(world_point[0], world_point[1], world_point[2]) * view_matrix
    if is_orthographic or abs(camera_point.z) < 1e-6:
        return [camera_point.x, -camera_point.y]
    depth = -camera_point.z
    return [camera_point.x / depth, -camera_point.y / depth]


def project_nodes_through_camera(nodes, camera, include_curve_shapes=True):
    """Projects nodes (and optionally their curve shapes) through a camera.

    Args:
        nodes (list): Transform names.
        camera (str): Camera transform or shape (e.g. "front", "persp").
        include_curve_shapes (bool, optional): Also projects each node's curve shapes.

    Returns:
        list: Dictionaries {"node", "position" [x, y], "subpaths" (projected curve subpaths or [])}.
    """
    cmds = get_cmds()
    camera_shape = camera
    if cmds.nodeType(camera) != "camera":
        camera_shapes = cmds.listRelatives(camera, shapes=True, type="camera") or []
        camera_shape = camera_shapes[0] if camera_shapes else camera
    is_orthographic = bool(cmds.getAttr(f"{camera_shape}.orthographic"))
    view_matrix = get_camera_view_matrix(camera)
    projected_items = []
    for node in nodes or []:
        if not cmds.objExists(node):
            continue
        world_position = cmds.xform(node, query=True, worldSpace=True, rotatePivot=True)
        position = project_point_through_camera(world_position, view_matrix, is_orthographic)
        subpaths = []
        if include_curve_shapes:
            for curve_shape in get_curve_shapes(node):
                points = sample_curve_shape(curve_shape, world_space=True)
                projected_points = [
                    project_point_through_camera(point, view_matrix, is_orthographic) for point in points
                ]
                if len(projected_points) >= 2:
                    subpaths.append(projected_points)
        projected_items.append({"node": node, "position": position, "subpaths": subpaths})
    return projected_items


def get_active_viewport_camera():
    """Gets the camera of the active (or first) model panel.

    Returns:
        str: Camera transform name ("persp" when no model panel is found).
    """
    cmds = get_cmds()
    panel = cmds.getPanel(withFocus=True)
    if not panel or cmds.getPanel(typeOf=panel) != "modelPanel":
        model_panels = cmds.getPanel(type="modelPanel") or []
        panel = model_panels[0] if model_panels else ""
    if panel:
        camera = cmds.modelPanel(panel, query=True, camera=True)
        if camera:
            return camera
    return "persp"
