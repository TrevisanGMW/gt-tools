"""
Cleanup pass: removes small glitches and shake the checks do not flag, after the score-driven repairs.

The repair loop stops once a check passes, so glitches below the check limits stay (a hand that
shakes by 20 degrees, the leftovers of a repaired pop). The cleanup runs in stages over the whole
clip: glitch_cleanup rebuilds the frames that jump away from their neighbors, then (strong and max
presets) noise_filter low-pass filters the joints, removing the fine per-frame shake that adds up
along limbs into visible flicker. Each stage runs on the whole body, one body part at a time if
needed, and keeps a part when the score does not drop by more than ``max_drop`` and no check drops
by more than the policy's ``max_check_drop``. Smoothing can expose a smaller problem next to it (a
hitch that its noisy neighbors hid, a foot that slides), so checks a stage made worse are first
repaired with the usual repair ladders before the stage is judged. It is opt-in, since it changes
motion the checks consider fine.

Presets:
    default: glitch_cleanup.
    strong: glitch_cleanup (strong), then noise_filter (8 Hz).
    max: glitch_cleanup (strong), then noise_filter (strong, 6 Hz).

Options (``cleanup`` argument of run_cleanup and auto_repair.run_profiles):
    preset (str): One of CLEANUP_PRESETS.
    glitches (bool): Apply the strength preset before independent joint stages.
    joints (list): Optional groups from JOINT_GROUPS.
    params (dict): Parameter overrides of glitch_cleanup.
    filter_params (dict): Parameter overrides of noise_filter.
    max_drop (float): Score (merit) each stage may cost. Default 1.0.
    repair_drops (bool): Repair checks a stage made worse before judging it. Default True.
"""

import time

from . import policy as policy_module

CLEANUP_FIX = "glitch_cleanup"
FILTER_FIX = "noise_filter"
CLEANUP_PRESETS = ("default", "strong", "max")
# Stages of each preset: (fix, fix preset), run in order.
WRIST_FIX = "wrist_cleanup"
JOINT_FIX = "joint_limit_cleanup"
JOINT_GROUPS = {"wrists": ("left_hand", "right_hand"), "head": ("neck", "head"),
                "feet": ("left_foot", "right_foot")}
PRESET_STAGES = {
    "default": ((CLEANUP_FIX, "default"),),
    "strong": ((CLEANUP_FIX, "strong"), (FILTER_FIX, "default")),
    "max": ((CLEANUP_FIX, "strong"), (FILTER_FIX, "strong")),
}
# Fix to (title, what its notes count, label prefix).
STAGE_INFO = {
    CLEANUP_FIX: ("Glitch Cleanup", "regions", "motion_eval_repair_cleanup"),
    FILTER_FIX: ("Noise Filter", "joints", "motion_eval_repair_filter"),
}
DEFAULT_MAX_DROP = 1.0
ARM_WORDS = ("arm", "hand", "shoulder", "clavicle", "finger", "thumb")


def normalize_cleanup(cleanup):
    """Fills the cleanup options with defaults.

    Args:
        cleanup (dict, str, or None): Options, a preset name, or None (off).

    Returns:
        dict or None: {"preset", "params", "filter_params", "max_drop", "repair_drops"}, None when off.

    Raises:
        ValueError: When the preset is unknown.
    """
    if not cleanup:
        return None
    if isinstance(cleanup, str):
        cleanup = {"preset": cleanup}
    preset = str(cleanup.get("preset") or "default").lower()
    if preset in ("wrist", "max_wrist"):
        cleanup = dict(cleanup, glitches=preset == "max_wrist", joints=["wrists"])
        preset = "max" if cleanup["glitches"] else "default"
    if preset not in PRESET_STAGES:
        raise ValueError(f'Cleanup preset must be one of {", ".join(CLEANUP_PRESETS)}, not "{preset}".')
    max_drop = cleanup.get("max_drop")
    options = {"preset": preset, "params": dict(cleanup.get("params") or {}),
               "filter_params": dict(cleanup.get("filter_params") or {}),
               "max_drop": DEFAULT_MAX_DROP if max_drop is None else float(max_drop),
               "repair_drops": bool(cleanup.get("repair_drops", True))}
    if "joints" in cleanup or "glitches" in cleanup:
        options.update(joints=list(cleanup.get("joints") or []), glitches=bool(cleanup.get("glitches", True)))
    return options


