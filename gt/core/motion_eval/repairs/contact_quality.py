"""Local repair verification against the same frame ranges and markers before and after editing."""

from .. import math_utils

GUARDED = {"motion_hitches", "position_pops", "rotation_pops", "ground_penetration", "knee_hyperextension",
           "knee_side_bend", "bone_length_changes", "contact_flicker", "foot_slide", "planted_foot_jitter",
           "planted_foot_drift", "loss_of_support", "floating"}


def entries_by_key(report):
    """Indexes active, scored checks for local comparison.

    Args:
        report (dict): Evaluation report.

    Returns:
        dict: Check entries by key.
    """
    return {entry["key"]: entry for entry in report.get("checks", [])
            if entry.get("score") is not None and not entry.get("report_only")}


def flagged(entry, bounds=None):
    """Collects affected frames within an optional repair window.

    Args:
        entry (dict): Scored check.
        bounds (tuple, optional): Inclusive limits.

    Returns:
        set: Affected scene frames.
    """
    frames = set()
    for start, end in list(entry.get("spans") or []) + list(entry.get("more_spans") or []):
        if bounds:
            start, end = max(start, bounds[0]), min(end, bounds[1])
        frames.update(range(start, end + 1))
    return frames


def regression(before, after, bounds=None):
    """Finds newly introduced issues, including issues hidden by a rounded score.

    Args:
        before (dict): Original checks by key.
        after (dict): Re-evaluated checks by key.
        bounds (tuple, optional): Window and blend margin.

    Returns:
        str: First regression reason, or an empty string.
    """
    for key in sorted(GUARDED.intersection(before)):
        if key not in after:
            return f"{key} unavailable after repair"
        new = flagged(after[key], bounds) - flagged(before[key], bounds)
        if new:
            return f"new {key} at frame {min(new)}"
    return ""


def marker_error(report, event):
    """Measures a fixed contact objective independently of the new detector classification.

    Args:
        report (dict): Report containing optional transient position samples.
        event (dict): Original event.

    Returns:
        float or None: Maximum marker error in leg lengths.
    """
    traces = report.get("contact_metrics") or {}
    points = traces.get(f"{event['side']}_{event['marker']}")
    if not points:
        return None
    origin = report["frame_range"][0]
    first, last = [frame - origin for frame in event["frames"]]
    anchor = event["anchor_frame"] - origin
    if min(first, anchor) < 0 or max(last, anchor) >= len(points):
        return None
    reference = max(1e-8, report["reference_length"])
    if event["kind"] == "jitter":
        residuals = math_utils.jitter_residuals(points, int(event.get("half_window", 2)))
        return max((value or 0.0 for value in residuals[first:last + 1]), default=0.0) / reference
    if event["kind"] == "slide":
        return max((math_utils.planar_distance(points[index], points[index - 1])
                    for index in range(max(1, first), last + 1)), default=0.0) / reference
    measure = math_utils.planar_distance if event["kind"] == "drift" else math_utils.distance
    return max(measure(point, points[anchor]) for point in points[first:last + 1]) / reference


def compare(before, after, steps):
    """Checks target improvement and neighboring regressions on every proposed contact.

    Args:
        before (dict): Baseline report.
        after (dict): Candidate report.
        steps (list): Planned corrections.

    Returns:
        tuple: Whether a local objective was evaluated, whether it improved and a log message.
    """
    original, current = entries_by_key(before), entries_by_key(after)
    messages = []
    for step in steps:
        event = step.get("contact")
        if not event:
            continue
        key = step["check"]
        if key not in original or key not in current:
            return True, False, f"{key} unavailable for revalidation"
        first, last = step["frames"]
        problem = regression(original, current, (first - 2, last + 2))
        if problem:
            return True, False, problem
        if before.get("frame_range") != after.get("frame_range"):
            return True, False, "evaluation interval changed"
        if before.get("frame_range"):
            low, high = before["frame_range"]
            if first < low or last > high:
                return True, False, "repair window outside sampled frames"
        old, new = marker_error(before, event), marker_error(after, event)
        if old is None or new is None:
            return True, False, "contact samples unavailable for local verification"
        messages.append(f"{event['side']} {event['marker']} {first}-{last} error {old:.2%} -> {new:.2%}")
        if event["kind"] in ("brief_hover", "unsupported_transfer") and flagged(current[key], event["frames"]):
            return True, False, "support gap remains after correction"
        if old <= 1e-6 or new > old * 0.8:
            return True, False, f"{messages[-1]} reduced less than 20%"
        # A marker can stop sliding by leaving the ground. Check both legs against the original trajectory.
        side = event["side"]
        other = "left" if side == "right" else "right"
        origin = before["frame_range"][0]
        reference = before["reference_length"]
        opposite_targets = [item["frames"] for item in steps if (item.get("contact") or {}).get("side") == other]
        for role in (f"{other}_foot", f"{other}_toe", f"{side}_{event['marker']}"):
            previous = before["contact_metrics"].get(role)
            updated = after["contact_metrics"].get(role)
            if not previous:
                continue
            if not updated or len(previous) != len(updated):
                return True, False, f"missing revalidation samples for {role}"
            anchor_height = previous[event["anchor_frame"] - origin][1]
            for index in range(first - origin, last - origin + 1):
                if role.startswith(other) and any(low <= index + origin <= high for low, high in opposite_targets):
                    continue
                if role.startswith(other) and math_utils.distance(previous[index], updated[index]) > 0.01 * reference:
                    return True, False, f"opposite {role} moved more than 1% of leg length"
                if updated[index][1] - previous[index][1] > reference * 0.015:
                    return True, False, f"new lift on {role}"
                if updated[index][1] < min(previous[index][1], anchor_height) - reference * 0.01:
                    return True, False, f"new penetration on {role}"
    return bool(messages), bool(messages), ", ".join(messages)
