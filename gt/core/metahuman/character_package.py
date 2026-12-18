"""
MetaHuman Character Package - A folder that holds everything a rig needs to rebuild a MetaHuman character.

Layout (paths inside the manifest are relative to the package folder):
    metahuman_character.json  Manifest: source, versions, parts, face mode, fit results and the report.
    head.dna                  Face DNA evaluated by RigLogic. Fitted (calibrated) after "Fit Face To My Mesh".
    body.dna                  Body DNA evaluated by the body's RigLogic node (twist and corrective joints).
    face_rig.mb               Assembled face rig (only when the face part was built).
    body_rig.mb               Assembled body rig (only when the body part was built).
    skeleton_positions.json   World positions of the main joints, used to align auto rigger guides.
    source/                   Copies of the original export files (head.dna, body.dna, ExportManifest.json).
    fit_data.json             Landmarks and target meshes used by the last face fit.
    guides/                   Cached landmark guide images.

Keeping the package inside the rig project folder makes rigs portable: paths are stored relative to the project.

Pure Python: importable and testable outside Maya.
"""

from gt.core.metahuman import capability_report
from gt.core.metahuman import metahuman_constants as constants
import datetime
import logging
import shutil
import json
import re
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

PART_FILE_KEYS = {
    constants.PART_FACE: ("head_dna", "face_scene"),
    constants.PART_BODY: ("body_dna", "body_scene"),
}
FILE_LABELS = {
    "head_dna": "Face DNA",
    "face_scene": "Face rig scene",
    "body_dna": "Body DNA",
    "body_scene": "Body rig scene",
}


def get_timestamp():
    """Gets the current local time as text.

    Returns:
        str: Time stamp. e.g. "2026-12-15 18:22:49".
    """
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def sanitize_package_name(name):
    """Converts a character name into a safe folder name.

    Args:
        name (str): Character name.

    Returns:
        str: Lower snake case folder name. "metahuman_character" when the name is empty.
    """
    snake_name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name or "")
    snake_name = re.sub(r"[^A-Za-z0-9]+", "_", snake_name).strip("_").lower()
    return snake_name or "metahuman_character"


def suggest_package_dir(base_dir, character_name):
    """Suggests a package folder for a character.

    Args:
        base_dir (str): Folder that receives packages. Usually the rig project folder.
        character_name (str): Character name.

    Returns:
        str: Suggested folder. e.g. "<base_dir>/metahuman/new_meta_human_character".
    """
    return os.path.normpath(
        os.path.join(base_dir, constants.PACKAGE_DEFAULT_PARENT, sanitize_package_name(character_name))
    )


def create_manifest(name, source_export, engine_version="", dna_db_name="", mode=constants.MODE_METAHUMAN_MESH):
    """Creates a new manifest dictionary.

    Args:
        name (str): Character name.
        source_export (str): Original export folder.
        engine_version (str, optional): Unreal Engine version used for the export.
        dna_db_name (str, optional): DNA database name. e.g. "MH.6".
        mode (str, optional): Face mode. MODE_METAHUMAN_MESH or MODE_CUSTOM_MESH.

    Returns:
        dict: Manifest.
    """
    timestamp = get_timestamp()
    source_dir = constants.PACKAGE_SOURCE_DIR
    return {
        "schema_version": constants.PACKAGE_SCHEMA_VERSION,
        "name": name,
        "mode": mode,
        "engine_version": engine_version,
        "dna_db_name": dna_db_name,
        "source_export": os.path.normpath(source_export) if source_export else "",
        "created_at": timestamp,
        "updated_at": timestamp,
        "files": {
            "head_dna": constants.PACKAGE_HEAD_DNA,
            "body_dna": constants.PACKAGE_BODY_DNA,
            "face_scene": constants.PACKAGE_FACE_SCENE,
            "body_scene": constants.PACKAGE_BODY_SCENE,
            "skeleton_positions": constants.PACKAGE_SKELETON_FILE,
            "source_head_dna": f"{source_dir}/{constants.EXPORT_HEAD_DNA}",
            "source_body_dna": f"{source_dir}/{constants.EXPORT_BODY_DNA}",
        },
        "parts": {},
        "options": {"keep_lods": False, "textures": False, "standard_wrinkles": False},
        "fit": None,
        "report": [],
    }


def get_manifest_path(package_dir):
    """Gets the manifest path of a package.

    Args:
        package_dir (str): Package folder.

    Returns:
        str: Manifest file path.
    """
    return os.path.join(package_dir, constants.PACKAGE_FILE)


