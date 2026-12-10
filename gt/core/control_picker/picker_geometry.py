"""
Control Picker Geometry

Pure 2D helpers used by the control picker: curve flattening, NURBS/Bezier sampling,
path normalization, mirroring, alignment, distribution and snapping.
This module never imports Maya or Qt.

Canvas coordinates use x to the right and y pointing down (Qt convention).
"""

import math

from gt.core.control_picker import picker_constants as constants


# ------------------------------------------------------------------ Flattening
def project_point_to_plane(point, plane=constants.PLANE_TOP):
    """Projects a 3D point to canvas coordinates for an authoring plane.

    The top view keeps X to the right and Z pointing down the screen, matching Maya's top camera.
    The front view keeps X to the right and Y up. The side view keeps -Z to the right and Y up.

    Args:
        point (list): Point as [x, y, z]. Missing values are treated as zero.
        plane (str, optional): Authoring plane key (top, front or side).

    Returns:
        list: Canvas point as [x, y].
    """
    position_x, position_y, position_z = (list(point) + [0.0, 0.0, 0.0])[:3]
    if plane == constants.PLANE_FRONT:
        return [float(position_x), -float(position_y)]
    if plane == constants.PLANE_SIDE:
        return [-float(position_z), -float(position_y)]
    return [float(position_x), float(position_z)]


def get_dropped_value(point, plane=constants.PLANE_TOP):
    """Gets the coordinate that is discarded when flattening a point.

    Args:
        point (list): Point as [x, y, z].
        plane (str, optional): Authoring plane key.

    Returns:
        float: Discarded coordinate value.
    """
    position_x, position_y, position_z = (list(point) + [0.0, 0.0, 0.0])[:3]
    if plane == constants.PLANE_FRONT:
        return float(position_z)
    if plane == constants.PLANE_SIDE:
        return float(position_x)
    return float(position_y)


def get_max_dropped_value(points, plane=constants.PLANE_TOP):
    """Gets the largest absolute discarded coordinate across points.

    Args:
        points (list): Points as [x, y, z].
        plane (str, optional): Authoring plane key.

    Returns:
        float: Largest absolute value that flattening removes. Zero when the curve is already flat.
    """
    largest_value = 0.0
    for point in points or []:
        largest_value = max(largest_value, abs(get_dropped_value(point, plane)))
    return largest_value


def flatten_points(points, plane=constants.PLANE_TOP):
    """Flattens 3D points into canvas points.

    Args:
        points (list): Points as [x, y, z].
        plane (str, optional): Authoring plane key.

    Returns:
        list: Canvas points as [x, y].
    """
    return [project_point_to_plane(point, plane) for point in points or []]


# ------------------------------------------------------------------ Curve sampling
def build_full_knot_vector(knots, cv_count, degree, periodic=False):
    """Builds a standard knot vector from Maya-style knots.

    Maya stores ``cv_count + degree - 1`` knots. Standard B-spline evaluation needs two more,
    one at each end. When knots are missing, a uniform vector is generated.

    Args:
        knots (list or None): Maya knots.
        cv_count (int): Number of control vertices.
        degree (int): Curve degree.
        periodic (bool, optional): Whether the curve is periodic (closed).

    Returns:
        list: Knot vector with ``cv_count + degree + 1`` values.
    """
    expected_count = cv_count + degree - 1
    if not knots or len(knots) != expected_count:
        if periodic:
            knots = [float(index) for index in range(expected_count)]
        else:
            inner_count = max(expected_count - 2 * (degree - 1), 2)
            knots = [0.0] * (degree - 1)
            knots += [float(index) for index in range(inner_count)]
            knots += [float(inner_count - 1)] * (degree - 1)
            knots = knots[:expected_count]
    knots = [float(value) for value in knots]
    if len(knots) >= 2:
        start_knot = knots[0] - (knots[1] - knots[0]) if periodic else knots[0]
        end_knot = knots[-1] + (knots[-1] - knots[-2]) if periodic else knots[-1]
    else:
        start_knot = knots[0] if knots else 0.0
        end_knot = start_knot
    return [start_knot] + knots + [end_knot]


