"""
Regenerates the frames inside one or more frame ranges with Cascadeur's AI
inbetweening, then (optionally) applies AutoPhysics to the same ranges.

Edit the SETTINGS block below to choose the frame ranges, whether AutoPhysics runs,
and the AutoPhysics settings.

For each range (start, end), every key strictly between start and end is removed on
every layer. The poses at start and end are kept (keyed when they were not keys) and
the interval between them is set to AI interpolation, so Cascadeur generates the
in-between motion from those two poses. Frames outside the ranges are not changed.

Input:
    .casc: a rigged scene. Open Input "Auto" loads it (None also works).
    .fbx: an animation for the same skeleton as the rig, with the same joint
        hierarchy. Set RIG_SCENE below. Set the task's Open Input to None.

Run Mode: Session when APPLY_PHYSICS is True (AutoPhysics solves in the background,
which needs Cascadeur to keep running). Quick is enough when it is False.

The task saves the scene to output_path after this script when "Save Output" is on.
Works with point-based Cascadeur rigs (objects with the "Point" behaviour).
"""

import os
import re
import time
import numpy
import pycsc

# =====================================================================================
# SETTINGS: edit these values.
#
# Optional: a project variable with the name in [brackets] replaces the value here when
# it is set in the Batch Processor project, so one copy of this script can serve
# several projects with different values.
# =====================================================================================

# Frame ranges to regenerate, as (start frame, end frame). The poses on the start and
# end frames are kept, and every frame between them is replaced by AI inbetweening.
# Add one line per range. Ranges may share an end frame but must not overlap.
# [cascadeur-frame-ranges], written like: 100-140, 250-300
FRAME_RANGES = [
    (100, 140),
    (250, 300),
]

# Rigged .casc scene to load when the input is an .fbx animation (the FBX animation is
# imported onto it). Not used for .casc inputs. A relative path starts at the project
# folder, for example "rigs/Hero.casc". [cascadeur-rig-scene]
RIG_SCENE = ""

# True: apply AutoPhysics to each range after the inbetweening (needs Run Mode Session).
# False: inbetweening only. [cascadeur-apply-physics]
APPLY_PHYSICS = True

# AutoPhysics settings, named as in Cascadeur's AutoPhysics settings. The values below
# are Cascadeur's defaults. Strengths go from 0 to 100; False turns that part off.
PHYSICS_STRENGTH = 100  # "Physics" [cascadeur-physics-strength]
PHYSICS_COMPENSATION_MOTION = 50  # [cascadeur-physics-compensation]
PHYSICS_SEPARATION_OF_MOTION = 50  # [cascadeur-physics-separation]
PHYSICS_SECONDARY_MOTION = 50  # [cascadeur-physics-secondary-motion]
PHYSICS_ROTATION_SMOOTHNESS = 50  # [cascadeur-physics-rotation-smoothness]
PHYSICS_TRAJECTORY_SMOOTHNESS = 50  # [cascadeur-physics-trajectory-smoothness]
PHYSICS_FIX_COLLISIONS = True  # True or False [cascadeur-physics-fix-collisions]

# True: AutoPhysics only solves inside each range. Faster, and the frames around the
# range stay exactly the same. False (Cascadeur's default): it solves the whole
# animation, which can shift the frames next to a range by a fraction of a millimeter.
# [cascadeur-physics-work-on-interval]
PHYSICS_WORK_ON_INTERVAL = False

# Frames that receive the AutoPhysics result: "all frames" or "only keys".
# [cascadeur-physics-apply-to]
PHYSICS_APPLY_TO = "all frames"

# Seconds AutoPhysics gets to solve each range before the result is applied. Raise it
# for long animations. [cascadeur-physics-wait]
PHYSICS_WAIT_SECONDS = 10

# =====================================================================================
# End of settings.
# =====================================================================================

