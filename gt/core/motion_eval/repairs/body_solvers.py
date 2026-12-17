"""
Pure solvers for the body and data repairs: travel speed limits, ballistic jump arcs, channel
restores, bone lengths, motion spikes, and leg swivels. No scene access; lists in, lists out.
"""

import math

from .. import math_utils


# ------------------------------------------------ Travel speed ------------------------------------------------
def clamp_planar_speed(positions, span_start, span_end, max_step, up_index=1, carry=True):
    """Caps the ground-plane step of a path inside a span, keeping its direction and height.

    The distance removed inside the span is carried to every later frame (``carry``), so the path
    after the span keeps its shape instead of jumping back to where the fast span left it.

    Args:
        positions (list): Per-frame positions.
        span_start (int): First index whose incoming step is capped (>= 1).
        span_end (int): Last index whose incoming step is capped.
        max_step (float): Largest ground-plane step per frame.
        up_index (int): Up axis index (1 = Y, 2 = Z).
        carry (bool): Shift the frames after the span by the removed distance.

    Returns:
        list: New positions (same length).
    """
    result = [tuple(position) for position in positions]
    offset = [0.0, 0.0, 0.0]
    span_start = max(1, int(span_start))
    for index in range(span_start, len(result)):
        if index <= span_end:
            step = math_utils.subtract(positions[index], positions[index - 1])
            planar = [0.0 if axis == up_index else step[axis] for axis in range(3)]
            distance = math_utils.length(planar)
            if distance > max_step > 0.0 or (max_step <= 0.0 and distance > 0.0):
                keep = max(0.0, max_step) / distance
                for axis in range(3):
                    if axis != up_index:
                        offset[axis] -= planar[axis] * (1.0 - keep)
        elif not carry:
            break
        result[index] = tuple(positions[index][axis] + offset[axis] for axis in range(3))
    return result


def get_context_step(positions, span_start, span_end, context, up_index=1):
    """Measures the typical ground-plane step around a span (the speed the span should keep).

    Args:
        positions (list): Per-frame positions.
        span_start (int): First index of the span.
        span_end (int): Last index of the span.
        context (int): Frames measured on each side.
        up_index (int): Up axis index.

    Returns:
        float: Median step (0 when nothing can be measured).
    """
    steps = []
    indexes = list(range(max(1, span_start - context), span_start)) + \
        list(range(span_end + 2, min(len(positions), span_end + 2 + context)))
    for index in indexes:
        step = math_utils.subtract(positions[index], positions[index - 1])
        steps.append(math_utils.length([0.0 if axis == up_index else step[axis] for axis in range(3)]))
    return math_utils.median(steps) if steps else 0.0


# ------------------------------------------------ Jumps ------------------------------------------------
def build_ballistic_heights(start_height, end_height, frame_count, gravity, fps):
    """Builds the heights of a body falling freely between a take-off and a landing.

    Args:
        start_height (float): Height at take-off (index 0).
        end_height (float): Height at landing (index frame_count - 1).
        frame_count (int): Frames from take-off to landing, both included.
        gravity (float): Gravity in scene units per second squared (positive).
        fps (float): Frames per second.

    Returns:
        list: Heights per frame; index 0 and the last index match the inputs.
    """
    if frame_count < 2:
        return [float(start_height)] * max(0, frame_count)
    duration = (frame_count - 1) / float(fps)
    heights = []
    for index in range(frame_count):
        time = index / float(fps)
        line = start_height + (end_height - start_height) * time / duration
        heights.append(line + 0.5 * gravity * time * (duration - time))
    return heights


def get_apex_height(frame_count, gravity, fps):
    """Gets how high a free fall over a span rises above the straight line between its ends.

    Args:
        frame_count (int): Frames from take-off to landing, both included.
        gravity (float): Gravity in scene units per second squared.
        fps (float): Frames per second.

    Returns:
        float: Apex height above the line.
    """
    duration = max(0, frame_count - 1) / float(fps)
    return gravity * duration * duration / 8.0


# ------------------------------------------------ Channels ------------------------------------------------
def is_finite_vector(values):
    """Checks whether every value of a vector is a finite number.

    Args:
        values (tuple): Values.

    Returns:
        bool: True when finite.
    """
    return all(isinstance(value, (int, float)) and math.isfinite(value) for value in values)


def get_rest_values(values):
    """Gets the per-axis median of the finite samples of a channel.

    Args:
        values (list): (x, y, z) per frame.

    Returns:
        tuple or None: Rest values, or None when no frame is finite.
    """
    finite = [value for value in values if is_finite_vector(value)]
    if not finite:
        return None
    return tuple(math_utils.median([value[axis] for value in finite]) for axis in range(3))


