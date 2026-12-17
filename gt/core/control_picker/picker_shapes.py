"""
Control Picker Shapes

Shape library helpers. Picker shapes are stored as regular Maya curve files (``.crv``) drawn flat on the
authoring plane (top view by default), so they can be created, edited and reused with Maya's own curve tools
and with the gt-tools curve library (the Package Library).

This module never imports Maya or Qt.
"""

import os

from gt.core.control_picker import picker_constants as constants
from gt.core.control_picker import picker_geometry
from gt.core.control_picker import picker_serialization


def get_curve_library_dir():
    """Gets the gt-tools curve library folder.

    Returns:
        str: Folder path ("" when unavailable).
    """
    package_core_dir = os.path.dirname(constants.PACKAGE_DIR)
    curves_dir = os.path.join(package_core_dir, "data", "curves")
    return curves_dir if os.path.isdir(curves_dir) else ""


def list_shape_files(folders):
    """Lists ``.crv`` files in folders, skipping private files (names starting with "_").

    Args:
        folders (list): Folders to scan (missing folders are ignored).

    Returns:
        list: Dictionaries {"name": str, "path": str, "folder": str}, sorted by name per folder.
    """
    shape_files = []
    for folder in folders or []:
        if not folder or not os.path.isdir(folder):
            continue
        for file_name in sorted(os.listdir(folder), key=str.lower):
            if not file_name.lower().endswith(constants.SHAPE_EXTENSION) or file_name.startswith("_"):
                continue
            shape_files.append(
                {
                    "name": os.path.splitext(file_name)[0],
                    "path": os.path.join(folder, file_name),
                    "folder": folder,
                }
            )
    return shape_files


def load_shape_file(file_path, plane=constants.PLANE_TOP, detect_plane=True):
    """Reads a ``.crv`` file as a picker shape.

    Args:
        file_path (str): Curve file path.
        plane (str, optional): Authoring plane used to flatten the curve.
        detect_plane (bool, optional): Uses the plane that faces the curve when the authoring plane would only
            show it as a line (library curves drawn in another view).

    Returns:
        dict: {"name", "subpaths" (normalized), "width", "height", "dropped" (largest discarded value),
            "plane" (plane used)}.

    Raises:
        ValueError: If the file contains no usable curve.
    """
    curve_data = picker_serialization.read_json_file(file_path)
    name = os.path.splitext(os.path.basename(file_path))[0]
    return build_shape_from_curve_data(curve_data, plane=plane, name=name, detect_plane=detect_plane)


def build_shape_from_curve_data(curve_data, plane=constants.PLANE_TOP, name="", detect_plane=False):
    """Converts ``.crv`` data into a normalized picker shape.

    Args:
        curve_data (dict): Curve data with a "shapes" list.
        plane (str, optional): Authoring plane.
        name (str, optional): Shape name.
        detect_plane (bool, optional): Picks the plane that faces the curve (see
            picker_geometry.pick_projection_plane) instead of always using the authoring plane.

    Returns:
        dict: {"name", "subpaths", "width", "height", "dropped", "plane"}.

    Raises:
        ValueError: If the data contains no usable curve.
    """
    if detect_plane:
        plane = picker_geometry.pick_projection_plane(curve_data, preferred_plane=plane)
    subpaths, dropped_value = picker_geometry.curve_data_to_subpaths(curve_data, plane=plane)
    normalized_subpaths, width, height, _ = picker_geometry.normalize_subpaths(subpaths)
    if not normalized_subpaths:
        raise ValueError(f'"{name or "Curve"}" does not contain a usable curve.')
    return {
        "name": name or curve_data.get("name", ""),
        "subpaths": normalized_subpaths,
        "width": width,
        "height": height,
        "dropped": dropped_value,
        "plane": plane,
    }


def build_shape_from_subpaths(subpaths, name=""):
    """Normalizes captured canvas subpaths into a picker shape.

    Args:
        subpaths (list): Canvas subpaths (any scale).
        name (str, optional): Shape name.

    Returns:
        dict: {"name", "subpaths", "width", "height", "dropped"}.
    """
    normalized_subpaths, width, height, _ = picker_geometry.normalize_subpaths(subpaths)
    return {"name": name, "subpaths": normalized_subpaths, "width": width, "height": height, "dropped": 0.0}