PROBE_POINT = "pelvis_MainPoint"
FRAME_RANGE_PATTERN = re.compile(r"^(\d+)\s*(?:-|:|to)\s*(\d+)$")
ON_VALUES = ("on", "true", "yes", "y", "1")
OFF_VALUES = ("off", "false", "no", "n", "0", "disabled")

AUTO_PHYSICS_ENTRY = "tool/auto_physics.json"
SWITCH_AUTO_PHYSICS_ACTION = "AutoPhysicsTool.Switch Auto Physics"
APPLY_AUTO_PHYSICS_ACTION = "AutoPhysicsTool.Snap to Auto Physics"
APPLY_BUTTONS = {"all frames": "All Frames", "only keys": "Only keys"}
DIALOG_WAIT_SECONDS = 15
APPLY_WAIT_SECONDS = 5
# Setting name, its value from the SETTINGS block, the project variable that replaces
# it, and the AutoPhysics "MainSettings" switch and strength keys it is stored in.
PHYSICS_STRENGTH_SETTINGS = (
    ("PHYSICS_STRENGTH", PHYSICS_STRENGTH, "cascadeur-physics-strength",
     "is_need_physics_corrector", "physics_main_alpha"),
    ("PHYSICS_COMPENSATION_MOTION", PHYSICS_COMPENSATION_MOTION, "cascadeur-physics-compensation",
     "is_need_compensation_motion", "compensation_main_alpha"),
    ("PHYSICS_SEPARATION_OF_MOTION", PHYSICS_SEPARATION_OF_MOTION, "cascadeur-physics-separation",
     "is_need_separation_of_motion", "separation_main_alpha"),
    ("PHYSICS_SECONDARY_MOTION", PHYSICS_SECONDARY_MOTION, "cascadeur-physics-secondary-motion",
     "is_need_secondary_motion", "secondary_main_alpha"),
    ("PHYSICS_ROTATION_SMOOTHNESS", PHYSICS_ROTATION_SMOOTHNESS, "cascadeur-physics-rotation-smoothness",
     "is_need_rotation_smoothness", "rotation_main_alpha"),
    ("PHYSICS_TRAJECTORY_SMOOTHNESS", PHYSICS_TRAJECTORY_SMOOTHNESS, "cascadeur-physics-trajectory-smoothness",
     "is_need_trajectory_smoothness", "trajectory_main_alpha"),
)


# ---------------------------------------------------------------- settings


def pick_value(variables, variable_name, default):
    """Gets a project variable, or the SETTINGS value when the variable is empty.

    Args:
        variables (dict): Project variables.
        variable_name (str): Project variable name.
        default (object): Value from the SETTINGS block.

    Returns:
        object: Project variable value, or default.
    """
    value = variables.get(variable_name, "")
    return value if str(value).strip() else default


def get_setting(variable_name, default):
    """Gets a project variable, or the SETTINGS value when the variable is empty.

    Args:
        variable_name (str): Project variable name.
        default (object): Value from the SETTINGS block.

    Returns:
        object: Project variable value, or default.
    """
    return pick_value(environment_variables, variable_name, default)


def parse_switch(value, name):
    """Reads an on/off value.

    Args:
        value (bool or str): True/False, or text such as on, off, true, or false.
        name (str): Setting name used in error messages.

    Returns:
        bool: True for on.
    """
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ON_VALUES:
        return True
    if text in OFF_VALUES:
        return False
    raise ValueError(f"{name} must be True or False (on or off), got '{value}'.")


def parse_strength(value, name):
    """Reads an AutoPhysics strength.

    Args:
        value (int, float, bool, or str): 0 to 100, or False/off to turn it off.
        name (str): Setting name used in error messages.

    Returns:
        tuple: Enabled (bool) and strength (float, or None to keep the stored strength).
    """
    if isinstance(value, bool):
        return value, None
    text = str(value).strip().lower()
    if text in ("on", "true", "yes", "y"):
        return True, None
    if text in ("off", "false", "no", "n", "disabled"):
        return False, None
    try:
        strength = float(text)
    except ValueError:
        raise ValueError(f"{name} must be a number from 0 to 100 or False, got '{value}'.")
    if not 0.0 <= strength <= 100.0:
        raise ValueError(f"{name} must be from 0 to 100, got {strength:g}.")
    return True, strength


