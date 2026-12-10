"""Runs one batch job inside Cascadeur.

Cascadeur runs this file through ``runpy`` from the ``--run-python-code``
bootstrap built by ``gt.utils.cascadeur``. The bootstrap injects the job JSON
path as ``GT_CASCADEUR_JOB_PATH``. This file must stay self-contained: it uses the
standard library, Cascadeur's ``csc`` module, PySide6 (bundled with Cascadeur),
and ``cascadeur_scene_file.py`` loaded by file path. It never imports ``gt``.

Steps:
1. Read the job JSON.
2. Open the input file (``.casc`` scenes load, ``.fbx`` files import).
3. Run the user script with Cascadeur objects, job values, and helpers in scope.
4. Run deferred steps (session mode only), one at a time on Qt timers.
5. Save the scene to the output path when the script did not write it.
6. Write a result JSON.

Run modes:
    Quick: Cascadeur quits as soon as this file returns. Deferred steps are not
        allowed because background work (AutoPhysics, dialogs) never gets to run.
    Session: Cascadeur keeps running. Deferred steps run on Qt timers inside
        Cascadeur's own event loop, and the host stops Cascadeur after the result
        file appears.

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
import importlib.util
import json
import os
import sys
import tempfile
import time
import traceback

JOB_PATH_GLOBAL_NAME = "GT_CASCADEUR_JOB_PATH"
OPEN_INPUT_NONE = "None"
SCENE_EXTENSIONS = (".casc",)
FBX_EXTENSIONS = (".fbx",)
SCENE_FILE_MODULE_NAME = "gt_cascadeur_scene_file"
SCENE_FILE_MODULE_FILE = "cascadeur_scene_file.py"
# Keeps session-mode jobs alive while their Qt timers are pending.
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


def load_scene_file_module():
    """Loads cascadeur_scene_file.py from this file's folder under a private name.

    Loading by path avoids putting gt/utils on sys.path, where gt/utils/numpy.py
    would shadow the real numpy inside Cascadeur.

    Returns:
        module: The scene file module.
    """
    if SCENE_FILE_MODULE_NAME in sys.modules:
        return sys.modules[SCENE_FILE_MODULE_NAME]
    module_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), SCENE_FILE_MODULE_FILE)
    spec = importlib.util.spec_from_file_location(SCENE_FILE_MODULE_NAME, module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules[SCENE_FILE_MODULE_NAME] = module
    return module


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
        scene_file = load_scene_file_module()
        scene_view, _scene = self.current_views()
        file_handle, temporary_path = tempfile.mkstemp(prefix="gt_cascadeur_settings_", suffix=".casc")
        os.close(file_handle)
        self.temporary_paths.append(temporary_path)
        scene_view.save(temporary_path)
        if self.tool_source_path and os.path.isfile(self.tool_source_path):
            scene_file.copy_missing_entries(self.tool_source_path, temporary_path)
        patch_result = scene_file.update_scene_json_entries(temporary_path, entry_updates)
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
                copied_entries = load_scene_file_module().copy_missing_entries(self.tool_source_path, output_path)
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
