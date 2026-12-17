"""
Step fixes: step_restore removes rotation snaps (a joint that flips and later flips back), and
twist_rebuild repairs a joint's roll around its bone (flipped stretches and noisy roll).

Every fix has the signature ``fix(scene, frames, nodes, params)`` (see fixes.py).
"""

import math

from . import rotation_steps
from . import rotation_twist
from . import transform_math
from .fixes_common import add_key_result
from .fixes_common import build_result
from .fixes_common import key_local_series
from .fixes_common import require_nodes
from .fixes_common import sample_local_series
from .fixes_data import get_ancestors
from .fixes_data import get_clip_range

# Frames sampled past the longest segment on each side, so the usual step size can be measured.
STEP_CONTEXT_FRAMES = 15
# "pair": find the snap that undoes the reported one. "span": the reported span is the wrong part.
STEP_MODES = ("pair", "span")
# "align": roll flipped stretches back to the clip's usual roll. "smooth": filter a noisy roll.
TWIST_MODES = ("align", "smooth")


def get_step_candidates(scene, nodes, levels):
    """Lists the reported nodes and their parents up to some levels (a flipped forearm moves the hand).

    Args:
        scene (RepairScene): Scene access.
        nodes (list): Names, labels, or role keys.
        levels (int): Parent levels added above each node.

    Returns:
        list: Node paths, parents before children.
    """
    candidates = []
    for node_path in require_nodes(scene, nodes, "step_restore"):
        for candidate in reversed(get_ancestors(scene, node_path)[:max(0, int(levels)) + 1]):
            if candidate not in candidates:
                candidates.append(candidate)
    return candidates


def step_restore(scene, frames, nodes, params):
    """Removes rotation snaps at a span on the reported joints (and their parents).

    ``segment`` "pair" (pops): a snap that a later (or earlier) snap undoes within ``max_seconds``
    marks a flipped segment; the offset between the two snaps is removed, keeping the motion inside
    the segment. A snap that never comes back is eased over ``ease_frames`` frames on each side.
    ``segment`` "span" (limit checks such as forearm twist): the reported span is the wrong part,
    however long; the snap into it and/or out of it gives the offset removed over the span.

    Args:
        scene (RepairScene): Scene access.
        frames (tuple): (start, end) frames.
        nodes (list): Reported joints.
        params (dict): segment, min_angle, step_factor, max_seconds, cancel_ratio, ease_frames,
            ease_unpaired, parent_levels.

    Returns:
        dict: Fix result with "notes" (what was done per joint).
    """
    start_frame, end_frame = int(frames[0]), int(frames[1])
    mode = str(params.get("segment") or "pair").lower()
    if mode not in STEP_MODES:
        raise ValueError(f'step_restore "segment" must be one of {", ".join(STEP_MODES)}, not "{mode}".')
    max_frames = max(2, int(round(float(params.get("max_seconds", 4.0)) * scene.host.get_fps())))
    reach = STEP_CONTEXT_FRAMES if mode == "span" else max_frames + STEP_CONTEXT_FRAMES
    clip_start, clip_end = get_clip_range(scene)
    window_start = max(clip_start, start_frame - reach)
    window_end = min(clip_end, end_frame + reach)
    candidates = get_step_candidates(scene, nodes, params.get("parent_levels", 1))
    result = build_result(frames, [])
    result["notes"] = []
    indexes = list(range(start_frame - window_start - 1, end_frame - window_start + 1))
    for node_path in candidates:
        # Sampled per node, after the parents were fixed, so a corrected parent is not seen again.
        data = sample_local_series(scene, [node_path], window_start, window_end)[node_path]
        rows_list = [transform_math.split_matrix(matrix)[0] for matrix in data["matrices"]]
        if mode == "span":
            corrections, notes = rotation_steps.plan_span_corrections(
                rows_list, start_frame - window_start, end_frame - window_start,
                min_angle=float(params.get("min_angle", 20.0)),
                step_factor=float(params.get("step_factor", 5.0)))
        else:
            corrections, notes = rotation_steps.plan_step_corrections(
                rows_list, indexes,
                min_angle=float(params.get("min_angle", 20.0)),
                step_factor=float(params.get("step_factor", 5.0)),
                max_frames=max_frames,
                cancel_ratio=float(params.get("cancel_ratio", 0.35)),
                ease_frames=int(params.get("ease_frames", 4)),
                ease_unpaired=bool(params.get("ease_unpaired", True)))
        if not corrections:
            continue
        quaternions = list(data["quaternions"])
        for index, correction in corrections.items():
            quaternions[index] = transform_math.rows_to_quaternion(
                transform_math.multiply_rows(correction, rows_list[index]))
        add_key_result(result, key_local_series(scene, node_path, window_start, sorted(corrections),
                                                data["matrices"], quaternions, data["positions"], ("rotate",)))
        result["nodes"].append(node_path)
        result["notes"].extend(f"{node_path.split('|')[-1]}: {note.split(' ')[0]} "
                               f"{' '.join(str(int(value) + window_start) for value in note.split(' ')[1].split('-'))}"
                               for note in notes)
    if not result["nodes"]:
        result["warnings"].append(f"No rotation snap found at {start_frame}-{end_frame}.")
    return result


