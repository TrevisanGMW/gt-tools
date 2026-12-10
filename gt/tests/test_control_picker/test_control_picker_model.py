import os
import shutil
import sys
import tempfile
import unittest

# Import Tested Script
tools_root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
if tools_root_dir not in sys.path:
    sys.path.append(tools_root_dir)
from gt.core.control_picker import picker_serialization
from gt.core.control_picker.picker_element import PickerElement
from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker import control_picker_model as model


class TestControlPickerModel(unittest.TestCase):
    """Checks documents, preferences and clipboards."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="gt_control_picker_model_")
        self.model = model.ControlPickerModel(prefs=False)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_element_keys(self):
        key = model.make_element_key("component", "element")
        self.assertEqual(("component", "element"), model.split_element_key(key))

    def test_preferences_defaults_and_reset(self):
        self.assertTrue(self.model.get_preference(constants.PREF_SNAP_ENABLED))
        self.model.set_preferences({constants.PREF_SNAP_ENABLED: False, constants.PREF_RECENT_FILES: ["a"]})
        self.assertFalse(self.model.get_preference(constants.PREF_SNAP_ENABLED))
        self.model.reset_preferences()
        self.assertTrue(self.model.get_preference(constants.PREF_SNAP_ENABLED))
        self.assertEqual(["a"], self.model.get_preference(constants.PREF_RECENT_FILES))
        self.assertNotIn(constants.PREF_RECENT_FILES, self.model.get_preferences())

    def test_documents(self):
        document = self.model.add_document(self.model.create_document())
        file_path = os.path.join(self.temp_dir, "a.picker")
        picker_serialization.write_project_file(document.project, file_path)
        self.assertIs(document, self.model.find_document_by_file(file_path))
        self.assertIs(document, self.model.find_document_by_project_id(document.project.id))
        loaded = self.model.read_document(file_path)
        self.assertEqual(document.project.id, loaded.project.id)
        self.assertFalse(loaded.is_dirty())
        self.model.remove_document(0)
        self.assertIsNone(self.model.get_current_document())

    def test_document_edit_marks_dirty(self):
        document = self.model.create_document()
        component = document.project.components[0]
        document.begin_edit("Add", [component.id])
        component.add_element(PickerElement(name="a"))
        self.assertTrue(document.end_edit())
        self.assertTrue(document.is_dirty())
        self.assertIn("*", document.get_title())

    def test_open_replaces_unused_placeholder(self):
        placeholder = self.model.add_document(self.model.create_document())
        self.assertTrue(placeholder.is_unused_placeholder())
        opened = self.model.create_document(source=constants.SOURCE_FILE)
        self.model.add_document(opened, replace_placeholder=True)
        self.assertEqual([opened], self.model.documents)
        self.assertIs(opened, self.model.get_current_document())

    def test_open_keeps_placeholder_with_elements(self):
        document = self.model.add_document(self.model.create_document())
        component = document.project.components[0]
        component.add_element(PickerElement(name="a"))
        self.assertFalse(document.is_unused_placeholder())
        self.model.add_document(self.model.create_document(source=constants.SOURCE_FILE), replace_placeholder=True)
        self.assertEqual(2, len(self.model.documents))

    def test_clipboard_remaps_parents(self):
        parent = PickerElement(name="parent")
        child = PickerElement(name="child")
        child.parent = parent.id
        self.model.copy_elements([parent, child])
        pasted_parent, pasted_child = self.model.get_clipboard_elements(offset=10.0)
        self.assertNotEqual(parent.id, pasted_parent.id)
        self.assertEqual(pasted_parent.id, pasted_child.parent)
        self.assertEqual(10.0, pasted_parent.geometry["x"])

    def test_style_values(self):
        source = PickerElement(name="source")
        source.style["fill"] = "@left"
        source.set_size(50, 20)
        self.model.copy_style(source)
        values = self.model.build_style_values(["style", "geometry"])
        self.assertEqual("@left", values["style.fill"])
        self.assertEqual(50.0, values["geometry.width"])
        self.assertNotIn("geometry.x", values)

    def test_filtered_and_highlighted_keys(self):
        document = self.model.create_document()
        component = document.project.components[0]
        element = component.add_element(PickerElement(name="hand"))
        element.targets = ["L_hand_CTRL", "L_hand_ik_CTRL"]
        key = model.make_element_key(component.id, element.id)
        self.assertEqual({key}, self.model.get_filtered_keys(document, "IK"))
        self.assertIsNone(self.model.get_filtered_keys(document, ""))
        self.assertEqual(set(), self.model.get_highlighted_keys(document, {"": {"L_hand_CTRL"}}))
        self.assertEqual({key}, self.model.get_highlighted_keys(document, {"": {"L_hand_CTRL", "L_hand_ik_CTRL"}}))


if __name__ == "__main__":
    unittest.main()
