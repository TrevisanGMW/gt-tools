"""Pure contact-point and body trajectory calculations for bounded stance repairs."""

from .. import math_utils
from . import solvers


def marker_targets(ankles, markers, first, params, up_axis):
    """Converts a moving toe or heel offset to an ankle target while retaining foot rotation.

    Args:
        ankles (list): Ankle world positions.
        markers (list): Contact marker positions in the same space.
        first (int): First sampled frame.
        params (dict): Pin settings and optional event metadata.
        up_axis (str): Scene up axis.

    Returns:
        list: Ankle target per frame.
    """
    context = params.get("_contact") or {}
    anchor = context.get("anchor_frame")
    if anchor is not None and params.get("pin_at") == "anchor":
        pin = markers[max(0, min(len(markers) - 1, int(anchor) - first))]
    else:
        mode = params.get("pin_at", "still")
        pin = solvers.get_pin_position(markers, 0, len(markers) - 1, "still" if mode == "anchor" else mode, up_axis)
    vertical = solvers.get_axis_index(up_axis)
    targets = []
    for ankle, marker in zip(ankles, markers):
        target = list(math_utils.add(ankle, math_utils.subtract(pin, marker)))
        if not params.get("pin_height"):
            target[vertical] = ankle[vertical]
        if params.get("min_height") is not None:
            target[vertical] = max(target[vertical], float(params["min_height"]))
        targets.append(tuple(target))
    return targets


def release_snap(original, proposed, length, fps):
    """Detects an abrupt return to a stationary foot after a lock.

    Args:
        original (list): Original ankle positions.
        proposed (list): Corrected ankle positions.
        length (float): Leg length.
        fps (float): Sample rate.

    Returns:
        bool: True when a formerly quiet interval gains a fast step.
    """
    margin = max(1, round(fps * 0.067))
    speeds = math_utils.speeds(original, fps)
    for index, speed in enumerate(math_utils.speeds(proposed, fps)):
        local = max(speeds[max(0, index - margin):index + margin + 1])
        if local < length * 0.15 and speed > local + length * 0.30:
            return True
    return False


def body_offsets(positions, up_index, maximum, weights, strength, vertical):
    """Computes capped offsets for pelvis stabilization or planar compensation.

    Args:
        positions (list): Pelvis or supporting marker positions.
        up_index (int): Vertical axis.
        maximum (float): Maximum correction in scene units.
        weights (list): Bounded blend weights.
        strength (float): Requested correction fraction.
        vertical (bool): Bridge pelvis height when true, otherwise follow a marker.

    Returns:
        list: World offsets per sample.
    """
    result = []
    for index, point in enumerate(positions):
        target = math_utils.lerp(positions[0], positions[-1], index / max(1, len(positions) - 1))
        delta = [0.0] * 3
        for axis in range(3):
            if (axis == up_index) == vertical:
                delta[axis] = (target[axis] if vertical else positions[0][axis]) - point[axis]
        ratio = min(strength, maximum / max(1e-9, math_utils.length(delta)))
        result.append(math_utils.scale(delta, ratio * weights[index]))
    return result


def toe_transfer(ankles, toes, hips, first, contact, up_index, length, fps, max_body_ratio=0.08):
    """Carries a fixed toe offset into swing and eases the pelvis within leg reach.

    Args:
        ankles (list): Ankle positions in world space.
        toes (list): Toe positions in world space.
        hips (list): Thigh joint positions in world space.
        first (int): First sampled frame.
        contact (dict): Measured anchor, toe lift and handoff.
        up_index (int): Vertical component index.
        length (float): Total thigh and shin length.
        fps (float): Scene sampling rate.
        max_body_ratio (float): Maximum fraction of leg length the pelvis may shift.

    Returns:
        tuple: Ankle targets and pelvis offsets. Empty if beyond safe reach.
    """
    pin = contact["toe_anchor"] - first
    lift = contact["toe_off"] - first
    release = max(contact["landing_frame"] - first, lift - max(2, round(fps * 0.16)))
    finish = len(toes) - 2
    if not 2 <= pin < release < lift < finish:
        return [], []
    targets = []
    excess = []
    for index, (ankle, hip) in enumerate(zip(ankles, hips)):
        entry = math_utils.smoothstep((index - 1) / (pin - 1))
        weight = entry * math_utils.smoothstep((finish - index) / (finish - release))
        # Freeze only the correction at release so the original swing velocity survives.
        delta = list(math_utils.subtract(toes[pin], toes[min(index, release)]))
        delta[up_index] *= math_utils.smoothstep((lift - index) / (lift - release))
        target = math_utils.add(ankle, math_utils.scale(delta, weight))
        targets.append(target)
        radius = max(length * 0.994, math_utils.distance(hip, ankle))
        excess.append(max(0.0, math_utils.distance(hip, target) - radius))
    if max(excess) > length * min(0.08, max(0.0, max_body_ratio)):
        return [], []
    # Anticipate the tightest reach and return to the original trajectory with zero edge slope.
    width = max(3, round(fps * 0.23))
    offsets = []
    for index in range(len(excess)):
        amount = max(required * math_utils.smoothstep(1 - abs(index - sample) / width)
                     for sample, required in enumerate(excess))
        direction = math_utils.subtract(targets[index], hips[index])
        scale = amount / max(1e-6, math_utils.length(direction)) if 1 < index < finish else 0.0
        offsets.append(math_utils.scale(direction, scale))
    return targets, offsets
