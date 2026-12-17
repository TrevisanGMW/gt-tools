"""
Batch Processor Animation Layer Tasks

Stores manual fixes kept on animation layers and restores them after the
procedural pipeline rebuilds the scenes. Unlike the clip and annotation
snapshots, this task stores one JSON file per scene inside a snapshot folder,
mirroring the incoming folder structure, because layer data is much heavier.

Maya-specific work is delegated to ``gt.core.anim`` and imported lazily so this
module stays importable outside Maya.
"""

from gt.tools.batch_processor import batch_processor_constants as constants
from gt.tools.batch_processor import batch_processor_maya
from gt.tools.batch_processor import batch_processor_task_base as task_base
import gt.ui.resource_library as ui_res_lib
from gt.tools.batch_processor.tasks import task_snapshot_utils as snapshot_utils
from gt.tools.batch_processor.tasks import task_utils
import json
import os


ANIM_LAYER_SNAPSHOT_MODE_SAVE = "Save Snapshot"
ANIM_LAYER_SNAPSHOT_MODE_LOAD = "Load Snapshot"
ANIM_LAYER_SNAPSHOT_MODE_BYPASS = "Bypass Task"
ANIM_LAYER_SNAPSHOT_MODE_VALUES = [
    ANIM_LAYER_SNAPSHOT_MODE_SAVE,
    ANIM_LAYER_SNAPSHOT_MODE_LOAD,
    ANIM_LAYER_SNAPSHOT_MODE_BYPASS,
]
ANIM_LAYER_SNAPSHOT_VERSION = 1
ANIM_LAYER_SNAPSHOT_EXTENSION = ".json"
ANIM_LAYER_DEFAULT_SNAPSHOT_DIR = "{project-dir}/data/anim_layer_snapshots"

ANIM_LAYER_SEVERITY_IGNORE = "Ignore"
ANIM_LAYER_SEVERITY_WARNING = "Warning"
ANIM_LAYER_SEVERITY_ERROR = "Error"
ANIM_LAYER_SEVERITY_VALUES = [ANIM_LAYER_SEVERITY_IGNORE, ANIM_LAYER_SEVERITY_WARNING, ANIM_LAYER_SEVERITY_ERROR]

ANIM_LAYER_EXISTING_REPLACE = "Replace"
ANIM_LAYER_EXISTING_SKIP = "Skip"
ANIM_LAYER_EXISTING_ERROR = "Error"
ANIM_LAYER_EXISTING_VALUES = [ANIM_LAYER_EXISTING_REPLACE, ANIM_LAYER_EXISTING_SKIP, ANIM_LAYER_EXISTING_ERROR]

SNAPSHOT_STATUS_NO_FOLDER = "No Folder"
SNAPSHOT_STATUS_EMPTY_FOLDER = "Empty Folder"
SNAPSHOT_STATUS_NOT_A_FOLDER = "Not a Folder"
SNAPSHOT_STATUS_UNREADABLE_FILES = "Unreadable Files"
SNAPSHOT_STATUS_READY = snapshot_utils.SNAPSHOT_STATUS_READY
SNAPSHOT_COLOR_READY = snapshot_utils.SNAPSHOT_COLOR_READY
SNAPSHOT_COLOR_ERROR = snapshot_utils.SNAPSHOT_COLOR_ERROR
SNAPSHOT_COLOR_NEUTRAL = snapshot_utils.SNAPSHOT_COLOR_NEUTRAL


