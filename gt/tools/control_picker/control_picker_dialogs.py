"""
Control Picker Dialogs

Small dialogs used by the Control Picker: preferences, scene binding, generate from selection,
curve flatten notice, FK/IK bake options, search and replace, validation report and paste style.
Dialogs only collect values; the controller performs the work.
"""

import os

from gt.core.control_picker import picker_constants as core_constants
from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker import control_picker_templates as templates
from gt.tools.control_picker import control_picker_widgets as widgets
from gt.tools.control_picker.control_picker_model import make_element_key
import gt.ui.qt_import as ui_qt
import gt.ui.resource_library as ui_res_lib

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets

SHAPE_FOLDER_PLACEHOLDER = "Default (gt-tools prefs)"


def create_button_box(dialog, ok_text="OK"):
    """Creates OK/Cancel buttons connected to a dialog.

    Args:
        dialog (QDialog): Dialog.
        ok_text (str, optional): OK button text.

    Returns:
        QDialogButtonBox: Buttons.
    """
    button_box = QtWidgets.QDialogButtonBox(
        QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
    )
    button_box.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText(ok_text)
    button_box.accepted.connect(dialog.accept)
    button_box.rejected.connect(dialog.reject)
    return button_box


def create_hint_label(text):
    """Creates a grey word-wrapped hint label.

    Args:
        text (str): Hint text.

    Returns:
        QLabel: Label.
    """
    label = QtWidgets.QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: rgb(150, 150, 150);")
    return label


def create_combo(options, current_value):
    """Creates a combo box from (value, label) tuples.

    Args:
        options (list): Tuples (value, label).
        current_value (object): Selected value.

    Returns:
        QComboBox: Combo box.
    """
    combo = QtWidgets.QComboBox()
    for option_value, option_label in options:
        combo.addItem(option_label, option_value)
    combo.setCurrentIndex(max(0, combo.findData(current_value)))
    return combo