def evaluate_bspline(points, degree, full_knots, parameter):
    """Evaluates a B-spline point with de Boor's algorithm.

    Args:
        points (list): Control points as [x, y] or [x, y, z].
        degree (int): Curve degree.
        full_knots (list): Knot vector with ``len(points) + degree + 1`` values.
        parameter (float): Curve parameter inside the valid domain.

    Returns:
        list: Evaluated point with the same dimension as the control points.
    """
    cv_count = len(points)
    span_index = degree
    for index in range(degree, cv_count):
        if full_knots[index] <= parameter < full_knots[index + 1]:
            span_index = index
            break
    else:
        span_index = cv_count - 1
    dimension = len(points[0])
    control = [list(points[span_index - degree + offset]) for offset in range(degree + 1)]
    for level in range(1, degree + 1):
        for offset in range(degree, level - 1, -1):
            knot_index = span_index - degree + offset
            denominator = full_knots[knot_index + degree + 1 - level] - full_knots[knot_index]
            alpha = 0.0 if denominator == 0 else (parameter - full_knots[knot_index]) / denominator
            control[offset] = [
                (1.0 - alpha) * control[offset - 1][axis] + alpha * control[offset][axis] for axis in range(dimension)
            ]
    return control[degree]


def sample_nurbs_curve(points, degree, knots=None, periodic=False, samples_per_span=constants.CURVE_SAMPLES_PER_SPAN):
    """Samples a NURBS curve (non-rational) into a polyline.

    Args:
        points (list): Control points as [x, y] or [x, y, z].
        degree (int): Curve degree.
        knots (list, optional): Maya-style knots.
        periodic (bool, optional): Whether the curve is periodic (closed).
        samples_per_span (int, optional): Samples generated for each knot span.

    Returns:
        list: Sampled points. Degree-1 curves return their control points.
    """
    points = [list(point) for point in points or []]
    degree = max(1, int(degree or 1))
    if degree == 1 or len(points) <= degree:
        return points
    full_knots = build_full_knot_vector(knots, len(points), degree, periodic=periodic)
    domain_start = full_knots[degree]
    domain_end = full_knots[len(points)]
    unique_knots = []
    for value in full_knots[degree : len(points) + 1]:
        if not unique_knots or value > unique_knots[-1]:
            unique_knots.append(value)
    sampled_points = []
    for span_start, span_end in zip(unique_knots[:-1], unique_knots[1:]):
        for sample_index in range(samples_per_span):
            parameter = span_start + (span_end - span_start) * sample_index / float(samples_per_span)
            sampled_points.append(evaluate_bspline(points, degree, full_knots, parameter))
    end_parameter = domain_end - 1e-9 if domain_end > domain_start else domain_start
    sampled_points.append(evaluate_bspline(points, degree, full_knots, end_parameter))
    return sampled_points


def sample_bezier_curve(points, samples_per_segment=constants.CURVE_SAMPLES_PER_SPAN):
    """Samples a cubic Bezier chain (anchor, tangent, tangent, anchor, ...) into a polyline.

    Args:
        points (list): Bezier control points.
        samples_per_segment (int, optional): Samples per cubic segment.

    Returns:
        list: Sampled points.
    """
    points = [list(point) for point in points or []]
    if len(points) < 4:
        return points
    sampled_points = []
    for segment_start in range(0, len(points) - 3, 3):
        segment = points[segment_start : segment_start + 4]
        for sample_index in range(samples_per_segment):
            parameter = sample_index / float(samples_per_segment)
            inverse = 1.0 - parameter
            weights = [inverse**3, 3 * inverse**2 * parameter, 3 * inverse * parameter**2, parameter**3]
            sampled_points.append(
                [sum(weights[index] * segment[index][axis] for index in range(4)) for axis in range(len(segment[0]))]
            )
    sampled_points.append(points[len(points) - 1 - ((len(points) - 1) % 3)])
    return sampled_points


def curve_shape_to_points(shape_data, samples_per_span=constants.CURVE_SAMPLES_PER_SPAN):
    """Converts one ``.crv`` shape dictionary into a sampled 3D polyline.

    Args:
        shape_data (dict): Shape with "points", "degree", "knot", "periodic" and "is_bezier".
        samples_per_span (int, optional): Samples per knot span.

    Returns:
        list: Sampled 3D points.
    """
    points = shape_data.get("points") or []
    if shape_data.get("is_bezier"):
        return sample_bezier_curve(points, samples_per_segment=samples_per_span)
    return sample_nurbs_curve(
        points,
        degree=shape_data.get("degree") or 1,
        knots=shape_data.get("knot"),
        periodic=bool(shape_data.get("periodic")),
        samples_per_span=samples_per_span,
    )


