"""
Body fixes: speed_clamp (travel faster than a sprint), airborne_arc (jumps that do not fall like a
body under gravity), and leg_spread (legs that pass through each other).

Every fix has the signature ``fix(scene, frames, nodes, params)`` (see fixes.py).
"""

import math

from .. import math_utils
from . import body_solvers
from . import solvers
from . import transform_math
from .fixes_common import add_key_result
from .fixes_common import build_result
from .fixes_common import get_parent_matrices
from .fixes_feet import LEG_ROLES

GRAVITY_METERS = 9.81
SPEED_CONTEXT_SECONDS = 0.5


def resolve_body(scene, nodes):
    """Resolves the node that carries the body (the first given node, or the hips role).

    Args:
        scene (RepairScene): Scene access.
        nodes (list): Optional nodes; offender labels such as "hips" or "Hips (hips)" work.

    Returns:
        str: Node path.
    """
    return scene.resolve_node(nodes[0] if nodes else "hips")


def key_body_positions(scene, body, frames, matrices, parent_matrices, positions):
    """Keys a body node so it reaches new world positions (rotation unchanged).

    Args:
        scene (RepairScene): Scene access.
        body (str): Node path.
        frames (list): Frame per index.
        matrices (list): Original world matrices per index.
        parent_matrices (list): Parent world matrices per index (None for a top node).
        positions (list): New world positions per index (None leaves the frame alone).

    Returns:
        dict: Host keying result.
    """
    keyed_frames, worlds, parents = [], [], []
    for frame, matrix, parent, position in zip(frames, matrices, parent_matrices, positions):
        if position is None:
            continue
        keyed_frames.append(frame)
        worlds.append(transform_math.replace_position(matrix, position))
        parents.append(parent)
    if not keyed_frames:
        return {"keys": 0, "warnings": []}
    return scene.key_world_matrices(body, keyed_frames, worlds, parents, ("translate",))


def speed_clamp(scene, frames, nodes, params):
    """Slows the body's travel inside the span down to the speed around it.

    The ground-plane step of every span frame is capped at ``factor`` times the median step in the
    frames around the span; height and direction are kept. With ``carry`` the distance removed is
    taken off every later frame too, so the rest of the clip keeps its shape (it ends closer to the
    start), instead of the body racing back at the end of the span.

    Args:
        scene (RepairScene): Scene access.
        frames (tuple): (start, end) frames.
        nodes (list): Optional [body node]; defaults to the hips role.
        params (dict): factor, max_step, carry.

    Returns:
        dict: Fix result.
    """
    start_frame, end_frame = int(frames[0]), int(frames[1])
    body = resolve_body(scene, nodes)
    up_index = solvers.get_axis_index(scene.get_up_axis())
    clip_start, clip_end = (int(round(value)) for value in scene.host.get_time_range("playback"))
    context = max(2, int(round(SPEED_CONTEXT_SECONDS * scene.host.get_fps())))
    carry = bool(params.get("carry", True))
    window_start = max(clip_start, start_frame - context - 1)
    window_end = clip_end if carry else min(clip_end, end_frame + context + 1)
    matrices, parents = scene.sample([body], window_start, window_end)
    positions = scene.get_positions(matrices[body])
    span_start, span_end = start_frame - window_start, end_frame - window_start
    max_step = params.get("max_step")
    if max_step in (None, ""):
        max_step = body_solvers.get_context_step(positions, span_start, span_end, context, up_index) * \
            max(0.1, float(params.get("factor", 1.2)))
    new_positions = body_solvers.clamp_planar_speed(positions, span_start, span_end, float(max_step), up_index,
                                                    carry)
    changed = [new if math_utils.distance(new, old) > 1e-9 else None for new, old in zip(new_positions, positions)]
    frame_count = window_end - window_start + 1
    result = build_result(frames, [body])
    result["max_step"] = float(max_step)
    result["removed"] = math_utils.planar_distance(new_positions[-1], positions[-1]) if carry else 0.0
    add_key_result(result, key_body_positions(
        scene, body, list(range(window_start, window_end + 1)), matrices[body],
        get_parent_matrices(matrices, parents.get(body), frame_count), changed))
    return result