def read_manifest(package_dir):
    """Reads a package manifest.

    Args:
        package_dir (str): Package folder (or the manifest file itself).

    Returns:
        dict: Manifest. Empty when missing or unreadable.
    """
    if package_dir and os.path.isfile(package_dir):
        package_dir = os.path.dirname(package_dir)
    manifest_path = get_manifest_path(package_dir or "")
    if not os.path.isfile(manifest_path):
        return {}
    try:
        with open(manifest_path, "r", encoding="utf-8") as manifest_file:
            manifest = json.load(manifest_file)
        # Older packages counted grooms as a loss even though DCC Export never supplied them.
        if not isinstance(manifest, dict):
            return {}
        for row in manifest.get("report") or []:
            if not isinstance(row, dict) or row.get("item") != capability_report.GROOMS_ITEM:
                continue
            if row.get("status") == capability_report.STATUS_LOST:
                row.update(status=capability_report.STATUS_NOT_EXPORTED, detail=capability_report.GROOMS_DETAIL)
        return manifest
    except (OSError, ValueError) as error:
        logger.warning(f'Unable to read character package manifest "{manifest_path}": {error}')
        return {}


def write_manifest(package_dir, manifest):
    """Writes a package manifest (updates its "updated_at" value).

    Args:
        package_dir (str): Package folder.
        manifest (dict): Manifest.

    Returns:
        str: Written manifest path.
    """
    os.makedirs(package_dir, exist_ok=True)
    manifest["updated_at"] = get_timestamp()
    manifest_path = get_manifest_path(package_dir)
    with open(manifest_path, "w", encoding="utf-8") as manifest_file:
        json.dump(manifest, manifest_file, indent=4)
    return manifest_path


def resolve_package_dir(path):
    """Resolves a package folder from a folder or manifest path.

    Args:
        path (str): Package folder or manifest file.

    Returns:
        str: Package folder (may not exist).
    """
    if not path:
        return ""
    path = os.path.normpath(path)
    if os.path.basename(path).lower() == constants.PACKAGE_FILE:
        return os.path.dirname(path)
    return path


def get_file_path(package_dir, manifest, file_key):
    """Gets the absolute path of a file listed in the manifest.

    Args:
        package_dir (str): Package folder.
        manifest (dict): Manifest.
        file_key (str): Key inside manifest["files"]. e.g. "head_dna".

    Returns:
        str: Absolute path, or an empty string when not listed.
    """
    relative_path = (manifest.get("files") or {}).get(file_key)
    if not relative_path:
        return ""
    return os.path.normpath(os.path.join(package_dir, relative_path))


def has_part(manifest, part):
    """Checks if a part (face or body) was built into the package.

    Args:
        manifest (dict): Manifest.
        part (str): constants.PART_FACE or constants.PART_BODY.

    Returns:
        bool: True when the part was assembled.
    """
    return bool((manifest.get("parts") or {}).get(part))


def get_package_issues(package_dir, part=constants.PART_FACE):
    """Lists problems that prevent a package part from being built into a rig.

    Args:
        package_dir (str): Package folder.
        part (str, optional): constants.PART_FACE or constants.PART_BODY.

    Returns:
        list: Issue messages. Empty when the part can be used.
    """
    package_dir = resolve_package_dir(package_dir)
    if not package_dir:
        return ["No character package set. Create one with the MetaHuman Manager tool."]
    if not os.path.isdir(package_dir):
        return [f'Character package folder not found: "{package_dir}".']
    manifest = read_manifest(package_dir)
    if not manifest:
        return [f'"{constants.PACKAGE_FILE}" is missing. This folder is not a MetaHuman character package.']
    if not has_part(manifest, part):
        return [f"The package has no {part} rig. Build it with the {part.capitalize()} option on (MetaHuman Manager)."]
    issues = []
    for file_key in PART_FILE_KEYS.get(part, ()):
        file_path = get_file_path(package_dir, manifest, file_key)
        if not file_path or not os.path.isfile(file_path):
            issues.append(f'{FILE_LABELS[file_key]} is missing: "{file_path}". Rebuild the package.')
    return issues


