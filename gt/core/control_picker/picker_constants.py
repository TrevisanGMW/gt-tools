"""
Control Picker Constants

Central values shared by the control picker backend and its tool.
This module is pure Python so it can be imported outside Maya and without Qt.
"""

import os

# ------------------------------------------------------------------ Schema / Files
SCHEMA_VERSION = 1
PROJECT_EXTENSION = ".picker"
COMPONENT_EXTENSION = ".pickercomp"
PALETTE_EXTENSION = ".pickerpalette"
ACTION_EXTENSION = ".json"
PYTHON_EXTENSION = ".py"
SHAPE_EXTENSION = ".crv"
PROJECT_FILE_FILTER = f"Control Picker (*{PROJECT_EXTENSION})"
COMPONENT_FILE_FILTER = f"Control Picker Component (*{COMPONENT_EXTENSION})"
PALETTE_FILE_FILTER = f"Control Picker Palette (*{PALETTE_EXTENSION})"
ACTION_FILE_FILTER = f"Control Picker Actions (*{ACTION_EXTENSION})"
PYTHON_FILE_FILTER = f"Python Script (*{PYTHON_EXTENSION})"
SHAPE_FILE_FILTER = f"Curve Shape (*{SHAPE_EXTENSION})"
IMAGE_FILE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.tga *.gif *.svg)"
DATA_TYPE_PROJECT = "control_picker_project"
DATA_TYPE_COMPONENT = "control_picker_component"
DATA_TYPE_ACTIONS = "control_picker_actions"
DATA_TYPE_PALETTE = "control_picker_palette"

# ------------------------------------------------------------------ Folders
PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
SHAPES_DIR = os.path.join(PACKAGE_DIR, "data", "shapes")

# ------------------------------------------------------------------ Element kinds
KIND_BUTTON = "button"
KIND_LABEL = "label"
KIND_IMAGE = "image"
ELEMENT_KINDS = [KIND_BUTTON, KIND_LABEL, KIND_IMAGE]
ELEMENT_KIND_LABELS = {KIND_BUTTON: "Button", KIND_LABEL: "Label", KIND_IMAGE: "Image"}

# ------------------------------------------------------------------ Shapes
SHAPE_RECT = "rect"
SHAPE_ROUNDED = "rounded"
SHAPE_ELLIPSE = "ellipse"
SHAPE_PATH = "path"
SHAPE_TYPES = [SHAPE_RECT, SHAPE_ROUNDED, SHAPE_ELLIPSE, SHAPE_PATH]
SHAPE_TYPE_LABELS = {
    SHAPE_RECT: "Rectangle",
    SHAPE_ROUNDED: "Rounded Rectangle",
    SHAPE_ELLIPSE: "Ellipse",
    SHAPE_PATH: "Custom Shape",
}
CURVE_SAMPLES_PER_SPAN = 8
PATH_DECIMALS = 4

# Planes used to flatten Maya curves. Each entry maps a 3D point to canvas (x, y) where y points down.
PLANE_TOP = "top"
PLANE_FRONT = "front"
PLANE_SIDE = "side"
AUTHORING_PLANES = [PLANE_TOP, PLANE_FRONT, PLANE_SIDE]
AUTHORING_PLANE_LABELS = {
    PLANE_TOP: "Top View (drops Y)",
    PLANE_FRONT: "Front View (drops Z)",
    PLANE_SIDE: "Side View (drops X)",
}
DROPPED_AXIS_BY_PLANE = {PLANE_TOP: "Y", PLANE_FRONT: "Z", PLANE_SIDE: "X"}
DEFAULT_AUTHORING_PLANE = PLANE_TOP
# Library curves keep the authoring plane unless another plane shows them clearly better (share of their size).
PLANE_DETECTION_TOLERANCE = 0.1

# ------------------------------------------------------------------ Pinning / Alignment / Images
PIN_NONE = ""
PIN_TOP_LEFT = "top_left"
PIN_TOP_RIGHT = "top_right"
PIN_BOTTOM_LEFT = "bottom_left"
PIN_BOTTOM_RIGHT = "bottom_right"
PIN_ANCHORS = [PIN_NONE, PIN_TOP_LEFT, PIN_TOP_RIGHT, PIN_BOTTOM_LEFT, PIN_BOTTOM_RIGHT]
PIN_ANCHOR_LABELS = {
    PIN_NONE: "Not Pinned",
    PIN_TOP_LEFT: "Top Left",
    PIN_TOP_RIGHT: "Top Right",
    PIN_BOTTOM_LEFT: "Bottom Left",
    PIN_BOTTOM_RIGHT: "Bottom Right",
}

