"""Glitch cleanup: the rotation glitch solver, body groups, and the cleanup pass after the repairs (pure)."""

import math
import unittest

from gt.core.motion_eval.repairs import auto_repair
from gt.core.motion_eval.repairs import cleanup as cleanup_module
from gt.core.motion_eval.repairs import planner
from gt.core.motion_eval.repairs import registry
from gt.core.motion_eval.repairs import rotation_glitches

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


class TestCleanupPass(unittest.TestCase):
    roles = {"left_hand": "|hand_l", "right_hand": "|hand_r", "left_foot": "|foot_l", "hips": "|hips"}

    def test_body_groups(self):
        groups = dict(cleanup_module.get_body_groups(self.roles))
        self.assertEqual({"body": ["hips"], "left arm": ["left_hand"], "right arm": ["right_hand"],
                          "left leg": ["left_foot"]}, groups)
        self.assertEqual([("whole body", [])], cleanup_module.get_body_groups({}))

    def test_options(self):
        self.assertIsNone(cleanup_module.normalize_cleanup(None))
        self.assertEqual({"preset": "strong", "params": {}, "max_drop": 1.0, "repair_drops": True},
                         cleanup_module.normalize_cleanup("strong"))
        with self.assertRaises(ValueError):
            cleanup_module.normalize_cleanup("wild")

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

    def test_cleanup_fix_is_registered(self):
        definition = registry.get_fix("glitch_cleanup")
        self.assertEqual(10.0, definition.merge_params({}, "strong")["min_angle"])
        self.assertEqual("nodes", planner.get_node_mode("glitch_cleanup"))


if __name__ == "__main__":
    unittest.main()
