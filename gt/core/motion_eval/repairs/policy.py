"""
Repair policy: which checks may be patched, with which repair and parameters, which files are in
scope, and when a patched result is good enough to keep. Pure data and decisions, no scene access.

    policy = policy_module.resolve_policy({"skip_above": 90, "checks": {"jitter": {"enabled": False}}})
    in_scope, reason = policy_module.check_file_scope(report["score"], report["status"], policy)
    options = policy_module.get_check_options(entry, report, policy)
    accepted, reason = policy_module.judge_result(before_report, after_report, policy, min_gain=1)

A policy dictionary:

    {
        "checks": {                         # one entry per check; missing checks use CHECK_DEFAULTS
            "foot_slide": {
                "enabled": True,
                "rung": "auto",             # "auto" = the check's ladder, or "fix/preset" such as "foot_lock/contact"
                "max_score": 100,           # patch only while the check scores below this
                "params": {"foot_lock": {"blend": 6}},   # overrides per fix key
            },
        },
        "statuses": ["failed", "warning"],  # file results that are patched
        "skip_above": 90,                   # skip files scoring at or above (None = off)
        "skip_below": None,                 # skip files scoring below (None = off)
        "strategy": "one_at_a_time",        # "one_at_a_time", "staged", or "all_at_once"
        "try_fallbacks": True,              # one_at_a_time: try the next ladder rung when a repair is rejected
        "max_attempts": 3,                  # repairs tried per check (one_at_a_time)
        "min_step_gain": 1,                 # one_at_a_time: overall gain needed to keep one check's repair
        "min_gain": 1,                      # overall gain needed to keep the patched file
        "max_check_drop": 10,               # reject when another check drops more than this (None = off)
        "repair_passed_checks": True,       # also repair checks that passed but still flag frames
        "split_steps": True,                # one_at_a_time: retry a rejected multi-span repair span by span
        "passes": 2,                        # one_at_a_time: rounds over the flagged checks
        "rotate_ladders": 0,                # "auto" checks start this many rungs into their ladder
    }

Gains are measured on the unclamped score (get_report_merit), so a repair still counts when the
overall score is stuck at 0 because the file has many issues.
"""

import copy

from . import planner
from . import contact_quality
from . import registry

STRATEGY_ONE_AT_A_TIME = "one_at_a_time"
STRATEGY_STAGED = "staged"
STRATEGY_ALL_AT_ONCE = "all_at_once"
STRATEGIES = (STRATEGY_ONE_AT_A_TIME, STRATEGY_STAGED, STRATEGY_ALL_AT_ONCE)
RUNG_AUTO = "auto"
FILE_STATUSES = ("failed", "warning")
CHECK_DEFAULTS = {"enabled": True, "rung": RUNG_AUTO, "max_score": 100, "params": {}}
ACCEPTANCE_MODES = {"score": "Score Improvement", "issue": "Issue Improvement", "hybrid": "Hybrid"}
DEFAULT_POLICY = {
    "acceptance_mode": "score",
    "repair_high_confidence": False,
    "confidence_only": False,
    "checks": {},
    "statuses": list(FILE_STATUSES),
    "skip_above": 90,
    "skip_below": None,
    "strategy": STRATEGY_ONE_AT_A_TIME,
    "try_fallbacks": True,
    "max_attempts": 3,
    "min_step_gain": 1,
    "min_gain": 1,
    "max_check_drop": 10,
    "repair_passed_checks": True,
    "split_steps": True,
    "passes": 2,
    "rotate_ladders": 0,
}
MAX_PASSES = 5


def get_patchable_checks():
    """Lists the checks that have at least one repair, in the order repairs run.

    Returns:
        list: Check keys (CHECK_ORDER first, then any other check with a ladder).
    """
    keys = [key for key in planner.CHECK_ORDER if registry.LADDERS.get(key)]
    keys.extend(sorted(key for key in registry.LADDERS if key not in keys and registry.LADDERS[key]))
    return keys


