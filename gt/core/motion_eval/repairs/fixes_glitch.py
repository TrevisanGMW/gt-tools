"""
Glitch fixes: glitch_cleanup rebuilds frames that jump off a joint's own motion curve (see
rotation_glitches), and noise_filter low-pass filters the fine shake left on every frame (see
rotation_filter).

Every fix has the signature ``fix(scene, frames, nodes, params)`` (see fixes.py).
"""

import math

from . import rotation_filter
from . import rotation_glitches
from . import transform_math
from .fixes_common import add_key_result
from .fixes_common import build_result
from .fixes_common import get_parent_matrices
from .fixes_common import key_local_series
from .fixes_common import require_nodes
from .fixes_common import sample_local_series
from .fixes_data import get_ancestors
from .fixes_data import get_clip_range

# Frames sampled past the span on each side, so regions at the span edges have clean anchors.
GLITCH_CONTEXT_FRAMES = 10
# Frames sampled past the span on each side for the filter (it needs motion on both sides).
FILTER_CONTEXT_FRAMES = 20
# Local translations that move less than this (scene units) are bone offsets: only rotations are filtered.
MOVING_TRANSLATION = 1e-3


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


def get_translation_spread(positions):
    """Measures how much a local translation moves over the frames.

    Args:
        positions (list): Local translation per frame.

    Returns:
        float: Largest distance from the first frame.
    """
    first = positions[0]
    return max(math.sqrt(sum((value - origin) ** 2 for value, origin in zip(position, first)))
               for position in positions)


def get_parent_chain(scene, node_paths):
    """Lists nodes and all their ancestors, parents before children.

    Args:
        scene (RepairScene): Scene access.
        node_paths (list): Node paths.

    Returns:
        list: Node paths.
    """
    chain = []
    for node_path in node_paths:
        for ancestor in reversed(get_ancestors(scene, node_path)):
            if ancestor not in chain:
                chain.append(ancestor)
    return chain


def filter_world_rotations(scene, node_paths, window_start, window_end, cutoff):
    """Low-pass filters the world orientations of joints and returns the local rotations that give them.

    Filtering local rotations one joint at a time can add shake: mocap noise on a parent and a child
    often cancels in world space (a clavicle twitch the upper arm undoes), and smoothing one side of
    the pair breaks the balance. Filtering world orientations keeps every bone's direction smooth, so
    the joint positions (built from constant bone lengths) are smooth too.

    Args:
        scene (RepairScene): Scene access.
        node_paths (list): Joints filtered (parents first).
        window_start (int): First frame.
        window_end (int): Last frame.
        cutoff (float): Cutoff frequency in Hz.

    Returns:
        dict: Node path to new local rotations per window index.
    """
    fps = float(scene.host.get_fps())
    chain = get_parent_chain(scene, node_paths)
    matrices, parents = scene.sample(chain, window_start, window_end)
    frame_count = window_end - window_start + 1
    selected = set(node_paths)
    new_worlds = {}
    for node_path in chain:
        originals = matrices[node_path]
        parent_path = parents.get(node_path)
        if node_path in selected:
            world_rotations = [transform_math.matrix_to_quaternion(matrix) for matrix in originals]
            filtered = rotation_filter.filter_quaternions(world_rotations, cutoff, fps)
            new_worlds[node_path] = [transform_math.replace_rotation(matrix, rotation)
                                     for matrix, rotation in zip(originals, filtered)]
        elif parent_path in new_worlds:
            # An unfiltered joint between filtered ones keeps its local rotation and follows its parent.
            new_worlds[node_path] = [
                transform_math.world_from_local(transform_math.local_from_world(matrix, old_parent), new_parent)
                for matrix, old_parent, new_parent in zip(originals, matrices[parent_path], new_worlds[parent_path])]
    rotations = {}
    for node_path in node_paths:
        parent_path = parents.get(node_path)
        parent_matrices = new_worlds.get(parent_path) or get_parent_matrices(matrices, parent_path, frame_count)
        rotations[node_path] = [transform_math.matrix_to_quaternion(transform_math.local_from_world(world, parent))
                                for world, parent in zip(new_worlds[node_path], parent_matrices)]
    return rotations


