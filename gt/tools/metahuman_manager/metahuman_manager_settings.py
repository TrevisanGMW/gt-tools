"""Preferences and live template variables for MetaHuman Manager."""

from gt.tools.metahuman_manager import metahuman_manager_constants as constants
from gt.tools.metahuman_manager import metahuman_manager_paths as paths
from gt.tools.metahuman_manager import metahuman_manager_variables as variables
from gt.ui import qt_import as qt
from gt.ui import rich_tooltip
from gt.ui.env_vars_dialog import EnvironmentVariablesDialog

widgets = qt.QtWidgets


class VariableViewer(EnvironmentVariablesDialog):
    """Shows MetaHuman paths, usage and the complete selected value."""

    def __init__(self, parent, context, references):
        """Binds the shared browser to active paths and preferences.

        Args:
            parent (QWidget): Owner.
            context (callable): Current resolved values.
            references (callable): Current template references grouped by token.
        """
        super().__init__(
            refresh_callback=lambda: {f"{{{key}}}": value for key, value in context().items()},
            parent=parent,
            title="MetaHuman Manager Environment Variables",
            descriptions=variables.DESCRIPTIONS,
            references_callback=references,
            references_tooltip="Find tokens in the current path fields and preference templates.",
        )
        for table in (self.variable_table, self.reference_table):
            table.setStyleSheet("QTableWidget {alternate-background-color: #373737;}")
        self.variable_table.setTextElideMode(qt.QtCore.Qt.ElideNone)
        self.column_timer = qt.QtCore.QTimer(self)
        self.column_timer.setSingleShot(True)
        self.column_timer.timeout.connect(self.resize_table_columns)
        self.variable_table.verticalScrollBar().rangeChanged.connect(lambda: self.column_timer.start(0))
        self.variable_table.verticalHeader().setSectionResizeMode(
            self._get_qt_enum(widgets.QHeaderView, "ResizeMode", "ResizeToContents")
        )
        self.detail = widgets.QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("Select a variable to see its full value and description.")
        self.detail.setFixedHeight(self.detail.fontMetrics().lineSpacing() * 4 + 14)
        self.layout().insertWidget(self.layout().indexOf(self.status_label), self.detail)
        self.variable_table.itemSelectionChanged.connect(self.show_detail)
        self.filter_line_edit.textChanged.connect(self.show_detail)
        self.used_only_checkbox.toggled.connect(self.show_detail)
        self.refresh()

    def show_detail(self):
        """Displays the full token value even when the table elides a long path."""
        row = self.variable_table.currentRow()
        if row < 0 or self.variable_table.isRowHidden(row):
            self.detail.clear()
            return
        token = self.get_token_for_row(row)
        if not token:
            self.detail.clear()
            return
        value = self._all_values.get(token) or "No value available"
        self.detail.setPlainText(f"{token}    {self.get_variable_description(token)}\n{value}")

    def showEvent(self, event):
        """Rereads live values and template uses each time the window opens.

        Args:
            event (QShowEvent): Qt show event.
        """
        self.refresh()
        super().showEvent(event)
        self.resize_table_columns()


def confirm_reset(parent):
    """Confirms clearing saved settings.

    Args:
        parent (QWidget): Owner.

    Returns:
        bool: Whether to reset.
    """
    box = widgets.QMessageBox
    return box.question(parent, "Reset to Defaults", "Reset preferences and clear remembered paths?",
                        box.Yes | box.No, box.No) == box.Yes


