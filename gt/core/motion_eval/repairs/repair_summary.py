"""
Repair summaries: per-file records of an automatic repair, batch totals, readable summaries, and
a patch manifest of the repairs that were kept. Pure data, no scene access.

    record = repair_summary.build_file_record(result, "walk_01.ma", outcome="patched")
    lines = repair_summary.build_summary_lines([record, ...])
    manifest = repair_summary.build_manifest([record, ...], template="data/custom_skeleton.json")
"""

import datetime
import os

from . import manifest as manifest_module

REPORT_VERSION = 1
OUTCOME_PATCHED = "patched"
OUTCOME_PREVIEW = "preview"
OUTCOME_REJECTED = "rejected"
OUTCOME_UNPATCHED = "unpatched"
OUTCOME_ERROR = "error"
OUTCOMES = (OUTCOME_PATCHED, OUTCOME_PREVIEW, OUTCOME_REJECTED, OUTCOME_UNPATCHED, OUTCOME_ERROR)
OUTCOME_LABELS = {
    OUTCOME_PATCHED: "Patched",
    OUTCOME_PREVIEW: "Would patch (dry run)",
    OUTCOME_REJECTED: "Rejected",
    OUTCOME_UNPATCHED: "Not patched",
    OUTCOME_ERROR: "Error",
}


def get_take_name(source_path):
    """Gets the take name of a file (its name without extension).

    Args:
        source_path (str): File path.

    Returns:
        str: Take name.
    """
    return os.path.splitext(os.path.basename(str(source_path or "")))[0]


def build_file_record(result, source_path, outcome, output_path="", reason="", frame_range=None):
    """Builds the record of one file.

    Args:
        result (dict or None): auto_repair result (None when the loop did not run).
        source_path (str): File path.
        outcome (str): One of OUTCOMES.
        output_path (str, optional): Written file, if any.
        reason (str, optional): Why the file ended this way. Defaults to the result's reason.
        frame_range (list, optional): Evaluated frame range (stored in the manifest fingerprint).

    Returns:
        dict: Record.
    """
    result = result or {}
    baseline = result.get("baseline") or {}
    final = result.get("final") or {}
    score_before, score_after = baseline.get("score"), final.get("score")
    gain = None
    if score_before is not None and score_after is not None:
        gain = score_after - score_before
    return {
        "source": str(source_path or ""),
        "detected_template": result.get("detected_template") or "",
        "evaluation_mode": (result.get("report") or {}).get("mode") or "",
        "name": os.path.basename(str(source_path or "")),
        "outcome": outcome,
        "reason": reason or result.get("reason", ""),
        "repair_status": result.get("status", ""),
        "score_before": score_before,
        "score_after": score_after if result.get("changed") else score_before,
        "status_before": baseline.get("status"),
        "status_after": final.get("status") if result.get("changed") else baseline.get("status"),
        "gain": gain if result.get("changed") else (0 if gain is not None else None),
        "rejected_score": (result.get("rejected") or {}).get("score"),
        "output": str(output_path or ""),
        "frame_range": list(frame_range or []),
        "attempts": list(result.get("attempts") or []),
        "remaining_contacts": [
            dict(event, check=entry["key"], report_only=bool(entry.get("report_only")))
            for entry in (result.get("report") or {}).get("checks", [])
            for event in entry.get("contact_events", [])
        ],
        "skipped_checks": dict(result.get("skipped_checks") or {}),
        "steps": list(result.get("steps") or []),
        "profiles": list(result.get("profiles") or []),
        "timed_out": bool(result.get("timed_out")),
    }


def build_totals(records):
    """Counts the outcomes of a batch.

    Args:
        records (list): File records.

    Returns:
        dict: {"files", <outcome>: count, "average_gain"} (average over patched files).
    """
    totals = {"files": len(records)}
    for outcome in OUTCOMES:
        totals[outcome] = sum(1 for record in records if record.get("outcome") == outcome)
    gains = [record["gain"] for record in records
             if record.get("outcome") in (OUTCOME_PATCHED, OUTCOME_PREVIEW) and record.get("gain") is not None]
    totals["average_gain"] = round(sum(gains) / float(len(gains)), 2) if gains else None
    return totals


def sort_records(records):
    """Sorts records by outcome (patched first), then by name.

    Args:
        records (list): File records.

    Returns:
        list: Sorted copy.
    """
    def sort_key(record):
        """Builds the sort key of a record.

        Args:
            record (dict): File record.

        Returns:
            tuple: (outcome rank, lowercase name).
        """
        outcome = record.get("outcome")
        rank = OUTCOMES.index(outcome) if outcome in OUTCOMES else len(OUTCOMES)
        return rank, str(record.get("name") or "").lower()

    return sorted(records, key=sort_key)


