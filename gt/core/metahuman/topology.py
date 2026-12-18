"""Compare polygon loops without changing vertex IDs."""

from collections import Counter


def polygon_loops(topology, vertex_count):
    """Counts canonical polygon cycles, ignoring winding and first corner.

    Args:
        topology (tuple): Face sizes and flattened vertex IDs.
        vertex_count (int): Number of mesh points.

    Returns:
        Counter: Multiplicity of each indexed face.

    Raises:
        ValueError: Invalid polygon data.
    """
    counts, indices = topology
    loops = Counter()
    offset = 0
    for size in counts:
        face = tuple(indices[offset:offset + size])
        if size < 3 or len(face) != size or min(face) < 0 or max(face) >= vertex_count:
            raise ValueError("Invalid polygon or vertex ID.")
        first = face.index(min(face))
        cycle = face[first:] + face[:first]
        loops[min(cycle, cycle[:1] + cycle[:0:-1])] += 1
        offset += size
    if not loops or offset != len(indices):
        raise ValueError("Invalid polygon data.")
    return loops


def validate_topology(reference_count, reference, target_count, target):
    """Requires identical indexed connectivity for direct landmark transfer.

    Args:
        reference_count (int): DNA vertex count.
        reference (tuple): DNA polygon counts and vertex IDs.
        target_count (int): Target vertex count.
        target (tuple): Target polygon counts and vertex IDs.

    Raises:
        ValueError: Incompatible topology.
    """
    if reference_count != target_count:
        raise ValueError(f"Expected {reference_count} vertices, found {target_count}.")
    if len(reference[0]) != len(target[0]):
        raise ValueError(f"Expected {len(reference[0])} polygons, found {len(target[0])}.")
    if polygon_loops(reference, reference_count) != polygon_loops(target, target_count):
        raise ValueError("Polygon connectivity or vertex IDs differ from the DNA head.")