def get_rung_choices(check_key):
    """Lists the repair choices of a check: "auto" plus every ladder rung.

    Args:
        check_key (str): Check key.

    Returns:
        list: (value, label) tuples. The value is "auto" or "fix/preset".
    """
    choices = [(RUNG_AUTO, "Auto (try the ladder in order)")]
    for rung in registry.get_ladder(check_key):
        choices.append((rung["key"], planner.get_option_label(rung["fix"], rung["preset"])))
    return choices


def parse_rung(rung_value):
    """Splits a "fix/preset" rung value.

    Args:
        rung_value (str): "auto", "fix", or "fix/preset".

    Returns:
        tuple: (fix_key, preset_name), or (None, None) for "auto" or empty values.
    """
    text = str(rung_value or "").strip().lower()
    if not text or text == RUNG_AUTO:
        return None, None
    fix_key, _, preset_name = text.partition("/")
    return fix_key, preset_name or registry.DEFAULT_PRESET


def to_optional_number(value):
    """Turns a threshold value into a number, or None when it is off.

    Args:
        value (object): Number, numeric text, None, or "".

    Returns:
        float or int or None: Number, or None.
    """
    if value in (None, ""):
        return None
    number = float(value)
    return int(number) if number.is_integer() else number


def resolve_check_policy(policy, check_key):
    """Gets the complete settings of one check.

    Args:
        policy (dict): Policy (resolved or partial).
        check_key (str): Check key.

    Returns:
        dict: {"enabled", "rung", "max_score", "params"}.
    """
    resolved = copy.deepcopy(CHECK_DEFAULTS)
    resolved.update(copy.deepcopy((policy.get("checks") or {}).get(check_key) or {}))
    resolved["enabled"] = bool(resolved.get("enabled"))
    resolved["rung"] = str(resolved.get("rung") or RUNG_AUTO).strip().lower()
    resolved["max_score"] = to_optional_number(resolved.get("max_score"))
    resolved["params"] = dict(resolved.get("params") or {})
    return resolved


def resolve_policy(policy=None):
    """Merges a partial policy with the defaults.

    Args:
        policy (dict, optional): Partial policy.

    Returns:
        dict: Complete policy with every patchable check listed.
    """
    resolved = copy.deepcopy(DEFAULT_POLICY)
    for key, value in (policy or {}).items():
        if key in resolved:
            resolved[key] = copy.deepcopy(value)
    check_keys = get_patchable_checks() + [key for key in (resolved.get("checks") or {}) if key not in
                                           registry.LADDERS]
    resolved["checks"] = dict((key, resolve_check_policy(resolved, key)) for key in check_keys)
    resolved["statuses"] = [str(status).lower() for status in resolved.get("statuses") or []]
    if resolved["acceptance_mode"] not in ACCEPTANCE_MODES:
        resolved["acceptance_mode"] = "score"
    if resolved["strategy"] not in STRATEGIES:
        resolved["strategy"] = STRATEGY_ONE_AT_A_TIME
    resolved["try_fallbacks"] = bool(resolved.get("try_fallbacks"))
    resolved["max_attempts"] = max(1, int(resolved.get("max_attempts") or 1))
    resolved["repair_passed_checks"] = bool(resolved.get("repair_passed_checks"))
    resolved["split_steps"] = bool(resolved.get("split_steps"))
    resolved["passes"] = min(MAX_PASSES, max(1, int(resolved.get("passes") or 1)))
    resolved["rotate_ladders"] = max(0, int(resolved.get("rotate_ladders") or 0))
    for key in ("skip_above", "skip_below", "max_check_drop"):
        resolved[key] = to_optional_number(resolved.get(key))
    for key in ("min_step_gain", "min_gain"):
        resolved[key] = max(0, to_optional_number(resolved.get(key)) or 0)
    return resolved


