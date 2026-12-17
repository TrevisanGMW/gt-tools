"""
Pure solvers for rotation steps: a joint that snaps to a new orientation in one frame.

Captured or solved data often has a joint (usually a hand or forearm) that snaps by tens of
degrees, holds the new orientation for a while, and snaps back: a flipped segment. Bridging the
snap frame only moves the snap. These helpers find the snap that closes a segment and remove the
offset between the two snaps, or, for a snap that never comes back, ease it over a few frames.

Rotations are three-row matrices (row vectors, see transform_math): ``rows[t]`` is a joint's local
rotation at frame t. A step at t is ``rows[t] * inverse(rows[t - 1])``, a rotation in the joint's
own frame, so a twist about the bone axis stays a twist about the bone axis when it is removed.
"""

import math

from .. import math_utils
from . import transform_math


def transpose_rows(rows):
    """Inverts a rotation given as three rows.

    Args:
        rows (list): Three unit axis vectors.

    Returns:
        list: Transposed rows (the inverse rotation).
    """
    return [[rows[column][row] for column in range(3)] for row in range(3)]


def get_rows_angle(rows):
    """Gets the angle of a rotation.

    Args:
        rows (list): Three unit axis vectors.

    Returns:
        float: Angle in degrees.
    """
    trace = rows[0][0] + rows[1][1] + rows[2][2]
    return math.degrees(math.acos(max(-1.0, min(1.0, (trace - 1.0) * 0.5))))


def get_step(rows_list, index):
    """Gets the rotation from one frame to the next, in the joint's own frame.

    Args:
        rows_list (list): Rotation rows per frame.
        index (int): Frame index (>= 1).

    Returns:
        list: Step rows (``rows[index] = step * rows[index - 1]``).
    """
    return transform_math.multiply_rows(rows_list[index], transpose_rows(rows_list[index - 1]))


def get_step_angles(rows_list):
    """Measures every frame-to-frame rotation.

    Args:
        rows_list (list): Rotation rows per frame.

    Returns:
        list: Angle in degrees per frame (index 0 is 0).
    """
    return [0.0] + [get_rows_angle(get_step(rows_list, index)) for index in range(1, len(rows_list))]


def find_step_events(step_angles, min_angle, step_factor):
    """Lists the frames whose step is much larger than usual.

    Args:
        step_angles (list): Angle per frame (see get_step_angles).
        min_angle (float): Smallest step in degrees.
        step_factor (float): A step must also be this many times the median step.

    Returns:
        list: Frame indexes.
    """
    moving = step_angles[1:]
    typical = math_utils.median(moving) if moving else 0.0
    limit = max(float(min_angle), float(step_factor) * typical)
    return [index for index in range(1, len(step_angles)) if step_angles[index] >= limit]


def cancels(rows_list, open_index, close_index, cancel_ratio):
    """Checks whether a later step undoes an earlier one.

    Args:
        rows_list (list): Rotation rows per frame.
        open_index (int): Frame of the first step.
        close_index (int): Frame of the later step.
        cancel_ratio (float): Largest leftover, as a fraction of the first step's angle.

    Returns:
        bool: True when the two steps together rotate by less than cancel_ratio of the first.
    """
    opening = get_step(rows_list, open_index)
    closing = get_step(rows_list, close_index)
    leftover = get_rows_angle(transform_math.multiply_rows(closing, opening))
    return leftover <= float(cancel_ratio) * get_rows_angle(opening)


def find_partner(rows_list, events, index, max_frames, cancel_ratio):
    """Finds the step that closes (or opens) the segment a step belongs to.

    The nearest later step that undoes this one closes a segment; failing that, the nearest earlier
    step that this one undoes opens it.

    Args:
        rows_list (list): Rotation rows per frame.
        events (list): Step frame indexes (see find_step_events).
        index (int): Step frame index.
        max_frames (int): Longest segment in frames.
        cancel_ratio (float): See cancels.

    Returns:
        tuple: (open index, close index), or None when no step pairs with this one.
    """
    for other in sorted(event for event in events if index < event <= index + max_frames):
        if cancels(rows_list, index, other, cancel_ratio):
            return index, other
    for other in sorted((event for event in events if index - max_frames <= event < index), reverse=True):
        if cancels(rows_list, other, index, cancel_ratio):
            return other, index
    return None