class TaskAnimLayerSnapshot(task_base.BatchTask):
    """Task that saves or restores animation layers across incoming Maya files."""

    task_type = constants.TaskType.ANIM_LAYER_SNAPSHOT
    default_display_name = "Anim Layer Snapshot"
    default_target_path_template = "{project-dir}/{output-dir}"
    icon = ui_res_lib.Icon.batch_task_anim_layer_snapshot
    category = "Animation"
    category_icon = ui_res_lib.Icon.root_animation
    is_aggregate_task = True
    is_data_load_task = True

    def get_default_settings(self):
        """Gets default animation-layer snapshot settings.

        Returns:
            dict: Default settings.
        """
        return {
            "include_in_task_index": False,
            "source_path": "{previous-task-path}",
            "target_path": self.default_target_path_template,
            "mode": ANIM_LAYER_SNAPSHOT_MODE_SAVE,
            "snapshot_dir": ANIM_LAYER_DEFAULT_SNAPSHOT_DIR,
            "layer_filter": "",
            "missing_snapshot_severity": ANIM_LAYER_SEVERITY_IGNORE,
            "existing_layer_policy": ANIM_LAYER_EXISTING_REPLACE,
            "missing_node_severity": ANIM_LAYER_SEVERITY_WARNING,
            "stale_base_severity": ANIM_LAYER_SEVERITY_WARNING,
            "stale_tolerance": 0.01,
            "align_to_start_frame": False,
            "remove_empty_entries": False,
            "bake_layers": False,
            "overwrite": True,
        }

    def validate(self, project):
        """Validates animation-layer snapshot settings.

        Args:
            project (BatchProcessorModel): Project containing this task.

        Returns:
            ValidationResult: Validation result.
        """
        result = task_base.ValidationResult()
        mode = self.settings.get("mode")
        if mode not in ANIM_LAYER_SNAPSHOT_MODE_VALUES:
            result.add_error("Anim Layer Snapshot mode must be Save Snapshot, Load Snapshot, or Bypass Task.")
        if mode == ANIM_LAYER_SNAPSHOT_MODE_BYPASS:
            return result
        for key in ["missing_snapshot_severity", "missing_node_severity", "stale_base_severity"]:
            if self.settings.get(key) not in ANIM_LAYER_SEVERITY_VALUES:
                result.add_error(f'Anim Layer Snapshot setting "{key}" must be Ignore, Warning, or Error.')
        if self.settings.get("existing_layer_policy") not in ANIM_LAYER_EXISTING_VALUES:
            result.add_error("Anim Layer Snapshot existing layer policy must be Replace, Skip, or Error.")
        if float(self.settings.get("stale_tolerance") or 0.0) < 0.0:
            result.add_error("Anim Layer Snapshot stale tolerance cannot be negative.")
        snapshot_dir = self.get_snapshot_dir(project)
        if not snapshot_dir:
            result.add_error("Anim Layer Snapshot folder is empty.")
            return result
        if os.path.isfile(snapshot_dir) or snapshot_dir.lower().endswith(ANIM_LAYER_SNAPSHOT_EXTENSION):
            result.add_error(
                f"Anim Layer Snapshot stores one file per scene and needs a folder, not a file: {snapshot_dir}"
            )
        elif mode == ANIM_LAYER_SNAPSHOT_MODE_LOAD and not os.path.isdir(snapshot_dir):
            result.add_error(f"Anim Layer Snapshot folder does not exist: {snapshot_dir}")
        return result

    def execute(self, work_item, project, step_output_dir, context=None):
        """Saves or loads animation layers for all incoming work items.

        Args:
            work_item (WorkItem): Unused aggregate work item.
            project (BatchProcessorModel): Active project.
            step_output_dir (str): Output directory.
            context (dict, optional): Runtime context containing work_items.

        Returns:
            list: Original incoming work items.
        """
        context = context or {}
        work_items = context.get("work_items") or []
        if self.settings.get("mode") == ANIM_LAYER_SNAPSHOT_MODE_BYPASS:
            raise task_base.TaskSkip("Anim Layer Snapshot bypassed.", work_item=list(work_items))
        snapshot_dir = self.get_snapshot_dir(project)
        source_root = self.get_snapshot_source_root(project=project, work_items=work_items)
        if self.settings.get("mode") == ANIM_LAYER_SNAPSHOT_MODE_LOAD:
            self.load_snapshot(snapshot_dir, work_items, source_root, context)
        else:
            self.save_snapshot(snapshot_dir, work_items, source_root, context)
        return list(work_items)

    def save_snapshot(self, snapshot_dir, work_items, source_root, context):
        """Writes one snapshot file per incoming scene that has matching layers.

        Scenes are only read; they are never saved by this mode.

        Args:
            snapshot_dir (str): Snapshot folder.
            work_items (list): Incoming work items.
            source_root (str): Source root used for entry keys.
            context (dict): Runtime context.
        """
        saved_count = 0
        for item in work_items:
            entry_key = self.get_snapshot_entry_key(item=item, source_root=source_root)
            snapshot_file = build_snapshot_file_path(snapshot_dir, entry_key)
            batch_processor_maya.open_scene(item.current_path, load_relevant_plugins=True)
            payload = capture_scene_layer_snapshot(
                entry_key=entry_key,
                layer_filter=self.settings.get("layer_filter"),
            )
            if payload.get("layers"):
                snapshot_utils.write_json_atomically(snapshot_file, payload)
                saved_count += 1
                metadata = payload.get("metadata") or {}
                report_message(
                    context,
                    f'Anim Layer Snapshot: saved {metadata.get("layer_count", 0)} layer(s) from "{entry_key}".',
                )
            elif self.settings.get("remove_empty_entries") and os.path.isfile(snapshot_file):
                os.remove(snapshot_file)
                report_message(context, f'Anim Layer Snapshot: removed entry without layers "{entry_key}".')
        report_message(context, f"Anim Layer Snapshot: saved {saved_count} file(s) to {snapshot_dir}")

    def load_snapshot(self, snapshot_dir, work_items, source_root, context):
        """Restores stored animation layers into matching incoming scenes and saves them.

        Scenes without a snapshot entry are not opened or saved.

        Args:
            snapshot_dir (str): Snapshot folder.
            work_items (list): Incoming work items.
            source_root (str): Source root used for entry keys.
            context (dict): Runtime context.
        """
        snapshot_entries = list_snapshot_entries(snapshot_dir)
        restored_count = 0
        for item in work_items:
            entry_key = self.get_snapshot_entry_key(item=item, source_root=source_root)
            matching_key = find_snapshot_entry_key(entry_key, item.current_path, snapshot_entries)
            if not matching_key:
                report_issue(
                    context,
                    self.settings.get("missing_snapshot_severity"),
                    f"No anim layer snapshot entry found for: {item.current_path}",
                )
                continue
            if snapshot_utils.is_maya_extension_fallback_key(item.current_path, matching_key):
                report_message(
                    context,
                    snapshot_utils.build_extension_fallback_message(
                        "Anim Layer Snapshot", matching_key, item.current_path
                    ),
                )
            payload = load_snapshot_file(snapshot_entries.get(matching_key))
            batch_processor_maya.open_scene(item.current_path, load_relevant_plugins=True)
            result = restore_scene_layer_snapshot(
                payload=payload,
                existing_policy=self.settings.get("existing_layer_policy"),
                align_to_start_frame=self.settings.get("align_to_start_frame", False),
                stale_tolerance=float(self.settings.get("stale_tolerance") or 0.0),
                stale_handler=lambda message: report_issue(
                    context, self.settings.get("stale_base_severity"), f"{message} ({matching_key})"
                ),
            )
            for layer_name, missing_plugs in sorted(result.get("missing_plugs", {}).items()):
                report_issue(
                    context,
                    self.settings.get("missing_node_severity"),
                    f'Layer "{layer_name}" in "{matching_key}" could not restore: {", ".join(missing_plugs)}',
                )
            bake_note = ""
            if self.settings.get("bake_layers") and result.get("created"):
                bake_result = bake_restored_layers(result.get("created"))
                bake_note = (
                    f' and baked them into the base animation '
                    f'(frames {bake_result.get("start"):g}-{bake_result.get("end"):g})'
                )
            batch_processor_maya.save_scene(
                item.current_path,
                batch_processor_maya.get_maya_file_type(item.current_path),
            )
            restored_count += 1
            report_message(
                context,
                f'Anim Layer Snapshot: restored {len(result.get("created", []))} layer(s), '
                f'{result.get("key_count", 0)} key(s) into "{matching_key}"{bake_note}.',
            )
        report_message(context, f"Anim Layer Snapshot: restored layers into {restored_count} file(s).")

    def get_snapshot_dir(self, project):
        """Gets the resolved snapshot folder.

        Args:
            project (BatchProcessorModel): Active project.

        Returns:
            str: Snapshot folder path.
        """
        snapshot_dir = self.settings.get("snapshot_dir") or ""
        return project.resolve_template_path(snapshot_dir, task=self) if snapshot_dir else ""

    def get_snapshot_source_root(self, project, work_items):
        """Gets the stable source root used for snapshot entry keys.

        Args:
            project (BatchProcessorModel): Active project.
            work_items (list): Incoming work items.

        Returns:
            str: Source root path, or an empty string when unavailable.
        """
        return snapshot_utils.resolve_snapshot_source_root(task=self, project=project, work_items=work_items)

    @staticmethod
    def get_snapshot_entry_key(item, source_root):
        """Gets a deterministic snapshot entry key for a work item.

        Args:
            item (WorkItem): Work item being recorded.
            source_root (str): Resolved source root for the active task.

        Returns:
            str: Forward-slash relative key for the snapshot entry.
        """
        return snapshot_utils.build_snapshot_entry_key(item=item, source_root=source_root)

    def read_snapshot_metadata(self, project):
        """Reads summary metadata from the active snapshot folder.

        Args:
            project (BatchProcessorModel): Active project.

        Returns:
            dict or None: Folder summary, or None when the folder is unavailable.
        """
        snapshot_dir = self.get_snapshot_dir(project)
        if not snapshot_dir or not os.path.isdir(snapshot_dir):
            return None
        return summarize_snapshot_folder(snapshot_dir)

    def get_snapshot_status(self, project):
        """Gets the active snapshot folder readiness status for the UI.

        Args:
            project (BatchProcessorModel): Active project.

        Returns:
            dict: Status text and display color.
        """
        snapshot_dir = self.get_snapshot_dir(project)
        if snapshot_dir and os.path.isfile(snapshot_dir):
            return {"text": SNAPSHOT_STATUS_NOT_A_FOLDER, "color": SNAPSHOT_COLOR_ERROR}
        if not snapshot_dir or not os.path.isdir(snapshot_dir):
            return {"text": SNAPSHOT_STATUS_NO_FOLDER, "color": SNAPSHOT_COLOR_NEUTRAL}
        summary = summarize_snapshot_folder(snapshot_dir)
        if summary.get("unreadable_count"):
            return {"text": SNAPSHOT_STATUS_UNREADABLE_FILES, "color": SNAPSHOT_COLOR_ERROR}
        if not summary.get("file_count"):
            return {"text": SNAPSHOT_STATUS_EMPTY_FOLDER, "color": SNAPSHOT_COLOR_NEUTRAL}
        return {"text": SNAPSHOT_STATUS_READY, "color": SNAPSHOT_COLOR_READY}


