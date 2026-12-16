"""
MetaHuman Mesh Runtime - Fast mesh queries used by fitting (OpenMaya API 2.0 + numpy).

Maya only.
"""

import maya.api.OpenMaya as om
import maya.cmds as cmds
import numpy


def get_dag_path(node_name):
    """Gets the DAG path of a node.

    Args:
        node_name (str): Node name (transform or shape).

    Returns:
        MDagPath: DAG path.
    """
    selection = om.MSelectionList()
    selection.add(node_name)
    return selection.getDagPath(0)


def get_mesh_shape(node_name):
    """Gets the first non-intermediate mesh shape of a node.

    Args:
        node_name (str): Transform or mesh shape.

    Returns:
        str or None: Long name of the mesh shape, or None when the node has no mesh.
    """
    if not node_name or not cmds.objExists(node_name):
        return None
    if cmds.nodeType(node_name) == "mesh":
        return cmds.ls(node_name, long=True)[0]
    shapes = cmds.listRelatives(node_name, shapes=True, type="mesh", noIntermediate=True, fullPath=True) or []
    return shapes[0] if shapes else None


def get_points(mesh_name, world_space=True):
    """Gets mesh vertex positions.

    Args:
        mesh_name (str): Mesh transform or shape.
        world_space (bool, optional): World space when True, object space otherwise.

    Returns:
        numpy.ndarray: Positions (count, 3).
    """
    mesh_function = om.MFnMesh(get_dag_path(get_mesh_shape(mesh_name)))
    space = om.MSpace.kWorld if world_space else om.MSpace.kObject
    points = mesh_function.getPoints(space)
    return numpy.array([[point.x, point.y, point.z] for point in points], dtype=float)


def set_points(mesh_name, positions, world_space=True):
    """Sets mesh vertex positions.

    Args:
        mesh_name (str): Mesh transform or shape.
        positions (numpy.ndarray): Positions (count, 3).
        world_space (bool, optional): World space when True, object space otherwise.
    """
    mesh_function = om.MFnMesh(get_dag_path(get_mesh_shape(mesh_name)))
    space = om.MSpace.kWorld if world_space else om.MSpace.kObject
    mesh_function.setPoints(om.MPointArray([om.MPoint(*position) for position in positions]), space)


def get_vertex_normals(mesh_name):
    """Gets averaged world-space vertex normals.

    Args:
        mesh_name (str): Mesh transform or shape.

    Returns:
        numpy.ndarray: Normals (count, 3).
    """
    mesh_function = om.MFnMesh(get_dag_path(get_mesh_shape(mesh_name)))
    normals = mesh_function.getVertexNormals(True, om.MSpace.kWorld)
    return numpy.array([[normal.x, normal.y, normal.z] for normal in normals], dtype=float)


def get_neighbors(mesh_name):
    """Builds vertex adjacency from polygon edges.

    Args:
        mesh_name (str): Mesh transform or shape.

    Returns:
        tuple: (numpy.ndarray, numpy.ndarray) Flat neighbor indices and per-vertex start offsets
               (see fit_math.smooth_offsets).
    """
    mesh_function = om.MFnMesh(get_dag_path(get_mesh_shape(mesh_name)))
    polygon_counts, polygon_vertices = mesh_function.getVertices()
    polygon_counts = numpy.array(polygon_counts, dtype=int)
    polygon_vertices = numpy.array(polygon_vertices, dtype=int)
    starts = numpy.concatenate([[0], numpy.cumsum(polygon_counts)[:-1]])
    next_positions = numpy.arange(len(polygon_vertices)) + 1
    polygon_ends = numpy.repeat(starts + polygon_counts, polygon_counts)
    polygon_starts = numpy.repeat(starts, polygon_counts)
    next_positions = numpy.where(next_positions >= polygon_ends, polygon_starts, next_positions)
    edges = numpy.stack([polygon_vertices, polygon_vertices[next_positions]], axis=1)
    edges = numpy.concatenate([edges, edges[:, ::-1]])
    edges = numpy.unique(edges, axis=0)
    vertex_count = mesh_function.numVertices
    counts = numpy.bincount(edges[:, 0], minlength=vertex_count)
    offsets = numpy.concatenate([[0], numpy.cumsum(counts)])
    return edges[:, 1], offsets


