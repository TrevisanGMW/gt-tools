"""
MetaHuman Export Folder - Reads a MetaHuman Creator "DCC Export" folder.

In Unreal Engine (5.6+), MetaHuman Creator's Export tab has a "DCC Export" option. It writes a folder (or a zip)
with "head.dna", "body.dna", texture maps and an "ExportManifest.json" file. That folder is the input of the
MetaHuman workflow in gt-tools.

Pure Python: importable and testable outside Maya.
"""

from gt.core.metahuman import metahuman_constants as constants
import logging
import json
import re
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def find_export_root(path):
    """Finds the export folder from a user-picked path.

    Accepts the export folder itself, a file inside it, or a parent folder that holds exactly one export.

    Args:
        path (str): Any path the user picked.

    Returns:
        str or None: Folder containing "ExportManifest.json" or "head.dna", or None when not found.
    """
    if not path:
        return None
    candidate = os.path.abspath(os.path.normpath(path))
    if os.path.isfile(candidate):
        candidate = os.path.dirname(candidate)
    if not os.path.isdir(candidate):
        return None
    if _is_export_dir(candidate):
        return candidate
    child_exports = []
    for child_name in sorted(os.listdir(candidate)):
        child_path = os.path.join(candidate, child_name)
        if os.path.isdir(child_path) and _is_export_dir(child_path):
            child_exports.append(child_path)
    if len(child_exports) == 1:
        return child_exports[0]
    return None


def _is_export_dir(folder_path):
    """Checks if a folder looks like a DCC Export folder.

    Args:
        folder_path (str): Folder to check.

    Returns:
        bool: True when it has a manifest or a head DNA file.
    """
    return os.path.isfile(os.path.join(folder_path, constants.EXPORT_MANIFEST_FILE)) or os.path.isfile(
        os.path.join(folder_path, constants.EXPORT_HEAD_DNA)
    )


def read_manifest(export_root):
    """Reads the export manifest.

    Args:
        export_root (str): Export folder.

    Returns:
        dict: Manifest content. Empty when missing or unreadable.
    """
    manifest_path = os.path.join(export_root or "", constants.EXPORT_MANIFEST_FILE)
    if not os.path.isfile(manifest_path):
        return {}
    try:
        with open(manifest_path, "r", encoding="utf-8-sig") as manifest_file:
            return json.load(manifest_file)
    except (OSError, ValueError) as error:
        logger.debug(f'Unable to read export manifest "{manifest_path}": {error}')
        return {}


def parse_engine_version(raw_version):
    """Extracts a short Unreal Engine version from the manifest value.

    Args:
        raw_version (str): Manifest value. e.g. "5.8.4-58902052+++UE5+Release-5.8".

    Returns:
        str: Short version such as "5.8.4", or an empty string.
    """
    match = re.match(r"\s*(\d+\.\d+(?:\.\d+)?)", raw_version or "")
    return match.group(1) if match else ""


def read_export_info(path):
    """Reads everything the workflow needs from an export folder and lists any issue.

    Args:
        path (str): Export folder (or any path accepted by find_export_root).

    Returns:
        dict: Export description with keys:
            "root" (str or None), "name" (str), "engine_version" (str), "exported_at" (str),
            "head_dna" (str), "body_dna" (str), "maps_dir" (str), "masks_dir" (str), "thumbnail" (str),
            "issues" (list of str). Paths are absolute; missing optional files are empty strings.
    """
    export_root = find_export_root(path)
    info = {
        "root": export_root,
        "name": "",
        "engine_version": "",
        "exported_at": "",
        "head_dna": "",
        "body_dna": "",
        "maps_dir": "",
        "masks_dir": "",
        "thumbnail": "",
        "issues": [],
    }
    if not export_root:
        if path and str(path).lower().endswith(".zip"):
            info["issues"].append("This is a zip file. Extract it first, then pick the extracted folder.")
        else:
            info["issues"].append(
                "No DCC Export found. Pick the folder written by MetaHuman Creator's Export > DCC Export "
                "(it contains head.dna and ExportManifest.json)."
            )
        return info
    manifest = read_manifest(export_root)
    dna_files = manifest.get("dna") or {}
    folders = manifest.get("folders") or {}
    info["name"] = manifest.get("metaHumanName") or os.path.basename(export_root)
    info["engine_version"] = parse_engine_version(manifest.get("exportEngineVersion", ""))
    info["exported_at"] = manifest.get("exportedAt", "")
    info["head_dna"] = _existing_path(export_root, dna_files.get("head") or constants.EXPORT_HEAD_DNA)
    info["body_dna"] = _existing_path(export_root, dna_files.get("body") or constants.EXPORT_BODY_DNA)
    info["maps_dir"] = _existing_path(export_root, folders.get("maps") or constants.EXPORT_MAPS_DIR)
    info["masks_dir"] = _existing_path(export_root, folders.get("masks") or constants.EXPORT_MASKS_DIR)
    info["thumbnail"] = _existing_path(export_root, manifest.get("thumbnail") or "")
    if not manifest:
        info["issues"].append(
            "ExportManifest.json is missing. The folder may come from an older export; the name and engine "
            "version can't be detected."
        )
    if not info["head_dna"]:
        info["issues"].append("head.dna is missing. The face can't be built without it.")
    if not info["body_dna"]:
        info["issues"].append("body.dna is missing. Epic's assembler needs it even when only the head is used.")
    if not info["maps_dir"]:
        info["issues"].append("The Maps folder is missing. Epic's assembler needs it even without textures.")
    return info


def _existing_path(root, relative_path):
    """Joins a relative path to a root and returns it only when it exists.

    Args:
        root (str): Root folder.
        relative_path (str): Relative path.

    Returns:
        str: Absolute path, or an empty string when missing.
    """
    if not relative_path:
        return ""
    full_path = os.path.normpath(os.path.join(root, relative_path))
    return full_path if os.path.exists(full_path) else ""


def get_blocking_issues(export_info):
    """Gets the issues that prevent building a face package.

    Args:
        export_info (dict): Result of read_export_info.

    Returns:
        list: Blocking issue messages (empty when the export can be used).
    """
    if not export_info.get("root"):
        return list(export_info.get("issues") or [])
    blocking = []
    for key, message in (
        ("head_dna", "head.dna is missing."),
        ("body_dna", "body.dna is missing."),
        ("maps_dir", "The Maps folder is missing."),
    ):
        if not export_info.get(key):
            blocking.append(message)
    return blocking
