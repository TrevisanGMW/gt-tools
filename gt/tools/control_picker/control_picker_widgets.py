"""
Control Picker Widgets

Small reusable widgets of the Control Picker tool: target list, shape thumbnails and the shape browser,
string list editor and labeled form helpers. Widgets only; no Maya calls.
"""

import os

from gt.core.control_picker import picker_constants as core_constants
from gt.core.control_picker import picker_shapes
from gt.tools.control_picker import control_picker_constants as constants
import gt.ui.qt_import as ui_qt
import gt.ui.resource_library as ui_res_lib

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets


def exec_menu(menu, position):
    """Shows a menu modally in both PySide2 and PySide6.

    Args:
        menu (QMenu): Menu.
        position (QPoint): Global position.

    Returns:
        QAction or None: Triggered action.
    """
    exec_function = getattr(menu, "exec", None) or getattr(menu, "exec_")
    return exec_function(position)


def exec_dialog(dialog):
    """Runs a dialog modally in both PySide2 and PySide6.

    Args:
        dialog (QDialog): Dialog.

    Returns:
        int: Dialog result.
    """
    exec_function = getattr(dialog, "exec", None) or getattr(dialog, "exec_")
    return exec_function()


def is_accepted(result):
    """Checks a dialog result.

    Args:
        result (int): Dialog result.

    Returns:
        bool: True when accepted.
    """
    return int(result) == int(QtWidgets.QDialog.DialogCode.Accepted)


def create_dot_icon(hex_color, size=12):
    """Creates a round colored dot icon (used for status markers in lists).

    Args:
        hex_color (str): Color such as "#5BBA47".
        size (int, optional): Pixmap size.

    Returns:
        QIcon: Icon.
    """
    pixmap = QtGui.QPixmap(size, size)
    pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtGui.QPen(QtGui.QColor("#1D1D1D"), 1))
    painter.setBrush(QtGui.QColor(hex_color))
    painter.drawEllipse(QtCore.QRectF(1, 1, size - 2, size - 2))
    painter.end()
    return QtGui.QIcon(pixmap)


def get_library_icon(icon_name):
    """Gets a resource library icon by attribute name.

    Args:
        icon_name (str): Icon attribute name in resource_library.Icon (empty for no icon).

    Returns:
        QIcon: Icon (empty when unknown).
    """
    icon_path = getattr(ui_res_lib.Icon, icon_name, "") if icon_name else ""
    return QtGui.QIcon(icon_path) if icon_path else QtGui.QIcon()


def add_icon_action(menu, icon_name, text, callback=None, tooltip=""):
    """Adds an action with a library icon to a menu.

    Args:
        menu (QMenu): Menu.
        icon_name (str): Icon attribute name in resource_library.Icon.
        text (str): Action text.
        callback (callable, optional): Called without arguments when triggered.
        tooltip (str, optional): Tooltip.

    Returns:
        QAction: Action.
    """
    menu_action = menu.addAction(get_library_icon(icon_name), text)
    if tooltip:
        menu_action.setToolTip(tooltip)
        menu_action.setStatusTip(tooltip)
    if callback is not None:
        menu_action.triggered.connect(lambda checked=False: callback())
    return menu_action


def add_icon_menu(menu, icon_name, title):
    """Adds a submenu with a library icon.

    Args:
        menu (QMenu): Parent menu.
        icon_name (str): Icon attribute name in resource_library.Icon.
        title (str): Submenu title.

    Returns:
        QMenu: Submenu.
    """
    submenu = menu.addMenu(title)
    submenu.setIcon(get_library_icon(icon_name))
    return submenu


