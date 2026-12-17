"""Deterministic stance, flight and repair regressions in centimetres."""

import copy
import json
import math
import unittest
from unittest.mock import Mock, patch

from gt.core.motion_eval import batch_summary, checks_base, contacts, evaluation, presets, scene_io
from gt.core.motion_eval import math_utils, report_graphs, sampling, templates
from gt.core.motion_eval.repairs import cleanup, contact_quality, manifest, planner, policy, registry
from gt.core.motion_eval.repairs import auto_repair, fixes_stance, repair_summary, stance, support_solvers


def build_clip(count=90, fps=30):
    """Builds a synthetic two-leg skeleton with toe and heel markers.

    Args:
        count (int): Number of samples.
        fps (int): Sampling rate.

    Returns:
        dict: Independent sample for each test.
    """
    roles = {"hips": (0, 96, 0)}
    for side, lateral in (("left", 10), ("right", -10)):
        for part, height, depth in (("up_leg", 90, 0), ("leg", 49, 6), ("foot", 8, 0),
                                    ("toe", 1, 14), ("heel", 1, -6)):
            roles[f"{side}_{part}"] = (lateral, height, depth)
    sample = {"roles": {role: role for role in roles}, "nodes": {}, "start_frame": 101,
              "frame_count": count, "fps": fps, "meters_per_unit": 0.01, "up_axis": "y"}
    for role, position in roles.items():
        matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *position, 1]
        sample["nodes"][role] = {"matrices": [list(matrix) for unused_index in range(count)]}
    return sample


def move(sample, side, index, forward=0.0, lift=0.0):
    """Offsets the three markers together for one sample.

    Args:
        sample (dict): Mutable clip.
        side (str): Side to translate.
        index (int): Sample index.
        forward (float): Forward translation.
        lift (float): Height offset.
    """
    for part in ("foot", "toe", "heel"):
        matrix = sample["nodes"][f"{side}_{part}"]["matrices"][index]
        matrix[13] += lift
        matrix[14] += forward


def evaluate(sample, advisory=False, ignore=""):
    """Evaluates the fixture with just the contact checks required by the tests.

    Args:
        sample (dict): Synthetic motion.
        advisory (bool): Keep the score independent of findings.
        ignore (str): Ignored absolute frame ranges.

    Returns:
        dict: Report with local verification data.
    """
    preset = presets.resolve_preset({"mode": "biped", "settings": {"ignore_ranges": ignore}})
    for key, values in preset["checks"].items():
        values["enabled"] = key in ("planted_foot_drift", "loss_of_support", "vertical_body_motion")
        if values["enabled"]:
            values["parameters"]["report_only"] = advisory
    return evaluation.evaluate_sample(sample, preset, include_contact_metrics=True)


def drift_clip():
    """Builds a slow excursion returning to its initial position.

    Returns:
        dict: Synthetic idle with a single moving contact.
    """
    sample = build_clip()
    for index in range(20, 51):
        move(sample, "left", index, 3.0 * math.sin(math.pi * (index - 20) / 30))
    return sample


