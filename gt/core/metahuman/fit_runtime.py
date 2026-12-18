"""
MetaHuman Fit Runtime - Maya scene side of fitting a MetaHuman face to a custom mesh.

What happens in the scene:
    - A reference MetaHuman head (built from the original DNA) is placed next to the custom mesh, with a small
      marker on every landmark so the user can see where each landmark belongs.
    - One locator per landmark is created on the custom mesh side. The user moves them (or sets them from a
      selected vertex), then predicts the rest.
    - A preview shows the fitted MetaHuman head over the custom mesh, colored by distance (heatmap).
    - Applying the fit writes the new joint and vertex positions into the face package's head.dna.

Everything lives under one group ("metahuman_fit_grp") and can be deleted at any time without affecting the custom
mesh. Maya only.
"""

from gt.core.metahuman import metahuman_constants as constants
from gt.core.metahuman import dna_calibration
from gt.core.metahuman import mesh_runtime
from gt.core.metahuman import character_package
from gt.core.metahuman import landmarks
from gt.core.metahuman import fit_math
import maya.api.OpenMaya as om
import maya.cmds as cmds
import logging
import numpy
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

FIT_GROUP = "metahuman_fit_grp"
REFERENCE_GROUP = "metahuman_fit_reference_grp"
LANDMARK_GROUP = "metahuman_fit_landmarks_grp"
PREVIEW_MESH = "metahuman_fit_preview_mesh"
TEMPORARY_MESH = "metahuman_fit_temp_mesh"
REFERENCE_MESH_PREFIX = "reference_"
SOURCE_MARKER_PREFIX = "reference_marker_"
TARGET_LOCATOR_PREFIX = "landmark_"
KEY_LANDMARK_OUTLINER_COLOR = (1.0, 0.8, 0.2)
ATTR_STATE = "landmarkState"
ATTR_LAST_POSITION = "lastPosition"
STATE_UNPLACED = 0
STATE_PREDICTED = 1
STATE_PLACED = 2
STATE_LABELS = {STATE_UNPLACED: "Not placed", STATE_PREDICTED: "Predicted", STATE_PLACED: "Placed"}
STATE_COLORS = {STATE_UNPLACED: (0.55, 0.55, 0.55), STATE_PREDICTED: (1.0, 0.8, 0.2), STATE_PLACED: (0.3, 1.0, 0.4)}
REFERENCE_MESHES = ("head_lod0_mesh", "eyeLeft_lod0_mesh", "eyeRight_lod0_mesh", "teeth_lod0_mesh")
KEY_LANDMARKS = ("nose_tip", "chin", "l_eye_outer", "r_eye_outer")
HEATMAP_GOOD_DISTANCE = 0.1
HEATMAP_BAD_DISTANCE = 1.0


