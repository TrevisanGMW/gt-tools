"""Hand rotation repair using clip-relative wrist measurements."""

from .. import checks_limits
from . import transform_math
from .fixes_common import build_result
from .fixes_contact import build_motion_data
from .fixes_joint_limits import apply_regions, plan_joint_cleanup as plan_wrist_cleanup


def wrist_cleanup(scene, frames, nodes, params):
    """Keys only hand rotation inside fully contained suspect regions.

    Args:
        scene (RepairScene): Scene access.
        frames (tuple): Inclusive permitted range.
        nodes (list): Requested hand roles or paths, empty for both.
        params (dict): Maximum repair duration in seconds.

    Returns:
        dict: Applied keys and frame ranges per hand.
    """
    result = build_result(frames, [])
    result["notes"] = []
    if not scene.roles:
        return result
    data = build_motion_data(scene)
    for side in checks_limits.SIDES:
        paths = checks_limits.get_part_paths(data, side, checks_limits.ARM_PARTS)
        if not paths:
            continue
        _, forearm, hand = paths
        if nodes and hand not in nodes and f"{side}_hand" not in nodes:
            continue
        if scene.get_parent(hand) != forearm:
            continue
        local = [transform_math.local_from_world(child, parent)
                 for child, parent in zip(data.get_matrices(hand), data.get_matrices(forearm))]
        rotations = [transform_math.matrix_to_quaternion(matrix) for matrix in local]
        values = checks_limits.measure_wrist_excursion(data, side)
        regions = plan_wrist_cleanup(values, rotations, data.fps, float(params.get("max_seconds", 1.0)))
        apply_regions(scene, result, hand, frames, data.start_frame, local, regions)
    return result
