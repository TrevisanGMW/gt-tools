"""Glitch cleanup: the rotation glitch solver, body groups, and the cleanup pass after the repairs (pure)."""

import math
import unittest

from gt.core.motion_eval import math_utils
from gt.core.motion_eval.repairs import auto_repair
from gt.core.motion_eval.repairs import fixes
from gt.core.motion_eval.repairs import cleanup as cleanup_module
from gt.core.motion_eval.repairs import planner
from gt.core.motion_eval.repairs import registry
from gt.core.motion_eval.repairs import fixes_wrist
from gt.core.motion_eval.repairs import rotation_filter
from gt.core.motion_eval.repairs import rotation_glitches
from gt.core.motion_eval.repairs.scene import RepairScene
from gt.tests.test_core import test_motion_eval_repairs as repair_tests

AXIS = (0.0, 0.0, 1.0)


def build_quaternions(angles):
    """Builds rotations about one axis.

    Args:
        angles (list): Degrees per frame.

    Returns:
        list: Quaternions.
    """
    quaternions = []
    for angle in angles:
        half = math.radians(angle) * 0.5
        quaternions.append((AXIS[0] * math.sin(half), AXIS[1] * math.sin(half), AXIS[2] * math.sin(half),
                            math.cos(half)))
    return quaternions


def get_angles(quaternions):
    """Reads the angle about the axis of each rotation.

    Args:
        quaternions (list): Quaternions.

    Returns:
        list: Degrees.
    """
    return [math.degrees(2.0 * math.atan2(quaternion[2], quaternion[3])) for quaternion in quaternions]


def build_smooth_motion(frame_count=120):
    """Builds a smooth swing (40 degrees, about a 2.5 second period).

    Args:
        frame_count (int, optional): Frames.

    Returns:
        list: Degrees per frame.
    """
    return [40.0 * math.sin(index * 0.08) for index in range(frame_count)]


def build_report(score, roles=None, checks=None):
    """Builds a report with weighted checks.

    Args:
        score (int): Overall score (also the single check's score).
        roles (dict, optional): Resolved roles.
        checks (list, optional): Check entries.

    Returns:
        dict: Report.
    """
    checks = checks if checks is not None else [{"key": "jitter", "score": score, "weight": 1.0,
                                                 "status": "passed"}]
    return {"score": score, "status": "passed", "roles": dict(roles or {}), "fps": 30.0, "frame_range": [0, 100],
            "checks": checks}


class FakeCleanupScene:
    """Scores a fake scene by which body parts the cleanup touched."""

    def __init__(self, score, part_changes, roles):
        """Initializes the scene.

        Args:
            score (int): Score before any cleanup.
            part_changes (dict): Role key (or "" for the whole body) to score change when cleaned.
            roles (dict): Resolved roles.
        """
        self.score = score
        self.part_changes = part_changes
        self.roles = roles
        self.applied = []

    def apply_steps(self, steps, label):
        """Records the cleaned roles.

        Args:
            steps (list): Steps.
            label (str): Label.

        Returns:
            dict: apply_entry-like summary with one rebuilt region note.
        """
        nodes = steps[0]["nodes"] or list(self.roles)
        self.applied.append((label, nodes))
        return {"steps": [{"status": "ok", "notes": ["hand: rebuilt 10-14"]}], "warnings": []}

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
        score = self.score
        for _, nodes in self.applied:
            score += sum(self.part_changes.get(node, 0) for node in nodes)
        return build_report(score, self.roles)


