"""
MetaHuman Manager Constants - Names, defaults and help text used by the MetaHuman Manager tool.
"""

TOOL_NAME = "MetaHuman Manager"
PREFS_NAME = "metahuman_manager_prefs"

TAB_SETUP = 0
TAB_CHARACTER = 1
TAB_FIT = 2
TAB_BODY = 3
TAB_REPORT = 4

DEFAULT_SETTINGS = {
    "export_dir": "",
    "package_dir": "",
    "build_face": True,
    "build_body": True,
    "keep_lods": False,
    "import_textures": False,
    "standard_wrinkle_maps": False,
    "snap_strength": 1.0,
    "snap_distance": 1.5,
    "smoothing_iterations": 6,
    "auto_mirror": True,
    "trust_external_dir": True,
    "include_face_module": True,
    "include_body_module": True,
}
PERSISTENT_SETTINGS = (
    "export_dir",
    "build_face",
    "build_body",
    "keep_lods",
    "import_textures",
    "standard_wrinkle_maps",
    "snap_strength",
    "snap_distance",
    "smoothing_iterations",
    "auto_mirror",
    "trust_external_dir",
    "include_face_module",
    "include_body_module",
)
FIT_SETTINGS = ("snap_strength", "snap_distance", "smoothing_iterations", "auto_mirror")

ASSEMBLY_STEP_COUNT = 8
POLL_INTERVAL_MS = 200

SETUP_HELP = (
    "MetaHuman Manager uses Epic's free \"MetaHuman for Maya\" package (from Fab). It reads MetaHuman DNA files, "
    "assembles the rigs and evaluates them with RigLogic.\n"
    "1. Click 'Open Fab Page' and download the package (sign in with your Epic account).\n"
    "2. Pick the downloaded zip ('Zip...'): it is extracted into the local cache. An extracted folder "
    "('Folder...') also works; then 'Copy Package To Local Cache' is recommended.\n"
    "3. Animators only need 'Load RigLogic On Startup' to open MetaHuman rigs."
)
CHARACTER_HELP = (
    "In Unreal Engine 5.6 or newer, open your MetaHuman Character, go to the Export tab and run 'DCC Export'. "
    "Pick the exported folder here.\n"
    "The export is only read. The face and body rigs are assembled in the background into a character package."
)
FIT_HELP = (
    "Use this step only when the face should deform your own head mesh (any topology).\n"
    "1. Select your head mesh(es), click 'Add Selected', then 'Start Fitting'.\n"
    "2. Place the four starred (★) landmarks first: highlight one in the list, select a vertex on your mesh, click "
    "'Set From Selection'. Hover a landmark to see where it goes. Their locators are yellow in the Outliner.\n"
    "3. Click 'Predict Unplaced', fix any yellow landmark that looks wrong, then 'Preview Fit' and 'Apply Fit'.\n"
    "Right-click the list to mirror landmarks to the other side. 'Save Landmarks...' lets you continue later."
)
BODY_HELP = (
    "Export an auto rigger biped project that matches this MetaHuman.\n"
    "Every guide is placed on the matching MetaHuman joint. The MetaHuman Body module imports Epic's body and the "
    "rig skeleton drives it, which gives the MetaHuman body FK/IK controls. The MetaHuman Face module adds the face."
)
REPORT_HELP = "What the character package keeps, changes and loses compared with the MetaHuman in Unreal."

STATE_ICONS = {0: "○", 1: "◐", 2: "●"}  # Empty, half and full circles
STATE_LABELS = {0: "Not placed", 1: "Predicted", 2: "Placed"}