class TestStanceCleanup(unittest.TestCase):
    """Checks bounded corrections and explicit selection of the whole-stance repair."""

    def test_arc_requires_travel_and_preserves_pivot(self):
        """A stationary toe blocks a step, while moving sole markers get a bounded arc."""
        track = [(min(10, max(0, index - 8)), 0, 0) for index in range(30)]
        pivot = [(0, 0, 0)] * len(track)
        self.assertEqual({}, stance.step_arcs([track, pivot], [(0, 28)], 90, 30, 0.04))
        self.assertEqual({}, stance.step_arcs([track], [(0, 3)], 90, 30, 0.04))
        lifts = stance.step_arcs([track], [(0, 28)], 90, 30, 0.04)
        self.assertTrue(lifts)
        self.assertLessEqual(max(vector[1] for vector in lifts.values()), 3.6)
        self.assertTrue(all(0 < index < 29 for index in lifts))

    def test_pin_limits_and_blend(self):
        """Keeps a horizontal correction inside contact plus its transition margin."""
        track = [(0, 1, 0)] * 8 + [(15, 2, 0)] * 4
        changes = stance.stance_offsets({"toe": track}, {(3, 9): "toe"}, 2.0, 0.8, 2)
        self.assertEqual((1, 11), (min(changes), max(changes)))
        self.assertEqual((-2.0, 0.0, 0.0), changes[9])
        self.assertLess(abs(changes[10][0]), 2.0)

    def test_hover_requires_clearance_and_short_duration(self):
        """Leaves grounded contacts and sustained flight untouched."""
        track = [(0, 6 if 20 <= index <= 40 else 0, 0) for index in range(60)]
        self.assertEqual({}, stance.hover_offsets([track], [(20, 40)], 90, 30))
        self.assertEqual({}, stance.hover_offsets([track, [(0, 0, 0)] * 60], [(20, 25)], 90, 30))
        drops = stance.hover_offsets([track], [(20, 25)], 90, 30)
        self.assertLessEqual(max(drops.values()), 0.035 * 90 + 1e-8)

    def test_stance_plan_is_opt_in(self):
        """Excludes broad edits from automatic, confidence-only and ignored ranges."""
        report = evaluate(drift_clip())
        key = "planted_foot_drift"
        entry = contact_quality.entries_by_key(report)[key]
        settings = policy.resolve_policy({"max_attempts": 10})
        options = policy.get_check_options(entry, report, settings)
        self.assertNotIn("stance_cleanup", [option["fix"] for option in options])
        settings["checks"][key]["rung"] = "stance_cleanup/support"
        self.assertEqual("stance_cleanup", policy.get_check_options(entry, report, settings)[0]["fix"])
        self.assertEqual([], policy.get_check_options(entry, report, dict(settings, confidence_only=True)))
        steps = planner.build_steps(entry, "stance_cleanup", "support", report=report)
        self.assertEqual(1, len(steps))
        self.assertEqual([101, 190], steps[0]["frames"])
        self.assertEqual([], manifest.validate_step(steps[0], "", 1))
        self.assertEqual([], planner.build_steps(entry, "stance_cleanup", report=dict(report, ignored_frames=1)))

    def test_retry_restores_original_sample(self):
        """A newly flickering interval excludes nearby lifts on the second attempt."""
        sample = build_clip()
        original = list(sample["nodes"]["hips"]["matrices"][0])
        before = checks_base.CheckResult(flagged=[5])
        after = checks_base.CheckResult(flagged=[5, 20])

        def edit(candidate, params, arcs, blocked=None):
            """Records whether the retry receives an unmodified sample.

            Args:
                candidate (dict): Motion sample.
                params (dict): Fix settings.
                arcs (bool): True during lift planning.
                blocked (dict, optional): Retry weights.

            Returns:
                dict: No changed leg indexes.
            """
            if arcs and not blocked:
                candidate["nodes"]["hips"]["matrices"][0] = [0] * 16
            elif arcs:
                self.assertEqual(original, candidate["nodes"]["hips"]["matrices"][0])
                self.assertEqual(0.0, blocked[20])
                self.assertNotIn(5, blocked)
            return {}

        with patch.object(fixes_stance, "_measure", side_effect=[(None, before), (None, after)]), \
                patch.object(fixes_stance, "_adjust_legs", side_effect=edit) as solver:
            fixes_stance._plan(sample, {"settle": False})
        self.assertEqual(4, solver.call_count)

    def test_cached_leg_solve(self):
        """Reduces drift without altering upper body or extending either bone."""
        sample = drift_clip()
        before = copy.deepcopy(sample)
        params = registry.get_fix("stance_cleanup").get_defaults()
        fixes_stance._adjust_legs(sample, params, False)
        self.assertEqual(before["nodes"]["hips"], sample["nodes"]["hips"])
        self.assertEqual(before["nodes"]["right_leg"], sample["nodes"]["right_leg"])
        self.assertGreater(evaluate(sample)["score"], evaluate(before)["score"])
        for first, last in (("left_up_leg", "left_leg"), ("left_leg", "left_foot")):
            lengths = [math_utils.distance(clip["nodes"][first]["matrices"][35][12:15],
                                           clip["nodes"][last]["matrices"][35][12:15])
                       for clip in (before, sample)]
            self.assertAlmostEqual(lengths[0], lengths[1], places=5)


