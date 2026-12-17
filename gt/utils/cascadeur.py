"""Launch Cascadeur jobs, edit .casc archives, and run scripts inside Cascadeur.

The host writes a job file and launches an isolated instance through a temporary
directory junction. Quick jobs exit after the bootstrap returns. Session jobs
use Qt timers for deferred work such as AutoPhysics. The host stops the session
when the runner writes its result.

The bootstrap executes this file by path with GT_CASCADEUR_JOB_PATH set.
Keep top-level imports limited to the standard library so the runner works
without gt on Cascadeur's Python path.

Names available to the user script:
    csc, app: Cascadeur module and application.
    scene_view: Current ``csc.view.Scene`` (the scene tab).
    scene: Current ``csc.domain.Scene``. Use ``scene.modify_update_with_session(...)``
        and check its return value: it returns False when the callback failed.
    input_path, output_path: Job file paths.
    context: Batch context dictionary (empty when no context file was given).
    environment_variables: Project environment variables.
    job: Raw job dictionary. ``job["session_mode"]`` tells which run mode is active.
    log(*values): Writes to the job log.
    fail(message): Stops the job and marks it failed.
    load_scene(path): Loads a .casc file and refreshes ``scene`` and ``scene_view``.
    update_scene_settings(entry_updates): Changes JSON settings stored in the scene
        file (for example AutoPhysics strengths) and reloads the scene.
    call_action(action_id): Runs a Cascadeur menu action, such as
        "AutoPhysicsTool.Switch Auto Physics".
    defer(callback, seconds=0): Session mode only. Runs ``callback()`` later. When the
        callback returns a number, it runs again after that many seconds (polling).
    click_dialog_button(text): Session mode only. Clicks a visible dialog button by
        its label, such as "All Frames". Returns True when a button was clicked.
    get_dialog_buttons(): Session mode only. Lists the labels of visible clickable
        items, useful in error messages when a dialog does not look as expected.
"""

import contextlib
import glob
import json
import logging
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
import zlib

logger = logging.getLogger(__name__)

RUNNER_PATH = os.path.abspath(__file__)
JOB_PATH_GLOBAL_NAME = "GT_CASCADEUR_JOB_PATH"
RUN_PYTHON_CODE_FLAG = "--run-python-code"
INSTANCE_ROOT_ENV_VAR = "GT_CASCADEUR_INSTANCE_ROOT"
INSTANCE_LINK_PREFIX = "instance_"
STALE_INSTANCE_LINK_SECONDS = 24 * 60 * 60
SW_SHOWMINNOACTIVE = 7

STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"
STATUS_TIMEOUT = "timeout"

OPEN_INPUT_AUTO = "Auto"
OPEN_INPUT_NONE = "None"
OPEN_INPUT_MODES = (OPEN_INPUT_AUTO, OPEN_INPUT_NONE)

RUN_MODE_QUICK = "Quick"
RUN_MODE_SESSION = "Session"
RUN_MODES = (RUN_MODE_QUICK, RUN_MODE_SESSION)

SESSION_READY_LOG_MARKERS = ("License info updated",)
SESSION_STARTUP_TIMEOUT_SECONDS = 180
SESSION_READY_GRACE_SECONDS = 2.0
PING_WAIT_SECONDS = 5.0
FORWARD_TIMEOUT_SECONDS = 90
LOG_POLL_SECONDS = 0.5
FILE_POLL_SECONDS = 0.5


