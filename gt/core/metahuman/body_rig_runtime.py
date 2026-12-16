"""
MetaHuman Body Rig Runtime - Imports the assembled MetaHuman body and drives it from a rig skeleton.

The body keeps Epic's skeleton, skin and RigLogic node (twist, muscle and corrective joints). The rig drives
only the main joints (pelvis, spine, neck, head, arms, legs and fingers) with constraints that keep the current
offset, so the rig and the MetaHuman skeleton can have different joint orientations.

Maya only.
"""

from gt.core.metahuman import metahuman_constants as constants
import maya.cmds as cmds
import logging

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

BODY_GROUP_NAME = "metahumanBody_grp"
BODY_GEOMETRY_GROUP_NAME = "metahumanBody_geo_grp"
CONSTRAINT_SUFFIX = "_metahumanDriver"


def get_body_node(short_name):
    """Gets a node of the imported MetaHuman body skeleton.

    Args:
        short_name (str): Joint name without namespace. e.g. "pelvis".

    Returns:
        str: Node name with namespace. e.g. "MHBody:pelvis".
    """
    return f"{constants.BODY_NAMESPACE}:{short_name}"


def is_body_in_scene():
    """Checks if a MetaHuman body skeleton is already in the scene.

    Returns:
        bool: True when "MHBody:root" exists.
    """
    return cmds.objExists(get_body_node(constants.BODY_ROOT_JOINT))


def import_body_rig(scene_path, dna_path, parent_group=None):
    """Imports the assembled body rig and points its RigLogic node at the package DNA.

    Args:
        scene_path (str): Body rig scene (body_rig.mb).
        dna_path (str): DNA used by the body RigLogic node (the package's body.dna).
        parent_group (str, optional): Group that receives the imported body.

    Returns:
        dict: Imported nodes with keys "root" and "rig_logic_node".

    Raises:
        RuntimeError: When a MetaHuman body already exists in the scene or the scene has no rig group.
    """
    if is_body_in_scene():
        raise RuntimeError(
            f'A MetaHuman body ("{get_body_node(constants.BODY_ROOT_JOINT)}") is already in the scene. Only one '
            "MetaHuman body per scene is supported."
        )
    if not cmds.pluginInfo(constants.RIG_LOGIC_PLUGIN, query=True, loaded=True):
        cmds.loadPlugin(constants.RIG_LOGIC_PLUGIN, quiet=True)
    new_nodes = cmds.file(
        scene_path,
        i=True,
        returnNewNodes=True,
        namespace=":",
        mergeNamespacesOnClash=True,
        preserveReferences=True,
    ) or []
    top_nodes = [node for node in cmds.ls(new_nodes, assemblies=True, long=True) or []
                 if cmds.nodeType(node) == "transform"]
    root = next((node for node in top_nodes if node.split("|")[-1].startswith(constants.ASSEMBLED_ROOT)), None)
    if not root:
        raise RuntimeError(f'The body rig scene has no "{constants.ASSEMBLED_ROOT}" group: "{scene_path}".')
    root = cmds.rename(root, BODY_GROUP_NAME)
    for extra_node in top_nodes:
        if extra_node.split("|")[-1] in ("Lights",) and cmds.objExists(extra_node):
            cmds.delete(extra_node)
    rig_logic_nodes = cmds.ls(new_nodes, type=constants.RIG_LOGIC_NODE_TYPE) or []
    rig_logic_node = rig_logic_nodes[0] if rig_logic_nodes else ""
    if rig_logic_node:
        cmds.setAttr(f"{rig_logic_node}.dnaFilePath", dna_path.replace("\\", "/"), type="string")
    if parent_group and cmds.objExists(parent_group):
        root = cmds.parent(root, parent_group)[0]
    return {"root": cmds.ls(root, long=True)[0], "rig_logic_node": rig_logic_node}


def drive_body_joints(joint_pairs):
    """Constrains MetaHuman body joints to rig joints, keeping their current offset.

    Call it while the rig is at its bind pose (for example after the rig is built).

    Args:
        joint_pairs (list): (MetaHuman joint without namespace, rig joint) pairs in parent-to-child order.

    Returns:
        tuple: (list, list) Driven MetaHuman joints and the pairs that were skipped (missing joints).
    """
    driven = []
    skipped = []
    for body_joint_name, rig_joint in joint_pairs:
        body_joint = get_body_node(body_joint_name)
        if not rig_joint or not cmds.objExists(rig_joint) or not cmds.objExists(body_joint):
            skipped.append((body_joint_name, rig_joint))
            continue
        constraint_name = f"{body_joint_name}{CONSTRAINT_SUFFIX}"
        cmds.parentConstraint(rig_joint, body_joint, maintainOffset=True, name=f"{constraint_name}_parent")
        driven.append(body_joint)
    return driven, skipped


def move_body_to_rig_groups(body_info, geometry_group=None, skeleton_group=None):
    """Moves the MetaHuman body meshes into the rig's geometry group and its skeleton into the skeleton group.

    Call it before the joints are constrained. Their world transforms don't change.

    Args:
        body_info (dict): Result of import_body_rig. Its "root" and "geometry" entries are updated.
        geometry_group (str, optional): Rig geometry group. The meshes stay in place when missing.
        skeleton_group (str, optional): Rig skeleton group. The joints stay in place when missing.

    Returns:
        list: Nodes that were moved.
    """
    moved = []
    root = body_info.get("root", "")
    body_geometry = f"{root}|{constants.ASSEMBLED_BODY_GROUP}"
    if geometry_group and cmds.objExists(geometry_group) and cmds.objExists(body_geometry):
        new_geometry = cmds.parent(body_geometry, geometry_group)[0]
        new_geometry = cmds.rename(new_geometry, BODY_GEOMETRY_GROUP_NAME)
        body_info["geometry"] = cmds.ls(new_geometry, long=True)[0]
        moved.append(body_info["geometry"])
    body_root_joint = get_body_node(constants.BODY_ROOT_JOINT)
    if skeleton_group and cmds.objExists(skeleton_group) and cmds.objExists(body_root_joint):
        moved.append(cmds.ls(cmds.parent(body_root_joint, skeleton_group)[0], long=True)[0])
    remaining = cmds.listRelatives(root, allDescendents=True, fullPath=True) if cmds.objExists(root) else None
    if cmds.objExists(root) and all(cmds.nodeType(node) == "transform" for node in remaining or []):
        cmds.delete(root)  # Only empty groups are left.
        body_info["root"] = ""
    return moved


def set_body_meshes_visible(body_info, visible):
    """Shows or hides the MetaHuman body meshes.

    Args:
        body_info (dict): Result of import_body_rig.
        visible (bool): Visibility.
    """
    geometry_group = body_info.get("geometry") or f"{body_info.get('root', '')}|{constants.ASSEMBLED_BODY_GROUP}"
    if geometry_group and cmds.objExists(geometry_group):
        cmds.setAttr(f"{geometry_group}.visibility", visible)
