"""Temporal biped checks for grounded motion, weight transfer and vertical support."""

from . import math_utils
from .checks_base import CheckDefinition, CheckResult, GRAVITY_METERS_PER_SECOND_SQUARED, MODE_BIPED, ParameterSpec
from .checks_biped import LEG_ROLES, get_airborne_flags
from .contacts import SIDES, classify_contacts, compute_contacts, contact_event, stance_marker


def record_event(result, data, event, limit):
    """Records an event and its dimensionless severity.

    Args:
        result (CheckResult): Destination check.
        data (MotionData): Sampled biped.
        event (dict): Contact evidence.
        limit (float): Reference error for a typical event.
    """
    first, last = event["frames"]
    ratio = event["magnitude_ratio"] / max(1e-6, limit)
    event["severity"] = "high" if ratio >= 3 else "moderate" if ratio >= 1.5 else "low"
    event["severity_factor"] = round(min(4.0, max(1.0, ratio)) * event["confidence"], 3)
    result.contact_events.append(event)
    result.flag_many(range(first - data.start_frame, last - data.start_frame + 1), f"{event['side']} foot")


def check_planted_foot_drift(data, parameters):
    """Measures sustained displacement from a consistent marker at stance entry.

    Args:
        data (MotionData): Sampled biped.
        parameters (dict): Stance, displacement and duration thresholds.

    Returns:
        CheckResult: Drift events and displacement curves.
    """
    result = CheckResult()
    analysis = classify_contacts(data, parameters["contact_confidence"], parameters["release_confidence"])
    contacts = compute_contacts(data)
    reference = data.get_reference_length()
    limit = parameters["max_drift"] / parameters["sensitivity"]
    minimum = max(2, round(parameters["min_contact_seconds"] * data.fps))
    duration = max(1, round(parameters["min_drift_seconds"] * data.fps))
    for side in SIDES:
        series = [None] * data.frame_count
        for start, end in analysis[side]["stances"]:
            if end - start + 1 < minimum:
                continue
            marker = stance_marker(data, side, start, end, parameters["allow_pivot"])
            positions = data.get_role_positions(f"{side}_{marker}")
            speeds = math_utils.speeds(positions[start:end + 1], data.fps, planar=True)
            quiet = [speed <= 0.12 * reference for speed in speeds]
            quiet_runs = [run for run in math_utils.find_runs(quiet) if run[1] - run[0] >= 2]
            if quiet_runs and quiet_runs[-1][1] - quiet_runs[0][0] + 1 >= minimum:
                first, last = start + quiet_runs[0][0], start + quiet_runs[-1][1]
            elif max(speeds) < 0.3 * reference:
                first, last = start, end
            else:
                continue
            if last - first + 1 < minimum:
                continue
            # A new sustained rest after displacement ends the preceding drift episode.
            anchor = first
            anchors = {}
            outside = 0
            still = 0
            settle = max(3, round(data.fps * 0.2))
            for index in range(first, last + 1):
                error = math_utils.planar_distance(positions[index], positions[anchor]) / reference
                series[index] = error
                if not outside and error > limit:
                    anchors[index] = anchor
                outside = outside + 1 if error > limit else 0
                still = still + 1 if speeds[index - start] < 0.025 * reference else 0
                if outside >= duration and still >= settle:
                    anchor = index
                    outside = 0
                    still = 0
            flags = [error > limit for error in series[first:last + 1]]
            for begin, stop in math_utils.find_runs(flags):
                if stop - begin + 1 < duration:
                    continue
                issue = (first + begin, first + stop)
                weights = contacts[side]["grounded"][issue[0]:issue[1] + 1]
                confidence = sum(weights) / len(weights)
                peak = max(series[issue[0]:issue[1] + 1])
                anchor = anchors[issue[0]]
                event = contact_event(data, side, issue, (first, last), marker, peak, confidence, "drift", anchor)
                event["drift_ratio"] = event["magnitude_ratio"]
                event["review"] = (confidence < parameters["contact_confidence"] or peak > 0.12
                                   or stop - begin + 1 > 2.0 * data.fps)
                if issue[0] - first < duration:
                    event["confidence"] = min(0.85, event["confidence"])
                record_event(result, data, event, limit)
        result.add_series(f"{side} stance drift", series)
    result.set_chart("leg lengths", limit, "Maximum Drift")
    return result


