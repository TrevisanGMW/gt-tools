"""
MetaHuman Biped Mapping - Matches MetaHuman joints to the auto rigger biped template guides (proxies).

Used to export a biped rig project whose guides sit on a MetaHuman skeleton, and to drive the MetaHuman body
from that rig. Guides are addressed by (side, proxy name), where side is "C", "L" or "R" and the proxy name is the
template's name without prefix (e.g. ("L", "upperArm")).

Pure Python: importable and testable outside Maya.
"""

import math
import os

SIDE_CENTER = "C"
SIDE_LEFT = "L"
SIDE_RIGHT = "R"
SIDE_SUFFIXES = {SIDE_LEFT: "l", SIDE_RIGHT: "r"}
SPINE_COUNT = 4  # MetaHuman has spine_01 to spine_05: four spine guides plus the chest guide.
FINGER_NAMES = ("index", "middle", "ring", "pinky")

# Center guides placed directly on a MetaHuman joint. Key: proxy name, Value: MetaHuman joint.
CENTER_JOINTS = {
    "root": "root",
    "hips": "pelvis",
    "spine01": "spine_01",
    "spine02": "spine_02",
    "spine03": "spine_03",
    "spine04": "spine_04",
    "spine05": "spine_05",
    "neck01": "neck_01",
    "neck02": "neck_02",
    "head": "head",
}
# Side guides placed directly on a MetaHuman joint. Key: proxy name, Value: joint name without side suffix.
SIDE_JOINTS = {
    "clavicle": "clavicle",
    "upperArm": "upperarm",
    "lowerArm": "lowerarm",
    "hand": "hand",
    "upperLeg": "thigh",
    "lowerLeg": "calf",
    "foot": "foot",
    "ball": "ball",
    "thumb01": "thumb_01",
    "thumb02": "thumb_02",
    "thumb03": "thumb_03",
}
for _finger_name in FINGER_NAMES:
    SIDE_JOINTS[f"{_finger_name}Meta"] = f"{_finger_name}_metacarpal"
    for _index in range(1, 4):
        SIDE_JOINTS[f"{_finger_name}0{_index}"] = f"{_finger_name}_0{_index}"
# Finger tips: extrapolated from the last two finger joints. Key: tip proxy, Value: (joint 02, joint 03).
FINGER_TIPS = {"thumbEnd": ("thumb_02", "thumb_03")}
for _finger_name in FINGER_NAMES:
    FINGER_TIPS[f"{_finger_name}End"] = (f"{_finger_name}_02", f"{_finger_name}_03")
# Face joints used for the head guides (read from the face part).
JAW_JOINTS = ("FACIAL_C_Jaw", "FACIAL_C_JawRecess")
CHIN_JOINTS = ("FACIAL_C_Chin", "FACIAL_C_JawChin")
EYE_JOINTS = {SIDE_LEFT: ("FACIAL_L_Eye", "FACIAL_L_EyeParallel"), SIDE_RIGHT: ("FACIAL_R_Eye", "FACIAL_R_EyeParallel")}
# MetaHuman joints driven by the rig, in parent-to-child order (so constraints are created top-down).
DRIVEN_CENTER = ("root", "pelvis", "spine_01", "spine_02", "spine_03", "spine_04", "spine_05", "neck_01", "neck_02",
                 "head")
HEAD_END_OFFSET_RATIO = 0.115  # Head end height above the head joint, as a fraction of the head joint height.
HEEL_OFFSET_RATIO = 0.4  # Heel distance behind the ankle, as a fraction of the ankle-to-ball distance.
TOE_OFFSET_RATIO = 0.75  # Toe tip distance in front of the ball, as a fraction of the ankle-to-ball distance.
THUMB_PALM_TILT = 1.2  # How much the thumb pad faces the palm (vs. across it, towards the middle finger base).
BANK_OFFSET = 7.0  # Foot bank guides distance from the ball (cm), matching the biped template.
# Finger chains used to orient the finger guides: (guide prefix, MetaHuman joint prefix, first joint index).
FINGER_CHAINS = (
    ("thumb", "thumb", 1),
    ("index", "index", 0),
    ("middle", "middle", 0),
    ("ring", "ring", 0),
    ("pinky", "pinky", 0),
)


