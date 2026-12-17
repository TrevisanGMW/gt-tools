"""
Control Picker backend tests (pure Python, no Maya scene required).
"""

import os
import shutil
import sys
import tempfile
import unittest

# Import Tested Script
tools_root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
if tools_root_dir not in sys.path:
    sys.path.append(tools_root_dir)
from gt.core import env_vars as core_env_vars
from gt.core.control_picker import picker_actions
from gt.core.control_picker import picker_constants as constants
from gt.core.control_picker import picker_geometry
from gt.core.control_picker import picker_serialization
from gt.core.control_picker import picker_shapes
from gt.core.control_picker import picker_variables
from gt.core.control_picker.picker_component import PickerComponent, apply_remap_rules, build_bidirectional_rules
from gt.core.control_picker.picker_element import PickerElement
from gt.core.control_picker.picker_project import PickerProject


def build_sample_project():
    """Builds a project with one local component and two buttons.

    Returns:
        PickerProject: Project.
    """
    project = PickerProject(name="Sample")
    component = project.components[0]
    left_button = PickerElement(name="L_hand")
    left_button.targets = ["L_hand_CTRL"]
    left_button.style["fill"] = "@left"
    left_button.set_position(40.0, 10.0)
    center_button = PickerElement(name="chest")
    center_button.targets = ["chest_CTRL"]
    component.add_element(left_button)
    component.add_element(center_button)
    return project


class TestEnvVarsTemplates(unittest.TestCase):
    """Checks the template helpers added to gt.core.env_vars."""

    def test_resolve_template_nested(self):
        variables = {"root": "C:/proj", "pickers": "{root}/pickers"}
        self.assertEqual(
            "C:/proj/pickers/body.picker", core_env_vars.resolve_template("{pickers}/body.picker", variables)
        )

    def test_resolve_template_keeps_unknown(self):
        self.assertEqual("{missing}/a", core_env_vars.resolve_template("{missing}/a", {}))
        self.assertEqual(
            ["missing"],
            [core_env_vars.normalize_key(token) for token in core_env_vars.find_unresolved_tokens("{missing}/a", {})],
        )

    def test_resolve_custom_variables_with_query(self):
        definitions = {
            "base": {"value": "C:/data", "query": False},
            "upper": {"value": "env['base'].upper()", "query": True},
            "broken": {"value": "1/0", "query": True},
        }
        resolved = core_env_vars.resolve_custom_variables(definitions)
        self.assertEqual("C:/DATA", resolved["upper"])
        self.assertEqual("", resolved["broken"])

    def test_collapse_path(self):
        variables = {"picker-dir": "C:/proj/pickers", "scene-dir": "C:/proj"}
        collapsed = core_env_vars.collapse_path(
            "C:/proj/pickers/arm.pickercomp", variables, ["picker-dir", "scene-dir"]
        )
        self.assertEqual("{picker-dir}/arm.pickercomp", collapsed)


class TestControlPickerGeometry(unittest.TestCase):
    """Checks pure geometry helpers."""

    def test_project_point_to_plane(self):
        self.assertEqual([1.0, 3.0], list(picker_geometry.project_point_to_plane([1.0, 2.0, 3.0], constants.PLANE_TOP)))
        self.assertEqual(
            [1.0, -2.0], list(picker_geometry.project_point_to_plane([1.0, 2.0, 3.0], constants.PLANE_FRONT))
        )

    def test_dropped_value(self):
        points = [[0.0, 0.5, 0.0], [1.0, -2.0, 1.0]]
        self.assertAlmostEqual(2.0, picker_geometry.get_max_dropped_value(points, constants.PLANE_TOP))

    def test_normalize_subpaths(self):
        normalized, width, height, center = picker_geometry.normalize_subpaths([[[0, 0], [10, 0], [10, 4], [0, 4]]])
        self.assertEqual((10, 4), (width, height))
        self.assertEqual([5.0, 2.0], center)
        self.assertEqual([-0.5, -0.5], normalized[0][0])

    def test_align_and_distribute(self):
        geometries = [
            {"x": 0.0, "y": 0.0, "width": 10.0, "height": 10.0},
            {"x": 30.0, "y": 5.0, "width": 20.0, "height": 10.0},
            {"x": 100.0, "y": 0.0, "width": 10.0, "height": 10.0},
        ]
        self.assertEqual([[0.0, 0.0], [30.0, 0.0], [100.0, 0.0]], picker_geometry.align_geometries(geometries, "top"))
        self.assertEqual(
            [[0.0, 0.0], [50.0, 5.0], [100.0, 0.0]], picker_geometry.distribute_geometries(geometries, True)
        )

    def test_snap_value(self):
        self.assertEqual(10.0, picker_geometry.snap_value(8.0, 5.0))
        self.assertEqual(8.0, picker_geometry.snap_value(8.0, 0))

    def test_library_circle_shape(self):
        shape_info = picker_shapes.load_shape_file(os.path.join(constants.SHAPES_DIR, "circle.crv"))
        self.assertEqual(1, len(shape_info["subpaths"]))
        self.assertAlmostEqual(shape_info["width"], shape_info["height"], places=2)