def report_message(context, message):
    """Records an informational message in the tracker, or prints it.

    Args:
        context (dict): Runtime context.
        message (str): Message to record.
    """
    snapshot_utils.report_info(context, message)


def report_issue(context, severity, message):
    """Reports a problem according to a severity setting.

    Args:
        context (dict): Runtime context.
        severity (str): Ignore, Warning, or Error.
        message (str): Problem description.

    Raises:
        RuntimeError: When the severity is Error.
    """
    if severity == ANIM_LAYER_SEVERITY_ERROR:
        raise RuntimeError(message)
    if severity != ANIM_LAYER_SEVERITY_WARNING:
        return
    reporter = (context or {}).get("report_warning")
    if callable(reporter):
        reporter(f"Anim Layer Snapshot: {message}")
        return
    print(f"Warning: Anim Layer Snapshot: {message}")


def build_snapshot_file_path(snapshot_dir, entry_key):
    """Builds the snapshot file path for an entry key, always inside the snapshot folder.

    Args:
        snapshot_dir (str): Snapshot folder.
        entry_key (str): Forward-slash entry key such as ``walk/walk_01.ma``.

    Returns:
        str: Snapshot JSON path such as ``<snapshot_dir>/walk/walk_01.ma.json``.
    """
    key_parts = [
        key_part.replace(":", "_")
        for key_part in str(entry_key or "").replace("\\", "/").split("/")
        if key_part not in ("", ".", "..")
    ]
    if not key_parts:
        key_parts = ["scene"]
    key_parts[-1] = f"{key_parts[-1]}{ANIM_LAYER_SNAPSHOT_EXTENSION}"
    return os.path.join(snapshot_dir, *key_parts)