def find_deviating_frames(values, rest, tolerance, relative=True):
    """Lists the frames whose values are not finite or move away from the rest values.

    Args:
        values (list): (x, y, z) per frame.
        rest (tuple): Rest values.
        tolerance (float): Allowed difference (a fraction of the rest value when ``relative``).
        relative (bool): Compare relative (scale) or absolute (translate, rotate) differences.

    Returns:
        list: Indexes.
    """
    indexes = []
    for index, value in enumerate(values):
        if not is_finite_vector(value):
            indexes.append(index)
            continue
        for axis in range(3):
            difference = abs(value[axis] - rest[axis])
            if relative:
                difference /= max(abs(rest[axis]), 1e-6)
            if difference > tolerance:
                indexes.append(index)
                break
    return indexes


def bridge_channel(values, indexes):
    """Replaces frames of a channel by straight lines between the nearest kept frames.

    Args:
        values (list): (x, y, z) per frame.
        indexes (collection): Frames to replace.

    Returns:
        list: New values. Frames with no kept frame on either side take the nearest kept frame;
            the input is returned unchanged when no frame is kept.
    """
    replaced = set(indexes)
    kept = [index for index in range(len(values)) if index not in replaced and is_finite_vector(values[index])]
    if not kept:
        return [tuple(value) for value in values]
    result = [tuple(value) for value in values]
    for index in sorted(replaced):
        before = [kept_index for kept_index in kept if kept_index < index]
        after = [kept_index for kept_index in kept if kept_index > index]
        if before and after:
            low, high = before[-1], after[0]
            blend = (index - low) / float(high - low)
            result[index] = tuple(values[low][axis] + (values[high][axis] - values[low][axis]) * blend
                                  for axis in range(3))
        else:
            result[index] = tuple(values[(before or after)[-1 if before else 0]])
    return result


def blend_channel(original, target, weights):
    """Blends a channel toward target values with per-frame weights (non-finite originals are replaced).

    Args:
        original (list): (x, y, z) per frame.
        target (list): (x, y, z) per frame.
        weights (list): Weight per frame.

    Returns:
        list: Blended values.
    """
    result = []
    for value, goal, weight in zip(original, target, weights):
        if not is_finite_vector(value) or weight >= 1.0:
            result.append(tuple(goal))
        else:
            result.append(tuple(value[axis] + (goal[axis] - value[axis]) * weight for axis in range(3)))
    return result


def restore_length(vector, length):
    """Scales a vector to a length, keeping its direction.

    Args:
        vector (tuple): Vector.
        length (float): New length.

    Returns:
        tuple: Vector (unchanged when it has no length).
    """
    current = math_utils.length(vector)
    if current < 1e-12:
        return tuple(vector)
    return tuple(value * length / current for value in vector)


# ------------------------------------------------ Spikes ------------------------------------------------
def get_spike_ratio(values, span_start, span_end, measure):
    """Measures how much faster a series moves at a span than around it.

    Args:
        values (list): Per-frame values.
        span_start (int): First index of the span.
        span_end (int): Last index of the span.
        measure (callable): ``measure(value_a, value_b)`` returning a step size.

    Returns:
        tuple: (ratio, largest span step). Ratio is the largest step entering, inside, or leaving
            the span divided by the median step outside it.
    """
    span_steps = [measure(values[index - 1], values[index])
                  for index in range(max(1, span_start), min(len(values), span_end + 2))]
    outside = [measure(values[index - 1], values[index]) for index in range(1, len(values))
               if not span_start <= index <= span_end + 1]
    peak = max(span_steps) if span_steps else 0.0
    typical = math_utils.median(outside) if outside else 0.0
    return peak / max(typical, 1e-9), peak


# ------------------------------------------------ Leg spacing ------------------------------------------------
LEG_MODES = ("swivel", "abduct")
# Segment thickness relative to the thigh, matching the limb intersection capsules.
SEGMENT_SCALES = {"thigh": 1.0, "shin": 0.8}
ALL_SEGMENT_PAIRS = (("thigh", "thigh"), ("thigh", "shin"), ("shin", "thigh"), ("shin", "shin"))


def get_leg_axis(leg, mode, forward):
    """Gets the axis a leg turns around.

    Args:
        leg (dict): {"hip", "knee", "ankle"} positions.
        mode (str): "swivel" (around the hip-to-ankle line: only the knee moves) or "abduct"
            (around the forward axis through the hip: knee and ankle move out together).
        forward (tuple): Character forward direction (used by "abduct").

    Returns:
        tuple or None: Unit axis.
    """
    if mode == "swivel":
        return math_utils.normalize(math_utils.subtract(leg["ankle"], leg["hip"]))
    return math_utils.normalize(forward)


def turn_leg(leg, axis, angle):
    """Turns a leg's knee and ankle around an axis through its hip.

    Args:
        leg (dict): {"hip", "knee", "ankle"} positions.
        axis (tuple or None): Unit axis.
        angle (float): Angle in radians (right-handed).

    Returns:
        dict: New {"hip", "knee", "ankle"} positions.
    """
    if axis is None or not angle:
        return dict(leg)
    turned = {"hip": leg["hip"]}
    for joint in ("knee", "ankle"):
        offset = math_utils.subtract(leg[joint], leg["hip"])
        turned[joint] = math_utils.add(leg["hip"], math_utils.rotate_vector(offset, axis, angle))
    return turned


