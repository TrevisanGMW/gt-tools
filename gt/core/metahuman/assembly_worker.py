"""
MetaHuman Assembly Worker - Runs inside a separate mayapy process.

Epic's assembler opens a new scene and writes files next to the DNA, so it never runs inside the user's
session. This script receives a JSON request file and assembles each requested part (face and/or body) with
Epic's assembler in its own scene, removes what the rig doesn't need and saves the result.

Usage:
    mayapy assembly_worker.py <request_json_path>

Request keys:
    gt_root (str): Folder that contains the "gt" package.
    package_dir (str): MetaHuman for Maya package root (optional when Maya already has the plugins).
    head_dna (str), body_dna (str), maps_dir (str), masks_dir (str): Assembler inputs.
    parts (dict): Part name ("face" or "body") to the scene it is saved to.
    skeleton_file (str): Optional JSON file that receives the main joint world positions per part.
    keep_lods (bool): Keep LOD1 and lower meshes.
    import_textures (bool): Import Epic's shaders and textures.
    standard_wrinkle_maps (bool): Rebuild the shaders with standard nodes (wrinkle and animated color maps).

The last stdout line starting with RESULT_PREFIX holds a JSON result.
"""

import json
import sys
import os

RESULT_PREFIX = "GT_ASSEMBLY_RESULT:"
STEP_PREFIX = "GT_ASSEMBLY_STEP:"


def print_step(message):
    """Prints a progress step and flushes it so the parent process sees it immediately.

    Args:
        message (str): Step message.
    """
    print(f"{STEP_PREFIX}{message}", flush=True)


def print_result(result):
    """Prints the final result line.

    Args:
        result (dict): JSON-compatible result.
    """
    print(f"{RESULT_PREFIX}{json.dumps(result)}", flush=True)


