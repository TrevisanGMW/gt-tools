"""Unit tests for the pure body, channel, ground, contact, and hinge solvers used by the repairs."""

import math
import unittest

from gt.core.motion_eval import math_utils
from gt.core.motion_eval.repairs import body_solvers
from gt.core.motion_eval.repairs import fixes_spans
from gt.core.motion_eval.repairs import solvers
from gt.tests.test_core.test_motion_eval_repairs import translation_matrix


def build_crossed_legs():
    """Builds two straight legs whose thighs and shins cross in front view.

    Returns:
        dict: "left"/"right" to {"hip", "knee", "ankle"} positions (Y up, Z forward).
    """
    return {"left": {"hip": (10.0, 90.0, 0.0), "knee": (-2.0, 50.0, 0.0), "ankle": (4.0, 10.0, 0.0)},
            "right": {"hip": (-10.0, 90.0, 0.0), "knee": (2.0, 50.0, 0.0), "ankle": (-4.0, 10.0, 0.0)}}


class TestBodySolvers(unittest.TestCase):
    def test_clamp_planar_speed_carries_the_removed_distance(self):
        positions = [(0.0, 5.0, 0.0), (1.0, 5.0, 0.0), (2.0, 5.0, 0.0), (12.0, 6.0, 0.0), (13.0, 6.0, 0.0)]
        result = body_solvers.clamp_planar_speed(positions, 3, 3, 1.0)
        self.assertEqual([0.0, 1.0, 2.0, 3.0, 4.0], [round(position[0], 6) for position in result])
        self.assertEqual([5.0, 5.0, 5.0, 6.0, 6.0], [position[1] for position in result])
        result = body_solvers.clamp_planar_speed(positions, 3, 3, 1.0, carry=False)
        self.assertEqual(13.0, result[4][0])

    def test_ballistic_heights_peak_at_the_apex(self):
        heights = body_solvers.build_ballistic_heights(0.0, 0.0, 31, 9.81, 30.0)
        apex = body_solvers.get_apex_height(31, 9.81, 30.0)
        self.assertAlmostEqual(9.81 / 8.0, apex)
        self.assertAlmostEqual(apex, heights[15])
        self.assertEqual((0.0, 0.0), (heights[0], heights[-1]))

    def test_bridge_channel_replaces_broken_frames(self):
        values = [(0.0, 0.0, 0.0), (float("nan"), 0.0, 0.0), (2.0, 2.0, 2.0)]
        self.assertEqual((1.0, 1.0, 1.0), body_solvers.bridge_channel(values, [1])[1])
        self.assertEqual([1], body_solvers.find_deviating_frames(values, (1.0, 1.0, 1.0), 5.0))
        self.assertEqual((1.0, 1.0, 1.0), body_solvers.get_rest_values(values))

    def test_restore_length_keeps_direction(self):
        self.assertEqual((0.0, 6.0, 8.0), body_solvers.restore_length((0.0, 3.0, 4.0), 10.0))
        self.assertEqual((0.0, 0.0, 0.0), body_solvers.restore_length((0.0, 0.0, 0.0), 10.0))

    def test_spike_ratio(self):
        values = [0.0, 1.0, 2.0, 3.0, 13.0, 14.0, 15.0]
        ratio, peak = body_solvers.get_spike_ratio(values, 4, 4, lambda first, second: abs(second - first))
        self.assertEqual((10.0, 10.0), (round(ratio, 6), peak))


class TestLegSpread(unittest.TestCase):
    def test_crossed_legs_turn_toward_their_own_side(self):
        legs = build_crossed_legs()
        forward = (0.0, 0.0, 1.0)
        turned, _ = body_solvers.turn_legs_outward(legs, "abduct", forward, math.radians(10.0))
        self.assertGreater(turned["left"]["knee"][0], legs["left"]["knee"][0])
        self.assertLess(turned["right"]["knee"][0], legs["right"]["knee"][0])

    def test_abduct_opens_crossed_legs(self):
        legs = build_crossed_legs()
        self.assertLess(body_solvers.get_leg_gap(legs), 1.0)
        angle, reached = body_solvers.find_leg_angle(legs, body_solvers.ALL_SEGMENT_PAIRS, 6.0, math.radians(35.0),
                                                     math.radians(1.0), "abduct", (0.0, 0.0, 1.0))
        self.assertEqual(True, reached)
        turned, _ = body_solvers.turn_legs_outward(legs, "abduct", (0.0, 0.0, 1.0), angle)
        self.assertGreaterEqual(body_solvers.get_leg_gap(turned), 6.0)

    def test_shin_gaps_count_as_thinner(self):
        legs = {"left": {"hip": (5.0, 90.0, 0.0), "knee": (20.0, 50.0, 0.0), "ankle": (4.0, 10.0, 0.0)},
                "right": {"hip": (-5.0, 90.0, 0.0), "knee": (-20.0, 50.0, 0.0), "ankle": (-4.0, 10.0, 0.0)}}
        self.assertAlmostEqual(8.0 / 0.8, body_solvers.get_leg_gap(legs, [("shin", "shin")]))
        self.assertAlmostEqual(8.0 / 0.8, body_solvers.get_leg_gap(legs))

    def test_spread_angles_never_undershoot(self):
        angles = body_solvers.spread_angles([0.0, 0.0, 1.0, 0.0, 0.0], 1)
        self.assertEqual(1.0, angles[2])
        self.assertGreater(angles[1], 0.0)


class TestGroundAndContactSolvers(unittest.TestCase):
    def test_envelope_ignores_foot_roll(self):
        heights = [10.0, 12.0, 10.0, 12.0, 10.0, 12.0, 10.0]
        rolling = solvers.build_ground_offsets(heights, 0.0, "lower", 0)
        self.assertEqual([-10.0, -12.0], rolling[:2])
        steady = solvers.build_ground_offsets(heights, 0.0, "lower", 0, envelope_radius=2)
        self.assertEqual([-10.0] * len(heights), steady)

    def test_contact_runs_drop_short_taps(self):
        weights = [1.0, 1.0, 1.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        states = solvers.choose_contact_states(weights, "auto", min_run=3)
        self.assertEqual([True] * 7 + [False] * 5, states)


class TestMirrorHinge(unittest.TestCase):
    def test_backward_knee_bends_forward_and_ankle_stays(self):
        upper = translation_matrix((0.0, 100.0, 0.0))
        hinge = translation_matrix((0.0, 50.0, -10.0))
        end = translation_matrix((0.0, 0.0, 0.0))
        new_upper, new_hinge = fixes_spans.mirror_hinge(upper, hinge, end)
        self.assertEqual([0.0, 50.0, 10.0], [round(value, 6) for value in math_utils.matrix_position(new_hinge)])
        self.assertEqual([0.0, 100.0, 0.0], [round(value, 6) for value in math_utils.matrix_position(new_upper)])


if __name__ == "__main__":
    unittest.main()
