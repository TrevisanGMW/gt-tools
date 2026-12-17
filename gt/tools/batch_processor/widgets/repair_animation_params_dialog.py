"""
Batch Processor Repair Animation - Fix parameter overrides dialog

Lists the parameters of every fix a check can use (its repair ladder). An empty Override keeps the
fix default (or the value of the rung's preset); a value replaces it for this check only.
Values are read as JSON (6, 0.5, true, "left", null), falling back to plain text.
"""

from gt.core.motion_eval.repairs import registry
import gt.ui.qt_import as ui_qt
import json

COLUMN_NAME = 0
COLUMN_DEFAULT = 1
COLUMN_OVERRIDE = 2


def format_value(value):
    """Formats a parameter value as JSON text.

    Args:
        value (object): Value.

    Returns:
        str: JSON text.
    """
    return json.dumps(value)


def parse_value(text):
    """Reads an override value.

    Args:
        text (str): Cell text.

    Returns:
        object: Parsed JSON value, or the text itself when it is not JSON.
    """
    text = str(text or "").strip()
    try:
        return json.loads(text)
    except ValueError:
        return text


def get_check_fixes(check_key):
    """Lists the fixes of a check's ladder without duplicates.

    Args:
        check_key (str): Check key.

    Returns:
        list: FixDefinition objects in ladder order.
    """
    fixes = []
    for fix_key in registry.suggest_fixes(check_key):
        definition = registry.get_fix(fix_key)
        if definition not in fixes:
            fixes.append(definition)
    return fixes


def build_presets_text(definition):
    """Describes the presets of a fix.

    Args:
        definition (FixDefinition): Fix.

    Returns:
        str: One line per preset.
    """
    lines = []
    for name, (params, description) in definition.presets.items():
        if name != registry.DEFAULT_PRESET:
            lines.append(f"{name}: {format_value(params)} - {description}")
    return "\n".join(lines)


class RepairParamsDialog(ui_qt.QtWidgets.QDialog):
    """Edits the fix parameter overrides of one check."""

    def __init__(self, check_key, check_label, params=None, parent=None):
        """Initializes the dialog.

        Args:
            check_key (str): Check key.
            check_label (str): Readable check name.
            params (dict, optional): Current overrides {fix key: {parameter: value}}.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.setWindowTitle(f"Repair Parameters - {check_label}")
        self.check_key = check_key
        self.params = dict(params or {})
        self.tables = {}
        layout = ui_qt.QtWidgets.QVBoxLayout(self)
        intro = ui_qt.QtWidgets.QLabel(
            "Overrides apply to this check only. Leave Override empty to keep the default (or the value of the\n"
            "repair's preset). Values are JSON: 6, 0.5, true, \"left\", null. Hover a parameter for details."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        for definition in get_check_fixes(check_key):
            layout.addWidget(self.build_fix_title(definition))
            table = self.build_fix_table(definition, self.params.get(definition.key) or {})
            self.tables[definition.key] = table
            layout.addWidget(table)
        buttons_layout = ui_qt.QtWidgets.QHBoxLayout()
        for label_text, callback, tooltip in (
            ("Clear All", self.clear_overrides, "Empty every Override (use the defaults again)."),
            ("OK", self.accept, "Keep these overrides."),
            ("Cancel", self.reject, "Discard the changes."),
        ):
            button = ui_qt.QtWidgets.QPushButton(label_text)
            button.setToolTip(tooltip)
            button.clicked.connect(callback)
            buttons_layout.addWidget(button)
            if label_text == "Clear All":
                buttons_layout.addStretch()
        layout.addLayout(buttons_layout)
        self.resize(640, min(820, 160 + 140 * max(1, len(self.tables))))

    @staticmethod
    def build_fix_title(definition):
        """Builds the title label of a fix.

        Args:
            definition (FixDefinition): Fix.

        Returns:
            QLabel: Title.
        """
        title = ui_qt.QtWidgets.QLabel(f"<b>{definition.label}</b> ({definition.key})")
        presets_text = build_presets_text(definition)
        title.setToolTip(f"{definition.summary}\n\nWatch: {definition.side_effects}"
                         + (f"\n\nPresets:\n{presets_text}" if presets_text else ""))
        return title

    @staticmethod
    def build_fix_table(definition, overrides):
        """Builds the parameter table of a fix.

        Args:
            definition (FixDefinition): Fix.
            overrides (dict): Current overrides of the fix.

        Returns:
            QTableWidget: Table.
        """
        table = ui_qt.QtWidgets.QTableWidget(len(definition.parameters), 3)
        table.setHorizontalHeaderLabels(["Parameter", "Default", "Override"])
        table.verticalHeader().setVisible(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(COLUMN_NAME, ui_qt.QtLib.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(COLUMN_DEFAULT, ui_qt.QtLib.QHeaderView.ResizeToContents)
        header.setSectionResizeMode(COLUMN_OVERRIDE, ui_qt.QtLib.QHeaderView.Stretch)
        read_only = ui_qt.QtLib.ItemFlag.ItemIsSelectable | ui_qt.QtLib.ItemFlag.ItemIsEnabled
        for row, (name, (default, description)) in enumerate(definition.parameters.items()):
            name_item = ui_qt.QtWidgets.QTableWidgetItem(name)
            name_item.setFlags(read_only)
            name_item.setToolTip(description)
            default_item = ui_qt.QtWidgets.QTableWidgetItem(format_value(default))
            default_item.setFlags(read_only)
            default_item.setToolTip(description)
            override_item = ui_qt.QtWidgets.QTableWidgetItem(
                format_value(overrides[name]) if name in overrides else ""
            )
            override_item.setToolTip(description)
            table.setItem(row, COLUMN_NAME, name_item)
            table.setItem(row, COLUMN_DEFAULT, default_item)
            table.setItem(row, COLUMN_OVERRIDE, override_item)
        table.setMinimumHeight(min(320, 30 + 26 * len(definition.parameters)))
        return table

    def clear_overrides(self):
        """Empties every Override cell."""
        for table in self.tables.values():
            for row in range(table.rowCount()):
                table.item(row, COLUMN_OVERRIDE).setText("")

    def get_params(self):
        """Reads the overrides from the tables.

        Returns:
            dict: {fix key: {parameter: value}} without empty fixes.
        """
        params = {}
        for fix_key, table in self.tables.items():
            overrides = {}
            for row in range(table.rowCount()):
                text = table.item(row, COLUMN_OVERRIDE).text().strip()
                if text:
                    overrides[table.item(row, COLUMN_NAME).text()] = parse_value(text)
            if overrides:
                params[fix_key] = overrides
        return params
