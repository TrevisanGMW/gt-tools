"""
MetaHuman Manager Controller

Connects the view and the model, and runs the MetaHuman services:
    - Setup: package install (copy or zip extraction), checks and loading (package_install, session_env).
    - Character: export reading and background assembly (export_folder, package_builder, assembly).
    - Body Rig: biped project export (metahuman_manager_biped).
    - Custom Face Mesh: delegated to FitTabController (metahuman_manager_fit).
"""

from gt.tools.metahuman_manager import metahuman_manager_constants as constants
from gt.tools.metahuman_manager.metahuman_manager_fit import FitTabController
from gt.tools.metahuman_manager.metahuman_manager_preferences_controller import PreferencesController
from gt.core.metahuman import metahuman_constants as mh_constants
from gt.core.metahuman import capability_report
from gt.core.metahuman import character_package
from gt.core.metahuman import package_builder
from gt.core.metahuman import package_install
from gt.core.metahuman import export_folder
from gt.core.metahuman import package_env
from gt.core.metahuman import session_env
from gt.core.metahuman import assembly
import gt.ui.qt_import as ui_qt
import webbrowser
import traceback
import logging
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

JOB_ASSEMBLY = "assembly"
JOB_INSTALL = "install"


class MetaHumanManagerController:
    """Wires the MetaHuman Manager view to its model and services."""

    def __init__(self, model, view, on_package_ready=None):
        """Initializes the controller and shows the view.

        Args:
            model (MetaHumanManagerModel): Tool model.
            view (MetaHumanManagerView): Tool view.
            on_package_ready (callable, optional): Called with the package folder after a successful build or
                                                   when "Use In Auto Rigger" is clicked.
        """
        self.model = model
        self.view = view
        self.view.controller = self
        self.on_package_ready = on_package_ready
        self.job = None
        self.job_kind = ""
        self.job_steps = 0
        self.pending_build = None
        self.export_info = {}
        self.last_suggested_package = ""
        self.last_suggested_project = ""
        self.fit = FitTabController(self)
        self.poll_timer = ui_qt.QtCore.QTimer()
        self.poll_timer.setInterval(constants.POLL_INTERVAL_MS)
        self.poll_timer.timeout.connect(self.poll_job)
        self.load_view_values()
        self.preferences = PreferencesController(self)
        self.connect_signals()
        self.view.set_close_callback(self.on_close)
        self.view.show()
        self.purge_removed_packages()
        ready = self.refresh_dependencies(apply_package=True, quiet=True)
        self.refresh_export_info()
        self.preferences.select_startup(ready)

    # ------------------------------------------------------------------ general
    def get_package_dir(self):
        """Gets the current character package folder.

        Returns:
            str: Package folder (may be empty).
        """
        return self.model.get_setting("package_dir")

    def load_view_values(self):
        """Copies model values into the widgets."""
        view = self.view
        view.package_root_field.setText(self.get_field_text_for(session_env.get_saved_package_dir()))
        view.export_field.setText(self.model.get_setting("export_dir"))
        view.package_dir_field.setText(self.get_package_dir())
        view.trust_chk.setChecked(self.model.get_setting("trust_external_dir"))
        view.build_face_chk.setChecked(self.model.get_setting("build_face"))
        view.build_body_chk.setChecked(self.model.get_setting("build_body"))
        view.keep_lods_chk.setChecked(self.model.get_setting("keep_lods"))
        view.textures_chk.setChecked(self.model.get_setting("import_textures"))
        view.standard_wrinkles_chk.setChecked(self.model.get_setting("standard_wrinkle_maps"))
        view.standard_wrinkles_chk.setEnabled(view.textures_chk.isChecked())
        view.include_face_chk.setChecked(self.model.get_setting("include_face_module"))
        view.include_body_chk.setChecked(self.model.get_setting("include_body_module"))
        view.use_package_btn.setVisible(self.on_package_ready is not None)
        self.fit.load_view_values()

    def bind_checkbox(self, checkbox, setting_key):
        """Stores a checkbox value in the model when toggled.

        Args:
            checkbox (QCheckBox): Checkbox.
            setting_key (str): Model setting key.
        """
        checkbox.toggled.connect(lambda value: self.model.set_setting(setting_key, value))

    def connect_signals(self):
        """Connects widget signals."""
        view = self.view
        view.open_fab_btn.clicked.connect(lambda *args: webbrowser.open(mh_constants.FAB_URL))
        view.open_docs_btn.clicked.connect(lambda *args: webbrowser.open(mh_constants.DOCUMENTATION_URL))
        view.source_zip_btn.clicked.connect(self.browse_source_zip)
        view.install_btn.clicked.connect(self.install_package_copy)
        view.open_external_btn.clicked.connect(self.open_external_folder)
        view.remove_cache_btn.clicked.connect(self.remove_cached_package)
        view.package_root_field.editingFinished.connect(self.on_package_field_edited)
        view.check_btn.clicked.connect(lambda *args: self.refresh_dependencies(apply_package=True))
        view.autoload_chk.toggled.connect(self.set_rig_logic_autoload)
        view.describe_btn.clicked.connect(self.show_what_gets_loaded)
        view.export_field.editingFinished.connect(self.refresh_export_info)
        view.package_dir_field.editingFinished.connect(self.on_package_dir_edited)
        for checkbox, setting_key in (
            (view.trust_chk, "trust_external_dir"),
            (view.build_face_chk, "build_face"),
            (view.build_body_chk, "build_body"),
            (view.keep_lods_chk, "keep_lods"),
            (view.textures_chk, "import_textures"),
            (view.standard_wrinkles_chk, "standard_wrinkle_maps"),
            (view.include_face_chk, "include_face_module"),
            (view.include_body_chk, "include_body_module"),
        ):
            self.bind_checkbox(checkbox, setting_key)
        view.textures_chk.toggled.connect(view.standard_wrinkles_chk.setEnabled)
        view.build_btn.clicked.connect(self.build_package)
        view.cancel_btn.clicked.connect(self.cancel_job)
        view.use_package_btn.clicked.connect(self.send_package_to_rigger)
        view.preview_face_btn.clicked.connect(lambda *args: self.import_package_preview(mh_constants.PART_FACE))
        view.preview_body_btn.clicked.connect(lambda *args: self.import_package_preview(mh_constants.PART_BODY))
        view.export_project_btn.clicked.connect(self.export_biped_project)
        view.open_rigger_btn.clicked.connect(self.open_in_auto_rigger)
        self.fit.connect_signals()

    def on_close(self):
        """Saves settings and stops background work when the window closes."""
        self.model.set_setting("last_tab", self.view.tabs.currentIndex())
        self.model.set_setting("saved_package", self.get_package_dir())
        self.model.save_settings()
        self.poll_timer.stop()
        if self.job is not None:
            self.job.cancel()

    def report_error(self, action, error):
        """Shows an error in the status line and logs the traceback.

        Args:
            action (str): What was being done.
            error (Exception): Error.
        """
        logger.debug(traceback.format_exc())
        logger.warning(f"{action} failed: {error}")
        if self.model.get_setting("report_errors"):
            self.view.tabs.setCurrentIndex(constants.TAB_REPORT)
        self.view.set_status(f"{action} failed: {error}")

    @staticmethod
    def open_folder(folder):
        """Opens a folder in the file browser.

        Args:
            folder (str): Folder path.
        """
        import gt.utils.system as utils_system

        utils_system.open_file_dir(folder)

    # ------------------------------------------------------------------ setup tab
    def get_package_root(self):
        """Gets the MetaHuman for Maya package root to use: the package field, or the local cache when it's empty.

        Returns:
            str: Package root, or an empty string when none is found.
        """
        package_input = self.preferences.rows["setup"].resolved()
        if not self.view.package_root_field.text().strip():
            return self.get_cached_package_root()
        if not os.path.isdir(package_input):
            return ""
        return package_env.find_package_root(package_input) or ""

    @staticmethod
    def get_cached_package_root():
        """Gets the selected cached package or the newest available version.

        Returns:
            str: Package root, or an empty string when the cache is empty.
        """
        saved_dir = session_env.get_saved_package_dir()
        if saved_dir and package_install.get_managed_folder(saved_dir):
            return saved_dir
        managed_packages = package_install.find_managed_packages()
        return managed_packages[0][1] if managed_packages else ""

    @staticmethod
    def get_field_text_for(package_root):
        """Gets the package field text for a package: empty for the local cache (shown in the cache label).

        Args:
            package_root (str): Package root.

        Returns:
            str: Field text.
        """
        return "" if package_install.get_managed_folder(package_root) else (package_root or "")

    @staticmethod
    def riglogic_needs_restart(package_root):
        """Checks whether the loaded RigLogic plug-in belongs to a different package.

        Args:
            package_root (str): Selected package folder.

        Returns:
            bool: True when the current session still uses a different copy.
        """
        plugin_path = session_env.get_plugin_path(mh_constants.RIG_LOGIC_PLUGIN)
        folder_key = os.path.normcase(os.path.abspath(package_root)) + os.sep
        return bool(plugin_path) and not os.path.normcase(os.path.abspath(plugin_path)).startswith(folder_key)

    def update_cache_label(self, package_root):
        """Describes the local cache and whether this session uses it.

        Args:
            package_root (str): Package root in use (may be empty).
        """
        managed_packages = package_install.find_managed_packages()
        if not managed_packages:
            self.view.set_cache_state(
                "Local cache is empty. Pick the downloaded zip ('Zip...') to extract it there.", in_use=False)
            return
        versions = ", ".join(version or "unknown" for version, _ in managed_packages)
        if package_install.get_managed_folder(package_root):
            version = package_env.read_package_info(package_root).get("Version", "") or "unknown"
            text = f"✔ Local cache selected: MetaHuman for Maya {version}\n{package_root}"
            if self.riglogic_needs_restart(package_root):
                text += "\nRigLogic is loaded from another location. Restart Maya to switch copies."
            if len(managed_packages) > 1:
                text += f"\nVersions in the cache: {versions}"
            self.view.set_cache_state(text, in_use=True)
            return
        self.view.set_cache_state(
            f"Local cache has MetaHuman for Maya {versions}, but the 'Package' field points somewhere else.\n"
            "Clear the field to use the local cache.", in_use=False)

    def update_setup_actions(self):
        """Enables and highlights the Setup actions that make sense for the package in the field."""
        package_root = self.get_package_root()
        busy = self.job is not None
        can_copy = bool(package_root) and not package_install.get_managed_folder(package_root) and not busy
        self.view.install_btn.setEnabled(can_copy)
        self.view.trust_chk.setEnabled(can_copy)
        self.view.set_highlighted(self.view.install_btn, can_copy)
        self.view.describe_btn.setEnabled(bool(package_root))
        self.view.remove_cache_btn.setEnabled(bool(self.get_cached_package_root()) and not busy)
        self.update_cache_label(package_root)
        self.update_autoload_checkbox()

    def update_autoload_checkbox(self):
        """Shows the RigLogic auto load state (enabled only when the plug-in is loaded)."""
        loaded = session_env.is_plugin_loaded(mh_constants.RIG_LOGIC_PLUGIN)
        checkbox = self.view.autoload_chk
        checkbox.blockSignals(True)
        checkbox.setChecked(loaded and session_env.get_plugin_autoload(mh_constants.RIG_LOGIC_PLUGIN))
        checkbox.setEnabled(loaded)
        checkbox.blockSignals(False)

    def set_rig_logic_autoload(self, enabled):
        """Turns RigLogic auto loading on or off in Maya's Plug-in Manager.

        Args:
            enabled (bool): Auto load state.
        """
        try:
            plugin_path = session_env.set_plugin_autoload(mh_constants.RIG_LOGIC_PLUGIN, bool(enabled))
        except Exception as error:
            self.report_error("Changing the RigLogic auto load", error)
            self.update_autoload_checkbox()
            return
        if enabled:
            self.view.set_status(f"RigLogic loads when Maya starts (Plug-in Manager auto load): {plugin_path}")
        else:
            self.view.set_status("RigLogic no longer loads when Maya starts. gt-tools still loads it when needed.")
        self.update_autoload_checkbox()

    def browse_source_zip(self):
        """Picks the downloaded package zip and extracts it into the local cache."""
        start_dir = os.path.dirname(self.preferences.rows["setup"].resolved()) or os.path.expanduser("~")
        file_path, _ = ui_qt.QtWidgets.QFileDialog.getOpenFileName(
            self.view, "MetaHuman for Maya Zip", start_dir, "Zip (*.zip)")
        if file_path:
            self.view.package_root_field.setText(os.path.normpath(file_path))
            self.install_package_copy()

    def browse_package_root(self):
        """Browses for an extracted MetaHuman for Maya folder."""
        self.preferences.rows["setup"].browse()

    def on_package_field_edited(self):
        """Extracts a typed zip path, or checks a typed folder."""
        package_input = self.preferences.rows["setup"].resolved()
        if package_input.lower().endswith(".zip") and os.path.isfile(package_input):
            self.install_package_copy()
            return
        ready = self.refresh_dependencies(apply_package=True, quiet=True)
        package_root = self.get_package_root()
        if package_input and not package_root:
            self.view.set_status("No MetaHuman for Maya package found there. Pick the zip or the extracted folder.")
        elif package_root and not package_install.get_managed_folder(package_root):
            self.view.set_status("Package found. 'Copy Package To Local Cache' is recommended: one stable, trusted "
                                 "place for every Maya version.")
        elif package_root:
            self.view.set_status("MetaHuman for Maya is ready." if ready else
                                 "MetaHuman for Maya is not ready. Hover the red rows for details.")

    def install_package_copy(self):
        """Copies the package folder (or extracts the zip) into the local cache in the background."""
        source_path = self.preferences.rows["setup"].resolved()
        if not source_path or not os.path.exists(source_path):
            self.view.set_status("Pick the downloaded zip ('Zip...') or an extracted folder ('Folder...') first.")
            return
        if self.job is not None:
            self.view.set_status("Wait for the current background work to finish (or cancel it).")
            return
        source_root = self.get_package_root()
        if source_root and package_install.get_managed_folder(source_root):
            self.view.set_status("This package is already in the local cache.")
            return
        is_zip = os.path.isfile(source_path)
        self.job = package_install.PackageInstallJob(source_path)
        self.job_kind = JOB_INSTALL
        self.job.start()
        self.view.set_busy(True)
        self.update_setup_actions()
        action = "Extracting" if is_zip else "Copying"
        self.view.set_progress(0, f"{action} MetaHuman for Maya into the local cache...")
        self.view.set_status(f"{action} into {package_install.get_external_dir()} in the background.")
        self.poll_timer.start()

    def finish_install(self):
        """Uses the installed copy (clears the package field), trusts the local cache when requested, re-checks."""
        job = self.job
        if job.error:
            self.view.set_status(f"Copy failed: {job.error}")
            return
        package_root = job.package_root
        session_env.set_saved_package_dir(package_root)
        self.view.package_root_field.setText("")
        trusted_text = ""
        if self.model.get_setting("trust_external_dir"):
            try:
                if package_install.add_trusted_path(package_install.get_external_dir()):
                    trusted_text = " The local cache is a trusted location."
            except Exception as error:
                logger.debug(f"Unable to add trusted location: {error}")
        self.refresh_dependencies(apply_package=True, quiet=True)
        reused = "An existing copy of this version was reused." if job.skipped else "Copy complete."
        if self.riglogic_needs_restart(package_root):
            self.view.set_status(f"{reused} Restart Maya before deleting the download.{trusted_text}")
        else:
            self.view.set_status(f"{reused} You can delete the download.{trusted_text}")

    def open_external_folder(self):
        """Opens the local cache folder (creates it first)."""
        external_dir = package_install.get_external_dir()
        try:
            os.makedirs(external_dir, exist_ok=True)
        except OSError as error:
            self.report_error("Creating the local cache folder", error)
            return
        self.open_folder(external_dir)

    def purge_removed_packages(self):
        """Deletes what is left of copies removed in an earlier session (files that were in use then)."""
        try:
            package_install.purge_removed_packages()
        except Exception as error:
            logger.debug(f"Unable to purge removed packages: {error}")

    def remove_cached_package(self):
        """Removes the MetaHuman for Maya copy from the local cache, after a confirmation."""
        package_root = self.get_cached_package_root()
        if not package_root:
            self.view.set_status("The local cache is empty.")
            return
        if self.job is not None:
            self.view.set_status("Wait for the current background work to finish (or cancel it).")
            return
        folder = package_install.get_managed_folder(package_root)
        if not folder:
            self.view.set_status("The cached package changed. Check the package again.")
            self.update_setup_actions()
            return
        size_gb = package_install.get_folder_size(folder) / (1024.0 ** 3)
        message_box = ui_qt.QtWidgets.QMessageBox
        answer = message_box.question(
            self.view, "Remove From Local Cache",
            f"Delete this MetaHuman for Maya copy ({size_gb:.1f} GB)?\n\n{folder}\n\n"
            "The downloaded zip or folder is not touched. MetaHuman rigs need the package again (pick the zip) "
            "before they can be built or evaluated.",
            message_box.StandardButton.Yes | message_box.StandardButton.No, message_box.StandardButton.No)
        if answer != message_box.StandardButton.Yes:
            self.view.set_status("Nothing was removed.")
            return
        try:
            leftover_count = package_install.remove_managed_package(package_root)
        except Exception as error:
            self.report_error("Removing the local cache copy", error)
            return
        autoload_text = self.disable_autoload_from(folder)
        if not self.preferences.rows["setup"].resolved():
            session_env.set_saved_package_dir("")
        self.refresh_dependencies(apply_package=False, quiet=True)
        leftover_text = (f" {leftover_count} file(s) in use by this Maya session are deleted the next time the "
                         "MetaHuman Manager opens (restart Maya first).") if leftover_count else ""
        self.view.set_status(f"Removed {folder}.{leftover_text}{autoload_text}")

    @staticmethod
    def disable_autoload_from(folder):
        """Turns off RigLogic auto loading when the plug-in loads from a folder that is about to be removed.

        Args:
            folder (str): Folder being removed.

        Returns:
            str: Status text (empty when nothing changed).
        """
        try:
            if not session_env.is_plugin_loaded(mh_constants.RIG_LOGIC_PLUGIN):
                return ""
            if not session_env.get_plugin_autoload(mh_constants.RIG_LOGIC_PLUGIN):
                return ""
            plugin_path = session_env.get_plugin_path(mh_constants.RIG_LOGIC_PLUGIN)
            folder_key = os.path.normcase(os.path.abspath(folder)) + os.sep
            if not os.path.normcase(os.path.abspath(plugin_path)).startswith(folder_key):
                return ""
            session_env.set_plugin_autoload(mh_constants.RIG_LOGIC_PLUGIN, False)
            return " RigLogic auto load was turned off."
        except Exception as error:
            logger.debug(f"Unable to check the RigLogic auto load: {error}")
            return ""

    def refresh_dependencies(self, apply_package=True, quiet=False):
        """Checks the package and the runtime dependencies and shows the result.

        Args:
            apply_package (bool, optional): Load the package into this session before the runtime checks.
            quiet (bool, optional): Don't write a status message.

        Returns:
            bool: True when everything needed is available.
        """
        package_input = self.preferences.rows["setup"].resolved()
        if self.view.package_root_field.text().strip() and not package_input:
            return False
        package_root = self.get_package_root()
        if package_root:
            if "{" not in self.view.package_root_field.text():
                self.view.package_root_field.setText(self.get_field_text_for(package_root))
            session_env.set_saved_package_dir(package_root)
        try:
            checks = session_env.get_dependency_report(package_dir=package_root or package_input,
                                                       apply_package=apply_package)
        except Exception as error:
            self.report_error("Dependency check", error)
            self.update_setup_actions()
            return False
        if package_root and not package_install.get_managed_folder(package_root):
            checks.append(package_env.make_check(
                "location", "Package location", mh_constants.STATUS_INFO,
                "Loaded from outside the local cache. 'Copy Package To Local Cache' gives every Maya version a "
                "stable, trusted place to load it from."))
        self.view.set_checks(checks)
        runtime_checks = [check for check in checks if check["key"].startswith(("plugin_", "python_"))]
        ready = bool(runtime_checks) and not package_env.has_errors(runtime_checks)
        self.view.tabs.setTabText(constants.TAB_SETUP, "Setup ✔" if ready else "Setup ⚠")
        self.update_setup_actions()
        if not quiet:
            self.view.set_status("MetaHuman for Maya is ready." if ready else
                                 "MetaHuman for Maya is not ready. Hover the red rows for details.")
        if not ready and quiet:
            self.view.tabs.setCurrentIndex(constants.TAB_SETUP)
        return ready

    def show_what_gets_loaded(self):
        """Shows every folder the package adds to the Maya session and why."""
        package_root = self.get_package_root()
        maya_version = session_env.get_maya_version()
        env_paths = package_env.read_env_paths(package_root, maya_version) if package_root else {}
        if not env_paths:
            self.view.set_status("Pick a valid MetaHuman for Maya folder first.")
            return
        text = package_env.build_env_description_text(package_root, env_paths)
        header = (
            "What gets loaded, and when:\n"
            "- Animators: only the RigLogic plug-in (embeddedRL4) is needed to open MetaHuman rigs. "
            "'Load RigLogic On Startup' sets it to auto load in Maya's Plug-in Manager. Nothing else is changed.\n"
            "- gt-tools: when this tool or a MetaHuman rig module needs it, the folders below are added to the "
            "current Maya session only (nothing is written to disk). They are gone after a restart.\n\n"
        )
        self.view.show_text_window(f"What Gets Loaded - Maya {maya_version}", header + text)

    # ------------------------------------------------------------------ character tab
    def browse_export(self):
        """Browses for the character DCC export."""
        self.preferences.rows["export"].browse()

    def browse_package_dir(self):
        """Browses for the character package."""
        self.preferences.rows["package"].browse()

    def on_package_dir_edited(self):
        """Stores the package folder and refreshes everything that depends on it."""
        previous = self.get_package_dir()
        self.model.set_setting("package_dir", self.preferences.rows["package"].resolved())
        if previous != self.get_package_dir():
            self.fit.fit_session = None
            self.view.topology_label.setText("Topology unchecked")
        self.model.set_setting("saved_package", self.get_package_dir())
        self.fit.reset_guides()
        self.refresh_package_info()
        self.fit.refresh_landmark_list()

    def refresh_export_info(self):
        """Reads the export folder and shows its information."""
        self.model.set_setting("export_dir", self.view.export_field.text().strip())
        export_input = self.preferences.rows["export"].resolved()
        if not export_input:
            self.export_info = {}
            self.view.export_info_label.setText("No export selected.")
            self.view.set_thumbnail("")
            self.on_package_dir_edited()
            return
        self.export_info = export_folder.read_export_info(export_input)
        if self.export_info.get("root") and self.export_info["root"] != export_input:
            self.view.export_field.setText(self.export_info["root"])
            self.model.set_setting("export_dir", self.export_info["root"])
        lines = []
        if self.export_info.get("root"):
            lines.append(f"<b>{self.export_info['name']}</b>")
            lines.append(f"Unreal Engine {self.export_info['engine_version'] or 'unknown'}"
                         f" • exported {self.export_info['exported_at'] or 'unknown'}")
            lines.append(self.describe_dna_version(self.export_info.get("head_dna")))
        for issue in self.export_info.get("issues") or []:
            lines.append(f"<span style='color: rgb(214, 182, 86);'>⚠ {issue}</span>")
        self.view.export_info_label.setText("<br>".join(line for line in lines if line))
        self.view.set_thumbnail(self.export_info.get("thumbnail", ""))
        current_package = self.view.package_dir_field.text().strip()
        if self.model.get_setting("auto_package") and (
                not current_package or current_package == self.last_suggested_package):
            suggestion = self.preferences.default("package") if self.export_info.get("root") else ""
            self.last_suggested_package = suggestion
            self.view.package_dir_field.setText(suggestion)
        self.on_package_dir_edited()

    def describe_dna_version(self, head_dna):
        """Describes the head DNA version (MH.6, from Unreal Engine 5.6 or newer, is required).

        Args:
            head_dna (str): Head DNA path.

        Returns:
            str: HTML text.
        """
        from gt.core.metahuman import dna_info

        if not head_dna:
            return ""
        db_name = dna_info.read_dna_db_name(head_dna)
        if not db_name:
            return "DNA version: unknown (finish Setup so the DNA can be read)."
        support = dna_info.get_db_support(db_name)
        color = "rgb(124, 174, 122)" if support["supported"] else "rgb(214, 106, 106)"
        self.export_info["dna_db_name"] = db_name
        self.export_info["dna_supported"] = support["supported"]
        return f"<span style='color: {color};'>DNA: {support['support_detail']}</span>"

    def refresh_package_info(self):
        """Shows the current package's state, report and body tab status."""
        package_dir = self.get_package_dir()
        manifest = character_package.read_manifest(package_dir) if package_dir else {}
        has_face = character_package.has_part(manifest, mh_constants.PART_FACE)
        has_body = character_package.has_part(manifest, mh_constants.PART_BODY)
        self.view.use_package_btn.setEnabled(bool(manifest))
        self.preferences.package_name = manifest.get("name", "")
        for row in self.preferences.rows.values():
            row.update_hint()
        self.view.preview_face_btn.setEnabled(has_face)
        self.view.preview_body_btn.setEnabled(has_body)
        self.refresh_body_tab(manifest)
        self.preferences.refresh_viewer()
        if not manifest:
            self.view.package_info_label.setText(
                "No character package here yet. 'Build Character Package' creates it." if package_dir else "")
            self.view.set_report([], "No character package loaded.")
            return
        built_parts = [part.capitalize() for part in mh_constants.PARTS if character_package.has_part(manifest, part)]
        mode = "fitted to your mesh" if manifest.get("mode") == mh_constants.MODE_CUSTOM_MESH else "MetaHuman mesh"
        text = (f"Existing package: {manifest.get('name')} ({', '.join(built_parts) or 'nothing built'}; face: "
                f"{mode}), updated {manifest.get('updated_at', '?')}. Building again replaces the checked parts.")
        self.view.package_info_label.setText(text)
        rows = manifest.get("report") or []
        self.view.set_report(rows, f"{manifest.get('name')}: {capability_report.build_summary_text(rows)}")
        fit_entry = manifest.get("fit") or {}
        if fit_entry and not self.model.target_meshes:
            self.model.add_target_meshes(fit_entry.get("target_meshes") or [])
            self.fit.refresh_target_list()

    def confirm_replace(self, path, parts=None):
        """Confirms replacement of an existing output.

        Args:
            path (str): Concrete destination.
            parts (list): Package parts being rebuilt, if applicable.

        Returns:
            bool: Whether replacement was approved.
        """
        box = ui_qt.QtWidgets.QMessageBox
        label = f"Replace the selected package parts ({', '.join(parts)})" if parts else "Replace the rig project"
        return box.question(self.view, "Replace Existing Output", f"{label}?\n\n{path}",
                            box.Yes | box.No, box.No) == box.Yes

    def build_package(self):
        """Validates the inputs and starts the background assembly."""
        if not self.export_info.get("root"):
            self.view.set_status("Pick a DCC Export folder first.")
            return
        blocking = export_folder.get_blocking_issues(self.export_info)
        if blocking:
            self.view.set_status("The export can't be used: " + " ".join(blocking))
            return
        if self.export_info.get("dna_supported") is False:
            self.view.set_status("This DNA version is not supported. Re-export the character from Unreal 5.6+.")
            return
        parts = self.model.get_requested_parts()
        if not parts:
            self.view.set_status("Check 'Face', 'Body' or both.")
            return
        package_dir = self.preferences.rows["package"].resolved()
        if not package_dir and self.view.package_dir_field.text().strip():
            return
        problem = self.model.validate_package_dir(package_dir, self.export_info["root"])
        if problem:
            self.view.set_status(problem)
            return
        if not self.refresh_dependencies(apply_package=True, quiet=True):
            self.view.set_status("Finish Setup first: MetaHuman for Maya is not ready.")
            return
        if character_package.read_manifest(package_dir) and not self.confirm_replace(package_dir, parts):
            return
        self.model.set_setting("package_dir", package_dir)
        try:
            manifest, request = package_builder.prepare_package_build(
                self.export_info,
                package_dir,
                parts,
                package_root=session_env.get_saved_package_dir(),
                maya_version=session_env.get_maya_version(),
                dna_db_name=self.export_info.get("dna_db_name", ""),
                keep_lods=self.model.get_setting("keep_lods"),
                import_textures=self.model.get_setting("import_textures"),
                standard_wrinkle_maps=self.model.get_setting("standard_wrinkle_maps"),
            )
        except Exception as error:
            self.report_error("Preparing the character package", error)
            return
        self.start_assembly(package_dir, manifest, request, "Building character package")

    def start_assembly(self, package_dir, manifest, request, label):
        """Starts a background assembly and polls it.

        Args:
            package_dir (str): Package folder.
            manifest (dict): Manifest to finalize when done.
            request (dict): Assembly request.
            label (str): Status label.
        """
        if self.job is not None:
            self.view.set_status("Wait for the current background work to finish (or cancel it).")
            return
        try:
            self.job = assembly.AssemblyProcess(request)
            self.job.start()
        except Exception as error:
            self.job = None
            self.report_error(label, error)
            return
        self.job_kind = JOB_ASSEMBLY
        self.job_steps = 0
        self.pending_build = (package_dir, manifest, label)
        self.view.set_busy(True)
        self.view.set_progress(0, f"{label}...", maximum=2 + 3 * len(request.get("parts") or {}))
        self.view.set_status(f"{label} in the background. You can keep working in Maya.")
        self.poll_timer.start()

    # ------------------------------------------------------------------ background work
    def poll_job(self):
        """Reads background progress and finishes the job when it ends."""
        if self.job is None:
            self.poll_timer.stop()
            return
        if self.job_kind == JOB_INSTALL:
            total = self.job.total_count or 1
            self.view.set_progress(self.job.done_count, f"Copying files {self.job.done_count}/{total}",
                                   maximum=total)
            if not self.job.finished:
                return
            self.stop_polling()
            self.finish_install()
            self.job = None
            self.update_setup_actions()
            return
        entries, finished = self.job.poll()
        for kind, value in entries:
            if kind == "step":
                self.job_steps += 1
                self.view.set_progress(self.job_steps, value)
        if finished:
            self.stop_polling()
            self.finish_assembly(self.job.result or {})
            self.job = None
            self.update_setup_actions()

    def stop_polling(self):
        """Stops the poll timer and re-enables the actions."""
        self.poll_timer.stop()
        self.view.set_busy(False)

    def finish_assembly(self, result):
        """Records a finished assembly in the package.

        Args:
            result (dict): Worker result.
        """
        package_dir, manifest, label = self.pending_build
        self.pending_build = None
        if not result.get("success"):
            if self.model.get_setting("report_errors"):
                self.view.tabs.setCurrentIndex(constants.TAB_REPORT)
            logger.warning(f"{label} failed:\n{result.get('error')}")
            self.view.set_status(f"{label} failed: {str(result.get('error', '')).splitlines()[0]} (see Script Editor)")
            return
        package_builder.finalize_package_build(package_dir, manifest, result)
        self.fit.reset_guides()
        self.refresh_package_info()
        self.fit.refresh_landmark_list()
        self.fit.check_topology()
        self.view.tabs.setCurrentIndex(constants.TAB_REPORT)
        self.view.set_status(f"{label}: done. Package: {package_dir}")
        if self.model.get_setting("open_after_build"):
            self.open_folder(package_dir)
        if self.on_package_ready:
            self.send_package_to_rigger()

    def cancel_job(self):
        """Stops the background work."""
        if self.job is not None:
            self.job.cancel()
        if self.job_kind == JOB_INSTALL and self.job is not None:
            self.view.set_status("Cancelling the copy. The partial copy is deleted.")
            return
        self.stop_polling()
        self.job = None
        self.pending_build = None
        self.update_setup_actions()
        self.view.set_status("Cancelled. The package's rig scenes may be incomplete; build again.")

    # ------------------------------------------------------------------ package actions
    def send_package_to_rigger(self):
        """Sends the package path to the auto rigger module."""
        package_dir = self.get_package_dir()
        if self.on_package_ready and package_dir:
            try:
                self.on_package_ready(package_dir)
                self.view.set_status(f"The auto rigger module now uses: {package_dir}")
            except RuntimeError as error:
                self.view.set_status(f"The auto rigger window was closed; set the path manually. ({error})")

    def open_package_folder(self):
        """Opens the package folder in the file browser."""
        package_dir = self.get_package_dir()
        if package_dir and os.path.isdir(package_dir):
            self.open_folder(package_dir)

    def import_package_preview(self, part):
        """Imports a part's rig into the current scene to try it.

        Args:
            part (str): "face" or "body".
        """
        import maya.cmds as cmds

        package_dir = self.get_package_dir()
        issues = character_package.get_package_issues(package_dir, part)
        if issues:
            self.view.set_status(" ".join(issues))
            return
        if not self.refresh_dependencies(apply_package=True, quiet=True):
            self.view.set_status("Finish Setup first: the RigLogic plug-in is needed.")
            return
        manifest = character_package.read_manifest(package_dir)
        cmds.undoInfo(openChunk=True, chunkName=f"gt_metahuman_import_{part}")
        try:
            if part == mh_constants.PART_FACE:
                from gt.core.metahuman import face_rig_runtime

                face_rig_runtime.import_face_rig(character_package.get_file_path(package_dir, manifest, "face_scene"),
                                                 character_package.get_file_path(package_dir, manifest, "head_dna"))
                message = "Face imported. Move the controls on the face board (CTRL_faceGUI) to try it."
            else:
                from gt.core.metahuman import body_rig_runtime

                body_rig_runtime.import_body_rig(character_package.get_file_path(package_dir, manifest, "body_scene"),
                                                 character_package.get_file_path(package_dir, manifest, "body_dna"))
                message = "Body imported. Rotate its joints (MHBody:*) to see the RigLogic correctives."
        except Exception as error:
            self.report_error(f"Importing the {part}", error)
            return
        finally:
            cmds.undoInfo(closeChunk=True)
        self.view.set_status(message)

    # ------------------------------------------------------------------ body tab
    def refresh_body_tab(self, manifest):
        """Shows if the body rig project can be exported.

        Args:
            manifest (dict): Package manifest (may be empty).
        """

        has_body = character_package.has_part(manifest, mh_constants.PART_BODY)
        if has_body:
            self.view.body_status_label.setText(
                f"<span style='color: rgb(124, 174, 122);'>Ready: {manifest.get('name')} has a body rig.</span>")
        elif manifest:
            self.view.body_status_label.setText(
                "<span style='color: rgb(214, 182, 86);'>This package has no body rig. Build the character package "
                "with 'Body' checked (Character tab).</span>")
        else:
            self.view.body_status_label.setText("Build or pick a character package first (Character tab).")
        self.view.export_project_btn.setEnabled(has_body)
        current_path = self.view.project_path_field.text().strip()
        if self.model.get_setting("auto_project") and (
                not current_path or current_path == self.last_suggested_project):
            suggestion = self.preferences.default("project") if self.get_package_dir() else ""
            self.last_suggested_project = suggestion
            self.view.project_path_field.setText(suggestion)

    def browse_project_path(self):
        """Browses for a rig project file."""
        self.preferences.rows["project"].browse()

    def export_biped_project(self):
        """Writes the biped project aligned to the MetaHuman skeleton."""
        from gt.tools.metahuman_manager import metahuman_manager_biped

        project_path = self.preferences.rows["project"].resolved()
        if not project_path and self.view.project_path_field.text().strip():
            return
        if not project_path:
            self.view.set_status("Choose where to save the rig project.")
            return
        if os.path.isdir(project_path):
            self.view.set_status("Choose a project filename inside the destination folder.")
            return
        if not project_path.lower().endswith(".rig"):
            project_path += ".rig"
            self.view.project_path_field.setText(f"{self.view.project_path_field.text().strip()}.rig")
        manifest = character_package.read_manifest(self.get_package_dir())
        if any(self.model.is_inside_export(project_path, root)
               for root in (self.export_info.get("root"), manifest.get("source_export"))):
            self.view.set_status("Choose a rig project outside the source DCC export.")
            return
        if os.path.exists(project_path) and not self.confirm_replace(project_path):
            return
        try:
            summary = metahuman_manager_biped.export_biped_project(
                self.get_package_dir(),
                project_path,
                include_face=self.model.get_setting("include_face_module"),
                include_body=self.model.get_setting("include_body_module"),
            )
        except Exception as error:
            self.report_error("Exporting the biped project", error)
            return
        modules_text = ", ".join(summary["modules"]) or "no MetaHuman modules"
        missing_text = f" Missing joints (guides kept at template positions): {', '.join(summary['missing'])}." \
            if summary["missing"] else ""
        self.view.body_result_label.setText(
            f"Wrote {summary['path']}\n{summary['aligned']} guides aligned to the MetaHuman. Added: {modules_text}."
            f"{missing_text}")
        self.view.set_status(f"Biped project written: {summary['path']}. Click 'Open In Auto Rigger' to build it.")

    def open_in_auto_rigger(self):
        """Opens the exported project in the auto rigger."""
        project_path = self.preferences.rows["project"].resolved()
        if not project_path and self.view.project_path_field.text().strip():
            return
        if not project_path or not os.path.isfile(project_path):
            self.view.set_status("Export the biped rig project first.")
            return
        import gt.tools.auto_rigger as tools_auto_rigger

        tools_auto_rigger.launch_tool(project_path=project_path)