def validate_policy(policy):
    """Lists problems that stop a policy from running.

    Args:
        policy (dict): Policy.

    Returns:
        list: Error messages. Empty when valid.
    """
    errors = []
    try:
        resolved = resolve_policy(policy)
    except (TypeError, ValueError) as exception:
        return [f"invalid value: {exception}"]
    if not resolved["statuses"]:
        errors.append("no file result (failed or warning) is selected for patching")
    if not any(check["enabled"] for check in resolved["checks"].values()):
        errors.append("no check is enabled for repair")
    for check_key, check in resolved["checks"].items():
        if not check["enabled"]:
            continue
        fix_key, preset_name = parse_rung(check["rung"])
        if fix_key is not None:
            known = [rung["key"] for rung in registry.get_ladder(check_key)]
            if registry.get_rung_key(fix_key, preset_name) not in known:
                errors.append(f'{check_key}: "{check["rung"]}" is not one of its repairs')
        for params_fix in check["params"]:
            try:
                definition = registry.get_fix(params_fix)
            except KeyError:
                errors.append(f'{check_key}: parameters for unknown fix "{params_fix}"')
                continue
            unknown = [name for name in check["params"][params_fix] if name not in definition.parameters]
            if unknown:
                errors.append(f"{check_key}: unknown {params_fix} parameter(s): {', '.join(unknown)}")
    skip_above, skip_below = resolved["skip_above"], resolved["skip_below"]
    if skip_above is not None and skip_below is not None and skip_below >= skip_above:
        errors.append("the low score limit must be below the high score limit")
    return errors


def check_file_scope(score, status, policy):
    """Decides whether a file is patched at all, from its overall result.

    Args:
        score (float): Overall score.
        status (str): Overall status ("passed", "warning", "failed").
        policy (dict): Resolved policy.

    Returns:
        tuple: (in_scope, reason). The reason explains a skip.
    """
    if str(status or "").lower() not in policy["statuses"]:
        return False, f"result is {status}, not one of {', '.join(policy['statuses'])}"
    if score is None:
        return True, ""
    if policy["skip_above"] is not None and score >= policy["skip_above"]:
        return False, f"score {score} is at or above {policy['skip_above']}"
    if policy["skip_below"] is not None and score < policy["skip_below"]:
        return False, f"score {score} is below {policy['skip_below']} (regenerate instead)"
    return True, ""


def scope_report(report, policy):
    """Restricts a high-score exception to high-confidence contact events.

    Args:
        report (dict): Current evaluation.
        policy (dict): Resolved policy.

    Returns:
        tuple: In scope, reason, and policy scoped to this file.
    """
    score, status = report.get("score"), report.get("status")
    accepted, reason = check_file_scope(score, status, policy)
    if accepted or not policy.get("repair_high_confidence") or score is None:
        return accepted, reason, policy
    if policy["skip_below"] is not None and score < policy["skip_below"]:
        return False, reason, policy
    if status != "passed" and status not in policy["statuses"]:
        return False, reason, policy
    restricted = dict(policy, confidence_only=True)
    if any(check_entry_scope(entry, restricted)[0] for entry in report.get("checks", [])):
        return True, "", restricted
    return False, reason, policy


def eligible_entry(entry, policy):
    """Filters automatic plans to supported events at the required confidence.

    Args:
        entry (dict): One report check.
        policy (dict): Resolved policy.

    Returns:
        dict: Entry with eligible events only.
    """
    if "contact_events" not in entry:
        return entry
    minimum = 0.9 if policy.get("confidence_only") else 0.0
    return dict(entry, contact_events=[event for event in entry["contact_events"]
                                       if not event.get("review") and event.get("confidence", 0.0) >= minimum])


def check_entry_scope(entry, policy, allowed_checks=None):
    """Decides whether one check of a report is patched.

    Args:
        entry (dict): Check entry of a report.
        policy (dict): Resolved policy.
        allowed_checks (collection, optional): Only these check keys (for example the checks a
            report flagged). None allows every check.

    Returns:
        tuple: (in_scope, reason).
    """
    check_key = entry.get("key", "")
    if entry.get("report_only"):
        return False, "report only"
    if policy.get("confidence_only") or "contact_events" in entry:
        if not eligible_entry(entry, policy).get("contact_events"):
            return False, "needs review or lacks confident contact evidence"
    if allowed_checks is not None and check_key not in allowed_checks:
        return False, "not flagged in the source report"
    check = policy["checks"].get(check_key)
    if not check or not registry.LADDERS.get(check_key):
        return False, registry.NOT_PATCHABLE.get(check_key, "no repair exists for this check")
    if not check["enabled"]:
        return False, "repair is turned off for this check"
    if not planner.is_patchable_entry(entry, get_check_statuses(policy)):
        return False, "nothing to repair"
    score = entry.get("score")
    local = entry.get("contact_events") and (policy.get("confidence_only") or policy["acceptance_mode"] != "score")
    if (check["max_score"] is not None and score is not None and score >= check["max_score"]
            and not (local and check["max_score"] == 100)):
        return False, f"check score {score} is at or above {check['max_score']}"
    return True, ""


