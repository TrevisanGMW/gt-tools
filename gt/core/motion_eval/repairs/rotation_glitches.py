"""
Pure solvers for rotation glitches: frames that jump off a joint's own motion curve and come back.

The checks only flag fast snaps (rotation pops, twist flips), so smaller glitches pass: a hand that
shivers by 15-40 degrees for a few frames, or the leftovers of a repaired pop. A glitch frame sits far
from the average of its neighbors, while real motion (even a fast swing or an impact) stays close to
it. Glitch frames close together are merged into regions, padded, and rebuilt with a smooth curve
from the clean frames around them (cubic Hermite in rotation space, keeping the speed at both ends).

Quaternions are (x, y, z, w) tuples of a joint's local rotation, one per frame.
"""

import math

from . import transform_math

SMALL_NUMBER = 1e-9


def align_series(quaternions):
    """Flips quaternion signs so each one lies on the hemisphere of the previous one.

    Args:
        quaternions (list): Quaternions per frame.

    Returns:
        list: Equivalent quaternions without sign jumps.
    """
    aligned = []
    for quaternion in quaternions:
        aligned.append(transform_math.align_quaternion(quaternion, aligned[-1]) if aligned
                       else tuple(float(value) for value in quaternion))
    return aligned


def get_quaternion_angle(quaternion_a, quaternion_b):
    """Gets the angle between two rotations.

    Args:
        quaternion_a (tuple): Quaternion.
        quaternion_b (tuple): Quaternion.

    Returns:
        float: Degrees.
    """
    dot = abs(transform_math.quaternion_dot(quaternion_a, quaternion_b))
    return math.degrees(2.0 * math.acos(min(1.0, dot)))


def measure_residuals(quaternions, radius=2):
    """Measures how far each frame sits from the weighted average of its neighbors (itself left out).

    Args:
        quaternions (list): Quaternions per frame (any signs).
        radius (int): Neighbors used on each side (closer ones weigh more).

    Returns:
        list: Degrees per frame.
    """
    aligned = align_series(quaternions)
    last = len(aligned) - 1
    radius = max(1, int(radius))
    residuals = []
    for index, quaternion in enumerate(aligned):
        total = [0.0, 0.0, 0.0, 0.0]
        for offset in range(-radius, radius + 1):
            if not offset:
                continue
            neighbor = aligned[min(last, max(0, index + offset))]
            weight = 1.0 / abs(offset)
            for axis in range(4):
                total[axis] += neighbor[axis] * weight
        residuals.append(get_quaternion_angle(quaternion, transform_math.normalize_quaternion(total)))
    return residuals


