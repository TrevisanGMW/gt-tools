"""Regression tests for project file registration without writing Windows settings."""

import os
import unittest
from contextlib import nullcontext
from unittest import mock

from gt.tools.batch_processor import batch_processor_file_association as association
from gt.tools.batch_processor import standalone_main


class TestFileAssociation(unittest.TestCase):
    """Check interpreter resolution, registration and scoped removal."""

    def setUp(self):
        """Replace Windows access with in-memory values."""
        self.values = {}
        self.paths = {"2032": os.path.abspath("Maya 2032/mayapy.exe"), "2031": os.path.abspath("Maya 2031/mayapy.exe")}
        self.registry = mock.MagicMock()
        for patcher in (
            mock.patch.object(association, "winreg", self.registry, create=True),
            mock.patch.object(association, "_notify_shell"),
            mock.patch.object(association, "_windowless_python", return_value=""),
            mock.patch.object(association, "_read", lambda path, name: self.values.get((path, name))),
            mock.patch.object(os.path, "isfile", return_value=True),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.registry.CreateKeyEx.side_effect = lambda root, path, *args: nullcontext(path)
        self.registry.OpenKey.side_effect = self.registry.CreateKeyEx.side_effect
        self.registry.SetValueEx.side_effect = self._set_value
        self.registry.DeleteValue.side_effect = lambda path, name: self.values.pop((path, name), None)

    def _set_value(self, path, name, reserved, value_type, value):
        """Record a simulated write.

        Args:
            path (str): Registry path.
            name (str): Registry name.
            reserved (int): Unused registry argument.
            value_type (int): Registry type.
            value (str): Stored data.
        """
        self.values[path, name] = value

    def test_latest_and_pinned(self):
        """A new install makes latest stale but keeps an explicit selection valid."""
        self.assertEqual(("Not registered", ""), association.registration_status(self.paths))
        association.register(self.paths["2031"], "")
        self.assertEqual(("Repair needed", ""), association.registration_status(self.paths))
        association.register(self.paths["2031"], "2031")
        self.assertEqual(("Registered", "2031"), association.registration_status(self.paths))
        del self.paths["2031"]
        self.assertEqual(("Repair needed", "2031"), association.registration_status(self.paths))

    def test_open_command_and_removal(self):
        """Quote the editor command and preserve other registered handlers."""
        other = {(association.OPEN_WITH, "Example.Other"): "", (association.REGISTERED, "Other"): "Example"}
        self.values.update(other)
        interpreter = self.paths["2032"]
        association.register(interpreter, "")
        self.assertEqual(("Registered", ""), association.registration_status(self.paths))
        self.assertEqual(
            f'"{interpreter}" "{association.SCRIPT}" --launch-with "{interpreter}" --project-file "%1"',
            self.values[rf"{association.PROJECT_KEY}\shell\open\command", ""],
        )
        self.assertFalse(any("UserChoice" in path for path, name in self.values))
        association.unregister()
        self.assertEqual(other, self.values)

    def test_windowless_command(self):
        """A GUI launcher keeps the pinned Maya interpreter and quotes the project argument."""
        interpreter = self.paths["2031"]
        launcher = os.path.abspath("Python GUI/pythonw.exe")
        with mock.patch.object(association, "_windowless_python", return_value=launcher):
            association.register(interpreter, "2031")
            pair = (rf"{association.PROJECT_KEY}\shell\open\command", "")
            self.assertEqual(
                f'"{launcher}" -I -S "{association.SCRIPT}" --launch-with "{interpreter}" --project-file "%1"',
                self.values[pair],
            )
            self.values[pair] = f'"{interpreter}" "{association.SCRIPT}" --project-file "%1" --hide-console'
            self.assertEqual(("Repair needed", "2031"), association.registration_status(self.paths))

    def test_editor_process(self):
        """The editor gets a separate project argument and no console."""
        interpreter = self.paths["2032"]
        project = os.path.abspath("Demo & test.batch")
        with mock.patch("subprocess.CREATE_NO_WINDOW", 0x08000000, create=True):
            with mock.patch("subprocess.Popen") as start:
                self.assertEqual(0, standalone_main.launch_windowless(interpreter, project))
        args, options = start.call_args
        self.assertEqual([interpreter, association.SCRIPT, "--project-file", project], args[0])
        self.assertEqual(0x08000000, options["creationflags"])

    def test_conflicting_application(self):
        """Do not replace or remove another program using the same display name."""
        pair = (association.REGISTERED, association.APP_NAME)
        self.values[pair] = "Other"
        with self.assertRaises(ValueError):
            association.register(self.paths["2032"], "")
        association.unregister()
        self.assertEqual({pair: "Other"}, self.values)

    def test_missing_files(self):
        """Missing files prevent registration before any registry writes."""
        with mock.patch.object(os.path, "isfile", return_value=False), self.assertRaises(ValueError):
            association.register(self.paths["2032"], "")
        self.assertEqual({}, self.values)

    def test_discovery(self):
        """Skip missing executables and sort detected versions newest first."""
        self.registry.OpenKey.side_effect = FileNotFoundError
        installs = {version: os.path.dirname(path) for version, path in reversed(list(self.paths.items()))}
        installs["2033"] = os.path.abspath("Missing")
        with mock.patch("gt.utils.system.get_available_maya_install_dirs", return_value=installs):
            with mock.patch.object(os.path, "isfile", side_effect=lambda path: "Missing" not in path):
                self.assertEqual(["2032", "2031"], list(association.discover_interpreters()))
