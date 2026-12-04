"""Reads and edits JSON entries inside Cascadeur ``.casc`` scene files.

A ``.casc`` file is a zip archive whose entries are compressed with Zstandard
(zip method 93). The Python bundled with Cascadeur and Maya cannot decompress
that, so this module never decompresses existing entries. It copies them byte for
byte and writes only the edited entry, stored uncompressed (method 0), which
Cascadeur reads normally.

Typical use is changing tool settings that the Cascadeur Python API does not
expose, such as AutoPhysics strengths in ``tool/auto_physics.json``.

This module uses only the standard library and has no ``gt`` imports, so the
Cascadeur runner can load it by file path.
"""

import json
import os
import shutil
import struct
import tempfile
import zlib

AUTO_PHYSICS_ENTRY = "tool/auto_physics.json"
SCENE_SETTINGS_ENTRY = "scene/scene_settings.json"

END_OF_CENTRAL_DIRECTORY_SIGNATURE = b"PK\x05\x06"
CENTRAL_DIRECTORY_SIGNATURE = b"PK\x01\x02"
LOCAL_HEADER_SIGNATURE = b"PK\x03\x04"
END_OF_CENTRAL_DIRECTORY_SIZE = 22
CENTRAL_HEADER_SIZE = 46
LOCAL_HEADER_SIZE = 30
MAX_COMMENT_SIZE = 65535
DATA_DESCRIPTOR_FLAG = 0x08
STORED_METHOD = 0
DEFLATE_METHOD = 8
ZSTANDARD_METHOD = 93
MAX_ENTRY_SIZE = 512 * 1024 * 1024
ZIP64_MARKER = 0xFFFFFFFF


class ZipEntry:
    """Raw location and header data of one zip entry."""

    def __init__(self, name, central_record, local_offset, compressed_size, flags):
        """Initializes the entry.

        Args:
            name (str): Entry name.
            central_record (bytes): Raw central directory record.
            local_offset (int): Offset of the local file header.
            compressed_size (int): Size of the stored data.
            flags (int): General purpose bit flags.
        """
        self.name = name
        self.central_record = central_record
        self.local_offset = local_offset
        self.compressed_size = compressed_size
        self.flags = flags


def read_zip_entries(archive_bytes):
    """Lists entries from the central directory without decompressing them.

    Args:
        archive_bytes (bytes): Whole archive content.

    Returns:
        list: ZipEntry objects in archive order.
    """
    search_start = max(0, len(archive_bytes) - END_OF_CENTRAL_DIRECTORY_SIZE - MAX_COMMENT_SIZE)
    eocd_offset = archive_bytes.rfind(END_OF_CENTRAL_DIRECTORY_SIGNATURE, search_start)
    if eocd_offset < 0:
        raise ValueError("Not a zip archive: end of central directory not found.")
    entry_count, directory_size, directory_offset = struct.unpack_from("<10xHII", archive_bytes, eocd_offset)
    if directory_offset == ZIP64_MARKER:
        raise ValueError("ZIP64 scene files are not supported.")

    entries = []
    position = directory_offset
    for _entry_index in range(entry_count):
        if archive_bytes[position:position + 4] != CENTRAL_DIRECTORY_SIGNATURE:
            raise ValueError(f"Bad central directory record at offset {position}.")
        flags = struct.unpack_from("<H", archive_bytes, position + 8)[0]
        compressed_size = struct.unpack_from("<I", archive_bytes, position + 20)[0]
        name_length, extra_length, comment_length = struct.unpack_from("<HHH", archive_bytes, position + 28)
        local_offset = struct.unpack_from("<I", archive_bytes, position + 42)[0]
        record_end = position + CENTRAL_HEADER_SIZE + name_length + extra_length + comment_length
        name_start = position + CENTRAL_HEADER_SIZE
        name = archive_bytes[name_start:name_start + name_length].decode("utf-8", errors="replace")
        if ZIP64_MARKER in (compressed_size, local_offset):
            raise ValueError("ZIP64 scene files are not supported.")
        entries.append(
            ZipEntry(name, archive_bytes[position:record_end], local_offset, compressed_size, flags)
        )
        position = record_end
    return entries


