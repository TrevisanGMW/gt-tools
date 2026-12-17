"""
MetaHuman Package Install - Keeps a managed copy of "MetaHuman for Maya" inside the gt-tools folder.

Why a managed copy:
    The downloaded package often sits in Downloads or on the Desktop. Maya warns about plug-ins loaded from such
    locations, and the folder may be moved or deleted later. Copying (or extracting the zip) into
    "<maya preferences>/gt-tools/external/MetaHumanForMaya_<version>" gives every Maya version one stable place to
    load from. gt-tools updates only replace the "gt" folder, so the "external" folder is kept.

Safety:
    - The source folder or zip is only read.
    - Files are written to a "<destination>.<id>.partial" folder first and renamed when complete, so an interrupted copy
      never looks like a valid package.
    - An existing copy of the same version is kept (skip-existing) unless overwrite is requested.
    - Zip entries that would escape the destination folder are rejected.
    - Removing a copy only touches folders inside the external folder. The copy is renamed to "<copy>.removing.<id>"
      first, so a file that the running Maya keeps open never leaves a half-deleted package that still looks valid;
      leftovers are deleted the next time (purge_removed_packages).

File operations only (no Maya scene access), so the copy can run in a background thread.
"""

from gt.core.metahuman import metahuman_constants as constants
from gt.core.metahuman import package_env
import threading
import zipfile
import logging
import shutil
import json
import os
import re
import uuid
import tempfile

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

PARTIAL_SUFFIX = ".partial"
REMOVING_SUFFIX = ".removing"
TRUSTED_PATHS_OPTION_VAR = "SafeModeAllowedlistPaths"


def get_gt_tools_dir():
    """Gets the gt-tools folder inside the Maya preferences folder.

    Returns:
        str: Folder path. e.g. "C:/Users/<user>/Documents/maya/gt-tools".
    """
    import gt.core.setup as core_setup

    return os.path.join(core_setup.get_maya_preferences_dir(), core_setup.PACKAGE_NAME)


def get_external_dir(base_dir=None):
    """Gets the folder that holds managed copies of external packages.

    Args:
        base_dir (str, optional): gt-tools folder. Uses get_gt_tools_dir() when not provided.

    Returns:
        str: Folder path. e.g. ".../maya/gt-tools/external".
    """
    return os.path.normpath(os.path.join(base_dir or get_gt_tools_dir(), constants.EXTERNAL_DIR_NAME))


def get_managed_package_dir(version, base_dir=None):
    """Gets the managed copy folder for a package version.

    Args:
        version (str): Package version. e.g. "1.3.3".
        base_dir (str, optional): gt-tools folder.

    Returns:
        str: Folder path. e.g. ".../external/MetaHumanForMaya_1.3.3".
    """
    version = str(version or "unknown")
    if not re.fullmatch(r"[\w.+-]+", version) or version.endswith((".", PARTIAL_SUFFIX)) or REMOVING_SUFFIX in version:
        raise ValueError(f"Invalid package version {version!r}.")
    return os.path.join(get_external_dir(base_dir), f"{constants.PACKAGE_NAME}_{version}")


def is_managed_package(package_root, base_dir=None):
    """Checks if a package root is a managed copy inside the external folder.

    Args:
        package_root (str): Package root.
        base_dir (str, optional): gt-tools folder.

    Returns:
        bool: True when the package lives inside the external folder.
    """
    if not package_root:
        return False
    external_dir = os.path.normcase(os.path.abspath(get_external_dir(base_dir)))
    candidate = os.path.normcase(os.path.abspath(package_root))
    if not candidate.startswith(external_dir + os.sep):
        return False
    relative_path = os.path.relpath(candidate, external_dir)
    folder_name = relative_path.split(os.sep)[0]
    return folder_name.startswith(os.path.normcase(f"{constants.PACKAGE_NAME}_")) and not (
        REMOVING_SUFFIX in folder_name or folder_name.endswith(PARTIAL_SUFFIX)
    )