def plausible_flight(data, start, end):
    """Recognizes a ballistic hip arc or a running transfer between opposite supports.

    Args:
        data (MotionData): Sampled biped.
        start (int): First airborne index.
        end (int): Last airborne index.

    Returns:
        bool: Whether flight has a plausible launch and landing.
    """
    hips = data.get_role_positions("hips")
    first, last = max(0, start - 1), min(data.frame_count - 1, end + 1)
    heights = [point[1] for point in hips[first:last + 1]]
    acceleration = math_utils.fit_parabola(heights, 1.0 / data.fps)
    gravity = GRAVITY_METERS_PER_SECOND_SQUARED
    if acceleration is not None and abs(acceleration * data.meters_per_unit + gravity) < gravity * 0.5:
        return True
    travel = math_utils.planar_distance(hips[first], hips[last]) / data.get_reference_length()
    speed = travel * data.fps / max(1, last - first)
    contacts = compute_contacts(data)
    transfer = any(contacts[side]["grounded"][first] >= 0.5 > contacts[side]["grounded"][last]
                   for side in SIDES)
    return transfer and speed > 1.7 and last - first < data.fps * 0.4


def transfer_window(data, event, anchor, end, contacts):
    """Finds a measured change of support followed by an outgoing toe lift.

    Args:
        data (MotionData): Sampled biped.
        event (dict): Proposed support finding.
        anchor (int): Last quiet index before the issue.
        end (int): Last issue index.
        contacts (dict): Height evidence by side.

    Returns:
        dict: Timing for a bounded toe correction, or empty without reliable support.
    """
    side = event["side"]
    other = "right" if side == "left" else "left"
    toes = data.get_role_positions(f"{side}_toe")
    if not toes:
        return {}
    length = data.get_reference_length()
    margin = max(4, round(data.fps * 0.2))
    first = max(0, anchor - margin)
    incoming = contacts[other]["grounded"]
    outgoing = contacts[side]["grounded"]
    last = min(len(toes) - 1, end + round(data.fps * 0.55))
    landing = next((index for index in range(end, last)
                    if min(incoming[index:index + 2]) >= 0.8), None)
    if landing is None:
        return {}
    lift = next((index for index in range(landing + 1, last + 1)
                 if outgoing[index] < 0.5 and incoming[index] >= 0.8), None)
    if lift is None or max(outgoing[end:lift]) < 0.8:
        return {}
    # Use a quiet, low toe before the gap, avoiding the first rising samples.
    low = min(point[1] for point in toes[first:anchor + 1])
    quiet = [index for index in range(first + 1, anchor + 1)
             if toes[index][1] <= low + 0.005 * length and outgoing[index] >= 0.8
             and math_utils.distance(toes[index], toes[index - 1]) < 0.006 * length]
    if not quiet:
        return {}
    pin = quiet[0]
    if max(math_utils.planar_distance(toes[pin], point) for point in toes[pin:lift]) > 0.18 * length:
        return {}
    stop = min(len(toes) - 1, lift + margin)
    if stop < lift + 3 or min(incoming[lift:stop + 1]) < 0.5 or max(outgoing[lift:stop + 1]) >= 0.8:
        return {}
    return {"toe_anchor": pin + data.start_frame, "toe_off": lift + data.start_frame,
            "transfer_frames": [max(0, pin - margin) + data.start_frame, stop + data.start_frame],
            "landing_frame": landing + data.start_frame, "receiving_side": other}


