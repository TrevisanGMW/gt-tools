"""
Blendshape Utilities

Import Line:
    import gt.core.blendshape as core_bs
"""

import maya.cmds as cmds
import maya.mel as mel
import logging
import os
import re
import tempfile
import gt.core.io as core_io

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

BLENDSHAPE_PLACEMENTS = {"Automatic": "automatic", "Front of chain": "frontOfChain", "After": "after"}


def resolve_blendshape_mesh(name):
    """Resolves an exact mesh or single-mesh transform to its visible shape.

    Args:
        name (str): Mesh shape or transform name, optionally a full DAG path.

    Returns:
        str: Full path to the non-intermediate mesh.

    Raises:
        ValueError: If the name is missing, ambiguous, or unsuitable.
    """
    if not name or any(char in name for char in "*?[."):
        raise ValueError(f'Expected an exact mesh name, received "{name}".')
    matches = cmds.ls(name, long=True, objectsOnly=True) or []
    if len(matches) == 1:
        node = matches[0]
        if cmds.nodeType(node) == "mesh" and not cmds.getAttr(f"{node}.intermediateObject"):
            return node
        shapes = cmds.listRelatives(node, shapes=True, noIntermediate=True, fullPath=True, type="mesh") or []
        if len(shapes) == 1:
            return shapes[0]
    raise ValueError(f'Expected one polygon mesh for "{name}".')


def _import_into_populated_node(base, node, path, placement_flags, replace_matching_shapes):
    """Previews incoming targets and filters collisions using Maya's native shape format.

    Args:
        base (str): Destination mesh path.
        node (str): Populated destination blendShape node.
        path (str): Shape file to load.
        placement_flags (dict): Maya deformer insertion flags.
        replace_matching_shapes (bool): Allow existing target deltas to be updated.

    Returns:
        bool: Whether the file contained new named targets.
    """
    with tempfile.TemporaryDirectory() as directory:
        staging = cmds.blendShape(base, **placement_flags)[0]
        try:
            cmds.setAttr(f"{staging}.envelope", 0)
            cmds.setAttr(f"{staging}.deformationOrder", cmds.getAttr(f"{node}.deformationOrder"))
            cmds.blendShape(staging, edit=True, ip=path, suppressDialog=True)
            indices = cmds.getAttr(f"{staging}.weight", multiIndices=True) or []
            if not indices:
                raise ValueError(f'Maya could not read targets from "{path}" for "{base}".')
            missing = []
            matches = []
            for index in indices:
                alias = cmds.aliasAttr(f"{staging}.weight[{index}]", query=True)
                if alias:
                    if cmds.objExists(f"{node}.{alias}"):
                        matches.append(alias)
                    else:
                        missing.append((0, index))
            if matches:
                action = "Replacing" if replace_matching_shapes else "Skipping"
                logger.info(f'{action} matching targets on "{node}" from "{path}": {", ".join(matches)}')
            if not missing and not (replace_matching_shapes and matches):
                return False
            if not replace_matching_shapes and len(missing) != len(indices):
                path = os.path.join(directory, "missing_targets.shp")
                cmds.blendShape(staging, edit=True, export=path, exportTarget=missing)
        finally:
            cmds.delete(staging)
        cmds.blendShape(node, edit=True, ip=path, suppressDialog=True)
        return bool(missing)


def _get_or_create_blendshape(base, name, placement_flags):
    """Finds a single-base deformer or creates one with the requested placement.

    Args:
        base (str): Resolved polygon shape.
        name (str): Desired node name.
        placement_flags (dict): Maya creation flags.

    Returns:
        tuple: Deformer name and whether it was created.
    """
    if not re.fullmatch(r":?(?:[A-Za-z_][A-Za-z_0-9]*:)*[A-Za-z_][A-Za-z_0-9]*", name):
        raise ValueError(f'Invalid blend shape node name "{name}".')
    if not cmds.objExists(name):
        return cmds.blendShape(base, name=name, **placement_flags)[0], True
    if cmds.nodeType(name) != "blendShape":
        raise ValueError(f'"{name}" already exists and is not a blendShape node.')
    geometry = cmds.blendShape(name, query=True, geometry=True) or []
    if len(geometry) != 1 or base not in cmds.ls(geometry, long=True):
        raise ValueError(f'"{name}" must deform only "{base}".')
    return name, False


