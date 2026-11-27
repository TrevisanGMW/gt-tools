import unittest
import math

from gt.core.motion_eval import math_utils
from gt.core.motion_eval.repairs import lock_shaping


class TestReachRelease(unittest.TestCase):
    def test_cap_is_full_when_target_is_reachable(self):
        self.assertEqual(1.0, lock_shaping.get_reach_cap((0.0, 0.0, 0.0), (0.0, -80.0, 0.0),
                                                         (10.0, -80.0, 0.0), 95.0))

    def test_cap_stops_at_the_reach(self):
        hip, ankle, target = (0.0, 0.0, 0.0), (0.0, -80.0, 0.0), (60.0, -80.0, 0.0)
        cap = lock_shaping.get_reach_cap(hip, ankle, target, 90.0)
        self.assertAlmostEqual(90.0, math_utils.distance(hip, math_utils.lerp(ankle, target, cap)), places=3)

    def test_original_reach_is_always_allowed(self):
        self.assertEqual(0.0, lock_shaping.get_reach_cap((0.0, 0.0, 0.0), (0.0, -99.0, 0.0),
                                                         (30.0, -99.0, 0.0), 90.0))

    def test_anticipation_eases_out_before_the_limit(self):
        caps = [1.0] * 10 + [0.2] + [1.0] * 10
        envelope = lock_shaping.anticipate_caps(caps, 4)
        self.assertEqual(0.2, envelope[10])
        self.assertEqual(1.0, envelope[5])
        self.assertEqual(1.0, envelope[15])
        before = envelope[6:11]
        self.assertEqual(sorted(before, reverse=True), before)
        self.assertLess(envelope[9], 1.0)

    def test_envelope_lowers_weights(self):
        weights, changed = lock_shaping.apply_envelope([0.0, 0.5, 1.0, 1.0], [1.0, 1.0, 0.4, 1.0])
        self.assertEqual([0.0, 0.5, 0.4, 1.0], weights)
        self.assertEqual(1, changed)


class TestStepLift(unittest.TestCase):
    def build(self, travel, frame_count):
        """Builds an entry ramp that carries the foot along X.

        Args:
            travel (float): Ground travel of the ramp.
            frame_count (int): Ramp frames.

        Returns:
            tuple: (targets, weights).
        """
        weights = [0.0] + [lock_shaping.smoothstep(index / float(frame_count + 1))
                           for index in range(1, frame_count + 1)] + [1.0, 1.0]
        targets = [(travel * weight, 0.0, 0.0) for weight in weights]
        return targets, weights

    def test_transition_runs(self):
        self.assertEqual([(1, 2), (5, 5)], lock_shaping.find_transition_runs([0.0, 0.3, 0.8, 1.0, 1.0, 0.5, 0.0]))

    def test_long_transition_lifts_in_an_arc(self):
        targets, weights = self.build(20.0, 10)
        lifts, steps = lock_shaping.build_step_lift(targets, weights, 1, 80.0, 8)
        self.assertEqual(1, len(steps))
        self.assertAlmostEqual(6.0, steps[0]["height"], places=4)
        self.assertEqual(0.0, lifts[0])
        self.assertAlmostEqual(0.0, lifts[11], places=6)
        self.assertAlmostEqual(6.0, max(lifts), delta=0.3)

    def test_lift_is_capped(self):
        targets, weights = self.build(60.0, 10)
        steps = lock_shaping.build_step_lift(targets, weights, 1, 80.0, 8)[1]
        self.assertAlmostEqual(6.4, steps[0]["height"], places=4)

    def test_short_or_small_transitions_slide(self):
        targets, weights = self.build(20.0, 4)
        self.assertEqual([], lock_shaping.build_step_lift(targets, weights, 1, 80.0, 8)[1])
        targets, weights = self.build(2.0, 10)
        self.assertEqual([], lock_shaping.build_step_lift(targets, weights, 1, 80.0, 8)[1])


class TestFootLockRelease(unittest.TestCase):
    def run_lock(self, params):
        """Locks a near-straight leg whose hips swing forward and back.

        Args:
            params (dict): Extra foot-lock parameters.

        Returns:
            tuple: (lock record, largest foot acceleration).
        """
        from gt.core.motion_eval.repairs import registry
        from gt.core.motion_eval.repairs.scene import RepairScene
        from gt.tests.test_core import test_motion_eval_repairs as fixture

        host = fixture.build_leg_host(hips_step=0.0)
        host.local_frames[fixture.HIPS] = [
            fixture.translation_matrix((0.0, 95.0, 9.0 * math.sin(math.pi * frame / 29.0))) for frame in range(30)]
        host.local_frames[fixture.LEFT_KNEE] = [fixture.translation_matrix((0.0, -37.0, 8.0))] * 30
        host.local_frames[fixture.LEFT_FOOT] = [fixture.translation_matrix((0.0, -37.0, -8.0))] * 30
        scene = RepairScene(host=host, template=fixture.build_template())
        result = registry.get_fix("foot_lock").function(
            scene, (0, 29), [], dict(params, side="left", pin_at="start", step_lift=False))
        feet = [math_utils.matrix_position(matrix)
                for matrix in host.sample_world_matrices([fixture.LEFT_FOOT], 0, 29)[fixture.LEFT_FOOT]]
        acceleration = max(math_utils.length(math_utils.subtract(math_utils.add(feet[index - 1], feet[index + 1]),
                                                                 math_utils.scale(feet[index], 2.0)))
                           for index in range(1, 29))
        return result["locks"][0], acceleration

    def test_pin_eases_out_before_overstretching(self):
        clamped, clamped_acceleration = self.run_lock({"release_extension": 0})
        released, released_acceleration = self.run_lock({})
        self.assertGreater(clamped["limited_frames"], 0)
        self.assertEqual(0, released["limited_frames"])
        self.assertGreater(released["released_frames"], 0)
        self.assertLess(released_acceleration, clamped_acceleration * 0.85)


if __name__ == "__main__":
    unittest.main()