def list_snapshot_entries(snapshot_dir):
    """Lists snapshot files in a folder keyed by their entry key.

    Args:
        snapshot_dir (str): Snapshot folder.

    Returns:
        dict: Forward-slash entry keys mapped to snapshot file paths.
    """
    entries = {}
    if not snapshot_dir or not os.path.isdir(snapshot_dir):
        return entries
    for directory_path, _, file_names in os.walk(snapshot_dir):
        for file_name in sorted(file_names):
            if file_name.startswith(".") or not file_name.lower().endswith(ANIM_LAYER_SNAPSHOT_EXTENSION):
                continue
            file_path = os.path.join(directory_path, file_name)
            relative_path = os.path.relpath(file_path, snapshot_dir).replace("\\", "/")
            entries[relative_path[: -len(ANIM_LAYER_SNAPSHOT_EXTENSION)]] = file_path
    return entries


def find_snapshot_entry_key(entry_key, file_path, snapshot_entries):
    """Finds the snapshot entry for a scene, preferring an exact entry-key match.

    Falls back to the other Maya scene extension (.ma/.mb) when nothing matches.

    Args:
        entry_key (str): Entry key computed for the scene.
        file_path (str): Scene path, used for folder-boundary suffix matching.
        snapshot_entries (dict): Entry keys mapped to snapshot file paths.

    Returns:
        str or None: Matching entry key.
    """
    return snapshot_utils.find_snapshot_key(file_path, list(snapshot_entries or {}), entry_key=entry_key)