HORIZONTAL_ALIGNMENTS = ["left", "center", "right"]
VERTICAL_ALIGNMENTS = ["top", "center", "bottom"]

IMAGE_FIT = "fit"
IMAGE_FILL = "fill"
IMAGE_STRETCH = "stretch"
IMAGE_MODES = [IMAGE_FIT, IMAGE_FILL, IMAGE_STRETCH]
IMAGE_MODE_LABELS = {IMAGE_FIT: "Fit (keep ratio)", IMAGE_FILL: "Fill (crop)", IMAGE_STRETCH: "Stretch"}

# ------------------------------------------------------------------ Colors / Palette
PALETTE_PREFIX = "@"
COLOR_TRANSPARENT = "#00000000"
DEFAULT_PALETTE = [
    {"key": "left", "label": "Left", "color": "#2E9FD6FF", "mirror": "right"},
    {"key": "right", "label": "Right", "color": "#E0646EFF", "mirror": "left"},
    {"key": "center", "label": "Center", "color": "#E3C63BFF", "mirror": ""},
    {"key": "secondary", "label": "Secondary", "color": "#8A8A8AFF", "mirror": ""},
    {"key": "text-dark", "label": "Text Dark", "color": "#1A1A1AFF", "mirror": ""},
    {"key": "text-light", "label": "Text Light", "color": "#F2F2F2FF", "mirror": ""},
]
DEFAULT_VIEW_BACKGROUND = "#303030FF"
DEFAULT_BUTTON_FILL = "#8A8A8AFF"
DEFAULT_BORDER_COLOR = "#141414FF"
DEFAULT_LABEL_TEXT_COLOR = "#E6E6E6FF"
HOVER_LIGHTEN_FACTOR = 125
SELECTED_BORDER_COLOR = "#FFFFFFFF"
PRESSED_DARKEN_FACTOR = 125

# ------------------------------------------------------------------ Element defaults
DEFAULT_BUTTON_SIZE = (30.0, 30.0)
DEFAULT_LABEL_SIZE = (120.0, 30.0)
DEFAULT_IMAGE_SIZE = (300.0, 300.0)
DEFAULT_CORNER_RADIUS = 4.0
DEFAULT_TEXT_SIZE = 12
DEFAULT_BORDER_WIDTH = 1.0
MINIMUM_ELEMENT_SIZE = 2.0

# Draw order groups: elements are drawn back to front by group, then by their order in the component.
# The order inside a component is also the outliner order, so sorting the outliner keeps backgrounds behind.
DRAW_LAYER_BACK = "back"
DRAW_LAYER_NORMAL = "normal"
DRAW_LAYER_FRONT = "front"
DRAW_LAYERS = [DRAW_LAYER_BACK, DRAW_LAYER_NORMAL, DRAW_LAYER_FRONT]
DRAW_LAYER_LABELS = {
    DRAW_LAYER_BACK: "Background (always behind)",
    DRAW_LAYER_NORMAL: "Normal",
    DRAW_LAYER_FRONT: "Foreground (always on top)",
}
DRAW_LAYER_RANKS = {DRAW_LAYER_BACK: 0, DRAW_LAYER_NORMAL: 1, DRAW_LAYER_FRONT: 2}

# Element sorting (outliner order).
SORT_BY_X = "x"
SORT_BY_Y = "y"
SORT_BY_NAME = "name"
SORT_KEYS = [SORT_BY_X, SORT_BY_Y, SORT_BY_NAME]
SORT_KEY_LABELS = {
    SORT_BY_X: "Sort by X (left to right)",
    SORT_BY_Y: "Sort by Y (top to bottom)",
    SORT_BY_NAME: "Sort by Name",
}

# Safe frame guide (a rectangle centered on the picker origin).
DEFAULT_SAFE_FRAME = {"width": 600.0, "height": 800.0}
MINIMUM_SAFE_FRAME_SIZE = 10.0

