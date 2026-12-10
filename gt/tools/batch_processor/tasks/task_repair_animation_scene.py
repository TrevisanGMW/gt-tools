"""
Batch Processor Repair Animation - Maya scene helpers

The apply/revert session lives in gt.core.motion_eval.repairs.session (shared with standalone
scripts); it is re-exported here for existing imports. This module adds the task's playback range
and scene writing helpers.

Maya is imported lazily so the task module stays importable outside Maya.
"""

import os
import sys

from gt.core.motion_eval.repairs.session import CHUNK_PREFIX  # noqa: F401 (re-export)
from gt.core.motion_eval.repairs.session import RepairSceneSession  # noqa: F401 (re-export)


def get_maya_cmds():
    """Imports maya.cmds lazily.

    Returns:
        module: maya.cmds.
    """
    import maya.cmds as cmds

    return cmds


def get_playback_range():
    """Gets the scene's playback range as whole frames.

    Returns:
        list: [start, end].
    """
    cmds = get_maya_cmds()
    return [int(round(cmds.playbackOptions(query=True, minTime=True))),
            int(round(cmds.playbackOptions(query=True, maxTime=True)))]


def write_scene(output_path):
    """Saves the open scene as a Maya scene, or exports it as FBX.

    Args:
        output_path (str): Destination (.ma, .mb, or .fbx).

    Raises:
        ValueError: For other extensions.
    """
    from gt.tools.batch_processor import batch_processor_maya

    extension = os.path.splitext(output_path)[1].lower()
    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.isdir(output_dir):
        os.makedirs(output_dir)
    if extension in (".ma", ".mb"):
        batch_processor_maya.save_scene(output_path, file_type=batch_processor_maya.get_maya_file_type(output_path))
        return
    if extension != ".fbx":
        raise ValueError(f"Repair Animation can only write .ma, .mb, or .fbx files: {output_path}")
    batch_processor_maya.load_plugin("fbxmaya")
    import gt.utils.fbx as utils_fbx

    with utils_fbx.FbxExporter(selection=False, key_reducer=False) as fbx:
        fbx.set_preferences_animation()
        fbx.export_file(path=output_path)
    sys.stdout.flush()
