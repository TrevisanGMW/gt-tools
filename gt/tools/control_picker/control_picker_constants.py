"""
Control Picker Tool Constants

UI-only values of the Control Picker tool: names, preference keys and defaults, sizes and colors.
Data-format values (extensions, schema, node and attribute names) live in
``gt.core.control_picker.picker_constants``.

This module is pure Python so it can be imported outside Maya and without Qt.
"""

from gt.core.control_picker import picker_constants as core_constants

TOOL_NAME = "Control Picker"
PREFS_NAME = "control_picker"
WINDOW_OBJECT_NAME = "GTControlPickerWindow"

# ------------------------------------------------------------------ Preference keys
PREF_STORAGE_MODE = "default_storage_mode"
PREF_BINDING_TARGET = "binding_target"
PREF_AUTO_LOAD_SCENE = "auto_load_scene_pickers"
PREF_SELECTION_SYNC = "selection_sync"
PREF_FOLLOW_SELECTION = "follow_selection"
PREF_CLEAR_ON_EMPTY_CLICK = "clear_selection_on_empty_click"
PREF_FOCUS_MAYA_ON_LEAVE = "focus_maya_on_mouse_leave"
PREF_AUTHORING_PLANE = "authoring_plane"
PREF_SHOW_FLATTEN_NOTICE = "show_flatten_notice"
PREF_DEFAULT_BUTTON_WIDTH = "default_button_width"
PREF_DEFAULT_BUTTON_HEIGHT = "default_button_height"
PREF_SNAP_ENABLED = "snap_enabled"
PREF_SNAP_STEP = "snap_step"
PREF_SHOW_HIERARCHY = "show_hierarchy_lines"
PREF_SHOW_GRID = "show_grid"
PREF_ZOOM_SENSITIVITY = "zoom_sensitivity"
PREF_USER_SHAPE_DIR = "user_shape_dir"
PREF_RECENT_FILES = "recent_files"
PREF_LAST_DIRECTORY = "last_directory"
PREF_UNDO_LIMIT = "undo_limit"
PREF_SHOW_MISSING_TARGETS = "show_missing_targets"
PREF_PASTE_STYLE_SECTIONS = "paste_style_sections"
PREF_GENERATE_SETTINGS = "generate_settings"
PREF_TITLE_SHOWS_PICKER = "title_shows_picker_name"
PREF_SHOW_EDIT_BUTTON = "show_edit_mode_button"
PREF_SHOW_STATUS_BAR = "show_status_bar"
PREF_SHOW_TOP_BAR = "show_top_bar"
PREF_FRAME_ON_RESIZE = "frame_on_resize"
PREF_SCENE_DUPLICATES = "scene_duplicate_pickers"
PREF_SCENE_COPY_PRIORITY = "scene_copy_priority"
PREF_SHOW_SELECT_HIERARCHY = "show_select_hierarchy_menu"
PREF_MODE_TOGGLES_EXPANDED = "mode_toggles_expanded"

SCENE_DUPLICATES_SAME_ID = "same_id"
SCENE_DUPLICATES_SAME_CONTENT = "same_content"
SCENE_DUPLICATE_OPTIONS = [
    (SCENE_DUPLICATES_SAME_ID, "Same Picker ID"),
    (SCENE_DUPLICATES_SAME_CONTENT, "Same ID or Same Content"),
]
SCENE_DUPLICATES_TOOLTIP = (
    "How pickers found in the scene are grouped into tabs.\n"
    "Every rig of a grouped picker is listed in that tab's rig list, so nothing is lost.\n"
    "\n"
    "Same Picker ID: pickers saved from the same .picker file open once,\n"
    "    e.g. the same character referenced three times shows one tab with three rigs.\n"
    "Same ID or Same Content: also groups pickers with different IDs when their views,\n"
    "    buttons, targets and actions are identical (the picker name is ignored)."
)