# ------------------------------------------------------------------ Components / Views / Layers
SOURCE_LOCAL = "local"
SOURCE_LINKED = "linked"
COMPONENT_SOURCES = [SOURCE_LOCAL, SOURCE_LINKED]
DEFAULT_VIEW_ID = "main"
DEFAULT_VIEW_NAME = "Main"
DEFAULT_COMPONENT_NAME = "Main"
ELEMENT_PATH_SEPARATOR = "/"
DEFAULT_MIRROR_RULES = [
    {"search": "L_", "replace": "R_"},
    {"search": "_L_", "replace": "_R_"},
    {"search": "_l_", "replace": "_r_"},
    {"search": "left", "replace": "right"},
    {"search": "Left", "replace": "Right"},
]

# ------------------------------------------------------------------ Actions
TRIGGER_CLICK = "click"
TRIGGER_DOUBLE_CLICK = "double_click"
TRIGGER_MENU = "menu"
ACTION_TRIGGERS = [TRIGGER_CLICK, TRIGGER_DOUBLE_CLICK, TRIGGER_MENU]
ACTION_TRIGGER_LABELS = {
    TRIGGER_CLICK: "Click",
    TRIGGER_DOUBLE_CLICK: "Double Click",
    TRIGGER_MENU: "Right-Click Menu",
}
MODIFIER_KEYS = ["shift", "ctrl", "alt"]

UNDO_DEFAULT = "default"
UNDO_SINGLE_CHUNK = "single_chunk"
UNDO_MODES = [UNDO_DEFAULT, UNDO_SINGLE_CHUNK]

ACTION_SELECT_TARGETS = "select_targets"
ACTION_SELECT_HIERARCHY = "select_hierarchy"
ACTION_KEY_TARGETS = "key_targets"
ACTION_SET_ATTRIBUTE = "set_attribute"
ACTION_TOGGLE_ATTRIBUTE = "toggle_attribute"
ACTION_CYCLE_ENUM = "cycle_enum"
ACTION_RESET_TO_DEFAULT = "reset_to_default"
ACTION_FK_IK_SWITCH = "fk_ik_switch"
ACTION_FK_IK_BAKE = "fk_ik_bake"
ACTION_TOGGLE_LAYER = "toggle_layer"
ACTION_TOGGLE_COMPONENT = "toggle_component"
ACTION_RUN_PYTHON = "run_python"
ACTION_RUN_SCRIPT_FILE = "run_script_file"

# ------------------------------------------------------------------ Selection
SELECT_REPLACE = "replace"
SELECT_ADD = "add"
SELECT_REMOVE = "remove"
SELECT_TOGGLE = "toggle"
SELECTION_MODES = [SELECT_REPLACE, SELECT_ADD, SELECT_REMOVE, SELECT_TOGGLE]

# ------------------------------------------------------------------ Scene bindings
STORAGE_LINKED = "linked"
STORAGE_EMBEDDED = "embedded"
STORAGE_LINKED_FALLBACK = "linked_fallback"
STORAGE_MODES = [STORAGE_LINKED_FALLBACK, STORAGE_LINKED, STORAGE_EMBEDDED]
STORAGE_MODE_LABELS = {
    STORAGE_LINKED: "Linked File",
    STORAGE_EMBEDDED: "Embedded Snapshot",
    STORAGE_LINKED_FALLBACK: "Linked File + Embedded Fallback",
}
STORAGE_MODE_TOOLTIPS = {
    STORAGE_LINKED: (
        "The scene stores only the .picker file path (tokens such as {maya-project-dir} are kept).\n"
        "Every time the scene opens, the latest file is loaded. If the file cannot be found, no picker opens."
    ),
    STORAGE_EMBEDDED: (
        "The scene stores a full copy of the picker. The scene is self-contained: no file is needed,\n"
        "but later changes to a .picker file do not reach this scene until you store it again."
    ),
    STORAGE_LINKED_FALLBACK: (
        "The scene stores the .picker file path and a copy of the picker (recommended).\n"
        "The file is used when it can be found, so updates reach the scene; the copy is used when it is missing."
    ),
}
DEFAULT_STORAGE_MODE = STORAGE_LINKED_FALLBACK