def get_check_statuses(policy):
    """Gets the check statuses a policy repairs.

    Args:
        policy (dict): Resolved policy.

    Returns:
        tuple: Check statuses ("passed" too when repair_passed_checks is on).
    """
    if policy.get("repair_passed_checks"):
        return planner.PATCHABLE_STATUSES + (planner.STATUS_PASSED,)
    return planner.PATCHABLE_STATUSES


def get_fix_params(check_policy, fix_key):
    """Gets the parameter overrides a check sets for one fix.

    Args:
        check_policy (dict): Resolved check settings.
        fix_key (str): Fix key.

    Returns:
        dict: Overrides (only parameters the fix knows).
    """
    overrides = dict((check_policy.get("params") or {}).get(fix_key) or {})
    try:
        known = registry.get_fix(fix_key).parameters
    except KeyError:
        return {}
    return dict((name, value) for name, value in overrides.items() if name in known)


def get_check_options(entry, report, policy):
    """Lists the repairs to try for a check, in order, with their parameter overrides.

    "auto" uses the check's ladder (started rotate_ladders rungs in, the skipped rungs moved to the
    end). A chosen rung goes first, followed by the later ladder rungs when fallbacks are on. The
    list is cut to max_attempts (one_at_a_time) or one (all_at_once).

    Args:
        entry (dict): Check entry.
        report (dict): Report (for its roles).
        policy (dict): Resolved policy.

    Returns:
        list: {"fix", "preset", "key", "label", "params"} dictionaries.
    """
    check = policy["checks"].get(entry.get("key", "")) or resolve_check_policy(policy, entry.get("key", ""))
    available = planner.get_repair_options(entry, report, get_check_statuses(policy))
    fix_key, preset_name = parse_rung(check["rung"])
    # Whole-stance reconstruction can affect review events. Require an explicit choice and revalidation.
    if (fix_key != "stance_cleanup" or policy.get("confidence_only")
            or policy["strategy"] == STRATEGY_ALL_AT_ONCE):
        available = [option for option in available if option["fix"] != "stance_cleanup"]
    if fix_key is not None:
        chosen_key = registry.get_rung_key(fix_key, preset_name)
        keys = [option["key"] for option in available]
        if chosen_key not in keys:
            return []
        start = keys.index(chosen_key)
        available = available[start:] if policy["try_fallbacks"] else available[start:start + 1]
    else:
        rotation = policy.get("rotate_ladders", 0) % len(available) if available else 0
        available = available[rotation:] + available[:rotation]
        if not policy["try_fallbacks"]:
            available = available[:1]
    limit = policy["max_attempts"] if policy["strategy"] == STRATEGY_ONE_AT_A_TIME else 1
    options = []
    for option in available[:limit]:
        option = dict(option)
        option["params"] = get_fix_params(check, option["fix"])
        options.append(option)
    return options


def get_check_scores(report):
    """Maps each scored check of a report to its score.

    Args:
        report (dict): Report or batch entry.

    Returns:
        dict: Check key to score.
    """
    scores = {}
    for entry in (report or {}).get("checks") or []:
        if entry.get("report_only") or entry.get("status") in (None, "disabled") or entry.get("score") is None:
            continue
        scores[entry.get("key")] = entry["score"]
    return scores


