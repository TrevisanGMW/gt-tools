"""
Color Swatch Button

A compact button that previews a color (with a checkerboard behind transparent colors), opens a color
dialog with alpha on click, and can optionally pick named colors from a palette.

Values are strings: "#RRGGBBAA" for custom colors, or "@key" when a palette entry is used.

Import Line:
    from gt.ui.color_swatch_button import ColorSwatchButton
"""

import gt.ui.qt_import as ui_qt

PALETTE_PREFIX = "@"
TRANSPARENT_VALUE = "#00000000"


def hex_to_qcolor(value):
    """Converts "#RGB", "#RRGGBB" or "#RRGGBBAA" to a QColor.

    Args:
        value (str): Hex color.

    Returns:
        QColor: Color (invalid input returns transparent black).
    """
    text = str(value or "").strip().lstrip("#")
    try:
        if len(text) == 3:
            text = "".join(character * 2 for character in text) + "FF"
        elif len(text) == 6:
            text += "FF"
        if len(text) != 8:
            raise ValueError(value)
        red, green, blue, alpha = (int(text[index : index + 2], 16) for index in range(0, 8, 2))
        return ui_qt.QtGui.QColor(red, green, blue, alpha)
    except ValueError:
        return ui_qt.QtGui.QColor(0, 0, 0, 0)


def qcolor_to_hex(color):
    """Converts a QColor to "#RRGGBBAA".

    Args:
        color (QColor): Color.

    Returns:
        str: Hex color with alpha.
    """
    return "#{:02X}{:02X}{:02X}{:02X}".format(color.red(), color.green(), color.blue(), color.alpha())


