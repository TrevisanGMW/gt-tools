"""Tests Auto Rigger path fields and path-information windows."""

import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import gt.ui.qt_import as ui_qt
from gt.tools.auto_rigger import rigger_path_utils
from gt.tools.auto_rigger.attr_widgets.attr_widget_base import AttrWidget
from gt.tools.auto_rigger.attr_widgets.attr_widget_blend_shapes import AttrWidgetModuleBlendShapes
from gt.tools.auto_rigger.modules.module_blend_shapes import ModuleBlendShapes
from gt.tools.auto_rigger.attr_widgets.attr_widget_project import AttrWidgetProject
from gt.tools.auto_rigger.rigger_geo_preprocessor import ProjectContextPathWidget
from gt.tools.auto_rigger.rig_framework import RigProject
from gt.tools.auto_rigger.control_rig_pose import ControlRigPoseMode


class TestAttrWidgetPaths(unittest.TestCase):
    """Tests shared Auto Rigger path widget behavior."""

    @classmethod
    def setUpClass(cls):
        """Creates a Qt application when one does not already exist."""
        application = ui_qt.QtWidgets.QApplication.instance()
        if not application:
            cls.application = ui_qt.QtWidgets.QApplication(sys.argv)
        else:
            cls.application = application

    def tearDown(self):
        """Closes any widgets created by a test."""
        for widget in getattr(self, "widgets", []):
            widget.close()

    def test_open_env_var_feedback_dialog_uses_highlighted_output_window(self):
        """Displays resolved path details and discovered files in the rich output view."""
        self.widgets = []
        with tempfile.TemporaryDirectory() as temp_dir:
            file_path = os.path.join(temp_dir, "source.ma")
            with open(file_path, "w", encoding="utf-8") as source_file:
                source_file.write("// Maya ASCII")
            module = MagicMock()
            module.parse_path.return_value = temp_dir
            widget = AttrWidget(module=module, project=RigProject())
            self.widgets.append(widget)
            field = ui_qt.QtWidgets.QLineEdit("{project-dir}")

            with patch(
                "gt.tools.auto_rigger.rigger_path_utils.ui_python_output_view.PythonOutputView"
            ) as output_view_class:
                output_view = output_view_class.return_value

                widget.open_env_var_feedback_dialog(field)

            output_view.setWindowTitle.assert_called_once_with("Path Information")
            output_view.show.assert_called_once_with()
            result = output_view.set_python_output_text.call_args.args[0]
            self.assertIn("Configured Path:\n{project-dir}", result)
            self.assertIn(f"Parsed Path:\n{os.path.normpath(temp_dir)}", result)
            self.assertIn("Exists: True", result)
            self.assertIn("Directory: True", result)
            self.assertIn("File: False", result)
            self.assertIn("Count: 1", result)
            self.assertIn(os.path.normpath(file_path), result)

    def test_geometry_preprocessor_uses_highlighted_path_information(self):
        """Routes geometry preprocessor path information through the shared rich view."""
        self.widgets = []
        widget = ProjectContextPathWidget(
            nice_name="Geometry Directory",
            default_text="{project-dir}/geometry",
            project=RigProject(),
        )
        self.widgets.append(widget)

        with patch.object(widget, "parse_path", return_value="C:/project/geometry"):
            with patch.object(rigger_path_utils, "show_path_information") as show_path_information:
                widget._open_env_var_feedback_dialog()

        show_path_information.assert_called_once_with(
            parent=widget,
            configured_path="{project-dir}/geometry",
            parsed_path="C:/project/geometry",
            title="Path Information",
        )

    def test_resolve_path_uses_project_file_directory(self):
        """Resolves project-level fields without requiring a module."""
        self.widgets = []
        with tempfile.TemporaryDirectory() as temp_dir:
            project_file_path = os.path.join(temp_dir, "test_project.rig")
            with open(project_file_path, "w", encoding="utf-8") as project_file:
                project_file.write("{}")
            project = RigProject()
            project.project_file_path = project_file_path
            widget = AttrWidget(project=project)
            self.widgets.append(widget)

            with patch(
                "gt.tools.auto_rigger.rig_framework.cmds.file",
                return_value="",
                create=True,
            ):
                result = widget.resolve_path("{project-file-dir}")

            expected = os.path.normpath(temp_dir)
            self.assertEqual(expected, result)

    def test_project_directory_has_path_information_button(self):
        """Adds a path-information action beside the project directory field."""
        self.widgets = []
        widget = AttrWidgetProject(project=RigProject())
        self.widgets.append(widget)

        result = [
            button
            for button in widget.findChildren(ui_qt.QtWidgets.QPushButton)
            if button.toolTip() == "Get more information about the current path."
        ]

        expected = 1
        self.assertEqual(expected, len(result))

    def test_project_widget_exposes_control_rig_pose_actions(self):
        """Adds mode, capture, validation, viewing, and clear controls to the project panel."""
        self.widgets = []
        widget = AttrWidgetProject(project=RigProject())
        self.widgets.append(widget)
        expected = {
            "capture_control_pose_button": "Capture Rig Pose",
            "validate_control_pose_button": "Validate Pose",
            "view_control_pose_button": "View Data",
            "clear_control_pose_button": "Clear Data",
        }
        result = {
            button.objectName(): button.text()
            for button in widget.findChildren(ui_qt.QtWidgets.QPushButton)
            if button.objectName() in expected
        }
        self.assertEqual(expected, result)

        for button in widget.findChildren(ui_qt.QtWidgets.QPushButton):
            if button.objectName() in expected:
                self.assertIn("\n", button.toolTip())

    def test_project_widget_labels_build_pose_status(self):
        """Identifies the message describing the selected build pose configuration."""
        self.widgets = []
        widget = AttrWidgetProject(project=RigProject())
        self.widgets.append(widget)
        status_caption = widget.findChild(ui_qt.QtWidgets.QLabel, "control_pose_status_caption_label")
        expected = "Build Pose Status:"
        result = status_caption.text()
        self.assertEqual(expected, result)

    def test_blend_shape_columns_fit_once_in_visible_panel(self):
        """Fits the first layout to its viewport and preserves manual widths on refresh."""
        module = ModuleBlendShapes()
        module.import_list = [{"source": "shapes/" * 30 + "smile.shp", "node": "faceExpressionTargets"}]
        widget = AttrWidgetModuleBlendShapes(module=module)
        area = ui_qt.QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.resize(1000, 550)
        self.widgets = [area]
        area.show()
        self.application.processEvents()
        area.setWidget(widget)
        self.application.processEvents()

        table = widget.table
        header = table.horizontalHeader()
        widths = [table.columnWidth(column) for column in range(3)]
        for column, width in enumerate(widths):
            self.assertEqual(ui_qt.QtLib.QHeaderView.Interactive, header.sectionResizeMode(column))
            self.assertGreaterEqual(width, header.sectionSizeHint(column))
        self.assertGreaterEqual(widths[1], table.sizeHintForColumn(1))
        self.assertEqual(table.viewport().width(), sum(widths))

        table.setColumnWidth(1, widths[1] + 40)
        widget._refresh_rows()
        area.hide()
        area.show()
        self.application.processEvents()
        self.assertEqual(widths[1] + 40, table.columnWidth(1))

    def test_blend_shape_picker_and_cell_edits_use_project_paths(self):
        """Applies the rigger preference to browsing and pasting at project folder boundaries."""
        project = RigProject()
        module = ModuleBlendShapes()
        project.add_to_modules(module)
        widget = AttrWidgetModuleBlendShapes(module=module, project=project)
        self.widgets = [widget]
        with tempfile.TemporaryDirectory() as root, patch(
            "gt.tools.auto_rigger.rig_framework.cmds.file", return_value="", create=True
        ):
            project.set_project_dir_path(root)
            inside = os.path.join(root, "shapes", "smile.SHP")
            outside = os.path.join(f"{root}_other", "blink.shp")
            with patch("gt.ui.file_dialog.file_dialog", return_value=[inside, outside]), patch.object(
                widget, "_convert_project_paths_enabled", return_value=True
            ):
                widget._add_files()
                sources = [entry["source"] for entry in module.import_list]
                self.assertEqual(["{project-dir}/shapes/smile.SHP", outside], sources)
                cell = widget.table.item(1, 0)
                cell.setText(inside)
                self.assertEqual("{project-dir}/shapes/smile.SHP", cell.text())
                self.assertEqual(cell.text(), module.import_list[1]["source"])
                cell.setText("face:smile")
                self.assertEqual("face:smile", module.import_list[1]["source"])
            with patch.object(widget, "_convert_project_paths_enabled", return_value=False):
                cell.setText(inside)
                self.assertEqual(inside, module.import_list[1]["source"])

    def test_blend_shape_source_menu_inserts_selected_token(self):
        """Replaces the selected part of a source path via the editor's right-click menu."""
        module = ModuleBlendShapes()
        widget = AttrWidgetModuleBlendShapes(module=module)
        self.widgets = [widget]
        widget._append_sources(["example/smile.shp"])
        item = widget.table.item(0, 0)
        widget.table.editItem(item)
        editor = widget.table.indexWidget(widget.table.indexFromItem(item))
        editor.setSelection(0, len("example"))

        def choose_project_dir(menu, position):
            """Chooses the project token from the menu shown at the requested position.

            Args:
                menu (QMenu): Editor context menu.
                position (QPoint): Screen position.

            Returns:
                QAction: Project directory action.
            """
            submenu = next(child for child in menu.findChildren(ui_qt.QtWidgets.QMenu)
                           if child.title() == "Insert Environment Variable")
            widget.source_delegate.closeEditor.emit(editor, ui_qt.QtWidgets.QAbstractItemDelegate.NoHint)
            return next(action for action in submenu.actions() if action.data() == "{project-dir}")

        with patch.object(module, "get_module_environment_variables", return_value={"{project-dir}": ""}), patch.object(
            ui_qt.QtWidgets.QMenu, "exec_", choose_project_dir
        ), patch.object(widget, "_convert_project_paths_enabled", return_value=False):
            editor.customContextMenuRequested.emit(ui_qt.QtCore.QPoint(1, 1))
        self.assertEqual("{project-dir}/smile.shp", module.import_list[0]["source"])

    def test_project_widget_defaults_to_disabled_pose_mode(self):
        """Shows Disabled for a new project's control rig pose mode."""
        self.widgets = []
        widget = AttrWidgetProject(project=RigProject())
        self.widgets.append(widget)
        expected = ControlRigPoseMode.DISABLED
        result = widget.control_pose_mode_combo.currentData()
        self.assertEqual(expected, result)

    def test_project_widget_control_pose_mode_label_uses_natural_width(self):
        """Keeps the mode label compact while the combo box receives extra width."""
        self.widgets = []
        widget = AttrWidgetProject(project=RigProject())
        self.widgets.append(widget)
        mode_label = widget.findChild(ui_qt.QtWidgets.QLabel, "control_pose_mode_label")
        expected = mode_label.sizeHint().width()
        result = mode_label.width()
        self.assertEqual(expected, result)

    def test_project_widget_view_pose_data_uses_callback(self):
        """Routes the stored-pose viewer action through the supplied callback."""
        self.widgets = []
        view_callback = MagicMock()
        widget = AttrWidgetProject(project=RigProject(), view_control_pose_func=view_callback)
        self.widgets.append(widget)
        view_button = widget.findChild(ui_qt.QtWidgets.QPushButton, "view_control_pose_button")
        view_button.click()
        view_callback.assert_called_once_with()

    def test_project_widget_control_pose_combo_updates_mode(self):
        """Routes combo changes through the supplied controller callback."""
        self.widgets = []
        project = RigProject()

        def set_mode(mode):
            """Updates the test project mode."""
            project.set_control_rig_pose_mode(mode)

        widget = AttrWidgetProject(project=project, control_pose_mode_func=set_mode)
        self.widgets.append(widget)
        custom_index = widget.control_pose_mode_combo.findData(ControlRigPoseMode.CUSTOM)
        widget.control_pose_mode_combo.setCurrentIndex(custom_index)
        expected = ControlRigPoseMode.CUSTOM
        result = project.get_control_rig_pose_mode()
        self.assertEqual(expected, result)


if __name__ == "__main__":
    unittest.main()