def find_check_drops(before, after, limit):
    """Lists checks whose score dropped by more than a limit.

    Args:
        before (dict): Report before.
        after (dict): Report after.
        limit (float or None): Allowed drop. None turns the guard off.

    Returns:
        list: {"key", "before", "after", "change"} for each check over the limit, worst first.
    """
    if limit is None:
        return []
    before_scores = get_check_scores(before)
    drops = []
    for key, new_score in get_check_scores(after).items():
        old_score = before_scores.get(key)
        if old_score is None:
            continue
        change = new_score - old_score
        if -change > limit:
            drops.append({"key": key, "before": old_score, "after": new_score, "change": change})
    return sorted(drops, key=lambda item: item["change"])


def get_entry_merit(entry):
    """Gets a check's score before it was clamped to 0 (reports from older versions give the score).

    Args:
        entry (dict): Check entry.

    Returns:
        float: Unclamped score.
    """
    value = entry.get("raw_score")
    return float(entry["score"]) if value is None else min(100.0, float(value))


def get_report_merit(report):
    """Gets a report's score before it is clamped to 0-100.

    With the default penalty-sum method a file with many issues scores 0 however many of them are
    repaired; the unclamped value (100 minus every weighted penalty) still shows each gain. Other
    methods do not clamp, so their merit is the score itself.

    Args:
        report (dict): Report or batch entry.

    Returns:
        float or None: Merit, or None without a score.
    """
    report = report or {}
    method = (report.get("settings") or {}).get("score_method", "penalty_sum")
    scored = [entry for entry in report.get("checks") or [] if entry.get("score") is not None
              and entry.get("status") not in (None, "disabled")]
    if method != "penalty_sum" or not scored or any("weight" not in entry for entry in scored):
        return None if report.get("score") is None else float(report["score"])
    penalty = sum((100.0 - get_entry_merit(entry)) * float(entry["weight"]) for entry in scored
                  if float(entry["weight"]) > 0)
    return round(100.0 - penalty, 2)


def format_score(report):
    """Formats a report's score, adding the unclamped merit when the score is clamped.

    Args:
        report (dict): Report.

    Returns:
        str: For example "0 (-484)" or "72".
    """
    score, merit = report.get("score"), get_report_merit(report)
    if merit is None or score is None or abs(merit - float(score)) < 0.5:
        return str(score)
    return f"{score} ({merit:g})"


def judge_result(before, after, policy, min_gain, steps=None):
    """Decides whether a patched result is kept.

    The gain is measured on the unclamped merit (get_report_merit), so repairs still count while
    the overall score is clamped at 0.

    Args:
        before (dict): Report before the patch.
        after (dict): Report after the patch.
        policy (dict): Resolved policy (for max_check_drop).
        steps (list, optional): Planned corrections with per-event measurement context.
        min_gain (float): Overall score gain needed (0 keeps results that did not drop).

    Returns:
        tuple: (accepted, reason).
    """
    old_merit, new_merit = get_report_merit(before), get_report_merit(after)
    if old_merit is None or new_merit is None:
        return False, "a score is missing"
    old_text, new_text = format_score(before), format_score(after)
    gain = new_merit - old_merit
    mode = policy.get("acceptance_mode", "score")
    local_reason = ""
    if mode != "score" and steps:
        measured, improved, local_reason = contact_quality.compare(before, after, steps)
        if measured and not improved:
            return False, local_reason
        if improved and all(step.get("contact") for step in steps):
            min_gain = 0 if mode == "hybrid" else gain
    if gain + 1e-8 < min_gain:
        if gain < 0:
            return False, f"score dropped {old_text} -> {new_text}"
        return False, f"score {old_text} -> {new_text} gained less than {min_gain}"
    drops = find_check_drops(before, after, policy["max_check_drop"])
    if drops:
        worst = drops[0]
        return False, (f"{worst['key']} dropped {worst['before']} -> {worst['after']} "
                       f"(more than {policy['max_check_drop']})")
    message = f"score {old_text} -> {new_text}"
    return True, f"{message}, {local_reason}" if local_reason else message


def get_flagged_checks(report):
    """Lists the checks a report flagged (failed or warning).

    Args:
        report (dict): Report or batch entry.

    Returns:
        set: Check keys.
    """
    return set(entry.get("key") for entry in (report or {}).get("checks") or []
               if not entry.get("report_only") and (entry.get("status") in planner.PATCHABLE_STATUSES
                                                   or entry.get("contact_events")))
