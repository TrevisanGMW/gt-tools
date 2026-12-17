"""
Builds patch steps straight from an evaluation report: which repairs fit a failed or warning
check, and the steps (frames, nodes, parameters) that run them on the reported spans.

Pure data; the steps go to apply.apply_entry({"steps": steps}, ...).

    options = planner.get_repair_options(entry, report)
    steps = planner.build_steps(entry, options[0]["fix"], options[0]["preset"], report=report)
"""

from . import registry

PATCHABLE_STATUSES = ("failed", "warning")
STATUS_PASSED = "passed"
# How each fix picks its nodes: "auto" finds them itself (feet, hips), "nodes" needs the joints to
# change, and "label" takes one report label such as "left knee" per step.
NODE_MODES = {
    "span_bridge": "nodes",
    "span_smooth": "nodes",
    "spike_clamp": "nodes",
    "channel_restore": "nodes",
    "bone_length_restore": "nodes",
    "limit_clamp": "label",
    "leg_spread": "offenders",
    "step_restore": "nodes",
    "twist_rebuild": "nodes",
    "glitch_cleanup": "nodes",
    "noise_filter": "nodes",
}
# Joints a limit-check offender label stands for (child last). Roles a skeleton does not map are dropped.
LABEL_ROLES = {
    "elbow": ("{side}_arm", "{side}_forearm"),
    "knee": ("{side}_up_leg", "{side}_leg"),
    "wrist": ("{side}_hand",),
    "forearm": ("{side}_forearm", "{side}_hand"),
    "shin": ("{side}_leg", "{side}_foot"),
    "foot": ("{side}_foot",),
    "head": ("neck", "head"),
    "spine": ("spine", "chest"),
}
LIMIT_JOINTS = ("knee", "elbow")
# Checks whose offenders move because of their parents (a foot jumps because the thigh and knee
# rotate), so the repair also changes the joints above the offender.
CHAIN_CHECKS = ("motion_hitches",)
ROLE_CHAINS = {
    "{side}_toe": ("{side}_up_leg", "{side}_leg", "{side}_foot", "{side}_toe"),
    "{side}_heel": ("{side}_up_leg", "{side}_leg", "{side}_foot"),
    "{side}_foot": ("{side}_up_leg", "{side}_leg", "{side}_foot"),
    "{side}_leg": ("{side}_up_leg", "{side}_leg"),
    "{side}_hand": ("{side}_arm", "{side}_forearm", "{side}_hand"),
    "{side}_forearm": ("{side}_arm", "{side}_forearm"),
    "head": ("neck", "head"),
}
# Seconds added around each reported span. Foot locks need frames to ease onto and off the pin, and
# slide reports are often only a few frames long (a lock shorter than 7 frames is skipped).
SPAN_PADDING_SECONDS = {"foot_lock": 0.2}
# Repair stages, in order: broken data first, then pops, the body path, poses, noise, and the feet
# last, so each stage sees the result of the ones before it (a sinking body makes feet flicker, a
# speed dash makes them slide). The "staged" strategy re-plans from a fresh report between stages.
REPAIR_STAGES = (
    ("broken data", ("invalid_values", "scale_changes", "bone_length_changes")),
    ("pops", ("position_pops", "rotation_pops", "twist_flip", "motion_hitches")),
    ("body path", ("excessive_speed", "below_ground", "floating", "airborne_gravity")),
    ("poses", ("knee_hyperextension", "elbow_hyperextension", "knee_side_bend", "elbow_side_bend", "wrist_bend",
               "forearm_twist", "leg_twist", "spine_twist", "head_turn", "limb_intersection")),
    ("noise", ("jitter",)),
    ("feet", ("ground_penetration", "contact_flicker", "loss_of_support", "planted_foot_jitter",
              "foot_slide", "planted_foot_drift", "vertical_body_motion")),
)
# Order used when several repairs run: the stages above, flattened.
CHECK_ORDER = tuple(check_key for _, stage_checks in REPAIR_STAGES for check_key in stage_checks)