def get_local_record_bytes(archive_bytes, entry):
    """Gets the raw local header, name, extra field, data, and data descriptor of an entry.

    Args:
        archive_bytes (bytes): Whole archive content.
        entry (ZipEntry): Entry to copy.

    Returns:
        bytes: Raw local record.
    """
    offset = entry.local_offset
    if archive_bytes[offset:offset + 4] != LOCAL_HEADER_SIGNATURE:
        raise ValueError(f"Bad local header for entry '{entry.name}'.")
    name_length, extra_length = struct.unpack_from("<HH", archive_bytes, offset + 26)
    record_end = offset + LOCAL_HEADER_SIZE + name_length + extra_length + entry.compressed_size
    if entry.flags & DATA_DESCRIPTOR_FLAG:
        has_signature = archive_bytes[record_end:record_end + 4] == b"PK\x07\x08"
        record_end += 16 if has_signature else 12
    return archive_bytes[offset:record_end]


def build_stored_entry(entry, content):
    """Builds a local record and central record for an uncompressed entry.

    Keeps the original entry's version, timestamps, and attributes.

    Args:
        entry (ZipEntry): Original entry being replaced.
        content (bytes): New uncompressed content.

    Returns:
        tuple: Local record (bytes) and central record without the offset patched (bytes).
    """
    name_bytes = entry.name.encode("utf-8")
    crc = zlib.crc32(content) & 0xFFFFFFFF
    size = len(content)
    version_made_by, version_needed = struct.unpack_from("<HH", entry.central_record, 4)
    flags = entry.flags & ~DATA_DESCRIPTOR_FLAG
    modified_time, modified_date = struct.unpack_from("<HH", entry.central_record, 12)
    internal_attributes, external_attributes = struct.unpack_from("<HI", entry.central_record, 36)
    local_header = struct.pack(
        "<4sHHHHHIIIHH",
        LOCAL_HEADER_SIGNATURE,
        version_needed,
        flags,
        STORED_METHOD,
        modified_time,
        modified_date,
        crc,
        size,
        size,
        len(name_bytes),
        0,
    )
    central_header = struct.pack(
        "<4sHHHHHHIIIHHHHHII",
        CENTRAL_DIRECTORY_SIGNATURE,
        version_made_by,
        version_needed,
        flags,
        STORED_METHOD,
        modified_time,
        modified_date,
        crc,
        size,
        size,
        len(name_bytes),
        0,
        0,
        0,
        internal_attributes,
        external_attributes,
        0,
    )
    return local_header + name_bytes + content, central_header + name_bytes


def patch_central_offset(central_record, local_offset):
    """Returns a central record that points at a new local header offset.

    Args:
        central_record (bytes): Raw central directory record.
        local_offset (int): New local header offset.

    Returns:
        bytes: Patched record.
    """
    return central_record[:42] + struct.pack("<I", local_offset) + central_record[46:]


def replace_zip_entries(archive_bytes, replacements):
    """Builds a new archive with some entries replaced by uncompressed content.

    Args:
        archive_bytes (bytes): Whole original archive content.
        replacements (dict): Entry name mapped to new content (bytes).

    Returns:
        bytes: New archive content.
    """
    entries = read_zip_entries(archive_bytes)
    missing_names = set(replacements) - set(entry.name for entry in entries)
    if missing_names:
        raise KeyError(f"Entries not found in scene file: {sorted(missing_names)}")

    output = bytearray()
    central_records = []
    for entry in entries:
        local_offset = len(output)
        if entry.name in replacements:
            local_record, central_record = build_stored_entry(entry, replacements[entry.name])
        else:
            local_record, central_record = get_local_record_bytes(archive_bytes, entry), entry.central_record
        output.extend(local_record)
        central_records.append(patch_central_offset(central_record, local_offset))

    return finish_archive(output, central_records)


