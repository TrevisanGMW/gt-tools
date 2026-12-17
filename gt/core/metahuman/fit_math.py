"""
MetaHuman Fit Math - Similarity alignment and RBF warping used to fit a face to a custom mesh.

The fit has two layers:
    1. A similarity transform (uniform scale, rotation, translation) that lines up the landmarks as well as a
       rigid move can.
    2. An RBF (radial basis function) warp that bends space so every landmark lands exactly on its target.
       Points between landmarks move smoothly with them.

numpy only (bundled with Maya). No Maya imports.
"""

import numpy


def as_points(points):
    """Converts a list of points to a float array.

    Args:
        points (list or numpy.ndarray): Points as [[x, y, z], ...].

    Returns:
        numpy.ndarray: Array with shape (count, 3).
    """
    return numpy.asarray(points, dtype=float).reshape(-1, 3)


def solve_similarity(source_points, target_points, allow_scale=True):
    """Finds the similarity transform that best maps source points onto target points (Umeyama method).

    Args:
        source_points (list): Source points [[x, y, z], ...].
        target_points (list): Target points (same count and order).
        allow_scale (bool, optional): If False, the scale stays 1.

    Returns:
        tuple: (float, numpy.ndarray, numpy.ndarray) Scale, 3x3 rotation and translation.

    Raises:
        ValueError: With fewer than three point pairs.
    """
    source_array = as_points(source_points)
    target_array = as_points(target_points)
    if len(source_array) < 3 or len(source_array) != len(target_array):
        raise ValueError("At least three matching point pairs are needed.")
    source_mean = source_array.mean(axis=0)
    target_mean = target_array.mean(axis=0)
    source_centered = source_array - source_mean
    target_centered = target_array - target_mean
    covariance = target_centered.T @ source_centered / len(source_array)
    left_vectors, singular_values, right_vectors = numpy.linalg.svd(covariance)
    sign_matrix = numpy.eye(3)
    if numpy.linalg.det(left_vectors) * numpy.linalg.det(right_vectors) < 0:
        sign_matrix[2, 2] = -1.0
    rotation = left_vectors @ sign_matrix @ right_vectors
    scale = 1.0
    if allow_scale:
        source_variance = (source_centered ** 2).sum() / len(source_array)
        if source_variance > 0:
            scale = float(numpy.trace(numpy.diag(singular_values) @ sign_matrix) / source_variance)
    translation = target_mean - scale * rotation @ source_mean
    return scale, rotation, translation


def apply_similarity(points, scale, rotation, translation):
    """Applies a similarity transform.

    Args:
        points (list): Points [[x, y, z], ...].
        scale (float): Uniform scale.
        rotation (numpy.ndarray): 3x3 rotation.
        translation (numpy.ndarray): Translation.

    Returns:
        numpy.ndarray: Transformed points.
    """
    return scale * as_points(points) @ numpy.asarray(rotation).T + numpy.asarray(translation)


def _kernel(distances):
    """RBF kernel: phi(r) = r (biharmonic in 3D; smooth and stable without a radius setting).

    Args:
        distances (numpy.ndarray): Distances.

    Returns:
        numpy.ndarray: Kernel values.
    """
    return distances


def _pairwise_distances(points_a, points_b):
    """Computes the distance between every point of A and every point of B.

    Args:
        points_a (numpy.ndarray): Points (count_a, 3).
        points_b (numpy.ndarray): Points (count_b, 3).

    Returns:
        numpy.ndarray: Distances (count_a, count_b).
    """
    squared = (points_a ** 2).sum(axis=1)[:, None] + (points_b ** 2).sum(axis=1)[None, :] - 2.0 * points_a @ points_b.T
    return numpy.sqrt(numpy.maximum(squared, 0.0))


def solve_rbf(source_points, target_points, smoothing=0.0):
    """Solves an RBF warp (kernel + affine part) that maps source points onto target points.

    Args:
        source_points (list): Source points [[x, y, z], ...].
        target_points (list): Target points (same count and order).
        smoothing (float, optional): Regularization. 0 hits every target exactly; higher values relax noisy
                                     landmarks.

    Returns:
        dict: Warp with "centers", "weights" and "affine" arrays (see evaluate_rbf).
    """
    centers = as_points(source_points)
    targets = as_points(target_points)
    count = len(centers)
    kernel_matrix = _kernel(_pairwise_distances(centers, centers)) + numpy.eye(count) * float(smoothing)
    polynomial = numpy.hstack([numpy.ones((count, 1)), centers])
    system = numpy.zeros((count + 4, count + 4))
    system[:count, :count] = kernel_matrix
    system[:count, count:] = polynomial
    system[count:, :count] = polynomial.T
    right_side = numpy.zeros((count + 4, 3))
    right_side[:count] = targets
    solution = numpy.linalg.lstsq(system, right_side, rcond=None)[0]
    return {"centers": centers, "weights": solution[:count], "affine": solution[count:]}