def get_curve_data_extents(curve_data, samples_per_span=constants.CURVE_SAMPLES_PER_SPAN):
    """Gets the size of a curve along X, Y and Z.

    Args:
        curve_data (dict): Curve dictionary with a "shapes" list (``.crv`` format).
        samples_per_span (int, optional): Samples per knot span.

    Returns:
        list: [size_x, size_y, size_z]. Zeros when the curve has no points.
    """
    all_points = []
    for shape_data in (curve_data or {}).get("shapes") or []:
        all_points.extend(curve_shape_to_points(shape_data, samples_per_span=samples_per_span))
    if not all_points:
        return [0.0, 0.0, 0.0]
    extents = []
    for axis_index in range(3):
        axis_values = [float((list(point) + [0.0, 0.0, 0.0])[axis_index]) for point in all_points]
        extents.append(max(axis_values) - min(axis_values))
    return extents


def pick_projection_plane(curve_data, preferred_plane=constants.PLANE_TOP):
    """Picks the authoring plane that shows a curve best, so curves drawn facing another view are not a line.

    The plane that drops the thinnest axis shows the largest outline. The preferred plane is kept when its
    dropped axis is close to the thinnest one (within ``PLANE_DETECTION_TOLERANCE`` of the largest size).

    Args:
        curve_data (dict): Curve dictionary with a "shapes" list (``.crv`` format).
        preferred_plane (str, optional): Authoring plane chosen by the user.

    Returns:
        str: Plane key (top, front or side).
    """
    extents = get_curve_data_extents(curve_data)
    largest_extent = max(extents)
    if largest_extent <= 0:
        return preferred_plane
    axis_by_plane = {constants.PLANE_SIDE: 0, constants.PLANE_TOP: 1, constants.PLANE_FRONT: 2}
    preferred_axis = axis_by_plane.get(preferred_plane, 1)
    thinnest_extent = min(extents)
    if extents[preferred_axis] - thinnest_extent <= largest_extent * constants.PLANE_DETECTION_TOLERANCE:
        return preferred_plane
    for plane in (constants.PLANE_TOP, constants.PLANE_FRONT, constants.PLANE_SIDE):
        if extents[axis_by_plane[plane]] == thinnest_extent:
            return plane
    return preferred_plane


def curve_data_to_subpaths(curve_data, plane=constants.PLANE_TOP, samples_per_span=constants.CURVE_SAMPLES_PER_SPAN):
    """Converts ``.crv`` curve data into flattened canvas subpaths.

    Args:
        curve_data (dict): Curve dictionary with a "shapes" list (``.crv`` format).
        plane (str, optional): Authoring plane key.
        samples_per_span (int, optional): Samples per knot span.

    Returns:
        tuple: (list of subpaths, float largest discarded coordinate).
    """
    subpaths = []
    largest_dropped_value = 0.0
    for shape_data in (curve_data or {}).get("shapes") or []:
        sampled_points = curve_shape_to_points(shape_data, samples_per_span=samples_per_span)
        if len(sampled_points) < 2:
            continue
        largest_dropped_value = max(largest_dropped_value, get_max_dropped_value(sampled_points, plane))
        subpaths.append(flatten_points(sampled_points, plane))
    return subpaths, largest_dropped_value


# ------------------------------------------------------------------ Path normalization
def get_subpaths_bounds(subpaths):
    """Gets the bounding box of a list of subpaths.

    Args:
        subpaths (list): Lists of [x, y] points.

    Returns:
        tuple or None: (min_x, min_y, max_x, max_y), or None when there are no points.
    """
    all_points = [point for subpath in subpaths or [] for point in subpath]
    if not all_points:
        return None
    x_values = [point[0] for point in all_points]
    y_values = [point[1] for point in all_points]
    return min(x_values), min(y_values), max(x_values), max(y_values)


def clean_subpath(subpath, decimals=constants.PATH_DECIMALS):
    """Rounds points and removes consecutive duplicates and a duplicated closing point.

    Args:
        subpath (list): List of [x, y] points.
        decimals (int, optional): Rounding precision.

    Returns:
        list: Cleaned points.
    """
    cleaned_points = []
    for point in subpath or []:
        rounded_point = [round(float(point[0]), decimals), round(float(point[1]), decimals)]
        if cleaned_points and cleaned_points[-1] == rounded_point:
            continue
        cleaned_points.append(rounded_point)
    if len(cleaned_points) > 2 and cleaned_points[0] == cleaned_points[-1]:
        cleaned_points.pop()
    return cleaned_points


