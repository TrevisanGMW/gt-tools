"""
Control Picker Inspector

Property panel for the selected picker elements. The panel never changes data itself: it emits the key path
and new value (``style.fill``, ``geometry.x``...) and the controller applies it to every selected element
under one undo step. Named requests (shape browser, curve capture, image browse...) are emitted through
``request_triggered`` so Maya-dependent work stays in the controller.
"""

from gt.core.control_picker import picker_constants as core_constants
from gt.tools.control_picker import control_picker_action_editor as action_editor
from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker import control_picker_widgets as widgets
from gt.ui.collapsible_section import CollapsibleSection
from gt.ui.color_swatch_button import ColorSwatchButton
import gt.ui.qt_import as ui_qt
import gt.ui.resource_library as ui_res_lib

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets

REQUEST_SHAPE_BROWSE = "shape_browse"
REQUEST_SHAPE_FROM_CURVE = "shape_from_curve"
REQUEST_SHAPE_TO_MAYA = "shape_to_maya"
REQUEST_SHAPE_UPDATE_FROM_CURVE = "shape_update_from_curve"
REQUEST_SHAPE_SAVE = "shape_save"
REQUEST_IMAGE_BROWSE = "image_browse"
REQUEST_TARGETS_ADD_SELECTED = "targets_add_selected"
REQUEST_TARGETS_REPLACE_SELECTED = "targets_replace_selected"
REQUEST_TARGETS_SELECT = "targets_select"
SHAPE_STORED_TOOLTIP = (
    "Name of the library shape this outline came from.\n"
    "The outline points are stored in the picker, so the shape file is not needed to open it elsewhere."
)


