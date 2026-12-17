"""
MetaHuman Landmarks - Facial landmarks used to fit a MetaHuman face to a custom mesh.

Each landmark is a feature that exists on any human face (nose tip, lip corners, eye corners...). Its MetaHuman
position comes from the DNA itself: the closest head vertex to a named face joint, or the center of a mesh. No
vertex numbers are stored, so the definitions keep working when Epic changes the topology.

Pure Python: importable and testable outside Maya.
"""

SOURCE_JOINT = "joint"
SOURCE_MESH_CENTER = "mesh_center"
GROUP_CENTER = "Center"
GROUP_EYES = "Eyes"
GROUP_BROWS = "Brows and forehead"
GROUP_NOSE = "Nose"
GROUP_MOUTH = "Mouth"
GROUP_JAW = "Cheeks, jaw and ears"
GROUP_NECK = "Neck"


def _landmark(key, label, group, source_type, source_name, description, mirror=""):
    """Creates one landmark definition.

    Args:
        key (str): Stable identifier (also used in locator names).
        label (str): User-facing name.
        group (str): Group shown in the landmark list.
        source_type (str): SOURCE_JOINT or SOURCE_MESH_CENTER.
        source_name (str): Joint or mesh name inside the face rig (without namespace).
        description (str): Where to place it on the custom mesh. Shown as a tooltip.
        mirror (str, optional): Key of the mirrored landmark.

    Returns:
        dict: Landmark definition.
    """
    return {
        "key": key,
        "label": label,
        "group": group,
        "source_type": source_type,
        "source_name": source_name,
        "description": description,
        "mirror": mirror,
    }


def _pair(key_suffix, label, group, joint_suffix, description):
    """Creates a left/right landmark pair.

    Args:
        key_suffix (str): Key without the side prefix. e.g. "lip_corner".
        label (str): Label without the side. e.g. "Lip corner".
        group (str): Group.
        joint_suffix (str): Joint name without "FACIAL_<side>_". e.g. "LipCorner".
        description (str): Placement description (side neutral).

    Returns:
        list: Left and right landmark definitions.
    """
    return [
        _landmark(f"l_{key_suffix}", f"{label} (left)", group, SOURCE_JOINT, f"FACIAL_L_{joint_suffix}",
                  f"{description} Character's left side (+X).", mirror=f"r_{key_suffix}"),
        _landmark(f"r_{key_suffix}", f"{label} (right)", group, SOURCE_JOINT, f"FACIAL_R_{joint_suffix}",
                  f"{description} Character's right side (-X).", mirror=f"l_{key_suffix}"),
    ]


LANDMARKS = (
    [
        _landmark("forehead", "Forehead", GROUP_BROWS, SOURCE_JOINT, "FACIAL_C_Forehead",
                  "Center of the forehead, about halfway between the brows and the hairline."),
    ]
    + _pair("brow_inner", "Brow inner", GROUP_BROWS, "ForeheadIn", "Inner end of the eyebrow, above the eye.")
    + _pair("brow_outer", "Brow outer", GROUP_BROWS, "ForeheadOut", "Outer end of the eyebrow.")
    + _pair("temple", "Temple", GROUP_BROWS, "Temple", "Flat area on the side of the head, behind the eye.")
    + [
        _landmark("l_eye_center", "Eyeball center (left)", GROUP_EYES, SOURCE_MESH_CENTER, "eyeLeft_lod0_mesh",
                  "Center of the left eyeball. Select the eyeball mesh and click 'Set From Selection' to use its "
                  "bounding box center. If the mesh has no separate eyes, place it behind the iris.",
                  mirror="r_eye_center"),
        _landmark("r_eye_center", "Eyeball center (right)", GROUP_EYES, SOURCE_MESH_CENTER, "eyeRight_lod0_mesh",
                  "Center of the right eyeball. Select the eyeball mesh and click 'Set From Selection' to use its "
                  "bounding box center. If the mesh has no separate eyes, place it behind the iris.",
                  mirror="l_eye_center"),
    ]
    + _pair("eye_inner", "Eye inner corner", GROUP_EYES, "EyeCornerInner",
            "Inner corner of the eye, where the upper and lower eyelids meet (near the nose).")
    + _pair("eye_outer", "Eye outer corner", GROUP_EYES, "EyeCornerOuter",
            "Outer corner of the eye, where the upper and lower eyelids meet.")
    + _pair("eyelid_upper", "Upper eyelid", GROUP_EYES, "EyelidUpperA", "Middle of the upper eyelid edge.")
    + _pair("eyelid_lower", "Lower eyelid", GROUP_EYES, "EyelidLowerA", "Middle of the lower eyelid edge.")
    + [
        _landmark("nose_bridge", "Nose bridge", GROUP_NOSE, SOURCE_JOINT, "FACIAL_C_NoseBridge",
                  "Top of the nose, between the eyes."),
        _landmark("nose_tip", "Nose tip", GROUP_NOSE, SOURCE_JOINT, "FACIAL_C_NoseTip",
                  "Most forward point of the nose."),
    ]
    + _pair("nostril", "Nostril", GROUP_NOSE, "Nostril", "Outer edge of the nostril wing.")
    + [
        _landmark("lip_upper", "Upper lip", GROUP_MOUTH, SOURCE_JOINT, "FACIAL_C_LipUpper",
                  "Center of the upper lip, on the edge where the lips meet."),
        _landmark("lip_lower", "Lower lip", GROUP_MOUTH, SOURCE_JOINT, "FACIAL_C_LipLower",
                  "Center of the lower lip, on the edge where the lips meet."),
    ]
    + _pair("lip_corner", "Lip corner", GROUP_MOUTH, "LipCorner", "Corner of the mouth, where the lips meet.")
    + _pair("cheek", "Cheekbone", GROUP_JAW, "CheekOuter", "Highest point of the cheekbone.")
    + _pair("jaw_corner", "Jaw corner", GROUP_JAW, "Jawline", "Angle of the jaw, below the ear.")
    + _pair("ear", "Ear", GROUP_JAW, "Ear", "Where the ear connects to the head (in front of the ear canal).")
    + [
        _landmark("chin", "Chin", GROUP_JAW, SOURCE_JOINT, "FACIAL_C_Chin", "Most forward point of the chin."),
        _landmark("under_chin", "Under chin", GROUP_NECK, SOURCE_JOINT, "FACIAL_C_UnderChin",
                  "Underside of the chin, where the jaw turns into the neck."),
        _landmark("adams_apple", "Throat", GROUP_NECK, SOURCE_JOINT, "FACIAL_C_AdamsApple",
                  "Front of the throat (Adam's apple)."),
        _landmark("neck_back", "Neck back", GROUP_NECK, SOURCE_JOINT, "FACIAL_C_NeckBackA",
                  "Back of the neck, at the same height as the throat landmark."),
    ]
)