def find_glitch_frames(residuals, min_angle, factor):
    """Lists the frames far from their neighbors.

    Args:
        residuals (list): Degrees per frame (see measure_residuals).
        min_angle (float): Smallest residual counted as a glitch.
        factor (float): A glitch must also be this many times the joint's median residual.

    Returns:
        list: Frame indexes.
    """
    ordered = sorted(residuals)
    typical = ordered[len(ordered) // 2] if ordered else 0.0
    limit = max(float(min_angle), float(factor) * typical)
    return [index for index, residual in enumerate(residuals) if residual > limit]


def build_regions(frames, frame_count, merge_frames=3, padding=2, max_frames=30):
    """Merges glitch frames into padded regions to rebuild.

    Args:
        frames (list): Glitch frame indexes.
        frame_count (int): Frames in the series.
        merge_frames (int): Glitches at most this many frames apart join one region.
        padding (int): Frames added on each side of a region.
        max_frames (int): Longest region rebuilt; longer ones are left alone (real motion is likely).

    Returns:
        list: Inclusive (first, last) frame indexes.
    """
    regions = []
    for frame in sorted(set(frames)):
        if regions and frame - regions[-1][1] <= int(merge_frames) + 1:
            regions[-1][1] = frame
        else:
            regions.append([frame, frame])
    padded = []
    for first, last in regions:
        first, last = max(0, first - int(padding)), min(frame_count - 1, last + int(padding))
        # A few clean frames between two regions are not enough to anchor both curves: merge them.
        if padded and first <= padded[-1][1] + int(merge_frames) + 1:
            padded[-1][1] = max(padded[-1][1], last)
        else:
            padded.append([first, last])
    return [(first, last) for first, last in padded if last - first + 1 <= int(max_frames)]


def log_quaternion(quaternion):
    """Turns a unit quaternion into a rotation vector (axis times angle in radians).

    Args:
        quaternion (tuple): Quaternion (w >= 0 gives the short way).

    Returns:
        tuple: Rotation vector.
    """
    x_value, y_value, z_value, w_value = quaternion
    length = math.sqrt(x_value * x_value + y_value * y_value + z_value * z_value)
    if length < SMALL_NUMBER:
        return (0.0, 0.0, 0.0)
    angle = 2.0 * math.atan2(length, w_value)
    return (x_value / length * angle, y_value / length * angle, z_value / length * angle)


def exp_rotation(vector):
    """Turns a rotation vector into a unit quaternion.

    Args:
        vector (tuple): Rotation vector.

    Returns:
        tuple: Quaternion.
    """
    angle = math.sqrt(sum(value * value for value in vector))
    if angle < SMALL_NUMBER:
        return transform_math.IDENTITY_QUATERNION
    sine = math.sin(angle * 0.5) / angle
    return (vector[0] * sine, vector[1] * sine, vector[2] * sine, math.cos(angle * 0.5))


def multiply_quaternions(quaternion_a, quaternion_b):
    """Hamilton product ``a * b``.

    Args:
        quaternion_a (tuple): Quaternion.
        quaternion_b (tuple): Quaternion.

    Returns:
        tuple: Quaternion.
    """
    ax, ay, az, aw = quaternion_a
    bx, by, bz, bw = quaternion_b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def conjugate(quaternion):
    """Inverse of a unit quaternion.

    Args:
        quaternion (tuple): Quaternion.

    Returns:
        tuple: Quaternion.
    """
    return (-quaternion[0], -quaternion[1], -quaternion[2], quaternion[3])


def get_relative_vector(anchor, quaternion):
    """Rotation vector of a quaternion relative to an anchor (short way).

    Args:
        anchor (tuple): Reference quaternion.
        quaternion (tuple): Quaternion.

    Returns:
        tuple: Rotation vector of ``conjugate(anchor) * quaternion``.
    """
    relative = multiply_quaternions(conjugate(anchor), quaternion)
    if relative[3] < 0.0:
        relative = tuple(-value for value in relative)
    return log_quaternion(relative)


def clamp_vector(vector, max_length):
    """Shortens a vector to at most a length.

    Args:
        vector (tuple): Vector.
        max_length (float): Longest length.

    Returns:
        tuple: Vector.
    """
    length = math.sqrt(sum(value * value for value in vector))
    if length <= max_length or length < SMALL_NUMBER:
        return tuple(vector)
    return tuple(value * max_length / length for value in vector)


def interpolate_region(quaternions, first, last):
    """Rebuilds frames first..last from the frames around them, keeping the speed at both ends.

    The curve is a cubic Hermite between the last clean frame before the region and the first clean
    frame after it, in rotation vectors relative to the first anchor. End speeds come from the clean
    frames beyond each anchor and are capped so the curve does not overshoot. A region touching the
    clip's start or end holds the one anchor it has.

    Args:
        quaternions (list): Quaternions per frame.
        first (int): First rebuilt frame index.
        last (int): Last rebuilt frame index.

    Returns:
        dict: Frame index to new quaternion.
    """
    count = len(quaternions)
    before, after = first - 1, last + 1
    if before < 0 and after >= count:
        return {}
    if before < 0 or after >= count:
        anchor = quaternions[after] if before < 0 else quaternions[before]
        return dict((index, tuple(anchor)) for index in range(first, last + 1))
    anchor = quaternions[before]
    start = (0.0, 0.0, 0.0)
    end = get_relative_vector(anchor, quaternions[after])
    span = float(after - before)
    secant = math.sqrt(sum(value * value for value in end)) / span
    limit = 2.0 * secant + math.radians(2.0)
    if before - 1 >= 0:
        start_speed = tuple(-value for value in get_relative_vector(anchor, quaternions[before - 1]))
    else:
        start_speed = tuple(value / span for value in end)
    if after + 1 < count:
        end_speed = tuple(next_value - value for next_value, value in
                          zip(get_relative_vector(anchor, quaternions[after + 1]), end))
    else:
        end_speed = tuple(value / span for value in end)
    start_tangent = tuple(value * span for value in clamp_vector(start_speed, limit))
    end_tangent = tuple(value * span for value in clamp_vector(end_speed, limit))
    rebuilt = {}
    for index in range(first, last + 1):
        blend = (index - before) / span
        blend2, blend3 = blend * blend, blend * blend * blend
        weights = (2 * blend3 - 3 * blend2 + 1, blend3 - 2 * blend2 + blend, -2 * blend3 + 3 * blend2,
                   blend3 - blend2)
        vector = tuple(weights[0] * start[axis] + weights[1] * start_tangent[axis] + weights[2] * end[axis]
                       + weights[3] * end_tangent[axis] for axis in range(3))
        rebuilt[index] = transform_math.normalize_quaternion(multiply_quaternions(anchor, exp_rotation(vector)))
    return rebuilt


def plan_glitch_cleanup(quaternions, span_start=0, span_end=None, min_angle=15.0, factor=6.0, radius=2,
                        merge_frames=3, padding=2, max_frames=30, passes=2):
    """Plans the rebuilt rotations of one joint's glitch regions inside a span.

    Each pass measures the residuals, rebuilds the regions, and measures again, so glitches left at
    a region's edges are caught by the next pass.

    Args:
        quaternions (list): Quaternions per frame.
        span_start (int): First frame index scanned.
        span_end (int, optional): Last frame index scanned (default: the last frame).
        min_angle (float): Smallest residual (degrees) counted as a glitch.
        factor (float): A glitch must also be this many times the joint's median residual.
        radius (int): Neighbors used on each side to measure a residual.
        merge_frames (int): Glitches at most this many frames apart join one region.
        padding (int): Frames added on each side of a region.
        max_frames (int): Longest region rebuilt.
        passes (int): Detection passes.

    Returns:
        tuple: ({frame index: new quaternion}, [(first, last) regions]).
    """
    span_end = len(quaternions) - 1 if span_end is None else int(span_end)
    current = align_series(quaternions)
    changes, regions = {}, []
    for _ in range(max(1, int(passes))):
        residuals = measure_residuals(current, radius)
        frames = [frame for frame in find_glitch_frames(residuals, min_angle, factor)
                  if span_start <= frame <= span_end]
        pass_regions = build_regions(frames, len(current), merge_frames, padding, max_frames)
        if not pass_regions:
            break
        for first, last in pass_regions:
            rebuilt = interpolate_region(current, first, last)
            for index, quaternion in rebuilt.items():
                current[index] = quaternion
                changes[index] = quaternion
        regions.extend(pass_regions)
    return changes, merge_region_list(regions)


def merge_region_list(regions):
    """Merges overlapping or touching regions.

    Args:
        regions (list): (first, last) pairs.

    Returns:
        list: Sorted, merged (first, last) pairs.
    """
    merged = []
    for first, last in sorted(regions):
        if merged and first <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], last))
        else:
            merged.append((first, last))
    return merged


def count_glitch_frames(quaternions, min_angle=15.0, factor=6.0, radius=2):
    """Counts a joint's glitch frames (for reports).

    Args:
        quaternions (list): Quaternions per frame.
        min_angle (float): See find_glitch_frames.
        factor (float): See find_glitch_frames.
        radius (int): See measure_residuals.

    Returns:
        int: Frames.
    """
    return len(find_glitch_frames(measure_residuals(quaternions, radius), min_angle, factor))
