import unittest

from gt.core.motion_eval import checks_general
from gt.core.motion_eval.repairs import planner
from gt.core.motion_eval.repairs import solvers


def build_path(steps):
    """Builds positions along X from per-frame steps.

    Args:
        steps (list): Step length per frame.

    Returns:
        list: Positions.
    """
    positions = [(0.0, 0.0, 0.0)]
    for step in steps:
        positions.append((positions[-1][0] + step, 0.0, 0.0))
    return positions


class TestMotionHitches(unittest.TestCase):
    def test_lift_off_teleport_is_found(self):
        positions = build_path([0.1, 0.2, 0.5, 12.3, 4.1, 4.3, 4.2, 4.0])
        hitches, extras = checks_general.find_hitches(positions, 4.5, 2.0)
        self.assertEqual({4}, hitches)
        self.assertAlmostEqual(8.2, extras[4], places=6)

    def test_fast_even_motion_is_not_a_hitch(self):
        positions = build_path([40.0, 41.0, 51.0, 36.0, 40.0, 42.0])
        self.assertEqual(set(), checks_general.find_hitches(positions, 4.5, 2.0)[0])

    def test_small_uneven_step_is_not_a_hitch(self):
        positions = build_path([0.1, 0.1, 0.9, 0.1, 0.1])
        self.assertEqual(set(), checks_general.find_hitches(positions, 4.5, 2.0)[0])

    def test_hitch_repair_covers_the_limb_above(self):
        roles = {"left_up_leg": "|a", "left_leg": "|b", "left_foot": "|c", "left_toe": "|d"}
        entry = {"key": "motion_hitches", "status": "warning", "spans": [[606, 606]],
                 "offenders": [{"name": "foot_l (left_foot)", "frames": 1}]}
        self.assertEqual(["left_up_leg", "left_leg", "left_foot"], planner.get_entry_nodes(entry, roles))
        self.assertEqual("span_bridge/both", planner.get_repair_options(entry, {"roles": roles})[0]["key"])


class TestContactSettleWeights(unittest.TestCase):
    def test_hold_eases_off_into_up_frames(self):
        weights = solvers.build_hold_weights([True, True, False, False, False, False], 3)
        self.assertEqual((1.0, 1), weights[1])
        self.assertEqual(1, weights[2][1])
        values = [weight for weight, _anchor in weights[2:]]
        self.assertEqual(sorted(values, reverse=True), values)
        self.assertEqual((0.0, None), weights[5])

    def test_edge_weights_ease_inside_the_span(self):
        weights = solvers.build_edge_weights(10, 3, True, False)
        self.assertLess(weights[0], weights[1])
        self.assertLess(weights[2], 1.0)
        self.assertEqual([1.0] * 7, weights[3:])


if __name__ == "__main__":
    unittest.main()
