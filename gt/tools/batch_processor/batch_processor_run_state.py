"""Import-safe, cumulative run results exposed to batch scripts.

State belongs to one run, is never saved in a .batch file, and is transferred
between worker processes by the tracker. Failed and incomplete work remain
recorded even when later work or a retry succeeds.
"""

import json
import uuid


WORKER_STATE_VARIABLE = "GT_BATCH_RUN_STATE"
VALIDATION_OUTCOMES = ("passed", "failed", "warning")
ENVIRONMENT_KEYS = (
    "batch-status-known", "batch-run-scope", "batch-run-id",
    "batch-tasks-failed", "batch-tasks-incomplete", "batch-validation-failed",
    "batch-validation-passed", "batch-previous-tasks-succeeded", "batch-is-final-task",
    "batch-previous-task-skipped", "batch-task-run-once",
)


def new_state(run_id="", scope="worker"):
    """Creates fresh results for one run.

    Args:
        run_id (str, optional): Identity of the active run.
        scope (str, optional): project for a barrier, worker for individual jobs.

    Returns:
        dict: Serializable runtime results.
    """
    return {
        "known": True, "run_id": run_id, "scope": scope,
        "tasks_failed": False, "tasks_incomplete": False,
        "validation_failed": False, "validation_checked": False,
        "validation_counts": {},
        "completed_task_ids": [], "skipped_task_ids": [],
    }


def merge_states(states, run_id="", scope="worker"):
    """Combines results while retaining every failure and unknown outcome.

    Args:
        states (list): Runtime result dictionaries; None means unknown.
        run_id (str, optional): Identity of the containing run.
        scope (str, optional): Scope of the combined results.

    Returns:
        dict: Combined results with cumulative failure flags.
    """
    merged = new_state(run_id, scope)
    for state in states:
        if not isinstance(state, dict) or state.get("known") is not True:
            merged["known"] = False
            continue
        # A worker repeatedly publishes cumulative snapshots, including its seed.
        # Only independent producers add together. Replayed snapshots overlap.
        counts = state.get("validation_counts", None if state.get("validation_checked") else {})
        if counts is None:
            merged["validation_counts"] = None
        elif merged["validation_counts"] is not None:
            for producer, outcomes in counts.items():
                previous = merged["validation_counts"].setdefault(producer, {})
                for outcome, count in outcomes.items():
                    previous[outcome] = max(previous.get(outcome, 0), count)
        for key in ("tasks_failed", "tasks_incomplete", "validation_failed", "validation_checked"):
            merged[key] = merged[key] or state.get(key) is True
        merged["completed_task_ids"] = sorted(set(merged["completed_task_ids"]) |
                                               set(state.get("completed_task_ids") or []))
        merged["skipped_task_ids"] = sorted(set(merged["skipped_task_ids"]) |
                                             set(state.get("skipped_task_ids") or []))
    return merged


def decode_state(value):
    """Reads worker results, rejecting invalid or incomplete payloads.

    Args:
        value (str): JSON received from the tracker.

    Returns:
        dict or None: Validated results, or None for an unknown outcome.
    """
    try:
        state = json.loads(value)
        boolean_keys = ("known", "tasks_failed", "tasks_incomplete",
                        "validation_failed", "validation_checked")
        if not isinstance(state, dict) or any(type(state.get(key)) is not bool for key in boolean_keys):
            return None
        completed = state.get("completed_task_ids")
        if not isinstance(completed, list) or any(not isinstance(value, str) for value in completed):
            return None
        skipped = state.get("skipped_task_ids", [])
        if not isinstance(skipped, list) or any(not isinstance(value, str) for value in skipped):
            return None
        state["skipped_task_ids"] = skipped
        counts = state.get("validation_counts")
        if counts is not None and (not isinstance(counts, dict) or any(
                not isinstance(outcomes, dict) or any(
                    outcome not in VALIDATION_OUTCOMES or type(count) is not int or count < 0
                    for outcome, count in outcomes.items()
                ) for outcomes in counts.values())):
            return None
        if state.get("scope") not in ("project", "worker") or not isinstance(state.get("run_id"), str):
            return None
        return state
    except (ValueError, TypeError):
        return None