def normalize_subpaths(subpaths):
    """Normalizes subpaths into a unit box centered on the origin.

    Each axis is scaled independently into [-0.5, 0.5]. A flat axis stays at zero.

    Args:
        subpaths (list): Lists of [x, y] points in any scale.

    Returns:
        tuple: (normalized subpaths, width, height, center) where width/height/center describe
            the original bounding box.
    """
    bounds = get_subpaths_bounds(subpaths)
    if not bounds:
        return [], 0.0, 0.0, [0.0, 0.0]
    min_x, min_y, max_x, max_y = bounds
    width = max_x - min_x
    height = max_y - min_y
    center = [(min_x + max_x) / 2.0, (min_y + max_y) / 2.0]
    normalized_subpaths = []
    for subpath in subpaths:
        normalized_points = []
        for point in subpath:
            normalized_x = (point[0] - center[0]) / width if width else 0.0
            normalized_y = (point[1] - center[1]) / height if height else 0.0
            normalized_points.append([normalized_x, normalized_y])
        cleaned_points = clean_subpath(normalized_points)
        if len(cleaned_points) >= 2:
            normalized_subpaths.append(cleaned_points)
    return normalized_subpaths, width, height, center


def scale_subpaths(subpaths, width, height, center_x=0.0, center_y=0.0):
    """Scales normalized subpaths to a size and position.

    Args:
        subpaths (list): Normalized subpaths.
        width (float): Target width.
        height (float): Target height.
        center_x (float, optional): Target center X.
        center_y (float, optional): Target center Y.

    Returns:
        list: Scaled subpaths.
    """
    return [
        [[center_x + point[0] * width, center_y + point[1] * height] for point in subpath] for subpath in subpaths or []
    ]


def mirror_subpaths(subpaths, horizontal=True):
    """Mirrors normalized subpaths around their center.

    Args:
        subpaths (list): Normalized subpaths.
        horizontal (bool, optional): Mirrors left/right when True, top/bottom otherwise.

    Returns:
        list: Mirrored subpaths.
    """
    if horizontal:
        return [[[-point[0], point[1]] for point in subpath] for subpath in subpaths or []]
    return [[[point[0], -point[1]] for point in subpath] for subpath in subpaths or []]


def rotate_subpaths(subpaths, angle_degrees):
    """Rotates normalized subpaths around the origin and re-normalizes them.

    Args:
        subpaths (list): Normalized subpaths.
        angle_degrees (float): Clockwise rotation in degrees (canvas y points down).

    Returns:
        tuple: (normalized subpaths, width ratio, height ratio) where the ratios describe the
            rotated bounding box relative to the original unit box.
    """
    angle = math.radians(angle_degrees)
    cosine = math.cos(angle)
    sine = math.sin(angle)
    rotated_subpaths = [
        [[point[0] * cosine - point[1] * sine, point[0] * sine + point[1] * cosine] for point in subpath]
        for subpath in subpaths or []
    ]
    normalized_subpaths, width, height, _ = normalize_subpaths(rotated_subpaths)
    return normalized_subpaths, width, height


def build_regular_polygon(sides, start_angle_degrees=-90.0):
    """Builds a normalized regular polygon.

    Args:
        sides (int): Number of sides (minimum 3).
        start_angle_degrees (float, optional): Angle of the first vertex.

    Returns:
        list: One normalized subpath.
    """
    sides = max(3, int(sides))
    points = []
    for index in range(sides):
        angle = math.radians(start_angle_degrees + 360.0 * index / sides)
        points.append([math.cos(angle), math.sin(angle)])
    normalized_subpaths, _, _, _ = normalize_subpaths([points])
    return normalized_subpaths[0]


# ------------------------------------------------------------------ Rects / layout
def get_rect(geometry):
    """Gets a rectangle from center-based element geometry.

    Args:
        geometry (dict): Geometry with "x", "y", "width" and "height" (x/y are the center).

    Returns:
        tuple: (left, top, right, bottom).
    """
    half_width = float(geometry.get("width", 0.0)) / 2.0
    half_height = float(geometry.get("height", 0.0)) / 2.0
    center_x = float(geometry.get("x", 0.0))
    center_y = float(geometry.get("y", 0.0))
    return center_x - half_width, center_y - half_height, center_x + half_width, center_y + half_height


def get_union_rect(rects):
    """Gets the rectangle containing every given rectangle.

    Args:
        rects (list): Rectangles as (left, top, right, bottom).

    Returns:
        tuple or None: Union rectangle, or None for an empty list.
    """
    rects = list(rects or [])
    if not rects:
        return None
    return (
        min(rect[0] for rect in rects),
        min(rect[1] for rect in rects),
        max(rect[2] for rect in rects),
        max(rect[3] for rect in rects),
    )