def airborne_arc(scene, frames, nodes, params):
    """Makes the body rise and fall like a free fall between take-off and landing.

    The heights of the frames inside the span are replaced by a parabola under gravity that starts
    at the take-off frame (just before the span) and ends at the landing frame (just after it).
    The ground-plane path is not changed. A span so long that the arc would rise higher than
    ``max_apex`` meters is left alone: that is a body hanging in the air, not a jump (lower it with
    ground_snap instead).

    Args:
        scene (RepairScene): Scene access.
        frames (tuple): (start, end) airborne frames.
        nodes (list): Optional [body node]; defaults to the hips role.
        params (dict): strength, gravity (meters per second squared), max_apex (meters).

    Returns:
        dict: Fix result with the "apex" height above the take-off/landing line.
    """
    start_frame, end_frame = int(frames[0]), int(frames[1])
    body = resolve_body(scene, nodes)
    up_index = solvers.get_axis_index(scene.get_up_axis())
    fps = scene.host.get_fps()
    gravity = float(params.get("gravity", GRAVITY_METERS)) / max(1e-9, scene.host.get_meters_per_unit())
    strength = min(1.0, max(0.0, float(params.get("strength", 1.0))))
    window_start, window_end = start_frame - 1, end_frame + 1
    meters_per_unit = max(1e-9, scene.host.get_meters_per_unit())
    apex = body_solvers.get_apex_height(window_end - window_start + 1, gravity, fps)
    max_apex = params.get("max_apex")
    if max_apex not in (None, "") and apex * meters_per_unit > float(max_apex):
        result = build_result(frames, [])
        result["apex"] = apex
        result["warnings"].append(f"Skipped {start_frame}-{end_frame}: a free fall this long would rise "
                                  f"{apex * meters_per_unit:.2f} m (more than {float(max_apex):g} m); the body hangs "
                                  f"in the air instead of jumping.")
        return result
    matrices, parents = scene.sample([body], window_start, window_end)
    positions = scene.get_positions(matrices[body])
    heights = body_solvers.build_ballistic_heights(positions[0][up_index], positions[-1][up_index], len(positions),
                                                   gravity, fps)
    new_positions = [None] * len(positions)
    for index in range(1, len(positions) - 1):
        position = list(positions[index])
        position[up_index] += (heights[index] - position[up_index]) * strength
        new_positions[index] = tuple(position)
    result = build_result(frames, [body])
    result["apex"] = body_solvers.get_apex_height(len(positions), gravity, fps)
    add_key_result(result, key_body_positions(
        scene, body, list(range(window_start, window_end + 1)), matrices[body],
        get_parent_matrices(matrices, parents.get(body), len(positions)), new_positions))
    return result


def get_leg_paths(scene):
    """Resolves both legs.

    Args:
        scene (RepairScene): Scene access.

    Returns:
        dict: Side to [thigh, knee, foot] node paths.
    """
    legs = {}
    for side in ("left", "right"):
        legs[side] = [scene.resolve_node(role.format(side=side)) for role in LEG_ROLES]
    return legs


def get_forward(hip_left, hip_right, up_index):
    """Gets a horizontal direction perpendicular to the hips (front or back; the sign does not matter).

    Args:
        hip_left (tuple): Left hip position.
        hip_right (tuple): Right hip position.
        up_index (int): Up axis index.

    Returns:
        tuple: Unit direction.
    """
    up = [0.0, 0.0, 0.0]
    up[up_index] = 1.0
    lateral = math_utils.subtract(hip_left, hip_right)
    return math_utils.normalize(math_utils.cross(up, lateral)) or (0.0, 0.0, 1.0)


