"""
MetaHuman Session Environment - Loads the MetaHuman for Maya package into the running Maya session.

How the package is made available:
    - gt-tools: apply_package_to_session() adds the package folders to sys.path, PATH and MAYA_PLUG_IN_PATH for
      the running session only, when a MetaHuman tool or rig module needs them. Nothing is written to disk.
    - Animators: only the RigLogic plug-in is needed to open MetaHuman rigs. set_plugin_autoload() turns on its
      "Auto load" option in Maya's Plug-in Manager.

Maya imports are lazy so this module stays importable outside Maya.
"""

from gt.core.metahuman import metahuman_constants as constants
from gt.core.metahuman import package_env
import importlib
import logging
import sys
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

PREFS_NAME = "metahuman_prefs"
PREFS_KEY_PACKAGE_DIR = "package_dir"
_DLL_DIRECTORY_HANDLES = []  # Kept alive: closing a handle removes the folder from the DLL search path.


# ------------------------------------------------------------------ preferences
def _get_prefs():
    """Gets the shared MetaHuman preferences.

    Returns:
        Prefs or None: Preferences object, or None when unavailable.
    """
    try:
        import gt.core.prefs as core_prefs

        return core_prefs.Prefs(PREFS_NAME)
    except Exception as error:
        logger.debug(f"Unable to load MetaHuman preferences: {error}")
        return None


def get_saved_package_dir():
    """Gets the package folder to use: the local cache copy, or the folder saved by the user.

    The newest copy in the local cache wins over a saved folder outside of it (for example the download folder)
    unless the saved folder holds a newer version.

    Returns:
        str: Package folder, or an empty string.
    """
    prefs = _get_prefs()
    saved_dir = prefs.get_string(PREFS_KEY_PACKAGE_DIR, "") if prefs is not None else ""
    saved_exists = bool(saved_dir) and os.path.isdir(saved_dir)
    try:
        from gt.core.metahuman import package_install

        if saved_exists and package_install.get_managed_folder(saved_dir):
            return saved_dir
        managed_packages = package_install.find_managed_packages()
    except Exception as error:
        logger.debug(f"Unable to look for managed packages: {error}")
        return saved_dir if saved_exists else ""
    if not managed_packages:
        return saved_dir if saved_exists else ""
    managed_version, managed_root = managed_packages[0]
    if saved_exists:
        saved_root = package_env.find_package_root(saved_dir)
        saved_version = package_env.read_package_info(saved_root).get("Version", "") if saved_root else ""
        if saved_root and package_install.get_version_key(saved_version) > package_install.get_version_key(
                managed_version):
            return saved_dir
    return managed_root


def set_saved_package_dir(package_dir):
    """Saves the package folder so every tool and rig module can find it.

    Args:
        package_dir (str): Package root folder.

    Returns:
        bool: True when saved.
    """
    prefs = _get_prefs()
    if prefs is None:
        return False
    prefs.set_string(PREFS_KEY_PACKAGE_DIR, package_dir or "")
    return prefs.save()


# ------------------------------------------------------------------ versions
def get_maya_version():
    """Gets the running Maya major version.

    Returns:
        str: Version such as "2025", or an empty string outside Maya.
    """
    try:
        import maya.cmds as cmds

        return str(cmds.about(majorVersion=True))
    except Exception:
        return ""


def get_python_version():
    """Gets the running Python major.minor version.

    Returns:
        str: Version such as "3.11".
    """
    return f"{sys.version_info.major}.{sys.version_info.minor}"


# ------------------------------------------------------------------ session
def _prepend_env_value(variable_name, paths):
    """Prepends paths to an environment variable without duplicating them.

    Args:
        variable_name (str): Environment variable name.
        paths (list): Paths to prepend.
    """
    current_values = [value for value in os.environ.get(variable_name, "").split(os.pathsep) if value]
    normalized_current = {os.path.normcase(os.path.normpath(value)) for value in current_values}
    new_values = [path for path in paths if os.path.normcase(os.path.normpath(path)) not in normalized_current]
    if new_values:
        os.environ[variable_name] = os.pathsep.join(new_values + current_values)


