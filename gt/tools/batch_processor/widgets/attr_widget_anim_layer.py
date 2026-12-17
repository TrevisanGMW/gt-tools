"""
Batch Processor Animation Layer Task Widgets
"""

from gt.tools.batch_processor.widgets.attr_widget_task import AttrWidgetTask
from gt.tools.batch_processor.tasks import task_anim_layer
import gt.ui.qt_import as ui_qt
from functools import partial


LABEL_MUTED_COLOR = "#888888"
LABEL_VALUE_COLOR = "#FFFFFF"
LABEL_HEADER_COLOR = "#BBBBBB"
FOLDER_STORAGE_NOTE = (
    "Folder storage: one JSON file per scene, mirroring the incoming folder structure "
    "(walk/walk_01.ma is stored as walk/walk_01.ma.json)."
)


class AttrWidgetAnimLayerSnapshotTask(AttrWidgetTask):
    """Attribute widget for the animation-layer snapshot task."""

    def __init__(self, parent=None, task=None, project=None, refresh_parent_func=None, *args, **kwargs):
        """Initializes the animation-layer snapshot widget.

        Args:
            parent (QWidget, optional): Parent widget.
            task (TaskAnimLayerSnapshot, optional): Task model.
            project (BatchProcessorModel, optional): Project model.
            refresh_parent_func (callable, optional): Refresh callback.
            *args: Additional positional arguments.
            **kwargs: Additional keyword arguments.
        """
        super().__init__(
            parent=parent,
            task=task,
            project=project,
            refresh_parent_func=refresh_parent_func,
            *args,
            **kwargs
        )
        self.summary_cells = {}
        self.status_label = None
        self.add_common_task_settings(include_target=False)
        self.add_widget_separator_line(label_text="Anim Layer Snapshot Preferences")
        self.add_combo_box(
            "Mode",
            self.task.settings.get("mode"),
            task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_VALUES,
            self.set_mode,
            tooltip=(
                "Save Snapshot writes matching animation layers from incoming Maya scenes into the snapshot folder.\n"
                "Load Snapshot recreates the stored layers in matching incoming Maya scenes and saves them.\n"
                "Bypass Task skips this task and sends incoming files to the next task unchanged."
            ),
        )
        self.add_snapshot_folder_field()
        self.add_text_field(
            "Layer Filter",
            self.task.settings.get("layer_filter"),
            partial(self.set_task_setting, key="layer_filter"),
            placeholder="All layers (e.g. fix_*, manual_*)",
            tooltip=(
                "Comma-separated wildcard patterns for layer names to save. Leave empty to save every layer\n"
                "except the base animation. Using a prefix such as fix_* keeps pipeline layers out of the snapshot."
            ),
            label_width=110,
        )
        self.add_restore_settings()
        self.add_summary_section()
        self.add_widget_separator_line()
        self.add_action_buttons()
        self.content_layout.addStretch()

    def add_snapshot_folder_field(self):
        """Adds the snapshot folder field and a note explaining the per-scene storage."""
        self.add_path_template_field(
            "Snapshot Folder",
            self.task.settings.get("snapshot_dir"),
            partial(self.set_task_setting, key="snapshot_dir"),
            placeholder=task_anim_layer.ANIM_LAYER_DEFAULT_SNAPSHOT_DIR,
            tooltip=(
                "Project-relative or absolute FOLDER that receives one snapshot JSON file per scene.\n"
                "Unlike Clip and Annotation Snapshot, this is a folder, not a single JSON file."
            ),
            dir_only=True,
        )
        note_label = ui_qt.QtWidgets.QLabel(f'<span style="color:{LABEL_MUTED_COLOR};">{FOLDER_STORAGE_NOTE}</span>')
        note_label.setWordWrap(True)
        note_label.setContentsMargins(0, 0, 0, 5)
        self.content_layout.addWidget(note_label)

    def add_restore_settings(self):
        """Adds settings that control how Load Snapshot restores layers."""
        self.add_widget_separator_line(label_text="Load Snapshot Behavior")
        self.add_combo_box(
            "Missing Entry",
            self.task.settings.get("missing_snapshot_severity"),
            task_anim_layer.ANIM_LAYER_SEVERITY_VALUES,
            partial(self.set_task_setting, key="missing_snapshot_severity"),
            tooltip="How Load Snapshot reports scenes without a snapshot file. Most scenes have no manual fix.",
        )
        self.add_combo_box(
            "Existing Layer",
            self.task.settings.get("existing_layer_policy"),
            task_anim_layer.ANIM_LAYER_EXISTING_VALUES,
            partial(self.set_task_setting, key="existing_layer_policy"),
            tooltip=(
                "What to do when a scene already has a layer with a stored name.\n"
                "Replace deletes it and recreates it, Skip keeps the scene layer, Error stops the task."
            ),
        )
        self.add_combo_box(
            "Missing Node",
            self.task.settings.get("missing_node_severity"),
            task_anim_layer.ANIM_LAYER_SEVERITY_VALUES,
            partial(self.set_task_setting, key="missing_node_severity"),
            tooltip="How Load Snapshot reports stored layer channels whose node or attribute no longer exists.",
        )
        self.add_combo_box(
            "Stale Base",
            self.task.settings.get("stale_base_severity"),
            task_anim_layer.ANIM_LAYER_SEVERITY_VALUES,
            partial(self.set_task_setting, key="stale_base_severity"),
            tooltip=(
                "How Load Snapshot reports scenes whose base animation changed since the snapshot was saved.\n"
                "An additive fix made on top of an older base may no longer look right. Error leaves the scene "
                "untouched."
            ),
        )
        self.add_stale_tolerance_field()
        layout = ui_qt.QtWidgets.QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 5)
        self.add_checkbox(
            "Align to Start Frame",
            self.task.settings.get("align_to_start_frame"),
            partial(self.set_task_setting, key="align_to_start_frame"),
            layout=layout,
            tooltip="Shift stored keys so they follow the current playback start frame instead of absolute frames.",
        )
        self.add_checkbox(
            "Remove Empty Entries",
            self.task.settings.get("remove_empty_entries"),
            partial(self.set_task_setting, key="remove_empty_entries"),
            layout=layout,
            tooltip=(
                "Save Snapshot only: delete the snapshot file of a scene that no longer has matching layers.\n"
                "Off by default so saving over freshly rebuilt scenes never erases stored fixes."
            ),
        )
        layout.addStretch()
        self.content_layout.addLayout(layout)
        bake_layout = ui_qt.QtWidgets.QHBoxLayout()
        bake_layout.setContentsMargins(0, 0, 0, 5)
        self.add_checkbox(
            "Bake Into Base",
            self.task.settings.get("bake_layers"),
            partial(self.set_task_setting, key="bake_layers"),
            layout=bake_layout,
            tooltip=(
                "Load Snapshot only: after restoring, merge the restored layers into the base animation\n"
                "(one key per frame across the playback range and the layer keys) and delete them.\n"
                "Other layers in the scene are left as they are. Loading again into an already baked scene\n"
                "would apply the fix twice; the Stale Base check reports that case."
            ),
        )
        bake_layout.addStretch()
        self.content_layout.addLayout(bake_layout)

    def add_stale_tolerance_field(self):
        """Adds the stale-base tolerance spin box."""
        tooltip = "Largest base-animation change (in scene units) still treated as unchanged."
        layout = self.add_labeled_layout("Stale Tolerance", tooltip=tooltip)
        spin_box = ui_qt.QtWidgets.QDoubleSpinBox()
        spin_box.setDecimals(4)
        spin_box.setRange(0.0, 1000.0)
        spin_box.setSingleStep(0.01)
        spin_box.setValue(float(self.task.settings.get("stale_tolerance") or 0.0))
        spin_box.setMinimumHeight(35)
        spin_box.setToolTip(tooltip)
        spin_box.valueChanged.connect(partial(self.set_task_setting, key="stale_tolerance"))
        layout.addWidget(spin_box)

    def add_summary_section(self):
        """Adds the snapshot folder summary panel."""
        self.add_widget_separator_line(label_text="Snapshot Folder Summary")
        grid = ui_qt.QtWidgets.QGridLayout()
        grid.setContentsMargins(0, 0, 0, 5)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        grid.addWidget(self._make_summary_header("Snapshot"), 0, 0)
        grid.addWidget(self._make_summary_header("Status"), 0, 1)
        grid.addWidget(self._make_summary_cell("Files", "file_count"), 1, 0)
        grid.addWidget(self._make_summary_cell("Layers", "layer_count"), 2, 0)
        grid.addWidget(self._make_summary_cell("Keys", "key_count"), 3, 0)
        self.status_label = ui_qt.QtWidgets.QLabel("-")
        self.status_label.setToolTip("Overall readiness of the active snapshot folder.")
        grid.addWidget(self.status_label, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.content_layout.addLayout(grid)
        self.refresh_summary()

    @staticmethod
    def _make_summary_header(text):
        """Creates a bold column header label for the summary grid.

        Args:
            text (str): Header text.

        Returns:
            QLabel: Created header label.
        """
        header_label = ui_qt.QtWidgets.QLabel(f'<b style="color:{LABEL_HEADER_COLOR};">{text}</b>')
        header_label.setMinimumHeight(22)
        return header_label

    def _make_summary_cell(self, label_text, key):
        """Creates and registers one mutable snapshot summary cell.

        Args:
            label_text (str): Static label text.
            key (str): Summary key providing the displayed value.

        Returns:
            QLabel: Created value label.
        """
        value_label = ui_qt.QtWidgets.QLabel()
        value_label.setMinimumHeight(22)
        value_label.setToolTip(f"{label_text} stored in the active snapshot folder.")
        self.summary_cells[key] = (value_label, label_text)
        return value_label

    def add_action_buttons(self):
        """Adds run and refresh actions for the task."""
        layout = self.add_labeled_layout("Actions", tooltip="Run or refresh this Anim Layer Snapshot task.")
        run_button = self._make_action_button(
            "Run Anim Layer Snapshot",
            "Run this Anim Layer Snapshot task now using the current project and selected mode.",
        )
        run_button.clicked.connect(self.run_and_refresh)
        layout.addWidget(run_button, 2)
        refresh_button = self._make_action_button(
            "Refresh",
            "Re-scan the snapshot folder and update the summary panel.",
        )
        refresh_button.clicked.connect(self.refresh_summary)
        layout.addWidget(refresh_button, 1)

    @staticmethod
    def _make_action_button(label_text, tooltip):
        """Creates a padded action button.

        Args:
            label_text (str): Button text.
            tooltip (str): Button tooltip.

        Returns:
            QPushButton: Created button.
        """
        button = ui_qt.QtWidgets.QPushButton(label_text)
        button.setMinimumHeight(35)
        button.setStyleSheet("padding: 3px 12px;")
        button.setSizePolicy(ui_qt.QtLib.SizePolicy.Expanding, ui_qt.QtLib.SizePolicy.Fixed)
        button.setToolTip(tooltip)
        return button

    def set_mode(self, value):
        """Sets the active mode and refreshes the summary.

        Args:
            value (str): Selected mode value.
        """
        self.set_task_setting(value, key="mode")
        self.refresh_summary()

    def refresh_summary(self):
        """Refreshes the summary from the active snapshot folder."""
        if not self.summary_cells:
            return
        metadata = None
        status = {"text": "-", "color": task_anim_layer.SNAPSHOT_COLOR_NEUTRAL}
        if self.project:
            try:
                metadata = self.task.read_snapshot_metadata(self.project)
                status = self.task.get_snapshot_status(self.project)
            except Exception:
                metadata = None
        for key, (value_label, label_text) in self.summary_cells.items():
            value = metadata.get(key) if metadata and key in metadata else None
            value_text = str(value) if value is not None else "-"
            value_label.setText(
                f'<span style="color:{LABEL_MUTED_COLOR};">{label_text}:</span> '
                f'<span style="color:{LABEL_VALUE_COLOR};">{value_text}</span>'
            )
        if self.status_label:
            self.status_label.setText(
                f'<span style="color:{LABEL_MUTED_COLOR};">Folder:</span> '
                f'<span style="color:{status.get("color")};">{status.get("text")}</span>'
            )

    def run_and_refresh(self):
        """Runs the active task and refreshes Save Snapshot results."""
        self.run_this_task_now()
        if self.task.settings.get("mode") == task_anim_layer.ANIM_LAYER_SNAPSHOT_MODE_SAVE:
            ui_qt.QtCore.QTimer.singleShot(1000, self.refresh_summary)