def align_geometries(geometries, mode):
    """Computes aligned centers for several geometries.

    Args:
        geometries (list): Center-based geometry dictionaries.
        mode (str): One of left, hcenter, right, top, vcenter or bottom.

    Returns:
        list: New [x, y] centers, in the same order as the input.
    """
    rects = [get_rect(geometry) for geometry in geometries]
    union_rect = get_union_rect(rects)
    if not union_rect:
        return []
    left, top, right, bottom = union_rect
    new_centers = []
    for geometry, rect in zip(geometries, rects):
        center_x = float(geometry.get("x", 0.0))
        center_y = float(geometry.get("y", 0.0))
        half_width = (rect[2] - rect[0]) / 2.0
        half_height = (rect[3] - rect[1]) / 2.0
        if mode == "left":
            center_x = left + half_width
        elif mode == "right":
            center_x = right - half_width
        elif mode == "hcenter":
            center_x = (left + right) / 2.0
        elif mode == "top":
            center_y = top + half_height
        elif mode == "bottom":
            center_y = bottom - half_height
        elif mode == "vcenter":
            center_y = (top + bottom) / 2.0
        new_centers.append([center_x, center_y])
    return new_centers


def distribute_geometries(geometries, horizontal=True):
    """Computes evenly distributed centers keeping the outermost elements in place.

    Args:
        geometries (list): Center-based geometry dictionaries.
        horizontal (bool, optional): Distributes along X when True, along Y otherwise.

    Returns:
        list: New [x, y] centers, in the same order as the input.
    """
    centers = [[float(geometry.get("x", 0.0)), float(geometry.get("y", 0.0))] for geometry in geometries]
    if len(centers) < 3:
        return centers
    axis = 0 if horizontal else 1
    order = sorted(range(len(centers)), key=lambda index: centers[index][axis])
    first_value = centers[order[0]][axis]
    last_value = centers[order[-1]][axis]
    step = (last_value - first_value) / float(len(order) - 1)
    for position, index in enumerate(order):
        centers[index][axis] = first_value + step * position
    return centers


def mirror_x(value, axis_x=0.0):
    """Mirrors an X coordinate around a vertical axis.

    Args:
        value (float): X coordinate.
        axis_x (float, optional): Mirror axis X.

    Returns:
        float: Mirrored coordinate.
    """
    return 2.0 * float(axis_x) - float(value)


def snap_value(value, step):
    """Snaps a value to the closest multiple of a step.

    Args:
        value (float): Value to snap.
        step (float): Grid step. Values below or equal to zero disable snapping.

    Returns:
        float: Snapped value.
    """
    if not step or step <= 0:
        return float(value)
    return round(float(value) / float(step)) * float(step)


def layout_grid_positions(count, columns, spacing_x, spacing_y, origin=(0.0, 0.0)):
    """Builds centers for a grid layout.

    Args:
        count (int): Number of positions.
        columns (int): Number of columns (minimum 1).
        spacing_x (float): Horizontal distance between centers.
        spacing_y (float): Vertical distance between centers.
        origin (tuple, optional): Center of the first cell.

    Returns:
        list: [x, y] centers.
    """
    columns = max(1, int(columns))
    positions = []
    for index in range(max(0, int(count))):
        row_index, column_index = divmod(index, columns)
        positions.append([origin[0] + column_index * spacing_x, origin[1] + row_index * spacing_y])
    return positions


def fit_points_to_box(points, box_width, box_height, padding=0.0):
    """Uniformly scales 2D points to fit a box centered on the origin.

    Args:
        points (list): [x, y] points.
        box_width (float): Target box width.
        box_height (float): Target box height.
        padding (float, optional): Margin kept inside the box.

    Returns:
        list: Fitted points.
    """
    if not points:
        return []
    min_x = min(point[0] for point in points)
    max_x = max(point[0] for point in points)
    min_y = min(point[1] for point in points)
    max_y = max(point[1] for point in points)
    source_width = max_x - min_x
    source_height = max_y - min_y
    available_width = max(box_width - 2 * padding, 1e-6)
    available_height = max(box_height - 2 * padding, 1e-6)
    scale_candidates = []
    if source_width > 0:
        scale_candidates.append(available_width / source_width)
    if source_height > 0:
        scale_candidates.append(available_height / source_height)
    scale = min(scale_candidates) if scale_candidates else 1.0
    center_x = (min_x + max_x) / 2.0
    center_y = (min_y + max_y) / 2.0
    return [[(point[0] - center_x) * scale, (point[1] - center_y) * scale] for point in points]
