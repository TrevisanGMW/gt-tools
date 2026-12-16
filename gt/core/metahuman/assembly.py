"""
MetaHuman Assembly - Runs the assembly worker in a separate mayapy process.

A separate process keeps the user's scene untouched (Epic's assembler always starts a new scene) and keeps the
Maya interface responsive while the character is assembled (about a minute).

Pure Python: importable outside Maya.
"""

from gt.core.metahuman import assembly_worker
import subprocess
import threading
import tempfile
import logging
import queue
import json
import sys
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def get_gt_root():
    """Gets the folder that contains the "gt" package.

    Returns:
        str: Folder path.
    """
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def find_mayapy(maya_version=None):
    """Finds the mayapy executable for a Maya version.

    Inside Maya the running installation is used. Outside Maya, the installed version is searched.

    Args:
        maya_version (str, optional): Preferred Maya version. e.g. "2025".

    Returns:
        str or None: mayapy path, or None when not found.
    """
    executable_dir = os.path.dirname(sys.executable)
    for file_name in ("mayapy.exe", "mayapy"):
        candidate = os.path.join(executable_dir, file_name)
        if os.path.isfile(candidate):
            return candidate
    try:
        import gt.utils.system as utils_system

        return utils_system.get_maya_executable(get_maya_python=True, preferred_version=maya_version)
    except Exception as error:
        logger.debug(f"Unable to find mayapy: {error}")
        return None


def build_request(head_dna, body_dna, maps_dir, parts, package_dir="", maya_version="", masks_dir="",
                  skeleton_file="", keep_lods=False, import_textures=False, remove_side_files=True,
                  standard_wrinkle_maps=False):
    """Builds an assembly request.

    Args:
        head_dna (str): Head DNA to assemble (inside the character package).
        body_dna (str): Body DNA (inside the character package; Epic's assembler always needs both).
        maps_dir (str): Maps folder (required by Epic's assembler, even without textures).
        parts (dict): Part name ("face" or "body") to the scene file it is saved to.
        package_dir (str, optional): MetaHuman for Maya package root.
        maya_version (str, optional): Maya version used to pick the package environment.
        masks_dir (str, optional): Masks folder.
        skeleton_file (str, optional): JSON file that receives the main joint world positions.
        keep_lods (bool, optional): Keep LOD1 and lower meshes.
        import_textures (bool, optional): Import Epic's shaders and textures.
        remove_side_files (bool, optional): Delete the scene and workspace files Epic writes next to the DNA.
        standard_wrinkle_maps (bool, optional): Also rebuild the shaders (with wrinkle and animated color maps)
                                                with standard Maya nodes. Needs import_textures.

    Returns:
        dict: Request.
    """
    return {
        "gt_root": get_gt_root(),
        "package_dir": package_dir or "",
        "maya_version": maya_version or "",
        "head_dna": head_dna,
        "body_dna": body_dna,
        "maps_dir": maps_dir,
        "masks_dir": masks_dir or "",
        "parts": dict(parts),
        "skeleton_file": skeleton_file or "",
        "keep_lods": bool(keep_lods),
        "import_textures": bool(import_textures),
        "remove_side_files": bool(remove_side_files),
        "standard_wrinkle_maps": bool(import_textures and standard_wrinkle_maps),
    }


def parse_output_line(line):
    """Classifies one worker output line.

    Args:
        line (str): Output line.

    Returns:
        tuple: (kind, value). kind is "step", "result" or "log". value is a message or the result dict.
    """
    stripped_line = line.rstrip("\r\n")
    if stripped_line.startswith(assembly_worker.STEP_PREFIX):
        return "step", stripped_line[len(assembly_worker.STEP_PREFIX):]
    if stripped_line.startswith(assembly_worker.RESULT_PREFIX):
        try:
            return "result", json.loads(stripped_line[len(assembly_worker.RESULT_PREFIX):])
        except ValueError:
            return "result", {"success": False, "error": "Unreadable worker result."}
    return "log", stripped_line


class AssemblyProcess:
    """Runs one assembly in a background mayapy process. Poll it from a UI timer."""

    def __init__(self, request, mayapy_path=None):
        """Initializes the process wrapper (does not start it).

        Args:
            request (dict): Request (see build_request).
            mayapy_path (str, optional): mayapy executable. Found automatically when not provided.
        """
        self.request = request
        self.mayapy_path = mayapy_path or find_mayapy(request.get("maya_version"))
        self.process = None
        self.result = None
        self.log_lines = []
        self.request_path = ""
        self._line_queue = queue.Queue()
        self._reader_thread = None

    def start(self):
        """Starts the worker process.

        Raises:
            RuntimeError: When mayapy can't be found.
        """
        if not self.mayapy_path or not os.path.isfile(self.mayapy_path):
            raise RuntimeError("mayapy was not found. It is needed to assemble the character in the background.")
        request_file = tempfile.NamedTemporaryFile("w", suffix=".json", prefix="gt_mh_assembly_", delete=False)
        with request_file:
            json.dump(self.request, request_file)
        self.request_path = request_file.name
        environment = dict(os.environ)
        environment["PYTHONIOENCODING"] = "utf-8"
        environment.pop("PYTHONHOME", None)
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.process = subprocess.Popen(
            [self.mayapy_path, "-I", assembly_worker.__file__, self.request_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=environment,
            encoding="utf-8",
            errors="replace",
            creationflags=creation_flags,
        )
        self._reader_thread = threading.Thread(target=self._read_output, daemon=True)
        self._reader_thread.start()

    def _read_output(self):
        """Reads worker output on a background thread (pure text, no Maya calls)."""
        for line in self.process.stdout:
            self._line_queue.put(line)
        self._line_queue.put(None)

    def poll(self):
        """Collects new output.

        Returns:
            tuple: (list, bool) New (kind, value) entries and whether the process finished.
        """
        entries = []
        finished = False
        while True:
            try:
                line = self._line_queue.get_nowait()
            except queue.Empty:
                break
            if line is None:
                finished = True
                break
            kind, value = parse_output_line(line)
            if kind == "result":
                self.result = value
            elif kind == "log":
                self.log_lines.append(value)
            entries.append((kind, value))
        if finished:
            self.process.wait()
            self._remove_request_file()
            if self.result is None:
                tail = "\n".join(self.log_lines[-15:])
                self.result = {"success": False, "error": f"The worker stopped without a result.\n{tail}"}
        return entries, finished

    def is_running(self):
        """Checks if the worker is still running.

        Returns:
            bool: True while running.
        """
        return self.process is not None and self.result is None

    def cancel(self):
        """Stops the worker process."""
        if self.process and self.process.poll() is None:
            self.process.kill()
        self._remove_request_file()

    def _remove_request_file(self):
        """Deletes the temporary request file."""
        if self.request_path and os.path.isfile(self.request_path):
            try:
                os.remove(self.request_path)
            except OSError:
                pass

    def wait(self, step_callback=None):
        """Blocks until the worker finishes (used by scripts and tests).

        Args:
            step_callback (callable, optional): Called with each step message.

        Returns:
            dict: Worker result.
        """
        if self.process is None:
            self.start()
        while True:
            entries, finished = self.poll()
            for kind, value in entries:
                if kind == "step" and step_callback:
                    step_callback(value)
            if finished:
                return self.result
            self._reader_thread.join(0.2)
