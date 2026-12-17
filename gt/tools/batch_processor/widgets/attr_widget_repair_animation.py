"""
Batch Processor Repair Animation Task Widget

Builds on the Validate Animation widget (scene load, skeleton, frame range, nodes, checks, and
score attribute) and adds the issue source, file scope, per-check repairs, acceptance rules, and
repair reports.
"""

from gt.tools.batch_processor.widgets.attr_widget_validation import AttrWidgetValidationTaskBase
from gt.tools.batch_processor.widgets.attr_widget_validation import LABEL_WIDTH
from gt.tools.batch_processor.widgets.attr_widget_validation import ROW_COLUMNS
from gt.tools.batch_processor.widgets.attr_widget_validation_animation import AttrWidgetAnimationValidationTask
from gt.tools.batch_processor.widgets.attr_widget_validation_animation import JSON_FILE_FILTER
from gt.tools.batch_processor.widgets.repair_animation_params_dialog import RepairParamsDialog
from gt.tools.batch_processor.widgets.table_column_sizer import TableColumnSizer
from gt.tools.batch_processor.widgets.table_height_handle import TableHeightHandle
from gt.tools.batch_processor.tasks import task_repair_animation as task_module
from gt.tools.anim_evaluator.anim_evaluator_widgets import DISABLED_STYLESHEET
from gt.core.motion_eval.repairs import policy as policy_module
from gt.core.motion_eval.repairs import profiles as profiles_module
from gt.core.motion_eval import presets
import gt.ui.resource_library as ui_res_lib
import gt.ui.qt_import as ui_qt
from functools import partial
import traceback
import copy

COLUMN_ENABLED = 0
COLUMN_REPAIR = 1
COLUMN_LIMIT = 2
COLUMN_PARAMS = 3
OUTPUT_EXTENSION_LABELS = {
    task_module.OUTPUT_EXTENSION_SAME: "Same As Input",
    ".ma": "Maya ASCII (.ma)",
    ".mb": "Maya Binary (.mb)",
    ".fbx": "FBX (.fbx)",
}
ISSUE_SOURCE_LABELS = {
    task_module.ISSUE_SOURCE_EVALUATE: "Evaluate In Task",
    task_module.ISSUE_SOURCE_REPORT: "Validate Animation Report",
}
MISSING_ENTRY_LABELS = {
    task_module.MISSING_ENTRY_SKIP: "Not In Report: Skip",
    task_module.MISSING_ENTRY_EVALUATE: "Not In Report: Evaluate",
}
STRATEGY_LABELS = {
    policy_module.STRATEGY_ONE_AT_A_TIME: "One Check At A Time",
    policy_module.STRATEGY_STAGED: "Staged",
    policy_module.STRATEGY_ALL_AT_ONCE: "All At Once",
}
UNPATCHED_LABELS = {
    task_module.UNPATCHED_COPY: "Copy Original To Output",
    task_module.UNPATCHED_PASS: "Pass Incoming File On",
    task_module.UNPATCHED_STOP: "Stop File (Filtered)",
}
ISSUE_SOURCE_TOOLTIP = (
    "Where the issues to repair come from:\n"
    "Evaluate In Task: every file is scored here with this task's skeleton and checks.\n"
    "Validate Animation Report: read a report written by a Validate Animation task\n"
    "(batch_report.json, <file>_report.json, or a folder of reports). Files outside the score\n"
    "limits are skipped without being loaded. Use the same skeleton and checks as that task\n"
    "so the scores match."
)
SCOPE_TOOLTIP = (
    "Which files are repaired. Files left out are not patched (see Not Patched in Acceptance).\n"
    "Skip high scores so good files are never touched; skip very low scores when those takes\n"
    "should be regenerated instead."
)
REPAIRS_TOOLTIP = (
    "Repairs allowed per check. Only checks with a failed or warning result are repaired.\n"
    "Repair: Auto tries the check's repairs in the recommended order; or pick one.\n"
    "Below: repair only while the check scores below this value (100 = always).\n"
    "Params: override fix parameters for this check."
)
FALLBACKS_TOOLTIP = (
    "Fallback profiles run more repair rounds while the file is still below the target score.\n"
    "Each round starts from the result of the rounds before it and keeps only what raises the\n"
    "score, so a round that does not help leaves the file as it was.\n"
    "Thorough: every repair of a check, more passes, smaller gains kept.\n"
    "Staged: repairs stage by stage, for repairs that only help together (feet with hips).\n"
    "Gentle: one repair per check with a strict check-drop guard.\n"
    "Alternate: start again from the original file with each check's second repair first; kept\n"
    "only when it beats the best result.\n"
    "Needs Revalidate."
)
CLEANUP_TOOLTIP = (
    "Glitch Cleanup runs after the repairs on every file, even files that passed or were skipped\n"
    "by Skip Above (not files below Skip Below). It finds frames where a joint jumps off its own\n"
    "motion and comes back (hand shakes, leftovers of repaired pops) that the checks do not flag,\n"
    "and rebuilds them with a smooth curve from the clean frames around them.\n"
    "A body part is kept only when the score does not drop by more than 1 point and no check\n"
    "drops more than the Check Drop guard.\n"
    "Default: glitches of 15+ degrees, regions up to 1 second.\n"
    "Strong: glitches of 10+ degrees, bigger regions up to 2 seconds (can soften sharp real impacts),\n"
    "then a Noise Filter (8 Hz low-pass) removes the fine shake that adds up into flickering hands/feet.\n"
    "Max: as Strong with a 6 Hz filter (smoothest; softens fast motion and snappy gestures more).\n"
)
CLEANUP_LABELS = {"default": "Default", "strong": "Strong", "max": "Max"}
JOINT_TOOLTIP = (
    "Repair short, extreme rotations between reliable poses. Runs independently of Glitch Cleanup.\n"
    "Uses each clip's usual joint orientations. Long holds and ambiguous boundaries are left for review."
)
ACCEPTANCE_TOOLTIP = (
    "When a patched file is kept. With Revalidate on, each repair is scored and undone when it\n"
    "does not help, and the whole file must beat its original score; otherwise nothing is saved\n"
    "for it and the file is handled as Not Patched."
)
REPORTS_TOOLTIP = (
    "Repair reports: what was tried, kept, and rejected for every file, with scores before and after.\n"
    "The Patch Manifest stores the kept repair steps, so they can be audited or applied again\n"
    "(motion_eval.repairs.apply). Path templates such as {project-dir} are supported."
)


