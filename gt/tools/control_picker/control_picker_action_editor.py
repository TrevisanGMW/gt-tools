"""
Control Picker Action Editor

Widgets to list, add, edit, reorder, import and export picker actions. Parameter editors are generated from
each action type's parameter specs, so new action types get an editor automatically.
Widgets only; Maya data (selection, channel box) is provided through optional callbacks.
"""

import os

from gt.core.control_picker import picker_actions
from gt.core.control_picker import picker_constants as core_constants
from gt.core.control_picker import picker_serialization
from gt.tools.control_picker import control_picker_widgets as widgets
from gt.ui.line_text_widget import LineTextWidget
from gt.ui.syntax_highlighter import PythonSyntaxHighlighter
import gt.ui.file_dialog as ui_file_dialog
import gt.ui.qt_import as ui_qt
import gt.ui.resource_library as ui_res_lib

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets

PYTHON_PLACEHOLDER = (
    "# Available names:\n"
    "#   cmds    -> maya.cmds\n"
    "#   picker  -> picker.targets, picker.namespace, picker.resolve('ctrl'), picker.select([...]),\n"
    "#              picker.key(trs_only=True), picker.set_layer_visible('Tweakers'), picker.feedback('text'),\n"
    "#              picker.set_components_visible(['L Fingers', 'R Fingers'], visible=None)  # None toggles\n"
    "#   env     -> resolved variables, e.g. env['picker-dir']\n"
)


def get_action_icon(action_type_key):
    """Gets the icon of an action type.

    Args:
        action_type_key (str): Action type key.

    Returns:
        QIcon: Icon (empty when unknown).
    """
    action_type_object = picker_actions.get_action_type(action_type_key)
    icon_path = getattr(ui_res_lib.Icon, action_type_object.icon_name, "") if action_type_object else ""
    return QtGui.QIcon(icon_path) if icon_path else QtGui.QIcon()


