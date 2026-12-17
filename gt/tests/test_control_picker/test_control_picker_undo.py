import os
import sys
import unittest

# Import Tested Script
tools_root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
if tools_root_dir not in sys.path:
    sys.path.append(tools_root_dir)
from gt.core.control_picker.picker_component import PickerComponent
from gt.core.control_picker.picker_element import PickerElement
from gt.core.control_picker.picker_project import PickerProject
from gt.tools.control_picker.control_picker_undo import UndoStack


class TestControlPickerUndo(unittest.TestCase):
    """Checks the snapshot-based picker undo stack."""

    def setUp(self):
        self.project = PickerProject(name="Undo")
        self.component = self.project.components[0]
        self.stack = UndoStack(limit=3, merge_seconds=10.0)

    def add_button(self, name):
        self.stack.begin(self.project, f"Add {name}", [self.component.id])
        self.component.add_element(PickerElement(name=name))
        return self.stack.end(self.project)

    def test_undo_redo_element(self):
        self.add_button("a")
        self.assertEqual("Add a", self.stack.undo(self.project))
        self.assertEqual([], self.project.components[0].elements)
        self.assertEqual("Add a", self.stack.redo(self.project))
        self.assertEqual(["a"], [element.name for element in self.project.components[0].elements])

    def test_no_change_is_not_recorded(self):
        self.stack.begin(self.project, "Nothing", [self.component.id])
        self.assertFalse(self.stack.end(self.project))
        self.assertFalse(self.stack.can_undo())

    def test_limit(self):
        for name in "abcd":
            self.add_button(name)
        undo_count = 0
        while self.stack.can_undo():
            self.stack.undo(self.project)
            undo_count += 1
        self.assertEqual(3, undo_count)
        self.assertEqual(["a"], [element.name for element in self.project.components[0].elements])

    def test_merge_key(self):
        self.component.add_element(PickerElement(name="a"))
        for position in (1.0, 2.0, 3.0):
            self.stack.begin(self.project, "Move", [self.component.id], merge_key="move")
            self.project.components[0].elements[0].set_position(position, 0.0)
            self.stack.end(self.project)
        self.stack.undo(self.project)
        self.assertFalse(self.stack.can_undo())
        self.assertEqual(0.0, self.project.components[0].elements[0].geometry["x"])

    def test_new_component_and_clean_state(self):
        self.stack.set_clean()
        self.assertTrue(self.stack.is_clean())
        new_component = PickerComponent(name="Extra")
        self.stack.begin(self.project, "Add Component", project_level=True)
        self.project.add_component(new_component)
        self.stack.end(self.project, extra_component_ids=[new_component.id])
        self.assertFalse(self.stack.is_clean())
        self.stack.undo(self.project)
        self.assertEqual(1, len(self.project.components))
        self.assertTrue(self.stack.is_clean())

    def test_project_level_palette(self):
        self.stack.begin(self.project, "Palette", project_level=True)
        self.project.palette[0]["color"] = "#000000FF"
        self.stack.end(self.project)
        self.stack.undo(self.project)
        self.assertEqual("#2E9FD6FF", self.project.palette[0]["color"])


if __name__ == "__main__":
    unittest.main()