def get_side_joint(base_name, side):
    """Builds a MetaHuman side joint name.

    Args:
        base_name (str): Joint name without side. e.g. "upperarm".
        side (str): SIDE_LEFT or SIDE_RIGHT.

    Returns:
        str: Joint name. e.g. "upperarm_l".
    """
    return f"{base_name}_{SIDE_SUFFIXES[side]}"


def _add(vector_a, vector_b):
    """Adds two 3D vectors.

    Args:
        vector_a (list): First vector.
        vector_b (list): Second vector.

    Returns:
        list: Sum.
    """
    return [value_a + value_b for value_a, value_b in zip(vector_a, vector_b)]


def _subtract(vector_a, vector_b):
    """Subtracts two 3D vectors.

    Args:
        vector_a (list): First vector.
        vector_b (list): Second vector.

    Returns:
        list: vector_a - vector_b.
    """
    return [value_a - value_b for value_a, value_b in zip(vector_a, vector_b)]


def _scale(vector, factor):
    """Scales a 3D vector.

    Args:
        vector (list): Vector.
        factor (float): Scale factor.

    Returns:
        list: Scaled vector.
    """
    return [value * factor for value in vector]


def _first_available(positions, joint_names):
    """Gets the position of the first joint that exists.

    Args:
        positions (dict): Joint name to position.
        joint_names (tuple): Candidates in order of preference.

    Returns:
        list or None: Position, or None when none exists.
    """
    for joint_name in joint_names:
        if joint_name in positions:
            return list(positions[joint_name])
    return None


def compute_guide_positions(positions):
    """Computes the biped guide positions from MetaHuman joint positions.

    Args:
        positions (dict): Joint name (no namespace) to world position [x, y, z]. Body joints are required;
                          face joints add the jaw and eye guides.

    Returns:
        tuple: (dict, list) Guide positions keyed by (side, proxy name), and the names of missing joints.
    """
    guides = {}
    missing = []
    for proxy_name, joint_name in CENTER_JOINTS.items():
        if joint_name in positions:
            guides[(SIDE_CENTER, proxy_name)] = list(positions[joint_name])
        else:
            missing.append(joint_name)
    head = guides.get((SIDE_CENTER, "head"))
    if head:
        guides[(SIDE_CENTER, "headEnd")] = _add(head, [0.0, head[1] * HEAD_END_OFFSET_RATIO, 0.0])
    jaw = _first_available(positions, JAW_JOINTS)
    chin = _first_available(positions, CHIN_JOINTS)
    if jaw:
        guides[(SIDE_CENTER, "jaw")] = jaw
    if chin:
        guides[(SIDE_CENTER, "jawEnd")] = chin
    for side in (SIDE_LEFT, SIDE_RIGHT):
        eye = _first_available(positions, EYE_JOINTS[side])
        if eye:
            guides[(side, "eye")] = eye
        for proxy_name, base_name in SIDE_JOINTS.items():
            joint_name = get_side_joint(base_name, side)
            if joint_name in positions:
                guides[(side, proxy_name)] = list(positions[joint_name])
            else:
                missing.append(joint_name)
        for tip_name, (second_name, third_name) in FINGER_TIPS.items():
            second = positions.get(get_side_joint(second_name, side))
            third = positions.get(get_side_joint(third_name, side))
            if second and third:
                guides[(side, tip_name)] = _add(third, _subtract(third, second))
        foot = guides.get((side, "foot"))
        ball = guides.get((side, "ball"))
        if foot and ball:
            foot_to_ball = _subtract([ball[0], 0.0, ball[2]], [foot[0], 0.0, foot[2]])
            guides[(side, "heel")] = _add([foot[0], 0.0, foot[2]], _scale(foot_to_ball, -HEEL_OFFSET_RATIO))
            guides[(side, "toe")] = _add([ball[0], 0.0, ball[2]], _scale(foot_to_ball, TOE_OFFSET_RATIO))
            guides[(side, "bankLeft")] = [ball[0] + BANK_OFFSET, 0.0, ball[2]]
            guides[(side, "bankRight")] = [ball[0] - BANK_OFFSET, 0.0, ball[2]]
    return guides, missing