def get_cascadeur_executable_candidates():
    """Gets likely Cascadeur executable paths.

    Returns:
        list: Candidate executable paths, without duplicates.
    """
    candidates = []
    if sys.platform == "win32":
        roots = [
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        for root in roots:
            if not root:
                continue
            candidates.append(os.path.join(root, "Cascadeur", "cascadeur.exe"))
            candidates.extend(glob.glob(os.path.join(root, "Cascadeur*", "cascadeur.exe")))
            candidates.extend(glob.glob(os.path.join(root, "Nekki*", "Cascadeur*", "cascadeur.exe")))
    elif sys.platform == "darwin":
        candidates.extend(glob.glob("/Applications/Cascadeur*.app/Contents/MacOS/cascadeur"))
    else:
        candidates.extend(["/opt/cascadeur/cascadeur", "/usr/local/bin/cascadeur"])
        candidates.extend(glob.glob("/opt/cascadeur*/cascadeur"))
    return list(dict.fromkeys([os.path.normpath(path) for path in candidates if path]))


def find_cascadeur_executable():
    """Finds a Cascadeur executable in common install locations.

    Returns:
        str: Executable path, or an empty string when none is found.
    """
    for candidate in get_cascadeur_executable_candidates():
        if os.path.isfile(candidate):
            return candidate
    return ""


def get_cascadeur_log_path():
    """Gets Cascadeur's own event log path.

    Returns:
        str: Log path. The file may not exist yet.
    """
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    if not local_app_data:
        return ""
    return os.path.join(local_app_data, "Nekki Limited", "Cascadeur", "logs", "cascadeur_log.log")


def get_instance_root():
    """Gets the folder that holds temporary instance junctions.

    Returns:
        str: Instance root folder. It is not created here.
    """
    custom_root = os.environ.get(INSTANCE_ROOT_ENV_VAR, "")
    if custom_root:
        return os.path.normpath(custom_root)
    local_app_data = os.environ.get("LOCALAPPDATA", "") or tempfile.gettempdir()
    return os.path.join(local_app_data, "gt-tools", "cascadeur_instances")


def is_directory_link(path):
    """Checks whether a path is a symbolic link or directory junction.

    Args:
        path (str): Path to check.

    Returns:
        bool: True when the path is a link or junction.
    """
    if not path or not os.path.lexists(path):
        return False
    if os.path.islink(path):
        return True
    is_junction = getattr(os.path, "isjunction", None)
    if is_junction and is_junction(path):
        return True
    try:
        os.readlink(path)
        return True
    except (OSError, ValueError, NotImplementedError):
        return False


def build_instance_link_name():
    """Builds a unique name for one instance junction.

    Returns:
        str: Folder name for a new junction.
    """
    return f"{INSTANCE_LINK_PREFIX}{os.getpid()}_{uuid.uuid4().hex[:8]}"


def create_isolated_launch_path(executable_path, instance_root=None):
    """Creates a junction to the install folder so the launch gets its own instance.

    Args:
        executable_path (str): Real Cascadeur executable path.
        instance_root (str, optional): Folder that receives the junction.

    Returns:
        tuple: Executable path through the junction (str) and junction path (str).
            On platforms without junctions, returns the original path and "".
    """
    if sys.platform != "win32":
        return executable_path, ""
    instance_root = instance_root or get_instance_root()
    os.makedirs(instance_root, exist_ok=True)
    install_dir = os.path.dirname(os.path.abspath(executable_path))
    junction_path = os.path.join(instance_root, build_instance_link_name())
    completed = subprocess.run(
        ["cmd", "/c", "mklink", "/J", junction_path, install_dir],
        capture_output=True,
        text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if completed.returncode != 0 or not os.path.isdir(junction_path):
        message = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"Unable to create Cascadeur instance junction '{junction_path}': {message}")
    return os.path.join(junction_path, os.path.basename(executable_path)), junction_path


def remove_isolated_launch_path(junction_path):
    """Removes an instance junction without touching the install folder.

    Only links are removed. A real folder at the path is left alone.

    Args:
        junction_path (str): Junction created by create_isolated_launch_path.

    Returns:
        bool: True when the junction was removed.
    """
    if not junction_path or not is_directory_link(junction_path):
        return False
    try:
        os.rmdir(junction_path)
        return True
    except OSError as error:
        logger.debug(f"Unable to remove Cascadeur instance junction '{junction_path}': {error}")
        return False


def cleanup_stale_instance_links(instance_root=None, max_age_seconds=STALE_INSTANCE_LINK_SECONDS):
    """Removes old instance junctions left behind by crashed runs.

    Args:
        instance_root (str, optional): Folder that holds the junctions.
        max_age_seconds (int, optional): Minimum age before a junction is removed.

    Returns:
        list: Removed junction paths.
    """
    instance_root = instance_root or get_instance_root()
    if not os.path.isdir(instance_root):
        return []
    removed_paths = []
    now = time.time()
    for entry_name in os.listdir(instance_root):
        if not entry_name.startswith(INSTANCE_LINK_PREFIX):
            continue
        entry_path = os.path.join(instance_root, entry_name)
        try:
            entry_age = now - os.lstat(entry_path).st_mtime
        except OSError:
            continue
        if entry_age < max_age_seconds:
            continue
        if remove_isolated_launch_path(entry_path):
            removed_paths.append(entry_path)
    return removed_paths


def build_bootstrap_code(runner_path, job_path):
    """Builds the one-line Python code passed to ``--run-python-code``.

    Args:
        runner_path (str): Path to the runner script.
        job_path (str): Path to the job JSON file.

    Returns:
        str: Python code that runs the runner with the job path.
    """
    runner_path = str(runner_path).replace("\\", "/")
    job_path = str(job_path).replace("\\", "/")
    return (
        f"import runpy; runpy.run_path({runner_path!r}, "
        f"init_globals={{{JOB_PATH_GLOBAL_NAME!r}: {job_path!r}}}, run_name='__main__')"
    )


def build_launch_command(executable_path, job_path, runner_path=None):
    """Builds the Cascadeur command that runs one job.

    Args:
        executable_path (str): Executable to launch (usually through a junction).
        job_path (str): Path to the job JSON file.
        runner_path (str, optional): Runner script path. Defaults to RUNNER_PATH.

    Returns:
        list: Command arguments.
    """
    code = build_bootstrap_code(runner_path or RUNNER_PATH, job_path)
    return [executable_path, RUN_PYTHON_CODE_FLAG, code]


def build_startupinfo(start_minimized=True):
    """Builds Windows startup info that opens the window minimized without focus.

    Args:
        start_minimized (bool, optional): Whether to minimize the window.

    Returns:
        subprocess.STARTUPINFO or None: Startup info, or None when not applicable.
    """
    if sys.platform != "win32" or not start_minimized:
        return None
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = SW_SHOWMINNOACTIVE
    return startupinfo


def is_cascadeur_running(executable_path=None):
    """Checks whether a Cascadeur process started from a path is running.

    Args:
        executable_path (str, optional): Only count processes started from this path.
            When empty, any cascadeur.exe counts.

    Returns:
        bool: True when a matching process is running.
    """
    if sys.platform != "win32":
        return False
    executable_name = os.path.basename(executable_path or "cascadeur.exe")
    try:
        completed = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {executable_name}", "/NH", "/FO", "CSV"],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        return False
    return executable_name.lower() in (completed.stdout or "").lower()


def write_json_file(file_path, data):
    """Writes JSON data with UTF-8 encoding.

    Args:
        file_path (str): Target path.
        data (dict): JSON-compatible data.
    """
    folder = os.path.dirname(file_path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(file_path, "w", encoding="utf-8") as json_file:
        json.dump(data, json_file, indent=4, sort_keys=True)


def read_json_file(file_path):
    """Reads a JSON dictionary, returning an empty one when unreadable.

    Args:
        file_path (str): JSON path.

    Returns:
        dict: Parsed data, or an empty dictionary.
    """
    if not file_path or not os.path.isfile(file_path):
        return {}
    try:
        with open(file_path, "r", encoding="utf-8") as json_file:
            data = json.load(json_file)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_text_file(file_path):
    """Reads a text file, returning an empty string when unreadable.

    Args:
        file_path (str): Text file path.

    Returns:
        str: File content.
    """
    if not file_path or not os.path.isfile(file_path):
        return ""
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as text_file:
            return text_file.read()
    except OSError:
        return ""


def get_file_size(file_path):
    """Gets a file size, or zero when missing.

    Args:
        file_path (str): File path.

    Returns:
        int: Size in bytes.
    """
    try:
        return os.path.getsize(file_path)
    except (OSError, TypeError):
        return 0


def read_new_log_text(log_path, start_offset):
    """Reads text appended to a log file after an offset.

    Args:
        log_path (str): Log file path.
        start_offset (int): Byte offset recorded before the job started.

    Returns:
        str: New log text.
    """
    if not log_path or not os.path.isfile(log_path):
        return ""
    try:
        with open(log_path, "rb") as log_file:
            if start_offset and get_file_size(log_path) >= start_offset:
                log_file.seek(start_offset)
            return log_file.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def extract_error_lines(log_text, limit=20):
    """Extracts error lines from Cascadeur's event log text.

    Args:
        log_text (str): Event log text.
        limit (int, optional): Maximum number of lines to return.

    Returns:
        list: Error lines without backtrace frames.
    """
    error_lines = []
    for line in (log_text or "").splitlines():
        if " ERROR " in line:
            error_lines.append(line.strip())
    return error_lines[-limit:]


def build_job_data(script_path, input_path="", output_path="", **options):
    """Builds the job dictionary read by the Cascadeur runner.

    Args:
        script_path (str): Python script to run inside Cascadeur.
        input_path (str, optional): File to open before the script runs.
        output_path (str, optional): Expected output file.
        **options: Extra job keys, such as open_input_mode, save_output_scene,
            session_mode, context_path, environment_variables, or task_name.

    Returns:
        dict: Job data.
    """
    job_data = {
        "script_path": script_path or "",
        "input_path": input_path or "",
        "output_path": output_path or "",
        "open_input_mode": OPEN_INPUT_AUTO,
        "save_output_scene": True,
        "session_mode": False,
        "context_path": "",
        "environment_variables": {},
        "task_name": "",
    }
    job_data.update(options)
    for path_key in ("script_path", "input_path", "output_path", "context_path"):
        job_data[path_key] = to_absolute_path(job_data.get(path_key))
    return job_data


def to_absolute_path(path):
    """Makes a path absolute with forward slashes, keeping empty values empty.

    Cascadeur runs from the job folder, so relative paths would resolve there.

    Args:
        path (str): Path to convert.

    Returns:
        str: Absolute path, or an empty string.
    """
    if not path:
        return ""
    return os.path.abspath(str(path)).replace("\\", "/")


def wait_for_log_marker(log_path, start_offset, markers, timeout_seconds, process=None):
    """Waits until Cascadeur's log contains a marker written after an offset.

    Args:
        log_path (str): Cascadeur log path.
        start_offset (int): Byte offset recorded before launching.
        markers (tuple): Text markers; any one is enough.
        timeout_seconds (float): Maximum wait.
        process (subprocess.Popen, optional): Stop waiting early when this process exits.

    Returns:
        bool: True when a marker appeared.
    """
    end_time = time.time() + timeout_seconds
    while time.time() < end_time:
        if process is not None and process.poll() is not None:
            return False
        new_text = read_new_log_text(log_path, start_offset)
        if any(marker in new_text for marker in markers):
            return True
        time.sleep(LOG_POLL_SECONDS)
    return False


def wait_for_file(file_path, timeout_seconds, process=None):
    """Waits until a file exists.

    Args:
        file_path (str): File to wait for.
        timeout_seconds (float): Maximum wait. Zero or less waits forever.
        process (subprocess.Popen, optional): Stop waiting early when this process exits.

    Returns:
        bool: True when the file exists.
    """
    end_time = time.time() + timeout_seconds if timeout_seconds and timeout_seconds > 0 else None
    while end_time is None or time.time() < end_time:
        if os.path.isfile(file_path):
            return True
        if process is not None and process.poll() is not None:
            return os.path.isfile(file_path)
        time.sleep(FILE_POLL_SECONDS)
    return os.path.isfile(file_path)


def get_window_titles(process_id):
    """Gets the titles of a process's visible windows, for diagnostics.

    Args:
        process_id (int): Process id.

    Returns:
        list: Window titles. Empty outside Windows.
    """
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    titles = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect_title(window_handle, _parameter):
        """Collects one window title when it belongs to the process.

        Args:
            window_handle (HWND): Window handle.
            _parameter (LPARAM): Unused.

        Returns:
            bool: True to keep enumerating.
        """
        owner_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window_handle, ctypes.byref(owner_id))
        if owner_id.value == process_id and user32.IsWindowVisible(window_handle):
            length = user32.GetWindowTextLengthW(window_handle)
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(window_handle, buffer, length + 1)
            titles.append(buffer.value)
        return True

    user32.EnumWindows(collect_title, 0)
    return titles


def forward_code(launch_path, code):
    """Sends Python code to the running Cascadeur instance started from launch_path.

    Args:
        launch_path (str): Executable path the instance was started from.
        code (str): Python code.

    Returns:
        int: Exit code of the forwarding process.
    """
    completed = subprocess.run(
        [launch_path, RUN_PYTHON_CODE_FLAG, code],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        startupinfo=build_startupinfo(True),
        timeout=FORWARD_TIMEOUT_SECONDS,
    )
    return completed.returncode


def build_ping_code(ping_path):
    """Builds code that writes the receiving process id to a file.

    Args:
        ping_path (str): File to write.

    Returns:
        str: Python code.
    """
    ping_path = str(ping_path).replace("\\", "/")
    return f"import os; open({ping_path!r}, 'w').write(str(os.getpid()))"


def wait_until_session_ready(process, launch_path, work_dir, log_path, log_offset, timeout_seconds):
    """Waits until a plain Cascadeur instance accepts forwarded code.

    Cascadeur logs "License info updated" about a second before it can take forwarded
    code. Each forward is confirmed with a ping that must report the instance's own
    process id: code sent too early starts a separate short-lived Cascadeur instead.

    Args:
        process (subprocess.Popen): Session process.
        launch_path (str): Executable path the session was started from.
        work_dir (str): Folder for the ping file.
        log_path (str): Cascadeur log path.
        log_offset (int): Log size before launching.
        timeout_seconds (float): Maximum wait.

    Returns:
        bool: True when the session is ready.
    """
    end_time = time.time() + timeout_seconds
    wait_for_log_marker(log_path, log_offset, SESSION_READY_LOG_MARKERS, timeout_seconds, process)
    time.sleep(SESSION_READY_GRACE_SECONDS)
    ping_path = os.path.join(work_dir, "ping.txt")
    while time.time() < end_time and process.poll() is None:
        if os.path.isfile(ping_path):
            os.remove(ping_path)
        forward_code(launch_path, build_ping_code(ping_path))
        wait_for_file(ping_path, PING_WAIT_SECONDS)
        if read_text_file(ping_path).strip() == str(process.pid):
            return True
        logger.debug("Cascadeur session not ready yet; retrying ping.")
        time.sleep(SESSION_READY_GRACE_SECONDS)
    return False


def stop_process(process):
    """Stops a Cascadeur process.

    Args:
        process (subprocess.Popen): Process to stop.

    Returns:
        int: Exit code.
    """
    if process.poll() is None:
        process.kill()
    return process.wait()


def launch_quick_job(launch_path, job_path, work_dir, timeout_seconds, start_minimized):
    """Runs a job in a Cascadeur that quits after the bootstrap code returns.

    Args:
        launch_path (str): Executable path to launch.
        job_path (str): Job JSON path.
        work_dir (str): Working folder.
        timeout_seconds (int): Seconds before the process is killed. Zero waits forever.
        start_minimized (bool): Open the window minimized without focus.

    Returns:
        tuple: Return code (int), timed out (bool), command (list), and extra error text (str).
    """
    command = build_launch_command(launch_path, job_path)
    logger.debug(f"Launching Cascadeur job: {command}")
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        startupinfo=build_startupinfo(start_minimized),
        cwd=work_dir,
    )
    timeout_value = timeout_seconds if timeout_seconds and timeout_seconds > 0 else None
    try:
        return process.wait(timeout=timeout_value), False, command, ""
    except subprocess.TimeoutExpired:
        return stop_process(process), True, command, ""


