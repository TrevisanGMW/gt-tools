"""
Animation Evaluator Dialogs - Summary window and repair options dialog (widgets only).
"""

from gt.tools.anim_evaluator.anim_evaluator_model import format_parameter_text, parse_parameter_text
from gt.tools.anim_evaluator.anim_evaluator_widgets import format_tooltip
from gt.core.motion_eval.repairs import planner
from gt.core.motion_eval.repairs import registry
import gt.ui.qt_import as ui_qt

MAX_SPIN_VALUE = 1000000
NODE_FIELD_TOOLTIPS = {
    "nodes": "Joints the repair changes, comma separated.\nRole keys (left_hand) and joint names both work.",
    "label": "Knees or elbows to clamp, comma separated.\nUse labels such as: left knee, right elbow.",
}


class SummaryWindow(ui_qt.QtWidgets.QDialog):
    """Shows the evaluation summary as text with a copy button."""

    def __init__(self, parent=None):
        """Builds the window.

        Args:
            parent (QWidget, optional): Parent window.
        """
        super().__init__(parent)
        self.setWindowTitle("Evaluation Summary")
        self.resize(620, 480)
        layout = ui_qt.QtWidgets.QVBoxLayout(self)
        self.text_field = ui_qt.QtWidgets.QPlainTextEdit()
        self.text_field.setReadOnly(True)
        self.text_field.setLineWrapMode(ui_qt.QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        font = ui_qt.QtGui.QFontDatabase.systemFont(ui_qt.QtGui.QFontDatabase.SystemFont.FixedFont)
        self.text_field.setFont(font)
        layout.addWidget(self.text_field, 1)
        buttons = ui_qt.QtWidgets.QHBoxLayout()
        self.status_label = ui_qt.QtWidgets.QLabel()
        self.status_label.setStyleSheet("color: #94FF9D;")
        buttons.addWidget(self.status_label, 1)
        copy_button = ui_qt.QtWidgets.QPushButton("Copy to Clipboard")
        copy_button.setToolTip("Copy the whole summary as plain text.")
        copy_button.clicked.connect(self.copy_to_clipboard)
        buttons.addWidget(copy_button)
        close_button = ui_qt.QtWidgets.QPushButton("Close")
        close_button.clicked.connect(self.close)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

    def set_text(self, text):
        """Shows a summary.

        Args:
            text (str): Summary text.
        """
        self.text_field.setPlainText(text)
        self.status_label.setText("")

    def copy_to_clipboard(self):
        """Copies the summary to the clipboard."""
        ui_qt.QtWidgets.QApplication.clipboard().setText(self.text_field.toPlainText())
        self.status_label.setText("Copied to the clipboard.")


def create_value_widget(value):
    """Creates an editor for a repair parameter value.

    Args:
        value (object): Current value; its type picks the widget.

    Returns:
        QWidget: Checkbox, spin box, or line edit.
    """
    if isinstance(value, bool):
        widget = ui_qt.QtWidgets.QCheckBox()
        widget.setChecked(value)
    elif isinstance(value, int):
        widget = ui_qt.QtWidgets.QSpinBox()
        widget.setRange(-MAX_SPIN_VALUE, MAX_SPIN_VALUE)
        widget.setValue(value)
    elif isinstance(value, float):
        widget = ui_qt.QtWidgets.QDoubleSpinBox()
        widget.setDecimals(3)
        widget.setRange(-MAX_SPIN_VALUE, MAX_SPIN_VALUE)
        widget.setSingleStep(0.01 if abs(value) < 1.0 else 0.5)
        widget.setValue(value)
    else:
        widget = ui_qt.QtWidgets.QLineEdit(format_parameter_text(value))
        widget.setPlaceholderText("fix default")
    return widget


def read_value_widget(widget):
    """Reads a widget created by create_value_widget.

    Args:
        widget (QWidget): Editor.

    Returns:
        object: Value.
    """
    if isinstance(widget, ui_qt.QtWidgets.QCheckBox):
        return widget.isChecked()
    if isinstance(widget, (ui_qt.QtWidgets.QSpinBox, ui_qt.QtWidgets.QDoubleSpinBox)):
        return widget.value()
    return parse_parameter_text(widget.text())


class RepairOptionsDialog(ui_qt.QtWidgets.QDialog):
    """Lets the user pick a repair, its preset, parameters, and joints before it runs."""

    def __init__(self, entry, options, report=None, parent=None):
        """Builds the dialog.

        Args:
            entry (dict): Report check entry being repaired.
            options (list): Repair options from planner.get_repair_options.
            report (dict, optional): Report (for its roles).
            parent (QWidget, optional): Parent window.
        """
        super().__init__(parent)
        self.entry = entry
        self.options = options
        self.report = report
        self.value_widgets = {}
        self.form_container = None
        self.setWindowTitle(f"Repair {entry.get('label', '')}")
        self.setMinimumWidth(480)
        layout = ui_qt.QtWidgets.QVBoxLayout(self)
        spans = ", ".join(f"{start}-{end}" for start, end in entry.get("spans") or [])
        frames_label = ui_qt.QtWidgets.QLabel(f"Frames: {spans}")
        frames_label.setWordWrap(True)
        frames_label.setToolTip("Every reported span is repaired with the same settings.")
        layout.addWidget(frames_label)
        top = ui_qt.QtWidgets.QFormLayout()
        self.option_combo = ui_qt.QtWidgets.QComboBox()
        for index, option in enumerate(options):
            self.option_combo.addItem(option["label"], index)
            self.option_combo.setItemData(index, format_tooltip(option["when"]), ui_qt.QtLib.ItemDataRole.ToolTipRole)
        self.option_combo.setToolTip("Repairs suggested for this check, in the order to try them.")
        top.addRow("Repair", self.option_combo)
        self.preset_combo = ui_qt.QtWidgets.QComboBox()
        self.preset_combo.setToolTip("Starting values for the parameters below.")
        top.addRow("Preset", self.preset_combo)
        self.nodes_field = ui_qt.QtWidgets.QLineEdit()
        self.nodes_label = ui_qt.QtWidgets.QLabel("Joints")
        top.addRow(self.nodes_label, self.nodes_field)
        layout.addLayout(top)
        self.description_label = ui_qt.QtWidgets.QLabel()
        self.description_label.setWordWrap(True)
        self.description_label.setStyleSheet("color: #A0A0A0;")
        layout.addWidget(self.description_label)
        self.parameter_group = ui_qt.QtWidgets.QGroupBox("Parameters")
        self.parameter_layout = ui_qt.QtWidgets.QVBoxLayout(self.parameter_group)
        layout.addWidget(self.parameter_group)
        buttons = ui_qt.QtWidgets.QDialogButtonBox()
        apply_button = buttons.addButton("Apply Repair", ui_qt.QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        apply_button.setToolTip("Run the repair on the open scene (one undo step).")
        buttons.addButton(ui_qt.QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.option_combo.currentIndexChanged.connect(self.on_option_changed)
        self.preset_combo.currentIndexChanged.connect(self.on_preset_changed)
        self.on_option_changed(0)

    def get_option(self):
        """Gets the selected repair option.

        Returns:
            dict: Option from planner.get_repair_options.
        """
        return self.options[max(0, self.option_combo.currentIndex())]

    def on_option_changed(self, index):
        """Fills the presets, joints, and description of the selected repair.

        Args:
            index (int): Combo index.
        """
        option = self.get_option()
        definition = registry.get_fix(option["fix"])
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        for name, (unused_params, description) in definition.presets.items():
            self.preset_combo.addItem(name, name)
            self.preset_combo.setItemData(self.preset_combo.count() - 1, format_tooltip(description),
                                          ui_qt.QtLib.ItemDataRole.ToolTipRole)
        self.preset_combo.setCurrentIndex(max(0, self.preset_combo.findData(option["preset"])))
        self.preset_combo.blockSignals(False)
        node_mode = planner.get_node_mode(option["fix"])
        nodes = []
        if node_mode == "nodes":
            nodes = planner.get_entry_nodes(self.entry, (self.report or {}).get("roles"))
        elif node_mode == "label":
            nodes = planner.get_limit_labels(self.entry)
        self.nodes_field.setText(", ".join(nodes))
        self.nodes_field.setToolTip(NODE_FIELD_TOOLTIPS.get(node_mode, ""))
        self.nodes_label.setVisible(node_mode != "auto")
        self.nodes_field.setVisible(node_mode != "auto")
        self.description_label.setText(f"{definition.summary}\nWatch: {definition.side_effects}")
        self.on_preset_changed(self.preset_combo.currentIndex())

    def on_preset_changed(self, index):
        """Rebuilds the parameter editors with the selected preset's values.

        Args:
            index (int): Combo index.
        """
        definition = registry.get_fix(self.get_option()["fix"])
        values = definition.merge_params({}, self.preset_combo.currentData() or "")
        if self.form_container is not None:
            self.parameter_layout.removeWidget(self.form_container)
            self.form_container.deleteLater()
        self.form_container = ui_qt.QtWidgets.QWidget()
        form = ui_qt.QtWidgets.QFormLayout(self.form_container)
        form.setContentsMargins(0, 0, 0, 0)
        self.value_widgets = {}
        for name, (unused_default, description) in definition.parameters.items():
            widget = create_value_widget(values.get(name))
            widget.setToolTip(format_tooltip(description))
            label = ui_qt.QtWidgets.QLabel(name)
            label.setToolTip(widget.toolTip())
            form.addRow(label, widget)
            self.value_widgets[name] = widget
        self.parameter_layout.addWidget(self.form_container)
        self.adjustSize()

    def get_result(self):
        """Gets what the user chose.

        Returns:
            dict: {"fix", "preset", "params", "nodes"} (nodes None for fixes that find their own).
        """
        option = self.get_option()
        node_mode = planner.get_node_mode(option["fix"])
        nodes = None
        if node_mode != "auto":
            nodes = [name.strip() for name in self.nodes_field.text().split(",") if name.strip()]
        return {
            "fix": option["fix"],
            "preset": self.preset_combo.currentData() or "",
            "params": {name: read_value_widget(widget) for name, widget in self.value_widgets.items()},
            "nodes": nodes,
        }
