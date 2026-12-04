import unittest

from gt.core.motion_eval.repairs import planner

ROLES = {"hips": "|hips", "spine": "|hips|spine", "chest": "|hips|spine|chest", "head": "|head",
         "left_up_leg": "|l_thigh", "left_leg": "|l_knee", "left_foot": "|l_foot",
         "left_forearm": "|l_forearm", "left_hand": "|l_hand"}


def build_entry(key, status="failed", spans=None, offenders=None):
    """Builds a report check entry.

    Args:
        key (str): Check key.
        status (str): Check status.
        spans (list, optional): Frame spans.
        offenders (list, optional): Offender names.

    Returns:
        dict: Check entry.
    """
    return {"key": key, "label": key.replace("_", " ").title(), "status": status,
            "spans": [[10, 20]] if spans is None else spans,
            "offenders": [{"name": name, "frames": 3} for name in offenders or []]}


class TestRepairPlanner(unittest.TestCase):
    def test_options_follow_the_ladder(self):
        report = {"roles": ROLES, "checks": []}
        options = planner.get_repair_options(build_entry("foot_slide"), report)
        self.assertEqual("foot_lock/default", options[0]["key"])
        self.assertEqual("Foot Lock", options[0]["label"])

    def test_passed_or_unpatchable_checks_have_no_options(self):
        self.assertEqual([], planner.get_repair_options(build_entry("foot_slide", status="passed"), {"roles": ROLES}))
        entry = build_entry("balance")
        self.assertEqual([], planner.get_repair_options(entry, {"roles": ROLES}))
        self.assertEqual("Whole-body balance needs a new generation.", planner.get_no_repair_reason(entry))

    def test_node_fixes_need_offenders(self):
        entry = build_entry("rotation_pops")
        self.assertEqual([], planner.get_repair_options(entry, {"roles": ROLES}))
        self.assertIn("offender", planner.get_no_repair_reason(entry, {"roles": ROLES}))

    def test_auto_fixes_need_a_skeleton(self):
        self.assertEqual([], planner.get_repair_options(build_entry("foot_slide"), {"roles": {}}))

    def test_offender_labels_map_to_roles(self):
        self.assertEqual(["left_forearm", "left_hand"], planner.get_offender_nodes("left forearm", ROLES))
        self.assertEqual(["head"], planner.get_offender_nodes("head", ROLES))
        self.assertEqual(["foot_l (left_foot)"], planner.get_offender_nodes("foot_l (left_foot)", ROLES))

    def test_build_steps_per_span(self):
        entry = build_entry("forearm_twist", spans=[[5, 8], [30, 33]], offenders=["left forearm"])
        steps = planner.build_steps(entry, "span_bridge", "partial", report={"roles": ROLES})
        self.assertEqual([[5, 8], [30, 33]], [step["frames"] for step in steps])
        self.assertEqual(["left_forearm", "left_hand"], steps[0]["nodes"])
        self.assertEqual("partial", steps[0]["preset"])

    def test_limit_clamp_runs_once_per_joint(self):
        entry = build_entry("knee_hyperextension", offenders=["left knee", "right knee"])
        steps = planner.build_steps(entry, "limit_clamp", "knee", report={"roles": ROLES})
        self.assertEqual([["left knee"], ["right knee"]], [step["nodes"] for step in steps])

    def test_plan_all_orders_pops_before_feet(self):
        report = {"roles": ROLES, "checks": [
            build_entry("foot_slide"),
            build_entry("rotation_pops", offenders=["foot_l (left_foot)"]),
            build_entry("jitter", status="passed", offenders=["head"]),
        ]}
        self.assertEqual(["rotation_pops", "foot_slide"], [plan["check"] for plan in planner.plan_all(report)])

    def test_foot_lock_spans_are_padded_and_merged(self):
        report = {"fps": 30.0, "frame_range": [1, 100], "roles": ROLES}
        entry = build_entry("foot_slide", spans=[[3, 5], [12, 14], [40, 42]])
        steps = planner.build_steps(entry, "foot_lock", report=report)
        self.assertEqual([[1, 20], [34, 48]], [step["frames"] for step in steps])
        self.assertEqual([[3, 5]], [step["frames"] for step in planner.build_steps(
            build_entry("foot_slide", spans=[[3, 5]]), "hips_follow", report=report)])

    def test_describe_step(self):
        step = {"fix": "span_bridge", "preset": "partial", "frames": [40, 44], "nodes": ["head"]}
        self.assertEqual("Span Bridge (partial) 40-44 on head", planner.describe_step(step))


if __name__ == "__main__":
    unittest.main()