def check_frame_ranges(frame_ranges):
    """Sorts frame ranges and checks that each ends after it starts and none overlap.

    Args:
        frame_ranges (list): (start, end) tuples of ints.

    Returns:
        list: Sorted (start, end) tuples.
    """
    frame_ranges = sorted(frame_ranges)
    for start_frame, end_frame in frame_ranges:
        if start_frame < 0:
            raise ValueError(f"Frame range {start_frame}-{end_frame} starts before frame 0.")
        if end_frame <= start_frame:
            raise ValueError(f"Frame range {start_frame}-{end_frame} must end after it starts.")
    for (_previous_start, previous_end), (next_start, _next_end) in zip(frame_ranges, frame_ranges[1:]):
        if next_start < previous_end:
            raise ValueError(f"Frame ranges overlap near frame {next_start}. Ranges may only share an end frame.")
    return frame_ranges


def parse_frame_ranges(value):
    """Reads frame ranges from the SETTINGS block or a project variable.

    Args:
        value (list or str): (start, end) pairs, or text such as "100-140, 250-300"
            (ranges separated by commas or semicolons; "100:140" also works).

    Returns:
        list: Sorted (start, end) tuples of ints.
    """
    if not isinstance(value, str):
        frame_ranges = []
        for frame_range in value or []:
            if isinstance(frame_range, str) or len(frame_range) != 2:
                raise ValueError(f"Frame range {frame_range!r} must be (start frame, end frame).")
            try:
                frame_ranges.append((int(frame_range[0]), int(frame_range[1])))
            except (TypeError, ValueError):
                raise ValueError(f"Frame range {frame_range!r} must use whole frame numbers.")
        return check_frame_ranges(frame_ranges)

    frame_ranges = []
    for part in re.split(r"[,;]", value):
        part = part.strip()
        if not part:
            continue
        match = FRAME_RANGE_PATTERN.match(part)
        if not match:
            raise ValueError(f"Frame range '{part}' must look like 100-140.")
        frame_ranges.append((int(match.group(1)), int(match.group(2))))
    return check_frame_ranges(frame_ranges)


def build_physics_settings(variables):
    """Builds the AutoPhysics settings from the SETTINGS block and project variables.

    Args:
        variables (dict): Project variables. Non-empty ones replace SETTINGS values.

    Returns:
        dict: Updates for the AutoPhysics "Data" section of the scene.
    """
    main_settings = {}
    for setting_name, default, variable_name, switch_key, strength_key in PHYSICS_STRENGTH_SETTINGS:
        value = pick_value(variables, variable_name, default)
        enabled, strength = parse_strength(value, f"{setting_name} [{variable_name}]")
        main_settings[switch_key] = enabled
        if strength is not None:
            main_settings[strength_key] = strength
    main_settings["is_need_fix_collisions"] = parse_switch(
        pick_value(variables, "cascadeur-physics-fix-collisions", PHYSICS_FIX_COLLISIONS),
        "PHYSICS_FIX_COLLISIONS [cascadeur-physics-fix-collisions]",
    )
    work_on_interval = parse_switch(
        pick_value(variables, "cascadeur-physics-work-on-interval", PHYSICS_WORK_ON_INTERVAL),
        "PHYSICS_WORK_ON_INTERVAL [cascadeur-physics-work-on-interval]",
    )
    return {"MainSettings": main_settings, "PhysicsSettings": {"work_on_interval": work_on_interval}}


def get_apply_button(value):
    """Gets the "Apply AutoPhysics" dialog button for a PHYSICS_APPLY_TO value.

    Args:
        value (str): "all frames" or "only keys".

    Returns:
        str: Button label.
    """
    key = " ".join(str(value).replace("_", " ").replace("-", " ").lower().split())
    if key not in APPLY_BUTTONS:
        raise ValueError(f"PHYSICS_APPLY_TO must be 'all frames' or 'only keys', got '{value}'.")
    return APPLY_BUTTONS[key]