def evaluate_rbf(warp, points, chunk_size=20000):
    """Moves points through an RBF warp.

    Args:
        warp (dict): Result of solve_rbf.
        points (list): Points to move [[x, y, z], ...].
        chunk_size (int, optional): Points per batch (limits memory on dense meshes).

    Returns:
        numpy.ndarray: Moved points.
    """
    points_array = as_points(points)
    output = numpy.empty_like(points_array)
    for start in range(0, len(points_array), chunk_size):
        chunk = points_array[start:start + chunk_size]
        kernel_values = _kernel(_pairwise_distances(chunk, warp["centers"]))
        polynomial = numpy.hstack([numpy.ones((len(chunk), 1)), chunk])
        output[start:start + chunk_size] = kernel_values @ warp["weights"] + polynomial @ warp["affine"]
    return output


def solve_fit(source_points, target_points, smoothing=0.0):
    """Solves the full fit: similarity alignment, then an RBF warp for the remaining differences.

    Args:
        source_points (list): Landmark positions on the MetaHuman.
        target_points (list): Landmark positions on the custom mesh.
        smoothing (float, optional): RBF regularization (see solve_rbf).

    Returns:
        dict: Fit with "scale", "rotation", "translation" and "rbf".
    """
    scale, rotation, translation = solve_similarity(source_points, target_points)
    aligned_points = apply_similarity(source_points, scale, rotation, translation)
    rbf = solve_rbf(aligned_points, target_points, smoothing=smoothing)
    return {"scale": scale, "rotation": rotation, "translation": translation, "rbf": rbf}


def evaluate_fit(fit, points):
    """Moves points through a fit (similarity, then RBF).

    Args:
        fit (dict): Result of solve_fit.
        points (list): Points to move.

    Returns:
        numpy.ndarray: Moved points.
    """
    aligned_points = apply_similarity(points, fit["scale"], fit["rotation"], fit["translation"])
    return evaluate_rbf(fit["rbf"], aligned_points)


def predict_points(placed_source, placed_target, query_source):
    """Predicts where unplaced landmarks should go from the landmarks the user already placed.

    Uses a similarity transform, plus an RBF correction when enough landmarks are placed.

    Args:
        placed_source (list): MetaHuman positions of placed landmarks.
        placed_target (list): Custom mesh positions of placed landmarks.
        query_source (list): MetaHuman positions of landmarks to predict.

    Returns:
        numpy.ndarray: Predicted custom mesh positions.
    """
    scale, rotation, translation = solve_similarity(placed_source, placed_target)
    predicted = apply_similarity(query_source, scale, rotation, translation)
    if len(as_points(placed_source)) >= 6:
        aligned_placed = apply_similarity(placed_source, scale, rotation, translation)
        rbf = solve_rbf(aligned_placed, placed_target, smoothing=0.5)
        predicted = evaluate_rbf(rbf, predicted)
    return predicted


def smooth_offsets(offsets, neighbor_indices, neighbor_offsets, iterations=4, strength=0.5):
    """Smooths per-vertex offsets over mesh connectivity (Laplacian smoothing).

    Args:
        offsets (numpy.ndarray): Offsets (count, 3).
        neighbor_indices (numpy.ndarray): Flat neighbor vertex indices.
        neighbor_offsets (numpy.ndarray): Start index of each vertex's neighbors in neighbor_indices
                                          (length count + 1).
        iterations (int, optional): Smoothing passes.
        strength (float, optional): Blend toward the neighbor average per pass (0 to 1).

    Returns:
        numpy.ndarray: Smoothed offsets.
    """
    smoothed = numpy.array(offsets, dtype=float)
    counts = numpy.diff(neighbor_offsets)
    safe_counts = numpy.maximum(counts, 1)[:, None]
    owners = numpy.repeat(numpy.arange(len(counts)), counts)
    for _ in range(int(iterations)):
        sums = numpy.zeros_like(smoothed)
        numpy.add.at(sums, owners, smoothed[neighbor_indices])
        averages = sums / safe_counts
        averages[counts == 0] = smoothed[counts == 0]
        smoothed = smoothed + (averages - smoothed) * float(strength)
    return smoothed


