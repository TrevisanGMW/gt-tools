"""Per-user Windows registration for the standalone Batch Processor editor."""

import ctypes
import os
import sys

if sys.platform == "win32":
    import winreg

APP_NAME = "Batch Processor"
PROG_ID = "GTTools.BatchProcessor.Project"
PROJECT_KEY = rf"Software\Classes\{PROG_ID}"
CAPABILITIES = r"Software\GTTools\BatchProcessor\Capabilities"
REGISTERED = r"Software\RegisteredApplications"
OPEN_WITH = r"Software\Classes\.batch\OpenWithProgids"
DIRECTORY = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(DIRECTORY, "standalone_main.py")
ICON = os.path.join(DIRECTORY, "batch_project_file.ico")


def discover_interpreters():
    """Find installed Maya versions including nonstandard registered locations.

    Returns:
        dict: Version strings mapped to mayapy paths, newest first.
    """
    from gt.utils.system import get_available_maya_install_dirs

    installs = get_available_maya_install_dirs()
    root = r"SOFTWARE\Autodesk\Maya"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root) as key:
            for index in range(winreg.QueryInfoKey(key)[0]):
                version = winreg.EnumKey(key, index)
                if not version.isdigit():
                    continue
                try:
                    with winreg.OpenKey(key, rf"{version}\Setup\InstallPath") as location:
                        folder = winreg.QueryValueEx(location, "MAYA_INSTALL_LOCATION")[0]
                    if folder and os.path.isfile(os.path.join(folder, "bin", "mayapy.exe")):
                        installs[version] = folder
                except OSError:
                    continue
    except OSError:
        pass

    paths = {}
    for version in sorted(installs, key=int, reverse=True):
        path = os.path.join(installs[version], "bin", "mayapy.exe")
        if os.path.isabs(path) and os.path.isfile(path):
            paths[version] = os.path.normpath(path)
    return paths


def _windowless_python():
    """Find a registered Python 3 GUI interpreter for the short-lived launcher.

    Returns:
        str: Absolute pythonw path, or empty if only Maya Python is available.
    """
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"Software\Python\PythonCore") as root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    tag = winreg.EnumKey(root, index)
                    if not tag.startswith("3."):
                        continue
                    try:
                        with winreg.OpenKey(root, rf"{tag}\InstallPath") as install:
                            path = winreg.QueryValueEx(install, "WindowedExecutablePath")[0]
                    except OSError:
                        continue
                    if not isinstance(path, str) or os.path.basename(path).lower() != "pythonw.exe":
                        continue
                    if os.path.isabs(path) and os.path.isfile(path):
                        return path
        except OSError:
            continue
    return ""


def _values(interpreter, version):
    """Describe all owned registry values in installation order.

    Args:
        interpreter (str): Resolved mayapy path.
        version (str): Pinned version or empty for latest.

    Returns:
        dict: Registry key and value name pairs mapped to strings.
    """
    icon = f'"{ICON}",0'
    launcher = _windowless_python()
    executable = f'"{launcher}" -I -S' if launcher else f'"{interpreter}"'
    command = f'{executable} "{SCRIPT}" --launch-with "{interpreter}" --project-file "%1"'
    return {
        (PROJECT_KEY, ""): "Batch Processor Project",
        (PROJECT_KEY, "MayaVersion"): version,
        (rf"{PROJECT_KEY}\DefaultIcon", ""): icon,
        (rf"{PROJECT_KEY}\Application", "ApplicationName"): APP_NAME,
        (rf"{PROJECT_KEY}\Application", "ApplicationIcon"): icon,
        (rf"{PROJECT_KEY}\shell\open\command", ""): command,
        (CAPABILITIES, "ApplicationName"): APP_NAME,
        (CAPABILITIES, "ApplicationIcon"): icon,
        (CAPABILITIES, "ApplicationDescription"): "Open .batch projects in the standalone editor.",
        (rf"{CAPABILITIES}\FileAssociations", ".batch"): PROG_ID,
        (OPEN_WITH, PROG_ID): "",
        (REGISTERED, APP_NAME): CAPABILITIES,
    }


def _read(path, name):
    """Read a current-user registration value.

    Args:
        path (str): Relative registry path.
        name (str): Value name.

    Returns:
        str or None: Stored value or None if absent.
    """
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None


def registration_status(interpreters):
    """Check for missing or outdated files, paths and application settings.

    Args:
        interpreters (dict): Available interpreters in descending version order.

    Returns:
        tuple: Registration status and saved version selection.
    """
    version = _read(PROJECT_KEY, "MayaVersion") or ""
    interpreter = interpreters.get(version) if version else next(iter(interpreters.values()), None)
    expected = _values(interpreter, version)
    current = {pair: _read(*pair) for pair in expected}
    if current[REGISTERED, APP_NAME] != CAPABILITIES:
        current[REGISTERED, APP_NAME] = None
    if all(value is None for value in current.values()):
        return "Not registered", ""
    if not interpreter or current != expected or not all(map(os.path.isfile, (SCRIPT, ICON))):
        return "Repair needed", version
    return "Registered", version


def register(interpreter, version):
    """Register the project editor without changing Windows UserChoice.

    Args:
        interpreter (str): Selected mayapy executable.
        version (str): Pinned Maya version or empty for latest.
    """
    for path in (interpreter, SCRIPT, ICON):
        if not path or not os.path.isabs(path) or not os.path.isfile(path):
            raise ValueError(f"Missing required file: {path}")
    if _read(REGISTERED, APP_NAME) not in (None, CAPABILITIES):
        raise ValueError("Another application is registered as Batch Processor.")
    for (path, name), value in _values(interpreter, version).items():
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
    _notify_shell()


def unregister():
    """Remove only our values and empty application keys, preserving other handlers."""
    values = _values("", "")
    for path, name in reversed(values):
        if path == REGISTERED and _read(path, name) != CAPABILITIES:
            continue
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            continue

    keys = {path for path, name in values if path not in (REGISTERED, OPEN_WITH)}
    keys.update((rf"{PROJECT_KEY}\shell\open", rf"{PROJECT_KEY}\shell"))
    for path in sorted(keys, key=len, reverse=True):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                if winreg.QueryInfoKey(key)[:2] != (0, 0):
                    continue
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            continue
    _notify_shell()


def _notify_shell():
    """Request a Windows Shell association refresh."""
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)


def default_application():
    """Query the effective friendly application name from the Windows Shell.

    Returns:
        str: Application name or fallback if Windows cannot resolve it.
    """
    buffer = ctypes.create_unicode_buffer(1024)
    length = ctypes.c_uint(len(buffer))
    # ASSOCSTR_FRIENDLYAPPNAME
    result = ctypes.windll.shlwapi.AssocQueryStringW(0, 4, ".batch", None, buffer, ctypes.byref(length))
    return buffer.value if result == 0 and buffer.value else "Unknown or unset"


def open_default_apps():
    """Open Windows Settings at the registered app when available."""
    uri = "ms-settings:defaultapps"
    if _read(REGISTERED, APP_NAME) == CAPABILITIES:
        uri += "?registeredAppUser=Batch%20Processor"
    os.startfile(uri)
