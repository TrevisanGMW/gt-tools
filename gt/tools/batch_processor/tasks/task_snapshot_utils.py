"""
Batch Processor Snapshot Utilities

Shared plumbing for snapshot tasks that save scene data from incoming files and
restore it later: cross-process file locks, atomic JSON writes, stable entry
keys, and snapshot status values. Each snapshot task keeps its own payload
schema and storage layout.
"""

from gt.tools.batch_processor import batch_processor_task_base as task_base
from gt.tools.batch_processor.tasks import task_utils
import json
import os
import tempfile
import time

try:
    import fcntl
except ImportError:
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None


SNAPSHOT_LOCK_TIMEOUT_SECONDS = 60
SNAPSHOT_LOCK_POLL_SECONDS = 0.05
MAYA_EXTENSION_FALLBACKS = {".ma": ".mb", ".mb": ".ma"}

SNAPSHOT_STATUS_NO_FILE = "No File"
SNAPSHOT_STATUS_UNREADABLE = "Unreadable File"
SNAPSHOT_STATUS_READY = "Ready"
SNAPSHOT_COLOR_READY = "#5fb04f"
SNAPSHOT_COLOR_ERROR = "#c0554e"
SNAPSHOT_COLOR_NEUTRAL = "#888888"


class SnapshotFileLock:
    """Cross-process file lock used to serialize snapshot JSON writes."""

    snapshot_label = "Snapshot"
    poll_seconds = SNAPSHOT_LOCK_POLL_SECONDS

    def __init__(self, snapshot_path, timeout_seconds=SNAPSHOT_LOCK_TIMEOUT_SECONDS):
        """Initializes the lock for a snapshot JSON path.

        Args:
            snapshot_path (str): Snapshot JSON path to protect.
            timeout_seconds (float, optional): Maximum time to wait for a writer.
        """
        self.lock_path = f"{snapshot_path}.lock"
        self.timeout_seconds = timeout_seconds
        self.lock_file = None
        self.is_locked = False

    def __enter__(self):
        """Acquires the lock before entering the protected block.

        Returns:
            SnapshotFileLock: Acquired lock instance.
        """
        self.acquire()
        return self

    def __exit__(self, exception_type, exception_value, traceback):
        """Releases the lock after leaving the protected block.

        Args:
            exception_type (type): Exception type, when one was raised.
            exception_value (Exception): Exception instance, when one was raised.
            traceback (traceback): Exception traceback, when one was raised.
        """
        self.release()

    def acquire(self):
        """Waits until this process acquires the snapshot file lock.

        Raises:
            RuntimeError: If file locking is unavailable or the wait times out.
        """
        lock_directory = os.path.dirname(self.lock_path)
        if lock_directory:
            task_utils.ensure_directory(lock_directory)
        self.lock_file = open(self.lock_path, "a+")
        self.lock_file.seek(0, os.SEEK_END)
        if not self.lock_file.tell():
            self.lock_file.write("0")
            self.lock_file.flush()
        deadline = time.time() + self.timeout_seconds
        while True:
            try:
                self._try_lock()
                self.is_locked = True
                return
            except (IOError, OSError):
                if time.time() >= deadline:
                    self.lock_file.close()
                    self.lock_file = None
                    raise RuntimeError(
                        f"Timed out waiting for {self.snapshot_label} write lock: {self.lock_path}"
                    )
                time.sleep(self.poll_seconds)

    def release(self):
        """Releases and closes the snapshot file lock handle."""
        if not self.lock_file:
            return
        try:
            if self.is_locked:
                self._unlock()
        finally:
            self.lock_file.close()
            self.lock_file = None
            self.is_locked = False

    def _try_lock(self):
        """Attempts to acquire the platform-specific exclusive file lock.

        Raises:
            RuntimeError: If the platform has no supported file-lock API.
            IOError: If another process currently owns the lock.
        """
        self.lock_file.seek(0)
        if os.name == "nt":
            if not msvcrt:
                raise RuntimeError("Windows file locking is unavailable.")
            msvcrt.locking(self.lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            return
        if not fcntl:
            raise RuntimeError("POSIX file locking is unavailable.")
        fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(self):
        """Releases the platform-specific exclusive file lock."""
        self.lock_file.seek(0)
        if os.name == "nt":
            msvcrt.locking(self.lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            return
        fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_UN)


def write_json_atomically(file_path, payload):
    """Atomically writes a JSON payload to disk through a sibling temp file.

    Args:
        file_path (str): Destination JSON file path.
        payload (dict): Serializable payload.

    Returns:
        str: Written file path.
    """
    file_directory = os.path.dirname(file_path)
    if file_directory:
        task_utils.ensure_directory(file_directory)
    file_descriptor, temp_path = tempfile.mkstemp(
        prefix=f".{os.path.basename(file_path)}.",
        suffix=".tmp",
        dir=file_directory or None,
    )
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as json_file:
            json.dump(payload, json_file, indent=4, sort_keys=True)
            json_file.flush()
            os.fsync(json_file.fileno())
        os.replace(temp_path, file_path)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
    return file_path


def resolve_snapshot_source_root(task, project, work_items):
    """Gets the stable source root used for snapshot entry keys.

    The task source resolves identically in every tracker worker. Falling back
    to work-item metadata preserves stable relative keys for incoming items
    created by an earlier task.

    Args:
        task (BatchTask): Snapshot task resolving its source path.
        project (BatchProcessorModel): Active project, or None.
        work_items (list): Incoming work items.

    Returns:
        str: Source root path, or an empty string when unavailable.
    """
    source_root = task.resolve_source_path(project) if project else ""
    if source_root:
        return os.path.dirname(source_root) if os.path.isfile(source_root) else source_root
    source_roots = {
        item.metadata.get(task_base.METADATA_SOURCE_ROOT)
        for item in work_items
        if item.metadata.get(task_base.METADATA_SOURCE_ROOT)
    }
    if len(source_roots) == 1:
        return source_roots.pop()
    current_paths = [item.current_path for item in work_items if item.current_path]
    if not current_paths:
        return ""
    source_root = os.path.commonpath(current_paths)
    return os.path.dirname(source_root) if os.path.isfile(source_root) else source_root


def build_snapshot_entry_key(item, source_root):
    """Gets a deterministic snapshot entry key for a work item.

    Args:
        item (WorkItem): Work item being recorded.
        source_root (str): Resolved source root for the active task.

    Returns:
        str: Forward-slash relative key for the snapshot mapping.
    """
    current_path = task_base.normalize_path(item.current_path)
    source_root = task_base.normalize_path(source_root)
    if source_root and os.path.isfile(source_root):
        source_root = os.path.dirname(source_root)
    if current_path and source_root:
        try:
            common_root = os.path.commonpath([current_path, source_root])
        except ValueError:
            common_root = ""
        if os.path.normcase(common_root) == os.path.normcase(source_root):
            return task_base.get_path_relative_to_root(current_path, source_root)
    relative_path = task_base.get_work_item_relative_path(item)
    if relative_path:
        return relative_path
    return os.path.basename(current_path)


def _normalize_key_path(path):
    """Normalizes a path for key comparison using forward slashes.

    Args:
        path (str): Path or snapshot key.

    Returns:
        str: Forward-slash path, lower-cased on case-insensitive platforms.
    """
    normalized_path = str(path or "").replace("\\", "/")
    return normalized_path.lower() if os.name == "nt" else normalized_path


def find_snapshot_key_on_path_boundary(file_path, snapshot_keys):
    """Finds the snapshot key that matches the end of a file path on a folder boundary.

    Unlike a plain suffix test, ``walk.ma`` never matches ``slow_walk.ma``.
    When several keys match, the longest (most specific) key wins.

    Args:
        file_path (str): Scene path to match.
        snapshot_keys (iterable): Candidate forward-slash snapshot keys.

    Returns:
        str or None: Matching key, or None when no key matches.
    """
    normalized_path = _normalize_key_path(file_path)
    matching_keys = []
    for snapshot_key in snapshot_keys or []:
        normalized_key = _normalize_key_path(snapshot_key).strip("/")
        if not normalized_key:
            continue
        if normalized_path == normalized_key or normalized_path.endswith(f"/{normalized_key}"):
            matching_keys.append(snapshot_key)
    if not matching_keys:
        return None
    return max(matching_keys, key=lambda snapshot_key: len(str(snapshot_key)))


def get_maya_extension_fallback_path(path):
    """Swaps a Maya ASCII/binary extension for its counterpart.

    Args:
        path (str): File path or snapshot key, such as "walk/walk.ma".

    Returns:
        str: The same path with ".ma" and ".mb" swapped, keeping the original
        extension case style, or an empty string for other extensions.
    """
    root, extension = os.path.splitext(str(path or ""))
    fallback_extension = MAYA_EXTENSION_FALLBACKS.get(extension.lower())
    if not fallback_extension:
        return ""
    if extension.isupper():
        fallback_extension = fallback_extension.upper()
    return f"{root}{fallback_extension}"


def is_maya_extension_fallback_key(file_path, snapshot_key):
    """Checks whether a snapshot key matched a scene only through the .ma/.mb fallback.

    Args:
        file_path (str): Scene path being restored.
        snapshot_key (str): Snapshot key that matched the scene.

    Returns:
        bool: True when the key uses the other Maya scene extension.
    """
    file_extension = os.path.splitext(str(file_path or ""))[1].lower()
    key_extension = os.path.splitext(str(snapshot_key or ""))[1].lower()
    return bool(key_extension) and MAYA_EXTENSION_FALLBACKS.get(file_extension) == key_extension


def _find_snapshot_key_without_fallback(file_path, snapshot_keys, entry_key=""):
    """Finds a snapshot key by exact entry key, then by folder-boundary path suffix.

    Args:
        file_path (str): Scene path to match.
        snapshot_keys (list): Candidate forward-slash snapshot keys.
        entry_key (str, optional): Entry key computed for the scene.

    Returns:
        str or None: Matching key, or None when no key matches.
    """
    normalized_entry_key = str(entry_key or "").replace("\\", "/").strip("/").lower()
    if normalized_entry_key:
        for snapshot_key in snapshot_keys:
            if str(snapshot_key).replace("\\", "/").strip("/").lower() == normalized_entry_key:
                return snapshot_key
    return find_snapshot_key_on_path_boundary(file_path, snapshot_keys)


def find_snapshot_key(file_path, snapshot_keys, entry_key=""):
    """Finds the snapshot key for a scene, with a Maya ASCII/binary fallback.

    An exact entry-key or path match always wins. Only when nothing matches and
    the scene is ``.ma`` or ``.mb`` is the same key tried with the other Maya
    extension, so ``walk.ma`` snapshot data restores into ``walk.mb``. Use
    ``is_maya_extension_fallback_key`` to detect and report that case.

    Args:
        file_path (str): Scene path to match.
        snapshot_keys (iterable): Candidate forward-slash snapshot keys.
        entry_key (str, optional): Entry key computed for the scene.

    Returns:
        str or None: Matching key, or None when no key matches.
    """
    snapshot_keys = list(snapshot_keys or [])
    matching_key = _find_snapshot_key_without_fallback(file_path, snapshot_keys, entry_key)
    if matching_key:
        return matching_key
    fallback_path = get_maya_extension_fallback_path(file_path)
    if not fallback_path:
        return None
    fallback_entry_key = get_maya_extension_fallback_path(entry_key)
    return _find_snapshot_key_without_fallback(fallback_path, snapshot_keys, fallback_entry_key)


def build_extension_fallback_message(task_label, snapshot_key, file_path):
    """Builds the log message for a snapshot restored through the .ma/.mb fallback.

    Args:
        task_label (str): Task name shown in the message, such as "Clip Snapshot".
        snapshot_key (str): Snapshot key that matched.
        file_path (str): Scene path being restored.

    Returns:
        str: Message text.
    """
    file_name = os.path.basename(str(file_path or ""))
    return f'{task_label}: matched "{snapshot_key}" for {file_name} (Maya ASCII/binary fallback)'


def report_info(context, message):
    """Records an informational message in the tracker, or prints it.

    Args:
        context (dict): Runtime context.
        message (str): Message to record.
    """
    reporter = (context or {}).get("report_message")
    if callable(reporter):
        reporter(f"[INFO] {message}")
        return
    print(message)