def get_node_mode(fix_key):
    """Gets how a fix picks its nodes.

    Args:
        fix_key (str): Fix key.

    Returns:
        str: "auto", "nodes", "label", or "offenders" (the raw offender labels, one step).
    """
    return NODE_MODES.get(fix_key, "auto")


def is_patchable_entry(entry, statuses=PATCHABLE_STATUSES):
    """Checks whether a report entry has an issue a repair could target.

    Args:
        entry (dict): Check entry of a report.
        statuses (tuple): Check statuses that may be repaired. Add "passed" to repair checks that
            passed but still flag frames (they still cost points).

    Returns:
        bool: True for checks in those statuses with frame spans.
    """
    return entry.get("status") in statuses and bool(entry.get("spans"))


def split_side_label(label):
    """Splits a label such as "left knee" into its side and part.

    Args:
        label (str): Offender label.

    Returns:
        tuple: (side or "", part) in lower case.
    """
    words = str(label or "").strip().lower().split()
    if len(words) == 2 and words[0] in ("left", "right"):
        return words[0], words[1]
    return "", " ".join(words)


def get_offender_nodes(label, roles=None):
    """Turns an offender label into node names or role keys a fix can resolve.

    Args:
        label (str): Offender label, for example "foot_l (left_foot)", "left forearm", or "head".
        roles (dict, optional): Resolved roles of the report; unmapped roles are dropped.

    Returns:
        list: Role keys or node labels (empty when the label names no joint).
    """
    if " > " in str(label or ""):
        # A bone such as "LeftArm (left_arm) > LeftForeArm (left_forearm)": the child carries the length.
        return [str(label).split(" > ")[-1]]
    side, part = split_side_label(label)
    if part in LABEL_ROLES:
        names = [role.format(side=side) for role in LABEL_ROLES[part]]
        if "{side}" in LABEL_ROLES[part][0] and not side:
            return []
        if roles:
            names = [name for name in names if name in roles]
        return names
    return [str(label)] if label else []


def get_label_role(label):
    """Gets the role key a report label carries, such as "left_foot" in "foot_l (left_foot)".

    Args:
        label (str): Offender label.

    Returns:
        str: Role key, or "".
    """
    text = str(label or "").strip()
    if text.endswith(")") and " (" in text:
        return text[text.rindex(" (") + 2:-1]
    return ""


def get_chain_nodes(label, roles=None):
    """Expands an offender to the joints that move it (the limb above it).

    Args:
        label (str): Offender label.
        roles (dict, optional): Resolved roles; unmapped roles are dropped.

    Returns:
        list: Role keys, or the label itself when it has no known chain.
    """
    role = get_label_role(label)
    for side in ("left", "right", ""):
        for pattern, chain in ROLE_CHAINS.items():
            if pattern.format(side=side) == role and ("{side}" in pattern) == bool(side):
                names = [part.format(side=side) for part in chain]
                return [name for name in names if not roles or name in roles] or [str(label)]
    return get_offender_nodes(label, roles)


def get_entry_nodes(entry, roles=None):
    """Collects the nodes of every offender of a check entry, without duplicates.

    Offenders of CHAIN_CHECKS are expanded to the limb joints above them.

    Args:
        entry (dict): Check entry.
        roles (dict, optional): Resolved roles of the report.

    Returns:
        list: Role keys or node labels.
    """
    nodes = []
    expand = get_chain_nodes if entry.get("key") in CHAIN_CHECKS else get_offender_nodes
    for offender in entry.get("offenders") or []:
        for name in expand(offender.get("name"), roles):
            if name not in nodes:
                nodes.append(name)
    return nodes


def get_limit_labels(entry):
    """Lists the "side joint" labels a limit_clamp step can take from a check entry.

    Args:
        entry (dict): Check entry.

    Returns:
        list: Labels such as "left knee".
    """
    labels = []
    for offender in entry.get("offenders") or []:
        side, part = split_side_label(offender.get("name"))
        label = f"{side} {part}"
        if side and part in LIMIT_JOINTS and label not in labels:
            labels.append(label)
    return labels


