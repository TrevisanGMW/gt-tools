"""
Glitch cleanup pass: rebuilds small glitches the checks do not flag, after the score-driven repairs.

The repair loop stops once a check passes, so glitches below the check limits stay (a hand that
shakes by 20 degrees, the leftovers of a repaired pop). The cleanup runs glitch_cleanup on the whole
clip, one body part at a time if needed, and keeps a part when the score does not drop by more than
``max_drop`` and no check drops by more than the policy's ``max_check_drop``. Smoothing a region can
expose a smaller glitch next to it (a hitch that its noisy neighbors hid), so checks the cleanup made
worse are first repaired with the usual repair ladders before the cleanup is judged. It is opt-in,
since it changes motion the checks consider fine.

Options (``cleanup`` argument of run_cleanup and auto_repair.run_profiles):
    preset (str): "default" or "strong" (see the glitch_cleanup fix).
    params (dict): Parameter overrides of the fix.
    max_drop (float): Score (merit) the cleanup may cost. Default 1.0.
    repair_drops (bool): Repair checks the cleanup made worse before judging it. Default True.
"""

import time

from . import policy as policy_module

CLEANUP_FIX = "glitch_cleanup"
CLEANUP_PRESETS = ("default", "strong")
DEFAULT_MAX_DROP = 1.0
ARM_WORDS = ("arm", "hand", "shoulder", "clavicle", "finger", "thumb")


def normalize_cleanup(cleanup):
    """Fills the cleanup options with defaults.

    Args:
        cleanup (dict, str, or None): Options, a preset name, or None (off).

    Returns:
        dict or None: {"preset", "params", "max_drop"}, None when off.

    Raises:
        ValueError: When the preset is unknown.
    """
    if not cleanup:
        return None
    if isinstance(cleanup, str):
        cleanup = {"preset": cleanup}
    preset = str(cleanup.get("preset") or "default").lower()
    if preset not in CLEANUP_PRESETS:
        raise ValueError(f'Cleanup preset must be one of {", ".join(CLEANUP_PRESETS)}, not "{preset}".')
    max_drop = cleanup.get("max_drop")
    return {"preset": preset, "params": dict(cleanup.get("params") or {}),
            "max_drop": DEFAULT_MAX_DROP if max_drop is None else float(max_drop),
            "repair_drops": bool(cleanup.get("repair_drops", True))}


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


def build_cleanup_steps(report, cleanup, roles):
    """Builds the glitch_cleanup steps over the whole clip.

    Args:
        report (dict): Report (for its frame range).
        cleanup (dict): Normalized cleanup options.
        roles (list): Role keys to clean (empty = every role).

    Returns:
        list: One step.
    """
    frame_range = (report or {}).get("frame_range") or [None, None]
    step = {"fix": CLEANUP_FIX, "frames": [int(frame_range[0]), int(frame_range[1])], "nodes": list(roles),
            "params": dict(cleanup["params"]), "check": "cleanup"}
    if cleanup["preset"] != "default":
        step["preset"] = cleanup["preset"]
    return [step]


def judge_cleanup(before, after, cleanup, policy):
    """Decides whether a cleanup is kept.

    Args:
        before (dict): Report before.
        after (dict): Report after.
        cleanup (dict): Normalized cleanup options.
        policy (dict): Resolved policy (for max_check_drop).

    Returns:
        tuple: (accepted, reason).
    """
    old_merit, new_merit = policy_module.get_report_merit(before), policy_module.get_report_merit(after)
    if old_merit is None or new_merit is None:
        return False, "a score is missing"
    text = f"score {policy_module.format_score(before)} -> {policy_module.format_score(after)}"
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