def merge_settings(target, updates):
    """Merges nested setting dictionaries in place.

    Args:
        target (dict): Settings to update.
        updates (dict): New values. Nested dictionaries merge, other values replace.

    Returns:
        dict: The updated target.
    """
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge_settings(target[key], value)
        else:
            target[key] = value
    return target


def build_updated_json_entry(entry_text, updates):
    """Applies updates to the ``Data`` section of a Cascadeur JSON entry.

    Args:
        entry_text (str): Original entry JSON text.
        updates (dict): Nested values merged into ``Data``.

    Returns:
        bytes: New entry content.
    """
    document = json.loads(entry_text)
    merge_settings(document.setdefault("Data", {}), updates)
    return json.dumps(document, separators=(",", ":")).encode("utf-8")


def decompress_entry(archive_bytes, entry):
    """Decompresses an entry when this Python can.

    Supports stored and deflate entries, and Zstandard when ``compression.zstd``
    (Python 3.14+) or the ``zstandard`` package is available.

    Args:
        archive_bytes (bytes): Whole archive content.
        entry (ZipEntry): Entry to read.

    Returns:
        bytes or None: Entry content, or None when the method is not supported here.
    """
    method = struct.unpack_from("<H", entry.central_record, 10)[0]
    offset = entry.local_offset
    name_length, extra_length = struct.unpack_from("<HH", archive_bytes, offset + 26)
    data_start = offset + LOCAL_HEADER_SIZE + name_length + extra_length
    data = archive_bytes[data_start:data_start + entry.compressed_size]
    if method == STORED_METHOD:
        return data
    if method == DEFLATE_METHOD:
        return zlib.decompress(data, -15)
    if method == ZSTANDARD_METHOD:
        zstd_decompress = get_zstd_decompressor()
        return zstd_decompress(data) if zstd_decompress else None
    return None


def get_zstd_decompressor():
    """Gets a Zstandard decompress function when one is installed.

    Returns:
        callable or None: Function that takes compressed bytes and returns bytes.
    """
    try:
        from compression import zstd

        return zstd.decompress
    except ImportError:
        pass
    try:
        import zstandard

        return lambda data: zstandard.ZstdDecompressor().decompress(data, max_output_size=MAX_ENTRY_SIZE)
    except ImportError:
        return None


def read_entry_text(archive_bytes, entry_name):
    """Reads an entry's text when this Python can decompress it.

    Args:
        archive_bytes (bytes): Whole archive content.
        entry_name (str): Entry name.

    Returns:
        str: Entry text, or an empty string when missing or not readable here.
    """
    for entry in read_zip_entries(archive_bytes):
        if entry.name == entry_name:
            content = decompress_entry(archive_bytes, entry)
            return content.decode("utf-8") if content is not None else ""
    return ""


def get_default_entry_text(entry_name):
    """Gets Cascadeur's default document for an entry this module knows.

    Args:
        entry_name (str): Entry name.

    Returns:
        str: Default JSON text, or an empty string when unknown.
    """
    if entry_name == AUTO_PHYSICS_ENTRY:
        return json.dumps(DEFAULT_AUTO_PHYSICS_DOCUMENT)
    return ""


def update_scene_json_entries(scene_path, entry_updates, output_path=None):
    """Writes a scene file whose JSON entries have new values.

    The current entry is read when possible. When it cannot be decompressed here
    (Zstandard without a decoder), Cascadeur's default document is used instead, so
    settings not listed in the updates go back to their defaults.

    Args:
        scene_path (str): Source ``.casc`` file. Not modified unless output_path is the same path.
        entry_updates (dict): Entry name mapped to nested updates for its ``Data`` section.
        output_path (str, optional): Target path. Defaults to replacing scene_path safely.

    Returns:
        dict: ``path`` (str) and ``used_defaults`` (list of entry names rebuilt from defaults).
    """
    with open(scene_path, "rb") as scene_file:
        archive_bytes = scene_file.read()
    replacements = {}
    used_defaults = []
    for entry_name, updates in entry_updates.items():
        entry_text = read_entry_text(archive_bytes, entry_name)
        if not entry_text:
            entry_text = get_default_entry_text(entry_name)
            if not entry_text:
                raise ValueError(f"Cannot read '{entry_name}' here and no default document is known for it.")
            used_defaults.append(entry_name)
        replacements[entry_name] = build_updated_json_entry(entry_text, updates)
    new_bytes = replace_zip_entries(archive_bytes, replacements)

    output_path = write_archive(output_path or scene_path, new_bytes)
    return {"path": output_path, "used_defaults": used_defaults}