def load_snapshot_file(snapshot_file):
    """Loads and validates one animation-layer snapshot file.

    Args:
        snapshot_file (str): Snapshot JSON path.

    Returns:
        dict: Parsed snapshot payload.

    Raises:
        ValueError: If the file does not contain a supported snapshot payload.
        OSError: If the file cannot be read.
    """
    with open(snapshot_file, "r", encoding="utf-8") as json_file:
        payload = json.load(json_file)
    if not isinstance(payload, dict) or not isinstance(payload.get("layers"), list):
        raise ValueError(f"Anim Layer Snapshot file must contain a layers list: {snapshot_file}")
    return payload


def build_layer_metadata(layers):
    """Builds layer, plug, and key counts for stored layer data.

    Args:
        layers (list): Layer data dictionaries.

    Returns:
        dict: ``layer_count``, ``plug_count``, and ``key_count``.
    """
    plug_count = 0
    key_count = 0
    for layer_data in layers or []:
        for plug_data in layer_data.get("plugs") or []:
            plug_count += 1
            key_count += len((plug_data.get("curve") or {}).get("keys") or [])
    return {"layer_count": len(layers or []), "plug_count": plug_count, "key_count": key_count}


def build_snapshot_payload(entry_key, units, frame_range, layers, base_samples):
    """Builds a serializable snapshot payload for one scene.

    Only the relative entry key is stored, never an absolute scene path, so
    snapshot files do not reveal machine or project locations.

    Args:
        entry_key (str): Relative entry key of the scene.
        units (dict): Scene units at capture time.
        frame_range (dict): ``start`` and ``end`` playback frames at capture time.
        layers (list): Layer data dictionaries.
        base_samples (dict): ``times`` list and ``values`` mapping of plug keys to samples.

    Returns:
        dict: Snapshot payload.
    """
    return {
        "version": ANIM_LAYER_SNAPSHOT_VERSION,
        "created_at": task_utils.get_timestamp(),
        "entry_key": entry_key,
        "units": dict(units or {}),
        "frame_range": dict(frame_range or {}),
        "layers": list(layers or []),
        "base_samples": dict(base_samples or {}),
        "metadata": build_layer_metadata(layers),
    }