def initialize(project, run_id, scope="project", seed=None):
    """Initializes runtime state without changing project serialization.

    Args:
        project (BatchProcessorModel): Owning project.
        run_id (str): Identity of the active run.
        scope (str, optional): Extent of the verified results.
        seed (dict, optional): Cumulative results from preceding worker jobs.

    Returns:
        dict: Mutable state attached to the project.
    """
    state = merge_states([seed], run_id, scope) if seed is not None else new_state(run_id, scope)
    project._batch_run_state = state
    project._validation_count_producer = uuid.uuid4().hex
    return state


def record_task(project, task, status):
    """Records completion and preserves failures or skips for the whole run.

    Args:
        project (BatchProcessorModel): Owning project.
        task (BatchTask or None): Task that just finished.
        status (str): succeeded, failed, skipped, or incomplete.
    """
    state = getattr(project, "_batch_run_state", None)
    if state is None:
        return
    if status == "succeeded" and task:
        if task.id not in state["completed_task_ids"]:
            state["completed_task_ids"].append(task.id)
        return
    state["tasks_incomplete"] = True
    if status == "skipped" and task and task.id not in state["skipped_task_ids"]:
        state["skipped_task_ids"].append(task.id)
    if status == "failed":
        state["tasks_failed"] = True
        if task and getattr(task, "category", "") == "Validation":
            state["validation_failed"] = True


def record_validation(project, passed, outcome=None):
    """Records validation independently of the task's failure policy.

    Args:
        project (BatchProcessorModel): Owning project.
        passed (bool): Whether the actual checks completed without issues.
        outcome (str, optional): Severity of this validation task's result for the input.
    """
    state = getattr(project, "_batch_run_state", None)
    if state is not None:
        state["validation_checked"] = True
        state["validation_failed"] = state["validation_failed"] or not passed
        if state.get("validation_counts") is not None:
            outcome = outcome or ("passed" if passed else "failed")
            counts = state["validation_counts"].setdefault(project._validation_count_producer, {})
            counts[outcome] = counts.get(outcome, 0) + 1


def total_validation_counts(state):
    """Totals independent validation results across workers and attempts.

    Args:
        state (dict): Merged run state.

    Returns:
        dict or None: Counts by severity, or None for legacy results without counts.
    """
    counts = state.get("validation_counts")
    if counts is not None:
        return {key: sum(values.get(key, 0) for values in counts.values()) for key in VALIDATION_OUTCOMES}


def get_environment_variables(project, task=None):
    """Builds fail-closed result variables for the current task.

    Args:
        project (BatchProcessorModel): Active project.
        task (BatchTask, optional): Task requesting the results.

    Returns:
        dict: String values; boolean flags use 1 and 0. The previous-tasks flag
            excludes the running task and includes all enabled processing tasks
            before it, including tasks outside a shortened run.
    """
    from gt.tools.batch_processor.batch_processor_task_base import is_processing_task

    state = getattr(project, "_batch_run_state", None) or {"known": False}
    enabled = project.get_enabled_tasks()
    previous = []
    previous_task_id = None
    for candidate in enabled:
        if candidate is task:
            break
        if getattr(candidate, "is_settings_override_task", False):
            continue
        previous_task_id = candidate.id
        if is_processing_task(candidate):
            previous.append(candidate.id)
    known = state.get("known") is True
    previous_succeeded = (
        known and task in enabled and not state.get("tasks_failed")
        and not state.get("tasks_incomplete")
        and set(previous).issubset(state.get("completed_task_ids") or [])
    )
    previous_task_skipped = (
        known and task in enabled and previous_task_id in state.get("skipped_task_ids", [])
    )
    values = {
        "batch-status-known": known,
        "batch-tasks-failed": state.get("tasks_failed", False),
        "batch-tasks-incomplete": state.get("tasks_incomplete", False),
        "batch-validation-failed": state.get("validation_failed", False),
        "batch-validation-passed": known and state.get("validation_checked", False)
        and not state.get("validation_failed", False),
        "batch-previous-tasks-succeeded": previous_succeeded,
        "batch-previous-task-skipped": previous_task_skipped,
        "batch-is-final-task": bool(task and enabled and task is enabled[-1]),
        "batch-task-run-once": bool(task and getattr(task, "is_aggregate_task", False)),
    }
    result = {key: "1" if value else "0" for key, value in values.items()}
    result.update({"batch-run-scope": state.get("scope", "unknown"),
                   "batch-run-id": state.get("run_id", "")})
    return result
