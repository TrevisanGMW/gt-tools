"""
Custom Variables Dialog

Reusable editor for custom ``{token}`` variables. Each variable has a literal value or a Python expression
("query") evaluated at use time. Tools pass a callback that evaluates one row so the dialog stays
independent from any tool model.

Import Line:
    from gt.ui.custom_variables_dialog import CustomVariablesDialog
"""

import json

import gt.core.env_vars as core_env_vars
import gt.ui.file_dialog as ui_file_dialog
import gt.ui.qt_import as ui_qt
import gt.ui.resource_library as ui_res_lib

COLUMN_NAME = 0
COLUMN_VALUE = 1
COLUMN_QUERY = 2
COLUMN_RUN = 3
COLUMN_DELETE = 4
EXPORT_KEY = "custom_variables"
ACCEPTED_IMPORT_KEYS = (EXPORT_KEY, "custom_environment_variables")

DEFAULT_EXAMPLES = [
    {
        "label": "Literal Path",
        "name": "{custom-path}",
        "value": "{project-dir}/images",
        "query": False,
        "tooltip": "A fixed value. Other variables can be used inside it.",
    },
    {
        "label": "Maya Selection",
        "name": "{maya-selection}",
        "value": "cmds.ls(selection=True)",
        "query": True,
        "tooltip": "Returns the current Maya selection when the variable is used.",
    },
    {
        "label": "Attribute Value",
        "name": "{custom-attr}",
        "value": "cmds.getAttr(env['namespace'] + ':rig.version') if env['namespace'] else ''",
        "query": True,
        "tooltip": "Reads an attribute. Earlier variables are available through env['name'].",
    },
]


def exec_menu(menu, position):
    """Shows a menu modally in both PySide2 and PySide6.

    Args:
        menu (QMenu): Menu to show.
        position (QPoint): Global position.

    Returns:
        QAction or None: Triggered action.
    """
    exec_function = getattr(menu, "exec", None) or getattr(menu, "exec_")
    return exec_function(position)