def launch_session_job(launch_path, job_path, result_path, work_dir, timeout_seconds, start_minimized):
    """Runs a job in a Cascadeur session that stays open until the result appears.

    Args:
        launch_path (str): Executable path to launch.
        job_path (str): Job JSON path.
        result_path (str): Result file written by the runner.
        work_dir (str): Working folder.
        timeout_seconds (int): Seconds for the whole job, startup included. Zero waits forever.
        start_minimized (bool): Open the window minimized without focus.

    Returns:
        tuple: Return code (int), timed out (bool), command (list), and extra error text (str).
    """
    command = build_launch_command(launch_path, job_path)
    log_path = get_cascadeur_log_path()
    log_offset = get_file_size(log_path)
    start_time = time.time()
    process = subprocess.Popen(
        [launch_path],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        startupinfo=build_startupinfo(start_minimized),
        cwd=work_dir,
    )
    try:
        startup_timeout = SESSION_STARTUP_TIMEOUT_SECONDS
        if timeout_seconds and timeout_seconds > 0:
            startup_timeout = min(startup_timeout, timeout_seconds)
        if not wait_until_session_ready(process, launch_path, work_dir, log_path, log_offset, startup_timeout):
            return stop_process(process), False, command, "Cascadeur session did not become ready for jobs."
        forward_code(launch_path, build_bootstrap_code(RUNNER_PATH, job_path))
        remaining_seconds = 0
        if timeout_seconds and timeout_seconds > 0:
            remaining_seconds = max(1.0, timeout_seconds - (time.time() - start_time))
        if wait_for_file(result_path, remaining_seconds, process):
            return stop_process(process), False, command, ""
        if process.poll() is not None:
            return process.returncode, False, command, "Cascadeur closed before the job finished."
        window_titles = get_window_titles(process.pid)
        return stop_process(process), True, command, f"Open windows: {window_titles}"
    finally:
        if process.poll() is None:
            stop_process(process)