def get_physics_wait(value):
    """Reads the seconds AutoPhysics gets to solve each range.

    Args:
        value (int, float, or str): Seconds.

    Returns:
        float: Seconds, at least 1.
    """
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"PHYSICS_WAIT_SECONDS must be a number of seconds, got '{value}'.")
    return max(1.0, seconds)


# ---------------------------------------------------------------- scene


def resolve_project_path(path):
    """Makes a project-relative path absolute.

    Args:
        path (str): Absolute path, or a path relative to the project folder.

    Returns:
        str: Absolute path.
    """
    if os.path.isabs(path):
        return path
    return os.path.join(job.get("project_dir", ""), path)


def import_fbx_animation(fbx_path):
    """Imports an FBX animation onto every object of the current scene.

    Cascadeur only pastes FBX animation onto selected objects, matched by name, and
    sizes the timeline to the FBX length. The FBX hierarchy must match the rig's.

    Args:
        fbx_path (str): FBX animation file.
    """
    py_scene = pycsc.wrap(scene)
    py_scene.select(py_scene.get_scene_objects())
    loader = app.get_tools_manager().get_tool("FbxSceneLoader").get_fbx_loader(scene_view)
    loader.import_animation_to_selected_objects(fbx_path)
    py_scene = pycsc.wrap(scene)
    py_scene.select([])
    if py_scene.get_animation_size() <= 1:
        fail(
            f"No animation was imported from {fbx_path}. The FBX joint names and hierarchy "
            "must match the rig scene (an extra parent joint, such as 'root', is enough to break it)."
        )


def open_input():
    """Opens the input: loads a .casc, or loads the rig and imports an .fbx animation onto it."""
    extension = os.path.splitext(input_path)[1].lower()
    if extension == ".casc":
        if job.get("open_input_mode") == "None":
            load_scene(input_path)
        return
    if extension != ".fbx":
        fail(f"This script expects a .casc or .fbx input, got: {input_path}")
    rig_scene = str(get_setting("cascadeur-rig-scene", RIG_SCENE)).strip()
    if not rig_scene:
        fail("Set RIG_SCENE at the top of this script (or the 'cascadeur-rig-scene' project variable).")
    load_scene(resolve_project_path(rig_scene))
    import_fbx_animation(input_path)
    log(f"Imported FBX animation onto the rig: {input_path}")


def get_point_objects():
    """Gets every rig point in the scene.

    Returns:
        dict: Object name mapped to object ID.
    """
    return {point.name: point.handle for point in pycsc.wrap(scene).get_scene_objects(with_behaviour="Point")}


def get_last_frame():
    """Gets the last frame of the animation.

    Returns:
        int: Last frame index.
    """
    return pycsc.wrap(scene).get_animation_size() - 1


def fit_timeline_to_animation():
    """Sets the timeline work range and view to the whole animation.

    Loading a scene or importing an FBX keeps the old timeline range (0-100 for a new
    rig), and AutoPhysics only solves inside that range.

    Returns:
        int: Last frame of the animation.
    """
    last_frame = get_last_frame()
    boundary = app.get_scene_manager().current_scene().animation_boundary()
    boundary.first_frame = 0
    boundary.last_frame = last_frame
    boundary.first_visible_frame = 0
    boundary.last_visible_frame = last_frame
    if boundary.last_frame != last_frame:
        current_range = f"{boundary.first_frame}-{boundary.last_frame}"
        log(f"Warning: could not set the timeline range to 0-{last_frame} (it is {current_range}).")
    return last_frame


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