def get_driven_joints():
    """Lists the MetaHuman body joints driven by the rig with the guide that drives each one.

    Returns:
        list: (MetaHuman joint, (side, proxy name)) pairs in parent-to-child order.
    """
    center_lookup = {joint_name: proxy_name for proxy_name, joint_name in CENTER_JOINTS.items()}
    pairs = [(joint_name, (SIDE_CENTER, center_lookup[joint_name])) for joint_name in DRIVEN_CENTER]
    for side in (SIDE_LEFT, SIDE_RIGHT):
        for proxy_name, base_name in SIDE_JOINTS.items():
            pairs.append((get_side_joint(base_name, side), (side, proxy_name)))
    return pairs


def get_side_from_class_name(class_name):
    """Gets the side of an auto rigger module from its class name.

    Args:
        class_name (str): Module class name. e.g. "ModuleBipedArmLeft".

    Returns:
        str: SIDE_LEFT, SIDE_RIGHT or SIDE_CENTER.
    """
    if class_name.endswith("Left"):
        return SIDE_LEFT
    if class_name.endswith("Right"):
        return SIDE_RIGHT
    return SIDE_CENTER


def build_project_path_value(package_dir, project_dir):
    """Builds the package path stored in a rig project (relative to "{project-dir}" when inside it).

    Args:
        package_dir (str): Character package folder.
        project_dir (str): Folder that holds the rig project file.

    Returns:
        str: Path value. e.g. "{project-dir}/metahuman/character".
    """
    if not package_dir:
        return ""
    try:
        relative_path = os.path.relpath(os.path.abspath(package_dir), os.path.abspath(project_dir))
    except ValueError:
        return os.path.normpath(package_dir).replace("\\", "/")
    if relative_path.startswith(".."):
        return os.path.normpath(package_dir).replace("\\", "/")
    if relative_path == ".":
        return "{project-dir}"
    return "{project-dir}/" + relative_path.replace("\\", "/")


def _dot(vector_a, vector_b):
    """Dot product of two 3D vectors.

    Args:
        vector_a (list): First vector.
        vector_b (list): Second vector.

    Returns:
        float: Dot product.
    """
    return sum(value_a * value_b for value_a, value_b in zip(vector_a, vector_b))


def _cross(vector_a, vector_b):
    """Cross product of two 3D vectors.

    Args:
        vector_a (list): First vector.
        vector_b (list): Second vector.

    Returns:
        list: Cross product.
    """
    return [
        vector_a[1] * vector_b[2] - vector_a[2] * vector_b[1],
        vector_a[2] * vector_b[0] - vector_a[0] * vector_b[2],
        vector_a[0] * vector_b[1] - vector_a[1] * vector_b[0],
    ]


def _normalize(vector):
    """Normalizes a 3D vector.

    Args:
        vector (list): Vector.

    Returns:
        list or None: Unit vector, or None when the vector is too short.
    """
    length = math.sqrt(_dot(vector, vector))
    if length < 1e-6:
        return None
    return [value / length for value in vector]


def build_frame(aim, up):
    """Builds an orthonormal frame whose X axis follows "aim" and whose Y axis is as close as possible to "up".

    Args:
        aim (list): Aim direction.
        up (list): Approximate up direction.

    Returns:
        tuple or None: (x_axis, y_axis, z_axis) unit vectors, or None when aim and up are parallel or too short.
    """
    x_axis = _normalize(aim)
    if x_axis is None:
        return None
    z_axis = _normalize(_cross(x_axis, up))
    if z_axis is None:
        return None
    return x_axis, _cross(z_axis, x_axis), z_axis