class TestControlPickerShapeOrientation(unittest.TestCase):
    """Checks that library curves facing another view are not flattened into a line."""

    @staticmethod
    def build_square_curve(drop_axis_index):
        """Builds a closed square curve lying flat on one axis.

        Args:
            drop_axis_index (int): Axis with no size (0 = X, 1 = Y, 2 = Z).

        Returns:
            dict: ``.crv`` style data.
        """
        corners = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0), (-1.0, -1.0)]
        points = []
        for first_value, second_value in corners:
            point = [first_value, second_value]
            point.insert(drop_axis_index, 0.0)
            points.append(point)
        return {"shapes": [{"points": points, "degree": 1, "knot": None, "periodic": 0, "is_bezier": False}]}

    def test_pick_projection_plane(self):
        front_curve = self.build_square_curve(2)
        self.assertEqual(constants.PLANE_FRONT, picker_geometry.pick_projection_plane(front_curve, constants.PLANE_TOP))
        side_curve = self.build_square_curve(0)
        self.assertEqual(constants.PLANE_SIDE, picker_geometry.pick_projection_plane(side_curve, constants.PLANE_TOP))
        top_curve = self.build_square_curve(1)
        self.assertEqual(constants.PLANE_TOP, picker_geometry.pick_projection_plane(top_curve, constants.PLANE_TOP))

    def test_preferred_plane_kept_when_close(self):
        cube_curve = {
            "shapes": [
                {"points": [[0, 0, 0], [2, 0, 0], [2, 2, 0], [2, 2, 1.95]], "degree": 1, "knot": None, "periodic": 0}
            ]
        }
        self.assertEqual(constants.PLANE_TOP, picker_geometry.pick_projection_plane(cube_curve, constants.PLANE_TOP))

    def test_shape_from_curve_detects_plane(self):
        front_curve = self.build_square_curve(2)
        detected = picker_shapes.build_shape_from_curve_data(front_curve, detect_plane=True)
        self.assertEqual(constants.PLANE_FRONT, detected["plane"])
        self.assertEqual(2.0, round(detected["height"], 3))
        flat = picker_shapes.build_shape_from_curve_data(front_curve)
        self.assertEqual(0.0, round(flat["height"], 3))