def add_blendshape_source(
    base_mesh, node_name, source, from_file=False, topology_check=True, placement="Automatic",
    replace_matching_shapes=False,
):
    """Adds a mesh target or imports a native Maya shape file onto a named deformer.

    Args:
        base_mesh (str): Base mesh shape or transform.
        node_name (str): Exact blendShape node to create or reuse.
        source (str): Scene mesh name or absolute .shp file path.
        from_file (bool): Import a Maya Shape Editor file.
        topology_check (bool): Check topology when adding a scene mesh.
        placement (str): Automatic, Front of chain, or After for new deformers.
        replace_matching_shapes (bool): Permit Maya to replace matching deltas on a populated node.

    Returns:
        list: Newly added, fully qualified weight alias plugs in index order.
    """
    base = resolve_blendshape_mesh(base_mesh)
    if from_file:
        if not os.path.isabs(source) or not source.lower().endswith(".shp") or not os.path.isfile(source):
            raise ValueError(f'Expected an existing absolute .shp file path, received "{source}".')
    else:
        mesh = resolve_blendshape_mesh(source)
        if cmds.ls(mesh, uuid=True) == cmds.ls(base, uuid=True):
            raise ValueError("The source and base resolve to the same mesh.")
        if topology_check and cmds.polyEvaluate(mesh, vertex=True) != cmds.polyEvaluate(base, vertex=True):
            raise ValueError(f'Vertex count differs for "{source}" and "{base_mesh}".')
        alias = mesh.rsplit("|", 2)[-2].split(":")[-1]

    if placement not in BLENDSHAPE_PLACEMENTS:
        raise ValueError(f'Unknown deformer placement "{placement}".')
    flags = {BLENDSHAPE_PLACEMENTS[placement]: True}
    node, created = _get_or_create_blendshape(base, node_name, flags)
    try:
        weights = f"{node}.weight"
        previous = set(cmds.getAttr(weights, multiIndices=True) or [])
        if from_file:
            if previous:
                if not _import_into_populated_node(base, node, source, flags, replace_matching_shapes):
                    return []
            else:
                cmds.blendShape(node, edit=True, ip=source, suppressDialog=True)
        else:
            if cmds.objExists(f"{node}.{alias}"):
                raise ValueError(f'Target or attribute "{node}.{alias}" already exists.')
            geometry_index = cmds.blendShape(node, query=True, geometryIndices=True)[0]
            groups = cmds.getAttr(f"{node}.inputTarget[{geometry_index}].inputTargetGroup", multiIndices=True) or []
            index = max(previous.union(groups), default=-1) + 1
            cmds.blendShape(node, edit=True, target=(base, index, mesh, 1.0), topologyCheck=topology_check)
            cmds.aliasAttr(alias, f"{weights}[{index}]")
        added = sorted(set(cmds.getAttr(weights, multiIndices=True) or []) - previous)
        if not added and from_file:
            raise ValueError(f'No targets imported from "{source}". Check the base name and deformation order.')
        plugs = []
        for index in added:
            weight = f"{weights}[{index}]"
            alias = cmds.aliasAttr(weight, query=True)
            plugs.append(f"{node}.{alias}" if alias else weight)
        return plugs
    except (ValueError, RuntimeError, OSError):
        if created:
            cmds.delete(node)
        raise


def add_weight_control(weight, control, default=0.0, minimum=None, maximum=None, keyable=True, hidden=False):
    """Creates a same-named numeric animator channel and connects it to a weight.

    Args:
        weight (str): Fully qualified blend shape weight alias.
        control (str): Object to receive a new attribute.
        default (float): Initial and reset value.
        minimum (float or None): Optional hard lower bound.
        maximum (float or None): Optional hard upper bound.
        keyable (bool): Make the channel keyable.
        hidden (bool): Create a hidden attribute. Visible non-keyable attributes appear in the Channel Box.

    Returns:
        str: Newly created controller plug.
    """
    from gt.core import attr as core_attr

    alias = weight.split(".", 1)[1]
    plug = f"{control}.{alias}"
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", alias) or cmds.objExists(plug):
        raise ValueError(f'Cannot create animator attribute "{plug}".')
    if not core_attr.add_attr(
        control, alias, minimum=minimum, maximum=maximum, default=default, is_keyable=keyable, hidden=hidden,
    ):
        raise ValueError(f'Maya could not create "{plug}".')
    try:
        if not keyable and not hidden:
            cmds.setAttr(plug, channelBox=True)
        cmds.connectAttr(plug, weight)
    except RuntimeError:
        cmds.deleteAttr(plug)
        raise
    return plug


