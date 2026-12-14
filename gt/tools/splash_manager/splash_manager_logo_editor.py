"""Compact per-image logo controls used by the Splash Manager adjustments panel."""

from gt.tools.splash_manager import splash_manager_appearance as appearance
from functools import partial

from gt.ui import qt_import as qt
from gt.ui.resource_library import Icon


class LogoEditor(qt.QtWidgets.QWidget):
    """Edits one logo at a time and emits changes only for user edits."""

    changed = qt.QtCore.Signal()

    def __init__(self, combo_class, icon_button, parent=None):
        """Builds the logo, placement and custom asset controls.

        Args:
            combo_class (type): Splash Manager's width-aware combo box.
            icon_button (callable): Factory for compact toolbar actions.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.values = appearance.image_appearance({}, "")
        self.filenames = []
        self.updating = False
        self.brand = combo_class()
        self.brand.setAccessibleName("Logo to edit")
        for key in appearance.DEFAULT_POSITIONS:
            self.brand.addItem(key.title(), key)
        self.visible_logo = qt.QtWidgets.QCheckBox("Show logo")
        self.visible_logo.setToolTip("Draw this logo on the selected splash image.")
        self.shadow = qt.QtWidgets.QCheckBox("Drop shadow")
        self.shadow.setToolTip("Add a soft shadow behind this logo on the selected image.")
        self.logo_size = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.logo_size.setRange(appearance.MIN_LOGO_SIZE, appearance.MAX_LOGO_SIZE)
        self.logo_size.setAccessibleName("Logo size")
        self.logo_size.setToolTip("Scale this logo relative to its original splash size.")
        self.size_value = qt.QtWidgets.QLabel()
        self.shadow_softness = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.shadow_softness.setRange(0, 100)
        self.shadow_softness.setAccessibleName("Drop shadow softness")
        self.shadow_softness.setToolTip("Adjust the softness of the shadow edge. At 0% the edge is sharp.")
        self.shadow_value = qt.QtWidgets.QLabel()
        self.horizontal = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.vertical = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.horizontal_value = qt.QtWidgets.QLabel()
        self.vertical_value = qt.QtWidgets.QLabel()
        line = qt.QtWidgets.QHBoxLayout()
        for axis, slider, value in (("X", self.horizontal, self.horizontal_value),
                                    ("Y", self.vertical, self.vertical_value)):
            slider.setRange(0, 100)
            slider.setAccessibleName(f"Logo {axis} position")
            slider.setToolTip("Adjust the logo within the splash margins.")
            value.setMinimumWidth(value.fontMetrics().boundingRect("100%").width() + 2)
            line.addWidget(qt.QtWidgets.QLabel(axis))
            line.addWidget(slider, 1)
            line.addWidget(value)
        self.templates = qt.QtWidgets.QToolButton()
        self.templates.setText("Template")
        self.templates.setAccessibleName("Position template")
        self.templates.setToolTip("Load a starting position for the X and Y sliders.")
        self.templates.setStyleSheet("QToolButton {padding-right: 12px;}")
        self.template_menu = qt.QtWidgets.QMenu(self.templates)
        for name in appearance.POSITIONS:
            action = self.template_menu.addAction(name)
            action.triggered.connect(partial(self.load_template, name))
        self.templates.setMenu(self.template_menu)
        self.templates.setPopupMode(qt.QtWidgets.QToolButton.InstantPopup)
        line.addWidget(self.templates)

        self.asset_row = qt.QtWidgets.QWidget()
        assets = qt.QtWidgets.QHBoxLayout(self.asset_row)
        assets.setContentsMargins(0, 0, 0, 0)
        self.asset = qt.QtWidgets.QComboBox()
        self.asset.setAccessibleName("Custom logo file")
        self.asset.setSizeAdjustPolicy(qt.QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.asset.setMinimumContentsLength(10)
        self.asset.setToolTip("Choose a PNG from the shared logo folder.")
        self.import_button = icon_button("Import PNG", Icon.ui_plus, show_text=True)
        self.import_button.setToolTip("Copy a PNG to the logo library and use it on this image.")
        self.delete_button = icon_button("Delete imported logo", Icon.ui_trash)
        assets.addWidget(self.asset, 1)
        assets.addWidget(self.import_button)
        assets.addWidget(self.delete_button)
        header = qt.QtWidgets.QHBoxLayout()
        header.addWidget(qt.QtWidgets.QLabel("Logo"))
        header.addWidget(self.brand)
        header.addWidget(self.visible_logo)
        header.addStretch()
        size_row = qt.QtWidgets.QHBoxLayout()
        size_row.addWidget(qt.QtWidgets.QLabel("Logo size"))
        size_row.addWidget(self.logo_size, 1)
        size_row.addWidget(self.size_value)
        shadow_row = qt.QtWidgets.QHBoxLayout()
        shadow_row.addWidget(self.shadow)
        shadow_row.addWidget(qt.QtWidgets.QLabel("Softness"))
        shadow_row.addWidget(self.shadow_softness, 1)
        shadow_row.addWidget(self.shadow_value)
        layout = qt.QtWidgets.QVBoxLayout(self)
        layout.addLayout(header)
        layout.addLayout(line)
        layout.addLayout(size_row)
        layout.addLayout(shadow_row)
        layout.addWidget(self.asset_row)
        layout.addStretch()
        self.brand.currentIndexChanged.connect(self.sync)
        self.visible_logo.toggled.connect(self.edit_visibility)
        self.shadow.toggled.connect(self.edit_shadow)
        self.logo_size.valueChanged.connect(self.edit_size_and_softness)
        self.shadow_softness.valueChanged.connect(self.edit_size_and_softness)
        self.horizontal.valueChanged.connect(self.edit_coordinates)
        self.vertical.valueChanged.connect(self.edit_coordinates)
        self.asset.currentIndexChanged.connect(self.edit_asset)

    def set_values(self, values, filenames):
        """Loads a selected image's settings and the current reusable logo library.

        Args:
            values (dict): Independent appearance values for the selected image.
            filenames (list): Available custom PNG basenames.
        """
        self.values = values
        self.filenames = filenames
        self.updating = True
        self.asset.clear()
        self.asset.addItem("Choose a PNG", "")
        for name in filenames:
            self.asset.addItem(name, name)
        name = values["custom_file"]
        if name and self.asset.findData(name) < 0:
            self.asset.addItem(f"{name} (missing)", name)
        self.asset.setCurrentIndex(self.asset.findData(name))
        self.updating = False
        self.sync()

    def sync(self):
        """Shows the chosen brand's controls without altering the image settings."""
        self.updating = True
        brand = self.brand.currentData()
        logo = self.values[brand]
        position = logo["position"]
        manual = isinstance(position, list)
        horizontal, vertical = position if manual else appearance.POSITIONS[position]
        self.visible_logo.setChecked(logo["enabled"])
        self.visible_logo.setEnabled(brand != "custom" or bool(self.values["custom_file"]))
        self.shadow.setChecked(logo.get("shadow", False))
        self.shadow.setEnabled(logo["enabled"])
        self.logo_size.setValue(logo.get("size", 100))
        self.logo_size.setEnabled(logo["enabled"])
        self.shadow_softness.setValue(logo.get("shadow_softness", appearance.DEFAULT_SHADOW_SOFTNESS))
        self.shadow_softness.setEnabled(logo["enabled"] and self.shadow.isChecked())
        self.size_value.setText(f"{self.logo_size.value()}%")
        self.shadow_value.setText(f"{self.shadow_softness.value()}%")
        self.horizontal_value.setText(f"{horizontal}%")
        self.vertical_value.setText(f"{vertical}%")
        self.delete_button.setEnabled(self.values["custom_file"] in self.filenames)
        self.horizontal.setValue(horizontal)
        self.vertical.setValue(vertical)
        for widget in (self.templates, self.horizontal, self.vertical):
            widget.setEnabled(logo["enabled"])
        self.asset_row.setVisible(brand == "custom")
        self.updating = False

    def edit_visibility(self, enabled):
        """Stores visibility for the current image and logo.

        Args:
            enabled (bool): Whether to include the selected logo.
        """
        if not self.updating:
            self.values[self.brand.currentData()]["enabled"] = enabled
            self.sync()
            self.changed.emit()

    def edit_shadow(self, enabled):
        """Sets the selected logo's shadow on this image.

        Args:
            enabled (bool): Whether to draw the drop shadow.
        """
        if not self.updating:
            logo = self.values[self.brand.currentData()]
            if enabled:
                logo["shadow"] = True
            else:
                logo.pop("shadow", None)
            self.sync()
            self.changed.emit()

    def edit_size_and_softness(self):
        """Applies the selected logo's scale and shadow softness to the draft."""
        if self.updating:
            return
        logo = self.values[self.brand.currentData()]
        for field, slider, default in (("size", self.logo_size, 100),
                                       ("shadow_softness", self.shadow_softness, appearance.DEFAULT_SHADOW_SOFTNESS)):
            if slider.value() == default:
                logo.pop(field, None)
            else:
                logo[field] = slider.value()
        self.sync()
        self.changed.emit()

    def load_template(self, name, checked=False):
        """Loads coordinates from the selected menu template.

        Args:
            name (str): Position template label.
            checked (bool): Qt action checked state.
        """
        self.values[self.brand.currentData()]["position"] = list(appearance.POSITIONS[name])
        self.sync()
        self.changed.emit()

    def edit_coordinates(self):
        """Switches to explicit coordinates when either slider is adjusted."""
        if not self.updating:
            self.values[self.brand.currentData()]["position"] = [self.horizontal.value(), self.vertical.value()]
            self.sync()
            self.changed.emit()

    def edit_asset(self):
        """Uses the selected shared asset on this splash."""
        if not self.updating:
            name = self.asset.currentData() or ""
            self.values["custom_file"] = name
            self.values["custom"]["enabled"] = bool(name)
            self.sync()
            self.changed.emit()