def create_swatch_pixmap(color, width=22, height=22, border_color=None):
    """Draws a swatch pixmap with a checkerboard behind transparent colors.

    Args:
        color (QColor): Color to preview.
        width (int, optional): Pixmap width.
        height (int, optional): Pixmap height.
        border_color (QColor, optional): Border color. Defaults to dark grey.

    Returns:
        QPixmap: Swatch image.
    """
    pixmap = ui_qt.QtGui.QPixmap(width, height)
    pixmap.fill(ui_qt.QtGui.QColor(0, 0, 0, 0))
    painter = ui_qt.QtGui.QPainter(pixmap)
    checker_size = max(3, int(min(width, height) / 4))
    light_color = ui_qt.QtGui.QColor(200, 200, 200)
    dark_color = ui_qt.QtGui.QColor(130, 130, 130)
    for row_index in range(0, height, checker_size):
        for column_index in range(0, width, checker_size):
            is_light = ((row_index // checker_size) + (column_index // checker_size)) % 2 == 0
            painter.fillRect(
                column_index, row_index, checker_size, checker_size, light_color if is_light else dark_color
            )
    painter.fillRect(0, 0, width, height, color)
    painter.setPen(border_color or ui_qt.QtGui.QColor(20, 20, 20))
    painter.drawRect(0, 0, width - 1, height - 1)
    painter.end()
    return pixmap


class ColorSwatchButton(ui_qt.QtWidgets.QToolButton):
    """Color preview button with a color dialog (alpha supported) and an optional palette menu."""

    color_changed = ui_qt.QtCore.Signal(str)

    def __init__(self, value=TRANSPARENT_VALUE, parent=None, allow_alpha=True, swatch_size=22, allow_none=False):
        """Initializes the button.

        Args:
            value (str, optional): Initial value ("#RRGGBBAA" or "@key").
            parent (QWidget, optional): Parent widget.
            allow_alpha (bool, optional): Shows the alpha channel in the color dialog.
            swatch_size (int, optional): Swatch size in pixels.
            allow_none (bool, optional): Adds a "No Color" entry (fully transparent).
        """
        super().__init__(parent)
        self.allow_alpha = allow_alpha
        self.allow_none = allow_none
        self.swatch_size = swatch_size
        self.palette_entries = []
        self._value = value or TRANSPARENT_VALUE
        self._menu = None
        self.setAutoRaise(False)
        self.setIconSize(ui_qt.QtCore.QSize(swatch_size + 14, swatch_size))
        self.setToolButtonStyle(ui_qt.QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setPopupMode(ui_qt.QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.clicked.connect(self.open_color_dialog)
        self.update_display()

    # ------------------------------------------------------------------ Value
    def get_value(self):
        """Gets the current value.

        Returns:
            str: "#RRGGBBAA" or "@key".
        """
        return self._value

    def set_value(self, value, emit=False):
        """Sets the current value.

        Args:
            value (str): "#RRGGBBAA", "#RRGGBB" or "@key".
            emit (bool, optional): Emits color_changed when True.
        """
        self._value = value or TRANSPARENT_VALUE
        self.update_display()
        if emit:
            self.color_changed.emit(self._value)

    def set_palette(self, entries):
        """Sets palette entries offered in the drop-down menu.

        Args:
            entries (list): Dictionaries {"key", "label", "color"}.
        """
        self.palette_entries = [dict(entry) for entry in entries or []]
        self.update_display()

    def get_display_color(self):
        """Resolves the value into a color for display.

        Returns:
            QColor: Displayed color.
        """
        if str(self._value).startswith(PALETTE_PREFIX):
            entry = self.find_palette_entry(self._value[len(PALETTE_PREFIX) :])
            return hex_to_qcolor(entry.get("color")) if entry else ui_qt.QtGui.QColor(0, 0, 0, 0)
        return hex_to_qcolor(self._value)

    def find_palette_entry(self, key):
        """Finds a palette entry.

        Args:
            key (str): Palette key.

        Returns:
            dict or None: Entry.
        """
        for entry in self.palette_entries:
            if entry.get("key") == key:
                return entry
        return None

    def update_display(self):
        """Refreshes the swatch, the text and the tooltip."""
        color = self.get_display_color()
        self.setIcon(ui_qt.QtGui.QIcon(create_swatch_pixmap(color, self.swatch_size + 14, self.swatch_size)))
        if str(self._value).startswith(PALETTE_PREFIX):
            entry = self.find_palette_entry(self._value[len(PALETTE_PREFIX) :])
            label = entry.get("label") if entry else f"{self._value} (missing)"
            self.setText(label)
            self.setToolTip(f"Palette color: {label}\nClick to pick a custom color. Use the arrow for the palette.")
        else:
            self.setText(qcolor_to_hex(color)[:7] + ("" if color.alpha() == 255 else f" {int(color.alphaF() * 100)}%"))
            self.setToolTip("Click to pick a color. Use the arrow for palette colors.")
        self.setMenu(self.build_menu())

    def build_menu(self):
        """Builds the drop-down menu with palette colors.

        Returns:
            QMenu: Menu (kept referenced by the button).
        """
        previous_menu = self._menu
        self._menu = ui_qt.QtWidgets.QMenu(self)
        if previous_menu is not None:
            previous_menu.deleteLater()
        for entry in self.palette_entries:
            icon = ui_qt.QtGui.QIcon(create_swatch_pixmap(hex_to_qcolor(entry.get("color")), 18, 14))
            action = self._menu.addAction(icon, entry.get("label") or entry.get("key"))
            action.triggered.connect(
                lambda checked=False, key=entry.get("key"): self.set_value(PALETTE_PREFIX + key, True)
            )
        if self.palette_entries:
            self._menu.addSeparator()
        custom_action = self._menu.addAction("Custom Color...")
        custom_action.triggered.connect(self.open_color_dialog)
        if str(self._value).startswith(PALETTE_PREFIX):
            detach_action = self._menu.addAction("Detach from Palette")
            detach_action.setToolTip("Keeps the current color as a custom color.")
            detach_action.triggered.connect(
                lambda checked=False: self.set_value(qcolor_to_hex(self.get_display_color()), True)
            )
        if self.allow_none:
            none_action = self._menu.addAction("No Color")
            none_action.triggered.connect(lambda checked=False: self.set_value(TRANSPARENT_VALUE, True))
        return self._menu

    def open_color_dialog(self):
        """Opens a color dialog and applies the chosen color."""
        options = ui_qt.QtWidgets.QColorDialog.ColorDialogOption.ShowAlphaChannel if self.allow_alpha else None
        initial_color = self.get_display_color()
        if options is not None:
            color = ui_qt.QtWidgets.QColorDialog.getColor(initial_color, self, "Pick Color", options)
        else:
            color = ui_qt.QtWidgets.QColorDialog.getColor(initial_color, self, "Pick Color")
        if color.isValid():
            self.set_value(qcolor_to_hex(color), emit=True)