class ActionEditDialog(QtWidgets.QDialog):
    """Edits one action: label, trigger, options and type parameters."""

    def __init__(self, action, parent=None, hooks=None, allow_click_triggers=True):
        """Initializes the dialog.

        Args:
            action (PickerAction): Action to edit (a copy is edited; read ``get_action`` after accepting).
            parent (QWidget, optional): Parent widget.
            hooks (dict, optional): Callbacks: "get_selection" -> list of names,
                "get_channel_box" -> list of attributes, "get_switch_types" -> list, "test_run" -> callable(action).
            allow_click_triggers (bool, optional): False for canvas menu actions (menu trigger only).
        """
        super().__init__(parent)
        self.action = action.duplicate()
        self.action.id = action.id
        self.hooks = dict(hooks or {})
        self.allow_click_triggers = allow_click_triggers
        self.parameter_widgets = {}
        self.setWindowTitle("Edit Action")
        self.resize(560, 520)
        layout = QtWidgets.QVBoxLayout(self)
        form_layout = widgets.create_form_layout()
        self.label_field = QtWidgets.QLineEdit(self.action.label)
        self.label_field.setPlaceholderText(self.action.get_label())
        widgets.build_form_row(form_layout, "Label", self.label_field, "Text shown in menus and lists.")
        self.type_combo = QtWidgets.QComboBox()
        for action_type_object in picker_actions.get_action_types():
            self.type_combo.addItem(
                get_action_icon(action_type_object.key), action_type_object.label, action_type_object.key
            )
        self.type_combo.setCurrentIndex(max(0, self.type_combo.findData(self.action.type)))
        self.type_combo.currentIndexChanged.connect(self.on_type_changed)
        widgets.build_form_row(form_layout, "Type", self.type_combo)
        self.description_label = QtWidgets.QLabel("")
        self.description_label.setWordWrap(True)
        self.description_label.setStyleSheet("color: rgb(160, 160, 160);")
        form_layout.addRow("", self.description_label)
        form_layout.addRow("", self.build_trigger_row())
        form_layout.addRow("", self.build_options_row())
        layout.addLayout(form_layout)
        self.parameters_group = QtWidgets.QGroupBox("Parameters")
        self.parameters_layout = QtWidgets.QVBoxLayout(self.parameters_group)
        layout.addWidget(self.parameters_group, 1)
        self.status_label = QtWidgets.QLabel("")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        layout.addLayout(self.build_bottom_buttons())
        self.rebuild_parameters()

    # ------------------------------------------------------------------ Build
    def build_trigger_row(self):
        """Builds the trigger controls.

        Returns:
            QWidget: Row widget.
        """
        row_widget = QtWidgets.QWidget()
        row_layout = QtWidgets.QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addWidget(QtWidgets.QLabel("Trigger"))
        self.trigger_combo = QtWidgets.QComboBox()
        for trigger in core_constants.ACTION_TRIGGERS:
            if trigger != core_constants.TRIGGER_MENU and not self.allow_click_triggers:
                continue
            self.trigger_combo.addItem(core_constants.ACTION_TRIGGER_LABELS[trigger], trigger)
        self.trigger_combo.setCurrentIndex(max(0, self.trigger_combo.findData(self.action.trigger.get("event"))))
        self.trigger_combo.setToolTip(
            "Right-Click Menu: listed in the element's right-click menu.\n"
            "Click / Double Click: runs when the element is clicked with the chosen modifier keys."
        )
        self.trigger_combo.currentIndexChanged.connect(self.update_modifier_state)
        row_layout.addWidget(self.trigger_combo)
        self.modifier_checkboxes = {}
        for modifier in core_constants.MODIFIER_KEYS:
            checkbox = QtWidgets.QCheckBox(modifier.capitalize())
            checkbox.setChecked(bool(self.action.trigger.get(modifier)))
            self.modifier_checkboxes[modifier] = checkbox
            row_layout.addWidget(checkbox)
        row_layout.addStretch()
        self.update_modifier_state()
        return row_widget

    def build_options_row(self):
        """Builds the enabled/undo/deferred options.

        Returns:
            QWidget: Row widget.
        """
        row_widget = QtWidgets.QWidget()
        row_layout = QtWidgets.QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 0, 0, 0)
        self.enabled_checkbox = QtWidgets.QCheckBox("Enabled")
        self.enabled_checkbox.setChecked(self.action.enabled)
        self.enabled_checkbox.setToolTip("Disabled actions never run and are hidden from menus.")
        self.undo_checkbox = QtWidgets.QCheckBox("Single Undo Step")
        self.undo_checkbox.setChecked(self.action.undo == core_constants.UNDO_SINGLE_CHUNK)
        self.undo_checkbox.setToolTip("Groups everything the action does into one Maya undo step.")
        self.deferred_checkbox = QtWidgets.QCheckBox("Run Deferred")
        self.deferred_checkbox.setChecked(self.action.deferred)
        self.deferred_checkbox.setToolTip("Runs the action after Maya finishes its current work (evalDeferred).")
        for checkbox in (self.enabled_checkbox, self.undo_checkbox, self.deferred_checkbox):
            row_layout.addWidget(checkbox)
        row_layout.addStretch()
        return row_widget

    def build_bottom_buttons(self):
        """Builds Test Run and OK/Cancel buttons.

        Returns:
            QHBoxLayout: Layout.
        """
        bottom_layout = QtWidgets.QHBoxLayout()
        self.test_button = QtWidgets.QPushButton("Test Run")
        self.test_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.ui_play))
        self.test_button.setToolTip("Runs the action now with the current settings on the active rig.")
        self.test_button.setEnabled("test_run" in self.hooks)
        self.test_button.clicked.connect(self.test_run)
        bottom_layout.addWidget(self.test_button)
        bottom_layout.addStretch()
        button_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        button_box.accepted.connect(self.accept_if_valid)
        button_box.rejected.connect(self.reject)
        bottom_layout.addWidget(button_box)
        return bottom_layout

    def update_modifier_state(self):
        """Enables modifier checkboxes only for click triggers."""
        is_click = self.trigger_combo.currentData() != core_constants.TRIGGER_MENU
        for checkbox in self.modifier_checkboxes.values():
            checkbox.setEnabled(is_click)

    def on_type_changed(self):
        """Resets parameters to the new type defaults, keeping compatible values."""
        old_parameters = self.read_parameters()
        action_type_object = picker_actions.get_action_type(self.type_combo.currentData())
        self.action.type = action_type_object.key
        new_parameters = action_type_object.get_default_parameters()
        for key in new_parameters:
            if key in old_parameters:
                new_parameters[key] = old_parameters[key]
        self.action.parameters = new_parameters
        self.label_field.setPlaceholderText(action_type_object.label)
        self.rebuild_parameters()

    def rebuild_parameters(self):
        """Rebuilds parameter editors from the type specs."""
        while self.parameters_layout.count():
            item = self.parameters_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                widgets_to_delete = [item.layout().itemAt(index).widget() for index in range(item.layout().count())]
                for widget in widgets_to_delete:
                    if widget:
                        widget.deleteLater()
        self.parameter_widgets = {}
        action_type_object = picker_actions.get_action_type(self.action.type)
        self.description_label.setText(action_type_object.description if action_type_object else "")
        if not action_type_object:
            return
        form_layout = widgets.create_form_layout()
        container = QtWidgets.QWidget()
        container.setLayout(form_layout)
        self.parameters_layout.addWidget(container, 1)
        for spec in action_type_object.parameter_specs:
            value = self.action.parameters.get(spec["key"], spec["default"])
            editor = self.create_parameter_editor(spec, value)
            if spec["type"] == "code":
                form_layout.addRow(editor)
            else:
                widgets.build_form_row(form_layout, spec["label"], editor, spec.get("tooltip", ""))
        if not action_type_object.parameter_specs:
            form_layout.addRow(QtWidgets.QLabel("This action has no parameters."))

    def create_parameter_editor(self, spec, value):
        """Creates an editor for one parameter.

        Args:
            spec (dict): Parameter spec.
            value (object): Current value.

        Returns:
            QWidget: Editor.
        """
        value_type = spec["type"]
        if value_type == "bool":
            editor = QtWidgets.QCheckBox()
            editor.setChecked(bool(value))
            getter = editor.isChecked
        elif value_type == "int":
            editor = QtWidgets.QSpinBox()
            editor.setRange(-1000000, 1000000)
            editor.setValue(int(value or 0))
            getter = editor.value
        elif value_type == "float":
            editor = widgets.create_double_spin(decimals=3)
            editor.setValue(float(value or 0.0))
            getter = editor.value
        elif value_type == "enum":
            editor = QtWidgets.QComboBox()
            for option_value, option_label in spec["options"]:
                editor.addItem(option_label, option_value)
            editor.setCurrentIndex(max(0, editor.findData(value)))
            getter = editor.currentData
        elif value_type == "list":
            editor, getter = self.create_list_editor(spec, value)
        elif value_type == "code":
            editor, getter = self.create_code_editor(value)
        elif value_type == "path":
            editor, getter = self.create_path_editor(value)
        elif value_type == "attribute":
            editor, getter = self.create_attribute_editor(value)
        else:
            editor = QtWidgets.QLineEdit(str(value if value is not None else ""))
            getter = editor.text
        self.parameter_widgets[spec["key"]] = getter
        return editor

    def create_list_editor(self, spec, value):
        """Creates a string list editor (targets, limbs, attributes).

        Args:
            spec (dict): Parameter spec.
            value (list): Current items.

        Returns:
            tuple: (QWidget, getter callable).
        """
        list_editor = widgets.StringListEditor(placeholder="Type values (comma separated)...")
        list_editor.set_items(value or [])
        if spec["key"] == "targets" and "get_selection" in self.hooks:
            add_button = QtWidgets.QPushButton("Add Selected")
            add_button.setToolTip("Adds the selected Maya nodes without namespaces.")
            add_button.clicked.connect(lambda checked=False: list_editor.add_items(self.hooks["get_selection"]()))
            list_editor.button_layout.addWidget(add_button)
        if spec["key"] == "switch_types" and "get_switch_types" in self.hooks:
            switch_button = QtWidgets.QPushButton("Pick...")
            switch_button.setToolTip("Pick from the switch types defined in gt.core.rig_switch.")
            switch_button.clicked.connect(
                lambda checked=False: self.show_choice_menu(
                    switch_button, self.hooks["get_switch_types"](), list_editor
                )
            )
            list_editor.button_layout.addWidget(switch_button)
        if spec["key"] == "attributes" and "get_channel_box" in self.hooks:
            channel_button = QtWidgets.QPushButton("From Channel Box")
            channel_button.clicked.connect(lambda checked=False: list_editor.add_items(self.hooks["get_channel_box"]()))
            list_editor.button_layout.addWidget(channel_button)
        return list_editor, list_editor.get_items

    def show_choice_menu(self, anchor_widget, choices, list_editor):
        """Shows a menu of choices that are appended to a list editor.

        Args:
            anchor_widget (QWidget): Widget the menu opens below.
            choices (list): Choice strings.
            list_editor (StringListEditor): Destination.
        """
        menu = QtWidgets.QMenu(self)
        if not choices:
            menu.addAction("No switch types available (Maya only)").setEnabled(False)
        for choice in choices:
            menu_action = menu.addAction(get_action_icon(core_constants.ACTION_FK_IK_SWITCH), choice)
            menu_action.triggered.connect(lambda checked=False, text=choice: list_editor.add_items([text]))
        widgets.exec_menu(menu, anchor_widget.mapToGlobal(anchor_widget.rect().bottomLeft()))

    def create_code_editor(self, value):
        """Creates the Python code editor with import/export buttons.

        Args:
            value (str): Code.

        Returns:
            tuple: (QWidget, getter callable).
        """
        container = QtWidgets.QWidget()
        container_layout = QtWidgets.QVBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        code_widget = LineTextWidget(parent=container, text_edit=QtWidgets.QTextEdit())
        text_edit = code_widget.get_text_edit()
        text_edit.setPlainText(str(value or ""))
        text_edit.setPlaceholderText(PYTHON_PLACEHOLDER)
        self.highlighter = PythonSyntaxHighlighter(text_edit.document())
        container_layout.addWidget(code_widget, 1)
        button_layout = QtWidgets.QHBoxLayout()
        import_button = QtWidgets.QPushButton("Import .py")
        import_button.setToolTip("Replaces the code with the content of a Python file.")
        import_button.clicked.connect(lambda checked=False: self.import_code(text_edit))
        export_button = QtWidgets.QPushButton("Export .py")
        export_button.setToolTip("Saves the code to a Python file.")
        export_button.clicked.connect(lambda checked=False: self.export_code(text_edit))
        button_layout.addStretch()
        button_layout.addWidget(import_button)
        button_layout.addWidget(export_button)
        container_layout.addLayout(button_layout)
        container.setMinimumHeight(240)
        return container, text_edit.toPlainText

    def create_path_editor(self, value):
        """Creates a path field with a browse button.

        Args:
            value (str): Path.

        Returns:
            tuple: (QWidget, getter callable).
        """
        container = QtWidgets.QWidget()
        container_layout = QtWidgets.QHBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        path_field = QtWidgets.QLineEdit(str(value or ""))
        path_field.setPlaceholderText("{picker-dir}/scripts/my_script.py")
        browse_button = QtWidgets.QPushButton("...")
        browse_button.setFixedWidth(28)

        def browse_path():
            """Browses for a file and collapses it into variables when possible."""
            file_path = ui_file_dialog.file_dialog(
                caption="Select Script", file_filter=core_constants.PYTHON_FILE_FILTER
            )
            if file_path:
                collapse = self.hooks.get("collapse_path")
                path_field.setText(collapse(file_path) if collapse else file_path)

        browse_button.clicked.connect(lambda checked=False: browse_path())
        container_layout.addWidget(path_field, 1)
        container_layout.addWidget(browse_button)
        return container, path_field.text

    def create_attribute_editor(self, value):
        """Creates an attribute field with a channel box button.

        Args:
            value (str): Attribute name.

        Returns:
            tuple: (QWidget, getter callable).
        """
        container = QtWidgets.QWidget()
        container_layout = QtWidgets.QHBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        attribute_field = QtWidgets.QLineEdit(str(value or ""))
        attribute_field.setPlaceholderText("attributeName")
        container_layout.addWidget(attribute_field, 1)
        if "get_channel_box" in self.hooks:
            channel_button = QtWidgets.QPushButton("From Channel Box")
            channel_button.setToolTip("Uses the first attribute selected in the channel box.")

            def use_channel_box():
                """Copies the first selected channel box attribute."""
                attributes = self.hooks["get_channel_box"]()
                if attributes:
                    attribute_field.setText(attributes[0])

            channel_button.clicked.connect(lambda checked=False: use_channel_box())
            container_layout.addWidget(channel_button)
        return container, attribute_field.text

    # ------------------------------------------------------------------ Data
    def read_parameters(self):
        """Reads parameter values from the editors.

        Returns:
            dict: Parameters.
        """
        return {key: getter() for key, getter in self.parameter_widgets.items()}

    def get_action(self):
        """Builds the edited action.

        Returns:
            PickerAction: Edited action (same id as the original).
        """
        self.action.label = self.label_field.text().strip()
        self.action.type = self.type_combo.currentData()
        self.action.parameters = self.read_parameters()
        trigger = {"event": self.trigger_combo.currentData()}
        for modifier, checkbox in self.modifier_checkboxes.items():
            trigger[modifier] = checkbox.isChecked() and trigger["event"] != core_constants.TRIGGER_MENU
        self.action.trigger = trigger
        self.action.enabled = self.enabled_checkbox.isChecked()
        self.action.undo = (
            core_constants.UNDO_SINGLE_CHUNK if self.undo_checkbox.isChecked() else core_constants.UNDO_DEFAULT
        )
        self.action.deferred = self.deferred_checkbox.isChecked()
        return self.action

    def accept_if_valid(self):
        """Accepts the dialog when the parameters are valid."""
        issues = picker_actions.validate_action(self.get_action())
        if issues:
            self.status_label.setText(" ".join(issues))
            self.status_label.setStyleSheet("color: rgb(235, 110, 110);")
            return
        self.accept()

    def test_run(self):
        """Runs the edited action through the test hook."""
        result = self.hooks["test_run"](self.get_action())
        if result:
            is_failure = result.get("status") == picker_actions.STATUS_FAILED
            self.status_label.setText(result.get("message", ""))
            self.status_label.setStyleSheet(
                "color: rgb(235, 110, 110);" if is_failure else "color: rgb(130, 200, 130);"
            )

    def import_code(self, text_edit):
        """Loads code from a Python file.

        Args:
            text_edit (QTextEdit): Code editor.
        """
        file_path = ui_file_dialog.file_dialog(
            caption="Import Python Code", file_filter=core_constants.PYTHON_FILE_FILTER
        )
        if not file_path:
            return
        with open(file_path, "r", encoding="utf-8") as python_file:
            text_edit.setPlainText(python_file.read())

    def export_code(self, text_edit):
        """Saves the code to a Python file.

        Args:
            text_edit (QTextEdit): Code editor.
        """
        file_path = ui_file_dialog.file_dialog(
            caption="Export Python Code", write_mode=True, file_filter=core_constants.PYTHON_FILE_FILTER
        )
        if not file_path:
            return
        if not file_path.lower().endswith(core_constants.PYTHON_EXTENSION):
            file_path += core_constants.PYTHON_EXTENSION
        with open(file_path, "w", encoding="utf-8", newline="\n") as python_file:
            python_file.write(text_edit.toPlainText())
        self.status_label.setText(f'Exported "{file_path}".')


