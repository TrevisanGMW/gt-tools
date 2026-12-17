"""
Batch Processor Controller
"""

from gt.tools.batch_processor import batch_processor_constants as constants
from gt.tools.batch_processor import batch_processor_tasks as tasks
from gt.tools.batch_processor.widgets.attr_widget_base import get_icon_path
from gt.tools.batch_processor.widgets.attr_widget_project import AttrWidgetProject
from gt.tools.batch_processor.widgets.attr_widget_task import get_task_widget_class
from gt.tools.batch_processor.widgets.environment_variables_dialog import (
    EnvironmentVariablesDialog,
)
from gt.tools.batch_processor import batch_processor_environment_variables
from gt.tools.batch_processor import batch_processor_templates
from gt.tools.batch_processor import batch_processor_handoff
from gt.tools.batch_processor import batch_processor_log_view
from gt.tools.batch_processor import batch_processor_tracker
from gt.tools.batch_processor import batch_processor_worker
from gt.tools.batch_processor.tracker import tracker_constants
import gt.ui.resource_library as ui_res_lib
import gt.ui.file_dialog as ui_file_dialog
import gt.ui.qt_utils as ui_qt_utils
import gt.ui.qt_import as ui_qt
import gt.utils.request as utils_request
import gt.utils.system as utils_system
import gt.core.prefs as core_prefs
from functools import partial
import copy
import json
import logging
import os
import re
import shutil
import sys
import datetime

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
PREVIEW_READY_DELAY_MS = 3500
RELAUNCH_POLL_INTERVAL_MS = 300
RELAUNCH_TIMEOUT_SECONDS = 90
logger.setLevel(logging.INFO)