class WrappingToolbarLayout(QtWidgets.QLayout):
    """Horizontal layout that wraps its widgets onto extra rows when there is not enough width."""

    def __init__(self, parent=None, spacing=1):
        """Initializes the layout.

        Args:
            parent (QWidget, optional): Widget that receives the layout.
            spacing (int, optional): Space between widgets and rows.
        """
        super().__init__(parent)
        self.layout_items = []
        self.item_spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        """Adds a layout item.

        Args:
            item (QLayoutItem): Item.
        """
        self.layout_items.append(item)

    def count(self):
        """Gets the number of items.

        Returns:
            int: Item count.
        """
        return len(self.layout_items)

    def itemAt(self, index):
        """Gets an item.

        Args:
            index (int): Item index.

        Returns:
            QLayoutItem or None: Item.
        """
        return self.layout_items[index] if 0 <= index < len(self.layout_items) else None

    def takeAt(self, index):
        """Removes an item.

        Args:
            index (int): Item index.

        Returns:
            QLayoutItem or None: Removed item.
        """
        return self.layout_items.pop(index) if 0 <= index < len(self.layout_items) else None

    def expandingDirections(self):
        """Gets the directions the layout can grow in.

        Returns:
            Qt.Orientations: No expansion.
        """
        return QtCore.Qt.Orientation(0)

    def hasHeightForWidth(self):
        """Indicates the height depends on the available width.

        Returns:
            bool: True.
        """
        return True

    def heightForWidth(self, width):
        """Gets the height needed for a width.

        Args:
            width (int): Available width.

        Returns:
            int: Height.
        """
        return self.arrange_items(QtCore.QRect(0, 0, width, 0), apply_geometry=False)

    def setGeometry(self, rect):
        """Places the items.

        Args:
            rect (QRect): Layout rectangle.
        """
        super().setGeometry(rect)
        self.arrange_items(rect, apply_geometry=True)

    def sizeHint(self):
        """Gets the preferred size (everything on one row).

        Returns:
            QSize: Size.
        """
        width = sum(item.sizeHint().width() for item in self.layout_items)
        width += self.item_spacing * max(0, len(self.layout_items) - 1)
        height = max([item.sizeHint().height() for item in self.layout_items] or [0])
        return QtCore.QSize(width, height)

    def minimumSize(self):
        """Gets the minimum size (the widest item).

        Returns:
            QSize: Size.
        """
        width = max([item.minimumSize().width() for item in self.layout_items] or [0])
        height = max([item.minimumSize().height() for item in self.layout_items] or [0])
        return QtCore.QSize(width, height)

    def arrange_items(self, rect, apply_geometry):
        """Places items left to right and wraps them onto new rows.

        Args:
            rect (QRect): Available rectangle.
            apply_geometry (bool): Moves the items when True. Only measures when False.

        Returns:
            int: Height used.
        """
        position_x = rect.x()
        position_y = rect.y()
        row_height = 0
        for item in self.layout_items:
            item_size = item.sizeHint()
            next_x = position_x + item_size.width()
            if next_x > rect.right() + 1 and row_height > 0:
                position_x = rect.x()
                position_y += row_height + self.item_spacing
                next_x = position_x + item_size.width()
                row_height = 0
            if apply_geometry:
                item.setGeometry(QtCore.QRect(QtCore.QPoint(position_x, position_y), item_size))
            position_x = next_x + self.item_spacing
            row_height = max(row_height, item_size.height())
        return position_y + row_height - rect.y()


def create_icon_button(icon_path, tooltip, callback=None, checkable=False, size=constants.TOOLBAR_ICON_SIZE):
    """Creates a compact icon tool button.

    Args:
        icon_path (str): Icon file.
        tooltip (str): Tooltip.
        callback (callable, optional): Clicked callback.
        checkable (bool, optional): Makes the button toggleable.
        size (int, optional): Icon size.

    Returns:
        QToolButton: Button.
    """
    button = QtWidgets.QToolButton()
    button.setIcon(QtGui.QIcon(icon_path))
    button.setIconSize(QtCore.QSize(size, size))
    button.setToolTip(tooltip)
    button.setAutoRaise(True)
    button.setCheckable(checkable)
    if callback:
        button.clicked.connect(lambda checked=False: callback())
    return button