def run_cascadeur_job(
    executable_path,
    job_data,
    timeout_seconds=0,
    start_minimized=True,
    isolated=True,
    work_dir=None,
    keep_work_dir=False,
):
    """Runs one job in a fresh Cascadeur process and waits for it to finish.

    ``job_data["session_mode"]`` picks the run mode. Quick mode lets Cascadeur quit
    right after the script. Session mode keeps it open so deferred steps and background
    work (AutoPhysics, dialogs) can run, then stops it when the result file appears.

    Args:
        executable_path (str): Real Cascadeur executable path.
        job_data (dict): Job data, usually from build_job_data.
        timeout_seconds (int, optional): Seconds before the process is killed. Zero waits forever.
        start_minimized (bool, optional): Open the window minimized without focus.
        isolated (bool, optional): Launch through a temporary junction so the job never
            lands in an already open Cascadeur session. Session mode always isolates.
        work_dir (str, optional): Folder for job, result, and log files.
        keep_work_dir (bool, optional): Keep the work folder after the run.

    Returns:
        dict: Result with status, error, traceback, log_text, cascadeur_errors,
            return_code, elapsed_seconds, command, and work_dir.
    """
    if not executable_path or not os.path.isfile(executable_path):
        raise RuntimeError(f"Cascadeur executable does not exist: {executable_path}")
    session_mode = bool((job_data or {}).get("session_mode"))
    isolated = isolated or session_mode
    if not isolated and is_cascadeur_running(executable_path):
        raise RuntimeError(
            "Cascadeur is already running. Without isolation the job would run inside that session."
        )

    created_work_dir = not work_dir
    work_dir = work_dir or tempfile.mkdtemp(prefix="gt_cascadeur_job_")
    os.makedirs(work_dir, exist_ok=True)
    job_path = os.path.join(work_dir, "job.json")
    result_path = os.path.join(work_dir, "result.json")
    runner_log_path = os.path.join(work_dir, "runner.log")
    for stale_path in (result_path, runner_log_path):
        if os.path.isfile(stale_path):
            os.remove(stale_path)

    job_data = dict(job_data or {})
    job_data["result_path"] = result_path
    job_data["log_path"] = runner_log_path
    write_json_file(job_path, job_data)

    cleanup_stale_instance_links()
    junction_path = ""
    launch_path = executable_path
    if isolated:
        launch_path, junction_path = create_isolated_launch_path(executable_path)

    cascadeur_log_path = get_cascadeur_log_path()
    log_offset = get_file_size(cascadeur_log_path)
    start_time = time.time()
    try:
        if session_mode:
            return_code, timed_out, command, extra_error = launch_session_job(
                launch_path, job_path, result_path, work_dir, timeout_seconds, start_minimized
            )
        else:
            return_code, timed_out, command, extra_error = launch_quick_job(
                launch_path, job_path, work_dir, timeout_seconds, start_minimized
            )
    finally:
        remove_isolated_launch_path(junction_path)

    elapsed_seconds = round(time.time() - start_time, 2)
    result = read_json_file(result_path)
    if timed_out:
        result["status"] = STATUS_TIMEOUT
        result["error"] = f"Cascadeur did not finish within {timeout_seconds} seconds and was stopped."
        if extra_error:
            result["error"] = f"{result['error']} {extra_error}"
    elif not result:
        result = {
            "status": STATUS_FAILED,
            "error": extra_error or "Cascadeur exited without writing a result. The runner may not have started.",
        }
    cascadeur_log_text = read_new_log_text(cascadeur_log_path, log_offset)
    result.update(
        {
            "log_text": read_text_file(runner_log_path),
            "cascadeur_errors": extract_error_lines(cascadeur_log_text),
            "return_code": return_code,
            "elapsed_seconds": elapsed_seconds,
            "command": command,
            "work_dir": work_dir,
        }
    )
    if created_work_dir and not keep_work_dir:
        shutil.rmtree(work_dir, ignore_errors=True)
        result["work_dir"] = ""
    return result