def apply_package_to_session(package_dir, maya_version=None):
    """Makes the package available to the running session (no files are written).

    Args:
        package_dir (str): Package root folder (or any path inside it).
        maya_version (str, optional): Maya version. Uses the running Maya when not provided.

    Returns:
        bool: True when the package environment was applied.
    """
    package_root = package_env.find_package_root(package_dir)
    maya_version = maya_version or get_maya_version()
    if not package_root or not maya_version:
        return False
    env_paths = package_env.read_env_paths(package_root, maya_version)
    if not env_paths:
        return False
    for variable_name, paths in env_paths.items():
        existing_paths = [path for path in paths if os.path.exists(path)]
        if variable_name in package_env.PATH_LIKE_KEYS:
            _prepend_env_value(variable_name, existing_paths)
        elif existing_paths:
            os.environ[variable_name] = existing_paths[0]
        if variable_name == constants.ENV_KEY_PYTHONPATH:
            for path in reversed(existing_paths):
                if path not in sys.path:
                    sys.path.insert(0, path)
        if variable_name == constants.ENV_KEY_PATH and hasattr(os, "add_dll_directory"):
            for path in existing_paths:
                try:
                    _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(path))
                except OSError as error:
                    logger.debug(f'Unable to add DLL directory "{path}": {error}')
    importlib.invalidate_caches()
    return True


def is_plugin_loaded(plugin_name):
    """Checks if a Maya plug-in is loaded.

    Args:
        plugin_name (str): Plug-in name. e.g. "embeddedRL4".

    Returns:
        bool: True when loaded. False outside Maya.
    """
    try:
        import maya.cmds as cmds

        return bool(cmds.pluginInfo(plugin_name, query=True, loaded=True))
    except Exception:
        return False


def get_plugin_autoload(plugin_name):
    """Checks if a loaded Maya plug-in is set to auto load (Plug-in Manager).

    Args:
        plugin_name (str): Plug-in name.

    Returns:
        bool: True when it auto loads.
    """
    if not is_plugin_loaded(plugin_name):
        return False
    import maya.cmds as cmds

    return bool(cmds.pluginInfo(plugin_name, query=True, autoload=True))


def get_plugin_path(plugin_name):
    """Gets the file path of a loaded Maya plug-in.

    Args:
        plugin_name (str): Plug-in name.

    Returns:
        str: Plug-in path, or an empty string when it's not loaded.
    """
    if not is_plugin_loaded(plugin_name):
        return ""
    import maya.cmds as cmds

    return str(cmds.pluginInfo(plugin_name, query=True, path=True) or "")


def set_plugin_autoload(plugin_name, enabled):
    """Sets a Maya plug-in to auto load (or not) when Maya starts, like the Plug-in Manager's "Auto load" box.

    The plug-in is loaded first, so Maya stores the full path of the copy in use (for example the one in the local
    package folder).

    Args:
        plugin_name (str): Plug-in name.
        enabled (bool): Auto load state.

    Returns:
        str: Plug-in path.

    Raises:
        RuntimeError: When the plug-in can't be loaded.
    """
    import maya.cmds as cmds

    loaded, _, plugin_path = load_plugin(plugin_name)
    if not loaded:
        raise RuntimeError(f'The "{plugin_name}" plug-in is not loaded. Click "Check" first.')
    cmds.pluginInfo(plugin_path, edit=True, autoload=bool(enabled))
    cmds.pluginInfo(savePluginPrefs=True)
    return plugin_path


# ------------------------------------------------------------------ runtime checks
def is_module_importable(module_name):
    """Checks if a Python module can be imported (imports it).

    Args:
        module_name (str): Module name.

    Returns:
        tuple: (bool, str) Import success and error text.
    """
    try:
        importlib.import_module(module_name)
        return True, ""
    except Exception as error:
        return False, str(error)


