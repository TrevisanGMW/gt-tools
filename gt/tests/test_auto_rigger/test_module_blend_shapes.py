"""Maya regression tests for blend shape module builds and project persistence."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

import maya.cmds as cmds

from gt.tests import maya_test_tools
from gt.tools.auto_rigger import rig_framework
from gt.tools.auto_rigger.rig_modules import RigModules


class TestModuleBlendShapes(unittest.TestCase):
    """Exercises actual mesh targets, native shape data and animator channels."""

    @classmethod
    def setUpClass(cls):
        """Initializes Maya for headless runs."""
        maya_test_tools.import_maya_standalone(initialize=True)

    def setUp(self):
        """Starts with a base mesh and two distinct sculpts."""
        maya_test_tools.force_new_scene()
        self.module = RigModules.Utils.ModuleBlendShapes()
        self.module.target_mesh = cmds.polyCube(name="face")[0]
        for name in ("smile", "blink"):
            cmds.duplicate("face", name=name)
        cmds.move(2, 0, 0, "smile.vtx[0]", relative=True)

    def test_project_round_trip_and_build(self):
        """Restores ordered sources, limits and callable through the project registry."""
        self.module.control_object = cmds.group(empty=True, name="face_ctrl")
        self.module.import_list = [{"source": "smile", "node": "mouth", "default": 0.3},
                                   {"source": "blink", "node": "eyes"}]
        self.module.has_minimum = False
        self.module.maximum = 2.0
        self.module.keyable = False
        project = rig_framework.RigProject()
        project.add_to_modules(self.module)
        serialized = json.loads(json.dumps(project.get_project_as_dict()))
        loaded = rig_framework.RigProject().read_data_from_dict(serialized).get_modules()[0]
        self.assertEqual(self.module.get_module_as_dict(), loaded.get_module_as_dict())
        self.assertEqual(rig_framework.CodeData.Order.post_build, loaded.code.get_order())
        cmds.select("blink")
        loaded.code.execute_code(raise_errors=True)
        self.assertEqual(["blink"], cmds.ls(selection=True))
        self.assertTrue(cmds.isConnected("face_ctrl.smile", "mouth.smile"))
        self.assertTrue(cmds.isConnected("face_ctrl.blink", "eyes.blink"))
        self.assertFalse(cmds.attributeQuery("smile", node="face_ctrl", minExists=True))
        self.assertEqual([2.0], cmds.attributeQuery("smile", node="face_ctrl", maximum=True))
        self.assertEqual([0.3], cmds.attributeQuery("smile", node="face_ctrl", listDefault=True))
        self.assertTrue(cmds.getAttr("face_ctrl.smile", channelBox=True))
        self.assertFalse(cmds.getAttr("face_ctrl.smile", keyable=True))
        cmds.setAttr("face_ctrl.smile", 0.7)
        self.assertEqual([], loaded.import_shapes())
        self.assertAlmostEqual(0.7, cmds.getAttr("mouth.smile"))

    def test_post_build_control(self):
        """Connects a shape to a control created by the normal rig build."""
        self.module.import_list = [{"source": "smile"}]
        self.module.control_object = "C_global_CTRL"
        project = rig_framework.RigProject()
        project.add_to_modules(self.module)
        project.build_proxy()
        project.build_rig()
        self.assertTrue(cmds.isConnected("C_global_CTRL.smile", "face_blendShape.smile"))

    def test_hidden_weight_controls(self):
        """Preserves Maya's hidden and keyable flags independently on connected controls."""
        self.module.control_object = cmds.group(empty=True, name="face_ctrl")
        self.assertFalse(self.module.hidden)
        self.module.hidden = True
        for name, keyable in (("smile", True), ("blink", False)):
            self.module.keyable = keyable
            self.module.import_list = [{"source": name}]
            restored = RigModules.Utils.ModuleBlendShapes()
            restored.read_data_from_dict(self.module.get_module_as_dict())
            self.assertTrue(restored.hidden)
            weight = f"face_blendShape.{name}"
            self.assertEqual([weight], restored.import_shapes())
            plug = f"face_ctrl.{name}"
            self.assertTrue(cmds.attributeQuery(name, node="face_ctrl", hidden=True))
            self.assertEqual(keyable, cmds.getAttr(plug, keyable=True))
            self.assertFalse(cmds.getAttr(plug, channelBox=True))
            self.assertTrue(cmds.isConnected(plug, weight))

    def test_native_file_and_existing_targets(self):
        """Imports Maya's binary .shp, verifies deformation and exercises native merge."""
        original = cmds.blendShape("smile", "blink", "face")[0]
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "expressions.shp")
            cmds.blendShape(original, edit=True, export=path)
            cmds.delete(original)
            project = rig_framework.RigProject()
            project.set_project_dir_path(directory)
            project.add_to_modules(self.module)
            self.module.import_list = [{"source": "{project-dir}/expressions.shp", "node": "expressions",
                                        "default": 0.2}]
            self.module.weight_defaults = {"smile": 0.5}
            original_x = cmds.pointPosition("face.vtx[0]")[0]
            self.assertEqual(["expressions.smile", "expressions.blink"], self.module.import_shapes())
            self.assertAlmostEqual(original_x + 1.0, cmds.pointPosition("face.vtx[0]")[0])
            self.assertAlmostEqual(0.2, cmds.getAttr("expressions.blink"))
            cmds.setAttr("expressions.smile", 0.75)
            self.assertEqual([], self.module.import_shapes())
            self.assertAlmostEqual(0.75, cmds.getAttr("expressions.smile"))
            cmds.delete("expressions")
            cmds.blendShape("smile", "face", name="expressions")
            cmds.aliasAttr("blink", "expressions.weight[0]")
            self.assertEqual(["expressions.smile"], self.module.import_shapes())
            self.assertAlmostEqual(original_x + 1.0, cmds.pointPosition("face.vtx[0]")[0])
            self.assertAlmostEqual(0.0, cmds.getAttr("expressions.blink"))
            cmds.setAttr("expressions.smile", 0)
            cmds.setAttr("expressions.blink", 1)
            self.assertAlmostEqual(original_x + 2.0, cmds.pointPosition("face.vtx[0]")[0])
            cmds.delete("smile")
            self.module.replace_matching_shapes = True
            self.assertEqual([], self.module.import_shapes())
            self.assertAlmostEqual(original_x, cmds.pointPosition("face.vtx[0]")[0])
            self.assertEqual(["expressions"], cmds.ls(type="blendShape"))

    def test_environment_shape_file(self):
        """Imports a file located through an OS variable and a rigger filename token."""
        node = cmds.blendShape("smile", "face")[0]
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"GT_TEST_SHP": directory}):
            path = os.path.join(directory, f"{self.module.name}.shp")
            cmds.blendShape(node, edit=True, export=path)
            cmds.delete(node)
            self.module.import_list = [{"source": "${GT_TEST_SHP}/{module-name}.shp"}]
            self.assertEqual(["face_blendShape.smile"], self.module.import_shapes())

    def test_invalid_sources_and_unrelated_nodes(self):
        """Skips invalid entries while preserving existing nodes and attributes."""
        cmds.polySphere(name="badTopology")
        cmds.polyCube(name="other")
        cmds.blendShape("other", name="otherShapes")
        self.module.control_object = cmds.group(empty=True, name="face_ctrl")
        cmds.addAttr("face_ctrl", longName="smile", attributeType="double", defaultValue=5)
        self.module.import_list = [
            {"source": "missing"}, {"source": "badTopology"}, {"source": "face"},
            {"source": "smile", "node": "otherShapes"}, {"source": "missing.shp"},
            {"source": "blink", "node": "badDefault", "default": 5},
            {"source": "smile", "default": 0.5},
        ]
        self.assertEqual(["face_blendShape.smile"], self.module.import_shapes())
        self.assertFalse(cmds.objExists("badDefault"))
        self.assertFalse(cmds.objExists("otherShapes.smile"))
        self.assertEqual(5.0, cmds.getAttr("face_ctrl.smile"))
        self.assertAlmostEqual(0.5, cmds.getAttr("face_blendShape.smile"))
        self.assertFalse(cmds.isConnected("face_ctrl.smile", "face_blendShape.smile"))

    def test_incompatible_shape_file_cleanup(self):
        """Rejects a native file for another base and cleans up temporary deformers."""
        source_node = cmds.blendShape("smile", "face")[0]
        self.module.target_mesh = cmds.polyCube(name="other")[0]
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "face.shp")
            cmds.blendShape(source_node, edit=True, export=path)
            self.module.import_list = [{"source": path, "node": "otherShapes"}]
            self.assertEqual([], self.module.import_shapes())
            self.assertFalse(cmds.objExists("otherShapes"))
            cmds.blendShape("blink", "other", name="otherShapes")
            self.assertEqual([], self.module.import_shapes())
            self.assertEqual(["blink"], cmds.listAttr("otherShapes.weight", multi=True))
            self.assertCountEqual([source_node, "otherShapes"], cmds.ls(type="blendShape"))