# ------------------------------------------------------------------ reference data (DNA, no scene)
class ReferenceData:
    """MetaHuman neutral data read once from the original head DNA."""

    def __init__(self, dna_path):
        """Reads joints, meshes and topology from a DNA file.

        Args:
            dna_path (str): Original (not fitted) head DNA.
        """
        self.dna_path = dna_path
        neutral_data = dna_calibration.read_neutral_data(dna_path, list(constants.FACE_LOD0_MESHES))
        self.joint_names = neutral_data["joint_names"]
        self.joint_parents = neutral_data["joint_parents"]
        self.joint_translations = numpy.asarray(neutral_data["joint_translations"], dtype=float)
        self.joint_positions, self.joint_rotations = fit_math.compute_world_transforms(
            neutral_data["joint_translations"], neutral_data["joint_rotations"], neutral_data["joint_parents"]
        )
        self.meshes = {name: numpy.asarray(points, dtype=float) for name, points in neutral_data["meshes"].items()}
        self.topology = read_topology(dna_path, REFERENCE_MESHES)

    def get_landmark_sources(self):
        """Gets every landmark's position on the MetaHuman.

        Returns:
            dict: Landmark key to position (numpy.ndarray).
        """
        head_points = self.meshes[constants.ASSEMBLED_HEAD_MESH]
        self.landmark_vertices = {}
        sources = {}
        for landmark in landmarks.LANDMARKS:
            if landmark["source_type"] == landmarks.SOURCE_MESH_CENTER:
                mesh_points = self.meshes.get(landmark["source_name"])
                if mesh_points is not None:
                    sources[landmark["key"]] = mesh_points.mean(axis=0)
                continue
            if landmark["source_name"] not in self.joint_names:
                logger.debug(f'Landmark joint "{landmark["source_name"]}" not found in the DNA.')
                continue
            joint_position = self.joint_positions[self.joint_names.index(landmark["source_name"])]
            indices, _ = fit_math.find_nearest_indices([joint_position], head_points)
            self.landmark_vertices[landmark["key"]] = int(indices[0])
            sources[landmark["key"]] = head_points[indices[0]]
        return sources

    def matching_points(self, mesh):
        """Checks a live head against the DNA and reads its world positions.

        Args:
            mesh (str): Target mesh.

        Returns:
            numpy.ndarray: Validated target points.
        """
        from gt.core.metahuman import topology

        head = constants.ASSEMBLED_HEAD_MESH
        shape = mesh_runtime.get_mesh_shape(mesh)
        if not shape:
            raise ValueError("Target mesh is unavailable.")
        function = mesh_runtime.om.MFnMesh(mesh_runtime.get_dag_path(shape))
        counts, indices = function.getVertices()
        topology.validate_topology(len(self.meshes[head]), self.topology[head],
                                   function.numVertices, (list(counts), list(indices)))
        points = mesh_runtime.get_points(shape)
        if not numpy.isfinite(points).all():
            raise ValueError("Target has invalid vertex coordinates.")
        return points

    def get_fitted_joint_mask(self):
        """Gets which joints the fit moves (neck_01 and everything below it).

        Returns:
            numpy.ndarray: Boolean mask per joint.
        """
        mask = numpy.zeros(len(self.joint_names), dtype=bool)
        if "neck_01" not in self.joint_names:
            return ~mask
        root_index = self.joint_names.index("neck_01")
        for index in range(len(self.joint_names)):
            walk_index = index
            while walk_index is not None and walk_index >= 0:
                if walk_index == root_index:
                    mask[index] = True
                    break
                walk_index = self.joint_parents[walk_index]
        return mask


def read_topology(dna_path, mesh_names):
    """Reads polygon topology for some DNA meshes.

    Args:
        dna_path (str): DNA file path.
        mesh_names (list): Mesh names.

    Returns:
        dict: Mesh name to (polygon_counts, polygon_vertex_indices) lists.
    """
    from gt.core.metahuman import dna_info

    reader = dna_info.open_reader(dna_path, "Geometry")
    topology = {}
    for mesh_index in range(reader.getMeshCount()):
        mesh_name = reader.getMeshName(mesh_index)
        if mesh_name not in mesh_names:
            continue
        layout_positions = list(reader.getVertexLayoutPositionIndices(mesh_index))
        polygon_counts = []
        polygon_vertices = []
        for face_index in range(reader.getFaceCount(mesh_index)):
            layout_indices = reader.getFaceVertexLayoutIndices(mesh_index, face_index)
            polygon_counts.append(len(layout_indices))
            polygon_vertices.extend(layout_positions[layout_index] for layout_index in layout_indices)
        topology[mesh_name] = (polygon_counts, polygon_vertices)
    del reader
    return topology


# ------------------------------------------------------------------ scene helpers
def create_mesh(name, points, polygon_counts, polygon_vertices, parent=None):
    """Creates a mesh from raw data.

    Args:
        name (str): Transform name.
        points (numpy.ndarray): Vertex positions.
        polygon_counts (list): Vertices per polygon.
        polygon_vertices (list): Polygon vertex indices.
        parent (str, optional): Parent transform.

    Returns:
        str: Created transform.
    """
    mesh_function = om.MFnMesh()
    mesh_object = mesh_function.create(
        om.MPointArray([om.MPoint(*point) for point in points]), polygon_counts, polygon_vertices
    )
    transform = om.MFnDagNode(mesh_object).fullPathName()
    transform = cmds.rename(transform, name)
    cmds.sets(transform, edit=True, forceElement="initialShadingGroup")
    if parent:
        transform = cmds.parent(transform, parent)[0]
    return transform


