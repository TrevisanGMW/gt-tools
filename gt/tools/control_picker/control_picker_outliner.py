"""
Control Picker Outliner

Tree of components and their elements for the current view. Selection is synchronized with the canvas
edit selection. Component operations are emitted as named requests and handled by the controller.
"""

from gt.core.control_picker import picker_constants as core_constants
from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker import control_picker_widgets as widgets
from gt.tools.control_picker.control_picker_model import make_element_key
import gt.ui.qt_import as ui_qt
import gt.ui.resource_library as ui_res_lib

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets

ROLE_KIND = QtCore.Qt.ItemDataRole.UserRole
ROLE_KEY = QtCore.Qt.ItemDataRole.UserRole + 1
ITEM_COMPONENT = "component"
ITEM_ELEMENT = "element"

REQUEST_NEW_COMPONENT = "new_component"
REQUEST_LINK_COMPONENT = "link_component"
REQUEST_IMPORT_COMPONENT = "import_component"
REQUEST_EXPORT_COMPONENT = "export_component"
REQUEST_DUPLICATE_COMPONENT = "duplicate_component"
REQUEST_REMOVE_COMPONENT = "remove_component"
REQUEST_TOGGLE_COMPONENT = "toggle_component"
REQUEST_MAKE_LOCAL = "make_local_component"
REQUEST_MIRROR_COMPONENT = "mirror_component"
REQUEST_ELEMENT_COPY = "element_copy"
REQUEST_ELEMENT_DUPLICATE = "element_duplicate"
REQUEST_ELEMENT_DELETE = "element_delete"
REQUEST_ELEMENT_MIRROR = "element_mirror"
REQUEST_ELEMENT_LOCK = "element_lock"
REQUEST_ELEMENT_UNLOCK = "element_unlock"
REQUEST_ELEMENT_FRAME = "element_frame"
REQUEST_ELEMENT_TARGETS = "element_targets"
REQUEST_ELEMENT_MOVE_UP = "element_move_up"
REQUEST_ELEMENT_MOVE_DOWN = "element_move_down"
REQUEST_ELEMENT_MOVE_TOP = "element_move_top"
REQUEST_ELEMENT_MOVE_BOTTOM = "element_move_bottom"
REQUEST_SORT_PREFIX = "sort:"
REQUEST_ELEMENT_COLOR_PREFIX = "element_color:"
REQUEST_COMPONENT_COLOR_PREFIX = "component_color:"
REQUEST_COLOR_CUSTOM = "custom"
OUTLINER_TOOLTIP = (
    "Outliner: the contents of the current view.\n"
    "Bold rows are components: groups of elements (e.g. body, left hand) that can be exported,\n"
    "linked from a shared .pickercomp file, mirrored or turned off as a unit.\n"
    "Rows under a component are its elements: buttons, labels and images.\n"
    "Right-click an element for element options, or a component for component options.\n"
    "The list order is the outliner order (Move / Sort entries). Drawing order also uses Element >\n"
    "Draw Order, so backgrounds stay behind when you sort.\n"
    "Locked elements are shown in italics with a lock icon (not clickable on the canvas in Edit Mode).\n"
    "Linked components: red badge = file not found, orange badge = using the copy stored with the picker."
)

KIND_ICONS = {
    core_constants.KIND_BUTTON: "picker_add_button",
    core_constants.KIND_LABEL: "picker_add_label",
    core_constants.KIND_IMAGE: "picker_add_image",
}


def get_component_icon_name(component):
    """Gets the outliner icon of a component, showing whether a linked file was found.

    Args:
        component (PickerComponent): Component.

    Returns:
        str: Resource library icon name.
    """
    if not component.is_linked():
        return "picker_component"
    if component.load_error:
        return "picker_component_cached" if component.loaded_from_cache else "picker_component_missing"
    return "picker_component_linked"