def get_body_groups(roles):
    """Splits a report's resolved roles into body parts (each kept or reverted on its own).

    Args:
        roles (dict): Role key to node path.

    Returns:
        list: (name, [role keys]) pairs; one ("whole body", []) entry without roles.
    """
    groups = {}
    for role in sorted(roles or {}):
        side = role.split("_")[0] if role.startswith(("left_", "right_")) else ""
        part = "arm" if any(word in role for word in ARM_WORDS) else "leg"
        name = f"{side} {part}" if side else "body"
        groups.setdefault(name, []).append(role)
    if not groups:
        return [("whole body", [])]
    order = ("body", "left arm", "right arm", "left leg", "right leg")
    return sorted(groups.items(), key=lambda item: order.index(item[0]) if item[0] in order else len(order))


def get_stages(cleanup):
    """Lists the stages a cleanup runs.

    Args:
        cleanup (dict): Normalized cleanup options.

    Returns:
        list: {"fix", "preset", "params", "title", "unit", "label"} per stage, in order.
    """
    stages = []
    base = PRESET_STAGES[cleanup["preset"]] if cleanup.get("glitches", True) else ()
    for fix, preset in base:
        title, unit, label = STAGE_INFO[fix]
        params = cleanup["filter_params"] if fix == FILTER_FIX else cleanup["params"]
        stages.append({"fix": fix, "preset": preset, "params": dict(params), "title": title, "unit": unit,
                       "label": label})
    for group in JOINT_GROUPS:
        if group not in cleanup.get("joints", ()):
            continue
        wrist = group == "wrists"
        stages.append({"fix": WRIST_FIX if wrist else JOINT_FIX, "preset": "default",
                       "params": {} if wrist else {"group": group}, "title": f"{group.title()} Cleanup",
                       "unit": "regions", "label": f"motion_eval_repair_{group}"})
    return stages


def build_cleanup_steps(report, stage, roles):
    """Builds the steps of one cleanup stage over the whole clip.

    Args:
        report (dict): Report (for its frame range).
        stage (dict): Stage from get_stages.
        roles (list): Role keys to clean (empty = every role).

    Returns:
        list: One step.
    """
    frame_range = (report or {}).get("frame_range") or [None, None]
    step = {"fix": stage["fix"], "frames": [int(frame_range[0]), int(frame_range[1])], "nodes": list(roles),
            "params": dict(stage["params"]), "check": "cleanup"}
    if stage["preset"] != "default":
        step["preset"] = stage["preset"]
    return [step]


def judge_cleanup(before, after, cleanup, policy, protected_steps=None):
    """Decides whether a cleanup is kept.

    Args:
        before (dict): Report before.
        after (dict): Report after.
        cleanup (dict): Normalized cleanup options.
        policy (dict): Resolved policy (for max_check_drop).
        protected_steps (list, optional): Contact repairs retained before cleanup.

    Returns:
        tuple: (accepted, reason).
    """
    old_merit, new_merit = policy_module.get_report_merit(before), policy_module.get_report_merit(after)
    if old_merit is None or new_merit is None:
        return False, "a score is missing"
    text = f"score {policy_module.format_score(before)} -> {policy_module.format_score(after)}"
    if policy.get("acceptance_mode", "score") != "score":
        from . import contact_quality

        reason = contact_quality.regression(contact_quality.entries_by_key(before),
                                            contact_quality.entries_by_key(after))
        if reason:
            return False, reason
        for step in protected_steps or []:
            event = step.get("contact")
            if event:
                previous = contact_quality.marker_error(before, event)
                current = contact_quality.marker_error(after, event)
                if previous is None or current is None or current > previous + 0.002:
                    return False, f"cleanup degraded {event['side']} {event['marker']} contact"
    if old_merit - new_merit > cleanup["max_drop"]:
        return False, f"{text} dropped more than {cleanup['max_drop']:g}"
    drops = policy_module.find_check_drops(before, after, policy["max_check_drop"])
    if drops:
        worst = drops[0]
        return False, f"{worst['key']} dropped {worst['before']} -> {worst['after']}"
    return True, text


