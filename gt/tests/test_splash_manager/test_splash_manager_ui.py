"""Isolated Qt regression checks for explicit saving and playback-mode sizing."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gt.tools.splash_manager import splash_manager_model as library
from gt.tools.splash_manager import splash_manager_runtime as runtime


class TestSplashManagerUi(unittest.TestCase):
    """Exercises user edits against a disposable Maya profile."""

    @classmethod
    def setUpClass(cls):
        """Creates an offscreen Qt application in mayapy."""
        try:
            from gt.ui import qt_import as qt
            from gt.tools.splash_manager.splash_manager_view import SplashManagerView
            from gt.tools.splash_manager.splash_manager_controller import SplashManagerController
        except ImportError as error:
            raise unittest.SkipTest("The manager window requires Maya's Qt bindings.") from error
        if qt.QtWidgets.QApplication.instance():
            raise unittest.SkipTest("Run window checks in a separate mayapy process.")
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.app = qt.QtWidgets.QApplication([])
        cls.qt = qt
        cls.view_class = SplashManagerView
        cls.controller_class = SplashManagerController

    def setUp(self):
        """Opens the manager on an isolated profile."""
        profile = tempfile.TemporaryDirectory()
        self.addCleanup(profile.cleanup)
        root = Path(profile.name)
        self.model = library.SplashManagerModel(root / "gt-tools" / "prefs", root)
        self.view = self.view_class()
        self.addCleanup(self.view.close)
        self.controller = self.controller_class(self.model, self.view)
        self.app.processEvents()

    def test_setup_menu_round_trip(self):
        """Exports a saved draft, checks cancellation and restores the view from the ZIP."""
        self.assertEqual(["Import Setup…", "Export Setup…"],
                         [action.text() for action in self.view.options.menu().actions()])
        self.assertLessEqual(self.view.options.width(), self.view.mode.height() + 8)
        dialogs = self.qt.QtWidgets.QFileDialog
        question = self.qt.QtWidgets.QMessageBox
        buttons = self.qt.QtLib.StandardButton
        target = self.model.file.parent.parent / "sample.zip"
        self.view.mode.setCurrentText("In Order")
        with patch.object(dialogs, "getSaveFileName", return_value=(str(target), "")), patch.object(
                question, "question", side_effect=[buttons.Cancel, buttons.Yes]):
            self.view.export_setup.trigger()
            self.assertFalse(target.exists())
            self.assertTrue(self.controller.has_changes())
            self.view.export_setup.trigger()
        self.assertTrue(target.is_file(), self.view.status.text())
        self.assertFalse(self.controller.has_changes())
        self.view.mode.setCurrentText("Shuffle")
        self.view.save_changes.click()
        with patch.object(dialogs, "getOpenFileName", return_value=(str(target), "")), patch.object(
                question, "question", side_effect=[buttons.Cancel, buttons.Yes]):
            self.view.import_setup.trigger()
            self.assertEqual("Shuffle", self.view.mode.currentText())
            self.assertFalse((self.model.library_dir / "backups").exists())
            self.view.import_setup.trigger()
        self.assertIn("Backup saved", self.view.status.text())
        self.assertEqual("In Order", self.view.mode.currentText())
        self.assertEqual("In Order", self.model.read()["settings"]["mode"])
        self.assertFalse(self.controller.has_changes())

    def test_changes_wait_for_save(self):
        """Checking, previewing, refreshing and selecting a mode must never publish a splash."""
        with patch.object(runtime, "synchronize", wraps=runtime.synchronize) as sync:
            self.view.enabled.click()
            self.view.mode.setCurrentText("Fixed Image")
            self.view.fixed.setCurrentIndex(self.view.fixed.findData("bundled/robot_workshop.png"))
            self.view.original.click()
            self.view.refresh.click()
            self.view.play.click()
            self.view.play.click()
            self.assertEqual(0, sync.call_count)
            self.assertEqual("Unsaved Changes", self.view.activity.text())
            self.assertFalse(self.model.file.exists())
            self.view.save_changes.click()
            self.assertEqual(1, sync.call_count)
            self.assertEqual("Active", self.view.activity.text())
            self.assertEqual("bundled/robot_workshop.png", self.model.read()["next"])
            self.view.enabled.click()
            self.assertTrue(self.model.read()["settings"]["enabled"])
            self.view.save_changes.click()
            self.assertEqual("Inactive", self.view.activity.text())
            self.assertEqual([], list(self.model.icons.iterdir()))

    def test_logo_and_zoom_preview_matches_saved_splash(self):
        """Exercises edits, publication and reload through the normal UI controls."""
        key = self.controller.selected_key()
        source = self.controller.paths[key]
        original_digest = runtime.file_digest(source)
        editor = self.view.logos
        self.assertFalse(self.view.adjustments.content_widget.isVisible())
        self.view.adjustments.header_button.click()
        self.assertTrue(self.view.adjustments.content_widget.isVisible())
        self.assertFalse(editor.visible_logo.isChecked())
        self.assertEqual((0, 0), (editor.horizontal.value(), editor.vertical.value()))
        self.assertFalse(self.view.horizontal.isEnabled())
        self.assertFalse(self.view.vertical.isEnabled())
        self.view.zoom.setValue(200)
        self.view.rotation.setValue(-27)
        self.assertTrue(self.view.horizontal.isEnabled())
        self.assertTrue(self.view.vertical.isEnabled())
        self.view.horizontal.setValue(100)
        self.view.vertical.setValue(0)
        self.view.vignette.setValue(65)
        self.view.softness.setValue(83)
        self.view.tabs.setCurrentWidget(editor)
        editor.visible_logo.click()
        next(action for action in editor.template_menu.actions() if action.text() == "Middle Right").trigger()
        self.assertFalse(editor.shadow_softness.isEnabled())
        editor.logo_size.setValue(145)
        editor.shadow.click()
        self.assertTrue(editor.shadow_softness.isEnabled())
        editor.shadow_softness.setValue(77)
        editor.brand.setCurrentText("Autodesk")
        self.assertEqual(100, editor.logo_size.value())
        self.assertFalse(editor.shadow_softness.isEnabled())
        self.assertFalse(editor.visible_logo.isChecked())
        self.assertEqual((100, 100), (editor.horizontal.value(), editor.vertical.value()))
        editor.visible_logo.click()
        editor.horizontal.setValue(36)
        editor.vertical.setValue(72)
        self.assertIn("+2 Logos", self.view.caption.text())
        self.assertIn("+ Edits", self.view.caption.text())
        preview = self.view.preview.image
        self.assertFalse(self.model.file.exists())
        self.assertFalse(self.model.icons.exists())
        self.view.enabled.click()
        self.view.save_changes.click()
        published = runtime.read_image(self.model.icons / "MayaStartupImage.png")
        pixel_format = self.qt.QtGui.QImage.Format_RGB32
        self.assertEqual(preview.convertToFormat(pixel_format), published.convertToFormat(pixel_format))
        self.assertEqual(original_digest, runtime.file_digest(source))
        self.controller.load(selected=key)
        self.assertEqual([100, 0, 200, -27], self.model.read()["settings"]["framing"][key])
        self.assertEqual(-27, self.view.rotation.value())
        self.assertEqual("200%", self.view.zoom_value.text())
        self.assertTrue(editor.visible_logo.isChecked())
        self.assertEqual((36, 72), (editor.horizontal.value(), editor.vertical.value()))
        self.assertEqual(65, self.view.vignette.value())
        self.assertEqual(83, self.view.softness.value())
        editor.brand.setCurrentText("Maya")
        self.assertEqual((100, 50), (editor.horizontal.value(), editor.vertical.value()))
        self.assertTrue(editor.shadow.isChecked())
        self.assertEqual(145, editor.logo_size.value())
        self.assertEqual(77, editor.shadow_softness.value())
        self.assertTrue(editor.visible_logo.isChecked())
        self.assertEqual(preview, self.view.preview.image)

        runtime.import_images(self.model, [source])
        self.controller.refresh_library()
        self.controller.populate(f"user/{source.name}")
        self.assertEqual(100, self.view.zoom.value())
        self.assertEqual(0, self.view.rotation.value())
        self.assertEqual(100, editor.logo_size.value())
        self.assertFalse(editor.visible_logo.isChecked())
        self.assertEqual(0, self.view.vignette.value())
        self.assertFalse(self.view.softness.isEnabled())
        self.assertNotIn("+", self.view.caption.text())
        editor.brand.setCurrentText("Autodesk")
        self.assertFalse(editor.visible_logo.isChecked())
        with patch.object(runtime, "original_preview_path", return_value=source):
            self.view.original.click()
            self.controller.populate(library.ORIGINAL)
            self.assertFalse(self.view.zoom.isEnabled())
            self.assertFalse(self.view.rotation.isEnabled())
            self.assertFalse(editor.visible_logo.isEnabled())
            self.assertEqual(runtime.read_image(source), self.view.preview.image)

    def test_custom_logo_library_and_per_image_save(self):
        """Imports a shared asset once, then saves independent selections and positions."""
        key = self.controller.selected_key()
        source = self.controller.paths[key]
        runtime.import_images(self.model, [source])
        self.controller.refresh_library()
        self.controller.populate(key)
        self.view.adjustments.header_button.click()
        editor = self.view.logos
        self.view.tabs.setCurrentWidget(editor)
        editor.brand.setCurrentText("Custom")
        self.assertFalse(editor.visible_logo.isEnabled())
        external = self.model.file.parent / "studio.png"
        image = self.qt.QtGui.QImage(12, 9, self.qt.QtGui.QImage.Format_ARGB32)
        image.fill(self.qt.QtGui.QColor("cyan"))
        self.assertTrue(image.save(str(external)))
        with patch.object(self.qt.QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(external), "")):
            editor.import_button.click()
        external.unlink()
        next(action for action in editor.template_menu.actions() if action.text() == "Center").trigger()
        self.assertEqual("studio.png", editor.asset.currentData())
        self.assertTrue(editor.visible_logo.isChecked())
        self.assertFalse(self.model.file.exists())

        second = f"user/{source.name}"
        self.controller.populate(second)
        self.assertFalse(editor.visible_logo.isChecked())
        editor.asset.setCurrentIndex(editor.asset.findData("studio.png"))
        editor.horizontal.setValue(13)
        editor.vertical.setValue(29)
        self.view.mode.setCurrentText("Fixed Image")
        self.view.fixed.setCurrentIndex(self.view.fixed.findData(second))
        self.view.enabled.click()
        self.view.save_changes.click()
        styles = self.model.read()["settings"]["appearance"]
        self.assertEqual([50, 50], styles[key]["custom"]["position"])
        self.assertEqual([13, 29], styles[second]["custom"]["position"])
        self.assertEqual(["studio.png"], self.model.logo_files())
        frame = runtime.read_image(self.model.icons / "MayaStartupImage.png")
        self.assertEqual(self.qt.QtGui.QColor("cyan"), frame.pixelColor(155, 170))
        self.controller.load(selected=second)
        self.assertEqual("studio.png", editor.asset.currentData())
        self.assertEqual(29, editor.vertical.value())
        self.view.play.click()
        self.assertFalse(self.view.tabs.isEnabled())
        self.view.play.click()
        self.assertTrue(self.view.tabs.isEnabled())
        runtime.synchronize(self.model, remove_key=second)
        remaining = self.model.read()["settings"]["appearance"]
        self.assertNotIn(second, remaining)
        self.assertEqual("studio.png", remaining[key]["custom_file"])
        self.assertEqual(["studio.png"], self.model.logo_files())

    def test_delete_shared_logo_confirms_and_preserves_draft(self):
        """Removes only the managed logo and its references, leaving unrelated draft edits."""
        source = next(iter(self.controller.paths.values()))
        runtime.import_images(self.model, [source])
        filename = runtime.import_logo(self.model, source)
        keys = list(self.model.library())
        styles = {key: {"custom_file": filename, "custom": {"enabled": True}} for key in keys}
        settings = {"enabled": True, "fixed": keys[0], "mode": "Fixed Image", "appearance": styles}
        runtime.synchronize(self.model, settings)
        self.controller.load(selected=keys[0])
        self.view.adjustments.header_button.click()
        editor = self.view.logos
        self.view.tabs.setCurrentWidget(editor)
        editor.brand.setCurrentText("Custom")
        self.view.zoom.setValue(141)
        self.assertIn("+1 Logo", self.view.caption.text())
        buttons = self.qt.QtLib.StandardButton
        dialog = self.qt.QtWidgets.QMessageBox
        with patch.object(dialog, "question", return_value=buttons.No):
            editor.delete_button.click()
        self.assertEqual([filename], self.model.logo_files())
        with patch.object(dialog, "question", return_value=buttons.Yes):
            editor.delete_button.click()
        self.assertEqual([], self.model.logo_files())
        self.assertTrue(source.is_file())
        self.assertTrue((self.model.user_dir / source.name).is_file())
        self.assertFalse(editor.delete_button.isEnabled())
        self.assertEqual(141, self.view.zoom.value())
        self.assertNotIn("Logo", self.view.caption.text())
        self.assertIn("+ Edits", self.view.caption.text())
        saved = self.model.read()["settings"]
        self.assertFalse(saved["framing"])
        for key in keys:
            self.assertEqual("", saved["appearance"][key]["custom_file"])
            self.assertFalse(saved["appearance"][key]["custom"]["enabled"])
        published = runtime.read_image(self.model.icons / "MayaStartupImage.png")
        expected = runtime.render_sizes(runtime.read_image(source))[""]
        self.assertEqual(self.qt.QtGui.QImage.fromData(expected), published)

    def test_original_checkbox_controls_playback(self):
        """Excludes the visible original from previews and playback and restores its saved check state."""
        self.view.original.setChecked(True)
        self.controller.populate(library.ORIGINAL)
        item = self.view.images.currentItem()
        checked = self.qt.QtLib.CheckState.Checked
        unchecked = self.qt.QtLib.CheckState.Unchecked
        self.assertEqual(checked, item.checkState(0))
        item.setCheckState(0, unchecked)
        self.assertNotIn(library.ORIGINAL, self.controller.preview_sequence())
        self.assertEqual(-1, self.view.fixed.findData(library.ORIGINAL))
        self.view.original.setChecked(False)
        self.view.original.setChecked(True)
        self.view.enabled.click()
        self.view.save_changes.click()
        self.controller.load(selected=library.ORIGINAL)
        item = self.view.images.currentItem()
        self.assertEqual(unchecked, item.checkState(0))
        self.assertEqual([library.ORIGINAL], self.model.read()["settings"]["excluded"])
        self.assertEqual("bundled/robot_workshop.png", self.model.read()["next"])
        item.setCheckState(0, checked)
        self.assertIn(library.ORIGINAL, self.controller.preview_sequence())
        self.view.save_changes.click()
        self.assertEqual([], self.model.read()["settings"]["excluded"])

    def test_context_rename_waits_for_save_and_preserves_selection(self):
        """Renames the managed copy on save, preserving the source, fixed selection and framing."""
        source = self.model.bundled_dir / "robot_workshop.png"
        runtime.import_images(self.model, [source])
        self.view.refresh.click()
        self.view.original.click()
        self.view.mode.setCurrentText("Fixed Image")
        key = f"user/{source.name}"
        self.view.fixed.setCurrentIndex(self.view.fixed.findData(key))
        self.view.zoom.setValue(150)
        self.view.horizontal.setValue(28)
        self.view.vertical.setValue(65)
        self.view.enabled.click()
        imported = self.model.user_dir / source.name
        renamed = self.model.user_dir / "Workshop Detail.png"
        new_key = f"user/{renamed.name}"
        content = source.read_bytes()
        tree = self.view.images
        self.controller.context_menu(tree.visualItemRect(tree.currentItem()).center())
        rename = next(action for action in self.view.menu.actions() if action.text() == "Rename…")
        self.assertTrue(rename.isEnabled())
        with patch.object(self.qt.QtWidgets.QInputDialog, "getText", return_value=("  Workshop Detail  ", True)):
            rename.trigger()
        self.view.menu.close()
        self.assertEqual("Workshop Detail", tree.currentItem().text(0))
        self.assertEqual(key, self.view.fixed.currentData())
        self.assertIn("Workshop Detail", self.view.fixed.currentText())
        self.assertIn("Workshop Detail", self.view.caption.text())
        self.assertEqual("Unsaved Changes", self.view.activity.text())
        self.assertFalse(self.model.file.exists())
        self.assertTrue(imported.is_file())
        self.assertFalse(renamed.exists())
        self.view.save_changes.click()
        self.controller.load()
        state = self.model.read()
        self.assertEqual({}, state["settings"]["display_names"])
        self.assertEqual({new_key: [28, 65, 150]}, state["settings"]["framing"])
        self.assertEqual(150, self.view.zoom.value())
        self.assertEqual(new_key, state["settings"]["fixed"])
        self.assertEqual(new_key, state["next"])
        self.assertEqual(new_key, self.view.fixed.currentData())
        self.assertFalse(imported.exists())
        self.assertEqual(content, renamed.read_bytes())
        self.assertEqual(content, source.read_bytes())
        self.assertEqual("Workshop Detail", tree.currentItem().text(0))
        for text, accepted in (("Cancelled", False), ("   ", True)):
            with patch.object(self.qt.QtWidgets.QInputDialog, "getText", return_value=(text, accepted)):
                self.controller.rename_image(new_key)
            self.assertEqual("Workshop Detail", tree.currentItem().text(0))
        with patch.object(self.qt.QtWidgets.QInputDialog, "getText", return_value=(source.stem, True)):
            self.controller.rename_image(new_key)
        self.view.save_changes.click()
        self.assertTrue(imported.is_file())
        self.assertFalse(renamed.exists())
        self.assertEqual(key, self.model.read()["settings"]["fixed"])

    def test_built_in_images_keep_their_names(self):
        """Protects package and original titles in saved profiles and in both rename entry points."""
        package_key = "bundled/robot_workshop.png"
        custom_key = "user/robot_workshop.png"
        names = {package_key: "Old Package Alias", library.ORIGINAL: "Old Maya Alias", custom_key: "Custom Alias"}
        self.model.write({"settings": {"original": True, "display_names": names}})
        self.controller.load()
        self.app.processEvents()
        tree = self.view.images
        with patch.object(self.qt.QtWidgets.QInputDialog, "getText") as prompt:
            for row, (key, title) in enumerate(((package_key, "Robot Workshop"), (library.ORIGINAL, "Original Maya"))):
                item = tree.topLevelItem(row)
                self.assertEqual(title, item.text(0))
                self.controller.context_menu(tree.visualItemRect(item).center())
                rename = next(action for action in self.view.menu.actions() if action.text() == "Rename…")
                self.assertFalse(rename.isEnabled())
                self.view.menu.close()
                self.controller.rename_image(key)
            prompt.assert_not_called()
        runtime.synchronize(self.model, {"display_names": names})
        self.assertEqual({custom_key: "Custom Alias"}, self.model.read()["settings"]["display_names"])

    def test_save_rechecks_filename_conflicts(self):
        """Keeps both files when a destination appears after editing and allows a different name on retry."""
        source = self.model.bundled_dir / "robot_workshop.png"
        runtime.import_images(self.model, [source])
        self.controller.refresh_library()
        key = f"user/{source.name}"
        with patch.object(self.qt.QtWidgets.QInputDialog, "getText", return_value=("Scene", True)):
            self.controller.rename_image(key)
        destination = self.model.user_dir / "Scene.png"
        destination.write_bytes(b"another file")
        self.view.save_changes.click()
        self.assertIn("already exists", self.view.status.text())
        self.assertEqual("Unsaved Changes", self.view.activity.text())
        self.assertEqual(b"another file", destination.read_bytes())
        self.assertTrue((self.model.user_dir / source.name).is_file())
        with patch.object(self.qt.QtWidgets.QInputDialog, "getText", return_value=("Studio.png", True)):
            self.controller.rename_image(key)
        self.view.save_changes.click()
        self.assertEqual("Inactive", self.view.activity.text())
        self.assertEqual(source.read_bytes(), (self.model.user_dir / "Studio.png").read_bytes())
        self.assertFalse((self.model.user_dir / source.name).exists())
        self.assertEqual(b"another file", destination.read_bytes())

    def test_mode_and_brand_text_fit_with_scaled_fonts(self):
        """Measures the edit fields after live font and layout changes."""
        self.view.adjustments.header_button.click()
        self.view.tabs.setCurrentWidget(self.view.logos)
        self.view.logos.visible_logo.click()
        choices = ((self.view.mode, "Fixed Image"), (self.view.logos.brand, "Autodesk"))
        for combo, label in choices:
            combo.setCurrentText(label)
            for point_size in (10, 16, 22):
                with self.subTest(label=label, point_size=point_size):
                    font = combo.font()
                    font.setPointSize(point_size)
                    combo.setFont(font)
                    self.view.resize(720, 480)
                    self.app.processEvents()
                    option = self.qt.QtWidgets.QStyleOptionComboBox()
                    combo.initStyleOption(option)
                    style = self.qt.QtWidgets.QStyle
                    field = combo.style().subControlRect(style.CC_ComboBox, option, style.SC_ComboBoxEditField, combo)
                    self.assertGreaterEqual(field.width(), combo.fontMetrics().boundingRect(label).width() + 4)
