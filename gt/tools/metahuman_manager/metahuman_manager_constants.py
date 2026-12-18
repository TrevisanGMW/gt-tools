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

TAB_NAMES = ("Setup", "Character", "Custom Face Mesh", "Body Rig", "Report")
PACKAGE_TEMPLATE = "{export-parent-dir}/{character-name}_package"
PROJECT_TEMPLATE = "{package-parent-dir}/{character-name}_biped.rig"
STARTUP_TIPS = {
    "Automatic": "Open Character if the required Maya plugins and Python modules are ready. Otherwise open Setup.",
    "Setup": "Check or change the MetaHuman for Maya installation.",
    "Character": "Choose a DCC export or open an existing character package.",
    "Custom Face Mesh": "Start on the landmark and face fitting controls.",
    "Body Rig": "Start on the Auto Rigger project export controls.",
    "Report": "Review the selected character package and its supported features.",
    "Last Used": "Return to the tab that was active when you last closed MetaHuman Manager.",
}

PREFERENCE_TIPS = {
    "startup_tab": (
        "Automatic opens Character when the required Maya plugins and Python modules are ready, "
        "or Setup if anything is missing. Last Used returns to the tab you closed. "
        "A tab requested by Auto Rigger takes priority."
    ),
    "remember_export": "Restore the last DCC Export field when the manager reopens. Turn off to start with it empty.",
    "remember_package": (
        "Reopen the last resolved package folder. A package supplied by Auto Rigger takes priority."
    ),
    "open_after_build": "Open the character package folder in the file browser after a successful rig build.",
    "report_errors": "Switch to Report when an operation fails. Read the status line for the error.",
    "auto_package": (
        "Suggest a package folder when you choose a DCC export. Manual paths stay in place. "
        "Right-click the output and choose Restore Default Path to resume suggestions."
    ),
    "auto_project": (
        "Suggest a .rig file when the character package changes. Manual paths stay in place. "
        "Right-click Rig Project and choose Restore Default Path to resume suggestions."
    ),
    "shorten_paths": (
        "After browsing, replace the folder prefix with a variable when that shortens the path. "
        "Click the dollar sign to check the resolved location."
    ),
    "custom_dir": (
        "Save a folder as {custom-dir} for use in other paths. For example, choose the folder "
        "that contains all your character exports and rigs."
    ),
    "package_template": (
        "Default folder for generated Maya rigs. Use {character-name} to give each character its own folder. "
        "Choose a destination outside the DCC export."
    ),
    "project_template": (
        "Default Auto Rigger project filename, including the .rig extension. "
        "For example, {package-parent-dir}/{character-name}_biped.rig."
    ),
    "auto_next": "After Set From Selection, highlight the next landmark so you can continue placing points.",
    "show_guides": "Create or load reference pictures for the selected package and show them on landmark hover.",
    "check_topology": (
        "Compare the selected head with the package DNA when adding a mesh. "
        "Auto-Place always checks again before moving landmarks."
    ),
    "preserve_placed": (
        "Keep landmarks marked Placed, including manual edits and previous transfers. "
        "Turn off to replace those surface positions during Auto-Place."
    ),
    "auto_place": (
        "When Start Fitting creates the locators, transfer surface points from matching vertex IDs "
        "on a single compatible head. Use Predict Unplaced or place the eye centers manually."
    ),
}

PREFERENCES = {
    "startup_tab": "Automatic",
    "last_tab": 0,
    "remember_export": True,
    "remember_package": False,
    "saved_package": "",
    "open_after_build": False,
    "report_errors": False,
    "custom_dir": "",
    "auto_package": True,
    "auto_project": True,
    "shorten_paths": True,
    "package_template": PACKAGE_TEMPLATE,
    "project_template": PROJECT_TEMPLATE,
    "auto_next": True,
    "show_guides": True,
    "check_topology": True,
    "preserve_placed": True,
    "auto_place": False,
}
DEFAULT_SETTINGS = {
    **PREFERENCES,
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
    *PREFERENCES,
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
    "Get MetaHuman for Maya from Fab. If installed through Epic Games Launcher, find its ZIP in "
    "the plugin's Content folder.\n"
    "Use Zip... to install the plugin archive in the local cache, or browse to an extracted folder. "
    "Click Check to verify Maya, DNA and RigLogic support.\n"
    "For step-by-step instructions, open Help > MetaHuman Manager Documentation."
)
CHARACTER_HELP = (
    "In Unreal Engine 5.6 or newer, open your MetaHuman Character and choose DCC Export under "
    "Export or Assembly. Extract any ZIP and select the folder containing head.dna and body.dna.\n"
    "Choose a separate package folder for the assembled Maya rigs. The export is only read."
)
FIT_HELP = (
    "Optional. To fit a custom head, select it, click Add Selected, then Start Fitting.\n"
    "For matching vertex IDs, use Auto-Place from Topology. Otherwise, place the four starred "
    "landmarks with Set From Selection. Hover a landmark for a guide.\n"
    "Use Predict Unplaced for remaining landmarks, including eye centers. Preview before applying."
)
BODY_HELP = (
    "Optional. Export an auto rigger biped project that matches this MetaHuman.\n"
    "Every guide is placed on the matching MetaHuman joint. The MetaHuman Body module imports Epic's body and the "
    "rig skeleton drives it, which gives the MetaHuman body FK/IK controls. The MetaHuman Face module adds the face."
)
REPORT_HELP = "What the character package keeps, changes and loses compared with the MetaHuman in Unreal."

STATE_ICONS = {0: "○", 1: "◐", 2: "●"}  # Empty, half and full circles
STATE_LABELS = {0: "Not placed", 1: "Predicted", 2: "Placed"}