def noise_filter(scene, frames, nodes, params):
    """Low-pass filters the rotations (and moving translations, such as the root's) of joints.

    A zero-phase Butterworth filter removes the fine shake that adds up along limbs (trembling
    hands and feet) without delaying the motion. ``cutoff`` (Hz) sets how much is removed: lower
    values smooth more and soften fast motion more. ``space`` "world" (default) filters each
    joint's world orientation (see filter_world_rotations); "local" filters local rotations. The
    filtered motion ramps in and out over ``blend`` frames at the span edges.

    Args:
        scene (RepairScene): Scene access.
        frames (tuple): (start, end) frames filtered.
        nodes (list): Joints (empty = every joint with a skeleton role).
        params (dict): cutoff, blend, translate, space.

    Returns:
        dict: Fix result with "notes" (largest change per joint).
    """
    start_frame, end_frame = int(frames[0]), int(frames[1])
    clip_start, clip_end = get_clip_range(scene)
    window_start = max(clip_start, start_frame - FILTER_CONTEXT_FRAMES)
    window_end = min(clip_end, end_frame + FILTER_CONTEXT_FRAMES)
    fps = float(scene.host.get_fps())
    cutoff = float(params.get("cutoff", 8.0))
    if cutoff <= 0.0:
        raise ValueError('noise_filter "cutoff" must be above 0 Hz.')
    blend = int(params.get("blend", 4))
    # No ramp at the clip ends: the filter mirrors the motion there, so the ends are filtered fully.
    first = start_frame - window_start if start_frame > clip_start else -(blend + 1)
    last = end_frame - window_start if end_frame < clip_end else window_end - window_start + blend + 1
    weights = rotation_filter.get_blend_weights(window_end - window_start + 1, first, last, blend)
    space = str(params.get("space", "world")).lower()
    if space not in ("world", "local"):
        raise ValueError(f'noise_filter "space" must be "world" or "local", not "{space}".')
    node_paths = get_glitch_nodes(scene, nodes)
    series = sample_local_series(scene, node_paths, window_start, window_end)
    world_rotations = (filter_world_rotations(scene, node_paths, window_start, window_end, cutoff)
                       if space == "world" else {})
    result = build_result(frames, [])
    result["notes"] = []
    for node_path in node_paths:
        data = series[node_path]
        filtered = world_rotations.get(node_path) or rotation_filter.filter_quaternions(data["quaternions"],
                                                                                       cutoff, fps)
        aligned = rotation_glitches.align_series(data["quaternions"])
        quaternions = list(data["quaternions"])
        largest = 0.0
        for index, weight in weights.items():
            target = transform_math.align_quaternion(filtered[index], aligned[index])
            quaternions[index] = transform_math.slerp(aligned[index], target, weight)
            largest = max(largest, rotation_glitches.get_quaternion_angle(aligned[index], quaternions[index]))
        channels = ("rotate",)
        positions = list(data["positions"])
        if params.get("translate", True) and get_translation_spread(positions) > MOVING_TRANSLATION:
            smooth = rotation_filter.filter_vectors(positions, cutoff, fps)
            for index, weight in weights.items():
                positions[index] = tuple(value + (smooth_value - value) * weight
                                         for value, smooth_value in zip(positions[index], smooth[index]))
            channels = ("rotate", "translate")
        add_key_result(result, key_local_series(scene, node_path, window_start, sorted(weights), data["matrices"],
                                                quaternions, positions, channels))
        result["nodes"].append(node_path)
        result["notes"].append(f"{node_path.split('|')[-1]}: filtered (up to {largest:.1f} deg)")
    return result
