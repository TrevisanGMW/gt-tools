"""Rotation step solvers: flipped segments, eased steps, and spans with multi-frame snaps (pure)."""

import math
import unittest

from gt.core.motion_eval.repairs import profiles as profiles_module
from gt.core.motion_eval.repairs import registry
from gt.core.motion_eval.repairs import rotation_steps
from gt.core.motion_eval.repairs import transform_math


def build_twist_rows(angle):
    """Builds the rows of a rotation about the X axis.

    Args:
        angle (float): Angle in degrees.

    Returns:
        list: Three rows.
    """
    radians = math.radians(angle)
    cosine, sine = math.cos(radians), math.sin(radians)
    return [[1.0, 0.0, 0.0], [0.0, cosine, sine], [0.0, -sine, cosine]]


def build_series(offsets, frame_count=60, speed=0.5):
    """Builds a slow twist with extra offsets on some frames.

    Args:
        offsets (dict): Frame index to extra angle in degrees.
        frame_count (int, optional): Frames.
        speed (float, optional): Degrees per frame of the underlying motion.

    Returns:
        list: Rotation rows per frame.
    """
    return [build_twist_rows(index * speed + offsets.get(index, 0.0)) for index in range(frame_count)]


def apply_corrections(rows_list, corrections):
    """Applies corrections (``new = correction * rows``).

    Args:
        rows_list (list): Rotation rows per frame.
        corrections (dict): Frame index to correction rows.

    Returns:
        list: Corrected rows.
    """
    return [transform_math.multiply_rows(corrections[index], rows) if index in corrections else rows
            for index, rows in enumerate(rows_list)]


def get_largest_step(rows_list):
    """Gets the largest frame-to-frame rotation.

    Args:
        rows_list (list): Rotation rows per frame.

    Returns:
        float: Degrees.
    """
    return max(rotation_steps.get_step_angles(rows_list))


class TestRotationSteps(unittest.TestCase):
    def test_flipped_segment_is_removed(self):
        rows_list = build_series(dict((index, 70.0) for index in range(20, 40)))
        corrections, notes = rotation_steps.plan_step_corrections(rows_list, [20])
        self.assertEqual(["segment 20-39"], notes)
        fixed = apply_corrections(rows_list, corrections)
        self.assertLess(get_largest_step(fixed), 1.0)
        self.assertAlmostEqual(0.0, rotation_steps.get_rows_angle(
            transform_math.multiply_rows(fixed[30], rotation_steps.transpose_rows(build_twist_rows(15.0)))), 1)

    def test_step_that_never_returns_is_eased(self):
        rows_list = build_series(dict((index, 60.0) for index in range(30, 60)))
        corrections, notes = rotation_steps.plan_step_corrections(rows_list, [30], ease_frames=4)
        self.assertEqual(["eased 30"], notes)
        self.assertLess(get_largest_step(apply_corrections(rows_list, corrections)), 60.0 / 9 + 1.0)
        corrections, notes = rotation_steps.plan_step_corrections(rows_list, [30], ease_unpaired=False)
        self.assertEqual(({}, []), (corrections, notes))

    def test_span_with_snaps_over_two_frames(self):
        offsets = {20: 80.0, 40: 90.0}
        offsets.update(dict((index, 170.0) for index in range(21, 40)))
        rows_list = build_series(offsets)
        self.assertEqual((20, 21), rotation_steps.find_transition(
            rotation_steps.find_step_events(rotation_steps.get_step_angles(rows_list), 20.0, 5.0), 21, 3))
        corrections, notes = rotation_steps.plan_span_corrections(rows_list, 21, 39)
        self.assertEqual(["span 21-39"], notes)
        self.assertLess(get_largest_step(apply_corrections(rows_list, corrections)), 1.0)

    def test_span_reaching_the_clip_end_uses_the_opening_snap(self):
        offsets = dict((index, 120.0) for index in range(45, 60))
        rows_list = build_series(offsets)
        corrections, notes = rotation_steps.plan_span_corrections(rows_list, 45, 59)
        self.assertEqual(["span 45-59"], notes)
        self.assertLess(get_largest_step(apply_corrections(rows_list, corrections)), 1.0)

    def test_span_without_snaps_is_left_alone(self):
        self.assertEqual(({}, []), rotation_steps.plan_span_corrections(build_series({}), 10, 30))


class TestStepRestoreRegistry(unittest.TestCase):
    def test_step_restore_leads_the_rotation_ladders(self):
        self.assertEqual("step_restore/default", registry.get_ladder("rotation_pops")[0]["key"])
        self.assertIn("step_restore/span", [rung["key"] for rung in registry.get_ladder("forearm_twist")])
        self.assertIn("step_restore", [rung["fix"] for rung in registry.get_ladder("twist_flip")])

    def test_builtin_profiles_resolve(self):
        keys = [key for key, _, _ in profiles_module.list_profiles()]
        self.assertEqual(len(keys), len(profiles_module.resolve_chain(keys)))
        for key in keys:
            policy = profiles_module.build_profile_policy({}, profiles_module.resolve_profile(key))
            self.assertIn(policy["strategy"], ("one_at_a_time", "staged", "all_at_once"))


if __name__ == "__main__":
    unittest.main()