def get_outward_signs(legs, mode, forward):
    """Picks, per leg, the turn direction that moves its knee toward its own side.

    "Own side" is measured along the line from the right hip to the left hip, so crossed legs (a
    left knee already right of the right knee) are turned back instead of further across.

    Args:
        legs (dict): "left"/"right" to {"hip", "knee", "ankle"} positions.
        mode (str): "swivel" or "abduct".
        forward (tuple): Character forward direction.

    Returns:
        dict: Side to 1.0 or -1.0.
    """
    probe = math.radians(5.0)
    lateral = math_utils.normalize(math_utils.subtract(legs["left"]["hip"], legs["right"]["hip"])) or (1.0, 0.0, 0.0)
    signs = {}
    for side, direction in (("left", 1.0), ("right", -1.0)):
        axis = get_leg_axis(legs[side], mode, forward)
        plus = math_utils.dot(turn_leg(legs[side], axis, probe)["knee"], lateral) * direction
        minus = math_utils.dot(turn_leg(legs[side], axis, -probe)["knee"], lateral) * direction
        signs[side] = 1.0 if plus >= minus else -1.0
    return signs


def turn_legs_outward(legs, mode, forward, angle):
    """Turns both legs outward by the same angle.

    Args:
        legs (dict): "left"/"right" to {"hip", "knee", "ankle"} positions.
        mode (str): "swivel" or "abduct".
        forward (tuple): Character forward direction.
        angle (float): Angle in radians.

    Returns:
        tuple: (turned legs, {side: (axis, signed angle)}).
    """
    signs = get_outward_signs(legs, mode, forward)
    turned, turns = {}, {}
    for side in ("left", "right"):
        axis = get_leg_axis(legs[side], mode, forward)
        turns[side] = (axis, signs[side] * angle)
        turned[side] = turn_leg(legs[side], axis, signs[side] * angle)
    return turned, turns


def get_leg_gap(legs, segment_pairs=ALL_SEGMENT_PAIRS):
    """Measures the smallest distance between segments of the two legs, scaled to a thigh pair.

    Each distance is divided by the pair's average segment thickness (``SEGMENT_SCALES``), so one
    ``min_gap`` works for every pair the same way the capsule check sizes them.

    Args:
        legs (dict): "left"/"right" to {"hip", "knee", "ankle"} positions.
        segment_pairs (list): (left segment, right segment) pairs: "thigh" (hip-knee) or "shin" (knee-ankle).

    Returns:
        float: Smallest scaled segment distance.
    """
    segments = dict((side, {"thigh": (legs[side]["hip"], legs[side]["knee"]),
                            "shin": (legs[side]["knee"], legs[side]["ankle"])}) for side in ("left", "right"))
    return min(math_utils.segment_segment_distance(segments["left"][first][0], segments["left"][first][1],
                                                   segments["right"][second][0], segments["right"][second][1]) /
               (0.5 * (SEGMENT_SCALES[first] + SEGMENT_SCALES[second]))
               for first, second in segment_pairs)


def find_leg_angle(legs, segment_pairs, min_gap, max_angle, step_angle, mode="swivel", forward=(0.0, 0.0, 1.0)):
    """Finds the smallest outward turn of both legs that opens a gap between them.

    Args:
        legs (dict): "left"/"right" to {"hip", "knee", "ankle"} positions.
        segment_pairs (list): (left segment, right segment) pairs to separate.
        min_gap (float): Smallest allowed distance between the segment center lines.
        max_angle (float): Largest turn in radians.
        step_angle (float): Search step in radians.
        mode (str): "swivel" or "abduct".
        forward (tuple): Character forward direction ("abduct").

    Returns:
        tuple: (angle in radians, reached). Angle 0 when the legs are already apart; max_angle and
            reached False when no angle up to max_angle opens the gap.
    """
    angle = 0.0
    while get_leg_gap(turn_legs_outward(legs, mode, forward, angle)[0], segment_pairs) < min_gap:
        angle += step_angle
        if angle > max_angle:
            return max_angle, False
    return angle, True


def spread_angles(angles, radius):
    """Widens and smooths per-frame angles so a correction eases in and never undershoots a frame.

    Each frame first takes the largest angle within ``radius`` frames, then a moving average.

    Args:
        angles (list): Angles per frame.
        radius (int): Frames on each side.

    Returns:
        list: Angles per frame.
    """
    count = len(angles)
    radius = max(0, int(radius))
    if not radius or not count:
        return list(angles)
    widened = [max(angles[max(0, index - radius):index + radius + 1]) for index in range(count)]
    return [sum(widened[max(0, index - radius):index + radius + 1]) /
            float(len(widened[max(0, index - radius):index + radius + 1])) for index in range(count)]
