"""
MetaHuman DNA Calibration - Writes fitted joint and vertex positions into a new DNA file.

RigLogic rebuilds every joint from the DNA's neutral values, so a fitted face must be written into the DNA
(moving joints in Maya is not enough). Uses Epic's DNACalib bindings ("dnacalib2") from MetaHuman for Maya.

Pure Python (no Maya): the bindings are imported lazily.
"""

from gt.core.metahuman import dna_info
import logging
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def import_dnacalib_module():
    """Imports Epic's DNACalib bindings.

    Returns:
        module: The "dnacalib2" module.

    Raises:
        ImportError: When the MetaHuman for Maya package is not loaded.
    """
    try:
        import dnacalib2
    except ImportError as error:
        raise ImportError(
            "Epic's DNACalib bindings are not available. Set up the MetaHuman for Maya package first."
        ) from error
    return dnacalib2


def read_neutral_data(dna_path, mesh_names=None):
    """Reads neutral joint translations and mesh vertex positions from a DNA.

    Args:
        dna_path (str): DNA file path.
        mesh_names (list, optional): Meshes to read. All meshes when not provided.

    Returns:
        dict: Keys "joint_names" (list), "joint_translations" and "joint_rotations" (lists of [x, y, z]),
              "joint_parents" (list of int, -1 for roots) and "meshes" (dict mesh name to list of [x, y, z]).
    """
    reader = dna_info.open_reader(dna_path, "All")
    joint_count = reader.getJointCount()
    data = {
        "joint_names": [reader.getJointName(index) for index in range(joint_count)],
        "joint_translations": [list(reader.getNeutralJointTranslation(index)) for index in range(joint_count)],
        "joint_rotations": [list(reader.getNeutralJointRotation(index)) for index in range(joint_count)],
        "joint_parents": [],
        "meshes": {},
    }
    for index in range(joint_count):
        parent_index = reader.getJointParentIndex(index)
        data["joint_parents"].append(-1 if parent_index == index else parent_index)
    for mesh_index in range(reader.getMeshCount()):
        mesh_name = reader.getMeshName(mesh_index)
        if mesh_names and mesh_name not in mesh_names:
            continue
        xs = reader.getVertexPositionXs(mesh_index)
        ys = reader.getVertexPositionYs(mesh_index)
        zs = reader.getVertexPositionZs(mesh_index)
        data["meshes"][mesh_name] = [[xs[index], ys[index], zs[index]] for index in range(len(xs))]
    del reader
    return data


def write_calibrated_dna(source_dna_path, output_dna_path, joint_translations=None, mesh_positions=None,
                         recalculate_lower_lods=True):
    """Writes a new DNA with new neutral joint translations and vertex positions.

    The source file is only read. Joint rotations, skin weights, blend shape deltas and RigLogic behavior are
    copied unchanged.

    Args:
        source_dna_path (str): DNA to start from.
        output_dna_path (str): DNA to write. Must be different from the source.
        joint_translations (dict, optional): Joint name to new local translation [x, y, z].
        mesh_positions (dict, optional): Mesh name to a full list of new vertex positions [[x, y, z], ...].
        recalculate_lower_lods (bool, optional): Rebuild lower LOD meshes from the edited LOD0 meshes.

    Returns:
        dict: Counts with keys "joints", "meshes" and "lower_lod_meshes", plus "warnings" (list).

    Raises:
        ValueError: When the output path is the source path or vertex counts don't match.
    """
    if os.path.normcase(os.path.abspath(source_dna_path)) == os.path.normcase(os.path.abspath(output_dna_path)):
        raise ValueError("The calibrated DNA must be written to a new file; the source DNA is never overwritten.")
    dna = dna_info.import_dna_module()
    dnacalib2 = import_dnacalib_module()
    reader = dna_info.open_reader(source_dna_path, "All")
    calibrated = dnacalib2.DNACalibDNAReader(reader)
    result = {"joints": 0, "meshes": 0, "lower_lod_meshes": 0, "warnings": []}
    if joint_translations:
        joint_names = [reader.getJointName(index) for index in range(reader.getJointCount())]
        xs, ys, zs = [], [], []
        for index, joint_name in enumerate(joint_names):
            translation = joint_translations.get(joint_name) or list(reader.getNeutralJointTranslation(index))
            xs.append(float(translation[0]))
            ys.append(float(translation[1]))
            zs.append(float(translation[2]))
        command = dnacalib2.SetNeutralJointTranslationsCommand()
        command.setTranslations(xs, ys, zs)
        command.run(calibrated)
        result["joints"] = len(joint_translations)
    mesh_indices = {reader.getMeshName(index): index for index in range(reader.getMeshCount())}
    for mesh_name, positions in (mesh_positions or {}).items():
        mesh_index = mesh_indices.get(mesh_name)
        if mesh_index is None:
            result["warnings"].append(f'Mesh "{mesh_name}" is not in the DNA. Skipped.')
            continue
        old_xs = reader.getVertexPositionXs(mesh_index)
        old_ys = reader.getVertexPositionYs(mesh_index)
        old_zs = reader.getVertexPositionZs(mesh_index)
        if len(old_xs) != len(positions):
            raise ValueError(
                f'Vertex count mismatch for "{mesh_name}": DNA has {len(old_xs)}, received {len(positions)}.'
            )
        delta_xs = [float(position[0]) - old_xs[index] for index, position in enumerate(positions)]
        delta_ys = [float(position[1]) - old_ys[index] for index, position in enumerate(positions)]
        delta_zs = [float(position[2]) - old_zs[index] for index, position in enumerate(positions)]
        command = dnacalib2.SetVertexPositionsCommand()
        command.setMeshIndex(mesh_index)
        command.setPositions(delta_xs, delta_ys, delta_zs)
        command.setOperation(dnacalib2.VectorOperation_Add)
        command.run(calibrated)
        result["meshes"] += 1
        if recalculate_lower_lods:
            try:
                lod_command = dnacalib2.CalculateMeshLowerLODsCommand()
                lod_command.setMeshIndex(mesh_index)
                lod_command.run(calibrated)
                result["lower_lod_meshes"] += 1
            except Exception as error:
                result["warnings"].append(f'Lower LODs of "{mesh_name}" were not recalculated: {error}')
    os.makedirs(os.path.dirname(os.path.abspath(output_dna_path)), exist_ok=True)
    stream = dna.FileStream(output_dna_path, dna.FileStream.AccessMode_Write, dna.FileStream.OpenMode_Binary)
    writer = dna.BinaryStreamWriter(stream)
    writer.setFrom(calibrated)
    writer.write()
    if not dna.Status.isOk():
        raise IOError(f'Unable to write DNA "{output_dna_path}": {dna.Status.get().message}')
    del writer, stream, calibrated, reader
    return result
