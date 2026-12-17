"""
Data fixes: channel_restore (scale changes and NaN/infinite values) and bone_length_restore
(stretching bones). They work on the raw local channels, because a broken value (a NaN scale, a
stretched offset) has no meaningful world matrix to solve from.

Every fix has the signature ``fix(scene, frames, nodes, params)`` (see fixes.py).
"""

from .. import math_utils
from . import body_solvers
from . import solvers
from .fixes_common import add_key_result
from .fixes_common import build_result
from .fixes_common import require_nodes

CHANNEL_NAMES = ("translate", "rotate", "scale")
CHANNEL_GROUPS = {"scale": ("scale",), "translate": ("translate",), "rotate": ("rotate",),
                  "all": CHANNEL_NAMES}
# Allowed difference from the rest value before a channel counts as changed: relative for scale,
# scene units for translate, degrees for rotate.
CHANGE_TOLERANCES = {"scale": 0.005, "translate": 1e-4, "rotate": 1e-3}


def get_ancestors(scene, node_path):
    """Lists a node and its parents, the node first.

    Args:
        scene (RepairScene): Scene access.
        node_path (str): Node path.

    Returns:
        list: Node paths up to the top node.
    """
    chain = []
    current = node_path
    while current and current not in chain:
        chain.append(current)
        current = scene.get_parent(current)
    return chain


def get_clip_range(scene):
    """Gets the playback range as whole frames.

    Args:
        scene (RepairScene): Scene access.

    Returns:
        tuple: (start, end).
    """
    clip_start, clip_end = scene.host.get_time_range("playback")
    return int(round(clip_start)), int(round(clip_end))


def find_channel_sources(scene, node_paths, channels, span, only_invalid):
    """Finds the nodes whose own channels break inside a span.

    A report names every node whose world transform broke, so a NaN scale on a hand is also reported
    on its fingers. Only the hand's own channel is broken, so the reported nodes and their parents
    are searched for channels that are not finite (or move away from their rest value) in the span.

    Args:
        scene (RepairScene): Scene access.
        node_paths (list): Reported nodes.
        channels (tuple): Channel names to inspect.
        span (tuple): (start, end) frames.
        only_invalid (bool): Only NaN/infinite values count (not changed values).

    Returns:
        list: (node path, channel, values over the clip, rest values, broken clip indexes) tuples.
    """
    clip_start, clip_end = get_clip_range(scene)
    span_indexes = set(range(int(span[0]) - clip_start, int(span[1]) - clip_start + 1))
    candidates = []
    for node_path in node_paths:
        for candidate in get_ancestors(scene, node_path):
            if candidate not in candidates:
                candidates.append(candidate)
    sources = []
    for candidate in candidates:
        for channel in channels:
            values = scene.host.get_channel_values(candidate, channel, clip_start, clip_end)
            rest = body_solvers.get_rest_values(values)
            if rest is None:
                continue
            if only_invalid:
                broken = [index for index, value in enumerate(values) if not body_solvers.is_finite_vector(value)]
            else:
                broken = body_solvers.find_deviating_frames(values, rest, CHANGE_TOLERANCES[channel],
                                                            relative=channel == "scale")
            if span_indexes & set(broken):
                sources.append((candidate, channel, values, rest, broken))
    return sources


def add_guard_indexes(indexes, values):
    """Adds the unchanged frames just outside each keyed run.

    A channel that had no keys would otherwise hold the first or last changed value over the
    rest of the clip; keying the neighbors with their own values keeps the edit local.

    Args:
        indexes (list): Keyed indexes.
        values (list): Original values per index.

    Returns:
        list: Sorted indexes including the finite neighbors.
    """
    keyed = set(indexes)
    for index in list(keyed):
        for neighbor in (index - 1, index + 1):
            if 0 <= neighbor < len(values) and neighbor not in keyed:
                if body_solvers.is_finite_vector(values[neighbor]):
                    keyed.add(neighbor)
    return sorted(keyed)


def get_broken_runs(broken, span_indexes):
    """Keeps the runs of broken frames that touch the span.

    Args:
        broken (list): Broken clip indexes.
        span_indexes (set): Clip indexes of the span.

    Returns:
        list: [start, end] index runs.
    """
    runs = math_utils.indexes_to_spans(set(broken))
    return [list(run) for run in runs if span_indexes & set(range(run[0], run[1] + 1))]


