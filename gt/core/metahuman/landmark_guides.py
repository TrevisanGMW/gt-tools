"""
MetaHuman Landmark Guides - Renders small pictures that show where each landmark goes.

The pictures are drawn from the package's own MetaHuman head (read from its DNA), so nothing from Epic is shipped
with gt-tools. A simple flat-shaded software render (numpy + QPainter) draws the head once per view (front, left,
right). Each landmark picture is that view with a marker on the landmark. Pictures are cached in the package's
"guides" folder.

Needs Qt (a running QApplication) and numpy. No Maya scene access.
"""

from gt.core.metahuman import landmarks
import gt.ui.qt_import as ui_qt
import logging
import numpy
import json
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

IMAGE_SIZE = 260
IMAGE_MARGIN = 14
CROP_HEIGHT = 34.0  # Only the top of the head mesh (cm) is framed, so the face fills the picture.
GUIDES_VERSION = 1
INFO_FILE = "guides_info.json"
VIEW_FRONT = "front"
VIEW_LEFT = "left"
VIEW_RIGHT = "right"
# View: (horizontal axis vector, depth axis vector). Depth points from the head toward the camera.
VIEW_AXES = {
    VIEW_FRONT: ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    VIEW_LEFT: ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0)),
    VIEW_RIGHT: ((0.0, 0.0, 1.0), (-1.0, 0.0, 0.0)),
}
BACKGROUND_COLOR = (34, 34, 34)
SKIN_DARK = numpy.array([70.0, 70.0, 78.0])
SKIN_LIGHT = numpy.array([200.0, 200.0, 208.0])
MARKER_COLOR = (255, 140, 40)
MARKER_RING_RADIUS = 11
MARKER_DOT_RADIUS = 4
SIDE_VIEW_KEYS = ("ear", "jaw_corner", "temple")
CENTER_SIDE_VIEW_KEYS = ("under_chin", "adams_apple", "neck_back")


def get_qt_enum(owner, scope_name, member_name):
    """Gets a Qt enum member in a PySide2 and PySide6 compatible way.

    Args:
        owner (object): Class that holds the enum. e.g. QtGui.QImage.
        scope_name (str): Enum scope used by PySide6. e.g. "Format".
        member_name (str): Member name. e.g. "Format_RGB32".

    Returns:
        object: Enum member.
    """
    scope = getattr(owner, scope_name, None)
    if scope is not None and hasattr(scope, member_name):
        return getattr(scope, member_name)
    return getattr(owner, member_name)


def get_guide_view(landmark_key):
    """Gets the view that shows a landmark best.

    Args:
        landmark_key (str): Landmark key. e.g. "l_ear".

    Returns:
        str: VIEW_FRONT, VIEW_LEFT or VIEW_RIGHT.
    """
    if landmark_key in CENTER_SIDE_VIEW_KEYS:
        return VIEW_LEFT
    for suffix in SIDE_VIEW_KEYS:
        if landmark_key == f"l_{suffix}":
            return VIEW_LEFT
        if landmark_key == f"r_{suffix}":
            return VIEW_RIGHT
    return VIEW_FRONT


def triangulate(polygon_counts, polygon_vertices):
    """Triangulates polygons with fans.

    Args:
        polygon_counts (list): Vertex count per polygon.
        polygon_vertices (list): Vertex indices of every polygon, in order.

    Returns:
        numpy.ndarray: Triangles (M, 3) of vertex indices.
    """
    triangles = []
    offset = 0
    for count in polygon_counts:
        polygon = polygon_vertices[offset:offset + count]
        for corner in range(1, count - 1):
            triangles.append((polygon[0], polygon[corner], polygon[corner + 1]))
        offset += count
    return numpy.asarray(triangles, dtype=numpy.int64).reshape(-1, 3)


def build_projection(points, view, size=IMAGE_SIZE, margin=IMAGE_MARGIN):
    """Builds an orthographic projection that fits the top of the points (the head) in a square image.

    Args:
        points (numpy.ndarray): Points (N, 3).
        view (str): View name.
        size (int, optional): Image size in pixels.
        margin (int, optional): Border in pixels.

    Returns:
        dict: Projection with "view", "size", "scale", "center_u", "center_v".
    """
    horizontal_axis, _ = VIEW_AXES[view]
    framed_points = points[points[:, 1] >= points[:, 1].max() - CROP_HEIGHT]
    if not len(framed_points):
        framed_points = points
    horizontal = framed_points @ numpy.asarray(horizontal_axis)
    vertical = framed_points[:, 1]
    extent = max(horizontal.max() - horizontal.min(), vertical.max() - vertical.min()) or 1.0
    return {
        "view": view,
        "size": size,
        "scale": float((size - 2 * margin) / extent),
        "center_u": float((horizontal.max() + horizontal.min()) / 2.0),
        "center_v": float((vertical.max() + vertical.min()) / 2.0),
    }