def set_display_color(node, rgb_color):
    """Sets a node's override color.

    Args:
        node (str): Node name.
        rgb_color (tuple): RGB color in 0-1 range.
    """
    cmds.setAttr(f"{node}.overrideEnabled", True)
    cmds.setAttr(f"{node}.overrideRGBColors", True)
    cmds.setAttr(f"{node}.overrideColorRGB", *rgb_color)


def ensure_group(name, parent=None):
    """Gets or creates a group.

    Args:
        name (str): Group name.
        parent (str, optional): Parent group.

    Returns:
        str: Group name.
    """
    if not cmds.objExists(name):
        name = cmds.group(empty=True, name=name)
        if parent:
            cmds.parent(name, parent)
    return name


def get_meshes_bounding_box(mesh_names):
    """Gets the world bounding box of meshes.

    Args:
        mesh_names (list): Mesh transforms.

    Returns:
        numpy.ndarray: [[min_x, min_y, min_z], [max_x, max_y, max_z]].
    """
    bounding_box = cmds.exactWorldBoundingBox(*mesh_names)
    return numpy.array([bounding_box[:3], bounding_box[3:]], dtype=float)


def get_locator_name(key):
    """Gets the locator name of a landmark.

    Args:
        key (str): Landmark key.

    Returns:
        str: Locator name.
    """
    return f"{TARGET_LOCATOR_PREFIX}{key}"


def set_outliner_color(node, rgb_color):
    """Colors a node's name in the outliner.

    Args:
        node (str): Node name.
        rgb_color (tuple): RGB color in 0-1 range.
    """
    cmds.setAttr(f"{node}.useOutlinerColor", True)
    cmds.setAttr(f"{node}.outlinerColor", *rgb_color)


def get_position(node):
    """Gets a node's world position.

    Args:
        node (str): Transform name.

    Returns:
        numpy.ndarray: Position.
    """
    return numpy.array(cmds.xform(node, query=True, worldSpace=True, translation=True), dtype=float)


