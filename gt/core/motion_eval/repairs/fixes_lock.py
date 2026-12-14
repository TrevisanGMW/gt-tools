"""Foot-lock corrections confined to their reported issue intervals."""

from .. import math_utils
from . import lock_shaping
from . import lock_timing
from . import solvers
from . import support_solvers
from .fixes_common import HITCH_JUMP_FACTOR  # noqa: F401 (kept importable from here)
from .fixes_common import HITCH_MIN_JUMP  # noqa: F401
from .fixes_common import add_key_result
from .fixes_common import build_result
from .fixes_common import creates_hitch
from .fixes_common import get_parent_matrices

# Extra per-frame foot movement a lock may add over the fastest original step (fraction of leg length).
PEAK_STEP_ALLOWANCE = 0.01
# Extra total foot travel a lock may add (fraction of leg length): pinning a slow slide can lengthen
# the path by a few millimeters while easing on and off.
TRAVEL_ALLOWANCE = 0.02


def limit_target(hip, knee, ankle, target, max_extension):
    """Limits a correction without straightening a leg past its allowed reach.

    Existing source extension is preserved when it already exceeds the margin.

    Args:
        hip (tuple): Hip world position.
        knee (tuple): Knee world position.
        ankle (tuple): Original ankle world position.
        target (tuple): Proposed ankle world position.
        max_extension (float): Maximum fraction of combined bone length.

    Returns:
        tuple: Reach-safe target and whether the correction was limited.
    """
    length = math_utils.distance(hip, knee) + math_utils.distance(knee, ankle)
    maximum = max(math_utils.distance(hip, ankle), length * max_extension)
    if math_utils.distance(hip, target) <= maximum:
        return target, False
    lower, upper = 0.0, 1.0
    for unused_iteration in range(24):
        fraction = (lower + upper) * 0.5
        candidate = math_utils.lerp(ankle, target, fraction)
        if math_utils.distance(hip, candidate) <= maximum:
            lower = fraction
        else:
            upper = fraction
    return math_utils.lerp(ankle, target, lower), True


def motion_metrics(positions):
    """Measures total travel and the largest per-frame displacement.

    Args:
        positions (list): Sampled world positions.

    Returns:
        tuple: Total path length and largest step.
    """
    steps = [math_utils.distance(previous, current)
             for previous, current in zip(positions, positions[1:])]
    return sum(steps), max(steps or [0.0])


def resolve_shaping(params, fps, max_extension):
    """Resolves the reach-release and step-lift settings of a foot lock.

    Frame counts that are not given scale with the scene rate (defaults are for 30 fps).

    Args:
        params (dict): Foot-lock parameters.
        fps (float): Scene frames per second.
        max_extension (float): Hard reach limit, used when no release extension is given.

    Returns:
        dict: release_extension (None = off), release_frames, step_lift, step_min_frames,
            step_min_travel, step_height, step_max_height.

    Raises:
        ValueError: When the release extension is outside [0, 1].
    """
    scale = max(1.0, float(fps)) / 30.0

    def get_frames(name, default):
        """Reads a frame count, scaling the default to the scene rate.

        Args:
            name (str): Parameter name.
            default (int): Frames at 30 fps.

        Returns:
            int: Frames.
        """
        value = params.get(name)
        return max(0, int(round(default * scale if value in (None, "") else float(value))))

    release = params.get("release_extension")
    release = max_extension if release in (None, "") else float(release)
    if not 0.0 <= release <= 1.0:
        raise ValueError("release_extension must be between zero (off) and one.")
    return {
        "release_extension": release or None,
        "release_frames": get_frames("release_frames", 6),
        "step_lift": bool(params.get("step_lift", True)),
        "step_min_frames": get_frames("step_min_frames", 8),
        "step_min_travel": float(params.get("step_min_travel", 0.06)),
        "step_height": float(params.get("step_height", 0.3)),
        "step_max_height": float(params.get("step_max_height", 0.08)),
    }


def shape_weights(weights, hips, positions, targets, leg_lengths, shaping):
    """Eases a lock out of its pin wherever holding it would straighten the leg past its reach.

    Args:
        weights (list): Pin weights per frame.
        hips (list): Hip positions per frame.
        positions (list): Original ankle positions per frame.
        targets (list): Pin targets per frame.
        leg_lengths (list): Leg length per frame.
        shaping (dict): Result of resolve_shaping.

    Returns:
        tuple: (weights, number of frames released early).
    """
    if not shaping["release_extension"]:
        return list(weights), 0
    caps = lock_shaping.build_reach_caps(hips, positions, targets, leg_lengths, shaping["release_extension"])
    envelope = lock_shaping.anticipate_caps(caps, shaping["release_frames"])
    return lock_shaping.apply_envelope(weights, envelope)