def get_unavailable_reason(entry, fix_key, report=None, statuses=PATCHABLE_STATUSES):
    """Explains why a fix cannot run on a check entry.

    Args:
        entry (dict): Check entry.
        fix_key (str): Fix key.
        report (dict, optional): Report (for its roles; fixes that find their own joints need them).
        statuses (tuple): Check statuses that may be repaired.

    Returns:
        str: Reason, or "" when the fix can run.
    """
    if not is_patchable_entry(entry, statuses):
        return "the check has no failed or warning frames"
    node_mode = get_node_mode(fix_key)
    if node_mode == "nodes" and not get_entry_nodes(entry, (report or {}).get("roles")):
        return "no offender joint was reported"
    if node_mode == "label" and not get_limit_labels(entry):
        return "no knee or elbow offender was reported"
    if node_mode == "offenders" and report is not None and not report.get("roles"):
        return "needs a skeleton to find the legs"
    if node_mode == "auto" and report is not None and not report.get("roles"):
        return "needs a skeleton to find the hips and legs"
    return ""


def get_repair_options(entry, report=None, statuses=PATCHABLE_STATUSES):
    """Lists the repairs that can run on a check entry, in the order to try them.

    Args:
        entry (dict): Check entry.
        report (dict, optional): Report (for its roles and mode).
        statuses (tuple): Check statuses that may be repaired.

    Returns:
        list: {"fix", "preset", "key", "label", "when"} dictionaries.
    """
    options = []
    for rung in registry.get_ladder(entry.get("key", "")):
        if rung["fix"] == "weight_transfer" and rung["preset"] == "roll":
            if not any(event.get("transfer_frames") for event in entry.get("contact_events") or []):
                continue
        if get_unavailable_reason(entry, rung["fix"], report, statuses):
            continue
        option = dict(rung)
        option["label"] = get_option_label(rung["fix"], rung["preset"])
        options.append(option)
    return options


def get_option_label(fix_key, preset_name):
    """Builds a readable name for a fix and preset.

    Args:
        fix_key (str): Fix key.
        preset_name (str): Preset name.

    Returns:
        str: For example "Foot Lock" or "Span Bridge (partial)".
    """
    label = registry.get_fix(fix_key).label
    if preset_name and preset_name != registry.DEFAULT_PRESET:
        label = f"{label} ({preset_name})"
    return label


def get_no_repair_reason(entry, report=None):
    """Explains why a check entry has no repair.

    Args:
        entry (dict): Check entry.
        report (dict, optional): Report.

    Returns:
        str: Reason.
    """
    check_key = entry.get("key", "")
    if check_key in registry.NOT_PATCHABLE:
        return registry.NOT_PATCHABLE[check_key]
    if not is_patchable_entry(entry):
        return "Nothing to repair (the check did not fail or warn)."
    rungs = registry.get_ladder(check_key)
    if not rungs:
        return "No repair exists for this check."
    reason = get_unavailable_reason(entry, rungs[0]["fix"], report)
    return f"{reason[0].upper()}{reason[1:]}." if reason else "No repair is available."


def get_step_spans(spans, fix_key, report=None):
    """Pads reported spans for fixes that need room around them, merging spans that then overlap.

    Args:
        spans (list): Reported [start, end] frame spans.
        fix_key (str): Fix key (see SPAN_PADDING_SECONDS).
        report (dict, optional): Report, for its fps and frame range.

    Returns:
        list: [start, end] spans in frame order.
    """
    spans = sorted([int(span[0]), int(span[1])] for span in spans)
    seconds = SPAN_PADDING_SECONDS.get(fix_key, 0.0)
    if not seconds or not spans:
        return spans
    report = report or {}
    padding = int(round(seconds * float(report.get("fps") or 30.0)))
    low, high = (report.get("frame_range") or [None, None])[:2]
    merged = []
    for start, end in spans:
        start, end = start - padding, end + padding
        if low is not None:
            start = max(int(low), start)
        if high is not None:
            end = min(int(high), end)
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def get_entry_spans(entry):
    """Gets every flagged span of a check entry (reports list spans past the first 20 apart).

    Args:
        entry (dict): Check entry.

    Returns:
        list: [start, end] frame spans.
    """
    return list(entry.get("spans") or []) + list(entry.get("more_spans") or [])