class TestContactMarkers(unittest.TestCase):
    """Tests pose-independent contact marker inference on synthetic joints."""

    def test_heel_geometry(self):
        """Accepts rotated feet and rejects short, forward or collapsed markers."""
        self.assertTrue(sampling.is_rear_marker((0, 3, 0), (0, 0, 7), (0, 0, -3)))
        self.assertTrue(sampling.is_rear_marker((6, 0, 0), (0, 14, 0), (0, -6, 0)))
        self.assertFalse(sampling.is_rear_marker((0, 3, 0), (0, 0, 7), (0, 0, 1)))
        self.assertFalse(sampling.is_rear_marker((0, 3, 0), (0, 0, 7), (0, 0, 7)))

    def test_heel_inference(self):
        """Requires a unique terminal joint and leaves custom and explicit mappings alone."""
        host = Mock()
        host.get_time_range.return_value = (1, 10)
        template = templates.get_builtin_template(templates.DEFAULT_TEMPLATE_KEY)
        foot = "|rig|jointA"
        toe, rear, other = [f"{foot}|joint{suffix}" for suffix in ("B", "C", "D")]
        points = {foot: (0, 3, 0), toe: (0, 0, 7), rear: (0, 0, -3), other: (0, 0, -2)}
        host.sample_world_matrices.return_value = {
            path: [math_utils.compose_matrix(point)] for path, point in points.items()
        }
        host.list_joints.return_value = list(points)
        roles = {"left_foot": foot, "left_toe": toe}
        paths = [foot, toe, rear]
        sampling.resolve_optional_heels(host, templates.create_template(), paths, roles)
        host.sample_world_matrices.assert_not_called()
        sampling.resolve_optional_heels(host, template, paths + [other], roles)
        self.assertNotIn("left_heel", roles)
        sampling.resolve_optional_heels(host, template, paths, roles)
        self.assertEqual(rear, roles["left_heel"])
        self.assertNotIn(rear, str(template))
        roles["left_heel"] = other
        sampling.resolve_optional_heels(host, template, paths, roles)
        self.assertEqual(other, roles["left_heel"])


class TestBatchComparison(unittest.TestCase):
    """Tests paired scoring in whole-batch repair graphs."""

    def test_summary_includes_unchanged_and_excludes_missing_scores(self):
        """Averages comparable rows while retaining every file's outcome."""
        records = [
            dict(name="walk", score_before=50, score_after=90, outcome="patched"),
            dict(name="idle", score_before=80, score_after=80, outcome="unpatched"),
            dict(name="turn", score_before=None, score_after=None, outcome="error"),
        ]
        chart = report_graphs.build_batch_comparison(records)
        self.assertEqual(2, chart["compared"])
        self.assertEqual(1, chart["improved"])
        self.assertEqual(65, chart["before"])
        self.assertEqual(85, chart["after"])
        self.assertEqual([40, 0, None], [row["change"] for row in chart["rows"]])
        self.assertIsNone(report_graphs.build_batch_comparison([])["before"])


