"""
MetaHuman Face Rig Runtime - Imports a face package into a rig and connects it.

Two modes, decided by the face package:
    MetaHuman mesh: the MetaHuman head is the rendered face. Its skeleton follows the rig's head and neck.
    Custom mesh:    the MetaHuman face stays at the bind pose (out of sight) and drives the custom meshes through a
                    proximity wrap added at the front of their deformer stack, before their skin. Expressions are
                    applied first, then the body skin carries them.

In both modes the face joints can be copied into the rig skeleton (under the head joint). Each copy reads the
local transforms of its MetaHuman joint, so exported skeletons carry the facial animation.

Maya only.
"""

from gt.core.metahuman import metahuman_constants as constants
import maya.cmds as cmds
import logging

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

FACE_GROUP_NAME = "metahumanFace_grp"
FACE_GEOMETRY_GROUP_NAME = "metahumanFace_geo_grp"
WRAP_SUFFIX = "_metahumanFaceWrap"


def get_head_node(short_name):
    """Gets a node of the imported MetaHuman head skeleton.

    Args:
        short_name (str): Joint name without namespace. e.g. "head".

    Returns:
        str: Node name with namespace. e.g. "MHHead:head".
    """
    return f"{constants.HEAD_NAMESPACE}:{short_name}"


def is_face_in_scene():
    """Checks if a MetaHuman face skeleton is already in the scene.

    Returns:
        bool: True when "MHHead:head" exists.
    """
    return cmds.objExists(get_head_node("head"))