class CustomVariablesDialog(ui_qt.QtWidgets.QDialog):
    """Edits custom variable definitions ({name: {"value": str, "query": bool}})."""

    def __init__(
        self,
        definitions=None,
        parent=None,
        title="Custom Variables",
        description="",
        evaluate_callback=None,
        builtin_variables=None,
        builtin_descriptions=None,
        examples=None,
    ):
        """Initializes the dialog.

        Args:
            definitions (dict, optional): Existing definitions keyed by name.
            parent (QWidget, optional): Parent widget.
            title (str, optional): Window title.
            description (str, optional): Text shown above the table.
            evaluate_callback (callable, optional): Function ``(name, definitions) -> value`` used by the Run
                buttons. It receives every row so earlier variables can be resolved.
            builtin_variables (dict, optional): Built-in values listed in the "Built-in Variables" menu.
            builtin_descriptions (dict, optional): Descriptions for built-in variables keyed by "{name}".
            examples (list, optional): Example rows (dicts with label, name, value, query, tooltip).
        """
        super().__init__(parent)
        self.evaluate_callback = evaluate_callback
        self.builtin_variables = dict(builtin_variables or {})
        self.builtin_descriptions = dict(builtin_descriptions or {})
        self.examples = list(examples if examples is not None else DEFAULT_EXAMPLES)
        self._menus = []
        self.setWindowTitle(title)
        self.setMinimumSize(700, 360)
        self.resize(820, 440)
        layout = ui_qt.QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        description_label = ui_qt.QtWidgets.QLabel(
            description
            or "Variables use the {name} format. Query values are Python expressions evaluated when the "
            "variable is used, with cmds, json, import_module and env (earlier values) available."
        )
        description_label.setWordWrap(True)
        layout.addWidget(description_label)
        self.variable_table = ui_qt.QtWidgets.QTableWidget()
        self.variable_table.setColumnCount(5)
        self.variable_table.setHorizontalHeaderLabels(["Variable", "Value / Python Expression", "Query", "Run", ""])
        self.variable_table.setAlternatingRowColors(True)
        self.variable_table.verticalHeader().setVisible(False)
        header = self.variable_table.horizontalHeader()
        header.setSectionResizeMode(COLUMN_VALUE, ui_qt.QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.variable_table.setColumnWidth(COLUMN_NAME, 170)
        self.variable_table.setColumnWidth(COLUMN_QUERY, 55)
        self.variable_table.setColumnWidth(COLUMN_RUN, 42)
        self.variable_table.setColumnWidth(COLUMN_DELETE, 36)
        layout.addWidget(self.variable_table, 1)
        layout.addLayout(self.build_button_row())
        self.status_label = ui_qt.QtWidgets.QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setTextInteractionFlags(ui_qt.QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status_label)
        dialog_buttons = ui_qt.QtWidgets.QDialogButtonBox(
            ui_qt.QtWidgets.QDialogButtonBox.StandardButton.Save
            | ui_qt.QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        dialog_buttons.accepted.connect(self.accept_if_valid)
        dialog_buttons.rejected.connect(self.reject)
        layout.addWidget(dialog_buttons)
        for name, definition in (definitions or {}).items():
            definition = definition if isinstance(definition, dict) else {"value": definition, "query": False}
            self.add_variable_row(name, definition.get("value", ""), bool(definition.get("query")))

    # ------------------------------------------------------------------ Build
    def build_button_row(self):
        """Builds the buttons above the status line.

        Returns:
            QHBoxLayout: Button layout.
        """
        button_layout = ui_qt.QtWidgets.QHBoxLayout()
        add_button = ui_qt.QtWidgets.QPushButton("Add Variable")
        add_button.setToolTip("Adds an empty variable row.")
        add_button.clicked.connect(lambda: self.add_variable_row())
        examples_button = ui_qt.QtWidgets.QPushButton("Examples  ▼")
        examples_button.setToolTip("Adds a pre-filled example row.")
        examples_button.clicked.connect(lambda: self.show_examples_menu(examples_button))
        builtin_button = ui_qt.QtWidgets.QPushButton("Built-in Variables  ▼")
        builtin_button.setToolTip("Lists variables that are always available. Click one to copy its token.")
        builtin_button.clicked.connect(lambda: self.show_builtin_menu(builtin_button))
        builtin_button.setEnabled(bool(self.builtin_variables))
        import_button = ui_qt.QtWidgets.QPushButton("Import")
        import_button.setToolTip("Imports variables from a JSON file. Existing names are skipped.")
        import_button.clicked.connect(self.import_variables)
        export_button = ui_qt.QtWidgets.QPushButton("Export")
        export_button.setToolTip("Exports these variables to a JSON file.")
        export_button.clicked.connect(self.export_variables)
        for button in (add_button, examples_button, builtin_button):
            button_layout.addWidget(button)
        button_layout.addStretch()
        button_layout.addWidget(import_button)
        button_layout.addWidget(export_button)
        return button_layout

    def add_variable_row(self, name="", value="", query=False):
        """Adds a variable row.

        Args:
            name (str, optional): Variable name (braces are added when missing).
            value (str, optional): Value or Python expression.
            query (bool, optional): Whether the value is a Python expression.

        Returns:
            int: Row index.
        """
        row_index = self.variable_table.rowCount()
        self.variable_table.insertRow(row_index)
        name_item = ui_qt.QtWidgets.QTableWidgetItem(core_env_vars.format_key(name) if name else "{}")
        self.variable_table.setItem(row_index, COLUMN_NAME, name_item)
        self.variable_table.setItem(row_index, COLUMN_VALUE, ui_qt.QtWidgets.QTableWidgetItem(str(value)))
        query_checkbox = ui_qt.QtWidgets.QCheckBox()
        query_checkbox.setChecked(bool(query))
        query_checkbox.setToolTip("When checked, the value is a Python expression evaluated at use time.")
        query_container = ui_qt.QtWidgets.QWidget()
        query_layout = ui_qt.QtWidgets.QHBoxLayout(query_container)
        query_layout.setContentsMargins(0, 0, 0, 0)
        query_layout.setAlignment(ui_qt.QtCore.Qt.AlignmentFlag.AlignCenter)
        query_layout.addWidget(query_checkbox)
        self.variable_table.setCellWidget(row_index, COLUMN_QUERY, query_container)
        run_button = ui_qt.QtWidgets.QToolButton()
        run_button.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_play))
        run_button.setToolTip("Evaluates this variable now and shows the result below.")
        run_button.setEnabled(self.evaluate_callback is not None)
        run_button.clicked.connect(
            lambda checked=False, button=run_button: self.run_row(self.find_row(button, COLUMN_RUN))
        )
        self.variable_table.setCellWidget(row_index, COLUMN_RUN, run_button)
        delete_button = ui_qt.QtWidgets.QToolButton()
        delete_button.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_trash))
        delete_button.setToolTip("Removes this variable.")
        delete_button.clicked.connect(
            lambda checked=False, button=delete_button: self.variable_table.removeRow(
                self.find_row(button, COLUMN_DELETE)
            )
        )
        self.variable_table.setCellWidget(row_index, COLUMN_DELETE, delete_button)
        return row_index

    def find_row(self, widget, column):
        """Finds the row of a cell widget.

        Args:
            widget (QWidget): Cell widget.
            column (int): Column index.

        Returns:
            int: Row index (-1 when not found).
        """
        for row_index in range(self.variable_table.rowCount()):
            if self.variable_table.cellWidget(row_index, column) is widget:
                return row_index
        return -1

    def show_examples_menu(self, anchor_button):
        """Shows the examples menu.

        Args:
            anchor_button (QWidget): Button the menu opens below.
        """
        menu = ui_qt.QtWidgets.QMenu(self)
        self._menus = [menu]
        for example in self.examples:
            action = menu.addAction(example.get("label", example.get("name", "")))
            action.setToolTip(example.get("tooltip", ""))
            action.triggered.connect(
                lambda checked=False, item=example: self.add_variable_row(item["name"], item["value"], item["query"])
            )
        exec_menu(menu, anchor_button.mapToGlobal(anchor_button.rect().bottomLeft()))

    def show_builtin_menu(self, anchor_button):
        """Shows built-in variables; clicking one copies its token.

        Args:
            anchor_button (QWidget): Button the menu opens below.
        """
        menu = ui_qt.QtWidgets.QMenu(self)
        self._menus = [menu]
        for key, value in self.builtin_variables.items():
            token = core_env_vars.format_key(key)
            action = menu.addAction(f"{token}   =   {value or '(empty)'}")
            action.setToolTip(self.builtin_descriptions.get(token, ""))
            action.triggered.connect(lambda checked=False, text=token: self.copy_token(text))
        exec_menu(menu, anchor_button.mapToGlobal(anchor_button.rect().bottomLeft()))

    def copy_token(self, token):
        """Copies a token to the clipboard.

        Args:
            token (str): Token text.
        """
        ui_qt.QtWidgets.QApplication.clipboard().setText(token)
        self.set_status(f"Copied {token} to the clipboard.")

    # ------------------------------------------------------------------ Data
    def get_row_definition(self, row_index):
        """Reads one row.

        Args:
            row_index (int): Row index.

        Returns:
            tuple: (normalized name, {"value": str, "query": bool}).
        """
        name_item = self.variable_table.item(row_index, COLUMN_NAME)
        value_item = self.variable_table.item(row_index, COLUMN_VALUE)
        query_container = self.variable_table.cellWidget(row_index, COLUMN_QUERY)
        query_checkbox = query_container.findChild(ui_qt.QtWidgets.QCheckBox) if query_container else None
        name = core_env_vars.normalize_key(name_item.text() if name_item else "")
        return name, {
            "value": value_item.text() if value_item else "",
            "query": bool(query_checkbox and query_checkbox.isChecked()),
        }

    def get_definitions(self):
        """Gets every valid definition in table order.

        Returns:
            dict: Definitions keyed by normalized name.
        """
        definitions = {}
        for row_index in range(self.variable_table.rowCount()):
            name, definition = self.get_row_definition(row_index)
            if name and core_env_vars.is_valid_variable_name(name):
                definitions[name] = definition
        return definitions

    def validate(self):
        """Validates names (format and duplicates).

        Returns:
            list: Readable issues.
        """
        issues = []
        seen_names = set()
        reserved_names = {core_env_vars.normalize_key(key) for key in self.builtin_variables}
        for row_index in range(self.variable_table.rowCount()):
            name, _ = self.get_row_definition(row_index)
            if not name or not core_env_vars.is_valid_variable_name(name):
                issues.append(f"Row {row_index + 1}: use letters, numbers, '-' or '_' inside braces.")
            elif name in seen_names:
                issues.append(f'Row {row_index + 1}: "{{{name}}}" is defined twice.')
            elif name in reserved_names:
                issues.append(f'Row {row_index + 1}: "{{{name}}}" is a built-in variable.')
            seen_names.add(name)
        return issues

    def accept_if_valid(self):
        """Accepts the dialog when every row is valid."""
        issues = self.validate()
        if issues:
            self.set_status("\n".join(issues), is_error=True)
            return
        self.accept()

    def run_row(self, row_index):
        """Evaluates one row through the callback.

        Args:
            row_index (int): Row index.
        """
        if row_index < 0 or not self.evaluate_callback:
            return
        name, _ = self.get_row_definition(row_index)
        definitions = {}
        for index in range(row_index + 1):
            row_name, row_definition = self.get_row_definition(index)
            if row_name:
                definitions[row_name] = row_definition
        try:
            result = self.evaluate_callback(name, definitions)
            self.set_status(f"{{{name}}} = {result!r}")
            print(f"[Custom Variables] {{{name}}} = {result!r}")
        except Exception as error:
            self.set_status(f"{{{name}}} failed: {error}", is_error=True)

    def set_status(self, text, is_error=False):
        """Shows a status message.

        Args:
            text (str): Message.
            is_error (bool, optional): Shows the message in red when True.
        """
        self.status_label.setText(text)
        self.status_label.setStyleSheet("color: rgb(235, 110, 110);" if is_error else "")

    def import_variables(self):
        """Imports variables from a JSON file, skipping names that already exist."""
        file_path = ui_file_dialog.file_dialog(caption="Import Variables", file_filter="JSON (*.json)")
        if not file_path:
            return
        try:
            with open(file_path, "r", encoding="utf-8") as json_file:
                data = json.load(json_file)
            imported_definitions = None
            for key in ACCEPTED_IMPORT_KEYS:
                if isinstance(data, dict) and isinstance(data.get(key), dict):
                    imported_definitions = data[key]
                    break
            if imported_definitions is None:
                raise ValueError("No variables found in the file.")
        except Exception as error:
            self.set_status(f"Unable to import variables: {error}", is_error=True)
            return
        existing_names = set(self.get_definitions())
        added_count = 0
        for name, definition in imported_definitions.items():
            if core_env_vars.normalize_key(name) in existing_names:
                continue
            definition = definition if isinstance(definition, dict) else {"value": definition, "query": False}
            self.add_variable_row(name, definition.get("value", ""), bool(definition.get("query")))
            added_count += 1
        self.set_status(f"Imported {added_count} variable(s).")

    def export_variables(self):
        """Exports the variables to a JSON file."""
        file_path = ui_file_dialog.file_dialog(caption="Export Variables", write_mode=True, file_filter="JSON (*.json)")
        if not file_path:
            return
        try:
            with open(file_path, "w", encoding="utf-8") as json_file:
                json.dump({"version": 1, EXPORT_KEY: self.get_definitions()}, json_file, indent=2)
            self.set_status(f'Exported {len(self.get_definitions())} variable(s) to "{file_path}".')
        except Exception as error:
            self.set_status(f"Unable to export variables: {error}", is_error=True)