def channel_restore(scene, frames, nodes, params):
    """Puts broken channels back: scale to its rest value, NaN/infinite values bridged from good frames.

    The reported nodes and their parents are searched for the node whose own channel breaks inside
    the span (see find_channel_sources), so the source is repaired instead of every child.

    Args:
        scene (RepairScene): Scene access.
        frames (tuple): (start, end) frames.
        nodes (list): Reported nodes (names, labels, or role keys).
        params (dict): channels, only_invalid, replace_driver, blend.

    Returns:
        dict: Fix result with a "sources" entry.
    """
    channel_key = str(params.get("channels") or "scale").lower()
    if channel_key not in CHANNEL_GROUPS:
        raise ValueError(f'channels must be one of {", ".join(CHANNEL_GROUPS)}, not "{channel_key}".')
    node_paths = require_nodes(scene, nodes, "channel_restore")
    only_invalid = bool(params.get("only_invalid", False))
    blend = max(0, int(params.get("blend", 2)))
    clip_start, clip_end = get_clip_range(scene)
    span_indexes = set(range(int(frames[0]) - clip_start, int(frames[1]) - clip_start + 1))
    result = build_result(frames, [])
    result["sources"] = []
    for node_path, channel, values, rest, broken in find_channel_sources(
            scene, node_paths, CHANNEL_GROUPS[channel_key], frames, only_invalid):
        runs = get_broken_runs(broken, span_indexes)
        indexes = sorted(set(index for run in runs for index in range(run[0], run[1] + 1)))
        if channel == "scale" and not only_invalid:
            target = [rest] * len(values)
        else:
            target = body_solvers.bridge_channel(values, indexes)
        weights = [0.0] * len(values)
        for run in runs:
            run_weights = solvers.build_blend_weights(len(values), run[0], run[1], blend)
            weights = [max(weight, run_weight) for weight, run_weight in zip(weights, run_weights)]
        blended = body_solvers.blend_channel(values, target, weights)
        keyed = [index for index, weight in enumerate(weights) if weight > 0.0]
        if not keyed:
            continue
        keyed = add_guard_indexes(keyed, values)
        key_result = scene.host.key_channel_values(
            node_path, channel, [clip_start + index for index in keyed], [blended[index] for index in keyed],
            replace_driver=bool(params.get("replace_driver", False)))
        add_key_result(result, key_result)
        if key_result.get("keys"):
            result["nodes"].append(node_path)
            result["sources"].append(f"{node_path.split('|')[-1]}.{channel}")
    if not result["sources"]:
        result["warnings"].append(f"No broken {channel_key} channel found on the reported nodes or their parents "
                                  f"in {frames[0]}-{frames[1]}.")
    return result


def resolve_bone_child(scene, label):
    """Gets the child joint of a bone label such as "LeftArm (left_arm) > LeftForeArm (left_forearm)".

    Args:
        scene (RepairScene): Scene access.
        label (str): Bone label, or a plain node name/role (the child).

    Returns:
        str: Child node path.
    """
    return scene.resolve_node(str(label).split(" > ")[-1])


def bone_length_restore(scene, frames, nodes, params):
    """Gives stretched bones their rest length back, keeping each bone's direction.

    The rest length is the median length of the child's local offset over the clip (the same
    reference the bone_length_changes check uses).

    Args:
        scene (RepairScene): Scene access.
        frames (tuple): (start, end) frames.
        nodes (list): Child joints, or bone labels such as "LeftArm > LeftForeArm".
        params (dict): blend, tolerance.

    Returns:
        dict: Fix result.
    """
    if not nodes:
        raise ValueError('bone_length_restore needs "nodes" (the stretched bones or their child joints).')
    children = list(dict.fromkeys(resolve_bone_child(scene, label) for label in nodes))
    blend = max(0, int(params.get("blend", 3)))
    tolerance = max(0.0, float(params.get("tolerance", 0.005)))
    clip_start, clip_end = get_clip_range(scene)
    span_start, span_end = int(frames[0]) - clip_start, int(frames[1]) - clip_start
    result = build_result(frames, [])
    for child in children:
        values = scene.host.get_channel_values(child, "translate", clip_start, clip_end)
        lengths = [math_utils.length(value) for value in values if body_solvers.is_finite_vector(value)]
        if not lengths:
            continue
        rest_length = math_utils.median(lengths)
        if rest_length <= 1e-9:
            continue
        weights = solvers.build_blend_weights(len(values), max(0, span_start), min(len(values) - 1, span_end), blend)
        stretched = [index for index, (value, weight) in enumerate(zip(values, weights))
                     if weight > 0.0 and body_solvers.is_finite_vector(value)
                     and abs(math_utils.length(value) - rest_length) > tolerance * rest_length]
        if not stretched:
            continue
        indexes = [index for index in range(min(stretched), max(stretched) + 1)
                   if body_solvers.is_finite_vector(values[index])]
        keyed, new_values = [], []
        for index in add_guard_indexes(indexes, values):
            restored = body_solvers.restore_length(values[index], rest_length)
            keyed.append(clip_start + index)
            new_values.append(math_utils.lerp(values[index], restored, weights[index]))
        add_key_result(result, scene.host.key_channel_values(child, "translate", keyed, new_values))
        result["nodes"].append(child)
    if not result["nodes"]:
        result["warnings"].append(f"No stretched bone found in {frames[0]}-{frames[1]}.")
    return result