class ActionListWidget(QtWidgets.QWidget):
    """List of actions with add, edit, duplicate, reorder, import/export and test buttons."""

    actions_changed = QtCore.Signal(list)

    def __init__(self, parent=None, hooks=None, allow_click_triggers=True):
        """Initializes the widget.

        Args:
            parent (QWidget, optional): Parent widget.
            hooks (dict, optional): Callbacks passed to ActionEditDialog. "test_run" is also used by the list.
            allow_click_triggers (bool, optional): False for canvas menu actions.
        """
        super().__init__(parent)
        self.hooks = dict(hooks or {})
        self.allow_click_triggers = allow_click_triggers
        self.actions = []
        self.read_only = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self.list_widget = QtWidgets.QListWidget()
        self.list_widget.setMinimumHeight(70)
        self.list_widget.setMaximumHeight(160)
        self.list_widget.setIconSize(QtCore.QSize(18, 18))
        self.list_widget.itemDoubleClicked.connect(lambda item: self.edit_selected())
        self.list_widget.itemChanged.connect(self.on_item_changed)
        layout.addWidget(self.list_widget)
        button_layout = QtWidgets.QHBoxLayout()
        button_layout.setSpacing(2)
        self.add_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_add, "Add an action.", self.show_add_menu, size=16
        )
        self.edit_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_edit, "Edit the selected action.", self.edit_selected, size=16
        )
        self.duplicate_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_copy_text, "Duplicate the selected action.", self.duplicate_selected, size=16
        )
        self.up_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_arrow_up, "Move up.", lambda: self.move_selected(-1), size=16
        )
        self.down_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_arrow_down, "Move down.", lambda: self.move_selected(1), size=16
        )
        self.remove_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_trash, "Remove the selected action.", self.remove_selected, size=16
        )
        self.test_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_play, "Run the selected action now.", self.test_selected, size=16
        )
        self.import_button = widgets.create_icon_button(
            ui_res_lib.Icon.picker_import, "Import actions (.json export or .py file).", self.import_actions, size=16
        )
        self.export_button = widgets.create_icon_button(
            ui_res_lib.Icon.picker_export,
            "Export the selected actions (or all) to a file.",
            self.export_actions,
            size=16,
        )
        for button in (
            self.add_button,
            self.edit_button,
            self.duplicate_button,
            self.up_button,
            self.down_button,
            self.remove_button,
        ):
            button_layout.addWidget(button)
        button_layout.addStretch()
        for button in (self.test_button, self.import_button, self.export_button):
            button_layout.addWidget(button)
        layout.addLayout(button_layout)
        self.edit_only_buttons = [
            self.add_button,
            self.edit_button,
            self.duplicate_button,
            self.up_button,
            self.down_button,
            self.remove_button,
            self.import_button,
        ]

    def set_actions(self, actions, read_only=False):
        """Shows actions.

        Args:
            actions (list): PickerAction objects (copied).
            read_only (bool, optional): Disables editing (linked components).
        """
        self.actions = [picker_actions.PickerAction.from_dict(action.to_dict()) for action in actions or []]
        self.read_only = read_only
        for button in self.edit_only_buttons:
            button.setEnabled(not read_only)
        self.refresh_list()

    def refresh_list(self, select_row=None):
        """Redraws the list.

        Args:
            select_row (int, optional): Row selected after refresh.
        """
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for action in self.actions:
            item = QtWidgets.QListWidgetItem(
                get_action_icon(action.type),
                f"{action.get_label()}   [{picker_actions.describe_trigger(action.trigger)}]",
            )
            if not self.read_only:
                item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(QtCore.Qt.CheckState.Checked if action.enabled else QtCore.Qt.CheckState.Unchecked)
            issues = picker_actions.validate_action(action)
            tooltip_lines = (
                [picker_actions.get_action_type(action.type).description]
                if picker_actions.get_action_type(action.type)
                else []
            )
            if issues:
                item.setForeground(QtGui.QColor(235, 110, 110))
                tooltip_lines += issues
            elif not action.enabled:
                item.setForeground(QtGui.QColor(130, 130, 130))
            item.setToolTip("\n".join(tooltip_lines))
            self.list_widget.addItem(item)
        if select_row is not None and 0 <= select_row < self.list_widget.count():
            self.list_widget.setCurrentRow(select_row)
        self.list_widget.blockSignals(False)

    def on_item_changed(self, item):
        """Toggles enabled state from the check box.

        Args:
            item (QListWidgetItem): Changed item.
        """
        row_index = self.list_widget.row(item)
        if 0 <= row_index < len(self.actions):
            enabled = item.checkState() == QtCore.Qt.CheckState.Checked
            if self.actions[row_index].enabled != enabled:
                self.actions[row_index].enabled = enabled
                self.emit_changed(select_row=row_index)

    def emit_changed(self, select_row=None):
        """Refreshes the list and emits actions_changed.

        Args:
            select_row (int, optional): Row selected after refresh.
        """
        self.refresh_list(select_row=select_row)
        self.actions_changed.emit([picker_actions.PickerAction.from_dict(action.to_dict()) for action in self.actions])

    def get_selected_rows(self):
        """Gets selected rows.

        Returns:
            list: Row indices.
        """
        return sorted(self.list_widget.row(item) for item in self.list_widget.selectedItems())

    def show_add_menu(self):
        """Shows the action type menu and adds the chosen type."""
        menu = QtWidgets.QMenu(self)
        for action_type_object in picker_actions.get_action_types():
            menu_action = menu.addAction(get_action_icon(action_type_object.key), action_type_object.label)
            menu_action.setToolTip(action_type_object.description)
            menu_action.triggered.connect(lambda checked=False, key=action_type_object.key: self.add_action(key))
        widgets.exec_menu(menu, self.add_button.mapToGlobal(self.add_button.rect().bottomLeft()))

    def add_action(self, action_type_key):
        """Creates an action and opens its editor.

        Args:
            action_type_key (str): Action type key.
        """
        new_action = picker_actions.PickerAction(action_type_key)
        dialog = ActionEditDialog(new_action, self, hooks=self.hooks, allow_click_triggers=self.allow_click_triggers)
        if widgets.is_accepted(widgets.exec_dialog(dialog)):
            self.actions.append(dialog.get_action())
            self.emit_changed(select_row=len(self.actions) - 1)

    def edit_selected(self):
        """Opens the editor for the selected action."""
        rows = self.get_selected_rows()
        if not rows or self.read_only:
            return
        row_index = rows[0]
        dialog = ActionEditDialog(
            self.actions[row_index], self, hooks=self.hooks, allow_click_triggers=self.allow_click_triggers
        )
        if widgets.is_accepted(widgets.exec_dialog(dialog)):
            self.actions[row_index] = dialog.get_action()
            self.emit_changed(select_row=row_index)

    def duplicate_selected(self):
        """Duplicates selected actions."""
        rows = self.get_selected_rows()
        for row_index in reversed(rows):
            self.actions.insert(row_index + 1, self.actions[row_index].duplicate())
        if rows:
            self.emit_changed(select_row=rows[-1] + 1)

    def move_selected(self, direction):
        """Moves the selected action up or down.

        Args:
            direction (int): -1 moves up, 1 moves down.
        """
        rows = self.get_selected_rows()
        if not rows:
            return
        row_index = rows[0]
        new_index = row_index + direction
        if not 0 <= new_index < len(self.actions):
            return
        self.actions[row_index], self.actions[new_index] = self.actions[new_index], self.actions[row_index]
        self.emit_changed(select_row=new_index)

    def remove_selected(self):
        """Removes selected actions."""
        rows = self.get_selected_rows()
        for row_index in reversed(rows):
            self.actions.pop(row_index)
        if rows:
            self.emit_changed()

    def test_selected(self):
        """Runs the selected action through the test hook."""
        rows = self.get_selected_rows()
        if rows and "test_run" in self.hooks:
            self.hooks["test_run"](self.actions[rows[0]])

    def import_actions(self):
        """Imports actions from a JSON export or a Python file."""
        file_path = ui_file_dialog.file_dialog(
            caption="Import Actions",
            file_filter=f"{core_constants.ACTION_FILE_FILTER};;{core_constants.PYTHON_FILE_FILTER}",
        )
        if not file_path:
            return
        try:
            imported_actions = picker_serialization.import_actions_file(file_path)
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, "Import Actions", f"Unable to import actions:\n{error}")
            return
        self.actions.extend(imported_actions)
        self.emit_changed(select_row=len(self.actions) - 1)

    def export_actions(self):
        """Exports selected (or all) actions to a JSON file, or a Python action to a .py file."""
        rows = self.get_selected_rows()
        actions_to_export = [self.actions[row_index] for row_index in rows] or list(self.actions)
        if not actions_to_export:
            return
        file_filter = core_constants.ACTION_FILE_FILTER
        if len(actions_to_export) == 1 and actions_to_export[0].type == core_constants.ACTION_RUN_PYTHON:
            file_filter = f"{core_constants.ACTION_FILE_FILTER};;{core_constants.PYTHON_FILE_FILTER}"
        file_path = ui_file_dialog.file_dialog(caption="Export Actions", write_mode=True, file_filter=file_filter)
        if not file_path:
            return
        if not os.path.splitext(file_path)[1]:
            file_path += core_constants.ACTION_EXTENSION
        try:
            picker_serialization.export_actions_file(actions_to_export, file_path)
        except Exception as error:
            QtWidgets.QMessageBox.warning(self, "Export Actions", f"Unable to export actions:\n{error}")