# Scene archive editing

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


# Job execution inside Cascadeur

SCENE_EXTENSIONS = (".casc",)
FBX_EXTENSIONS = (".fbx",)
ACTIVE_SESSIONS = []


class JobFailure(Exception):
    """Raised by user scripts through fail() to stop a job with a clear message."""


class TeeWriter:
    """Writes text to a log file and an optional original stream."""

    def __init__(self, log_file, original_stream=None):
        """Initializes the writer.

        Args:
            log_file (file): Open log file.
            original_stream (file, optional): Stream that also receives the text.
        """
        self.log_file = log_file
        self.original_stream = original_stream

    def write(self, text):
        """Writes text to every target.

        Args:
            text (str): Text to write.

        Returns:
            int: Number of characters written.
        """
        self.log_file.write(text)
        self.log_file.flush()
        if self.original_stream:
            try:
                self.original_stream.write(text)
            except Exception:
                pass
        return len(text)

    def flush(self):
        """Flushes every target."""
        self.log_file.flush()
        if self.original_stream:
            try:
                self.original_stream.flush()
            except Exception:
                pass


def read_json(file_path):
    """Reads a JSON dictionary.

    Args:
        file_path (str): JSON file path.

    Returns:
        dict: Parsed data, or an empty dictionary when the path is empty or missing.
    """
    if not file_path or not os.path.isfile(file_path):
        return {}
    with open(file_path, "r", encoding="utf-8") as json_file:
        data = json.load(json_file)
    return data if isinstance(data, dict) else {}