def get_blendshape_node_from_target(node, shape=None):
    """
    Gets blendshape targets
    Args:
        node (node): Transform to get the blendshapes from.
        shape (bool, none): If True, the node is a shape.
    Returns:
        bs_list (list) : List of blendshapes
    """
    if not shape:
        shape = cmds.listRelatives(node, type="shape")[0]
    bs_list = cmds.listConnections(shape, type="blendShape")
    return bs_list


def get_targets(blendshape):
    """
    Gets blendshape targets
    Args:
        blendshape (node): Blendshape node to get the targets from
    Returns:
        target_list (list)
    """
    target_list = cmds.listAttr(f"{blendshape}.w", multi=True)
    return target_list


def extract_geo_from_targets(node, blendshape=None):
    """
    Generates the geometries for the targets of the blendshapes of the geometry.
    Args:
        node (node): Transform to get the blendshapes from.
        blendshape (bool, none): Blendshape node to get the targets from. If not specified it will iterate through
        all the blendshapes.
    Returns:
        geo_list (list): List of geometries.
    """
    if blendshape:
        bs_nodes = [blendshape]
    else:
        bs_nodes = get_blendshape_node_from_target(node)
    geo_list = []
    for blendshape in bs_nodes:
        target_list = get_targets(blendshape)
        target_geos = []
        for target in target_list:
            cmds.setAttr(f"{blendshape}.{target}", 1)
            dup_geo = cmds.duplicate(node, n=target)
            target_geos.append(dup_geo)
            cmds.setAttr(f"{blendshape}.{target}", 0)
        geo_list += target_list
    return geo_list


def transfer_blendshapes_to_target(source, target, blendshape=None, retain_duplicates=False):
    """
    Transfers the blendshapes from one geometry to another (they should have the same vertex id).
    Args:
        source (node): Transform to get the blendshapes from.
        target (node): Transform to copy the blendshapes to.
        blendshape (bool, none): Blendshape node to get the targets from. If not specified it will iterate
                                 through all the blendshapes.
        retain_duplicates (bool): If True, it won't delete the duplicate geometries.
    """
    if blendshape:
        source_blendshapes = [blendshape]
    else:
        source_blendshapes = get_blendshape_node_from_target(source)
    for bs in source_blendshapes:
        geos_to_copy = extract_geo_from_targets(source, blendshape=bs)
        new_bs = cmds.blendShape(target, n=f"BS_{target}")[0]
        for geo in geos_to_copy:
            cmds.blendShape(new_bs, e=True, t=(target, geos_to_copy.index(geo), geo, 1))
            if not retain_duplicates:
                cmds.delete(geo)


def transfer_variation_blendshapes_to_lods(mesh):
    """
    Transfers the variation blendshapes to the source one and propagates it to LODs,
    after that it will rename the blendshape targets. It will try to do up to LOD3.
    Args:
        mesh (str): Mesh to transfer the variations to. (ex. 'Male_Mid_Mesh_LOD' , make sure to not include the number)
    """

    variations = ["Slim", "MidAth", "SlimAth", "Big", "BigAth"]
    for index in range(4):
        geo = f"{mesh}{index}"
        geo_bs = cmds.blendShape(geo, n=f"BS_{geo}")[0]
        i = 0
        for var in variations:
            geo_name = geo.replace("Mid", var)
            cmds.blendShape(geo_bs, e=True, t=(geo, variations.index(var), geo_name, 1))
            mel.eval("blendShapeRenameTargetAlias " + "BS_" + geo + " " + str(i) + " " + var)
            i += 1


def get_vertices_world_pos(source_mesh):
    """
    Gets the vertex of the target mesh in worldspace position and returns them.
    Args:
        source_mesh (str): Mesh to extract the vertex positions from.

    Returns:
        vert_pos_map (dict): Dictionary with the vertex index of all the vertex positions.
    """
    vert_pos_map = {}
    mesh_verts = cmds.ls(f"{source_mesh}.vtx[*]", fl=1)

    for v in mesh_verts:
        vert_id = int(v[v.find("[") + 1 :][0:-1])
        vert_pos = cmds.xform(v, q=True, t=True, ws=True)
        vert_pos_map[vert_id] = vert_pos

    return vert_pos_map