def frame_to_euler_xyz(x_axis, y_axis, z_axis):
    """Converts a rotation frame to Maya Euler angles (rotate order XYZ).

    Args:
        x_axis (list): Local X axis in world space.
        y_axis (list): Local Y axis in world space.
        z_axis (list): Local Z axis in world space.

    Returns:
        list: Rotation [x, y, z] in degrees.
    """
    sine_y = max(-1.0, min(1.0, -x_axis[2]))
    rotate_y = math.asin(sine_y)
    if abs(math.cos(rotate_y)) > 1e-6:
        rotate_x = math.atan2(y_axis[2], z_axis[2])
        rotate_z = math.atan2(x_axis[1], x_axis[0])
    else:  # Gimbal lock: put the remaining rotation on X.
        rotate_x = math.atan2(-z_axis[1], y_axis[1])
        rotate_z = 0.0
    return [math.degrees(rotate_x), math.degrees(rotate_y), math.degrees(rotate_z)]


def get_hand_back_normal(positions, side):
    """Gets the direction the back of a hand faces (the up direction of the hand and finger guides).

    Args:
        positions (dict): Joint name to world position.
        side (str): SIDE_LEFT or SIDE_RIGHT.

    Returns:
        list or None: Unit vector, or None when the hand joints are missing.
    """
    hand = positions.get(get_side_joint("hand", side))
    index = _first_available(positions, (get_side_joint("index_01", side), get_side_joint("index_metacarpal", side)))
    pinky = _first_available(positions, (get_side_joint("pinky_01", side), get_side_joint("pinky_metacarpal", side)))
    if not hand or not index or not pinky:
        return None
    to_index = _subtract(index, hand)
    to_pinky = _subtract(pinky, hand)
    if side == SIDE_LEFT:
        return _normalize(_cross(to_index, to_pinky))
    return _normalize(_cross(to_pinky, to_index))


def get_finger_guide_chain(guide_prefix, joint_prefix, first_index, side):
    """Lists the guides of one finger with the MetaHuman joints that give their direction.

    Args:
        guide_prefix (str): Guide name prefix. e.g. "index".
        joint_prefix (str): MetaHuman joint prefix. e.g. "index".
        first_index (int): 0 when the finger has a metacarpal guide, 1 when it starts at joint 01 (thumb).
        side (str): SIDE_LEFT or SIDE_RIGHT.

    Returns:
        list: (guide name, joint name) pairs from the base of the finger to its tip joint (03).
    """
    chain = []
    for index in range(first_index, 4):
        if index == 0:
            chain.append((f"{guide_prefix}Meta", get_side_joint(f"{joint_prefix}_metacarpal", side)))
        else:
            chain.append((f"{guide_prefix}0{index}", get_side_joint(f"{joint_prefix}_0{index}", side)))
    return chain