class PreferencesDialog(QtWidgets.QDialog):
    """Edits tool preferences."""

    def __init__(self, preferences, parent=None):
        """Initializes the dialog.

        Args:
            preferences (dict): Current preferences.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.setWindowTitle(f"{constants.TOOL_NAME} Preferences")
        self.preferences = dict(preferences)
        self.reset_requested = False
        self.fields = {}
        layout = QtWidgets.QVBoxLayout(self)
        tab_widget = QtWidgets.QTabWidget()
        tab_widget.addTab(self.build_animation_tab(), "Animation")
        tab_widget.addTab(self.build_storage_tab(), "Storage")
        tab_widget.addTab(self.build_editing_tab(), "Editing")
        layout.addWidget(tab_widget)
        bottom_layout = QtWidgets.QHBoxLayout()
        reset_button = QtWidgets.QPushButton("Reset to Defaults")
        reset_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.ui_reset))
        reset_button.clicked.connect(self.reset_to_defaults)
        bottom_layout.addWidget(reset_button)
        bottom_layout.addStretch()
        bottom_layout.addWidget(create_button_box(self, "Save"))
        layout.addLayout(bottom_layout)
        self.resize(460, 380)

    def add_check(self, form_layout, key, label, tooltip):
        """Adds a check box bound to a preference.

        Args:
            form_layout (QFormLayout): Layout.
            key (str): Preference key.
            label (str): Text.
            tooltip (str): Tooltip.
        """
        checkbox = QtWidgets.QCheckBox(label)
        checkbox.setToolTip(tooltip)
        checkbox.setChecked(bool(self.preferences.get(key)))
        form_layout.addRow("", checkbox)
        self.fields[key] = checkbox.isChecked

    def add_number(self, form_layout, key, label, tooltip, minimum, maximum, decimals=1):
        """Adds a number field bound to a preference.

        Args:
            form_layout (QFormLayout): Layout.
            key (str): Preference key.
            label (str): Row label.
            tooltip (str): Tooltip.
            minimum (float): Minimum.
            maximum (float): Maximum.
            decimals (int, optional): Decimals (0 creates an integer field).
        """
        if decimals:
            field = widgets.create_double_spin(
                minimum=minimum, maximum=maximum, decimals=decimals, step=0.1 if maximum <= 10 else 1.0
            )
            field.setValue(float(self.preferences.get(key) or 0.0))
        else:
            field = QtWidgets.QSpinBox()
            field.setRange(int(minimum), int(maximum))
            field.setValue(int(self.preferences.get(key) or 0))
        widgets.build_form_row(form_layout, label, field, tooltip)
        self.fields[key] = field.value

    def add_combo(self, form_layout, key, label, tooltip, options):
        """Adds a combo box bound to a preference.

        Args:
            form_layout (QFormLayout): Layout.
            key (str): Preference key.
            label (str): Row label.
            tooltip (str): Tooltip.
            options (list): Tuples (value, label).
        """
        combo = create_combo(options, self.preferences.get(key))
        widgets.build_form_row(form_layout, label, combo, tooltip)
        self.fields[key] = combo.currentData

    def build_animation_tab(self):
        """Builds animator preferences.

        Returns:
            QWidget: Tab.
        """
        tab_widget = QtWidgets.QWidget()
        form_layout = widgets.create_form_layout()
        tab_widget.setLayout(form_layout)
        self.add_check(
            form_layout,
            constants.PREF_TITLE_SHOWS_PICKER,
            "Show picker name in the window title",
                'Adds the current picker name to the title, e.g. "Control Picker — Humanoid Body".',
        )
        self.add_check(
            form_layout,
            constants.PREF_SHOW_EDIT_BUTTON,
            "Show the Edit Mode button",
            "Shows the Edit Mode (pencil) button at the top right of the window.\n"
            "Off by default so animators do not edit a rig picker by accident.\n"
            "Edit > Enter Edit Mode and Ctrl+E keep working either way.",
        )
        self.add_check(
            form_layout,
            constants.PREF_SHOW_STATUS_BAR,
            "Show the status bar",
            "Shows the message line at the bottom of the window.\n"
            "When hidden, messages go to Maya's command line and Script Editor instead.",
        )
        self.add_check(
            form_layout,
            constants.PREF_AUTO_LOAD_SCENE,
            "Load pickers stored in the scene",
            "Opens the pickers bound to rigs when the tool opens, a scene is loaded,\n"
            "or a rig is referenced or imported.",
        )
        self.add_combo(
            form_layout,
            constants.PREF_SCENE_DUPLICATES,
            "Group Pickers",
            constants.SCENE_DUPLICATES_TOOLTIP,
            constants.SCENE_DUPLICATE_OPTIONS,
        )
        self.add_check(
            form_layout,
            constants.PREF_SELECTION_SYNC,
            "Highlight selected controls",
            "Highlights buttons whose targets are selected in Maya.",
        )
        self.add_check(
            form_layout,
            constants.PREF_FOLLOW_SELECTION,
            "Follow selection",
            "Switches the active rig when you select a control of another rig.",
        )
        self.add_check(
            form_layout,
            constants.PREF_CLEAR_ON_EMPTY_CLICK,
            "Clear selection on empty click",
            "Clicking an empty area of the picker clears the Maya selection.",
        )
        self.add_check(
            form_layout,
            constants.PREF_FOCUS_MAYA_ON_LEAVE,
            "Give focus back to Maya when the mouse leaves",
            "Lets hotkeys (S, W, E...) reach Maya right after using the picker.",
        )
        self.add_check(
            form_layout,
            constants.PREF_SHOW_SELECT_HIERARCHY,
            'Show "Select Hierarchy" in the button menu',
            "Adds Select Hierarchy to the right-click menu of buttons that have targets:\n"
            "it selects the button's targets and the targets of every child button (Element > Parent).\n"
            "Double-clicking a parent button does the same.",
        )
        self.add_check(
            form_layout,
            constants.PREF_SHOW_MISSING_TARGETS,
            "Mark buttons with missing targets",
            "Draws a red hatch over buttons whose targets are not found in the active rig.",
        )
        self.add_number(
            form_layout,
            constants.PREF_ZOOM_SENSITIVITY,
            "Zoom Sensitivity",
            "Mouse wheel zoom speed.",
            0.1,
            5.0,
            decimals=2,
        )
        return tab_widget

    def build_storage_tab(self):
        """Builds storage preferences.

        Returns:
            QWidget: Tab.
        """
        tab_widget = QtWidgets.QWidget()
        form_layout = widgets.create_form_layout()
        tab_widget.setLayout(form_layout)
        storage_options = [(mode, core_constants.STORAGE_MODE_LABELS[mode]) for mode in core_constants.STORAGE_MODES]
        self.add_combo(
            form_layout,
            constants.PREF_STORAGE_MODE,
            "Default Storage",
            "What Scene > Store Picker in Scene saves by default.\n\n" + build_storage_mode_help(),
            storage_options,
        )
        target_options = [
            (target, core_constants.BINDING_TARGET_LABELS[target]) for target in core_constants.BINDING_TARGETS
        ]
        self.add_combo(
            form_layout,
            constants.PREF_BINDING_TARGET,
            "Store On",
            "Which node holds the picker data.\n\n" + build_binding_target_help(),
            target_options,
        )
        self.add_combo(
            form_layout,
            constants.PREF_SCENE_COPY_PRIORITY,
            "Prefer",
            constants.SCENE_COPY_PRIORITY_TOOLTIP,
            constants.SCENE_COPY_PRIORITY_OPTIONS,
        )
        form_layout.addRow(
            create_hint_label(
                'Rigs: store the picker on the "Rig Root Node" while the rig file is open, so it travels with '
                "the rig.\n"
                'Animation scenes: "Separate Picker Node" stores a changed copy without touching the referenced rig.\n'
                "Hover the fields for details."
            )
        )
        return tab_widget

    def build_editing_tab(self):
        """Builds editing preferences.

        Returns:
            QWidget: Tab.
        """
        tab_widget = QtWidgets.QWidget()
        form_layout = widgets.create_form_layout()
        tab_widget.setLayout(form_layout)
        plane_options = [
            (plane, core_constants.AUTHORING_PLANE_LABELS[plane]) for plane in core_constants.AUTHORING_PLANES
        ]
        self.add_combo(
            form_layout,
            constants.PREF_AUTHORING_PLANE,
            "Curve Plane",
            "Plane used when converting Maya curves into shapes. The other axis is dropped.",
            plane_options,
        )
        self.add_check(
            form_layout,
            constants.PREF_SHOW_FLATTEN_NOTICE,
            "Warn when curves are flattened",
            "Shows a notice when a curve has values on the dropped axis.",
        )
        self.add_number(
            form_layout, constants.PREF_DEFAULT_BUTTON_WIDTH, "Button Width", "Default width of new buttons.", 2, 1000
        )
        self.add_number(
            form_layout,
            constants.PREF_DEFAULT_BUTTON_HEIGHT,
            "Button Height",
            "Default height of new buttons.",
            2,
            1000,
        )
        self.add_check(form_layout, constants.PREF_SNAP_ENABLED, "Snap to grid", "Snaps moved and resized elements.")
        self.add_number(form_layout, constants.PREF_SNAP_STEP, "Snap Step", "Grid step used for snapping.", 0.5, 200)
        self.add_check(form_layout, constants.PREF_SHOW_GRID, "Show grid in Edit Mode", "Draws the grid while editing.")
        self.add_check(
            form_layout, constants.PREF_SHOW_HIERARCHY, "Show hierarchy lines", "Draws parent links while editing."
        )
        self.add_number(
            form_layout,
            constants.PREF_UNDO_LIMIT,
            "Undo Steps",
            "Picker edits kept in the undo history.",
            5,
            1000,
            decimals=0,
        )
        folder_layout = QtWidgets.QHBoxLayout()
        default_shape_dir = templates.get_default_shape_dir()
        self.shape_folder_field = QtWidgets.QLineEdit(str(self.preferences.get(constants.PREF_USER_SHAPE_DIR) or ""))
        self.shape_folder_field.setPlaceholderText(SHAPE_FOLDER_PLACEHOLDER)
        self.shape_folder_field.setClearButtonEnabled(True)
        browse_button = QtWidgets.QPushButton("...")
        browse_button.setFixedWidth(28)
        browse_button.setToolTip("Choose another folder for your shapes.")
        browse_button.clicked.connect(self.browse_shape_folder)
        folder_layout.addWidget(self.shape_folder_field, 1)
        folder_layout.addWidget(browse_button)
        widgets.build_form_row(
            form_layout,
            "Shape Folder",
            folder_layout,
            "Library folder for the shapes you save (.crv). Empty uses the default folder:\n"
            f"{default_shape_dir or 'gt-tools prefs/control_picker_shapes'}\n"
            "Clear the field to go back to the default. Must be an absolute path; {variables} are allowed.\n"
            "Pickers never need this folder: a shape applied to an element is stored in the picker.",
        )
        self.fields[constants.PREF_USER_SHAPE_DIR] = self.get_shape_folder_value
        return tab_widget

    def get_shape_folder_value(self):
        """Gets the shape folder to save. The default folder is saved as "" so it keeps following the default.

        Returns:
            str: Folder path or template, "" for the default folder.
        """
        folder_text = self.shape_folder_field.text().strip()
        default_shape_dir = templates.get_default_shape_dir()
        if folder_text and default_shape_dir:
            if os.path.normcase(os.path.normpath(folder_text)) == os.path.normcase(os.path.normpath(default_shape_dir)):
                return ""
        return folder_text

    def browse_shape_folder(self):
        """Browses for the user shape folder."""
        import gt.ui.file_dialog as ui_file_dialog

        folder_path = ui_file_dialog.file_dialog(caption="Shape Folder", dir_only=True)
        if folder_path:
            self.shape_folder_field.setText(folder_path)

    def reset_to_defaults(self):
        """Marks preferences for reset and closes the dialog."""
        self.reset_requested = True
        self.accept()

    def get_preferences(self):
        """Gets the edited preferences.

        Returns:
            dict: Preferences.
        """
        return {key: getter() for key, getter in self.fields.items()}


def build_storage_mode_help():
    """Builds the help text of every storage mode.

    Returns:
        str: Text with one paragraph per mode.
    """
    return "\n\n".join(
        f"{core_constants.STORAGE_MODE_LABELS[mode]}:\n{core_constants.STORAGE_MODE_TOOLTIPS[mode]}"
        for mode in core_constants.STORAGE_MODES
    )


def build_binding_target_help():
    """Builds the help text of every binding target (Store On).

    Returns:
        str: Text with one paragraph per target, then how pickers are found.
    """
    paragraphs = [
        f"{core_constants.BINDING_TARGET_LABELS[target]}:\n{core_constants.BINDING_TARGET_TOOLTIPS[target]}"
        for target in core_constants.BINDING_TARGETS
    ]
    paragraphs.append(f"Finding pickers:\n{core_constants.BINDING_DETECTION_HINT}")
    return "\n\n".join(paragraphs)


class SizeDialog(QtWidgets.QDialog):
    """Asks for a width and a height."""

    def __init__(self, title, width, height, parent=None):
        """Initializes the dialog.

        Args:
            title (str): Window title.
            width (float): Current width.
            height (float): Current height.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.setWindowTitle(title)
        layout = QtWidgets.QVBoxLayout(self)
        form_layout = widgets.create_form_layout()
        minimum = core_constants.MINIMUM_SAFE_FRAME_SIZE
        self.width_field = widgets.create_double_spin(minimum=minimum)
        self.width_field.setValue(float(width))
        self.height_field = widgets.create_double_spin(minimum=minimum)
        self.height_field.setValue(float(height))
        widgets.build_form_row(form_layout, "Width", self.width_field, "Full width, centered on X = 0.")
        widgets.build_form_row(form_layout, "Height", self.height_field, "Full height, centered on Y = 0.")
        layout.addLayout(form_layout)
        layout.addWidget(create_button_box(self, "Apply"))

    def get_size(self):
        """Gets the entered size.

        Returns:
            tuple: (width, height).
        """
        return self.width_field.value(), self.height_field.value()


