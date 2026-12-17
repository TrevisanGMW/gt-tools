"""Twist solvers (flipped stretches, noisy roll), uncapped repair spans, and unclamped check merit (pure)."""

import math
import random
import unittest

from gt.core.motion_eval import math_utils
from gt.core.motion_eval.repairs import auto_repair
from gt.core.motion_eval.repairs import planner
from gt.core.motion_eval.repairs import policy as policy_module
from gt.core.motion_eval.repairs import registry
from gt.core.motion_eval.repairs import rotation_twist

BONE_AXIS = (1.0, 0.0, 0.0)


def build_swing_rows(index):
    """Builds a gentle swing (around Z) that changes slowly over frames.

    Args:
        index (int): Frame index.

    Returns:
        list: Rotation rows.
    """
    return rotation_twist.build_roll_rows((0.0, 0.0, 1.0), 10.0 * math.sin(index * 0.05))


def build_rolled_series(rolls):
    """Builds local rotations with a slow swing and the given roll around the bone per frame.

    Args:
        rolls (list): Roll per frame in degrees.

    Returns:
        list: Rotation rows per frame.
    """
    return [rotation_twist.apply_roll(build_swing_rows(index), BONE_AXIS, roll) for index, roll in enumerate(rolls)]


def measure_rolls(rows_list):
    """Measures the roll of each frame.

    Args:
        rows_list (list): Rotation rows per frame.

    Returns:
        list: Degrees per frame.
    """
    return [rotation_twist.get_twist_angle(rows, BONE_AXIS) for rows in rows_list]


def apply_changes(rolls, changes):
    """Adds planned roll changes to a roll series.

    Args:
        rolls (list): Degrees per frame.
        changes (dict): Frame index to degrees added.

    Returns:
        list: New rolls, wrapped to -180..180.
    """
    return [math_utils.wrap_degrees(roll + changes.get(index, 0.0)) for index, roll in enumerate(rolls)]


def get_largest_step(rolls):
    """Measures the largest roll change between neighboring frames.

    Args:
        rolls (list): Degrees per frame.

    Returns:
        float: Degrees.
    """
    return max(abs(math_utils.wrap_degrees(rolls[index] - rolls[index - 1])) for index in range(1, len(rolls)))


class TestTwistMath(unittest.TestCase):
    def test_roll_is_measured_apart_from_swing(self):
        rows = rotation_twist.apply_roll(build_swing_rows(20), BONE_AXIS, 70.0)
        self.assertAlmostEqual(70.0, rotation_twist.get_twist_angle(rows, BONE_AXIS), places=6)

    def test_apply_roll_adds_to_the_measured_roll(self):
        rows = rotation_twist.apply_roll(build_swing_rows(5), BONE_AXIS, 30.0)
        rolled = rotation_twist.apply_roll(rows, BONE_AXIS, -100.0)
        self.assertAlmostEqual(-70.0, rotation_twist.get_twist_angle(rolled, BONE_AXIS), places=6)

    def test_circular_median_crosses_180(self):
        self.assertAlmostEqual(178.0, abs(rotation_twist.get_circular_median([175, 179, -178, -176, 177])), delta=2.0)

    def test_unwrap_ignores_one_bad_frame(self):
        values = [170.0, 175.0, -178.0, 0.0, -172.0, -170.0]
        self.assertEqual([170.0, 175.0, 182.0, 0.0, 188.0, 190.0], rotation_twist.unwrap_degrees(values))


