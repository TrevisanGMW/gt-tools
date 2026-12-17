"""
Fallback profiles: extra repair rounds with different policy settings, run one after another on the
same file until it reaches a target score, the fallback time limit runs out (the first profile
always finishes; the limit counts from its end), or no profile is left.

Each profile is a set of policy overrides laid over the base policy (the check settings stay). A
profile starts from the result of the ones before it, and a profile that does not raise the score
leaves the file as it found it, so later profiles can only add improvements. A restart profile
starts again from the original file instead (a different first choice per check can escape a dead
end) and is kept only when it beats the best result so far; otherwise the best result is restored.

    chain = profiles.resolve_chain(["thorough", "staged"])
    for profile in chain:
        profile_policy = profiles.build_profile_policy(base_policy, profile)

Built-in profiles:
    default: the base policy as it is.
    thorough: every ladder rung, more passes, smaller gains accepted, a looser check-drop guard.
    staged: the stage-by-stage strategy, for repairs that only help together (feet with hips,
        ground with contacts).
    gentle: one repair per check and a strict check-drop guard, for files where bigger repairs
        keep breaking other checks.
    alternate: restart from the original file, trying each check's second repair first.
"""

import copy

from . import policy as policy_module

PROFILE_DEFAULT = "default"
PROFILE_THOROUGH = "thorough"
PROFILE_STAGED = "staged"
PROFILE_GENTLE = "gentle"
PROFILE_ALTERNATE = "alternate"
BUILTIN_PROFILES = {
    PROFILE_DEFAULT: {
        "label": "Default",
        "description": "The base settings as they are.",
        "overrides": {},
    },
    PROFILE_THOROUGH: {
        "label": "Thorough",
        "description": "Tries every repair of a check, runs more passes, and keeps smaller gains.",
        "overrides": {"strategy": policy_module.STRATEGY_ONE_AT_A_TIME, "try_fallbacks": True,
                      "max_attempts": 8, "passes": 3, "min_step_gain": 0.5, "split_steps": True,
                      "repair_passed_checks": True, "max_check_drop": 20},
    },
    PROFILE_STAGED: {
        "label": "Staged",
        "description": "Repairs stage by stage so repairs that only help together are scored together.",
        "overrides": {"strategy": policy_module.STRATEGY_STAGED, "split_steps": True, "max_check_drop": 20},
    },
    PROFILE_GENTLE: {
        "label": "Gentle",
        "description": "One repair per check and a strict check-drop guard.",
        "overrides": {"strategy": policy_module.STRATEGY_ONE_AT_A_TIME, "max_attempts": 1, "passes": 1,
                      "max_check_drop": 5, "split_steps": True},
    },
    PROFILE_ALTERNATE: {
        "label": "Alternate",
        "description": "Starts again from the original file, trying each check's second repair first, and "
                       "keeps whichever result scores higher.",
        "overrides": {"strategy": policy_module.STRATEGY_ONE_AT_A_TIME, "rotate_ladders": 1, "max_attempts": 4,
                      "passes": 2, "split_steps": True},
        "restart": True,
    },
}
DEFAULT_CHAIN = (PROFILE_ALTERNATE, PROFILE_THOROUGH, PROFILE_STAGED)
PROFILE_KEYS = ("strategy", "try_fallbacks", "max_attempts", "min_step_gain", "max_check_drop",
                "repair_passed_checks", "split_steps", "passes", "rotate_ladders")


def list_profiles():
    """Lists the built-in profiles.

    Returns:
        list: (key, label, description) tuples, in a stable order.
    """
    order = (PROFILE_DEFAULT, PROFILE_ALTERNATE, PROFILE_THOROUGH, PROFILE_STAGED, PROFILE_GENTLE)
    return [(key, BUILTIN_PROFILES[key]["label"], BUILTIN_PROFILES[key]["description"]) for key in order]


def resolve_profile(profile):
    """Turns a profile name or dictionary into a complete profile.

    Args:
        profile (str or dict): Built-in profile key, or {"name", "overrides", "restart"} with policy
            overrides.

    Returns:
        dict: {"name", "label", "overrides", "restart"}.

    Raises:
        KeyError: When a name is not a built-in profile.
    """
    if isinstance(profile, dict):
        name = str(profile.get("name") or "custom")
        overrides = dict((key, value) for key, value in (profile.get("overrides") or {}).items()
                         if key in PROFILE_KEYS)
        return {"name": name, "label": str(profile.get("label") or name), "overrides": copy.deepcopy(overrides),
                "restart": bool(profile.get("restart"))}
    key = str(profile or "").strip().lower()
    if key not in BUILTIN_PROFILES:
        raise KeyError(f'unknown repair profile "{profile}"')
    definition = BUILTIN_PROFILES[key]
    return {"name": key, "label": definition["label"], "overrides": copy.deepcopy(definition["overrides"]),
            "restart": bool(definition.get("restart"))}


def resolve_chain(profiles=None):
    """Resolves a list of profiles, dropping repeats.

    Args:
        profiles (list, optional): Profile names or dictionaries. None uses DEFAULT_CHAIN.

    Returns:
        list: Resolved profiles.
    """
    chain = []
    seen = set()
    for profile in DEFAULT_CHAIN if profiles is None else profiles:
        resolved = resolve_profile(profile)
        if resolved["name"] in seen:
            continue
        seen.add(resolved["name"])
        chain.append(resolved)
    return chain


def validate_chain(profiles):
    """Lists problems in a profile list.

    Args:
        profiles (list): Profile names or dictionaries.

    Returns:
        list: Error messages. Empty when valid.
    """
    errors = []
    for profile in profiles or []:
        try:
            resolve_profile(profile)
        except KeyError as exception:
            errors.append(exception.args[0])
    return errors


def build_profile_policy(base_policy, profile):
    """Lays a profile's overrides over a policy.

    Args:
        base_policy (dict): Policy (resolved or partial).
        profile (dict): Resolved profile.

    Returns:
        dict: Resolved policy for the profile.
    """
    merged = copy.deepcopy(base_policy or {})
    merged.update(copy.deepcopy(profile.get("overrides") or {}))
    return policy_module.resolve_policy(merged)


def reached_target(report, target_score):
    """Checks whether a report reached the target score.

    Args:
        report (dict): Report.
        target_score (float or None): Target. None never stops early.

    Returns:
        bool: True when the score is at or above the target.
    """
    score = (report or {}).get("score")
    return target_score is not None and score is not None and score >= target_score
