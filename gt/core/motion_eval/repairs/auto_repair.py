"""
Automatic repair loop: patches the checks a policy allows, scores the result, and keeps only what
helps. Scene access goes through callables, so the loop itself is pure and easy to test.

    result = auto_repair.run_auto_repair(
        baseline,                         # report of the unpatched scene
        evaluate=lambda: evaluate_scene(),   # returns a new report, or None (no revalidation)
        apply_steps=apply_steps,          # apply_steps(steps, label) -> apply.apply_entry summary
        revert=revert,                    # revert(label) undoes the steps applied under that label
        policy=policy_module.resolve_policy(settings),
    )

Strategies:
    one_at_a_time: repair one check, score, keep it when the overall score gains at least
        min_step_gain (and no other check drops more than max_check_drop), otherwise revert it and
        try the check's next repair. A rejected repair with several spans is retried span by span
        (split_steps), keeping the spans that help, because some spans of a check can be side
        effects of other issues. Checks run in planner.CHECK_ORDER and are re-planned from the
        latest report, so each repair sees the result of the ones before it; "passes" rounds run
        while repairs are still being kept.
    staged: one go in planner.REPAIR_STAGES order. The first repair of every check of a stage is
        applied together, the file is scored, and the stage is reverted when it lowers the score;
        the next stage is planned from the new report.
    all_at_once: apply the first repair of every allowed check, planned from the baseline, score
        once, keep or revert all.

Gains are measured on the unclamped score (policy.get_report_merit). At the end the whole result
must pass final validation or the last verified sequence is restored. Without revalidation
(evaluate returns None) the patch is applied unverified.

``result["status"]``: "accepted", "rejected", "unverified", or "nothing" (no repair to try).

Fallback profiles (run_profiles) run the loop again with other policy settings (see profiles.py),
each round starting from the result of the rounds before it, until the file reaches a target score
or a time limit runs out:

    result = auto_repair.run_profiles(baseline, evaluate, apply_steps, revert, policy,
                                      profiles=["default", "thorough", "staged"], target_score=90,
                                      time_limit=600)
"""

import json
import time

from . import planner
from . import policy as policy_module

STATUS_ACCEPTED = "accepted"
STATUS_REJECTED = "rejected"
STATUS_UNVERIFIED = "unverified"
STATUS_NOTHING = "nothing"
ATTEMPT_ACCEPTED = "accepted"
ATTEMPT_REJECTED = "rejected"
ATTEMPT_FAILED = "failed"
ATTEMPT_APPLIED = "applied"
# Most tries when a rejected repair is retried span by span; more spans are tried in groups.
MAX_SPLIT_TRIES = 20


