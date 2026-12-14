"""Bounded support-foot and pelvis corrections using the existing two-bone solver."""

from .. import math_utils
from . import fixes_feet, lock_timing, solvers, support_solvers, transform_math
from .fixes_common import add_key_result, build_result, creates_hitch, get_parent_matrices


def support_lock(scene, frames, nodes, params):
    """Holds the specified contact through a support interval.

    Args:
        scene (RepairScene): Active scene.
        frames (tuple): Bounded correction window.
        nodes (list): Optional leg chain.
        params (dict): Side, marker and pin options.

    Returns:
        dict: Keying result.
    """
    if not nodes and params.get("side") not in ("left", "right"):
        raise ValueError("Support Lock requires a support side or a leg chain.")
    if params.get("compensate"):
        return correct_body(scene, frames, params, vertical=False)
    return fixes_feet.foot_lock(scene, frames, nodes, params)


def weight_transfer(scene, frames, nodes, params):
    """Holds the outgoing foot through a support gap until the receiving contact.

    Args:
        scene (RepairScene): Active scene.
        frames (tuple): Allowed correction window.
        nodes (list): Optional leg chain.
        params (dict): Outgoing side and transfer timing.

    Returns:
        dict: Keying result.
    """
    settings = dict(params, pin_height=True, step_lift=False, pin_at="anchor")
    event = settings.get("_contact") or {}
    if params.get("toe_release"):
        if event.get("transfer_frames") != list(frames) or event.get("marker") != "toe":
            raise ValueError("Toe release requires a measured toe contact and its original transfer window.")
        settings.update(side=event["side"], marker="toe")
        return correct_body(scene, frames, settings, vertical=False)
    if event.get("frames"):
        start, end = event["frames"]
        landing = event.get("landing_frame", end + 1)
        release = min(frames[1] - 3, max(end, landing - 1))
        settings["blend_in"] = max(2, start - frames[0] - 1)
        settings["blend_out"] = max(2, frames[1] - release - 1)
        if params.get("use_landing"):
            settings.update(pin_at="end", blend_in=2)
            settings["blend_out"] = max(2, frames[1] - end - 1)
    return support_lock(scene, frames, nodes, settings)


def pelvis_stabilize(scene, frames, nodes, params):
    """Blends a local pelvis height excursion while preserving both ankle targets.

    Args:
        scene (RepairScene): Active scene.
        frames (tuple): Bounded correction window.
        nodes (list): Reserved for explicit recipes.
        params (dict): Correction limits.

    Returns:
        dict: Keying result.
    """
    return correct_body(scene, frames, params, vertical=True)


def correct_body(scene, frames, params, vertical):
    """Preflights both legs against a small pelvis edit before keying any channel.

    Args:
        scene (RepairScene): Active scene.
        frames (tuple): Bounded correction window.
        params (dict): Limits, supporting side and marker.
        vertical (bool): Stabilize height or compensate for planar drift.

    Returns:
        dict: Key count and rejection reasons.
    """
    first, last = map(int, frames)
    count = last - first + 1
    result = build_result(frames, [])
    low, high = scene.host.get_time_range("playback")
    if count < 7 or first < low or last > high:
        result["warnings"].append("Body correction requires seven or more frames within playback.")
        return result
    body = scene.resolve_node("hips")
    legs = fixes_feet.resolve_legs(scene, [], {"side": "auto"})
    if len(legs) != 2 or any(scene.get_parent(leg[0]) != body for leg in legs):
        raise ValueError("Body correction requires two direct leg chains below the pelvis.")
    nodes = [body] + [node for leg in legs for node in leg]
    part = params.get("marker", "foot")
    if part == "auto":
        part = (params.get("_contact") or {}).get("marker", "foot")
    marker = body if vertical else scene.resolve_node(f"{params['side']}_{part}")
    matrices, parents = scene.sample(nodes + [marker], first, last)
    up_axis = scene.get_up_axis()
    up_index = solvers.get_axis_index(up_axis)
    weights = lock_timing.bounded_weights(count, 3, 3)
    transfer = params.get("toe_release")
    support = None if vertical else scene.roles.get(f"{params['side']}_foot")
    thigh, knee, foot = next((leg for leg in legs if leg[2] == support), legs[0])
    reference = sum(math_utils.distance(math_utils.matrix_position(matrices[parent][0]),
                                        math_utils.matrix_position(matrices[child][0]))
                    for parent, child in ((thigh, knee), (knee, foot)))
    limit = float(params["max_body_ratio"])
    positions = scene.get_positions(matrices[marker])
    if transfer:
        if foot != support:
            raise ValueError("Transfer requires a mapped support leg.")
        trajectory, offsets = support_solvers.toe_transfer(
            scene.get_positions(matrices[foot]), positions, scene.get_positions(matrices[thigh]),
            first, params["_contact"], up_index, reference, scene.host.get_fps(), limit)
        if not trajectory:
            result["warnings"].append("Toe transfer exceeds available support or reach.")
            return result
        weights = [1.0] * count
    else:
        maximum = min(0.05, max(0.0, limit)) * reference
        strength = min(1.0, max(0.0, float(params["strength"])))
        offsets = support_solvers.body_offsets(positions, up_index, maximum, weights, strength, vertical)
        if max(map(math_utils.length, offsets)) < 1e-6:
            result["warnings"].append("No pelvis correction required.")
            return result
    worlds = {node: [] for node in nodes}
    for index, offset in enumerate(offsets):
        original = matrices[body][index]
        point = math_utils.add(math_utils.matrix_position(original), offset)
        worlds[body].append(transform_math.replace_position(original, point))
    for thigh, knee, foot in legs:
        ankles = scene.get_positions(matrices[foot])
        targets = ankles
        if foot == support:
            targets = trajectory if transfer else support_solvers.marker_targets(
                ankles, positions, first, params, up_axis)
        bend = None
        for index, offset in enumerate(offsets):
            shifted = []
            for node in (thigh, knee, foot):
                matrix = matrices[node][index]
                position = math_utils.add(math_utils.matrix_position(matrix), offset)
                shifted.append(transform_math.replace_position(matrix, position))
            target = math_utils.lerp(ankles[index], targets[index], weights[index])
            upper, lower, ankle, bend = solvers.solve_leg_matrices(
                *shifted, target, bend)
            if math_utils.distance(math_utils.matrix_position(ankle), target) > reference * 0.001:
                result["warnings"].append("Pelvis adjustment would exceed leg reach.")
                return result
            for node, matrix in zip((thigh, knee, foot), (upper, lower, ankle)):
                worlds[node].append(matrix)
        if not vertical and support_solvers.release_snap(
                ankles, scene.get_positions(worlds[foot]), reference, scene.host.get_fps()):
            result["warnings"].append("Pelvis adjustment would snap a planted foot back into place.")
            return result
        if creates_hitch(scene.get_positions(matrices[knee]), scene.get_positions(worlds[knee]), reference):
            result["warnings"].append("Pelvis adjustment would create a knee hitch.")
            return result
    scene.host.prepare_bounded_keying(nodes, first, last)
    keyed = list(range(first + 2, last - 1))
    for node in nodes:
        parent = parents.get(node)
        parent_worlds = worlds[parent] if parent in worlds else get_parent_matrices(matrices, parent, count)
        channels = ("translate",) if node == body else ("rotate",)
        add_key_result(result, scene.key_world_matrices(node, keyed, worlds[node][2:-2], parent_worlds[2:-2], channels))
    result["nodes"] = nodes
    return result