def get_worse_checks(before, after):
    """Lists the checks whose score dropped.

    Args:
        before (dict): Report before.
        after (dict): Report after.

    Returns:
        set: Check keys.
    """
    old_scores = policy_module.get_check_scores(before)
    return set(key for key, score in policy_module.get_check_scores(after).items()
               if old_scores.get(key) is not None and score < old_scores[key])


def repair_worse_checks(before, after, policy, evaluate, apply_steps, revert, label, log):
    """Repairs the checks a cleanup made worse, keeping only repairs that raise the score.

    Args:
        before (dict): Report before the cleanup.
        after (dict): Report after the cleanup.
        policy (dict): Resolved policy.
        evaluate (callable): Scores the scene.
        apply_steps (callable): apply_steps(steps, label).
        revert (callable): revert(label).
        label (str): Cleanup label (the repair labels extend it).
        log (callable): Message printer.

    Returns:
        tuple: (report after the repairs, kept steps, kept labels).
    """
    from . import auto_repair

    worse = get_worse_checks(before, after)
    if not worse:
        return after, [], []
    log(f"  Repairing what the cleanup made worse: {', '.join(sorted(worse))}")
    # One quick pass: the cleanup is a finishing step, not a second repair run.
    repair_policy = dict(policy, repair_passed_checks=True, strategy=policy_module.STRATEGY_ONE_AT_A_TIME,
                         passes=1, split_steps=False, max_attempts=min(3, int(policy.get("max_attempts") or 3)))
    loop = auto_repair.AutoRepair(after, evaluate, apply_steps, revert, repair_policy, worse, log,
                                  label_prefix=f"{label.replace('motion_eval_repair_', '')}_")
    result = loop.run()
    if not result["changed"]:
        return after, [], []
    return result["report"], list(result["steps"]), [kept["label"] for kept in loop.kept]


def count_rebuilt(summary):
    """Counts the regions an apply summary rebuilt.

    Args:
        summary (dict): apply_entry summary.

    Returns:
        int: Regions.
    """
    return sum(len(step.get("notes") or []) for step in (summary or {}).get("steps") or [])


def build_cleanup_attempt(name, stage, steps, status, before, after, reason, summary):
    """Builds an attempt record in the repair loop's format.

    Args:
        name (str): Body part.
        stage (dict): Stage from get_stages.
        steps (list): Steps applied.
        status (str): "accepted", "rejected", "applied", or "failed".
        before (dict): Report before.
        after (dict or None): Report after.
        reason (str): Why it was kept or reverted.
        summary (dict): apply_entry summary.

    Returns:
        dict: Attempt record.
    """
    from . import auto_repair

    option = {"key": f"{stage['fix']}/{stage['preset']}",
              "label": f"{stage['title']} ({name}, {count_rebuilt(summary)} {stage['unit']})",
              "params": steps[0]["params"]}
    record = auto_repair.build_attempt("cleanup", option, steps, status, before, after, reason, summary)
    record["profile"] = "cleanup"
    return record