def project_points(points, projection):
    """Projects 3D points to image pixels.

    Args:
        points (numpy.ndarray): Points (N, 3).
        projection (dict): Result of build_projection.

    Returns:
        numpy.ndarray: Pixel coordinates (N, 2).
    """
    horizontal_axis, _ = VIEW_AXES[projection["view"]]
    points = numpy.asarray(points, dtype=float).reshape(-1, 3)
    horizontal = points @ numpy.asarray(horizontal_axis)
    half_size = projection["size"] / 2.0
    pixel_u = half_size + (horizontal - projection["center_u"]) * projection["scale"]
    pixel_v = half_size - (points[:, 1] - projection["center_v"]) * projection["scale"]
    return numpy.stack([pixel_u, pixel_v], axis=1)


def compute_triangle_shading(points, triangles, view):
    """Computes visible triangles, their draw order and gray levels.

    Args:
        points (numpy.ndarray): Points (N, 3).
        triangles (numpy.ndarray): Triangles (M, 3).
        view (str): View name.

    Returns:
        tuple: (numpy.ndarray, numpy.ndarray) Visible triangle indices sorted back to front, and their colors (K, 3).
    """
    _, depth_axis = VIEW_AXES[view]
    depth_axis = numpy.asarray(depth_axis)
    corner_a = points[triangles[:, 0]]
    corner_b = points[triangles[:, 1]]
    corner_c = points[triangles[:, 2]]
    normals = numpy.cross(corner_b - corner_a, corner_c - corner_a)
    lengths = numpy.linalg.norm(normals, axis=1)
    lengths[lengths == 0] = 1.0
    normals /= lengths[:, None]
    facing = normals @ depth_axis
    visible = numpy.nonzero(facing > 0.0)[0]
    light_direction = depth_axis + numpy.array([0.0, 0.6, 0.0])
    light_direction /= numpy.linalg.norm(light_direction)
    brightness = numpy.clip(normals[visible] @ light_direction, 0.0, 1.0) ** 0.8
    depth = ((corner_a + corner_b + corner_c)[visible] / 3.0) @ depth_axis
    order = numpy.argsort(depth)
    colors = SKIN_DARK + (SKIN_LIGHT - SKIN_DARK) * brightness[:, None]
    return visible[order], colors[order]


def render_view(points, triangles, view, size=IMAGE_SIZE):
    """Renders a flat-shaded view of a mesh.

    Args:
        points (numpy.ndarray): Points (N, 3).
        triangles (numpy.ndarray): Triangles (M, 3).
        view (str): View name.
        size (int, optional): Image size in pixels.

    Returns:
        tuple: (QImage, dict) Image and projection.
    """
    projection = build_projection(points, view, size)
    pixels = project_points(points, projection)
    ordered_triangles, colors = compute_triangle_shading(points, triangles, view)
    image = ui_qt.QtGui.QImage(size, size, get_qt_enum(ui_qt.QtGui.QImage, "Format", "Format_RGB32"))
    image.fill(ui_qt.QtGui.QColor(*BACKGROUND_COLOR))
    painter = ui_qt.QtGui.QPainter(image)
    painter.setRenderHint(get_qt_enum(ui_qt.QtGui.QPainter, "RenderHint", "Antialiasing"), False)
    no_pen = ui_qt.QtGui.QPen(get_qt_enum(ui_qt.QtCore.Qt, "PenStyle", "NoPen"))
    painter.setPen(no_pen)
    point_type = ui_qt.QtCore.QPointF
    for triangle_index, color in zip(ordered_triangles, colors):
        corners = pixels[triangles[triangle_index]]
        painter.setBrush(ui_qt.QtGui.QColor(int(color[0]), int(color[1]), int(color[2])))
        painter.drawPolygon([point_type(float(corner[0]), float(corner[1])) for corner in corners])
    painter.end()
    return image, projection


