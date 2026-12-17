"""Contact evidence and stance intervals shared by biped checks and repairs."""

from . import math_utils

SIDES = ("left", "right")
FLOOR_PERCENTILE = 0.1


def get_contact_joint_paths(data, side):
    """Gets the joints used to detect ground contact for one foot.

    Args:
        data (MotionData): Sampled motion.
        side (str): "left" or "right".

    Returns:
        list: Available foot, toe, and heel node paths.
    """
    paths = []
    for part in ("foot", "toe", "heel"):
        path = data.get_role_path(f"{side}_{part}")
        if path:
            paths.append(path)
    return paths


def compute_contacts(data):
    """Estimates per-foot ground contact from the foot, toe, and heel joints.

    Grounding is height based: a joint close to its floor height (its low
    percentile height) is grounded regardless of speed, so sliding feet stay
    grounded and can be measured. The combined weight additionally fades out
    joints that move much faster than the character, which suits gait timing.

    Args:
        data (MotionData): Sampled motion.

    Returns:
        dict: Per side {
            "grounded": list (height-only weight of the lowest joint),
            "weights": list (height and speed weight),
            "best_joint": list (lowest joint path per frame),
            "joint_grounded": dict (path to height-only weights),
            "joints": list,
            "planted_heights": dict (path to typical grounded height),
        }
    """
    if "contacts" in data.cache:
        return data.cache["contacts"]
    reference = data.get_reference_length()
    height_end = float(data.settings.get("contact_height_ratio", 0.06)) * reference
    height_start = height_end / 6.0
    minimum_base_speed = float(data.settings.get("contact_min_base_speed", 0.5)) * reference
    character_speeds = data.get_character_speeds()
    contacts = {}
    for side in SIDES:
        joint_paths = get_contact_joint_paths(data, side)
        joint_positions = {path: data.get_positions(path) for path in joint_paths}
        floors = {
            path: math_utils.percentile([position[1] for position in positions], FLOOR_PERCENTILE)
            for path, positions in joint_positions.items()
        }
        joint_speeds = {path: math_utils.speeds(positions, data.fps) for path, positions in joint_positions.items()}
        joint_grounded = {path: [] for path in joint_paths}
        grounded, weights, best_joint = [], [], []
        for index in range(data.frame_count):
            base_speed = max(character_speeds[index], minimum_base_speed)
            speed_start = 0.25 * base_speed
            speed_end = 2.50 * base_speed
            best_grounded, best_weight = 0.0, 0.0
            best_path = joint_paths[0] if joint_paths else None
            for path in joint_paths:
                height = joint_positions[path][index][1] - floors[path]
                height_weight = 1.0 - math_utils.smoothstep(
                    (height - height_start) / max(1e-9, height_end - height_start)
                )
                speed_air = math_utils.smoothstep(
                    (joint_speeds[path][index] - speed_start) / max(1e-9, speed_end - speed_start)
                )
                joint_grounded[path].append(height_weight)
                if height_weight > best_grounded:
                    best_grounded, best_path = height_weight, path
                best_weight = max(best_weight, min(height_weight, 1.0 - speed_air))
            grounded.append(best_grounded)
            weights.append(best_weight)
            best_joint.append(best_path)
        planted_heights = {}
        for path in joint_paths:
            planted = [
                joint_positions[path][index][1]
                for index in range(data.frame_count)
                if joint_grounded[path][index] >= 0.5
            ]
            planted_heights[path] = math_utils.median(planted) if planted else floors[path]
        contacts[side] = {
            "grounded": grounded,
            "weights": weights,
            "best_joint": best_joint,
            "joint_grounded": joint_grounded,
            "joints": joint_paths,
            "planted_heights": planted_heights,
        }
    data.cache["contacts"] = contacts
    return contacts