def build_lifts(flat_targets, weights, up_index, leg_length, shaping):
    """Builds the step-lift arcs of a lock (none when step lifting is off).

    Args:
        flat_targets (list): Blended ankle targets per frame, before lifting.
        weights (list): Pin weights per frame.
        up_index (int): Vertical vector index.
        leg_length (float): Leg length.
        shaping (dict): Result of resolve_shaping.

    Returns:
        tuple: (lift per frame, step records).
    """
    if not shaping["step_lift"]:
        return [0.0] * len(flat_targets), []
    return lock_shaping.build_step_lift(
        flat_targets, weights, up_index, leg_length, shaping["step_min_frames"], shaping["step_min_travel"],
        shaping["step_height"], shaping["step_max_height"])


def leading_leg(scene, legs, matrices, up_index, side):
    """Selects a requested leading side or the foot initially moving least.

    Args:
        scene (RepairScene): Scene access.
        legs (list): Resolved leg chains.
        matrices (dict): Sampled world matrices.
        up_index (int): Vertical position index.
        side (str): auto, left or right.

    Returns:
        int: Leading leg index.

    Raises:
        ValueError: When the leading side is invalid.
    """
    if side not in ("auto", "left", "right"):
        raise ValueError('lead_side must be "auto", "left", or "right".')
    scores = []
    for leg in legs:
        positions = scene.get_positions(matrices[leg[2]])[:4]
        speed = sum(sum((current[axis] - previous[axis]) ** 2
                        for axis in range(3) if axis != up_index) ** 0.5
                    for previous, current in zip(positions, positions[1:]))
        name = leg[2].split("|")[-1].split(":")[-1].lower()
        preferred = (scene.roles.get(f"{side}_foot") == leg[2]
                     or side in name or name.endswith("_" + side[0]))
        scores.append((0 if side != "auto" and preferred else 1, speed))
    return min(range(len(legs)), key=scores.__getitem__)


