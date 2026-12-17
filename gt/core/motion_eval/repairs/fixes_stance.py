"""Apply a coordinated stance correction using one cached sample and two-bone IK."""

from .. import checks_base, math_utils, presets
from . import solvers, stance, transform_math
from .fixes_common import add_key_result, build_result
from .fixes_feet import resolve_legs

MARKERS = ("foot", "heel", "toe")
SIDES = ("left", "right")


def _measure(sample, check, params):
    """Recomputes contact intervals after changes to cached matrices.

    Args:
        sample (dict): Current world matrix sample.
        check (str): Support check to measure.
        params (dict): Fix parameters including evaluation settings.

    Returns:
        tuple: Motion data and raw check result.
    """
    data = checks_base.MotionData(sample, mode=checks_base.MODE_BIPED, settings=params.get("settings"))
    parameters = presets.get_check_defaults(check)["parameters"]
    parameters.update(params.get(check) or {})
    function = presets.get_check(check).function
    return data, function(data, parameters)


def _solve(data, side, changes):
    """Reposes a leg while preserving foot orientation and marker offsets.

    Args:
        data (MotionData): Mutable repair sample, discarded after each pass.
        side (str): Body side.
        changes (dict): Index to Y-up ankle displacement.
    """
    tracks = [data.get_matrices(data.roles[f"{side}_{part}"]) for part in ("up_leg", "leg", *MARKERS)]
    for index, shift in changes.items():
        upper, lower, ankle = [track[index] for track in tracks[:3]]
        if data.up_axis == "z":
            shift = (shift[0], -shift[2], shift[1])
        target = math_utils.add(ankle[12:15], shift)
        thigh, knee, foot, _ = solvers.solve_leg_matrices(upper, lower, ankle, target)
        delta = math_utils.subtract(foot[12:15], ankle[12:15])
        tracks[0][index], tracks[1][index], tracks[2][index] = thigh, knee, foot
        for track in tracks[3:]:
            marker = track[index]
            track[index] = transform_math.replace_position(marker, math_utils.add(marker[12:15], delta))


def _adjust_legs(sample, params, arcs, blocked=None):
    """Separates short steps or stabilizes the remaining support intervals.

    Args:
        sample (dict): World matrix sample to adjust in place.
        params (dict): Fix settings.
        arcs (bool): True for the first pass and False for the second.
        blocked (dict, optional): Arc weights around new contact flicker.

    Returns:
        dict: Edited frame indexes by side.
    """
    data, result = _measure(sample, "planted_foot_drift", params)
    edited = {}
    for side in SIDES:
        tracks = {part: data.get_role_positions(f"{side}_{part}") for part in MARKERS}
        spans = {tuple(frame - data.start_frame for frame in event["contact_frames"]): event["marker"]
                 for event in result.contact_events if event["side"] == side}
        reference = data.get_reference_length()
        if arcs:
            changes = stance.step_arcs(list(tracks.values()), list(spans), reference, data.fps, params["clearance"])
        else:
            changes = stance.stance_offsets(tracks, spans, reference * params["limit"], params["strength"],
                                            max(1, round(data.fps * 0.23)))
        if arcs and blocked:
            changes = {index: math_utils.scale(vector, blocked.get(index, 1.0))
                       for index, vector in changes.items() if blocked.get(index, 1.0)}
        _solve(data, side, changes)
        edited[side] = set(changes)
    return edited


def _lower_hips(sample, params, blocked=None):
    """Settles brief gaps in support before identifying foot plants.

    Args:
        sample (dict): Cached biped sample.
        params (dict): Fix settings.
        blocked (dict, optional): Neighborhoods to preserve during the retry.

    Returns:
        list: Edited sample indexes.
    """
    data, result = _measure(sample, "loss_of_support", params)
    spans = [tuple(frame - data.start_frame for frame in event["frames"])
             for event in result.contact_events if event["kind"] == "brief_hover"]
    if blocked:
        spans = [(start, end) for start, end in spans if not any(index in blocked for index in range(start, end + 1))]
    tracks = [data.get_role_positions(f"{side}_{part}") for side in SIDES for part in MARKERS]
    drops = stance.hover_offsets(tracks, spans, data.get_reference_length(), data.fps)
    axis = 14 if data.up_axis == "z" else 13
    for path in set(data.roles.values()):
        matrices = data.get_matrices(path)
        for index, drop in drops.items():
            matrices[index] = list(matrices[index])
            matrices[index][axis] -= drop
    return sorted(drops)