def validate_frame_ranges(frame_ranges, last_frame):
    """Checks that each range fits the animation and has frames to generate.

    Args:
        frame_ranges (list): (start, end) tuples.
        last_frame (int): Last frame of the animation.
    """
    if not frame_ranges:
        fail("Set FRAME_RANGES at the top of this script (or the 'cascadeur-frame-ranges' project variable).")
    for start_frame, end_frame in frame_ranges:
        if end_frame > last_frame:
            fail(f"Frame range {start_frame}-{end_frame} ends after the last frame ({last_frame}).")
        if end_frame - start_frame < 2:
            fail(f"Frame range {start_frame}-{end_frame} has no frames between its start and end.")


# ---------------------------------------------------------------- inbetweening


def inbetween_frame_ranges(point_ids, frame_ranges):
    """Removes the keys inside each range and sets AI interpolation between its ends.

    Args:
        point_ids (dict): Object name mapped to object ID.
        frame_ranges (list): (start, end) tuples.

    Returns:
        dict: Counts of removed and added keys.
    """
    counts = {"removed": 0, "added": 0}

    def set_ai_interpolation(section):
        """Enables AI interpolation for the interval following this section.

        Args:
            section (csc.layers.layer.Section): Layer section to update.
        """
        section.interval.interpolation = csc.layers.layer.Interpolation.AI

    def edit(model, update, scene_updater, session):
        """Preserves the range endpoints, removes interior keys, and applies AI interpolation.

        Args:
            model (object): Cascadeur scene model.
            update (object): Current scene update.
            scene_updater (object): Cascadeur scene update controller.
            session (object): Current scene editing session.
        """
        layers_editor = model.layers_editor()
        layers_viewer = scene.layers_viewer()
        all_layer_ids = [layer_id for layer_id in layers_viewer.all_layer_ids() if not layer_id.is_null()]
        point_layer_ids = list(layers_viewer.layer_ids_by_obj_ids(list(point_ids.values())))
        for start_frame, end_frame in frame_ranges:
            for layer_id in point_layer_ids:
                for frame in (start_frame, end_frame):
                    if not layers_viewer.layer(layer_id).is_key(frame):
                        layers_editor.set_fixed_interpolation_or_key_if_need(layer_id, frame, True)
                        counts["added"] += 1
            for layer_id in all_layer_ids:
                for frame in list(layers_viewer.layer(layer_id).key_frame_indices()):
                    if start_frame < frame < end_frame:
                        layers_editor.unset_section(frame, layer_id)
                        counts["removed"] += 1
            for layer_id in point_layer_ids:
                layers_editor.change_section(start_frame, layer_id, set_ai_interpolation)
        layers_editor.normalize_sections(scene)
        interpolator = scene_updater.get_interpolator()
        interpolator.reload()
        interpolator.interpolate()

    if not scene.modify_update_with_session("Inbetween frame ranges", edit):
        fail("Cascadeur rejected the inbetweening edit. Check the Cascadeur log.")
    return counts


def log_range_changes(point_ids, frame_ranges, original_positions):
    """Logs how far the probe point moved in the middle of each range.

    Args:
        point_ids (dict): Object name mapped to object ID.
        frame_ranges (list): (start, end) tuples.
        original_positions (dict): Middle frame mapped to the probe position before the edit.
    """
    probe_name = PROBE_POINT if PROBE_POINT in point_ids else next(iter(point_ids))
    layers_viewer = scene.layers_viewer()
    point_layer_ids = list(layers_viewer.layer_ids_by_obj_ids(list(point_ids.values())))
    for start_frame, end_frame in frame_ranges:
        middle_frame = (start_frame + end_frame) // 2
        inner_keys = set()
        for layer_id in point_layer_ids:
            for frame in layers_viewer.layer(layer_id).key_frame_indices():
                if start_frame < frame < end_frame:
                    inner_keys.add(frame)
        before = original_positions.get(middle_frame)
        after = read_positions({probe_name: point_ids[probe_name]}, middle_frame).get(probe_name)
        moved = float(numpy.linalg.norm(after - before)) if before is not None and after is not None else 0.0
        log(
            f"Range {start_frame}-{end_frame}: {len(inner_keys)} key(s) left inside, "
            f"{probe_name} at frame {middle_frame} moved {moved:.1f} cm"
        )


