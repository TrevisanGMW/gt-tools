"""
Glitch fix: glitch_cleanup rebuilds frames that jump off a joint's own motion curve (see rotation_glitches).

Every fix has the signature ``fix(scene, frames, nodes, params)`` (see fixes.py).
"""

from . import rotation_glitches
from .fixes_common import add_key_result
from .fixes_common import build_result
from .fixes_common import key_local_series
from .fixes_common import require_nodes
from .fixes_common import sample_local_series
from .fixes_data import get_ancestors
from .fixes_data import get_clip_range

# Frames sampled past the span on each side, so regions at the span edges have clean anchors.
GLITCH_CONTEXT_FRAMES = 10


def get_glitch_nodes(scene, nodes):
    """Resolves the joints to clean, parents first.

    Args:
        scene (RepairScene): Scene access.
        nodes (list): Names, labels, or role keys. Empty = every joint with a skeleton role.

    Returns:
        list: Node paths, parents before children.
    """
    if nodes:
        node_paths = require_nodes(scene, nodes, "glitch_cleanup")
    else:
        node_paths = list(dict.fromkeys(scene.roles.values()))
    if not node_paths:
        raise ValueError('The "glitch_cleanup" fix needs "nodes" or a skeleton template with roles.')
    return sorted(node_paths, key=lambda node_path: len(get_ancestors(scene, node_path)))


def glitch_cleanup(scene, frames, nodes, params):
    """Rebuilds the frames where joints jump off their own motion curve and come back.

    A frame whose rotation sits more than ``min_angle`` degrees (and ``factor`` times the joint's
    median) from the average of its neighbors is a glitch. Glitches up to ``merge_frames`` apart join
    one region, padded by ``padding`` frames, and the region is rebuilt with a smooth curve from the
    clean frames around it. Regions longer than ``max_seconds`` are left alone (likely real motion).

    Args:
        scene (RepairScene): Scene access.
        frames (tuple): (start, end) frames scanned.
        nodes (list): Joints to clean (empty = every joint with a skeleton role).
        params (dict): min_angle, factor, radius, merge_frames, padding, max_seconds, passes.

    Returns:
        dict: Fix result with "notes" (regions per joint) and "glitch_frames" (count before).
    """
    start_frame, end_frame = int(frames[0]), int(frames[1])
    clip_start, clip_end = get_clip_range(scene)
    window_start = max(clip_start, start_frame - GLITCH_CONTEXT_FRAMES)
    window_end = min(clip_end, end_frame + GLITCH_CONTEXT_FRAMES)
    max_frames = max(1, int(round(float(params.get("max_seconds", 1.0)) * scene.host.get_fps())))
    result = build_result(frames, [])
    result["notes"] = []
    result["glitch_frames"] = 0
    for node_path in get_glitch_nodes(scene, nodes):
        # Sampled per node, after the parents were rebuilt, so a parent's glitch is not seen twice.
        data = sample_local_series(scene, [node_path], window_start, window_end)[node_path]
        changes, regions = rotation_glitches.plan_glitch_cleanup(
            data["quaternions"], start_frame - window_start, end_frame - window_start,
            min_angle=float(params.get("min_angle", 15.0)), factor=float(params.get("factor", 6.0)),
            radius=int(params.get("radius", 2)), merge_frames=int(params.get("merge_frames", 3)),
            padding=int(params.get("padding", 2)), max_frames=max_frames, passes=int(params.get("passes", 2)))
        if not changes:
            continue
        quaternions = list(data["quaternions"])
        for index, quaternion in changes.items():
            quaternions[index] = quaternion
        add_key_result(result, key_local_series(scene, node_path, window_start, sorted(changes),
                                                data["matrices"], quaternions, data["positions"], ("rotate",)))
        result["nodes"].append(node_path)
        name = node_path.split("|")[-1]
        result["notes"].extend(f"{name}: rebuilt {first + window_start}-{last + window_start}"
                               for first, last in regions)
    if not result["nodes"]:
        result["warnings"].append(f"No glitch found at {start_frame}-{end_frame}.")
    return result


def count_scene_glitches(scene, nodes, frames, params):
    """Counts glitch frames of joints over a span without changing anything.

    Args:
        scene (RepairScene): Scene access.
        nodes (list): Joints (empty = every joint with a skeleton role).
        frames (tuple): (start, end) frames.
        params (dict): min_angle, factor, radius.

    Returns:
        int: Glitch frames summed over the joints.
    """
    node_paths = get_glitch_nodes(scene, nodes)
    series = sample_local_series(scene, node_paths, int(frames[0]), int(frames[1]))
    return sum(rotation_glitches.count_glitch_frames(
        series[node_path]["quaternions"], float(params.get("min_angle", 15.0)), float(params.get("factor", 6.0)),
        int(params.get("radius", 2))) for node_path in node_paths)