class BindingDialog(QtWidgets.QDialog):
    """Chooses how a picker is bound to a rig in the scene."""

    def __init__(
        self,
        project_name,
        namespaces,
        storage_mode,
        binding_target,
        has_file,
        parent=None,
        current_namespace="",
        rig_root_finder=None,
    ):
        """Initializes the dialog.

        Args:
            project_name (str): Picker name.
            namespaces (list): Namespaces offered (rig instances).
            storage_mode (str): Default storage mode.
            binding_target (str): Default binding target.
            has_file (bool): Whether the picker was saved to a file (linked modes need one).
            parent (QWidget, optional): Parent widget.
            current_namespace (str, optional): Preselected namespace.
            rig_root_finder (callable, optional): Returns the detected rig root for a namespace (shown to the user).
        """
        super().__init__(parent)
        self.rig_root_finder = rig_root_finder
        self.setWindowTitle("Store Picker in Scene")
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(
            create_hint_label(f'Stores "{project_name}" in the scene so it opens automatically with the rig.')
        )
        form_layout = widgets.create_form_layout()
        self.namespace_combo = QtWidgets.QComboBox()
        self.namespace_combo.setEditable(True)
        for namespace in namespaces or [""]:
            self.namespace_combo.addItem(namespace or "(root namespace)", namespace)
        self.namespace_combo.setCurrentIndex(max(0, self.namespace_combo.findData(current_namespace)))
        widgets.build_form_row(form_layout, "Rig Namespace", self.namespace_combo, "Rig the picker is bound to.")
        self.storage_buttons = {}
        storage_layout = QtWidgets.QVBoxLayout()
        for mode in core_constants.STORAGE_MODES:
            radio_button = QtWidgets.QRadioButton(core_constants.STORAGE_MODE_LABELS[mode])
            radio_button.setToolTip(core_constants.STORAGE_MODE_TOOLTIPS[mode])
            radio_button.toggled.connect(lambda checked: self.refresh_explanation())
            radio_button.setEnabled(has_file or mode == core_constants.STORAGE_EMBEDDED)
            storage_layout.addWidget(radio_button)
            self.storage_buttons[mode] = radio_button
        selected_mode = storage_mode if has_file else core_constants.STORAGE_EMBEDDED
        self.storage_buttons.get(selected_mode, self.storage_buttons[core_constants.STORAGE_EMBEDDED]).setChecked(True)
        form_layout.addRow("Storage", storage_layout)
        if not has_file:
            form_layout.addRow("", create_hint_label("Save the picker to a file to enable linked storage."))
        target_options = [
            (target, core_constants.BINDING_TARGET_LABELS[target]) for target in core_constants.BINDING_TARGETS
        ]
        self.target_combo = create_combo(target_options, binding_target)
        for index, target in enumerate(core_constants.BINDING_TARGETS):
            self.target_combo.setItemData(
                index, core_constants.BINDING_TARGET_TOOLTIPS[target], QtCore.Qt.ItemDataRole.ToolTipRole
            )
        widgets.build_form_row(form_layout, "Store On", self.target_combo, build_binding_target_help())
        self.target_combo.currentIndexChanged.connect(lambda index: self.refresh_explanation())
        self.namespace_combo.currentIndexChanged.connect(lambda index: self.refresh_explanation())
        layout.addLayout(form_layout)
        self.explanation_label = create_hint_label("")
        self.explanation_label.setTextFormat(QtCore.Qt.TextFormat.RichText)
        layout.addWidget(self.explanation_label)
        layout.addWidget(create_button_box(self, "Store"))
        self.refresh_explanation()

    def refresh_explanation(self):
        """Explains what the chosen options will do, including the detected rig root."""
        if getattr(self, "explanation_label", None) is None:
            return  # Still building the dialog.
        values = self.get_values()
        storage_text = {
            core_constants.STORAGE_LINKED: "only the file path",
            core_constants.STORAGE_EMBEDDED: "a full copy of the picker",
            core_constants.STORAGE_LINKED_FALLBACK: "the file path and a backup copy",
        }.get(values["storage_mode"], "the picker")
        rig_root = self.rig_root_finder(values["namespace"]) if self.rig_root_finder else ""
        rig_root_text = f"<b>{rig_root}</b>" if rig_root else "<i>none found (select the rig's top node)</i>"
        if values["binding_target"] == core_constants.BINDING_TARGET_RIG_ROOT:
            target_text = (
                f"The scene stores {storage_text} on the rig root {rig_root_text}.<br>"
                "Save the rig file afterwards: every scene that references or imports it gets this picker."
            )
        else:
            node_name = f"{values['namespace']}:" if values["namespace"] else ""
            target_text = (
                f"The scene stores {storage_text} on a new node <b>{node_name}"
                f"{core_constants.BINDING_NODE_NAME}</b>, linked to the rig root {rig_root_text}.<br>"
                "Only this scene gets it; a referenced rig file is not changed."
            )
        self.explanation_label.setText(target_text)

    def get_values(self):
        """Gets the chosen values.

        Returns:
            dict: {"namespace", "storage_mode", "binding_target"}.
        """
        namespace = self.namespace_combo.currentData()
        if namespace is None or self.namespace_combo.currentText() != self.namespace_combo.itemText(
            self.namespace_combo.currentIndex()
        ):
            namespace = self.namespace_combo.currentText().strip()
        storage_mode = next(mode for mode, button in self.storage_buttons.items() if button.isChecked())
        return {
            "namespace": namespace or "",
            "storage_mode": storage_mode,
            "binding_target": self.target_combo.currentData(),
        }


