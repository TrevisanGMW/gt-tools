"""Plan small step arcs and bounded corrections to planted feet in Y-up world space."""

import math

from .. import math_utils
from . import solvers


def step_arcs(tracks, spans, reference, fps, clearance):
    """Separates short travelling steps within a reported stance before locking it.

    Args:
        tracks (list): Ankle, heel and toe world position series.
        spans (list): Inclusive contact ranges in sample indexes.
        reference (float): Leg length.
        fps (float): Sample rate.
        clearance (float): Maximum lift as a fraction of leg length.

    Returns:
        dict: Sample indexes to vertical displacement vectors.
    """
    count = len(tracks[0])
    if not spans or count < 3 or not clearance:
        return {}
    floors = [math_utils.percentile([point[1] for point in track], 0.1) for track in tracks]
    moving = []
    for index in range(count):
        first, last = max(0, index - 1), min(count - 1, index + 1)
        # The slowest marker stays nearly still during a genuine toe or heel pivot.
        distance = min(math_utils.planar_distance(track[first], track[last]) for track in tracks)
        moving.append(distance * fps > 0.4 * reference)
    lifts = {}
    margin = max(2, round(fps * 0.13))
    for start, end in math_utils.find_runs(moving):
        if end - start > 0.65 * fps or not any(low <= end and high >= start for low, high in spans):
            continue
        first, last = max(0, start - 1), min(count - 1, end + 1)
        travel = min(math_utils.planar_distance(track[first], track[last]) for track in tracks)
        if travel < 0.035 * reference:
            continue
        lowest = min(track[index][1] - floor for track, floor in zip(tracks, floors)
                     for index in range(start, end + 1))
        if lowest >= 0.035 * reference:
            continue
        peak = min(reference * clearance, travel * 0.45)
        first, last = max(0, start - margin), min(count - 1, end + margin)
        for index in range(first + 1, last):
            offset = peak * math.sin(math.pi * (index - first) / (last - first)) ** 2
            lifts[index] = max(lifts.get(index, 0.0), offset)
    return {index: (0.0, lift, 0.0) for index, lift in lifts.items() if lift > 1e-6 * reference}


def stance_offsets(markers, stances, limit, strength, blend):
    """Pulls each stance toward its median sole position without freezing foot roll.

    Args:
        markers (dict): World position series by marker name.
        stances (dict): Inclusive index pairs mapped to a sole marker.
        limit (float): Maximum planar displacement in scene units.
        strength (float): Fraction of drift removed before limiting displacement.
        blend (int): Number of transition samples on each side.

    Returns:
        dict: Sample indexes to horizontal correction vectors.
    """
    changes = {}
    for (start, end), marker in sorted(stances.items()):
        track = markers[marker]
        center = [math_utils.percentile([point[axis] for point in track[start:end + 1]], 0.5) for axis in (0, 2)]
        for index in range(max(0, start - blend), min(len(track), end + blend + 1)):
            nearest = max(start, min(end, index))
            weight = math_utils.smoothstep(1.0 - abs(index - nearest) / (blend + 1))
            if index in changes and changes[index][0] >= weight:
                continue
            delta_x = center[0] - track[nearest][0]
            delta_z = center[1] - track[nearest][2]
            gain = weight * min(strength, limit / max(1e-9, math.hypot(delta_x, delta_z)))
            changes[index] = (weight, (delta_x * gain, 0.0, delta_z * gain))
    return {index: vector for index, (_, vector) in changes.items()}


def hover_offsets(tracks, spans, reference, fps):
    """Eases the pelvis down only where both soles have clearance during a short hover.

    Args:
        tracks (list): Foot, toe and heel positions for both sides.
        spans (list): Brief hover intervals in sample indexes, excluding detected jumps.
        reference (float): Leg length.
        fps (float): Sample rate.

    Returns:
        dict: Sample indexes to positive downward distances.
    """
    if not spans:
        return {}
    floors = [math_utils.percentile([point[1] for point in track], 0.1) for track in tracks]
    count = len(tracks[0])
    offsets = [(0.0, 0.0, 0.0)] * count
    blend = max(1, round(fps / 6))
    for start, end in spans:
        if end - start > fps * 0.5:
            continue
        for index in range(max(start - blend, 0), min(count, end + blend + 1)):
            clearance = min(track[index][1] - floor for track, floor in zip(tracks, floors))
            weight = math_utils.smoothstep(1.0 - max(start - index, index - end, 0) / (blend + 1))
            drop = min(0.035 * reference, max(0.0, clearance) * 0.75) * weight
            offsets[index] = (max(offsets[index][0], drop), 0.0, 0.0)
    smooth = solvers.smooth_vectors(offsets, max(1, round(fps * 0.1)))
    return {index: point[0] for index, point in enumerate(smooth) if point[0] > 1e-5 * reference}