class TestControlPickerData(unittest.TestCase):
    """Checks elements, components and projects."""

    def test_element_round_trip(self):
        element = PickerElement(name="L_arm")
        element.targets = ["L_arm_CTRL"]
        element.actions.append(picker_actions.PickerAction(constants.ACTION_KEY_TARGETS))
        copy_element = PickerElement.from_dict(element.to_dict())
        self.assertEqual(element.to_dict(), copy_element.to_dict())

    def test_element_duplicate_renews_ids(self):
        element = PickerElement(name="a")
        element.actions.append(picker_actions.PickerAction(constants.ACTION_KEY_TARGETS))
        duplicate = element.duplicate()
        self.assertNotEqual(element.id, duplicate.id)
        self.assertNotEqual(element.actions[0].id, duplicate.actions[0].id)

    def test_remap_rules_first_match_wins(self):
        rules = [{"search": "L_", "replace": "R_"}, {"search": "_L_", "replace": "_R_"}]
        self.assertEqual("R_arm_R_x", apply_remap_rules("L_arm_L_x", rules))
        self.assertEqual("arm_R_x", apply_remap_rules("arm_L_x", rules))
        self.assertEqual(4, len(build_bidirectional_rules(rules)))

    def test_mirrored_component(self):
        project = build_sample_project()
        component = project.components[0]
        component.mirror = True
        component.offset = [5.0, 0.0]
        effective = {element.name: element for _, element in project.iter_effective_elements()}
        self.assertIn("R_hand", effective)
        self.assertEqual(-35.0, effective["R_hand"].geometry["x"])
        self.assertEqual("@right", effective["R_hand"].style["fill"])
        self.assertEqual(["R_hand_CTRL"], effective["R_hand"].targets)
        self.assertEqual("L_hand", component.elements[0].name)

    def test_find_element_by_path(self):
        project = build_sample_project()
        component, element = project.find_element("Main/chest")
        self.assertEqual("chest", element.name)
        self.assertIs(project.components[0], component)

    def test_hierarchy_cycle(self):
        component = build_sample_project().components[0]
        parent, child = component.elements
        child.parent = parent.id
        self.assertTrue(component.would_create_cycle(parent.id, child.id))
        self.assertEqual([child], component.get_descendants(parent.id))