class OverrideColorField(QtWidgets.QWidget):
    """Color swatch with an "Override" check box. Unchecked means automatic (empty value)."""

    value_changed = QtCore.Signal(str)

    def __init__(self, parent=None):
        """Initializes the field.

        Args:
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.override_checkbox = QtWidgets.QCheckBox("Override")
        self.override_checkbox.setToolTip("When off, the color is derived automatically from the fill color.")
        self.swatch = ColorSwatchButton(swatch_size=16)
        layout.addWidget(self.override_checkbox)
        layout.addWidget(self.swatch, 1)
        self.override_checkbox.toggled.connect(self.on_override_toggled)
        self.swatch.color_changed.connect(lambda value: self.value_changed.emit(value))

    def on_override_toggled(self, checked):
        """Switches between automatic and custom color.

        Args:
            checked (bool): Override state.
        """
        self.swatch.setEnabled(checked)
        self.value_changed.emit(self.swatch.get_value() if checked else "")

    def set_value(self, value):
        """Shows a value without emitting.

        Args:
            value (str): Color value ("" for automatic).
        """
        blocked = self.override_checkbox.blockSignals(True)
        self.override_checkbox.setChecked(bool(value))
        self.override_checkbox.blockSignals(blocked)
        self.swatch.setEnabled(bool(value))
        self.swatch.set_value(value or core_constants.SELECTED_BORDER_COLOR)

    def set_palette(self, entries):
        """Sets palette entries.

        Args:
            entries (list): Palette entries.
        """
        self.swatch.set_palette(entries)


class ElementInspector(QtWidgets.QWidget):
    """Properties of the edit-selected elements."""

    value_changed = QtCore.Signal(str, object)
    targets_changed = QtCore.Signal(list)
    actions_changed = QtCore.Signal(list)
    request_triggered = QtCore.Signal(str)

    def __init__(self, parent=None, action_hooks=None):
        """Initializes the inspector.

        Args:
            parent (QWidget, optional): Parent widget.
            action_hooks (dict, optional): Hooks forwarded to the action editor.
        """
        super().__init__(parent)
        self.loading = False
        self.setters = {}
        self.palette_widgets = []
        self.section_by_name = {}
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        self.header_label = QtWidgets.QLabel("")
        self.header_label.setWordWrap(True)
        self.header_label.setContentsMargins(6, 4, 6, 4)
        main_layout.addWidget(self.header_label)
        self.empty_label = QtWidgets.QLabel("Select elements on the canvas or in the outliner to edit them.")
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet("color: rgb(140, 140, 140); padding: 20px;")
        main_layout.addWidget(self.empty_label)
        self.content_widget = QtWidgets.QWidget()
        self.content_layout = QtWidgets.QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(0)
        main_layout.addWidget(self.content_widget)
        main_layout.addStretch()
        self.build_element_section()
        self.build_geometry_section()
        self.build_shape_section()
        self.build_style_section()
        self.build_text_section()
        self.build_image_section()
        self.build_targets_section()
        self.build_actions_section(action_hooks)
        self.set_elements([])

    # ------------------------------------------------------------------ Build helpers
    def add_section(self, name, title, expanded=True):
        """Adds a collapsible section with a form layout.

        Args:
            name (str): Section key.
            title (str): Header text.
            expanded (bool, optional): Initial state.

        Returns:
            QFormLayout: Form layout of the section.
        """
        section = CollapsibleSection(title, expanded=expanded)
        form_layout = widgets.create_form_layout()
        section.content_layout.addLayout(form_layout)
        self.content_layout.addWidget(section)
        self.section_by_name[name] = section
        return form_layout

    def emit_value(self, key_path, value):
        """Emits a value change unless the panel is loading.

        Args:
            key_path (str): Element key path.
            value (object): New value.
        """
        if not self.loading:
            self.value_changed.emit(key_path, value)

    def add_line_field(self, form_layout, label, key_path, tooltip="", placeholder=""):
        """Adds a line edit committed on editing finished.

        Args:
            form_layout (QFormLayout): Layout.
            label (str): Row label.
            key_path (str): Element key path.
            tooltip (str, optional): Tooltip.
            placeholder (str, optional): Placeholder text.

        Returns:
            QLineEdit: Field.
        """
        field = QtWidgets.QLineEdit()
        field.setPlaceholderText(placeholder)
        field.editingFinished.connect(lambda: self.emit_value(key_path, field.text()) if field.isModified() else None)
        widgets.build_form_row(form_layout, label, field, tooltip)

        def set_text(value):
            """Shows a value.

            Args:
                value (object): Value.
            """
            field.setText(str(value if value is not None else ""))
            field.setModified(False)

        self.setters[key_path] = set_text
        return field

    def add_spin_field(self, form_layout, label, key_path, tooltip="", minimum=-100000.0, maximum=100000.0, decimals=1):
        """Adds a double spin box.

        Args:
            form_layout (QFormLayout or None): Layout. When None the field is not added to a row.
            label (str): Row label.
            key_path (str): Element key path.
            tooltip (str, optional): Tooltip.
            minimum (float, optional): Minimum.
            maximum (float, optional): Maximum.
            decimals (int, optional): Decimals.

        Returns:
            QDoubleSpinBox: Field.
        """
        field = widgets.create_double_spin(
            minimum=minimum, maximum=maximum, decimals=decimals, step=1.0 if decimals < 2 else 0.05
        )
        field.valueChanged.connect(lambda value: self.emit_value(key_path, float(value)))
        if form_layout is not None:
            widgets.build_form_row(form_layout, label, field, tooltip)
        elif tooltip:
            field.setToolTip(tooltip)
        self.setters[key_path] = lambda value: field.setValue(float(value or 0.0))
        return field

    def add_combo_field(self, form_layout, label, key_path, options, tooltip=""):
        """Adds a combo box.

        Args:
            form_layout (QFormLayout): Layout.
            label (str): Row label.
            key_path (str): Element key path.
            options (list): Tuples (value, label).
            tooltip (str, optional): Tooltip.

        Returns:
            QComboBox: Field.
        """
        field = QtWidgets.QComboBox()
        for option_value, option_label in options:
            field.addItem(option_label, option_value)
        field.currentIndexChanged.connect(lambda index: self.emit_value(key_path, field.itemData(index)))
        widgets.build_form_row(form_layout, label, field, tooltip)

        def set_combo(value):
            """Shows a value.

            Args:
                value (object): Value.
            """
            index = field.findData(value)
            if index < 0 and value:
                field.addItem(f"{value} (missing)", value)
                index = field.count() - 1
            field.setCurrentIndex(max(0, index))

        self.setters[key_path] = set_combo
        return field

    def add_check_field(self, label, key_path, tooltip=""):
        """Creates a check box (not added to a layout).

        Args:
            label (str): Text.
            key_path (str): Element key path.
            tooltip (str, optional): Tooltip.

        Returns:
            QCheckBox: Field.
        """
        field = QtWidgets.QCheckBox(label)
        field.setToolTip(tooltip)
        field.toggled.connect(lambda checked: self.emit_value(key_path, bool(checked)))
        self.setters[key_path] = lambda value: field.setChecked(bool(value))
        return field

    def add_color_field(self, form_layout, label, key_path, tooltip="", allow_none=True):
        """Adds a color swatch.

        Args:
            form_layout (QFormLayout): Layout.
            label (str): Row label.
            key_path (str): Element key path.
            tooltip (str, optional): Tooltip.
            allow_none (bool, optional): Offers "No Color".

        Returns:
            ColorSwatchButton: Field.
        """
        field = ColorSwatchButton(swatch_size=16, allow_none=allow_none)
        field.color_changed.connect(lambda value: self.emit_value(key_path, value))
        widgets.build_form_row(form_layout, label, field, tooltip)
        self.setters[key_path] = lambda value: field.set_value(value)
        self.palette_widgets.append(field)
        return field

    def add_override_color_field(self, form_layout, label, key_path, tooltip=""):
        """Adds a color field that can be automatic.

        Args:
            form_layout (QFormLayout): Layout.
            label (str): Row label.
            key_path (str): Element key path.
            tooltip (str, optional): Tooltip.

        Returns:
            OverrideColorField: Field.
        """
        field = OverrideColorField()
        field.value_changed.connect(lambda value: self.emit_value(key_path, value))
        widgets.build_form_row(form_layout, label, field, tooltip)
        self.setters[key_path] = field.set_value
        self.palette_widgets.append(field)
        return field

    def create_request_button(self, text, icon_path, tooltip, request_name):
        """Creates a button that emits a named request.

        Args:
            text (str): Button text.
            icon_path (str): Icon file.
            tooltip (str): Tooltip.
            request_name (str): Request emitted on click.

        Returns:
            QPushButton: Button.
        """
        button = QtWidgets.QPushButton(text)
        if icon_path:
            button.setIcon(QtGui.QIcon(icon_path))
        button.setToolTip(tooltip)
        button.clicked.connect(lambda checked=False: self.request_triggered.emit(request_name))
        return button

    # ------------------------------------------------------------------ Sections
    def build_element_section(self):
        """Builds the general element properties."""
        form_layout = self.add_section("element", "Element")
        self.name_field = self.add_line_field(
            form_layout, "Name", "name", "Unique name inside the component. Used by scripts and links.", "Optional"
        )
        self.kind_label = QtWidgets.QLabel("")
        form_layout.addRow("Kind", self.kind_label)
        self.layer_combo = self.add_combo_field(
            form_layout, "Layer", "layer", [("", "(No Layer)")], "Layers can be hidden by animators or by actions."
        )
        self.parent_combo = self.add_combo_field(
            form_layout, "Parent", "parent", [("", "(No Parent)")], "Parent element. Used for hierarchy selection."
        )
        self.add_combo_field(
            form_layout,
            "Draw Order",
            "draw_layer",
            [(layer, core_constants.DRAW_LAYER_LABELS[layer]) for layer in core_constants.DRAW_LAYERS],
            "Background elements are always drawn behind and Foreground always on top; inside each group\n"
            "the outliner order decides (Bring to Front / Send to Back). So sorting the outliner never\n"
            "hides buttons behind background shapes.",
        )
        self.add_line_field(form_layout, "Tooltip", "tooltip", "Shown when hovering the element.", "Optional")
        self.interactive_checkbox = self.add_check_field(
            "Clickable", "interactive", "When off, clicks pass through (useful for background images and labels)."
        )
        form_layout.addRow("", self.interactive_checkbox)
        self.locked_checkbox = self.add_check_field(
            "Locked in Edit Mode",
            "locked",
            "Locked elements cannot be clicked or box-selected on the canvas in Edit Mode,\n"
            "so background shapes are not grabbed by accident.\n"
            "They can still be selected in the outliner. Animators are not affected.",
        )
        form_layout.addRow("", self.locked_checkbox)

    def build_geometry_section(self):
        """Builds position and size fields."""
        form_layout = self.add_section("geometry", "Geometry")
        position_layout = QtWidgets.QHBoxLayout()
        size_layout = QtWidgets.QHBoxLayout()
        minimum_size = core_constants.MINIMUM_ELEMENT_SIZE
        spin_rows = [
            (position_layout, "X", "geometry.x", "Center X.", -100000.0),
            (position_layout, "Y", "geometry.y", "Center Y.", -100000.0),
            (size_layout, "W", "geometry.width", "Width.", minimum_size),
            (size_layout, "H", "geometry.height", "Height.", minimum_size),
        ]
        for row_layout, axis_label, key_path, tooltip, minimum in spin_rows:
            spin_box = self.add_spin_field(None, axis_label, key_path, tooltip, minimum=minimum)
            row_layout.addWidget(QtWidgets.QLabel(axis_label))
            row_layout.addWidget(spin_box, 1)
        form_layout.addRow("Position", position_layout)
        form_layout.addRow("Size", size_layout)
        options = [(anchor, core_constants.PIN_ANCHOR_LABELS[anchor]) for anchor in core_constants.PIN_ANCHORS]
        self.add_combo_field(
            form_layout,
            "Pin",
            "geometry.pinned",
            options,
            "Pinned elements stay attached to a corner of the panel and ignore pan and zoom.\n"
            "Their position becomes a pixel offset from that corner.",
        )

    def build_shape_section(self):
        """Builds shape fields and curve actions."""
        form_layout = self.add_section("shape", "Shape")
        options = [
            (shape_type, core_constants.SHAPE_TYPE_LABELS[shape_type]) for shape_type in core_constants.SHAPE_TYPES
        ]
        self.shape_type_combo = self.add_combo_field(form_layout, "Type", "shape.type", options)
        self.radius_field = self.add_spin_field(
            form_layout, "Corner Radius", "shape.radius", "Corner radius of rounded rectangles.", minimum=0.0
        )
        preview_layout = QtWidgets.QHBoxLayout()
        self.shape_preview = QtWidgets.QLabel()
        self.shape_preview.setFixedSize(constants.SHAPE_THUMBNAIL_SIZE, constants.SHAPE_THUMBNAIL_SIZE)
        self.shape_source_label = QtWidgets.QLabel("")
        self.shape_source_label.setWordWrap(True)
        preview_layout.addWidget(self.shape_preview)
        preview_layout.addWidget(self.shape_source_label, 1)
        form_layout.addRow("", preview_layout)
        button_grid = QtWidgets.QGridLayout()
        button_grid.setSpacing(3)
        shape_buttons = [
            (
                "Shape Library...",
                ui_res_lib.Icon.picker_shape_library,
                "Pick a shape from the shape libraries.",
                REQUEST_SHAPE_BROWSE,
            ),
            (
                "From Selected Curve",
                ui_res_lib.Icon.picker_from_curve,
                "Uses the NURBS curve selected in Maya as the shape.\nCurves are flattened on the authoring plane.",
                REQUEST_SHAPE_FROM_CURVE,
            ),
            (
                "Edit as Maya Curve",
                ui_res_lib.Icon.picker_curve_to_maya,
                "Creates a Maya curve from this shape so you can edit it with Maya tools.\n"
                'Use "Update from Curve" when you are done.',
                REQUEST_SHAPE_TO_MAYA,
            ),
            (
                "Update from Curve",
                ui_res_lib.Icon.picker_refresh,
                'Reads the curve created with "Edit as Maya Curve" (or the selected curve) back into this shape.',
                REQUEST_SHAPE_UPDATE_FROM_CURVE,
            ),
            (
                "Save to Library",
                ui_res_lib.Icon.picker_save_shape,
                "Saves this shape as a .crv file in your shape folder.",
                REQUEST_SHAPE_SAVE,
            ),
        ]
        self.shape_buttons = []
        for index, (text, icon_path, tooltip, request_name) in enumerate(shape_buttons):
            button = self.create_request_button(text, icon_path, tooltip, request_name)
            self.shape_buttons.append(button)
            button_grid.addWidget(button, index // 2, index % 2)
        form_layout.addRow(button_grid)

    def build_style_section(self):
        """Builds fill, border and state color fields."""
        form_layout = self.add_section("style", "Style")
        self.add_color_field(form_layout, "Fill", "style.fill", "Fill color. Use the arrow to pick a palette color.")
        self.add_color_field(form_layout, "Border", "style.border", "Border color.")
        self.add_spin_field(
            form_layout,
            "Border Width",
            "style.border_width",
            "Border width in canvas units.",
            minimum=0.0,
            maximum=50.0,
        )
        self.add_spin_field(
            form_layout, "Opacity", "style.opacity", "Element opacity (0 to 1).", minimum=0.0, maximum=1.0, decimals=2
        )
        self.add_override_color_field(
            form_layout, "Hover Fill", "style.hover_fill", "Fill while the mouse is over the element."
        )
        self.add_override_color_field(
            form_layout, "Selected Fill", "style.selected_fill", "Fill while the targets are selected."
        )
        self.add_override_color_field(
            form_layout, "Selected Border", "style.selected_border", "Border while the targets are selected."
        )

    def build_text_section(self):
        """Builds text fields."""
        form_layout = self.add_section("text", "Text")
        self.add_line_field(
            form_layout, "Text", "text.content", "Text drawn on the element. Use \\n for new lines.", "Optional"
        )
        size_spin = QtWidgets.QSpinBox()
        size_spin.setRange(1, 200)
        size_spin.setKeyboardTracking(False)
        size_spin.valueChanged.connect(lambda value: self.emit_value("text.size", int(value)))
        self.setters["text.size"] = lambda value: size_spin.setValue(int(value or core_constants.DEFAULT_TEXT_SIZE))
        font_layout = QtWidgets.QHBoxLayout()
        font_layout.addWidget(size_spin)
        font_layout.addWidget(self.add_check_field("Bold", "text.bold"))
        font_layout.addWidget(self.add_check_field("Italic", "text.italic"))
        font_layout.addStretch()
        form_layout.addRow("Size", font_layout)
        self.add_color_field(form_layout, "Color", "text.color", "Text color.", allow_none=False)
        horizontal_options = [(value, value.capitalize()) for value in core_constants.HORIZONTAL_ALIGNMENTS]
        vertical_options = [(value, value.capitalize()) for value in core_constants.VERTICAL_ALIGNMENTS]
        self.add_combo_field(form_layout, "Horizontal", "text.halign", horizontal_options)
        self.add_combo_field(form_layout, "Vertical", "text.valign", vertical_options)

    def build_image_section(self):
        """Builds image fields."""
        form_layout = self.add_section("image", "Image")
        path_layout = QtWidgets.QHBoxLayout()
        self.image_path_field = QtWidgets.QLineEdit()
        self.image_path_field.setPlaceholderText("{picker-dir}/images/body.png")
        self.image_path_field.setToolTip("Image path. Variables such as {picker-dir} are resolved when drawing.")
        self.image_path_field.editingFinished.connect(
            lambda: (
                self.emit_value("image.path", self.image_path_field.text())
                if self.image_path_field.isModified()
                else None
            )
        )
        self.setters["image.path"] = lambda value: self.image_path_field.setText(str(value or ""))
        browse_button = self.create_request_button("...", "", "Browse for an image.", REQUEST_IMAGE_BROWSE)
        browse_button.setFixedWidth(28)
        path_layout.addWidget(self.image_path_field, 1)
        path_layout.addWidget(browse_button)
        form_layout.addRow("Path", path_layout)
        options = [(mode, core_constants.IMAGE_MODE_LABELS[mode]) for mode in core_constants.IMAGE_MODES]
        self.add_combo_field(form_layout, "Mode", "image.mode", options)
        self.add_spin_field(
            form_layout, "Opacity", "image.opacity", "Image opacity (0 to 1).", minimum=0.0, maximum=1.0, decimals=2
        )

    def build_targets_section(self):
        """Builds the target list."""
        section = CollapsibleSection("Targets")
        self.targets_widget = widgets.TargetListWidget()
        self.targets_widget.setToolTip("Maya nodes controlled by this element, stored without namespaces.")
        self.targets_widget.items_changed.connect(
            lambda items: None if self.loading else self.targets_changed.emit(items)
        )
        self.targets_widget.add_selected_requested.connect(
            lambda: self.request_triggered.emit(REQUEST_TARGETS_ADD_SELECTED)
        )
        self.targets_widget.replace_selected_requested.connect(
            lambda: self.request_triggered.emit(REQUEST_TARGETS_REPLACE_SELECTED)
        )
        self.targets_widget.select_in_scene_requested.connect(
            lambda: self.request_triggered.emit(REQUEST_TARGETS_SELECT)
        )
        section.content_layout.addWidget(self.targets_widget)
        self.content_layout.addWidget(section)
        self.section_by_name["targets"] = section

    def build_actions_section(self, action_hooks):
        """Builds the action list.

        Args:
            action_hooks (dict): Hooks forwarded to the action editor.
        """
        section = CollapsibleSection("Actions")
        hint_label = QtWidgets.QLabel("Buttons without click actions select their targets.")
        hint_label.setStyleSheet("color: rgb(140, 140, 140);")
        hint_label.setWordWrap(True)
        self.actions_widget = action_editor.ActionListWidget(hooks=action_hooks)
        self.actions_widget.actions_changed.connect(
            lambda actions: None if self.loading else self.actions_changed.emit(actions)
        )
        section.content_layout.addWidget(hint_label)
        section.content_layout.addWidget(self.actions_widget)
        self.content_layout.addWidget(section)
        self.section_by_name["actions"] = section

    # ------------------------------------------------------------------ Data
    def set_palette(self, entries):
        """Sets palette entries on every color field.

        Args:
            entries (list): Palette entries.
        """
        for widget in self.palette_widgets:
            widget.set_palette(entries)

    def set_choices(self, layers, parent_options):
        """Fills the layer and parent combo boxes.

        Args:
            layers (list): Layer dictionaries {"id", "name"}.
            parent_options (list): Tuples (element id, label).
        """
        self.loading = True
        for combo, empty_label, options in (
            (self.layer_combo, "(No Layer)", [(layer["id"], layer["name"]) for layer in layers or []]),
            (self.parent_combo, "(No Parent)", list(parent_options or [])),
        ):
            combo.clear()
            combo.addItem(empty_label, "")
            for option_value, option_label in options:
                combo.addItem(option_label, option_value)
        self.loading = False

    def set_elements(self, elements, read_only=False, missing_targets=None, shape_pixmap=None):
        """Shows the first element's values. Changes apply to every selected element.

        Args:
            elements (list): PickerElement objects.
            read_only (bool, optional): Disables editing (linked components).
            missing_targets (set, optional): Targets missing in the active rig.
            shape_pixmap (QPixmap, optional): Shape thumbnail.
        """
        has_elements = bool(elements)
        self.empty_label.setVisible(not has_elements)
        self.content_widget.setVisible(has_elements)
        self.header_label.setVisible(has_elements)
        if not has_elements:
            return
        element = elements[0]
        self.loading = True
        try:
            header_parts = []
            if len(elements) > 1:
                header_parts.append(
                    f'<b>{len(elements)} elements selected.</b> Showing "{element.get_label()}"; changes apply to all.'
                )
            if read_only:
                header_parts.append(
                    "<span style='color: rgb(230, 180, 90);'>Linked component: read-only. "
                    "Use Make Local in the Component tab to edit.</span>"
                )
            self.header_label.setText("<br>".join(header_parts))
            self.header_label.setVisible(bool(header_parts))
            for key_path, setter in self.setters.items():
                setter(element.get_value(key_path))
            self.kind_label.setText(core_constants.ELEMENT_KIND_LABELS.get(element.kind, element.kind))
            self.name_field.setEnabled(len(elements) == 1 and not read_only)
            self.radius_field.setEnabled(element.shape.get("type") == core_constants.SHAPE_ROUNDED)
            source_text = element.shape.get("source") or ""
            if element.shape.get("type") == core_constants.SHAPE_PATH:
                self.shape_source_label.setText(source_text or "Custom curve")
                self.shape_source_label.setToolTip(SHAPE_STORED_TOOLTIP)
            else:
                self.shape_source_label.setText("Built-in shape")
                self.shape_source_label.setToolTip("")
            self.shape_preview.setPixmap(shape_pixmap if shape_pixmap is not None else QtGui.QPixmap())
            self.targets_widget.set_missing_targets(missing_targets or set())
            self.targets_widget.set_items(element.targets)
            self.actions_widget.set_actions(element.actions, read_only=read_only)
            is_image = element.kind == core_constants.KIND_IMAGE
            self.section_by_name["image"].setVisible(is_image)
            self.section_by_name["text"].setVisible(not is_image)
            for section_name in ("element", "geometry", "shape", "style", "text", "image", "targets"):
                self.section_by_name[section_name].content_widget.setEnabled(not read_only)
        finally:
            self.loading = False

    def get_section_states(self):
        """Gets expanded states of the sections.

        Returns:
            dict: Section key -> expanded.
        """
        return {name: section.is_expanded() for name, section in self.section_by_name.items()}

    def set_section_states(self, states):
        """Restores expanded states.

        Args:
            states (dict): Section key -> expanded.
        """
        for name, expanded in (states or {}).items():
            if name in self.section_by_name:
                self.section_by_name[name].set_expanded(bool(expanded))
