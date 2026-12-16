"""
MetaHuman Package Environment - Finds and validates Epic's "MetaHuman for Maya" package.

The package (downloaded from Fab) ships one environment file per Maya version and platform
(e.g. "env/win64-2025.json"). Each file lists the PATH, PYTHONPATH and MAYA_PLUG_IN_PATH entries that Maya
needs. Reading those files means gt-tools never has to guess the package's folder layout.

Pure Python: importable and testable outside Maya.
"""

from gt.core.metahuman import metahuman_constants as constants
import platform
import logging
import json
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

PATH_LIKE_KEYS = (constants.ENV_KEY_PATH, constants.ENV_KEY_PYTHONPATH, constants.ENV_KEY_PLUGIN_PATH)


def get_platform_tag(system_name=None):
    """Gets the platform tag used by the package environment files.

    Args:
        system_name (str, optional): Result of platform.system(). Uses the current system when not provided.

    Returns:
        str: "win64" or "linux".
    """
    system_name = system_name or platform.system()
    return "win64" if system_name.lower().startswith("win") else "linux"


def find_package_root(path):
    """Finds the package root from a path inside (or at the top of) an extracted package.

    Users often pick a sub-folder ("plugin", "lib") or the folder that contains the extracted folder. Both are
    accepted: the function walks up the given path and also checks its direct children.

    Args:
        path (str): Any path the user picked.

    Returns:
        str or None: Package root folder (contains "plugin/plugin_info.json"), or None when not found.
    """
    if not path:
        return None
    candidate = os.path.abspath(os.path.normpath(path))
    if os.path.isfile(candidate):
        candidate = os.path.dirname(candidate)
    walked_path = candidate
    for _ in range(4):
        if os.path.isfile(os.path.join(walked_path, constants.PACKAGE_INFO_FILE)):
            return walked_path
        parent_path = os.path.dirname(walked_path)
        if parent_path == walked_path:
            break
        walked_path = parent_path
    if os.path.isdir(candidate):
        for child_name in sorted(os.listdir(candidate)):
            child_path = os.path.join(candidate, child_name)
            if os.path.isfile(os.path.join(child_path, constants.PACKAGE_INFO_FILE)):
                return child_path
    return None


def read_package_info(package_root):
    """Reads the package description file ("plugin/plugin_info.json").

    Args:
        package_root (str): Package root folder.

    Returns:
        dict: Package description. Empty when the file is missing or unreadable.
    """
    info_path = os.path.join(package_root or "", constants.PACKAGE_INFO_FILE)
    if not os.path.isfile(info_path):
        return {}
    try:
        with open(info_path, "r", encoding="utf-8") as info_file:
            return json.load(info_file)
    except (OSError, ValueError) as error:
        logger.debug(f'Unable to read package info "{info_path}": {error}')
        return {}


def get_supported_versions(package_info, prefix):
    """Gets supported versions with a given prefix from the package description.

    Args:
        package_info (dict): Package description (see read_package_info).
        prefix (str): Entry prefix. e.g. "maya-" or "python-".

    Returns:
        list: Version strings without the prefix. e.g. ["2024", "2025"].
    """
    supported = package_info.get("Supported") or []
    return [entry[len(prefix):] for entry in supported if isinstance(entry, str) and entry.startswith(prefix)]


def get_package_version(package_info, package_name):
    """Gets the version of a bundled package (e.g. "riglogic4_maya").

    Args:
        package_info (dict): Package description (see read_package_info).
        package_name (str): Bundled package name.

    Returns:
        str or None: Version string, or None when the package is not listed.
    """
    for entry in package_info.get("Packages") or []:
        if isinstance(entry, str) and entry.startswith(f"{package_name}-"):
            return entry.split("-", 1)[1]
    return None


def get_env_file_path(package_root, maya_version, platform_tag=None):
    """Gets the environment file for a Maya version.

    Args:
        package_root (str): Package root folder.
        maya_version (str): Maya version. e.g. "2025".
        platform_tag (str, optional): "win64" or "linux". Uses the current platform when not provided.

    Returns:
        str: Path to the environment file (may not exist).
    """
    platform_tag = platform_tag or get_platform_tag()
    return os.path.join(package_root, constants.PACKAGE_ENV_DIR, f"{platform_tag}-{maya_version}.json")