def canvas_point_to_plane(point, plane=constants.PLANE_TOP):
    """Converts a canvas point back to a 3D point on an authoring plane (inverse of flattening).

    Args:
        point (list): Canvas point [x, y].
        plane (str, optional): Authoring plane.

    Returns:
        list: 3D point [x, y, z].
    """
    canvas_x, canvas_y = float(point[0]), float(point[1])
    if plane == constants.PLANE_FRONT:
        return [canvas_x, -canvas_y, 0.0]
    if plane == constants.PLANE_SIDE:
        return [0.0, -canvas_y, -canvas_x]
    return [canvas_x, 0.0, canvas_y]


def subpaths_to_curve_data(subpaths, name, width=2.0, height=2.0, plane=constants.PLANE_TOP):
    """Converts normalized subpaths to ``.crv`` data (closed degree-1 curves on the authoring plane).

    Args:
        subpaths (list): Normalized subpaths.
        name (str): Curve name.
        width (float, optional): Width in scene units.
        height (float, optional): Height in scene units.
        plane (str, optional): Authoring plane.

    Returns:
        dict: ``.crv`` compatible data.
    """
    shapes = []
    for index, subpath in enumerate(subpaths or []):
        if len(subpath) < 2:
            continue
        scaled_points = [[point[0] * width, point[1] * height] for point in subpath]
        points_3d = [[round(value, 4) for value in canvas_point_to_plane(point, plane)] for point in scaled_points]
        points_3d.append(list(points_3d[0]))
        shapes.append(
            {
                "name": f"{name}Shape{index + 1 if index else ''}",
                "points": points_3d,
                "degree": 1,
                "knot": None,
                "periodic": 0,
                "is_bezier": False,
            }
        )
    projection_axis = {constants.PLANE_TOP: "y", constants.PLANE_FRONT: "z", constants.PLANE_SIDE: "x"}.get(plane, "y")
    return {
        "name": name,
        "transform": None,
        "shapes": shapes,
        "metadata": {"projectionAxis": projection_axis, "projectionScale": 5.0, "projectionFit": True},
    }


def save_shape_file(file_path, subpaths, width=2.0, height=2.0, plane=constants.PLANE_TOP):
    """Writes normalized subpaths to a ``.crv`` file.

    Args:
        file_path (str): Destination path (".crv" is appended when missing).
        subpaths (list): Normalized subpaths.
        width (float, optional): Width in scene units.
        height (float, optional): Height in scene units.
        plane (str, optional): Authoring plane.

    Returns:
        str: Written file path.
    """
    if not str(file_path).lower().endswith(constants.SHAPE_EXTENSION):
        file_path = f"{file_path}{constants.SHAPE_EXTENSION}"
    name = os.path.splitext(os.path.basename(file_path))[0]
    picker_serialization.write_json_file(file_path, subpaths_to_curve_data(subpaths, name, width, height, plane))
    return file_path


def build_shape_dict(shape_info, source=""):
    """Builds the element "shape" section for a custom path shape.

    Args:
        shape_info (dict): Shape data from ``load_shape_file`` or ``build_shape_from_subpaths``.
        source (str, optional): Library name the shape came from.

    Returns:
        dict: Element shape data.
    """
    return {
        "type": constants.SHAPE_PATH,
        "radius": constants.DEFAULT_CORNER_RADIUS,
        "source": source or shape_info.get("name", ""),
        "subpaths": shape_info.get("subpaths") or [],
    }


def get_fitted_size(shape_info, longest_side):
    """Gets an element size that keeps the shape proportions.

    Args:
        shape_info (dict): Shape data with "width" and "height".
        longest_side (float): Size of the longest side.

    Returns:
        tuple: (width, height).
    """
    width = float(shape_info.get("width") or 0.0)
    height = float(shape_info.get("height") or 0.0)
    if width <= 0 and height <= 0:
        return longest_side, longest_side
    largest_value = max(width, height)
    fitted_width = max(constants.MINIMUM_ELEMENT_SIZE, longest_side * width / largest_value)
    fitted_height = max(constants.MINIMUM_ELEMENT_SIZE, longest_side * height / largest_value)
    return fitted_width, fitted_height