def _plan(sample, params):
    """Retries once without lifts or drops where the first candidate introduced contact flicker.

    Args:
        sample (dict): Mutable scene sample.
        params (dict): Fix and check parameters.

    Returns:
        tuple: Edited hips, step arc and stance indexes.
    """
    original = {path: list(node["matrices"]) for path, node in sample["nodes"].items()}
    _, before = _measure(sample, "contact_flicker", params)
    hips = _lower_hips(sample, params) if params["settle"] else []
    arcs = _adjust_legs(sample, params, True)
    pins = _adjust_legs(sample, params, False)
    _, after = _measure(sample, "contact_flicker", params)
    introduced = after.flagged - before.flagged
    if not introduced:
        return hips, arcs, pins
    for path, matrices in original.items():
        sample["nodes"][path]["matrices"][:] = matrices
    margin = max(2, round(sample["fps"] * 0.13))
    blocked = {}
    for frame in introduced:
        for offset in range(-margin - 1, margin + 2):
            weight = math_utils.smoothstep((abs(offset) - 2) / margin)
            index = frame + offset
            blocked[index] = min(weight, blocked.get(index, 1.0))
    hips = _lower_hips(sample, params, blocked) if params["settle"] else []
    arcs = _adjust_legs(sample, params, True, blocked)
    return hips, arcs, _adjust_legs(sample, params, False)


def stance_cleanup(scene, frames, nodes, params):
    """Separates shuffles from planted drift and keys only the mapped legs and optional hips.

    Args:
        scene (RepairScene): Scene with a mapped biped.
        frames (tuple): Inclusive evaluation interval.
        nodes (list): Empty because both legs are resolved by role.
        params (dict): Registry parameters.

    Returns:
        dict: Keying summary.
    """
    if nodes or scene.get_up_axis() not in ("y", "z"):
        raise ValueError("Stance cleanup needs mapped roles and Y or Z up.")
    for key, maximum in (("limit", 0.06), ("clearance", 0.08), ("strength", 1.0)):
        if not 0 <= params[key] <= maximum:
            raise ValueError(f"{key} must be between zero and {maximum}.")
    roles = scene.roles
    required = ["hips"] + [f"{side}_{part}" for side in SIDES for part in ("up_leg", "leg", *MARKERS)]
    if not all(roles.get(role) for role in required) or len({roles[role] for role in required}) != len(required):
        raise ValueError("Stance cleanup requires distinct hips, legs, feet, toes and heels.")
    legs = {side: resolve_legs(scene, [], {"side": side})[0] for side in SIDES}
    start, end = frames
    matrices, parents = scene.sample(list(roles.values()), start, end)
    sample = {"fps": scene.host.get_fps(), "start_frame": start, "frame_count": end - start + 1,
              "up_axis": scene.get_up_axis(), "meters_per_unit": scene.host.get_meters_per_unit(), "roles": roles,
              "nodes": {path: {"matrices": matrices[path], "parent": parents[path]} for path in roles.values()}}
    hips, arcs, pins = _plan(sample, params)
    result = build_result(frames, [])
    edits = [(roles["hips"], hips, ("translate",))]
    for side, leg in legs.items():
        indexes = sorted(arcs[side] | pins[side])
        edits.extend((path, indexes, ("rotate",)) for path in leg)
    for path, indexes, channels in edits:
        if not indexes:
            continue
        parent = parents[path]
        worlds = [matrices[path][index] for index in indexes]
        parent_worlds = [matrices[parent][index] if parent else None for index in indexes]
        keyed = scene.key_world_matrices(path, [start + index for index in indexes], worlds, parent_worlds, channels)
        add_key_result(result, keyed)
        result["nodes"].append(path)
    return result