def find_managed_packages(base_dir=None):
    """Lists the managed package copies, newest version first.

    Args:
        base_dir (str, optional): gt-tools folder.

    Returns:
        list: (version, package root) pairs.
    """
    external_dir = get_external_dir(base_dir)
    if not os.path.isdir(external_dir):
        return []
    packages = []
    for folder_name in os.listdir(external_dir):
        folder_path = os.path.join(external_dir, folder_name)
        if get_managed_folder(folder_path, base_dir):
            version = package_env.read_package_info(folder_path).get("Version", "")
            packages.append((version, folder_path))
    packages.sort(key=lambda entry: get_version_key(entry[0]), reverse=True)
    return packages


def get_version_key(version):
    """Builds a sortable key from a version string.

    Args:
        version (str): Version. e.g. "1.3.3".

    Returns:
        list: Integer parts. e.g. [1, 3, 3].
    """
    return [int(part) if part.isdigit() else 0 for part in str(version or "").split(".")]


def get_managed_folder(package_root, base_dir=None):
    """Gets the top folder of a managed copy (the folder directly inside the external folder).

    Args:
        package_root (str): Package root inside the external folder.
        base_dir (str, optional): gt-tools folder.

    Returns:
        str: Folder path, or an empty string when the package is not a managed copy.
    """
    if not is_managed_package(package_root, base_dir):
        return ""
    folder = os.path.abspath(package_root)
    if not os.path.isfile(os.path.join(folder, constants.PACKAGE_INFO_FILE)):
        return ""
    info = package_env.read_package_info(folder)
    if not isinstance(info, dict) or not info:
        return ""
    version = info.get("Version", "")
    try:
        expected = os.path.abspath(get_managed_package_dir(version, base_dir))
    except ValueError:
        return ""
    if os.path.normcase(folder) != os.path.normcase(expected):
        return ""
    # Never remove a link or junction pointing outside the cache.
    resolved = os.path.join(os.path.realpath(os.path.dirname(folder)), os.path.basename(folder))
    return folder if os.path.normcase(os.path.realpath(folder)) == os.path.normcase(resolved) else ""


def get_folder_size(folder):
    """Gets the size of a folder.

    Args:
        folder (str): Folder path.

    Returns:
        int: Size in bytes.
    """
    total_size = 0
    for folder_path, _, file_names in os.walk(folder):
        for file_name in file_names:
            try:
                total_size += os.path.getsize(os.path.join(folder_path, file_name))
            except OSError:
                continue
    return total_size


def remove_managed_package(package_root, base_dir=None):
    """Removes a managed copy from the external folder.

    The copy is renamed to "<copy>.removing.<id>" first (so it is never found again), then deleted. Files the running
    Maya keeps open (loaded plug-ins or libraries) stay in the renamed folder until purge_removed_packages runs
    in a later session.

    Args:
        package_root (str): Package root inside the external folder.
        base_dir (str, optional): gt-tools folder.

    Returns:
        int: Files that could not be deleted yet (0 when the copy is gone).

    Raises:
        ValueError: When the package is not a managed copy.
        OSError: When the copy can't be renamed (nothing was deleted).
    """
    folder = get_managed_folder(package_root, base_dir)
    if not folder or not os.path.isdir(folder):
        raise ValueError(f'Not a copy inside the local cache: "{package_root}".')
    removing_folder = f"{folder}{REMOVING_SUFFIX}.{uuid.uuid4().hex}"
    os.rename(folder, removing_folder)
    return _delete_folder(removing_folder)


def purge_removed_packages(base_dir=None):
    """Deletes what is left of removed copies (files that were in use when they were removed).

    Args:
        base_dir (str, optional): gt-tools folder.

    Returns:
        int: Files that still could not be deleted.
    """
    external_dir = get_external_dir(base_dir)
    if not os.path.isdir(external_dir):
        return 0
    prefix = re.escape(f"{constants.PACKAGE_NAME}_")
    suffix = re.escape(REMOVING_SUFFIX)
    leftover_count = 0
    for folder_name in os.listdir(external_dir):
        folder_path = os.path.join(external_dir, folder_name)
        if not re.fullmatch(rf"{prefix}[\w.+-]+{suffix}\.[0-9a-f]{{32}}", folder_name):
            continue
        expected = os.path.join(os.path.realpath(external_dir), folder_name)
        if os.path.isdir(folder_path) and os.path.realpath(folder_path) == expected:
            leftover_count += _delete_folder(folder_path)
    return leftover_count


