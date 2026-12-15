import os
import tempfile
import unittest
from unittest.mock import patch

import gt.tools.auto_rigger.rig_framework as tools_rig_frm
import gt.tools.auto_rigger.rig_templates as tools_rig_templates
from gt.tools.auto_rigger.rigger_model import RiggerModel
from gt.tests import maya_test_tools


class TestRigTemplates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        maya_test_tools.import_maya_standalone(initialize=True)

    def test_get_project_template_data_resets_project_directory(self):
        project = tools_rig_frm.RigProject(name="Template Test")
        project.set_project_dir_path("C:/project_resources")

        template_data = tools_rig_templates.get_project_template_data(project)

        expected_template_path = ""
        result_template_path = template_data["preferences"]["project_dir"]
        self.assertEqual(expected_template_path, result_template_path)

        expected_project_path = "C:/project_resources"
        result_project_path = project.get_project_dir_path()
        self.assertEqual(expected_project_path, result_project_path)

    def test_project_directory_has_resources_ignores_project_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            project_file_path = os.path.join(temp_dir, "character.rig")
            with open(project_file_path, "w", encoding="utf-8"):
                pass

            project = tools_rig_frm.RigProject()
            project.project_file_path = project_file_path
            project.set_project_dir_path(temp_dir)

            expected_without_resources = False
            result_without_resources = tools_rig_templates.project_directory_has_resources(project)
            self.assertEqual(expected_without_resources, result_without_resources)

            resource_file_path = os.path.join(temp_dir, "geometry.ma")
            with open(resource_file_path, "w", encoding="utf-8"):
                pass

            expected_with_resources = True
            result_with_resources = tools_rig_templates.project_directory_has_resources(project)
            self.assertEqual(expected_with_resources, result_with_resources)

            relative_resource_dir = os.path.join(temp_dir, "resources")
            os.makedirs(relative_resource_dir)
            relative_resource_path = os.path.join(relative_resource_dir, "character.ma")
            with open(relative_resource_path, "w", encoding="utf-8"):
                pass
            project.set_project_dir_path("resources")

            expected_relative_source_dir = os.path.normpath(relative_resource_dir)
            result_relative_source_dir = tools_rig_templates.get_project_resource_source_dir(project)
            self.assertEqual(expected_relative_source_dir, result_relative_source_dir)

    def test_copy_project_resources_excludes_project_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_dir = os.path.join(temp_dir, "source")
            target_dir = os.path.join(temp_dir, "template_resources")
            os.makedirs(os.path.join(source_dir, "geo"))

            project_file_path = os.path.join(source_dir, "character.rig")
            root_resource_path = os.path.join(source_dir, "textures.txt")
            nested_resource_path = os.path.join(source_dir, "geo", "character.ma")
            for file_path in [project_file_path, root_resource_path, nested_resource_path]:
                with open(file_path, "w", encoding="utf-8"):
                    pass

            project = tools_rig_frm.RigProject()
            project.project_file_path = project_file_path
            project.set_project_dir_path(source_dir)

            copy_results = tools_rig_templates.copy_project_resources(project, target_dir)

            expected_copied_count = 2
            result_copied_count = copy_results["copied"]
            self.assertEqual(expected_copied_count, result_copied_count)

            expected_project_file_exists = False
            result_project_file_exists = os.path.exists(os.path.join(target_dir, "character.rig"))
            self.assertEqual(expected_project_file_exists, result_project_file_exists)

            expected_nested_resource_exists = True
            result_nested_resource_exists = os.path.exists(os.path.join(target_dir, "geo", "character.ma"))
            self.assertEqual(expected_nested_resource_exists, result_nested_resource_exists)

    def test_package_template_directories_and_resources(self):
        package_templates_dir = tools_rig_templates.get_package_template_source_dir()
        package_resources_dir = tools_rig_templates.get_package_template_resources_dir()

        expected_template_exists = True
        result_template_exists = os.path.isfile(os.path.join(package_templates_dir, "Biped.rig"))
        self.assertEqual(expected_template_exists, result_template_exists)

        expected_resource_path = os.path.join(package_resources_dir, "Biped")
        result_resource_path = tools_rig_templates.get_template_resource_path(
            "biped", package_resources_dir
        )
        self.assertEqual(expected_resource_path, result_resource_path)

    @patch.object(tools_rig_templates, "open_resource_copy_dialog", return_value=None)
    def test_package_body_pickers(self, _copy_dialog):
        """Checks that each character template embeds its matching package picker."""
        catalog = tools_rig_templates.RigTemplates(include_package_templates=True)
        tools_dir = os.path.dirname(os.path.dirname(tools_rig_templates.__file__))
        for name in ("Biped", "Quadruped"):
            with self.subTest(name=name):
                project = catalog.package_file_templates[name]()
                self.assertEqual(name, project.get_name())
                (picker,) = [module for module in project.get_modules() if module.get_name() == "Picker Data"]
                self.assertTrue(picker.is_active())
                self.assertEqual("embedded", picker.storage_mode)
                expected = os.path.join(tools_dir, "control_picker", "templates", f"{name} Body.picker")
                self.assertEqual([expected], [picker.parse_path(path) for path in picker.pickers])
                self.assertTrue(os.path.isfile(expected))

    def test_quadruped_template_resources_and_tail(self):
        """Checks the packaged project resolves its files and parents the FK chain to the hips."""
        catalog = tools_rig_templates.RigTemplates(include_package_templates=True)
        resource_dir = os.path.join(tools_rig_templates.get_package_template_resources_dir(), "Quadruped")
        destination = tempfile.TemporaryDirectory()
        self.addCleanup(destination.cleanup)
        with patch.object(tools_rig_templates, "open_resource_copy_dialog", return_value=destination.name) as dialog:
            project = catalog.package_file_templates["Quadruped"]()
        dialog.assert_called_once_with(resource_dir)

        modules = {module.get_name(): module for module in project.get_modules()}
        mesh = modules["Import Mesh"]
        skin = modules["Skin Weights"]
        shapes = modules["Shapes Snapshot"]
        self.assertTrue(os.path.isfile(mesh.parse_path(mesh.file_path)))
        for directory in (skin.influences_dir, skin.weights_dir):
            self.assertTrue(os.path.isfile(os.path.join(skin.parse_path(directory), "Quadruped_Mesh.json")))
        self.assertTrue(os.path.isdir(shapes.parse_path(shapes.shapes_dir)))

        tail = modules["Tail"]
        expected_parent = modules["Quad Spine"].base_proxy.get_uuid()
        self.assertEqual(expected_parent, tail.get_parent_uuid())
        self.assertGreater(len(tail.get_proxies()), 1)
        for proxy in tail.get_proxies():
            self.assertEqual(expected_parent, proxy.get_parent_uuid())
            expected_parent = proxy.get_uuid()

    def test_template_resources_follow_saved_project(self):
        """Loads the automatically saved project after moving its entire resource folder."""
        catalog = tools_rig_templates.RigTemplates(include_package_templates=True)
        with tempfile.TemporaryDirectory() as temp_dir:
            resource_dir = os.path.join(temp_dir, "original")
            os.mkdir(resource_dir)
            with patch.object(tools_rig_templates, "open_resource_copy_dialog", return_value=resource_dir):
                project = catalog.package_file_templates["Quadruped"]()
            self.assertEqual(os.path.join(resource_dir, "Quadruped.rig"), project.project_file_path)
            self.assertTrue(os.path.isfile(project.project_file_path))
            self.assertEqual(resource_dir, project.get_project_dir_path(parse_vars=True))
            self.assertEqual("", project.get_project_as_dict()["preferences"]["project_dir"])
            model = RiggerModel()
            moved_dir = os.path.join(temp_dir, "relocated")
            os.rename(resource_dir, moved_dir)
            model.load_project_from_file(os.path.join(moved_dir, "Quadruped.rig"))
            loaded_project = model.get_project()
            self.assertEqual(project.get_uuid(), loaded_project.get_uuid())
            mesh = next(module for module in loaded_project.get_modules() if module.get_name() == "Import Mesh")
            expected = os.path.join(moved_dir, "geo", "quadruped.ma")
            self.assertEqual(expected, os.path.normpath(mesh.parse_path(mesh.file_path)))
            self.assertTrue(os.path.isfile(expected))

    def test_template_preserves_existing_project(self):
        """Rejects a conflicting project before copying any resources."""
        catalog = tools_rig_templates.RigTemplates(include_package_templates=True)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "Biped.rig")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write("original")
            with patch.object(tools_rig_templates, "open_resource_copy_dialog", return_value=folder):
                self.assertIsNone(catalog.package_file_templates["Biped"]())
            self.assertEqual(["Biped.rig"], os.listdir(folder))
            with open(path, encoding="utf-8") as stream:
                self.assertEqual("original", stream.read())

    def test_template_cancel_and_ignore(self):
        """Cancel leaves the current project alone while ignoring resources opens an unsaved project."""
        catalog = tools_rig_templates.RigTemplates(include_package_templates=True)
        with patch.object(tools_rig_templates, "open_resource_copy_dialog", side_effect=["", None]):
            self.assertIsNone(catalog.package_file_templates["Biped"]())
            project = catalog.package_file_templates["Biped"]()
        self.assertIsNone(project.project_file_path)
        self.assertEqual("", project.get_project_dir_path(parse_vars=True))

    def test_quadruped_camera_and_optional_exports(self):
        """Keeps camera setup active and both export actions grouped and disabled by default."""
        catalog = tools_rig_templates.RigTemplates(include_package_templates=True)
        with patch.object(tools_rig_templates, "open_resource_copy_dialog", return_value=None):
            project = catalog.package_file_templates["Quadruped"]()
        modules = {module.get_name(): module for module in project.get_modules()}
        self.assertTrue(modules["Camera Setup"].is_active())
        group = modules["Export Modules"]
        self.assertFalse(group.is_active())
        for name in ("Export SKM", "Save Scene"):
            self.assertFalse(modules[name].is_active())
            self.assertEqual(group.get_proxies()[0].get_uuid(), modules[name].get_parent_uuid())

    def test_rig_templates_keeps_package_templates_separate(self):
        original_user_templates = tools_rig_templates.TEMPLATE_SOURCE_DIR
        original_package_templates = tools_rig_templates.PACKAGE_TEMPLATE_SOURCE_DIR
        with tempfile.TemporaryDirectory() as temp_dir:
            user_templates_dir = os.path.join(temp_dir, "user_templates")
            package_templates_dir = os.path.join(temp_dir, "package_templates")
            os.makedirs(user_templates_dir)
            os.makedirs(package_templates_dir)
            with open(os.path.join(user_templates_dir, "user_template.rig"), "w", encoding="utf-8"):
                pass
            with open(os.path.join(package_templates_dir, "package_template.rig"), "w", encoding="utf-8"):
                pass

            tools_rig_templates.TEMPLATE_SOURCE_DIR = user_templates_dir
            tools_rig_templates.PACKAGE_TEMPLATE_SOURCE_DIR = package_templates_dir
            try:
                rig_templates = tools_rig_templates.RigTemplates(include_package_templates=True)
            finally:
                tools_rig_templates.TEMPLATE_SOURCE_DIR = original_user_templates
                tools_rig_templates.PACKAGE_TEMPLATE_SOURCE_DIR = original_package_templates

        expected_user_template = True
        result_user_template = "user_template" in rig_templates.get_dict_templates(include_py_templates=False)
        self.assertEqual(expected_user_template, result_user_template)

        expected_package_template = True
        result_package_template = "package_template" in rig_templates.get_dict_templates(
            include_py_templates=False,
            include_file_templates=False,
            include_package_templates=True,
        )
        self.assertEqual(expected_package_template, result_package_template)


if __name__ == "__main__":
    unittest.main()