class TestSupportChecks(unittest.TestCase):
    """Tests stance behavior independently of host and asset names."""

    def test_idle_and_pivot(self):
        """Preserves a toe pivot and reports a stable toe anchor."""
        sample = build_clip()
        for index in range(90):
            sample["nodes"]["left_heel"]["matrices"][index][12] += 0.12 * index
            sample["nodes"]["left_foot"]["matrices"][index][12] += 0.08 * index
        report = evaluate(sample)
        self.assertEqual(0, report["flagged_frames"])
        data = checks_base.MotionData(sample, mode="biped")
        self.assertEqual("toe", contacts.stance_marker(data, "left", 0, 89))
        self.assertIs(contacts.classify_contacts(data), contacts.classify_contacts(data))

    def test_walk_and_step_up(self):
        """Preserves clean passing feet and a change of support height."""
        for rise in (0, 16):
            sample = build_clip()
            for side, start in (("left", 10), ("right", 36)):
                for index in range(start, 90):
                    phase = min(1.0, (index - start) / 20)
                    lift = 12.0 * math.sin(math.pi * phase) + rise * phase
                    move(sample, side, index, 30.0 * phase, lift)
            report = evaluate(sample)
            self.assertFalse(planner.plan_all(report))

    def test_running_transfer(self):
        """Allows a brief running flight between opposite stances."""
        sample = build_clip()
        for index in range(90):
            sample["nodes"]["hips"]["matrices"][index][14] += index * 6
            if 10 <= index < 34:
                move(sample, "left", index, lift=9)
            if 30 <= index < 54:
                move(sample, "right", index, lift=9)
        entry = contact_quality.entries_by_key(evaluate(sample))["loss_of_support"]
        self.assertEqual(0, entry["events"])

    def test_external_support(self):
        """Leaves a seated hover for review and preserves a supported lean."""
        sample = build_clip()
        for index in range(90):
            sample["nodes"]["hips"]["matrices"][index][13] = 52
            sample["nodes"]["hips"]["matrices"][index][14] += 25
        self.assertEqual(0, evaluate(sample)["flagged_frames"])
        for index in range(30, 42):
            for side in contacts.SIDES:
                move(sample, side, index, lift=6)
        report = evaluate(sample)
        entry = contact_quality.entries_by_key(report)["loss_of_support"]
        self.assertEqual("possible_external_support", entry["contact_events"][0]["support_state"])
        self.assertEqual([], planner.build_steps(entry, "weight_transfer", report=report))

    def test_sample_rate_and_scale(self):
        """Detects equal physical drift at different frame rates and scene scales."""
        for fps, scale in ((24, 0.01), (30, 1.0), (60, 10.0)):
            sample = build_clip(count=fps * 3, fps=fps)
            for index in range(fps, 2 * fps):
                move(sample, "left", index, 3.0 * math.sin(math.pi * (index - fps) / fps))
            for node in sample["nodes"].values():
                for matrix in node["matrices"]:
                    matrix[12:15] = [value * scale for value in matrix[12:15]]
            sample["meters_per_unit"] /= scale
            entry = contact_quality.entries_by_key(evaluate(sample))["planted_foot_drift"]
            self.assertEqual(1, len(entry["contact_events"]))

    def test_drift_event_and_window(self):
        """Checks exact side association, scene offset and bounded easing."""
        report = evaluate(drift_clip())
        entry = contact_quality.entries_by_key(report)["planted_foot_drift"]
        self.assertEqual(1, len(entry["contact_events"]))
        step = planner.build_steps(entry, "foot_lock", report=report)[0]
        self.assertEqual("left", step["params"]["side"])
        self.assertEqual("toe", step["params"]["marker"])
        self.assertLess(step["frames"][0], step["contact"]["frames"][0])
        self.assertGreater(step["frames"][1], step["contact"]["frames"][1])
        self.assertGreater(step["contact"]["magnitude_ratio"], 0.03)
        self.assertNotIn("contact_metrics", evaluation.strip_series(report))

    def test_ignored_frames_split_edits(self):
        """Prevents padded repairs from entering ignored animation."""
        report = evaluate(drift_clip(), ignore="134-136")
        entry = contact_quality.entries_by_key(report)["planted_foot_drift"]
        steps = planner.build_steps(entry, "foot_lock", "contact", report=report)
        self.assertEqual(2, len(steps))
        self.assertLess(steps[0]["frames"][1], 134)
        self.assertGreater(steps[1]["frames"][0], 136)

    def test_advisory_results(self):
        """Keeps calibration results visible and out of automatic planning."""
        report = evaluate(drift_clip(), advisory=True)
        self.assertEqual(100, report["score"])
        self.assertEqual("passed", report["status"])
        self.assertEqual([], planner.plan_all(report))
        entry = next(check for check in report["checks"] if check["key"] == "planted_foot_drift")
        self.assertTrue(entry["contact_events"])
        self.assertFalse(policy.check_entry_scope(entry, policy.resolve_policy({}))[0])

    def test_hover_and_ballistic_jump(self):
        """Distinguishes a brief hover from an arc consistent with gravity."""
        for jumping in (True, False):
            sample = build_clip()
            for index in range(21, 35):
                height = 0.5 * 981 * (index - 20) * (35 - index) / 900 if jumping else 5.0
                for side in contacts.SIDES:
                    move(sample, side, index, lift=height)
                sample["nodes"]["hips"]["matrices"][index][13] += height
            entry = contact_quality.entries_by_key(evaluate(sample))["loss_of_support"]
            self.assertEqual(0 if jumping else 1, entry["events"])

    def test_single_support_escape(self):
        """Identifies the foot that moves during the other leg's swing."""
        sample = build_clip()
        for index in range(15, 45):
            move(sample, "left", index, lift=15)
        for index in range(25, 90):
            move(sample, "right", index, min(6, index - 24))
        report = evaluate(sample)
        entry = contact_quality.entries_by_key(report)["loss_of_support"]
        event = entry["contact_events"][0]
        self.assertEqual("support_foot_escape", event["kind"])
        self.assertEqual("right", event["side"])
        self.assertEqual("right", planner.build_steps(entry, "weight_transfer", report=report)[0]["params"]["side"])

    def test_gap_with_receiving_contact(self):
        """Extends only a confirmed outgoing toe into the next swing."""
        sample = build_clip()
        for index in range(20, 39):
            move(sample, "left", index, lift=14)
        for index in range(29, 90):
            lift = 5 if index < 34 else (12 if 44 <= index < 62 else 0)
            move(sample, "right", index, forward=10 if index >= 33 else 0, lift=lift)
        report = evaluate(sample)
        entry = contact_quality.entries_by_key(report)["loss_of_support"]
        event = entry["contact_events"][0]
        self.assertTrue(event["transfer_only"])
        self.assertFalse(event["review"])
        self.assertEqual(140, event["landing_frame"])
        self.assertEqual(145, event["toe_off"])
        self.assertFalse(planner.build_steps(entry, "support_lock", report=report))
        step = planner.build_steps(entry, "weight_transfer", "roll", report=report)[0]
        self.assertEqual("toe", step["params"]["marker"])
        self.assertEqual(event["transfer_frames"], step["frames"])
        self.assertGreater(step["frames"][1], event["toe_off"])
        self.assertEqual([], manifest.validate_step(step, "", 1))
        broken = dict(step, contact=dict(step["contact"], toe_off=step["frames"][1] + 1))
        self.assertTrue(manifest.validate_step(broken, "", 1))
        masked = evaluate(sample, ignore="147")
        masked_entry = contact_quality.entries_by_key(masked)["loss_of_support"]
        self.assertTrue(masked_entry["contact_events"][0]["review"])
        self.assertFalse(planner.build_steps(masked_entry, "weight_transfer", "roll", report=masked))

    def test_vertical_review(self):
        """Requires explicit animator selection for a vertical body correction."""
        sample = build_clip()
        for index in range(20, 50):
            move(sample, "left", index, lift=15)
        for index in range(31, 39):
            sample["nodes"]["hips"]["matrices"][index][13] += 9.0
        report = evaluate(sample)
        entry = contact_quality.entries_by_key(report)["vertical_body_motion"]
        self.assertTrue(entry["contact_events"][0]["review"])
        self.assertEqual([], planner.build_steps(entry, "pelvis_stabilize", report=report))
        self.assertTrue(planner.build_steps(entry, "pelvis_stabilize", report=report, include_review=True))

    def test_simultaneous_motion(self):
        """Preserves distinct left and right events for the same frames."""
        sample = build_clip()
        for side in contacts.SIDES:
            for index in range(20, 90):
                move(sample, side, index, min(7, index - 19))
        entry = contact_quality.entries_by_key(evaluate(sample))["loss_of_support"]
        self.assertEqual({"left", "right"}, {event["side"] for event in entry["contact_events"]})
        self.assertTrue(all(event["review"] for event in entry["contact_events"]))