def draw_shape_pixmap(
    subpaths, size=constants.SHAPE_THUMBNAIL_SIZE, fill_color=None, keep_ratio=True, width=1.0, height=1.0
):
    """Draws a thumbnail of normalized subpaths.

    Args:
        subpaths (list): Normalized subpaths.
        size (int, optional): Pixmap size.
        fill_color (QColor, optional): Fill color.
        keep_ratio (bool, optional): Keeps the shape proportions using width/height.
        width (float, optional): Original width (ratio).
        height (float, optional): Original height (ratio).

    Returns:
        QPixmap: Thumbnail.
    """
    pixmap = QtGui.QPixmap(size, size)
    pixmap.fill(QtGui.QColor(0, 0, 0, 0))
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    available_size = size - 2 * constants.THUMBNAIL_PADDING
    draw_width = draw_height = available_size
    if keep_ratio and width > 0 and height > 0:
        largest_side = max(width, height)
        draw_width = available_size * width / largest_side
        draw_height = available_size * height / largest_side
    painter_path = QtGui.QPainterPath()
    painter_path.setFillRule(QtCore.Qt.FillRule.OddEvenFill)
    for subpath in subpaths or []:
        polygon = QtGui.QPolygonF(
            [
                QtCore.QPointF(size / 2.0 + point[0] * draw_width, size / 2.0 + point[1] * draw_height)
                for point in subpath
            ]
        )
        painter_path.addPolygon(polygon)
        painter_path.closeSubpath()
    painter.fillPath(painter_path, fill_color or QtGui.QColor(190, 190, 190))
    painter.setPen(QtGui.QPen(QtGui.QColor(30, 30, 30), 1.2))
    painter.drawPath(painter_path)
    painter.end()
    return pixmap


class StringListEditor(QtWidgets.QWidget):
    """Editable list of strings with add/remove buttons (used for targets and list parameters)."""

    items_changed = QtCore.Signal(list)

    def __init__(self, parent=None, placeholder="Add item...", allow_reorder=True):
        """Initializes the editor.

        Args:
            parent (QWidget, optional): Parent widget.
            placeholder (str, optional): Placeholder for the input field.
            allow_reorder (bool, optional): Allows drag reordering.
        """
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self.list_widget = QtWidgets.QListWidget()
        self.list_widget.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget.setMinimumHeight(60)
        self.list_widget.setMaximumHeight(140)
        if allow_reorder:
            self.list_widget.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)
            self.list_widget.model().rowsMoved.connect(lambda *args: self.emit_items())
        self.list_widget.itemChanged.connect(lambda item: self.emit_items())
        layout.addWidget(self.list_widget)
        input_layout = QtWidgets.QHBoxLayout()
        input_layout.setSpacing(3)
        self.input_field = QtWidgets.QLineEdit()
        self.input_field.setPlaceholderText(placeholder)
        self.input_field.returnPressed.connect(self.add_from_input)
        input_layout.addWidget(self.input_field, 1)
        remove_button = create_icon_button(
            ui_res_lib.Icon.ui_trash, "Remove selected items.", self.remove_selected, size=14
        )
        input_layout.addWidget(remove_button)
        layout.addLayout(input_layout)
        self.button_layout = input_layout

    def get_items(self):
        """Gets the items.

        Returns:
            list: Strings (empty ones removed).
        """
        items = []
        for row_index in range(self.list_widget.count()):
            text = self.list_widget.item(row_index).text().strip()
            if text:
                items.append(text)
        return items

    def set_items(self, items, emit=False):
        """Replaces the items.

        Args:
            items (list): Strings.
            emit (bool, optional): Emits items_changed when True.
        """
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        for text in items or []:
            self.add_list_item(str(text))
        self.list_widget.blockSignals(False)
        if emit:
            self.emit_items()

    def add_list_item(self, text):
        """Adds one editable list item.

        Args:
            text (str): Item text.

        Returns:
            QListWidgetItem: Item.
        """
        item = QtWidgets.QListWidgetItem(text)
        item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsEditable)
        self.list_widget.addItem(item)
        return item

    def add_items(self, items):
        """Appends items, skipping duplicates.

        Args:
            items (list): Strings.
        """
        existing_items = self.get_items()
        self.list_widget.blockSignals(True)
        for text in items or []:
            text = str(text).strip()
            if text and text not in existing_items:
                self.add_list_item(text)
                existing_items.append(text)
        self.list_widget.blockSignals(False)
        self.emit_items()

    def add_from_input(self):
        """Adds comma-separated items typed in the input field."""
        texts = [text.strip() for text in self.input_field.text().split(",") if text.strip()]
        self.input_field.clear()
        self.add_items(texts)

    def remove_selected(self):
        """Removes selected items."""
        for item in self.list_widget.selectedItems():
            self.list_widget.takeItem(self.list_widget.row(item))
        self.emit_items()

    def emit_items(self):
        """Emits the current items."""
        self.items_changed.emit(self.get_items())


