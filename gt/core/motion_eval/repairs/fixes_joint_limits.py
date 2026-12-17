"""Rebuild short rotation excursions relative to a moving parent."""

from .. import math_utils
from . import transform_math
from .fixes_common import add_key_result, build_result
from .rotation_glitches import get_quaternion_angle


def plan_joint_cleanup(values, rotations, fps, max_seconds=1.0):
    """Bridges short excursions between measured clean local orientations.

    Args:
        values (list): Relative excursions, with None for missing measurements.
        rotations (list): Local joint quaternions in frame order.
        fps (float): Sampling frequency.
        max_seconds (float): Longest suspect interval to replace.

    Returns:
        list: Inclusive start index and replacement rotations for each safe region.
    """
    padding = max(2, round(0.25 * fps))
    spans = []
    for first, last in math_utils.find_runs([value is not None and value >= 1.0 for value in values]):
        if first == last:
            continue
        if spans and first - spans[-1][1] <= 2 * padding:
            spans[-1][1] = last
        else:
            spans.append([first, last])
    regions = []
    for first, last in spans:
        start, end = first - padding, last + padding
        if start < 0 or end >= len(values) or last - first + 1 > max_seconds * fps:
            continue
        if None in values[start:end + 1] or max(values[start], values[end]) > 0.85:
            continue
        original = rotations[start:end + 1]
        if get_quaternion_angle(original[0], original[-1]) > 90.0:
            continue
        proposed = [original[0]]
        for index in range(start + 1, end):
            weight = math_utils.smoothstep(min(index - start, end - index, padding) / padding)
            target = transform_math.slerp(original[0], original[-1], (index - start) / (end - start))
            proposed.append(transform_math.slerp(rotations[index], target, weight))
        proposed.append(original[-1])
        peak = max(map(get_quaternion_angle, proposed, proposed[1:]))
        if peak <= max(900.0 / fps, max(map(get_quaternion_angle, original, original[1:]))):
            regions.append((start + 1, proposed[1:-1]))
    return regions


def apply_regions(scene, result, node, frames, start_frame, local, regions):
    """Keys rotations only inside the requested range.

    Args:
        scene (RepairScene): Host access.
        result (dict): Accumulates applied changes.
        node (str): Joint path.
        frames (tuple): Allowed frame range.
        start_frame (int): First sample frame.
        local (list): Original local matrices.
        regions (list): Proposed local rotation segments.
    """
    for start, changes in regions:
        first = start_frame + start
        last = first + len(changes) - 1
        if first < frames[0] or last > frames[1]:
            continue
        matrices = [transform_math.replace_rotation(local[index], rotation)
                    for index, rotation in enumerate(changes, start)]
        keyed = scene.host.key_local_transforms(node, list(range(first, last + 1)), matrices, ("rotate",))
        add_key_result(result, keyed)
        if node not in result["nodes"]:
            result["nodes"].append(node)
        result["notes"].append(f"{node} frames {first}-{last}")


def rotation_distances(rotations):
    """Measures rotation from a representative pose independent of rig axes.

    Args:
        rotations (list): Relative unit quaternions.

    Returns:
        list: Angular distance in degrees from a robust sampled center.
    """
    # Bound the cost on long clips. Select an actual pose, ignoring quaternion sign.
    samples = rotations[::max(1, (len(rotations) + 62) // 63)]
    center = min(samples, key=lambda pose: math_utils.median(
        [get_quaternion_angle(pose, other) for other in samples]))
    return [get_quaternion_angle(center, rotation) for rotation in rotations]


def relative_series(matrices, node, reference):
    """Computes a joint's transforms in a moving reference space.

    Args:
        matrices (dict): Sampled world transforms by path.
        node (str): Joint path.
        reference (str): Reference path.

    Returns:
        tuple: Relative matrices and corresponding rotations.
    """
    local = [transform_math.local_from_world(child, parent)
             for child, parent in zip(matrices[node], matrices[reference])]
    return local, [transform_math.matrix_to_quaternion(matrix) for matrix in local]


def joint_limit_cleanup(scene, frames, nodes, params):
    """Repairs brief neck, head or ankle rotations with reliable neighbors.

    Args:
        scene (RepairScene): Host access with skeleton roles.
        frames (tuple): Allowed frame range.
        nodes (list): Selected roles or paths, empty for all in the group.
        params (dict): Group and maximum duration.

    Returns:
        dict: Applied rotation keys and repaired spans.
    """
    groups = {"head": ("neck", "head"), "feet": ("left_foot", "right_foot")}
    roles = groups[params.get("group", "head")]
    result = build_result(frames, [])
    result["notes"] = []
    first, last = [round(value) for value in scene.host.get_time_range("playback")]
    torso = scene.roles.get("chest") or scene.roles.get("spine")
    for role in roles:
        node = scene.roles.get(role)
        if not node or (nodes and node not in nodes and role not in nodes):
            continue
        parent = scene.get_parent(node)
        if not parent or (role.endswith("_foot") and parent != scene.roles.get(role.replace("_foot", "_leg"))):
            continue
        # Resample after neck repair so the head never compensates twice.
        reference = torso if role == "head" and torso and torso != node else parent
        matrices, _ = scene.sample([node, reference], first, last)
        local, rotations = relative_series(matrices, node, parent)
        if not rotations:
            continue
        # Generous screening thresholds, not anatomical hard stops.
        threshold = 110.0 if role.endswith("_foot") else 105.0
        values = [angle / threshold for angle in rotation_distances(rotations)]
        if reference != parent:
            _, combined = relative_series(matrices, node, reference)
            values = [max(value, angle / 125.0) for value, angle in zip(values, rotation_distances(combined))]
        regions = plan_joint_cleanup(values, rotations, scene.host.get_fps(), float(params.get("max_seconds", 1.0)))
        apply_regions(scene, result, node, frames, first, local, regions)
    return result