def copy_missing_entries(source_path, target_path):
    """Copies entries that exist in the source scene but not in the target scene.

    ``csc.view.Scene.save`` writes the scene without the ``tool/*.json`` entries
    (AutoPhysics settings and similar). Copying them back from the scene that was
    loaded keeps those settings in the saved file. Existing target entries are kept.

    Args:
        source_path (str): Scene that has the entries.
        target_path (str): Scene to complete. Rewritten in place.

    Returns:
        list: Names of the copied entries.
    """
    with open(source_path, "rb") as source_file:
        source_bytes = source_file.read()
    with open(target_path, "rb") as target_file:
        target_bytes = target_file.read()
    target_entries = read_zip_entries(target_bytes)
    target_names = set(entry.name for entry in target_entries)
    missing_entries = [entry for entry in read_zip_entries(source_bytes) if entry.name not in target_names]
    if not missing_entries:
        return []

    output = bytearray()
    central_records = []
    for archive_bytes, entry in [(target_bytes, entry) for entry in target_entries] + [
        (source_bytes, entry) for entry in missing_entries
    ]:
        local_offset = len(output)
        output.extend(get_local_record_bytes(archive_bytes, entry))
        central_records.append(patch_central_offset(entry.central_record, local_offset))
    write_archive(target_path, finish_archive(output, central_records))
    return [entry.name for entry in missing_entries]


def finish_archive(output, central_records):
    """Appends the central directory and end record to archive bytes.

    Args:
        output (bytearray): Local records written so far.
        central_records (list): Central directory records with patched offsets.

    Returns:
        bytes: Complete archive.
    """
    directory_offset = len(output)
    for central_record in central_records:
        output.extend(central_record)
    directory_size = len(output) - directory_offset
    output.extend(
        struct.pack(
            "<4sHHHHIIH",
            END_OF_CENTRAL_DIRECTORY_SIGNATURE,
            0,
            0,
            len(central_records),
            len(central_records),
            directory_size,
            directory_offset,
            0,
        )
    )
    return bytes(output)


def write_archive(output_path, archive_bytes):
    """Writes archive bytes through a temporary file in the same folder.

    Args:
        output_path (str): Target path.
        archive_bytes (bytes): Archive content.

    Returns:
        str: Written path.
    """
    output_dir = os.path.dirname(os.path.abspath(output_path))
    file_handle, temporary_path = tempfile.mkstemp(prefix="casc_", suffix=".tmp", dir=output_dir)
    with os.fdopen(file_handle, "wb") as temporary_file:
        temporary_file.write(archive_bytes)
    shutil.move(temporary_path, output_path)
    return output_path


DEFAULT_AUTO_PHYSICS_DOCUMENT = {
    "Header": {"Type": "AutoPhysics", "Format": "TEXT", "FileVersion": "1.0.0"},
    "Data": {
        "PhysicsSettings": {
            "work_on_interval": False,
            "use_ghost_offset": True,
            "ghost_offset": {"x": -150.0, "y": 0.0, "z": 150.0},
        },
        "MainSettings": {
            "is_need_physics_corrector": True,
            "is_need_compensation_motion": True,
            "is_need_separation_of_motion": True,
            "is_need_secondary_motion": True,
            "is_need_rotation_smoothness": True,
            "is_need_trajectory_smoothness": True,
            "physics_main_alpha": 100.0,
            "compensation_main_alpha": 50.0,
            "secondary_main_alpha": 50.0,
            "rotation_main_alpha": 50.0,
            "trajectory_main_alpha": 50.0,
            "separation_main_alpha": 50.0,
            "is_need_fix_collisions": True,
        },
    },
}