def gap_event(data, start, end, context, parameters):
    """Chooses a support candidate using contact on both sides of a gap.

    Args:
        data (MotionData): Sampled biped.
        start (int): First unsupported index.
        end (int): Last unsupported index.
        context (tuple): Before and after context sizes.
        parameters (dict): Support settings.

    Returns:
        dict or None: Event with a possible support side and safe bounds.
    """
    if parameters["allow_jumping"] and plausible_flight(data, start, end):
        return None
    first = max(0, start - context[0])
    last = min(data.frame_count - 1, end + context[1])
    contacts = compute_contacts(data)
    candidates = []
    reference = data.get_reference_length()
    for side in SIDES:
        grounded = contacts[side]["grounded"]
        before = next((index for index in range(start - 1, first - 1, -1) if grounded[index] >= 0.8), None)
        after = next((index for index in range(end + 1, last + 1) if grounded[index] >= 0.8), None)
        if before is None or after is None:
            continue
        points = data.get_role_positions(f"{side}_foot")
        travel = math_utils.planar_distance(points[before], points[after]) / reference
        candidates.append((travel, side, before, after))
    if candidates:
        travel, side, before, after = min(candidates)
        confidence = 0.95 if travel < 0.06 else 0.8
    else:
        side = max(SIDES, key=lambda name: contacts[name]["grounded"][first])
        travel, before, after, confidence = 0.0, first, last, 0.75
    marker = stance_marker(data, side, before, after)
    points = data.get_role_positions(f"{side}_{marker}")
    lift = max(point[1] - points[before][1] for point in points[start:end + 1]) / reference
    hips = data.get_role_positions("hips")
    seated = min(hips[index][1] - points[index][1] for index in (before, after)) < 0.75 * reference
    kind = "brief_hover" if travel < parameters["max_support_drift"] else "unsupported_transfer"
    bounds = (max(first, before - 2), min(last, after + 2))
    event = contact_event(data, side, (start, end), bounds, marker, max(lift, travel), confidence, kind, before)
    event.update(support_state="airborne", contact_type="support_gap")
    # Preserve an alternative with a measured receiving contact for explicit transfer previews.
    receiving = "right" if side == "left" else "left"
    landing = next((index for index in range(end + 1, last + 1)
                    if contacts[receiving]["grounded"][index] >= 0.8), None)
    if landing is not None:
        event["receiving_side"] = receiving
        event["landing_frame"] = landing + data.start_frame
    if candidates and travel <= 0.16 and lift <= 0.08 and not seated:
        event.update(transfer_window(data, event, before, end, contacts))
    event["review"] = not candidates or lift > 0.1 or (travel > 0.08 and "toe_off" not in event)
    if travel > 0.08 and not event["review"]:
        event.update(transfer_only=True, confidence=0.9)
    if parameters["allow_external_support"] and seated:
        event.update(support_state="possible_external_support", review=True)
    return event