MINIMUM_PLACED_FOR_PREDICTION = 4


def get_landmark_keys():
    """Gets every landmark key in display order.

    Returns:
        list: Landmark keys.
    """
    return [landmark["key"] for landmark in LANDMARKS]


def get_landmark(key):
    """Gets a landmark definition by key.

    Args:
        key (str): Landmark key.

    Returns:
        dict or None: Landmark definition.
    """
    for landmark in LANDMARKS:
        if landmark["key"] == key:
            return landmark
    return None


def get_groups():
    """Gets landmark groups in display order.

    Returns:
        list: Group names.
    """
    groups = []
    for landmark in LANDMARKS:
        if landmark["group"] not in groups:
            groups.append(landmark["group"])
    return groups


def mirror_point(point):
    """Mirrors a point across the YZ plane (X = 0).

    Args:
        point (list): [x, y, z].

    Returns:
        list: Mirrored point.
    """
    return [-point[0], point[1], point[2]]


LANDMARK_FILE_FORMAT = "metahuman_landmarks"
LANDMARK_FILE_VERSION = 1
LANDMARK_FILE_EXTENSION = ".json"


def build_landmark_file_data(target_meshes, landmark_data):
    """Builds the content of a landmark progress file.

    Args:
        target_meshes (list): Custom mesh names.
        landmark_data (dict): Landmark key to {"position": [x, y, z], "state": int}.

    Returns:
        dict: JSON-compatible data.
    """
    return {
        "format": LANDMARK_FILE_FORMAT,
        "version": LANDMARK_FILE_VERSION,
        "target_meshes": list(target_meshes or []),
        "landmarks": {key: {"position": [float(value) for value in data["position"]], "state": int(data["state"])}
                      for key, data in (landmark_data or {}).items()},
    }


def parse_landmark_file_data(file_data):
    """Reads landmark progress data (from a landmark file or a package's fit_data.json).

    Unknown landmark keys and malformed entries are skipped.

    Args:
        file_data (dict): Loaded JSON data.

    Returns:
        tuple: (list, dict) Target mesh names and landmark key to {"position": [x, y, z], "state": int}.

    Raises:
        ValueError: When the data holds no landmarks.
    """
    if not isinstance(file_data, dict) or not isinstance(file_data.get("landmarks"), dict):
        raise ValueError("This file has no MetaHuman landmarks.")
    known_keys = set(get_landmark_keys())
    landmark_data = {}
    for key, data in file_data["landmarks"].items():
        position = data.get("position") if isinstance(data, dict) else None
        if key not in known_keys or not isinstance(position, (list, tuple)) or len(position) != 3:
            continue
        try:
            landmark_data[key] = {"position": [float(value) for value in position], "state": int(data.get("state", 2))}
        except (TypeError, ValueError):
            continue
    if not landmark_data:
        raise ValueError("This file has no usable MetaHuman landmarks.")
    target_meshes = [name for name in file_data.get("target_meshes") or [] if isinstance(name, str) and name]
    return target_meshes, landmark_data
