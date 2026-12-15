"""Prepare Maya's shared user icons and protect previously existing artwork."""

import builtins
import hashlib
import logging
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from gt.tools.splash_manager import splash_manager_appearance as appearance
from gt.tools.splash_manager import splash_manager_model as library_model
from gt.tools.splash_manager import splash_manager_rename as file_rename
from gt.tools.splash_manager.splash_manager_render import (
    SIZES, crop_extent, crop_splash, render_sizes, resolve_artwork,
)


logger = logging.getLogger(__name__)
TARGETS = {f"{stem}{suffix}.png": suffix for stem in ("MayaStartupImage", "MayaEDUStartupImage") for suffix in SIZES}


def maya_model():
    """Resolves the same GT preferences and shared icon folder for every Maya release.

    Returns:
        SplashManagerModel: Library for the current Maya user profile.
    """
    import maya.cmds as cmds
    root = cmds.internalVar(userAppDir=True)
    if not root or not os.path.isabs(root):
        raise ValueError("Maya did not supply an absolute user application directory.")
    return profile_model(root)


def profile_model(root):
    """Builds the library from a known unversioned Maya profile.

    Args:
        root (str or Path): User application directory.

    Returns:
        SplashManagerModel: Library using GT's package and preference directory constants.
    """
    from gt.core.prefs import PACKAGE_PREFS_DIR
    from gt.core.setup import PACKAGE_NAME

    model = library_model.SplashManagerModel(Path(root) / PACKAGE_NAME / PACKAGE_PREFS_DIR, root)
    migrate_profile(model)
    return model


def migrate_profile(model):
    """Renames the previous user library and its ownership journal together.

    Args:
        model (SplashManagerModel): Destination profile.
    """
    old_dir = model.library_dir.with_name("splash_screen_manager")
    old_file = model.file.with_name("splash_screen_manager.json")
    if not old_dir.exists() and not old_file.exists():
        return
    from gt.ui.qt_import import QtCore

    lock = QtCore.QLockFile(str(model.file) + ".lock")
    if not lock.tryLock(5000):
        raise OSError("Another Maya session is migrating the splash library.")
    try:
        for old, new in ((old_dir, model.library_dir), (old_file, model.file)):
            if old.exists() and new.exists():
                raise OSError(f"Both {old.name} and {new.name} exist in {new.parent}. Keep one before migrating.")
        if old_dir.exists():
            old_dir.rename(model.library_dir)
        file_rename.migrate_image_folder(model)
        if old_file.exists():
            legacy = library_model.SplashManagerModel(model.file.parent, model.icons.parent.parent)
            legacy.file = old_file
            state = legacy.read()
            library_model.replace_artwork_ids(state, library_model.REPLACED_IMAGES)
            legacy.write(state)
            old_file.rename(model.file)
    finally:
        lock.unlock()


def original_preview_path():
    """Locates the stock preview from the running installation.

    Returns:
        Path or None: Installed splash artwork when available.
    """
    location = os.environ.get("MAYA_LOCATION")
    install = Path(location) if location else Path(sys.executable).parent.parent
    path = install / "icons" / "MayaStartupImage.png"
    return path if path.is_file() else None


def read_image(path):
    """Decodes an image with its orientation metadata applied.

    Args:
        path (Path): Source artwork.

    Returns:
        QImage: Decoded image, null if unreadable.
    """
    from gt.ui.qt_import import QtGui

    reader = QtGui.QImageReader(str(path))
    reader.setAutoTransform(True)
    return reader.read()