class ClosestPointQuery:
    """Finds closest points on one or more meshes (world space)."""

    def __init__(self, mesh_names):
        """Builds intersectors for the given meshes.

        Args:
            mesh_names (list): Mesh transforms or shapes.
        """
        self.intersectors = []
        for mesh_name in mesh_names:
            dag_path = get_dag_path(get_mesh_shape(mesh_name))
            intersector = om.MMeshIntersector()
            intersector.create(dag_path.node(), dag_path.inclusiveMatrix())
            self.intersectors.append(intersector)

    def query(self, positions):
        """Finds the closest surface point and normal for each position.

        Args:
            positions (numpy.ndarray): Query positions (count, 3).

        Returns:
            tuple: (numpy.ndarray, numpy.ndarray, numpy.ndarray) Closest points, surface normals and distances.
        """
        count = len(positions)
        closest_points = numpy.zeros((count, 3))
        normals = numpy.zeros((count, 3))
        distances = numpy.full(count, numpy.inf)
        for index, position in enumerate(positions):
            query_point = om.MPoint(*position)
            for intersector in self.intersectors:
                point_on_mesh = intersector.getClosestPoint(query_point)
                surface_point = om.MPoint(point_on_mesh.point)
                distance = surface_point.distanceTo(query_point)
                if distance < distances[index]:
                    distances[index] = distance
                    closest_points[index] = (surface_point.x, surface_point.y, surface_point.z)
                    normal = point_on_mesh.normal
                    normals[index] = (normal.x, normal.y, normal.z)
        return closest_points, normals, distances


def get_world_matrices(node_names):
    """Gets world matrices as 4x4 arrays (Maya row-vector convention).

    Args:
        node_names (list): Transform or joint names.

    Returns:
        numpy.ndarray: Matrices (count, 4, 4).
    """
    matrices = [cmds.xform(node_name, query=True, worldSpace=True, matrix=True) for node_name in node_names]
    return numpy.array(matrices, dtype=float).reshape(-1, 4, 4)


def set_vertex_colors(mesh_name, colors):
    """Sets per-vertex colors and turns on their display.

    Args:
        mesh_name (str): Mesh transform or shape.
        colors (numpy.ndarray): RGB colors (count, 3) in 0-1 range.
    """
    shape_name = get_mesh_shape(mesh_name)
    mesh_function = om.MFnMesh(get_dag_path(shape_name))
    color_array = om.MColorArray([om.MColor((float(red), float(green), float(blue), 1.0))
                                  for red, green, blue in colors])
    mesh_function.setVertexColors(color_array, list(range(len(colors))))
    cmds.setAttr(f"{shape_name}.displayColors", True)


def delete_meshes_under(group):
    """Deletes every mesh under a group, with its skin and blend shape deformers (joints are not touched).

    Used when only the MetaHuman joints are wanted (the meshes are already in the scene).

    Args:
        group (str): Group that holds the meshes.

    Returns:
        int: Number of deleted meshes.
    """
    if not group or not cmds.objExists(group):
        return 0
    shapes = cmds.listRelatives(group, allDescendents=True, type="mesh", fullPath=True) or []
    transforms = sorted({cmds.listRelatives(shape, parent=True, fullPath=True)[0] for shape in shapes})
    deformers = set()
    for transform in transforms:
        deformers.update(cmds.ls(cmds.listHistory(transform) or [], type=("skinCluster", "blendShape")) or [])
    if deformers:
        cmds.delete(list(deformers))
    if cmds.objExists(group):
        cmds.delete(group)
    return len(transforms)