# ---------------------------------------------------------------- AutoPhysics


def get_center_of_mass_objects():
    """Gets the center of mass objects that AutoPhysics drives.

    Returns:
        list: pycsc objects with the AutoPhysics behaviour.
    """
    return pycsc.wrap(scene).get_scene_objects(with_behaviour="AutoPhysics")


def read_center_of_mass(frames):
    """Reads the first center of mass position at each frame.

    Args:
        frames (list): Frames to read.

    Returns:
        dict: Frame mapped to position (numpy array). Empty when there is no center of mass.
    """
    centers = get_center_of_mass_objects()
    if not centers:
        return {}
    positions = {}

    def read(model, update, scene_updater, session):
        """Records the center of mass position at each sampled frame.

        Args:
            model (object): Cascadeur scene model.
            update (object): Scene update used to look up objects by ID.
            scene_updater (object): Cascadeur scene update controller.
            session (object): Current scene editing session.
        """
        node = update.get_object_by_id(centers[0].handle).root_group().node_deep("Position")
        if node:
            for frame in frames:
                positions[frame] = numpy.array(node.value(frame), dtype=numpy.float32)

    if not scene.modify_update_with_session("Read center of mass", read):
        fail("Could not read the center of mass. Check the Cascadeur log.")
    return positions


def get_largest_change(before, after, frames):
    """Gets the largest position change over some frames.

    Args:
        before (dict): Frame mapped to position before.
        after (dict): Frame mapped to position after.
        frames (list): Frames to compare.

    Returns:
        float: Largest distance in centimeters (0.0 when nothing could be compared).
    """
    changes = [
        float(numpy.linalg.norm(after[frame] - before[frame])) for frame in frames if frame in before and frame in after
    ]
    return max(changes) if changes else 0.0


def select_center_of_mass_and_range(start_frame, end_frame):
    """Selects the center of mass and a frame range, as AutoPhysics expects.

    Args:
        start_frame (int): First frame.
        end_frame (int): Last frame.
    """
    centers = get_center_of_mass_objects()
    if not centers:
        fail("No AutoPhysics center of mass found. This rig cannot use AutoPhysics.")
    py_scene = pycsc.wrap(scene)
    py_scene.select(centers)
    py_scene.select_frame_range((start_frame, end_frame))


def turn_off_auto_physics():
    """Turns AutoPhysics off. Safe to call when it is already off.

    The menu action is a toggle, and applying AutoPhysics can switch it off by itself,
    so the tool's own turn_off() is used to reach a known state.
    """
    app.get_tools_manager().get_tool("AutoPhysicsTool").editor(scene_view).turn_off()