class TestSupportRepairs(unittest.TestCase):
    """Tests automatic repair policy and geometry without a DCC."""

    def test_snap_guard(self):
        """Rejects an abrupt pin release even if the clip has a faster step elsewhere."""
        original = [(0, 0, min(15, index * 5)) for index in range(21)]
        snap = original[:5] + [(0, 0, 5)] * 12 + [(0, 0, 10)] + original[18:]
        self.assertTrue(support_solvers.release_snap(original, snap, 90, 30))
        self.assertFalse(support_solvers.release_snap(original, original, 90, 30))

    def test_transfer_roll(self):
        """Preserves swing travel and guard frames on the way off a toe lock."""
        toes = [(0, 0, min(8, max(0, index - 5))) for index in range(25)]
        toes[-4:] = [(0, 5, 15 + index * 3) for index in range(4)]
        hips = [(0, 75, 0)] * len(toes)
        event = dict(toe_anchor=105, toe_off=119, landing_frame=114, kind="unsupported_transfer")
        targets, offsets = support_solvers.toe_transfer(toes, toes, hips, 100, event, 1, 90, 30)
        self.assertEqual(toes[:2], targets[:2])
        self.assertEqual(toes[-2:], targets[-2:])
        self.assertEqual(toes[5], targets[14])
        self.assertGreater(targets[21][2], targets[20][2])
        self.assertTrue(all(shift == (0, 0, 0) for shift in offsets))

    def test_transfer_reach_limit(self):
        """Rejects a pin that needs more body movement than the preset allows."""
        feet = [(0, 0, min(12, max(0, index - 5))) for index in range(25)]
        hips = [(0, 89.5, point[2]) for point in feet]
        event = dict(toe_anchor=105, toe_off=119, landing_frame=114)
        targets, offsets = support_solvers.toe_transfer(feet, feet, hips, 100, event, 1, 90, 30)
        self.assertEqual(feet[5], targets[14])
        self.assertLess(offsets[14][1], 0)
        self.assertEqual(([], []), support_solvers.toe_transfer(feet, feet, hips, 100, event, 1, 90, 30, 0.0))

    def test_marker_offset_and_z_up(self):
        """Preserves Z height while pinning a rotating toe."""
        ankles = [(0, 0, 8), (1, 2, 9)]
        toes = [(0, 12, 0), (3, 13, 1)]
        targets = support_solvers.marker_targets(ankles, toes, 1, {"pin_at": "start"}, "z")
        self.assertEqual((-2, 1, 9), targets[1])

    def test_override_only_allows_confident_contacts(self):
        """Checks both score and status exclusions and the low-score guard."""
        report = evaluate(drift_clip())
        report.update(score=99, status="passed")
        settings = policy.resolve_policy({"repair_high_confidence": True, "skip_below": 20})
        allowed, reason, scoped = policy.scope_report(report, settings)
        self.assertTrue(allowed, reason)
        self.assertTrue(scoped["confidence_only"])
        report.update(score=10, status="failed")
        self.assertFalse(policy.scope_report(report, settings)[0])
        report.update(score=99, status="passed")
        entry = contact_quality.entries_by_key(report)["planted_foot_drift"]
        entry["contact_events"][0]["confidence"] = 0.5
        self.assertFalse(policy.scope_report(report, settings)[0])

    def test_local_acceptance_and_regression(self):
        """Requires measured improvement and rejects an introduced boundary problem."""
        before = evaluate(drift_clip())
        after = evaluate(build_clip())
        entry = contact_quality.entries_by_key(before)["planted_foot_drift"]
        steps = planner.build_steps(entry, "foot_lock", report=before)
        hybrid = policy.resolve_policy({"acceptance_mode": "hybrid"})
        self.assertTrue(policy.judge_result(before, after, hybrid, 100, steps)[0])
        self.assertFalse(policy.judge_result(before, before, hybrid, 0, steps)[0])
        broken = copy.deepcopy(after)
        contact_quality.entries_by_key(broken)["loss_of_support"]["spans"] = [[130, 132]]
        self.assertFalse(policy.judge_result(before, broken, hybrid, 0, steps)[0])
        self.assertFalse(policy.judge_result(before, after, policy.resolve_policy({}), 100, steps)[0])

    def test_followup_cannot_break_kept_contact(self):
        """Rejects a later edit even if its own incremental score passes."""
        before = evaluate(drift_clip())
        fixed = evaluate(build_clip())
        entry = contact_quality.entries_by_key(before)["planted_foot_drift"]
        steps = planner.build_steps(entry, "foot_lock", report=before)
        hybrid = policy.resolve_policy({"acceptance_mode": "hybrid"})
        loop = auto_repair.AutoRepair(before, Mock(), Mock(), Mock(), hybrid)
        loop.keep_candidate("contact", steps, fixed)
        broken = copy.deepcopy(fixed)
        frame = steps[0]["frames"][0]
        contact_quality.entries_by_key(broken)["loss_of_support"]["spans"] = [[frame, frame]]
        proposal = [{"check": "jitter", "frames": [frame, frame]}]
        self.assertTrue(policy.judge_result(fixed, broken, hybrid, 0, proposal)[0])
        accepted, reason = loop.judge_candidate(broken, proposal, 0)
        self.assertFalse(accepted)
        self.assertIn("new loss_of_support", reason)

    def test_compact_report_preserves_scope(self):
        """Keeps advisory contact metadata in the batch and scene report paths."""
        report = evaluate(drift_clip(), advisory=True)
        for compact in (batch_summary.build_batch_entry(report, "idle.ma"),
                        json.loads(scene_io.build_report_payload(report))):
            entry = next(check for check in compact["checks"] if check["key"] == "planted_foot_drift")
            self.assertTrue(entry["report_only"])
            self.assertEqual("left", entry["contact_events"][0]["side"])
            self.assertEqual([], planner.build_steps(entry, "foot_lock", report=compact))

    def test_manifest_and_unresolved_contacts(self):
        """Preserves the event in saved repairs and records remaining drift for review."""
        report = evaluate(drift_clip())
        entry = contact_quality.entries_by_key(report)["planted_foot_drift"]
        step = planner.build_steps(entry, "foot_lock", report=report)[0]
        self.assertEqual([], manifest.validate_step(step, "", 1))
        record = repair_summary.build_file_record({"report": report}, "idle.ma", "unpatched")
        self.assertEqual("left", record["remaining_contacts"][0]["side"])
        step["contact"]["anchor_frame"] = 0
        self.assertTrue(manifest.validate_step(step, "", 1))

    def test_cleanup_guards_protected_contact(self):
        """Rejects a filter that shifts an already repaired marker below the reporting threshold."""
        report = evaluate(drift_clip())
        entry = contact_quality.entries_by_key(report)["planted_foot_drift"]
        steps = planner.build_steps(entry, "foot_lock", report=report)
        fixed = evaluate(build_clip())
        candidate = copy.deepcopy(fixed)
        candidate["contact_metrics"]["left_toe"][35] = (10, 1, 14.5)
        settings = policy.resolve_policy({"acceptance_mode": "hybrid"})
        accepted, reason = cleanup.judge_cleanup(fixed, candidate, {"max_drop": 1}, settings, steps)
        self.assertFalse(accepted)
        self.assertIn("degraded", reason)

    def test_legacy_recipe_and_new_registry(self):
        """Preserves old span planning and verifies the new fix definitions."""
        entry = {"key": "foot_slide", "spans": [[25, 27]]}
        steps = planner.build_steps(entry, "foot_lock", report={"fps": 30})
        self.assertEqual([19, 33], steps[0]["frames"])
        self.assertEqual({}, steps[0]["params"])
        for key in ("support_lock", "weight_transfer", "pelvis_stabilize"):
            self.assertTrue(callable(registry.get_fix(key).function))