def get_deltas_from_pos_maps(source_pos_map, target_pos_map, remove_zeros=False):
    """
    Gets the deltas between two meshes and converts them into a dictionary.
    Args:
        source_pos_map (dict): Dictionary of the mesh we want to have the deltas extracted from (usually the base mesh).
        target_pos_map (dict): Dictionary of the mesh we want to have the deltas applied to.
        remove_zeros (bool): If we want to skip the vertex that don't move.

    Returns:
        deltas_map (dict): Dictionary with the vertex id and the deltas per each vertex.
    """
    deltas_map = {}
    for v_id in source_pos_map.keys():
        delta_pos = [
            target_pos_map[v_id][0] - source_pos_map[v_id][0],
            target_pos_map[v_id][1] - source_pos_map[v_id][1],
            target_pos_map[v_id][2] - source_pos_map[v_id][2],
        ]
        if remove_zeros:
            if delta_pos == [0.0, 0.0, 0.0]:
                continue
        deltas_map[v_id] = delta_pos
    return deltas_map


def apply_deltas_from_pos_map(target_mesh, target_vertex_dict):
    """
    Applies the deltas from one mesh to another
    Args:
        target_mesh (str): Mesh to extract the vertex positions from.
        target_vertex_dict (dict): Dictionary with the deltas to apply to the target mesh.
    """
    for v_id in target_vertex_dict.keys():
        cmds.xform(f"{target_mesh}.vtx[{v_id}]", t=target_vertex_dict[v_id], r=True, ws=True)


def write_deltas_json(source_mesh, target_meshes, file_path, remove_zeros=False):
    """
    Writes a json with all deltas between one mesh and a list of meshes.
    Args:
        source_mesh (str): Mesh to extract the vertex positions from.
        target_meshes (str, list): Mesh/es that we want the deltas from.
        file_path (path): Path to save the json.
        remove_zeros (bool): If we want to skip the vertex that don't move.
    """
    if isinstance(target_meshes, str):
        target_meshes = [target_meshes]
    all_deltas_dict = {}
    source_vtx_dict = get_vertices_world_pos(source_mesh)
    for mesh in target_meshes:
        target_vtx_dict = get_vertices_world_pos(mesh)
        deltas_dict = get_deltas_from_pos_maps(source_vtx_dict, target_vtx_dict, remove_zeros=remove_zeros)
        all_deltas_dict[mesh] = deltas_dict
    if all_deltas_dict:
        if file_path and os.path.exists(file_path):
            core_io.set_file_permission_modifiable(file_path)
        core_io.write_json(path=file_path, data=all_deltas_dict)
        logger.info(f"Saving new json at {file_path}")
    return all_deltas_dict


def apply_all_deltas_to_mesh_from_dict(target_mesh, deltas_dict, apply_bs=True, retain_targets=False):
    """
    Applies deltas to mesh(es) from either a dictionary or a JSON file path.
    Args:
        target_mesh (str): The target mesh (used if deltas are not nested).
        deltas_dict (dict or str): Either a dictionary of deltas, or a path to a JSON file.
        apply_bs (bool): Selects if you want to apply all the resulting meshes as blendshapes to the target mesh.
        retain_targets (bool): Selects if you want to delete all the targets after applying the blendshape.
    """
    if isinstance(deltas_dict, str) and deltas_dict.lower().endswith(".json"):
        if not os.path.exists(deltas_dict):
            logger.error(f"Delta file '{deltas_dict}' not found.")
        else:
            deltas_dict = core_io.read_json_dict(deltas_dict)
    elif isinstance(deltas_dict, dict):
        deltas_dict = deltas_dict
    else:
        logger.error("Please input a dictionary or a .json file for the deltas.")

    new_meshes = []
    # Check if it is a nested dictionary.
    if isinstance(deltas_dict[next(iter(deltas_dict))], dict):
        # Is nested
        for key in deltas_dict.keys():
            target_bs_mesh = cmds.duplicate(target_mesh, n=key)[0]
            apply_deltas_from_pos_map(target_bs_mesh, deltas_dict[key])
            new_meshes.append(target_bs_mesh)
    else:
        target_bs_mesh = cmds.duplicate(target_mesh, n=f"{target_mesh}_delta")[0]
        apply_deltas_from_pos_map(target_bs_mesh, deltas_dict)
        new_meshes.append(target_bs_mesh)

    if apply_bs:
        new_bs = cmds.blendShape(target_mesh, n=f"BS_{target_mesh}")[0]
        for geo in new_meshes:
            cmds.blendShape(new_bs, e=True, t=(target_mesh, new_meshes.index(geo), geo, 1))
            if not retain_targets:
                cmds.delete(geo)
