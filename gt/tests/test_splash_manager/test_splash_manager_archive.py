"""Regression tests for portable setups and local replacement safety."""

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from gt.tools.splash_manager import splash_manager_archive as archive
from gt.tools.splash_manager import splash_manager_model as library
from gt.tools.splash_manager import splash_manager_runtime as runtime
from gt.tools.splash_manager import splash_manager_transfer as transfer


class TestSetupArchive(unittest.TestCase):
    """Exercises archive validation without Maya or Qt."""

    def setUp(self):
        """Builds independent temporary source and staging directories."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.source = library.SplashManagerModel(root / "source", root, root / "package")
        self.staged = library.SplashManagerModel(root / "staged", root, root / "package")
        self.path = root / "setup.zip"
        self.settings = library.default_settings()
        self.check = Mock()

    def test_portable_settings_and_assets(self):
        """Includes disabled artwork and unused logos without local paths or playback data."""
        self.source.user_dir.mkdir(parents=True)
        self.source.logo_dir.mkdir()
        self.source.bundled_dir.mkdir()
        (self.source.bundled_dir / "sample.png").write_bytes(b"package")
        (self.source.user_dir / "ocean.jpg").write_bytes(b"image")
        (self.source.logo_dir / "studio.png").write_bytes(b"logo")
        (self.source.user_dir / "notes.txt").write_text("personal")
        key = "user/ocean.jpg"
        self.settings.update(
            order=[key, "bundled/sample.png", library.ORIGINAL], excluded=[key], fixed=key,
            display_names={key: "Océan"}, framing={key: [30, 40, 150, -30]},
            appearance={key: {"vignette": 45, "maya": {"position": [77, 22], "shadow": True}}},
        )
        archive.write_setup(self.source, dict(self.settings, owned={}, next=key), self.path, self.check)
        with zipfile.ZipFile(self.path) as setup:
            self.assertEqual({"manifest.json", "settings.json", "images/ocean.jpg", "logos/studio.png"},
                             set(setup.namelist()))
            self.assertEqual("splash_manager", json.loads(setup.read("manifest.json"))["format"])
            self.assertEqual(self.settings, json.loads(setup.read("settings.json")))
        self.staged.bundled_dir = self.path.parent / "different_package"
        settings, counts, missing = archive.read_setup(self.path, self.staged, self.check)
        self.assertEqual(self.settings, settings)
        self.assertEqual({"image_count": 1, "logo_count": 1}, counts)
        self.assertEqual(["bundled/sample.png"], missing)
        self.assertEqual(b"image", (self.staged.user_dir / "ocean.jpg").read_bytes())
        self.assertEqual(b"logo", (self.staged.logo_dir / "studio.png").read_bytes())

    def test_invalid_members_and_metadata(self):
        """Rejects unsafe names, damaged settings, mismatched counts and unsupported versions."""
        manifest = dict(format="splash_manager", version=1, image_count=0, logo_count=0)
        for names, changes, fields in (
            (["images/../other.png"], {}, {}), (["logos/C:drive.png"], {}, {}),
            (["images/CON.png"], {}, {}), (["unknown.txt"], {}, {}),
            (["images/one.png", "images/ONE.png"], {}, {}),
            ([], {"version": 2}, {}), ([], {"format": "unknown"}, {}), ([], {"image_count": 1}, {}),
            ([], {}, {"fixed": "../other.png"}), ([], {}, {"order": [None]}),
            ([], {}, {"appearance": {"user/logo.png": {"custom_file": "../logo.png"}}}),
            ([], {}, {"appearance": {"user/logo.png": {"custom": {"size": "invalid"}}}}),
            ([], {}, {"framing": {"user/logo.png": ["bad", 0]}}), ([], {}, {"owned": {}}),
        ):
            with self.subTest(names=names, changes=changes, fields=fields):
                with zipfile.ZipFile(self.path, "w") as setup:
                    setup.writestr("manifest.json", json.dumps(dict(manifest, **changes)))
                    setup.writestr("settings.json", json.dumps(dict(self.settings, **fields)))
                    for name in names:
                        setup.writestr(name, b"image")
                with self.assertRaises(ValueError):
                    archive.read_setup(self.path, self.staged, self.check)
                self.assertFalse(self.staged.library_dir.exists())
        self.path.write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            archive.read_setup(self.path, self.staged, self.check)

    def test_export_failure_preserves_existing_zip(self):
        """Protects previous exports from accidental and partial replacement."""
        self.path.write_bytes(b"previous")
        with self.assertRaises(FileExistsError):
            archive.write_setup(self.source, self.settings, self.path, self.check)
        self.source.user_dir.mkdir(parents=True)
        (self.source.user_dir / "invalid.png").write_bytes(b"bad")
        self.check.side_effect = ValueError("Unreadable")
        with self.assertRaises(ValueError):
            archive.write_setup(self.source, self.settings, self.path, self.check, overwrite=True)
        self.assertEqual(b"previous", self.path.read_bytes())


class TestSetupTransfer(unittest.TestCase):
    """Exercises real Qt decoding and publication against disposable Maya profiles."""

    @classmethod
    def setUpClass(cls):
        """Loads Maya's Qt bindings only for runtime tests."""
        try:
            from gt.ui.qt_import import QtGui
        except ImportError as error:
            raise unittest.SkipTest("Requires Qt image support.") from error
        cls.gui = QtGui

    def setUp(self):
        """Creates profiles with distinct artwork sharing a filename."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.path = root / "transfer.zip"
        self.source = library.SplashManagerModel(root / "source" / "prefs", root / "source")
        self.target = library.SplashManagerModel(root / "target" / "prefs", root / "target")
        self.key = "user/view.png"
        image = self.gui.QImage(80, 50, self.gui.QImage.Format_RGB32)
        for model, color in ((self.source, "blue"), (self.target, "red")):
            model.user_dir.mkdir(parents=True)
            image.fill(self.gui.QColor(color))
            self.assertTrue(image.save(str(model.user_dir / "view.png")))
        self.source.logo_dir.mkdir()
        self.assertTrue(image.save(str(self.source.logo_dir / "mark.png")))
        (self.target.user_dir / "local.png").write_bytes((self.target.user_dir / "view.png").read_bytes())
        (self.target.user_dir / "notes.txt").write_text("keep")
        style = {"custom_file": "mark.png", "custom": {"enabled": True, "size": 125, "shadow": True}}
        self.settings = dict(library.default_settings(), mode="Fixed Image", enabled=True, fixed=self.key,
                             package=False, appearance={self.key: style}, framing={self.key: [30, 80, 120]})
        self.source.write(dict(settings=self.settings, remaining=["old"], owned={"foreign": ["invalid"]}))
        transfer.export_setup(self.source, self.path)

    def replace(self):
        """Applies the validated archive.

        Returns:
            Path: Backup ZIP.
        """
        with transfer.preview_setup(self.target, self.path) as (staged, settings, counts, missing):
            self.assertEqual([], missing)
            backup, warning = transfer.replace_setup(self.target, staged, settings)
            self.assertEqual("", warning)
            return backup

    def test_replacement_and_backup_restore(self):
        """Replaces collisions, renders locally and restores the original from the ZIP."""
        previous = (self.target.user_dir / "view.png").read_bytes()
        backup = self.replace()
        state = self.target.read()
        self.assertEqual(self.settings, state["settings"])
        self.assertEqual(self.key, state["next"])
        self.assertEqual([], state["remaining"])
        self.assertEqual(set(runtime.TARGETS), set(state["owned"]))
        self.assertFalse((self.target.user_dir / "local.png").exists())
        self.assertEqual("keep", (self.target.user_dir / "notes.txt").read_text())
        self.assertEqual((self.source.user_dir / "view.png").read_bytes(),
                         (self.target.user_dir / "view.png").read_bytes())
        self.assertEqual(["mark.png"], self.target.logo_files())
        self.path = backup
        self.replace()
        self.assertEqual(library.default_settings(), self.target.read()["settings"])
        self.assertEqual(previous, (self.target.user_dir / "view.png").read_bytes())
        self.assertTrue((self.target.user_dir / "local.png").exists())
        self.assertEqual([], self.target.logo_files())
        self.assertEqual([], list(self.target.icons.iterdir()))

    def test_rollback_after_publication(self):
        """Restores preferences, managed files and exact generated icons after a late failure."""
        runtime.synchronize(self.target, dict(enabled=True, mode="Fixed Image", fixed=self.key))
        before = self.target.file.read_bytes()
        icons = {path.name: path.read_bytes() for path in self.target.icons.iterdir()}
        original = (self.target.user_dir / "view.png").read_bytes()
        publish = runtime.stage

        def fail_after_stage(model, state, images):
            """Simulates a failure after publishing all startup sizes.

            Args:
                model (SplashManagerModel): Destination profile.
                state (dict): Pending local ownership journal.
                images (dict): Rendered startup files.
            """
            publish(model, state, images)
            raise OSError("Simulated failure")

        with patch.object(runtime, "stage", side_effect=fail_after_stage), self.assertRaisesRegex(OSError, "Simulated"):
            self.replace()
        self.assertEqual(before, self.target.file.read_bytes())
        self.assertEqual(icons, {path.name: path.read_bytes() for path in self.target.icons.iterdir()})
        self.assertEqual(original, (self.target.user_dir / "view.png").read_bytes())
        self.assertTrue((self.target.user_dir / "local.png").exists())
        self.assertEqual([], self.target.logo_files())

    def test_foreign_startup_image(self):
        """Never imports another computer's permission to overwrite local icons."""
        self.target.icons.mkdir(parents=True)
        existing = self.target.icons / next(iter(runtime.TARGETS))
        existing.write_bytes(b"local")
        with self.assertRaisesRegex(ValueError, "Existing splash"):
            self.replace()
        self.assertEqual(b"local", existing.read_bytes())
        self.assertFalse(self.target.file.exists())

    def test_changed_artwork_during_backup(self):
        """Preserves a newer external edit when it differs from the backup."""
        path = self.target.user_dir / "view.png"
        write_setup = archive.write_setup

        def change_file(*args, **kwargs):
            """Changes an image after the snapshot has been saved.

            Args:
                *args: Positional archive writer arguments.
                **kwargs: Named archive writer arguments.

            Returns:
                dict: Hashes of the files captured before the change.
            """
            digests = write_setup(*args, **kwargs)
            path.write_bytes(b"newer external edit")
            return digests

        with patch.object(archive, "write_setup", side_effect=change_file), self.assertRaisesRegex(
                OSError, "changed during backup"):
            self.replace()
        self.assertEqual(b"newer external edit", path.read_bytes())
        self.assertTrue((self.target.user_dir / "local.png").exists())
        self.assertFalse(self.target.file.exists())

    def test_locked_profile(self):
        """Refuses a second writer before either transfer changes files."""
        from gt.ui.qt_import import QtCore

        with patch.object(QtCore, "QLockFile") as lock:
            lock.return_value.tryLock.return_value = False
            with self.assertRaisesRegex(OSError, "Another Maya session"):
                self.replace()
            with self.assertRaisesRegex(OSError, "Another Maya session"):
                transfer.export_setup(self.source, self.path, overwrite=True)
        self.assertFalse(self.target.file.exists())
        self.assertFalse((self.target.library_dir / "backups").exists())

    def test_invalid_image(self):
        """Rejects corrupt artwork before touching the destination."""
        (self.source.user_dir / "view.png").write_bytes(b"bad image")
        archive.write_setup(self.source, self.settings, self.path, Mock(), overwrite=True)
        with self.assertRaisesRegex(ValueError, "Cannot read"):
            self.replace()
        self.assertFalse(self.target.file.exists())
        self.assertTrue((self.target.user_dir / "local.png").exists())