class TestGlitchSolver(unittest.TestCase):
    def test_smooth_motion_has_no_glitch(self):
        quaternions = build_quaternions(build_smooth_motion())
        self.assertEqual(0, rotation_glitches.count_glitch_frames(quaternions))
        self.assertEqual(({}, []), rotation_glitches.plan_glitch_cleanup(quaternions))

    def test_spike_is_rebuilt_on_the_curve(self):
        angles = build_smooth_motion()
        clean = list(angles)
        angles[50] += 35.0
        angles[52] -= 25.0
        changes, regions = rotation_glitches.plan_glitch_cleanup(build_quaternions(angles))
        self.assertEqual(1, len(regions))
        self.assertTrue(regions[0][0] <= 50 and regions[0][1] >= 52)
        fixed = list(angles)
        for index, angle in zip(sorted(changes), get_angles([changes[index] for index in sorted(changes)])):
            fixed[index] = angle
        self.assertLess(max(abs(fixed[index] - clean[index]) for index in range(120)), 1.5)

    def test_region_longer_than_the_limit_is_left_alone(self):
        angles = build_smooth_motion()
        for index in range(30, 80, 2):
            angles[index] += 30.0
        changes, regions = rotation_glitches.plan_glitch_cleanup(build_quaternions(angles), max_frames=20)
        self.assertEqual(({}, []), (changes, regions))

    def test_span_limits_the_scan(self):
        angles = build_smooth_motion()
        angles[20] += 40.0
        angles[90] += 40.0
        _changes, regions = rotation_glitches.plan_glitch_cleanup(build_quaternions(angles), span_start=60)
        self.assertEqual(1, len(regions))
        self.assertTrue(regions[0][0] <= 90 <= regions[0][1])

    def test_regions_merge_and_pad(self):
        self.assertEqual([(8, 22)], rotation_glitches.build_regions([10, 14, 20], 100, merge_frames=6, padding=2))
        self.assertEqual([(8, 12), (18, 22)], rotation_glitches.build_regions([10, 20], 100, merge_frames=3,
                                                                              padding=2))
        self.assertEqual([(8, 20)], rotation_glitches.build_regions([10, 18], 100, merge_frames=3, padding=2))
        self.assertEqual([(0, 3)], rotation_glitches.build_regions([1], 100, padding=2))

    def test_region_at_the_clip_start_holds_its_anchor(self):
        quaternions = build_quaternions([50.0, 10.0, 0.0, 1.0, 2.0])
        rebuilt = rotation_glitches.interpolate_region(quaternions, 0, 1)
        self.assertAlmostEqual(0.0, get_angles([rebuilt[0]])[0], places=6)

    def test_interpolation_keeps_constant_speed(self):
        angles = [index * 4.0 for index in range(20)]
        rebuilt = rotation_glitches.interpolate_region(build_quaternions(angles), 8, 11)
        for index in range(8, 12):
            self.assertAlmostEqual(index * 4.0, get_angles([rebuilt[index]])[0], places=4)


class TestRotationFilter(unittest.TestCase):
    def test_vectors_lose_the_shake_but_keep_the_motion(self):
        clean = [(math.sin(index * 0.1) * 10.0, 0.0, 0.0) for index in range(120)]
        noisy = [(value[0] + (0.3 if index % 2 else -0.3), 0.0, 0.0) for index, value in enumerate(clean)]
        filtered = rotation_filter.filter_vectors(noisy, 8.0, 30.0)
        self.assertLess(max(abs(filtered[index][0] - clean[index][0]) for index in range(10, 110)), 0.1)

    def test_filter_has_no_delay(self):
        clean = [(math.sin(index * 0.1) * 10.0, 0.0, 0.0) for index in range(120)]
        filtered = rotation_filter.filter_vectors(clean, 6.0, 30.0)
        self.assertLess(max(abs(filtered[index][0] - clean[index][0]) for index in range(120)), 0.2)

    def test_quaternions_lose_the_shake(self):
        angles = build_smooth_motion()
        noisy = [angle + (2.0 if index % 2 else -2.0) for index, angle in enumerate(angles)]
        filtered = get_angles(rotation_filter.filter_quaternions(build_quaternions(noisy), 8.0, 30.0))
        self.assertLess(max(abs(filtered[index] - angles[index]) for index in range(10, 110)), 0.5)

    def test_blend_weights_ramp(self):
        weights = rotation_filter.get_blend_weights(20, 5, 14, 3)
        self.assertEqual(1.0, weights[10])
        self.assertLess(weights[5], weights[6])
        self.assertNotIn(3, weights)
        self.assertNotIn(19, weights)
        self.assertEqual(1.0, rotation_filter.get_blend_weights(20, -4, 19, 3)[0])