def get_end_joints(scene, nodes):
    """Resolves the reported joints, keeping only the lowest one of each chain.

    A "left forearm" offender names the forearm and the hand; the hand's roll around the forearm
    bone is the one that is measured and repaired.

    Args:
        scene (RepairScene): Scene access.
        nodes (list): Names, labels, or role keys.

    Returns:
        list: Node paths whose children are not in the list.
    """
    node_paths = require_nodes(scene, nodes, "twist_rebuild")
    parents = set()
    for node_path in node_paths:
        parents.update(get_ancestors(scene, node_path)[1:])
    return [node_path for node_path in node_paths if node_path not in parents]


def get_roll_axis(positions):
    """Gets a joint's roll axis: the bone from its parent, in parent space.

    Args:
        positions (list): Local translation per frame.

    Returns:
        tuple or None: Unit axis, None when the joint sits on its parent.
    """
    count = float(max(1, len(positions)))
    average = [sum(position[axis] for position in positions) / count for axis in range(3)]
    length = math.sqrt(sum(value * value for value in average))
    if length < transform_math.SMALL_NUMBER:
        return None
    return tuple(value / length for value in average)


def plan_twist_changes(mode, rolls, span_start, span_end, params):
    """Plans the roll changes of one joint.

    Args:
        mode (str): "align" or "smooth".
        rolls (list): Roll per frame in degrees.
        span_start (int): First frame index of the span.
        span_end (int): Last frame index of the span.
        params (dict): twist_rebuild parameters.

    Returns:
        tuple: ({frame index: roll added in degrees}, [description]).
    """
    if mode == "align":
        return rotation_twist.plan_roll_alignment(rolls, span_start, span_end,
                                                  flip_angle=float(params.get("flip_angle", 90.0)))
    return rotation_twist.plan_roll_smoothing(rolls, span_start, span_end,
                                              median_radius=int(params.get("median_radius", 4)),
                                              smooth_radius=int(params.get("smooth_radius", 2)),
                                              margin=int(params.get("margin", 6)),
                                              blend=int(params.get("blend", 3)))


def get_twist_window(scene, mode, start_frame, end_frame, params):
    """Gets the frames sampled for a twist repair.

    Args:
        scene (RepairScene): Scene access.
        mode (str): "align" (the whole clip, to find the usual roll) or "smooth".
        start_frame (int): First frame of the span.
        end_frame (int): Last frame of the span.
        params (dict): twist_rebuild parameters.

    Returns:
        tuple: (first frame, last frame).
    """
    clip_start, clip_end = get_clip_range(scene)
    if mode == "align":
        return clip_start, clip_end
    reach = int(params.get("margin", 6)) + int(params.get("median_radius", 4)) + int(params.get("smooth_radius", 2))
    return max(clip_start, start_frame - reach), min(clip_end, end_frame + reach)


def twist_rebuild(scene, frames, nodes, params):
    """Repairs the roll of the reported joints around their bone, keeping their swing.

    ``mode`` "align" (long flips, often from the clip's start): every stretch whose roll sits at
    least ``flip_angle`` away from the clip's usual roll and touches the span is rolled back by its
    own median offset. ``mode`` "smooth" (noisy roll from lost markers): the roll around the span is
    median-filtered and smoothed, ramping in and out over ``blend`` frames.

    Args:
        scene (RepairScene): Scene access.
        frames (tuple): (start, end) frames.
        nodes (list): Reported joints (the lowest joint of each chain is repaired).
        params (dict): mode, flip_angle, median_radius, smooth_radius, margin, blend.

    Returns:
        dict: Fix result with "notes" (what was done per joint).
    """
    start_frame, end_frame = int(frames[0]), int(frames[1])
    mode = str(params.get("mode") or "align").lower()
    if mode not in TWIST_MODES:
        raise ValueError(f'twist_rebuild "mode" must be one of {", ".join(TWIST_MODES)}, not "{mode}".')
    window_start, window_end = get_twist_window(scene, mode, start_frame, end_frame, params)
    result = build_result(frames, [])
    result["notes"] = []
    for node_path in get_end_joints(scene, nodes):
        data = sample_local_series(scene, [node_path], window_start, window_end)[node_path]
        axis = get_roll_axis(data["positions"])
        if axis is None:
            result["warnings"].append(f"{node_path.split('|')[-1]} sits on its parent: no bone to roll around.")
            continue
        rows_list = [transform_math.split_matrix(matrix)[0] for matrix in data["matrices"]]
        rolls = [rotation_twist.get_twist_angle(rows, axis) for rows in rows_list]
        changes, notes = plan_twist_changes(mode, rolls, start_frame - window_start, end_frame - window_start,
                                            params)
        if not changes:
            continue
        quaternions = list(data["quaternions"])
        for index, degrees in changes.items():
            quaternions[index] = transform_math.rows_to_quaternion(
                rotation_twist.apply_roll(rows_list[index], axis, degrees))
        add_key_result(result, key_local_series(scene, node_path, window_start, sorted(changes),
                                                data["matrices"], quaternions, data["positions"], ("rotate",)))
        result["nodes"].append(node_path)
        for note in notes:
            action, span = note.split(" ")
            first, last = (int(value) + window_start for value in span.split("-"))
            result["notes"].append(f"{node_path.split('|')[-1]}: {action} {first}-{last}")
    if not result["nodes"]:
        result["warnings"].append(f"No roll to repair at {start_frame}-{end_frame}.")
    return result