def unaffected_ranges(before, after):
    """Excludes new guarded issues and nearby interpolation frames from a glitch retry.

    Args:
        before (dict): Original evaluation.
        after (dict): Rejected evaluation.

    Returns:
        list: Inclusive ranges for a single bounded retry, or empty when unsuitable.
    """
    from . import contact_quality

    original = contact_quality.entries_by_key(before)
    current = contact_quality.entries_by_key(after)
    first, last = before["frame_range"]
    excluded = set()
    for key in contact_quality.GUARDED.intersection(original, current):
        new_frames = contact_quality.flagged(current[key]) - contact_quality.flagged(original[key])
        for frame in new_frames:
            # Match the ten frames of context sampled by glitch cleanup on either side.
            excluded.update(range(max(first, frame - 10), min(last, frame + 10) + 1))
    if not excluded:
        return []
    ranges = []
    start = first
    for frame in sorted(excluded) + [last + 1]:
        if frame - start >= 3:
            ranges.append([start, frame - 1])
        start = frame + 1
    return ranges if len(ranges) <= 8 else []


def wrist_frames(report):
    """Gets the combined wrist count when the review check is active.

    Args:
        report (dict): Evaluation result.

    Returns:
        int or None: Flagged frame count or None when unavailable.
    """
    for entry in report.get("checks", []):
        if entry["key"] == "wrist_excursion" and entry.get("score") is not None:
            return entry.get("flagged_frames")
    return None


def try_cleanup(state, name, roles, stage, cleanup, policy, evaluate, apply_steps, revert, label, log,
                ranges=None):
    """Applies one cleanup stage and keeps it when the score holds.

    Args:
        state (dict): {"report", "steps", "labels"} of the kept result (changed in place when kept).
        name (str): Body part.
        roles (list): Role keys (empty = every role).
        stage (dict): Stage from get_stages.
        cleanup (dict): Normalized options.
        policy (dict): Resolved policy.
        evaluate (callable): Scores the scene (None = no revalidation).
        apply_steps (callable): apply_steps(steps, label).
        revert (callable): revert(label).
        label (str): Unique label.
        log (callable): Message printer.
        ranges (list, optional): Restricted frame ranges for the retry.

    Returns:
        dict: Attempt record.
    """
    before = state["report"]
    steps = build_cleanup_steps(before, stage, roles)
    if ranges:
        steps = [dict(steps[0], frames=span) for span in ranges]
    summary = apply_steps(steps, label)
    if all(step.get("status") == "failed" for step in summary.get("steps") or []) or not count_rebuilt(summary):
        revert(label)
        log(f"  {stage['title']} {name}: nothing changed")
        return build_cleanup_attempt(name, stage, steps, "failed", before, None, "nothing to change", summary)
    after = evaluate()
    if after is None:
        state["steps"] = state["steps"] + steps
        state["labels"] = state["labels"] + [label]
        return build_cleanup_attempt(name, stage, steps, "applied", before, None, "not revalidated", summary)
    accepted, reason = judge_cleanup(before, after, cleanup, policy, state["steps"])
    repair_steps, repair_labels = [], []
    if stage["fix"] in (WRIST_FIX, JOINT_FIX):
        if get_worse_checks(before, after):
            accepted, reason = False, "joint cleanup lowered a scored check"
        previous, current = wrist_frames(before), wrist_frames(after)
        if stage["fix"] == WRIST_FIX and previous is not None and (current is None or current >= previous):
            accepted, reason = False, "wrist excursions did not decrease"
    elif not accepted and cleanup["repair_drops"]:
        after, repair_steps, repair_labels = repair_worse_checks(before, after, policy, evaluate, apply_steps,
                                                                 revert, label, log)
        if repair_steps:
            accepted, reason = judge_cleanup(before, after, cleanup, policy, state["steps"])
            reason = f"{reason}, after {len(repair_steps)} repair step(s)"
    log(f"  {stage['title']} {name}: {'kept' if accepted else 'reverted'} ({reason})")
    if not accepted:
        for repair_label in reversed(repair_labels):
            revert(repair_label)
        revert(label)
        attempt = build_cleanup_attempt(name, stage, steps, "rejected", before, after, reason, summary)
        if roles and not ranges and stage["fix"] == CLEANUP_FIX:
            attempt["retry_ranges"] = unaffected_ranges(before, after)
        return attempt
    state.update(report=after, steps=state["steps"] + steps + repair_steps,
                 labels=state["labels"] + [label] + repair_labels)
    return build_cleanup_attempt(name, stage, steps + repair_steps, "accepted", before, after, reason, summary)


