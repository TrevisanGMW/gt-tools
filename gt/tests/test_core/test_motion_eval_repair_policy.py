"""Repair policy, report index, and automatic repair loop (pure, no scene)."""

from unittest.mock import patch
import contextlib
import json
import os
import tempfile
import unittest

from gt.core.motion_eval.repairs import auto_repair
from gt.core.motion_eval.repairs import policy as policy_module
from gt.core.motion_eval.repairs import profiles as profiles_module
from gt.core.motion_eval.repairs import registry
from gt.core.motion_eval.repairs import report_index
from gt.core.motion_eval.repairs import session as session_module

ROLES = {"hips": "|hips", "left_up_leg": "|l_thigh", "left_leg": "|l_knee", "left_foot": "|l_foot",
         "right_up_leg": "|r_thigh", "right_leg": "|r_knee", "right_foot": "|r_foot", "head": "|head"}


def build_check(key, score, status="failed", spans=None, offenders=None):
    """Builds a report check entry.

    Args:
        key (str): Check key.
        score (int): Check score.
        status (str): Check status.
        spans (list, optional): Frame spans.
        offenders (list, optional): Offender names.

    Returns:
        dict: Check entry.
    """
    return {"key": key, "label": key, "score": score, "status": status,
            "spans": [[10, 20]] if spans is None else spans,
            "offenders": [{"name": name} for name in offenders or []]}


def build_report(score, checks, status="failed"):
    """Builds a report.

    Args:
        score (int): Overall score.
        checks (list): Check entries.
        status (str): Overall status.

    Returns:
        dict: Report.
    """
    return {"score": score, "status": status, "roles": dict(ROLES), "fps": 30.0, "frame_range": [0, 100],
            "checks": checks}


class FakeScene:
    """Scores a fake scene from the repairs applied to it."""

    def __init__(self, base_checks, gains):
        """Initializes the scene.

        Args:
            base_checks (dict): Check key to (score, status) before any repair.
            gains (dict): Rung key ("fix/preset") to {check key: score change, "_all": overall change}.
        """
        self.base_checks = base_checks
        self.gains = gains
        self.applied = []
        self.evaluations = 0

    def apply_steps(self, steps, label):
        """Records the rung of the steps under a label.

        Args:
            steps (list): Steps.
            label (str): Label.

        Returns:
            dict: apply_entry-like summary.
        """
        rungs = sorted(set(f"{step['fix']}/{step.get('preset', 'default')}" for step in steps))
        self.applied.append((label, rungs))
        return {"status": "applied", "steps": [{"status": "ok"} for _ in steps], "warnings": []}

    def revert(self, label):
        """Removes what was applied under a label.

        Args:
            label (str): Label.
        """
        self.applied = [item for item in self.applied if item[0] != label]

    def evaluate(self):
        """Scores the scene.

        Returns:
            dict: Report.
        """
        self.evaluations += 1
        scores = dict((key, value[0]) for key, value in self.base_checks.items())
        overall = 50
        for _, rungs in self.applied:
            for rung in rungs:
                for key, change in self.gains.get(rung, {}).items():
                    if key == "_all":
                        overall += change
                    else:
                        scores[key] = scores[key] + change
        checks = []
        for key, score in scores.items():
            status = "passed" if score >= 90 else "failed"
            checks.append(build_check(key, score, status, offenders=["head"]))
        return build_report(overall, checks)