def read_env_paths(package_root, maya_version, platform_tag=None):
    """Reads the environment entries for a Maya version as absolute paths.

    Args:
        package_root (str): Package root folder.
        maya_version (str): Maya version. e.g. "2025".
        platform_tag (str, optional): "win64" or "linux". Uses the current platform when not provided.

    Returns:
        dict: Variable name to a list of absolute paths. Empty when the environment file is missing.
    """
    env_file_path = get_env_file_path(package_root, maya_version, platform_tag)
    if not os.path.isfile(env_file_path):
        return {}
    try:
        with open(env_file_path, "r", encoding="utf-8") as env_file:
            env_data = json.load(env_file)
    except (OSError, ValueError) as error:
        logger.debug(f'Unable to read environment file "{env_file_path}": {error}')
        return {}
    lib_dir = os.path.join(package_root, constants.PACKAGE_LIB_DIR)
    env_paths = {}
    for variable_name, relative_paths in env_data.items():
        if isinstance(relative_paths, str):
            relative_paths = [relative_paths]
        env_paths[variable_name] = [
            os.path.normpath(os.path.join(lib_dir, relative_path)) for relative_path in relative_paths or []
        ]
    return env_paths


def make_check(key, label, status, detail=""):
    """Creates one check result.

    Args:
        key (str): Stable identifier.
        label (str): Short user-facing label.
        status (str): One of the STATUS_* constants.
        detail (str, optional): Explanation shown in tooltips and logs.

    Returns:
        dict: Check result with "key", "label", "status" and "detail".
    """
    return {"key": key, "label": label, "status": status, "detail": detail}


def find_file_in_paths(file_name, search_paths):
    """Finds a file inside a list of folders.

    Args:
        file_name (str): File name. e.g. "embeddedRL4.mll".
        search_paths (list): Folders to search.

    Returns:
        str or None: First matching file path, or None.
    """
    for search_path in search_paths or []:
        file_path = os.path.join(search_path, file_name)
        if os.path.isfile(file_path):
            return file_path
    return None


def get_plugin_file_name(plugin_name, platform_tag=None):
    """Gets the file name of a Maya plugin binary.

    Args:
        plugin_name (str): Plugin name without extension. e.g. "embeddedRL4".
        platform_tag (str, optional): "win64" or "linux". Uses the current platform when not provided.

    Returns:
        str: File name. e.g. "embeddedRL4.mll".
    """
    platform_tag = platform_tag or get_platform_tag()
    return f"{plugin_name}.mll" if platform_tag == "win64" else f"{plugin_name}.so"


def get_missing_env_paths(env_paths):
    """Splits the missing environment folders into required and optional ones.

    Epic's environment files list some executable ("bin") folders on PATH that are not part of the download.
    Those are harmless. Missing Python, library or plug-in folders mean the download is incomplete.

    Args:
        env_paths (dict): Absolute environment paths (see read_env_paths).

    Returns:
        tuple: (list, list) Missing required paths and missing optional paths.
    """
    missing_required = []
    missing_optional = []
    for variable_name, paths in env_paths.items():
        for path in paths:
            if os.path.exists(path):
                continue
            is_optional = variable_name == constants.ENV_KEY_PATH and os.path.basename(path).lower() == "bin"
            (missing_optional if is_optional else missing_required).append(path)
    return missing_required, missing_optional