class GenerateFromSelectionDialog(QtWidgets.QDialog):
    """Options to create buttons from the selected Maya controls."""

    def __init__(self, settings, node_count, parent=None):
        """Initializes the dialog.

        Args:
            settings (dict): Previous settings (see DEFAULT_GENERATE_SETTINGS).
            node_count (int): Selected node count.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.setWindowTitle("Create Buttons from Selection")
        values = dict(constants.DEFAULT_GENERATE_SETTINGS)
        values.update(settings or {})
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(create_hint_label(f"Creates one button per selected node ({node_count} selected)."))
        form_layout = widgets.create_form_layout()
        layout_options = [(key, constants.GENERATE_LAYOUT_LABELS[key]) for key in constants.GENERATE_LAYOUTS]
        self.layout_combo = create_combo(layout_options, values["layout"])
        self.layout_combo.currentIndexChanged.connect(self.update_state)
        widgets.build_form_row(
            form_layout,
            "Layout",
            self.layout_combo,
            "Projected from Camera keeps the on-screen arrangement of the controls.",
        )
        self.camera_combo = QtWidgets.QComboBox()
        self.camera_combo.addItems(constants.GENERATE_CAMERAS)
        self.camera_combo.setCurrentText(values["camera"])
        widgets.build_form_row(form_layout, "Camera", self.camera_combo, "Camera used to project control positions.")
        self.curve_shapes_checkbox = QtWidgets.QCheckBox("Use control curve shapes")
        self.curve_shapes_checkbox.setToolTip("Draws each button with the projected shape of its NURBS curves.")
        self.curve_shapes_checkbox.setChecked(bool(values["use_curve_shapes"]))
        form_layout.addRow("", self.curve_shapes_checkbox)
        self.layout_size_field = widgets.create_double_spin(minimum=10.0, maximum=10000.0)
        self.layout_size_field.setValue(float(values["layout_size"]))
        widgets.build_form_row(
            form_layout, "Layout Size", self.layout_size_field, "Size of the projected layout on the canvas."
        )
        self.button_size_field = widgets.create_double_spin(minimum=2.0, maximum=1000.0)
        self.button_size_field.setValue(float(values["button_size"]))
        widgets.build_form_row(
            form_layout, "Button Size", self.button_size_field, "Size of buttons without curve shapes."
        )
        self.spacing_field = widgets.create_double_spin(minimum=0.0, maximum=1000.0)
        self.spacing_field.setValue(float(values["spacing"]))
        widgets.build_form_row(
            form_layout, "Spacing", self.spacing_field, "Space between buttons in row, column and grid layouts."
        )
        self.columns_field = QtWidgets.QSpinBox()
        self.columns_field.setRange(1, 100)
        self.columns_field.setValue(int(values["columns"]))
        widgets.build_form_row(form_layout, "Columns", self.columns_field, "Columns in grid layouts.")
        self.use_labels_checkbox = QtWidgets.QCheckBox("Write control names on buttons")
        self.use_labels_checkbox.setChecked(bool(values["use_labels"]))
        form_layout.addRow("", self.use_labels_checkbox)
        self.strip_field = QtWidgets.QLineEdit(values["strip_suffixes"])
        widgets.build_form_row(
            form_layout, "Strip from Labels", self.strip_field, "Comma-separated text removed from labels."
        )
        self.color_checkbox = QtWidgets.QCheckBox("Color by side (left/right/center palette colors)")
        self.color_checkbox.setChecked(bool(values["color_by_side"]))
        form_layout.addRow("", self.color_checkbox)
        layout.addLayout(form_layout)
        layout.addWidget(create_button_box(self, "Create"))
        self.update_state()

    def update_state(self):
        """Enables fields relevant to the chosen layout."""
        is_camera = self.layout_combo.currentData() == constants.LAYOUT_CAMERA
        self.camera_combo.setEnabled(is_camera)
        self.curve_shapes_checkbox.setEnabled(is_camera)
        self.layout_size_field.setEnabled(is_camera)
        self.spacing_field.setEnabled(not is_camera)
        self.columns_field.setEnabled(self.layout_combo.currentData() == constants.LAYOUT_GRID)

    def get_settings(self):
        """Gets the chosen settings.

        Returns:
            dict: Settings.
        """
        return {
            "layout": self.layout_combo.currentData(),
            "camera": self.camera_combo.currentText(),
            "use_curve_shapes": self.curve_shapes_checkbox.isChecked(),
            "layout_size": self.layout_size_field.value(),
            "button_size": self.button_size_field.value(),
            "spacing": self.spacing_field.value(),
            "columns": self.columns_field.value(),
            "strip_suffixes": self.strip_field.text(),
            "use_labels": self.use_labels_checkbox.isChecked(),
            "color_by_side": self.color_checkbox.isChecked(),
        }


class FlattenNoticeDialog(QtWidgets.QDialog):
    """Tells the user that a curve was flattened onto the authoring plane."""

    def __init__(self, curve_name, plane, dropped_value, parent=None):
        """Initializes the dialog.

        Args:
            curve_name (str): Curve name.
            plane (str): Authoring plane.
            dropped_value (float): Largest absolute value found on the dropped axis.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.setWindowTitle("Curve Flattened")
        axis = core_constants.DROPPED_AXIS_BY_PLANE.get(plane, "Y")
        layout = QtWidgets.QVBoxLayout(self)
        message_label = QtWidgets.QLabel(
            f"<b>{curve_name}</b> has points outside the "
            f"{core_constants.AUTHORING_PLANE_LABELS.get(plane, plane)} plane "
            f"(up to {dropped_value:.3f} on {axis}).<br><br>"
            f"Picker shapes are 2D, so the {axis} values were ignored and the curve was drawn as seen from that view."
            "<br>You can change the plane in Preferences > Editing."
        )
        message_label.setWordWrap(True)
        layout.addWidget(message_label)
        self.dont_show_checkbox = QtWidgets.QCheckBox("Don't show this again")
        layout.addWidget(self.dont_show_checkbox)
        button_box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        button_box.accepted.connect(self.accept)
        layout.addWidget(button_box)

    def should_hide_next_time(self):
        """Checks the "Don't show again" option.

        Returns:
            bool: True when the notice should be disabled.
        """
        return self.dont_show_checkbox.isChecked()