def euler_xyz_to_matrix(rotation_degrees):
    """Builds a rotation matrix from XYZ Euler angles (Maya joint orient order, row-vector convention).

    Args:
        rotation_degrees (list): [x, y, z] rotation in degrees.

    Returns:
        numpy.ndarray: 3x3 rotation matrix (rows are the rotated axes).
    """
    angle_x, angle_y, angle_z = numpy.radians(numpy.asarray(rotation_degrees, dtype=float))
    cos_x, sin_x = numpy.cos(angle_x), numpy.sin(angle_x)
    cos_y, sin_y = numpy.cos(angle_y), numpy.sin(angle_y)
    cos_z, sin_z = numpy.cos(angle_z), numpy.sin(angle_z)
    rotation_x = numpy.array([[1, 0, 0], [0, cos_x, sin_x], [0, -sin_x, cos_x]])
    rotation_y = numpy.array([[cos_y, 0, -sin_y], [0, 1, 0], [sin_y, 0, cos_y]])
    rotation_z = numpy.array([[cos_z, sin_z, 0], [-sin_z, cos_z, 0], [0, 0, 1]])
    return rotation_x @ rotation_y @ rotation_z


def compute_world_transforms(local_translations, local_rotations, parent_indices):
    """Computes joint world positions and rotations from DNA neutral values (forward kinematics).

    Args:
        local_translations (list): Local translations [[x, y, z], ...].
        local_rotations (list): Local rotations in degrees [[x, y, z], ...] (joint orients).
        parent_indices (list): Parent joint index per joint (-1 for roots).

    Returns:
        tuple: (numpy.ndarray, numpy.ndarray) World positions (count, 3) and world rotations (count, 3, 3).
    """
    count = len(parent_indices)
    translations = as_points(local_translations)
    positions = numpy.zeros((count, 3))
    rotations = numpy.zeros((count, 3, 3))
    solved = [False] * count

    def solve(index):
        """Solves one joint after its parent.

        Args:
            index (int): Joint index.
        """
        if solved[index]:
            return
        local_rotation = euler_xyz_to_matrix(local_rotations[index])
        parent_index = parent_indices[index]
        if parent_index is None or parent_index < 0:
            rotations[index] = local_rotation
            positions[index] = translations[index]
        else:
            solve(parent_index)
            rotations[index] = local_rotation @ rotations[parent_index]
            positions[index] = translations[index] @ rotations[parent_index] + positions[parent_index]
        solved[index] = True

    for joint_index in range(count):
        solve(joint_index)
    return positions, rotations


def find_nearest_indices(query_points, reference_points, chunk_size=2000):
    """Finds the nearest reference point index for each query point (brute force, chunked).

    Args:
        query_points (list): Points to look up.
        reference_points (list): Candidate points.
        chunk_size (int, optional): Query points per batch.

    Returns:
        tuple: (numpy.ndarray, numpy.ndarray) Nearest indices and distances.
    """
    queries = as_points(query_points)
    references = as_points(reference_points)
    indices = numpy.empty(len(queries), dtype=int)
    distances = numpy.empty(len(queries))
    for start in range(0, len(queries), chunk_size):
        chunk_distances = _pairwise_distances(queries[start:start + chunk_size], references)
        chunk_indices = chunk_distances.argmin(axis=1)
        indices[start:start + chunk_size] = chunk_indices
        distances[start:start + chunk_size] = chunk_distances[numpy.arange(len(chunk_indices)), chunk_indices]
    return indices, distances


def compute_local_translations(world_positions, world_rotations, parent_indices):
    """Computes joint local translations from new world positions, keeping every joint's rotation.

    Args:
        world_positions (numpy.ndarray): New world positions (count, 3).
        world_rotations (numpy.ndarray): World rotation matrices (count, 3, 3), rows are the joint axes as
                                         returned by Maya's worldMatrix (row-vector convention).
        parent_indices (list): Parent joint index per joint (-1 for roots).

    Returns:
        numpy.ndarray: Local translations (count, 3).
    """
    positions = as_points(world_positions)
    rotations = numpy.asarray(world_rotations, dtype=float)
    local_translations = numpy.empty_like(positions)
    for index, parent_index in enumerate(parent_indices):
        if parent_index is None or parent_index < 0:
            local_translations[index] = positions[index]
            continue
        offset = positions[index] - positions[parent_index]
        # Row-vector convention: world = local @ parent_rotation, so local = world @ inverse(parent_rotation)
        local_translations[index] = offset @ numpy.linalg.inv(rotations[parent_index])
    return local_translations