class TestControlPickerFiles(unittest.TestCase):
    """Checks serialization, linked components, variables and validation."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="gt_control_picker_test_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_project_file_round_trip(self):
        project = build_sample_project()
        file_path = os.path.join(self.temp_dir, "sample.picker")
        picker_serialization.write_project_file(project, file_path)
        loaded = picker_serialization.read_project_file(file_path)
        self.assertEqual(project.id, loaded.id)
        self.assertEqual(file_path, loaded.file_path)
        self.assertEqual(["L_hand_CTRL", "chest_CTRL"], loaded.get_all_target_names())

    def test_linked_component_missing_file_and_scene_cache(self):
        source_project = build_sample_project()
        component_path = os.path.join(self.temp_dir, "arm.pickercomp")
        picker_serialization.write_component_file(source_project.components[0], component_path)
        project = PickerProject(name="Linked")
        project.add_component(
            picker_serialization.build_linked_component(component_path, stored_path="{picker-dir}/arm.pickercomp")
        )
        project_path = os.path.join(self.temp_dir, "linked.picker")
        picker_serialization.write_project_file(project, project_path)
        loaded = picker_serialization.read_project_file(project_path)
        linked = [component for component in loaded.components if component.is_linked()][0]
        self.assertEqual("", linked.load_error)
        self.assertEqual(2, len(linked.elements))
        snapshot = picker_serialization.project_to_snapshot_string(loaded)
        os.remove(component_path)
        loaded_again = picker_serialization.read_project_file(project_path)
        linked_again = [component for component in loaded_again.components if component.is_linked()][0]
        self.assertEqual([], linked_again.elements)
        self.assertTrue(linked_again.load_error)
        from_scene = picker_serialization.project_from_snapshot_string(snapshot)
        linked_scene = [component for component in from_scene.components if component.is_linked()][0]
        self.assertTrue(linked_scene.loaded_from_cache)
        self.assertEqual(2, len(linked_scene.elements))

    def test_snapshot_string(self):
        project = build_sample_project()
        restored = picker_serialization.project_from_snapshot_string(
            picker_serialization.project_to_snapshot_string(project)
        )
        self.assertEqual(project.to_dict(), restored.to_dict())

    def test_content_signature_ignores_ids_and_name(self):
        first_project = build_sample_project()
        second_project = build_sample_project()
        second_project.name = "Sample Copy"
        self.assertNotEqual(first_project.id, second_project.id)
        expected_signature = picker_serialization.get_project_content_signature(first_project)
        self.assertEqual(expected_signature, picker_serialization.get_project_content_signature(second_project))

    def test_content_signature_detects_button_changes(self):
        first_project = build_sample_project()
        second_project = build_sample_project()
        second_project.components[0].elements[0].targets = ["R_hand_CTRL"]
        self.assertNotEqual(
            picker_serialization.get_project_content_signature(first_project),
            picker_serialization.get_project_content_signature(second_project),
        )

    def test_resolve_path_never_uses_cwd(self):
        self.assertEqual("", picker_variables.resolve_path("images/body.png", {}))
        variables = {constants.TOKEN_PICKER_DIR: self.temp_dir}
        expected_path = os.path.normpath(os.path.join(self.temp_dir, "images", "body.png"))
        self.assertEqual(expected_path, picker_variables.resolve_path("images/body.png", variables))
        self.assertEqual(expected_path, picker_variables.resolve_path("{picker-dir}/images/body.png", variables))

    def test_build_variables_project_definitions(self):
        project = build_sample_project()
        project.file_path = os.path.join(self.temp_dir, "sample.picker")
        project.settings["variables"] = {"images": {"value": "{picker-dir}/images", "query": False}}
        variables = picker_variables.build_variables(project=project)
        self.assertEqual(f"{self.temp_dir}/images".replace("\\", "/"), variables["images"].replace("\\", "/"))
        self.assertEqual("sample", variables[constants.TOKEN_PICKER_NAME])

    def test_find_project_references(self):
        project = PickerProject(name="References")
        project.settings["variables"] = {"images": {"value": "{picker-dir}/images", "query": False}}
        element = PickerElement(name="background")
        element.image["path"] = "{images}/body.png"
        element.actions.append(
            picker_actions.PickerAction(constants.ACTION_RUN_PYTHON, parameters={"code": 'print(env["scene-dir"])'})
        )
        component = project.components[0]
        component.add_element(element)
        references = picker_variables.find_project_references(project)
        image_reference = references["images"][0]
        self.assertEqual("element", image_reference["source_kind"])
        self.assertEqual(component.id, image_reference["component_id"])
        self.assertEqual(element.id, image_reference["element_id"])
        self.assertEqual("image.path", image_reference["field"])
        self.assertEqual("element", references["scene-dir"][0]["source_kind"])
        indirect_sources = [reference["source_kind"] for reference in references["picker-dir"] if reference["via"]]
        self.assertEqual(["element"], indirect_sources)

    def test_user_picker_dir_is_absolute(self):
        from unittest import mock

        maya_dir = os.path.join("C:/Users/someone", "Documents", "maya")
        with mock.patch("gt.utils.system.get_maya_preferences_dir", return_value=maya_dir):
            picker_dir = picker_variables.get_user_picker_dir()
        expected_dir = os.path.normpath(os.path.join(maya_dir, "gt-tools", "prefs", "control_picker"))
        self.assertEqual(expected_dir.replace("\\", "/"), picker_dir)
        self.assertNotIn("\\", picker_dir)

    def test_variable_descriptions_without_braces(self):
        descriptions = picker_variables.get_variable_descriptions(include_braces=False)
        self.assertIn(constants.TOKEN_PICKER_DIR, descriptions)
        self.assertIn(f"{{{constants.TOKEN_PICKER_DIR}}}", picker_variables.get_variable_descriptions())

    def test_actions_file_round_trip(self):
        actions = [
            picker_actions.PickerAction(constants.ACTION_SET_ATTRIBUTE, parameters={"attribute": "ikFk", "value": "1"}),
            picker_actions.build_python_action_from_code("print('x')", label="Print"),
        ]
        json_path = os.path.join(self.temp_dir, "actions.json")
        picker_serialization.export_actions_file(actions, json_path)
        imported = picker_serialization.import_actions_file(json_path)
        self.assertEqual([action.type for action in actions], [action.type for action in imported])
        self.assertNotEqual(actions[0].id, imported[0].id)
        python_path = os.path.join(self.temp_dir, "print_it.py")
        picker_serialization.export_actions_file(actions, python_path)
        python_actions = picker_serialization.import_actions_file(python_path)
        self.assertEqual("print('x')", python_actions[0].parameters["code"])

    def test_validate_project(self):
        project = build_sample_project()
        element = project.components[0].elements[1]
        element.style["fill"] = "@unknown"
        element.actions.append(picker_actions.PickerAction(constants.ACTION_SET_ATTRIBUTE))
        levels = [issue["level"] for issue in picker_serialization.validate_project(project)]
        self.assertIn(constants.ISSUE_ERROR, levels)
        self.assertIn(constants.ISSUE_WARNING, levels)


class TestControlPickerActions(unittest.TestCase):
    """Checks action types and execution without Maya."""

    def test_registered_types(self):
        keys = [action_type.key for action_type in picker_actions.get_action_types()]
        self.assertIn(constants.ACTION_SELECT_TARGETS, keys)
        self.assertIn(constants.ACTION_RUN_PYTHON, keys)

    def test_trigger_matching(self):
        action = picker_actions.PickerAction(
            constants.ACTION_KEY_TARGETS, trigger={"event": constants.TRIGGER_CLICK, "shift": True}
        )
        self.assertTrue(action.matches_trigger(constants.TRIGGER_CLICK, {"shift": True}))
        self.assertFalse(action.matches_trigger(constants.TRIGGER_CLICK, {}))

    def test_run_python_and_layer_action(self):
        project = build_sample_project()
        project.add_layer("Tweakers")
        layer_id = project.layers[0]["id"]
        captured = {}
        context = picker_actions.ActionContext(
            project=project,
            layer_state={},
            ui_hooks={"layer_changed": lambda changed_id, visible: captured.update({changed_id: visible})},
        )
        action = picker_actions.build_python_action_from_code("picker.set_layer_visible('Tweakers', False)")
        result = picker_actions.run_action(action, context)
        self.assertEqual(picker_actions.STATUS_SUCCEEDED, result["status"])
        self.assertEqual({layer_id: False}, captured)

    def test_disabled_action_is_skipped(self):
        action = picker_actions.PickerAction(constants.ACTION_RUN_PYTHON, parameters={"code": "1/0"}, enabled=False)
        result = picker_actions.run_action(action, picker_actions.ActionContext())
        self.assertEqual(picker_actions.STATUS_SKIPPED, result["status"])

    def test_toggle_component_action(self):
        project = build_sample_project()
        fingers = PickerComponent(name="Fingers")
        fingers.start_hidden = True
        project.add_component(fingers)
        component_state = {}
        changes = []
        context = picker_actions.ActionContext(
            project=project,
            component_state=component_state,
            ui_hooks={"component_visibility_changed": lambda: changes.append(True)},
        )
        action = picker_actions.PickerAction(constants.ACTION_TOGGLE_COMPONENT, parameters={"components": "Fingers"})
        self.assertEqual(picker_actions.STATUS_SUCCEEDED, picker_actions.run_action(action, context)["status"])
        self.assertEqual({fingers.id: True}, component_state)
        hide_action = picker_actions.PickerAction(
            constants.ACTION_TOGGLE_COMPONENT, parameters={"components": "Fingers, Main", "mode": "hide"}
        )
        picker_actions.run_action(hide_action, context)
        self.assertEqual({fingers.id: False, project.components[0].id: False}, component_state)
        self.assertEqual(2, len(changes))

    def test_set_components_visible_unknown_component(self):
        context = picker_actions.ActionContext(project=build_sample_project(), component_state={})
        with self.assertRaises(KeyError):
            context.set_components_visible("Missing", True)


class TestControlPickerOrganization(unittest.TestCase):
    """Checks outliner order, draw layers, palettes and path status."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="gt_control_picker_test_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    @staticmethod
    def build_row_component():
        """Builds a component with four elements placed at decreasing Y.

        Returns:
            PickerComponent: Component with elements named a, b, c and d.
        """
        component = PickerComponent(name="Row")
        for index, name in enumerate(("a", "b", "c", "d")):
            element = PickerElement(name=name)
            element.set_position(float(index), 100.0 - index * 10.0)
            component.add_element(element)
        return component

    @staticmethod
    def get_names(component):
        """Gets element names in order.

        Args:
            component (PickerComponent): Component.

        Returns:
            list: Element names.
        """
        return [element.name for element in component.elements]

    def test_move_elements(self):
        component = self.build_row_component()
        element_ids = {element.name: element.id for element in component.elements}
        self.assertTrue(component.move_elements([element_ids["c"]], "top"))
        self.assertEqual(["c", "a", "b", "d"], self.get_names(component))
        self.assertTrue(component.move_elements([element_ids["a"]], "down"))
        self.assertEqual(["c", "b", "a", "d"], self.get_names(component))
        self.assertFalse(component.move_elements([element_ids["d"]], "bottom"))

    def test_sort_elements_by_y_and_selection(self):
        component = self.build_row_component()
        self.assertTrue(component.sort_elements(constants.SORT_BY_Y))
        self.assertEqual(["d", "c", "b", "a"], self.get_names(component))
        element_ids = {element.name: element.id for element in component.elements}
        component.sort_elements(constants.SORT_BY_X, [element_ids["d"], element_ids["b"]])
        self.assertEqual(["b", "c", "d", "a"], self.get_names(component))

    def test_new_fields_round_trip(self):
        element = PickerElement(name="background")
        element.draw_layer = constants.DRAW_LAYER_BACK
        element.outliner_color = "#4FA3E0"
        copy_element = PickerElement.from_dict(element.to_dict())
        self.assertEqual(constants.DRAW_LAYER_BACK, copy_element.draw_layer)
        self.assertEqual("#4FA3E0", copy_element.outliner_color)
        self.assertLess(copy_element.get_draw_rank(), PickerElement(name="button").get_draw_rank())
        component = PickerComponent(name="Fingers")
        component.start_hidden = True
        component.outliner_color = "#E0646E"
        copy_component = PickerComponent.from_dict(component.to_dict())
        self.assertTrue(copy_component.start_hidden)
        self.assertEqual("#E0646E", copy_component.outliner_color)

    def test_palette_file_and_merge(self):
        project = build_sample_project()
        palette_path = os.path.join(self.temp_dir, f"colors{constants.PALETTE_EXTENSION}")
        picker_serialization.write_palette_file(project.palette, palette_path)
        imported = picker_serialization.read_palette_file(palette_path)
        self.assertEqual([entry["key"] for entry in project.palette], [entry["key"] for entry in imported])
        new_entries = [{"key": "left", "color": "#000000FF"}, {"key": "extra", "color": "#FFFFFFFF"}]
        merged = picker_serialization.merge_palettes(project.palette, new_entries)
        merged_colors = {entry["key"]: entry["color"] for entry in merged}
        self.assertEqual("#000000FF", merged_colors["left"])
        self.assertEqual("extra", merged[-1]["key"])
        self.assertEqual(len(project.palette) + 1, len(merged))
        replaced = picker_serialization.merge_palettes(project.palette, new_entries, replace=True)
        self.assertEqual(["left", "extra"], [entry["key"] for entry in replaced])

    def test_path_status_with_environment_variable(self):
        from unittest import mock

        component_path = os.path.join(self.temp_dir, "arm.pickercomp")
        picker_serialization.write_component_file(build_sample_project().components[0], component_path)
        with mock.patch.dict(os.environ, {"GT_PICKER_TEST_DIR": self.temp_dir}):
            found = picker_variables.get_path_status("{GT_PICKER_TEST_DIR}/arm.pickercomp", {})
            missing = picker_variables.get_path_status("{GT_PICKER_TEST_DIR}/leg.pickercomp", {})
        self.assertEqual(picker_variables.PATH_STATUS_FOUND, found["status"])
        self.assertEqual(os.path.normpath(component_path), os.path.normpath(found["resolved_path"]))
        self.assertEqual(picker_variables.PATH_STATUS_MISSING, missing["status"])
        unresolved = picker_variables.get_path_status("{gt-unknown-test-folder}/arm.pickercomp", {})
        self.assertEqual(picker_variables.PATH_STATUS_UNRESOLVED, unresolved["status"])
        self.assertEqual(picker_variables.PATH_STATUS_EMPTY, picker_variables.get_path_status("", {})["status"])

    def test_picker_variable_wins_over_environment(self):
        from unittest import mock

        with mock.patch.dict(os.environ, {"rigs": "C:/from_env"}):
            expanded_text = picker_variables.expand_environment_tokens("{rigs}/a", {"rigs": "D:/from_picker"})
        self.assertEqual("{rigs}/a", expanded_text)
        self.assertEqual("D:/from_picker/a", picker_variables.expand_path_text("{rigs}/a", {"rigs": "D:/from_picker"}))


if __name__ == "__main__":
    unittest.main()
