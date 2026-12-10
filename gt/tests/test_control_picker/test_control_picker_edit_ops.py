import os
import sys
import unittest

# Import Tested Script
tools_root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
if tools_root_dir not in sys.path:
    sys.path.append(tools_root_dir)
from gt.core.control_picker import picker_constants as core_constants
from gt.core.control_picker.picker_actions import PickerAction
from gt.core.control_picker.picker_element import PickerElement
from gt.core.control_picker.picker_project import PickerProject
from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker import control_picker_edit_ops as edit_ops


class TestControlPickerEditOps(unittest.TestCase):
    """Checks pure editing helpers."""

    def setUp(self):
        self.project = PickerProject(name="Edit")
        self.component = self.project.components[0]
        self.element = self.component.add_element(PickerElement(name="L_arm"))
        self.element.targets = ["L_arm_CTRL"]
        self.element.style["fill"] = "@left"

    def test_apply_element_value(self):
        self.assertTrue(edit_ops.apply_element_value(self.element, "style.fill", "#FF0000FF"))
        self.assertFalse(edit_ops.apply_element_value(self.element, "style.fill", "#FF0000FF"))
        edit_ops.apply_element_value(self.element, "geometry.width", 0.0)
        self.assertEqual(core_constants.MINIMUM_ELEMENT_SIZE, self.element.geometry["width"])
        self.assertFalse(edit_ops.apply_element_value(self.element, "parent", self.element.id))
        edit_ops.apply_element_value(self.element, "actions", [{"type": core_constants.ACTION_KEY_TARGETS}])
        self.assertIsInstance(self.element.actions[0], PickerAction)
        edit_ops.apply_element_value(self.element, "targets", [" a ", "", "b"])
        self.assertEqual(["a", "b"], self.element.targets)

    def test_side_palette_value(self):
        self.assertEqual("@left", edit_ops.get_side_palette_value("hero:L_hand_CTRL"))
        self.assertEqual("@right", edit_ops.get_side_palette_value("arm_R_fk_CTRL"))
        self.assertEqual("@center", edit_ops.get_side_palette_value("chest_CTRL"))

    def test_build_elements_grid(self):
        items = [{"node": f"ctrl_{index}_CTRL", "position": None, "subpaths": []} for index in range(4)]
        settings = {
            "layout": constants.LAYOUT_GRID,
            "columns": 2,
            "button_size": 20.0,
            "spacing": 5.0,
            "use_labels": True,
        }
        elements = edit_ops.build_elements_from_nodes(items, settings)
        self.assertEqual(
            [[0.0, 0.0], [25.0, 0.0], [0.0, 25.0], [25.0, 25.0]], [[e.geometry["x"], e.geometry["y"]] for e in elements]
        )
        self.assertEqual("ctrl_0", elements[0].text["content"])
        self.assertEqual(["ctrl_0_CTRL"], elements[0].targets)

    def test_build_elements_camera_with_curves(self):
        items = [
            {"node": "L_a_CTRL", "position": [0.0, 0.0], "subpaths": [[[-1, -1], [1, -1], [1, 1], [-1, 1]]]},
            {"node": "R_b_CTRL", "position": [10.0, 0.0], "subpaths": []},
        ]
        settings = {"layout": constants.LAYOUT_CAMERA, "layout_size": 100.0, "button_size": 10.0}
        elements = edit_ops.build_elements_from_nodes(items, settings)
        self.assertEqual(core_constants.SHAPE_PATH, elements[0].shape["type"])
        scale = 100.0 / 11.0
        self.assertAlmostEqual(-4.5 * scale, elements[0].geometry["x"], places=4)
        self.assertAlmostEqual(5.5 * scale, elements[1].geometry["x"], places=4)
        self.assertAlmostEqual(2.0 * scale, elements[0].geometry["width"], places=4)
        self.assertEqual("@right", elements[1].style["fill"])

    def test_search_changes(self):
        self.element.actions.append(
            PickerAction(core_constants.ACTION_RUN_PYTHON, parameters={"code": "cmds.select('L_arm_CTRL')"})
        )
        settings = {"search": "l_", "replace": "R_", "fields": [constants.SEARCH_FIELD_TARGETS], "match_case": False}
        changes = edit_ops.collect_search_changes(self.project, settings)
        self.assertEqual(["R_arm_CTRL"], [change["new"] for change in changes])
        settings["fields"] = [constants.SEARCH_FIELD_TARGETS, constants.SEARCH_FIELD_CODE, constants.SEARCH_FIELD_NAMES]
        settings["match_case"] = True
        settings["search"] = "L_"
        changes = edit_ops.collect_search_changes(self.project, settings)
        for change in changes:
            change["apply"]()
        self.assertEqual("R_arm", self.element.name)
        self.assertEqual(["R_arm_CTRL"], self.element.targets)
        self.assertEqual("cmds.select('R_arm_CTRL')", self.element.actions[0].parameters["code"])

    def test_palette_rename_follows_elements(self):
        palette = [dict(entry) for entry in self.project.palette]
        palette[0]["key"] = "side-left"
        renamed = edit_ops.apply_palette_change(self.project, palette)
        self.assertEqual({"left": "side-left"}, renamed)
        self.assertEqual("@side-left", self.element.style["fill"])
        self.assertEqual("side-left", self.project.get_palette_entry("right")["mirror"])

    def test_views_and_layers(self):
        extra_view = self.project.add_view("Face")
        self.component.view = extra_view["id"]
        edit_ops.apply_views_change(self.project, [self.project.views[0]])
        self.assertEqual(self.project.views[0]["id"], self.component.view)
        layer = self.project.add_layer("Tweak")
        self.element.layer = layer["id"]
        edit_ops.apply_layers_change(self.project, [])
        self.assertEqual("", self.element.layer)

    def test_mirrored_copies(self):
        self.element.set_position(40.0, 5.0)
        copies = edit_ops.build_mirrored_copies([self.element], self.project)
        self.assertEqual("R_arm", copies[0].name)
        self.assertEqual(-40.0, copies[0].geometry["x"])
        self.assertEqual("@right", copies[0].style["fill"])
        self.assertNotEqual(self.element.id, copies[0].id)

    def test_move_elements_to(self):
        other = PickerElement(name="other")
        other.set_position(20.0, 0.0)
        edit_ops.move_elements_to([self.element, other], 100.0, 50.0)
        self.assertEqual([90.0, 110.0], [self.element.geometry["x"], other.geometry["x"]])
        self.assertEqual(50.0, self.element.geometry["y"])


if __name__ == "__main__":
    unittest.main()
