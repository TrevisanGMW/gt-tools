"""
Control Picker View

Main window: menu bar, picker tabs, rig selector, view tabs, canvas, edit toolbar, outliner, inspector and
status line. Widgets only; the controller connects them to the model and to Maya.
"""

import logging

from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker import control_picker_widgets as widgets
from gt.tools.control_picker.control_picker_canvas import PickerCanvas
from gt.tools.control_picker.control_picker_inspector import ElementInspector
from gt.tools.control_picker.control_picker_outliner import PickerOutliner
from gt.tools.control_picker.control_picker_project_panels import ComponentPanel, ProjectPanel
import gt.ui.qt_import as ui_qt
import gt.ui.qt_utils as ui_qt_utils
import gt.ui.resource_library as ui_res_lib

logger = logging.getLogger(__name__)

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets

INSPECTOR_TAB_ELEMENT = 0
INSPECTOR_TAB_COMPONENT = 1
INSPECTOR_TAB_PROJECT = 2

# Edit toolbar: (key, icon name, tooltip). Entries inside a group become actions of a dropdown menu.
EDIT_ADD_GROUP = [
    ("add_button", "picker_add_button", "Button (uses the Maya selection as targets)"),
    ("add_label", "picker_add_label", "Text Label"),
    ("add_image", "picker_add_image", "Image (background, body outline...)"),
    None,
    ("add_multiple", "picker_add_multiple", "One Button per Selected Control"),
    ("from_selection", "picker_from_selection", "Buttons from Selection (Layout Options)..."),
    ("from_curve", "picker_from_curve", "Button from Selected Curve"),
]
EDIT_ARRANGE_GROUP = [
    ("align_left", "picker_align_left", "Align Left"),
    ("align_hcenter", "picker_align_hcenter", "Align Horizontal Centers"),
    ("align_right", "picker_align_right", "Align Right"),
    None,
    ("align_top", "picker_align_top", "Align Top"),
    ("align_vcenter", "picker_align_vcenter", "Align Vertical Centers"),
    ("align_bottom", "picker_align_bottom", "Align Bottom"),
    None,
    ("distribute_h", "picker_distribute_h", "Distribute Horizontally (3 or more)"),
    ("distribute_v", "picker_distribute_v", "Distribute Vertically (3 or more)"),
    None,
    ("bring_front", "picker_bring_front", "Bring to Front"),
    ("send_back", "picker_send_back", "Send to Back"),
]
EDIT_TOOLS_GROUP = [
    ("search_replace", "picker_search_replace", "Search and Replace..."),
    ("validate", "picker_validate", "Validate Picker..."),
]
EDIT_TOOLBAR_LAYOUT = [
    ("group", "add_menu", "picker_add", "Add elements", EDIT_ADD_GROUP),
    ("button", "shape_library", "picker_shape_library", "Apply a library shape to the selected elements."),
    ("button", "mirror", "picker_mirror", "Create mirrored copies (L_ -> R_, left color -> right color)."),
    ("group", "arrange_menu", "picker_arrange", "Align, distribute and order", EDIT_ARRANGE_GROUP),
    None,
    ("button", "undo", "picker_undo", "Undo picker edit (Ctrl+Z)."),
    ("button", "redo", "picker_redo", "Redo picker edit (Ctrl+Y)."),
    None,
    ("group", "tools_menu", "picker_tools", "Search, replace and validation", EDIT_TOOLS_GROUP),
    None,
]


def get_icon(icon_name):
    """Gets a resource library icon, falling back to an empty icon for unknown names.

    Args:
        icon_name (str): Icon attribute name in resource_library.Icon.

    Returns:
        QIcon: Icon.
    """
    return widgets.get_library_icon(icon_name)


def get_match_color(ratio):
    """Gets the dot color showing how many picker targets a rig contains.

    Args:
        ratio (float): Found targets / total targets (0 to 1).

    Returns:
        str: Hex color.
    """
    if ratio >= constants.MATCH_FULL_RATIO:
        return constants.MATCH_FULL_COLOR
    if ratio > 0:
        return constants.MATCH_PARTIAL_COLOR
    return constants.MATCH_NONE_COLOR


def build_window_title(version="", picker_name=""):
    """Builds the window title.

    Args:
        version (str, optional): Retained for compatibility.
        picker_name (str, optional): Name of the current picker. Omitted when empty.

    Returns:
        str: Title such as "Control Picker — Humanoid Body".
    """
    return f"{constants.TOOL_NAME} — {picker_name}" if picker_name else constants.TOOL_NAME


# Checkable menu entries that keep their icon (their text shows the state).
ICON_TOGGLE_ACTIONS = ("edit_mode",)