SCENE_COPY_PRIORITY_SCENE = "scene"
SCENE_COPY_PRIORITY_RIG = "rig"
SCENE_COPY_PRIORITY_OPTIONS = [
    (SCENE_COPY_PRIORITY_SCENE, "Animation Scene Copy"),
    (SCENE_COPY_PRIORITY_RIG, "Rig File Copy"),
]
SCENE_COPY_PRIORITY_TOOLTIP = (
    "Which copy opens when the same picker is stored twice in a scene.\n"
    "\n"
    "A referenced rig brings the picker stored in the rig file (read-only, it comes from the reference).\n"
    "An animator can change that picker and use Scene > Store Picker in Scene: the changed copy is saved\n"
    "in the animation scene, next to the rig's copy, with the same picker ID.\n"
    "\n"
    "Animation Scene Copy (default): the animator's changed copy opens; the rig copy is ignored.\n"
    "Rig File Copy: the rig's copy always opens, so rig updates win over local changes.\n"
    "\n"
    "Both copies stay in the scene; the status bar says which one was used. Removing the scene copy\n"
    "(Scene > Remove Picker from Scene) brings back the rig copy."
)

DEFAULT_PREFERENCES = {
    PREF_STORAGE_MODE: core_constants.DEFAULT_STORAGE_MODE,
    PREF_BINDING_TARGET: core_constants.BINDING_TARGET_NODE,
    PREF_AUTO_LOAD_SCENE: True,
    PREF_SCENE_DUPLICATES: SCENE_DUPLICATES_SAME_ID,
    PREF_SCENE_COPY_PRIORITY: SCENE_COPY_PRIORITY_SCENE,
    PREF_SHOW_SELECT_HIERARCHY: True,
    PREF_MODE_TOGGLES_EXPANDED: True,
    PREF_SELECTION_SYNC: True,
    PREF_FOLLOW_SELECTION: True,
    PREF_CLEAR_ON_EMPTY_CLICK: True,
    PREF_FOCUS_MAYA_ON_LEAVE: False,
    PREF_AUTHORING_PLANE: core_constants.DEFAULT_AUTHORING_PLANE,
    PREF_SHOW_FLATTEN_NOTICE: True,
    PREF_DEFAULT_BUTTON_WIDTH: core_constants.DEFAULT_BUTTON_SIZE[0],
    PREF_DEFAULT_BUTTON_HEIGHT: core_constants.DEFAULT_BUTTON_SIZE[1],
    PREF_SNAP_ENABLED: True,
    PREF_SNAP_STEP: 5.0,
    PREF_SHOW_HIERARCHY: False,
    PREF_SHOW_GRID: True,
    PREF_ZOOM_SENSITIVITY: 1.0,
    PREF_USER_SHAPE_DIR: "",
    PREF_RECENT_FILES: [],
    PREF_LAST_DIRECTORY: "",
    PREF_UNDO_LIMIT: 100,
    PREF_SHOW_MISSING_TARGETS: True,
    PREF_PASTE_STYLE_SECTIONS: ["shape", "style", "text"],
    PREF_GENERATE_SETTINGS: {},
    PREF_TITLE_SHOWS_PICKER: True,
    PREF_SHOW_EDIT_BUTTON: False,
    PREF_SHOW_STATUS_BAR: True,
    PREF_SHOW_TOP_BAR: True,
    PREF_FRAME_ON_RESIZE: False,
}
# Preferences that are not shown in (or reset by) the preferences dialog.
# The top bar and Frame on Window Resize are toggled in the View menu.
INTERNAL_PREFERENCES = [
    PREF_RECENT_FILES,
    PREF_LAST_DIRECTORY,
    PREF_PASTE_STYLE_SECTIONS,
    PREF_GENERATE_SETTINGS,
    PREF_SHOW_TOP_BAR,
    PREF_FRAME_ON_RESIZE,
    PREF_MODE_TOGGLES_EXPANDED,
]

MAX_RECENT_FILES = 10
UNDO_MERGE_SECONDS = 1.5

# ------------------------------------------------------------------ Documents
SOURCE_NEW = "new"
SOURCE_FILE = "file"
SOURCE_SCENE = "scene"
UNTITLED_NAME = "Untitled Picker"

