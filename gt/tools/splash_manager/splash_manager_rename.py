"""Renames imported library files and commits their playlist references together."""

import ntpath
import os
import stat
from pathlib import Path, PureWindowsPath

from gt.tools.splash_manager import splash_manager_model as library


def image_filename(name):
    """Validates a single portable library filename.

    Args:
        name (str): Filename including its image extension.

    Returns:
        str: Validated filename.
    """
    if not isinstance(name, str):
        raise ValueError("Enter an image filename.")
    path = PureWindowsPath(name)
    reserved = ntpath.isreserved(name) if hasattr(ntpath, "isreserved") else path.is_reserved()
    if (path.name != name or reserved
            or any(char in '<>:"/\\|?*' or ord(char) < 32 for char in name)
            or path.suffix.lower() not in library.EXTENSIONS or not path.stem.strip(" .")):
        raise ValueError("Enter a valid image filename without a folder or reserved characters.")
    return name


def check_folder(model):
    """Checks that file operations stay inside the managed import directory.

    Args:
        model (SplashManagerModel): Shared user profile.
    """
    if model.user_dir.resolve() != model.file.parent.resolve() / library.NAME / "images":
        raise ValueError("The custom image folder points outside the GT-Tools library.")


def migrate_image_folder(model):
    """Moves flat library images under images/ while the caller holds the profile lock.

    Args:
        model (SplashManagerModel): Library whose stable user image IDs are being retained.
    """
    check_folder(model)
    if not model.library_dir.is_dir():
        return
    files = [path for path in model.library_dir.iterdir()
             if path.suffix.lower() in library.EXTENSIONS and not path.is_symlink() and path.is_file()]
    if not files:
        return
    model.user_dir.mkdir(exist_ok=True)
    for source in files:
        target = model.user_dir / source.name
        if os.path.lexists(target) and (target.is_symlink() or not source.samefile(target)):
            raise FileExistsError(f"Cannot organize splash images: both {source} and {target} exist.")
    for source in files:
        target = model.user_dir / source.name
        if target.is_file() and source.samefile(target):
            source.unlink()  # Finish a POSIX move interrupted after the destination was hard-linked.
        else:
            move_file(source, target)


def identity(path):
    """Identifies regular files without following symbolic links.

    Args:
        path (Path): Managed library path.

    Returns:
        list: Device and inode of this file.
    """
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or path.is_symlink():
        raise ValueError(f"Only regular imported images can be renamed: {path.name}")
    return [info.st_dev, info.st_ino]


def plan_renames(model, requests):
    """Checks all requested filenames before any files or preferences change.

    Args:
        model (SplashManagerModel): Shared user profile.
        requests (dict): Custom entry IDs mapped to requested filenames.

    Returns:
        list: Original names, destination names and file identities for the save.
    """
    check_folder(model)
    existing = {}
    for name in os.listdir(model.user_dir):
        existing.setdefault(name.casefold(), set()).add(name)
    moves = []
    reserved = set()
    for key, filename in requests.items():
        if not key.startswith("user/"):
            raise ValueError("Only imported images can be renamed.")
        original = image_filename(key[5:])
        filename = image_filename(filename)
        if Path(filename).suffix != Path(original).suffix:
            raise ValueError("Keep the original image extension when renaming.")
        if original not in existing.get(original.casefold(), ()):
            raise ValueError(f"The imported file is missing: {original}")
        folded = filename.casefold()
        if existing.get(folded, set()) - {original} or folded in reserved:
            raise ValueError(f"An image named {filename} already exists in the library.")
        reserved.add(folded)
        if original != filename:
            moves.append((original, filename, identity(model.user_dir / original)))
    return moves


def move_file(source, target):
    """Moves an image without replacing any other directory entry.

    Args:
        source (Path): Existing file.
        target (Path): Desired filename in the same folder.
    """
    if os.name == "nt":
        os.rename(source, target)
    elif target.exists() and target.name not in os.listdir(target.parent) and source.samefile(target):
        os.rename(source, target)  # Case-only rename on a case-insensitive volume.
    else:
        os.link(source, target)
        source.unlink()


def recover_renames(model, state):
    """Restores filenames from an interrupted save before using the saved playlist.

    Args:
        model (SplashManagerModel): Profile locked by the caller.
        state (dict): Last committed settings and rollback journal.
    """
    check_folder(model)
    for original, filename, expected in reversed(state["rename_rollback"]):
        source = model.user_dir / image_filename(original)
        target = model.user_dir / image_filename(filename)
        if original == filename or source.suffix != target.suffix:
            raise ValueError("Invalid filenames in the interrupted rename.")
        names = set(os.listdir(model.user_dir))
        if original in names:
            if filename not in names or identity(source) == expected:
                if os.name != "nt" and filename in names and not target.is_symlink() and source.samefile(target):
                    target.unlink()  # Interrupted between linking and unlinking on POSIX.
                continue
        elif filename in names and identity(target) == expected:
            move_file(target, source)
            continue
        raise OSError(f"Unable to restore the imported filename {original}. Check the library folder.")
    del state["rename_rollback"]
    model.write(state)


def commit_renames(model, state, moves):
    """Commits new filenames with order, framing, fixed selection and playback state.

    Args:
        model (SplashManagerModel): Profile locked by the caller.
        state (dict): Prepared settings and playback data to publish.
        moves (list): Validated moves from plan_renames.
    """
    baseline = model.read()
    baseline["rename_rollback"] = moves
    model.write(baseline)
    try:
        replacements = {}
        settings = state["settings"]
        settings["order"] = list(dict.fromkeys((*settings["order"], *model.library(settings["order"]))))
        for original, filename, expected in moves:
            source = model.user_dir / original
            if identity(source) != expected:
                raise OSError(f"The imported file changed during the rename: {original}")
            move_file(source, model.user_dir / filename)
            old_key, new_key = f"user/{original}", f"user/{filename}"
            replacements[old_key] = new_key
            settings["display_names"].pop(old_key, None)
            settings["display_names"].pop(new_key, None)
        library.replace_artwork_ids(state, replacements)
        model.write(state)
    except (OSError, ValueError, TypeError, KeyError):
        recover_renames(model, baseline)
        raise