# ------------------------------------------------------------------ session
class FitSession:
    """Creates and reads the fitting setup in the scene."""

    def __init__(self, source_dna_path, target_meshes):
        """Initializes a session (reads the DNA; the scene is not touched until build is called).

        Args:
            source_dna_path (str): Original (not fitted) head DNA.
            target_meshes (list): Custom meshes the face is fitted to.
        """
        self.reference = ReferenceData(source_dna_path)
        self.landmark_sources = self.reference.get_landmark_sources()
        self.target_meshes = [mesh for mesh in target_meshes if mesh_runtime.get_mesh_shape(mesh)]
        self.reference_offset = numpy.zeros(3)

    # ---------------------------------------------- build
    def build(self, saved_positions=None):
        """Builds the reference head, its markers and the landmark locators.

        Args:
            saved_positions (dict, optional): Landmark key to {"position": [x, y, z], "state": int} from a
                                              previous session.

        Returns:
            str: Fit group.
        """
        fit_group = ensure_group(FIT_GROUP)
        self._build_reference(fit_group)
        self._build_locators(fit_group, saved_positions or {})
        cmds.select(clear=True)
        return fit_group

    def _build_reference(self, fit_group):
        """Builds the reference MetaHuman head beside the custom meshes.

        Args:
            fit_group (str): Fit group.
        """
        if cmds.objExists(REFERENCE_GROUP):
            cmds.delete(REFERENCE_GROUP)
        reference_group = ensure_group(REFERENCE_GROUP, fit_group)
        head_points = self.reference.meshes[constants.ASSEMBLED_HEAD_MESH]
        head_box = numpy.array([head_points.min(axis=0), head_points.max(axis=0)])
        if self.target_meshes:
            target_box = get_meshes_bounding_box(self.target_meshes)
            head_width = head_box[1][0] - head_box[0][0]
            self.reference_offset = numpy.array([target_box[1][0] + head_width * 0.75 - head_box[0][0], 0.0, 0.0])
        for mesh_name in REFERENCE_MESHES:
            if mesh_name not in self.reference.topology or mesh_name not in self.reference.meshes:
                continue
            polygon_counts, polygon_vertices = self.reference.topology[mesh_name]
            reference_mesh = create_mesh(
                f"{REFERENCE_MESH_PREFIX}{mesh_name}",
                self.reference.meshes[mesh_name],
                polygon_counts,
                polygon_vertices,
                parent=reference_group,
            )
            cmds.setAttr(f"{reference_mesh}.overrideEnabled", True)
            cmds.setAttr(f"{reference_mesh}.overrideDisplayType", 2)  # Reference: visible but not selectable
        cmds.setAttr(f"{reference_group}.translate", *self.reference_offset)
        marker_size = float(numpy.linalg.norm(head_box[1] - head_box[0])) * 0.006
        for key, source_position in self.landmark_sources.items():
            marker = cmds.spaceLocator(name=f"{SOURCE_MARKER_PREFIX}{key}")[0]
            marker = cmds.parent(marker, reference_group, relative=True)[0]
            cmds.setAttr(f"{marker}.translate", *source_position)
            cmds.setAttr(f"{marker}.localScale", marker_size, marker_size, marker_size)
            set_display_color(marker, (0.2, 0.7, 1.0))

    def _build_locators(self, fit_group, saved_positions):
        """Builds one locator per landmark (reuses existing ones).

        Args:
            fit_group (str): Fit group.
            saved_positions (dict): Saved landmark data (see build).
        """
        landmark_group = ensure_group(LANDMARK_GROUP, fit_group)
        head_points = self.reference.meshes[constants.ASSEMBLED_HEAD_MESH]
        locator_size = float(numpy.linalg.norm(head_points.max(axis=0) - head_points.min(axis=0))) * 0.012
        ordered = sorted(landmarks.LANDMARKS, key=lambda landmark: landmark["key"] not in KEY_LANDMARKS)
        for landmark in ordered:
            key = landmark["key"]
            if key not in self.landmark_sources:
                continue
            locator = get_locator_name(key)
            if not cmds.objExists(locator):
                locator = cmds.spaceLocator(name=locator)[0]
                locator = cmds.parent(locator, landmark_group)[0]
                cmds.addAttr(locator, longName=ATTR_STATE, attributeType="long", defaultValue=STATE_UNPLACED)
                cmds.addAttr(locator, longName=ATTR_LAST_POSITION, attributeType="double3")
                for axis in "XYZ":
                    cmds.addAttr(locator, longName=f"{ATTR_LAST_POSITION}{axis}", attributeType="double",
                                 parent=ATTR_LAST_POSITION)
                cmds.setAttr(f"{locator}.localScale", locator_size, locator_size, locator_size)
            if key in KEY_LANDMARKS:
                set_outliner_color(locator, KEY_LANDMARK_OUTLINER_COLOR)
            saved = saved_positions.get(key)
            if saved:
                self.set_landmark(key, saved["position"], saved.get("state", STATE_PLACED))
            elif cmds.getAttr(f"{locator}.{ATTR_STATE}") == STATE_UNPLACED:
                self.set_landmark(key, self.landmark_sources[key] + self.reference_offset, STATE_UNPLACED)

    # ---------------------------------------------- landmark state
    def set_landmark(self, key, position, state=STATE_PLACED):
        """Moves a landmark locator and records its state.

        Args:
            key (str): Landmark key.
            position (list): World position.
            state (int, optional): STATE_* value.
        """
        locator = get_locator_name(key)
        cmds.xform(locator, worldSpace=True, translation=[float(value) for value in position])
        cmds.setAttr(f"{locator}.{ATTR_STATE}", int(state))
        cmds.setAttr(f"{locator}.{ATTR_LAST_POSITION}", *[float(value) for value in position])
        set_display_color(locator, STATE_COLORS[int(state)])

    def refresh_states(self):
        """Marks locators the user moved by hand as placed.

        Returns:
            dict: Landmark key to STATE_* value.
        """
        states = {}
        for key in self.landmark_sources:
            locator = get_locator_name(key)
            if not cmds.objExists(locator):
                continue
            position = get_position(locator)
            last_position = numpy.array(cmds.getAttr(f"{locator}.{ATTR_LAST_POSITION}")[0], dtype=float)
            state = cmds.getAttr(f"{locator}.{ATTR_STATE}")
            if numpy.linalg.norm(position - last_position) > 1e-4:
                self.set_landmark(key, position, STATE_PLACED)
                state = STATE_PLACED
            states[key] = state
        return states

    def get_landmark_data(self):
        """Gets every landmark's target position and state.

        Returns:
            dict: Landmark key to {"position": [x, y, z], "state": int}.
        """
        states = self.refresh_states()
        return {key: {"position": get_position(get_locator_name(key)).tolist(), "state": state}
                for key, state in states.items()}

    def place_from_topology(self, preserve=True):
        """Transfers only landmarks anchored to head vertices.

        Args:
            preserve (bool): Keep placed and manually moved landmarks.

        Returns:
            str: Placement summary.
        """
        if len(self.target_meshes) != 1:
            raise ValueError("Select a single target head.")
        points = self.reference.matching_points(self.target_meshes[0])
        if any(not cmds.objExists(get_locator_name(key)) for key in self.landmark_sources):
            raise ValueError("Missing landmark locators. Restart fitting.")
        states = self.refresh_states()
        placed = kept = 0
        for key, vertex in self.reference.landmark_vertices.items():
            if preserve and states[key] == STATE_PLACED:
                kept += 1
                continue
            self.set_landmark(key, points[vertex], STATE_PLACED)
            placed += 1
        remaining = sum(state == STATE_UNPLACED for key, state in states.items()
                        if key not in self.reference.landmark_vertices)
        return f"{placed} placed, {kept} preserved, {remaining} still unplaced."

    def mirror_landmark(self, key, force=False):
        """Mirrors a landmark to its other side (across X = 0).

        Args:
            key (str): Landmark key.
            force (bool, optional): Replace the other side even when it was placed, and mark the result as placed
                                    (snapped to the custom mesh), so it counts for "Predict Unplaced". Without it,
                                    a placed other side is kept and the result is only "predicted".

        Returns:
            bool: True when the mirrored landmark was moved.
        """
        mirror_key = (landmarks.get_landmark(key) or {}).get("mirror")
        if not mirror_key or mirror_key not in self.landmark_sources:
            return False
        if not force and cmds.getAttr(f"{get_locator_name(mirror_key)}.{ATTR_STATE}") == STATE_PLACED:
            return False
        mirrored = landmarks.mirror_point(get_position(get_locator_name(key)).tolist())
        self.set_landmark(mirror_key, mirrored, STATE_PLACED if force else STATE_PREDICTED)
        if force and landmarks.get_landmark(mirror_key)["source_type"] == landmarks.SOURCE_JOINT:
            self.snap_to_surface([mirror_key])
        return True

    def mirror_side(self, from_prefix):
        """Mirrors every placed landmark of one side onto the other side.

        Args:
            from_prefix (str): "l_" (left to right) or "r_" (right to left).

        Returns:
            int: Number of mirrored landmarks.
        """
        states = self.refresh_states()
        keys = [key for key, state in states.items() if key.startswith(from_prefix) and state == STATE_PLACED]
        return sum(1 for key in keys if self.mirror_landmark(key, force=True))

    def unplace_landmarks(self, keys):
        """Moves landmarks back to their reference spot and marks them as not placed.

        Args:
            keys (list): Landmark keys.

        Returns:
            int: Number of reset landmarks.
        """
        keys = [key for key in keys if key in self.landmark_sources]
        for key in keys:
            self.set_landmark(key, self.landmark_sources[key] + self.reference_offset, STATE_UNPLACED)
        return len(keys)

    def apply_landmark_data(self, landmark_data):
        """Moves landmarks to saved positions (see get_landmark_data).

        Args:
            landmark_data (dict): Landmark key to {"position": [x, y, z], "state": int}.

        Returns:
            int: Number of restored landmarks.
        """
        count = 0
        for key, data in landmark_data.items():
            if key in self.landmark_sources and cmds.objExists(get_locator_name(key)):
                self.set_landmark(key, data["position"], data.get("state", STATE_PLACED))
                count += 1
        return count

    def snap_to_surface(self, keys):
        """Moves landmarks onto the closest point of the custom meshes.

        Args:
            keys (list): Landmark keys.

        Returns:
            int: Number of moved landmarks.
        """
        if not self.target_meshes or not keys:
            return 0
        query = mesh_runtime.ClosestPointQuery(self.target_meshes)
        positions = numpy.array([get_position(get_locator_name(key)) for key in keys])
        closest_points, _, _ = query.query(positions)
        for key, closest_point in zip(keys, closest_points):
            locator = get_locator_name(key)
            self.set_landmark(key, closest_point, cmds.getAttr(f"{locator}.{ATTR_STATE}"))
        return len(keys)

    def predict_unplaced(self, snap=True):
        """Predicts every landmark that isn't placed by hand from the placed ones.

        Args:
            snap (bool, optional): Snap predictions to the custom mesh surface (mesh center landmarks excluded).

        Returns:
            int: Number of predicted landmarks.

        Raises:
            ValueError: When fewer than the minimum number of landmarks are placed.
        """
        states = self.refresh_states()
        placed_keys = [key for key, state in states.items() if state == STATE_PLACED]
        if len(placed_keys) < landmarks.MINIMUM_PLACED_FOR_PREDICTION:
            raise ValueError(
                f"Place at least {landmarks.MINIMUM_PLACED_FOR_PREDICTION} landmarks first "
                f"(start with: {', '.join(KEY_LANDMARKS)})."
            )
        query_keys = [key for key in states if key not in placed_keys]
        if not query_keys:
            return 0
        predicted = fit_math.predict_points(
            [self.landmark_sources[key] for key in placed_keys],
            [get_position(get_locator_name(key)) for key in placed_keys],
            [self.landmark_sources[key] for key in query_keys],
        )
        for key, position in zip(query_keys, predicted):
            self.set_landmark(key, position, STATE_PREDICTED)
        if snap:
            surface_keys = [key for key in query_keys
                            if landmarks.get_landmark(key)["source_type"] == landmarks.SOURCE_JOINT]
            self.snap_to_surface(surface_keys)
        return len(query_keys)

    # ---------------------------------------------- fit
    def solve(self, snap_strength=1.0, snap_distance=1.5, smoothing_iterations=6):
        """Solves the fit for the head mesh, the other face meshes and the joints.

        Args:
            snap_strength (float, optional): How much the head surface is pulled onto the custom mesh (0 to 1).
            snap_distance (float, optional): Farthest distance (cm) a head vertex is pulled from.
            smoothing_iterations (int, optional): Smoothing passes over the surface pull.

        Returns:
            dict: Result with "meshes" (name to positions), "joint_positions", "distances", "mean_error",
                  "max_error", "scale", "rotation_angle" and "warnings".

        Raises:
            ValueError: When some landmarks are not placed or predicted.
        """
        landmark_data = self.get_landmark_data()
        unplaced = [key for key, data in landmark_data.items() if data["state"] == STATE_UNPLACED]
        if unplaced:
            raise ValueError(f"{len(unplaced)} landmarks are not placed. Use 'Predict Unplaced' or place them.")
        keys = list(landmark_data.keys())
        source_points = [self.landmark_sources[key] for key in keys]
        target_points = [landmark_data[key]["position"] for key in keys]
        fit = fit_math.solve_fit(source_points, target_points, smoothing=0.0)
        head_name = constants.ASSEMBLED_HEAD_MESH
        warped_head = fit_math.evaluate_fit(fit, self.reference.meshes[head_name])
        offsets = numpy.zeros_like(warped_head)
        distances = numpy.zeros(len(warped_head))
        if self.target_meshes and snap_strength > 0:
            offsets, distances = self._compute_surface_offsets(
                warped_head, snap_strength, snap_distance * fit["scale"], smoothing_iterations
            )
        fitted_meshes = {head_name: warped_head + offsets}
        for mesh_name, points in self.reference.meshes.items():
            if mesh_name != head_name:
                fitted_meshes[mesh_name] = fit_math.evaluate_fit(fit, points)
        joint_positions = self._fit_joints(fit, warped_head, offsets)
        rotation_angle = float(numpy.degrees(numpy.arccos(numpy.clip((numpy.trace(fit["rotation"]) - 1) / 2, -1, 1))))
        warnings = []
        if rotation_angle > 5.0:
            warnings.append(
                f"The custom head is rotated {rotation_angle:.1f} degrees relative to the MetaHuman. Joint "
                "orientations are not rotated; straighten the mesh for best results."
            )
        if abs(fit["scale"] - 1.0) > 0.15:
            warnings.append(
                f"The custom head is {fit['scale']:.2f}x the MetaHuman's size. Expression motion keeps the "
                "MetaHuman's scale (in cm)."
            )
        face_distances = distances[distances > 0]
        return {
            "meshes": fitted_meshes,
            "joint_positions": joint_positions,
            "distances": distances,
            "mean_error": float(face_distances.mean()) if len(face_distances) else 0.0,
            "max_error": float(face_distances.max()) if len(face_distances) else 0.0,
            "scale": float(fit["scale"]),
            "rotation_angle": rotation_angle,
            "landmark_count": len(keys),
            "warnings": warnings,
        }

    def _compute_surface_offsets(self, warped_head, snap_strength, snap_distance, smoothing_iterations):
        """Pulls the warped head onto the custom mesh surface where they are close and face the same way.

        Args:
            warped_head (numpy.ndarray): Warped head positions.
            snap_strength (float): Pull strength (0 to 1).
            snap_distance (float): Farthest pull distance.
            smoothing_iterations (int): Smoothing passes.

        Returns:
            tuple: (numpy.ndarray, numpy.ndarray) Offsets and remaining distances per vertex (0 = not pulled).
        """
        head_name = constants.ASSEMBLED_HEAD_MESH
        polygon_counts, polygon_vertices = self.reference.topology[head_name]
        temporary_mesh = create_mesh(TEMPORARY_MESH, warped_head, polygon_counts, polygon_vertices)
        try:
            source_normals = mesh_runtime.get_vertex_normals(temporary_mesh)
            neighbor_indices, neighbor_offsets = mesh_runtime.get_neighbors(temporary_mesh)
        finally:
            cmds.delete(temporary_mesh)
        query = mesh_runtime.ClosestPointQuery(self.target_meshes)
        closest_points, target_normals, distances = query.query(warped_head)
        facing = (source_normals * target_normals).sum(axis=1)
        weights = numpy.clip(1.0 - distances / max(snap_distance, 1e-6), 0.0, 1.0) * (facing > 0.3)
        weights = weights * float(snap_strength)
        offsets = (closest_points - warped_head) * weights[:, None]
        offsets = fit_math.smooth_offsets(offsets, neighbor_indices, neighbor_offsets,
                                          iterations=smoothing_iterations, strength=0.5)
        final_points = warped_head + offsets
        _, _, remaining = query.query(final_points[weights > 0])
        remaining_distances = numpy.zeros(len(warped_head))
        remaining_distances[weights > 0] = numpy.maximum(remaining, 1e-6)
        return offsets, remaining_distances

    def _fit_joints(self, fit, warped_head, offsets):
        """Moves the face joints with the fit and the nearby surface pull.

        Args:
            fit (dict): Fit from fit_math.solve_fit.
            warped_head (numpy.ndarray): Warped head positions (before the surface pull).
            offsets (numpy.ndarray): Surface pull per head vertex.

        Returns:
            numpy.ndarray: New world positions for every joint (unfitted joints keep their positions).
        """
        positions = numpy.array(self.reference.joint_positions)
        mask = self.reference.get_fitted_joint_mask()
        warped_joints = fit_math.evaluate_fit(fit, positions[mask])
        nearest_indices, nearest_distances = fit_math.find_nearest_indices(warped_joints, warped_head)
        falloff = numpy.exp(-(nearest_distances / (2.0 * fit["scale"])) ** 2)
        warped_joints = warped_joints + offsets[nearest_indices] * falloff[:, None]
        positions[mask] = warped_joints
        return positions

    # ---------------------------------------------- preview and output
    def build_preview(self, solve_result):
        """Shows the fitted head over the custom mesh with a distance heatmap.

        Green: on the surface. Yellow to red: farther away. Grey: not pulled to the surface (inside the mouth,
        eyes, or far from the custom mesh).

        Args:
            solve_result (dict): Result of solve.

        Returns:
            str: Preview mesh.
        """
        if cmds.objExists(PREVIEW_MESH):
            cmds.delete(PREVIEW_MESH)
        head_name = constants.ASSEMBLED_HEAD_MESH
        polygon_counts, polygon_vertices = self.reference.topology[head_name]
        preview = create_mesh(PREVIEW_MESH, solve_result["meshes"][head_name], polygon_counts, polygon_vertices,
                              parent=ensure_group(FIT_GROUP))
        mesh_runtime.set_vertex_colors(preview, build_heatmap_colors(solve_result["distances"]))
        return preview

    def apply_to_package(self, solve_result, package_dir):
        """Writes the fit into the package: a calibrated head.dna and fit_data.json.

        The package's original DNA copy ("source/head.dna") is only read.

        Args:
            solve_result (dict): Result of solve.
            package_dir (str): Face package folder.

        Returns:
            dict: Manifest "fit" entry.
        """
        manifest = character_package.read_manifest(package_dir)
        source_dna = character_package.get_file_path(package_dir, manifest, "source_head_dna")
        output_dna = character_package.get_file_path(package_dir, manifest, "head_dna")
        local_translations = fit_math.compute_local_translations(
            solve_result["joint_positions"], self.reference.joint_rotations, self.reference.joint_parents
        )
        mask = self.reference.get_fitted_joint_mask()
        joint_translations = {name: local_translations[index].tolist()
                              for index, name in enumerate(self.reference.joint_names) if mask[index]}
        mesh_positions = {name: points.tolist() for name, points in solve_result["meshes"].items()}
        temporary_dna = f"{output_dna}.fitting"
        calibration = dna_calibration.write_calibrated_dna(source_dna, temporary_dna, joint_translations,
                                                           mesh_positions)
        os.replace(temporary_dna, output_dna)
        fit_entry = {
            "landmark_count": solve_result["landmark_count"],
            "mean_error": solve_result["mean_error"],
            "max_error": solve_result["max_error"],
            "scale": solve_result["scale"],
            "rotation_angle": solve_result["rotation_angle"],
            "target_meshes": [cmds.ls(mesh)[0].split("|")[-1] for mesh in self.target_meshes],
            "joints_moved": int(mask.sum()),
            "warnings": solve_result["warnings"] + calibration["warnings"],
        }
        character_package.write_fit_data(package_dir, {
            "target_meshes": fit_entry["target_meshes"],
            "landmarks": self.get_landmark_data(),
        })
        manifest["mode"] = constants.MODE_CUSTOM_MESH
        manifest["fit"] = fit_entry
        character_package.write_manifest(package_dir, manifest)
        return fit_entry


