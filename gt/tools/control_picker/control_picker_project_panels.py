"""
Control Picker Component and Project Panels

Inspector tabs for the selected component (instance settings, source file) and for the project
(name, views, palette, layers, mirror rules, variables and canvas menu actions).
Like the element inspector, these panels only emit changes; the controller applies them under undo.
"""

import copy

from gt.core.control_picker import picker_constants as core_constants
from gt.core.control_picker import picker_project
from gt.core.control_picker.picker_element import new_id
from gt.tools.control_picker import control_picker_action_editor as action_editor
from gt.tools.control_picker import control_picker_widgets as widgets
from gt.ui.collapsible_section import CollapsibleSection
from gt.ui.color_swatch_button import ColorSwatchButton
import gt.ui.qt_import as ui_qt
import gt.ui.resource_library as ui_res_lib

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets

REQUEST_MAKE_LOCAL = "component_make_local"
REQUEST_EXPORT_COMPONENT = "component_export"
REQUEST_RELOAD_COMPONENT = "component_reload"
REQUEST_RELINK_COMPONENT = "component_relink"
REQUEST_EDIT_VARIABLES = "project_variables"
REQUEST_IMPORT_PALETTE = "palette_import"
REQUEST_EXPORT_PALETTE = "palette_export"
PATH_STATUS_STYLES = {
    "found": ("rgb(120, 200, 120)", "Found"),
    "missing": ("rgb(235, 110, 110)", "Not found"),
    "unresolved": ("rgb(235, 170, 80)", "Cannot resolve"),
    "empty": ("rgb(235, 110, 110)", "No path"),
}
COMPONENT_PATH_TOOLTIP = (
    "Path of the linked .pickercomp file. It can use {variables}, resolved every time the picker loads:\n"
    "  {picker-dir}/components/arm.pickercomp    next to the .picker file\n"
    "  {rig-components}/arm.pickercomp           a Picker Variable (saved with the picker)\n"
    "  {RIG_COMPONENTS}/arm.pickercomp           an environment variable set by your pipeline\n"
    "  $RIG_COMPONENTS/arm.pickercomp            same, shell style\n"
    "Relative paths start at the .picker file folder. Press Enter to apply; the file loads when found.\n"
    "When it is not found, the copy stored with the picker or scene is used and the outliner shows a badge."
)