class TargetListWidget(StringListEditor):
    """Target list with Maya selection helpers and missing-target markers."""

    add_selected_requested = QtCore.Signal()
    replace_selected_requested = QtCore.Signal()
    select_in_scene_requested = QtCore.Signal()

    def __init__(self, parent=None):
        """Initializes the widget.

        Args:
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent, placeholder="Type control names (comma separated)...")
        buttons_layout = QtWidgets.QHBoxLayout()
        buttons_layout.setSpacing(3)
        for label, tooltip, signal in (
            ("Add Selected", "Adds the selected Maya nodes (namespaces are removed).", self.add_selected_requested),
            (
                "Replace",
                "Replaces the targets with the selected Maya nodes (shortcut: U).",
                self.replace_selected_requested,
            ),
            ("Select", "Selects these targets in the active rig.", self.select_in_scene_requested),
        ):
            button = QtWidgets.QPushButton(label)
            button.setToolTip(tooltip)
            button.clicked.connect(lambda checked=False, emitter=signal: emitter.emit())
            buttons_layout.addWidget(button)
        self.layout().addLayout(buttons_layout)
        self.missing_targets = set()

    def set_missing_targets(self, missing_targets):
        """Marks targets missing in the active rig.

        Args:
            missing_targets (set): Missing names.
        """
        self.missing_targets = set(missing_targets or [])
        self.list_widget.blockSignals(True)
        for row_index in range(self.list_widget.count()):
            item = self.list_widget.item(row_index)
            is_missing = item.text() in self.missing_targets
            item.setForeground(QtGui.QColor(235, 110, 110) if is_missing else QtGui.QColor(210, 210, 210))
            item.setToolTip("Missing in the active rig." if is_missing else "Found in the active rig.")
            item.setIcon(QtGui.QIcon(ui_res_lib.Icon.picker_missing_target) if is_missing else QtGui.QIcon())
        self.list_widget.blockSignals(False)

    def set_items(self, items, emit=False):
        """Replaces items and refreshes missing markers.

        Args:
            items (list): Target names.
            emit (bool, optional): Emits items_changed when True.
        """
        super().set_items(items, emit=emit)
        self.set_missing_targets(self.missing_targets)


class ShapeBrowserDialog(QtWidgets.QDialog):
    """Grid of shape thumbnails from the picker shapes, the user folder and the package curve library."""

    SOURCE_PICKER = "Picker Shapes"
    SOURCE_USER = "User Shapes"
    SOURCE_CURVES = "Package Library"

    def __init__(self, parent=None, user_folder="", plane=core_constants.PLANE_TOP):
        """Initializes the browser.

        Args:
            parent (QWidget, optional): Parent widget.
            user_folder (str, optional): User shape folder.
            plane (str, optional): Authoring plane used to flatten curves.
        """
        super().__init__(parent)
        self.setWindowTitle("Shape Library")
        self.resize(560, 460)
        self.user_folder = user_folder
        self.plane = plane
        self.selected_shape = None
        self._cache = {}
        layout = QtWidgets.QVBoxLayout(self)
        top_layout = QtWidgets.QHBoxLayout()
        self.source_combo = QtWidgets.QComboBox()
        self.source_combo.addItems([self.SOURCE_PICKER, self.SOURCE_USER, self.SOURCE_CURVES])
        self.source_combo.setToolTip(
            "Picker Shapes: shapes shipped with the picker.\n"
            "User Shapes: your own .crv files (folder set in the preferences).\n"
            "Package Library: every control curve shipped with gt-tools. Curves drawn facing another view\n"
            "are shown from the view they face.\n\n"
            "The chosen shape is copied into the picker: other machines do not need the shape file."
        )
        self.source_combo.currentIndexChanged.connect(lambda index: self.populate())
        self.search_field = QtWidgets.QLineEdit()
        self.search_field.setPlaceholderText("Filter shapes...")
        self.search_field.textChanged.connect(self.apply_filter)
        top_layout.addWidget(self.source_combo)
        top_layout.addWidget(self.search_field, 1)
        layout.addLayout(top_layout)
        self.list_widget = QtWidgets.QListWidget()
        self.list_widget.setViewMode(QtWidgets.QListView.ViewMode.IconMode)
        self.list_widget.setIconSize(QtCore.QSize(constants.SHAPE_THUMBNAIL_SIZE, constants.SHAPE_THUMBNAIL_SIZE))
        self.list_widget.setGridSize(
            QtCore.QSize(constants.SHAPE_THUMBNAIL_SIZE + 34, constants.SHAPE_THUMBNAIL_SIZE + 30)
        )
        self.list_widget.setResizeMode(QtWidgets.QListView.ResizeMode.Adjust)
        self.list_widget.setMovement(QtWidgets.QListView.Movement.Static)
        self.list_widget.setWordWrap(True)
        self.list_widget.itemDoubleClicked.connect(lambda item: self.accept_current())
        layout.addWidget(self.list_widget, 1)
        self.status_label = QtWidgets.QLabel("")
        layout.addWidget(self.status_label)
        button_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        button_box.accepted.connect(self.accept_current)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)
        self.populate()

    def get_folder(self):
        """Gets the folder of the current source.

        Returns:
            str: Folder path ("" when unavailable).
        """
        source = self.source_combo.currentText()
        if source == self.SOURCE_USER:
            return self.user_folder
        if source == self.SOURCE_CURVES:
            return picker_shapes.get_curve_library_dir()
        return core_constants.SHAPES_DIR

    def populate(self):
        """Fills the grid with the current source."""
        self.list_widget.clear()
        folder = self.get_folder()
        if not folder or not os.path.isdir(folder):
            self.status_label.setText("Folder not found. Set the user shape folder in the preferences.")
            return
        shape_files = picker_shapes.list_shape_files([folder])
        failed_count = 0
        for shape_file in shape_files:
            shape_info = self._cache.get(shape_file["path"])
            if shape_info is None:
                try:
                    shape_info = picker_shapes.load_shape_file(shape_file["path"], plane=self.plane)
                except Exception:
                    failed_count += 1
                    continue
                self._cache[shape_file["path"]] = shape_info
            pixmap = draw_shape_pixmap(shape_info["subpaths"], width=shape_info["width"], height=shape_info["height"])
            item = QtWidgets.QListWidgetItem(QtGui.QIcon(pixmap), shape_file["name"].replace("_", " "))
            item.setData(QtCore.Qt.ItemDataRole.UserRole, shape_file["path"])
            tooltip_lines = [shape_file["path"]]
            if shape_info.get("plane") and shape_info["plane"] != self.plane:
                plane_label = core_constants.AUTHORING_PLANE_LABELS.get(shape_info["plane"], shape_info["plane"])
                tooltip_lines.append(f"Shown from the {plane_label.split(' (')[0]} (the curve faces that view).")
            item.setToolTip("\n".join(tooltip_lines))
            self.list_widget.addItem(item)
        skipped_text = f" ({failed_count} skipped)" if failed_count else ""
        shape_count = self.list_widget.count()
        self.status_label.setText(
            f"{shape_count} shapes{skipped_text}. Double-click to apply (the shape is stored in the picker)."
        )
        self.apply_filter(self.search_field.text())

    def apply_filter(self, text):
        """Hides shapes not matching a filter.

        Args:
            text (str): Filter text.
        """
        text = str(text or "").lower()
        for row_index in range(self.list_widget.count()):
            item = self.list_widget.item(row_index)
            item.setHidden(bool(text) and text not in item.text().lower())

    def accept_current(self):
        """Accepts the current shape."""
        item = self.list_widget.currentItem()
        if item is None:
            return
        shape_path = item.data(QtCore.Qt.ItemDataRole.UserRole)
        self.selected_shape = dict(self._cache.get(shape_path) or {})
        self.selected_shape["source"] = os.path.splitext(os.path.basename(shape_path))[0]
        self.accept()


def build_form_row(form_layout, label, widget, tooltip=""):
    """Adds a labeled row to a form layout.

    Args:
        form_layout (QFormLayout): Layout.
        label (str): Row label.
        widget (QWidget or QLayout): Field.
        tooltip (str, optional): Tooltip for label and field.

    Returns:
        QLabel: Label widget.
    """
    label_widget = QtWidgets.QLabel(label)
    if tooltip:
        label_widget.setToolTip(tooltip)
        if isinstance(widget, QtWidgets.QWidget):
            widget.setToolTip(tooltip)
    form_layout.addRow(label_widget, widget)
    return label_widget


def create_form_layout():
    """Creates a compact form layout.

    Returns:
        QFormLayout: Layout.
    """
    form_layout = QtWidgets.QFormLayout()
    form_layout.setContentsMargins(4, 2, 4, 2)
    form_layout.setHorizontalSpacing(8)
    form_layout.setVerticalSpacing(4)
    form_layout.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
    form_layout.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form_layout


def create_double_spin(minimum=-100000.0, maximum=100000.0, decimals=1, step=1.0, suffix=""):
    """Creates a double spin box that only commits on editing finished or arrow steps.

    Args:
        minimum (float, optional): Minimum.
        maximum (float, optional): Maximum.
        decimals (int, optional): Decimals.
        step (float, optional): Single step.
        suffix (str, optional): Suffix text.

    Returns:
        QDoubleSpinBox: Spin box.
    """
    spin_box = QtWidgets.QDoubleSpinBox()
    spin_box.setRange(minimum, maximum)
    spin_box.setDecimals(decimals)
    spin_box.setSingleStep(step)
    spin_box.setKeyboardTracking(False)
    spin_box.setAccelerated(True)
    if suffix:
        spin_box.setSuffix(suffix)
    return spin_box


class ModeGripButton(QtWidgets.QToolButton):
    """Narrow grip (dotted bar with an arrow) that collapses or expands a group of mode toggles."""

    def __init__(self, parent=None):
        """Initializes the grip.

        Args:
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.expanded = True
        self.setFixedSize(12, constants.EDIT_TOOLBAR_ICON_SIZE + 8)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(constants.MODE_GRIP_STYLESHEET)

    def set_expanded(self, expanded):
        """Sets the arrow direction.

        Args:
            expanded (bool): True when the group is open.
        """
        self.expanded = bool(expanded)
        self.update()

    def paintEvent(self, event):
        """Draws two dotted columns and a small arrow (like Maya's collapsible status line groups).

        Args:
            event (QPaintEvent): Paint event.
        """
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(150, 150, 150))
        height = self.height()
        for position_y in range(4, height - 10, 4):
            painter.drawEllipse(QtCore.QPointF(4.0, position_y), 1.0, 1.0)
            painter.drawEllipse(QtCore.QPointF(8.0, position_y), 1.0, 1.0)
        arrow_top = height - 8.0
        if self.expanded:
            arrow_x_values = (8.5, 8.5, 3.5)
        else:
            arrow_x_values = (3.5, 3.5, 8.5)
        arrow = [
            QtCore.QPointF(arrow_x, arrow_top + offset_y) for arrow_x, offset_y in zip(arrow_x_values, (0, 6, 3))
        ]
        painter.setBrush(QtGui.QColor(*constants.CROSSHAIR_COLOR))
        painter.drawPolygon(QtGui.QPolygonF(arrow))
        painter.end()