def copy_export_sources(export_info, package_dir, overwrite=True):
    """Copies the export files the package needs (DNA files and manifest) into the package.

    The original export folder is only read, never modified.

    Args:
        export_info (dict): Result of export_folder.read_export_info.
        package_dir (str): Package folder.
        overwrite (bool, optional): If False, existing copies are kept.

    Returns:
        dict: Copied file paths keyed by manifest file key (plus "export_manifest").
    """
    source_dir = os.path.join(package_dir, constants.PACKAGE_SOURCE_DIR)
    os.makedirs(source_dir, exist_ok=True)
    copies = {
        "source_head_dna": (export_info.get("head_dna"), os.path.join(source_dir, constants.EXPORT_HEAD_DNA)),
        "source_body_dna": (export_info.get("body_dna"), os.path.join(source_dir, constants.EXPORT_BODY_DNA)),
        "head_dna": (export_info.get("head_dna"), os.path.join(package_dir, constants.PACKAGE_HEAD_DNA)),
        "body_dna": (export_info.get("body_dna"), os.path.join(package_dir, constants.PACKAGE_BODY_DNA)),
    }
    manifest_source = os.path.join(export_info.get("root", ""), constants.EXPORT_MANIFEST_FILE)
    if os.path.isfile(manifest_source):
        copies["export_manifest"] = (manifest_source, os.path.join(source_dir, constants.EXPORT_MANIFEST_FILE))
    result = {}
    for key, (source_path, target_path) in copies.items():
        if not source_path or not os.path.isfile(source_path):
            continue
        if overwrite or not os.path.isfile(target_path):
            shutil.copy2(source_path, target_path)
        result[key] = target_path
    return result


def build_relative_path(path, base_dir):
    """Converts a path inside base_dir to a relative path with forward slashes.

    Args:
        path (str): Absolute path.
        base_dir (str): Base folder.

    Returns:
        str: Relative path when inside base_dir, otherwise the normalized absolute path.
    """
    if not path:
        return ""
    try:
        relative_path = os.path.relpath(os.path.abspath(path), os.path.abspath(base_dir))
    except ValueError:
        return os.path.normpath(path)
    if relative_path.startswith(".."):
        return os.path.normpath(path)
    return relative_path.replace("\\", "/")


def _read_json(file_path, description):
    """Reads a JSON file inside a package.

    Args:
        file_path (str): File path.
        description (str): Description used in warnings.

    Returns:
        dict: Data. Empty when missing or unreadable.
    """
    if not os.path.isfile(file_path):
        return {}
    try:
        with open(file_path, "r", encoding="utf-8") as json_file:
            return json.load(json_file)
    except (OSError, ValueError) as error:
        logger.warning(f'Unable to read {description} "{file_path}": {error}')
        return {}


def _write_json(file_path, data):
    """Writes a JSON file (creates its folder).

    Args:
        file_path (str): File path.
        data (dict): JSON-compatible data.

    Returns:
        str: Written file path.
    """
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, "w", encoding="utf-8") as json_file:
        json.dump(data, json_file, indent=4)
    return file_path


def read_fit_data(package_dir):
    """Reads the landmark and target data saved by the last fit.

    Args:
        package_dir (str): Package folder.

    Returns:
        dict: Fit data. Empty when the face was never fitted.
    """
    return _read_json(os.path.join(package_dir or "", constants.PACKAGE_FIT_FILE), "fit data")


def write_fit_data(package_dir, fit_data):
    """Writes the landmark and target data used by a fit.

    Args:
        package_dir (str): Package folder.
        fit_data (dict): JSON-compatible fit data.

    Returns:
        str: Written file path.
    """
    return _write_json(os.path.join(package_dir, constants.PACKAGE_FIT_FILE), fit_data)


def read_skeleton_positions(package_dir):
    """Reads the main joint world positions saved by the assembly.

    Args:
        package_dir (str): Package folder.

    Returns:
        dict: Joint name (without namespace) to [x, y, z]. Face joints and body joints are merged.
    """
    data = _read_json(os.path.join(package_dir or "", constants.PACKAGE_SKELETON_FILE), "skeleton positions")
    positions = {}
    for part in constants.PARTS:
        positions.update(data.get(part) or {})
    return positions


def write_skeleton_positions(package_dir, part, positions):
    """Stores the main joint world positions of one part, keeping the other part's positions.

    Args:
        package_dir (str): Package folder.
        part (str): constants.PART_FACE or constants.PART_BODY.
        positions (dict): Joint name to [x, y, z].

    Returns:
        str: Written file path.
    """
    file_path = os.path.join(package_dir, constants.PACKAGE_SKELETON_FILE)
    data = _read_json(file_path, "skeleton positions")
    data[part] = positions
    return _write_json(file_path, data)


def get_guides_dir(package_dir):
    """Gets the folder that caches landmark guide images.

    Args:
        package_dir (str): Package folder.

    Returns:
        str: Folder path (may not exist).
    """
    return os.path.join(package_dir or "", constants.PACKAGE_GUIDES_DIR)