def leg_spread(scene, frames, nodes, params):
    """Turns both legs outward until they stop passing through each other.

    "swivel" turns each knee around its hip-to-ankle line: hips, ankles, and foot rotations stay
    exactly where they were, so planted feet do not move (knees that knock while the feet are
    apart). "abduct" turns the whole leg out at the hip around the forward axis, which also moves
    the foot (feet that cross); with ``hold`` the angle is the largest one the span needs, held
    over the span so a planted foot shifts once at the blend instead of sliding. The angle opens
    ``gap_ratio`` (a fraction of leg length, shins scaled thinner) between every thigh and shin pair,
    on the span and on its blend frames, so clearing one pair never closes another.

    Args:
        scene (RepairScene): Scene access (needs leg roles).
        frames (tuple): (start, end) frames.
        nodes (list): Offender labels such as "left thigh / right shin" (unused; all leg pairs are checked).
        params (dict): mode, gap_ratio, max_angle, blend, smooth, hold.

    Returns:
        dict: Fix result with the largest "angle" in degrees and "reached" (False when max_angle was not
            enough).
    """
    start_frame, end_frame = int(frames[0]), int(frames[1])
    mode = str(params.get("mode") or "swivel").lower()
    if mode not in body_solvers.LEG_MODES:
        raise ValueError(f'leg_spread "mode" must be one of {", ".join(body_solvers.LEG_MODES)}, not "{mode}".')
    legs = get_leg_paths(scene)
    up_index = solvers.get_axis_index(scene.get_up_axis())
    blend = max(0, int(params.get("blend", 4)))
    smooth = max(0, int(params.get("smooth", 2)))
    max_angle = math.radians(max(1.0, float(params.get("max_angle", 35.0))))
    window_start, window_end = start_frame - blend, end_frame + blend
    all_nodes = legs["left"] + legs["right"]
    matrices, parents = scene.sample(all_nodes, window_start, window_end)
    frame_count = window_end - window_start + 1
    positions = dict((node, scene.get_positions(matrices[node])) for node in all_nodes)
    leg_length = (math_utils.distance(positions[legs["left"][0]][0], positions[legs["left"][1]][0]) +
                  math_utils.distance(positions[legs["left"][1]][0], positions[legs["left"][2]][0]))
    min_gap = float(params.get("gap_ratio", 0.08)) * leg_length
    pairs = body_solvers.ALL_SEGMENT_PAIRS

    def get_frame_legs(index):
        """Gets both legs' joint positions and the forward direction at one window index.

        Args:
            index (int): Window index.

        Returns:
            tuple: ({side: {"hip", "knee", "ankle"}}, forward direction).
        """
        frame_legs = dict((side, {"hip": positions[path[0]][index], "knee": positions[path[1]][index],
                                  "ankle": positions[path[2]][index]}) for side, path in legs.items())
        return frame_legs, get_forward(frame_legs["left"]["hip"], frame_legs["right"]["hip"], up_index)

    span_start, span_end = blend, blend + end_frame - start_frame
    # Every window frame is solved, so a blend frame never ends up closer than it needs to be.
    needed = [0.0] * frame_count
    reached = True
    for index in range(frame_count):
        frame_legs, forward = get_frame_legs(index)
        needed[index], frame_reached = body_solvers.find_leg_angle(frame_legs, pairs, min_gap, max_angle,
                                                                   math.radians(1.0), mode, forward)
        reached = reached and frame_reached
    if params.get("hold", mode == "abduct"):
        # The blend weights ease the held angle in and out; the span itself gets the full peak.
        shaped = [max(needed or [0.0])] * frame_count
    else:
        shaped = body_solvers.spread_angles(needed, smooth)
    weights = solvers.build_blend_weights(frame_count, span_start, span_end, blend)
    angles = [max(needed[index], shaped[index] * weights[index]) for index in range(frame_count)]
    result = build_result(frames, [])
    result["angle"] = math.degrees(max(angles) if angles else 0.0)
    result["reached"] = reached
    if result["angle"] <= 0.0:
        result["warnings"].append(f"The legs are already apart in {start_frame}-{end_frame}.")
        return result
    if not reached:
        result["warnings"].append(f"{math.degrees(max_angle):g} degrees did not open the gap in "
                                  f"{start_frame}-{end_frame}.")
    keyed = dict((side, {"frames": [], "thighs": [], "thigh_parents": [], "feet": [], "foot_parents": []})
                 for side in legs)
    for index in range(frame_count):
        angle = angles[index]
        if angle <= 0.0:
            continue
        frame_legs, forward = get_frame_legs(index)
        _, turns = body_solvers.turn_legs_outward(frame_legs, mode, forward, angle)
        for side, (thigh, knee, foot) in legs.items():
            axis, signed_angle = turns[side]
            if axis is None:
                continue
            half = signed_angle * 0.5
            turn = (axis[0] * math.sin(half), axis[1] * math.sin(half), axis[2] * math.sin(half), math.cos(half))
            rows, scale_values, position = transform_math.split_matrix(matrices[thigh][index])
            new_thigh = transform_math.join_matrix(
                transform_math.multiply_rows(rows, transform_math.quaternion_to_rows(turn)), scale_values, position)
            new_knee = transform_math.world_from_local(
                transform_math.local_from_world(matrices[knee][index], matrices[thigh][index]), new_thigh)
            side_keys = keyed[side]
            side_keys["frames"].append(window_start + index)
            side_keys["thighs"].append(new_thigh)
            side_keys["thigh_parents"].append(get_parent_matrices(matrices, parents.get(thigh), frame_count)[index])
            # The foot keeps its world rotation; only its rotate channels are keyed, so its position follows.
            side_keys["feet"].append(matrices[foot][index])
            side_keys["foot_parents"].append(new_knee)
    for side, (thigh, knee, foot) in legs.items():
        side_keys = keyed[side]
        if not side_keys["frames"]:
            continue
        add_key_result(result, scene.key_world_matrices(thigh, side_keys["frames"], side_keys["thighs"],
                                                        side_keys["thigh_parents"], ("rotate",)))
        add_key_result(result, scene.key_world_matrices(foot, side_keys["frames"], side_keys["feet"],
                                                        side_keys["foot_parents"], ("rotate",)))
        result["nodes"].extend([thigh, foot])
    return result