def build_x_rotation(angle, position):
    """Builds a local matrix rotated about X.

    Args:
        angle (float): Degrees.
        position (tuple): Translation.

    Returns:
        list: Sixteen values.
    """
    half = math.radians(angle) * 0.5
    return math_utils.compose_matrix(position, (math.sin(half), 0.0, 0.0, math.cos(half)))


class TestNoiseFilterFix(unittest.TestCase):
    def build_leg(self, noisy):
        """Builds a leg; when noisy, the thigh shakes and the knee cancels the shake of its own bone.

        Args:
            noisy (bool): Add the shake.

        Returns:
            FakeKeyHost: Host.
        """
        host = repair_tests.build_leg_host(hips_step=0.0)
        smooth = [20.0 * math.sin(frame * 0.2) for frame in range(repair_tests.FRAME_COUNT)]
        noise = [(6.0 if frame % 2 else -6.0) if noisy else 0.0 for frame in range(repair_tests.FRAME_COUNT)]
        host.local_frames[repair_tests.LEFT_THIGH] = [build_x_rotation(angle + shake, (10.0, -5.0, 0.0))
                                                      for angle, shake in zip(smooth, noise)]
        host.local_frames[repair_tests.LEFT_KNEE] = [build_x_rotation(-shake, (0.0, -40.0, 8.0)) for shake in noise]
        return host

    def test_world_filter_smooths_the_chain(self):
        last = repair_tests.FRAME_COUNT - 1
        clean = self.build_leg(False).sample_world_matrices([repair_tests.LEFT_FOOT], 0, last)[repair_tests.LEFT_FOOT]
        host = self.build_leg(True)
        scene = RepairScene(host=host, template=repair_tests.build_template())
        nodes = [repair_tests.LEFT_THIGH, repair_tests.LEFT_KNEE]
        fixes.noise_filter(scene, (0, last), nodes, {"cutoff": 6.0})
        after = host.sample_world_matrices([repair_tests.LEFT_FOOT], 0, last)[repair_tests.LEFT_FOOT]
        for frame in range(5, last - 4):
            self.assertLess(math_utils.distance(math_utils.matrix_position(clean[frame]),
                                                math_utils.matrix_position(after[frame])), 1.0)

    def test_unknown_space_is_an_error(self):
        host = self.build_leg(True)
        scene = RepairScene(host=host, template=repair_tests.build_template())
        with self.assertRaises(ValueError):
            fixes.noise_filter(scene, (0, 10), [repair_tests.LEFT_KNEE], {"space": "screen"})


