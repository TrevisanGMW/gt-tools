"""Controller for the standalone Batch Processor tracker."""

from functools import partial
import html
import os
import subprocess
import sys

import gt.core.prefs as core_prefs
import gt.ui.qt_import as ui_qt
import gt.ui.qt_utils as qt_utils
import gt.ui.resource_library as ui_res_lib
import gt.utils.system as utils_system

from gt.tools.batch_processor.tracker import tracker_compact_view
from gt.tools.batch_processor.tracker import tracker_constants
from gt.tools.batch_processor.tracker import tracker_model
from gt.tools.batch_processor.tracker import tracker_system_stats
from gt.tools.batch_processor.tracker import tracker_sounds
from gt.tools.batch_processor.tracker import tracker_spinner
from gt.tools.batch_processor.tracker import tracker_window_manager
from gt.tools.batch_processor.tracker import tracker_tree_model


class TrackerController:
    """Binds tracker session state, scheduling, and the Qt view."""

    MAX_LOG_CHARACTERS = 200000

    def __init__(self, session, scheduler, view, preview_mode=False, start_minimized=False):
        """Initializes the tracker controller.

        Args:
            session (TrackerSession): Active tracker state.
            scheduler (TrackerScheduler): Worker scheduler.
            view (TrackerView): Standalone tracker view.
            preview_mode (bool, optional): True for an idle window without a batch,
                used only to edit preferences.
            start_minimized (bool, optional): Forces a minimized launch regardless of
                the saved Launch Minimized preference.
        """
        self.preview_mode = preview_mode
        self.session = session
        self.scheduler = scheduler
        self.view = view
        self.prefs = core_prefs.Prefs(tracker_constants.PREFS_FILENAME)
        show_project_row = self.prefs.get_bool(tracker_constants.PREFS_KEY_SHOW_PROJECT_ROW, default=False)
        self.source_model = tracker_tree_model.TrackerTreeModel(
            session=session, parent=view.tree, show_project_row=show_project_row
        )
        self.proxy_model = tracker_tree_model.TrackerFilterProxyModel(view.tree)
        self.proxy_model.setSourceModel(self.source_model)
        self.proxy_model.setSortRole(tracker_tree_model.SORT_ROLE)
        self.proxy_model.setDynamicSortFilter(True)
        self.view.tree.setModel(self.proxy_model)
        self.view.tree.sortByColumn(0, ui_qt.QtCore.Qt.AscendingOrder)
        self.system_stats = tracker_system_stats.SystemStats()
        self.log_widgets = {}
        self.log_offsets = {}
        self.selected_object = None
        self.close_after_abort = False
        self.cpu_text = "-"
        self.memory_text = "-"
        self.cpu_percent = None
        self.memory_percent = None
        self.showing_project_log = False
        flag_skips_as_warnings = self.prefs.get_bool(
            tracker_constants.PREFS_KEY_FLAG_SKIPS_AS_WARNINGS,
            default=True,
        )
        hide_completed_by_default = self.prefs.get_bool(
            tracker_constants.PREFS_KEY_HIDE_COMPLETED_BY_DEFAULT,
            default=False,
        )
        self.session.set_flag_skips_as_warnings(flag_skips_as_warnings)
        self.view.flag_skips_as_warnings_action.setChecked(flag_skips_as_warnings)
        self.view.hide_completed_action.setChecked(hide_completed_by_default)
        self.view.play_sound_action.setChecked(
            self.prefs.get_bool(tracker_constants.PREFS_KEY_PLAY_SOUND_ON_COMPLETION, default=False)
        )
        self.view.auto_close_action.setChecked(
            self.prefs.get_bool(tracker_constants.PREFS_KEY_AUTO_CLOSE_ON_SUCCESS, default=False)
        )
        self.view.show_project_row_action.setChecked(show_project_row)
        start_compact = self.prefs.get_bool(tracker_constants.PREFS_KEY_START_COMPACT, default=False)
        use_system_tray = self.prefs.get_bool(tracker_constants.PREFS_KEY_USE_SYSTEM_TRAY, default=False)
        start_minimized = start_minimized or self.prefs.get_bool(
            tracker_constants.PREFS_KEY_START_MINIMIZED, default=False
        )
        start_minimized = start_minimized and not self.preview_mode
        self.view.start_compact_action.setChecked(start_compact)
        self.view.start_minimized_action.setChecked(
            self.prefs.get_bool(tracker_constants.PREFS_KEY_START_MINIMIZED, default=False)
        )
        self.view.use_system_tray_action.setChecked(use_system_tray)
        keep_manual_run_settings = self.prefs.get_bool(
            tracker_constants.PREFS_KEY_KEEP_MANUAL_RUN_SETTINGS, default=False
        )
        self.view.keep_manual_run_settings_action.setChecked(keep_manual_run_settings)
        if keep_manual_run_settings:
            self.scheduler.run_settings.keep_manual_changes = True
        self.run_settings_dialog = None
        self.pending_worker_limit = None
        self.worker_limit_timer = ui_qt.QtCore.QTimer(self.view)
        self.worker_limit_timer.setSingleShot(True)
        self.worker_limit_timer.setInterval(500)
        self.worker_limit_timer.timeout.connect(self._apply_pending_worker_limit)
        self.compact_view = tracker_compact_view.TrackerCompactView(project_name=session.project_name)
        self.window_manager = tracker_window_manager.TrackerWindowManager(
            view=self.view,
            compact_view=self.compact_view,
            abort_callback=self.request_abort,
            allow_tray=not self.preview_mode,
        )
        self.auto_close_remaining = 0
        self.auto_close_timer = ui_qt.QtCore.QTimer(self.view)
        self.auto_close_timer.setInterval(1000)
        self.auto_close_timer.timeout.connect(self._tick_auto_close)
        self.scheduler.update_callback = self.refresh
        if self.preview_mode:
            self.view.set_abort_enabled(False)
            self.view.statusBar().showMessage(
                "Preferences preview: no batch is running. Changes in the Preferences menu apply to new trackers."
            )
        self.scheduler.finish_callback = self.on_finished
        self._connect_signals()
        self._update_sort_indicator(0)
        self._configure_columns()
        self._create_timers()
        if self.preview_mode:
            self.scheduler_timer.stop()
        self._update_open_project_action()
        self.apply_filters()
        self.refresh()
        self.view.project_logs_button.setChecked(True)
        self.window_manager.set_tray_enabled(use_system_tray or start_minimized)
        self._update_compact_view()
        self.window_manager.show_initial(start_compact and not self.preview_mode, minimized=start_minimized)
        if self.preview_mode:
            qt_utils.pulse_status_bar(self.view.statusBar(), status=qt_utils.StatusLine.WARNING)
        self._update_compact_view()

    def _connect_signals(self):
        """Connects view signals."""
        self.view.abort_button.clicked.connect(self.request_abort)
        self.view.project_folder_button.clicked.connect(self.open_project_folder)
        self.view.project_logs_button.toggled.connect(self.toggle_project_log)
        self.view.show_logs_button.toggled.connect(self.toggle_logs_visible)
        self.view.tree.selectionModel().selectionChanged.connect(self.on_selection_changed)
        self.view.tree.header().sectionClicked.connect(self.on_header_clicked)
        self.view.tree.customContextMenuRequested.connect(self.show_tree_context_menu)
        self.view.file_menu.aboutToShow.connect(self._update_open_project_action)
        self.view.open_batch_processor_action.triggered.connect(self.open_batch_processor)
        self.view.recover_project_action.triggered.connect(self.recover_project)
        self.view.exit_action.triggered.connect(self.view.close)
        self.view.switch_compact_action.triggered.connect(partial(self.window_manager.set_compact, True))
        self.view.compact_button.clicked.connect(partial(self.window_manager.set_compact, True))
        self.compact_view.expand_button.clicked.connect(partial(self.window_manager.set_compact, False))
        self.compact_view.close_callback = self.view.close
        self.compact_view.close_button.clicked.connect(self.view.close)
        self.compact_view.minimize_button.clicked.connect(self.window_manager.minimize_active)
        self.view.closed_callback = self.on_view_closed
        self.view.start_minimized_action.toggled.connect(
            partial(self.save_bool_preference, tracker_constants.PREFS_KEY_START_MINIMIZED)
        )
        self.view.start_compact_action.toggled.connect(
            partial(self.save_bool_preference, tracker_constants.PREFS_KEY_START_COMPACT)
        )
        self.view.use_system_tray_action.toggled.connect(
            partial(self.save_bool_preference, tracker_constants.PREFS_KEY_USE_SYSTEM_TRAY)
        )
        self.view.use_system_tray_action.toggled.connect(self.window_manager.set_tray_enabled)
        self.view.use_system_tray_action.toggled.connect(lambda *args: self._update_compact_view())
        self.view.expand_all_action.triggered.connect(self.view.tree.expandAll)
        self.view.collapse_all_action.triggered.connect(self.view.tree.collapseAll)
        self.view.flag_skips_as_warnings_action.toggled.connect(self.toggle_skip_warnings)
        self.view.play_sound_action.toggled.connect(
            partial(self.save_bool_preference, tracker_constants.PREFS_KEY_PLAY_SOUND_ON_COMPLETION)
        )
        self.view.auto_close_action.toggled.connect(
            partial(self.save_bool_preference, tracker_constants.PREFS_KEY_AUTO_CLOSE_ON_SUCCESS)
        )
        self.view.auto_close_action.toggled.connect(self._on_auto_close_toggled)
        self.view.show_project_row_action.toggled.connect(
            partial(self.save_bool_preference, tracker_constants.PREFS_KEY_SHOW_PROJECT_ROW)
        )
        self.view.show_project_row_action.toggled.connect(self.source_model.set_project_row_visible)
        self.view.tree.header().sortIndicatorChanged.connect(self._update_sort_indicator)
        self.view.restart_failed_jobs_action.triggered.connect(self.restart_all_failed_jobs)
        self.view.restart_canceled_jobs_action.triggered.connect(self.restart_all_canceled_jobs)
        self.view.adjust_run_settings_action.triggered.connect(lambda *args: self.show_run_settings_dialog())
        self.view.keep_manual_run_settings_action.toggled.connect(
            partial(self.save_bool_preference, tracker_constants.PREFS_KEY_KEEP_MANUAL_RUN_SETTINGS)
        )
        self.view.keep_manual_run_settings_action.toggled.connect(self.set_keep_manual_run_settings)
        self.view.worker_limit_spin_box.valueChanged.connect(self.on_worker_limit_changed)
        self.view.copy_failed_jobs_action.triggered.connect(
            partial(self.copy_job_names, "failed")
        )
        self.view.copy_warning_jobs_action.triggered.connect(
            partial(self.copy_job_names, "warning")
        )
        self.view.copy_completed_jobs_action.triggered.connect(
            partial(self.copy_job_names, "completed")
        )
        self.view.copy_skipped_jobs_action.triggered.connect(
            partial(self.copy_job_names, "skipped")
        )
        self.view.copy_all_jobs_action.triggered.connect(
            partial(self.copy_job_names, "all")
        )
        self.view.copy_failed_paths_action.triggered.connect(
            partial(self.copy_job_paths, "failed")
        )
        self.view.copy_warning_paths_action.triggered.connect(
            partial(self.copy_job_paths, "warning")
        )
        self.view.copy_completed_paths_action.triggered.connect(
            partial(self.copy_job_paths, "completed")
        )
        self.view.copy_skipped_paths_action.triggered.connect(
            partial(self.copy_job_paths, "skipped")
        )
        self.view.copy_all_paths_action.triggered.connect(
            partial(self.copy_job_paths, "all")
        )
        self.view.hide_completed_action.toggled.connect(self.toggle_hide_completed)
        self.view.failed_only_action.toggled.connect(self.toggle_failed_filter)
        self.view.warnings_only_action.toggled.connect(self.toggle_warnings_filter)
        self.view.reset_filters_action.triggered.connect(self.reset_filters)
        self.view.search_field.textChanged.connect(self.apply_filters)
        self.view.close_callback = self.request_close

    def _configure_columns(self):
        """Configures balanced columns that remain manually resizable."""
        header = self.view.tree.header()
        for column in range(self.source_model.columnCount()):
            header.setSectionResizeMode(column, ui_qt.QtLib.QHeaderView.Interactive)
        header.setMinimumSectionSize(48)
        initial_widths = [52, 250, 140, 85, 62, 135, 72, 145, 145, 82]
        for column, width in enumerate(initial_widths):
            header.resizeSection(column, width)

    def _create_timers(self):
        """Creates non-blocking scheduler, display, and metrics timers."""
        self.scheduler_timer = ui_qt.QtCore.QTimer(self.view)
        self.scheduler_timer.setInterval(250)
        self.scheduler_timer.timeout.connect(self.scheduler.tick)
        self.scheduler_timer.start()
        self.display_timer = ui_qt.QtCore.QTimer(self.view)
        self.display_timer.setInterval(1000)
        self.display_timer.timeout.connect(self.refresh_time_values)
        self.display_timer.start()
        self.stats_timer = ui_qt.QtCore.QTimer(self.view)
        self.stats_timer.setInterval(2000)
        self.stats_timer.timeout.connect(self.refresh_system_stats)
        self.stats_timer.start()
        self.log_timer = ui_qt.QtCore.QTimer(self.view)
        self.log_timer.setInterval(750)
        self.log_timer.timeout.connect(self.refresh_logs)
        self.log_timer.start()

    def refresh(self):
        """Refreshes tracker rows and aggregate summary text."""
        self.source_model.sync_rows(self.scheduler.pending_segments)
        self.source_model.notify_all_changed()
        self._update_copy_actions()
        self._update_summary()
        self.refresh_logs()

    def _update_copy_actions(self):
        """Enables global copy actions only when matching jobs exist."""
        name_categories = {
            self.view.copy_failed_jobs_action: "failed",
            self.view.copy_warning_jobs_action: "warning",
            self.view.copy_completed_jobs_action: "completed",
            self.view.copy_skipped_jobs_action: "skipped",
            self.view.copy_all_jobs_action: "all",
        }
        path_categories = {
            self.view.copy_failed_paths_action: "failed",
            self.view.copy_warning_paths_action: "warning",
            self.view.copy_completed_paths_action: "completed",
            self.view.copy_skipped_paths_action: "skipped",
            self.view.copy_all_paths_action: "all",
        }
        for action, category in name_categories.items():
            action.setEnabled(bool(self.session.get_jobs_by_category(category)))
        for action, category in path_categories.items():
            action.setEnabled(bool(self.session.get_job_paths(category)))

    def copy_job_names(self, result_category, *args):
        """Copies matching regular job names to the system clipboard.

        Args:
            result_category (str): Result category requested by the copy action.
            *args: Optional Qt signal values.
        """
        job_names = self.session.get_job_names(result_category)
        if not job_names:
            return
        ui_qt.QtWidgets.QApplication.clipboard().setText("\n".join(job_names))

    def copy_job_paths(self, result_category, *args):
        """Copies matching regular job source paths to the system clipboard.

        Args:
            result_category (str): Result category requested by the copy action.
            *args: Optional Qt signal values.
        """
        job_paths = self.session.get_job_paths(result_category)
        if not job_paths:
            return
        ui_qt.QtWidgets.QApplication.clipboard().setText("\n".join(job_paths))

    def _format_estimate(self):
        """Formats the estimated remaining time for the summary row.

        Returns:
            str: HH:MM:SS estimate, "Done" once finished, or "-" while no
                regular job has completed yet.
        """
        if self.session.finished:
            return "Done"
        seconds = self.session.estimate_remaining_seconds()
        if seconds is None:
            return "-"
        return tracker_tree_model.format_duration(seconds)

    def _update_summary(self):
        """Updates project, progress, worker, issue, and timing summaries."""
        regular_jobs = self.session.regular_jobs
        completed = len([job for job in regular_jobs if job.status in tracker_constants.TERMINAL_STATUSES])
        failed = len([job for job in regular_jobs if job.status in (
            tracker_constants.Status.FAILED, tracker_constants.Status.TIMED_OUT, tracker_constants.Status.BLOCKED)])
        warning_jobs = len(
            [job for job in regular_jobs if job.status == tracker_constants.Status.COMPLETED_WARNINGS]
        )
        active_statuses = {tracker_constants.Status.WAITING, tracker_constants.Status.RUNNING}
        active = len([job for job in self.session.jobs if job.status in active_statuses])
        errors = sum(job.errors for job in regular_jobs)
        warnings = sum(job.warnings for job in regular_jobs)
        elapsed = tracker_tree_model.format_elapsed(self.session.started_at, self.session.completed_at)
        estimate = self._format_estimate()
        primary_values = [
            ("Project", self.session.project_name, "value"),
            ("Jobs / Files", f"{completed}/{len(regular_jobs)}", "value"),
            ("Overall", f"{self.session.progress}%", "value"),
            ("Failed", failed, "error" if failed else "value"),
            ("Errors", errors, "error" if errors else "value"),
            ("Warnings", warnings, "warning" if warnings else "value"),
        ]
        if self.scheduler.segmented:
            segment_progress = f"{self.scheduler.current_segment_index + 1}/{len(self.scheduler.segments)}"
            primary_values.insert(2, ("Segments", segment_progress, "value"))
        secondary_values = [
            ("Started", tracker_tree_model.format_timestamp(self.session.started_at, include_year=False), "value"),
            ("Elapsed", elapsed, "value"),
            ("Est. Left", estimate, "value"),
            ("Workers", f"{active}/{self.session.worker_count}", "value"),
            ("CPU", self.cpu_text, self._usage_color_role(self.cpu_percent)),
            ("RAM", self.memory_text, self._usage_color_role(self.memory_percent)),
        ]
        self._update_run_settings_controls()
        self.view.primary_summary_label.setText(self._build_summary_html(primary_values))
        self.view.secondary_summary_label.setText(self._build_summary_html(secondary_values))
        self._update_status_icon(
            errors=errors,
            warnings=warnings,
            failed=failed,
            warning_jobs=warning_jobs,
        )
        self._update_compact_view()

    def can_edit_run_settings(self):
        """Checks whether run settings can still be changed live.

        Returns:
            bool: True while a multi-instance run is active.
        """
        if self.preview_mode or self.session.finished or self.session.aborting:
            return False
        return not getattr(self.scheduler.options, "single_project", False)

    def _update_run_settings_controls(self):
        """Syncs the worker limit control and dialog with the scheduler state."""
        editable = self.can_edit_run_settings()
        spin_box = self.view.worker_limit_spin_box
        spin_box.setEnabled(editable)
        self.view.adjust_run_settings_action.setEnabled(editable)
        if self.pending_worker_limit is None and not spin_box.hasFocus():
            spin_box.blockSignals(True)
            spin_box.setValue(self.scheduler.run_settings.worker_count)
            spin_box.blockSignals(False)
        if self.run_settings_dialog is not None:
            self.run_settings_dialog.set_editable(editable)

    def on_worker_limit_changed(self, value):
        """Debounces worker limit edits so arrow clicks apply as one change.

        Args:
            value (int): Requested maximum workers.
        """
        if not self.can_edit_run_settings():
            return
        self.pending_worker_limit = int(value)
        self.worker_limit_timer.start()

    def _apply_pending_worker_limit(self):
        """Applies the debounced worker limit edit."""
        value = self.pending_worker_limit
        self.pending_worker_limit = None
        if value is None:
            return
        self.apply_run_settings_changes({"worker_count": value})

    def apply_run_settings_changes(self, values):
        """Applies run settings edited in the tracker window.

        Args:
            values (dict): Run settings keyed by run setting key.

        Returns:
            list: Applied (key, old_value, new_value) changes.
        """
        if not self.can_edit_run_settings():
            return []
        changes = self.scheduler.update_run_settings(values, source="tracker", manual=True)
        if changes:
            from gt.tools.batch_processor import batch_processor_run_settings as run_settings

            self.view.statusBar().showMessage(
                f"Run settings changed: {run_settings.describe_changes(changes)}.", 8000
            )
            self.scheduler.write_state()
        self.refresh()
        return changes

    def show_run_settings_dialog(self):
        """Opens the non-modal dialog that edits live run settings."""
        from gt.tools.batch_processor.tracker import tracker_run_settings_dialog

        if self.run_settings_dialog is None:
            self.run_settings_dialog = tracker_run_settings_dialog.TrackerRunSettingsDialog(
                apply_callback=self.apply_run_settings_changes,
                parent=self.view,
            )
        self.run_settings_dialog.set_values(self.scheduler.run_settings.values)
        self.run_settings_dialog.set_editable(self.can_edit_run_settings())
        self.run_settings_dialog.show()
        self.run_settings_dialog.raise_()
        self.run_settings_dialog.activateWindow()

    def set_keep_manual_run_settings(self, enabled):
        """Sets whether manual run setting changes survive later Settings Override tasks.

        Args:
            enabled (bool): True to keep manual changes.
        """
        self.scheduler.run_settings.keep_manual_changes = bool(enabled)

    def _update_compact_view(self):
        """Mirrors overall progress and status into the compact view and tray tooltip."""
        project_row = tracker_model.TrackerProjectRow(self.session)
        self.compact_view.set_progress(project_row.progress, project_row.status)
        self.window_manager.set_progress_badge(project_row.progress, self.session.health_state)
        self.window_manager.set_tooltip(
            f"{self.session.project_name} - {project_row.progress}% ({project_row.get_count_text()}) - "
            f"{project_row.status}"
        )

    def on_view_closed(self):
        """Tears down the compact window and tray, and ends the process when standalone."""
        self.window_manager.shutdown()
        if not self.preview_mode:
            ui_qt.QtWidgets.QApplication.quit()

    def _update_status_icon(self, errors, warnings, failed, warning_jobs):
        """Updates the overall batch-health icon and its explanatory tooltip.

        Args:
            errors (int): Total worker error count.
            warnings (int): Total worker warning count.
            failed (int): Number of failed regular jobs.
            warning_jobs (int): Number of jobs completed with warnings.
        """
        if self.preview_mode:
            self.view.set_status_icon(
                ui_res_lib.Icon.ui_sleep,
                "Preferences preview — no batch is running.",
                "Tracker status: Preferences preview",
            )
            self.compact_view.set_status_icon(
                ui_res_lib.Icon.ui_sleep,
                "Preferences preview — no batch is running.",
                "Tracker status: Preferences preview",
            )
            return
        state = self.session.health_state
        warning_status = (
            (
                ui_res_lib.Icon.validator_warning,
                f"Completed with warnings — {warning_jobs} job(s), {warnings} reported warning(s).",
                "Tracker status: Completed with warnings",
            )
            if self.session.finished
            else (
                ui_res_lib.Icon.ui_yellow_circle,
                f"Running with warnings — {warnings} reported warning(s).",
                "Tracker status: Running with warnings",
            )
        )
        error_status = (
            (
                ui_res_lib.Icon.validator_fail_hard,
                f"Failed — {failed} failed job(s), {errors} error(s).",
                "Tracker status: Failed",
            )
            if self.session.finished
            else (
                ui_res_lib.Icon.ui_red_circle,
                f"Running with errors — {failed} failed job(s), {errors} error(s).",
                "Tracker status: Running with errors",
            )
        )
        aborted_status = (
            (
                ui_res_lib.Icon.validator_fail_soft,
                "Aborted by the user.",
                "Tracker status: Aborted",
            )
            if self.session.finished
            else (
                ui_res_lib.Icon.ui_red_circle,
                "Aborting — worker processes are being stopped.",
                "Tracker status: Aborting",
            )
        )
        status_data = {
            tracker_constants.HealthState.STARTING: (
                ui_res_lib.Icon.ui_sleep,
                "Starting — preparing the worker queue.",
                "Tracker status: Starting",
            ),
            tracker_constants.HealthState.RUNNING: (
                ui_res_lib.Icon.ui_green_circle,
                "Running — batch processing is active.",
                "Tracker status: Running",
            ),
            tracker_constants.HealthState.COMPLETED: (
                ui_res_lib.Icon.validator_pass,
                "Completed successfully.",
                "Tracker status: Completed successfully",
            ),
            tracker_constants.HealthState.WARNING: warning_status,
            tracker_constants.HealthState.ERROR: error_status,
            tracker_constants.HealthState.ABORTED: aborted_status,
        }
        icon_path, tooltip, accessible_name = status_data[state]
        spinner_colors = {
            tracker_constants.HealthState.RUNNING: None,
            tracker_constants.HealthState.WARNING: tracker_spinner.SPINNER_WARNING_COLOR,
            tracker_constants.HealthState.ERROR: tracker_spinner.SPINNER_ERROR_COLOR,
        }
        if not self.session.finished and state in spinner_colors:
            self.view.set_status_spinning(tooltip, accessible_name, color=spinner_colors[state])
            self.compact_view.set_status_spinning(tooltip, accessible_name, color=spinner_colors[state])
            return
        self.view.set_status_icon(icon_path, tooltip, accessible_name)
        self.compact_view.set_status_icon(icon_path, tooltip, accessible_name)

    @staticmethod
    def _build_summary_html(items):
        """Builds a Clip Tracker-style two-tone summary string.

        Args:
            items (list): Label, value, and color-role tuples.

        Returns:
            str: Rich-text summary.
        """
        colors = {"value": "#e0e0e0", "error": "#e78787", "warning": "#e4bf67"}
        fragments = []
        for label, value, color_role in items:
            value_text = html.escape(str(value))
            value_color = colors.get(color_role, colors["value"])
            fragments.append(
                f'<span style="color:#999999;">{html.escape(str(label))}:</span> '
                f'<span style="color:{value_color}; font-weight:600;">{value_text}</span>'
            )
        return '&nbsp;&nbsp;<span style="color:#666666;">|</span>&nbsp;&nbsp;'.join(fragments)

    def refresh_time_values(self):
        """Refreshes elapsed time cells while work is active."""
        if not self.session.finished:
            self.source_model.notify_all_changed()
            self._update_summary()

    def refresh_system_stats(self):
        """Refreshes CPU and memory information."""
        values = self.system_stats.sample()
        cpu_value = values.get("cpu_percent")
        used_memory = values.get("memory_used")
        total_memory = values.get("memory_total")
        cpu_text = "-" if cpu_value is None else f"{cpu_value:.0f}%"
        memory_text = "-"
        if used_memory is not None and total_memory:
            gigabyte = 1024.0 ** 3
            memory_text = f"{used_memory / gigabyte:.1f}/{total_memory / gigabyte:.1f} GB"
        self.cpu_text = cpu_text
        self.memory_text = memory_text
        self.cpu_percent = cpu_value
        self.memory_percent = (
            used_memory / total_memory * 100.0
            if used_memory is not None and total_memory
            else None
        )
        self._update_summary()

    @staticmethod
    def _usage_color_role(percentage):
        """Maps resource utilization to a summary color role.

        Args:
            percentage (float or None): Resource usage percentage.

        Returns:
            str: Summary color role.
        """
        if percentage is not None and percentage > 90:
            return "error"
        if percentage is not None and percentage > 80:
            return "warning"
        return "value"

    def toggle_project_log(self, checked):
        """Shows or hides the main project log.

        Args:
            checked (bool): Whether the project log should be visible.
        """
        if checked:
            self.show_project_log()
            return
        if self.showing_project_log:
            self.showing_project_log = False
            self.view.show_logs_button.setChecked(False)

    def toggle_logs_visible(self, visible):
        """Synchronizes general log visibility with the project-log toggle.

        Args:
            visible (bool): Requested log-panel visibility.
        """
        self.view.set_logs_visible(visible)
        if visible or not self.showing_project_log:
            return
        self.showing_project_log = False
        self.view.project_logs_button.blockSignals(True)
        self.view.project_logs_button.setChecked(False)
        self.view.project_logs_button.blockSignals(False)

    def show_project_log(self):
        """Populates and shows the main project log tab."""
        self.showing_project_log = True
        self.view.show_logs_button.setChecked(True)
        self.view.set_logs_visible(True)
        self.selected_object = None
        self.view.log_tabs.clear()
        self.log_widgets = {}
        self.log_offsets = {}
        project_log_path = self.session.project_log_path
        if not project_log_path:
            text_edit = self._create_log_widget()
            text_edit.setPlainText("The current session does not have a main project log.")
            self.view.log_tabs.addTab(text_edit, "Project Log")
            return
        text_edit = self._create_log_widget()
        text_edit.setToolTip(project_log_path)
        self.log_widgets[project_log_path] = text_edit
        self.view.log_tabs.addTab(text_edit, "Project Log")
        self.refresh_logs()

    def open_project_folder(self):
        """Opens the resolved project folder in the system file browser."""
        project_path = os.path.normpath(self.session.project_path or "")
        if project_path and os.path.isdir(project_path):
            utils_system.open_file_dir(project_path)
            return
        ui_qt.QtWidgets.QMessageBox.warning(
            self.view,
            "Project Folder Unavailable",
            f"The project folder could not be found:\n{project_path or 'No project folder is configured.'}",
        )

    def _update_open_project_action(self):
        """Checks the saved project and launch snapshot independently."""
        source = self.session.source_project_file or ""
        snapshot = getattr(self.scheduler.options, "project_file", "") or ""
        self.view.open_batch_processor_action.setEnabled(os.path.isfile(source))
        self.view.open_batch_processor_action.setToolTip(
            f"Open the current project on disk.\n{source}"
            if self.view.open_batch_processor_action.isEnabled()
            else "The saved project is unavailable."
        )
        self.view.recover_project_action.setEnabled(os.path.isfile(snapshot))
        self.view.recover_project_action.setToolTip(
            "Open an in-memory copy of the project as it was when this tracker started."
            if self.view.recover_project_action.isEnabled()
            else "The launch snapshot is unavailable."
        )

    def open_batch_processor(self):
        """Opens the current saved project in an independent Batch Processor."""
        self._launch_editor(self.session.source_project_file)

    def recover_project(self):
        """Opens the immutable snapshot used by the workers."""
        self._launch_editor(getattr(self.scheduler.options, "project_file", ""), recover_snapshot=True)

    def _launch_editor(self, project_file, recover_snapshot=False):
        """Launches the standalone editor with the selected project.

        Args:
            project_file (str): Saved project or tracker snapshot path.
            recover_snapshot (bool): Open a detached copy of the launch snapshot.
        """
        if not project_file or not os.path.isfile(project_file):
            self._update_open_project_action()
            return
        project_file = os.path.abspath(project_file)
        mayapy_path = getattr(self.scheduler.options, "mayapy", "")
        launcher_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tracker_batch_processor_launcher.py")
        command = [mayapy_path, launcher_path, "--project-file", project_file]
        if recover_snapshot:
            command.append("--recover-snapshot")
        environment = dict(os.environ)
        environment["PYTHONIOENCODING"] = "utf-8"
        creation_flags = 0
        popen_kwargs = {}
        if sys.platform == "win32":
            creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        else:
            popen_kwargs["start_new_session"] = True
        try:
            subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                shell=False,
                env=environment,
                creationflags=creation_flags,
                **popen_kwargs,
            )
        except (OSError, ValueError) as exception:
            ui_qt.QtWidgets.QMessageBox.warning(
                self.view,
                "Unable to Open Batch Processor",
                f"The standalone Batch Processor could not be launched:\n\n{exception}",
            )

    def apply_filters(self, *args):
        """Applies toolbar filters to the tracker proxy.

        Args:
            *args: Optional Qt signal values.
        """
        self.proxy_model.set_tracker_filters(
            search_text=self.view.search_field.text(),
            hide_completed=self.view.hide_completed_action.isChecked(),
            failed_only=self.view.failed_only_action.isChecked(),
            warnings_only=self.view.warnings_only_action.isChecked(),
        )

    def toggle_hide_completed(self, checked):
        """Applies the completed-row filter to the current tracker window.

        Args:
            checked (bool): Whether completed rows should be hidden.
        """
        self.apply_filters()

    def toggle_failed_filter(self, checked):
        """Activates the failed-only filter and clears warning-only.

        Args:
            checked (bool): Requested failed-only state.
        """
        if checked:
            self.view.warnings_only_action.blockSignals(True)
            self.view.warnings_only_action.setChecked(False)
            self.view.warnings_only_action.blockSignals(False)
        self.apply_filters()

    def toggle_warnings_filter(self, checked):
        """Activates the warning-only filter and clears failed-only.

        Args:
            checked (bool): Requested warning-only state.
        """
        if checked:
            self.view.failed_only_action.blockSignals(True)
            self.view.failed_only_action.setChecked(False)
            self.view.failed_only_action.blockSignals(False)
        self.apply_filters()

    def reset_filters(self):
        """Clears search and status filtering in one update."""
        widgets = [
            self.view.search_field,
            self.view.hide_completed_action,
            self.view.failed_only_action,
            self.view.warnings_only_action,
        ]
        for widget in widgets:
            widget.blockSignals(True)
        self.view.search_field.clear()
        self.view.hide_completed_action.setChecked(False)
        self.view.failed_only_action.setChecked(False)
        self.view.warnings_only_action.setChecked(False)
        for widget in widgets:
            widget.blockSignals(False)
        self.apply_filters()

    def save_bool_preference(self, key, enabled):
        """Persists one tracker preference so later trackers use it.

        Args:
            key (str): Preference key.
            enabled (bool): Preference value.
        """
        self.prefs.load()
        self.prefs.set_bool(key, bool(enabled))
        self.prefs.save()

    def _update_sort_indicator(self, section, order=None):
        """Hides the sort arrow on the "#" column, where it renders as a stray accent.

        Args:
            section (int): Sorted header section.
            order (Qt.SortOrder, optional): Sort order.
        """
        self.view.tree.header().setSortIndicatorShown(section != 0)

    def _on_auto_close_toggled(self, enabled):
        """Starts or cancels the countdown when the auto-close preference changes.

        Args:
            enabled (bool): New preference state.
        """
        if not enabled:
            self._cancel_auto_close()
        elif self.session.finished and self._finished_without_errors():
            self._start_auto_close()

    def _finished_without_errors(self):
        """Checks whether the finished batch has neither errors nor an abort.

        Returns:
            bool: True for completed or completed-with-warnings batches.
        """
        health_state = tracker_constants.HealthState
        return self.session.health_state in (health_state.COMPLETED, health_state.WARNING)

    def _close_after_sound(self):
        """Closes the window, leaving time for an enabled completion sound to finish."""
        if self.view.play_sound_action.isChecked():
            ui_qt.QtCore.QTimer.singleShot(tracker_constants.SOUND_TAIL_MS, self.view.close)
            return
        self.view.close()

    def _start_auto_close(self):
        """Starts the visible countdown that closes the window."""
        self.auto_close_remaining = tracker_constants.AUTO_CLOSE_SECONDS
        self._show_auto_close_message()
        qt_utils.pulse_status_bar(self.view.statusBar(), status=qt_utils.StatusLine.SUCCESS)
        self.auto_close_timer.start()

    def _cancel_auto_close(self):
        """Stops a running countdown and clears its message."""
        if self.auto_close_timer.isActive():
            self.auto_close_timer.stop()
            self.view.statusBar().clearMessage()

    def _show_auto_close_message(self):
        """Displays the remaining countdown in the status bar."""
        self.view.statusBar().showMessage(
            f"Batch completed without errors. Closing in {self.auto_close_remaining}s "
            "(turn off Preferences > Auto-Close to cancel)."
        )

    def _tick_auto_close(self):
        """Advances the countdown and closes the window at zero."""
        self.auto_close_remaining -= 1
        if self.auto_close_remaining <= 0:
            self.auto_close_timer.stop()
            self.view.close()
            return
        self._show_auto_close_message()

    def toggle_skip_warnings(self, enabled):
        """Updates whether skipped work produces warning results.

        Args:
            enabled (bool): Whether skips should be represented as warnings.
        """
        self.session.set_flag_skips_as_warnings(enabled)
        self.prefs.load()
        self.prefs.set_bool(
            tracker_constants.PREFS_KEY_FLAG_SKIPS_AS_WARNINGS,
            bool(enabled),
        )
        self.prefs.save()
        self.refresh()

    def show_tree_context_menu(self, position):
        """Shows file actions for the job under the cursor.

        Args:
            position (QPoint): Viewport-local context-menu position.
        """
        proxy_index = self.view.tree.indexAt(position)
        if not proxy_index.isValid():
            return
        source_index = self.proxy_model.mapToSource(proxy_index)
        item = source_index.data(tracker_tree_model.OBJECT_ROLE)
        job = item.parent_job if isinstance(item, tracker_model.TrackerTask) else item
        if (
            not isinstance(job, tracker_model.TrackerJob)
            or job.is_finalization
            or getattr(job, "is_segment_preview", False)
        ):
            return
        menu = ui_qt.QtWidgets.QMenu(self.view.tree)
        copy_name_action = menu.addAction(
            ui_qt.QtGui.QIcon(ui_res_lib.Icon.rigger_action_copy_grayscale),
            "Copy File Name",
        )
        copy_path_action = menu.addAction(
            ui_qt.QtGui.QIcon(ui_res_lib.Icon.rigger_action_copy_grayscale),
            "Copy Full Path",
        )
        open_source_folder_action = menu.addAction(
            ui_qt.QtGui.QIcon(ui_res_lib.Icon.util_open_dir),
            "Open Source Folder",
        )
        source_directory = os.path.dirname(os.path.normpath(job.source_file or ""))
        open_source_folder_action.setEnabled(bool(source_directory and os.path.isdir(source_directory)))
        menu.addSeparator()
        open_log_action = menu.addAction(
            ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_templates),
            "Open Job Log",
        )
        open_log_action.setEnabled(bool(job.log_path and os.path.isfile(job.log_path)))
        open_log_folder_action = menu.addAction(
            ui_qt.QtGui.QIcon(ui_res_lib.Icon.util_open_dir),
            "Open Log Folder",
        )
        log_directory = self.scheduler.get_logs_dir()
        open_log_folder_action.setEnabled(os.path.isdir(log_directory))
        menu.addSeparator()
        restart_action = menu.addAction(
            ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_reset),
            "Restart Job",
        )
        restart_action.setEnabled(self.scheduler.can_request_restart_job(job))
        if self.scheduler.can_cancel_job(job):
            restart_action.setToolTip("Cancel the active job and queue it to run again.")
        else:
            restart_action.setToolTip("Queue this job to run again.")
        cancel_action = menu.addAction(
            ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_delete),
            "Cancel Job",
        )
        cancel_action.setEnabled(self.scheduler.can_cancel_job(job))
        self.tree_context_menu = menu
        selected_action = menu.exec_(self.view.tree.viewport().mapToGlobal(position))
        if selected_action == copy_name_action:
            ui_qt.QtWidgets.QApplication.clipboard().setText(job.name)
        elif selected_action == copy_path_action:
            ui_qt.QtWidgets.QApplication.clipboard().setText(os.path.normpath(job.source_file))
        elif selected_action == open_source_folder_action:
            utils_system.open_file_dir(source_directory)
        elif selected_action == open_log_action:
            log_url = ui_qt.QtCore.QUrl.fromLocalFile(os.path.normpath(job.log_path))
            ui_qt.QtGui.QDesktopServices.openUrl(log_url)
        elif selected_action == open_log_folder_action:
            utils_system.open_file_dir(log_directory)
        elif selected_action == restart_action:
            self.restart_job(job)
        elif selected_action == cancel_action:
            self.cancel_job(job)

    def restart_job(self, job):
        """Confirms and queues one job for another execution.

        A terminal job is queued immediately. An active (queued or running) job
        is canceled first and then restarted once its worker stops, so the user
        no longer has to cancel it manually before restarting.

        Args:
            job (TrackerJob): Regular tracker job to restart.
        """
        if not self.scheduler.can_request_restart_job(job):
            return
        active = not self.scheduler.can_restart_job(job)
        if not self.view.confirm_restart_job(job.name, active=active):
            return
        if not self.scheduler.request_restart_job(job):
            return
        self.close_after_abort = False
        self._cancel_auto_close()
        self.view.set_abort_enabled(True)
        self.scheduler_timer.start()
        self.log_timer.start()
        self.refresh()
        self.rebuild_log_tabs()

    def restart_all_failed_jobs(self):
        """Confirms and queues every failed regular job for another execution."""
        self._restart_all_jobs_with_status(tracker_constants.Status.FAILED, "failed")

    def restart_all_canceled_jobs(self):
        """Confirms and queues every canceled regular job for another execution."""
        self._restart_all_jobs_with_status(tracker_constants.Status.CANCELED, "canceled")

    def _restart_all_jobs_with_status(self, status, status_label):
        """Confirms and queues every regular job in a status for another run.

        Mirrors selecting "Restart Job" for each matching job, but asks for a
        single confirmation and starts the scheduler once for the whole batch.

        Args:
            status (str): Terminal status value used to select jobs to restart.
            status_label (str): Lowercase word shown to the user for the status.
        """
        matching_jobs = [
            job
            for job in self.session.regular_jobs
            if job.status == status and self.scheduler.can_restart_job(job)
        ]
        if not matching_jobs:
            self.view.statusBar().showMessage(f"No {status_label} jobs available to restart.", 5000)
            return
        if not self.view.confirm_restart_jobs(len(matching_jobs), status_label):
            return
        restarted_jobs = self.scheduler.restart_jobs(matching_jobs)
        if not restarted_jobs:
            return
        self.close_after_abort = False
        self._cancel_auto_close()
        self.view.set_abort_enabled(True)
        self.scheduler_timer.start()
        self.log_timer.start()
        self.refresh()
        self.rebuild_log_tabs()

    def cancel_job(self, job):
        """Confirms and cancels one queued or running regular job.

        Args:
            job (TrackerJob): Regular tracker job to cancel.
        """
        if not self.scheduler.can_cancel_job(job):
            return
        if not self.view.confirm_cancel_job(job.name):
            return
        if not self.scheduler.cancel_job(job):
            return
        self.refresh()
        self.rebuild_log_tabs()

    def on_header_clicked(self, section):
        """Restores original order when the number header is clicked.

        Args:
            section (int): Clicked header section.
        """
        if section == 0:
            self.view.tree.sortByColumn(0, ui_qt.QtCore.Qt.AscendingOrder)

    def on_selection_changed(self, selected, deselected):
        """Updates log tabs for the selected job or task.

        Args:
            selected (QItemSelection): Selected indexes.
            deselected (QItemSelection): Deselected indexes.
        """
        indexes = self.view.tree.selectionModel().selectedRows(0)
        if self.showing_project_log:
            self.showing_project_log = False
            self.view.project_logs_button.blockSignals(True)
            self.view.project_logs_button.setChecked(False)
            self.view.project_logs_button.blockSignals(False)
        self.selected_object = None
        if indexes:
            source_index = self.proxy_model.mapToSource(indexes[0])
            self.selected_object = source_index.data(tracker_tree_model.OBJECT_ROLE)
        self.rebuild_log_tabs()

    def rebuild_log_tabs(self):
        """Rebuilds log tabs for the current selection."""
        self.view.log_tabs.clear()
        self.log_widgets = {}
        self.log_offsets = {}
        paths = []
        messages = []
        item = self.selected_object
        if getattr(item, "is_project_row", False):
            paths.append(self.session.project_log_path)
        elif isinstance(item, tracker_model.TrackerJob):
            paths.extend([item.log_path, item.timing_log_path])
            for task in item.tasks:
                paths.extend(task.log_paths)
                messages.extend([(task.name, level, message) for level, message in task.messages])
        elif isinstance(item, tracker_model.TrackerTask):
            paths.extend([item.parent_job.log_path, item.parent_job.timing_log_path])
            paths.extend(item.log_paths)
            messages.extend([(item.name, level, message) for level, message in item.messages])
        paths = list(dict.fromkeys([path for path in paths if path]))
        if messages:
            summary_widget = self._create_log_widget()
            summary_widget.setPlainText(
                "\n".join([f"[{level}] ({task_name}) {message}" for task_name, level, message in messages])
            )
            self.view.log_tabs.addTab(summary_widget, "Issues")
        if not paths and not messages:
            text_edit = self._create_log_widget()
            text_edit.setPlainText("No log files are available for the current selection.")
            self.view.log_tabs.addTab(text_edit, "Logs")
            return
        for path in paths:
            text_edit = self._create_log_widget()
            text_edit.setToolTip(path)
            self.log_widgets[path] = text_edit
            self.view.log_tabs.addTab(text_edit, os.path.basename(path))
        self.refresh_logs()

    def refresh_logs(self):
        """Appends new log output without disturbing selection or scrolling."""
        if not self.view.log_tabs.isVisible():
            return
        for path, text_edit in self.log_widgets.items():
            if not os.path.isfile(path):
                if path not in self.log_offsets:
                    text_edit.setPlainText(f"Waiting for log file:\n{path}")
                    self.log_offsets[path] = None
                continue
            try:
                file_size = os.path.getsize(path)
            except OSError:
                continue
            offset = self.log_offsets.get(path)
            if offset is None or file_size < offset:
                text_edit.setPlainText(self._read_log_tail(path))
                self.log_offsets[path] = file_size
                text_edit.verticalScrollBar().setValue(text_edit.verticalScrollBar().maximum())
                continue
            if file_size == offset:
                continue
            try:
                with open(path, "rb") as log_file:
                    log_file.seek(offset)
                    new_text = log_file.read().decode("utf-8", errors="replace")
            except OSError:
                continue
            self.log_offsets[path] = file_size
            if not new_text:
                continue
            scroll_bar = text_edit.verticalScrollBar()
            was_at_bottom = scroll_bar.value() >= scroll_bar.maximum() - 4
            scroll_value = scroll_bar.value()
            selection_cursor = text_edit.textCursor()
            cursor_anchor = selection_cursor.anchor()
            cursor_position = selection_cursor.position()
            cursor = ui_qt.QtGui.QTextCursor(text_edit.document())
            cursor.movePosition(self._text_cursor_end())
            cursor.insertText(new_text)
            restored_cursor = ui_qt.QtGui.QTextCursor(text_edit.document())
            restored_cursor.setPosition(cursor_anchor)
            restored_cursor.setPosition(cursor_position, self._text_cursor_keep_anchor())
            text_edit.setTextCursor(restored_cursor)
            if was_at_bottom:
                scroll_bar.setValue(scroll_bar.maximum())
            else:
                scroll_bar.setValue(scroll_value)

    def request_abort(self):
        """Confirms and requests termination of the active batch."""
        if self.session.finished or not self.view.confirm_abort():
            return
        self.view.set_abort_enabled(False)
        self.scheduler.abort()

    def request_close(self):
        """Handles attempts to close the active tracker.

        Returns:
            bool: True when the window may close.
        """
        if self.session.finished or self.preview_mode:
            return True
        decision = self.view.confirm_close_active()
        if decision != "abort":
            return False
        self.close_after_abort = True
        self.scheduler.abort()
        return False

    def on_finished(self):
        """Stops scheduling timers and leaves the completed tracker open."""
        self.scheduler_timer.stop()
        self.view.set_abort_enabled(False)
        self.refresh()
        self.log_timer.stop()
        if self.close_after_abort:
            self.view.close()
            return
        self.window_manager.notify(
            "Batch Processor Tracker",
            f"{self.session.project_name}: batch finished ({self.session.health_state}).",
        )
        if self.view.play_sound_action.isChecked():
            tracker_sounds.play_health_state_sound(self.session.health_state)
        if getattr(self.scheduler.options, "result_file", ""):
            from gt.tools.batch_processor import batch_processor_projects as projects

            result = projects.read_json(self.scheduler.options.result_file)
            policy = getattr(self.scheduler.options, "window_policy", "Keep Open")
            if policy == "Close When Finished" or (
                    policy == "Close On Success" and result.get("outcome") in projects.SUCCESS_OUTCOMES):
                self._close_after_sound()
                return
        if self.view.auto_close_action.isChecked() and self._finished_without_errors():
            self._start_auto_close()

    @staticmethod
    def _create_log_widget():
        """Creates a read-only monospaced log viewer.

        Returns:
            QPlainTextEdit: Log viewer.
        """
        text_edit = ui_qt.QtWidgets.QPlainTextEdit()
        text_edit.setReadOnly(True)
        text_edit.setLineWrapMode(ui_qt.QtWidgets.QPlainTextEdit.NoWrap)
        text_edit.setMaximumBlockCount(10000)
        font = ui_qt.QtGui.QFontDatabase.systemFont(ui_qt.QtGui.QFontDatabase.FixedFont)
        text_edit.setFont(font)
        return text_edit

    @staticmethod
    def _text_cursor_end():
        """Gets the binding-compatible QTextCursor end operation.

        Returns:
            QTextCursor.MoveOperation: Cursor operation for the document end.
        """
        if ui_qt.IS_PYSIDE6:
            return ui_qt.QtGui.QTextCursor.MoveOperation.End
        return ui_qt.QtGui.QTextCursor.End

    @staticmethod
    def _text_cursor_keep_anchor():
        """Gets the binding-compatible QTextCursor keep-anchor mode.

        Returns:
            QTextCursor.MoveMode: Cursor mode that preserves the selection anchor.
        """
        if ui_qt.IS_PYSIDE6:
            return ui_qt.QtGui.QTextCursor.MoveMode.KeepAnchor
        return ui_qt.QtGui.QTextCursor.KeepAnchor

    @classmethod
    def _read_log_tail(cls, path):
        """Reads a bounded UTF-8 tail from a log file.

        Args:
            path (str): Log path.

        Returns:
            str: Log text or a helpful placeholder.
        """
        if not path or not os.path.isfile(path):
            return f"Waiting for log file:\n{path}"
        try:
            with open(path, "rb") as log_file:
                log_file.seek(0, os.SEEK_END)
                file_size = log_file.tell()
                log_file.seek(max(0, file_size - cls.MAX_LOG_CHARACTERS))
                data = log_file.read()
            prefix = "... earlier log content omitted ...\n" if file_size > cls.MAX_LOG_CHARACTERS else ""
            return prefix + data.decode("utf-8", errors="replace")
        except OSError as exception:
            return f"Unable to read log file:\n{path}\n\n{exception}"