def build_cleanup_attempt(name, steps, status, before, after, reason, summary):
    """Builds an attempt record in the repair loop's format.

    Args:
        name (str): Body part.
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

    option = {"key": f"{CLEANUP_FIX}/{steps[0].get('preset', 'default')}",
              "label": f"Glitch Cleanup ({name}, {count_rebuilt(summary)} regions)", "params": steps[0]["params"]}
    record = auto_repair.build_attempt("cleanup", option, steps, status, before, after, reason, summary)
    record["profile"] = "cleanup"
    return record


def try_cleanup(state, name, roles, cleanup, policy, evaluate, apply_steps, revert, label, log):
    """Applies one cleanup and keeps it when the score holds.

    Args:
        state (dict): {"report", "steps", "labels"} of the kept result (changed in place when kept).
        name (str): Body part.
        roles (list): Role keys (empty = every role).
        cleanup (dict): Normalized options.
        policy (dict): Resolved policy.
        evaluate (callable): Scores the scene (None = no revalidation).
        apply_steps (callable): apply_steps(steps, label).
        revert (callable): revert(label).
        label (str): Unique label.
        log (callable): Message printer.

    Returns:
        dict: Attempt record.
    """
    before = state["report"]
    steps = build_cleanup_steps(before, cleanup, roles)
    summary = apply_steps(steps, label)
    if all(step.get("status") == "failed" for step in summary.get("steps") or []) or not count_rebuilt(summary):
        revert(label)
        log(f"  Cleanup {name}: nothing rebuilt")
        return build_cleanup_attempt(name, steps, "failed", before, None, "no glitch found", summary)
    after = evaluate()
    if after is None:
        state["steps"] = state["steps"] + steps
        state["labels"] = state["labels"] + [label]
        return build_cleanup_attempt(name, steps, "applied", before, None, "not revalidated", summary)
    accepted, reason = judge_cleanup(before, after, cleanup, policy)
    repair_steps, repair_labels = [], []
    if not accepted and cleanup["repair_drops"]:
        after, repair_steps, repair_labels = repair_worse_checks(before, after, policy, evaluate, apply_steps,
                                                                 revert, label, log)
        if repair_steps:
            accepted, reason = judge_cleanup(before, after, cleanup, policy)
            reason = f"{reason}, after {len(repair_steps)} repair step(s)"
    log(f"  Cleanup {name}: {'kept' if accepted else 'reverted'} ({reason})")
    if not accepted:
        for repair_label in reversed(repair_labels):
            revert(repair_label)
        revert(label)
        return build_cleanup_attempt(name, steps, "rejected", before, after, reason, summary)
    state.update(report=after, steps=state["steps"] + steps + repair_steps,
                 labels=state["labels"] + [label] + repair_labels)
    return build_cleanup_attempt(name, steps + repair_steps, "accepted", before, after, reason, summary)


def run_cleanup(state, cleanup, policy, evaluate, apply_steps, revert, log=None, clock=None):
    """Runs the glitch cleanup on the kept result: the whole body first, then part by part if rejected.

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
    log(f"Glitch cleanup ({cleanup['preset']}, score {before.get('score')})")
    attempts = [try_cleanup(state, "whole body", [], cleanup, policy, evaluate, apply_steps, revert,
                            "motion_eval_repair_cleanup", log)]
    groups = get_body_groups((before or {}).get("roles"))
    if attempts[0]["status"] == "rejected" and len(groups) > 1:
        for index, (name, roles) in enumerate(groups):
            attempts.append(try_cleanup(state, name, roles, cleanup, policy, evaluate, apply_steps, revert,
                                        f"motion_eval_repair_cleanup_{index + 1}", log))
    kept = any(attempt["status"] in ("accepted", "applied") for attempt in attempts)
    status = "accepted" if kept else ("rejected" if any(attempt["status"] == "rejected" for attempt in attempts)
                                      else "nothing")
    reasons = [attempt["reason"] for attempt in attempts if attempt["status"] in ("accepted", "applied")]
    return {"name": "cleanup", "status": status, "reason": "; ".join(reasons) or attempts[-1]["reason"],
            "score_before": before.get("score"), "score_after": state["report"].get("score"),
            "merit_before": policy_module.get_report_merit(before),
            "merit_after": policy_module.get_report_merit(state["report"]),
            "seconds": round(clock() - started, 1), "timed_out": False, "restart": False, "kept": kept,
            "attempts": attempts}