def format_score_change(record):
    """Formats the score change of a record.

    Args:
        record (dict): File record.

    Returns:
        str: For example "42 -> 78 (+36)", "42", or "-".
    """
    before, after = record.get("score_before"), record.get("score_after")
    if before is None:
        return "-"
    if record.get("outcome") not in (OUTCOME_PATCHED, OUTCOME_PREVIEW) or after is None:
        rejected = record.get("rejected_score")
        return f"{before} (patched result {rejected} was rejected)" if rejected is not None else f"{before}"
    gain = after - before
    return f"{before} -> {after} ({'+' if gain >= 0 else ''}{gain})"


def describe_kept_repairs(record):
    """Lists the repairs kept for a file.

    Args:
        record (dict): File record.

    Returns:
        list: Text such as "foot_slide: Foot Lock (contact)".
    """
    return [f"{attempt['check']}: {attempt['label']}" for attempt in record.get("attempts") or []
            if attempt.get("status") in ("accepted", "applied")]


def build_file_lines(record):
    """Builds the readable lines of one file.

    Args:
        record (dict): File record.

    Returns:
        list: Text lines.
    """
    label = OUTCOME_LABELS.get(record.get("outcome"), record.get("outcome"))
    lines = [f"[{label}] {record.get('name')}  {format_score_change(record)}"]
    if record.get("evaluation_mode") == "general":
        lines.append("    General checks only. No skeleton mapped. Foot and support checks skipped.")
    elif record.get("detected_template"):
        lines.append(f"    Detected skeleton: {record['detected_template']}")
    rounds = record.get("profiles") or []
    if len(rounds) > 1 or record.get("timed_out"):
        text = ", ".join(f"{item['name']} {item.get('score_before')}->{item.get('score_after')}" for item in rounds)
        lines.append(f"    profiles: {text}{' (time limit reached)' if record.get('timed_out') else ''}")
    kept = describe_kept_repairs(record)
    if kept:
        lines.append(f"    kept: {'; '.join(kept)}")
    for attempt in record.get("attempts") or []:
        if attempt.get("status") in ("rejected", "failed"):
            lines.append(f"    {attempt['status']}: {attempt['check']}: {attempt['label']} ({attempt.get('reason')})")
    remaining = record.get("remaining_contacts") or []
    if remaining:
        examples = [f"{event['side']} {event['kind']} {event['frames'][0]}-{event['frames'][1]}"
                    for event in remaining[:5]]
        lines.append(f"    remaining contacts ({len(remaining)}): {', '.join(examples)}")
    if record.get("reason") and record.get("outcome") != OUTCOME_PATCHED:
        lines.append(f"    reason: {record['reason']}")
    if record.get("output"):
        lines.append(f"    output: {record['output']}")
    return lines


def build_summary_lines(records, title="Repair Animation"):
    """Builds the readable summary of a batch.

    Args:
        records (list): File records.
        title (str, optional): Title line.

    Returns:
        list: Text lines.
    """
    totals = build_totals(records)
    lines = [title, f"Created: {datetime.datetime.now().isoformat(timespec='seconds')}", ""]
    lines.append(f"Files: {totals['files']}")
    for outcome in OUTCOMES:
        if totals[outcome]:
            lines.append(f"  {OUTCOME_LABELS[outcome]}: {totals[outcome]}")
    if totals["average_gain"] is not None:
        lines.append(f"  Average gain: {totals['average_gain']}")
    lines.append("")
    for record in sort_records(records):
        lines.extend(build_file_lines(record))
    return lines


def build_batch_report(records, settings=None):
    """Builds the JSON-ready report of a batch.

    Args:
        records (list): File records.
        settings (dict, optional): Repair settings shared by the batch.

    Returns:
        dict: Report with totals and the sorted records.
    """
    return {
        "version": REPORT_VERSION,
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "settings": dict(settings or {}),
        "totals": build_totals(records),
        "files": sort_records(records),
    }


def build_manifest(records, template="", on_error="warn"):
    """Builds a patch manifest from the records whose repairs were kept.

    Args:
        records (list): File records.
        template (str, optional): Skeleton key or path stored in the manifest.
        on_error (str, optional): "warn" or "fail".

    Returns:
        dict: Patch manifest (see manifest.py).
    """
    manifest = manifest_module.create_manifest(template=template, on_error=on_error)
    for record in sort_records(records):
        if record.get("outcome") not in (OUTCOME_PATCHED, OUTCOME_PREVIEW) or not record.get("steps"):
            continue
        entry = {"note": f"score {format_score_change(record)}", "steps": list(record["steps"])}
        if record.get("detected_template"):
            entry["template"] = record["detected_template"]
        if record.get("frame_range"):
            entry["frame_range"] = list(record["frame_range"])
        manifest_module.set_take(manifest, get_take_name(record.get("source")), entry)
    return manifest