def load_plugin(plugin_name):
    """Loads a Maya plugin quietly.

    Args:
        plugin_name (str): Plugin name. e.g. "embeddedRL4".

    Returns:
        tuple: (bool, str, str) Loaded state, plugin version and plugin path.
    """
    import maya.cmds as cmds

    try:
        if not cmds.pluginInfo(plugin_name, query=True, loaded=True):
            cmds.loadPlugin(plugin_name, quiet=True)
    except Exception as error:
        logger.debug(f'Unable to load plugin "{plugin_name}": {error}')
    try:
        if cmds.pluginInfo(plugin_name, query=True, loaded=True):
            version = cmds.pluginInfo(plugin_name, query=True, version=True) or ""
            path = cmds.pluginInfo(plugin_name, query=True, path=True) or ""
            return True, version, path
    except Exception as error:
        logger.debug(f'Unable to query plugin "{plugin_name}": {error}')
    return False, "", ""


def get_runtime_checks(package_root=None):
    """Loads the required plugins and Python modules and reports the result.

    Args:
        package_root (str, optional): Package root. Used to compare versions and locations.

    Returns:
        list: Check results (see package_env.make_check).
    """
    checks = []
    package_info = package_env.read_package_info(package_root) if package_root else {}
    for plugin_name, package_name in constants.REQUIRED_PLUGINS.items():
        loaded, version, path = load_plugin(plugin_name)
        if not loaded:
            checks.append(
                package_env.make_check(
                    f"plugin_{plugin_name}",
                    f"{plugin_name} plugin",
                    constants.STATUS_ERROR,
                    "Could not be loaded. It evaluates the MetaHuman face and body rigs (RigLogic). "
                    "Set up the MetaHuman for Maya package to fix this.",
                )
            )
            continue
        expected_version = package_env.get_package_version(package_info, package_name)
        status = constants.STATUS_OK
        detail = f"Loaded version {version} from: {path}"
        if expected_version and version and version != expected_version:
            status = constants.STATUS_WARNING
            detail += (
                f"\nThe package ships version {expected_version}. Another copy was loaded first (often a manual "
                f"copy in the user plug-ins folder). Remove the other copy if the rig misbehaves."
            )
        checks.append(package_env.make_check(f"plugin_{plugin_name}", f"{plugin_name} plugin", status, detail))
    for module_name in constants.REQUIRED_PYTHON_MODULES:
        importable, error_text = is_module_importable(module_name)
        status = constants.STATUS_OK if importable else constants.STATUS_ERROR
        detail = "Imported." if importable else f"Import failed: {error_text}"
        checks.append(package_env.make_check(f"python_{module_name}", f"{module_name} Python module", status, detail))
    return checks


def get_dependency_report(package_dir=None, apply_package=True):
    """Builds the complete dependency report: package files, then runtime loading.

    Args:
        package_dir (str, optional): Package folder. Uses the saved folder when not provided.
        apply_package (bool, optional): If True, the package is applied to the session before runtime checks.

    Returns:
        list: Check results (see package_env.make_check).
    """
    package_dir = package_dir or get_saved_package_dir()
    maya_version = get_maya_version()
    checks = []
    package_root = package_env.find_package_root(package_dir) if package_dir else None
    if package_dir:
        checks.extend(package_env.check_package(package_dir, maya_version, get_python_version()))
        if apply_package and package_root and not package_env.has_errors(checks):
            apply_package_to_session(package_root, maya_version)
    else:
        checks.append(
            package_env.make_check(
                "package",
                "MetaHuman for Maya package",
                constants.STATUS_INFO,
                "No package folder set. Checking if Maya already has the plugins (for example, installed as a module).",
            )
        )
    if maya_version:
        checks.extend(get_runtime_checks(package_root))
    return checks


def ensure_ready(package_dir=None):
    """Makes sure the MetaHuman workflow can run: applies the package and loads its plugins and modules.

    Args:
        package_dir (str, optional): Package folder. Uses the saved folder when not provided.

    Returns:
        tuple: (bool, list) Ready state and the check results that explain it.
    """
    checks = get_dependency_report(package_dir=package_dir, apply_package=True)
    runtime_checks = [check for check in checks if check["key"].startswith(("plugin_", "python_"))]
    ready = bool(runtime_checks) and not package_env.has_errors(runtime_checks)
    return ready, checks


def get_blocker_messages(checks):
    """Gets short messages for the checks that block the MetaHuman workflow.

    Args:
        checks (list): Check results.

    Returns:
        list: Messages for checks with error status.
    """
    return [f'{check["label"]}: {check["detail"]}' for check in checks if check["status"] == constants.STATUS_ERROR]