def compute_guide_rotations(positions):
    """Computes hand and finger guide rotations that match the MetaHuman hand pose.

    The biped template expects a T-pose hand (fingers along X, back of the hand up). These rotations turn each guide
    to the MetaHuman hand, so the rig joints and controls follow the MetaHuman wrist and finger directions and the
    finger curl bends towards the palm.

    Args:
        positions (dict): Joint name (no namespace) to world position [x, y, z].

    Returns:
        dict: Guide rotations [x, y, z] (degrees, rotate order XYZ) keyed by (side, proxy name).
    """
    rotations = {}
    for side in (SIDE_LEFT, SIDE_RIGHT):
        direction_sign = 1.0 if side == SIDE_LEFT else -1.0
        back_normal = get_hand_back_normal(positions, side)
        hand = positions.get(get_side_joint("hand", side))
        middle = _first_available(positions, (get_side_joint("middle_01", side),
                                              get_side_joint("middle_metacarpal", side)))
        if back_normal is None or not hand or not middle:
            continue
        hand_frame = build_frame(_scale(_subtract(middle, hand), direction_sign), back_normal)
        if hand_frame:
            rotations[(side, "hand")] = frame_to_euler_xyz(*hand_frame)
        for guide_prefix, joint_prefix, first_index in FINGER_CHAINS:
            guide_chain = get_finger_guide_chain(guide_prefix, joint_prefix, first_index, side)
            chain = [(guide_name, positions.get(joint_name)) for guide_name, joint_name in guide_chain]
            if any(position is None for _, position in chain):
                continue
            end_name = f"{guide_prefix}End"
            directions = [_subtract(chain[index + 1][1], chain[index][1]) for index in range(len(chain) - 1)]
            directions.extend([directions[-1], directions[-1]])  # Joint 03 and the tip follow the last segment.
            guide_names = [guide_name for guide_name, _ in chain] + [end_name]
            guide_positions = [position for _, position in chain] + [chain[-1][1]]
            for guide_name, direction, guide_position in zip(guide_names, directions, guide_positions):
                if guide_prefix == "thumb":
                    thumb_back = get_thumb_back_normal(guide_position, direction, middle, back_normal)
                    frame = build_thumb_frame(direction, thumb_back)
                else:
                    frame = build_frame(_scale(direction, direction_sign), back_normal)
                if frame:
                    rotations[(side, guide_name)] = frame_to_euler_xyz(*frame)
    return rotations


def get_thumb_back_normal(joint_position, direction, palm_target, back_normal):
    """Gets the direction the back (nail side) of a thumb joint faces.

    A thumb doesn't flex towards the palm normal like the fingers: it closes across the palm. Its pad faces the
    palm center (the middle finger base), tilted towards the palm, so its curl axis (Z) closes the hand into a fist.

    Args:
        joint_position (list): Thumb joint position.
        direction (list): Thumb segment direction.
        palm_target (list): Point the thumb closes towards (the middle finger base).
        back_normal (list): Back of the hand direction.

    Returns:
        list: Unit vector perpendicular to the thumb direction (the hand's back normal when it can't be computed).
    """
    to_target = _normalize(_subtract(palm_target, joint_position))
    unit_direction = _normalize(direction)
    if to_target is None or unit_direction is None:
        return back_normal
    pad = _add(to_target, _scale(back_normal, -THUMB_PALM_TILT))
    pad = _normalize(_subtract(pad, _scale(unit_direction, _dot(pad, unit_direction))))
    return _scale(pad, -1.0) if pad else back_normal


def build_thumb_frame(direction, back_normal):
    """Builds a thumb guide frame. The template's thumb guides point along Z (forward) with Y up.

    Args:
        direction (list): Thumb segment direction.
        back_normal (list): Back of the hand direction.

    Returns:
        tuple or None: (x_axis, y_axis, z_axis) unit vectors, or None when the directions are parallel.
    """
    z_axis = _normalize(direction)
    if z_axis is None:
        return None
    x_axis = _normalize(_cross(back_normal, z_axis))
    if x_axis is None:
        return None
    return x_axis, _cross(z_axis, x_axis), z_axis