def summarize_snapshot_folder(snapshot_dir):
    """Summarizes every snapshot file in a folder.

    Args:
        snapshot_dir (str): Snapshot folder.

    Returns:
        dict: ``file_count``, ``layer_count``, ``key_count``, and ``unreadable_count``.
    """
    summary = {"file_count": 0, "layer_count": 0, "key_count": 0, "unreadable_count": 0}
    for snapshot_file in list_snapshot_entries(snapshot_dir).values():
        try:
            payload = load_snapshot_file(snapshot_file)
        except (ValueError, OSError):
            summary["unreadable_count"] += 1
            continue
        metadata = payload.get("metadata") or build_layer_metadata(payload.get("layers"))
        summary["file_count"] += 1
        summary["layer_count"] += int(metadata.get("layer_count") or 0)
        summary["key_count"] += int(metadata.get("key_count") or 0)
    return summary


def get_time_offset(frame_range, current_start_frame, align_to_start_frame):
    """Gets the frame offset applied to stored keys when restoring.

    Args:
        frame_range (dict): Stored ``start`` and ``end`` frames.
        current_start_frame (float): Current scene start frame.
        align_to_start_frame (bool): Whether stored keys follow the current start frame.

    Returns:
        float: Offset in frames.
    """
    if not align_to_start_frame or not frame_range or frame_range.get("start") is None:
        return 0.0
    return float(current_start_frame) - float(frame_range.get("start"))


def build_layer_plug_map(layers):
    """Resolves every stored layer plug to a plug in the open scene.

    Args:
        layers (list): Layer data dictionaries.

    Returns:
        dict: Stored plug keys mapped to scene plugs (unresolved plugs are omitted).
    """
    import gt.core.anim as core_anim

    plug_map = {}
    for layer_data in layers or []:
        for plug_data in layer_data.get("plugs") or []:
            data_plug = core_anim.get_anim_layer_data_plug(plug_data)
            if data_plug in plug_map:
                continue
            scene_plug = core_anim.resolve_anim_layer_plug(plug_data)
            if scene_plug:
                plug_map[data_plug] = scene_plug
    return plug_map


def get_playback_range():
    """Gets the current playback range.

    Returns:
        dict: ``start`` and ``end`` frames.
    """
    cmds = batch_processor_maya.get_maya_cmds()
    return {
        "start": float(cmds.playbackOptions(query=True, minTime=True)),
        "end": float(cmds.playbackOptions(query=True, maxTime=True)),
    }


def capture_scene_layer_snapshot(entry_key, layer_filter=""):
    """Captures matching animation layers and a base-animation fingerprint from the open scene.

    Args:
        entry_key (str): Relative entry key of the scene.
        layer_filter (str, optional): Comma-separated wildcard layer-name patterns.

    Returns:
        dict: Snapshot payload. Its ``layers`` list is empty when no layer matched.
    """
    import gt.core.anim as core_anim

    layers = core_anim.extract_anim_layers(layer_filter)
    frame_range = get_playback_range()
    sample_times = core_anim.build_sample_times(frame_range.get("start"), frame_range.get("end"))
    base_values = core_anim.sample_base_animation(build_layer_plug_map(layers), sample_times) if layers else {}
    return build_snapshot_payload(
        entry_key=entry_key,
        units=core_anim.get_scene_units(),
        frame_range=frame_range,
        layers=layers,
        base_samples={"times": sample_times, "values": base_values},
    )