def build_segment_corrections(rows_list, open_index, close_index):
    """Builds the rotations that remove a flipped segment's offset.

    Frame ``open_index`` is brought back to the frame before it, frame ``close_index - 1`` onto the
    frame after it, and the frames in between blend from one correction to the other, so the motion
    inside the segment is kept and both snaps disappear.

    Args:
        rows_list (list): Rotation rows per frame.
        open_index (int): First frame of the segment (the opening step).
        close_index (int): First frame after the segment (the closing step).

    Returns:
        dict: Frame index to correction rows (``new = correction * rows``).
    """
    start = transform_math.rows_to_quaternion(transpose_rows(get_step(rows_list, open_index)))
    end = transform_math.rows_to_quaternion(get_step(rows_list, close_index))
    count = close_index - open_index
    corrections = {}
    for offset in range(count):
        blend = offset / float(count - 1) if count > 1 else 0.0
        corrections[open_index + offset] = transform_math.quaternion_to_rows(transform_math.slerp(start, end, blend))
    return corrections


def build_ease_corrections(rows_list, index, half_frames):
    """Builds the rotations that spread one step over the frames around it.

    Args:
        rows_list (list): Rotation rows per frame.
        index (int): Step frame index.
        half_frames (int): Frames used on each side of the step.

    Returns:
        dict: Frame index to correction rows (``new = correction * rows``).
    """
    half_frames = max(1, int(half_frames))
    step = transform_math.rows_to_quaternion(get_step(rows_list, index))
    identity = transform_math.IDENTITY_QUATERNION
    inverse = transform_math.rows_to_quaternion(transpose_rows(get_step(rows_list, index)))
    total = 2 * half_frames + 1
    corrections = {}
    for frame_index in range(max(0, index - half_frames), min(len(rows_list), index + half_frames)):
        share = (frame_index - (index - half_frames) + 1) / float(total)
        if frame_index < index:
            correction = transform_math.slerp(identity, step, share)
        else:
            correction = transform_math.slerp(inverse, identity, share)
        corrections[frame_index] = transform_math.quaternion_to_rows(correction)
    return corrections


def plan_step_corrections(rows_list, indexes, min_angle=20.0, step_factor=5.0, max_frames=120, cancel_ratio=0.35,
                          ease_frames=4, ease_unpaired=True):
    """Plans the corrections for the steps at (or next to) some frames.

    Args:
        rows_list (list): Rotation rows per frame.
        indexes (list): Frame indexes to look at (each also checks the frame after it).
        min_angle (float): Smallest step in degrees.
        step_factor (float): A step must also be this many times the median step.
        max_frames (int): Longest flipped segment in frames.
        cancel_ratio (float): See cancels.
        ease_frames (int): Frames on each side used to ease a step that never comes back.
        ease_unpaired (bool): Ease unpaired steps (False leaves them alone).

    Returns:
        tuple: ({frame index: correction rows}, [description]).
    """
    events = find_step_events(get_step_angles(rows_list), min_angle, step_factor)
    wanted = sorted(event for event in events if any(index <= event <= index + 1 for index in indexes))
    corrections, notes, handled = {}, [], set()
    for event in wanted:
        if event in handled:
            continue
        pair = find_partner(rows_list, events, event, max_frames, cancel_ratio)
        if pair:
            corrections.update(build_segment_corrections(rows_list, pair[0], pair[1]))
            handled.update(pair)
            notes.append(f"segment {pair[0]}-{pair[1] - 1}")
        elif ease_unpaired:
            corrections.update(build_ease_corrections(rows_list, event, ease_frames))
            handled.add(event)
            notes.append(f"eased {event}")
    return corrections, notes