def classify_contacts(data, enter=0.8, release=0.35, swing_speed=1.2):
    """Segments grounded motion with hysteresis, retaining low sliding markers.

    Args:
        data (MotionData): Biped sample in normalized Y-up coordinates.
        enter (float): Weight required to establish support.
        release (float): Weight below which support ends.
        swing_speed (float): Planar release speed in leg lengths per second.

    Returns:
        dict: Per-foot states, stance intervals and overall support per frame.
    """
    key = ("stances", enter, release, swing_speed)
    if key in data.cache:
        return data.cache[key]
    contacts = compute_contacts(data)
    reference = data.get_reference_length()
    analysis = {}
    for side in SIDES:
        contact = contacts[side]
        markers = {part: data.get_role_path(f"{side}_{part}") for part in ("toe", "heel", "foot")}
        markers = {part: path for part, path in markers.items() if path}
        if "foot" not in markers:
            analysis[side] = {"states": ["uncertain"] * data.frame_count, "planted": [False] * data.frame_count,
                              "marker": [None] * data.frame_count, "speed": [0.0] * data.frame_count,
                              "stances": [], "markers": markers}
            continue
        speeds = {part: math_utils.speeds(data.get_positions(path), data.fps, planar=True)
                  for part, path in markers.items()}
        states, planted, chosen, motion = [], [], [], []
        active = False
        for index, height in enumerate(contact["grounded"]):
            floor = min(release, enter) if active else enter
            eligible = [part for part, path in markers.items()
                        if contact["joint_grounded"][path][index] >= floor]
            soles = [part for part in eligible if part != "foot"]
            marker = min(soles or eligible or ["foot"], key=lambda part: speeds[part][index])
            speed = speeds[marker][index] / reference
            was_active = active
            active = height >= floor and speed <= swing_speed
            if not active:
                state = "release" if was_active else "swing" if height < release else "uncertain"
            elif speed > 0.3:
                state = "suspected_slide"
            elif len(soles) == 1 and "heel" in markers and "toe" in markers:
                state = "toe_support" if marker == "toe" else "heel_strike"
            else:
                state = "flat_plant"
            states.append(state)
            planted.append(active)
            chosen.append(marker)
            motion.append(speed)
        analysis[side] = {"states": states, "planted": planted, "marker": chosen, "speed": motion,
                          "stances": math_utils.find_runs(planted), "markers": markers}
    support = []
    for index in range(data.frame_count):
        sides = [side for side in SIDES if analysis[side]["planted"][index]]
        if sides:
            support.append("double_support" if len(sides) == 2 else sides[0])
        elif all(contacts[side]["grounded"][index] < 0.5 for side in SIDES):
            support.append("airborne")
        else:
            support.append("uncertain")
    analysis["support"] = support
    data.cache[key] = analysis
    return analysis


def stance_marker(data, side, start, end, pivot=True):
    """Chooses one persistent sole marker, allowing rotation around a fixed pivot.

    Args:
        data (MotionData): Sampled motion.
        side (str): Foot side.
        start (int): First stance index.
        end (int): Last stance index.
        pivot (bool): Prefer the least travelling grounded sole marker.

    Returns:
        str: Toe, heel or ankle role suffix.
    """
    contact = compute_contacts(data)[side]
    scores = {}
    for part in ("toe", "heel") if pivot else ():
        path = data.get_role_path(f"{side}_{part}")
        if not path:
            continue
        weights = contact["joint_grounded"][path][start:end + 1]
        if sum(value >= 0.5 for value in weights) < 0.75 * len(weights):
            continue
        points = data.get_positions(path)[start:end + 1]
        scores[part] = sum(math_utils.planar_distance(first, second) for first, second in zip(points, points[1:]))
    return min(scores, key=scores.get) if scores else "foot"


def contact_event(data, side, issue, stance, marker, magnitude, confidence, kind, anchor=None):
    """Builds a side-specific event using absolute scene frames.

    Args:
        data (MotionData): Sampled motion.
        side (str): Support side.
        issue (tuple): Offending indexes.
        stance (tuple): Valid repair bounds in sample indexes.
        marker (str): Contact role suffix.
        magnitude (float): Error as a fraction of leg length.
        confidence (float): Evidence strength.
        kind (str): Reason for the finding.
        anchor (int, optional): Reference marker index.

    Returns:
        dict: Serializable phase and correction context.
    """
    start, end = issue
    offset = data.start_frame
    info = classify_contacts(data)
    return {
        "frames": [start + offset, end + offset],
        "contact_frames": [stance[0] + offset, stance[1] + offset],
        "anchor_frame": (stance[0] if anchor is None else anchor) + offset,
        "side": side, "marker": marker, "kind": kind,
        "duration_seconds": round((end - start + 1) / data.fps, 5),
        "contact_type": info[side]["states"][start], "support_state": info["support"][start],
        "magnitude_ratio": round(magnitude, 6), "confidence": round(confidence, 4),
    }