class TestRollAlignment(unittest.TestCase):
    def test_flip_from_the_first_frame_is_aligned(self):
        rolls = [180.0 + 3.0 * math.sin(index * 0.2) for index in range(40)]
        rolls += [3.0 * math.sin(index * 0.2) for index in range(40, 120)]
        rolls = [math_utils.wrap_degrees(roll) for roll in rolls]
        changes, notes = rotation_twist.plan_roll_alignment(rolls, 0, 30)
        self.assertEqual(["aligned 0-39"], notes)
        fixed = apply_changes(rolls, changes)
        self.assertLess(max(abs(roll) for roll in fixed), 10.0)
        self.assertLess(get_largest_step(fixed), 5.0)

    def test_only_stretches_touching_the_span_are_aligned(self):
        rolls = [0.0] * 20 + [180.0] * 10 + [0.0] * 40 + [180.0] * 10 + [0.0] * 20
        _changes, notes = rotation_twist.plan_roll_alignment(rolls, 65, 75)
        self.assertEqual(["aligned 70-79"], notes)

    def test_nothing_flipped_changes_nothing(self):
        rolls = [20.0 * math.sin(index * 0.1) for index in range(80)]
        self.assertEqual(({}, []), rotation_twist.plan_roll_alignment(rolls, 0, 79))

    def test_alignment_through_rotation_rows(self):
        rolls = [175.0] * 30 + [2.0] * 70
        rows_list = build_rolled_series(rolls)
        changes, _notes = rotation_twist.plan_roll_alignment(measure_rolls(rows_list), 0, 10)
        fixed = [rotation_twist.apply_roll(rows, BONE_AXIS, changes.get(index, 0.0))
                 for index, rows in enumerate(rows_list)]
        self.assertLess(max(abs(roll - 2.0) for roll in measure_rolls(fixed)), 1.0)


class TestRollSmoothing(unittest.TestCase):
    def test_noisy_roll_is_calmed(self):
        generator = random.Random(4)
        rolls = [10.0 * math.sin(index * 0.05) for index in range(120)]
        for index in range(40, 80):
            if generator.random() < 0.4:
                rolls[index] = math_utils.wrap_degrees(rolls[index] + generator.choice((-1, 1)) * 60.0)
        changes, notes = rotation_twist.plan_roll_smoothing(rolls, 40, 79)
        self.assertEqual(["smoothed 34-85"], notes)
        fixed = apply_changes(rolls, changes)
        self.assertGreater(get_largest_step(rolls), 50.0)
        # 40% of the frames are 60 degree flips; what is left stays far under a 48 degree per frame limit.
        self.assertLess(get_largest_step(fixed), 30.0)

    def test_frames_outside_the_window_are_kept(self):
        rolls = [0.0] * 30 + [90.0] + [0.0] * 30
        changes, _notes = rotation_twist.plan_roll_smoothing(rolls, 30, 30, margin=4)
        self.assertTrue(all(26 <= index <= 34 for index in changes))

    def test_flip_and_back_never_spins_a_full_turn(self):
        rolls = [170.0] * 20 + [-170.0, 175.0, -178.0] * 5 + [172.0] * 20
        changes, _notes = rotation_twist.plan_roll_smoothing(rolls, 20, 34)
        self.assertLess(get_largest_step(apply_changes(rolls, changes)), 20.0)


class TestTwistRepairWiring(unittest.TestCase):
    def test_twist_rebuild_is_registered_on_twist_ladders(self):
        self.assertEqual("twist_rebuild/default", registry.get_ladder("forearm_twist")[0]["key"])
        self.assertIn("twist_rebuild/smooth", [rung["key"] for rung in registry.get_ladder("twist_flip")])
        self.assertIn("twist_rebuild/smooth", [rung["key"] for rung in registry.get_ladder("rotation_pops")])
        self.assertEqual("nodes", planner.get_node_mode("twist_rebuild"))

    def test_steps_cover_spans_past_the_report_cap(self):
        spans = [[index * 10, index * 10 + 1] for index in range(25)]
        entry = {"key": "twist_flip", "status": "failed", "spans": spans[:20], "more_spans": spans[20:],
                 "offenders": [{"name": "left forearm", "frames": 50}]}
        steps = planner.build_steps(entry, "twist_rebuild", "smooth", report={"roles": {}})
        self.assertEqual(25, len(steps))

    def test_span_retries_are_grouped(self):
        groups = auto_repair.group_steps(list(range(45)), 20)
        self.assertEqual(15, len(groups))
        self.assertEqual(list(range(45)), [step for group in groups for step in group])
        self.assertEqual([[0], [1]], auto_repair.group_steps([0, 1], 20))

    def test_merit_uses_unclamped_check_scores(self):
        report = {"score": 0, "checks": [
            {"key": "rotation_pops", "score": 0, "raw_score": -300.0, "weight": 1.0, "status": "failed"},
            {"key": "jitter", "score": 90, "weight": 0.5, "status": "passed"}]}
        self.assertEqual(-305.0, policy_module.get_report_merit(report))
        report["checks"][0]["raw_score"] = -250.0
        self.assertEqual(-255.0, policy_module.get_report_merit(report))


if __name__ == "__main__":
    unittest.main()