def group_steps(steps, max_groups):
    """Splits steps into at most some groups of neighboring steps, in order.

    Args:
        steps (list): Steps.
        max_groups (int): Most groups returned.

    Returns:
        list: Lists of steps (one step each when there are few).
    """
    size = max(1, -(-len(steps) // max(1, int(max_groups))))
    return [steps[index:index + size] for index in range(0, len(steps), size)]


def get_entry(report, check_key):
    """Finds a check entry in a report.

    Args:
        report (dict): Report.
        check_key (str): Check key.

    Returns:
        dict or None: Check entry.
    """
    for entry in (report or {}).get("checks") or []:
        if entry.get("key") == check_key:
            return entry
    return None


def list_candidate_checks(report, policy, allowed_checks=None):
    """Lists the checks of a report to repair, in repair order, with the skipped ones explained.

    Args:
        report (dict): Report.
        policy (dict): Resolved policy.
        allowed_checks (collection, optional): Only these check keys. None allows all.

    Returns:
        tuple: (check keys to repair, {check key: skip reason} for flagged checks left out).
    """
    candidates = []
    skipped = {}
    for entry in report.get("checks") or []:
        in_scope, reason = policy_module.check_entry_scope(entry, policy, allowed_checks)
        if in_scope:
            candidates.append(entry.get("key"))
        elif entry.get("status") in planner.PATCHABLE_STATUSES:
            skipped[entry.get("key")] = reason
    candidates.sort(key=planner.get_check_rank)
    return candidates, skipped


def summarize(report):
    """Keeps the score and status of a report.

    Args:
        report (dict or None): Report.

    Returns:
        dict: {"score", "status", "merit"} (merit = the unclamped score).
    """
    report = report or {}
    return {"score": report.get("score"), "status": report.get("status"),
            "merit": policy_module.get_report_merit(report) if report else None}


def build_attempt(check_key, option, steps, status, before=None, after=None, reason="", summary=None):
    """Builds the record of one repair attempt.

    Args:
        check_key (str): Check key.
        option (dict): Repair option.
        steps (list): Steps applied.
        status (str): ATTEMPT_* value.
        before (dict, optional): Report before.
        after (dict, optional): Report after.
        reason (str, optional): Why it was kept or reverted.
        summary (dict, optional): apply_entry summary.

    Returns:
        dict: Attempt record.
    """
    summary = summary or {}
    failed_steps = [step for step in summary.get("steps") or [] if step.get("status") == "failed"]
    return {
        "check": check_key,
        "repair": option.get("key", ""),
        "label": option.get("label", ""),
        "params": dict(option.get("params") or {}),
        "steps": [planner.describe_step(step) for step in steps],
        "step_count": len(steps),
        "contact_events": [step["contact"] for step in steps if step.get("contact")],
        "status": status,
        "score_before": (before or {}).get("score"),
        "score_after": (after or {}).get("score"),
        "merit_before": policy_module.get_report_merit(before) if before else None,
        "merit_after": policy_module.get_report_merit(after) if after else None,
        "reason": reason,
        "errors": [step.get("error", "") for step in failed_steps],
        "warnings": list(summary.get("warnings") or []),
    }


def all_steps_failed(summary):
    """Checks whether an apply summary changed nothing because every step failed.

    Args:
        summary (dict): apply_entry summary.

    Returns:
        bool: True when there were steps and all of them failed.
    """
    steps = summary.get("steps") or []
    return bool(steps) and all(step.get("status") == "failed" for step in steps)


def nothing_keyed(summary):
    """Checks whether an apply summary keyed nothing (every step failed or skipped itself).

    Args:
        summary (dict): apply_entry summary.

    Returns:
        bool: True when there were steps and none of them set a key.
    """
    steps = summary.get("steps") or []
    if not steps or any("keys" not in step for step in steps):
        return False
    return not any(int(step.get("keys") or 0) for step in steps)


def get_steps_signature(check_key, steps):
    """Builds a key that identifies a set of steps, so the same repair is not tried twice.

    Args:
        check_key (str): Check key.
        steps (list): Steps.

    Returns:
        str: Signature.
    """
    return json.dumps([check_key, steps], sort_keys=True, default=str)


class AutoRepair:
    """Runs one file's repair loop."""

    def __init__(self, baseline, evaluate, apply_steps, revert, policy, allowed_checks=None, log=None,
                 label_prefix="", deadline=None, clock=None):
        """Initializes the loop.

        Args:
            baseline (dict): Report of the unpatched scene.
            evaluate (callable): Returns a new report of the scene, or None without revalidation.
            apply_steps (callable): apply_steps(steps, label) -> apply_entry summary.
            revert (callable): revert(label) undoes what apply_steps did under that label.
            policy (dict): Resolved policy.
            allowed_checks (collection, optional): Only these check keys. None allows all.
            log (callable, optional): Message printer.
            label_prefix (str, optional): Added to every apply label, so labels stay unique when
                several loops run on the same scene.
            deadline (float, optional): clock() value after which no new repair is started.
            clock (callable, optional): Time source in seconds. Defaults to time.monotonic.
        """
        self.baseline = baseline
        self.evaluate = evaluate
        self.apply_steps = apply_steps
        self.revert = revert
        self.policy = policy
        self.allowed_checks = allowed_checks
        self.log = log or (lambda text: None)
        self.current = baseline
        self.attempts = []
        self.kept = []
        self.checkpoint = None
        self.counter = 0
        self.tried = set()
        self.label_prefix = label_prefix
        self.deadline = deadline
        self.clock = clock or time.monotonic
        self.timed_out = False

    def out_of_time(self):
        """Checks whether the time limit ran out (logged once).

        Returns:
            bool: True when no new repair should start.
        """
        if self.deadline is None or self.clock() < self.deadline:
            return False
        if not self.timed_out:
            self.log("Time limit reached: no more repairs are started")
        self.timed_out = True
        return True

    def next_label(self, check_key):
        """Builds a unique label for one apply call.

        Args:
            check_key (str): Check key (or "all").

        Returns:
            str: Label.
        """
        self.counter += 1
        return f"motion_eval_repair_{self.label_prefix}{self.counter:02d}_{check_key}"

    def run(self):
        """Runs the configured strategy.

        Returns:
            dict: Result (see module docstring).
        """
        candidates, skipped = list_candidate_checks(self.baseline, self.policy, self.allowed_checks)
        if not candidates:
            return self.build_result(STATUS_NOTHING, "no allowed check needs a repair", skipped)
        if self.policy["strategy"] == policy_module.STRATEGY_ALL_AT_ONCE:
            return self.run_all_at_once(candidates, skipped)
        if self.policy["strategy"] == policy_module.STRATEGY_STAGED:
            return self.run_staged(candidates, skipped)
        return self.run_one_at_a_time(candidates, skipped)

    # ------------------------------------------------ One at a time ------------------------------------------
    def run_one_at_a_time(self, candidates, skipped):
        """Repairs one check at a time, keeping only repairs that help.

        Args:
            candidates (list): Check keys in repair order.
            skipped (dict): Checks left out, with reasons.

        Returns:
            dict: Result.
        """
        for pass_index in range(self.policy["passes"]):
            if pass_index:
                candidates, _ = list_candidate_checks(self.current, self.policy, self.allowed_checks)
                self.log(f"Pass {pass_index + 1}: {len(candidates)} flagged check(s) left")
            kept_before = len(self.kept)
            for check_key in candidates:
                if self.out_of_time():
                    break
                self.repair_check(check_key)
            if len(self.kept) == kept_before or self.current is self.baseline or self.timed_out:
                break
        if not self.kept:
            tried = [attempt for attempt in self.attempts if attempt["status"] != ATTEMPT_FAILED]
            reason = "no repair improved the score" if tried else "no repair could be applied"
            if tried and self.policy.get("acceptance_mode", "score") != "score":
                reason = "no candidate passed local and whole-clip verification"
            if not self.attempts:
                reason = "no repair is available for the flagged checks"
            return self.build_result(STATUS_REJECTED if self.attempts else STATUS_NOTHING, reason, skipped)
        return self.finish(skipped)

    def repair_check(self, check_key):
        """Tries the repairs of one check until one is kept.

        Args:
            check_key (str): Check key.
        """
        tried_options = set()
        for _ in range(self.policy["max_attempts"] if self.policy["try_fallbacks"] else 1):
            if self.out_of_time():
                return
            entry = get_entry(self.current, check_key)
            if entry is None:
                return
            in_scope, _ = policy_module.check_entry_scope(entry, self.policy, self.allowed_checks)
            if not in_scope:
                return
            options = [option for option in policy_module.get_check_options(entry, self.current, self.policy)
                       if option["key"] not in tried_options]
            if not options:
                return
            option = options[0]
            tried_options.add(option["key"])
            entry = policy_module.eligible_entry(entry, self.policy)
            steps = planner.build_steps(entry, option["fix"], option["preset"], params=option["params"],
                                        report=self.current)
            signature = get_steps_signature(check_key, steps)
            if not steps or signature in self.tried:
                continue
            self.tried.add(signature)
            if self.try_option(check_key, option, steps):
                return
            if self.policy["split_steps"] and len(steps) > 1 and self.try_steps_one_by_one(check_key, option, steps):
                return

    def judge_candidate(self, after, steps, threshold):
        """Rejects a conflicting edit before it can invalidate earlier contact repairs.

        Args:
            after (dict): Evaluated scene with the proposed edit.
            steps (list): Proposed steps in the current undo chunk.
            threshold (float): Required incremental gain.

        Returns:
            tuple: Acceptance flag and reason.
        """
        accepted, reason = policy_module.judge_result(self.current, after, self.policy, threshold, steps=steps)
        if accepted and self.kept and self.policy["acceptance_mode"] != "score":
            from . import contact_quality

            combined = [step for kept in self.kept for step in kept["steps"]] + steps
            if any(step.get("contact") for step in combined):
                measured, improved, problem = contact_quality.compare(self.baseline, after, combined)
                if measured and not improved:
                    return False, f"combined contact verification failed: {problem}"
        return accepted, reason

    def keep_candidate(self, label, steps, after):
        """Remembers the latest sequence passing final validation, including its dependencies.

        Args:
            label (str): Undo chunk label.
            steps (list): Accepted steps.
            after (dict): Evaluated result.
        """
        self.kept.append({"label": label, "steps": steps})
        self.current = after
        combined = [step for kept in self.kept for step in kept["steps"]]
        accepted, _ = policy_module.judge_result(self.baseline, after, self.policy,
                                                  self.policy["min_gain"], steps=combined)
        if accepted:
            self.checkpoint = (len(self.kept), len(self.attempts), after)

    def try_option(self, check_key, option, steps, min_gain=None):
        """Applies one repair, scores it, and keeps or reverts it.

        Args:
            check_key (str): Check key.
            option (dict): Repair option.
            steps (list): Steps.
            min_gain (float, optional): Gain needed. Defaults to the policy's min_step_gain.

        Returns:
            bool: True when the repair was kept.
        """
        label = self.next_label(check_key)
        self.log(f"Trying {option['label']} on {check_key} ({len(steps)} step(s))")
        summary = self.apply_steps(steps, label)
        if all_steps_failed(summary) or nothing_keyed(summary):
            self.revert(label)
            reason = "every step failed" if all_steps_failed(summary) else "nothing was changed"
            self.attempts.append(build_attempt(check_key, option, steps, ATTEMPT_FAILED, self.current,
                                               reason=reason, summary=summary))
            return False
        after = self.evaluate()
        if after is None:
            self.kept.append({"label": label, "steps": steps})
            self.attempts.append(build_attempt(check_key, option, steps, ATTEMPT_APPLIED, self.current,
                                               reason="applied without revalidation", summary=summary))
            return True
        threshold = self.policy["min_step_gain"] if min_gain is None else min_gain
        accepted, reason = self.judge_candidate(after, steps, threshold)
        status = ATTEMPT_ACCEPTED if accepted else ATTEMPT_REJECTED
        self.attempts.append(build_attempt(check_key, option, steps, status, self.current, after, reason,
                                           summary))
        self.log(f"  {status}: {reason}")
        if not accepted:
            self.revert(label)
            return False
        self.keep_candidate(label, steps, after)
        return True

    def try_steps_one_by_one(self, check_key, option, steps):
        """Retries a rejected repair one span at a time, keeping the spans that help.

        Args:
            check_key (str): Check key.
            option (dict): Repair option.
            steps (list): Steps of the rejected repair.

        Returns:
            bool: True when at least one span was kept.
        """
        self.log(f"  Retrying {option['label']} on {check_key} span by span")
        kept_any = False
        for group in group_steps(steps, MAX_SPLIT_TRIES):
            if self.out_of_time():
                break
            if self.try_option(check_key, option, group):
                kept_any = True
        return kept_any

    # ------------------------------------------------ One go -------------------------------------------------
    def plan_checks(self, check_keys, report, skipped):
        """Plans the first repair of each check from a report.

        Args:
            check_keys (list): Check keys.
            report (dict): Report to plan from.
            skipped (dict): Checks left out, with reasons (changed in place).

        Returns:
            list: (check key, option, steps) tuples.
        """
        planned = []
        for check_key in check_keys:
            entry = get_entry(report, check_key)
            if entry is None:
                continue
            check_options = policy_module.get_check_options(entry, report, self.policy)
            if not check_options:
                skipped[check_key] = "no available repair"
                continue
            option = check_options[0]
            entry = policy_module.eligible_entry(entry, self.policy)
            check_steps = planner.build_steps(entry, option["fix"], option["preset"], params=option["params"],
                                              report=report)
            if check_steps:
                planned.append((check_key, option, check_steps))
        return planned

    def run_staged(self, candidates, skipped):
        """Applies the first repair of every check stage by stage, re-planning between stages.

        Args:
            candidates (list): Check keys in repair order (from the baseline).
            skipped (dict): Checks left out, with reasons.

        Returns:
            dict: Result.
        """
        stage_indexes = sorted(set(planner.get_stage_index(check_key) for check_key in planner.CHECK_ORDER) |
                               set(planner.get_stage_index(check_key) for check_key in candidates))
        for stage_index in stage_indexes:
            if self.out_of_time():
                break
            stage_label = planner.get_stage_label(stage_index)
            stage_candidates, _ = list_candidate_checks(self.current, self.policy, self.allowed_checks)
            stage_checks = [key for key in stage_candidates if planner.get_stage_index(key) == stage_index]
            planned = self.plan_checks(stage_checks, self.current, skipped)
            if not planned:
                continue
            steps = [step for _, _, check_steps in planned for step in check_steps]
            label = self.next_label(stage_label.replace(" ", "_"))
            self.log(f"Stage {stage_label}: {', '.join(key for key, _, _ in planned)} ({len(steps)} step(s))")
            summary = self.apply_steps(steps, label)
            if all_steps_failed(summary) or nothing_keyed(summary):
                self.revert(label)
                for check_key, option, check_steps in planned:
                    self.attempts.append(build_attempt(check_key, option, check_steps, ATTEMPT_FAILED, self.current,
                                                       reason="nothing was changed", summary=summary))
                continue
            after = self.evaluate()
            if after is None:
                self.kept.append({"label": label, "steps": steps})
                for check_key, option, check_steps in planned:
                    self.attempts.append(build_attempt(check_key, option, check_steps, ATTEMPT_APPLIED,
                                                       self.current, summary=summary))
                continue
            accepted, reason = self.judge_candidate(after, steps, 0)
            status = ATTEMPT_ACCEPTED if accepted else ATTEMPT_REJECTED
            for check_key, option, check_steps in planned:
                self.attempts.append(build_attempt(check_key, option, check_steps, status, self.current, after,
                                                   f"stage {stage_label}: {reason}", summary))
            self.log(f"  {status}: {reason}")
            if accepted:
                self.keep_candidate(label, steps, after)
                continue
            self.revert(label)
            if self.policy["split_steps"] and len(planned) > 1:
                self.retry_stage_checks(stage_label, planned)
        if not self.kept:
            reason = "no stage improved the score" if self.attempts else "no repair is available for the flagged checks"
            return self.build_result(STATUS_REJECTED if self.attempts else STATUS_NOTHING, reason, skipped)
        return self.finish(skipped)

    def retry_stage_checks(self, stage_label, planned):
        """Retries a rejected stage one check at a time, so one bad repair does not sink the others.

        Args:
            stage_label (str): Stage label (for the log).
            planned (list): (check key, option, steps) tuples of the rejected stage.
        """
        self.log(f"  Retrying stage {stage_label} check by check")
        for check_key, option, check_steps in planned:
            if self.out_of_time():
                break
            self.tried.add(get_steps_signature(check_key, check_steps))
            self.try_option(check_key, option, check_steps, min_gain=0)

    def run_all_at_once(self, candidates, skipped):
        """Applies the first repair of every allowed check, then keeps or reverts them together.

        Args:
            candidates (list): Check keys in repair order.
            skipped (dict): Checks left out, with reasons.

        Returns:
            dict: Result.
        """
        planned = self.plan_checks(candidates, self.baseline, skipped)
        steps = [step for _, _, check_steps in planned for step in check_steps]
        if not steps:
            return self.build_result(STATUS_NOTHING, "no repair is available for the flagged checks", skipped)
        label = self.next_label("all")
        summary = self.apply_steps(steps, label)
        for check_key, option, check_steps in planned:
            self.attempts.append(build_attempt(check_key, option, check_steps, ATTEMPT_APPLIED, self.baseline,
                                               summary=summary))
        if all_steps_failed(summary) or nothing_keyed(summary):
            self.revert(label)
            for attempt in self.attempts:
                attempt["status"] = ATTEMPT_FAILED
            reason = "every repair step failed" if all_steps_failed(summary) else "nothing was changed"
            return self.build_result(STATUS_REJECTED, reason, skipped)
        self.kept.append({"label": label, "steps": steps})
        after = self.evaluate()
        if after is not None:
            self.current = after
        return self.finish(skipped)

    # ------------------------------------------------ Result -------------------------------------------------
    def finish(self, skipped):
        """Restores the last verified sequence if the final result fails validation.

        Args:
            skipped (dict): Checks left out, with reasons.

        Returns:
            dict: Result.
        """
        if self.current is self.baseline:
            return self.build_result(STATUS_UNVERIFIED, "applied without revalidation", skipped)
        steps = [step for kept in self.kept for step in kept["steps"]]
        accepted, reason = policy_module.judge_result(self.baseline, self.current, self.policy,
                                                      self.policy["min_gain"], steps=steps)
        if accepted:
            for attempt in self.attempts:
                if attempt["status"] == ATTEMPT_APPLIED:
                    attempt["status"] = ATTEMPT_ACCEPTED
            return self.build_result(STATUS_ACCEPTED, reason, skipped)
        count, offset, report = self.checkpoint or (0, 0, self.baseline)
        for kept in reversed(self.kept[count:]):
            self.revert(kept["label"])
        for attempt in self.attempts[offset:]:
            if attempt["status"] in (ATTEMPT_ACCEPTED, ATTEMPT_APPLIED):
                attempt["status"] = ATTEMPT_REJECTED
                scope = "later changes" if count else "whole result"
                attempt["reason"] = f"{scope} rejected: {reason}"
        if count:
            self.kept = self.kept[:count]
            self.current = report
            message = f"Restored {count} verified repair groups after rejection: {reason}"
            self.log(message)
            return self.build_result(STATUS_ACCEPTED, message, skipped)
        rejected_report = self.current
        self.kept = []
        self.current = self.baseline
        return self.build_result(STATUS_REJECTED, reason, skipped, rejected_report=rejected_report)

    def build_result(self, status, reason, skipped, rejected_report=None):
        """Builds the loop result.

        Args:
            status (str): STATUS_* value.
            reason (str): Explanation.
            skipped (dict): Checks left out, with reasons.
            rejected_report (dict, optional): Report of a rejected whole result.

        Returns:
            dict: Result.
        """
        steps = [step for kept in self.kept for step in kept["steps"]]
        return {
            "status": status,
            "reason": reason,
            "baseline": summarize(self.baseline),
            "final": summarize(self.current),
            "rejected": summarize(rejected_report) if rejected_report else None,
            "attempts": list(self.attempts),
            "skipped_checks": dict(skipped),
            "steps": steps,
            "changed": bool(steps),
            "report": self.current,
            "timed_out": self.timed_out,
        }


def run_auto_repair(baseline, evaluate, apply_steps, revert, policy, allowed_checks=None, log=None):
    """Runs the repair loop of one file.

    Args:
        baseline (dict): Report of the unpatched scene.
        evaluate (callable): Returns a new report of the scene, or None without revalidation.
        apply_steps (callable): apply_steps(steps, label) -> apply_entry summary.
        revert (callable): revert(label) undoes what apply_steps did under that label.
        policy (dict): Policy (resolved or partial).
        allowed_checks (collection, optional): Only these check keys. None allows all.
        log (callable, optional): Message printer.

    Returns:
        dict: {"status", "reason", "baseline", "final", "rejected", "attempts", "skipped_checks",
            "steps", "changed", "report"}.
    """
    resolved = policy_module.resolve_policy(policy)
    return AutoRepair(baseline, evaluate, apply_steps, revert, resolved, allowed_checks, log).run()


def run_profiles(baseline, evaluate, apply_steps, revert, policy, profiles=None, target_score=None,
                 time_limit=None, allowed_checks=None, log=None, clock=None, cleanup=None):
    """Runs the repair loop once per profile, each round starting from the rounds before it.

    The first profile always runs. Later profiles run while the score is below target_score, the
    time limit has not run out, and revalidation is on. A round that does not raise the score
    reverts its own repairs, so the file only keeps improvements.

    Args:
        baseline (dict): Report of the unpatched scene.
        evaluate (callable): Returns a new report of the scene, or None without revalidation.
        apply_steps (callable): apply_steps(steps, label) -> apply_entry summary.
        revert (callable): revert(label) undoes what apply_steps did under that label.
        policy (dict): Base policy (resolved or partial).
        profiles (list, optional): Profile names or dictionaries (see profiles.py). None or empty
            runs the base policy once.
        target_score (float, optional): Stop once the file scores at least this. None = run all.
        time_limit (float, optional): Seconds the fallback rounds may take, counted from the end of
            the first round (which always finishes, so a file never ends below what the base policy
            alone reaches). No new round or repair starts after it. None = no limit.
        allowed_checks (collection, optional): Only these check keys. None allows all.
        log (callable, optional): Message printer.
        clock (callable, optional): Time source in seconds. Defaults to time.monotonic.
        cleanup (dict or str, optional): Glitch cleanup run after the rounds on every file, even one
            that passed (see cleanup.py): a preset name ("default" or "strong") or options. None = off.

    Returns:
        dict: run_auto_repair result over every round, plus "profiles" (one record per round:
            name, status, reason, score and merit before and after, seconds; the cleanup adds a
            round named "cleanup").
    """
    from . import cleanup as cleanup_module
    from . import profiles as profiles_module

    log = log or (lambda text: None)
    clock = clock or time.monotonic
    deadline = None
    chain = profiles_module.resolve_chain(list(profiles) if profiles else [profiles_module.PROFILE_DEFAULT])
    state = {"report": baseline, "steps": [], "labels": []}
    attempts, rounds, skipped = [], [], {}
    last_result = None
    for index, profile in enumerate(chain):
        if index and (profiles_module.reached_target(state["report"], target_score) or
                      (deadline is not None and clock() >= deadline)):
            break
        profile_policy = profiles_module.build_profile_policy(policy, profile)
        if index and profile_policy["strategy"] == policy_module.STRATEGY_ALL_AT_ONCE:
            continue
        restart = bool(index and profile.get("restart") and state["labels"])
        log(f"Profile {profile['label']} (score {state['report'].get('score')}"
            f"{', from the original file' if restart else ''})")
        if restart:
            revert_labels(revert, state["labels"])
        round_started = clock()
        loop = AutoRepair(baseline if restart else state["report"], evaluate, apply_steps, revert, profile_policy,
                          allowed_checks, log, label_prefix=f"p{index + 1}_",
                          deadline=deadline if index else None, clock=clock)
        result = loop.run()
        labels = [kept["label"] for kept in loop.kept]
        kept = keep_round(result, labels, state, restart, apply_steps, revert, evaluate, f"p{index + 1}", log)
        for attempt in result["attempts"]:
            attempt["profile"] = profile["name"]
        attempts.extend(result["attempts"])
        skipped.update(result["skipped_checks"])
        rounds.append({"name": profile["name"], "status": result["status"], "reason": result["reason"],
                       "score_before": result["baseline"]["score"], "score_after": result["final"]["score"],
                       "merit_before": result["baseline"]["merit"], "merit_after": result["final"]["merit"],
                       "seconds": round(clock() - round_started, 1), "timed_out": result["timed_out"],
                       "restart": restart, "kept": kept})
        last_result = result
        if result["status"] in (STATUS_UNVERIFIED, STATUS_NOTHING) and not index:
            break
        if not index and time_limit:
            deadline = clock() + time_limit
    cleanup_round = cleanup_module.run_cleanup(state, cleanup, policy_module.resolve_policy(policy), evaluate,
                                               apply_steps, revert, log, clock)
    if cleanup_round is not None:
        attempts.extend(cleanup_round.pop("attempts"))
        rounds.append(cleanup_round)
    return merge_rounds(baseline, state["report"], last_result, attempts, state["steps"], rounds, skipped)


def run_cleanup_only(baseline, evaluate, apply_steps, revert, policy, cleanup, log=None, clock=None):
    """Runs only the glitch cleanup (for files the repairs leave alone, such as files that passed).

    Args:
        baseline (dict): Report of the unpatched scene.
        evaluate (callable): Returns a new report of the scene, or None without revalidation.
        apply_steps (callable): apply_steps(steps, label) -> apply_entry summary.
        revert (callable): revert(label).
        policy (dict): Base policy (for max_check_drop).
        cleanup (dict or str): Cleanup options (see cleanup.py).
        log (callable, optional): Message printer.
        clock (callable, optional): Time source in seconds.

    Returns:
        dict: Same shape as run_profiles (the cleanup is the only round).
    """
    from . import cleanup as cleanup_module

    state = {"report": baseline, "steps": [], "labels": []}
    cleanup_round = cleanup_module.run_cleanup(state, cleanup, policy_module.resolve_policy(policy), evaluate,
                                               apply_steps, revert, log, clock)
    if cleanup_round is None:
        raise ValueError("run_cleanup_only needs cleanup options.")
    attempts = cleanup_round.pop("attempts")
    last_result = {"status": STATUS_NOTHING, "reason": cleanup_round["reason"]}
    return merge_rounds(baseline, state["report"], last_result, attempts, state["steps"], [cleanup_round], {})


def revert_labels(revert, labels):
    """Reverts applied labels, newest first.

    Args:
        revert (callable): revert(label).
        labels (list): Labels in the order they were applied.
    """
    for label in reversed(labels):
        revert(label)


def keep_round(result, labels, state, restart, apply_steps, revert, evaluate, label_prefix, log):
    """Updates the kept state after one round of run_profiles.

    A normal round adds its repairs to the state. A restart round replaces the state when it beats it;
    otherwise its repairs are reverted and the best result so far is applied again.

    Args:
        result (dict): Round result.
        labels (list): Labels the round kept, in order.
        state (dict): {"report", "steps", "labels"} of the kept result (changed in place).
        restart (bool): The round started from the original file.
        apply_steps (callable): apply_steps(steps, label).
        revert (callable): revert(label).
        evaluate (callable): Scores the scene.
        label_prefix (str): Prefix of the restore label.
        log (callable): Message printer.

    Returns:
        bool: True when the round's repairs are part of the kept result.
    """
    if not restart:
        if result["changed"]:
            state["report"] = result["report"]
            state["steps"] = state["steps"] + list(result["steps"])
            state["labels"] = state["labels"] + labels
        return bool(result["changed"])
    better = result["changed"] and (policy_module.get_report_merit(result["report"]) >
                                    policy_module.get_report_merit(state["report"]))
    if better:
        state.update(report=result["report"], steps=list(result["steps"]), labels=labels)
        return True
    log(f"  Restart round did not beat score {state['report'].get('score')}: restoring the best result")
    revert_labels(revert, labels)
    label = f"motion_eval_repair_{label_prefix}_restore"
    apply_steps(state["steps"], label)
    state["labels"] = [label]
    restored = evaluate()
    if restored is not None:
        state["report"] = restored
    return False


def merge_rounds(baseline, current, last_result, attempts, steps, rounds, skipped):
    """Builds one result from the rounds of run_profiles.

    Args:
        baseline (dict): Report of the unpatched scene.
        current (dict): Report after the kept rounds.
        last_result (dict): Result of the last round.
        attempts (list): Attempts of every round.
        steps (list): Steps kept by every round.
        rounds (list): Round records.
        skipped (dict): Checks left out, with reasons.

    Returns:
        dict: Merged result.
    """
    kept_rounds = [record for record in rounds if record.get("kept")]
    if steps and kept_rounds:
        status = STATUS_UNVERIFIED if all(record["status"] == STATUS_UNVERIFIED for record in kept_rounds) \
            else STATUS_ACCEPTED
        reason = "; ".join(f"{record['name']}: {record['reason']}" for record in kept_rounds)
    else:
        status = last_result["status"] if last_result else STATUS_NOTHING
        reason = last_result["reason"] if last_result else "no profile ran"
        if any(record["status"] == STATUS_REJECTED for record in rounds):
            status = STATUS_REJECTED
    rejected = None
    if status == STATUS_REJECTED and last_result is not None:
        rejected = last_result.get("rejected")
    return {
        "status": status,
        "reason": reason,
        "baseline": summarize(baseline),
        "final": summarize(current),
        "rejected": rejected,
        "attempts": attempts,
        "skipped_checks": skipped,
        "steps": steps,
        "changed": bool(steps),
        "report": current,
        "timed_out": any(record["timed_out"] for record in rounds),
        "profiles": rounds,
    }