EMPTY_PICKER_HINT = "This picker is empty.\n" "Turn on Edit Mode (Edit > Enter Edit Mode or Ctrl+E) to add buttons."
EMPTY_PICKER_EDIT_HINT = (
    'Add elements with the "+" menu in the toolbar or by right-clicking here.\n'
    "Select controls in Maya first to create buttons that select them."
)

# ------------------------------------------------------------------ Canvas
ZOOM_MINIMUM = 0.1
ZOOM_MAXIMUM = 8.0
ZOOM_WHEEL_STEP = 1.15
FRAME_MARGIN = 0.08
AUTO_FRAME_DELAYS = (0, 150, 500)  # Milliseconds; re-frames a new picker while its window settles.
GRID_COLOR = (255, 255, 255, 18)
AXIS_COLOR = (255, 255, 255, 40)
HIGHLIGHT_BORDER_COLOR = "#FFFFFFFF"
EDIT_SELECTION_COLOR = "#FFC53FFF"
HIERARCHY_LINE_COLOR = (255, 197, 63, 110)
MISSING_TARGET_COLOR = (230, 90, 90, 200)
LINKED_OUTLINE_COLOR = (79, 163, 224, 160)
HANDLE_SIZE = 8.0
RUBBER_BAND_COLOR = (255, 197, 63, 40)
RUBBER_BAND_BORDER_COLOR = (255, 197, 63, 200)
DIMMED_OPACITY = 0.25
CROSSHAIR_COLOR = (255, 210, 90)
MIRROR_AXIS_COLOR = (120, 200, 255)
SAFE_FRAME_COLOR = (140, 230, 160)
SAFE_FRAME_OUTSIDE_COLOR = (0, 0, 0, 45)
OUTLINER_COLOR_PRESETS = [
    ("Blue (left)", "#4FA3E0"),
    ("Red (right)", "#E0646E"),
    ("Yellow (center)", "#E3C63B"),
    ("Green", "#6CC06C"),
    ("Orange", "#F0963C"),
    ("Purple", "#B482E6"),
    ("Gray", "#9A9A9A"),
]
PLACEHOLDER_TEXT_COLOR = (200, 200, 200, 150)
NUDGE_STEP = 1.0
NUDGE_STEP_LARGE = 10.0
PASTE_OFFSET = 10.0