def run_stage(state, stage, cleanup, policy, evaluate, apply_steps, revert, log):
    """Runs one cleanup stage: the whole body first, then part by part if rejected.

    Args:
        state (dict): {"report", "steps", "labels"} of the kept result (changed in place).
        stage (dict): Stage from get_stages.
        cleanup (dict): Normalized options.
        policy (dict): Resolved policy.
        evaluate (callable): Scores the scene.
        apply_steps (callable): apply_steps(steps, label).
        revert (callable): revert(label).
        log (callable): Message printer.

    Returns:
        list: Attempt records.
    """
    log(f"{stage['title']} ({stage['preset']}, score {state['report'].get('score')})")
    attempts = [try_cleanup(state, "whole body", [], stage, cleanup, policy, evaluate, apply_steps, revert,
                            stage["label"], log)]
    groups = get_body_groups((state["report"] or {}).get("roles"))
    if attempts[0]["status"] == "rejected" and len(groups) > 1:
        for index, (name, roles) in enumerate(groups):
            if stage["fix"] in (WRIST_FIX, JOINT_FIX):
                group = stage["params"].get("group", "wrists")
                if not set(roles).intersection(JOINT_GROUPS[group]):
                    continue
            attempts.append(try_cleanup(state, name, roles, stage, cleanup, policy, evaluate, apply_steps, revert,
                                        f"{stage['label']}_{index + 1}", log))
            ranges = attempts[-1].pop("retry_ranges", [])
            if ranges:
                log(f"  Retrying {name} glitch cleanup outside new issues: {ranges}")
                attempts.append(try_cleanup(state, name, roles, stage, cleanup, policy, evaluate, apply_steps,
                                            revert, f"{stage['label']}_{index + 1}_partial", log, ranges))
    return attempts


def run_cleanup(state, cleanup, policy, evaluate, apply_steps, revert, log=None, clock=None):
    """Runs the cleanup stages on the kept result.

    Args:
        state (dict): {"report", "steps", "labels"} of the kept result (changed in place).
        cleanup (dict, str, or None): Cleanup options (see the module docstring).
        policy (dict): Resolved policy.
        evaluate (callable): Scores the scene.
        apply_steps (callable): apply_steps(steps, label).
        revert (callable): revert(label).
        log (callable, optional): Message printer.
        clock (callable, optional): Time source in seconds.

    Returns:
        dict or None: Round record (as run_profiles' "profiles" entries) plus "attempts"; None when off.
    """
    cleanup = normalize_cleanup(cleanup)
    if cleanup is None:
        return None
    log = log or (lambda text: None)
    clock = clock or time.monotonic
    started = clock()
    before = state["report"]
    stages = get_stages(cleanup)
    if not stages:
        return None
    titles = ", ".join(stage["title"] for stage in stages)
    log(f"Cleanup ({titles}, score {before.get('score')})")
    attempts = []
    for stage in stages:
        attempts.extend(run_stage(state, stage, cleanup, policy, evaluate, apply_steps, revert, log))
    kept = any(attempt["status"] in ("accepted", "applied") for attempt in attempts)
    status = "accepted" if kept else ("rejected" if any(attempt["status"] == "rejected" for attempt in attempts)
                                      else "nothing")
    reasons = [f"{attempt['label']}: {attempt['reason']}" for attempt in attempts
               if attempt["status"] in ("accepted", "applied")]
    return {"name": "cleanup", "status": status, "reason": "; ".join(reasons) or attempts[-1]["reason"],
            "score_before": before.get("score"), "score_after": state["report"].get("score"),
            "merit_before": policy_module.get_report_merit(before),
            "merit_after": policy_module.get_report_merit(state["report"]),
            "seconds": round(clock() - started, 1), "timed_out": False, "restart": False, "kept": kept,
            "attempts": attempts}
