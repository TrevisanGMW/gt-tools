"""Qt regressions for the MetaHuman Manager variable browser."""

import os
import tempfile
import unittest
from unittest.mock import patch

from gt.core import env_vars
from gt.tools.metahuman_manager import metahuman_manager_constants as constants
from gt.tools.metahuman_manager.metahuman_manager_settings import Preferences, VariableViewer
from gt.tools.metahuman_manager.metahuman_manager_view import MetaHumanManagerView
from gt.ui import path_information, rich_tooltip
from gt.ui import qt_import as qt


class TestMetaHumanVariables(unittest.TestCase):
    """Checks full paths, reference filtering and changes of character."""

    @classmethod
    def setUpClass(cls):
        """Reuses the current Qt application."""
        cls.application = qt.QtWidgets.QApplication.instance() or qt.QtWidgets.QApplication([])

    def setUp(self):
        """Builds a browser with one used variable and one unavailable value."""
        self.values = {"package-dir": "D:/Characters/" + "LongFolder/" * 10 + "Example", "rig-project-dir": ""}
        sources = [{"label": "Body Rig", "data": {"Rig Project": "{package-dir}/rig.rig"}}]
        self.viewer = VariableViewer(None, lambda: self.values, lambda: env_vars.find_references(sources))
        self.viewer.setAttribute(qt.QtCore.Qt.WA_DontShowOnScreen)
        self.viewer.show()
        self.application.processEvents()

    def tearDown(self):
        """Closes the browser and processes pending layout updates."""
        self.viewer.close()
        self.viewer.deleteLater()
        self.application.processEvents()

    def test_long_value_and_refresh(self):
        """Keeps the complete selected path available across refreshes."""
        self.viewer.variable_table.selectRow(0)
        self.assertEqual("{package-dir}", self.viewer.get_token_for_row())
        self.assertIn(self.values["package-dir"], self.viewer.detail.toPlainText())
        self.values["package-dir"] = "D:/Characters/Another"
        self.viewer.refresh()
        self.assertIn(self.values["package-dir"], self.viewer.detail.toPlainText())

    def test_references_and_filter(self):
        """Shows the using field and excludes unreferenced variables."""
        self.viewer.show_references_checkbox.setChecked(True)
        self.viewer.used_only_checkbox.setChecked(True)
        self.viewer.variable_table.selectRow(0)
        self.assertEqual(1, self.viewer.reference_table.rowCount())
        self.assertTrue(self.viewer.variable_table.isRowHidden(1))
        self.viewer.used_only_checkbox.setChecked(False)
        self.viewer.filter_line_edit.setText("standalone")
        self.assertTrue(self.viewer.variable_table.isRowHidden(0))
        self.assertFalse(self.viewer.variable_table.isRowHidden(1))
        self.assertEqual("", self.viewer.detail.toPlainText())


class TestMetaHumanPreferences(unittest.TestCase):
    """Checks help, menu artwork and path reports in the real Qt widgets."""

    @classmethod
    def setUpClass(cls):
        """Creates or reuses the application."""
        cls.application = qt.QtWidgets.QApplication.instance() or qt.QtWidgets.QApplication([])

    def setUp(self):
        """Builds the preference editor with isolated settings."""
        self.window = MetaHumanManagerView()
        self.editor = Preferences(self.window, constants.DEFAULT_SETTINGS,
                                  lambda custom: {"custom-dir": custom}, lambda templates: {})

    def tearDown(self):
        """Closes widgets without saving settings."""
        self.editor.close()
        self.window.close()
        self.window.deleteLater()
        self.application.processEvents()

    def test_menu_icons_and_tooltips(self):
        """Requires visible icons and help for each preference, including startup choices."""
        for menu in (self.window.settings_menu, self.window.help_menu):
            for action in menu.actions():
                if not action.isSeparator():
                    self.assertFalse(action.icon().pixmap(16, 16).isNull(), action.text())
        for key, control in self.editor.controls.items():
            self.assertTrue(control.toolTip() or control.property(rich_tooltip.PROPERTY_TEXT), key)
        startup = self.editor.startup
        self.assertIn("Automatic", startup.property(rich_tooltip.PROPERTY_TEXT))
        for index in range(startup.count()):
            self.assertTrue(startup.itemData(index, qt.QtLib.ItemDataRole.ToolTipRole))

    def test_dollar_button(self):
        """Checks the highlighted report for a folder, a file and an unavailable variable."""
        with tempfile.TemporaryDirectory() as folder, patch.object(
            path_information.ui_python_output_view, "PythonOutputView"
        ) as output:
            project = os.path.join(folder, "example.rig")
            with open(project, "w", encoding="utf-8") as stream:
                stream.write("{}")
            directory = self.editor.controls["custom_dir"]
            directory.setText(folder)
            directory.info_button.click()
            output.assert_called_with(parent=self.editor, editable=False)
            report = output.return_value.set_python_output_text.call_args.args[0]
            self.assertIn("Exists: True\nDirectory: True\nFile: False", report)
            self.assertIn("Count: 1", report)
            self.assertIn(project, report)
            field = self.editor.controls["project_template"]
            field.setText("{custom-dir}/example.rig")
            field.info_button.click()
            report = output.return_value.set_python_output_text.call_args.args[0]
            self.assertIn("Configured Path:\n{custom-dir}/example.rig", report)
            self.assertIn(f"Parsed Path:\n{project}", report)
            self.assertIn("Exists: True\nDirectory: False\nFile: True", report)
            directory.clear()
            field.info_button.click()
            report = output.return_value.set_python_output_text.call_args.args[0]
            self.assertIn("{custom-dir} unavailable", report)
            self.assertIn("Exists: False", report)