def publish(path, content, replace=False):
    """Publishes complete bytes, reserving an unused name unless replacement is authorized.

    Args:
        path (Path): Destination on the same filesystem as its temporary sibling.
        content (bytes): Complete file contents.
        replace (bool): Whether the destination is a verified tool-owned file.
    """
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp_path = Path(stream.name)
    try:
        temp_path.write_bytes(content)
        if replace:
            os.replace(temp_path, path)
        elif os.name == "nt":
            os.rename(temp_path, path)
        else:
            os.link(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


@contextmanager
def profile_lock(model):
    """Serializes library edits and migrations across Maya sessions.

    Args:
        model (SplashManagerModel): Shared library and user directories.

    Yields:
        None: Exclusive access to the profile.
    """
    from gt.ui.qt_import import QtCore

    model.file.parent.mkdir(parents=True, exist_ok=True)
    lock = QtCore.QLockFile(str(model.file) + ".lock")
    if not lock.tryLock(5000):
        raise OSError("Another Maya session is updating the splash library. Try again.")
    try:
        file_rename.migrate_image_folder(model)
        yield
    finally:
        lock.unlock()


def read_profile(model):
    """Reads the profile and commits any legacy logo choices against the current library.

    Args:
        model (SplashManagerModel): Existing or new user profile.

    Returns:
        dict: Current settings and playback state.
    """
    if not model.file.is_file() and not model.library_dir.exists():
        return model.read()
    with profile_lock(model):
        return model.read(persist_upgrade=True)


def import_images(model, sources):
    """Copies new, readable files directly into the user artwork folder.

    Args:
        model (SplashManagerModel): Current profile.
        sources (iterable): Selected paths.

    Returns:
        tuple: Imported count and names skipped.
    """
    with profile_lock(model):
        model.read(persist_upgrade=True)
        model.user_dir.mkdir(parents=True, exist_ok=True)
        imported, skipped = 0, []
        for source in map(Path, sources):
            if source.suffix.lower() not in library_model.EXTENSIONS or read_image(source).isNull():
                skipped.append(source.name)
                continue
            try:
                publish(model.user_dir / source.name, source.read_bytes())
                imported += 1
            except FileExistsError:
                skipped.append(source.name)
    return imported, skipped


def import_logo(model, source):
    """Adds a reusable PNG, reusing identical content and preserving name collisions.

    Args:
        model (SplashManagerModel): Current user profile.
        source (str or Path): Chosen PNG file.

    Returns:
        str: Managed filename relative to the logo library.
    """
    from gt.ui.qt_import import QtGui

    source = Path(source)
    if not appearance.logo_filename(source.name):
        raise ValueError("Choose a PNG file for the custom logo.")
    data = source.read_bytes()
    if QtGui.QImage.fromData(data, "PNG").isNull():
        raise ValueError(f"Unable to read the PNG logo: {source.name}")
    with profile_lock(model):
        if model.logo_dir.resolve() != model.file.parent.resolve() / library_model.NAME / "logos":
            raise ValueError("The custom logo folder points outside the splash library.")
        model.logo_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(data).hexdigest()
        candidate = model.logo_dir / source.name
        number = 1
        while True:
            try:
                publish(candidate, data)
                return candidate.name
            except FileExistsError:
                if file_digest(candidate) == digest:
                    return candidate.name
                number += 1
                candidate = model.logo_dir / f"{source.stem} ({number}).png"


def file_digest(path):
    """Identifies a regular file without following a link at the destination.

    Args:
        path (Path): Maya icon filename.

    Returns:
        str or None: SHA-256, a foreign-file marker, or None when absent.
    """
    if path.is_symlink() or (path.exists() and not path.is_file()):
        return "foreign"
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def stage(model, state, images):
    """Journals and publishes only the fixed filenames owned by this tool.

    Args:
        model (SplashManagerModel): Current profile.
        state (dict): Locked, fresh state, including hashes from any interrupted write.
        images (dict): Encoded sizes, or an empty mapping to withdraw all owned files.

    Returns:
        list: Existing foreign files left in place during withdrawal.
    """
    if model.icons.resolve() != model.icons.parent.parent.resolve() / "prefs" / "icons":
        raise OSError(f"The Maya icon folder is redirected: {model.icons}")
    owned = state.get("owned", {})
    existing = {}
    for name in TARGETS:
        path = model.icons / name
        if name in owned:
            existing[name] = file_digest(path)
        else:
            existing[name] = "foreign" if os.path.lexists(path) else None
    foreign = [name for name, digest in existing.items() if digest and digest not in owned.get(name, [])]
    if images and foreign:
        raise ValueError(f"Existing splash in {model.icons}: {', '.join(foreign)}")
    hashes = {suffix: hashlib.sha256(data).hexdigest() for suffix, data in images.items()}
    if images:
        model.icons.mkdir(parents=True, exist_ok=True)
    journal = {}
    for name, suffix in TARGETS.items():
        known = [existing[name]] if existing[name] and name not in foreign else []
        if images:
            known.append(hashes[suffix])
        if known:
            journal[name] = list(set(known))
    state.update(owned=journal, pending=True)
    model.write(state)
    for name, suffix in TARGETS.items():
        path = model.icons / name
        digest = existing[name]
        if name in foreign or digest == hashes.get(suffix):
            continue
        if file_digest(path) != digest:
            raise OSError(f"Splash changed during preparation: {path}")
        if images:
            publish(path, images[suffix], replace=bool(digest))
        elif digest:
            path.unlink()
    state["owned"] = {name: [hashes[suffix]] for name, suffix in TARGETS.items()} if images else {}
    return foreign


def prepare_splash(options, entries, previous, bag, retain, logo_dir=None, warnings=None):
    """Finds a readable next image or a reason to pause and withdraw the override.

    Args:
        options (dict): Requested playback configuration.
        entries (dict): Available library artwork.
        previous (str): Previously prepared ID.
        bag (list): Remaining shuffle entries.
        retain (bool): Keep the current upcoming entry when it is still eligible.
        logo_dir (Path, optional): Managed custom logo folder.
        warnings (list, optional): Receives non-blocking custom logo warnings.

    Returns:
        tuple: Prepared ID, remaining shuffle, encoded images, pause reason and skipped names.
    """
    skipped = []
    while options["enabled"]:
        issue = library_model.activation_issue(options, entries)
        if issue:
            if skipped:
                issue = f"Choose a readable image. Could not read {', '.join(skipped)}."
            return library_model.ORIGINAL, [], {}, issue, skipped
        choices = library_model.eligible_keys(options, entries)
        if retain and previous in choices and (options["mode"] != "Fixed Image" or options["fixed"] == previous):
            key = previous
        else:
            key, bag = library_model.choose_next(options, entries, previous, bag)
        retain = False
        if key == library_model.ORIGINAL:
            if any(not read_image(entries[item]).isNull() for item in choices if item in entries):
                return key, bag, {}, "", skipped
            return key, [], {}, "Choose a readable package or custom image.", skipped
        image = read_image(entries[key])
        if not image.isNull():
            style, custom, warning = resolve_artwork(options, key, logo_dir)
            if warning and warnings is not None:
                warnings.append(warning)
            images = render_sizes(image, options["framing"].get(key), style, custom)
            return key, bag, images, "", skipped
        skipped.append(entries.pop(key).name)
    return library_model.ORIGINAL, [], {}, "", skipped


def synchronize(model, settings=None, remove_key=None, preview_order=None, renames=None, previous_framing=None,
                previous_appearance=None, remove_logo=None):
    """Applies UI settings or advances an enabled rotation after interactive startup.

    Args:
        model (SplashManagerModel): Shared library and user directories.
        settings (dict, optional): Changed fields to merge with saved settings. Omit for a startup advance.
        remove_key (str, optional): Confirmed custom library entry to delete.
        preview_order (list, optional): Previewed draft shuffle to prepare on activation.
        renames (dict, optional): Imported image IDs mapped to new filenames for this save.
        previous_framing (dict, optional): Editor baseline for merging per-image edits under the profile lock.
        previous_appearance (dict, optional): Baseline logo and vignette choices for a per-image merge.
        remove_logo (tuple, optional): Confirmed custom logo basename and its pre-confirmation digest.

    Returns:
        str: User-facing operation result.
    """
    with profile_lock(model):
        state = model.read()
        if state.get("rename_rollback"):
            file_rename.recover_renames(model, state)
        moves = file_rename.plan_renames(model, renames) if renames else []
        recovering = state.get("pending", False)
        if settings is None and not (remove_key or moves or remove_logo or state["settings"]["enabled"] or recovering):
            return ""
        saved = state["settings"]
        options = dict(saved, **(settings or {}))
        for field, baseline in (("framing", previous_framing), ("appearance", previous_appearance)):
            if baseline is None or not settings or field not in settings:
                continue
            options[field] = library_model.merge_image_edits(saved[field], baseline, settings[field])
        if settings and "display_names" in settings:
            names = dict(saved["display_names"])
            for key, name in settings["display_names"].items():
                if not key.startswith("user/"):
                    continue
                if name:
                    names[key] = name
                else:
                    names.pop(key, None)
            options["display_names"] = names
        library = model.library(options["order"]) if options["enabled"] or remove_key else {}
        removals = {}
        if remove_logo:
            filename, expected_digest = remove_logo
            if filename not in model.logo_files():
                raise ValueError("Choose an existing custom logo in the managed logo folder.")
            removed = model.logo_dir / filename
            removed_digest = file_digest(removed)
            if not removed_digest or removed_digest == "foreign" or removed_digest != expected_digest:
                raise OSError(f"The custom logo changed before deletion: {filename}")
            appearance.detach_logo(options, filename)
            removals[removed] = removed_digest
        if remove_key is not None:
            removed = model.detach_custom(remove_key, library, options)
            removals[removed] = file_digest(removed)
            recovering = state.get("next") != remove_key
        playback_fields = ("enabled", "mode", "original", "package", "order", "excluded", "fixed")
        same_rotation = all(options[field] == saved[field] for field in playback_fields)
        keep_cursor = settings is None or (same_rotation and not state.get("pause_reason"))
        previous = state.get("next", "") if keep_cursor else ""
        bag = state.get("remaining", []) if keep_cursor else []
        if remove_key:
            bag = [entry for entry in bag if entry != remove_key]
        if not keep_cursor and options["mode"] == "Shuffle" and preview_order:
            choices = library_model.eligible_keys(options, library)
            if len(preview_order) == len(choices) and set(preview_order) == set(choices):
                bag = list(reversed(preview_order))
        retain = recovering or ((settings is not None or remove_logo) and keep_cursor)
        warnings = []
        key, bag, images, issue, skipped = prepare_splash(options, library, previous, bag, retain, model.logo_dir,
                                                         warnings)
        state.update(settings=options, next=key, remaining=bag, pause_reason=issue)
        foreign = stage(model, state, images) if options["enabled"] or state.get("owned") else []
        state.pop("pending", None)
        if moves:
            file_rename.commit_renames(model, state, moves)
            key = state["next"]
        else:
            model.write(state)
        for removed, removed_digest in removals.items():
            if file_digest(removed) != removed_digest:
                raise OSError(f"The library file changed during deletion. Its file was preserved: {removed}")
            removed.unlink()
        name = library_model.image_title(key, options["display_names"])
        message = f"Next launch: {name}." if options["enabled"] else "Inactive. Maya uses its normal splash."
        if issue:
            message = f"Paused. Maya uses its normal splash. {issue}"
        if skipped:
            message += f" Unreadable: {', '.join(skipped)}."
        if warnings:
            message += " " + " ".join(warnings)
        if foreign:
            message += f" Preserved existing artwork: {', '.join(foreign)}."
        if settings is not None and options["enabled"]:
            versions = []
            for folder in model.icons.parent.parent.glob("[0-9][0-9][0-9][0-9]"):
                if any((folder / "prefs" / "icons" / name).exists() for name in TARGETS):
                    versions.append(folder.name)
            if versions:
                message += f" Version-specific artwork takes priority in Maya {', '.join(sorted(versions))}."
        return message


def on_maya_startup():
    """Stages the next splash once per interactive process after the current splash was read."""
    import maya.cmds as cmds

    flag = "_gt_splash_manager_initialized"
    if cmds.about(batch=True) or getattr(builtins, flag, False):
        return
    setattr(builtins, flag, True)
    try:
        model = maya_model()
        if model.file.is_file():
            state = model.read()
            if state["settings"]["enabled"] or state.get("pending") or state.get("rename_rollback"):
                message = synchronize(model)
                if "Unreadable:" in message or "Custom logo unavailable" in message:
                    logger.warning(message)
    except (OSError, ValueError, TypeError, KeyError) as error:
        logger.warning(f"Unable to prepare the next Maya splash: {error}")


def restore_normal_splash(prefs_dir):
    """Withdraws managed icons before uninstalling or purging the owning preferences.

    Args:
        prefs_dir (str or Path): GT preferences directory being cleaned up.
    """
    prefs_dir = Path(prefs_dir)
    model = library_model.SplashManagerModel(prefs_dir, prefs_dir.parent.parent)
    migrate_profile(model)
    if model.file.is_file():
        state = model.read()
        if state["settings"]["enabled"] or state.get("owned") or state.get("pending"):
            synchronize(model, {"enabled": False})