# ------------------------------------------------------------------ Layout
OUTLINER_WIDTH = 220
INSPECTOR_WIDTH = 330
TOOLBAR_ICON_SIZE = 20
TOP_BAR_HEIGHT = 30
MATCH_FULL_RATIO = 0.999
MATCH_FULL_COLOR = "#5BBA47"
MATCH_PARTIAL_COLOR = "#FFC53F"
MATCH_NONE_COLOR = "#7A7A7A"
BROADCAST_TOOLTIP = (
    "Control Several Rigs: the same picker clicks drive more than one character.\n"
    "Example: click the hips button once and the hips of every linked rig get selected or keyed.\n"
    "\n"
    "Button states:\n"
    "  Ghost rigs, no highlight: OFF. Clicks only reach the active rig (rig list on the left).\n"
    "  Linked rigs, coral highlight: ON. Clicks reach the active rig plus every linked rig.\n"
    "  Linked rigs are marked with \"+ linked\" in the rig list.\n"
    "\n"
    "Click the button to open its menu:\n"
    "  Use Rigs from Maya Selection: select controls of several rigs in Maya first.\n"
    "      The first selected rig becomes active, the others get linked and the mode turns on.\n"
    "  Turn On / Turn Off: switches the mode. The linked rigs are remembered.\n"
    "  Rig check boxes: tick the rigs that should receive the same clicks as the active rig.\n"
    "      Ticking a rig turns the mode on."
)
BROADCAST_MENU_TOGGLE_TOOLTIP = (
    "Switches the mode without changing which rigs are ticked.\n"
    "When off, picker clicks only reach the active rig."
)
BROADCAST_MENU_RIG_TOOLTIP = (
    "Ticked: this rig receives the same clicks as the active rig.\n"
    "The percentage is how many picker targets exist in this rig."
)
BROADCAST_LINKED_SUFFIX = "  + linked"
RIG_COMBO_TOOLTIP = (
    "Active rig: the namespace the picker controls.\n"
    "With Follow Selection on, selecting a control in Maya switches to its rig automatically.\n"
    "\n"
    "Dot colors (how many picker targets exist in that rig):\n"
    "  Green: every target was found.\n"
    "  Yellow: some targets are missing (renamed or deleted controls, or a partly matching rig).\n"
    "      Buttons with missing targets get a red hatch.\n"
    "  Gray: no target was found (or no rig in the scene).\n"
    "\n"
    "\"+ linked\": also receives the clicks while Control Several Rigs is on.\n"
    "Hover a rig in the list to see the exact count."
)
EDIT_TOGGLE_STYLESHEET = """
QToolButton { border: 1px solid transparent; border-radius: 4px; padding: 1px; }
QToolButton:hover { background-color: #5A5A5A; }
QToolButton:checked { background-color: #5E4A4A; border: 1px solid #FF6A6A; }
"""
CROSSHAIR_TOOLTIP = (
    "Coordinates (click to toggle): shows a crosshair with the canvas X/Y under the mouse.\n"
    "With Snap on, it sticks to the grid. The mirror axis is drawn as a dashed line.\n"
    "While it is on, right-click the canvas to set the mirror axis there, move everything\n"
    "so that point becomes the new center (0, 0), or move the selection there."
)
SAFE_FRAME_TOOLTIP = (
    "Safe Frame (click to toggle): draws a frame centered on the picker center (0, 0), like a title-safe\n"
    "area, so buttons are easy to align and the picker keeps a known size.\n"
    "The size is saved with the picker (Picker tab > Guides).\n"
    "While it is on, right-click the canvas to set its size, fit it to the elements or the selection,\n"
    "or put its corner at the clicked point."
)
MODE_GROUP_TOOLTIP = (
    "Modes: these buttons stay on until you click them again (highlighted when on).\n"
    "Click the grip to collapse or expand the group."
)
MODE_GRIP_STYLESHEET = """
QToolButton { border: none; padding: 0px; }
QToolButton:hover { background-color: #4A4A4A; border-radius: 2px; }
"""
MODE_GROUP_STYLESHEET = """
#pickerModeGroup { background-color: #353535; border: 1px solid #484848; border-radius: 5px; }
"""
MODE_MENU_TOOLTIP = (
    "Colored entries belong to a mode that is turned on (Coordinates, Safe Frame).\n"
    "They only appear while that mode is on; turn it off with its button next to Snap."
)
BREADCRUMB_STYLESHEET = """
#pickerBreadcrumb { background-color: #262626; border-top: 1px solid #3A3A3A; }
#pickerBreadcrumbSeparator { color: #6A6A6A; padding: 0px 6px; }
"""
BREADCRUMB_KIND_COLOR = "#7C7C7C"
BREADCRUMB_NAME_COLOR = "#D6D6D6"
BREADCRUMB_TOOLTIP = (
    "Where the selection lives: Picker > View > Component > Element.\n"
    "  Picker: the top tabs (one .picker file or scene picker).\n"
    "  View: the tabs above the canvas (e.g. Body, Face); each view is a separate page.\n"
    "  Component: a group of elements inside a view (bold rows of the outliner).\n"
    "  Element: a button, label or image.\n"
    "Click a part to open its settings."
)
PICKER_TABS_TOOLTIP = (
    "Pickers: each tab is one picker (a .picker file or a picker stored in the scene).\n"
    "Inside a picker: Views (tabs above the canvas) > Components (outliner groups) > Elements."
)
VIEW_TABS_TOOLTIP = (
    "Views: pages of this picker (e.g. Body, Face, Props). Each view has its own components and elements.\n"
    "In Edit Mode the view tabs are always shown; double-click a tab to rename it."
)
TOP_BAR_STYLESHEET = """
#pickerTopBar QToolButton {
    background-color: #4A4A4A;
    border: 1px solid #3A3A3A;
    border-radius: 7px;
    padding: 4px;
}
#pickerTopBar QToolButton:hover { background-color: #5A5A5A; }
#pickerTopBar QToolButton:pressed { background-color: #3C3C3C; }
#pickerTopBar QToolButton:checked { background-color: #5E4A4A; border: 1px solid #FF6A6A; }
#pickerTopBar QComboBox {
    background-color: #4A4A4A;
    border: 1px solid #3A3A3A;
    border-radius: 7px;
    padding: 2px 10px 2px 10px;
    font-weight: bold;
}
#pickerTopBar QComboBox:hover { background-color: #5A5A5A; }
#pickerTopBar QComboBox::drop-down { border: none; width: 22px; }
#pickerTopBar QComboBox::down-arrow { image: url("{down_arrow}"); width: 9px; height: 9px; }
#pickerTopBar QComboBox QAbstractItemView {
    background-color: #3E3E3E;
    border: 1px solid #2E2E2E;
    border-radius: 6px;
    padding: 4px;
    selection-background-color: #5A5A5A;
    outline: none;
}
#pickerTopBar QComboBox QAbstractItemView::item { min-height: 26px; padding: 0px 6px; }
"""
EDIT_TOOLBAR_ICON_SIZE = 18
SWATCH_SIZE = 22
SHAPE_THUMBNAIL_SIZE = 56
THUMBNAIL_PADDING = 6

