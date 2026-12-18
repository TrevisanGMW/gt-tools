"""Regression tests for MetaHuman Manager path templates and landmark transfer."""

import os
import tempfile
import unittest

from gt.core.metahuman import topology
from gt.tools.metahuman_manager import metahuman_manager_variables as variables
from gt.tools.metahuman_manager.metahuman_manager_model import MetaHumanManagerModel


class TestPaths(unittest.TestCase):
    """Checks output dependencies independently of Maya and Qt."""

    def setUp(self):
        """Creates a synthetic directory context."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.export = os.path.join(self.root, "exports", "sample")
        self.package = os.path.join(self.root, "packages", "sample")
        self.values = variables.context(custom=self.root, export=self.export, character="sample", package=self.package)

    def test_sibling_templates(self):
        """Resolves dependent paths from a single DCC input."""
        template = "{export-grandparent-dir}/packages/{character-name}"
        self.assertEqual(self.package, variables.resolve(template, self.values, "package"))
        rig = "{package-parent-dir}/{character-name}.rig"
        self.assertEqual(os.path.join(self.root, "packages", "sample.rig"),
                         variables.resolve(rig, self.values, "project"))

    def test_shortest_valid_prefix(self):
        """Avoids self references, partial folder matches and longer replacements."""
        path = os.path.join(self.package, "sample.rig")
        self.assertEqual("{package-dir}/sample.rig", variables.shorten(path, self.values, "project"))
        shortened = variables.shorten(self.package, self.values, "package")
        self.assertNotIn("{package-dir}", shortened)
        self.assertEqual(self.package, variables.resolve(shortened, self.values, "package"))
        adjacent = f"{self.package}_copy"
        self.assertNotIn("{package-dir}", variables.shorten(adjacent, self.values, "project"))

    def test_unknown_unavailable_and_circular(self):
        """Rejects unusable templates without falling back to the current directory."""
        for role, token in (("export", "package-dir"), ("custom", "custom-dir"), ("package", "package-parent-dir"),
                            ("project", "missing"), ("project", "rig-project-dir"), ("export", "export-dir")):
            with self.subTest(role=role, token=token), self.assertRaises(ValueError):
                variables.resolve(f"{{{token}}}/sample", self.values, role)
        with self.assertRaises(ValueError):
            variables.resolve("relative/path", self.values, "package")
        self.assertEqual("", variables.resolve("", self.values, "package"))
        self.assertEqual("", variables.context()["export-parent-dir"])

    def test_source_protection(self):
        """Distinguishes a sibling from an export descendant."""
        self.assertTrue(MetaHumanManagerModel.is_inside_export(os.path.join(self.export, "new"), self.export))
        self.assertFalse(MetaHumanManagerModel.is_inside_export(f"{self.export}_package", self.export))

    def test_nearest_parent(self):
        """Handles uncreated project folders."""
        self.assertEqual(self.root, variables.existing_folder(self.package))


class TestTopology(unittest.TestCase):
    """Checks indexed polygon cycles without comparing positions."""

    def test_equivalent_order(self):
        """Allows face reordering, winding reversal and rotated corner lists."""
        reference = ([3, 4], [0, 1, 2, 2, 1, 3, 4])
        target = ([4, 3], [3, 1, 2, 4, 1, 2, 0])
        topology.validate_topology(5, reference, 5, target)

    def test_mismatch(self):
        """Rejects broken vertex correspondence even with matching counts."""
        reference = ([4], [0, 1, 2, 3])
        for count, target in ((5, reference), (4, ([4], [0, 2, 1, 3])), (4, ([4], [0, 1, 2, 4])),
                              (4, ([3, 3], [0, 1, 2, 1, 2, 3])), (4, ([4], [0, 1, 2]))):
            with self.subTest(count=count, target=target), self.assertRaises(ValueError):
                topology.validate_topology(4, reference, count, target)