class ControlPickerView(metaclass=ui_qt_utils.MayaWindowMeta):
    """Main window of the Control Picker."""

    INSPECTOR_TAB_PROJECT_INDEX = INSPECTOR_TAB_PROJECT

    def __init__(self, parent=None, controller=None, version=None, action_hooks=None):
        """Initializes the view.

        Args:
            parent (QWidget, optional): Parent widget.
            controller (object, optional): Kept here so it is not garbage collected.
            version (str, optional): Retained for compatibility.
            action_hooks (dict, optional): Hooks for the action editors (selection, channel box...).
        """
        super().__init__(parent=parent)
        self.controller = controller
        self.close_func = None
        self.version = version or ""
        self.menu_actions = {}
        self.edit_buttons = {}
        self.edit_actions = {}
        self.owned_menus = []
        self._menus = []
        self.setWindowTitle(constants.TOOL_NAME)
        self.setWindowIcon(QtGui.QIcon(ui_res_lib.Icon.tool_control_picker))
        self.setWindowFlags(
            self.windowFlags()
            | ui_qt.QtLib.WindowFlag.WindowMaximizeButtonHint
            | ui_qt.QtLib.WindowFlag.WindowMinimizeButtonHint
        )
        self.build_widgets(action_hooks or {})
        stylesheet = ui_res_lib.Stylesheet.scroll_bar_base
        stylesheet += ui_res_lib.Stylesheet.maya_dialog_base
        self.setStyleSheet(stylesheet)
        self.resize(560, 680)
        ui_qt_utils.center_window(self)

    # ------------------------------------------------------------------ Build
    def build_widgets(self, action_hooks):
        """Builds every widget and layout.

        Args:
            action_hooks (dict): Hooks for the action editors.
        """
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(4, 2, 4, 4)
        main_layout.setSpacing(3)
        main_layout.setMenuBar(self.build_menu_bar())
        self.top_row = QtWidgets.QWidget()
        self.top_row.setLayout(self.build_top_row())
        main_layout.addWidget(self.top_row)
        self.view_tabs = QtWidgets.QTabBar()
        self.view_tabs.setDrawBase(False)
        self.view_tabs.setExpanding(False)
        self.view_tabs.setDocumentMode(True)
        self.view_tabs.setToolTip(constants.VIEW_TABS_TOOLTIP)
        main_layout.addWidget(self.view_tabs)
        self.splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.outliner = PickerOutliner()
        self.outliner.setMinimumWidth(160)
        self.splitter.addWidget(self.outliner)
        self.splitter.addWidget(self.build_canvas_area())
        self.splitter.addWidget(self.build_inspector(action_hooks))
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        main_layout.addWidget(self.splitter, 1)
        self.status_line = QtWidgets.QLineEdit()
        self.status_line.setReadOnly(True)
        self.status_line.setPlaceholderText("Status")
        main_layout.addWidget(self.status_line)
        self.set_edit_mode(False)

    def add_menu_action(self, menu, key, text, icon_name="", shortcut="", tooltip="", checkable=False):
        """Adds a menu action and stores it by key.

        Args:
            menu (QMenu): Menu.
            key (str): Action key used by the controller.
            text (str): Menu text.
            icon_name (str, optional): Icon attribute name in resource_library.Icon.
            shortcut (str, optional): Shortcut text shown in the menu.
            tooltip (str, optional): Status tip.
            checkable (bool, optional): Checkable action.

        Returns:
            QAction: Action.
        """
        # Actions and menus are parented to the window: Maya's dock re-parenting deletes unowned ones.
        menu_action = ui_qt.QtLib.QtGui.QAction(text, self)
        menu.addAction(menu_action)
        # Checkable entries get no icon: Qt then draws a check box, so their on/off state is visible.
        # "Edit Mode" keeps its icon because its text already says Enter/Exit.
        if icon_name and (not checkable or key in ICON_TOGGLE_ACTIONS):
            menu_action.setIcon(get_icon(icon_name))
        if shortcut:
            menu_action.setShortcut(QtGui.QKeySequence(shortcut))
            menu_action.setShortcutContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            self.addAction(menu_action)
        if tooltip:
            menu_action.setToolTip(tooltip)
            menu_action.setStatusTip(tooltip)
        menu_action.setCheckable(checkable)
        self.menu_actions[key] = menu_action
        return menu_action

    def add_menu(self, parent, title, icon_name=""):
        """Creates a menu owned by the window and adds it to a menu bar or menu.

        Args:
            parent (QMenuBar or QMenu): Parent menu bar or menu.
            title (str): Menu title.
            icon_name (str, optional): Icon attribute name in resource_library.Icon.

        Returns:
            QMenu: Menu.
        """
        menu = QtWidgets.QMenu(title, self)
        menu.setToolTipsVisible(True)
        if icon_name:
            menu.setIcon(get_icon(icon_name))
        parent.addMenu(menu)
        self.owned_menus.append(menu)
        return menu

    def build_menu_bar(self):
        """Builds the menu bar. Every action has an icon.

        Returns:
            QMenuBar: Menu bar.
        """
        self.menu_bar = QtWidgets.QMenuBar(self)
        menu_bar = self.menu_bar
        file_menu = self.add_menu(menu_bar, "File")
        self.add_menu_action(
            file_menu,
            "new",
            "New Picker",
            "ui_new",
            "Ctrl+N",
            "Creates an empty picker in a new tab (opens Edit Mode).",
        )
        self.add_menu_action(
            file_menu,
            "open",
            "Open Picker...",
            "ui_open",
            "Ctrl+O",
            "Opens a picker file (.picker) in a new tab.",
        )
        self.recent_menu = self.add_menu(file_menu, "Open Recent", "picker_recent")
        self.recent_menu.menuAction().setToolTip("Pickers you opened or saved recently.")
        self.set_recent_files([])
        self.templates_menu = self.add_menu(file_menu, "Templates", "ui_templates")
        self.templates_menu.menuAction().setToolTip(
            "Starts a new picker from a template (biped, quadruped, face or your own).\n"
            "The template file is never modified: save the new picker with Save As."
        )
        file_menu.addSeparator()
        self.add_menu_action(
            file_menu,
            "save",
            "Save",
            "ui_save",
            "Ctrl+S",
            "Saves the picker to its file. If the picker is stored in the scene, the scene copy is updated too.",
        )
        self.add_menu_action(
            file_menu,
            "save_as",
            "Save As...",
            "ui_save",
            "Ctrl+Shift+S",
            "Saves the picker to a new file. The tab then points to the new file.",
        )
        file_menu.addSeparator()
        self.add_menu_action(
            file_menu,
            "close",
            "Close Picker",
            "ui_window_close",
            "",
            "Closes the current picker tab (asks first when there are unsaved changes).",
        )

        edit_menu = self.add_menu(menu_bar, "Edit")
        self.add_menu_action(
            edit_menu,
            "edit_mode",
            "Enter Edit Mode",
            "picker_edit_mode",
            "Ctrl+E",
            "Toggles Edit Mode: shows or hides the editing tools (outliner, toolbar and inspector).",
            checkable=True,
        )
        edit_menu.addSeparator()
        self.add_menu_action(edit_menu, "undo", "Undo", "picker_undo", "Ctrl+Z", "Undoes the last picker edit.")
        self.add_menu_action(edit_menu, "redo", "Redo", "picker_redo", "Ctrl+Y", "Redoes the last undone picker edit.")
        edit_menu.addSeparator()
        self.add_menu_action(
            edit_menu,
            "copy",
            "Copy Elements",
            "rigger_action_copy_grayscale",
            "Ctrl+C",
            "Copies the selected elements.",
        )
        self.add_menu_action(
            edit_menu,
            "paste",
            "Paste Elements",
            "rigger_action_paste_grayscale",
            "Ctrl+V",
            "Pastes the copied elements into the current component.",
        )
        self.add_menu_action(
            edit_menu,
            "duplicate",
            "Duplicate",
            "rigger_action_duplicate_grayscale",
            "Ctrl+D",
            "Duplicates the selected elements.",
        )
        self.add_menu_action(edit_menu, "delete", "Delete", "ui_trash", "Del", "Deletes the selected elements.")
        self.add_menu_action(
            edit_menu, "select_all", "Select All", "picker_select_all", "Ctrl+A", "Selects every editable element."
        )
        edit_menu.addSeparator()
        self.add_menu_action(
            edit_menu,
            "copy_style",
            "Copy Style",
            "picker_palette",
            "Ctrl+Shift+C",
            "Copies the look (shape, colors, text...) of the selected element.",
        )
        self.add_menu_action(
            edit_menu,
            "paste_style",
            "Paste Style...",
            "picker_palette",
            "Ctrl+Shift+V",
            "Applies the copied look to the selected elements. Choose which parts to paste.",
        )
        edit_menu.addSeparator()
        components_menu = self.add_menu(edit_menu, "Add Component", "picker_component")
        components_menu.menuAction().setToolTip(
            "Components are groups of elements (e.g. body, left hand, face) that can be exported,\n"
            "linked from a shared file, mirrored or turned off as a unit. They are the bold rows in the outliner."
        )
        self.add_menu_action(
            components_menu,
            "new_component",
            "New Local Component",
            "picker_component",
            tooltip="Creates an empty component stored in this picker.",
        )
        self.add_menu_action(
            components_menu,
            "link_component",
            "Link Component File...",
            "picker_component_linked",
            tooltip="Adds a component file (.pickercomp) by reference: it stays read-only here and updates\n"
            "when the file changes. Offset, mirror and name remap are set per instance.",
        )
        self.add_menu_action(
            components_menu,
            "import_component",
            "Import Component Copy...",
            "picker_component_import",
            tooltip="Copies the elements of a component file (.pickercomp) into this picker so you can edit them.\n"
            "Later changes to the file are not picked up.",
        )

        view_menu = self.add_menu(menu_bar, "View")
        self.add_menu_action(view_menu, "frame_all", "Frame All", "picker_frame", "F", "Fits every element in view.")
        self.add_menu_action(
            view_menu, "frame_selection", "Frame Selection", "picker_frame", "Shift+F", "Fits the selected elements."
        )
        self.add_menu_action(
            view_menu, "reset_zoom", "Reset Zoom", "picker_zoom_reset", "Home", "Sets the zoom back to 100%."
        )
        self.add_menu_action(
            view_menu,
            "frame_on_resize",
            "Frame on Window Resize",
            "picker_frame",
            tooltip="When checked, the whole picker is framed again every time the window changes size\n"
            "(resizing, docking, undocking, maximizing or moving it to another screen).\n"
            "Zooming and panning still work until the next resize. Not applied in Edit Mode.",
            checkable=True,
        )
        view_menu.addSeparator()
        self.layers_menu = self.add_menu(view_menu, "Layers", "picker_layer")
        self.layers_menu.menuAction().setToolTip("Shows or hides layers of the current picker.")
        self.add_menu_action(
            view_menu,
            "show_top_bar",
            "Show Top Bar",
            "picker_rig",
            tooltip="Shows the row with the picker tabs and the active rig. Hide it to give the picker more room.",
            checkable=True,
        )
        view_menu.addSeparator()
        self.add_menu_action(view_menu, "add_view", "Add View", "ui_add", tooltip="Adds a view (tab) to the picker.")
        self.add_menu_action(view_menu, "rename_view", "Rename View...", "ui_edit", tooltip="Renames the current view.")
        self.add_menu_action(
            view_menu,
            "remove_view",
            "Remove View",
            "ui_trash",
            tooltip="Removes the current view. Its elements move to another view.",
        )

        scene_menu = self.add_menu(menu_bar, "Scene")
        self.add_menu_action(
            scene_menu,
            "bind",
            "Store Picker in Scene...",
            "picker_storage",
            tooltip="Stores the picker in the scene (on a rig or a node) so it opens with the scene.",
        )
        self.add_menu_action(
            scene_menu,
            "update_binding",
            "Update Scene Copy",
            "picker_refresh",
            tooltip="Writes the current picker into its scene storage.",
        )
        self.add_menu_action(
            scene_menu,
            "unbind",
            "Remove Picker from Scene",
            "ui_trash",
            tooltip="Deletes the scene copy of the picker. The picker file is not touched.",
        )
        self.add_menu_action(
            scene_menu,
            "load_scene",
            "Load Pickers from Scene",
            "picker_import",
            tooltip="Opens every picker stored in the current scene.",
        )
        scene_menu.addSeparator()
        self.add_menu_action(
            scene_menu,
            "refresh_rigs",
            "Refresh Rigs",
            "picker_refresh",
            tooltip="Finds the namespaces (rigs) in the scene that contain the picker targets.",
        )
        self.add_menu_action(
            scene_menu,
            "follow_selection",
            "Follow Selection",
            "picker_follow_selection",
            checkable=True,
            tooltip="Switches the active rig when you select a control of another rig.",
        )
        self.add_menu_action(
            scene_menu,
            "use_selected_rigs",
            "Use Rigs from Maya Selection",
            "picker_from_selection",
            tooltip="The first selected rig becomes active and the other selected rigs receive the same clicks.",
        )
        self.add_menu_action(
            scene_menu,
            "broadcast",
            "Control Several Rigs...",
            "picker_broadcast",
            tooltip="Choose extra rigs that receive the same clicks.",
        )

        utilities_menu = self.add_menu(menu_bar, "Utilities")
        self.add_menu_action(
            utilities_menu,
            "variables",
            "Environment Variables...",
            "ui_env_var",
            tooltip="Shows the {variables} available in paths and where the picker uses them.",
        )
        self.add_menu_action(
            utilities_menu,
            "picker_variables",
            "Edit Picker Variables...",
            "ui_env_var",
            tooltip="Custom {variables} saved inside the current picker (and its scene copy), so every user\n"
            "gets them without setting up their machine. Also in Edit Mode > Picker tab.",
        )
        self.add_menu_action(
            utilities_menu,
            "search_replace",
            "Search and Replace...",
            "picker_search_replace",
            "Ctrl+H",
            "Renames targets, labels, paths or code across the picker.",
        )
        self.add_menu_action(
            utilities_menu,
            "validate",
            "Validate Picker...",
            "picker_validate",
            tooltip="Lists problems such as missing targets, broken links or invalid actions.",
        )
        utilities_menu.addSeparator()
        self.add_menu_action(
            utilities_menu,
            "open_templates_dir",
            "Open Templates Folder",
            "ui_open_external",
            tooltip="Opens the folder of your picker templates (created when missing).",
        )
        self.add_menu_action(
            utilities_menu,
            "open_shapes_dir",
            "Open User Shapes Folder",
            "ui_open_external",
            tooltip="Opens the folder of your saved shapes (.crv), created when missing.\n"
            "Change it in Preferences > Editing > Shape Folder.",
        )
        utilities_menu.addSeparator()
        self.add_menu_action(
            utilities_menu,
            "preferences",
            "Preferences...",
            "picker_preferences",
            tooltip="Tool preferences (animation, storage and editing).",
        )

        help_menu = self.add_menu(menu_bar, "Help")
        self.add_menu_action(
            help_menu, "help", "Quick Help", "ui_exclamation", tooltip="How to use the picker and Edit Mode."
        )
        return menu_bar

    def build_top_row(self):
        """Builds the picker tabs and rig selector row.

        Returns:
            QHBoxLayout: Layout.
        """
        top_layout = QtWidgets.QHBoxLayout()
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(4)
        self.document_tabs = QtWidgets.QTabBar()
        self.document_tabs.setTabsClosable(True)
        self.document_tabs.setMovable(False)
        self.document_tabs.setExpanding(False)
        self.document_tabs.setDocumentMode(True)
        self.document_tabs.setToolTip(constants.PICKER_TABS_TOOLTIP)
        top_layout.addWidget(self.document_tabs, 1)
        self.top_bar = QtWidgets.QWidget()
        self.top_bar.setObjectName("pickerTopBar")
        down_arrow_path = ui_res_lib.Icon.ui_arrow_down.replace("\\", "/")
        self.top_bar.setStyleSheet(constants.TOP_BAR_STYLESHEET.replace("{down_arrow}", down_arrow_path))
        bar_layout = QtWidgets.QHBoxLayout(self.top_bar)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        bar_layout.setSpacing(4)
        self.rig_combo = QtWidgets.QComboBox()
        self.rig_combo.setMinimumWidth(140)
        self.rig_combo.setFixedHeight(constants.TOP_BAR_HEIGHT)
        self.rig_combo.setIconSize(QtCore.QSize(10, 10))
        self.rig_combo.setView(QtWidgets.QListView())
        self.rig_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.rig_combo.setToolTip(constants.RIG_COMBO_TOOLTIP)
        bar_layout.addWidget(self.rig_combo)
        self.follow_button = widgets.create_icon_button(
            ui_res_lib.Icon.picker_follow_selection,
            "Follow Selection: selecting a control in Maya switches to its rig.",
            checkable=True,
        )
        self.broadcast_button = widgets.create_icon_button(
            ui_res_lib.Icon.picker_broadcast_off,
            constants.BROADCAST_TOOLTIP,
            checkable=True,
        )
        self.refresh_button = widgets.create_icon_button(
            ui_res_lib.Icon.picker_refresh, "Refresh the rigs found in the scene."
        )
        self.edit_mode_button = widgets.create_icon_button(
            ui_res_lib.Icon.picker_edit_mode,
            "Edit Mode (Ctrl+E): add, move and configure picker elements.\nAlso available in Edit > Enter Edit Mode.\n"
            "Shown when Preferences > Animation > Show the Edit Mode button is on.",
            checkable=True,
        )
        for button in (self.follow_button, self.broadcast_button, self.refresh_button, self.edit_mode_button):
            button.setFixedSize(constants.TOP_BAR_HEIGHT, constants.TOP_BAR_HEIGHT)
            bar_layout.addWidget(button)
        top_layout.addWidget(self.top_bar)
        return top_layout

    def build_canvas_area(self):
        """Builds the edit toolbar and canvas.

        Returns:
            QWidget: Canvas area.
        """
        canvas_area = QtWidgets.QWidget()
        canvas_layout = QtWidgets.QVBoxLayout(canvas_area)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        canvas_layout.setSpacing(2)
        self.edit_toolbar = self.build_edit_toolbar()
        canvas_layout.addWidget(self.edit_toolbar)
        self.canvas = PickerCanvas()
        canvas_layout.addWidget(self.canvas, 1)
        # The path strip sits under the canvas: tools on top, "where am I" at the bottom.
        self.breadcrumb_bar = widgets.BreadcrumbBar()
        canvas_layout.addWidget(self.breadcrumb_bar)
        return canvas_area

    def build_edit_toolbar(self):
        """Builds the compact edit toolbar. Related tools are grouped in dropdown menus.

        Returns:
            QWidget: Toolbar.
        """
        edit_toolbar = QtWidgets.QWidget()
        size_policy = QtWidgets.QSizePolicy(
            QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Preferred
        )
        size_policy.setHeightForWidth(True)
        edit_toolbar.setSizePolicy(size_policy)
        toolbar_layout = widgets.WrappingToolbarLayout(edit_toolbar)
        for entry in EDIT_TOOLBAR_LAYOUT:
            if entry is None:
                separator = QtWidgets.QFrame()
                separator.setFrameShape(QtWidgets.QFrame.Shape.VLine)
                separator.setFrameShadow(QtWidgets.QFrame.Shadow.Sunken)
                separator.setFixedSize(6, constants.EDIT_TOOLBAR_ICON_SIZE + 6)
                toolbar_layout.addWidget(separator)
                continue
            entry_type, key, icon_name, tooltip = entry[:4]
            button = widgets.create_icon_button(get_icon(icon_name), tooltip, size=constants.EDIT_TOOLBAR_ICON_SIZE)
            if entry_type == "group":
                group_menu = QtWidgets.QMenu(self)
                group_menu.setToolTipsVisible(True)
                self.owned_menus.append(group_menu)
                for group_entry in entry[4]:
                    if group_entry is None:
                        group_menu.addSeparator()
                        continue
                    action_key, action_icon, action_text = group_entry
                    group_action = ui_qt.QtLib.QtGui.QAction(get_icon(action_icon), action_text, self)
                    group_menu.addAction(group_action)
                    self.edit_actions[action_key] = group_action
                button.setMenu(group_menu)
                button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
                button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonIconOnly)
            self.edit_buttons[key] = button
            toolbar_layout.addWidget(button)
        self.snap_button = widgets.create_icon_button(
            ui_res_lib.Icon.picker_snap_off, "", checkable=True, size=constants.EDIT_TOOLBAR_ICON_SIZE
        )
        self.crosshair_button = widgets.create_icon_button(
            ui_res_lib.Icon.picker_crosshair, "", checkable=True, size=constants.EDIT_TOOLBAR_ICON_SIZE
        )
        self.safe_frame_button = widgets.create_icon_button(
            ui_res_lib.Icon.picker_safe_frame, "", checkable=True, size=constants.EDIT_TOOLBAR_ICON_SIZE
        )
        mode_buttons = (self.snap_button, self.crosshair_button, self.safe_frame_button)
        for toggle_button in mode_buttons:
            toggle_button.setStyleSheet(constants.EDIT_TOGGLE_STYLESHEET)
        self.mode_group = widgets.ModeGroup(mode_buttons)
        toolbar_layout.addWidget(self.mode_group)
        self.set_snap_state(False)
        self.set_crosshair_state(False)
        self.set_safe_frame_state(False)
        return edit_toolbar

    def set_snap_state(self, enabled):
        """Updates the snap button icon, highlight and tooltip.

        Args:
            enabled (bool): Whether snapping is on.
        """
        icon_path = ui_res_lib.Icon.picker_snap_on if enabled else ui_res_lib.Icon.picker_snap_off
        self.snap_button.setIcon(QtGui.QIcon(icon_path))
        blocked = self.snap_button.blockSignals(True)
        self.snap_button.setChecked(bool(enabled))
        self.snap_button.blockSignals(blocked)
        state_text = "ON (highlighted): moves and resizes stick to the grid." if enabled else "OFF: free movement."
        self.snap_button.setToolTip(f"Snap to Grid (click to toggle)\nCurrent: {state_text}")

    def set_crosshair_state(self, enabled):
        """Updates the coordinates (crosshair) button highlight and tooltip.

        Args:
            enabled (bool): Whether the crosshair is shown.
        """
        blocked = self.crosshair_button.blockSignals(True)
        self.crosshair_button.setChecked(bool(enabled))
        self.crosshair_button.blockSignals(blocked)
        state_text = "ON (highlighted)" if enabled else "OFF"
        self.crosshair_button.setToolTip(f"{constants.CROSSHAIR_TOOLTIP}\nCurrent: {state_text}")

    def set_safe_frame_state(self, enabled):
        """Updates the safe frame button highlight and tooltip.

        Args:
            enabled (bool): Whether the safe frame is shown.
        """
        blocked = self.safe_frame_button.blockSignals(True)
        self.safe_frame_button.setChecked(bool(enabled))
        self.safe_frame_button.blockSignals(blocked)
        state_text = "ON (highlighted)" if enabled else "OFF"
        self.safe_frame_button.setToolTip(f"{constants.SAFE_FRAME_TOOLTIP}\nCurrent: {state_text}")

    def build_inspector(self, action_hooks):
        """Builds the inspector tabs.

        Args:
            action_hooks (dict): Hooks for the action editors.

        Returns:
            QTabWidget: Inspector.
        """
        self.inspector_tabs = QtWidgets.QTabWidget()
        self.inspector_tabs.setMinimumWidth(constants.INSPECTOR_WIDTH - 40)
        self.element_inspector = ElementInspector(action_hooks=action_hooks)
        self.component_panel = ComponentPanel()
        self.project_panel = ProjectPanel(action_hooks=action_hooks)
        for panel, title in (
            (self.element_inspector, "Element"),
            (self.component_panel, "Component"),
            (self.project_panel, "Picker"),
        ):
            scroll_area = QtWidgets.QScrollArea()
            scroll_area.setWidget(panel)
            scroll_area.setWidgetResizable(True)
            scroll_area.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
            scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.inspector_tabs.addTab(scroll_area, title)
        return self.inspector_tabs

    # ------------------------------------------------------------------ State
    def set_edit_mode(self, enabled):
        """Shows or hides editing panels.

        Args:
            enabled (bool): Edit mode state.
        """
        sizes = self.splitter.sizes()
        self.outliner.setVisible(enabled)
        self.inspector_tabs.setVisible(enabled)
        self.edit_toolbar.setVisible(enabled)
        self.breadcrumb_bar.setVisible(enabled)
        self.canvas.set_edit_mode(enabled)
        for blocker_target in (self.edit_mode_button, self.menu_actions.get("edit_mode")):
            if blocker_target is None:
                continue
            blocked = blocker_target.blockSignals(True)
            blocker_target.setChecked(enabled)
            blocker_target.blockSignals(blocked)
        edit_mode_action = self.menu_actions.get("edit_mode")
        if edit_mode_action is not None:
            edit_mode_action.setText("Exit Edit Mode" if enabled else "Enter Edit Mode")
        for key in ("copy", "paste", "duplicate", "delete", "select_all", "copy_style", "paste_style", "undo", "redo"):
            if key in self.menu_actions:
                self.menu_actions[key].setEnabled(enabled)
        window = self.window()
        if enabled and sizes and sizes[0] == 0 and window is not None and window.width() < 900:
            window.resize(max(window.width(), 980), window.height())
        if enabled:
            total_width = max(sum(self.splitter.sizes()), 600)
            side_width = constants.OUTLINER_WIDTH
            inspector_width = constants.INSPECTOR_WIDTH
            self.splitter.setSizes([side_width, max(200, total_width - side_width - inspector_width), inspector_width])

    def set_status(self, text, status=ui_qt_utils.StatusLine.INFO):
        """Shows a message in the status line.

        Args:
            text (str): Message.
            status (str, optional): One of ui_qt_utils.StatusLine values.
        """
        ui_qt_utils.set_status_line_text(self.status_line, text, status=status, pulse=None)
        self.status_line.setToolTip(text)

    def set_interface_visibility(self, show_top_bar=True, show_status_bar=True, show_edit_button=False):
        """Shows or hides optional parts of the window.

        Args:
            show_top_bar (bool, optional): Row with the picker tabs and the active rig.
            show_status_bar (bool, optional): Status line at the bottom.
            show_edit_button (bool, optional): Edit Mode button of the top bar (Edit > Enter Edit Mode stays available).
        """
        self.top_row.setVisible(bool(show_top_bar))
        self.status_line.setVisible(bool(show_status_bar))
        self.edit_mode_button.setVisible(bool(show_edit_button))
        top_bar_action = self.menu_actions.get("show_top_bar")
        if top_bar_action is not None:
            blocked = top_bar_action.blockSignals(True)
            top_bar_action.setChecked(bool(show_top_bar))
            top_bar_action.blockSignals(blocked)

    def set_title(self, picker_name=""):
        """Updates the window title (and the docked panel label in Maya).

        Args:
            picker_name (str, optional): Name of the current picker. Omitted when empty.
        """
        title = build_window_title(picker_name=picker_name)
        if title == self.windowTitle():
            return
        self.setWindowTitle(title)
        window_changed_callback = getattr(self, "title_changed_callback", None)
        if callable(window_changed_callback):
            window_changed_callback(title)

    def set_recent_files(self, file_paths, open_callback=None):
        """Fills the recent files menu.

        Args:
            file_paths (list): Recent picker files, newest first.
            open_callback (callable, optional): Receives the file path when an entry is clicked.
        """
        self.recent_menu.clear()
        for file_path in file_paths:
            recent_action = self.recent_menu.addAction(get_icon("ui_open"), file_path.replace("\\", "/").split("/")[-1])
            recent_action.setToolTip(file_path)
            recent_action.setStatusTip(file_path)
            if open_callback:
                recent_action.triggered.connect(lambda checked=False, path=file_path: open_callback(path))
        if not file_paths:
            self.recent_menu.addAction("No pickers available").setEnabled(False)

    def set_document_tabs(self, titles, current_index):
        """Refreshes the picker tabs.

        Args:
            titles (list): Tab titles.
            current_index (int): Current tab.
        """
        blocked = self.document_tabs.blockSignals(True)
        while self.document_tabs.count():
            self.document_tabs.removeTab(0)
        for title in titles:
            self.document_tabs.addTab(title)
        if titles:
            self.document_tabs.setCurrentIndex(max(0, current_index))
        self.document_tabs.blockSignals(blocked)

    def set_document_tab_tooltips(self, tooltips):
        """Sets one tooltip per picker tab.

        Args:
            tooltips (list): Tooltip texts in tab order.
        """
        for index, tooltip in enumerate(tooltips):
            if index < self.document_tabs.count():
                self.document_tabs.setTabToolTip(index, tooltip)

    def set_view_tabs(self, views, current_view_id, tooltips=None):
        """Refreshes the view tabs.

        Args:
            views (list): View dictionaries.
            current_view_id (str): Current view id.
            tooltips (list, optional): One tooltip per view.
        """
        blocked = self.view_tabs.blockSignals(True)
        while self.view_tabs.count():
            self.view_tabs.removeTab(0)
        current_index = 0
        for index, view in enumerate(views):
            self.view_tabs.addTab(view["name"])
            self.view_tabs.setTabData(index, view["id"])
            if tooltips and index < len(tooltips):
                self.view_tabs.setTabToolTip(index, tooltips[index])
            if view["id"] == current_view_id:
                current_index = index
        if views:
            self.view_tabs.setCurrentIndex(current_index)
        self.view_tabs.setVisible(len(views) > 1 or self.edit_mode_button.isChecked())
        self.view_tabs.blockSignals(blocked)

    def set_rig_items(self, items, current_namespace):
        """Refreshes the rig selector.

        Args:
            items (list): Dictionaries {"label", "namespace", "ratio" (0-1), "tooltip"}.
            current_namespace (str): Active namespace.
        """
        blocked = self.rig_combo.blockSignals(True)
        self.rig_combo.clear()
        for item in items:
            self.rig_combo.addItem(
                widgets.create_dot_icon(get_match_color(item["ratio"])), item["label"], item["namespace"]
            )
            self.rig_combo.setItemData(
                self.rig_combo.count() - 1, item.get("tooltip", ""), QtCore.Qt.ItemDataRole.ToolTipRole
            )
        if not items:
            self.rig_combo.addItem(widgets.create_dot_icon(constants.MATCH_NONE_COLOR), "No rig found", None)
        index = self.rig_combo.findData(current_namespace)
        self.rig_combo.setCurrentIndex(max(0, index))
        self.rig_combo.blockSignals(blocked)

    def set_broadcast_state(self, active_name, target_names, enabled):
        """Updates the "Control Several Rigs" button icon, highlight and tooltip.

        The button is highlighted only when clicks really reach more than one rig.

        Args:
            active_name (str): Display name of the active rig.
            target_names (list): Display names of the other rigs that receive the same clicks.
            enabled (bool): Whether the mode is turned on.
        """
        is_active = bool(enabled and target_names)
        icon_path = ui_res_lib.Icon.picker_broadcast_on if is_active else ui_res_lib.Icon.picker_broadcast_off
        self.broadcast_button.setIcon(QtGui.QIcon(icon_path))
        blocked = self.broadcast_button.blockSignals(True)
        self.broadcast_button.setChecked(is_active)
        self.broadcast_button.blockSignals(blocked)
        if is_active:
            state_text = f"Current: ON. Clicks drive {active_name} and {', '.join(target_names)}."
        elif enabled:
            state_text = f"Current: ON, but no other rig is checked. Clicks drive {active_name} only."
        else:
            state_text = f"Current: OFF. Clicks drive {active_name} only."
        self.broadcast_button.setToolTip(f"{constants.BROADCAST_TOOLTIP}\n\n{state_text}")
        broadcast_action = self.menu_actions.get("broadcast")
        if broadcast_action is not None:
            state_label = f"On, {len(target_names) + 1} rigs" if is_active else "Off"
            broadcast_action.setText(f"Control Several Rigs ({state_label})...")
            broadcast_action.setIcon(QtGui.QIcon(icon_path))
            broadcast_action.setToolTip(f"Choose extra rigs that receive the same clicks.\n{state_text}")

    def show_inspector_tab(self, tab_index):
        """Shows an inspector tab.

        Args:
            tab_index (int): INSPECTOR_TAB_ELEMENT, INSPECTOR_TAB_COMPONENT or INSPECTOR_TAB_PROJECT.
        """
        self.inspector_tabs.setCurrentIndex(tab_index)

    def keep_menu(self, menu):
        """Keeps a reference to a menu built on demand.

        Args:
            menu (QMenu): Menu.
        """
        self._menus = [menu]

    # ------------------------------------------------------------------ Close
    def set_close_callback(self, callback):
        """Sets a function called when the window closes.

        Args:
            callback (callable): Function called without arguments.
        """
        self.close_func = callback

    def _run_close_callback(self):
        """Runs the close callback, ignoring errors from deleted Qt objects.

        Returns:
            bool: False when the callback cancelled the close, True otherwise.
        """
        close_callback = getattr(self, "close_func", None)
        if not callable(close_callback):
            return True
        try:
            return close_callback() is not False
        except RuntimeError as exception:
            logger.debug(f"Ignored close callback error: {exception}")
        return True

    def closeEvent(self, event):
        """Runs the close callback before closing. The callback can cancel by returning False.

        Args:
            event (QCloseEvent): Close event.
        """
        if not self._run_close_callback():
            event.ignore()
            return
        super().closeEvent(event)

    def dockCloseEventTriggered(self):
        """Runs the close callback when the docked window closes."""
        self._run_close_callback()