class BakeOptionsDialog(QtWidgets.QDialog):
    """Modeless FK/IK bake options (namespace, limbs, direction and frame range)."""

    def __init__(
        self,
        switch_types,
        namespace,
        direction,
        bake_callback,
        parent=None,
        namespace_provider=None,
        range_provider=None,
        selected_range_provider=None,
        switch_type_options=None,
    ):
        """Initializes the dialog.

        Args:
            switch_types (list): Limb switch types.
            namespace (str): Initial namespace.
            direction (str): auto, fk_to_ik or ik_to_fk.
            bake_callback (callable): Called with (namespace, start_frame, end_frame, direction, switch_types).
            parent (QWidget, optional): Parent widget.
            namespace_provider (callable, optional): Returns the namespace of the selection.
            range_provider (callable, optional): Returns the timeline range (start, end).
            selected_range_provider (callable, optional): Returns the selected time slider range or None.
            switch_type_options (list, optional): Known switch types shown as check boxes.
        """
        super().__init__(parent)
        self.setWindowTitle("Bake FK/IK")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self.bake_callback = bake_callback
        self.namespace_provider = namespace_provider
        self.range_provider = range_provider
        self.selected_range_provider = selected_range_provider
        layout = QtWidgets.QVBoxLayout(self)
        form_layout = widgets.create_form_layout()
        namespace_layout = QtWidgets.QHBoxLayout()
        self.namespace_field = QtWidgets.QLineEdit(namespace or "")
        self.namespace_field.setPlaceholderText("(root namespace)")
        namespace_layout.addWidget(self.namespace_field, 1)
        if namespace_provider:
            namespace_button = QtWidgets.QPushButton("From Selection")
            namespace_button.clicked.connect(
                lambda checked=False: self.namespace_field.setText(self.namespace_provider() or "")
            )
            namespace_layout.addWidget(namespace_button)
        form_layout.addRow("Namespace", namespace_layout)
        self.switch_checkboxes = {}
        switch_layout = QtWidgets.QGridLayout()
        all_switch_types = list(switch_type_options or []) or list(switch_types)
        for extra_type in switch_types:
            if extra_type not in all_switch_types:
                all_switch_types.append(extra_type)
        for index, switch_type in enumerate(all_switch_types):
            checkbox = QtWidgets.QCheckBox(switch_type.replace("_", " ").title())
            checkbox.setChecked(switch_type in switch_types)
            self.switch_checkboxes[switch_type] = checkbox
            switch_layout.addWidget(checkbox, index // 2, index % 2)
        form_layout.addRow("Limbs", switch_layout)
        self.direction_combo = create_combo(
            [("auto", "Auto"), ("fk_to_ik", "FK to IK"), ("ik_to_fk", "IK to FK")], direction
        )
        form_layout.addRow("Direction", self.direction_combo)
        range_layout = QtWidgets.QHBoxLayout()
        self.start_field = QtWidgets.QSpinBox()
        self.end_field = QtWidgets.QSpinBox()
        for field in (self.start_field, self.end_field):
            field.setRange(-1000000, 1000000)
            range_layout.addWidget(field)
        timeline_button = QtWidgets.QPushButton("Timeline")
        timeline_button.setToolTip("Uses the playback range.")
        timeline_button.clicked.connect(self.use_timeline_range)
        range_layout.addWidget(timeline_button)
        if selected_range_provider:
            selected_button = QtWidgets.QPushButton("Selected")
            selected_button.setToolTip("Uses the range selected on the time slider.")
            selected_button.clicked.connect(self.use_selected_range)
            range_layout.addWidget(selected_button)
        form_layout.addRow("Frames", range_layout)
        layout.addLayout(form_layout)
        self.status_label = create_hint_label("")
        layout.addWidget(self.status_label)
        button_layout = QtWidgets.QHBoxLayout()
        button_layout.addStretch()
        bake_button = QtWidgets.QPushButton("Bake")
        bake_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.picker_action_fk_ik))
        bake_button.clicked.connect(self.run_bake)
        close_button = QtWidgets.QPushButton("Close")
        close_button.clicked.connect(self.close)
        button_layout.addWidget(bake_button)
        button_layout.addWidget(close_button)
        layout.addLayout(button_layout)
        self.use_timeline_range()

    def use_timeline_range(self):
        """Fills the range from the playback range."""
        if self.range_provider:
            start_frame, end_frame = self.range_provider()
            self.start_field.setValue(int(start_frame))
            self.end_field.setValue(int(end_frame))

    def use_selected_range(self):
        """Fills the range from the time slider selection."""
        frame_range = self.selected_range_provider() if self.selected_range_provider else None
        if frame_range:
            self.start_field.setValue(int(frame_range[0]))
            self.end_field.setValue(int(frame_range[1]))
        else:
            self.status_label.setText("No range is selected on the time slider.")

    def run_bake(self):
        """Runs the bake callback with the chosen options."""
        switch_types = [switch_type for switch_type, checkbox in self.switch_checkboxes.items() if checkbox.isChecked()]
        if not switch_types:
            self.status_label.setText("Select at least one limb.")
            return
        if self.end_field.value() < self.start_field.value():
            self.status_label.setText("The end frame must be after the start frame.")
            return
        try:
            self.bake_callback(
                self.namespace_field.text().strip(),
                self.start_field.value(),
                self.end_field.value(),
                self.direction_combo.currentData(),
                switch_types,
            )
            self.status_label.setText(
                f"Baked {', '.join(switch_types)} ({self.start_field.value()}-{self.end_field.value()})."
            )
        except Exception as error:
            self.status_label.setText(f"Bake failed: {error}")