# ------------------------------------------------------------------ Generate from selection
LAYOUT_ROW = "row"
LAYOUT_COLUMN = "column"
LAYOUT_GRID = "grid"
LAYOUT_CAMERA = "camera"
GENERATE_LAYOUTS = [LAYOUT_CAMERA, LAYOUT_ROW, LAYOUT_COLUMN, LAYOUT_GRID]
GENERATE_LAYOUT_LABELS = {
    LAYOUT_CAMERA: "Projected from Camera",
    LAYOUT_ROW: "Row",
    LAYOUT_COLUMN: "Column",
    LAYOUT_GRID: "Grid",
}
GENERATE_CAMERAS = ["front", "side", "top", "persp", "<active viewport>"]
DEFAULT_GENERATE_SETTINGS = {
    "layout": LAYOUT_CAMERA,
    "camera": "front",
    "use_curve_shapes": True,
    "layout_size": 400.0,
    "button_size": 24.0,
    "spacing": 6.0,
    "columns": 5,
    "strip_suffixes": "_CTRL, _ctrl, _Ctrl",
    "use_labels": False,
    "color_by_side": True,
}

# ------------------------------------------------------------------ Paste style sections
STYLE_SECTIONS = ["geometry", "shape", "style", "text", "image", "targets", "actions", "layer"]
STYLE_SECTION_LABELS = {
    "geometry": "Size",
    "shape": "Shape",
    "style": "Colors && Border",
    "text": "Text",
    "image": "Image",
    "targets": "Targets",
    "actions": "Actions",
    "layer": "Layer",
}

# ------------------------------------------------------------------ Search & replace fields
SEARCH_FIELD_TARGETS = "targets"
SEARCH_FIELD_NAMES = "names"
SEARCH_FIELD_TEXT = "labels"
SEARCH_FIELD_IMAGES = "images"
SEARCH_FIELD_CODE = "code"
SEARCH_FIELD_PARAMETERS = "parameters"
SEARCH_FIELDS = [
    SEARCH_FIELD_TARGETS,
    SEARCH_FIELD_NAMES,
    SEARCH_FIELD_TEXT,
    SEARCH_FIELD_IMAGES,
    SEARCH_FIELD_CODE,
    SEARCH_FIELD_PARAMETERS,
]
SEARCH_FIELD_LABELS = {
    SEARCH_FIELD_TARGETS: "Targets",
    SEARCH_FIELD_NAMES: "Element Names",
    SEARCH_FIELD_TEXT: "Text Labels",
    SEARCH_FIELD_IMAGES: "Image Paths",
    SEARCH_FIELD_CODE: "Python Code",
    SEARCH_FIELD_PARAMETERS: "Action Parameters",
}