def _delete_folder(folder):
    """Deletes a folder, skipping files that are in use.

    Args:
        folder (str): Folder path.

    Returns:
        int: Files that could not be deleted.
    """
    failed_paths = []
    shutil.rmtree(folder, onerror=lambda function, path, error: failed_paths.append(path))
    if failed_paths:
        logger.debug(f'{len(failed_paths)} file(s) in use were kept in "{folder}" (deleted in a later session).')
    return len([path for path in failed_paths if os.path.isfile(path)])


def find_package_in_zip(zip_path):
    """Finds the package inside a zip file.

    Args:
        zip_path (str): Zip file path.

    Returns:
        tuple: (str, dict) Member prefix of the package root (e.g. "MetaHumanForMaya/") and the package description.

    Raises:
        ValueError: When the zip doesn't contain a MetaHuman for Maya package.
    """
    with zipfile.ZipFile(zip_path) as zip_file:
        for member_name in zip_file.namelist():
            normalized_name = member_name.replace("\\", "/")
            if normalized_name.endswith(constants.PACKAGE_INFO_FILE):
                prefix = normalized_name[: -len(constants.PACKAGE_INFO_FILE)]
                if prefix.count("/") > 3:
                    continue
                try:
                    package_info = json.loads(zip_file.read(member_name).decode("utf-8-sig"))
                except (ValueError, UnicodeDecodeError):
                    package_info = {}
                return prefix, package_info
    raise ValueError(f'"{os.path.basename(zip_path)}" does not contain a MetaHuman for Maya package.')


def is_safe_member_path(relative_path):
    """Checks that a zip member path stays inside the destination folder.

    Args:
        relative_path (str): Member path relative to the package root.

    Returns:
        bool: True when safe.
    """
    if not relative_path or os.path.isabs(relative_path) or relative_path.startswith(("/", "\\")):
        return False
    normalized_path = os.path.normpath(relative_path)
    return not (normalized_path.startswith("..") or ":" in normalized_path)