def queue_range_physics(start_frame, end_frame, physics_wait, apply_button):
    """Queues AutoPhysics for one frame range: turn on, wait, apply, check, turn off.

    Args:
        start_frame (int): First frame.
        end_frame (int): Last frame.
        physics_wait (float): Seconds to let AutoPhysics solve before applying.
        apply_button (str): "Apply AutoPhysics" dialog button to click.
    """
    inside_frames = list(range(start_frame + 1, end_frame))
    last_frame = get_last_frame()
    outside_frames = [frame for frame in (start_frame - 1, end_frame + 1) if 0 <= frame <= last_frame]
    state = {"before": {}, "dialog_deadline": 0.0}

    def turn_on():
        """Records the center of mass before enabling AutoPhysics."""
        turn_off_auto_physics()
        select_center_of_mass_and_range(start_frame, end_frame)
        state["before"] = read_center_of_mass(inside_frames + outside_frames)
        log(f"AutoPhysics on for frames {start_frame}-{end_frame}.")
        call_action(SWITCH_AUTO_PHYSICS_ACTION)

    def request_apply():
        """Selects the center of mass and frame range, then requests the AutoPhysics apply dialog."""
        select_center_of_mass_and_range(start_frame, end_frame)
        call_action(APPLY_AUTO_PHYSICS_ACTION)
        state["dialog_deadline"] = time.time() + DIALOG_WAIT_SECONDS

    def confirm_apply():
        """Clicks the requested AutoPhysics button when the dialog appears.

        Returns:
            float or None: Retry delay in seconds while waiting, or None after confirmation.
        """
        if click_dialog_button(apply_button):
            return None
        if time.time() > state["dialog_deadline"]:
            fail(
                f"The '{apply_button}' button did not appear after applying AutoPhysics. "
                f"Visible buttons: {get_dialog_buttons()}"
            )
        return 0.5

    def check_and_turn_off():
        """Logs the change in center of mass and disables AutoPhysics."""
        before = state["before"]
        after = read_center_of_mass(inside_frames + outside_frames)
        inside_change = get_largest_change(before, after, inside_frames)
        outside_change = get_largest_change(before, after, outside_frames)
        log(
            f"AutoPhysics frames {start_frame}-{end_frame}: center of mass moved up to {inside_change:.2f} cm "
            f"inside the range and {outside_change:.2f} cm just outside it."
        )
        if before and inside_change < 0.01:
            log(f"Warning: AutoPhysics did not change frames {start_frame}-{end_frame}.")
        turn_off_auto_physics()

    defer(turn_on)
    defer(request_apply, physics_wait)
    defer(confirm_apply, 1)
    defer(check_and_turn_off, APPLY_WAIT_SECONDS)


def update_physics_settings(physics_settings):
    """Writes the AutoPhysics settings into the scene.

    Args:
        physics_settings (dict): Updates for the AutoPhysics "Data" section.
    """
    update_scene_settings({AUTO_PHYSICS_ENTRY: physics_settings})


# ---------------------------------------------------------------- main


def main():
    """Regenerates the frame ranges with AI inbetweening and optionally applies AutoPhysics."""
    try:
        frame_ranges = parse_frame_ranges(get_setting("cascadeur-frame-ranges", FRAME_RANGES))
        apply_physics = parse_switch(get_setting("cascadeur-apply-physics", APPLY_PHYSICS), "APPLY_PHYSICS")
        apply_button = get_apply_button(get_setting("cascadeur-physics-apply-to", PHYSICS_APPLY_TO))
        physics_wait = get_physics_wait(get_setting("cascadeur-physics-wait", PHYSICS_WAIT_SECONDS))
        physics_settings = build_physics_settings(environment_variables)
    except ValueError as error:
        fail(str(error))
    if apply_physics and not job.get("session_mode"):
        fail("AutoPhysics needs the task's Run Mode set to Session (or set APPLY_PHYSICS to False).")

    open_input()
    point_ids = get_point_objects()
    if not point_ids:
        fail("No rig points found. This script needs a point-based Cascadeur rig.")
    validate_frame_ranges(frame_ranges, get_last_frame())
    if apply_physics:
        update_physics_settings(physics_settings)
        point_ids = get_point_objects()
    fit_timeline_to_animation()

    probe_name = PROBE_POINT if PROBE_POINT in point_ids else next(iter(point_ids))
    original_positions = {}
    for start_frame, end_frame in frame_ranges:
        middle_frame = (start_frame + end_frame) // 2
        original_positions[middle_frame] = read_positions({probe_name: point_ids[probe_name]}, middle_frame).get(
            probe_name
        )
    range_text = ", ".join(f"{start_frame}-{end_frame}" for start_frame, end_frame in frame_ranges)
    log(f"Inbetweening frame ranges {range_text} (animation frames 0-{get_last_frame()}).")
    counts = inbetween_frame_ranges(point_ids, frame_ranges)
    log(f"Removed {counts['removed']} key(s) inside the ranges and added {counts['added']} end key(s).")
    log_range_changes(point_ids, frame_ranges, original_positions)

    if apply_physics:
        for start_frame, end_frame in frame_ranges:
            queue_range_physics(start_frame, end_frame, physics_wait, apply_button)


main()
