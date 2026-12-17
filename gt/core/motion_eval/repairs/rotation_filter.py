"""
Pure low-pass filters for motion: a zero-phase Butterworth filter on rotations and vectors.

Captured motion often shakes a little on every frame (hands, feet, the root). The shake is small on
each joint but adds up along a limb, so a hand trembles by a centimeter or more even though no
joint ever pops. A low-pass filter removes it: a second-order Butterworth filter is run forward and
then backward (zero phase, so the motion is not delayed). Rotations are filtered as quaternions
(signs aligned first, normalized after), so there are no Euler flips.
"""

import math

from . import rotation_glitches
from . import transform_math

# Frames mirrored at each end so the filter does not pull the first and last frames.
EDGE_PADDING = 15


def get_butterworth_coefficients(cutoff, fps):
    """Builds a second-order low-pass Butterworth filter.

    Args:
        cutoff (float): Cutoff frequency in Hz (clamped below half the frame rate).
        fps (float): Frames per second.

    Returns:
        tuple: (b, a) coefficients, each three values (a[0] is 1).
    """
    cutoff = min(float(cutoff), float(fps) * 0.45)
    warped = math.tan(math.pi * cutoff / float(fps))
    root2 = math.sqrt(2.0)
    norm = 1.0 / (1.0 + root2 * warped + warped * warped)
    gain = warped * warped * norm
    return ((gain, 2.0 * gain, gain),
            (1.0, 2.0 * (warped * warped - 1.0) * norm, (1.0 - root2 * warped + warped * warped) * norm))


def run_filter(values, coefficients):
    """Runs a second-order filter forward over values (starting at rest on the first value).

    Args:
        values (list): Numbers.
        coefficients (tuple): (b, a) from get_butterworth_coefficients.

    Returns:
        list: Filtered numbers.
    """
    b_values, a_values = coefficients
    output = []
    for index, value in enumerate(values):
        previous = values[index - 1] if index >= 1 else values[0]
        before_previous = values[index - 2] if index >= 2 else values[0]
        out_previous = output[index - 1] if index >= 1 else values[0]
        out_before = output[index - 2] if index >= 2 else values[0]
        output.append(b_values[0] * value + b_values[1] * previous + b_values[2] * before_previous
                      - a_values[1] * out_previous - a_values[2] * out_before)
    return output


def filter_zero_phase(values, cutoff, fps):
    """Low-pass filters numbers forward and backward (no delay), mirroring the ends.

    Args:
        values (list): Numbers per frame.
        cutoff (float): Cutoff frequency in Hz.
        fps (float): Frames per second.

    Returns:
        list: Filtered numbers (same length).
    """
    if len(values) < 3:
        return list(values)
    coefficients = get_butterworth_coefficients(cutoff, fps)
    padding = min(EDGE_PADDING, len(values) - 1)
    head = [2.0 * values[0] - values[index] for index in range(padding, 0, -1)]
    tail = [2.0 * values[-1] - values[-1 - index] for index in range(1, padding + 1)]
    forward = run_filter(head + list(values) + tail, coefficients)
    backward = run_filter(forward[::-1], coefficients)[::-1]
    return backward[padding:padding + len(values)]


def filter_vectors(vectors, cutoff, fps):
    """Low-pass filters vectors component by component.

    Args:
        vectors (list): Three-value vectors per frame.
        cutoff (float): Cutoff frequency in Hz.
        fps (float): Frames per second.

    Returns:
        list: Filtered vectors as tuples.
    """
    components = [filter_zero_phase([float(vector[axis]) for vector in vectors], cutoff, fps) for axis in range(3)]
    return [tuple(components[axis][index] for axis in range(3)) for index in range(len(vectors))]


def filter_quaternions(quaternions, cutoff, fps):
    """Low-pass filters rotations (signs aligned, components filtered, normalized).

    Args:
        quaternions (list): Quaternions per frame.
        cutoff (float): Cutoff frequency in Hz.
        fps (float): Frames per second.

    Returns:
        list: Filtered unit quaternions.
    """
    aligned = rotation_glitches.align_series(quaternions)
    components = [filter_zero_phase([quaternion[axis] for quaternion in aligned], cutoff, fps) for axis in range(4)]
    return [transform_math.normalize_quaternion(tuple(components[axis][index] for axis in range(4)))
            for index in range(len(aligned))]


def get_blend_weights(count, first, last, blend):
    """Gets how much of the filtered motion each frame takes, ramping in and out at the span edges.

    Args:
        count (int): Frames in the window.
        first (int): First frame index of the span.
        last (int): Last frame index of the span.
        blend (int): Frames used to ramp at each edge (inside the span).

    Returns:
        dict: Frame index to weight (0 to 1) for the frames inside the span.
    """
    weights = {}
    for index in range(max(0, first), min(count - 1, last) + 1):
        distance = min(index - first, last - index) + 1
        weights[index] = 1.0 if blend < 1 else min(1.0, distance / float(blend + 1))
    return weights


def measure_shake(vectors, cutoff, fps):
    """Measures how far positions shake around their own low-passed path.

    Args:
        vectors (list): Positions per frame.
        cutoff (float): Cutoff frequency in Hz of the smooth path.
        fps (float): Frames per second.

    Returns:
        list: Distance per frame.
    """
    smooth = filter_vectors(vectors, cutoff, fps)
    return [math.sqrt(sum((float(value) - smooth_value) ** 2 for value, smooth_value in zip(vector, smoothed)))
            for vector, smoothed in zip(vectors, smooth)]