class PackageInstallJob(threading.Thread):
    """Copies a package folder or extracts a package zip into the external folder, in the background.

    Poll "done_count", "total_count", "finished", "error" and "package_root" from the main thread.
    """

    def __init__(self, source_path, base_dir=None, overwrite=False):
        """Initializes the job.

        Args:
            source_path (str): Package folder (or any folder inside it) or a package zip file.
            base_dir (str, optional): gt-tools folder.
            overwrite (bool, optional): Replace an existing copy of the same version.
        """
        super().__init__(daemon=True)
        self.source_path = source_path
        self.base_dir = base_dir
        self.overwrite = overwrite
        self.done_count = 0
        self.total_count = 0
        self.partial_destination = ""
        self.finished = False
        self.skipped = False
        self.error = ""
        self.package_root = ""
        self.cancel_requested = False

    def cancel(self):
        """Asks the job to stop. The partial copy is deleted."""
        self.cancel_requested = True

    def run(self):
        """Runs the copy or extraction."""
        try:
            if os.path.isfile(self.source_path) and zipfile.is_zipfile(self.source_path):
                self._install_from_zip()
            else:
                self._install_from_folder()
        except Exception as error:
            logger.debug("Package install failed.", exc_info=True)
            self.error = str(error) or type(error).__name__
        finally:
            if self.partial_destination:
                shutil.rmtree(self.partial_destination, ignore_errors=True)
            self.finished = True

    def _prepare_destination(self, version):
        """Resolves the destination and handles existing copies.

        Args:
            version (str): Package version.

        Returns:
            tuple: (str, str) Final destination and partial destination, or ("", "") when an existing copy is kept.
        """
        destination = get_managed_package_dir(version, self.base_dir)
        if os.path.lexists(destination):
            if not get_managed_folder(destination, self.base_dir):
                raise ValueError(f"Cannot replace an unrecognized cache folder {destination!r}.")
        if os.path.isdir(destination) and not self.overwrite:
            self.skipped = True
            self.package_root = destination
            return "", ""
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        self.partial_destination = tempfile.mkdtemp(
            prefix=f"{os.path.basename(destination)}.", suffix=PARTIAL_SUFFIX, dir=os.path.dirname(destination)
        )
        return destination, self.partial_destination

    def _finish(self, destination, partial_destination):
        """Swaps the partial copy into place, or deletes it when cancelled.

        Args:
            destination (str): Final destination.
            partial_destination (str): Partial destination.
        """
        if self.cancel_requested:
            self.error = "Cancelled. Nothing was installed."
            return
        if os.path.isdir(destination):
            if not self.overwrite or not get_managed_folder(destination, self.base_dir):
                raise FileExistsError(destination)
            shutil.rmtree(destination)
        os.rename(partial_destination, destination)
        self.partial_destination = ""
        self.package_root = package_env.find_package_root(destination) or destination

    def _install_from_folder(self):
        """Copies a package folder file by file."""
        source_root = package_env.find_package_root(self.source_path)
        if not source_root:
            raise ValueError(f'No MetaHuman for Maya package found at "{self.source_path}".')
        version = package_env.read_package_info(source_root).get("Version", "")
        destination, partial_destination = self._prepare_destination(version)
        if not destination:
            return
        file_pairs = []
        for folder_path, _, file_names in os.walk(source_root):
            relative_folder = os.path.relpath(folder_path, source_root)
            for file_name in file_names:
                target_path = os.path.normpath(os.path.join(partial_destination, relative_folder, file_name))
                file_pairs.append((os.path.join(folder_path, file_name), target_path))
        self.total_count = len(file_pairs)
        for source_file, target_file in file_pairs:
            if self.cancel_requested:
                break
            os.makedirs(os.path.dirname(target_file), exist_ok=True)
            shutil.copy2(source_file, target_file)
            self.done_count += 1
        self._finish(destination, partial_destination)

    def _install_from_zip(self):
        """Extracts the package from a zip file."""
        prefix, package_info = find_package_in_zip(self.source_path)
        destination, partial_destination = self._prepare_destination(package_info.get("Version", ""))
        if not destination:
            return
        with zipfile.ZipFile(self.source_path) as zip_file:
            members = [member for member in zip_file.infolist()
                       if member.filename.replace("\\", "/").startswith(prefix) and not member.is_dir()]
            self.total_count = len(members)
            for member in members:
                if self.cancel_requested:
                    break
                relative_path = member.filename.replace("\\", "/")[len(prefix):]
                if not is_safe_member_path(relative_path):
                    raise ValueError(f'Unsafe path inside the zip was rejected: "{member.filename}".')
                target_file = os.path.join(partial_destination, os.path.normpath(relative_path))
                os.makedirs(os.path.dirname(target_file), exist_ok=True)
                with zip_file.open(member) as source_stream, open(target_file, "wb") as target_stream:
                    shutil.copyfileobj(source_stream, target_stream)
                self.done_count += 1
        self._finish(destination, partial_destination)


def get_trusted_paths():
    """Gets Maya's trusted locations (Preferences > Security > Trusted Locations).

    Returns:
        list: Trusted folders. Empty outside Maya.
    """
    try:
        import maya.cmds as cmds

        if not cmds.optionVar(exists=TRUSTED_PATHS_OPTION_VAR):
            return []
        return list(cmds.optionVar(query=TRUSTED_PATHS_OPTION_VAR) or [])
    except Exception as error:
        logger.debug(f"Unable to read trusted locations: {error}")
        return []


def is_trusted_path(folder, trusted_paths=None):
    """Checks if a folder is inside one of Maya's trusted locations.

    Args:
        folder (str): Folder to check.
        trusted_paths (list, optional): Trusted folders. Read from Maya when not provided.

    Returns:
        bool: True when trusted.
    """
    trusted_paths = get_trusted_paths() if trusted_paths is None else trusted_paths
    candidate = os.path.normcase(os.path.abspath(folder))
    for trusted_path in trusted_paths:
        trusted = os.path.normcase(os.path.abspath(trusted_path))
        if candidate == trusted or candidate.startswith(trusted.rstrip(os.sep) + os.sep):
            return True
    return False


def add_trusted_path(folder):
    """Adds a folder to Maya's trusted locations (Preferences > Security), so its plug-ins load without a warning.

    Args:
        folder (str): Folder to trust.

    Returns:
        bool: True when added (or already trusted).
    """
    import maya.cmds as cmds

    folder = os.path.normpath(folder).replace("\\", "/")
    if is_trusted_path(folder):
        return True
    cmds.optionVar(stringValueAppend=(TRUSTED_PATHS_OPTION_VAR, folder))
    return is_trusted_path(folder)