def draw_marker(image, pixel_position):
    """Draws the landmark marker on an image copy.

    Args:
        image (QImage): Base image.
        pixel_position (tuple): (u, v) pixel position.

    Returns:
        QImage: New image with the marker.
    """
    marked_image = image.copy()
    painter = ui_qt.QtGui.QPainter(marked_image)
    painter.setRenderHint(get_qt_enum(ui_qt.QtGui.QPainter, "RenderHint", "Antialiasing"), True)
    center = ui_qt.QtCore.QPointF(float(pixel_position[0]), float(pixel_position[1]))
    painter.setPen(ui_qt.QtGui.QPen(ui_qt.QtGui.QColor(20, 20, 20), 5))
    painter.setBrush(get_qt_enum(ui_qt.QtCore.Qt, "BrushStyle", "NoBrush"))
    painter.drawEllipse(center, MARKER_RING_RADIUS, MARKER_RING_RADIUS)
    painter.setPen(ui_qt.QtGui.QPen(ui_qt.QtGui.QColor(*MARKER_COLOR), 2.5))
    painter.drawEllipse(center, MARKER_RING_RADIUS, MARKER_RING_RADIUS)
    painter.setPen(ui_qt.QtGui.QPen(get_qt_enum(ui_qt.QtCore.Qt, "PenStyle", "NoPen")))
    painter.setBrush(ui_qt.QtGui.QColor(*MARKER_COLOR))
    painter.drawEllipse(center, MARKER_DOT_RADIUS, MARKER_DOT_RADIUS)
    painter.end()
    return marked_image


def get_guide_image_path(guides_dir, landmark_key):
    """Gets the cached picture of a landmark.

    Args:
        guides_dir (str): Guides folder.
        landmark_key (str): Landmark key.

    Returns:
        str: Image path, or an empty string when it doesn't exist yet.
    """
    image_path = os.path.join(guides_dir or "", f"{landmark_key}.png")
    return image_path if os.path.isfile(image_path) else ""


def are_guides_current(guides_dir, source_dna):
    """Checks if the cached pictures were made from this DNA with the current renderer.

    Args:
        guides_dir (str): Guides folder.
        source_dna (str): DNA the pictures should come from.

    Returns:
        bool: True when every landmark picture exists and matches.
    """
    info_path = os.path.join(guides_dir or "", INFO_FILE)
    if not os.path.isfile(info_path):
        return False
    try:
        with open(info_path, "r", encoding="utf-8") as info_file:
            info = json.load(info_file)
    except (OSError, ValueError):
        return False
    if info.get("version") != GUIDES_VERSION or info.get("source_dna_mtime") != _get_mtime(source_dna):
        return False
    return all(get_guide_image_path(guides_dir, key) for key in landmarks.get_landmark_keys())


def _get_mtime(file_path):
    """Gets a file's modification time rounded to seconds.

    Args:
        file_path (str): File path.

    Returns:
        int: Modification time, or 0 when missing.
    """
    try:
        return int(os.path.getmtime(file_path))
    except OSError:
        return 0


def build_guide_images(guides_dir, head_points, triangles, landmark_positions, source_dna=""):
    """Renders one picture per landmark into the guides folder.

    Args:
        guides_dir (str): Output folder (created when missing).
        head_points (numpy.ndarray): Head mesh points (N, 3).
        triangles (numpy.ndarray): Head mesh triangles (M, 3).
        landmark_positions (dict): Landmark key to position [x, y, z].
        source_dna (str, optional): DNA the head came from (recorded to detect outdated pictures).

    Returns:
        dict: Landmark key to image path.
    """
    os.makedirs(guides_dir, exist_ok=True)
    head_points = numpy.asarray(head_points, dtype=float)
    base_views = {}
    image_paths = {}
    for key, position in landmark_positions.items():
        view = get_guide_view(key)
        if view not in base_views:
            base_views[view] = render_view(head_points, triangles, view)
        base_image, projection = base_views[view]
        pixel_position = project_points([position], projection)[0]
        image_path = os.path.join(guides_dir, f"{key}.png")
        draw_marker(base_image, pixel_position).save(image_path)
        image_paths[key] = image_path
    with open(os.path.join(guides_dir, INFO_FILE), "w", encoding="utf-8") as info_file:
        json.dump({"version": GUIDES_VERSION, "source_dna_mtime": _get_mtime(source_dna)}, info_file, indent=4)
    return image_paths
