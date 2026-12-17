"""
MetaHuman DNA Info - Reads DNA files with Epic's DNA bindings ("dna" module from MetaHuman for Maya).

The bindings are imported lazily, so this module stays importable when the package isn't loaded.
"""

from gt.core.metahuman import metahuman_constants as constants
import logging

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def import_dna_module():
    """Imports Epic's DNA bindings.

    Returns:
        module: The "dna" module.

    Raises:
        ImportError: When the MetaHuman for Maya package is not loaded.
    """
    try:
        import dna
    except ImportError as error:
        raise ImportError(
            "Epic's DNA bindings are not available. Set up the MetaHuman for Maya package first."
        ) from error
    return dna


def open_reader(dna_path, layer_name="All"):
    """Opens a DNA file and reads the requested data layer.

    Args:
        dna_path (str): DNA file path.
        layer_name (str, optional): Data layer suffix. e.g. "All", "Descriptor", "Definition".

    Returns:
        BinaryStreamReader: Reader with the file loaded.

    Raises:
        IOError: When the file can't be read.
    """
    dna = import_dna_module()
    stream = dna.FileStream(dna_path, dna.FileStream.AccessMode_Read, dna.FileStream.OpenMode_Binary)
    reader = dna.BinaryStreamReader(stream, getattr(dna, f"DataLayer_{layer_name}"))
    reader.read()
    if not dna.Status.isOk():
        raise IOError(f'Unable to read DNA "{dna_path}": {dna.Status.get().message}')
    reader._gt_stream = stream  # The reader reads lazily from the stream, so it must outlive the reader.
    return reader


def read_dna_db_name(dna_path):
    """Reads only the DNA database name ("rig definition"), e.g. "MH.6".

    Args:
        dna_path (str): DNA file path.

    Returns:
        str: Database name, or an empty string when unreadable.
    """
    try:
        # Keep the reader in a variable: calling a method on a temporary reader frees it mid-call and
        # crashes Maya (the native string points into freed memory).
        reader = open_reader(dna_path, "Descriptor")
        db_name = str(reader.getDBName())
        del reader
        return db_name
    except Exception as error:
        logger.debug(f'Unable to read DNA database name from "{dna_path}": {error}')
        return ""


def read_dna_summary(dna_path):
    """Reads a short summary of a DNA file.

    Args:
        dna_path (str): DNA file path.

    Returns:
        dict: Keys "db_name", "name", "joint_count", "mesh_count", "lod_count", "blend_shape_count",
              "supported" (bool) and "support_detail" (str).
    """
    reader = open_reader(dna_path, "Definition")
    db_name = str(reader.getDBName())
    summary = {
        "db_name": db_name,
        "name": str(reader.getName()),
        "joint_count": reader.getJointCount(),
        "mesh_count": reader.getMeshCount(),
        "lod_count": reader.getLODCount(),
        "blend_shape_count": reader.getBlendShapeChannelCount(),
    }
    summary.update(get_db_support(db_name))
    return summary


def read_lod_joints(dna_path):
    """Reads the joint hierarchy and which joints each LOD uses.

    Args:
        dna_path (str): DNA file path.

    Returns:
        dict: "joint_names" (list), "parent_indices" (list) and "lod_joint_indices" (list of lists, LOD 0 first).
    """
    reader = open_reader(dna_path, "Definition")
    joint_count = reader.getJointCount()
    data = {
        "joint_names": [str(reader.getJointName(index)) for index in range(joint_count)],
        "parent_indices": [int(reader.getJointParentIndex(index)) for index in range(joint_count)],
        "lod_joint_indices": [[int(index) for index in reader.getJointIndicesForLOD(lod)]
                              for lod in range(reader.getLODCount())],
    }
    del reader
    return data


def get_lod_joint_names(joint_names, parent_indices, lod_joint_indices, root_name):
    """Gets the joints under a root that a LOD uses, plus their parents (so the hierarchy stays whole).

    Args:
        joint_names (list): Joint names.
        parent_indices (list): Parent index per joint (the root of the DNA points to itself or -1).
        lod_joint_indices (list): Joint indices used by the LOD.
        root_name (str): Root of the copied hierarchy. e.g. "FACIAL_C_FacialRoot".

    Returns:
        set: Joint names (the root included). Empty when the root is missing.
    """
    if root_name not in joint_names:
        return set()
    root_index = joint_names.index(root_name)
    kept = {root_index}
    for joint_index in lod_joint_indices:
        chain = []
        walk_index = joint_index
        while 0 <= walk_index < len(joint_names) and walk_index not in kept:
            chain.append(walk_index)
            parent_index = parent_indices[walk_index]
            if parent_index == walk_index:
                chain = []  # Reached the DNA root without passing through root_name: not under the root.
                break
            walk_index = parent_index
        if walk_index in kept:
            kept.update(chain)
    return {joint_names[index] for index in kept}


def get_db_support(db_name):
    """Explains if a DNA database name is supported by the bundled assembler.

    Args:
        db_name (str): DNA database name. e.g. "MH.6".

    Returns:
        dict: Keys "supported" (bool) and "support_detail" (str).
    """
    if db_name in constants.SUPPORTED_DNA_DB_NAMES:
        return {"supported": True, "support_detail": f"{db_name} DNA (Unreal Engine 5.6 or newer)."}
    hint = constants.DNA_DB_NAME_HINTS.get(db_name, "This DNA version is not supported by MetaHuman for Maya.")
    return {"supported": False, "support_detail": f"{db_name or 'Unknown'} DNA. {hint}"}