class Preferences(widgets.QDialog):
    """Edits a temporary copy of preferences until Save."""

    def __init__(self, parent, settings, context, references):
        """Builds preference controls.

        Args:
            parent (QWidget): Owner.
            settings (dict): Saved values.
            context (callable): Gets variables for a custom directory.
            references (callable): Scans active fields and unsaved preference templates.
        """
        super().__init__(parent)
        self.setWindowTitle("MetaHuman Manager Preferences")
        self.resize(590, 450)
        self.context = context
        self.controls = {}
        self.actions = []
        self.reset_requested = False
        layout = widgets.QVBoxLayout(self)
        self.status = widgets.QLabel()
        self.status.setWordWrap(True)
        general = self.group(layout, "General")
        self.startup = widgets.QComboBox()
        self.startup.addItems(["Automatic", *constants.TAB_NAMES, "Last Used"])
        for index in range(self.startup.count()):
            tip = constants.STARTUP_TIPS[self.startup.itemText(index)]
            self.startup.setItemData(index, tip, qt.QtLib.ItemDataRole.ToolTipRole)
        startup_label = widgets.QLabel("Startup Tab")
        for control in (startup_label, self.startup):
            rich_tooltip.set_rich_tooltip(control, constants.PREFERENCE_TIPS["startup_tab"], title="Startup Tab")
        general.addRow(startup_label, self.startup)
        self.checks(general, (
            ("remember_export", "Remember Last DCC Export"),
            ("remember_package", "Remember Last Character Package"),
            ("open_after_build", "Open Output Folder After Building"),
            ("report_errors", "Switch to Report on Errors"),
        ))
        folders = self.group(layout, "Paths")
        self.checks(folders, (
            ("auto_package", "Automatically Populate Character Package Path"),
            ("auto_project", "Automatically Populate Body Rig Project Path"),
            ("shorten_paths", "Convert Browsed Paths to Environment Variables"),
        ))
        for key, role, label in (("custom_dir", "custom", "Custom Directory"),
                                 ("package_template", "package", "Default Character Package"),
                                 ("project_template", "project", "Default Body Rig Project")):
            field = widgets.QLineEdit()
            self.controls[key] = field
            row = widgets.QHBoxLayout()
            row.addWidget(field, 1)
            paths.add_buttons(row, field)
            caption = widgets.QLabel(label)
            rich_tooltip.set_rich_tooltip(caption, constants.PREFERENCE_TIPS[key], title=label)
            field.setToolTip(rich_tooltip.wrap_tooltip_text(constants.PREFERENCE_TIPS[key]))
            folders.addRow(caption, row)
            self.actions.append(paths.PathActions(field, role, self.values, self.status.setText,
                                                  self.controls["shorten_paths"].isChecked))
        viewer = widgets.QPushButton("Get Environment Variables...")
        viewer.setIcon(self.controls["custom_dir"].info_button.icon())
        viewer.setToolTip("Inspect variable values and find where they are used in paths and templates.")
        folders.addRow(viewer)
        self.viewer = VariableViewer(self, self.values, lambda: references(self.template_values()))
        viewer.clicked.connect(self.viewer.show)
        for key in ("custom_dir", "package_template", "project_template"):
            self.controls[key].textChanged.connect(self.viewer.refresh)
        for action in self.actions:
            self.controls["custom_dir"].textChanged.connect(action.update_hint)
        face = self.group(layout, "Custom Face Mesh")
        self.checks(face, (
            ("auto_next", "Automatically Select Next Landmark"),
            ("show_guides", "Show Landmark Guide Images"),
            ("check_topology", "Validate Topology When Adding a Mesh"),
            ("preserve_placed", "Preserve Already Placed Landmarks"),
            ("auto_place", "Auto-Place from Topology on Start Fitting"),
        ))
        layout.addWidget(self.status)
        buttons = widgets.QHBoxLayout()
        layout.addLayout(buttons)
        for label, callback, tip in (
            ("Reset to Defaults", self.reset, "Restore defaults and clear remembered paths when you click Save."),
            ("Cancel", self.reject, "Discard changes, including a pending reset."),
            ("Save", self.save, "Validate the templates, save preferences and update automatic paths."),
        ):
            button = widgets.QPushButton(label)
            button.setToolTip(tip)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        self.populate(settings)

    def group(self, layout, title):
        """Adds a section.

        Args:
            layout (QLayout): Parent.
            title (str): Group heading.

        Returns:
            QFormLayout: Group contents.
        """
        group = widgets.QGroupBox(title)
        layout.addWidget(group)
        return widgets.QFormLayout(group)

    def checks(self, layout, items):
        """Adds preference toggles.

        Args:
            layout (QFormLayout): Section.
            items (tuple): Keys and labels.
        """
        for key, label in items:
            self.controls[key] = widgets.QCheckBox(label)
            rich_tooltip.set_rich_tooltip(self.controls[key], constants.PREFERENCE_TIPS[key], title=label)
            layout.addRow(self.controls[key])

    def template_values(self):
        """Gets pending preference paths for the reference list.

        Returns:
            dict: Directory and template inputs.
        """
        return {key: self.controls[key].text() for key in ("custom_dir", "package_template", "project_template")}

    def values(self):
        """Gets a preview of variables.

        Returns:
            dict: Values including unsaved custom directory.
        """
        return self.context(self.controls["custom_dir"].text())

    def populate(self, settings):
        """Sets all editor values.

        Args:
            settings (dict): Preferences.
        """
        self.startup.setCurrentText(settings["startup_tab"])
        for key, control in self.controls.items():
            if isinstance(control, widgets.QCheckBox):
                control.setChecked(settings[key])
            else:
                control.setText(settings[key])

    def reset(self):
        """Stages a reset until Save."""
        if confirm_reset(self):
            self.reset_requested = True
            self.populate(constants.DEFAULT_SETTINGS)
            self.status.setText("Save to reset preferences and clear remembered paths.")

    def save(self):
        """Checks templates without requiring a loaded character."""
        self.result_values = {"startup_tab": self.startup.currentText()}
        for key, control in self.controls.items():
            self.result_values[key] = control.isChecked() if isinstance(control, widgets.QCheckBox) else control.text()
        for action in self.actions:
            try:
                variables.resolve(action.field.text(), self.values(), action.role, validate_only=True)
            except ValueError as error:
                self.status.setText(str(error))
                action.field.setFocus()
                return
        self.accept()