class TestCleanupPass(unittest.TestCase):
    roles = {"left_hand": "|hand_l", "right_hand": "|hand_r", "left_foot": "|foot_l", "hips": "|hips"}

    def test_body_groups(self):
        groups = dict(cleanup_module.get_body_groups(self.roles))
        self.assertEqual({"body": ["hips"], "left arm": ["left_hand"], "right arm": ["right_hand"],
                          "left leg": ["left_foot"]}, groups)
        self.assertEqual([("whole body", [])], cleanup_module.get_body_groups({}))

    def test_options(self):
        self.assertIsNone(cleanup_module.normalize_cleanup(None))
        self.assertEqual({"preset": "strong", "params": {}, "filter_params": {}, "max_drop": 1.0,
                          "repair_drops": True}, cleanup_module.normalize_cleanup("strong"))
        with self.assertRaises(ValueError):
            cleanup_module.normalize_cleanup("wild")

    def test_retry_only_unaffected_glitch_ranges(self):
        """Keeps safe arm spans while excluding a hitch introduced by the full edit."""
        scene = FakeCleanupScene(95, {}, self.roles)
        original = build_report(95, self.roles, [{"key": "motion_hitches", "score": 95, "spans": [[5, 6]]}])

        def evaluate():
            """Builds a localized regression only when the entire arm was touched.

            Returns:
                dict: Evaluation for the current undo stack.
            """
            if any("left_hand" in nodes and not label.endswith("_partial") for label, nodes in scene.applied):
                return build_report(95, self.roles, [{"key": "motion_hitches", "score": 95,
                                                      "spans": [[5, 6]], "more_spans": [[50, 52]]}])
            return original

        result = auto_repair.run_cleanup_only(original, evaluate, scene.apply_steps, scene.revert,
                                              policy={"acceptance_mode": "hybrid"}, cleanup="default")
        spans = [step["frames"] for step in result["steps"] if "left_hand" in step["nodes"]]
        self.assertEqual([[0, 39], [63, 100]], spans)

    def test_whole_body_cleanup_is_kept(self):
        scene = FakeCleanupScene(96, {}, self.roles)
        result = auto_repair.run_cleanup_only(scene.evaluate(), scene.evaluate, scene.apply_steps, scene.revert, {},
                                              "default")
        self.assertEqual(auto_repair.STATUS_ACCEPTED, result["status"])
        self.assertEqual(["motion_eval_repair_cleanup"], [label for label, _ in scene.applied])
        self.assertEqual("cleanup", result["profiles"][-1]["name"])
        self.assertEqual("glitch_cleanup", result["steps"][0]["fix"])

    def test_rejected_whole_body_keeps_the_parts_that_hold(self):
        scene = FakeCleanupScene(96, {"left_foot": -5}, self.roles)
        result = auto_repair.run_cleanup_only(scene.evaluate(), scene.evaluate, scene.apply_steps, scene.revert, {},
                                              "default")
        kept_nodes = sorted(node for _, nodes in scene.applied for node in nodes)
        self.assertEqual(["hips", "left_hand", "right_hand"], kept_nodes)
        self.assertEqual(96, result["final"]["score"])
        statuses = [attempt["status"] for attempt in result["attempts"]]
        self.assertEqual(["rejected", "accepted", "accepted", "accepted", "rejected"], statuses)

    def test_run_profiles_cleans_after_the_rounds(self):
        scene = FakeCleanupScene(100, {}, self.roles)
        result = auto_repair.run_profiles(scene.evaluate(), scene.evaluate, scene.apply_steps, scene.revert, {},
                                          cleanup={"preset": "strong"})
        self.assertEqual(["default", "cleanup"], [record["name"] for record in result["profiles"]])
        self.assertTrue(result["changed"])
        self.assertEqual("strong", result["steps"][0]["preset"])
        self.assertEqual(["glitch_cleanup", "noise_filter"], [step["fix"] for step in result["steps"]])
        self.assertEqual(["motion_eval_repair_cleanup", "motion_eval_repair_filter"],
                         [label for label, _ in scene.applied])

    def test_preset_stages(self):
        stages = cleanup_module.get_stages(cleanup_module.normalize_cleanup({"preset": "max",
                                                                             "filter_params": {"cutoff": 5.0}}))
        self.assertEqual([("glitch_cleanup", "strong"), ("noise_filter", "strong")],
                         [(stage["fix"], stage["preset"]) for stage in stages])
        self.assertEqual({"cutoff": 5.0}, stages[1]["params"])
        default = cleanup_module.get_stages(cleanup_module.normalize_cleanup("default"))
        self.assertEqual(["glitch_cleanup"], [stage["fix"] for stage in default])

    def test_rejected_filter_keeps_the_glitch_stage(self):
        scene = FakeCleanupScene(96, {}, self.roles)
        apply_steps = scene.apply_steps

        def apply_and_hurt(steps, label):
            """Applies steps; the filter costs the left foot score.

            Args:
                steps (list): Steps.
                label (str): Label.

            Returns:
                dict: Summary.
            """
            if steps[0]["fix"] == "noise_filter":
                scene.part_changes = {"left_foot": -5}
            return apply_steps(steps, label)

        result = auto_repair.run_cleanup_only(scene.evaluate(), scene.evaluate, apply_and_hurt, scene.revert, {},
                                              {"preset": "strong", "repair_drops": False})
        labels = [label for label, _ in scene.applied]
        self.assertIn("motion_eval_repair_cleanup", labels)
        self.assertNotIn("motion_eval_repair_filter", labels)

    def test_no_cleanup_by_default(self):
        scene = FakeCleanupScene(100, {}, self.roles)
        result = auto_repair.run_profiles(scene.evaluate(), scene.evaluate, scene.apply_steps, scene.revert, {})
        self.assertEqual(["default"], [record["name"] for record in result["profiles"]])
        self.assertEqual([], scene.applied)

    def test_worse_checks(self):
        before = build_report(90, checks=[{"key": "jitter", "score": 90, "weight": 1.0, "status": "passed"},
                                          {"key": "motion_hitches", "score": 100, "weight": 1.0, "status": "passed"}])
        after = build_report(85, checks=[{"key": "jitter", "score": 95, "weight": 1.0, "status": "passed"},
                                         {"key": "motion_hitches", "score": 85, "weight": 1.0, "status": "warning"}])
        self.assertEqual({"motion_hitches"}, cleanup_module.get_worse_checks(before, after))

    def test_filter_fixes_are_registered(self):
        self.assertEqual(6.0, registry.get_fix("noise_filter").merge_params({}, "strong")["cutoff"])
        self.assertEqual("nodes", planner.get_node_mode("noise_filter"))

    def test_cleanup_fix_is_registered(self):
        definition = registry.get_fix("glitch_cleanup")
        self.assertEqual(10.0, definition.merge_params({}, "strong")["min_angle"])
        self.assertEqual("nodes", planner.get_node_mode("glitch_cleanup"))


