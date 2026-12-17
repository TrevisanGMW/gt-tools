"""
Moves a Cascadeur character from point A to point B and uses Cascadeur's AI
interpolation between the two poses. Short moves (about 1 to 2 meters in 1 to 2
seconds) give the most natural results.

Only two keys are left on every layer: pose A at frame 0 and pose B at the
"cascadeur-frames" frame. Any other keys (for example from an imported FBX
animation) are removed so they cannot pull the character elsewhere.

Input: an .fbx animation for the same skeleton as the rig. The rigged .casc from
"cascadeur-rig-scene" is loaded and the FBX animation is imported onto it. Pose A is
the FBX's first frame. Set the task's Open Input to None (Auto would also import the
FBX as a bare skeleton first, which is then replaced).

Run Mode: Quick or Session

Optional project variables:
    cascadeur-distance: Distance in centimeters. Default: 150.0
    cascadeur-frames: Frame of pose B. Pose A is frame 0. Default: 45
    cascadeur-direction: auto, x, -x, z, or -z. Default: auto (the way the feet point)
    cascadeur-rig-scene: Rigged .casc for the FBX. Relative paths start at the project folder.

The task saves the scene to output_path after this script when "Save Output" is on.
Works with point-based Cascadeur rigs (objects with the "Point" behaviour).
"""

import os
import numpy
import pycsc