class TestRepairPolicy(unittest.TestCase):
    def test_defaults_list_every_patchable_check(self):
        policy = policy_module.resolve_policy()
        self.assertIn("foot_slide", policy["checks"])
        self.assertNotIn("balance", policy["checks"])
        self.assertEqual(policy_module.RUNG_AUTO, policy["checks"]["foot_slide"]["rung"])
        self.assertEqual([], policy_module.validate_policy(policy))

    def test_new_ladders_are_picked_up_without_other_changes(self):
        new_ladders = dict(registry.LADDERS)
        new_ladders["new_check"] = [("span_smooth", "light", "Added later.")]
        new_ladders["jitter"] = list(registry.LADDERS["jitter"]) + [("span_bridge", "partial", "Added later.")]
        with patch.object(registry, "LADDERS", new_ladders):
            self.assertIn("new_check", policy_module.get_patchable_checks())
            self.assertIn("new_check", policy_module.resolve_policy()["checks"])
            choices = [value for value, _ in policy_module.get_rung_choices("jitter")]
            self.assertEqual("span_bridge/partial", choices[-1])
            policy = policy_module.resolve_policy({"checks": {"jitter": {"rung": "span_bridge/partial"}}})
            self.assertEqual([], policy_module.validate_policy(policy))

    def test_validate_policy_reports_bad_values(self):
        errors = policy_module.validate_policy({
            "checks": {"foot_slide": {"rung": "span_smooth/strong"},
                       "jitter": {"params": {"span_smooth": {"not_a_param": 1}}}},
            "skip_above": 50, "skip_below": 60,
        })
        self.assertEqual(3, len(errors))

    def test_file_scope_uses_status_and_score_limits(self):
        policy = policy_module.resolve_policy({"skip_above": 90, "skip_below": 20})
        self.assertEqual(True, policy_module.check_file_scope(60, "failed", policy)[0])
        self.assertEqual(False, policy_module.check_file_scope(95, "warning", policy)[0])
        self.assertEqual(False, policy_module.check_file_scope(10, "failed", policy)[0])
        self.assertEqual(False, policy_module.check_file_scope(60, "passed", policy)[0])
        policy = policy_module.resolve_policy({"statuses": ["failed"]})
        self.assertEqual(False, policy_module.check_file_scope(60, "warning", policy)[0])

    def test_entry_scope_follows_check_settings(self):
        policy = policy_module.resolve_policy({"checks": {"jitter": {"enabled": False},
                                                          "foot_slide": {"max_score": 40}}})
        self.assertEqual(False, policy_module.check_entry_scope(build_check("jitter", 10), policy)[0])
        self.assertEqual(False, policy_module.check_entry_scope(build_check("foot_slide", 50), policy)[0])
        self.assertEqual(True, policy_module.check_entry_scope(build_check("foot_slide", 30), policy)[0])
        self.assertEqual(False, policy_module.check_entry_scope(build_check("balance", 10), policy)[0])
        self.assertEqual(False, policy_module.check_entry_scope(build_check("foot_slide", 30), policy,
                                                                allowed_checks={"jitter"})[0])

    def test_chosen_rung_and_fallbacks(self):
        entry = build_check("foot_slide", 30)
        report = build_report(40, [entry])
        policy = policy_module.resolve_policy({"checks": {"foot_slide": {"rung": "hips_follow/default"}}})
        keys = [option["key"] for option in policy_module.get_check_options(entry, report, policy)]
        self.assertEqual(["hips_follow/default", "foot_lock/still"], keys)
        policy["try_fallbacks"] = False
        keys = [option["key"] for option in policy_module.get_check_options(entry, report, policy)]
        self.assertEqual(["hips_follow/default"], keys)

    def test_auto_rung_is_cut_to_max_attempts(self):
        entry = build_check("foot_slide", 30)
        policy = policy_module.resolve_policy({"max_attempts": 2})
        options = policy_module.get_check_options(entry, build_report(40, [entry]), policy)
        self.assertEqual(["foot_lock/default", "foot_lock/contact"], [option["key"] for option in options])

    def test_params_are_filtered_per_fix(self):
        policy = policy_module.resolve_policy({"checks": {"foot_slide": {"params": {
            "foot_lock": {"blend": 6}, "hips_follow": {}}}}})
        entry = build_check("foot_slide", 30)
        options = policy_module.get_check_options(entry, build_report(40, [entry]), policy)
        self.assertEqual({"blend": 6}, options[0]["params"])

    def test_judge_result_needs_gain_and_no_big_drop(self):
        policy = policy_module.resolve_policy({"max_check_drop": 10})
        before = build_report(50, [build_check("jitter", 80), build_check("foot_slide", 20)])
        better = build_report(60, [build_check("jitter", 75), build_check("foot_slide", 60)])
        self.assertEqual(True, policy_module.judge_result(before, better, policy, 1)[0])
        self.assertEqual(False, policy_module.judge_result(before, better, policy, 15)[0])
        dropped = build_report(60, [build_check("jitter", 60), build_check("foot_slide", 70)])
        accepted, reason = policy_module.judge_result(before, dropped, policy, 1)
        self.assertEqual(False, accepted)
        self.assertIn("jitter", reason)
        worse = build_report(45, [build_check("jitter", 80), build_check("foot_slide", 20)])
        self.assertEqual(False, policy_module.judge_result(before, worse, policy, 0)[0])
        self.assertEqual(True, policy_module.judge_result(before, before, policy, 0)[0])