def create_small_table(column_labels, stretch_column=0):
    """Creates a compact table widget.

    Args:
        column_labels (list): Header labels.
        stretch_column (int, optional): Column that stretches.

    Returns:
        QTableWidget: Table.
    """
    table = QtWidgets.QTableWidget(0, len(column_labels))
    table.setHorizontalHeaderLabels(column_labels)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(24)
    table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
    table.setMinimumHeight(80)
    table.setMaximumHeight(180)
    header = table.horizontalHeader()
    for column_index in range(len(column_labels)):
        mode = (
            QtWidgets.QHeaderView.ResizeMode.Stretch
            if column_index == stretch_column
            else QtWidgets.QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(column_index, mode)
    return table


class RuleTableWidget(QtWidgets.QWidget):
    """Ordered search/replace rules."""

    rules_changed = QtCore.Signal(list)

    def __init__(self, parent=None, search_placeholder="L_", replace_placeholder="R_"):
        """Initializes the widget.

        Args:
            parent (QWidget, optional): Parent widget.
            search_placeholder (str, optional): Example search text.
            replace_placeholder (str, optional): Example replace text.
        """
        super().__init__(parent)
        self.loading = False
        self.search_placeholder = search_placeholder
        self.replace_placeholder = replace_placeholder
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self.table = create_small_table(["Search", "Replace"], stretch_column=0)
        self.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(lambda item: self.emit_rules())
        layout.addWidget(self.table)
        button_layout = QtWidgets.QHBoxLayout()
        button_layout.addStretch()
        button_layout.addWidget(
            widgets.create_icon_button(ui_res_lib.Icon.ui_add, "Add a rule.", self.add_rule, size=14)
        )
        button_layout.addWidget(
            widgets.create_icon_button(ui_res_lib.Icon.ui_arrow_up, "Move up.", lambda: self.move_rule(-1), size=14)
        )
        button_layout.addWidget(
            widgets.create_icon_button(ui_res_lib.Icon.ui_arrow_down, "Move down.", lambda: self.move_rule(1), size=14)
        )
        button_layout.addWidget(
            widgets.create_icon_button(ui_res_lib.Icon.ui_trash, "Remove the selected rule.", self.remove_rule, size=14)
        )
        layout.addLayout(button_layout)

    def set_rules(self, rules):
        """Shows rules without emitting.

        Args:
            rules (list): Rules {"search", "replace"}.
        """
        self.loading = True
        self.table.setRowCount(0)
        for rule in rules or []:
            self.append_row(rule.get("search", ""), rule.get("replace", ""))
        self.loading = False

    def append_row(self, search_text, replace_text):
        """Appends a row.

        Args:
            search_text (str): Search text.
            replace_text (str): Replace text.
        """
        row_index = self.table.rowCount()
        self.table.insertRow(row_index)
        self.table.setItem(row_index, 0, QtWidgets.QTableWidgetItem(search_text))
        self.table.setItem(row_index, 1, QtWidgets.QTableWidgetItem(replace_text))

    def get_rules(self):
        """Reads rules, skipping empty search values.

        Returns:
            list: Rules.
        """
        rules = []
        for row_index in range(self.table.rowCount()):
            search_item = self.table.item(row_index, 0)
            replace_item = self.table.item(row_index, 1)
            search_text = search_item.text() if search_item else ""
            if search_text:
                rules.append({"search": search_text, "replace": replace_item.text() if replace_item else ""})
        return rules

    def emit_rules(self):
        """Emits rules_changed unless loading."""
        if not self.loading:
            self.rules_changed.emit(self.get_rules())

    def add_rule(self):
        """Adds an example rule and starts editing it."""
        self.loading = True
        self.append_row(self.search_placeholder, self.replace_placeholder)
        self.loading = False
        self.table.setCurrentCell(self.table.rowCount() - 1, 0)
        self.table.editItem(self.table.item(self.table.rowCount() - 1, 0))
        self.emit_rules()

    def move_rule(self, direction):
        """Moves the current rule.

        Args:
            direction (int): -1 up, 1 down.
        """
        rules = self.get_rules()
        row_index = self.table.currentRow()
        new_index = row_index + direction
        if not (0 <= row_index < len(rules) and 0 <= new_index < len(rules)):
            return
        rules[row_index], rules[new_index] = rules[new_index], rules[row_index]
        self.set_rules(rules)
        self.table.setCurrentCell(new_index, 0)
        self.emit_rules()

    def remove_rule(self):
        """Removes the current rule."""
        row_index = self.table.currentRow()
        if row_index < 0:
            return
        self.table.removeRow(row_index)
        self.emit_rules()


class ComponentPanel(QtWidgets.QWidget):
    """Settings of the selected component."""

    value_changed = QtCore.Signal(str, object)
    request_triggered = QtCore.Signal(str)

    def __init__(self, parent=None):
        """Initializes the panel.

        Args:
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.loading = False
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        self.empty_label = QtWidgets.QLabel("Select a component in the outliner.")
        self.empty_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet("color: rgb(140, 140, 140); padding: 20px;")
        main_layout.addWidget(self.empty_label)
        self.content_widget = QtWidgets.QWidget()
        content_layout = QtWidgets.QVBoxLayout(self.content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        main_layout.addWidget(self.content_widget)
        main_layout.addStretch()
        content_layout.addWidget(self.build_general_section())
        content_layout.addWidget(self.build_instance_section())
        content_layout.addWidget(self.build_source_section())

    def emit_value(self, key, value):
        """Emits a change unless loading.

        Args:
            key (str): Component attribute.
            value (object): New value.
        """
        if not self.loading:
            self.value_changed.emit(key, value)

    def build_general_section(self):
        """Builds name, view and enabled fields.

        Returns:
            CollapsibleSection: Section.
        """
        section = CollapsibleSection("Component")
        form_layout = widgets.create_form_layout()
        self.name_field = QtWidgets.QLineEdit()
        self.name_field.editingFinished.connect(
            lambda: self.emit_value("name", self.name_field.text().strip()) if self.name_field.isModified() else None
        )
        widgets.build_form_row(
            form_layout, "Name", self.name_field, "Component name, also used in element paths (Component/Element)."
        )
        self.view_combo = QtWidgets.QComboBox()
        self.view_combo.currentIndexChanged.connect(
            lambda index: self.emit_value("view", self.view_combo.itemData(index))
        )
        widgets.build_form_row(form_layout, "View", self.view_combo, "View (tab) where this component is drawn.")
        self.enabled_checkbox = QtWidgets.QCheckBox("Enabled")
        self.enabled_checkbox.setToolTip("Disabled components are hidden and ignored by actions.")
        self.enabled_checkbox.toggled.connect(lambda checked: self.emit_value("enabled", bool(checked)))
        form_layout.addRow("", self.enabled_checkbox)
        self.start_hidden_checkbox = QtWidgets.QCheckBox("Start Hidden")
        self.start_hidden_checkbox.setToolTip(
            "Hidden when the picker opens, until a Show/Hide Component button (or the canvas right-click\n"
            "menu > Show Components) shows it. Useful for optional controls such as fingers or tweakers."
        )
        self.start_hidden_checkbox.toggled.connect(lambda checked: self.emit_value("start_hidden", bool(checked)))
        form_layout.addRow("", self.start_hidden_checkbox)
        section.content_layout.addLayout(form_layout)
        return section

    def build_instance_section(self):
        """Builds offset, mirror and remap fields.

        Returns:
            CollapsibleSection: Section.
        """
        section = CollapsibleSection("Instance Settings")
        hint_label = QtWidgets.QLabel(
            "Applied on top of the stored elements, so one component file can be reused (e.g. mirrored arm)."
        )
        hint_label.setWordWrap(True)
        hint_label.setStyleSheet("color: rgb(140, 140, 140);")
        section.content_layout.addWidget(hint_label)
        form_layout = widgets.create_form_layout()
        offset_layout = QtWidgets.QHBoxLayout()
        self.offset_x_field = widgets.create_double_spin()
        self.offset_y_field = widgets.create_double_spin()
        for axis_label, field in (("X", self.offset_x_field), ("Y", self.offset_y_field)):
            offset_layout.addWidget(QtWidgets.QLabel(axis_label))
            offset_layout.addWidget(field, 1)
            field.valueChanged.connect(
                lambda value: self.emit_value("offset", [self.offset_x_field.value(), self.offset_y_field.value()])
            )
        form_layout.addRow("Offset", offset_layout)
        mirror_layout = QtWidgets.QHBoxLayout()
        self.mirror_checkbox = QtWidgets.QCheckBox("Mirror")
        self.mirror_checkbox.setToolTip(
            "Mirrors elements around the project mirror axis and swaps mirrored palette colors."
        )
        self.mirror_checkbox.toggled.connect(lambda checked: self.emit_value("mirror", bool(checked)))
        self.mirror_names_checkbox = QtWidgets.QCheckBox("Mirror Names")
        self.mirror_names_checkbox.setToolTip("Also applies the project mirror rules to names and targets (L_ -> R_).")
        self.mirror_names_checkbox.toggled.connect(lambda checked: self.emit_value("mirror_names", bool(checked)))
        mirror_layout.addWidget(self.mirror_checkbox)
        mirror_layout.addWidget(self.mirror_names_checkbox)
        mirror_layout.addStretch()
        form_layout.addRow("", mirror_layout)
        section.content_layout.addLayout(form_layout)
        remap_label = QtWidgets.QLabel("Target Remap (first matching rule wins)")
        remap_label.setToolTip("Renames targets for this instance only, e.g. 'arm_' -> 'leg_'.")
        section.content_layout.addWidget(remap_label)
        self.remap_widget = RuleTableWidget(search_placeholder="arm_", replace_placeholder="leg_")
        self.remap_widget.rules_changed.connect(lambda rules: self.emit_value("remap", rules))
        section.content_layout.addWidget(self.remap_widget)
        return section

    def build_source_section(self):
        """Builds the source path (linked components), its status and file actions.

        Returns:
            CollapsibleSection: Section.
        """
        section = CollapsibleSection("Source")
        self.source_label = QtWidgets.QLabel("")
        self.source_label.setWordWrap(True)
        self.source_label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        section.content_layout.addWidget(self.source_label)
        self.path_widget = QtWidgets.QWidget()
        path_layout = QtWidgets.QHBoxLayout(self.path_widget)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_layout.setSpacing(2)
        self.path_field = QtWidgets.QLineEdit()
        self.path_field.setPlaceholderText("{picker-dir}/components/arm.pickercomp")
        self.path_field.setToolTip(COMPONENT_PATH_TOOLTIP)
        self.path_field.editingFinished.connect(self.on_path_edited)
        path_layout.addWidget(self.path_field, 1)
        self.variable_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_env_var, "Insert a {variable} into the path.", size=16
        )
        self.variable_menu = QtWidgets.QMenu(self)
        self.variable_menu.setToolTipsVisible(True)
        self.variable_button.setMenu(self.variable_menu)
        self.variable_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        path_layout.addWidget(self.variable_button)
        self.browse_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_open,
            "Browse for the .pickercomp file. The path is shortened with your Picker Variables when possible.",
            lambda: self.request_triggered.emit(REQUEST_RELINK_COMPONENT),
            size=16,
        )
        path_layout.addWidget(self.browse_button)
        section.content_layout.addWidget(self.path_widget)
        self.path_status_label = QtWidgets.QLabel("")
        self.path_status_label.setWordWrap(True)
        self.path_status_label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        section.content_layout.addWidget(self.path_status_label)
        button_layout = QtWidgets.QGridLayout()
        self.make_local_button = QtWidgets.QPushButton("Make Local")
        self.make_local_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.picker_make_local))
        self.make_local_button.setToolTip("Copies the linked elements into this project so they can be edited.")
        self.export_button = QtWidgets.QPushButton("Export Component...")
        self.export_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.picker_component_export))
        self.export_button.setToolTip("Saves this component as a reusable .pickercomp file.")
        self.reload_button = QtWidgets.QPushButton("Reload")
        self.reload_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.picker_refresh))
        self.reload_button.setToolTip("Resolves the path again and reloads the linked component file.")
        buttons = [
            (self.make_local_button, REQUEST_MAKE_LOCAL),
            (self.export_button, REQUEST_EXPORT_COMPONENT),
            (self.reload_button, REQUEST_RELOAD_COMPONENT),
        ]
        for index, (button, request_name) in enumerate(buttons):
            button.clicked.connect(lambda checked=False, name=request_name: self.request_triggered.emit(name))
            button_layout.addWidget(button, index // 2, index % 2)
        section.content_layout.addLayout(button_layout)
        return section

    def on_path_edited(self):
        """Emits the new linked path when it was edited."""
        if self.path_field.isModified():
            self.path_field.setModified(False)
            self.emit_value("path", self.path_field.text().strip().replace("\\", "/"))

    def set_variable_tokens(self, tokens):
        """Fills the "insert variable" menu.

        Args:
            tokens (list): Tuples (token text such as "{picker-dir}", description).
        """
        self.variable_menu.clear()
        for token, description in tokens:
            token_action = self.variable_menu.addAction(token)
            token_action.setToolTip(description)
            token_action.triggered.connect(lambda checked=False, value=token: self.insert_token(value))

    def insert_token(self, token):
        """Inserts a token at the cursor of the path field and applies the path.

        Args:
            token (str): Token text.
        """
        self.path_field.insert(token)
        self.path_field.setModified(True)
        self.path_field.setFocus()

    def set_path_status(self, component, path_status):
        """Shows whether the linked file was found, with a colored icon.

        Args:
            component (PickerComponent): Linked component.
            path_status (dict or None): Result of picker_variables.get_path_status.
        """
        if not component.is_linked() or not path_status:
            self.path_status_label.setText("")
            return
        color, title = PATH_STATUS_STYLES.get(path_status["status"], PATH_STATUS_STYLES["missing"])
        icon_name = "picker_component_linked" if path_status["status"] == "found" else "picker_component_missing"
        if path_status["status"] != "found" and component.loaded_from_cache:
            icon_name = "picker_component_cached"
        icon_path = getattr(ui_res_lib.Icon, icon_name).replace("\\", "/")
        lines = [
            f"<img src='{icon_path}' width='14' height='14'> <b style='color: {color};'>{title}</b>",
            path_status["message"],
        ]
        if path_status["status"] != "found":
            if component.loaded_from_cache:
                lines.append(
                    "<span style='color: rgb(230, 180, 90);'>Showing the copy stored with the picker.</span>"
                )
            else:
                lines.append("<span style='color: rgb(235, 110, 110);'>No elements loaded.</span>")
        self.path_status_label.setText("<br>".join(lines))

    def set_component(self, component, views, path_status=None):
        """Shows a component.

        Args:
            component (PickerComponent or None): Component.
            views (list): Project views.
            path_status (dict, optional): Linked file status (picker_variables.get_path_status).
        """
        self.empty_label.setVisible(component is None)
        self.content_widget.setVisible(component is not None)
        if component is None:
            return
        self.loading = True
        try:
            self.name_field.setText(component.name)
            self.name_field.setModified(False)
            self.view_combo.clear()
            for view in views or []:
                self.view_combo.addItem(view["name"], view["id"])
            self.view_combo.setCurrentIndex(max(0, self.view_combo.findData(component.view)))
            self.enabled_checkbox.setChecked(component.enabled)
            self.start_hidden_checkbox.setChecked(component.start_hidden)
            self.offset_x_field.setValue(float(component.offset[0]))
            self.offset_y_field.setValue(float(component.offset[1]))
            self.mirror_checkbox.setChecked(component.mirror)
            self.mirror_names_checkbox.setChecked(component.mirror_names)
            self.remap_widget.set_rules(component.remap)
            if component.is_linked():
                lines = [f"<b>Linked</b> (read-only, {len(component.elements)} elements). File path:"]
            else:
                lines = [f"<b>Local</b>: stored in this picker ({len(component.elements)} elements)."]
            self.source_label.setText("<br>".join(lines))
            self.path_widget.setVisible(component.is_linked())
            if not self.path_field.hasFocus() or not self.path_field.isModified():
                self.path_field.setText(component.path if component.is_linked() else "")
                self.path_field.setModified(False)
            self.set_path_status(component, path_status)
            self.make_local_button.setEnabled(component.is_linked())
            self.reload_button.setEnabled(component.is_linked())
        finally:
            self.loading = False


class PaletteTableWidget(QtWidgets.QWidget):
    """Editable project palette: color, label, key and mirror pair."""

    palette_changed = QtCore.Signal(list)

    def __init__(self, parent=None):
        """Initializes the widget.

        Args:
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.entries = []
        self.loading = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self.table = create_small_table(["Color", "Name", "Key", "Mirror"], stretch_column=1)
        self.table.setMaximumHeight(230)
        self.table.itemChanged.connect(self.on_item_changed)
        layout.addWidget(self.table)
        button_layout = QtWidgets.QHBoxLayout()
        hint_label = QtWidgets.QLabel("Elements using a palette color update when it changes.")
        hint_label.setStyleSheet("color: rgb(140, 140, 140);")
        hint_label.setWordWrap(True)
        button_layout.addWidget(hint_label, 1)
        button_layout.addWidget(
            widgets.create_icon_button(ui_res_lib.Icon.ui_add, "Add a color.", self.add_entry, size=14)
        )
        button_layout.addWidget(
            widgets.create_icon_button(
                ui_res_lib.Icon.ui_trash, "Remove the selected color.", self.remove_entry, size=14
            )
        )
        layout.addLayout(button_layout)

    def set_entries(self, entries):
        """Shows palette entries without emitting.

        Args:
            entries (list): Palette entries.
        """
        self.entries = copy.deepcopy(entries or [])
        self.loading = True
        self.table.setRowCount(0)
        keys = [entry.get("key", "") for entry in self.entries]
        for row_index, entry in enumerate(self.entries):
            self.table.insertRow(row_index)
            swatch = ColorSwatchButton(entry.get("color"), swatch_size=14)
            swatch.color_changed.connect(lambda value, index=row_index: self.set_entry_value(index, "color", value))
            self.table.setCellWidget(row_index, 0, swatch)
            self.table.setItem(row_index, 1, QtWidgets.QTableWidgetItem(entry.get("label", "")))
            key_item = QtWidgets.QTableWidgetItem(entry.get("key", ""))
            key_item.setToolTip("Key used by elements (@key). Renaming it updates elements in local components.")
            self.table.setItem(row_index, 2, key_item)
            mirror_combo = QtWidgets.QComboBox()
            mirror_combo.addItem("(none)", "")
            for key in keys:
                if key != entry.get("key"):
                    mirror_combo.addItem(key, key)
            mirror_combo.setCurrentIndex(max(0, mirror_combo.findData(entry.get("mirror", ""))))
            mirror_combo.setToolTip("Color used when a component is mirrored.")
            mirror_combo.currentIndexChanged.connect(
                lambda index, row=row_index, combo=mirror_combo: self.set_entry_value(
                    row, "mirror", combo.itemData(index)
                )
            )
            self.table.setCellWidget(row_index, 3, mirror_combo)
        self.loading = False

    def set_entry_value(self, row_index, key, value):
        """Updates one entry and emits.

        Args:
            row_index (int): Row.
            key (str): Entry key.
            value (object): New value.
        """
        if self.loading or not 0 <= row_index < len(self.entries):
            return
        self.entries[row_index][key] = value
        self.palette_changed.emit(copy.deepcopy(self.entries))

    def on_item_changed(self, item):
        """Applies label and key edits.

        Args:
            item (QTableWidgetItem): Edited item.
        """
        if self.loading:
            return
        key = {1: "label", 2: "key"}.get(item.column())
        if key:
            value = item.text().strip()
            if key == "key":
                value = value.lstrip(core_constants.PALETTE_PREFIX).replace(" ", "-").lower()
            if value:
                self.set_entry_value(item.row(), key, value)

    def add_entry(self):
        """Adds a palette entry."""
        existing_keys = {entry.get("key") for entry in self.entries}
        counter = 1
        while f"color-{counter}" in existing_keys:
            counter += 1
        self.entries.append(
            {"key": f"color-{counter}", "label": f"Color {counter}", "color": "#A0A0A0FF", "mirror": ""}
        )
        self.palette_changed.emit(copy.deepcopy(self.entries))

    def remove_entry(self):
        """Removes the selected entry."""
        row_index = self.table.currentRow()
        if 0 <= row_index < len(self.entries):
            self.entries.pop(row_index)
            self.palette_changed.emit(copy.deepcopy(self.entries))


class NamedItemTableWidget(QtWidgets.QWidget):
    """Table of named items (views or layers) with an optional color and check column."""

    items_changed = QtCore.Signal(list)

    def __init__(self, parent=None, color_key="", check_key="", check_label="", new_item_builder=None, minimum_count=0):
        """Initializes the widget.

        Args:
            parent (QWidget, optional): Parent widget.
            color_key (str, optional): Item key edited with a color swatch.
            check_key (str, optional): Item key edited with a check box.
            check_label (str, optional): Header of the check column.
            new_item_builder (callable, optional): Returns a new item dictionary for a given name.
            minimum_count (int, optional): Items that must remain.
        """
        super().__init__(parent)
        self.items = []
        self.loading = False
        self.color_key = color_key
        self.check_key = check_key
        self.new_item_builder = new_item_builder
        self.minimum_count = minimum_count
        columns = ["Name"] + (["Background"] if color_key else []) + ([check_label] if check_key else [])
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self.table = create_small_table(columns, stretch_column=0)
        self.table.itemChanged.connect(self.on_item_changed)
        layout.addWidget(self.table)
        button_layout = QtWidgets.QHBoxLayout()
        button_layout.addStretch()
        button_layout.addWidget(widgets.create_icon_button(ui_res_lib.Icon.ui_add, "Add.", self.add_item, size=14))
        button_layout.addWidget(
            widgets.create_icon_button(ui_res_lib.Icon.ui_trash, "Remove the selected item.", self.remove_item, size=14)
        )
        layout.addLayout(button_layout)

    def set_items(self, items):
        """Shows items without emitting.

        Args:
            items (list): Item dictionaries with "id" and "name".
        """
        self.items = copy.deepcopy(items or [])
        self.loading = True
        self.table.setRowCount(0)
        for row_index, item_data in enumerate(self.items):
            self.table.insertRow(row_index)
            self.table.setItem(row_index, 0, QtWidgets.QTableWidgetItem(item_data.get("name", "")))
            column_index = 1
            if self.color_key:
                swatch = ColorSwatchButton(item_data.get(self.color_key), swatch_size=14)
                swatch.color_changed.connect(
                    lambda value, row=row_index: self.set_item_value(row, self.color_key, value)
                )
                self.table.setCellWidget(row_index, column_index, swatch)
                column_index += 1
            if self.check_key:
                check_item = QtWidgets.QTableWidgetItem("")
                check_item.setFlags(QtCore.Qt.ItemFlag.ItemIsUserCheckable | QtCore.Qt.ItemFlag.ItemIsEnabled)
                is_checked = bool(item_data.get(self.check_key))
                check_item.setCheckState(QtCore.Qt.CheckState.Checked if is_checked else QtCore.Qt.CheckState.Unchecked)
                self.table.setItem(row_index, column_index, check_item)
        self.loading = False

    def set_item_value(self, row_index, key, value):
        """Updates one item and emits.

        Args:
            row_index (int): Row.
            key (str): Item key.
            value (object): New value.
        """
        if self.loading or not 0 <= row_index < len(self.items):
            return
        self.items[row_index][key] = value
        self.items_changed.emit(copy.deepcopy(self.items))

    def on_item_changed(self, item):
        """Applies name and check edits.

        Args:
            item (QTableWidgetItem): Edited item.
        """
        if self.loading:
            return
        if item.column() == 0:
            if item.text().strip():
                self.set_item_value(item.row(), "name", item.text().strip())
        elif self.check_key:
            self.set_item_value(item.row(), self.check_key, item.checkState() == QtCore.Qt.CheckState.Checked)

    def add_item(self):
        """Adds an item."""
        existing_names = {item_data.get("name") for item_data in self.items}
        counter = len(self.items) + 1
        while f"New {counter}" in existing_names:
            counter += 1
        name = f"New {counter}"
        new_item = self.new_item_builder(name) if self.new_item_builder else {"id": new_id(), "name": name}
        self.items.append(new_item)
        self.items_changed.emit(copy.deepcopy(self.items))

    def remove_item(self):
        """Removes the selected item."""
        row_index = self.table.currentRow()
        if 0 <= row_index < len(self.items) and len(self.items) > self.minimum_count:
            self.items.pop(row_index)
            self.items_changed.emit(copy.deepcopy(self.items))


class ProjectPanel(QtWidgets.QWidget):
    """Project-level settings."""

    value_changed = QtCore.Signal(str, object)
    request_triggered = QtCore.Signal(str)

    def __init__(self, parent=None, action_hooks=None):
        """Initializes the panel.

        Args:
            parent (QWidget, optional): Parent widget.
            action_hooks (dict, optional): Hooks forwarded to the action editor.
        """
        super().__init__(parent)
        self.loading = False
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        general_section = CollapsibleSection("Picker")
        form_layout = widgets.create_form_layout()
        self.name_field = QtWidgets.QLineEdit()
        self.name_field.editingFinished.connect(
            lambda: self.emit_value("name", self.name_field.text().strip()) if self.name_field.isModified() else None
        )
        widgets.build_form_row(
            form_layout, "Name", self.name_field, "Picker name shown in tabs and stored in scene bindings."
        )
        self.default_view_combo = QtWidgets.QComboBox()
        self.default_view_combo.currentIndexChanged.connect(
            lambda index: self.emit_value("settings.default_view", self.default_view_combo.itemData(index))
        )
        widgets.build_form_row(
            form_layout, "Default View", self.default_view_combo, "View shown when the picker opens."
        )
        self.file_label = QtWidgets.QLabel("")
        self.file_label.setWordWrap(True)
        self.file_label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        form_layout.addRow("File", self.file_label)
        variables_button = QtWidgets.QPushButton("Edit Picker Variables...")
        variables_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.ui_env_var))
        variables_button.setToolTip(
            "Custom {variables} saved inside this picker (and in the scene copy), so animators need no setup.\n"
            "Use them in component, image and script paths, e.g. {rig-components}/arm.pickercomp.\n"
            "Values can use other variables, environment variables ({RIG_ROOT} or $RIG_ROOT) or Python queries."
        )
        variables_button.clicked.connect(lambda checked=False: self.request_triggered.emit(REQUEST_EDIT_VARIABLES))
        form_layout.addRow("", variables_button)
        self.hierarchy_lines_checkbox = QtWidgets.QCheckBox("Show parent/child lines")
        self.hierarchy_lines_checkbox.setToolTip(
            "Draws a line from each element to its parent (Element > Parent), for animators too.\n"
            "Double-clicking a parent button selects its children as well.\n"
            "In Edit Mode, Preferences > Editing > Show hierarchy lines also shows them for every picker."
        )
        self.hierarchy_lines_checkbox.toggled.connect(
            lambda checked: self.emit_value("settings.show_hierarchy_lines", bool(checked))
        )
        form_layout.addRow("", self.hierarchy_lines_checkbox)
        general_section.content_layout.addLayout(form_layout)
        main_layout.addWidget(general_section)

        views_section = CollapsibleSection("Views")
        self.views_widget = NamedItemTableWidget(
            color_key="background",
            check_key="zoom_locked",
            check_label="Lock Zoom",
            new_item_builder=lambda name: picker_project.build_view(name=name),
            minimum_count=1,
        )
        self.views_widget.items_changed.connect(lambda items: self.emit_value("views", items))
        views_section.content_layout.addWidget(self.views_widget)
        main_layout.addWidget(views_section)

        palette_section = CollapsibleSection("Palette")
        self.palette_widget = PaletteTableWidget()
        self.palette_widget.palette_changed.connect(lambda entries: self.emit_value("palette", entries))
        palette_section.content_layout.addWidget(self.palette_widget)
        palette_buttons_layout = QtWidgets.QHBoxLayout()
        import_palette_button = QtWidgets.QPushButton("Import Palette...")
        import_palette_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.picker_import))
        import_palette_button.setToolTip(
            "Loads colors from a .pickerpalette file (or from another .picker / .pickercomp file).\n"
            "You choose whether they replace this palette or update/add colors with the same keys."
        )
        import_palette_button.clicked.connect(lambda checked=False: self.request_triggered.emit(REQUEST_IMPORT_PALETTE))
        export_palette_button = QtWidgets.QPushButton("Export Palette...")
        export_palette_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.picker_export))
        export_palette_button.setToolTip(
            "Saves these colors to a .pickerpalette file to share them with other pickers."
        )
        export_palette_button.clicked.connect(lambda checked=False: self.request_triggered.emit(REQUEST_EXPORT_PALETTE))
        palette_buttons_layout.addWidget(import_palette_button)
        palette_buttons_layout.addWidget(export_palette_button)
        palette_section.content_layout.addLayout(palette_buttons_layout)
        main_layout.addWidget(palette_section)

        layers_section = CollapsibleSection("Layers", expanded=False)
        self.layers_widget = NamedItemTableWidget(
            check_key="visible",
            check_label="Visible",
            new_item_builder=lambda name: picker_project.build_layer(name=name),
        )
        self.layers_widget.items_changed.connect(lambda items: self.emit_value("layers", items))
        layers_section.content_layout.addWidget(self.layers_widget)
        main_layout.addWidget(layers_section)

        mirror_section = CollapsibleSection("Mirroring", expanded=False)
        mirror_form = widgets.create_form_layout()
        self.mirror_axis_field = widgets.create_double_spin()
        self.mirror_axis_field.setToolTip(
            "Canvas X position used as the mirror line (0.0 = character centered on the origin).\n"
            "Tip: the Coordinates tool (crosshair) can set it with a right-click."
        )
        self.mirror_axis_field.valueChanged.connect(lambda value: self.emit_value("settings.mirror_axis", float(value)))
        mirror_form.addRow("Mirror Axis X", self.mirror_axis_field)
        mirror_section.content_layout.addLayout(mirror_form)
        mirror_section.content_layout.addWidget(QtWidgets.QLabel("Name Rules (applied both ways)"))
        self.mirror_rules_widget = RuleTableWidget()
        self.mirror_rules_widget.rules_changed.connect(lambda rules: self.emit_value("settings.mirror_rules", rules))
        mirror_section.content_layout.addWidget(self.mirror_rules_widget)
        main_layout.addWidget(mirror_section)

        guides_section = CollapsibleSection("Guides", expanded=False)
        guides_hint = QtWidgets.QLabel(
            "Safe Frame: a frame centered on the picker center (0, 0), shown with the Safe Frame mode button."
        )
        guides_hint.setWordWrap(True)
        guides_hint.setStyleSheet("color: rgb(140, 140, 140);")
        guides_section.content_layout.addWidget(guides_hint)
        guides_form = widgets.create_form_layout()
        safe_frame_layout = QtWidgets.QHBoxLayout()
        self.safe_frame_width_field = widgets.create_double_spin(minimum=core_constants.MINIMUM_SAFE_FRAME_SIZE)
        self.safe_frame_height_field = widgets.create_double_spin(minimum=core_constants.MINIMUM_SAFE_FRAME_SIZE)
        for axis_label, field in (("W", self.safe_frame_width_field), ("H", self.safe_frame_height_field)):
            safe_frame_layout.addWidget(QtWidgets.QLabel(axis_label))
            safe_frame_layout.addWidget(field, 1)
            field.valueChanged.connect(lambda value: self.emit_safe_frame())
        guides_form.addRow("Safe Frame", safe_frame_layout)
        guides_section.content_layout.addLayout(guides_form)
        main_layout.addWidget(guides_section)

        menu_section = CollapsibleSection("Canvas Menu Actions", expanded=False)
        menu_hint = QtWidgets.QLabel("Listed when right-clicking an empty area of the picker.")
        menu_hint.setStyleSheet("color: rgb(140, 140, 140);")
        menu_hint.setWordWrap(True)
        self.menu_actions_widget = action_editor.ActionListWidget(hooks=action_hooks, allow_click_triggers=False)
        self.menu_actions_widget.actions_changed.connect(lambda actions: self.emit_value("menu_actions", actions))
        menu_section.content_layout.addWidget(menu_hint)
        menu_section.content_layout.addWidget(self.menu_actions_widget)
        main_layout.addWidget(menu_section)
        main_layout.addStretch()

    def emit_value(self, key, value):
        """Emits a change unless loading.

        Args:
            key (str): Project key ("name", "views", "palette", "settings.mirror_axis"...).
            value (object): New value.
        """
        if not self.loading:
            self.value_changed.emit(key, value)

    def emit_safe_frame(self):
        """Emits the safe frame size."""
        self.emit_value(
            "settings.safe_frame",
            {"width": self.safe_frame_width_field.value(), "height": self.safe_frame_height_field.value()},
        )

    def set_project(self, project):
        """Shows a project.

        Args:
            project (PickerProject or None): Project.
        """
        self.setEnabled(project is not None)
        if project is None:
            return
        self.loading = True
        try:
            self.name_field.setText(project.name)
            self.name_field.setModified(False)
            self.default_view_combo.clear()
            for view in project.views:
                self.default_view_combo.addItem(view["name"], view["id"])
            self.default_view_combo.setCurrentIndex(
                max(0, self.default_view_combo.findData(project.get_default_view_id()))
            )
            self.file_label.setText(project.file_path or "Not saved yet.")
            self.views_widget.set_items(project.views)
            self.palette_widget.set_entries(project.palette)
            self.layers_widget.set_items(project.layers)
            self.mirror_axis_field.setValue(float(project.settings.get("mirror_axis", 0.0)))
            safe_frame = project.settings.get("safe_frame") or core_constants.DEFAULT_SAFE_FRAME
            self.safe_frame_width_field.setValue(float(safe_frame.get("width", 0.0)))
            self.safe_frame_height_field.setValue(float(safe_frame.get("height", 0.0)))
            self.hierarchy_lines_checkbox.setChecked(bool(project.settings.get("show_hierarchy_lines", False)))
            self.mirror_rules_widget.set_rules(project.settings.get("mirror_rules"))
            self.menu_actions_widget.set_actions(project.menu_actions)
        finally:
            self.loading = False