def configure_output():
    """Configures UTF-8 output so non-ASCII log text never breaks the worker."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def remove_lower_lods(cmds, mesh_prefix):
    """Deletes LOD1 and lower meshes and their display layers.

    Args:
        cmds (module): maya.cmds.
        mesh_prefix (str): "head" or "body".

    Returns:
        int: Number of deleted groups.
    """
    deleted_count = 0
    for lod_index in range(1, 8):
        for node_name in (f"{mesh_prefix}_lod{lod_index}_grp", f"{mesh_prefix}_lod{lod_index}_layer"):
            if cmds.objExists(node_name):
                cmds.delete(node_name)
                deleted_count += 1
    return deleted_count


def clean_assembled_scene(cmds, keep_lods, mesh_prefix):
    """Removes nodes the rig doesn't need (lights and lower LODs).

    Args:
        cmds (module): maya.cmds.
        keep_lods (bool): Keep LOD1 and lower meshes.
        mesh_prefix (str): "head" or "body".

    Returns:
        dict: Clean-up counts.
    """
    removed_lods = 0 if keep_lods else remove_lower_lods(cmds, mesh_prefix)
    for node_name in ("Lights",):
        if cmds.objExists(node_name):
            cmds.delete(node_name)
    return {"removed_lod_groups": removed_lods}


def summarize_scene(cmds, constants, part):
    """Collects counts used by the package report.

    Args:
        cmds (module): maya.cmds.
        constants (module): metahuman_constants.
        part (str): "face" or "body".

    Returns:
        dict: Scene summary.
    """
    blend_shape_targets = 0
    for blend_shape in cmds.ls(type="blendShape") or []:
        blend_shape_targets += len(cmds.listAttr(f"{blend_shape}.weight", multi=True) or [])
    mesh_names = constants.FACE_LOD0_MESHES if part == constants.PART_FACE else constants.BODY_LOD0_MESHES
    controls = cmds.ls("CTRL_*", type="transform") or []
    return {
        "joint_count": len(cmds.ls(type="joint") or []),
        "blend_shape_targets": blend_shape_targets,
        "meshes": [name for name in mesh_names if cmds.objExists(name)],
        "control_count": len(controls),
        "rig_logic_nodes": cmds.ls(type=constants.RIG_LOGIC_NODE_TYPE) or [],
    }


def get_joint_positions(cmds):
    """Gets the world position of every joint, keyed by name without namespace.

    Args:
        cmds (module): maya.cmds.

    Returns:
        dict: Joint name to [x, y, z] rounded to 0.001 cm.
    """
    positions = {}
    for joint in cmds.ls(type="joint") or []:
        short_name = joint.split("|")[-1].split(":")[-1]
        position = cmds.xform(joint, query=True, worldSpace=True, translation=True)
        positions[short_name] = [round(value, 3) for value in position]
    return positions


def write_joint_positions(file_path, part, positions):
    """Stores one part's joint positions in the skeleton file (other parts are kept).

    Args:
        file_path (str): JSON file path.
        part (str): "face" or "body".
        positions (dict): Joint name to [x, y, z].
    """
    data = {}
    if os.path.isfile(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as skeleton_file:
                data = json.load(skeleton_file)
        except (OSError, ValueError):
            data = {}
    data[part] = positions
    with open(file_path, "w", encoding="utf-8") as skeleton_file:
        json.dump(data, skeleton_file, indent=1)


def remove_assembler_side_files(dna_dir):
    """Deletes the scene and workspace files Epic's assembler writes next to the DNA.

    Only called for DNA files inside a character package (never for the user's original export).

    Args:
        dna_dir (str): Folder that contains the assembled DNA.
    """
    for file_name in ("scene.mb", "workspace.mel"):
        file_path = os.path.join(dna_dir, file_name)
        if os.path.isfile(file_path):
            os.remove(file_path)


def build_standard_shaders(cmds, part):
    """Rebuilds Epic's DX11 shaders with standard nodes (see wrinkle_maps). Failures only skip this step.

    Args:
        cmds (module): maya.cmds.
        part (str): "face" or "body".

    Returns:
        dict: Summary with "converted" (shader count), "wrinkle_maps" (animated maps used), "arnold" and "error".
    """
    from gt.core.metahuman import wrinkle_maps

    print_step(f"Rebuilding the {part} shaders with standard nodes")
    try:
        result = wrinkle_maps.build_standard_shaders(cmds)
    except Exception as error:
        return {"converted": 0, "wrinkle_maps": 0, "arnold": False, "error": str(error)}
    animated_maps = sum(shader["color_maps"] + shader["normal_maps"] for shader in result["shaders"])
    return {"converted": len(result["shaders"]), "wrinkle_maps": animated_maps, "arnold": result["arnold"],
            "error": ""}


def assemble_part(cmds, constants, request, part, output_scene):
    """Assembles one part in a new scene and saves it.

    Args:
        cmds (module): maya.cmds.
        constants (module): metahuman_constants.
        request (dict): Request (see module docstring).
        part (str): "face" or "body".
        output_scene (str): Scene to save.

    Returns:
        dict: Part summary.
    """
    from mh_character_assembler.importer import CharacterImporter

    is_face = part == constants.PART_FACE
    cmds.file(new=True, force=True)
    print_step(f"Assembling {part} (Epic's Character Assembler)")
    message = {
        "headDnaPath": request["head_dna"],
        "bodyDnaPath": request["body_dna"],
        "mapsDirPath": request["maps_dir"],
        "masksDirPath": request.get("masks_dir") or request["maps_dir"],
    }
    options = {
        "import_head": is_face,
        "import_body": not is_face,
        "import_textures": bool(request.get("import_textures")),
        "combine_skeletons": False,
        "scene_orientation": "Y-up",
    }
    CharacterImporter().execute(message, options)
    print_step(f"Cleaning up the {part} scene")
    cleanup = clean_assembled_scene(cmds, bool(request.get("keep_lods")), "head" if is_face else "body")
    summary = summarize_scene(cmds, constants, part)
    summary.update(cleanup)
    if request.get("standard_wrinkle_maps"):
        summary["standard_shaders"] = build_standard_shaders(cmds, part)
    summary["rig_logic_version"] = cmds.pluginInfo(constants.RIG_LOGIC_PLUGIN, query=True, version=True)
    if request.get("skeleton_file"):
        write_joint_positions(request["skeleton_file"], part, get_joint_positions(cmds))
    print_step(f"Saving {part} rig scene")
    os.makedirs(os.path.dirname(output_scene), exist_ok=True)
    cmds.file(rename=output_scene)
    cmds.file(save=True, type="mayaBinary", force=True)
    summary["output_scene"] = output_scene
    return summary


def run(request):
    """Assembles every requested part and saves one scene per part.

    Args:
        request (dict): Request (see module docstring).

    Returns:
        dict: Result with "success" and either "parts" (part name to summary) or "error".
    """
    sys.path.insert(0, request["gt_root"])
    from gt.core.metahuman import metahuman_constants as constants
    from gt.core.metahuman import session_env

    print_step("Loading MetaHuman for Maya package")
    if request.get("package_dir"):
        session_env.apply_package_to_session(request["package_dir"], request.get("maya_version"))
    print_step("Starting Maya (standalone)")
    import maya.standalone

    maya.standalone.initialize(name="python")
    try:
        import maya.cmds as cmds

        cmds.loadPlugin(constants.RIG_LOGIC_PLUGIN, quiet=True)
        part_summaries = {}
        for part, output_scene in (request.get("parts") or {}).items():
            part_summaries[part] = assemble_part(cmds, constants, request, part, output_scene)
        if request.get("remove_side_files"):
            remove_assembler_side_files(os.path.dirname(request["head_dna"]))
            remove_assembler_side_files(os.path.dirname(request["body_dna"]))
        return {"success": True, "parts": part_summaries}
    finally:
        try:
            maya.standalone.uninitialize()
        except Exception:
            pass


def main():
    """Entry point: reads the request file, runs the assembly and prints the result."""
    configure_output()
    if len(sys.argv) < 2:
        print_result({"success": False, "error": "Missing request file argument."})
        return 1
    try:
        with open(sys.argv[1], "r", encoding="utf-8") as request_file:
            request = json.load(request_file)
        result = run(request)
    except Exception as error:
        import traceback

        traceback.print_exc()
        result = {"success": False, "error": f"{type(error).__name__}: {error}"}
    print_result(result)
    return 0 if result.get("success") else 1


if __name__ == "__main__":
    sys.exit(main())
