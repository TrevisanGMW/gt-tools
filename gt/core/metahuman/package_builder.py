"""
MetaHuman Package Builder - Prepares and finalizes character package builds.

Steps:
    1. prepare_package_build(): copies the export's DNA files into the package and returns an assembly request.
    2. Run the request with assembly.AssemblyProcess (separate mayapy process).
    3. finalize_package_build(): records the result and the kept/changed/lost report in the manifest.

Pure Python: importable outside Maya.
"""

from gt.core.metahuman import metahuman_constants as constants
from gt.core.metahuman import character_package
from gt.core.metahuman import capability_report
from gt.core.metahuman import assembly
import logging
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

PART_SCENE_KEYS = {constants.PART_FACE: "face_scene", constants.PART_BODY: "body_scene"}


def get_part_scenes(package_dir, manifest, parts):
    """Gets the scene each requested part is saved to.

    Args:
        package_dir (str): Package folder.
        manifest (dict): Package manifest.
        parts (list): Part names. e.g. ["face", "body"].

    Returns:
        dict: Part name to scene path.
    """
    return {
        part: character_package.get_file_path(package_dir, manifest, PART_SCENE_KEYS[part])
        for part in parts
        if part in PART_SCENE_KEYS
    }


def prepare_package_build(export_info, package_dir, parts, package_root="", maya_version="", dna_db_name="",
                          keep_lods=False, import_textures=False, standard_wrinkle_maps=False):
    """Copies the export sources into a package folder and builds the assembly request.

    An existing package keeps its fit data and the parts that are not rebuilt.

    Args:
        export_info (dict): Result of export_folder.read_export_info.
        package_dir (str): Package folder (created when missing).
        parts (list): Parts to build. e.g. ["face", "body"].
        package_root (str, optional): MetaHuman for Maya package root.
        maya_version (str, optional): Maya version. e.g. "2025".
        dna_db_name (str, optional): DNA database name read from the head DNA. e.g. "MH.6".
        keep_lods (bool, optional): Keep LOD1 and lower meshes.
        import_textures (bool, optional): Import Epic's shaders and textures.
        standard_wrinkle_maps (bool, optional): Also rebuild the shaders with standard nodes (needs textures).

    Returns:
        tuple: (dict, dict) Manifest and assembly request.

    Raises:
        ValueError: When no part is requested.
    """
    if not parts:
        raise ValueError("Pick at least one part to build (Face or Body).")
    os.makedirs(package_dir, exist_ok=True)
    character_package.copy_export_sources(export_info, package_dir)
    previous_manifest = character_package.read_manifest(package_dir)
    manifest = character_package.create_manifest(
        name=export_info.get("name", ""),
        source_export=export_info.get("root", ""),
        engine_version=export_info.get("engine_version", ""),
        dna_db_name=dna_db_name,
    )
    kept_parts = {
        part: summary for part, summary in (previous_manifest.get("parts") or {}).items() if part not in parts
    }
    manifest["parts"] = kept_parts
    manifest["options"] = {
        "keep_lods": bool(keep_lods),
        "textures": bool(import_textures),
        "standard_wrinkles": bool(import_textures and standard_wrinkle_maps),
    }
    maps_dir = export_info.get("maps_dir") or _get_empty_maps_dir(package_dir)
    request = assembly.build_request(
        head_dna=character_package.get_file_path(package_dir, manifest, "head_dna"),
        body_dna=character_package.get_file_path(package_dir, manifest, "body_dna"),
        maps_dir=maps_dir,
        parts=get_part_scenes(package_dir, manifest, parts),
        masks_dir=export_info.get("masks_dir", ""),
        skeleton_file=character_package.get_file_path(package_dir, manifest, "skeleton_positions"),
        package_dir=package_root,
        maya_version=maya_version,
        keep_lods=keep_lods,
        import_textures=import_textures,
        standard_wrinkle_maps=standard_wrinkle_maps,
    )
    return manifest, request


def prepare_reassembly(package_dir, manifest, package_root="", maya_version="", parts=(constants.PART_FACE,)):
    """Builds an assembly request that rebuilds rig scenes from the package's current DNA files.

    Used after a fit, when head.dna was replaced by a calibrated DNA.

    Args:
        package_dir (str): Package folder.
        manifest (dict): Package manifest.
        package_root (str, optional): MetaHuman for Maya package root.
        maya_version (str, optional): Maya version.
        parts (tuple, optional): Parts to rebuild.

    Returns:
        dict: Assembly request.
    """
    options = manifest.get("options") or {}
    source_export = manifest.get("source_export", "")
    maps_dir = os.path.join(source_export, constants.EXPORT_MAPS_DIR) if source_export else ""
    if not maps_dir or not os.path.isdir(maps_dir):
        maps_dir = _get_empty_maps_dir(package_dir)
    return assembly.build_request(
        head_dna=character_package.get_file_path(package_dir, manifest, "head_dna"),
        body_dna=character_package.get_file_path(package_dir, manifest, "body_dna"),
        maps_dir=maps_dir,
        parts=get_part_scenes(package_dir, manifest, parts),
        skeleton_file=character_package.get_file_path(package_dir, manifest, "skeleton_positions"),
        package_dir=package_root,
        maya_version=maya_version,
        keep_lods=options.get("keep_lods", False),
        import_textures=options.get("textures", False),
        standard_wrinkle_maps=options.get("standard_wrinkles", False),
    )


def _get_empty_maps_dir(package_dir):
    """Creates an empty maps folder (Epic's assembler requires one even without textures).

    Args:
        package_dir (str): Package folder.

    Returns:
        str: Folder path.
    """
    maps_dir = os.path.join(package_dir, constants.PACKAGE_SOURCE_DIR, "maps_placeholder")
    os.makedirs(maps_dir, exist_ok=True)
    return maps_dir


def finalize_package_build(package_dir, manifest, result):
    """Stores the assembly result and the report in the manifest and writes it.

    Args:
        package_dir (str): Package folder.
        manifest (dict): Manifest from prepare_package_build (or read from the package).
        result (dict): Worker result.

    Returns:
        str: Written manifest path.
    """
    parts = dict(manifest.get("parts") or {})
    for part, summary in (result.get("parts") or {}).items():
        parts[part] = {
            "joint_count": summary.get("joint_count", 0),
            "blend_shape_targets": summary.get("blend_shape_targets", 0),
            "meshes": summary.get("meshes", []),
            "control_count": summary.get("control_count", 0),
            "rig_logic_version": summary.get("rig_logic_version", ""),
        }
    manifest["parts"] = parts
    manifest["report"] = capability_report.build_report(manifest)
    return character_package.write_manifest(package_dir, manifest)