class BatchProcessorController:
    """Connects the batch processor model and view."""

    def __init__(self, model, view):
        """Initializes the batch processor controller.

        Args:
            model (BatchProcessorModel): Batch project model.
            view (BatchProcessorView): Batch processor view.
        """
        self.model = model
        self.view = view
        self.view.controller = self
        self.environment_variables_window = None
        self.log_view = batch_processor_log_view.BatchProcessorLoggingView(parent=self.view)
        self._active_log_file_path = None
        self._saved_project_state = None
        self._prefs = core_prefs.Prefs(constants.Project.PREFS_FILENAME)
        self._tracker_prefs = core_prefs.Prefs(tracker_constants.PREFS_FILENAME)
        self._recent_projects = core_prefs.RecentProjects(
            prefs=self._prefs,
            key=constants.Project.PREFS_KEY_RECENT_PROJECTS,
            max_count=constants.Project.MAX_RECENT_PROJECTS,
        )
        self._convert_abs_paths_to_relative = self._prefs.get_bool(
            key=constants.Project.PREFS_KEY_CONVERT_ABS_PATHS_TO_RELATIVE,
            default=self._prefs.get_bool(key="on_set_path_abs_to_relative", default=True),
        )
        self._confirm_delete_task = self._prefs.get_bool(
            key=constants.Project.PREFS_KEY_CONFIRM_DELETE_TASK,
            default=True,
        )
        self._flag_skipped_tasks = self._prefs.get_bool(
            key=constants.Project.PREFS_KEY_FLAG_SKIPPED_TASKS,
            default=True,
        )
        self._ignore_disabled_tasks_for_task_index = self._prefs.get_bool(
            key=constants.Project.PREFS_KEY_IGNORE_DISABLED_TASKS_FOR_TASK_INDEX,
            default=False,
        )
        self._auto_segment_imported_projects = self._prefs.get_bool(
            key=constants.Project.PREFS_KEY_AUTO_SEGMENT_IMPORTED_PROJECTS,
            default=True,
        )
        self._suppress_custom_environment_query_errors = self._prefs.get_bool(
            key=constants.Project.PREFS_KEY_SUPPRESS_CUSTOM_ENVIRONMENT_QUERY_ERRORS,
            default=True,
        )
        self._show_package_templates = self._prefs.get_bool(
            key=constants.Project.PREFS_KEY_SHOW_PACKAGE_TEMPLATES,
            default=True,
        )
        self.apply_task_index_automation()
        self.apply_custom_environment_query_error_suppression()
        self.add_menu_file()
        self.add_menu_tasks()
        self.add_menu_utils()
        self.add_menu_preferences()
        self.add_menu_logging()
        self.add_menu_help()
        self.connect_view()
        self.refresh_widgets()
        self.mark_project_clean()
        self.view.set_close_event_function(func=self.show_unsaved_changes_warning_dialog)
        self.view.show()
        self.view.install_host_close_event_filter()

    def connect_view(self):
        """Connects view signals to controller methods."""
        self.view.task_tree.itemSelectionChanged.connect(self.update_details)
        self.view.task_tree.set_drop_callback(self.sync_task_order_from_tree)
        self.view.task_tree.setContextMenuPolicy(ui_qt.QtCore.Qt.CustomContextMenu)
        self.view.task_tree.customContextMenuRequested.connect(self.show_task_tree_context_menu)
        self.view.run_btn.clicked.connect(self.run_project)
        self.view.run_selected_btn.clicked.connect(self.run_selected_task)
        self.view.validate_btn.clicked.connect(self.validate_project)
        self.view.segment_toggle_requested.connect(self.toggle_segment_tasks)
        self.view.segment_export_requested.connect(self.export_segment)

    def add_menu_file(self):
        """Adds the File menu to the view."""
        menu_file = self.view.add_menu_parent("File")
        action_new = self.create_action("New Project", icon_path=ui_res_lib.Icon.ui_new)
        action_new.setToolTip("Create a new batch project.")
        action_new.triggered.connect(self.new_project)
        action_open = self.create_action("Open Project", icon_path=ui_res_lib.Icon.ui_open)
        action_open.setToolTip("Open an existing .batch project.")
        action_open.triggered.connect(self.open_project)
        action_save = self.create_action("Save Project", icon_path=ui_res_lib.Icon.ui_save)
        action_save.setToolTip("Save the current batch project.")
        action_save.triggered.connect(self.save_project)
        action_save_as = self.create_action("Save Project As", icon_path=ui_res_lib.Icon.ui_save)
        action_save_as.setToolTip("Save the current batch project to a new file.")
        action_save_as.triggered.connect(self.save_project_as)

        self.view.add_menu_action(parent_menu=menu_file, action=action_new)
        self.view.add_menu_action(parent_menu=menu_file, action=action_open)

        self._recent_projects_menu = self.view.add_menu_submenu(
            parent_menu=menu_file,
            submenu_name="Recent Projects",
            icon=ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_open),
        )
        self._recent_projects_menu.aboutToShow.connect(self.refresh_recent_projects_menu)
        self.refresh_recent_projects_menu()

        self.view.add_menu_action(parent_menu=menu_file, action=action_save)
        self.view.add_menu_action(parent_menu=menu_file, action=action_save_as)

        self._templates_menu = self.view.add_menu_submenu(
            parent_menu=menu_file,
            submenu_name="Templates",
            icon=ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_templates),
        )
        self._template_menu_actions = []
        self._templates_menu.aboutToShow.connect(self.refresh_templates_menu)
        self.refresh_templates_menu()

        action_import_project = self.create_action("Import Project", icon_path=ui_res_lib.Icon.ui_open)
        action_import_project.setToolTip(
            "Import all tasks from an existing .batch project and append them to the current project.\n"
            "Only the tasks and their settings are imported; project settings are discarded."
        )
        action_import_project.triggered.connect(self.import_project)
        self.view.add_menu_action(parent_menu=menu_file, action=action_import_project)

        import gt.core.session as core_session

        if core_session.is_script_in_interactive_maya():
            action_relaunch = self.create_action(
                "Relaunch Outside Maya", icon_path=ui_res_lib.Icon.ui_relaunch_outside_maya
            )
            action_relaunch.setToolTip(
                "Reopen this project in a separate window that does not depend on Maya's display scaling.\n"
                "Unsaved changes are carried over, and this Maya window closes once the new one is ready."
            )
            action_relaunch.triggered.connect(self.relaunch_outside_maya)
            self.view.add_menu_action(parent_menu=menu_file, action=action_relaunch)

    def refresh_templates_menu(self):
        """Rebuilds the template submenu from the current template directory."""
        if not ui_qt_utils.is_qt_object_valid(getattr(self, "_templates_menu", None)):
            return

        menu_templates = self._templates_menu
        self._template_menu_actions = []
        menu_templates.clear()
        template_registry = batch_processor_templates.BatchProcessorTemplates(
            include_package_templates=self._show_package_templates
        )

        package_templates = {}
        if self._show_package_templates:
            package_templates = template_registry.get_dict_templates(
                include_file_templates=False,
                include_package_templates=True,
            )
            if package_templates:
                ui_qt_utils.add_labeled_separator(menu=menu_templates, text="Package Templates")
            for name, template_func in package_templates.items():
                formatted_name = self.format_template_name(name)
                action_template = self.create_action(
                    formatted_name,
                    icon_path=get_icon_path(template_registry.icon_package_files),
                )
                action_template.triggered.connect(
                    partial(self.replace_project_from_template, template_func=template_func)
                )
                self._template_menu_actions.append(action_template)
                menu_templates.addAction(action_template)

        user_templates = template_registry.get_dict_templates(include_package_templates=False)
        ui_qt_utils.add_labeled_separator(menu=menu_templates, text="User Templates")
        if not user_templates:
            action_empty_templates = self.create_action("No Templates Found")
            action_empty_templates.setEnabled(False)
            self._template_menu_actions.append(action_empty_templates)
            menu_templates.addAction(action_empty_templates)
        else:
            for name, template_func in user_templates.items():
                formatted_name = self.format_template_name(name)
                action_template = self.create_action(
                    formatted_name,
                    icon_path=get_icon_path(template_registry.icon_files),
                )
                action_template.triggered.connect(
                    partial(self.replace_project_from_template, template_func=template_func)
                )
                self._template_menu_actions.append(action_template)
                menu_templates.addAction(action_template)

        ui_qt_utils.add_labeled_separator(menu=menu_templates, text="Template Folder")
        action_open_templates = self.create_action("Open Templates Folder", icon_path=ui_res_lib.Icon.util_open_dir)
        action_open_templates.triggered.connect(
            lambda *args: self.open_or_create_directory(batch_processor_templates.get_template_source_dir())
        )
        self._template_menu_actions.append(action_open_templates)
        menu_templates.addAction(action_open_templates)

        action_save_template = self.create_action("Save Current as Template", icon_path=ui_res_lib.Icon.ui_templates)
        action_save_template.setToolTip("Save a copy of the current project as a reusable template.")
        action_save_template.triggered.connect(self.save_current_project_as_template)
        self._template_menu_actions.append(action_save_template)
        menu_templates.addAction(action_save_template)

        action_show_package_templates = self.create_action("Show Package Templates")
        action_show_package_templates.setCheckable(True)
        action_show_package_templates.setChecked(self._show_package_templates)
        action_show_package_templates.triggered.connect(self.set_show_package_templates)
        self._template_menu_actions.append(action_show_package_templates)
        menu_templates.addAction(action_show_package_templates)

    def set_show_package_templates(self, is_checked):
        """Stores the package-template menu state and refreshes its contents.

        Args:
            is_checked (bool): Whether package templates should be displayed.
        """
        self._show_package_templates = bool(is_checked)
        self._prefs.set_bool(
            key=constants.Project.PREFS_KEY_SHOW_PACKAGE_TEMPLATES,
            value=self._show_package_templates,
        )
        self._prefs.save()
        ui_qt.QtCore.QTimer.singleShot(0, self.refresh_templates_menu)

    def refresh_recent_projects_menu(self):
        """Rebuilds the recent-project submenu from stored preferences."""
        self._recent_projects_menu.clear()
        recent_paths = self._recent_projects.get_paths()
        if not recent_paths:
            empty_action = self.create_action("No Recent Projects")
            empty_action.setEnabled(False)
            self._recent_projects_menu.addAction(empty_action)
            return
        for index, file_path in enumerate(recent_paths, start=1):
            action_recent = self.create_action(f"{index}. {file_path}", icon_path=ui_res_lib.Icon.ui_open)
            action_recent.setToolTip(file_path)
            action_recent.triggered.connect(partial(self.load_project_from_path, file_path))
            self._recent_projects_menu.addAction(action_recent)
        self._recent_projects_menu.addSeparator()
        action_clear = self.create_action("Clear Recent Projects", icon_path=ui_res_lib.Icon.ui_delete)
        action_clear.triggered.connect(self.clear_recent_projects)
        self._recent_projects_menu.addAction(action_clear)

    def clear_recent_projects(self):
        """Clears the stored recent-project list and refreshes its menu."""
        self._recent_projects.clear()
        self.refresh_recent_projects_menu()
        self.log_status("Cleared recent projects.")

    @staticmethod
    def open_or_create_directory(directory_path, *args):
        """Creates a directory when missing, then opens it in the system file browser.

        Args:
            directory_path (str): Directory path to open.
            *args: Optional Qt signal arguments.
        """
        if not directory_path:
            sys.stdout.write("Unable to open directory. Path was empty.\n")
            return
        directory_path = os.path.abspath(os.path.expanduser(str(directory_path)))
        if not os.path.isdir(directory_path):
            try:
                os.makedirs(directory_path, exist_ok=True)
                sys.stdout.write('Created directory: "{0}"\n'.format(directory_path))
            except OSError as exception:
                sys.stdout.write('Unable to create directory "{0}". Issue: {1}\n'.format(directory_path, exception))
                return
        if not os.path.isdir(directory_path):
            sys.stdout.write('Unable to open directory. Path does not exist: "{0}"\n'.format(directory_path))
            return
        utils_system.open_file_dir(directory_path)

    def add_menu_tasks(self):
        """Adds the categorized Tasks menu to the view."""
        menu_tasks = self.view.add_menu_parent("Tasks")
        category_icons = tasks.get_task_category_icons()
        for category_name, task_classes in tasks.get_task_categories().items():
            category_icon = category_icons.get(category_name) or ui_res_lib.Icon.batch_task_generic
            category_menu = self.view.add_menu_submenu(
                parent_menu=menu_tasks,
                submenu_name=category_name,
                icon=ui_qt.QtGui.QIcon(category_icon),
            )
            ui_qt_utils.add_labeled_separator(menu=category_menu, text=category_name)
            for task_class in task_classes:
                task_icon = task_class.icon
                action_task = self.create_action(task_class.default_display_name, icon_path=task_icon)
                action_task.setToolTip("Add a {0} task to the project.".format(task_class.default_display_name))
                action_task.triggered.connect(partial(self.add_task_by_type, task_type=task_class.task_type))
                self.view.add_menu_action(parent_menu=category_menu, action=action_task)

    def add_menu_utils(self):
        """Adds utilities actions to the view menu bar."""
        menu_utils = self.view.add_menu_parent("Utilities")
        ui_qt_utils.add_labeled_separator(menu=menu_utils, text="Project")

        action_open_project_folder = self.create_action(
            "Open Project Folder",
            icon_path=ui_res_lib.Icon.ui_open_external,
        )
        action_open_project_folder.setToolTip("Open the resolved project directory.")
        action_open_project_folder.triggered.connect(self.open_project_directory)
        self.view.add_menu_action(parent_menu=menu_utils, action=action_open_project_folder)

        action_get_environment_vars = self.create_action(
            "Get Environment Variables", icon_path=ui_res_lib.Icon.ui_env_var
        )
        action_get_environment_vars.setToolTip("Show resolved batch environment variables.")
        action_get_environment_vars.triggered.connect(self.show_environment_variables)
        self.view.add_menu_action(parent_menu=menu_utils, action=action_get_environment_vars)

        action_validate = self.create_action(
            "Validate Project", icon_path=ui_res_lib.Icon.batch_validator_pass
        )
        action_validate.setToolTip("Validate the active batch project.")
        action_validate.triggered.connect(self.validate_project)
        self.view.add_menu_action(parent_menu=menu_utils, action=action_validate)

        action_open_tracker = self.create_action("Open Empty Tracker", icon_path=ui_res_lib.Icon.batch_tracker)
        action_open_tracker.setToolTip("Open an empty tracker window to adjust tracker preferences without a run.")
        action_open_tracker.triggered.connect(self.open_tracker_preferences_window)
        self.view.add_menu_action(parent_menu=menu_utils, action=action_open_tracker)

        ui_qt_utils.add_labeled_separator(menu=menu_utils, text="Task Execution")

        action_print_selected_index = self.create_action(
            "Print Selected Task Index",
            icon_path=ui_res_lib.Icon.batch_task_log_print,
        )
        action_print_selected_index.setToolTip(
            "Print the selected task's project index and task-variable index."
        )
        action_print_selected_index.triggered.connect(self.print_selected_task_index)
        self.view.add_menu_action(parent_menu=menu_utils, action=action_print_selected_index)

        action_run_selected = self.create_action(
            "Run Selected Task", icon_path=ui_res_lib.Icon.batch_task_log_print
        )
        action_run_selected.setToolTip("Run only the selected task.")
        action_run_selected.triggered.connect(self.run_selected_task)
        self.view.add_menu_action(parent_menu=menu_utils, action=action_run_selected)

        action_run_from_selected = self.create_action(
            "Run From Selected Task", icon_path=ui_res_lib.Icon.batch_task_log_print
        )
        action_run_from_selected.setToolTip("Run from the selected task through the end of the project.")
        action_run_from_selected.triggered.connect(self.run_from_selected)
        self.view.add_menu_action(parent_menu=menu_utils, action=action_run_from_selected)

        ui_qt_utils.add_labeled_separator(menu=menu_utils, text="Cleanup")

        action_purge_task_files = self.create_action("Purge Task Directory Files", icon_path=ui_res_lib.Icon.ui_delete)
        action_purge_task_files.setToolTip("Delete all files under the configured task directory after confirmation.")
        action_purge_task_files.triggered.connect(self.purge_task_directory_files)
        self.view.add_menu_action(parent_menu=menu_utils, action=action_purge_task_files)

        action_purge_output_files = self.create_action(
            "Purge Output Directory Files", icon_path=ui_res_lib.Icon.ui_delete
        )
        action_purge_output_files.setToolTip(
            "Delete all files under the configured output directory after confirmation."
        )
        action_purge_output_files.triggered.connect(self.purge_output_directory_files)
        self.view.add_menu_action(parent_menu=menu_utils, action=action_purge_output_files)

    def add_menu_preferences(self):
        """Adds the Preferences menu with the toolkit automation toggles."""
        menu_preferences = self.view.add_menu_parent("Preferences")

        self.create_menu_checkbox_action(
            parent_menu=menu_preferences,
            text="Auto-Segment Imported Projects",
            checked=self._auto_segment_imported_projects,
            tooltip=(
                "When importing a project whose first task is an Input Files task, automatically start a "
                "new segment on it and name the segment after the imported project."
            ),
            callback=self.toggle_auto_segment_imported_projects,
        )

        self.create_menu_checkbox_action(
            parent_menu=menu_preferences,
            text="Confirm Task Delete",
            checked=self._confirm_delete_task,
            tooltip="Ask for confirmation before deleting a task from the right-click menu or task panel.",
            callback=self.toggle_confirm_delete_task,
        )

        self.create_menu_checkbox_action(
            parent_menu=menu_preferences,
            text="Convert Absolute Paths to Relative",
            checked=self._convert_abs_paths_to_relative,
            tooltip=(
                "When browsing for paths inside {project-dir}, replace the absolute project folder with "
                "{project-dir}."
            ),
            callback=self.toggle_convert_abs_paths_to_relative,
        )

        self.create_menu_checkbox_action(
            parent_menu=menu_preferences,
            text="Flag Skipped Tasks in Single-Instance Log",
            checked=self._flag_skipped_tasks,
            tooltip="Print explicit log warnings when single-instance processing skips work.",
            callback=self.toggle_flag_skipped_tasks,
        )

        self.create_menu_checkbox_action(
            parent_menu=menu_preferences,
            text="Ignore Disabled Tasks for Index",
            checked=self._ignore_disabled_tasks_for_task_index,
            tooltip=(
                "Exclude disabled tasks from global and segment task index counts, such as "
                "{task-idx-padded} and {seg-task-idx-padded}.\nSegment boundaries still restart the count.\n"
                "When unchecked, disabled tasks keep their place in both task indexes."
            ),
            callback=self.toggle_ignore_disabled_tasks_for_task_index,
        )

        self.create_menu_checkbox_action(
            parent_menu=menu_preferences,
            text="Suppress Custom Env-Var Errors",
            checked=self._suppress_custom_environment_query_errors,
            tooltip=(
                "Silence failed custom environment-variable queries during editing and batch runs.\n"
                "Failed queries resolve to empty values.\nExplicit Test Query actions still report failures."
            ),
            callback=self.toggle_suppress_custom_environment_query_errors,
        )

        ui_qt_utils.add_labeled_separator(menu=menu_preferences, text="Tracker Window")
        self.add_tracker_preferences(menu_preferences)

    def add_tracker_preferences(self, parent_menu):
        """Adds the tracker window preferences to a menu.

        Args:
            parent_menu (QMenu): Menu receiving the tracker preference checkboxes.
        """
        tracker_options = (
            (
                "Auto Hide Completed Filter",
                tracker_constants.PREFS_KEY_HIDE_COMPLETED_BY_DEFAULT,
                "Start new tracker windows with Filters > Hide Completed enabled.",
            ),
            (
                "Auto-Close When Completed Without Errors",
                tracker_constants.PREFS_KEY_AUTO_CLOSE_ON_SUCCESS,
                "Close the tracker 10 seconds after a batch completes without errors.",
            ),
            (
                "Play Sound When Completed",
                tracker_constants.PREFS_KEY_PLAY_SOUND_ON_COMPLETION,
                "Play a sound matching the final batch status when a tracker finishes.",
            ),
            (
                "Show Project Row",
                tracker_constants.PREFS_KEY_SHOW_PROJECT_ROW,
                "Pin a project row with the overall progress above the jobs in new tracker windows.",
            ),
            (
                "Launch in Compact Mode",
                tracker_constants.PREFS_KEY_START_COMPACT,
                "Open new tracker windows as the compact tracker (icon, name and progress bar only).",
            ),
            (
                "Launch Minimized",
                tracker_constants.PREFS_KEY_START_MINIMIZED,
                "Open new tracker windows minimized to the system tray (taskbar if no tray exists).",
            ),
            (
                "Minimize to System Tray Instead of Taskbar",
                tracker_constants.PREFS_KEY_USE_SYSTEM_TRAY,
                "Show tracker windows as a system tray icon with a progress badge instead of a taskbar button.",
            ),
        )
        for text, key, tooltip in tracker_options:
            self.create_menu_checkbox_action(
                parent_menu=parent_menu,
                text=text,
                checked=self._tracker_prefs.get_bool(key, default=False),
                tooltip=tooltip,
                callback=partial(self.save_tracker_preference, key, text),
            )

    def save_tracker_preference(self, key, text, checked):
        """Stores one tracker preference used by new tracker windows.

        Args:
            key (str): Tracker preference key.
            text (str): Preference label used in the status message.
            checked (bool): New preference state.
        """
        self._tracker_prefs.load()
        self._tracker_prefs.set_bool(key, bool(checked))
        self._tracker_prefs.save()
        state_name = "enabled" if checked else "disabled"
        self.log_status(f"Tracker preference '{text}' {state_name}.")

    def toggle_tracker_hide_completed_by_default(self, checked):
        """Stores the completed-row filter used when launching a tracker.

        Args:
            checked (bool): Whether new trackers should hide completed rows.
        """
        self.save_tracker_preference(
            tracker_constants.PREFS_KEY_HIDE_COMPLETED_BY_DEFAULT, "Auto Hide Completed Filter", checked
        )

    def open_tracker_preferences_window(self, *args):
        """Opens an idle tracker window used to edit tracker preferences."""
        from gt.tools.batch_processor.tracker import tracker_preview

        existing_process = getattr(self, "_preview_process", None)
        already_open = existing_process is not None and existing_process.poll() is None
        if not already_open:
            self.log_status("Opening the tracker preferences window... (this can take a few seconds)")
        process = self._launch_preview_process()
        if process is not None:
            if not already_open:
                ui_qt.QtCore.QTimer.singleShot(PREVIEW_READY_DELAY_MS, partial(self._confirm_preview_opened, process))
            return
        # Fallback: open it inside this session when mayapy cannot be launched.
        self._preview_tracker_controller = tracker_preview.open_preview_tracker()

    def build_recovery_payload(self):
        """Builds the data needed to continue this project in another process.

        Returns:
            dict: Recovery payload with the current project, its saved path, and the saved state.
        """
        return batch_processor_handoff.build_recovery_payload(
            project_data=self.model.to_dict(),
            source_project_file=self.model.project_file_path,
            saved_state=self._saved_project_state,
        )

    def restore_from_recovery(self, recovery_data):
        """Replaces the current project with one handed over from another session.

        Unsaved changes stay unsaved, and Save still writes to the original project file.

        Args:
            recovery_data (dict): Payload from ``build_recovery_payload``.
        """
        restored_model = type(self.model)()
        restored_model.read_data_from_dict(recovery_data["project"])
        source_project_file = recovery_data.get("source_project_file") or None
        restored_model.project_file_path = source_project_file
        self.model = restored_model
        self.apply_task_index_automation()
        self.apply_custom_environment_query_error_suppression()
        self.refresh_widgets()
        window_prefix = os.path.basename(source_project_file) if source_project_file else None
        self.view.set_window_title(prefix=window_prefix)
        saved_state = recovery_data.get("saved_state")
        if saved_state is None:
            self.mark_project_clean()
        else:
            self._saved_project_state = copy.deepcopy(saved_state)
        if source_project_file:
            self._recent_projects.add_path(source_project_file)
            self.refresh_recent_projects_menu()
        self.log_status("Continued the project from the Maya session.", status="success")

    def relaunch_outside_maya(self, *args):
        """Reopens this project in a separate Batch Processor process and closes this window.

        This window only closes after the new one confirms it loaded the project, so a
        failed launch never loses anything.

        Args:
            *args: Optional Qt signal arguments.
        """
        existing_process = getattr(self, "_relaunch_process", None)
        if existing_process is not None and existing_process.poll() is None:
            self.log_status("The Batch Processor is already opening outside Maya.")
            return
        try:
            import subprocess
            import time

            from gt.tools.batch_processor.tracker import tracker_process_utils

            mayapy_path, _warning = batch_processor_worker.resolve_mayapy_executable()
            if not mayapy_path or not os.path.isfile(mayapy_path):
                raise RuntimeError("mayapy could not be found.")
            self._relaunch_directory = batch_processor_handoff.create_handoff_directory()
            recovery_path = os.path.join(self._relaunch_directory, batch_processor_handoff.RECOVERY_FILE_NAME)
            self._relaunch_ready_path = os.path.join(self._relaunch_directory, batch_processor_handoff.READY_FILE_NAME)
            batch_processor_handoff.write_json_file(recovery_path, self.build_recovery_payload())
            script_path = os.path.join(os.path.dirname(__file__), "standalone_main.py")
            environment = dict(os.environ)
            tracker_process_utils.remove_qt_scaling_variables(environment)
            environment["PYTHONIOENCODING"] = "utf-8"
            creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            self._relaunch_process = subprocess.Popen(
                [
                    mayapy_path,
                    script_path,
                    "--recovery-file",
                    recovery_path,
                    "--ready-file",
                    self._relaunch_ready_path,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
                env=environment,
                shell=False,
            )
            self._relaunch_started_at = time.monotonic()
        except Exception as exception:
            logger.warning(f"Unable to relaunch outside Maya: {exception}")
            self.log_status(f"Could not open the Batch Processor outside Maya: {exception}", status="error")
            return
        self.log_status("Opening the Batch Processor outside Maya... (this window closes when it is ready)")
        self._relaunch_timer = ui_qt.QtCore.QTimer(self.view)
        self._relaunch_timer.setInterval(RELAUNCH_POLL_INTERVAL_MS)
        self._relaunch_timer.timeout.connect(self._check_relaunch_ready)
        self._relaunch_timer.start()

    def _check_relaunch_ready(self):
        """Closes this window once the external editor is ready, or reports a failed launch."""
        import time

        ready_data = batch_processor_handoff.read_json_file(self._relaunch_ready_path)
        status = ready_data.get("status")
        if status == batch_processor_handoff.READY_STATUS:
            self._finish_relaunch(success=True)
            return
        process_ended = self._relaunch_process.poll() is not None
        timed_out = time.monotonic() - self._relaunch_started_at > RELAUNCH_TIMEOUT_SECONDS
        if status == batch_processor_handoff.FAILED_STATUS or process_ended or timed_out:
            reason = ready_data.get("error") or (
                "it took too long to start." if timed_out else "the new window closed before it opened."
            )
            self._finish_relaunch(success=False, reason=reason)

    def _finish_relaunch(self, success, reason=""):
        """Stops waiting for the external editor and closes this window if it took over.

        Args:
            success (bool): Whether the external editor loaded the project.
            reason (str, optional): Failure description.
        """
        self._relaunch_timer.stop()
        if not success:
            if self._relaunch_process.poll() is None:
                self._relaunch_process.terminate()
            self.log_status(f"Could not open the Batch Processor outside Maya: {reason} Nothing was changed.", status="error")
            return
        shutil.rmtree(self._relaunch_directory, ignore_errors=True)
        # The project now lives in the other window, so close this one without the unsaved prompt.
        self.mark_project_clean()
        self.view.close()

    def _confirm_preview_opened(self, process):
        """Reports that the preview window should be ready, or that it failed to start.

        Args:
            process (subprocess.Popen): Preview process launched earlier.
        """
        try:
            if process.poll() is None:
                self.log_status("Tracker preferences window opened.", status="success")
            else:
                self.log_status("The tracker preferences window closed before it finished opening.", status="warning")
        except RuntimeError:
            return

    def _launch_preview_process(self):
        """Opens the tracker preferences preview in its own process.

        A separate process scales correctly on every monitor, unlike a window living
        inside the Maya session.

        Returns:
            subprocess.Popen: Preview process, or None when it could not be started.
        """
        existing_process = getattr(self, "_preview_process", None)
        if existing_process is not None and existing_process.poll() is None:
            self.log_status("The tracker preferences window is already open.")
            return existing_process
        try:
            import os
            import subprocess
            import sys

            from gt.tools.batch_processor.tracker import tracker_process_utils

            mayapy_path, _warning = batch_processor_worker.resolve_mayapy_executable()
            if not mayapy_path or not os.path.isfile(mayapy_path):
                return None
            script_path = os.path.join(os.path.dirname(__file__), "tracker", "tracker_preview.py")
            environment = dict(os.environ)
            tracker_process_utils.remove_qt_scaling_variables(environment)
            environment["PYTHONIOENCODING"] = "utf-8"
            creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            self._preview_process = subprocess.Popen(
                [mayapy_path, script_path],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
                env=environment,
                shell=False,
            )
            return self._preview_process
        except Exception as exception:
            logger.warning(f"Unable to launch the tracker preview process: {exception}")
            return None

    def open_project_directory(self, *args):
        """Opens the resolved project directory in the system file browser.

        Args:
            *args: Optional Qt signal arguments.
        """
        configured_path = self.model.environment_variables.get("project-dir", "")
        if not str(configured_path or "").strip():
            self.log_status(
                "Warning: Unable to open directory because the path field is empty.",
                status="warning",
            )
            return
        resolved_path = self.model.resolve_template_path(configured_path)
        directory_path = resolved_path
        if os.path.isfile(directory_path):
            directory_path = os.path.dirname(directory_path)
        if not os.path.isdir(directory_path):
            message = f"Target folder does not exist:\n{directory_path or resolved_path or '<empty>'}"
            ui_qt.QtWidgets.QMessageBox.warning(
                self.view,
                "Target Folder Missing",
                message,
            )
            self.log_status(
                f"Warning: Unable to open directory because the path does not exist: {directory_path}",
                status="warning",
            )
            return
        try:
            utils_system.open_file_dir(directory_path)
            self.log_status(f"Opened directory: {directory_path}")
        except Exception as exception:
            self.log_status(f"Unable to open directory: {exception}")

    def add_menu_logging(self):
        """Adds logging actions to the view menu bar."""
        menu_logging = self.view.add_menu_parent("Logging")
        action_open_logs_win = self.create_action("Open Logs Window", icon_path=ui_res_lib.Icon.ui_templates)
        action_open_logs_win.setToolTip("Open the Batch Processor log window.")
        action_open_logs_win.triggered.connect(self.log_view.show_if_not_visible)
        self.view.add_menu_action(parent_menu=menu_logging, action=action_open_logs_win)

        action_clear_logs = self.create_action("Clear Logs", icon_path=ui_res_lib.Icon.ui_delete)
        action_clear_logs.setToolTip("Clear the Batch Processor log window.")
        action_clear_logs.triggered.connect(self.log_view.clear_log_widget)
        self.view.add_menu_action(parent_menu=menu_logging, action=action_clear_logs)

    def add_menu_help(self):
        """Adds help actions to the view menu bar."""
        menu_help = self.view.add_menu_parent("Help")
        if sys.platform == "win32":
            from gt.tools.batch_processor.batch_processor_file_association import ICON

            association_action = self.create_action("File Association...", icon_path=ICON)
            association_action.triggered.connect(self.open_file_association)
            self.view.add_menu_action(parent_menu=menu_help, action=association_action)
            menu_help.addSeparator()

        package_docs_url = "https://github.com/TrevisanGMW/gt-tools/tree/release/docs"
        action_open_package_docs = self.create_action(
            "Open GT-Tools Documentation", icon_path=ui_res_lib.Icon.root_help
        )
        action_open_package_docs.triggered.connect(partial(utils_request.open_url_in_browser, package_docs_url))
        self.view.add_menu_action(parent_menu=menu_help, action=action_open_package_docs)

        action_about = self.create_action("About Batch Processor", icon_path=ui_res_lib.Icon.misc_about)
        action_about.triggered.connect(self.open_about_window)
        self.view.add_menu_action(parent_menu=menu_help, action=action_about)

    def open_file_association(self):
        """Manage the current user's Windows .batch project registration."""
        from gt.tools.batch_processor.widgets.file_association_dialog import FileAssociationDialog

        dialog = FileAssociationDialog(parent=self.view)
        dialog.exec_()
        dialog.deleteLater()

    def open_about_window(self):
        """Shows the Batch Processor version and environment details."""
        from gt.tools.batch_processor import __version__
        from gt.tools.package_setup.about_window import show_about_window

        show_about_window(
            parent=self.view,
            tool_name=self.view.TOOL_NAME,
            tool_version=__version__,
            description=(
                "Batch Processor lets you build reusable sequences of tasks, run them across multiple files, "
                "and track progress and results for each job."
            ),
            include_tool_versions=False,
        )

    def create_action(self, text, icon_path=None):
        """Creates a QAction compatible with PySide2 and PySide6.

        Args:
            text (str): Action label.
            icon_path (str, optional): Optional icon path.

        Returns:
            QAction: Created action.
        """
        if icon_path:
            return ui_qt.QtLib.QtGui.QAction(ui_qt.QtGui.QIcon(icon_path), text, self.view)
        return ui_qt.QtLib.QtGui.QAction(text, self.view)

    def create_menu_checkbox_action(self, parent_menu, text, checked, tooltip, callback):
        """Adds a checkbox row to a menu and connects it to a callback.

        Args:
            parent_menu (QMenu): Menu receiving the checkbox action.
            text (str): Checkbox label.
            checked (bool): Initial state.
            tooltip (str): Tooltip text.
            callback (callable): Function called with the checkbox state.

        Returns:
            QWidgetAction: Created widget action.
        """
        widget_action = ui_qt.QtWidgets.QWidgetAction(parent_menu)
        container = ui_qt.QtWidgets.QWidget(parent_menu)
        layout = ui_qt.QtWidgets.QHBoxLayout(container)
        layout.setContentsMargins(8, 4, 12, 4)
        layout.setSpacing(6)
        checkbox = ui_qt.QtWidgets.QCheckBox(text)
        checkbox.setMinimumHeight(24)
        checkbox.setChecked(bool(checked))
        checkbox.setToolTip(tooltip)
        container.setToolTip(tooltip)
        checkbox.toggled.connect(callback)
        layout.addWidget(checkbox)
        widget_action.setDefaultWidget(container)
        self.view.add_menu_action(parent_menu=parent_menu, action=widget_action)
        self.view.menu_items.append(container)
        self.view.menu_items.append(checkbox)
        return widget_action

    def toggle_convert_abs_paths_to_relative(self, checked):
        """Stores whether browsed absolute paths should become project-relative templates.

        Args:
            checked (bool): New preference state.
        """
        self._convert_abs_paths_to_relative = bool(checked)
        self._prefs.set_bool(
            key=constants.Project.PREFS_KEY_CONVERT_ABS_PATHS_TO_RELATIVE,
            value=self._convert_abs_paths_to_relative,
        )
        self._prefs.set_bool(key="on_set_path_abs_to_relative", value=self._convert_abs_paths_to_relative)
        self._prefs.save()
        state_name = "enabled" if self._convert_abs_paths_to_relative else "disabled"
        self.log_status("Convert Absolute Paths to Relative {0}.".format(state_name))

    def toggle_confirm_delete_task(self, checked):
        """Stores whether deleting a task should ask for confirmation.

        Args:
            checked (bool): New preference state.
        """
        self._confirm_delete_task = bool(checked)
        self._prefs.set_bool(
            key=constants.Project.PREFS_KEY_CONFIRM_DELETE_TASK,
            value=self._confirm_delete_task,
        )
        self._prefs.save()
        state_name = "enabled" if self._confirm_delete_task else "disabled"
        self.log_status("Task delete confirmation {0}.".format(state_name))

    def toggle_suppress_custom_environment_query_errors(self, checked):
        """Stores whether custom query failures are suppressed during editing and runs.

        Args:
            checked (bool): New preference state.
        """
        self._suppress_custom_environment_query_errors = bool(checked)
        self._prefs.set_bool(
            key=constants.Project.PREFS_KEY_SUPPRESS_CUSTOM_ENVIRONMENT_QUERY_ERRORS,
            value=self._suppress_custom_environment_query_errors,
        )
        self._prefs.save()
        self.apply_custom_environment_query_error_suppression()
        state_name = "enabled" if self._suppress_custom_environment_query_errors else "disabled"
        self.log_status(f"Custom environment-variable error suppression {state_name}.")

    def toggle_flag_skipped_tasks(self, checked):
        """Stores whether skipped tasks should emit explicit tracker warnings.

        Args:
            checked (bool): New preference state.
        """
        self._flag_skipped_tasks = bool(checked)
        self._prefs.set_bool(
            key=constants.Project.PREFS_KEY_FLAG_SKIPPED_TASKS,
            value=self._flag_skipped_tasks,
        )
        self._prefs.save()
        state_name = "enabled" if self._flag_skipped_tasks else "disabled"
        self.log_status("Skipped task tracker warnings {0}.".format(state_name))

    def toggle_ignore_disabled_tasks_for_task_index(self, checked):
        """Stores whether disabled tasks should be excluded from task indexes.

        Args:
            checked (bool): New preference state.
        """
        self._ignore_disabled_tasks_for_task_index = bool(checked)
        self._prefs.set_bool(
            key=constants.Project.PREFS_KEY_IGNORE_DISABLED_TASKS_FOR_TASK_INDEX,
            value=self._ignore_disabled_tasks_for_task_index,
        )
        self._prefs.save()
        self.apply_task_index_automation()
        self.refresh_widgets()
        state_name = "ignored" if self._ignore_disabled_tasks_for_task_index else "included"
        self.log_status(f"Disabled tasks are now {state_name} when resolving task indexes.")

    def toggle_auto_segment_imported_projects(self, checked):
        """Stores whether importing a project should start a new segment automatically.

        Args:
            checked (bool): New preference state.
        """
        self._auto_segment_imported_projects = bool(checked)
        self._prefs.set_bool(
            key=constants.Project.PREFS_KEY_AUTO_SEGMENT_IMPORTED_PROJECTS,
            value=self._auto_segment_imported_projects,
        )
        self._prefs.save()
        state_name = "enabled" if self._auto_segment_imported_projects else "disabled"
        self.log_status("Auto-segment imported projects {0}.".format(state_name))

    def apply_task_index_automation(self):
        """Applies the global disabled-task indexing preference to the active project."""
        self.model.run_settings["ignore_disabled_tasks_for_task_index"] = bool(
            self._ignore_disabled_tasks_for_task_index
        )

    def apply_custom_environment_query_error_suppression(self):
        """Applies the query error preference to the active project model."""
        self.model.set_suppress_custom_environment_query_errors(
            self._suppress_custom_environment_query_errors
        )

    def get_convert_abs_paths_to_relative(self):
        """Gets the global project-relative path conversion preference.

        Returns:
            bool: True when browsed paths should be converted to {project-dir} paths.
        """
        return bool(self._convert_abs_paths_to_relative)

    def get_confirm_delete_task(self):
        """Gets whether task delete actions should ask for confirmation.

        Returns:
            bool: True when deletes should be confirmed.
        """
        return bool(self._confirm_delete_task)

    def new_project(self):
        """Creates a new default project."""
        if self.show_unsaved_changes_warning_dialog(window=self.view, is_close_event=False):
            return
        self.model.reset_project()
        self.apply_task_index_automation()
        self.view.set_window_title(prefix=None)
        self.refresh_widgets()
        self.mark_project_clean()
        self.log_status("Created new project.")

    def replace_project_from_template(self, template_func):
        """Replaces the current project with a template project.

        Args:
            template_func (callable): Function returning a BatchProcessorModel.
        """
        if self.show_unsaved_changes_warning_dialog(window=self.view, is_close_event=False):
            return
        template_project = template_func()
        self.model = template_project
        self.apply_task_index_automation()
        self.apply_custom_environment_query_error_suppression()
        self.refresh_widgets()
        self.view.set_window_title(prefix=None)
        self.mark_project_clean()
        self.log_status('Loaded template: "{0}".'.format(template_project.project_name))

    def open_project(self):
        """Opens an existing .batch project."""
        file_path = ui_file_dialog.file_dialog(
            parent=self.view,
            caption="Open Batch Project",
            starting_directory=os.path.expanduser("~"),
            file_filter="Batch Projects (*.batch);;All Files (*);;",
            ok_caption="Open Project",
            cancel_caption="Cancel",
        )
        if file_path:
            return self.load_project_from_path(file_path)
        return False

    def import_project(self):
        """Imports all tasks from an existing project into the current project.

        Prompts for a .batch file and appends its tasks to the bottom of the
        current project. Only the tasks and their settings are imported; the
        source project's own settings are discarded.

        Returns:
            bool: True when tasks were imported.
        """
        file_path = ui_file_dialog.file_dialog(
            parent=self.view,
            caption="Import Batch Project Tasks",
            starting_directory=os.path.expanduser("~"),
            file_filter="Batch Projects (*.batch);;All Files (*);;",
            ok_caption="Import Tasks",
            cancel_caption="Cancel",
        )
        if file_path:
            return self.import_tasks_from_path(file_path)
        return False

    def import_tasks_from_path(self, file_path, *args):
        """Appends every task from a project file to the current project.

        Args:
            file_path (str): Batch project file path to import tasks from.
            *args: Optional Qt signal arguments.

        Returns:
            bool: True when tasks were imported.
        """
        file_path = os.path.abspath(os.path.expanduser(str(file_path or "")))
        if not os.path.isfile(file_path):
            self.show_project_load_warning(
                title="Project Not Found",
                message=f"The project no longer exists:\n\n{file_path}",
            )
            return False
        try:
            imported_model = type(self.model).from_file(file_path)
        except Exception as exception:
            logger.exception('Unable to import batch project tasks: "%s"', file_path)
            self.show_project_load_warning(
                title="Unable to Import Project",
                message=(
                    "The project tasks could not be imported and the current project "
                    f"was preserved.\n\n{exception}"
                ),
            )
            return False
        imported_tasks = list(imported_model.tasks)
        if not imported_tasks:
            self.log_status(f"No tasks found to import from: {file_path}", status="warning")
            return False
        self.apply_auto_segment_on_import(imported_tasks=imported_tasks, imported_model=imported_model)
        for task in imported_tasks:
            self.model.add_task_from_dict(task.to_dict(), reinitialize_id=True)
        self.apply_task_index_automation()
        self.refresh_widgets()
        self.log_status(f"Imported {len(imported_tasks)} task(s) from: {file_path}")
        return True

    def apply_auto_segment_on_import(self, imported_tasks, imported_model):
        """Starts a new segment on an imported project's leading input task.

        When the auto-segment preference is enabled and the first imported task is
        an input task, it is flagged to start a new input list and named after the
        imported project, so the import reads as its own segment.

        Args:
            imported_tasks (list): Tasks being imported, in order.
            imported_model (BatchProcessorModel): Source project providing the name.
        """
        if not self._auto_segment_imported_projects or not imported_tasks:
            return
        first_task = imported_tasks[0]
        if not getattr(first_task, "is_input_task", False):
            return
        first_task.settings["start_new_input_list"] = True
        first_task.settings["force_segment_separator"] = True
        project_name = str(getattr(imported_model, "project_name", "") or "").strip()
        if project_name:
            first_task.settings["segment_name"] = project_name

    def load_project_from_path(self, file_path, *args, recover_snapshot=False):
        """Safely loads a project path after validating it and protecting changes.

        Args:
            file_path (str): Batch project file path to load.
            *args: Optional Qt signal arguments.
            recover_snapshot (bool): Restore a detached copy of the tracker launch state.

        Returns:
            bool: True when the project was loaded.
        """
        file_path = self._recent_projects.normalize_path(file_path)
        if not os.path.isfile(file_path):
            self._recent_projects.remove_path(file_path)
            self.refresh_recent_projects_menu()
            self.show_project_load_warning(
                title="Project Not Found",
                message=f'The project no longer exists:\n\n{file_path}',
            )
            return False
        if self.show_unsaved_changes_warning_dialog(window=self.view, is_close_event=False):
            return False
        try:
            loaded_model = type(self.model).from_file(file_path, recover_snapshot=recover_snapshot)
        except Exception as exception:
            logger.exception('Unable to load batch project: "%s"', file_path)
            self.show_project_load_warning(
                title="Unable to Open Project",
                message=f'The project could not be opened and the current project was preserved.\n\n{exception}',
            )
            return False
        self.model = loaded_model
        if not recover_snapshot:
            self.apply_task_index_automation()
            self.apply_custom_environment_query_error_suppression()
        self.refresh_widgets()
        self.mark_project_clean()
        if recover_snapshot:
            self.view.set_window_title(prefix=f"[Recovered in Memory] {self.model.project_name}")
            self.log_status("Recovered the launch snapshot. Save will ask you to choose a file.")
            return True
        self.view.set_window_title(prefix=os.path.basename(file_path))
        self._recent_projects.add_path(file_path)
        self.refresh_recent_projects_menu()
        self.log_status(f"Loaded project: {file_path}")
        return True

    def show_project_load_warning(self, title, message):
        """Shows a blocking warning for an invalid recent project.

        Args:
            title (str): Warning dialog title.
            message (str): Warning dialog message.
        """
        message_box = ui_qt.QtWidgets.QMessageBox(self.view)
        message_box.setWindowTitle(title)
        message_box.setText(message)
        try:
            message_box.setIcon(ui_qt.QtWidgets.QMessageBox.Warning)
        except AttributeError:
            message_box.setIcon(ui_qt.QtWidgets.QMessageBox.Icon.Warning)
        message_box.exec_()
        self.log_status(message.replace("\n", " "), status="warning")

    def save_project(self):
        """Saves the current project."""
        if not self.model.project_file_path:
            return self.save_project_as()
        self.model.save_to_file()
        self.view.set_window_title(prefix=os.path.basename(self.model.project_file_path))
        self.mark_project_clean()
        self._recent_projects.add_path(self.model.project_file_path)
        self.refresh_recent_projects_menu()
        self.log_status("Saved project: {0}".format(self.model.project_file_path))
        return True

    def confirm_appended_extension(self, file_path, item_name):
        """Confirms overwriting a destination that changed after the file dialog closed.

        Args:
            file_path (str): Destination including the appended project extension.
            item_name (str): Project or segment being written.

        Returns:
            bool: True if the path is available or the user approved replacement.
        """
        if os.path.exists(file_path):
            # The save dialog confirmed the entered path, before adding .batch.
            result = ui_qt.QtWidgets.QMessageBox.question(
                self.view,
                f"Replace Existing {item_name}",
                f"A file already exists at:\n\n{file_path}\n\nReplace it with this {item_name.lower()}?",
                ui_qt.QtLib.StandardButton.Yes | ui_qt.QtLib.StandardButton.No,
                ui_qt.QtLib.StandardButton.No,
            )
            if result != ui_qt.QtLib.StandardButton.Yes:
                return False
        return True

    def save_project_as(self):
        """Prompts for a destination and saves the current project."""
        file_path = ui_file_dialog.file_dialog(
            parent=self.view,
            caption="Save Batch Project",
            write_mode=True,
            starting_directory=os.path.expanduser("~"),
            file_filter="Batch Projects (*.batch);;All Files (*);;",
            ok_caption="Save Project",
            cancel_caption="Cancel",
        )
        if file_path:
            if not file_path.lower().endswith(constants.Project.EXTENSION):
                file_path += constants.Project.EXTENSION
                if not self.confirm_appended_extension(file_path, "Project"):
                    return False
            try:
                saved_path = self.model.save_to_file(file_path)
            except (ValueError, OSError) as error:
                self.log_status(f"Unable to save project. {error}", status="warning")
                return False
            self.view.set_window_title(prefix=os.path.basename(saved_path))
            self.mark_project_clean()
            self._recent_projects.add_path(saved_path)
            self.refresh_recent_projects_menu()
            self.log_status("Saved project: {0}".format(saved_path))
            return True
        return False

    def save_current_project_as_template(self, *args):
        """Saves the current project as a reusable template project file.

        Args:
            *args: Optional Qt signal arguments.

        Returns:
            bool: True when the template was created.
        """
        template_name = self.get_template_name_from_dialog(default_name=self.model.project_name)
        if not template_name:
            return False

        template_source_dir = batch_processor_templates.get_template_source_dir()
        template_path = os.path.join(template_source_dir, f"{template_name}{constants.Project.EXTENSION}")
        if os.path.isfile(template_path) and not self.show_template_overwrite_warning(template_path):
            return False

        try:
            saved_template_path = batch_processor_templates.save_project_template(
                project=self.model,
                template_path=template_path,
            )
        except (OSError, TypeError, ValueError) as exception:
            self.show_project_load_warning(
                title="Unable to Save Template",
                message=f"The template could not be saved:\n\n{exception}",
            )
            return False

        logger.info(f'Created batch project template "{saved_template_path}".')
        self.log_status(f"Saved template: {saved_template_path}")
        ui_qt.QtCore.QTimer.singleShot(0, self.refresh_templates_menu)
        return True

    def get_template_name_from_dialog(self, default_name):
        """Prompts the user for a safe name for a new project template.

        Args:
            default_name (str): Initial template name shown to the user.

        Returns:
            str: Sanitized template name without the project extension, or an
            empty string when cancelled or invalid.
        """
        template_name, accepted = ui_qt.QtWidgets.QInputDialog.getText(
            self.view,
            "Save Current as Template",
            "Template Name:",
            text=default_name or constants.Project.DEFAULT_NAME,
        )
        if not accepted:
            return ""

        template_name = tasks.sanitize_filename(template_name, fallback="")
        if template_name.lower().endswith(constants.Project.EXTENSION):
            template_name = template_name[: -len(constants.Project.EXTENSION)]
        if template_name:
            return template_name

        self.show_project_load_warning(
            title="Invalid Template Name",
            message="Enter a valid name for the template.",
        )
        return ""

    def show_template_overwrite_warning(self, template_path):
        """Asks the user before replacing an existing template project file.

        Args:
            template_path (str): Existing template file that would be replaced.

        Returns:
            bool: True when the existing template may be replaced.
        """
        result = ui_qt.QtWidgets.QMessageBox.question(
            self.view,
            "Replace Existing Template",
            f"A template already exists at:\n\n{template_path}\n\nReplace its project data?",
            ui_qt.QtLib.StandardButton.Yes | ui_qt.QtLib.StandardButton.No,
            ui_qt.QtLib.StandardButton.No,
        )
        return result == ui_qt.QtLib.StandardButton.Yes

    def add_task_by_type(self, task_type):
        """Adds a new task to the project.

        Args:
            task_type (str): Task type key.
        """
        new_task = self.model.add_task_by_type(task_type)
        self.refresh_widgets()
        self.view.select_task_by_id(new_task.id)
        self.update_details()
        self.log_status('Added task: "{0}".'.format(new_task.display_name))

    def show_environment_variables(self):
        """Shows resolved project environment variables in a filterable table."""
        if self.environment_variables_window is None:
            self.environment_variables_window = EnvironmentVariablesDialog(
                refresh_callback=self.get_current_environment_variables,
                parent=self.view,
                references_callback=self.get_environment_variable_references,
                reference_activated_callback=self.select_environment_variable_reference,
            )

        self.environment_variables_window.refresh()
        self.environment_variables_window.show()
        self.environment_variables_window.raise_()
        self.environment_variables_window.activateWindow()
        self.log_status("Opened environment variables window.")

    def get_current_environment_variables(self):
        """Gets resolved environment variables for the currently selected task.

        Returns:
            dict: Resolved environment-variable tokens and values.
        """
        task_id = self.view.get_selected_task_id()
        task = self.model.get_task(task_id) if task_id else None
        task_index = self.model.get_task_environment_index(task) if task else None
        return self.model.get_environment_variables(
            task=task,
            task_index=task_index,
            include_braces=True,
        )

    def get_environment_variable_references(self):
        """Finds where environment variables are used in the current project.

        Returns:
            dict: Unbraced token keys mapped to reference dictionaries.
        """
        return batch_processor_environment_variables.find_project_references(
            self.model.to_dict()
        )

    def select_environment_variable_reference(self, reference):
        """Selects the task owning a reference picked in the variables window.

        Args:
            reference (dict): Reference dictionary from the variables window.

        Raises:
            ValueError: If the reference does not point to a task in this project.
        """
        if reference.get("source_kind") != "task":
            raise ValueError("only task references can be selected")
        if not self.view.select_task_by_id(reference.get("source_id")):
            raise ValueError("the task is no longer in the project")
        self.update_details()

    def validate_project(self):
        """Validates the current project and updates the view."""
        result = self.model.validate_project()
        input_count = len(self.model.discover_input_files())
        lines = []
        lines.append("Detected Input Files: {0}".format(input_count))
        lines.extend(["Error: {0}".format(error) for error in result.errors])
        lines.extend(["Warning: {0}".format(warning) for warning in result.warnings])
        if len(lines) == 1:
            lines.append("Project is valid.")
        self.append_log("\n".join(lines))
        self.log_status(
            "Validation finished: {0} input file(s), {1} error(s), {2} warning(s).".format(
                input_count, len(result.errors), len(result.warnings)
            )
        )

    def print_selected_task_index(self):
        """Prints the selected task's project and environment-variable indices."""
        task_id = self.view.get_selected_task_id()
        task = self.model.get_task(task_id) if task_id else None
        if not task:
            self.log_status("No task selected. Select a task to print its indices.", status="warning")
            return
        project_index = self.model.tasks.index(task) + 1
        task_index = self.model.get_task_environment_index(task)
        segment_task_index = self.model.get_segment_task_environment_index(task)
        index_state = "Included" if task.includes_task_index() else "Excluded"
        message = (
            f"{task.display_name} Task: Project Index: {project_index}, Task Index: {task_index}, "
            f"Index Count: {index_state}, Segment Task Index: {segment_task_index}"
        )
        self.log_status(message)

    def show_unsaved_changes_warning_dialog(self, window, is_close_event=True, *args, **kwargs):
        """Shows a save warning dialog when the project has unsaved changes.

        Args:
            window (QDialog): Window receiving the dialog.
            is_close_event (bool or QCloseEvent, optional): Whether this was called by a close event. The
                native event is received here when the standalone view calls this function.
            *args: Optional close event arguments.
            **kwargs: Optional keyword arguments.

        Returns:
            bool: True if the pending operation was cancelled.
        """
        close_event = kwargs.get("close_event")
        if isinstance(is_close_event, ui_qt.QtGui.QCloseEvent):
            close_event = is_close_event
            is_close_event = True

        if not self.has_unsaved_changes():
            return False
        dialog_parent = window if ui_qt_utils.is_qt_object_valid(window) else None
        if window and not dialog_parent:
            logger.debug("Showing the Batch Processor unsaved-changes dialog without its stale Qt parent.")
        try:
            message_box = ui_qt.QtWidgets.QMessageBox(dialog_parent)
            message_box.setWindowTitle("Warning: Unsaved changes!")
            message_box.setText("You have unsaved changes. What do you want to do?")
            save_button = message_box.addButton("Save", ui_qt.QtWidgets.QMessageBox.AcceptRole)
            dont_save_button = message_box.addButton("Don't Save", ui_qt.QtWidgets.QMessageBox.DestructiveRole)
            cancel_button = message_box.addButton("Cancel", ui_qt.QtWidgets.QMessageBox.DestructiveRole)
            message_box.exec_()
            clicked_button = message_box.clickedButton()
        except RuntimeError as exception:
            if "Internal C++ object" not in str(exception) or "already deleted" not in str(exception):
                raise
            logger.debug(f"Skipped stale Batch Processor dialog parent. Issue: {exception}")
            return False
        if clicked_button == save_button:
            if not self.save_project():
                self.cancel_pending_close(
                    window=window,
                    is_close_event=is_close_event,
                    close_args=args,
                    close_event=close_event,
                )
                return True
            return False
        if clicked_button == dont_save_button:
            return False
        if clicked_button == cancel_button:
            self.cancel_pending_close(
                window=window,
                is_close_event=is_close_event,
                close_args=args,
                close_event=close_event,
            )
            return True
        return False

    def cancel_pending_close(self, window, is_close_event=True, close_args=None, close_event=None):
        """Cancels a pending close event when requested by the user.

        Args:
            window (QDialog): Window being closed.
            is_close_event (bool, optional): Whether a close event is active.
            close_args (tuple, optional): Close callback arguments.
            close_event (QCloseEvent, optional): Native close event when available.
        """
        if not is_close_event:
            return
        close_events = list(close_args or [])
        if close_event is not None:
            close_events.append(close_event)
        for pending_close_event in close_events:
            if isinstance(pending_close_event, ui_qt.QtGui.QCloseEvent):
                pending_close_event.ignore()
        if window and ui_qt_utils.is_qt_object_valid(window):
            ui_qt.QtCore.QTimer.singleShot(100, partial(window.setVisible, True))

    def mark_project_clean(self):
        """Stores an independent copy of the current project as the clean state."""
        self._saved_project_state = copy.deepcopy(self.model.to_dict())

    def has_unsaved_changes(self):
        """Checks whether the current project differs from the last clean state.

        Returns:
            bool: True if project data changed.
        """
        if self._saved_project_state is None:
            return False
        return self.model.to_dict() != self._saved_project_state

    def run_project(self):
        """Runs the current project from the first process task."""
        self._run_project()

    def run_from_selected(self):
        """Runs the current project from the selected process task."""
        self._run_project(run_from_task_id=self.view.get_selected_task_id())

    def run_selected_task(self):
        """Runs only the selected process task."""
        selected_task_id = self.view.get_selected_task_id()
        self._run_project(run_from_task_id=selected_task_id, run_to_task_id=selected_task_id)

    def purge_task_directory_files(self):
        """Deletes files under the configured task directory after confirmation."""
        self.purge_directory_files(
            directory_path=self.model.resolve_template_path("{project-dir}/{task-dir}"),
            label="Task",
            protected_paths=[
                self.model.get_project_dir(),
                self.model.resolve_template_path("{project-dir}/{input-dir}"),
                self.model.resolve_template_path("{project-dir}/{output-dir}"),
            ],
        )

    def purge_output_directory_files(self):
        """Deletes files under the configured output directory after confirmation."""
        self.purge_directory_files(
            directory_path=self.model.resolve_template_path("{project-dir}/{output-dir}"),
            label="Output",
            protected_paths=[
                self.model.get_project_dir(),
                self.model.resolve_template_path("{project-dir}/{input-dir}"),
                self.model.resolve_template_path("{project-dir}/{task-dir}"),
            ],
        )

    def purge_directory_files(self, directory_path, label, protected_paths=None):
        """Deletes files under a directory after confirmation.

        Args:
            directory_path (str): Directory to purge.
            label (str): User-facing directory label.
            protected_paths (list, optional): Directories that must not be purged.
        """
        if not os.path.isdir(directory_path):
            self.log_status("{0} directory does not exist: {1}".format(label, directory_path))
            return
        protected_paths = protected_paths or []
        normalized_directory = os.path.normcase(os.path.abspath(directory_path))
        for protected_path in protected_paths:
            if normalized_directory == os.path.normcase(os.path.abspath(protected_path)):
                self.log_status("Refusing to purge protected directory: {0}".format(directory_path))
                return
        file_paths = []
        for root, _, file_names in os.walk(directory_path):
            for file_name in file_names:
                file_paths.append(os.path.join(root, file_name))
        if not file_paths:
            self.log_status("{0} directory has no files to purge: {1}".format(label, directory_path))
            return
        message_box = ui_qt.QtWidgets.QMessageBox(self.view)
        message_box.setWindowTitle("Purge {0} Directory Files?".format(label))
        message_box.setText(
            "Delete {0} file(s) under the {1} directory?\n\n{2}".format(
                len(file_paths), label.lower(), directory_path
            )
        )
        message_box.setIconPixmap(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_delete).pixmap(64, 64))
        message_box.addButton(ui_qt.QtLib.StandardButton.Yes)
        message_box.addButton(ui_qt.QtLib.StandardButton.No)
        exec_method = getattr(message_box, "exec_", None)
        if not exec_method:
            exec_method = getattr(message_box, "exec")
        result = exec_method()
        if result != ui_qt.QtLib.StandardButton.Yes:
            self.log_status("Purge {0} directory cancelled.".format(label.lower()))
            return
        deleted_count = 0
        for file_path in file_paths:
            if os.path.isfile(file_path):
                os.remove(file_path)
                deleted_count += 1
        for root, dir_names, _ in os.walk(directory_path, topdown=False):
            for dir_name in dir_names:
                dir_path = os.path.join(root, dir_name)
                try:
                    os.rmdir(dir_path)
                except OSError:
                    pass
        self.log_status(
            "Purged {0} file(s) from {1} directory: {2}".format(
                deleted_count, label.lower(), directory_path
            )
        )

    def refresh_widgets(self):
        """Refreshes tree and details widgets while preserving the current panel position."""
        selected_task_id = self.view.get_selected_task_id()
        previous_widget = self.view.get_task_widget()
        same_project = getattr(previous_widget, "project", None) is self.model
        self.view.refresh_tree(self.model)
        self.update_details(
            preserve_scroll=same_project and selected_task_id == self.view.get_selected_task_id()
        )

    def refresh_task_tree_item(self, task_id):
        """Refreshes one existing task tree item without rebuilding its details widget.

        Args:
            task_id (str): Identifier of the task to refresh.

        Returns:
            bool: True when the task and its tree item were found.
        """
        task = self.model.get_task(task_id)
        if not task:
            return False
        return self.view.update_task_tree_item(task)

    def update_details(self, preserve_scroll=False):
        """Updates the details panel for the current selection.

        Args:
            preserve_scroll (bool, optional): Restore the panel position after rebuilding it.
        """
        if not self.view.task_tree.selectedItems():
            self.view.clear_task_widget()
            return
        if self.view.is_segment_separator_selected():
            segment_name = self.view.get_selected_segment_name()
            self.view.set_task_widget(
                self.build_separator_details_widget(segment_name), preserve_scroll=preserve_scroll
            )
            return
        task_id = self.view.get_selected_task_id()
        if not task_id:
            widget_object = AttrWidgetProject(
                project=self.model,
                refresh_parent_func=self.refresh_widgets,
                controller=self,
            )
            self.view.set_task_widget(widget_object, preserve_scroll=preserve_scroll)
            return

        task = self.model.get_task(task_id)
        if not task:
            self.view.clear_task_widget()
            return
        widget_class = get_task_widget_class(task)
        widget_object = widget_class(
            task=task,
            project=self.model,
            refresh_parent_func=self.refresh_widgets,
            controller=self,
        )
        self.view.set_task_widget(widget_object, preserve_scroll=preserve_scroll)

    def build_separator_details_widget(self, segment_name):
        """Builds details and actions for the selected segment separator.

        Args:
            segment_name (str): Name of the segment the separator labels.

        Returns:
            QWidget: Details widget.
        """
        start_task_id = self.view.get_selected_segment_task_id()
        segment_tasks = self.model.get_separator_tasks(start_task_id)
        return self.view.build_separator_details_widget(
            segment_name,
            start_task_id=start_task_id if segment_tasks else None,
            tasks_enabled=any(task.enabled for task in segment_tasks),
        )

    def toggle_segment_tasks(self, start_task_id):
        """Enables or disables every task belonging to a separator.

        A mixed group is disabled first; a fully disabled group is enabled.

        Args:
            start_task_id (str): Identifier of the task carrying the separator.
        """
        segment_tasks = self.model.get_separator_tasks(start_task_id)
        if not segment_tasks:
            self.log_status("The segment is no longer available.", status="warning")
            return
        enabled = not any(task.enabled for task in segment_tasks)
        self.model.set_separator_tasks_enabled(start_task_id, enabled)
        for task in segment_tasks:
            self.view.update_task_tree_item(task)
        self.view.update_separator_details_state(start_task_id, enabled)
        state_name = "Enabled" if enabled else "Disabled"
        segment_name = segment_tasks[0].get_segment_display_name()
        self.log_status(f'{state_name} {len(segment_tasks)} task(s) in segment "{segment_name}".')

    def export_segment(self, start_task_id):
        """Exports a separator group as an importable .batch project.

        Args:
            start_task_id (str): Identifier of the task carrying the separator.

        Returns:
            bool: True when the segment was exported.
        """
        segment_project = self.model.create_separator_project(start_task_id)
        if not segment_project:
            self.log_status("The segment is no longer available.", status="warning")
            return False
        default_name = tasks.sanitize_filename(segment_project.project_name.lower().replace(" ", "_"))
        file_path = ui_file_dialog.file_dialog(
            parent=self.view,
            caption="Export Batch Segment",
            write_mode=True,
            starting_directory=f"{default_name}{constants.Project.EXTENSION}",
            file_filter="Batch Projects (*.batch);;All Files (*);;",
            ok_caption="Export Segment",
            cancel_caption="Cancel",
        )
        if not file_path:
            return False
        extension_added = not file_path.lower().endswith(constants.Project.EXTENSION)
        if extension_added:
            file_path += constants.Project.EXTENSION
        if self.model.is_tracker_snapshot(file_path):
            self.log_status("Choose a different file to preserve the launch snapshot.", status="warning")
            return False
        source_path = self.model.project_reference_path
        if source_path and os.path.normcase(os.path.realpath(file_path)) == os.path.normcase(
            os.path.realpath(source_path)
        ):
            self.log_status("Choose a different file to preserve the current project.", status="warning")
            return False
        if extension_added and not self.confirm_appended_extension(file_path, "Segment"):
            return False
        try:
            saved_path = segment_project.save_to_file(file_path)
        except Exception as exception:
            logger.exception('Unable to export batch segment: "%s"', file_path)
            self.log_status(f"Unable to export segment: {exception}", status="warning")
            return False
        self.log_status(f'Exported segment "{segment_project.project_name}" to: {saved_path}')
        return True

    def sync_task_order_from_tree(self):
        """Synchronizes model task order after a tree drag/drop operation."""
        project_item = self.view.project_item
        if not project_item:
            return
        task_by_id = {task.id: task for task in self.model.tasks}
        ordered_tasks = []
        for index in range(project_item.childCount()):
            task_id = project_item.child(index).data(0, self.view.DATA_ROLE)
            task = task_by_id.get(task_id)
            if not task:
                continue
            ordered_tasks.append(task)
        if len(ordered_tasks) == len(self.model.tasks):
            self.model.tasks = ordered_tasks
        self.refresh_widgets()

    def show_task_tree_context_menu(self, position):
        """Shows task actions for the task tree right-click menu.

        Args:
            position (QPoint): Tree viewport position for the context-menu request.
        """
        item = self.view.task_tree.itemAt(position)
        item_data = item.data(0, self.view.DATA_ROLE) if item is not None else "project"
        source_task = None
        if item_data != "project":
            source_task = self.model.get_task(item_data)

        menu = ui_qt.QtWidgets.QMenu()

        action_duplicate = self.create_action(
            "Duplicate", icon_path=ui_res_lib.Icon.rigger_action_duplicate_grayscale
        )
        action_duplicate.triggered.connect(partial(self.context_menu_duplicate_task, source_task))
        self.view.add_menu_action(parent_menu=menu, action=action_duplicate)

        action_copy = self.create_action("Copy", icon_path=ui_res_lib.Icon.rigger_action_copy_grayscale)
        action_copy.triggered.connect(partial(self.context_menu_copy_task, source_task))
        self.view.add_menu_action(parent_menu=menu, action=action_copy)

        append = source_task is None
        action_paste = self.create_action("Paste", icon_path=ui_res_lib.Icon.rigger_action_paste_grayscale)
        action_paste.triggered.connect(partial(self.context_menu_paste_task, append))
        self.view.add_menu_action(parent_menu=menu, action=action_paste)

        action_export = self.create_action("Export", icon_path=ui_res_lib.Icon.rigger_action_export_grayscale)
        action_export.triggered.connect(partial(self.context_menu_export_task, source_task))
        self.view.add_menu_action(parent_menu=menu, action=action_export)

        action_import = self.create_action("Import", icon_path=ui_res_lib.Icon.rigger_action_import_grayscale)
        action_import.triggered.connect(partial(self.context_menu_import_task, append))
        self.view.add_menu_action(parent_menu=menu, action=action_import)

        menu.addSeparator()

        action_delete = self.create_action("Delete", icon_path=ui_res_lib.Icon.rigger_action_delete_grayscale)
        action_delete.triggered.connect(partial(self.context_menu_delete_task, source_task))
        self.view.add_menu_action(parent_menu=menu, action=action_delete)

        if source_task is None:
            action_duplicate.setEnabled(False)
            action_copy.setEnabled(False)
            action_export.setEnabled(False)
            action_delete.setEnabled(False)
        elif not getattr(source_task, "can_be_removed", True):
            action_delete.setEnabled(False)

        exec_method = getattr(menu, "exec_", None)
        if not exec_method:
            exec_method = getattr(menu, "exec")
        exec_method(self.view.task_tree.viewport().mapToGlobal(position))

    def context_menu_duplicate_task(self, source_task):
        """Duplicates a task from the task-tree context menu.

        Args:
            source_task (BatchTask): Source task to duplicate.
        """
        if not source_task:
            self.log_status("No task selected to duplicate.", status="warning")
            return
        duplicated_task = self.model.duplicate_task(source_task.id)
        if not duplicated_task:
            self.log_status('Unable to duplicate task "{0}".'.format(source_task.display_name), status="warning")
            return
        self.refresh_widgets()
        self.view.select_task_by_id(duplicated_task.id)
        self.log_status('Duplicated task: "{0}".'.format(source_task.display_name))

    def context_menu_copy_task(self, source_task):
        """Copies a task JSON payload to the clipboard.

        Args:
            source_task (BatchTask): Source task to copy.
        """
        if not source_task:
            self.log_status("No task selected to copy.", status="warning")
            return
        payload = json.dumps(source_task.to_dict(), indent=4, sort_keys=True)
        try:
            ui_qt.QtWidgets.QApplication.clipboard().setText(payload)
            self.log_status('Copied task to clipboard: "{0}".'.format(source_task.display_name))
        except Exception as exception:
            self.log_status("Unable to copy task to clipboard: {0}".format(exception), status="warning")

    def context_menu_paste_task(self, append=False):
        """Pastes a task JSON payload from the clipboard.

        Args:
            append (bool, optional): Whether to append the task at the end of the project.
        """
        try:
            clipboard_content = ui_qt.QtWidgets.QApplication.clipboard().text()
            task_data = json.loads(clipboard_content)
            inserted_task = self.insert_task_from_data(task_data, append=append)
            self.refresh_widgets()
            self.view.select_task_by_id(inserted_task.id)
            self.log_status('Pasted task: "{0}".'.format(inserted_task.display_name))
        except Exception as exception:
            self.log_status("Unable to paste task from clipboard: {0}".format(exception), status="warning")

    def context_menu_export_task(self, source_task):
        """Exports a task JSON payload to disk.

        Args:
            source_task (BatchTask): Source task to export.
        """
        if not source_task:
            self.log_status("No task selected to export.", status="warning")
            return
        default_name = "{0}.json".format(tasks.sanitize_filename(source_task.display_name.lower().replace(" ", "_")))
        file_path = ui_file_dialog.file_dialog(
            parent=self.view,
            caption="Export Batch Task",
            write_mode=True,
            starting_directory=default_name,
            file_filter="Batch Task (*.json);;All Files (*);;",
            ok_caption="Export Task",
            cancel_caption="Cancel",
        )
        if not file_path:
            return
        if not file_path.lower().endswith(".json"):
            file_path += ".json"
        with open(file_path, "w", encoding="utf-8") as task_file:
            json.dump(source_task.to_dict(), task_file, indent=4, sort_keys=True)
        self.log_status('Exported task "{0}" to: {1}'.format(source_task.display_name, file_path))

    def context_menu_import_task(self, append=False):
        """Imports a task JSON payload from disk.

        Args:
            append (bool, optional): Whether to append the task at the end of the project.
        """
        file_path = ui_file_dialog.file_dialog(
            parent=self.view,
            caption="Import Batch Task",
            write_mode=False,
            starting_directory=None,
            file_filter="Batch Task (*.json);;All Files (*);;",
            ok_caption="Import Task",
            cancel_caption="Cancel",
        )
        if not file_path:
            return
        try:
            with open(file_path, "r", encoding="utf-8") as task_file:
                task_data = json.load(task_file)
            inserted_task = self.insert_task_from_data(task_data, append=append)
            self.refresh_widgets()
            self.view.select_task_by_id(inserted_task.id)
            self.log_status('Imported task "{0}" from: {1}'.format(inserted_task.display_name, file_path))
        except Exception as exception:
            self.log_status("Unable to import task: {0}".format(exception), status="warning")

    def context_menu_delete_task(self, source_task):
        """Deletes a task from the task-tree context menu after confirmation.

        Args:
            source_task (BatchTask): Task to delete.
        """
        if not source_task:
            self.log_status("No task selected to delete.", status="warning")
            return
        if self.get_confirm_delete_task():
            message_box = ui_qt.QtWidgets.QMessageBox(self.view)
            message_box.setWindowTitle('Delete Task "{0}"?'.format(source_task.display_name))
            message_box.setText('Are you sure you want to delete task "{0}"?'.format(source_task.display_name))
            message_box.setIconPixmap(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_delete).pixmap(64, 64))
            message_box.addButton(ui_qt.QtLib.StandardButton.Yes)
            message_box.addButton(ui_qt.QtLib.StandardButton.No)
            exec_method = getattr(message_box, "exec_", None)
            if not exec_method:
                exec_method = getattr(message_box, "exec")
            result = exec_method()
            if result != ui_qt.QtLib.StandardButton.Yes:
                self.log_status("Delete task cancelled.")
                return
        self.model.remove_task(source_task.id)
        self.refresh_widgets()
        self.log_status('Deleted task: "{0}".'.format(source_task.display_name))

    def insert_task_from_data(self, task_data, append=False):
        """Inserts a task from serialized data after the selected task when possible.

        Args:
            task_data (dict): Serialized task data.
            append (bool, optional): Whether to append the task at the end of the project.

        Returns:
            BatchTask: Inserted task.
        """
        insert_index = None if append else self.get_selected_task_insert_index()
        return self.model.add_task_from_dict(data=task_data, index=insert_index, reinitialize_id=True)

    def get_selected_task_insert_index(self):
        """Gets the insertion index used by paste/import context-menu actions.

        Returns:
            int: Zero-based insertion index.
        """
        selected_task_id = self.view.get_selected_task_id()
        if not selected_task_id:
            return len(self.model.tasks)
        for index, task in enumerate(self.model.tasks):
            if task.id == selected_task_id:
                return index + 1
        return len(self.model.tasks)

    def _run_project(self, run_from_task_id=None, run_to_task_id=None, force_single_instance=False):
        """Runs the project and updates the progress panel.

        Args:
            run_from_task_id (str, optional): Task id to start from.
            run_to_task_id (str, optional): Task id to stop after.
            force_single_instance (bool, optional): Whether to bypass multi-instance execution for this run.
        """
        self._active_log_file_path = None
        self.apply_custom_environment_query_error_suppression()
        try:
            creates_any_log = bool(
                self.model.run_settings.get("create_log", True)
                or self.model.run_settings.get("create_task_time_log", True)
            )
            if creates_any_log and self.model.run_settings.get("purge_logs_on_run", True):
                self.purge_logs_for_run()
            if self.model.run_settings.get("create_log", True):
                self._active_log_file_path = self.create_run_log_file()
            if self.model.run_settings.get("multi_instance") and not force_single_instance:
                runner = batch_processor_worker.MultiInstanceBatchRunner(project_log_path=self._active_log_file_path)
            else:
                if force_single_instance and self.model.run_settings.get("multi_instance"):
                    self.append_log("[INFO] - (single-instance) - Running selected aggregate task in this process.")
                tracker = batch_processor_tracker.BatchProgressTracker(message_callback=self.append_log)
                runner = batch_processor_worker.SingleInstanceBatchRunner(
                    tracker=tracker,
                    flag_skipped_tasks=self._flag_skipped_tasks,
                    task_time_log_path=self.create_task_time_log_file(),
                )
            tracker = runner.run(
                self.model,
                run_from_task_id=run_from_task_id,
                run_to_task_id=run_to_task_id,
            )
            self.append_log(self._format_tracker(tracker))
            if (
                self.model.run_settings.get("multi_instance")
                and tracker.status == constants.RunStatus.RUNNING
            ):
                launch_message = "Run launched in standalone tracker."
                self.append_log(f"[OPERATION] - (Multi-instance) - {launch_message}")
                self.view.set_status(launch_message, status="success", pulse=True)
            elif (
                self.model.run_settings.get("multi_instance")
                and tracker.status == constants.RunStatus.SUCCEEDED
                and tracker.total_files == 0
            ):
                cleanup_message = (
                    "Cleanup run finished: "
                    f"{tracker.total_steps} preflight task(s) completed; no worker jobs were needed."
                )
                self.log_status(cleanup_message, status="success", pulse=True)
            else:
                self.log_status("Run finished: {0}".format(tracker.status), pulse=True)
        except Exception as exception:
            logger.warning("Batch run failed: %s", exception)
            self.log_status("Run failed: {0}".format(exception), status="error")
        finally:
            self._active_log_file_path = None
            self.apply_custom_environment_query_error_suppression()

    def log_status(self, message, status="info", pulse=None):
        """Updates the status bar and appends to the log window.

        Args:
            message (str): Message to show and log.
            status (str, optional): Status level used for the bottom status field.
            pulse (bool, optional): Pulse a glow on the status field. None pulses for success, warning and error.
        """
        self.view.set_status(message, status=status, pulse=pulse)
        self.append_log(message)

    def append_log(self, message):
        """Appends a message to the standalone log view.

        Args:
            message (str): Message to append.
        """
        formatted_message = self.format_log_message(message)
        self.log_view.append_log(formatted_message)
        if self._active_log_file_path:
            with open(self._active_log_file_path, "a", encoding="utf-8") as log_file:
                log_file.write(formatted_message + "\n")

    @staticmethod
    def format_log_message(message):
        """Formats a batch log message with an Auto Rigger-style timestamp.

        Args:
            message (str): Message to format.

        Returns:
            str: Timestamped log message.
        """
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        lines = str(message).splitlines() or [""]
        formatted_lines = []
        for line in lines:
            if not line:
                formatted_lines.append("")
                continue
            if line.startswith("["):
                formatted_lines.append("{0} - {1}".format(timestamp, line))
            else:
                formatted_lines.append("{0} - [INFO] - {1}".format(timestamp, line))
        return "\n".join(formatted_lines)

    def create_run_log_file(self):
        """Creates a timestamped run log file path under the project folder.

        Returns:
            str: Log file path.
        """
        logs_dir = self.model.get_logs_dir()
        if not logs_dir:
            self.append_log("[WARNING] - (logs) - Log directory is unresolved. File logging disabled for this run.")
            return None
        if not os.path.isdir(logs_dir):
            os.makedirs(logs_dir)
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        log_file_path = os.path.join(logs_dir, "batch_processor_{0}.log".format(timestamp))
        with open(log_file_path, "w", encoding="utf-8") as log_file:
            log_file.write("Batch Processor Log\n")
        return log_file_path

    def create_task_time_log_file(self):
        """Creates a timestamped task timing log when enabled for the project.

        Returns:
            str or None: Task timing log path, or None when disabled or unresolved.
        """
        if not self.model.run_settings.get("create_task_time_log", True):
            return None
        logs_dir = self.model.get_logs_dir()
        if not logs_dir:
            self.append_log("[WARNING] - (logs) - Log directory is unresolved. Task timing disabled for this run.")
            return None
        if not os.path.isdir(logs_dir):
            os.makedirs(logs_dir)
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        return os.path.join(logs_dir, "batch_processor_task_times_{0}.log".format(timestamp))

    def purge_logs_for_run(self):
        """Deletes existing files from the configured log folder before a run."""
        if any(task.task_type == constants.TaskType.RUN_BATCH_PROJECT for task in self.model.get_enabled_tasks()):
            self.append_log("[INFO] - (logs) - Retaining previous logs for nested project runs.")
            return
        logs_dir = self.model.get_logs_dir()
        if not logs_dir or not os.path.isdir(logs_dir):
            return
        project_dir = os.path.abspath(self.model.get_project_dir())
        logs_dir_abs = os.path.abspath(logs_dir)
        drive, _ = os.path.splitdrive(logs_dir_abs)
        home_dir = os.path.abspath(os.path.expanduser("~"))
        if logs_dir_abs == project_dir or logs_dir_abs == drive + os.sep or logs_dir_abs == home_dir:
            self.append_log("[WARNING] - (logs) - Refused to purge unsafe log directory: {0}".format(logs_dir_abs))
            return
        deleted_count = 0
        for root, _, file_names in os.walk(logs_dir_abs):
            for file_name in file_names:
                file_path = os.path.join(root, file_name)
                try:
                    os.remove(file_path)
                    deleted_count += 1
                except OSError as exception:
                    self.append_log(
                        "[WARNING] - (logs) - Unable to remove log file {0}: {1}".format(
                            file_path,
                            exception,
                        )
                    )
        for root, dir_names, _ in os.walk(logs_dir_abs, topdown=False):
            for dir_name in dir_names:
                dir_path = os.path.join(root, dir_name)
                try:
                    shutil.rmtree(dir_path)
                except OSError as exception:
                    self.append_log(
                        "[WARNING] - (logs) - Unable to remove log folder {0}: {1}".format(
                            dir_path,
                            exception,
                        )
                    )
        self.append_log("[OPERATION] - (logs) - Purged {0} existing log file(s).".format(deleted_count))

    @staticmethod
    def _format_tracker(tracker):
        """Formats tracker state for the view.

        Args:
            tracker (BatchProgressTracker): Tracker to display.

        Returns:
            str: Human-readable tracker summary.
        """
        data = tracker.to_dict()
        return "\n".join(
            [
                "Project: {0}".format(data["project_name"]),
                "Task: {0}/{1} {2}".format(
                    data["current_step_index"], data["total_steps"], data["current_step_name"]
                ),
                "Files: {0}/{1}".format(data["processed_files"], data["total_files"]),
                "Succeeded: {0}".format(data["succeeded"]),
                "Failed: {0}".format(data["failed"]),
                "Skipped: {0}".format(data["skipped"]),
                "Warnings: {0}".format(data["warnings"]),
                "Mode: {0}".format(data["run_mode"]),
                "Messages:",
                "\n".join(data.get("messages") or []),
            ]
        )

    @staticmethod
    def format_template_name(name):
        """Formats a template file name for menu display.

        Args:
            name (str): Template key.

        Returns:
            str: User-facing template name.
        """
        normalized_name = str(name or "").replace("_", " ").replace("-", " ")
        normalized_name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", normalized_name)
        words = []
        for word in normalized_name.split():
            if word.isupper():
                words.append(word)
            else:
                words.append(word[:1].upper() + word[1:])
        return " ".join(words)


if __name__ == "__main__":
    print('Run it from "__init__.py".')