def check_package(package_root, maya_version, python_version, platform_tag=None):
    """Checks that a package folder can be used by this Maya and Python version.

    File checks only: nothing is loaded. See session_env for the runtime checks.

    Args:
        package_root (str): Package root folder (or any path inside it).
        maya_version (str): Maya version. e.g. "2025".
        python_version (str): Python version. e.g. "3.11".
        platform_tag (str, optional): "win64" or "linux". Uses the current platform when not provided.

    Returns:
        list: Check results (see make_check).
    """
    checks = []
    resolved_root = find_package_root(package_root)
    if not resolved_root:
        detail = (
            "No MetaHuman for Maya package was found at this path. Download it from Fab, extract the zip and "
            "pick the extracted folder (the one that contains the 'plugin', 'lib' and 'env' folders)."
        )
        if package_root and str(package_root).lower().endswith(".zip"):
            detail = "This is a zip file. Extract it first, then pick the extracted folder."
        checks.append(make_check("package", "MetaHuman for Maya package", constants.STATUS_ERROR, detail))
        return checks
    package_info = read_package_info(resolved_root)
    package_version = package_info.get("Version", "unknown")
    checks.append(
        make_check(
            "package",
            "MetaHuman for Maya package",
            constants.STATUS_OK,
            f"Version {package_version} found at: {resolved_root}",
        )
    )
    supported_maya = get_supported_versions(package_info, "maya-")
    maya_status = constants.STATUS_OK if str(maya_version) in supported_maya else constants.STATUS_ERROR
    maya_detail = f"Package supports Maya {', '.join(supported_maya) or 'unknown'}. This is Maya {maya_version}."
    if maya_status == constants.STATUS_ERROR:
        maya_detail += " Download a package version that supports this Maya, or use a supported Maya."
    checks.append(make_check("maya_version", f"Maya {maya_version} support", maya_status, maya_detail))
    supported_python = [".".join(version.split(".")[:2]) for version in get_supported_versions(package_info, "python-")]
    python_status = constants.STATUS_OK if str(python_version) in supported_python else constants.STATUS_ERROR
    checks.append(
        make_check(
            "python_version",
            f"Python {python_version} support",
            python_status,
            f"Package ships Python bindings for {', '.join(supported_python) or 'unknown'}. "
            f"Maya is running Python {python_version}.",
        )
    )
    env_file_path = get_env_file_path(resolved_root, maya_version, platform_tag)
    env_paths = read_env_paths(resolved_root, maya_version, platform_tag)
    if not env_paths:
        checks.append(
            make_check(
                "env_file",
                "Environment file",
                constants.STATUS_ERROR,
                f"Missing or unreadable: {env_file_path}. The package does not describe this Maya version.",
            )
        )
        return checks
    missing_required, missing_optional = get_missing_env_paths(env_paths)
    env_status = constants.STATUS_WARNING if missing_required else constants.STATUS_OK
    env_detail = f"Read: {env_file_path}"
    if missing_required:
        env_detail += (
            f"\nMissing Python or plug-in folders ({len(missing_required)}). The download may be incomplete:\n"
            + "\n".join(missing_required[:3])
        )
    if missing_optional:
        env_detail += (
            f"\n{len(missing_optional)} executable folder(s) listed by Epic's file don't exist in the download."
            "\nThis is harmless: those folders only hold optional command-line tools."
        )
    checks.append(make_check("env_file", "Environment file", env_status, env_detail))
    plugin_paths = env_paths.get(constants.ENV_KEY_PLUGIN_PATH, [])
    for plugin_name, package_name in constants.REQUIRED_PLUGINS.items():
        plugin_file = find_file_in_paths(get_plugin_file_name(plugin_name, platform_tag), plugin_paths)
        expected_version = get_package_version(package_info, package_name) or "unknown"
        if plugin_file:
            checks.append(
                make_check(
                    f"plugin_file_{plugin_name}",
                    f"{plugin_name} plugin file",
                    constants.STATUS_OK,
                    f"Version {expected_version}: {plugin_file}",
                )
            )
        else:
            checks.append(
                make_check(
                    f"plugin_file_{plugin_name}",
                    f"{plugin_name} plugin file",
                    constants.STATUS_WARNING,
                    f"Not found for Maya {maya_version} inside the package (it may have been moved or deleted). "
                    "Maya can still load a copy from another plug-in folder; the plugin row below shows if it did.",
                )
            )
    return checks


def has_errors(checks):
    """Checks if any check result is an error.

    Args:
        checks (list): Check results (see make_check).

    Returns:
        bool: True when at least one check failed.
    """
    return any(check.get("status") == constants.STATUS_ERROR for check in checks or [])