class TestJointLimits(unittest.TestCase):
    """Exercises joint limits on a moving synthetic hierarchy."""

    def test_motion_relative_to_parent(self):
        """Preserves body turns, deep poses and offsets while removing brief flips."""
        parents = {"chest": None, "neck": "chest", "head": "neck",
                   "left_leg": "chest", "left_foot": "left_leg"}
        poses = {"chest": (150, 150), "neck": (65, 35), "head": (85, 45),
                 "left_leg": (0, 0), "left_foot": (160, 78)}
        local = {}
        for role, (extreme, natural) in poses.items():
            angles = [0] * 15 + [extreme] * 6 + [0] * 22 + [natural] * 6 + [0] * 16
            local[role] = [build_x_rotation(angle, (0, 10, 0)) for angle in angles]
        host = repair_tests.FakeKeyHost(parents, local, frame_range=(0, 64))
        scene = RepairScene(host=host, template={"roles": {role: [role] for role in parents}})
        for group in ("head", "feet"):
            fixes.joint_limit_cleanup(scene, (0, 64), [], {"group": group})
        self.assertEqual(["head", "left_foot"], [call[0] for call in host.key_calls])
        for role in ("head", "left_foot"):
            for expected, actual in zip(local[role][0], host.local_frames[role][18]):
                self.assertAlmostEqual(expected, actual)
            self.assertEqual(local[role][45], host.local_frames[role][45])


class TestWristCleanup(unittest.TestCase):
    """Checks conservative hand-only reconstruction."""

    def test_rejects_unchanged_excursions(self):
        """Reverts an ineffective cleanup even when the overall score holds."""
        roles = {"left_hand": "hand"}
        scene = FakeCleanupScene(96, {}, roles)
        report = build_report(96, roles, [{"key": "wrist_excursion", "score": 90,
                                          "report_only": True, "flagged_frames": 4}])
        result = auto_repair.run_cleanup_only(report, lambda: report, scene.apply_steps, scene.revert, {}, "wrist")
        self.assertFalse(result["changed"])
        self.assertEqual([], scene.applied)

    def test_bridges_short_pose(self):
        """Replaces the suspect orientation between clean anchors."""
        rotations = build_quaternions([0] * 10 + [120] * 4 + [0] * 10)
        values = [0.0] * 10 + [1.2] * 4 + [0.0] * 10
        regions = fixes_wrist.plan_wrist_cleanup(values, rotations, 30)
        self.assertEqual(1, len(regions))
        start, changes = regions[0]
        self.assertEqual(3, start)
        self.assertAlmostEqual(1.0, changes[10 - start][-1])

    def test_leaves_uncertain_poses(self):
        """Keeps isolated, sustained, unbracketed and poorly sampled motion."""
        for values in ([1.1] * 2 + [0] * 15, [0] * 10 + [1.2] * 31 + [0] * 10,
                       [0] * 10 + [1.2] + [0] * 10, [0] * 10 + [None, 1.2, 1.3] + [0] * 10):
            self.assertEqual([], fixes_wrist.plan_wrist_cleanup(values, build_quaternions([0] * len(values)), 30))


if __name__ == "__main__":
    unittest.main()