def write_json(file_path, data):
    """Writes a JSON dictionary.

    Args:
        file_path (str): Target path.
        data (dict): JSON-compatible data.
    """
    if not file_path:
        return
    folder = os.path.dirname(file_path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    temporary_path = f"{file_path}.tmp"
    with open(temporary_path, "w", encoding="utf-8") as json_file:
        json.dump(data, json_file, indent=4, sort_keys=True)
    os.replace(temporary_path, file_path)


def get_extension(file_path):
    """Gets a lowercase file extension.

    Args:
        file_path (str): File path.

    Returns:
        str: Extension with a leading dot.
    """
    return os.path.splitext(file_path or "")[1].lower()


class JobRunner:
    """Holds the state of one job and the helpers exposed to the user script."""

    def __init__(self, job, result, log_function):
        """Initializes the runner.

        Args:
            job (dict): Job data.
            result (dict): Result dictionary updated in place.
            log_function (callable): Function that writes to the job log.
        """
        import csc

        self.csc = csc
        self.app = csc.app.get_application()
        self.job = job
        self.result = result
        self.log = log_function
        self.session_mode = bool(job.get("session_mode"))
        self.namespace = {}
        self.deferred_steps = []
        self.tool_source_path = ""
        self.temporary_paths = []

    def current_views(self):
        """Gets the current scene tab and its domain scene.

        Returns:
            tuple: csc.view.Scene and csc.domain.Scene (either may be None).
        """
        scene_view = self.app.get_scene_manager().current_scene()
        return scene_view, scene_view.domain_scene() if scene_view else None

    def refresh_namespace(self):
        """Points ``scene`` and ``scene_view`` in the script globals at the current tab."""
        scene_view, scene = self.current_views()
        self.namespace["scene_view"] = scene_view
        self.namespace["scene"] = scene

    def load_scene(self, scene_path):
        """Loads a .casc scene into the current tab.

        Args:
            scene_path (str): Scene file path.

        Returns:
            csc.domain.Scene: The loaded scene.
        """
        if not self.app.get_data_source_manager().load_scene(scene_path):
            raise RuntimeError(f"Cascadeur could not load scene: {scene_path}")
        self.tool_source_path = scene_path
        self.refresh_namespace()
        return self.namespace.get("scene")

    def open_input_file(self, input_path):
        """Opens a scene or imports an FBX file into the current scene tab.

        Args:
            input_path (str): File to open.

        Returns:
            str: Description of what was done.
        """
        extension = get_extension(input_path)
        if extension in SCENE_EXTENSIONS:
            self.load_scene(input_path)
            return "loaded scene"
        if extension in FBX_EXTENSIONS:
            scene_view, _scene = self.current_views()
            fbx_tool = self.app.get_tools_manager().get_tool("FbxSceneLoader")
            fbx_tool.import_fbx_scene(scene_view, input_path)
            self.refresh_namespace()
            return "imported fbx"
        raise RuntimeError(f"Unsupported Cascadeur input extension '{extension}': {input_path}")

    def update_scene_settings(self, entry_updates):
        """Changes JSON settings stored in the scene file and reloads the scene.

        The current scene is saved to a temporary file, the entries are patched, and
        the patched file is loaded. Use it before keying, because the reload replaces
        every scene object.

        Args:
            entry_updates (dict): Entry name (such as "tool/auto_physics.json") mapped to
                nested updates for that entry's ``Data`` section.

        Returns:
            csc.domain.Scene: The reloaded scene.
        """
        scene_view, _scene = self.current_views()
        file_handle, temporary_path = tempfile.mkstemp(prefix="gt_cascadeur_settings_", suffix=".casc")
        os.close(file_handle)
        self.temporary_paths.append(temporary_path)
        scene_view.save(temporary_path)
        if self.tool_source_path and os.path.isfile(self.tool_source_path):
            copy_missing_entries(self.tool_source_path, temporary_path)
        patch_result = update_scene_json_entries(temporary_path, entry_updates)
        for entry_name in patch_result["used_defaults"]:
            self.log(f"[runner] {entry_name} could not be read here, so unlisted settings use defaults.")
        self.log(f"[runner] updated scene settings: {json.dumps(entry_updates, sort_keys=True)}")
        return self.load_scene(temporary_path)

    def call_action(self, action_id):
        """Runs a Cascadeur menu action by id.

        Args:
            action_id (str): Action id, such as "AutoPhysicsTool.Switch Auto Physics".
        """
        self.app.get_action_manager().call_action(action_id)
        self.log(f"[runner] action: {action_id}")

    def defer(self, callback, seconds=0):
        """Queues a step that runs after the script, in session mode.

        Args:
            callback (callable): Function without arguments. Return a number to run it
                again after that many seconds.
            seconds (float, optional): Delay before the step runs.
        """
        if not self.session_mode:
            raise JobFailure("This script uses defer() and needs the task's Run Mode set to Session.")
        self.deferred_steps.append((callback, float(seconds or 0)))

    def iterate_visible_text_items(self):
        """Yields visible QML items that have a text label, in every Cascadeur window.

        Yields:
            tuple: Window (QQuickWindow), item (QQuickItem), and its text (str).
        """
        from PySide6 import QtGui, QtQuick

        for window in QtGui.QGuiApplication.topLevelWindows():
            if not window.isVisible() or not isinstance(window, QtQuick.QQuickWindow):
                continue
            pending_items = [window.contentItem()]
            while pending_items:
                item = pending_items.pop()
                if item is None:
                    continue
                text = item.property("text")
                if isinstance(text, str) and text and item.isVisible():
                    yield window, item, text
                pending_items.extend(item.childItems())

    def click_dialog_button(self, text):
        """Clicks a visible button with the given label in any Cascadeur window.

        Args:
            text (str): Button label, such as "All Frames".

        Returns:
            bool: True when a button was found and clicked.
        """
        from PySide6 import QtCore

        for window, item, item_text in self.iterate_visible_text_items():
            if item_text == text:
                clicked = QtCore.QMetaObject.invokeMethod(item, "clicked")
                self.log(f"[runner] clicked '{text}' in '{window.title()}': {clicked}")
                return bool(clicked)
        return False

    def get_dialog_buttons(self):
        """Lists the labels of visible clickable items, to debug dialog automation.

        Returns:
            list: Labels (str) of visible items that have a "clicked" signal.
        """
        labels = []
        for _window, item, text in self.iterate_visible_text_items():
            meta_object = item.metaObject()
            if meta_object.indexOfSignal("clicked()") >= 0 and text not in labels:
                labels.append(text)
        return labels

    def build_namespace(self):
        """Builds the globals dictionary for the user script.

        Returns:
            dict: Script globals.
        """

        def fail(message):
            """Stops the job and marks it failed.

            Args:
                message (str): Failure message.
            """
            raise JobFailure(str(message))

        self.namespace.update(
            {
                "__name__": "__main__",
                "__file__": self.job.get("script_path", ""),
                "csc": self.csc,
                "app": self.app,
                "input_path": self.job.get("input_path", ""),
                "output_path": self.job.get("output_path", ""),
                "context": read_json(self.job.get("context_path", "")),
                "environment_variables": dict(self.job.get("environment_variables") or {}),
                "job": self.job,
                "log": self.log,
                "fail": fail,
                "load_scene": self.load_scene,
                "update_scene_settings": self.update_scene_settings,
                "call_action": self.call_action,
                "defer": self.defer,
                "click_dialog_button": self.click_dialog_button,
                "get_dialog_buttons": self.get_dialog_buttons,
            }
        )
        self.refresh_namespace()
        return self.namespace

    def run_user_script(self, script_path):
        """Runs the user script with the runner globals.

        Args:
            script_path (str): Python script path.
        """
        with open(script_path, "r", encoding="utf-8") as script_file:
            script_text = script_file.read()
        script_dir = os.path.dirname(os.path.abspath(script_path))
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        exec(compile(script_text, script_path, "exec"), self.build_namespace())

    def run_start_steps(self):
        """Opens the input and runs the user script."""
        self.result["export_available"] = bool(self.app.is_export_available())
        self.result["pro_features_available"] = bool(self.app.is_pro_features_available())
        self.result["session_mode"] = self.session_mode

        input_path = self.job.get("input_path", "")
        if input_path and self.job.get("open_input_mode") != OPEN_INPUT_NONE:
            self.result["input_action"] = self.open_input_file(input_path)
            self.log(f"[runner] {self.result['input_action']}: {input_path}")

        script_path = self.job.get("script_path", "")
        if script_path:
            self.log(f"[runner] running script: {script_path}")
            self.run_user_script(script_path)

    def save_output(self):
        """Saves the scene to the output path when the script did not write it."""
        output_path = self.job.get("output_path", "")
        if output_path and self.job.get("save_output_scene", True) and not os.path.isfile(output_path):
            self.result["output_action"] = self.save_output_file(output_path)
            self.log(f"[runner] {self.result['output_action']}: {output_path}")
        self.result["output_exists"] = bool(output_path and os.path.isfile(output_path))

    def save_output_file(self, output_path):
        """Saves the current scene tab to the output path.

        ``.casc`` outputs save the scene and restore the tool settings entries that
        ``csc.view.Scene.save`` leaves out. ``.fbx`` outputs export the scene when the
        license allows export.

        Args:
            output_path (str): Target path.

        Returns:
            str: Description of what was done.
        """
        extension = get_extension(output_path)
        folder = os.path.dirname(output_path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        scene_view, _scene = self.current_views()
        if extension in SCENE_EXTENSIONS:
            scene_view.save(output_path)
            if self.tool_source_path and os.path.isfile(self.tool_source_path):
                copied_entries = copy_missing_entries(self.tool_source_path, output_path)
                if copied_entries:
                    self.log(f"[runner] restored scene entries: {', '.join(copied_entries)}")
            return "saved scene"
        if extension in FBX_EXTENSIONS:
            if not self.app.is_export_available():
                raise RuntimeError("FBX export is not available with the current Cascadeur license.")
            fbx_tool = self.app.get_tools_manager().get_tool("FbxSceneLoader")
            fbx_tool.export_fbx_scene(scene_view, output_path)
            return "exported fbx"
        raise RuntimeError(f"Unsupported Cascadeur output extension '{extension}': {output_path}")

    def cleanup(self):
        """Removes temporary scene files created by update_scene_settings."""
        for temporary_path in self.temporary_paths:
            try:
                os.remove(temporary_path)
            except OSError:
                pass


class JobSession:
    """Runs one job from start to finish and always writes a result file."""

    def __init__(self, job_path):
        """Initializes the session.

        Args:
            job_path (str): Job JSON path.
        """
        self.job_path = job_path or ""
        self.start_time = time.time()
        self.result = {"status": "failed", "error": "", "traceback": "", "job_path": self.job_path}
        self.job = {}
        self.log_file = None
        self.writer = None
        self.runner = None
        self.finished = False

    def log(self, *values):
        """Writes values to the job log.

        Args:
            *values: Values joined with spaces.
        """
        if self.writer:
            self.writer.write(" ".join(str(value) for value in values) + "\n")

    @contextlib.contextmanager
    def capture_output(self):
        """Sends print output and errors to the job log while a step runs.

        Yields:
            None
        """
        with contextlib.redirect_stdout(self.writer), contextlib.redirect_stderr(self.writer):
            yield

    def record_error(self, error):
        """Stores an exception in the result.

        Args:
            error (Exception): Raised exception.
        """
        if isinstance(error, JobFailure):
            self.result["error"] = str(error)
            self.log(f"[runner] failed: {error}")
            return
        self.result["error"] = f"{type(error).__name__}: {error}"
        self.result["traceback"] = traceback.format_exc()
        self.log(self.result["traceback"])

    def start(self):
        """Runs the start steps and either finishes or schedules deferred steps.

        Returns:
            dict: Result data (final in quick mode, partial while steps are pending).
        """
        try:
            self.job = read_json(self.job_path)
        except Exception:
            self.result["error"] = f"Unable to read job file: {self.job_path}"
            self.result["traceback"] = traceback.format_exc()
            return self.result

        log_path = self.job.get("log_path", "")
        self.log_file = open(log_path, "a", encoding="utf-8") if log_path else open(os.devnull, "w")
        self.writer = TeeWriter(self.log_file, sys.__stdout__)
        try:
            with self.capture_output():
                self.result["pid"] = os.getpid()
                self.runner = JobRunner(self.job, self.result, self.log)
                self.runner.run_start_steps()
        except Exception as error:
            with self.capture_output():
                self.record_error(error)
            self.finish(succeeded=False)
            return self.result

        if self.runner.deferred_steps:
            self.log(f"[runner] {len(self.runner.deferred_steps)} deferred step(s) queued")
            self.schedule_next_step()
        else:
            self.finish(succeeded=True)
        return self.result

    def schedule_next_step(self, delay_seconds=None):
        """Schedules the next deferred step on a Qt timer.

        Args:
            delay_seconds (float, optional): Delay override, used when a step polls.
        """
        from PySide6 import QtCore

        if not self.runner.deferred_steps:
            self.finish(succeeded=True)
            return
        callback, step_delay = self.runner.deferred_steps[0]
        delay = step_delay if delay_seconds is None else delay_seconds
        QtCore.QTimer.singleShot(int(max(0.0, delay) * 1000), self.run_next_step)

    def run_next_step(self):
        """Runs the first deferred step, then schedules the following one."""
        if self.finished or not self.runner.deferred_steps:
            return
        callback, _step_delay = self.runner.deferred_steps[0]
        try:
            with self.capture_output():
                retry_seconds = callback()
        except Exception as error:
            with self.capture_output():
                self.record_error(error)
            self.finish(succeeded=False)
            return
        if isinstance(retry_seconds, (int, float)) and not isinstance(retry_seconds, bool) and retry_seconds > 0:
            self.schedule_next_step(delay_seconds=retry_seconds)
            return
        self.runner.deferred_steps.pop(0)
        self.schedule_next_step()

    def finish(self, succeeded):
        """Saves the output on success and writes the result file once.

        Args:
            succeeded (bool): Whether every step succeeded so far.
        """
        if self.finished:
            return
        self.finished = True
        try:
            if succeeded and self.runner:
                with self.capture_output():
                    self.runner.save_output()
                self.result["status"] = "succeeded"
        except Exception as error:
            with self.capture_output():
                self.record_error(error)
        finally:
            if self.runner:
                self.runner.cleanup()
            self.result["elapsed_seconds"] = round(time.time() - self.start_time, 2)
            try:
                write_json(self.job.get("result_path", ""), self.result)
            finally:
                if self.log_file:
                    self.log_file.close()
                    self.log_file = None


def run_job(job_path):
    """Runs one job. Never raises.

    In quick mode the result file is written before this returns. In session mode
    deferred steps keep running on Qt timers and write the result file at the end.

    Args:
        job_path (str): Job JSON path.

    Returns:
        dict: Result data.
    """
    session = JobSession(job_path)
    ACTIVE_SESSIONS.append(session)
    return session.start()


if __name__ == "__main__":
    run_job(globals().get(JOB_PATH_GLOBAL_NAME, ""))