ENV_DESCRIPTIONS = {
    constants.ENV_KEY_PATH: (
        "Native libraries (DLLs)",
        "Folders searched for the compiled libraries that the DNA Python bindings need.",
    ),
    constants.ENV_KEY_PYTHONPATH: (
        "Python libraries",
        "Importable libraries: dna (reads DNA files), dnacalib2 (edits DNA files), mh_character_assembler (Epic's "
        "Character Assembler, used to build rigs) and Epic's editors and helpers.",
    ),
    constants.ENV_KEY_PLUGIN_PATH: (
        "Plug-in folders",
        "Plug-ins become available in the Plug-in Manager. Nothing is loaded automatically: gt-tools only loads "
        "embeddedRL4 (RigLogic) when a MetaHuman rig needs it.",
    ),
    "ML_MODEL_ROOT": ("Machine-learning model", "Data used by Epic's own tools. Not used by gt-tools."),
    "LOD_GENERATION_ROOT": ("LOD generation data", "Data used by Epic's own tools. Not used by gt-tools."),
}
PLUGIN_FOLDER_DESCRIPTIONS = {
    "riglogic4_maya": "embeddedRL4: RigLogic. Evaluates MetaHuman face and body rigs. Used by gt-tools.",
    "DNACalibMayaPlugin": "DNA calibration commands. Used by Epic's tools.",
    "MayaUERBFPlugin": "Unreal-style RBF solver node. Used by Epic's tools.",
    "PreviewRigLogic": "Older RigLogic preview node. Used by Epic's tools.",
    "cbsnode_maya": "Corrective blend shape node. Used by Epic's tools.",
    "SwingTwistEvaluatorPlugin": "Swing and twist evaluator node. Used by Epic's tools.",
    "plugin": "MetaHumanForMaya.py: Epic's MetaHuman menu. Load it in the Plug-in Manager to use Epic's tools.",
}


def get_library_label(path, package_root):
    """Builds a short label for a package library folder.

    Args:
        path (str): Absolute folder path.
        package_root (str): Package root folder.

    Returns:
        str: Label such as "DNA 10.1.6" or "plugin".
    """
    try:
        relative_path = os.path.relpath(path, package_root).replace("\\", "/")
    except ValueError:
        return path
    parts = relative_path.split("/")
    if parts and parts[0] == constants.PACKAGE_LIB_DIR:
        parts = parts[1:]
    if len(parts) >= 2:
        return f"{parts[0]} {parts[1]}"
    return parts[0] if parts else relative_path


def describe_env_paths(package_root, env_paths):
    """Describes, in plain words, what loading the package adds to Maya.

    Args:
        package_root (str): Package root folder.
        env_paths (dict): Absolute environment paths (see read_env_paths).

    Returns:
        list: Sections as dicts with "variable", "title", "description" and "entries" (list of (label, detail)).
    """
    sections = []
    plugin_paths = list(env_paths.get(constants.ENV_KEY_PLUGIN_PATH, []))
    plugin_paths.insert(0, os.path.join(package_root, "plugin"))
    for variable_name, paths in env_paths.items():
        if variable_name == constants.ENV_KEY_PLUGIN_PATH:
            paths = plugin_paths
        title, description = ENV_DESCRIPTIONS.get(variable_name, (variable_name, ""))
        entries = []
        for path in paths:
            label = get_library_label(path, package_root)
            detail = PLUGIN_FOLDER_DESCRIPTIONS.get(label.split(" ")[0], "") if variable_name == \
                constants.ENV_KEY_PLUGIN_PATH else ""
            if not os.path.exists(path):
                detail = (detail + " " if detail else "") + "(missing in the download, skipped)"
            entries.append((label, detail))
        sections.append({"variable": variable_name, "title": title, "description": description, "entries": entries})
    return sections


def build_env_description_text(package_root, env_paths):
    """Builds a readable text that lists what loading the package adds to Maya.

    Args:
        package_root (str): Package root folder.
        env_paths (dict): Absolute environment paths (see read_env_paths).

    Returns:
        str: Multi-line text.
    """
    lines = [f"Package: {package_root}", ""]
    for section in describe_env_paths(package_root, env_paths):
        lines.append(f"{section['title']} ({section['variable']}, {len(section['entries'])} folders)")
        if section["description"]:
            lines.append(f"  {section['description']}")
        for label, detail in section["entries"]:
            lines.append(f"    - {label}" + (f": {detail}" if detail else ""))
        lines.append("")
    return "\n".join(lines).rstrip()