def build_heatmap_colors(distances):
    """Builds heatmap colors from surface distances.

    Args:
        distances (numpy.ndarray): Distance per vertex (0 means "not pulled", shown grey).

    Returns:
        numpy.ndarray: RGB colors (count, 3).
    """
    distances = numpy.asarray(distances, dtype=float)
    ratio = numpy.clip((distances - HEATMAP_GOOD_DISTANCE) / (HEATMAP_BAD_DISTANCE - HEATMAP_GOOD_DISTANCE), 0, 1)
    colors = numpy.stack([numpy.clip(ratio * 2.0, 0, 1), numpy.clip(2.0 - ratio * 2.0, 0, 1),
                          numpy.full(len(ratio), 0.15)], axis=1)
    colors[distances <= 0] = (0.45, 0.45, 0.45)
    return colors


def delete_fit_setup():
    """Deletes everything the fit session created (the custom meshes are not touched).

    Returns:
        bool: True when something was deleted.
    """
    if cmds.objExists(FIT_GROUP):
        cmds.delete(FIT_GROUP)
        return True
    return False


def get_selection_position(prefer_center=False):
    """Gets a position from the current selection (vertices, a locator or a mesh).

    Args:
        prefer_center (bool, optional): Use the bounding box center for meshes (for eyeball landmarks).

    Returns:
        numpy.ndarray or None: Position, or None when nothing usable is selected.
    """
    selection = cmds.ls(selection=True, flatten=True) or []
    if not selection:
        return None
    component_positions = [cmds.pointPosition(item, world=True) for item in selection if ".vtx[" in item]
    if component_positions:
        return numpy.mean(numpy.array(component_positions, dtype=float), axis=0)
    components = cmds.polyListComponentConversion(selection, toVertex=True) or []
    vertices = cmds.ls(components, flatten=True) if any("." in item for item in selection) else []
    if vertices:
        return numpy.mean(numpy.array([cmds.pointPosition(vertex, world=True) for vertex in vertices]), axis=0)
    node = selection[0]
    if mesh_runtime.get_mesh_shape(node) and prefer_center:
        bounding_box = get_meshes_bounding_box([node])
        return bounding_box.mean(axis=0)
    if cmds.objectType(node, isAType="transform"):
        return get_position(node)
    return None