BINDING_TARGET_NODE = "network_node"
BINDING_TARGET_RIG_ROOT = "rig_root"
BINDING_TARGETS = [BINDING_TARGET_NODE, BINDING_TARGET_RIG_ROOT]
BINDING_TARGET_LABELS = {
    BINDING_TARGET_NODE: "Separate Picker Node",
    BINDING_TARGET_RIG_ROOT: "Rig Root Node",
}
BINDING_TARGET_TOOLTIPS = {
    BINDING_TARGET_NODE: (
        'Creates a small "network" node named controlPicker_binding in the rig namespace and stores the picker\n'
        "data on it (connected to the rig root when one is found). Use it to store a picker in an animation\n"
        "scene, for example on a referenced rig, without changing the rig itself."
    ),
    BINDING_TARGET_RIG_ROOT: (
        "Adds the picker attributes to the rig's top node (the rig root). Store it while the rig file is open:\n"
        "the picker then travels with the rig, so every scene that references or imports the rig finds it.\n"
        "The rig root is the selected top node of that namespace, or else the top node above the first\n"
        "picker target found in the scene. A rig root that already holds another picker keeps it, and\n"
        "the new picker uses a separate node linked to that root instead."
    ),
}
BINDING_DETECTION_HINT = (
    "Pickers are found by their controlPickerBinding attribute on any node, so namespaces, references\n"
    "and imports do not matter. Each picker is matched to the rigs (namespaces) that contain its targets."
)

BINDING_NODE_NAME = "controlPicker_binding"
BINDING_NODE_TYPE = "network"
ATTR_BINDING_MARKER = "controlPickerBinding"
ATTR_PROJECT_PATH = "pickerProjectPath"
ATTR_SNAPSHOT = "pickerSnapshot"
ATTR_STORAGE_MODE = "pickerStorageMode"
ATTR_PROJECT_ID = "pickerProjectId"
ATTR_PROJECT_NAME = "pickerProjectName"
ATTR_RIG_ROOT = "pickerRigRoot"
BINDING_STRING_ATTRIBUTES = [
    ATTR_PROJECT_PATH,
    ATTR_SNAPSHOT,
    ATTR_STORAGE_MODE,
    ATTR_PROJECT_ID,
    ATTR_PROJECT_NAME,
]

# ------------------------------------------------------------------ Variables
TOKEN_PICKER_DIR = "picker-dir"
TOKEN_PICKER_NAME = "picker-name"
TOKEN_PICKER_PATH = "picker-path"
TOKEN_COMPONENT_DIR = "component-dir"
TOKEN_SCENE_DIR = "scene-dir"
TOKEN_SCENE_NAME = "scene-name"
TOKEN_SCENE_PATH = "scene-path"
TOKEN_MAYA_PROJECT_DIR = "maya-project-dir"
TOKEN_NAMESPACE = "namespace"
TOKEN_HOME_DIR = "home-dir"
TOKEN_DESKTOP_DIR = "desktop-dir"
TOKEN_TEMP_DIR = "temp-dir"
TOKEN_USER_PICKER_DIR = "user-picker-dir"
# Names that expose variables to Python code (env["name"]).
CODE_VARIABLE_NAMES = ("env",)
BUILTIN_TOKEN_DESCRIPTIONS = {
    TOKEN_PICKER_DIR: "Folder of the current .picker file.",
    TOKEN_PICKER_NAME: "File name of the current .picker file, without extension.",
    TOKEN_PICKER_PATH: "Full path of the current .picker file.",
    TOKEN_COMPONENT_DIR: "Folder of the linked component that owns the value (project folder for local data).",
    TOKEN_SCENE_DIR: "Folder of the open Maya scene. Empty when the scene was never saved.",
    TOKEN_SCENE_NAME: "File name of the open Maya scene, without extension.",
    TOKEN_SCENE_PATH: "Full path of the open Maya scene.",
    TOKEN_MAYA_PROJECT_DIR: "Root folder of the current Maya project (workspace).",
    TOKEN_NAMESPACE: "Namespace of the active rig instance (empty for the root namespace).",
    TOKEN_HOME_DIR: "User home folder.",
    TOKEN_DESKTOP_DIR: "User desktop folder.",
    TOKEN_TEMP_DIR: "System temporary folder.",
    TOKEN_USER_PICKER_DIR: "Control picker folder inside the gt-tools user preferences.",
}
# Most specific folders first; used when collapsing browsed paths into tokens.
COLLAPSE_TOKEN_ORDER = [
    TOKEN_COMPONENT_DIR,
    TOKEN_PICKER_DIR,
    TOKEN_SCENE_DIR,
    TOKEN_MAYA_PROJECT_DIR,
    TOKEN_USER_PICKER_DIR,
]

# ------------------------------------------------------------------ Validation
ISSUE_ERROR = "error"
ISSUE_WARNING = "warning"
ISSUE_INFO = "info"