def check_loss_of_support(data, parameters):
    """Finds brief non-ballistic gaps and movement of the only available support.

    Args:
        data (MotionData): Sampled biped.
        parameters (dict): Duration, displacement and context settings.

    Returns:
        CheckResult: Events grouped by support side.
    """
    result = CheckResult()
    reference = data.get_reference_length()
    duration = max(2, round(parameters["min_seconds"] * data.fps))
    context = tuple(round(parameters[key] * data.fps) for key in ("context_before", "context_after"))
    limit = parameters["max_support_drift"]
    contacts = compute_contacts(data)
    analysis = classify_contacts(data)
    for start, end in math_utils.find_runs(get_airborne_flags(data)):
        if not duration <= end - start + 1 <= round(parameters["max_seconds"] * data.fps):
            continue
        event = gap_event(data, start, end, context, parameters)
        if event and event["confidence"] >= parameters["min_confidence"]:
            record_event(result, data, event, limit)
    moving = {}
    for side in SIDES:
        moving[side] = [contacts[side]["grounded"][index] >= 0.5 and speed >= limit * data.fps / duration
                        for index, speed in enumerate(analysis[side]["speed"])]
    for side, other in (("left", "right"), ("right", "left")):
        suspect = [motion and (moving[other][index] or contacts[other]["grounded"][index] < 0.5)
                   for index, motion in enumerate(moving[side])]
        # Bridge a short speed dip during a continuous escape of the same foot.
        for index in range(1, len(suspect) - 1):
            if suspect[index - 1] and suspect[index + 1] and contacts[side]["grounded"][index] >= 0.5:
                suspect[index] = True
        for start, end in math_utils.find_runs(suspect):
            if end - start + 1 < duration or not start:
                continue
            first = max(0, start - context[0])
            last = min(data.frame_count - 1, end + context[1])
            quiet = [index for index in range(first, start) if analysis[side]["planted"][index]
                     and analysis[side]["speed"][index] < 0.2]
            if not quiet:
                continue
            anchor = quiet[-1]
            marker = stance_marker(data, side, anchor, end)
            points = data.get_role_positions(f"{side}_{marker}")
            drift = math_utils.planar_distance(points[anchor], points[end]) / reference
            if drift < limit:
                continue
            both = sum(moving[other][start:end + 1]) > (end - start + 1) / 2
            kind = "simultaneous_drift" if both else "support_foot_escape"
            confidence = min(1.0, 0.7 + 0.05 * len(quiet))
            if confidence < parameters["min_confidence"]:
                continue
            last = next((index - 1 for index in range(end + 1, last + 1)
                         if not analysis[side]["planted"][index]), last)
            event = contact_event(data, side, (start, end), (max(first, anchor - 3), last), marker,
                                  drift, confidence, kind, anchor)
            if not both and drift <= 0.16:
                event.update(transfer_window(data, event, anchor, end, contacts))
            event["review"] = both or contacts[side]["grounded"][end] < 0.5
            if drift > 0.12:
                event["transfer_only"] = True
                event["review"] = event["review"] or "toe_off" not in event
            record_event(result, data, event, limit)
        result.add_series(f"{side} grounded", contacts[side]["grounded"])
    result.set_chart("ground contact weight", 0.5, "Grounded", direction="below")
    return result


def check_vertical_body_motion(data, parameters):
    """Measures unusual pelvis excursions within single support after allowing leg extension and roll.

    Args:
        data (MotionData): Sampled biped.
        parameters (dict): Window and residual tolerance.

    Returns:
        CheckResult: Review events with local residuals.
    """
    result = CheckResult()
    reference = data.get_reference_length()
    radius = max(2, round(data.fps * parameters["half_window_seconds"]))
    support = classify_contacts(data)["support"]
    hips = data.get_role_positions("hips")
    for side in SIDES:
        ankles = data.get_role_positions(f"{side}_foot")
        thighs = data.get_role_positions(f"{side}_up_leg")
        length = [math_utils.distance(upper, ankle) for upper, ankle in zip(thighs, ankles)]
        knees = data.get_role_positions(f"{side}_leg")
        errors = [None] * data.frame_count
        intervals = math_utils.find_runs([state == side for state in support])
        excursions = [max(point[1] for point in hips[first:last + 1]) -
                      min(point[1] for point in hips[first:last + 1]) for first, last in intervals
                      if last - first >= radius]
        typical = math_utils.median(excursions) if len(excursions) >= 3 else None
        for start, end in intervals:
            for index in range(start + 1, end):
                half = min(radius, index - start, end - index)
                if half < 2:
                    continue
                first, last = index - half, index + half
                rise = hips[index][1] - (hips[first][1] + hips[last][1]) * 0.5
                extension = length[index] - (length[first] + length[last]) * 0.5
                roll = ankles[index][1] - (ankles[first][1] + ankles[last][1]) * 0.5
                errors[index] = max(0.0, abs(rise) - abs(extension) - abs(roll)) / reference
            flags = [(error or 0) > parameters["tolerance"] for error in errors[start:end + 1]]
            for first, last in math_utils.find_runs(flags):
                issue = (first + start, last + start)
                peak = max(errors[issue[0]:issue[1] + 1])
                event = contact_event(data, side, issue, (start, end), stance_marker(data, side, start, end),
                                      peak, 0.7, "vertical_excursion")
                event["review"] = True
                center = max(range(issue[0], issue[1] + 1), key=errors.__getitem__)
                thigh = math_utils.distance(thighs[center], knees[center])
                shin = math_utils.distance(knees[center], ankles[center])
                event["extension_ratio"] = round(length[center] / max(1e-8, thigh + shin), 4)
                event["vertical_acceleration"] = round(
                    (hips[center - 1][1] + hips[center + 1][1] - 2 * hips[center][1])
                    * data.fps ** 2 * data.meters_per_unit, 3)
                if typical is not None:
                    heights = [point[1] for point in hips[start:end + 1]]
                    event["excess_rise_ratio"] = round((max(heights) - min(heights) - typical) / reference, 5)
                record_event(result, data, event, parameters["tolerance"])
        result.add_series(f"{side} vertical residual", errors)
    result.set_chart("leg lengths", parameters["tolerance"], "Vertical Residual")
    return result