CONTACT_FIXES = ("foot_lock", "support_lock", "weight_transfer", "pelvis_stabilize", "hips_follow")


def contact_steps(entry, fix_key, preset_name, params, report, include_review):
    """Plans per-side corrections within the reported contact and evaluation range.

    Args:
        entry (dict): Scored findings.
        fix_key (str): Registered fix.
        preset_name (str): Selected variant.
        params (dict): Explicit overrides.
        report (dict): Evaluation limits.
        include_review (bool): Permit an animator-selected review event.

    Returns:
        list: Steps with an explicit marker, anchor and edit window.
    """
    steps = []
    padding = max(3, round(0.2 * float(report.get("fps") or 30.0)))
    for event in entry["contact_events"]:
        if event.get("review") and not include_review:
            continue
        side = event["side"]
        if params.get("side", "auto") not in ("auto", side):
            continue
        low, high = event["contact_frames"]
        clip_start, clip_end = report.get("frame_range") or [low, high]
        start, end = event["frames"]
        roll = fix_key == "weight_transfer" and (preset_name == "roll" or params.get("toe_release"))
        if roll:
            if not event.get("transfer_frames"):
                continue
            low, high = event["transfer_frames"]
            if low < clip_start or high > clip_end:
                continue
        elif event.get("transfer_only") and not include_review:
            continue
        elif preset_name != "contact":
            low, high = max(low, start - padding), min(high, end + padding)
        elif entry["key"] == "planted_foot_drift":
            # Bound a full-stance fallback by adjacent findings on the same foot.
            for neighbor in entry["contact_events"]:
                if neighbor["side"] != side:
                    continue
                left, right = neighbor["frames"]
                if right < start:
                    low = max(low, right + 1)
                if left > end:
                    high = min(high, left - 1)
        bounds = [max(low, clip_start), min(high, clip_end)]
        if bounds[0] > start or bounds[1] < end:
            continue
        settings = dict(params)
        if fix_key != "pelvis_stabilize":
            settings["side"] = side
            if settings.get("marker", "auto") == "auto":
                settings["marker"] = event["marker"]
        if fix_key == "foot_lock":
            settings.setdefault("step_lift", False)
            if entry["key"] == "planted_foot_drift":
                settings.setdefault("max_extension", 0.997)
                settings.setdefault("release_frames", max(1, round(0.067 * float(report.get("fps") or 30))))
            settings.setdefault("blend_in", max(2, start - bounds[0] - 1))
            settings.setdefault("blend_out", max(2, bounds[1] - end - 1))
            if preset_name in ("default", ""):
                settings.setdefault("pin_at", "anchor")
        if fix_key == "hips_follow":
            settings["blend"] = 0
        context = dict(event)
        if roll:
            settings["marker"] = "toe"
            context["anchor_frame"] = event["toe_anchor"]
        if settings.get("marker"):
            context["marker"] = settings["marker"]
        context["anchor_frame"] = max(bounds[0], min(bounds[1], context["anchor_frame"]))
        step = {"fix": fix_key, "frames": bounds, "nodes": [], "params": settings,
                "check": entry["key"], "contact": context}
        if preset_name and preset_name != registry.DEFAULT_PRESET:
            step["preset"] = preset_name
        steps.append(step)
    return steps


