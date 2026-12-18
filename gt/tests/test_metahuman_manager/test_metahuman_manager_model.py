import logging
import os
import shutil
import sys
import tempfile
import unittest

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

# Import Tested Script
test_utils_dir = os.path.dirname(__file__)
tests_dir = os.path.dirname(test_utils_dir)
package_root_dir = os.path.dirname(tests_dir)
for to_append in [package_root_dir, tests_dir]:
    if to_append not in sys.path:
        sys.path.append(to_append)
from gt.tools.metahuman_manager import metahuman_manager_constants as constants
from gt.tools.metahuman_manager import metahuman_manager_model
from gt.tools.metahuman_manager import metahuman_manager_biped
from gt.core.metahuman import character_package
from gt.core.metahuman import landmark_guides
from gt.ui import rich_tooltip


class FakePrefs:
    """In-memory stand-in for gt.core.prefs.Prefs."""

    def __init__(self):
        self.data = {}
        self.save_count = 0

    def get_raw_preferences(self):
        """Gets the stored data.

        Returns:
            dict: Stored data.
        """
        return dict(self.data)

    def set_raw_preferences(self, data):
        """Replaces the stored data.

        Args:
            data (dict): New data.
        """
        self.data = dict(data)

    def save(self):
        """Counts saves.

        Returns:
            bool: Always True.
        """
        self.save_count += 1
        return True


class TestMetaHumanManagerModel(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="gt_metahuman_manager_test_")
        self.prefs = FakePrefs()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_settings_round_trip(self):
        model = metahuman_manager_model.MetaHumanManagerModel(prefs=self.prefs)
        model.set_setting("build_body", False)
        self.assertFalse(model.set_setting("unknown_key", 1))
        self.assertTrue(model.save_settings())
        reloaded = metahuman_manager_model.MetaHumanManagerModel(prefs=self.prefs)
        self.assertFalse(reloaded.get_setting("build_body"))

    def test_requested_parts(self):
        model = metahuman_manager_model.MetaHumanManagerModel(prefs=self.prefs)
        model.set_setting("build_face", True)
        model.set_setting("build_body", True)
        self.assertEqual(["face", "body"], model.get_requested_parts())
        model.set_setting("build_face", False)
        self.assertEqual(["body"], model.get_requested_parts())

    def test_suggest_package_dir(self):
        model = metahuman_manager_model.MetaHumanManagerModel(project_dir=self.temp_dir, prefs=self.prefs)
        expected = os.path.join(self.temp_dir, "metahuman", "sample")
        self.assertEqual(expected, model.suggest_package_dir("Sample"))
        model.project_dir = ""
        export_root = os.path.join(self.temp_dir, "exports", "Sample")
        expected = os.path.join(self.temp_dir, "exports", "sample_package")
        self.assertEqual(expected, model.suggest_package_dir("Sample", export_root))
        self.assertEqual("", model.suggest_package_dir("Sample"))

    def test_validate_package_dir(self):
        model = metahuman_manager_model.MetaHumanManagerModel(prefs=self.prefs)
        export_root = os.path.join(self.temp_dir, "export")
        self.assertNotEqual("", model.validate_package_dir(""))
        self.assertNotEqual("", model.validate_package_dir("relative/folder"))
        self.assertNotEqual("", model.validate_package_dir(os.path.join(export_root, "pkg"), export_root))
        busy_dir = os.path.join(self.temp_dir, "busy")
        os.makedirs(busy_dir)
        open(os.path.join(busy_dir, "file.txt"), "w").close()
        self.assertNotEqual("", model.validate_package_dir(busy_dir))
        self.assertEqual("", model.validate_package_dir(os.path.join(self.temp_dir, "new")))

    def test_target_meshes(self):
        model = metahuman_manager_model.MetaHumanManagerModel(prefs=self.prefs)
        self.assertEqual(["head_geo"], model.add_target_meshes(["head_geo", "head_geo"]))
        self.assertEqual(1, model.remove_target_meshes(["head_geo", "missing"]))

    def test_reset_fit_settings(self):
        model = metahuman_manager_model.MetaHumanManagerModel(prefs=self.prefs)
        for key in constants.FIT_SETTINGS:
            model.settings[key] = "changed"
        model.reset_fit_settings()
        for key in constants.FIT_SETTINGS:
            self.assertEqual(constants.DEFAULT_SETTINGS[key], model.get_setting(key))

    def test_remember_paths(self):
        """Respects per-path choices and explicit launcher overrides."""
        model = metahuman_manager_model.MetaHumanManagerModel(prefs=self.prefs)
        model.set_setting("remember_export", False)
        model.set_setting("export_dir", "unused")
        model.set_setting("remember_package", True)
        model.set_setting("saved_package", self.temp_dir)
        model.set_setting("custom_dir", "{home-dir}/characters")
        model.save_settings()
        loaded = metahuman_manager_model.MetaHumanManagerModel(prefs=self.prefs)
        self.assertEqual("", loaded.get_setting("export_dir"))
        self.assertEqual(self.temp_dir, loaded.get_setting("package_dir"))
        self.assertEqual("{home-dir}/characters", loaded.get_setting("custom_dir"))
        explicit = os.path.join(self.temp_dir, "specific")
        launched = metahuman_manager_model.MetaHumanManagerModel(prefs=self.prefs, package_dir=explicit)
        self.assertEqual(explicit, launched.get_setting("package_dir"))


class TestMetaHumanManagerBiped(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="gt_metahuman_biped_test_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_suggest_project_path(self):
        package_dir = os.path.join(self.temp_dir, "metahuman", "sample")
        character_package.write_manifest(package_dir, character_package.create_manifest("Sample", ""))
        expected = os.path.join(self.temp_dir, "sample_biped.rig")
        self.assertEqual(expected, metahuman_manager_biped.suggest_project_path(package_dir))
        project_dir = os.path.join(self.temp_dir, "project")
        expected = os.path.join(project_dir, "sample_biped.rig")
        self.assertEqual(expected, metahuman_manager_biped.suggest_project_path(package_dir, project_dir))


class TestRichTooltipText(unittest.TestCase):
    def test_wrap_keeps_breaks(self):
        text = "word " * 30 + "\n\nshort"
        wrapped = rich_tooltip.wrap_tooltip_text(text, width=40)
        lines = wrapped.split("\n")
        self.assertTrue(all(len(line) <= 40 for line in lines))
        self.assertEqual(["", "short"], lines[-2:])
        self.assertEqual("", rich_tooltip.wrap_tooltip_text(""))


class TestLandmarkGuides(unittest.TestCase):
    def test_views(self):
        self.assertEqual(landmark_guides.VIEW_LEFT, landmark_guides.get_guide_view("l_ear"))
        self.assertEqual(landmark_guides.VIEW_RIGHT, landmark_guides.get_guide_view("r_ear"))
        self.assertEqual(landmark_guides.VIEW_FRONT, landmark_guides.get_guide_view("nose_tip"))

    def test_triangulate(self):
        triangles = landmark_guides.triangulate([4, 3], [0, 1, 2, 3, 4, 5, 6])
        expected = [[0, 1, 2], [0, 2, 3], [4, 5, 6]]
        self.assertEqual(expected, triangles.tolist())

    def test_guides_not_current_without_info(self):
        self.assertFalse(landmark_guides.are_guides_current(tempfile.gettempdir(), ""))
        self.assertEqual("", landmark_guides.get_guide_image_path("", "nose_tip"))