class PickerOutliner(QtWidgets.QWidget):
    """Component and element tree."""

    selection_changed = QtCore.Signal(str, list)
    request_triggered = QtCore.Signal(str, str)
    element_request_triggered = QtCore.Signal(str)
    element_renamed = QtCore.Signal(str, str)
    filter_changed = QtCore.Signal(str)

    def __init__(self, parent=None):
        """Initializes the outliner.

        Args:
            parent (QWidget, optional): Parent widget.
        """
        super().__init__(parent)
        self.syncing = False
        self.item_by_key = {}
        self._menu = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        header_layout = QtWidgets.QHBoxLayout()
        header_layout.setSpacing(2)
        title_label = QtWidgets.QLabel("Outliner")
        title_label.setStyleSheet("font-weight: bold;")
        title_label.setToolTip(OUTLINER_TOOLTIP)
        header_layout.addWidget(title_label)
        header_layout.addStretch()
        self.add_button = QtWidgets.QToolButton()
        self.add_button.setIcon(QtGui.QIcon(ui_res_lib.Icon.picker_component))
        self.add_button.setText("Add")
        self.add_button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.add_button.setIconSize(QtCore.QSize(16, 16))
        self.add_button.setAutoRaise(True)
        self.add_button.setToolTip(
            "Add a component to this view:\n"
            "  New Local Component: an empty group stored in this picker.\n"
            "  Link Component File: a shared .pickercomp file, read-only, updates with the file.\n"
            "  Import Component Copy: copies a .pickercomp file into this picker so you can edit it."
        )
        self.add_menu = self.build_add_menu(QtWidgets.QMenu(self))
        self.add_menu.setToolTipsVisible(True)
        self.add_button.setMenu(self.add_menu)
        self.add_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.remove_button = widgets.create_icon_button(
            ui_res_lib.Icon.ui_trash,
            "Remove the selected component.",
            lambda: self.emit_component_request(REQUEST_REMOVE_COMPONENT),
            size=16,
        )
        for button in (self.add_button, self.remove_button):
            header_layout.addWidget(button)
        layout.addLayout(header_layout)
        self.filter_field = QtWidgets.QLineEdit()
        self.filter_field.setPlaceholderText("Filter elements...")
        self.filter_field.setToolTip("Filters this list and dims canvas elements that do not match.")
        self.filter_field.setClearButtonEnabled(True)
        self.filter_field.textChanged.connect(self.apply_filter)
        self.filter_field.textChanged.connect(self.filter_changed.emit)
        layout.addWidget(self.filter_field)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setToolTip(OUTLINER_TOOLTIP)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setIconSize(QtCore.QSize(16, 16))
        self.tree.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.show_context_menu)
        self.tree.itemSelectionChanged.connect(self.on_selection_changed)
        self.tree.itemChanged.connect(self.on_item_changed)
        layout.addWidget(self.tree, 1)

    # ------------------------------------------------------------------ Data
    def set_project(self, project, view_id, selected_component_id="", edit_selection=None):
        """Rebuilds the tree for a view.

        Args:
            project (PickerProject or None): Project.
            view_id (str): Current view id.
            selected_component_id (str, optional): Component selected when no element is selected.
            edit_selection (list, optional): Selected element keys.
        """
        expanded_ids = self.get_expanded_component_ids()
        self.syncing = True
        self.tree.clear()
        self.item_by_key = {}
        if project is not None:
            for component in project.components:
                if component.view != view_id:
                    continue
                self.add_component_item(component, expanded_ids)
        self.syncing = False
        self.set_selection(selected_component_id, edit_selection or [])
        self.apply_filter(self.filter_field.text())

    def add_component_item(self, component, expanded_ids):
        """Adds a component item and its elements.

        Args:
            component (PickerComponent): Component.
            expanded_ids (set or None): Component ids expanded before the rebuild (None expands all).
        """
        component_item = QtWidgets.QTreeWidgetItem([component.name])
        component_item.setData(0, ROLE_KIND, ITEM_COMPONENT)
        component_item.setData(0, ROLE_KEY, component.id)
        icon_name = get_component_icon_name(component)
        component_item.setIcon(0, QtGui.QIcon(getattr(ui_res_lib.Icon, icon_name)))
        tooltip_lines = [
            f"{'Linked' if component.is_linked() else 'Local'} component ({len(component.elements)} elements)",
            "Right-click for component options.",
        ]
        if component.is_linked():
            tooltip_lines.append(f"Path: {component.path}")
            if component.resolved_path:
                tooltip_lines.append(f"Resolved: {component.resolved_path}")
        if component.outliner_color:
            component_item.setForeground(0, QtGui.QColor(component.outliner_color))
        if component.load_error:
            tooltip_lines.append(component.load_error)
            component_item.setForeground(0, QtGui.QColor(235, 110, 110))
        elif not component.enabled:
            component_item.setForeground(0, QtGui.QColor(120, 120, 120))
            tooltip_lines.append("Disabled")
        if component.start_hidden:
            tooltip_lines.append("Starts hidden (shown by a Show/Hide Component button or the canvas menu).")
        component_item.setToolTip(0, "\n".join(tooltip_lines))
        font = component_item.font(0)
        font.setBold(True)
        component_item.setFont(0, font)
        self.tree.addTopLevelItem(component_item)
        self.item_by_key[component.id] = component_item
        for element in component.elements:
            element_key = make_element_key(component.id, element.id)
            element_item = QtWidgets.QTreeWidgetItem([element.get_label()])
            element_item.setData(0, ROLE_KIND, ITEM_ELEMENT)
            element_item.setData(0, ROLE_KEY, element_key)
            element_item.setIcon(
                0, QtGui.QIcon(getattr(ui_res_lib.Icon, KIND_ICONS.get(element.kind, "picker_add_button")))
            )
            element_tooltip = f"Targets: {', '.join(element.targets)}" if element.targets else "No targets"
            if element.locked:
                element_tooltip += "\nLocked: not clickable on the canvas in Edit Mode."
                element_item.setIcon(0, QtGui.QIcon(ui_res_lib.Icon.ui_lock_closed))
                element_font = element_item.font(0)
                element_font.setItalic(True)
                element_item.setFont(0, element_font)
            if element.draw_layer != core_constants.DRAW_LAYER_NORMAL:
                element_tooltip += f"\nDraw Order: {core_constants.DRAW_LAYER_LABELS[element.draw_layer]}"
            element_item.setToolTip(0, element_tooltip)
            if component.is_editable():
                element_item.setFlags(element_item.flags() | QtCore.Qt.ItemFlag.ItemIsEditable)
            else:
                element_item.setForeground(0, QtGui.QColor(150, 170, 190))
            if element.outliner_color:
                element_item.setForeground(0, QtGui.QColor(element.outliner_color))
            component_item.addChild(element_item)
            self.item_by_key[element_key] = element_item
        component_item.setExpanded(expanded_ids is None or component.id in expanded_ids)

    def get_expanded_component_ids(self):
        """Gets expanded component ids (None when the tree is empty, meaning expand all).

        Returns:
            set or None: Component ids.
        """
        if not self.tree.topLevelItemCount():
            return None
        expanded_ids = set()
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if item.isExpanded():
                expanded_ids.add(item.data(0, ROLE_KEY))
        return expanded_ids

    def set_selection(self, component_id, element_keys):
        """Selects items without emitting.

        Args:
            component_id (str): Component selected when no element is selected.
            element_keys (list): Selected element keys.
        """
        self.syncing = True
        self.tree.clearSelection()
        first_item = None
        for element_key in element_keys or []:
            item = self.item_by_key.get(element_key)
            if item:
                item.setSelected(True)
                first_item = first_item or item
        if not element_keys and component_id in self.item_by_key:
            first_item = self.item_by_key[component_id]
            first_item.setSelected(True)
        if first_item:
            self.tree.scrollToItem(first_item)
        self.syncing = False

    def get_selected_component_id(self):
        """Gets the component of the current item.

        Returns:
            str: Component id ("" when nothing is selected).
        """
        item = self.tree.currentItem()
        selected_items = self.tree.selectedItems()
        if selected_items and item not in selected_items:
            item = selected_items[0]
        if item is None:
            return ""
        if item.data(0, ROLE_KIND) == ITEM_ELEMENT:
            item = item.parent()
        return item.data(0, ROLE_KEY) if item else ""

    # ------------------------------------------------------------------ Events
    def on_selection_changed(self):
        """Emits the selected component and element keys."""
        if self.syncing:
            return
        element_keys = []
        for item in self.tree.selectedItems():
            if item.data(0, ROLE_KIND) == ITEM_ELEMENT:
                element_keys.append(item.data(0, ROLE_KEY))
        self.selection_changed.emit(self.get_selected_component_id(), element_keys)

    def on_item_changed(self, item):
        """Emits element renames done in the tree.

        Args:
            item (QTreeWidgetItem): Edited item.
        """
        if self.syncing or item.data(0, ROLE_KIND) != ITEM_ELEMENT:
            return
        self.element_renamed.emit(item.data(0, ROLE_KEY), item.text(0).strip())

    def get_filter_text(self):
        """Gets the filter text.

        Returns:
            str: Filter text.
        """
        return self.filter_field.text()

    def apply_filter(self, text):
        """Hides elements that do not match the filter.

        Args:
            text (str): Filter text (case-insensitive, matches labels and targets).
        """
        text = str(text or "").lower()
        for index in range(self.tree.topLevelItemCount()):
            component_item = self.tree.topLevelItem(index)
            visible_children = 0
            for child_index in range(component_item.childCount()):
                child_item = component_item.child(child_index)
                haystack = f"{child_item.text(0)} {child_item.toolTip(0)}".lower()
                is_visible = not text or text in haystack
                child_item.setHidden(not is_visible)
                visible_children += int(is_visible)
            component_item.setHidden(bool(text) and not visible_children)

    def emit_component_request(self, request_name):
        """Emits a component request for the selected component.

        Args:
            request_name (str): Request name.
        """
        self.request_triggered.emit(request_name, self.get_selected_component_id())

    def build_add_menu(self, menu):
        """Fills a menu with add component entries.

        Args:
            menu (QMenu): Menu.

        Returns:
            QMenu: Same menu.
        """
        entries = [
            (
                "New Local Component",
                ui_res_lib.Icon.picker_component,
                REQUEST_NEW_COMPONENT,
                "Creates an empty component stored in this project.",
            ),
            (
                "Link Component File...",
                ui_res_lib.Icon.picker_component_linked,
                REQUEST_LINK_COMPONENT,
                "Links a .pickercomp file. It stays read-only and updates when the file changes.",
            ),
            (
                "Import Component Copy...",
                ui_res_lib.Icon.picker_component_import,
                REQUEST_IMPORT_COMPONENT,
                "Copies the elements of a .pickercomp file into a new local component.",
            ),
        ]
        for label, icon_path, request_name, tooltip in entries:
            menu_action = menu.addAction(QtGui.QIcon(icon_path), label)
            menu_action.setToolTip(tooltip)
            menu_action.triggered.connect(
                lambda checked=False, name=request_name: self.request_triggered.emit(name, "")
            )
        return menu

    def show_context_menu(self, position):
        """Shows the right-click menu for the clicked row: element options or component options.

        Args:
            position (QPoint): Position in tree coordinates.
        """
        menu = QtWidgets.QMenu(self)
        menu.setToolTipsVisible(True)
        clicked_item = self.tree.itemAt(position)
        component_id = self.get_selected_component_id()
        component_item = self.item_by_key.get(component_id)
        component_name = component_item.text(0) if component_item else ""
        if clicked_item is not None and clicked_item.data(0, ROLE_KIND) == ITEM_ELEMENT:
            selected_count = len(
                [item for item in self.tree.selectedItems() if item.data(0, ROLE_KIND) == ITEM_ELEMENT]
            )
            self.add_menu_header(menu, f"{selected_count} Selected Element(s)")
            self.add_element_entries(menu)
            menu.addSeparator()
            self.add_order_entries(menu, include_sort=True)
            self.add_color_menu(menu, REQUEST_ELEMENT_COLOR_PREFIX, self.element_request_triggered.emit)
            menu.addSeparator()
            component_menu = menu.addMenu(
                QtGui.QIcon(ui_res_lib.Icon.picker_component), f'Component "{component_name}"'
            )
            component_menu.setToolTipsVisible(True)
            self.add_component_entries(component_menu)
        elif component_id:
            self.add_menu_header(menu, f'Component "{component_name}"')
            self.add_component_entries(menu)
            menu.addSeparator()
            sort_menu = menu.addMenu(QtGui.QIcon(ui_res_lib.Icon.picker_sort), "Sort Elements")
            for sort_key in core_constants.SORT_KEYS:
                sort_action = sort_menu.addAction(core_constants.SORT_KEY_LABELS[sort_key])
                sort_action.triggered.connect(
                    lambda checked=False, key=sort_key: self.element_request_triggered.emit(REQUEST_SORT_PREFIX + key)
                )
            self.add_color_menu(
                menu, REQUEST_COMPONENT_COLOR_PREFIX, lambda name: self.emit_component_request(name)
            )
        add_menu = menu.addMenu(QtGui.QIcon(ui_res_lib.Icon.picker_add), "Add Component")
        add_menu.setToolTipsVisible(True)
        self.build_add_menu(add_menu)
        self._menu = menu
        widgets.exec_menu(menu, self.tree.viewport().mapToGlobal(position))

    @staticmethod
    def add_menu_header(menu, text):
        """Adds a disabled title row that says what the next entries act on.

        Args:
            menu (QMenu): Menu.
            text (str): Title.
        """
        header_action = menu.addAction(text)
        header_action.setEnabled(False)

    def add_element_entries(self, menu):
        """Adds entries that act on the selected elements.

        Args:
            menu (QMenu): Menu.
        """
        entries = [
            ("Frame in Canvas", ui_res_lib.Icon.picker_frame, REQUEST_ELEMENT_FRAME, "Zooms the canvas to them."),
            ("Copy", ui_res_lib.Icon.rigger_action_copy_grayscale, REQUEST_ELEMENT_COPY, ""),
            ("Duplicate", ui_res_lib.Icon.rigger_action_duplicate_grayscale, REQUEST_ELEMENT_DUPLICATE, ""),
            ("Mirror Copy", ui_res_lib.Icon.picker_mirror, REQUEST_ELEMENT_MIRROR, "Uses the picker mirror axis."),
            (
                "Replace Targets with Maya Selection",
                ui_res_lib.Icon.picker_from_selection,
                REQUEST_ELEMENT_TARGETS,
                "",
            ),
            None,
            (
                "Lock",
                ui_res_lib.Icon.ui_lock_closed,
                REQUEST_ELEMENT_LOCK,
                "Locked elements are not clickable on the canvas in Edit Mode (e.g. background shapes).",
            ),
            ("Unlock", ui_res_lib.Icon.ui_lock_open, REQUEST_ELEMENT_UNLOCK, ""),
            None,
            ("Delete", ui_res_lib.Icon.ui_trash, REQUEST_ELEMENT_DELETE, ""),
        ]
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            label, icon_path, request_name, tooltip = entry
            menu_action = menu.addAction(QtGui.QIcon(icon_path), label)
            if tooltip:
                menu_action.setToolTip(tooltip)
            menu_action.triggered.connect(
                lambda checked=False, name=request_name: self.element_request_triggered.emit(name)
            )

    def add_order_entries(self, menu, include_sort=False):
        """Adds Move Up/Down/Top/Bottom (and Sort) entries for the selected elements.

        Args:
            menu (QMenu): Menu.
            include_sort (bool, optional): Adds a Sort submenu (sorts the selection, or the whole component
                when a single element is selected).
        """
        order_menu = menu.addMenu(QtGui.QIcon(ui_res_lib.Icon.ui_arrow_up), "Order in Outliner")
        order_menu.setToolTipsVisible(True)
        entries = [
            ("Move Up", ui_res_lib.Icon.ui_arrow_up, REQUEST_ELEMENT_MOVE_UP),
            ("Move Down", ui_res_lib.Icon.ui_arrow_down, REQUEST_ELEMENT_MOVE_DOWN),
            ("Move to Top", ui_res_lib.Icon.ui_arrow_up, REQUEST_ELEMENT_MOVE_TOP),
            ("Move to Bottom", ui_res_lib.Icon.ui_arrow_down, REQUEST_ELEMENT_MOVE_BOTTOM),
        ]
        for label, icon_path, request_name in entries:
            order_action = order_menu.addAction(QtGui.QIcon(icon_path), label)
            order_action.setToolTip("Changes the list order. Draw Order (Element tab) keeps backgrounds behind.")
            order_action.triggered.connect(
                lambda checked=False, name=request_name: self.element_request_triggered.emit(name)
            )
        if include_sort:
            order_menu.addSeparator()
            for sort_key in core_constants.SORT_KEYS:
                sort_action = order_menu.addAction(
                    QtGui.QIcon(ui_res_lib.Icon.picker_sort), core_constants.SORT_KEY_LABELS[sort_key]
                )
                sort_action.setToolTip("Sorts the selected elements, or the whole component when one is selected.")
                sort_action.triggered.connect(
                    lambda checked=False, key=sort_key: self.element_request_triggered.emit(REQUEST_SORT_PREFIX + key)
                )

    @staticmethod
    def add_color_menu(menu, request_prefix, emit_callback):
        """Adds an "Outliner Color" submenu.

        Args:
            menu (QMenu): Menu.
            request_prefix (str): Request prefix; the color (or "custom" / "") is appended.
            emit_callback (callable): Receives the request name.
        """
        color_menu = menu.addMenu(QtGui.QIcon(ui_res_lib.Icon.picker_palette), "Outliner Color")
        for label, color in constants.OUTLINER_COLOR_PRESETS:
            color_action = color_menu.addAction(widgets.create_dot_icon(color), label)
            color_action.triggered.connect(lambda checked=False, value=color: emit_callback(request_prefix + value))
        color_menu.addSeparator()
        custom_action = color_menu.addAction("Custom Color...")
        custom_action.triggered.connect(lambda checked=False: emit_callback(request_prefix + REQUEST_COLOR_CUSTOM))
        clear_action = color_menu.addAction("No Color")
        clear_action.triggered.connect(lambda checked=False: emit_callback(request_prefix))

    def add_component_entries(self, menu):
        """Adds entries that act on the selected component (the bold parent row).

        Args:
            menu (QMenu): Menu.
        """
        entries = [
            ("Duplicate Component", ui_res_lib.Icon.ui_copy_text, REQUEST_DUPLICATE_COMPONENT),
            ("Duplicate Component Mirrored", ui_res_lib.Icon.picker_mirror, REQUEST_MIRROR_COMPONENT),
            ("Enable / Disable Component", ui_res_lib.Icon.ui_lock_open, REQUEST_TOGGLE_COMPONENT),
            ("Make Component Local", ui_res_lib.Icon.picker_make_local, REQUEST_MAKE_LOCAL),
            ("Export Component...", ui_res_lib.Icon.picker_component_export, REQUEST_EXPORT_COMPONENT),
            ("Remove Component", ui_res_lib.Icon.ui_trash, REQUEST_REMOVE_COMPONENT),
        ]
        for label, icon_path, request_name in entries:
            menu_action = menu.addAction(QtGui.QIcon(icon_path), label)
            menu_action.triggered.connect(lambda checked=False, name=request_name: self.emit_component_request(name))