class AttrWidgetRepairAnimationTask(AttrWidgetAnimationValidationTask):
    """Attribute widget for the Repair Animation task."""

    auto_skeleton_key = task_module.SKELETON_AUTO

    def __init__(self, parent=None, task=None, project=None, refresh_parent_func=None, *args, **kwargs):
        """Initializes the widget.

        Args:
            parent (QWidget, optional): Parent widget.
            task (TaskRepairAnimation, optional): Task model.
            project (BatchProcessorModel, optional): Project model.
            refresh_parent_func (callable, optional): Refresh callback.
            *args: Additional positional arguments.
            **kwargs: Additional keyword arguments.
        """
        AttrWidgetValidationTaskBase.__init__(
            self,
            parent=parent,
            task=task,
            project=project,
            refresh_parent_func=refresh_parent_func,
            *args,
            **kwargs
        )
        self.setStyleSheet(self.styleSheet() + DISABLED_STYLESHEET)
        self.skeleton_path_widget = None
        self.checks_summary_label = None
        self.preset_path_widget = None
        self.preset_editor = None
        self.preset_editor_widget = None
        self.custom_range_widgets = []
        self.scope_widgets = []
        self.node_list_widget = None
        self.score_option_widgets = []
        self.report_attribute_field = None
        self.graph_option_widgets = []
        self.filter_field_widgets = []
        self.report_source_widgets = []
        self.score_limit_widgets = {}
        self.strategy_widgets = []
        self.revalidate_widgets = []
        self.drop_guard_spin = None
        self.fallback_widgets = []
        self.time_limit_spin = None
        self.cleanup_combo = None
        self.repairs_table = None
        self.repairs_column_sizer = None
        self.check_row_widgets = {}
        self.add_common_task_settings()
        self.add_preferences_section()
        self.add_issue_source_section()
        self.add_filters_section()
        self.add_repairs_section()
        self.add_acceptance_section()
        self.add_checks_section()
        self.add_reports_section()
        self.add_score_section()
        self.add_actions_section()
        self.sync_preset_mode()
        self.refresh_visibility()
        self.content_layout.addStretch()

    # ------------------------------------------------ Helpers ------------------------------------------------
    def add_spin_cell(self, layout, key, tooltip, minimum=0, maximum=100, prefix="", span=1):
        """Adds a spin box cell bound to a numeric task setting.

        Args:
            layout (QHBoxLayout): Row layout.
            key (str): Task setting key.
            tooltip (str): Tooltip.
            minimum (int, optional): Lowest value.
            maximum (int, optional): Highest value.
            prefix (str, optional): Text shown before the value.
            span (int, optional): Grid columns.

        Returns:
            QSpinBox: Created spin box.
        """
        cell = self.add_row_cell(layout, span=span)
        spin = ui_qt.QtWidgets.QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(int(self.task.settings.get(key) or 0))
        spin.setPrefix(prefix)
        spin.setToolTip(tooltip)
        spin.valueChanged.connect(partial(self.set_task_setting, key=key))
        cell.addWidget(spin, 1)
        return spin

    def add_refreshing_checkbox(self, layout, label_text, key, tooltip, default_value):
        """Adds a checkbox that refreshes the enabled controls when toggled.

        Args:
            layout (QHBoxLayout): Row layout.
            label_text (str): Checkbox text.
            key (str): Task setting key.
            tooltip (str): Tooltip.
            default_value (bool): Value used when the setting is missing.

        Returns:
            QCheckBox: Created checkbox.
        """
        checkbox = self.add_option_checkbox(layout, label_text, key, tooltip, default_value)
        checkbox.stateChanged.connect(lambda *args: self.refresh_visibility())
        return checkbox

    def add_refreshing_combo(self, layout, labels, key, tooltip, span=1):
        """Adds a value combo that refreshes the enabled controls when changed.

        Args:
            layout (QHBoxLayout): Row layout.
            labels (dict): Value to label mapping.
            key (str): Task setting key.
            tooltip (str): Tooltip.
            span (int, optional): Grid columns.

        Returns:
            QComboBox: Created combo box.
        """
        combo = self.add_value_combo_cell(layout, labels, key, tooltip, span=span)
        combo.currentIndexChanged.connect(lambda *args: self.refresh_visibility())
        return combo

    # ------------------------------------------------ Preferences ------------------------------------------------
    def add_preferences_section(self):
        """Adds scene, output, skeleton, node scope, and frame range options."""
        section = self.add_collapsible_section(
            label_text="Repair Preferences",
            collapsed=bool(self.task.settings.get("preferences_collapsed", False)),
            state_setter=partial(self.set_task_setting, key="preferences_collapsed"),
            tooltip="Scene loading, output format, skeleton, nodes, and frame range.",
        )
        layout = section.get("content_layout")
        self.add_scene_row(layout)
        self.add_output_row(layout)
        self.add_skeleton_rows(layout)
        self.add_scope_rows(layout)
        self.add_range_row(layout)
        self.add_ignore_rows(layout)

    def add_output_row(self, parent_layout):
        """Adds the patched file format, dry run, and source protection options.

        Args:
            parent_layout (QLayout): Layout receiving the row.
        """
        layout = self.add_labeled_layout(
            "Output", tooltip="How patched files are written (Modify in Task Input/Output writes over the "
                              "incoming file).", parent_layout=parent_layout,
        )
        self.add_value_combo_cell(
            layout, OUTPUT_EXTENSION_LABELS, "output_extension",
            "Format of patched files. Same As Input keeps .ma, .mb, and .fbx; USD files are written\n"
            "as Maya ASCII (add an Export USD task after this one to get USD again).\n"
            "Unpatched copies always keep the incoming format.",
        )
        self.add_option_checkbox(
            layout, "Dry Run", "dry_run",
            "Repair and score every file but write nothing except the repair reports.\n"
            "Use it to see what would change before patching for real.", False,
        )
        self.add_option_checkbox(
            layout, "Allow Source Overwrite", "allow_source_overwrite",
            "With Modify on, allow writing over the original input files.\nOff by default for data safety.",
            False,
        )
        self.fill_row_cells(layout)

    # ------------------------------------------------ Issue Source ------------------------------------------------
    def add_issue_source_section(self):
        """Adds where the issues come from."""
        section = self.add_collapsible_section(
            label_text="Issue Source",
            collapsed=bool(self.task.settings.get("issue_source_collapsed", False)),
            state_setter=partial(self.set_task_setting, key="issue_source_collapsed"),
            tooltip=ISSUE_SOURCE_TOOLTIP,
        )
        layout = section.get("content_layout")
        row = self.add_labeled_layout("Source", tooltip=ISSUE_SOURCE_TOOLTIP, parent_layout=layout)
        self.add_refreshing_combo(row, ISSUE_SOURCE_LABELS, "issue_source", ISSUE_SOURCE_TOOLTIP, span=ROW_COLUMNS)
        path_widgets = self.add_path_template_field(
            "Report",
            self.task.settings.get("report_path"),
            partial(self.set_task_setting, key="report_path"),
            placeholder="{project-dir}/validate/validate_animation/batch_report.json",
            tooltip="Validate Animation report: batch_report.json (Whole Batch JSON Report),\n"
                    "<file>_report.json (Per File JSON Report), or a folder holding them (type the folder path).\n"
                    "Files are matched by path, then by file name, then by name without extension.",
            file_filter=JSON_FILE_FILTER,
            return_widgets=True,
            parent_layout=layout,
        )
        options_row = self.add_labeled_layout(
            "Report Use", tooltip="How the report is used.", parent_layout=layout,
        )
        missing_combo = self.add_value_combo_cell(
            options_row, MISSING_ENTRY_LABELS, "report_missing_action",
            "Files the report does not list: skip them (not patched), or evaluate them here.", span=2,
        )
        flagged_checkbox = self.add_option_checkbox(
            options_row, "Only Flagged Checks", "report_flagged_only",
            "Repair only the checks the report marked as failed or warning.\n"
            "Off: any allowed check that fails when this task scores the file.", True,
        )
        self.fill_row_cells(options_row)
        path_controls = [path_widgets.get(key) for key in ("field", "info_button", "open_button", "browse_button")]
        self.report_source_widgets = [widget for widget in path_controls if widget] + [missing_combo, flagged_checkbox]

    # ------------------------------------------------ Filters ------------------------------------------------
    def add_filters_section(self):
        """Adds the name filters and the result and score limits."""
        section = self.add_collapsible_section(
            label_text="File Scope",
            collapsed=bool(self.task.settings.get("filter_collapsed", True)),
            state_setter=partial(self.set_task_setting, key="filter_collapsed"),
            tooltip=SCOPE_TOOLTIP,
        )
        layout = section.get("content_layout")
        results_row = self.add_labeled_layout("Results", tooltip=SCOPE_TOOLTIP, parent_layout=layout)
        self.add_option_checkbox(results_row, "Patch Failed", "patch_failed",
                                 "Repair files whose overall result is failed.", True)
        self.add_option_checkbox(results_row, "Patch Warning", "patch_warning",
                                 "Repair files whose overall result is warning.", True)
        self.fill_row_cells(results_row)
        limits_row = self.add_labeled_layout("Score Limits", tooltip=SCOPE_TOOLTIP, parent_layout=layout)
        for check_key, spin_key, label_text, tooltip in (
            ("skip_above_enabled", "skip_above_score", "Skip At Or Above",
             "Leave files scoring at or above this value untouched, so good files are never patched."),
            ("skip_below_enabled", "skip_below_score", "Skip Below",
             "Leave files scoring below this value untouched (regenerate them instead)."),
        ):
            self.add_refreshing_checkbox(limits_row, label_text, check_key, tooltip, False)
            self.score_limit_widgets[check_key] = self.add_spin_cell(limits_row, spin_key, tooltip)
        name_row = self.add_labeled_layout("Name Filters", tooltip=SCOPE_TOOLTIP, parent_layout=layout)
        self.add_refreshing_checkbox(name_row, "Enable Filters", "filter_enabled",
                                     "Repair only the files that pass the Include and Exclude patterns.", False)
        self.fill_row_cells(name_row)
        self.filter_field_widgets = [
            self.add_text_field(
                "Include", str(self.task.settings.get("filter_include_patterns") or ""),
                partial(self.set_task_setting, key="filter_include_patterns"),
                placeholder="blue_fox_0*, *_take_01.usd   (empty: every file)",
                tooltip="Repair only files whose name matches one of these comma-separated patterns.\n"
                        "Text without wildcards matches names that contain it.",
                label_width=LABEL_WIDTH, parent_layout=layout,
            ),
            self.add_text_field(
                "Exclude", str(self.task.settings.get("filter_exclude_patterns") or ""),
                partial(self.set_task_setting, key="filter_exclude_patterns"),
                placeholder="*_backup*, */old/*",
                tooltip="Never repair files whose name matches one of these patterns (wins over Include).",
                label_width=LABEL_WIDTH, parent_layout=layout,
            ),
        ]

    # ------------------------------------------------ Repairs ------------------------------------------------
    def add_repairs_section(self):
        """Adds the strategy and the per-check repairs table."""
        section = self.add_collapsible_section(
            label_text="Repairs",
            collapsed=bool(self.task.settings.get("repairs_collapsed", False)),
            state_setter=partial(self.set_task_setting, key="repairs_collapsed"),
            tooltip=REPAIRS_TOOLTIP,
        )
        layout = section.get("content_layout")
        strategy_tooltip = (
            "One Check At A Time: repair a check, score, and keep it only if the score rises; otherwise\n"
            "undo it and try the check's next repair. Safer, slower.\n"
            "Staged: apply the first repair of every check one stage at a time (broken data, pops, body\n"
            "path, poses, noise, feet), scoring after each stage; a rejected stage is retried check by check.\n"
            "All At Once: apply the first repair of every check, score once, keep or undo them together.\n"
            "Without Revalidate, repairs always run all at once."
        )
        row = self.add_labeled_layout("Strategy", tooltip=strategy_tooltip, parent_layout=layout)
        self.add_refreshing_combo(row, STRATEGY_LABELS, "strategy", strategy_tooltip, span=2)
        self.strategy_widgets = [
            self.add_option_checkbox(row, "Try Fallbacks", "try_fallbacks",
                                     "When a repair is rejected, try the check's next repair.", True),
            self.add_spin_cell(row, "max_attempts", "Most repairs tried per check.", minimum=1, maximum=10,
                               prefix="Tries: "),
        ]
        self.add_fallback_rows(layout)
        self.repairs_table = self.build_repairs_table()
        layout.addWidget(self.repairs_table)
        height_handle = TableHeightHandle(table=self.repairs_table, task=self.task,
                                          state_key="repair_checks_table_height", parent=self)
        layout.addWidget(height_handle)
        buttons_row = self.add_labeled_layout("Checks", tooltip="Bulk changes to the table.", parent_layout=layout)
        for label_text, enabled, tooltip in (("Enable All", True, "Allow repairs on every check."),
                                             ("Disable All", False, "Turn off repairs on every check.")):
            button = self.create_action_button(label_text, tooltip=tooltip)
            button.clicked.connect(partial(self.set_all_checks_enabled, enabled))
            buttons_row.addWidget(button)
        reset_button = self.create_action_button("Reset Table", tooltip="Restore every check's default repair.")
        reset_button.clicked.connect(self.reset_repair_checks)
        buttons_row.addWidget(reset_button)
        buttons_row.addStretch()

    def add_fallback_rows(self, layout):
        """Adds the fallback profile choices, the target score, and the time limit.

        Args:
            layout (QVBoxLayout): Section layout.
        """
        row = self.add_labeled_layout("Fallbacks", tooltip=FALLBACKS_TOOLTIP, parent_layout=layout)
        selected = list(self.task.settings.get("fallback_profiles") or [])
        for key, label, description in profiles_module.list_profiles():
            if key == profiles_module.PROFILE_DEFAULT:
                continue
            checkbox = ui_qt.QtWidgets.QCheckBox(label)
            checkbox.setMinimumHeight(checkbox.sizeHint().height() + 2)
            checkbox.setChecked(key in selected)
            checkbox.setToolTip(f"{description}\n\n{FALLBACKS_TOOLTIP}")
            checkbox.stateChanged.connect(partial(self.on_fallback_toggled, key))
            cell = self.add_row_cell(row)
            cell.addWidget(checkbox)
            cell.addStretch()
            self.fallback_widgets.append(checkbox)
        self.fill_row_cells(row)
        stop_row = self.add_labeled_layout("Stop At", tooltip="When no more fallback profiles run.",
                                           parent_layout=layout)
        self.fallback_widgets.append(self.add_spin_cell(
            stop_row, "target_score", "No more fallback profiles run once the file scores this or higher.",
            prefix="Target: "))
        self.fallback_widgets.append(self.add_refreshing_checkbox(
            stop_row, "Time Limit", "time_limit_enabled",
            "Minutes the fallback profiles may take per file, counted after the task settings' own round\n"
            "(that round always finishes). The file keeps what was kept so far.", True))
        self.time_limit_spin = self.add_spin_cell(stop_row, "time_limit_minutes", "Minutes per file.",
                                                  minimum=1, maximum=600, prefix="Minutes: ")
        self.fill_row_cells(stop_row)
        cleanup_row = self.add_labeled_layout("Cleanup", tooltip=CLEANUP_TOOLTIP, parent_layout=layout)
        self.add_refreshing_checkbox(cleanup_row, "Glitch Cleanup", "cleanup_enabled", CLEANUP_TOOLTIP, True)
        self.cleanup_combo = self.add_value_combo_cell(cleanup_row, CLEANUP_LABELS, "cleanup_strength",
                                                       CLEANUP_TOOLTIP)
        self.fill_row_cells(cleanup_row)
        joint_row = self.add_labeled_layout("Joint Limits", tooltip=JOINT_TOOLTIP, parent_layout=layout)
        for key, label in (("wrists", "Wrists"), ("head", "Neck / Head"), ("feet", "Feet")):
            self.add_refreshing_checkbox(joint_row, label, f"cleanup_{key}", JOINT_TOOLTIP, False)
        self.fill_row_cells(joint_row)

    def on_fallback_toggled(self, profile_key, state):
        """Adds or removes a fallback profile, keeping the built-in order.

        Args:
            profile_key (str): Profile key.
            state (int or Qt.CheckState): New check state (0 = unchecked).
        """
        selected = set(self.task.settings.get("fallback_profiles") or [])
        if int(getattr(state, "value", state) or 0):
            selected.add(profile_key)
        else:
            selected.discard(profile_key)
        ordered = [key for key, _, _ in profiles_module.list_profiles() if key in selected]
        self.set_task_setting(ordered, key="fallback_profiles")

    def get_check_settings(self, check_key):
        """Gets the resolved repair settings of a check.

        Args:
            check_key (str): Check key.

        Returns:
            dict: {"enabled", "rung", "max_score", "params"}.
        """
        return policy_module.resolve_check_policy({"checks": self.task.settings.get("repair_checks") or {}},
                                                  check_key)

    def set_check_value(self, check_key, key, value):
        """Stores one value of a check's repair settings.

        Args:
            check_key (str): Check key.
            key (str): "enabled", "rung", "max_score", or "params".
            value (object): New value.
        """
        checks = copy.deepcopy(self.task.settings.get("repair_checks") or {})
        check = dict(checks.get(check_key) or {})
        check[key] = value
        defaults = policy_module.CHECK_DEFAULTS
        check = dict((name, item) for name, item in check.items() if item != defaults.get(name, object()))
        if check:
            checks[check_key] = check
        else:
            checks.pop(check_key, None)
        self.set_task_setting(checks, key="repair_checks")

    def build_repairs_table(self):
        """Builds the per-check repairs table.

        Returns:
            QTableWidget: Table.
        """
        check_keys = policy_module.get_patchable_checks()
        table = ui_qt.QtWidgets.QTableWidget(len(check_keys), 4)
        table.setHorizontalHeaderLabels(["Check", "Repair", "Below", "Params"])
        table.setToolTip(REPAIRS_TOOLTIP)
        table.verticalHeader().setVisible(False)
        selection_modes = getattr(ui_qt.QtWidgets.QAbstractItemView, "SelectionMode", ui_qt.QtWidgets.QAbstractItemView)
        table.setSelectionMode(selection_modes.NoSelection)
        for row, check_key in enumerate(check_keys):
            label = getattr(presets.CHECKS_BY_KEY.get(check_key), "label", "") or check_key.replace("_", " ").title()
            self.add_check_row(table, row, check_key, label)
        table.horizontalHeader().setToolTip("Drag a divider to resize the columns (saved with the task).\n"
                                            "Double-click a divider to fit every column again.")
        self.repairs_column_sizer = TableColumnSizer(table=table, task=self.task,
                                                     state_key="repair_checks_column_widths",
                                                     fill_column=COLUMN_REPAIR, parent=self)
        table.setMinimumHeight(220)
        return table

    def add_check_row(self, table, row, check_key, label):
        """Fills one row of the repairs table.

        Args:
            table (QTableWidget): Table.
            row (int): Row index.
            check_key (str): Check key.
            label (str): Readable check name.
        """
        settings = self.get_check_settings(check_key)
        enabled_checkbox = ui_qt.QtWidgets.QCheckBox(label)
        enabled_checkbox.setChecked(settings["enabled"])
        enabled_checkbox.setToolTip(f"Allow repairs on {label} ({check_key}).")
        enabled_checkbox.stateChanged.connect(
            lambda *args: self.on_check_enabled_changed(check_key, enabled_checkbox.isChecked()))
        table.setCellWidget(row, COLUMN_ENABLED, self.wrap_cell(enabled_checkbox))
        repair_combo = ui_qt.QtWidgets.QComboBox()
        for value, rung_label in policy_module.get_rung_choices(check_key):
            repair_combo.addItem(rung_label, value)
        repair_combo.setCurrentIndex(max(0, repair_combo.findData(settings["rung"])))
        repair_combo.setToolTip(self.build_ladder_tooltip(check_key))
        repair_combo.currentIndexChanged.connect(
            lambda index: self.set_check_value(check_key, "rung", repair_combo.itemData(index)))
        table.setCellWidget(row, COLUMN_REPAIR, repair_combo)
        limit_spin = ui_qt.QtWidgets.QSpinBox()
        limit_spin.setRange(1, 100)
        limit_spin.setValue(int(settings["max_score"] if settings["max_score"] is not None else 100))
        limit_spin.setToolTip("Repair this check only while it scores below this value (100 = whenever it "
                              "fails or warns).")
        limit_spin.valueChanged.connect(lambda value: self.set_check_value(check_key, "max_score", value))
        table.setCellWidget(row, COLUMN_LIMIT, limit_spin)
        params_button = ui_qt.QtWidgets.QPushButton()
        params_button.clicked.connect(partial(self.edit_check_params, check_key, label))
        table.setCellWidget(row, COLUMN_PARAMS, params_button)
        self.check_row_widgets[check_key] = {"enabled": enabled_checkbox, "repair": repair_combo,
                                             "limit": limit_spin, "params": params_button}
        self.refresh_check_row(check_key)

    @staticmethod
    def wrap_cell(widget):
        """Wraps a widget with margins for a table cell.

        Args:
            widget (QWidget): Widget.

        Returns:
            QWidget: Container.
        """
        container = ui_qt.QtWidgets.QWidget()
        layout = ui_qt.QtWidgets.QHBoxLayout(container)
        layout.setContentsMargins(6, 0, 6, 0)
        layout.addWidget(widget)
        return container

    @staticmethod
    def build_ladder_tooltip(check_key):
        """Describes a check's repairs in the order Auto tries them.

        Args:
            check_key (str): Check key.

        Returns:
            str: Tooltip text.
        """
        from gt.core.motion_eval.repairs import registry

        lines = ["Auto tries these repairs in order:"]
        for rung in registry.get_ladder(check_key):
            lines.append(f"- {rung['key']}: {rung['when']}")
        return "\n".join(lines)

    def on_check_enabled_changed(self, check_key, enabled):
        """Stores a check's enabled state and refreshes its row.

        Args:
            check_key (str): Check key.
            enabled (bool): Whether repairs are allowed.
        """
        self.set_check_value(check_key, "enabled", bool(enabled))
        self.refresh_check_row(check_key)

    def refresh_check_row(self, check_key):
        """Enables a row's controls with its checkbox and shows its override count.

        Args:
            check_key (str): Check key.
        """
        widgets = self.check_row_widgets.get(check_key)
        if not widgets:
            return
        settings = self.get_check_settings(check_key)
        for key in ("repair", "limit", "params"):
            widgets[key].setEnabled(settings["enabled"])
        override_count = sum(len(values or {}) for values in settings["params"].values())
        widgets["params"].setText(f"Params ({override_count})" if override_count else "Params")
        widgets["params"].setToolTip("Override fix parameters for this check."
                                     + (f"\nCurrent: {settings['params']}" if override_count else ""))

    def edit_check_params(self, check_key, label):
        """Opens the parameter overrides dialog of a check.

        Args:
            check_key (str): Check key.
            label (str): Readable check name.
        """
        dialog = RepairParamsDialog(check_key, label, params=self.get_check_settings(check_key)["params"],
                                    parent=self)
        run_dialog = getattr(dialog, "exec", None) or getattr(dialog, "exec_")
        if not run_dialog():
            return
        self.set_check_value(check_key, "params", dialog.get_params())
        self.refresh_check_row(check_key)
        self.emit_status_message(f"{label}: repair parameters updated.")

    def set_all_checks_enabled(self, enabled):
        """Turns repairs on or off for every check.

        Args:
            enabled (bool): New state.
        """
        for widgets in self.check_row_widgets.values():
            widgets["enabled"].setChecked(bool(enabled))

    def reset_repair_checks(self):
        """Restores every check's default repair settings."""
        self.set_task_setting({}, key="repair_checks")
        for check_key, widgets in self.check_row_widgets.items():
            for widget in widgets.values():
                widget.blockSignals(True)
            widgets["enabled"].setChecked(True)
            widgets["repair"].setCurrentIndex(0)
            widgets["limit"].setValue(100)
            for widget in widgets.values():
                widget.blockSignals(False)
            self.refresh_check_row(check_key)
        self.emit_status_message("Repair table reset to the defaults.")

    # ------------------------------------------------ Acceptance ------------------------------------------------
    def add_acceptance_section(self):
        """Adds the rules that decide whether a patched file is kept."""
        section = self.add_collapsible_section(
            label_text="Acceptance",
            collapsed=bool(self.task.settings.get("acceptance_collapsed", True)),
            state_setter=partial(self.set_task_setting, key="acceptance_collapsed"),
            tooltip=ACCEPTANCE_TOOLTIP,
        )
        layout = section.get("content_layout")
        row = self.add_labeled_layout("Revalidate", tooltip=ACCEPTANCE_TOOLTIP, parent_layout=layout)
        self.add_refreshing_checkbox(
            row, "Revalidate", "revalidate",
            "Evaluate the result and retain repairs that pass the chosen acceptance mode.\n"
            "Off: apply the repairs all at once without checking them (not recommended).", True,
        )
        self.revalidate_widgets = [
            self.add_spin_cell(row, "min_gain", "Points the whole file must gain over its original score\n"
                                                "to be kept (0 = it must not drop).", prefix="File Gain: "),
            self.add_spin_cell(row, "min_step_gain", "One Check At A Time: points one repair must add to be "
                                                     "kept (0 = it must not drop).", prefix="Step Gain: "),
        ]
        self.fill_row_cells(row)
        mode_row = self.add_labeled_layout("Acceptance Mode", parent_layout=layout,
                                           tooltip="How revalidation decides which corrections to keep.")
        mode_combo = self.add_refreshing_combo(
            mode_row, policy_module.ACCEPTANCE_MODES, "acceptance_mode",
            "Score Improvement uses the configured gain. Issue Improvement requires a verified contact improvement "
            "and regression guards. Hybrid also requires a non-decreasing clip score.", span=2,
        )
        confident = self.add_refreshing_checkbox(
            mode_row, "Repair High-Confidence Issues", "repair_high_confidence",
            "Allow contact events with at least 90% confidence in passed clips and above the high-score limit. "
            "Requires revalidation.", False,
        )
        self.revalidate_widgets.extend([mode_combo, confident])
        self.fill_row_cells(mode_row)
        guard_row = self.add_labeled_layout("Guard", tooltip="Protect the checks that were fine.",
                                            parent_layout=layout)
        guard_checkbox = self.add_refreshing_checkbox(
            guard_row, "Check Drop Guard", "check_drop_guard",
            "Reject a repair when any check drops by more than the limit, even if the overall score rises.", True,
        )
        self.drop_guard_spin = self.add_spin_cell(guard_row, "max_check_drop", "Largest allowed drop of any check.",
                                                  prefix="Max Drop: ")
        self.revalidate_widgets.extend([guard_checkbox])
        self.fill_row_cells(guard_row)
        unpatched_row = self.add_labeled_layout(
            "Not Patched", tooltip="Files that are filtered, have nothing to repair, or whose repairs were "
                                   "rejected.", parent_layout=layout,
        )
        self.add_value_combo_cell(
            unpatched_row, UNPATCHED_LABELS, "unpatched_action",
            "Copy Original To Output: copy the unchanged file into the task folder, so later tasks still\n"
            "receive every file.\n"
            "Pass Incoming File On: later tasks get the incoming file (its own folder).\n"
            "Stop File: later tasks do not process it.\n"
            "With Modify or Dry Run, files are always passed on.", span=2,
        )
        self.add_option_checkbox(unpatched_row, "Fail On Rejected", "fail_on_rejected",
                                 "Mark the file as failed when its repairs were tried but rejected.", False)
        self.add_option_checkbox(unpatched_row, "Fail On Error", "fail_on_error",
                                 "Fail the file when it cannot be evaluated or repaired.\n"
                                 "Off: it is handled as Not Patched.", True)

    # ------------------------------------------------ Reports ------------------------------------------------
    def add_reports_section(self):
        """Adds the repair report outputs."""
        section = self.add_collapsible_section(
            label_text="Repair Reports",
            collapsed=bool(self.task.settings.get("reports_collapsed", True)),
            state_setter=partial(self.set_task_setting, key="reports_collapsed"),
            tooltip=REPORTS_TOOLTIP,
        )
        layout = section.get("content_layout")
        self.add_path_template_field(
            "Report Folder",
            self.task.settings.get("report_output_path"),
            partial(self.set_task_setting, key="report_output_path"),
            placeholder=task_module.DEFAULT_REPORT_OUTPUT_PATH,
            tooltip=REPORTS_TOOLTIP,
            dir_only=True,
            parent_layout=layout,
        )
        self.add_checkbox_row(
            "Whole Batch",
            [
                ("Summary", "repair_summary_batch",
                 f"{task_module.SUMMARY_FILE_NAME}: totals, then every file with its score change, the repairs\n"
                 "kept, and the ones rejected.", True),
                ("JSON Report", "repair_report_batch",
                 f"{task_module.REPORT_FILE_NAME}: the same as JSON, with every attempt.", True),
                ("Patch Manifest", "export_manifest",
                 f"{task_module.MANIFEST_FILE_NAME}: the kept repair steps per take (motion_eval_patches),\n"
                 "to audit them or apply them again.", False),
            ],
            tooltip=REPORTS_TOOLTIP,
            parent_layout=layout,
        )
        graphs = self.add_checkbox_row(
            "Before / After",
            [
                ("Per File Graph", "repair_comparison_graph",
                 "Save both evaluation timelines in one PNG per file. Requires Revalidate.", False),
                ("Whole Batch Graph", "repair_comparison_graph_batch",
                 f"{task_module.BATCH_COMPARISON_FILE_NAME} compares scores across files. Requires Revalidate.", False),
            ],
            tooltip="Choose either or both comparison graphs.",
            parent_layout=layout,
        )
        self.revalidate_widgets.extend(graphs.values())
        self.add_checkbox_row(
            "Options",
            [
                ("Per File JSON", "repair_report_per_file",
                 f"<file>{task_module.FILE_REPORT_SUFFIX} for every file.", False),
                ("Delete Temp Parts", "delete_parts",
                 "Batch reports are rebuilt from one small JSON part per file, kept in a temporary folder\n"
                 "inside the report folder during the run. On: delete it when the run finishes.", True),
            ],
            tooltip="Report options.",
            parent_layout=layout,
        )

    # ------------------------------------------------ Score ------------------------------------------------
    def add_save_row(self, layout):
        """Leaves out the Save row: patched files are written by the task.

        Args:
            layout (QLayout): Section layout.
        """

    # ------------------------------------------------ Actions ------------------------------------------------
    def add_actions_section(self):
        """Adds the action buttons inside a collapsible section."""
        section = self.add_collapsible_section(
            label_text="Actions",
            collapsed=bool(self.task.settings.get("actions_collapsed", True)),
            state_setter=partial(self.set_task_setting, key="actions_collapsed"),
            tooltip="Preview the repairs on the open scene, run the task alone, or open the Animation Evaluator.",
        )
        self.add_actions_row(
            [
                ("Preview On Current Scene",
                 "Repair the scene open in Maya with these settings, show what would be kept, then undo\n"
                 "everything. Nothing is loaded, written, or saved.",
                 self.preview_on_current_scene, ui_res_lib.Icon.ui_play),
                ("Run Repair Task", "Run only this Repair Animation task against its configured source files.",
                 self.run_this_task_now, ui_res_lib.Icon.batch_task_repair_animation),
                ("Evaluator Tool", "Open the Animation Evaluator to try repairs interactively.",
                 self.open_evaluator_tool, ui_res_lib.Icon.tool_anim_evaluator),
            ],
            tooltip="Quick actions for this task.",
            parent_layout=section.get("content_layout"),
        )

    def preview_on_current_scene(self):
        """Previews the repairs on the open scene and shows the results."""
        settings_result = self.task.validate(self.project)
        if settings_result.errors:
            self.emit_status_message(settings_result.errors[0], status="warning")
            return
        try:
            result = self.task.preview_on_current_scene(self.project)
        except Exception as exception:
            traceback.print_exc()
            self.emit_status_message(f"Unable to preview repairs: {exception}", status="warning")
            return
        lines = task_module.format_preview_lines(self.task, result)
        self.show_results_window("Repair Animation Preview", lines)
        before, after = result["baseline"].get("score"), result["final"].get("score")
        if result.get("changed"):
            message = f"Repair preview: score {before} -> {after} (scene restored)."
        else:
            message = f"Repair preview: nothing kept ({result.get('reason')})."
        self.emit_status_message(message, status="info" if result.get("changed") else "warning")

    # ------------------------------------------------ State ------------------------------------------------
    def refresh_visibility(self):
        """Shows or enables only the controls that affect the current settings."""
        super().refresh_visibility()
        settings = self.task.settings
        uses_report = settings.get("issue_source") == task_module.ISSUE_SOURCE_REPORT
        for widget in self.report_source_widgets:
            widget.setEnabled(uses_report)
        for check_key, spin in self.score_limit_widgets.items():
            spin.setEnabled(bool(settings.get(check_key)))
        revalidate = bool(settings.get("revalidate", True))
        one_at_a_time = settings.get("strategy") == policy_module.STRATEGY_ONE_AT_A_TIME and revalidate
        for widget in self.strategy_widgets:
            widget.setEnabled(one_at_a_time)
        for widget in self.revalidate_widgets:
            widget.setEnabled(revalidate)
        if self.revalidate_widgets:
            self.revalidate_widgets[1].setEnabled(one_at_a_time)
        if self.drop_guard_spin:
            self.drop_guard_spin.setEnabled(revalidate and bool(settings.get("check_drop_guard", True)))
        for widget in self.fallback_widgets:
            widget.setEnabled(revalidate)
        if self.time_limit_spin:
            self.time_limit_spin.setEnabled(revalidate and bool(settings.get("time_limit_enabled", True)))
        if self.cleanup_combo:
            self.cleanup_combo.setEnabled(bool(settings.get("cleanup_enabled")))