def apply_foot_lock(scene, legs, frames, params):
    """Applies conservative corrections wholly inside a reported issue span.

    Edge samples stay unchanged. Proposed corrections are skipped if they increase
    total ankle travel or peak ankle displacement by more than five percent.
    Contact-extension settings are retained in serialized recipes but cannot
    enlarge the edit interval. The pin eases out ahead of frames where holding
    it would straighten the leg past ``release_extension``, and transitions long
    enough to read as a step lift the foot in an arc (``step_lift``).

    Args:
        scene (RepairScene): Scene access.
        legs (list): Resolved thigh, knee and foot chains.
        frames (tuple): Inclusive issue interval.
        params (dict): Blend, stagger, side, anchor and reach settings.

    Returns:
        dict: Keying result with per-leg status and reasons for skipped repairs.

    Raises:
        ValueError: When the issue interval or reach setting is invalid.
    """
    clip_start, clip_end = scene.host.get_time_range("playback")
    first = max(int(clip_start), int(frames[0]))
    last = min(int(clip_end), int(frames[1]))
    if last < first:
        raise ValueError("The requested lock does not overlap the playback range.")
    result = build_result(frames, [])
    result["locks"] = []
    entry, release, stagger = lock_timing.resolve_timing(params, scene.host.get_fps())
    extension = float(params.get("max_extension", 0.98))
    if not 0.0 < extension <= 1.0:
        raise ValueError("max_extension must be greater than zero and at most one.")
    shaping = resolve_shaping(params, scene.host.get_fps(), extension)
    count = last - first + 1
    if count < 7:
        result["warnings"].append(f"Foot lock skipped: issue {first}-{last} is too short for bounded easing.")
        result["locks"] = [{"foot": leg[2], "issue_frames": [first, last], "status": "skipped",
                            "reason": "insufficient transition frames"} for leg in legs]
        return result
    nodes = list(dict.fromkeys(node for leg in legs for node in leg))
    marker = params.get("marker", "foot")
    if marker == "auto":
        marker = (params.get("_contact") or {}).get("marker", "foot")
    if marker not in ("foot", "toe", "heel"):
        raise ValueError("Foot marker must be foot, toe or heel.")
    marker_paths = {}
    for leg in legs:
        foot = leg[2]
        marker_paths[foot] = foot
        if marker != "foot":
            side = next((name for name in ("left", "right") if scene.roles.get(f"{name}_foot") == foot), None)
            if side is None:
                raise ValueError("A toe or heel lock requires a mapped support foot.")
            marker_paths[foot] = scene.resolve_node(f"{side}_{marker}")
    matrices, parents = scene.sample(list(dict.fromkeys(nodes + list(marker_paths.values()))), first, last)
    up_index = solvers.get_axis_index(scene.get_up_axis())
    leader = leading_leg(scene, legs, matrices, up_index, str(params.get("lead_side") or "auto").lower())
    for leg_index, leg in enumerate(legs):
        thigh, knee, foot = leg
        offset = 0 if len(legs) == 1 else (-(stagger // 2) if leg_index == leader else (stagger + 1) // 2)
        weights = lock_timing.bounded_weights(count, entry, release, offset)
        positions = scene.get_positions(matrices[foot])
        if marker != "foot" or params.get("pin_at") == "anchor":
            markers = scene.get_positions(matrices[marker_paths[foot]])
            targets = support_solvers.marker_targets(positions, markers, first, params, scene.get_up_axis())
        else:
            targets = solvers.build_pin_targets(
                positions, 0, count - 1, scene.get_up_axis(), bool(params.get("pin_height")),
                params.get("min_height"), str(params.get("pin_at") or "average").lower())
        hips = scene.get_positions(matrices[thigh])
        knees = scene.get_positions(matrices[knee])
        leg_lengths = [math_utils.distance(hip, knee_position) + math_utils.distance(knee_position, ankle)
                       for hip, knee_position, ankle in zip(hips, knees, positions)]
        weights, released = shape_weights(weights, hips, positions, targets, leg_lengths, shaping)
        flat_targets = [math_utils.lerp(position, target, weight)
                        for position, target, weight in zip(positions, targets, weights)]
        lifts, steps = build_lifts(flat_targets, weights, up_index, leg_lengths[0], shaping)
        changed = {node: [] for node in leg}
        parent_world = {node: [] for node in leg}
        thigh_parents = get_parent_matrices(matrices, parents.get(thigh), count)
        proposed = list(positions)
        proposed_knees = list(knees)
        keyed = []
        bend = None
        limited = 0
        for index, weight in enumerate(weights):
            if weight <= 0.0:
                continue
            target = lock_shaping.add_lift(flat_targets[index], lifts[index], up_index)
            target, was_limited = limit_target(hips[index], knees[index], positions[index], target, extension)
            limited += int(was_limited)
            new_thigh, new_knee, new_foot, bend = solvers.solve_leg_matrices(
                matrices[thigh][index], matrices[knee][index], matrices[foot][index], target, bend)
            # Travel is compared without the step arc, so a lifted step does not count as extra sliding.
            proposed[index] = lock_shaping.add_lift(math_utils.matrix_position(new_foot), -lifts[index], up_index)
            proposed_knees[index] = math_utils.matrix_position(new_knee)
            keyed.append(first + index)
            for node, matrix, parent in zip(
                    leg, (new_thigh, new_knee, new_foot), (thigh_parents[index], new_thigh, new_knee)):
                changed[node].append(matrix)
                parent_world[node].append(parent)
        original_metrics = motion_metrics(positions)
        proposed_metrics = motion_metrics(proposed)
        peaks = [index for index, weight in enumerate(weights) if weight >= 1.0]
        peaks = peaks or [max(range(count), key=weights.__getitem__)]
        record = {"foot": foot, "issue_frames": [first, last], "limited_frames": limited,
                  "released_frames": released,
                  "step_lifts": [{"frames": [first + step["frames"][0], first + step["frames"][1]],
                                  "travel": step["travel"], "height": step["height"]} for step in steps],
                  "frames": [first + min(peaks), first + max(peaks)],
                  "blend_in": min(peaks) - 1, "blend_out": count - 2 - max(peaks),
                  "original_travel": original_metrics[0], "proposed_travel": proposed_metrics[0],
                  "original_peak_step": original_metrics[1], "proposed_peak_step": proposed_metrics[1]}
        result["locks"].append(record)
        if max(math_utils.distance(original, corrected)
               for original, corrected in zip(positions, proposed)) <= 1e-6:
            record.update(status="skipped", reason="no reach-safe correction")
            continue
        # Easing onto a pin can make one step slightly faster than any original step; allow a small
        # absolute amount (a fraction of leg length) so short locks on slow feet are not rejected.
        step_allowance = PEAK_STEP_ALLOWANCE * leg_lengths[0]
        travel_allowance = TRAVEL_ALLOWANCE * leg_lengths[0]
        if (proposed_metrics[0] > max(original_metrics[0] * 1.05, original_metrics[0] + travel_allowance) + 1e-6
                or proposed_metrics[1] > max(original_metrics[1] * 1.05, original_metrics[1] + step_allowance) + 1e-6):
            record.update(status="skipped", reason="would increase foot travel or peak displacement")
            result["warnings"].append(f"Foot lock skipped for {foot}: {record['reason']}.")
            continue
        if params.get("_contact") and support_solvers.release_snap(
                positions, proposed, leg_lengths[0], scene.host.get_fps()):
            record.update(status="skipped", reason="would snap a planted foot back into place")
            result["warnings"].append(f"Foot lock skipped for {foot}: {record['reason']}.")
            continue
        if creates_hitch(positions, proposed, leg_lengths[0]) or creates_hitch(knees, proposed_knees, leg_lengths[0]):
            record.update(status="skipped", reason="would add a one-frame jump (motion hitch)")
            result["warnings"].append(f"Foot lock skipped for {foot}: {record['reason']}.")
            continue
        record.update(status="applied", keyed_frames=[min(keyed), max(keyed)])
        result["nodes"].extend(leg)
        scene.host.prepare_bounded_keying(leg, first, last)
        for node in leg:
            add_key_result(result, scene.key_world_matrices(
                node, keyed, changed[node], parent_world[node], ("rotate",)))
    return result