class ModeGroup(QtWidgets.QFrame):
    """Framed group of mode toggle buttons with a collapse grip."""

    expanded_changed = QtCore.Signal(bool)

    def __init__(self, buttons, parent=None):
        """Initializes the group.

        Args:
            buttons (list): Checkable QToolButtons shown in the group.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.setObjectName("pickerModeGroup")
        self.setStyleSheet(constants.MODE_GROUP_STYLESHEET)
        self.setToolTip(constants.MODE_GROUP_TOOLTIP)
        self.buttons = list(buttons)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(1, 1, 3, 1)
        layout.setSpacing(2)
        self.grip_button = ModeGripButton()
        self.grip_button.setToolTip(constants.MODE_GROUP_TOOLTIP)
        self.grip_button.clicked.connect(lambda checked=False: self.set_expanded(not self.grip_button.expanded))
        layout.addWidget(self.grip_button)
        for button in self.buttons:
            layout.addWidget(button)

    def set_expanded(self, expanded, emit=True):
        """Shows or hides the toggle buttons.

        Args:
            expanded (bool): True to show them.
            emit (bool, optional): Emits expanded_changed when True.
        """
        self.grip_button.set_expanded(expanded)
        for button in self.buttons:
            button.setVisible(bool(expanded))
        self.updateGeometry()
        if self.parentWidget() is not None and self.parentWidget().layout() is not None:
            self.parentWidget().layout().invalidate()
        if emit:
            self.expanded_changed.emit(bool(expanded))


class BreadcrumbBar(QtWidgets.QFrame):
    """Path strip under the canvas: Picker > View > Component > Element for the selection.

    It is drawn as a recessed address line with text links (no button frames), so it does not read as part of
    the edit toolbar. Each part can be clicked.
    """

    part_clicked = QtCore.Signal(str)

    def __init__(self, parent=None):
        """Initializes the bar.

        Args:
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.setObjectName("pickerBreadcrumb")
        self.setStyleSheet(constants.BREADCRUMB_STYLESHEET)
        self.setToolTip(constants.BREADCRUMB_TOOLTIP)
        self.part_layout = QtWidgets.QHBoxLayout(self)
        self.part_layout.setContentsMargins(6, 1, 6, 1)
        self.part_layout.setSpacing(0)
        self.part_buttons = []

    def set_parts(self, parts):
        """Rebuilds the parts.

        Args:
            parts (list): Dictionaries {"level", "kind", "name", "icon", "tooltip"}. "kind" is the level label
                (Picker, View...), shown dimmed before the name.
        """
        while self.part_layout.count():
            item = self.part_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.part_buttons = []
        if parts:
            location_label = QtWidgets.QLabel()
            location_label.setPixmap(get_library_icon("picker_frame").pixmap(12, 12))
            location_label.setToolTip(constants.BREADCRUMB_TOOLTIP)
            location_label.setStyleSheet("padding-right: 4px;")
            self.part_layout.addWidget(location_label)
        for index, part in enumerate(parts):
            if index:
                separator = QtWidgets.QLabel("\u203a")
                separator.setObjectName("pickerBreadcrumbSeparator")
                self.part_layout.addWidget(separator)
            link_label = QtWidgets.QLabel(self.get_part_html(part))
            link_label.setObjectName("pickerBreadcrumbPart")
            link_label.setTextFormat(QtCore.Qt.TextFormat.RichText)
            link_label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.LinksAccessibleByMouse)
            link_label.setToolTip(f"{part.get('tooltip', '')}\n\n{constants.BREADCRUMB_TOOLTIP}".strip())
            link_label.linkActivated.connect(self.part_clicked.emit)
            link_label.linkHovered.connect(
                lambda link, label=link_label, part_data=part: label.setText(
                    self.get_part_html(part_data, hovered=bool(link))
                )
            )
            self.part_layout.addWidget(link_label)
            self.part_buttons.append(link_label)
        self.part_layout.addStretch()

    @staticmethod
    def get_part_html(part, hovered=False):
        """Builds the rich text of a part: the level dimmed, the name as a link.

        Args:
            part (dict): Part data with "level", "kind" and "name".
            hovered (bool, optional): Underlines the name (mouse over it).

        Returns:
            str: Rich text.
        """
        decoration = "underline" if hovered else "none"
        name = str(part["name"]).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        link_style = f"color: {constants.BREADCRUMB_NAME_COLOR}; text-decoration: {decoration};"
        return (
            f"<span style='color: {constants.BREADCRUMB_KIND_COLOR};'>{part['kind']}</span>&nbsp;"
            f"<a href='{part['level']}' style='{link_style}'>{name}</a>"
        )


