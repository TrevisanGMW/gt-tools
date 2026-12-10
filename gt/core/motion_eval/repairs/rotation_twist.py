"""
Pure solvers for a joint's roll around its bone (twist): align flipped stretches and smooth noisy roll.

Two problems need the roll on its own instead of the whole rotation:
    - Flipped stretch: a hand sits rolled about 180 degrees for a long time (often from the clip's
      first frame), so there is no snap at one or both ends to measure the offset from.
    - Noisy roll: lost markers make a hand roll back and forth by tens of degrees every few frames.
      There is no snap pair to undo, but the roll alone can be filtered.

Rotations are three-row matrices (row vectors, see transform_math): ``rows[t]`` is a joint's local
rotation at frame t, turning the joint's vectors into its parent's space. The roll axis is the
bone that ends at the joint (its local translation, in parent space). Rolling a joint by some
degrees keeps its position and its swing; only the roll around that bone changes.
"""

import math

from .. import math_utils
from . import transform_math

# Bins used to find the clip's usual roll (circular median).
ROLL_BINS = 360
# Earlier frames used to pick each roll's turn when unwrapping (robust to single bad frames).
UNWRAP_HISTORY = 5


def get_twist_angle(rows, axis):
    """Measures a rotation's roll around an axis given in parent space.

    Args:
        rows (list): Three unit axis vectors (the local rotation).
        axis (tuple): Unit roll axis in parent space.

    Returns:
        float: Roll in degrees (-180 to 180).
    """
    quaternion = transform_math.rows_to_quaternion(rows)
    along = quaternion[0] * axis[0] + quaternion[1] * axis[1] + quaternion[2] * axis[2]
    return math_utils.wrap_degrees(math.degrees(2.0 * math.atan2(along, quaternion[3])))


def build_roll_rows(axis, degrees):
    """Builds the rotation that rolls around an axis.

    Args:
        axis (tuple): Unit axis.
        degrees (float): Roll in degrees.

    Returns:
        list: Three rotation rows.
    """
    half = math.radians(degrees) * 0.5
    sine = math.sin(half)
    return transform_math.quaternion_to_rows((axis[0] * sine, axis[1] * sine, axis[2] * sine, math.cos(half)))


def apply_roll(rows, axis, degrees):
    """Rolls a local rotation around an axis given in parent space.

    Args:
        rows (list): Three unit axis vectors.
        axis (tuple): Unit roll axis in parent space.
        degrees (float): Roll added in degrees.

    Returns:
        list: New rotation rows (``get_twist_angle`` grows by ``degrees``).
    """
    return transform_math.multiply_rows(rows, build_roll_rows(axis, degrees))


def get_circular_median(values):
    """Finds the angle closest (around the circle) to most values.

    Args:
        values (list): Angles in degrees.

    Returns:
        float: Angle in degrees (-180 to 180), 0.0 for empty input.
    """
    counts = [0] * ROLL_BINS
    for value in values:
        counts[int(math.floor(value + 180.0)) % ROLL_BINS] += 1
    if not any(counts):
        return 0.0
    used = [(bin_index, count) for bin_index, count in enumerate(counts) if count]
    best_bin, best_cost = 0, None
    for candidate in range(ROLL_BINS):
        cost = 0
        for bin_index, count in used:
            gap = abs(candidate - bin_index) % ROLL_BINS
            cost += min(gap, ROLL_BINS - gap) * count
        if best_cost is None or cost < best_cost:
            best_bin, best_cost = candidate, cost
    return best_bin + 0.5 - 180.0


def unwrap_degrees(values):
    """Removes 360 degree jumps, comparing each value with the median of the frames before it.

    Comparing with a short median instead of the previous frame keeps one bad frame from
    shifting every later value by a full turn.

    Args:
        values (list): Angles in degrees.

    Returns:
        list: Continuous angles.
    """
    unwrapped = []
    for value in values:
        if not unwrapped:
            unwrapped.append(float(value))
            continue
        reference = math_utils.median(unwrapped[-UNWRAP_HISTORY:])
        unwrapped.append(reference + math_utils.wrap_degrees(value - reference))
    return unwrapped


def median_filter(values, radius):
    """Replaces each value with the median of its neighborhood (clamped at the ends).

    Args:
        values (list): Values.
        radius (int): Frames on each side.

    Returns:
        list: Filtered values.
    """
    radius = max(0, int(radius))
    last = len(values) - 1
    return [math_utils.median(values[max(0, index - radius):min(last, index + radius) + 1])
            for index in range(len(values))]