def build_steps(entry, fix_key, preset_name="", params=None, report=None, nodes=None, include_review=False):
    """Builds the patch steps that run a fix over every reported span of a check entry.

    Args:
        entry (dict): Check entry.
        fix_key (str): Fix key.
        preset_name (str): Preset name (empty = default).
        params (dict, optional): Parameters that override the preset.
        report (dict, optional): Report (for its roles).
        include_review (bool): Include review-only events for explicit interactive use.
        nodes (list, optional): Nodes to use instead of the reported offenders.

    Returns:
        list: Steps ({"fix", "preset", "frames", "nodes", "params", "check"}).
    """
    if entry.get("report_only") and not include_review:
        return []
    if fix_key == "stance_cleanup":
        if not report or not report.get("frame_range") or report.get("ignored_frames") or nodes:
            return []
        if (report.get("settings") or {}).get("ignore_ranges"):
            return []
        if entry.get("key") != "planted_foot_drift" or not entry.get("contact_events"):
            return []
        if not all((report.get("roles") or {}).get(f"{side}_{part}") for side in ("left", "right")
                   for part in ("up_leg", "leg", "foot", "toe", "heel")):
            return []
        settings = {"settings": report.get("settings", {}), "planted_foot_drift": entry.get("parameters", {})}
        for check in report.get("checks", []):
            if check["key"] in ("loss_of_support", "contact_flicker"):
                settings[check["key"]] = check.get("parameters", {})
        return [{"fix": fix_key, "frames": list(report["frame_range"]), "nodes": [], "params": dict(params or {}),
                 "preset": preset_name or registry.DEFAULT_PRESET, "check": entry["key"], "stance": settings}]
    if entry.get("contact_events") is not None and fix_key in CONTACT_FIXES and not nodes:
        return contact_steps(entry, fix_key, preset_name, params or {}, report or {}, include_review)
    node_mode = get_node_mode(fix_key)
    if nodes is None:
        if node_mode == "nodes":
            nodes = get_entry_nodes(entry, (report or {}).get("roles"))
        elif node_mode == "label":
            nodes = get_limit_labels(entry)
        elif node_mode == "offenders":
            nodes = [offender.get("name") for offender in entry.get("offenders") or [] if offender.get("name")]
        else:
            nodes = []
    node_groups = [[label] for label in nodes] if node_mode == "label" else [list(nodes)]
    steps = []
    for span in get_step_spans(get_entry_spans(entry), fix_key, report):
        for group in node_groups:
            step = {"fix": fix_key, "frames": [int(span[0]), int(span[1])], "nodes": list(group),
                    "params": dict(params or {}), "check": entry.get("key", "")}
            if preset_name and preset_name != registry.DEFAULT_PRESET:
                step["preset"] = preset_name
            steps.append(step)
    return steps


def get_check_rank(check_key):
    """Gets the position of a check in CHECK_ORDER (unknown checks go last).

    Args:
        check_key (str): Check key.

    Returns:
        int: Sort rank.
    """
    return CHECK_ORDER.index(check_key) if check_key in CHECK_ORDER else len(CHECK_ORDER)


def get_stage_index(check_key):
    """Gets the repair stage of a check (unknown checks go in a last stage of their own).

    Args:
        check_key (str): Check key.

    Returns:
        int: Index into REPAIR_STAGES (len(REPAIR_STAGES) for unknown checks).
    """
    for index, (_, stage_checks) in enumerate(REPAIR_STAGES):
        if check_key in stage_checks:
            return index
    return len(REPAIR_STAGES)


def get_stage_label(stage_index):
    """Gets the readable name of a repair stage.

    Args:
        stage_index (int): Index from get_stage_index.

    Returns:
        str: Stage name.
    """
    return REPAIR_STAGES[stage_index][0] if stage_index < len(REPAIR_STAGES) else "other"


def plan_all(report, statuses=PATCHABLE_STATUSES):
    """Plans the first available repair of every flagged check.

    Args:
        report (dict): Evaluation report.
        statuses (tuple): Check statuses that may be repaired.

    Returns:
        list: {"check", "label", "option", "steps"} dictionaries in CHECK_ORDER.
    """
    plans = []
    for entry in report.get("checks") or []:
        options = get_repair_options(entry, report, statuses)
        if not options:
            continue
        option = options[0]
        steps = build_steps(entry, option["fix"], option["preset"], report=report)
        if steps:
            plans.append({"check": entry.get("key", ""), "label": entry.get("label", ""), "option": option,
                          "steps": steps})
    plans.sort(key=lambda plan: get_check_rank(plan["check"]))
    return plans


def describe_step(step):
    """Builds a one-line description of a step.

    Args:
        step (dict): Step.

    Returns:
        str: For example "Foot Lock 120-141" or "Span Bridge (partial) 40-44 on head".
    """
    text = f"{get_option_label(step['fix'], step.get('preset', ''))} {step['frames'][0]}-{step['frames'][1]}"
    if step.get("nodes"):
        text += f" on {', '.join(str(node) for node in step['nodes'])}"
    return text