def find_transition(events, index, search, gap=1):
    """Finds the run of step events (a snap spread over a few frames) closest to a frame.

    Args:
        events (list): Step frame indexes.
        index (int): Frame index.
        search (int): Frames searched on each side.
        gap (int): Largest gap between events of one run.

    Returns:
        tuple or None: (first event, last event) of the run.
    """
    near = [event for event in events if abs(event - index) <= search]
    if not near:
        return None
    first = last = min(near, key=lambda event: abs(event - index))
    event_set = set(events)
    while any(first - offset in event_set for offset in range(1, gap + 2)):
        first = max(first - offset for offset in range(1, gap + 2) if first - offset in event_set)
    while any(last + offset in event_set for offset in range(1, gap + 2)):
        last = min(last + offset for offset in range(1, gap + 2) if last + offset in event_set)
    return first, last


def get_transition(rows_list, first, last):
    """Gets the whole rotation of a snap spread from frame ``first`` to frame ``last``.

    Args:
        rows_list (list): Rotation rows per frame.
        first (int): First step frame.
        last (int): Last step frame.

    Returns:
        list: Rows such that ``rows[last] = transition * rows[first - 1]``.
    """
    return transform_math.multiply_rows(rows_list[last], transpose_rows(rows_list[first - 1]))


def plan_span_corrections(rows_list, span_start, span_end, min_angle=20.0, step_factor=5.0, search=3):
    """Plans the correction of a reported span whose edges are snaps (a span that is wrong as a whole).

    Limit checks (a forearm twisted past its limit) report the wrong part itself, which can be long
    or reach the clip's start or end. The snap into the span and/or the snap out of it (each may take
    a few frames) give the offset; the span and the snap frames get that offset removed.

    Args:
        rows_list (list): Rotation rows per frame.
        span_start (int): First frame index of the span.
        span_end (int): Last frame index of the span.
        min_angle (float): Smallest step in degrees.
        step_factor (float): A step must also be this many times the median step.
        search (int): Frames searched around each edge for its snap.

    Returns:
        tuple: ({frame index: correction rows}, [description]); empty when no edge is a snap.
    """
    events = find_step_events(get_step_angles(rows_list), min_angle, step_factor)
    opening = find_transition(events, span_start, search)
    closing = find_transition(events, span_end + 1, search)
    if opening is not None and closing is not None and closing[0] <= opening[1]:
        closing = None
    if opening is None and closing is None:
        return {}, []
    corrections = {}
    if opening is not None:
        # The snap frames take the pose before the snap.
        for index in range(opening[0], opening[1]):
            before = rows_list[opening[0] - 1]
            corrections[index] = transform_math.multiply_rows(before, transpose_rows(rows_list[index]))
        first = opening[1]
        start_rotation = transpose_rows(get_transition(rows_list, opening[0], opening[1]))
    else:
        first = max(1, span_start)
    if closing is not None:
        for index in range(closing[0], closing[1]):
            corrections[index] = transform_math.multiply_rows(rows_list[closing[1]], transpose_rows(rows_list[index]))
        end = closing[0]
        end_rotation = get_transition(rows_list, closing[0], closing[1])
    else:
        end = min(len(rows_list), span_end + 1)
    if opening is None:
        start_rotation = end_rotation
    if closing is None:
        end_rotation = start_rotation
    start_quaternion = transform_math.rows_to_quaternion(start_rotation)
    end_quaternion = transform_math.rows_to_quaternion(end_rotation)
    count = end - first
    for offset in range(count):
        blend = offset / float(count - 1) if count > 1 else 0.0
        corrections[first + offset] = transform_math.quaternion_to_rows(
            transform_math.slerp(start_quaternion, end_quaternion, blend))
    return corrections, [f"span {first}-{end - 1}"]