class SearchReplaceDialog(QtWidgets.QDialog):
    """Search and replace across targets, names, labels, paths and code with a preview."""

    def __init__(self, preview_callback, parent=None, has_selection=False):
        """Initializes the dialog.

        Args:
            preview_callback (callable): Called with (settings) and returns a list of
                (location, old_value, new_value) tuples.
            parent (QWidget, optional): Parent widget.
            has_selection (bool, optional): Enables the "Selected elements only" option.
        """
        super().__init__(parent)
        self.setWindowTitle("Search and Replace")
        self.preview_callback = preview_callback
        layout = QtWidgets.QVBoxLayout(self)
        form_layout = widgets.create_form_layout()
        self.search_field = QtWidgets.QLineEdit()
        self.search_field.setPlaceholderText("L_")
        self.replace_field = QtWidgets.QLineEdit()
        self.replace_field.setPlaceholderText("R_")
        form_layout.addRow("Search", self.search_field)
        form_layout.addRow("Replace", self.replace_field)
        self.field_checkboxes = {}
        fields_layout = QtWidgets.QGridLayout()
        for index, field_key in enumerate(constants.SEARCH_FIELDS):
            checkbox = QtWidgets.QCheckBox(constants.SEARCH_FIELD_LABELS[field_key])
            checkbox.setChecked(field_key in (constants.SEARCH_FIELD_TARGETS, constants.SEARCH_FIELD_NAMES))
            checkbox.toggled.connect(self.update_preview)
            self.field_checkboxes[field_key] = checkbox
            fields_layout.addWidget(checkbox, index // 3, index % 3)
        form_layout.addRow("In", fields_layout)
        self.selection_checkbox = QtWidgets.QCheckBox("Selected elements only")
        self.selection_checkbox.setEnabled(has_selection)
        self.selection_checkbox.setChecked(has_selection)
        self.selection_checkbox.toggled.connect(self.update_preview)
        self.case_checkbox = QtWidgets.QCheckBox("Match case")
        self.case_checkbox.setChecked(True)
        self.case_checkbox.toggled.connect(self.update_preview)
        options_layout = QtWidgets.QHBoxLayout()
        options_layout.addWidget(self.selection_checkbox)
        options_layout.addWidget(self.case_checkbox)
        options_layout.addStretch()
        form_layout.addRow("", options_layout)
        layout.addLayout(form_layout)
        self.preview_table = QtWidgets.QTableWidget(0, 3)
        self.preview_table.setHorizontalHeaderLabels(["Where", "Before", "After"])
        self.preview_table.verticalHeader().setVisible(False)
        self.preview_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.preview_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.preview_table, 1)
        self.count_label = create_hint_label("")
        layout.addWidget(self.count_label)
        layout.addWidget(create_button_box(self, "Replace"))
        self.search_field.textChanged.connect(self.update_preview)
        self.replace_field.textChanged.connect(self.update_preview)
        self.resize(640, 460)

    def get_settings(self):
        """Gets the search settings.

        Returns:
            dict: {"search", "replace", "fields", "selected_only", "match_case"}.
        """
        return {
            "search": self.search_field.text(),
            "replace": self.replace_field.text(),
            "fields": [field_key for field_key, checkbox in self.field_checkboxes.items() if checkbox.isChecked()],
            "selected_only": self.selection_checkbox.isChecked(),
            "match_case": self.case_checkbox.isChecked(),
        }

    def update_preview(self):
        """Refreshes the preview table."""
        changes = self.preview_callback(self.get_settings()) if self.search_field.text() else []
        self.preview_table.setRowCount(0)
        for row_index, (location, old_value, new_value) in enumerate(changes):
            self.preview_table.insertRow(row_index)
            for column_index, value in enumerate((location, old_value, new_value)):
                text = str(value)
                item = QtWidgets.QTableWidgetItem(text if len(text) < 200 else text[:200] + "...")
                item.setToolTip(text[:2000])
                self.preview_table.setItem(row_index, column_index, item)
        self.count_label.setText(f"{len(changes)} change(s)." if self.search_field.text() else "Type a search text.")