def support_check(key, label, description, function, parameters):
    """Creates an opt-in check with advisory scoring for initial calibration.

    Args:
        key (str): Stable preset key.
        label (str): Display name.
        description (str): Description for the evaluator.
        function (callable): Check implementation.
        parameters (list): Check-specific settings.

    Returns:
        CheckDefinition: Biped check definition.
    """
    return CheckDefinition(
        key=key, label=label, description=description, mode=MODE_BIPED, function=function,
        required_roles=LEG_ROLES + ["hips"], enabled=False, weight=0.5, event_penalty=1.0, frame_penalty=0.5,
        warn_below=100, fail_below=65,
        parameters=parameters + [
            ParameterSpec("report_only", "Report Only", True,
                          tooltip="Show findings without changing the overall score or scheduling a repair."),
            ParameterSpec("severity_scoring", "Scale Penalty by Severity", True,
                          tooltip="Weight event penalties by displacement and confidence."),
        ],
    )


SUPPORT_CHECKS = [
    support_check("planted_foot_drift", "Planted Foot Drift", "Sustained drift from a stance anchor.",
                  check_planted_foot_drift, [
                      ParameterSpec("max_drift", "Maximum Drift", 0.015, 0.001, 1.0, "Fraction of leg length."),
                      ParameterSpec("min_contact_seconds", "Min Contact (s)", 0.15, 0.0, 5.0),
                      ParameterSpec("min_drift_seconds", "Min Drift (s)", 0.1, 0.0, 5.0),
                      ParameterSpec("contact_confidence", "Contact Confidence", 0.8, 0.1, 1.0),
                      ParameterSpec("release_confidence", "Release Confidence", 0.35, 0.01, 1.0),
                      ParameterSpec("allow_pivot", "Allow Foot Pivot", True),
                      ParameterSpec("sensitivity", "Drift Sensitivity", 1.0, 0.1, 10.0),
                  ]),
    support_check("loss_of_support", "Loss of Support", "Brief support gaps or a moving support foot.",
                  check_loss_of_support, [
                      ParameterSpec("min_seconds", "Minimum Gap (s)", 0.1, 0.01, 2.0),
                      ParameterSpec("max_seconds", "Maximum Gap (s)", 0.9, 0.05, 5.0),
                      ParameterSpec("max_support_drift", "Maximum Support Drift", 0.025, 0.001, 1.0),
                      ParameterSpec("min_confidence", "Minimum Confidence", 0.75, 0.0, 1.0),
                      ParameterSpec("context_before", "Context Before (s)", 0.3, 0.05, 2.0),
                      ParameterSpec("context_after", "Context After (s)", 0.3, 0.05, 2.0),
                      ParameterSpec("allow_jumping", "Allow Jumping", True),
                      ParameterSpec("allow_external_support", "Allow External Support", True),
                  ]),
    support_check("vertical_body_motion", "Vertical Body Motion", "Review pelvis motion during single support.",
                  check_vertical_body_motion, [
                      ParameterSpec("half_window_seconds", "Half Window (s)", 0.2, 0.05, 1.0),
                      ParameterSpec("tolerance", "Vertical Residual", 0.035, 0.001, 1.0),
                  ]),
]