def gaussian_filter(values, radius):
    """Gaussian-smooths values, clamping at the ends.

    Args:
        values (list): Values.
        radius (int): Kernel half width in frames (0 returns a copy).

    Returns:
        list: Smoothed values.
    """
    radius = int(radius)
    if radius < 1:
        return list(values)
    sigma = max(0.5, radius / 2.0)
    kernel = [math.exp(-(offset * offset) / (2.0 * sigma * sigma)) for offset in range(-radius, radius + 1)]
    total = sum(kernel)
    last = len(values) - 1
    return [sum(values[min(last, max(0, index + offset - radius))] * weight / total
                for offset, weight in enumerate(kernel))
            for index in range(len(values))]


def find_flipped_runs(rolls, reference, flip_angle):
    """Finds the stretches where the roll sits far from the clip's usual roll.

    Args:
        rolls (list): Roll per frame in degrees.
        reference (float): Usual roll in degrees.
        flip_angle (float): Distance from the usual roll that counts as flipped.

    Returns:
        list: Inclusive (first, last) frame indexes.
    """
    runs = []
    start = None
    for index, roll in enumerate(rolls):
        flipped = abs(math_utils.wrap_degrees(roll - reference)) >= flip_angle
        if flipped and start is None:
            start = index
        elif not flipped and start is not None:
            runs.append((start, index - 1))
            start = None
    if start is not None:
        runs.append((start, len(rolls) - 1))
    return runs


def plan_roll_alignment(rolls, span_start, span_end, flip_angle=90.0, reference=None):
    """Plans the roll that brings flipped stretches back to the clip's usual roll.

    Every flipped stretch that touches the span is rolled back by its own median offset, so the
    motion inside it is kept. Stretches may reach the clip's start or end.

    Args:
        rolls (list): Roll per frame in degrees (the whole clip).
        span_start (int): First frame index of the reported span.
        span_end (int): Last frame index of the reported span.
        flip_angle (float): Distance from the usual roll that counts as flipped.
        reference (float, optional): Usual roll. Defaults to the clip's circular median.

    Returns:
        tuple: ({frame index: roll added in degrees}, [description]).
    """
    if reference is None:
        reference = get_circular_median(rolls)
    changes, notes = {}, []
    for first, last in find_flipped_runs(rolls, reference, flip_angle):
        if last < span_start or first > span_end:
            continue
        offset = get_circular_median([math_utils.wrap_degrees(roll - reference) for roll in rolls[first:last + 1]])
        for index in range(first, last + 1):
            changes[index] = -offset
        notes.append(f"aligned {first}-{last}")
    return changes, notes


def get_blend_weight(index, first, last, blend):
    """Gets how much of a change a frame takes, ramping in and out at the window ends.

    Args:
        index (int): Frame index.
        first (int): First frame index of the window.
        last (int): Last frame index of the window.
        blend (int): Frames used to ramp at each end.

    Returns:
        float: Weight from 0 to 1.
    """
    if blend < 1:
        return 1.0
    distance = min(index - first, last - index) + 1
    return min(1.0, distance / float(blend + 1))


def plan_roll_smoothing(rolls, span_start, span_end, median_radius=4, smooth_radius=2, margin=6, blend=3):
    """Plans the roll that replaces a noisy roll with a filtered one around a span.

    The roll is unwrapped, median-filtered (removes snaps and flips that come back), and
    Gaussian-smoothed. The change ramps in and out over ``blend`` frames at the window ends.

    Args:
        rolls (list): Roll per frame in degrees.
        span_start (int): First frame index of the reported span.
        span_end (int): Last frame index of the reported span.
        median_radius (int): Median filter half width in frames.
        smooth_radius (int): Gaussian half width in frames.
        margin (int): Frames added on each side of the span.
        blend (int): Frames used to ramp the change at each end.

    Returns:
        tuple: ({frame index: roll added in degrees}, [description]).
    """
    if not rolls:
        return {}, []
    first = max(0, int(span_start) - int(margin))
    last = min(len(rolls) - 1, int(span_end) + int(margin))
    if last <= first:
        return {}, []
    context = int(median_radius) + int(smooth_radius)
    low = max(0, first - context)
    high = min(len(rolls) - 1, last + context)
    unwrapped = unwrap_degrees(rolls[low:high + 1])
    filtered = gaussian_filter(median_filter(unwrapped, median_radius), smooth_radius)
    changes = {}
    for index in range(first, last + 1):
        change = (filtered[index - low] - unwrapped[index - low]) * get_blend_weight(index, first, last, blend)
        if abs(change) > 1e-6:
            changes[index] = change
    if not changes:
        return {}, []
    return changes, [f"smoothed {first}-{last}"]