class TestReportIndex(unittest.TestCase):
    def setUp(self):
        """Creates a temporary folder."""
        self.temp_dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        """Removes the temporary folder."""
        self.temp_dir.cleanup()

    def write_json(self, relative_path, data):
        """Writes a JSON file in the temporary folder.

        Args:
            relative_path (str): Path inside the folder.
            data (object): Data.

        Returns:
            str: Written path.
        """
        path = os.path.join(self.temp_dir.name, relative_path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
        return path

    def test_batch_report_matches_by_path_then_name(self):
        entry = {"source": "D:/takes/walk_01.ma", "name": "walk_01.ma", "score": 40, "checks": []}
        path = self.write_json("batch_report.json", {"files": [entry]})
        index = report_index.load_report_index(path)
        self.assertEqual(1, len(index))
        self.assertEqual(40, index.find("D:/takes/walk_01.ma")["score"])
        self.assertEqual(40, index.find("E:/copy/walk_01.ma")["score"])
        self.assertEqual(40, index.find("E:/copy/walk_01.fbx")["score"])
        self.assertEqual(None, index.find("E:/copy/run_01.ma"))

    def test_folder_prefers_complete_file_reports(self):
        self.write_json("batch_report.json", {"files": [{"source": "D:/takes/walk_01.ma", "score": 40,
                                                         "checks": []}]})
        self.write_json("walk_01/walk_01_report.json", {"source": "D:/takes/walk_01.ma", "score": 41,
                                                        "roles": ROLES, "checks": []})
        index = report_index.load_report_index(self.temp_dir.name)
        self.assertEqual(41, index.find("D:/takes/walk_01.ma")["score"])

    def test_report_without_source_uses_the_file_name(self):
        path = self.write_json("run_02_report.json", {"score": 70, "roles": {}, "checks": []})
        self.assertEqual(70, report_index.load_report_index(path).find("C:/a/run_02.usd")["score"])

    def test_missing_or_invalid_sources_raise(self):
        with self.assertRaises(IOError):
            report_index.load_report_index(os.path.join(self.temp_dir.name, "missing.json"))
        path = self.write_json("other.json", {"hello": 1})
        with self.assertRaises(ValueError):
            report_index.load_report_index(path)


class TestAutoRepair(unittest.TestCase):
    def build_scene(self, gains):
        """Builds a fake scene with failing foot_slide and jitter checks.

        Args:
            gains (dict): Rung gains (see FakeScene).

        Returns:
            FakeScene: Scene.
        """
        return FakeScene({"foot_slide": (30, "failed"), "jitter": (40, "failed")}, gains)

    def run_loop(self, scene, **policy_values):
        """Runs the loop on a fake scene.

        Args:
            scene (FakeScene): Scene.
            **policy_values: Policy values.

        Returns:
            dict: Result.
        """
        return auto_repair.run_auto_repair(scene.evaluate(), scene.evaluate, scene.apply_steps, scene.revert,
                                           policy_values)

    def test_floating_tries_gentle_after_rejected_descent(self):
        """Reverts full grounding before trying a softer correction with the same guards."""
        scene = FakeScene({"floating": (50, "failed")}, {
            "ground_snap/lower": {"floating": 20, "_all": -5},
            "ground_snap/gentle": {"floating": 15, "_all": 10},
        })
        result = self.run_loop(scene, passes=1, acceptance_mode="hybrid")
        self.assertEqual(["rejected", "accepted"], [attempt["status"] for attempt in result["attempts"]])
        self.assertEqual(["gentle"], [step["preset"] for step in result["steps"]])
        self.assertEqual(60, scene.evaluate()["score"])

    def test_restore_verified_sequence_on_cumulative_drop(self):
        """Keeps the earlier undo chunk when two small drops exceed the final limit."""
        scene = self.build_scene({"span_smooth/light": {"jitter": 10, "foot_slide": -6, "_all": 8},
                                  "foot_lock/default": {"foot_slide": -6, "_all": 5}})
        result = self.run_loop(scene, passes=1, max_check_drop=10)
        self.assertEqual(auto_repair.STATUS_ACCEPTED, result["status"])
        self.assertEqual(58, result["report"]["score"])
        self.assertEqual(result["report"], scene.evaluate())
        self.assertEqual(["accepted", "rejected"], [item["status"] for item in result["attempts"]])
        self.assertEqual(["span_smooth"], [step["fix"] for step in result["steps"]])

    def test_one_at_a_time_keeps_only_helpful_repairs(self):
        scene = self.build_scene({
            "foot_lock/default": {"foot_slide": -5, "_all": -5},
            "foot_lock/contact": {"foot_slide": 40, "_all": 10},
            "span_smooth/light": {"jitter": 30, "_all": 8},
        })
        result = self.run_loop(scene, passes=1)
        self.assertEqual(auto_repair.STATUS_ACCEPTED, result["status"])
        self.assertEqual(68, result["final"]["score"])
        statuses = [(attempt["repair"], attempt["status"]) for attempt in result["attempts"]]
        self.assertEqual([("span_smooth/light", "accepted"), ("foot_lock/default", "rejected"),
                          ("foot_lock/contact", "accepted")], statuses)
        self.assertEqual([["span_smooth/light"], ["foot_lock/contact"]], [rungs for _, rungs in scene.applied])

    def test_whole_result_is_reverted_when_gain_is_too_small(self):
        scene = self.build_scene({"foot_lock/default": {"foot_slide": 10, "_all": 2},
                                  "span_smooth/light": {"jitter": 5, "_all": 1}})
        result = self.run_loop(scene, min_gain=10)
        self.assertEqual(auto_repair.STATUS_REJECTED, result["status"])
        self.assertEqual([], scene.applied)
        self.assertEqual([], result["steps"])
        self.assertEqual(53, result["rejected"]["score"])
        self.assertEqual(50, result["final"]["score"])

    def test_no_helpful_repair_rejects_and_restores(self):
        scene = self.build_scene({})
        result = self.run_loop(scene, max_attempts=2)
        self.assertEqual(auto_repair.STATUS_REJECTED, result["status"])
        self.assertEqual([], scene.applied)
        self.assertEqual(4, len(result["attempts"]))

    def test_all_at_once_applies_one_repair_per_check(self):
        scene = self.build_scene({"foot_lock/default": {"foot_slide": 30, "_all": 6},
                                  "span_smooth/light": {"jitter": 30, "_all": 6}})
        result = self.run_loop(scene, strategy=policy_module.STRATEGY_ALL_AT_ONCE)
        self.assertEqual(auto_repair.STATUS_ACCEPTED, result["status"])
        self.assertEqual(1, len(scene.applied))
        self.assertEqual(62, result["final"]["score"])
        self.assertEqual(["accepted", "accepted"], [attempt["status"] for attempt in result["attempts"]])

    def test_all_at_once_without_revalidation_is_unverified(self):
        scene = self.build_scene({})
        result = auto_repair.run_auto_repair(scene.evaluate(), lambda: None, scene.apply_steps, scene.revert,
                                             {"strategy": policy_module.STRATEGY_ALL_AT_ONCE})
        self.assertEqual(auto_repair.STATUS_UNVERIFIED, result["status"])
        self.assertEqual(1, len(scene.applied))

    def test_disabled_checks_are_left_alone(self):
        scene = self.build_scene({"span_smooth/light": {"jitter": 30, "_all": 8}})
        result = self.run_loop(scene, passes=1, checks={"foot_slide": {"enabled": False}})
        self.assertEqual(["jitter"], [attempt["check"] for attempt in result["attempts"]])
        self.assertIn("foot_slide", result["skipped_checks"])

    def test_second_pass_tries_the_next_rung(self):
        gains = {"span_smooth/light": {"jitter": 20, "_all": 5}, "span_smooth/adaptive": {"jitter": 30, "_all": 5}}
        result = self.run_loop(self.build_scene(gains), passes=1)
        self.assertEqual(55, result["final"]["score"])
        scene = self.build_scene(gains)
        result = self.run_loop(scene, passes=2)
        self.assertEqual(60, result["final"]["score"])
        self.assertEqual([["span_smooth/light"], ["span_smooth/adaptive"]], [rungs for _, rungs in scene.applied])

    def test_staged_retries_a_rejected_stage_check_by_check(self):
        gains = {"foot_lock/default": {"foot_slide": 30, "_all": 6},
                 "contact_settle/default": {"contact_flicker": -20, "_all": -10}}
        base_checks = {"foot_slide": (30, "failed"), "contact_flicker": (40, "failed")}
        scene = FakeScene(base_checks, gains)
        result = self.run_loop(scene, strategy=policy_module.STRATEGY_STAGED)
        self.assertEqual(auto_repair.STATUS_ACCEPTED, result["status"])
        self.assertEqual(56, result["final"]["score"])
        self.assertEqual([["foot_lock/default"]], [rungs for _, rungs in scene.applied])
        scene = FakeScene(base_checks, gains)
        result = self.run_loop(scene, strategy=policy_module.STRATEGY_STAGED, split_steps=False)
        self.assertEqual(auto_repair.STATUS_REJECTED, result["status"])
        self.assertEqual([], scene.applied)

    def test_merit_reads_below_zero(self):
        checks = [dict(build_check("jitter", 0), weight=1.0), dict(build_check("foot_slide", 20), weight=1.0)]
        self.assertEqual(-80.0, policy_module.get_report_merit(build_report(0, checks)))
        self.assertEqual(0.0, policy_module.get_report_merit(build_report(0, [build_check("jitter", 0)])))

    def test_nothing_to_repair(self):
        scene = FakeScene({"balance": (10, "failed")}, {})
        result = self.run_loop(scene)
        self.assertEqual(auto_repair.STATUS_NOTHING, result["status"])
        self.assertEqual(0, scene.evaluations - 1)



class FakeClock:
    """Clock that moves forward a fixed time on every read."""

    def __init__(self, tick):
        """Initializes the clock.

        Args:
            tick (float): Seconds added per read.
        """
        self.now = 0.0
        self.tick = tick

    def __call__(self):
        """Reads the clock.

        Returns:
            float: Seconds.
        """
        self.now += self.tick
        return self.now


class TestRepairProfiles(unittest.TestCase):
    def build_scene(self):
        """Builds a scene where only the fourth foot_slide repair helps.

        Returns:
            FakeScene: Scene.
        """
        return FakeScene({"foot_slide": (30, "failed"), "jitter": (40, "failed")},
                         {"span_smooth/light": {"jitter": 50, "_all": 8},
                          "foot_lock/still": {"foot_slide": 60, "_all": 30}})

    def run_chain(self, scene, chain, **values):
        """Runs a profile chain on a fake scene.

        Args:
            scene (FakeScene): Scene.
            chain (list): Profiles.
            **values: run_profiles keyword arguments.

        Returns:
            dict: Result.
        """
        return auto_repair.run_profiles(scene.evaluate(), scene.evaluate, scene.apply_steps, scene.revert,
                                        {"passes": 1}, profiles=chain, **values)

    def test_later_profile_adds_to_the_earlier_result(self):
        scene = self.build_scene()
        wide = {"name": "wide", "overrides": {"max_attempts": 8, "repair_passed_checks": False}}
        result = self.run_chain(scene, ["default", wide])
        self.assertEqual(auto_repair.STATUS_ACCEPTED, result["status"])
        self.assertEqual(88, result["final"]["score"])
        self.assertEqual(["default", "wide"], [record["name"] for record in result["profiles"]])
        self.assertEqual([58, 88], [record["score_after"] for record in result["profiles"]])
        self.assertEqual([["span_smooth/light"], ["foot_lock/still"]], [rungs for _, rungs in scene.applied])
        labels = [label for label, _ in scene.applied]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertEqual({"default", "wide"}, set(attempt["profile"] for attempt in result["attempts"]))

    def test_target_score_stops_the_chain(self):
        result = self.run_chain(self.build_scene(), ["default", "thorough"], target_score=55)
        self.assertEqual(["default"], [record["name"] for record in result["profiles"]])
        self.assertEqual(58, result["final"]["score"])

    def test_time_limit_stops_new_repairs(self):
        scene = self.build_scene()
        result = self.run_chain(scene, ["default", "thorough", "staged"], time_limit=2.5, clock=FakeClock(1.0))
        self.assertEqual(["default", "thorough"], [record["name"] for record in result["profiles"]])
        self.assertEqual([False, True], [record["timed_out"] for record in result["profiles"]])
        self.assertEqual(58, result["final"]["score"])

    def test_rejected_chain_leaves_the_scene_unchanged(self):
        scene = FakeScene({"jitter": (40, "failed")}, {})
        result = self.run_chain(scene, ["default", "thorough", "staged"])
        self.assertEqual(auto_repair.STATUS_REJECTED, result["status"])
        self.assertEqual([], scene.applied)
        self.assertEqual(False, result["changed"])
        self.assertEqual(50, result["final"]["score"])

    def run_restart(self, adaptive_gain):
        """Runs default then alternate on a jitter-only scene.

        Args:
            adaptive_gain (int): Overall gain of span_smooth/adaptive.

        Returns:
            tuple: (result, scene).
        """
        scene = FakeScene({"jitter": (40, "failed")},
                          {"span_smooth/light": {"jitter": 50, "_all": 2},
                           "span_smooth/adaptive": {"jitter": 50, "_all": adaptive_gain}})
        result = auto_repair.run_profiles(scene.evaluate(), scene.evaluate, scene.apply_steps, scene.revert,
                                          {"passes": 1, "repair_passed_checks": False},
                                          profiles=["default", "alternate"])
        return result, scene

    def test_restart_profile_replaces_a_dead_end(self):
        result, scene = self.run_restart(30)
        self.assertEqual(80, result["final"]["score"])
        self.assertEqual([["span_smooth/adaptive"]], [rungs for _, rungs in scene.applied])
        self.assertEqual([True, True], [record["kept"] for record in result["profiles"]])
        self.assertEqual(True, result["profiles"][1]["restart"])
        self.assertEqual(["span_smooth/adaptive"], [f"{step['fix']}/{step['preset']}" for step in result["steps"]])

    def test_losing_restart_restores_the_best_result(self):
        result, scene = self.run_restart(-5)
        self.assertEqual(52, result["final"]["score"])
        self.assertEqual([["span_smooth/light"]], [rungs for _, rungs in scene.applied])
        self.assertEqual([True, False], [record["kept"] for record in result["profiles"]])
        self.assertEqual(auto_repair.STATUS_ACCEPTED, result["status"])

    def test_rotated_ladder_starts_at_the_second_rung(self):
        entry = build_check("jitter", 40, offenders=["head"])
        report = build_report(50, [entry])
        policy = policy_module.resolve_policy({"rotate_ladders": 1})
        keys = [option["key"] for option in policy_module.get_check_options(entry, report, policy)]
        self.assertEqual(["span_smooth/adaptive", "span_smooth/strong", "span_smooth/light"], keys)

    def test_profile_policy_keeps_the_check_settings(self):
        chain = profiles_module.resolve_chain(["thorough", "thorough", {"name": "mine", "overrides": {
            "max_attempts": 2, "checks": {"jitter": {"enabled": True}}}}])
        self.assertEqual(["thorough", "mine"], [profile["name"] for profile in chain])
        self.assertNotIn("checks", chain[1]["overrides"])
        policy = profiles_module.build_profile_policy({"checks": {"jitter": {"enabled": False}}}, chain[0])
        self.assertEqual(False, policy["checks"]["jitter"]["enabled"])
        self.assertEqual(8, policy["max_attempts"])
        self.assertEqual(["unknown repair profile \"nope\""], profiles_module.validate_chain(["staged", "nope"]))


class FakeUndoHost:
    """Host that can only undo the most recent edit block."""

    def __init__(self):
        """Initializes the host."""
        self.last_block = None
        self.undone = []
        self.undo_sessions = 0

    def undo_session(self):
        """Counts undo sessions.

        Returns:
            contextlib.AbstractContextManager: Context manager.
        """
        self.undo_sessions += 1
        return contextlib.nullcontext()

    def undo_edit_block(self, label):
        """Undoes the last block when the label matches.

        Args:
            label (str): Block label.

        Returns:
            bool: True when undone.
        """
        if label != self.last_block:
            return False
        self.undone.append(label)
        self.last_block = None
        return True


class TestRepairSession(unittest.TestCase):
    def build_session(self):
        """Builds a session on a fake host with a counting reload.

        Returns:
            tuple: (session, host, reloads list).
        """
        host = FakeUndoHost()
        reloads = []
        repair_session = session_module.RepairSceneSession(None, lambda: reloads.append(True), host=host)
        return repair_session, host, reloads

    def fake_apply(self, host):
        """Builds an apply_entry stand-in that keys one value per step.

        Args:
            host (FakeUndoHost): Host whose last block is set.

        Returns:
            callable: apply_entry replacement.
        """
        def apply_entry(entry, base_dir, take_name="", **kwargs):
            """Records the edit block of one apply.

            Args:
                entry (dict): Entry with steps.
                base_dir (str): Unused.
                take_name (str): Label.
                **kwargs: Unused.

            Returns:
                dict: Summary.
            """
            host.last_block = f"{session_module.CHUNK_PREFIX}{take_name}"
            return {"steps": [{"status": "ok", "keys": 1} for _ in entry["steps"]]}
        return apply_entry

    def test_last_repair_is_undone_and_older_ones_reload(self):
        repair_session, host, reloads = self.build_session()
        with patch.object(session_module.apply, "apply_entry", side_effect=self.fake_apply(host)):
            with repair_session:
                repair_session.apply_steps([{"fix": "a"}], "first")
                repair_session.apply_steps([{"fix": "b"}], "second")
                repair_session.revert("second")
                self.assertEqual(["patch_second"], host.undone)
                self.assertEqual([], reloads)
                repair_session.apply_steps([{"fix": "c"}], "third")
                repair_session.revert("first")
        self.assertEqual(1, len(reloads))
        self.assertEqual(["third"], [item["label"] for item in repair_session.applied])
        self.assertEqual(1, host.undo_sessions)

if __name__ == "__main__":
    unittest.main()