def import_face_rig(scene_path, dna_path, parent_group=None):
    """Imports the assembled face rig and points its RigLogic node at the package DNA.

    Args:
        scene_path (str): Face rig scene (face_rig.mb).
        dna_path (str): DNA used by RigLogic (the package's head.dna).
        parent_group (str, optional): Group that receives the imported face.

    Returns:
        dict: Imported nodes with keys "root", "rig_logic_node", "geometry_group", "gui_group".

    Raises:
        RuntimeError: When a MetaHuman face already exists in the scene or the plugin can't be loaded.
    """
    if is_face_in_scene():
        raise RuntimeError(
            f'A MetaHuman face ("{get_head_node("head")}") is already in the scene. Only one MetaHuman face per '
            "scene is supported."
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
        raise RuntimeError(f'The face rig scene has no "{constants.ASSEMBLED_ROOT}" group: "{scene_path}".')
    root = cmds.rename(root, FACE_GROUP_NAME)
    for extra_node in top_nodes:
        if extra_node.split("|")[-1] in ("Lights",) and cmds.objExists(extra_node):
            cmds.delete(extra_node)
    rig_logic_nodes = cmds.ls(new_nodes, type=constants.RIG_LOGIC_NODE_TYPE) or []
    rig_logic_node = rig_logic_nodes[0] if rig_logic_nodes else ""
    if rig_logic_node:
        cmds.setAttr(f"{rig_logic_node}.dnaFilePath", dna_path.replace("\\", "/"), type="string")
    if parent_group and cmds.objExists(parent_group):
        root = cmds.parent(root, parent_group)[0]
    root = cmds.ls(root, long=True)[0]
    geometry_group = f"{root}|{constants.ASSEMBLED_HEAD_GROUP}|geometry_grp"
    gui_group = cmds.ls(constants.ASSEMBLED_GUI_GROUP, long=True) or [""]
    return {
        "root": root,
        "rig_logic_node": rig_logic_node,
        "geometry_group": geometry_group if cmds.objExists(geometry_group) else "",
        "gui_group": gui_group[0],
    }


def remove_constraints(node):
    """Deletes constraints that drive a node.

    Args:
        node (str): Node name.

    Returns:
        int: Number of deleted constraints.
    """
    constraints = set(cmds.listConnections(node, source=True, destination=False, type="constraint") or [])
    constraints.update(cmds.listRelatives(node, children=True, type="constraint", fullPath=True) or [])
    constraints = [constraint for constraint in constraints if cmds.objExists(constraint)]
    if constraints:
        cmds.delete(constraints)
    return len(constraints)


def get_joint_chain_up(start_joint, count):
    """Gets a joint and its joint parents, from the joint upward.

    Args:
        start_joint (str): First joint.
        count (int): Maximum number of joints.

    Returns:
        list: Joints, starting with start_joint.
    """
    chain = []
    current_joint = start_joint
    while current_joint and len(chain) < count:
        chain.append(current_joint)
        parents = cmds.listRelatives(current_joint, parent=True, type="joint", fullPath=True) or []
        current_joint = parents[0] if parents else None
    return chain


def attach_to_skeleton(head_joint):
    """Makes the MetaHuman head, neck and spine joints follow the rig's joints.

    The rig's head joint is matched to "head", its parent to "neck_02", and so on (see FOLLOW_JOINTS). When the
    rig chain is shorter, the MetaHuman skeleton root follows the last matched rig joint.

    Args:
        head_joint (str): Rig head joint.

    Returns:
        list: (rig joint, MetaHuman joint) pairs that were connected.
    """
    rig_chain = get_joint_chain_up(head_joint, len(constants.FOLLOW_JOINTS))
    pairs = []
    for rig_joint, face_joint_name in zip(rig_chain, constants.FOLLOW_JOINTS):
        face_joint = get_head_node(face_joint_name)
        if cmds.objExists(face_joint):
            pairs.append((rig_joint, face_joint))
    skeleton_root = get_head_node(constants.ASSEMBLED_SKELETON_ROOT)
    if cmds.objExists(skeleton_root) and skeleton_root not in [pair[1] for pair in pairs] and rig_chain:
        pairs.append((rig_chain[-1], skeleton_root))
    for rig_joint, face_joint in pairs:
        remove_constraints(face_joint)
    for rig_joint, face_joint in pairs:
        cmds.parentConstraint(rig_joint, face_joint, maintainOffset=True)
        cmds.scaleConstraint(rig_joint, face_joint, maintainOffset=True)
    return pairs


def copy_face_joints(target_parent, root_name=constants.FACE_ROOT_JOINT, joint_filter=None):
    """Copies the face joints into the rig skeleton and connects them to the MetaHuman joints.

    Every copied joint (except the copied root) reads its MetaHuman joint's translate, rotate and scale, so the
    copies move exactly like the joints RigLogic drives.

    Args:
        target_parent (str): Rig joint that receives the copied root (usually the head joint).
        root_name (str, optional): MetaHuman joint to copy with its children.
        joint_filter (set, optional): Joint names (no namespace) to copy. Their parents must be included (see
                                      dna_info.get_lod_joint_names). None copies every joint.

    Returns:
        str: Copied root joint, or an empty string when the source root is missing.
    """
    source_root = get_head_node(root_name)
    if not cmds.objExists(source_root):
        logger.warning(f'Unable to copy face joints. Missing "{source_root}".')
        return ""
    source_joints = [source_root] + (cmds.listRelatives(source_root, allDescendents=True, type="joint",
                                                        fullPath=True) or [])
    source_joints = sorted(source_joints, key=len)
    copied_root = cmds.duplicate(source_root, parentOnly=True, name="face_copy_tmp")[0]
    copied_root = cmds.parent(copied_root, target_parent)[0]
    copied_by_source = {cmds.ls(source_root, long=True)[0]: cmds.ls(copied_root, long=True)[0]}
    for source_joint in source_joints[1:]:
        source_parent = cmds.listRelatives(source_joint, parent=True, fullPath=True)[0]
        copied_parent = copied_by_source.get(source_parent)
        if not copied_parent:
            continue
        if joint_filter is not None and source_joint.split("|")[-1].split(":")[-1] not in joint_filter:
            continue
        copied_joint = cmds.duplicate(source_joint, parentOnly=True, name="face_copy_tmp")[0]
        copied_joint = cmds.parent(copied_joint, copied_parent, relative=True)[0]
        copied_joint = cmds.ls(copied_joint, long=True)[0]
        for attribute in ("translate", "rotate", "scale", "jointOrient", "rotateOrder"):
            cmds.setAttr(f"{copied_joint}.{attribute}", *_get_attr_values(source_joint, attribute))
        copied_by_source[source_joint] = copied_joint
    renamed_by_source = {}
    for source_joint in sorted(copied_by_source, key=len, reverse=True):
        short_name = source_joint.split("|")[-1].split(":")[-1]
        renamed_by_source[source_joint] = cmds.rename(copied_by_source[source_joint], short_name)
    for source_joint, copied_joint in renamed_by_source.items():
        remove_constraints(copied_joint)
        if source_joint == cmds.ls(source_root, long=True)[0]:
            continue
        for attribute in ("translate", "rotate", "scale"):
            cmds.connectAttr(f"{source_joint}.{attribute}", f"{copied_joint}.{attribute}", force=True)
    return renamed_by_source[cmds.ls(source_root, long=True)[0]]


def _get_attr_values(node, attribute):
    """Gets an attribute's values as a flat list (for setAttr).

    Args:
        node (str): Node name.
        attribute (str): Attribute name.

    Returns:
        list: Values.
    """
    value = cmds.getAttr(f"{node}.{attribute}")
    if isinstance(value, list) and value and isinstance(value[0], tuple):
        return list(value[0])
    return [value]


def move_face_meshes_to_group(face_info, geometry_group):
    """Moves the MetaHuman face meshes into the rig's geometry group (their deformation doesn't change).

    Args:
        face_info (dict): Result of import_face_rig. Its "geometry_group" entry is updated.
        geometry_group (str): Rig geometry group.

    Returns:
        str: New face geometry group, or an empty string when nothing was moved.
    """
    face_geometry = face_info.get("geometry_group")
    if not face_geometry or not cmds.objExists(face_geometry) or not cmds.objExists(geometry_group or ""):
        return ""
    new_group = cmds.parent(face_geometry, geometry_group)[0]
    new_group = cmds.rename(new_group, FACE_GEOMETRY_GROUP_NAME)
    face_info["geometry_group"] = cmds.ls(new_group, long=True)[0]
    return face_info["geometry_group"]


def move_face_joints_to_group(face_info, skeleton_group):
    """Moves the MetaHuman head skeleton (spine_04 and below) into the rig's skeleton group.

    Constraints and RigLogic keep working: world transforms don't change. The empty joint group left behind is
    deleted.

    Args:
        face_info (dict): Result of import_face_rig.
        skeleton_group (str): Rig skeleton group.

    Returns:
        str: Moved skeleton root, or an empty string when nothing was moved.
    """
    skeleton_root = get_head_node(constants.ASSEMBLED_SKELETON_ROOT)
    if not cmds.objExists(skeleton_root) or not cmds.objExists(skeleton_group or ""):
        return ""
    old_parent = (cmds.listRelatives(skeleton_root, parent=True, fullPath=True) or [""])[0]
    if old_parent == cmds.ls(skeleton_group, long=True)[0]:
        return cmds.ls(skeleton_root, long=True)[0]
    moved_root = cmds.ls(cmds.parent(skeleton_root, skeleton_group)[0], long=True)[0]
    if old_parent and old_parent != face_info.get("root") and not cmds.listRelatives(old_parent, children=True):
        cmds.delete(old_parent)
    return moved_root


def set_metahuman_meshes_visible(face_info, visible):
    """Shows or hides the MetaHuman face meshes.

    Args:
        face_info (dict): Result of import_face_rig.
        visible (bool): Visibility.
    """
    if face_info.get("geometry_group"):
        cmds.setAttr(f"{face_info['geometry_group']}.visibility", bool(visible))


def wrap_custom_meshes(target_meshes, driver_mesh=constants.ASSEMBLED_HEAD_MESH):
    """Makes custom meshes follow the MetaHuman face through a proximity wrap before their skin.

    Args:
        target_meshes (list): Custom mesh names (short names are searched in the scene).
        driver_mesh (str, optional): MetaHuman mesh that drives the wrap.

    Returns:
        tuple: (list, list) Created wrap deformers and target meshes that were not found.
    """
    driver_shapes = cmds.listRelatives(driver_mesh, shapes=True, type="mesh", noIntermediate=True,
                                       fullPath=True) or []
    if not driver_shapes:
        return [], list(target_meshes)
    created = []
    missing = []
    for target_name in target_meshes:
        matches = [node for node in cmds.ls(target_name, long=True) or []
                   if cmds.listRelatives(node, shapes=True, type="mesh", noIntermediate=True)]
        if not matches:
            missing.append(target_name)
            continue
        target_mesh = matches[0]
        wrap_name = f"{target_name.split('|')[-1]}{WRAP_SUFFIX}"
        wrap_node = cmds.deformer(target_mesh, type="proximityWrap", frontOfChain=True, name=wrap_name)[0]
        cmds.proximityWrap(wrap_node, edit=True, addDrivers=driver_shapes)
        created.append(wrap_node)
    return created, missing
