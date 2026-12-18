"""
MetaHuman Manager Model

Holds the tool settings, the project context and the custom mesh list, and persists the settings.
Pure Python: importable and testable outside Maya.
"""

from gt.tools.metahuman_manager import metahuman_manager_constants as constants
from gt.core.metahuman import metahuman_constants as mh_constants
from gt.core.metahuman import character_package
import logging
import copy
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class MetaHumanManagerModel:
    """State of the MetaHuman Manager tool."""

    def __init__(self, project_dir="", package_dir="", prefs=None):
        """Initializes the model.

        Args:
            project_dir (str, optional): Rig project folder (packages are suggested inside it).
            package_dir (str, optional): Character package to open.
            prefs (Prefs, optional): Preferences object. Created lazily when not provided.
        """
        self.project_dir = project_dir or ""
        self.settings = copy.deepcopy(constants.DEFAULT_SETTINGS)
        self.target_meshes = []
        self._prefs = prefs
        self.load_settings()
        if not self.settings["remember_export"]:
            self.settings["export_dir"] = ""
        if not package_dir and self.settings["remember_package"]:
            self.settings["package_dir"] = self.settings["saved_package"]
        if package_dir:
            self.settings["package_dir"] = os.path.normpath(package_dir)

    # ------------------------------------------------------------------ settings
    def get_prefs(self):
        """Gets the preferences object (created on first use).

        Returns:
            Prefs or None: Preferences, or None when unavailable.
        """
        if self._prefs is None:
            try:
                import gt.core.prefs as core_prefs

                self._prefs = core_prefs.Prefs(constants.PREFS_NAME)
            except Exception as error:
                logger.debug(f"Unable to load MetaHuman Manager preferences: {error}")
        return self._prefs

    def load_settings(self):
        """Loads persistent settings from preferences."""
        prefs = self.get_prefs()
        if prefs is None:
            return
        stored = prefs.get_raw_preferences() or {}
        for key in constants.PERSISTENT_SETTINGS:
            if key not in stored:
                continue
            default_value = constants.DEFAULT_SETTINGS[key]
            if isinstance(stored[key], type(default_value)):
                self.settings[key] = stored[key]
            elif isinstance(default_value, float) and isinstance(stored[key], int):
                self.settings[key] = float(stored[key])

    def save_settings(self):
        """Saves persistent settings.

        Returns:
            bool: True when saved.
        """
        prefs = self.get_prefs()
        if prefs is None:
            return False
        stored = prefs.get_raw_preferences() or {}
        for key in constants.PERSISTENT_SETTINGS:
            stored[key] = self.settings[key]
        if not self.settings["remember_export"]:
            stored["export_dir"] = ""
        if not self.settings["remember_package"]:
            stored["saved_package"] = ""
        prefs.set_raw_preferences(stored)
        return prefs.save()

    def get_setting(self, key):
        """Gets a setting.

        Args:
            key (str): Setting key.

        Returns:
            any: Setting value.
        """
        return self.settings.get(key, constants.DEFAULT_SETTINGS.get(key))

    def set_setting(self, key, value):
        """Sets a setting (unknown keys are ignored).

        Args:
            key (str): Setting key.
            value (any): New value.

        Returns:
            bool: True when the key is known.
        """
        if key not in constants.DEFAULT_SETTINGS:
            return False
        self.settings[key] = value
        return True

    def reset_fit_settings(self):
        """Resets the fit settings to their defaults."""
        for key in constants.FIT_SETTINGS:
            self.settings[key] = constants.DEFAULT_SETTINGS[key]

    def get_requested_parts(self):
        """Gets the parts the user wants to build.

        Returns:
            list: Part names. e.g. ["face", "body"].
        """
        parts = []
        if self.get_setting("build_face"):
            parts.append(mh_constants.PART_FACE)
        if self.get_setting("build_body"):
            parts.append(mh_constants.PART_BODY)
        return parts

    # ------------------------------------------------------------------ package paths
    def suggest_package_dir(self, character_name, export_root=""):
        """Suggests where to create a character package.

        Inside the rig project ("<project>/metahuman/<character>") when a project is known, otherwise next to the
        export folder (never inside it).

        Args:
            character_name (str): Character name.
            export_root (str, optional): Export folder.

        Returns:
            str: Suggested folder, or an empty string when no base folder is known.
        """
        if self.project_dir:
            return character_package.suggest_package_dir(self.project_dir, character_name)
        if export_root:
            parent_dir = os.path.dirname(os.path.normpath(export_root))
            folder_name = f"{character_package.sanitize_package_name(character_name)}_package"
            return os.path.join(parent_dir, folder_name)
        return ""

    @staticmethod
    def is_inside_export(path, export_root):
        """Tests a destination against the source, including directory links.

        Args:
            path (str): Proposed destination.
            export_root (str): Selected DCC folder.

        Returns:
            bool: Whether destination is inside the source.
        """
        if not export_root:
            return False
        source = os.path.normcase(os.path.realpath(export_root))
        destination = os.path.normcase(os.path.realpath(path))
        try:
            return os.path.commonpath([source, destination]) == source
        except ValueError:
            return False

    def validate_package_dir(self, package_dir, export_root=""):
        """Checks a package folder before building into it.

        Args:
            package_dir (str): Package folder.
            export_root (str, optional): Export folder (packages can't be created inside it).

        Returns:
            str: Problem description, or an empty string when the folder can be used.
        """
        if not package_dir:
            return "Choose where to create the character package."
        if not os.path.isabs(package_dir):
            return "Use an absolute folder path for the character package."
        if self.is_inside_export(package_dir, export_root):
            return "The character package can't be inside the export folder. Pick another folder."
        if os.path.exists(package_dir) and not os.path.isdir(package_dir):
            return "Choose a folder instead of an existing file."
        if os.path.isdir(package_dir) and os.listdir(package_dir) and not character_package.read_manifest(package_dir):
            return "This folder is not empty and is not a character package. Pick an empty or new folder."
        return ""

    # ------------------------------------------------------------------ target meshes
    def add_target_meshes(self, mesh_names):
        """Adds custom meshes (duplicates ignored).

        Args:
            mesh_names (list): Mesh names.

        Returns:
            list: Added names.
        """
        added = []
        for mesh_name in mesh_names or []:
            if mesh_name and mesh_name not in self.target_meshes:
                self.target_meshes.append(mesh_name)
                added.append(mesh_name)
        return added

    def remove_target_meshes(self, mesh_names):
        """Removes custom meshes.

        Args:
            mesh_names (list): Mesh names.

        Returns:
            int: Number of removed names.
        """
        before = len(self.target_meshes)
        self.target_meshes = [name for name in self.target_meshes if name not in (mesh_names or [])]
        return before - len(self.target_meshes)
