"""
MetaHuman Constants - Names, file names, versions and links shared by the MetaHuman modules.

Pure Python: importable outside Maya.
"""

# Links
FAB_URL = "https://www.fab.com/listings/9e3bf55e-d4c3-44fc-a3d4-ec4cb772ec29"
DOCUMENTATION_URL = "https://dev.epicgames.com/documentation/en-us/metahuman/metahuman-for-maya"
DCC_EXPORT_DOCS_URL = "https://dev.epicgames.com/documentation/metahuman/metahuman-creator-export-tool-in-unreal-engine"

# MetaHuman for Maya package layout
PACKAGE_INFO_FILE = "plugin/plugin_info.json"
PACKAGE_ENV_DIR = "env"
PACKAGE_LIB_DIR = "lib"
PACKAGE_NAME = "MetaHumanForMaya"
ENV_KEY_PATH = "PATH"
ENV_KEY_PYTHONPATH = "PYTHONPATH"
ENV_KEY_PLUGIN_PATH = "MAYA_PLUG_IN_PATH"

# Plugins the MetaHuman workflow needs. Key: plugin name, Value: package folder that ships it.
REQUIRED_PLUGINS = {"embeddedRL4": "riglogic4_maya"}
# Python modules the MetaHuman workflow needs. Key: module name, Value: package folder that ships it.
REQUIRED_PYTHON_MODULES = {"dna": "DNA", "dnacalib2": "DNACalib2", "mh_character_assembler": "mh_character_assembler"}
RIG_LOGIC_PLUGIN = "embeddedRL4"
RIG_LOGIC_NODE_TYPE = "embeddedNodeRL4"

# DCC Export folder (written by MetaHuman Creator in Unreal Engine)
EXPORT_MANIFEST_FILE = "ExportManifest.json"
EXPORT_HEAD_DNA = "head.dna"
EXPORT_BODY_DNA = "body.dna"
EXPORT_MAPS_DIR = "Maps"
EXPORT_MASKS_DIR = "Masks"

# DNA database names ("rig definitions") supported by the bundled assembler
SUPPORTED_DNA_DB_NAMES = ("MH.6",)
DNA_DB_NAME_HINTS = {
    "MH.4": "Created before Unreal Engine 5.6 (MetaHuman Creator web app or Quixel Bridge). "
    "Open the character in Unreal Engine 5.6 or newer and use DCC Export to upgrade it.",
}

# Character package (written by gt-tools, usually inside the rig project folder)
PACKAGE_FILE = "metahuman_character.json"
PACKAGE_SCHEMA_VERSION = 2
PACKAGE_SOURCE_DIR = "source"
PACKAGE_HEAD_DNA = "head.dna"
PACKAGE_BODY_DNA = "body.dna"
PACKAGE_FACE_SCENE = "face_rig.mb"
PACKAGE_BODY_SCENE = "body_rig.mb"
PACKAGE_SKELETON_FILE = "skeleton_positions.json"
PACKAGE_FIT_FILE = "fit_data.json"
PACKAGE_GUIDES_DIR = "guides"
PACKAGE_DEFAULT_PARENT = "metahuman"

# Parts a character package can hold
PART_FACE = "face"
PART_BODY = "body"
PARTS = (PART_FACE, PART_BODY)

# Folder (inside the gt-tools installation folder) that receives managed copies of external packages
EXTERNAL_DIR_NAME = "external"

# Assembled scene names (created by Epic's assembler)
HEAD_NAMESPACE = "MHHead"
HEAD_RL4_NODE = "head_rl4Embedded"
BODY_NAMESPACE = "MHBody"
BODY_RL4_NODE = "body_rl4Embedded"
ASSEMBLED_BODY_GROUP = "body_grp"
BODY_ROOT_JOINT = "root"
ASSEMBLED_ROOT = "rig"
ASSEMBLED_HEAD_GROUP = "head_grp"
ASSEMBLED_JOINTS_GROUP = "joints_grp"
ASSEMBLED_GUI_GROUP = "headGui_grp"
ASSEMBLED_HEAD_MESH = "head_lod0_mesh"
ASSEMBLED_SKELETON_ROOT = "spine_04"
FACE_ROOT_JOINT = "FACIAL_C_FacialRoot"
# Body-side joints the face skeleton follows. Ordered from the head down.
FOLLOW_JOINTS = ("head", "neck_02", "neck_01", "spine_05", "spine_04")
# LOD0 meshes that carry the face. Other LODs are removed from face packages.
FACE_LOD0_MESHES = (
    "head_lod0_mesh",
    "teeth_lod0_mesh",
    "saliva_lod0_mesh",
    "eyeLeft_lod0_mesh",
    "eyeRight_lod0_mesh",
    "eyeshell_lod0_mesh",
    "eyelashes_lod0_mesh",
    "eyeEdge_lod0_mesh",
    "cartilage_lod0_mesh",
)

# LOD0 body meshes. Other LODs are removed unless "Keep Lower LODs" is on.
BODY_LOD0_MESHES = ("body_lod0_mesh",)

# Face modes
MODE_METAHUMAN_MESH = "metahuman_mesh"
MODE_CUSTOM_MESH = "custom_mesh"

# Status values used by checks and reports
STATUS_OK = "ok"
STATUS_WARNING = "warning"
STATUS_ERROR = "error"
STATUS_INFO = "info"
