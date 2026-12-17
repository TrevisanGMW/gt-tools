"""Tests shared rotation, lossless restoration and interrupted staging in isolated folders."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gt.tools.splash_manager import splash_manager_appearance as appearance
from gt.tools.splash_manager import splash_manager_model as library
from gt.tools.splash_manager import splash_manager_rename as file_rename
from gt.tools.splash_manager import splash_manager_render as render
from gt.tools.splash_manager import splash_manager_runtime as runtime


class TestSplashLibrary(unittest.TestCase):
    """Exercises the shared library without importing Maya or Qt."""

    def setUp(self):
        """Creates a disposable unversioned application directory."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        bundled = self.root / "bundled"
        bundled.mkdir()
        for name in ("amber_orbit.png", "teal_heron.png"):
            (bundled / name).touch()
        self.model = library.SplashManagerModel(self.root / "gt-tools" / "prefs", self.root, bundled)

    def test_flat_library_and_order(self):
        """Discovers bundled and custom images with independent IDs even when filenames match."""
        self.model.user_dir.mkdir(parents=True)
        (self.model.user_dir / "amber_orbit.png").touch()
        (self.model.user_dir / "notes.txt").touch()
        expected = ["user/amber_orbit.png", "bundled/amber_orbit.png", "bundled/teal_heron.png"]
        self.assertEqual(expected, list(self.model.library(expected[:1])))

    def test_shuffle_cycle(self):
        """Plays each checked entry and the original once per shuffle cycle."""
        settings = dict(library.default_settings(), original=True, excluded=["unused"])
        entries = dict(first=None, second=None, unused=None)
        previous, bag, history = "", [], []
        for _ in range(6):
            previous, bag = library.choose_next(settings, entries, previous, bag)
            history.append(previous)
        for cycle in (history[:3], history[3:]):
            self.assertEqual({"first", "second", library.ORIGINAL}, set(cycle))
        self.assertNotEqual(history[2], history[3])

    def test_rename_keeps_position_and_shuffle_state(self):
        """Preserves playback references, including on a case-only filename change."""
        self.model.user_dir.mkdir(parents=True)
        (self.model.user_dir / "detail.JPG").write_bytes(b"detail")
        (self.model.user_dir / "scene.png").write_bytes(b"scene")
        old, new = "user/detail.JPG", "user/Detail.JPG"
        state = self.model.read()
        state["settings"].update(order=[old, "user/scene.png"], excluded=[old], fixed=old, framing={old: [72, 0]})
        state["settings"]["appearance"][old] = {"vignette": 30, "maya": {"enabled": True, "position": [12, 73]}}
        state.update(next=old, remaining=["user/scene.png", old])
        moves = file_rename.plan_renames(self.model, {old: "Detail.JPG"})
        file_rename.commit_renames(self.model, state, moves)
        saved = self.model.read()
        self.assertEqual(["Detail.JPG", "scene.png"], sorted(path.name for path in self.model.user_dir.iterdir()))
        self.assertEqual([new, "user/scene.png"], saved["settings"]["order"][:2])
        self.assertEqual([new], saved["settings"]["excluded"])
        self.assertEqual({new: [72, 0]}, saved["settings"]["framing"])
        self.assertEqual({new: {"vignette": 30, "maya": {"enabled": True, "position": [12, 73]}}},
                         saved["settings"]["appearance"])
        self.assertEqual(new, saved["settings"]["fixed"])
        self.assertEqual(new, saved["next"])
        self.assertEqual(["user/scene.png", new], saved["remaining"])

    def test_conflicting_or_invalid_renames_preserve_files(self):
        """Rejects path changes, protected entries, reserved names and conflicting destinations."""
        self.model.user_dir.mkdir(parents=True)
        for name in ("first.png", "second.png"):
            (self.model.user_dir / name).write_bytes(name.encode())
        first, second = "user/first.png", "user/second.png"
        for requests in (
            {first: "SECOND.png"}, {first: "new.png", second: "New.png"},
            {first: "../outside.png"}, {first: "NUL.png"}, {first: "other.jpg"},
            {"user/../first.png": "new.png"}, {"bundled/first.png": "new.png"}, {library.ORIGINAL: "new.png"},
        ):
            with self.subTest(requests=requests), self.assertRaises(ValueError):
                file_rename.plan_renames(self.model, requests)
        self.assertFalse(self.model.file.exists())
        self.assertEqual(b"first.png", (self.model.user_dir / "first.png").read_bytes())
        self.assertEqual(b"second.png", (self.model.user_dir / "second.png").read_bytes())

    def test_interrupted_rename_recovers_original_filenames(self):
        """Restores the saved playlist when a multi-file rename is interrupted before committing preferences."""
        self.model.user_dir.mkdir(parents=True)
        for name in ("one.png", "two.png"):
            (self.model.user_dir / name).write_bytes(name.encode())
        state = self.model.read()
        state["settings"]["fixed"] = "user/one.png"
        self.model.write(state)
        moves = file_rename.plan_renames(self.model, {"user/one.png": "first.png", "user/two.png": "second.png"})
        move = file_rename.move_file

        def interrupt(source, target):
            """Simulates the process exiting during the second rename.

            Args:
                source (Path): Existing image.
                target (Path): Requested filename.
            """
            if source.name == "two.png":
                raise KeyboardInterrupt
            move(source, target)

        with mock.patch.object(file_rename, "move_file", side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            file_rename.commit_renames(self.model, state, moves)
        file_rename.recover_renames(self.model, self.model.read())
        self.assertEqual(["one.png", "two.png"], sorted(path.name for path in self.model.user_dir.iterdir()))
        self.assertEqual(b"one.png", (self.model.user_dir / "one.png").read_bytes())
        self.assertEqual("user/one.png", self.model.read()["settings"]["fixed"])
        self.assertNotIn("rename_rollback", self.model.read())

    def test_fixed_and_empty(self):
        """Uses the fixed image or the native splash for an empty playlist."""
        settings = dict(library.default_settings(), mode="Fixed Image", fixed="second")
        self.assertEqual(("second", []), library.choose_next(settings, {"first": 1, "second": 2}, "", []))
        self.assertEqual((library.ORIGINAL, []), library.choose_next(settings, {}, "second", []))

    def test_source_filters_and_native_entry_order(self):
        """Keeps native and custom entries in order when package artwork is hidden."""
        keys = ["user/custom.png", library.ORIGINAL, "bundled/example.png"]
        entries = {key: None for key in keys if key != library.ORIGINAL}
        settings = dict(library.default_settings(), package=False, original=True, mode="In Order", order=keys)
        self.assertEqual(keys[:2], library.rotation_preview(settings, entries))
        self.assertEqual(list(reversed(keys[:2])), library.rotation_preview(settings, entries, library.ORIGINAL))
        self.assertEqual("", library.activation_issue(settings, entries))
        settings["excluded"] = keys[:1]
        self.assertTrue(library.activation_issue(settings, entries))
        settings.update(package=True, mode="Fixed Image", fixed=library.ORIGINAL)
        self.assertEqual([library.ORIGINAL], library.rotation_preview(settings, entries))

    def test_conflict_and_external_edit(self):
        """Protects pre-existing and subsequently replaced Maya icons."""
        self.model.icons.mkdir(parents=True)
        foreign = self.model.icons / "MayaStartupImage.png"
        foreign.write_bytes(b"studio")
        images = {suffix: suffix.encode() + b"rendered" for suffix in runtime.SIZES}
        state = self.model.read()
        with self.assertRaisesRegex(ValueError, "Existing splash"):
            runtime.stage(self.model, state, images)
        self.assertFalse(self.model.file.exists())
        self.assertEqual([foreign], list(self.model.icons.iterdir()))
        foreign.unlink()
        runtime.stage(self.model, state, images)
        foreign.write_bytes(b"edited")
        self.assertEqual([foreign.name], runtime.stage(self.model, state, {}))
        self.assertEqual(b"edited", foreign.read_bytes())
        self.assertEqual([foreign], list(self.model.icons.iterdir()))

    def test_interrupted_write_can_be_withdrawn(self):
        """Recognizes the old and new members of a partially published DPI set."""
        old = {suffix: b"before" for suffix in runtime.SIZES}
        new = {suffix: b"after" for suffix in runtime.SIZES}
        state = self.model.read()
        runtime.stage(self.model, state, old)
        self.model.write(state)
        publish = runtime.publish

        def interrupt(path, content, replace=False):
            """Simulates interruption after the base image has been replaced.

            Args:
                path (Path): Target filename.
                content (bytes): New image bytes.
                replace (bool): Existing ownership permission.
            """
            if path.name.endswith("_150.png"):
                raise OSError("interrupted")
            publish(path, content, replace)

        with mock.patch.object(runtime, "publish", side_effect=interrupt), self.assertRaises(OSError):
            runtime.stage(self.model, state, new)
        self.assertTrue(self.model.read()["pending"])
        self.assertEqual([], runtime.stage(self.model, self.model.read(), {}))
        self.assertEqual([], list(self.model.icons.iterdir()))


class TestSplashQt(unittest.TestCase):
    """Exercises native image decoding and shared filesystem state with Maya's bundled Qt."""

    @classmethod
    def setUpClass(cls):
        """Skips image integration tests when the current Python has no Qt binding."""
        try:
            from gt.ui.qt_import import QtGui
        except ImportError as error:
            raise unittest.SkipTest("Qt binding unavailable") from error
        cls.qt_gui = QtGui

    def setUp(self):
        """Creates the isolated shared library."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        bundled = root / "bundled"
        bundled.mkdir()
        image = self.qt_gui.QImage(86, 50, self.qt_gui.QImage.Format_RGB32)
        for name, color in (("amber_orbit.png", "orange"), ("teal_heron.png", "teal")):
            image.fill(self.qt_gui.QColor(color))
            self.assertTrue(image.save(str(bundled / name)))
        self.model = library.SplashManagerModel(root / "gt-tools" / "prefs", root, bundled)

    def test_import_collision_and_unreadable(self):
        """Copies valid artwork once and skips collisions and corrupt files."""
        source = self.model.bundled_dir / "amber_orbit.png"
        self.assertEqual((1, []), runtime.import_images(self.model, [source]))
        imported = self.model.user_dir / source.name
        imported.write_bytes(b"user edited")
        self.assertEqual((0, [source.name]), runtime.import_images(self.model, [source]))
        self.assertEqual(b"user edited", imported.read_bytes())
        settings = dict(library.default_settings(), enabled=True, excluded=list(self.model.library())[0:2])
        runtime.synchronize(self.model, settings)
        self.assertIn("readable image", self.model.read()["pause_reason"])
        self.assertTrue(self.model.read()["settings"]["enabled"])
        self.assertEqual({}, self.model.read()["owned"])

    def test_shared_handoff_original_and_disable(self):
        """Models independent Maya sessions sharing a playlist and every DPI variant."""
        settings = dict(library.default_settings(), enabled=True, original=True, mode="In Order")
        runtime.synchronize(self.model, settings)
        other = library.SplashManagerModel(
            self.model.file.parent, self.model.icons.parent.parent, self.model.bundled_dir
        )
        self.assertEqual("bundled/amber_orbit.png", other.read()["next"])
        for name, suffix in runtime.TARGETS.items():
            image = runtime.read_image(other.icons / name)
            self.assertEqual(runtime.SIZES[suffix], (image.width(), image.height()))
        runtime.synchronize(other)
        self.assertEqual("bundled/teal_heron.png", self.model.read()["next"])
        runtime.synchronize(self.model)
        self.assertEqual(library.ORIGINAL, other.read()["next"])
        self.assertEqual([], list(other.icons.iterdir()))
        runtime.synchronize(other)
        with mock.patch.object(self.model, "library", side_effect=PermissionError):
            runtime.synchronize(self.model, dict(settings, enabled=False))
        self.assertEqual("", runtime.synchronize(other))
        self.assertEqual([], list(other.icons.iterdir()))
        self.assertEqual(2, len(other.library()))

    def test_retry_after_interrupted_enable(self):
        """Recovers the intended first image and keeps the shared cursor on it for the retry."""
        settings = dict(library.default_settings(), enabled=True, mode="In Order")
        with mock.patch.object(runtime, "publish", side_effect=OSError), self.assertRaises(OSError):
            runtime.synchronize(self.model, settings)
        pending = self.model.read()
        self.assertTrue(pending["pending"])
        self.assertTrue(pending["settings"]["enabled"])
        runtime.synchronize(self.model)
        self.assertEqual(pending["next"], self.model.read()["next"])
        self.assertNotIn("pending", self.model.read())
        self.assertEqual(set(runtime.TARGETS), {path.name for path in self.model.icons.iterdir()})

    def test_migrates_artwork_and_ownership_on_rename(self):
        """Keeps the active rotation and its ability to restore the original splash."""
        self.model.user_dir.mkdir(parents=True)
        custom = self.model.user_dir / "example.png"
        custom.write_bytes((self.model.bundled_dir / "amber_orbit.png").read_bytes())
        runtime.synchronize(self.model, dict(library.default_settings(), enabled=True, mode="In Order"))
        ownership = self.model.read()["owned"]
        self.model.file.rename(self.model.file.with_name("splash_screen_manager.json"))
        custom.rename(self.model.library_dir / custom.name)
        self.model.library_dir.rename(self.model.library_dir.with_name("splash_screen_manager"))
        runtime.migrate_profile(self.model)
        runtime.migrate_profile(self.model)
        self.assertTrue(custom.is_file())
        self.assertEqual(ownership, self.model.read()["owned"])
        self.assertEqual(library.ORIGINAL, self.model.read()["next"])
        runtime.restore_normal_splash(self.model.file.parent)
        self.assertEqual([], list(self.model.icons.iterdir()))

    def test_flat_image_folder_upgrade_is_scoped_and_repeatable(self):
        """Organizes user images while retaining IDs, other files and shared logos."""
        root = self.model.library_dir
        root.mkdir(parents=True)
        source = root / "Scene.PNG"
        data = next(iter(self.model.library().values())).read_bytes()
        source.write_bytes(data)
        (root / "notes.txt").write_text("keep", encoding="utf-8")
        self.model.logo_dir.mkdir()
        (self.model.logo_dir / "brand.png").write_bytes(data)
        key = "user/Scene.PNG"
        settings = dict(mode="Fixed Image", fixed=key, enabled=True, framing={key: [10, 60, 130]})
        runtime.synchronize(self.model, settings)
        for _ in range(2):
            state = runtime.read_profile(self.model)
            self.assertEqual(key, state["next"])
            self.assertEqual([10, 60, 130], state["settings"]["framing"][key])
            self.assertEqual(root / "images" / source.name, self.model.library()[key])
        self.assertFalse(source.exists())
        self.assertEqual(data, (self.model.user_dir / source.name).read_bytes())
        self.assertTrue((root / "notes.txt").is_file())
        self.assertEqual(["brand.png"], self.model.logo_files())
        self.assertNotIn("user/brand.png", self.model.library())

    def test_flat_image_folder_collision_preserves_both_copies(self):
        """Checks all destinations before relocating any conflicting flat library."""
        self.model.user_dir.mkdir(parents=True)
        flat = self.model.library_dir / "scene.png"
        nested = self.model.user_dir / flat.name
        flat.write_bytes(b"original")
        nested.write_bytes(b"another copy")
        with self.assertRaisesRegex(FileExistsError, "both"):
            runtime.read_profile(self.model)
        self.assertEqual(b"original", flat.read_bytes())
        self.assertEqual(b"another copy", nested.read_bytes())

    def test_shadow_and_vignette_softness(self):
        """Checks shadow alpha, resolution scaling and the vignette falloff independently."""
        image = self.qt_gui.QImage(86, 50, self.qt_gui.QImage.Format_RGB32)
        image.fill(self.qt_gui.QColor("white"))
        logo = self.qt_gui.QImage(80, 80, self.qt_gui.QImage.Format_ARGB32)
        logo.fill(self.qt_gui.QColor("red"))
        logo.setPixelColor(40, 40, self.qt_gui.QColor("transparent"))
        style = appearance.image_appearance({}, "")
        style["custom"].update(enabled=True, position=[50, 50])
        for width, height in render.SIZES.values():
            with self.subTest(size=(width, height)):
                scale = width / 860
                style["vignette"] = 0
                style["custom"]["shadow"] = False
                plain = render.compose_splash(image, (width, height), style, logo)
                style["custom"]["shadow"] = True
                shadow = render.compose_splash(image, (width, height), style, logo)
                self.assertEqual(plain.pixelColor(width // 2 - 10, height // 2),
                                 shadow.pixelColor(width // 2 - 10, height // 2))
                sample = (width // 2, round(291 * scale))
                self.assertLess(shadow.pixelColor(*sample).red(), plain.pixelColor(*sample).red())
                self.assertEqual(plain.pixelColor(0, 0), shadow.pixelColor(0, 0))
                style["vignette"] = 80
                style["softness"] = 0
                hard = render.compose_splash(image, (width, height), style, logo)
                style["softness"] = 100
                soft = render.compose_splash(image, (width, height), style, logo)
                self.assertLess(soft.pixelColor(width // 4, height // 2).red(),
                                hard.pixelColor(width // 4, height // 2).red())

    def test_rotated_frame_direction_and_corner_coverage(self):
        """Checks quarter-turn direction and opaque coverage at diagonal pan extremes."""
        source = self.qt_gui.QImage(50, 86, self.qt_gui.QImage.Format_RGB32)
        red = self.qt_gui.QColor("red")
        blue = self.qt_gui.QColor("blue")
        source.fill(blue)
        for row in range(source.height()):
            for column in range(source.width() // 2):
                source.setPixelColor(column, row, red)
        for angle, top, bottom in ((90, red, blue), (-90, blue, red)):
            frame = render.crop_splash(source, [50, 50, 100, angle], (86, 50))
            self.assertEqual(top, frame.pixelColor(43, 2))
            self.assertEqual(bottom, frame.pixelColor(43, 47))
        for angle, horizontal, vertical in ((1, 0, 0), (43, 100, 0), (-89, 0, 100), (133, 100, 100)):
            data = render.render_sizes(source, [horizontal, vertical, 100, angle])
            for suffix, (width, height) in render.SIZES.items():
                with self.subTest(angle=angle, size=suffix):
                    frame = self.qt_gui.QImage.fromData(data[suffix])
                    self.assertEqual((width, height), (frame.width(), frame.height()))
                    for column in (0, width - 1):
                        for row in (0, height - 1):
                            self.assertEqual(255, frame.pixelColor(column, row).alpha())

    def test_logo_scale_and_shadow_feather(self):
        """Checks logo size and the shadow edge independently at all three output scales."""
        background = self.qt_gui.QImage(86, 50, self.qt_gui.QImage.Format_RGB32)
        background.fill(self.qt_gui.QColor("white"))
        red = self.qt_gui.QColor("red")
        logo = self.qt_gui.QImage(80, 80, self.qt_gui.QImage.Format_RGB32)
        logo.fill(red)
        logo.setDevicePixelRatio(2)
        style = appearance.image_appearance({}, "")
        config = style["custom"]
        config.update(enabled=True, position="Center")
        for width, height in render.SIZES.values():
            scale = width / 860
            with self.subTest(size=(width, height)):
                for percent in (25, 100, 200):
                    config.update(size=percent, shadow=False)
                    frame = render.compose_splash(background, (width, height), style, logo)
                    logo_width = round(80 * scale * percent / 100)
                    left = round((width - logo_width) / 2)
                    self.assertEqual(red, frame.pixelColor(left, height // 2))
                    self.assertEqual(self.qt_gui.QColor("white"), frame.pixelColor(left - 1, height // 2))
                config.update(size=100, shadow=True, shadow_softness=0)
                sharp = render.compose_splash(background, (width, height), style, logo)
                config["shadow_softness"] = 100
                soft = render.compose_splash(background, (width, height), style, logo)
                point = (width // 2, round(296 * scale))
                self.assertEqual(255, sharp.pixelColor(*point).red())
                self.assertLess(soft.pixelColor(*point).red(), 255)
                self.assertEqual(red, soft.pixelColor(width // 2, height // 2))

    def test_crop_edges_match_published_pixels(self):
        """Pans a portrait through both extremes and scales the chosen crop for Maya."""
        image = self.qt_gui.QImage(86, 150, self.qt_gui.QImage.Format_RGB32)
        for row in range(image.height()):
            for column in range(image.width()):
                image.setPixelColor(column, row, self.qt_gui.QColor(50, row, column))
        for offset, expected in ((-10, 0), (50, 50), (115, 100)):
            crop = runtime.crop_splash(image, (0, offset))
            self.assertEqual((86, 50), (crop.width(), crop.height()))
            self.assertEqual(expected, crop.pixelColor(0, 0).green())
        data = runtime.render_sizes(image, (50, 100))
        published = self.qt_gui.QImage.fromData(data[""])
        self.assertEqual(100, published.pixelColor(0, 0).green())
        self.assertEqual((86, 50), runtime.crop_extent(186, 50))

    def test_zoom_stays_inside_source_at_pan_limits(self):
        """Checks aspect-matched, portrait, wide and one-pixel crops at the zoom limits."""
        for width, height in ((86, 50), (86, 150), (186, 50), (1, 1)):
            image = self.qt_gui.QImage(width, height, self.qt_gui.QImage.Format_RGB32)
            for row in range(height):
                for column in range(width):
                    image.setPixelColor(column, row, self.qt_gui.QColor(column, row, 0))
            for zoom, factor in ((40, 1), (100, 1), (200, 2), (300, 2)):
                crop_width = max(1, round(min(width, height * 1.72) / factor))
                crop_height = max(1, round(min(height, width / 1.72) / factor))
                for horizontal, vertical in ((0, 0), (0, 100), (100, 0), (100, 100)):
                    with self.subTest(size=(width, height), zoom=zoom, pan=(horizontal, vertical)):
                        left = (width - crop_width) * horizontal // 100
                        top = (height - crop_height) * vertical // 100
                        expected = image.copy(left, top, crop_width, crop_height)
                        self.assertEqual(expected, render.crop_splash(image, (horizontal, vertical, zoom)))

    def test_logos_at_all_corners_and_display_scales(self):
        """Checks independent transparent overlays and stacking against single-logo output."""
        image = self.qt_gui.QImage(86, 50, self.qt_gui.QImage.Format_Grayscale8)
        image.fill(self.qt_gui.QColor("black"))
        pixel_format = self.qt_gui.QImage.Format_RGB32
        for width, height in render.SIZES.values():
            plain = render.compose_splash(image, (width, height)).convertToFormat(pixel_format)
            for corner in library.CORNERS:
                with self.subTest(size=(width, height), corner=corner):
                    left = 0 if corner.endswith("Left") else width // 2
                    top = 0 if corner.startswith("Top") else height // 2
                    settings = dict(maya_logo_corner=corner, autodesk_logo_corner=corner)
                    for brand in library.LOGO_CORNERS:
                        settings[f"show_{brand}_logo"] = True
                        single = render.compose_splash(image, (width, height), settings).convertToFormat(pixel_format)
                        active = single.copy(left, top, width // 2, height // 2)
                        self.assertNotEqual(plain.copy(left, top, active.width(), active.height()), active)
                        self.assertEqual(plain.copy(width // 2 - left, 0, width // 2, height),
                                         single.copy(width // 2 - left, 0, width // 2, height))
                        settings[f"show_{brand}_logo"] = False
                    settings.update(show_maya_logo=True, show_autodesk_logo=True)
                    both = render.compose_splash(image, (width, height), settings).convertToFormat(pixel_format)
                    # Maya occupies the outer 92 logical pixels. Autodesk moves inward below it.
                    band = round(96 * height / 500)
                    outer = 0 if top == 0 else height - band
                    settings["show_autodesk_logo"] = False
                    maya = render.compose_splash(image, (width, height), settings).convertToFormat(pixel_format)
                    self.assertEqual(maya.copy(0, outer, width, band), both.copy(0, outer, width, band))
                    self.assertNotEqual(maya, both)

    def test_upgrade_existing_images_before_import(self):
        """Snapshots global logo choices before a new library image is added."""
        state = self.model.read()
        state["settings"].pop("appearance")
        state["settings"].update(show_maya_logo=True, maya_logo_corner="Bottom Left")
        self.model.write(state)
        old_keys = list(self.model.library())
        source = next(iter(self.model.library().values()))
        runtime.import_images(self.model, [source])
        saved = self.model.read()["settings"]
        self.assertNotIn("show_maya_logo", saved)
        self.assertEqual(set(old_keys), set(saved["appearance"]))
        for key in old_keys:
            logo = appearance.image_appearance(saved, key)["maya"]
            self.assertEqual({"enabled": True, "position": "Bottom Left"}, logo)
        self.assertFalse(appearance.image_appearance(saved, f"user/{source.name}")["maya"]["enabled"])

    def test_custom_logo_import_collisions_and_missing_logo(self):
        """Reuses safe copies and reports a missing custom logo while rendering other layers."""
        sources = list(self.model.library().values())
        folder = self.model.file.parent.parent / "external"
        folder.mkdir(parents=True)
        file = folder / sources[0].name
        file.write_bytes(sources[1].read_bytes())
        name = runtime.import_logo(self.model, sources[0])
        self.assertEqual(name, runtime.import_logo(self.model, sources[0]))
        other = runtime.import_logo(self.model, file)
        self.assertNotEqual(name, other)
        self.assertEqual(2, len(self.model.logo_files()))
        self.assertEqual(2, len(self.model.library()))
        self.assertEqual(file.read_bytes(), (self.model.logo_dir / other).read_bytes())
        file.write_bytes(b"not a PNG")
        with self.assertRaises(ValueError):
            runtime.import_logo(self.model, file)
        key = next(iter(self.model.library()))
        settings = dict(enabled=True, mode="Fixed Image", fixed=key, appearance={
            key: {"custom": {"enabled": True}, "custom_file": "../foreign.png", "vignette": 80},
        })
        message = runtime.synchronize(self.model, settings)
        self.assertIn("Custom logo unavailable", message)
        self.assertEqual(key, self.model.read()["next"])
        self.assertTrue((self.model.icons / "MayaStartupImage.png").is_file())

    def test_presets_coordinates_and_vignette_layers(self):
        """Checks placement on every display scale and darkening behind the logo."""
        background = self.qt_gui.QImage(86, 50, self.qt_gui.QImage.Format_RGB32)
        background.fill(self.qt_gui.QColor("white"))
        logo = self.qt_gui.QImage(20, 20, self.qt_gui.QImage.Format_ARGB32)
        logo.fill(self.qt_gui.QColor("red"))
        style = appearance.image_appearance({}, "")
        style["vignette"] = 100
        style["custom"]["enabled"] = True
        for size in render.SIZES.values():
            width, height = size
            scale = width / 860
            for position in [*appearance.POSITIONS, [22, 68]]:
                with self.subTest(size=size, position=position):
                    style["custom"]["position"] = position
                    frame = render.compose_splash(background, size, style, logo)
                    horizontal, vertical = position if isinstance(position, list) else appearance.POSITIONS[position]
                    expected_x = round((23 + (860 - 46 - 80) * horizontal / 100 + 40) * scale)
                    expected_y = round((20 + (500 - 40 - 80) * vertical / 100 + 40) * scale)
                    self.assertEqual(self.qt_gui.QColor("red"), frame.pixelColor(expected_x, expected_y))
                    self.assertLess(frame.pixelColor(0, 0).red(), 40)
            style["custom"]["enabled"] = False
            frame = render.compose_splash(background, size, style)
            self.assertEqual(self.qt_gui.QColor("white"), frame.pixelColor(width // 2, height // 2))
            style["custom"]["enabled"] = True

    def test_concurrent_framing_edits_preserve_other_images(self):
        """Saves two sessions' independent per-image zoom edits against the same profile."""
        first, second = self.model.library()
        runtime.synchronize(self.model, {"framing": {first: [25, 75, 125]}}, previous_framing={})
        runtime.synchronize(self.model, {"framing": {second: [50, 50, 175]}}, previous_framing={})
        self.assertEqual({first: [25, 75, 125], second: [50, 50, 175]}, self.model.read()["settings"]["framing"])

    def test_preview_shuffle_and_protected_deletion(self):
        """Uses the previewed order and pauses when the final custom image is deleted."""
        runtime.import_images(self.model, [self.model.bundled_dir / "teal_heron.png"])
        settings = dict(library.default_settings(), enabled=True, original=True, package=False)
        entries = self.model.library()
        preview = library.rotation_preview(settings, entries)
        runtime.synchronize(self.model, settings, preview_order=preview)
        self.assertEqual(preview[0], self.model.read()["next"])
        runtime.synchronize(self.model)
        self.assertEqual(preview[1], self.model.read()["next"])
        for key in ("bundled/teal_heron.png", library.ORIGINAL, "user/../elsewhere.png"):
            with self.assertRaisesRegex(ValueError, "Only a custom image"):
                runtime.synchronize(self.model, remove_key=key)
        runtime.synchronize(self.model, remove_key="user/teal_heron.png")
        self.assertTrue(self.model.read()["settings"]["enabled"])
        self.assertTrue(self.model.read()["pause_reason"])
        self.assertTrue((self.model.bundled_dir / "teal_heron.png").is_file())
        self.assertEqual([], list(self.model.user_dir.iterdir()))
        self.assertEqual([], list(self.model.icons.iterdir()))

    def test_autosave_pause_resume_and_cursor(self):
        """Keeps the enable intent and shuffle position during automatic saves."""
        runtime.synchronize(self.model, {"enabled": True, "mode": "Shuffle"})
        before = self.model.read()
        runtime.synchronize(self.model, {})
        self.assertEqual(before["next"], self.model.read()["next"])
        self.assertEqual(before["remaining"], self.model.read()["remaining"])
        runtime.synchronize(self.model, {"package": False, "original": True})
        paused = self.model.read()
        self.assertTrue(paused["settings"]["enabled"])
        self.assertTrue(paused["pause_reason"])
        self.assertEqual([], list(self.model.icons.iterdir()))
        runtime.import_images(self.model, [self.model.bundled_dir / "teal_heron.png"])
        runtime.synchronize(self.model, {"fixed": "user/teal_heron.png", "mode": "Fixed Image"})
        self.assertEqual("", self.model.read()["pause_reason"])
        self.assertEqual("user/teal_heron.png", self.model.read()["next"])
        self.assertEqual(set(runtime.TARGETS), {path.name for path in self.model.icons.iterdir()})
        runtime.synchronize(self.model, {"enabled": False})
        self.assertFalse(self.model.read()["settings"]["enabled"])
        self.assertEqual([], list(self.model.icons.iterdir()))

    def test_retired_artwork_preserves_custom_images(self):
        """Removes retired package entries without changing a same-named custom entry."""
        for filename in ("topology_nautilus.png", "neon_blockout.png", "dragon_sculpt.png"):
            with self.subTest(filename=filename):
                retired, custom = f"bundled/{filename}", f"user/{filename}"
                options = dict(library.default_settings(), fixed=retired, order=[custom, retired], excluded=[retired])
                self.model.write(dict(settings=options, next=retired, remaining=[retired, custom]))
                state = self.model.read()
                self.assertEqual("", state["settings"]["fixed"])
                self.assertEqual(library.ORIGINAL, state["next"])
                self.assertEqual([custom], state["settings"]["order"])
                self.assertEqual([], state["settings"]["excluded"])
                self.assertEqual([custom], state["remaining"])

    def test_restore_profile_preserves_imports(self):
        """Withdraws tool files before uninstall or preference purge and keeps user images intact."""
        source = self.model.bundled_dir / "amber_orbit.png"
        runtime.import_images(self.model, [source])
        runtime.synchronize(self.model, dict(library.default_settings(), enabled=True))
        runtime.restore_normal_splash(self.model.file.parent)
        self.assertFalse(self.model.read()["settings"]["enabled"])
        self.assertEqual([], list(self.model.icons.iterdir()))
        self.assertEqual(source.read_bytes(), (self.model.user_dir / source.name).read_bytes())