class ValidationDialog(QtWidgets.QDialog):
    """Lists validation issues; double-clicking an issue selects its element."""

    issue_activated = QtCore.Signal(str)

    def __init__(self, issues, parent=None):
        """Initializes the dialog.

        Args:
            issues (list): Issues {"level", "message", "component_id", "element_id"}.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.setWindowTitle("Validate Picker")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        layout = QtWidgets.QVBoxLayout(self)
        counts = {
            severity: 0
            for severity in (core_constants.ISSUE_ERROR, core_constants.ISSUE_WARNING, core_constants.ISSUE_INFO)
        }
        for issue in issues:
            level = issue.get("level", core_constants.ISSUE_INFO)
            counts[level] = counts.get(level, 0) + 1
        summary = (
            f"{counts[core_constants.ISSUE_ERROR]} error(s), {counts[core_constants.ISSUE_WARNING]} warning(s), "
            f"{counts[core_constants.ISSUE_INFO]} note(s)."
        )
        layout.addWidget(QtWidgets.QLabel(summary if issues else "No issues found."))
        self.issue_list = QtWidgets.QListWidget()
        colors = {
            core_constants.ISSUE_ERROR: QtGui.QColor(235, 110, 110),
            core_constants.ISSUE_WARNING: QtGui.QColor(230, 180, 90),
            core_constants.ISSUE_INFO: QtGui.QColor(170, 170, 170),
        }
        for issue in issues:
            item = QtWidgets.QListWidgetItem(f"[{issue.get('level', '').upper()}] {issue.get('message', '')}")
            item.setForeground(colors.get(issue.get("level"), colors[core_constants.ISSUE_INFO]))
            element_key = ""
            if issue.get("element_id"):
                element_key = make_element_key(issue.get("component_id", ""), issue["element_id"])
            item.setData(QtCore.Qt.ItemDataRole.UserRole, element_key)
            self.issue_list.addItem(item)
        self.issue_list.itemDoubleClicked.connect(
            lambda item: self.issue_activated.emit(item.data(QtCore.Qt.ItemDataRole.UserRole) or "")
        )
        layout.addWidget(self.issue_list, 1)
        layout.addWidget(create_hint_label("Double-click an issue to select its element."))
        button_box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        button_box.rejected.connect(self.close)
        layout.addWidget(button_box)
        self.resize(560, 360)


class PasteStyleDialog(QtWidgets.QDialog):
    """Chooses which copied sections are pasted."""

    def __init__(self, selected_sections, parent=None):
        """Initializes the dialog.

        Args:
            selected_sections (list): Sections checked by default.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.setWindowTitle("Paste Style")
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(create_hint_label("Choose what to paste on the selected elements."))
        self.checkboxes = {}
        for section in constants.STYLE_SECTIONS:
            checkbox = QtWidgets.QCheckBox(constants.STYLE_SECTION_LABELS[section].replace("&&", "&"))
            checkbox.setChecked(section in (selected_sections or []))
            self.checkboxes[section] = checkbox
            layout.addWidget(checkbox)
        layout.addWidget(create_button_box(self, "Paste"))

    def get_sections(self):
        """Gets the chosen sections.

        Returns:
            list: Section keys.
        """
        return [section for section, checkbox in self.checkboxes.items() if checkbox.isChecked()]