def bake_restored_layers(layer_names):
    """Merges restored animation layers into the base animation of the open scene.

    Args:
        layer_names (list): Layers created by restore_scene_layer_snapshot.

    Returns:
        dict: Report from gt.core.anim.bake_anim_layers_to_base.
    """
    import gt.core.anim as core_anim

    return core_anim.bake_anim_layers_to_base(layer_names)


def restore_scene_layer_snapshot(
    payload,
    existing_policy=ANIM_LAYER_EXISTING_REPLACE,
    align_to_start_frame=False,
    stale_tolerance=0.01,
    stale_handler=None,
):
    """Restores stored animation layers into the open scene.

    The base animation is compared against the stored fingerprint before any
    layer is created, so a stale-base error leaves the scene untouched.

    Args:
        payload (dict): Snapshot payload from load_snapshot_file.
        existing_policy (str, optional): Replace, Skip, or Error.
        align_to_start_frame (bool, optional): Whether keys follow the current start frame.
        stale_tolerance (float, optional): Largest base-sample change treated as unchanged.
        stale_handler (callable, optional): Receives a message when the base animation changed.

    Returns:
        dict: Report from gt.core.anim.apply_anim_layers.

    Raises:
        RuntimeError: When the scene time unit differs from the stored time unit.
    """
    import gt.core.anim as core_anim

    stored_units = payload.get("units") or {}
    current_units = core_anim.get_scene_units()
    if stored_units.get("time") and stored_units.get("time") != current_units.get("time"):
        raise RuntimeError(
            f'Anim Layer Snapshot time unit "{stored_units.get("time")}" does not match '
            f'the scene time unit "{current_units.get("time")}".'
        )
    layers = payload.get("layers") or []
    time_offset = get_time_offset(
        payload.get("frame_range"),
        get_playback_range().get("start"),
        align_to_start_frame,
    )
    with core_anim.temporary_value_units(stored_units):
        stale_message = get_stale_base_message(payload, layers, time_offset, stale_tolerance)
        if stale_message and callable(stale_handler):
            stale_handler(stale_message)
        return core_anim.apply_anim_layers(
            layers,
            existing_policy=str(existing_policy or ANIM_LAYER_EXISTING_REPLACE).lower(),
            time_offset=time_offset,
        )


def get_stale_base_message(payload, layers, time_offset, stale_tolerance):
    """Compares the stored base-animation fingerprint with the open scene.

    Args:
        payload (dict): Snapshot payload.
        layers (list): Stored layer data.
        time_offset (float): Frames added to stored sample times.
        stale_tolerance (float): Largest change treated as unchanged.

    Returns:
        str: Description of the change, or an empty string when the base is unchanged.
    """
    import gt.core.anim as core_anim

    base_samples = payload.get("base_samples") or {}
    stored_values = base_samples.get("values") or {}
    if not stored_values:
        return ""
    sample_times = [float(sample_time) + time_offset for sample_time in base_samples.get("times") or []]
    plug_map = {
        data_plug: scene_plug
        for data_plug, scene_plug in build_layer_plug_map(layers).items()
        if data_plug in stored_values
    }
    current_values = core_anim.sample_base_animation(plug_map, sample_times)
    comparison = core_anim.compare_animation_samples(stored_values, current_values, tolerance=stale_tolerance)
    changed_plugs = comparison.get("changed_plugs") or []
    if not changed_plugs:
        return ""
    preview = ", ".join(changed_plugs[:5])
    if len(changed_plugs) > 5:
        preview = f"{preview}, ..."
    return (
        f"Base animation changed since the snapshot was saved on {len(changed_plugs)} channel(s) "
        f'(max deviation {comparison.get("max_deviation", 0.0):.4f}): {preview}'
    )