class ModeMenuRow(QtWidgets.QWidget):
    """Menu row for an entry that only exists while an edit mode is on (Coordinates, Safe Frame).

    It is drawn with the mode color (the same color as its guide on the canvas) and a colored bar on the left,
    so these temporary entries stand apart from the regular ones.
    """

    clicked = QtCore.Signal()

    def __init__(self, text, color, icon=None, is_header=False, parent=None):
        """Initializes the row.

        Args:
            text (str): Row text.
            color (tuple): Mode color (r, g, b).
            icon (QIcon, optional): Row icon.
            is_header (bool, optional): Draws a non-clickable title row.
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.color = QtGui.QColor(*color[:3])
        self.is_header = is_header
        self.hovered = False
        self.setMouseTracking(True)
        row_layout = QtWidgets.QHBoxLayout(self)
        row_layout.setContentsMargins(10, 3, 18, 3)
        row_layout.setSpacing(8)
        self.icon_label = QtWidgets.QLabel()
        self.icon_label.setFixedSize(16, 16)
        if icon is not None and not icon.isNull():
            self.icon_label.setPixmap(icon.pixmap(16, 16))
        self.text_label = QtWidgets.QLabel(text)
        row_layout.addWidget(self.icon_label)
        row_layout.addWidget(self.text_label, 1)
        self.update_text_color()

    def update_text_color(self):
        """Colors the text from the mode color and the enabled state."""
        if not self.isEnabled():
            text_color = "rgb(110, 110, 110)"
        elif self.is_header:
            text_color = self.color.name()
        else:
            text_color = self.color.lighter(115).name() if self.hovered else self.color.name()
        font_weight = "bold" if self.is_header else "normal"
        self.text_label.setStyleSheet(f"color: {text_color}; font-weight: {font_weight};")

    def changeEvent(self, event):
        """Refreshes colors when the enabled state changes.

        Args:
            event (QEvent): Event.
        """
        if event.type() == QtCore.QEvent.Type.EnabledChange:
            self.update_text_color()
        super().changeEvent(event)

    def set_hovered(self, hovered):
        """Sets the hover highlight.

        Args:
            hovered (bool): Whether the mouse is over the row.
        """
        hovered = bool(hovered) and not self.is_header and self.isEnabled()
        if hovered != self.hovered:
            self.hovered = hovered
            self.update_text_color()
            self.update()

    def enterEvent(self, event):
        """Highlights the row.

        Args:
            event (QEvent): Event.
        """
        self.set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        """Removes the highlight.

        Args:
            event (QEvent): Event.
        """
        self.set_hovered(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        """Runs the row when clicked.

        Args:
            event (QMouseEvent): Event.
        """
        if not self.is_header and self.isEnabled() and self.rect().contains(event.pos()):
            self.clicked.emit()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        """Draws the mode bar and the hover background.

        Args:
            event (QPaintEvent): Event.
        """
        painter = QtGui.QPainter(self)
        background = QtGui.QColor(self.color)
        background.setAlpha(55 if self.hovered else (28 if self.is_header else 14))
        painter.fillRect(self.rect(), background)
        bar_color = QtGui.QColor(self.color)
        if not self.isEnabled():
            bar_color.setAlpha(90)
        painter.fillRect(QtCore.QRect(0, 0, 3, self.height()), bar_color)
        painter.end()


def add_mode_row(menu, text, color, icon_name="", callback=None, tooltip="", is_header=False):
    """Adds a mode-colored row to a menu (see ModeMenuRow).

    Args:
        menu (QMenu): Menu.
        text (str): Row text.
        color (tuple): Mode color (r, g, b).
        icon_name (str, optional): Icon attribute name in resource_library.Icon.
        callback (callable, optional): Called without arguments when clicked.
        tooltip (str, optional): Tooltip.
        is_header (bool, optional): Adds a non-clickable title row.

    Returns:
        QWidgetAction: Action holding the row (setEnabled works on it).
    """
    row_action = QtWidgets.QWidgetAction(menu)
    row = ModeMenuRow(text, color, icon=get_library_icon(icon_name), is_header=is_header)
    if tooltip:
        row.setToolTip(tooltip)
    row_action.setDefaultWidget(row)
    row_action.setText(text)
    if callback is not None and not is_header:

        def run_row():
            """Closes the menu and runs the callback."""
            menu.close()
            row_action.trigger()

        row.clicked.connect(run_row)
        row_action.triggered.connect(lambda checked=False: callback())
    row_action.changed.connect(lambda: row.setEnabled(row_action.isEnabled()))
    menu.addAction(row_action)
    return row_action
