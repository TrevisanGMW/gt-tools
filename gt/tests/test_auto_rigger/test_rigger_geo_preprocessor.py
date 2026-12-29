"""Tests for the Auto Rigger Geometry Preprocessor dialog."""

import sys
import unittest
from unittest.mock import patch

import gt.ui.qt_import as ui_qt
from gt.tools.auto_rigger import rigger_geo_preprocessor as geo_preprocessor
from gt.tools.auto_rigger.rig_framework import RigProject


class TestGeometryPreprocessorDefaults(unittest.TestCase):
    """Tests the default path fields of the Geometry Preprocessor dialog."""

    @classmethod
    def setUpClass(cls):
        """Creates a Qt application when one does not already exist."""
        application = ui_qt.QtWidgets.QApplication.instance()
        if not application:
            cls.application = ui_qt.QtWidgets.QApplication(sys.argv)
        else:
            cls.application = application

    def test_dialog_opens_with_project_path_placeholders(self):
        """The default texture and geometry paths keep their "{project-dir}" placeholders as text.

        They were written as f-strings, so opening the dialog raised
        "NameError: name 'project' is not defined".
        """
        # The status refresh reads project paths from disk and is not needed to check the defaults.
        with patch.object(geo_preprocessor.GeometryPreprocessor, "_refresh_compression_status"), \
                patch.object(geo_preprocessor.GeometryPreprocessor, "_refresh_texture_status"):
            dialog = geo_preprocessor.GeometryPreprocessor(project=RigProject())
        try:
            self.assertEqual("{project-dir}/textures", dialog.texture_target_path_widget.text())
            self.assertEqual("{project-dir}/geo/{project-name}.ma", dialog.geo_target_path_widget.text())
        finally:
            dialog.close()


if __name__ == "__main__":
    unittest.main()
