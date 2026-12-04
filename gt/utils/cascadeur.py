"""Cascadeur launch and job helpers.

Cascadeur has no headless mode, but a fresh instance started with
``--run-python-code "<code>"`` runs the code and then quits on its own. This
module uses that to run one job per process:

1. Write a job JSON file (script path, input/output paths, options).
2. Launch Cascadeur minimized with a one-line bootstrap that runs
   ``cascadeur_runner.py`` inside Cascadeur.
3. Wait for the process to exit and read the result JSON the runner wrote.

That is Quick mode. Background work such as AutoPhysics never runs in it, and
pumping Qt events from the bootstrap crashes Cascadeur. Session mode handles that:
it starts a plain instance, waits until it accepts forwarded code (log marker plus
a process-id ping), forwards the same bootstrap, and lets the runner continue on Qt
timers inside Cascadeur's own event loop. The host stops the instance once the
result JSON appears.

Cascadeur is single-instance: a second launch forwards its arguments to the
running instance and exits. The instance key comes from the executable path, so
jobs launch through a temporary directory junction that points at the install
folder. That keeps batch jobs out of the user's interactive session and lets
several jobs run side by side.

Importing this module requires only the standard library.
"""

import glob
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

logger = logging.getLogger(__name__)

RUNNER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cascadeur_runner.py")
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
        runner_path (str): Path to cascadeur_runner.py.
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
    """Builds the job dictionary read by cascadeur_runner.py.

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
