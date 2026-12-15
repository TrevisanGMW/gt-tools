"""Opt-in Maya integration checks for the Anim Layer Snapshot task.

Run with: set GT_TEST_ANIM_LAYER_MAYA=1 and mayapy -m unittest gt.tests.test_batch_processor.test_task_anim_layer_maya
"""

import os
import shutil
import tempfile
import unittest
from unittest import mock
from gt.tools.batch_processor import batch_processor_maya as maya_runtime
from gt.tools.batch_processor import batch_processor_task_base as task_base
from gt.tools.batch_processor.tasks import task_anim_layer


@unittest.skipUnless(os.environ.get("GT_TEST_ANIM_LAYER_MAYA") == "1", "Opt-in Maya integration test")
class TestTaskAnimLayerSnapshotMaya(unittest.TestCase):
    """Saves fixes from real scenes, rebuilds the scenes, and restores the fixes."""

    @classmethod
    def setUpClass(cls):
        """Initializes standalone only when there is no active Maya session."""
        import maya.standalone

        cls.initialized = not maya_runtime.is_maya_session_available()
        if cls.initialized:
            maya.standalone.initialize(name="python")
        cls.cmds = maya_runtime.get_maya_cmds(initialize_standalone=False)

    @classmethod
    def tearDownClass(cls):
        """Uninitializes only the standalone session created by this test."""
        if cls.initialized:
            import maya.standalone

            maya.standalone.uninitialize()

    def setUp(self):
        """Creates a scenes folder and a snapshot folder."""
        self.temp_dir = tempfile.mkdtemp(prefix="gt_anim_layer_maya_test_")
        self.addCleanup(shutil.rmtree, self.temp_dir, True)
        self.scenes_dir = os.path.join(self.temp_dir, "scenes")
        self.snapshot_dir = os.path.join(self.temp_dir, "snapshots")
        self.walk_path = os.path.join(self.scenes_dir, "walk", "walk.ma")
        self.run_path = os.path.join(self.scenes_dir, "run.ma")
        self.project = mock.MagicMock()
        self.project.resolve_template_path.side_effect = lambda path, task=None: path
        self.warnings = []
        self.context = {"report_warning": self.warnings.append, "report_message": lambda message: None}

    def build_scene(self, file_path, peak_value=4.0, add_fix=False):
        """Builds and saves a scene with base animation and an optional fix layer.

        Args:
            file_path (str): Scene path to write.
            peak_value (float, optional): Base translateX value at frame 12.
            add_fix (bool, optional): Whether to add a fix_offset layer.
        """
        cmds = self.cmds
        cmds.file(new=True, force=True)
        control = cmds.circle(name="ctrl", constructionHistory=False)[0]
        for key_time, key_value in [(1, 0.0), (12, peak_value), (24, 1.0)]:
            cmds.setKeyframe(control, attribute="translateX", time=key_time, value=key_value)
        cmds.playbackOptions(minTime=1, maxTime=24)
        if add_fix:
            layer = cmds.animLayer("fix_offset")
            cmds.animLayer(layer, edit=True, attribute=f"{control}.translateX")
            cmds.setKeyframe(control, attribute="translateX", animLayer=layer, time=6)
            curve = cmds.animLayer(layer, query=True, findCurveForPlug=f"{control}.translateX")[0]
            cmds.setKeyframe(curve, time=6, value=2.0)
            cmds.setKeyframe(curve, time=18, value=-1.0)
            cmds.animLayer("pipeline_layer")
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        maya_runtime.save_scene(file_path, maya_runtime.get_maya_file_type(file_path))

    def run_task(self, mode, **settings):
        """Runs the task over both scenes.

        Args:
            mode (str): Task mode.
            **settings: Extra task settings.
        """
        task_settings = {"mode": mode, "snapshot_dir": self.snapshot_dir, "layer_filter": "fix_*"}
        task_settings.update(settings)
        task = task_anim_layer.TaskAnimLayerSnapshot(settings=task_settings)
        work_items = [
            task_base.WorkItem(source_path=path, current_path=path) for path in [self.walk_path, self.run_path]
        ]
        with mock.patch.object(task, "resolve_source_path", return_value=self.scenes_dir):
            context = dict(self.context, work_items=work_items)
            task.execute(None, self.project, self.temp_dir, context=context)

    def sample_walk(self):
        """Opens the walk scene and samples translateX.

        Returns:
            tuple: Layer names and sampled translateX values.
        """
        self.cmds.file(self.walk_path, open=True, force=True)
        values = [round(self.cmds.getAttr("ctrl.translateX", time=frame), 5) for frame in range(1, 25)]
        return sorted(self.cmds.ls(type="animLayer")), values

    def test_save_rebuild_and_load_restores_fix(self):
        self.build_scene(self.walk_path, add_fix=True)
        self.build_scene(self.run_path)
        _, expected_values = self.sample_walk()
        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_SAVE)
        expected = ["walk/walk.ma"]
        self.assertEqual(expected, sorted(task_anim_layer.list_snapshot_entries(self.snapshot_dir)))

        self.build_scene(self.walk_path)
        run_modified_time = os.path.getmtime(self.run_path)
        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_LOAD)
        layers, values = self.sample_walk()
        expected = ["BaseAnimation", "fix_offset"]
        self.assertEqual(expected, layers)
        self.assertEqual(expected_values, values)
        expected = []
        self.assertEqual(expected, self.warnings)
        expected = run_modified_time
        self.assertEqual(expected, os.path.getmtime(self.run_path))

        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_LOAD)
        layers, values = self.sample_walk()
        expected = ["BaseAnimation", "fix_offset"]
        self.assertEqual(expected, layers)

    def test_stale_base_is_reported_or_blocks_restore(self):
        self.build_scene(self.walk_path, add_fix=True)
        self.build_scene(self.run_path)
        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_SAVE)
        self.build_scene(self.walk_path, peak_value=6.0)

        with self.assertRaises(RuntimeError):
            self.run_task(
                task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_LOAD,
                stale_base_severity=task_anim_layer.ANIM_LAYER_SEVERITY_ERROR,
            )
        layers, _ = self.sample_walk()
        expected = []
        self.assertEqual(expected, layers)

        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_LOAD)
        layers, _ = self.sample_walk()
        expected = ["BaseAnimation", "fix_offset"]
        self.assertEqual(expected, layers)
        expected = 1
        self.assertEqual(expected, len(self.warnings))
        self.assertIn("Base animation changed", self.warnings[0])

    def test_load_with_bake_merges_fix_and_snapshot_has_no_absolute_path(self):
        self.build_scene(self.walk_path, add_fix=True)
        self.build_scene(self.run_path)
        _, expected_values = self.sample_walk()
        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_SAVE)
        snapshot_file = task_anim_layer.list_snapshot_entries(self.snapshot_dir).get("walk/walk.ma")
        with open(snapshot_file, "r", encoding="utf-8") as json_file:
            snapshot_text = json_file.read()
        for private_text in [self.temp_dir, self.temp_dir.replace("\\", "/"), "source_scene"]:
            self.assertNotIn(private_text, snapshot_text)

        self.build_scene(self.walk_path)
        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_LOAD, bake_layers=True)
        layers, values = self.sample_walk()
        expected = []
        self.assertEqual(expected, layers)
        self.assertEqual(expected_values, values)

    def test_save_without_layers_keeps_entries_unless_pruning(self):
        self.build_scene(self.walk_path, add_fix=True)
        self.build_scene(self.run_path)
        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_SAVE)
        self.build_scene(self.walk_path)
        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_SAVE)
        expected = ["walk/walk.ma"]
        self.assertEqual(expected, sorted(task_anim_layer.list_snapshot_entries(self.snapshot_dir)))
        self.run_task(task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_SAVE, remove_empty_entries=True)
        expected = []
        self.assertEqual(expected, sorted(task_anim_layer.list_snapshot_entries(self.snapshot_dir)))


if __name__ == "__main__":
    unittest.main()
