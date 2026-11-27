"""
Pure shaping helpers for foot locks: releasing a pin before the leg overstretches, and lifting
the foot in a small arc when a lock transition travels far enough to read as a step.

Everything works on per-frame lists (index 0 = first sampled frame) and never talks to a host.
"""

import math

from .. import math_utils


def smoothstep(value):
    """Eases a value between zero and one.

    Args:
        value (float): Input, clamped to [0, 1].

    Returns:
        float: Eased value.
    """
    value = min(1.0, max(0.0, float(value)))
    return value * value * (3.0 - 2.0 * value)


# ------------------------------------------------ Reach release ------------------------------------------------
def get_reach_cap(hip, ankle, target, max_reach):
    """Finds the largest pin weight that keeps the ankle within a reach from the hip.

    The distance from the hip along the straight blend is convex, so the allowed weights form
    one interval starting at zero (the original pose is always allowed, even when it already
    reaches further).

    Args:
        hip (tuple): Hip world position.
        ankle (tuple): Original ankle world position (weight 0).
        target (tuple): Pinned ankle world position (weight 1).
        max_reach (float): Largest allowed hip-to-ankle distance.

    Returns:
        float: Weight between zero and one.
    """
    maximum = max(math_utils.distance(hip, ankle), max_reach)
    if math_utils.distance(hip, target) <= maximum:
        return 1.0
    lower, upper = 0.0, 1.0
    for unused_iteration in range(24):
        fraction = (lower + upper) * 0.5
        if math_utils.distance(hip, math_utils.lerp(ankle, target, fraction)) <= maximum:
            lower = fraction
        else:
            upper = fraction
    return lower


def build_reach_caps(hips, ankles, targets, leg_lengths, extension):
    """Gets the reach cap of every frame (see get_reach_cap).

    Args:
        hips (list): Hip world positions per frame.
        ankles (list): Original ankle world positions per frame.
        targets (list): Pinned ankle world positions per frame.
        leg_lengths (list): Combined thigh and shin length per frame.
        extension (float): Allowed reach as a fraction of the leg length.

    Returns:
        list: Weights between zero and one.
    """
    return [get_reach_cap(hip, ankle, target, length * extension)
            for hip, ankle, target, length in zip(hips, ankles, targets, leg_lengths)]


def anticipate_caps(caps, ramp_frames):
    """Spreads every reach cap over the frames around it so the pin eases out before the limit.

    Each cap becomes a smooth dip that equals the cap on its frame and returns to full weight
    ``ramp_frames`` away; the result is the lowest dip on every frame. The pin therefore starts
    releasing before the leg would straighten, instead of being clamped on the frame it does.

    Args:
        caps (list): Reach caps per frame (1 = no limit).
        ramp_frames (int): Frames used to ease out of (and back into) the pin.

    Returns:
        list: Weight envelope per frame, never above the caps.
    """
    ramp_frames = max(0, int(ramp_frames))
    envelope = list(caps)
    if not ramp_frames:
        return envelope
    for index, cap in enumerate(caps):
        if cap >= 1.0:
            continue
        for offset in range(1, ramp_frames + 1):
            rise = cap + (1.0 - cap) * smoothstep(offset / float(ramp_frames + 1))
            for neighbor in (index - offset, index + offset):
                if 0 <= neighbor < len(envelope) and rise < envelope[neighbor]:
                    envelope[neighbor] = rise
    return envelope


def apply_envelope(weights, envelope):
    """Lowers blend weights to an envelope.

    Args:
        weights (list): Requested weights.
        envelope (list): Upper bound per frame.

    Returns:
        tuple: (new weights, number of frames that were lowered).
    """
    lowered = [min(weight, bound) for weight, bound in zip(weights, envelope)]
    changed = sum(1 for weight, new_weight in zip(weights, lowered) if new_weight < weight - 1e-6)
    return lowered, changed


# ------------------------------------------------ Step lift ------------------------------------------------
def find_transition_runs(weights):
    """Finds the runs of frames that are partly pinned (between zero and full weight).

    Args:
        weights (list): Pin weights per frame.

    Returns:
        list: Inclusive (start, end) index pairs.
    """
    runs, start = [], None
    for index, weight in enumerate(weights):
        partial = 1e-6 < weight < 1.0 - 1e-6
        if partial and start is None:
            start = index
        elif not partial and start is not None:
            runs.append((start, index - 1))
            start = None
    if start is not None:
        runs.append((start, len(weights) - 1))
    return runs


def ground_distance(point_a, point_b, up_index):
    """Measures the distance between two points along the ground plane.

    Args:
        point_a (tuple): Position.
        point_b (tuple): Position.
        up_index (int): Vertical vector index.

    Returns:
        float: Distance ignoring height.
    """
    return math.sqrt(sum((point_a[axis] - point_b[axis]) ** 2 for axis in range(3) if axis != up_index))


def build_step_lift(targets, weights, up_index, leg_length, min_frames, min_travel=0.06, height_ratio=0.3,
                    max_height=0.08):
    """Lifts the foot in an arc while a lock transition carries it far along the ground.

    A transition run (frames between unpinned and fully pinned) whose ankle targets travel at
    least ``min_travel`` along the ground over at least ``min_frames`` frames reads as a step,
    so the foot rises and lands with the horizontal progress (half a sine over the travel).
    Short or small transitions keep sliding into place.

    Args:
        targets (list): Ankle targets per frame, before lifting.
        weights (list): Pin weights per frame.
        up_index (int): Vertical vector index.
        leg_length (float): Combined thigh and shin length, used to scale distances.
        min_frames (int): Shortest transition (frames from its last still frame to its first
            settled frame) that may step.
        min_travel (float): Shortest ground travel that steps, as a fraction of the leg length.
        height_ratio (float): Lift height per unit of ground travel.
        max_height (float): Highest lift as a fraction of the leg length.

    Returns:
        tuple: (lift offsets per frame, list of {"frames": [start, end], "travel", "height"}).
    """
    lifts = [0.0] * len(targets)
    steps = []
    for start, end in find_transition_runs(weights):
        before, after = max(0, start - 1), min(len(targets) - 1, end + 1)
        if after - before < max(2, int(min_frames)):
            continue
        progress = [0.0]
        for index in range(before + 1, after + 1):
            progress.append(progress[-1] + ground_distance(targets[index - 1], targets[index], up_index))
        travel = progress[-1]
        if travel < min_travel * leg_length or travel <= 1e-9:
            continue
        height = min(max_height * leg_length, travel * height_ratio)
        for offset, distance in enumerate(progress):
            lifts[before + offset] = max(lifts[before + offset], height * math.sin(math.pi * distance / travel))
        steps.append({"frames": [before, after], "travel": travel, "height": height})
    return lifts, steps


def add_lift(position, lift, up_index):
    """Raises a position along the up axis.

    Args:
        position (tuple): Position.
        lift (float): Height to add.
        up_index (int): Vertical vector index.

    Returns:
        tuple: Raised position.
    """
    raised = list(position)
    raised[up_index] += lift
    return tuple(raised)