# Control shape multipliers applied after the rig is built (the biped template sizes some shapes from joint distances
# that are longer on a MetaHuman, such as the neck). Users can edit them in the generated Python module.
CONTROL_SHAPE_SCALES = {
    "C_neck02_CTRL": 0.55,
    "C_neck01_CTRL": 0.85,
    "C_head_CTRL": 0.85,
    "C_headOffset_CTRL": 0.85,
    "C_cog_CTRL": 0.85,
    "C_cogOffset_CTRL": 0.85,
    "C_hips_CTRL": 0.85,
    "C_hipsOffset_CTRL": 0.85,
    "C_spine01_CTRL": 0.85,
    "C_spine02_CTRL": 0.85,
    "C_spine03_CTRL": 0.85,
    "C_spine04_CTRL": 0.85,
    "C_spine05_CTRL": 0.85,
    "C_spineMid_IK_CTRL": 0.85,
    "C_spine_IK_CTRL": 0.85,
    "C_spineOffset_IK_CTRL": 0.85,
}
# Fingers control settings for a MetaHuman thumb: the template's thumb limits keep it almost still in a fist.
CONTROL_ATTRIBUTE_VALUES = {}
for _side in ("L", "R"):
    CONTROL_ATTRIBUTE_VALUES.update({
        f"{_side}_fingers_CTRL.rotMultiplierThumb": 0.5,
        f"{_side}_fingers_CTRL.fistPoseLimitThumb01": 0.0,
        f"{_side}_fingers_CTRL.fistPoseLimitThumb02": -20.0,
        f"{_side}_fingers_CTRL.fistPoseLimitThumb03": -40.0,
    })
# Control shapes moved (world space) part of the way from one joint to another. A MetaHuman clavicle starts next to
# the spine, so the template's clavicle shape would sit under the neck: it is moved toward its shoulder.
CONTROL_SHAPE_SLIDES = {
    f"{_side}_clavicle_CTRL": [f"{_side}_clavicle_JNT", f"{_side}_upperArm_JNT", 0.45] for _side in ("L", "R")
}
ADJUSTMENTS_MODULE_NAME = "MetaHuman Rig Adjustments"


def build_adjustments_code(shape_scales, attribute_values, shape_slides=None):
    """Builds the Python code of the "MetaHuman Rig Adjustments" auto rigger module.

    Args:
        shape_scales (dict): Control name to shape scale multiplier.
        attribute_values (dict): "control.attribute" to value.
        shape_slides (dict, optional): Control name to [start joint, end joint, fraction]: moves the control shapes
            by that fraction of the start-to-end vector (world space).

    Returns:
        str: Python code.
    """
    lines = [
        "# Written by MetaHuman Manager. Runs after the rig is built: resizes control shapes to MetaHuman",
        "# proportions, moves the clavicle shapes toward the shoulders and sets the thumb fist limits.",
        "# Edit the numbers, or deactivate this module.",
        "# A Shapes Snapshot module placed after it has the last word on shapes.",
        "import maya.cmds as cmds",
        "import gt.core.transform as core_trans",
        "",
        "shape_scales = {",
    ]
    lines.extend(f'    "{control_name}": {float(scale)},' for control_name, scale in shape_scales.items())
    lines.extend(["}", "attribute_values = {"])
    lines.extend(f'    "{attribute}": {float(value)},' for attribute, value in attribute_values.items())
    lines.extend(["}", "shape_slides = {"])
    lines.extend(f'    "{control_name}": ["{start}", "{end}", {float(fraction)}],'
                 for control_name, (start, end, fraction) in (shape_slides or {}).items())
    lines.extend([
        "}",
        "for control_name, scale in shape_scales.items():",
        "    for control in cmds.ls(control_name, type=\"transform\") or []:",
        "        core_trans.scale_shapes(obj_transform=control, offset=scale)",
        "for control_name, (start_joint, end_joint, fraction) in shape_slides.items():",
        "    if not cmds.objExists(control_name) or not cmds.objExists(start_joint) or not cmds.objExists(end_joint):",
        "        continue",
        "    start = cmds.xform(start_joint, query=True, worldSpace=True, translation=True)",
        "    end = cmds.xform(end_joint, query=True, worldSpace=True, translation=True)",
        "    offset = [(end_value - start_value) * fraction for start_value, end_value in zip(start, end)]",
        "    for shape in cmds.listRelatives(control_name, shapes=True, fullPath=True) or []:",
        "        cmds.move(*offset, f\"{shape}.cv[*]\", relative=True, worldSpace=True)",
        "for attribute, value in attribute_values.items():",
        "    if cmds.objExists(attribute):",
        "        cmds.setAttr(attribute, value)",
    ])
    return "\n".join(lines) + "\n"
