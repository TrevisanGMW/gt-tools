"""Preference actions and template context for MetaHuman Manager."""

from functools import partial

from gt.core.metahuman import character_package, metahuman_constants
from gt.tools.metahuman_manager import metahuman_manager_constants as constants
from gt.tools.metahuman_manager import metahuman_manager_paths as paths
from gt.tools.metahuman_manager import metahuman_manager_settings as settings
from gt.tools.metahuman_manager import metahuman_manager_variables as variables
from gt.ui import qt_import as qt
from gt.utils import request


class PreferencesController:
    """Coordinates persistent behavior and resolves paths at action time."""

    def __init__(self, main):
        """Binds path editors and menu actions.

        Args:
            main (MetaHumanManagerController): Main controller.
        """
        self.main = main
        self.model = main.model
        self.view = main.view
        self.package_name = ""
        self.viewer = settings.VariableViewer(self.view, self.context, self.references)
        view = self.view
        view.preferences_action.triggered.connect(self.edit)
        view.variables_action.triggered.connect(self.show_variables)
        view.reset_action.triggered.connect(self.reset)
        view.docs_action.triggered.connect(self.open_docs)
        self.rows = {}
        for role, field, callback in (
            ("setup", view.package_root_field, main.on_package_field_edited),
            ("export", view.export_field, main.refresh_export_info),
            ("package", view.package_dir_field, main.on_package_dir_edited),
            ("project", view.project_path_field, self.refresh_viewer),
        ):
            if role in ("setup", "project"):
                field.editingFinished.connect(self.refresh_viewer)
            restore = partial(self.restore, role) if role in ("package", "project") else None
            self.rows[role] = paths.PathActions(
                field, role, partial(self.context_for, role), view.set_status,
                partial(self.model.get_setting, "shorten_paths"), callback, restore)

    def open_docs(self):
        """Opens the tool documentation."""
        import webbrowser

        webbrowser.open(request.get_package_docs_url("metahuman_manager"))

    def select_startup(self, ready):
        """Chooses the initial tab before any caller override.

        Args:
            ready (bool): Dependencies ready.
        """
        startup = self.model.get_setting("startup_tab")
        index = constants.TAB_CHARACTER if ready else constants.TAB_SETUP
        if startup in constants.TAB_NAMES:
            index = constants.TAB_NAMES.index(startup)
        elif startup == "Last Used" and self.model.get_setting("last_tab") in range(len(constants.TAB_NAMES)):
            index = self.model.get_setting("last_tab")
        self.view.tabs.setCurrentIndex(index)

    def context(self, custom=None):
        """Gets live values for the active character.

        Args:
            custom (str): Unsaved directory template.

        Returns:
            dict: Variables and values.
        """
        info = self.main.export_info
        name = self.package_name or info.get("name")
        desktop = qt.QtCore.QStandardPaths
        return variables.context(
            self.model.project_dir, self.model.get_setting("custom_dir") if custom is None else custom,
            info.get("root") or "", character_package.sanitize_package_name(name) if name else "",
            self.main.get_package_dir(), desktop.writableLocation(desktop.DesktopLocation))

    def context_for(self, role):
        """Uses export metadata for building and package metadata for rigging.

        Args:
            role (str): Destination field.

        Returns:
            dict: Context for the field.
        """
        values = self.context()
        name = self.main.export_info.get("name")
        if role == "package" and name:
            values["character-name"] = character_package.sanitize_package_name(name)
        return values

    def references(self, templates=None):
        """Collects references without scanning files or Maya scenes.

        Args:
            templates (dict): Unsaved preferences when the editor is open.

        Returns:
            dict: Direct and indirect field uses grouped by token.
        """
        from gt.core import env_vars

        return env_vars.find_references([
            {"label": "Setup", "data": {"Package": self.view.package_root_field.text()}},
            {"label": "Character", "defines": "export-dir", "data": {"DCC Export": self.view.export_field.text()}},
            {"label": "Character", "defines": "package-dir", "data": {"Package": self.view.package_dir_field.text()}},
            {"label": "Body Rig", "data": {"Rig Project": self.view.project_path_field.text()}},
            {"label": "Preferences", "defines": "custom-dir",
             "data": {"Custom Directory": (templates or self.model.settings)["custom_dir"]}},
            {"label": "Preferences", "data": {
                "Default Character Package": templates["package_template"] if templates else self.default("package"),
                "Default Body Rig Project": templates["project_template"] if templates else self.default("project"),
            }},
        ])

    def refresh_viewer(self):
        """Updates visible references after a path edit."""
        if self.viewer.isVisible():
            self.viewer.refresh()

    def show_variables(self):
        """Refreshes and raises the viewer."""
        self.refresh_viewer()
        self.viewer.show()
        self.viewer.raise_()

    def edit(self):
        """Applies only accepted settings."""
        editor = settings.Preferences(self.view, self.model.settings, self.context, self.references)
        if editor.exec_():
            self.apply(editor.result_values, editor.reset_requested)
        editor.deleteLater()

    def reset(self):
        """Confirms resetting saved preferences."""
        if settings.confirm_reset(self.view):
            self.apply({}, True)

    def apply(self, changes, reset):
        """Reevaluates dependent outputs while preserving manual overrides.

        Args:
            changes (dict): Accepted preferences.
            reset (bool): Clear remembered settings first.
        """
        if reset:
            self.model.settings.update(constants.DEFAULT_SETTINGS)
            self.main.load_view_values()
            self.view.project_path_field.clear()
            self.main.last_suggested_package = self.main.last_suggested_project = ""
        self.model.settings.update(changes)
        self.main.refresh_export_info()
        self.main.fit.check_topology()
        if self.view.tabs.currentIndex() == constants.TAB_FIT:
            self.main.fit.ensure_guides()
        if self.model.save_settings():
            self.view.set_status("Preferences saved.")
        else:
            self.view.set_status("Could not save preferences.")

    def default(self, role):
        """Preserves Auto Rigger locations for unmodified defaults.

        Args:
            role (str): Output role.

        Returns:
            str: Template for the current context.
        """
        template = self.model.get_setting(f"{role}_template")
        if self.model.project_dir and template == constants.DEFAULT_SETTINGS[f"{role}_template"]:
            if role == "package":
                return f"{{rig-project-dir}}/{metahuman_constants.PACKAGE_DEFAULT_PARENT}/{{character-name}}"
            return "{rig-project-dir}/{character-name}_biped.rig"
        return template

    def restore(self, role, checked=False):
        """Resets a single override.

        Args:
            role (str): Field to restore.
            checked (bool): Qt action state.
        """
        template = self.default(role)
        self.rows[role].field.setText(template)
        if role == "package":
            self.main.last_suggested_package = template
            self.main.on_package_dir_edited()
        else:
            self.main.last_suggested_project = template
        self.rows[role].resolved()