DIRECTION_VECTORS = {"x": (1.0, 0.0, 0.0), "-x": (-1.0, 0.0, 0.0), "z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0)}
FOOT_TOE_PAIRS = (("foot_MainPoint_l", "ball_MainPoint_l"), ("foot_MainPoint_r", "ball_MainPoint_r"))
PROBE_POINT = "pelvis_MainPoint"


def get_setting(name, default):
    """Gets a project variable, or a default when it is empty.

    Args:
        name (str): Variable name.
        default (object): Value used when the variable is empty.

    Returns:
        object: Variable value or default.
    """
    value = environment_variables.get(name, "")
    return value if str(value).strip() else default


def open_character():
    """Loads the rig scene and imports the FBX animation onto it."""
    if not input_path.lower().endswith(".fbx"):
        fail(f"This script expects an .fbx input, got: {input_path}")
    rig_scene = str(get_setting("cascadeur-rig-scene", "")).strip()
    if not rig_scene:
        fail("Set the 'cascadeur-rig-scene' project variable to a rigged .casc.")
    if not os.path.isabs(rig_scene):
        rig_scene = os.path.join(job.get("project_dir", ""), rig_scene)
    load_scene(rig_scene)
    # FBX animation is only pasted onto selected objects (matched by name), so select
    # everything first. The FBX joint hierarchy must match the rig's.
    py_scene = pycsc.wrap(scene)
    py_scene.select(py_scene.get_scene_objects())
    loader = app.get_tools_manager().get_tool("FbxSceneLoader").get_fbx_loader(scene_view)
    loader.import_animation_to_selected_objects(input_path)
    pycsc.wrap(scene).select([])
    log(f"Imported FBX animation onto rig: {input_path}")


def get_point_objects():
    """Gets every rig point in the scene.

    Returns:
        dict: Object name mapped to object ID.
    """
    return {point.name: point.handle for point in pycsc.wrap(scene).get_scene_objects(with_behaviour="Point")}


def read_positions(object_ids, frame):
    """Reads the global position of each object at a frame.

    Args:
        object_ids (dict): Object name mapped to object ID.
        frame (int): Frame to read.

    Returns:
        dict: Object name mapped to position (numpy array).
    """
    positions = {}

    def read(model, update, scene_updater, session):
        """Records object positions at the requested frame.

        Args:
            model (object): Cascadeur scene model.
            update (object): Scene update used to look up objects by ID.
            scene_updater (object): Cascadeur scene update controller.
            session (object): Current scene editing session.
        """
        for object_name, object_id in object_ids.items():
            node = update.get_object_by_id(object_id).root_group().node_deep("Position")
            if node:
                positions[object_name] = numpy.array(node.value(frame), dtype=numpy.float32)

    if not scene.modify_update_with_session("Read positions", read):
        fail("Could not read positions. Check the Cascadeur log.")
    return positions


def get_direction(direction_name, positions):
    """Gets the move direction on the ground plane.

    Args:
        direction_name (str): auto, x, -x, z, or -z.
        positions (dict): Point positions at frame 0.

    Returns:
        numpy.ndarray: Unit direction vector.
    """
    if direction_name in DIRECTION_VECTORS:
        return numpy.array(DIRECTION_VECTORS[direction_name], dtype=numpy.float32)
    forward = numpy.zeros(3, dtype=numpy.float32)
    for foot_name, toe_name in FOOT_TOE_PAIRS:
        if foot_name in positions and toe_name in positions:
            forward += positions[toe_name] - positions[foot_name]
    forward[1] = 0.0
    length = float(numpy.linalg.norm(forward))
    if length < 1e-4:
        log("Could not read the feet direction. Using +Z.")
        return numpy.array(DIRECTION_VECTORS["z"], dtype=numpy.float32)
    return forward / length


def remove_extra_keys(layers_editor, layers_viewer, layer_ids, keep_frames):
    """Removes every key except the given frames.

    Args:
        layers_editor (csc.layers.LayersEditor): Layers editor of the current edit.
        layers_viewer (csc.layers.Viewer): Layers viewer of the scene.
        layer_ids (list): Layers to clean.
        keep_frames (tuple): Frames whose keys are kept.

    Returns:
        int: Number of removed keys.
    """
    removed_count = 0
    for layer_id in layer_ids:
        for frame in list(layers_viewer.layer(layer_id).key_frame_indices()):
            if frame not in keep_frames:
                layers_editor.unset_section(frame, layer_id)
                removed_count += 1
    return removed_count


def key_a_to_b(point_ids, start_positions, offset, end_frame, interpolation):
    """Keys pose A at frame 0 and pose B at end_frame, with nothing else on the timeline.

    Cascadeur only updates frames before the last timeline frame, so the timeline is
    first extended with a temporary key one frame after B. That key still holds the
    original pose, so it is removed afterwards; left in place it makes the character
    pop back to point A right after B.

    Args:
        point_ids (dict): Object name mapped to object ID.
        start_positions (dict): Object name mapped to frame 0 position.
        offset (numpy.ndarray): Movement from point A to point B.
        end_frame (int): Frame of pose B.
        interpolation (csc.layers.layer.Interpolation): Interpolation from A to B.

    Returns:
        bool: True when Cascadeur accepted the edit.
    """
    keep_frames = (0, end_frame)

    def set_interpolation(section):
        """Sets the interpolation mode for the interval following this section.

        Args:
            section (csc.layers.layer.Section): Layer section to update.
        """
        section.interval.interpolation = interpolation

    def animate(model, update, scene_updater, session):
        """Keys the start and offset poses and interpolates the motion between them.

        Args:
            model (object): Cascadeur scene model.
            update (object): Scene update used to look up objects by ID.
            scene_updater (object): Cascadeur scene update controller.
            session (object): Current scene editing session.
        """
        layers_editor = model.layers_editor()
        layers_viewer = scene.layers_viewer()
        all_layer_ids = [layer_id for layer_id in layers_viewer.all_layer_ids() if not layer_id.is_null()]
        for layer_id in all_layer_ids:
            layers_editor.set_section(csc.layers.layer.Section(), end_frame + 1, layer_id)
        model.fit_animation_size_by_layers()
        scene_updater.generate_update()

        nodes = []
        actuals = set()
        for point_name, point_id in point_ids.items():
            node = update.get_object_by_id(point_id).root_group().node_deep("Position")
            if node and point_name in start_positions:
                nodes.append((node, start_positions[point_name]))
                actuals.add(node.data_id())
        point_layer_ids = list(layers_viewer.layer_ids_by_obj_ids(list(point_ids.values())))

        for frame, factor in ((0, 0.0), (end_frame, 1.0)):
            for node, start_position in nodes:
                node.set_value(start_position + offset * factor, frame)
            for layer_id in point_layer_ids:
                layers_editor.set_fixed_interpolation_or_key_if_need(layer_id, frame, True)
            scene_updater.run_update(actuals, frame)

        state["removed_keys"] = remove_extra_keys(layers_editor, layers_viewer, all_layer_ids, keep_frames)
        for layer_id in point_layer_ids:
            layers_editor.change_section(0, layer_id, set_interpolation)
        layers_editor.normalize_sections(scene)
        model.fit_animation_size_by_layers()
        interpolator = scene_updater.get_interpolator()
        interpolator.reload()
        interpolator.interpolate()

    state = {"removed_keys": 0}
    accepted = scene.modify_update_with_session("Move character A to B", animate)
    if state["removed_keys"]:
        log(f"Removed {state['removed_keys']} key(s) outside frames {keep_frames}.")
    return accepted


def log_keys_and_probe(point_ids, end_frame, label):
    """Logs the remaining key frames and the probe point at the start, middle, and end.

    Args:
        point_ids (dict): Object name mapped to object ID.
        end_frame (int): Frame of pose B.
        label (str): Text shown before each line.
    """
    layers_viewer = scene.layers_viewer()
    key_sets = set()
    for layer_id in layers_viewer.layer_ids_by_obj_ids(list(point_ids.values())):
        key_sets.add(tuple(layers_viewer.layer(layer_id).key_frame_indices()))
    log(f"{label} key frames on point layers: {sorted(key_sets)}")
    probe_name = PROBE_POINT if PROBE_POINT in point_ids else next(iter(point_ids))
    for frame in (0, end_frame // 2, end_frame):
        position = read_positions({probe_name: point_ids[probe_name]}, frame).get(probe_name)
        log(f"{label} {probe_name} frame {frame}: {position.round(1).tolist() if position is not None else None}")


def move_a_to_b(distance, end_frame, direction_name, interpolation, label):
    """Opens the character and keys it from A to B.

    Args:
        distance (float): Distance in centimeters.
        end_frame (int): Frame of pose B.
        direction_name (str): auto, x, -x, z, or -z.
        interpolation (csc.layers.layer.Interpolation): Interpolation from A to B.
        label (str): Text used in log lines.
    """
    if end_frame < 1:
        fail(f"cascadeur-frames must be 1 or more, got {end_frame}.")
    point_ids = get_point_objects()
    if not point_ids:
        fail("No rig points found. This script needs a point-based Cascadeur rig.")
    start_positions = read_positions(point_ids, 0)
    direction = get_direction(direction_name, start_positions)
    direction_text = direction.round(3).tolist()
    log(f"Moving {len(point_ids)} points by {distance} cm toward {direction_text} ({label}).")
    if not key_a_to_b(point_ids, start_positions, direction * distance, end_frame, interpolation):
        fail("Cascadeur rejected the animation edit. Check the Cascadeur log.")
    log_keys_and_probe(point_ids, end_frame, label)


def main():
    """Moves the character from point A to point B (AI)."""
    open_character()
    move_a_to_b(
        distance=float(get_setting("cascadeur-distance", 150.0)),
        end_frame=int(get_setting("cascadeur-frames", 45)),
        direction_name=str(get_setting("cascadeur-direction", "auto")).strip().lower(),
        interpolation=csc.layers.layer.Interpolation.AI,
        label="AI",
    )


main()
