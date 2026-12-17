"""Coordinate setup transfers with the local Maya profile and splash ownership journal."""

import hashlib
import tempfile
from contextlib import contextmanager, ExitStack
from datetime import datetime
from pathlib import Path

from gt.tools.splash_manager import splash_manager_archive as archive
from gt.tools.splash_manager import splash_manager_model as library
from gt.tools.splash_manager import splash_manager_rename as file_rename
from gt.tools.splash_manager import splash_manager_runtime as runtime


def check_image(data, name):
    """Checks every image, including inactive artwork and unused logos.

    Args:
        data (bytes): Encoded image.
        name (str): Portable member name.
    """
    from gt.ui.qt_import import QtGui

    image_format = "PNG" if name.lower().endswith(".png") else "JPEG"
    if QtGui.QImage.fromData(data, image_format).isNull():
        raise ValueError(f"Cannot read {name} as {image_format}.")


def _saved_state(model):
    """Reads a consistent snapshot under the caller's profile lock.

    Args:
        model (SplashManagerModel): Destination or export profile.

    Returns:
        dict: Profile with no unfinished file operations.
    """
    state = model.read()
    if state.get("pending") or state.get("rename_rollback"):
        raise ValueError("Save Changes to finish the pending splash update before transferring a setup.")
    return state


def export_setup(model, target, overwrite=False):
    """Exports the last saved setup under the same lock used for playlist changes.

    Args:
        model (SplashManagerModel): Source profile.
        target (Path): Output ZIP.
        overwrite (bool): User confirmed replacement of an existing ZIP.
    """
    with runtime.profile_lock(model):
        archive.write_setup(model, _saved_state(model)["settings"], target, check_image, overwrite)


@contextmanager
def preview_setup(model, source):
    """Validates once and keeps the exact previewed files until confirmation or cancellation.

    Args:
        model (SplashManagerModel): Local profile.
        source (Path): Selected ZIP file.

    Yields:
        tuple: Staged profile, portable settings, asset counts and missing references.
    """
    model.file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=model.file.parent) as folder:
        staged = library.SplashManagerModel(Path(folder), model.icons.parent.parent, model.bundled_dir)
        yield (staged, *archive.read_setup(source, staged, check_image))


def _restore_icon(path, original, expected):
    """Restores a changed icon only if it still belongs to this import.

    Args:
        path (Path): Local startup image.
        original (bytes or None): Previous managed content.
        expected (str or None): Digest this import intended to publish.
    """
    current = runtime.file_digest(path)
    if current == expected:
        if original is not None:
            runtime.publish(path, original, replace=current is not None)
        elif current is not None:
            path.unlink()


def _protect_icons(model, state, images, rollback):
    """Captures exact local startup files before the runtime publishes replacements.

    Args:
        model (SplashManagerModel): Locked profile.
        state (dict): Local ownership records.
        images (dict): Rendered splash bytes by size.
        rollback (ExitStack): Actions to undo an interrupted import.
    """
    if model.icons.resolve() != model.icons.parent.parent.resolve() / "prefs" / "icons":
        raise OSError(f"The Maya icon folder is redirected: {model.icons}")
    for name, suffix in runtime.TARGETS.items():
        path = model.icons / name
        digest = runtime.file_digest(path)
        if digest and digest not in state.get("owned", {}).get(name, []):
            if images:
                raise ValueError(f"Existing splash in {model.icons}: {name}")
            continue
        expected = hashlib.sha256(images[suffix]).hexdigest() if images else None
        if digest != expected:
            rollback.callback(_restore_icon, path, path.read_bytes() if digest else None, expected)


def _replace_files(model, staged, digests, rollback):
    """Moves only the files captured by the backup, preserving unrelated folder contents.

    Args:
        model (SplashManagerModel): Locked destination.
        staged (SplashManagerModel): Validated temporary library.
        digests (dict): Backed-up paths and content hashes.
        rollback (ExitStack): Reverse moves to run on failure.
    """
    incoming = archive.managed_files(staged)
    if set(archive.managed_files(model).values()) != set(digests):
        raise OSError("The library changed during backup. Try again.")
    for path, digest in digests.items():
        if runtime.file_digest(path) != digest:
            raise OSError(f"Artwork changed during backup: {path.name}")
        saved = staged.file.parent / "previous" / path.parent.name / path.name
        saved.parent.mkdir(parents=True, exist_ok=True)
        file_rename.move_file(path, saved)
        rollback.callback(file_rename.move_file, saved, path)
    for name, source in incoming.items():
        target = model.library_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        file_rename.move_file(source, target)
        rollback.callback(file_rename.move_file, target, source)


def replace_setup(model, staged, settings):
    """Backs up and replaces a confirmed setup while retaining local ownership protections.

    Args:
        model (SplashManagerModel): Destination profile.
        staged (SplashManagerModel): Validated temporary profile from preview_setup.
        settings (dict): Confirmed portable preferences.

    Returns:
        tuple: Backup ZIP location and any playback warning.
    """
    warnings = []
    key, bag, images, issue, skipped = runtime.prepare_splash(
        settings, staged.library(settings["order"]), "", [], False, staged.logo_dir, warnings
    )
    with runtime.profile_lock(model):
        previous = _saved_state(model)
        state = dict(previous, settings=settings, next=key, remaining=bag, pause_reason=issue)
        backups = model.library_dir / "backups"
        if backups.resolve() != model.file.parent.resolve() / library.NAME / "backups":
            raise ValueError("The backup directory points outside the splash library.")
        backups.mkdir(parents=True, exist_ok=True)
        backup = backups / f"splash_manager_{datetime.now():%Y%m%d_%H%M%S_%f}.zip"
        with ExitStack() as rollback:
            _protect_icons(model, previous, images, rollback)
            digests = archive.write_setup(model, previous["settings"], backup, check_image)
            _replace_files(model, staged, digests, rollback)
            if model.file.exists():
                rollback.callback(runtime.publish, model.file, model.file.read_bytes(), replace=True)
            else:
                rollback.callback(model.file.unlink, missing_ok=True)
            if images or previous.get("owned"):
                runtime.stage(model, state, images)
            state.pop("pending", None)
            model.write(state)
            rollback.pop_all()
    if issue:
        warnings.append(f"Paused. {issue}")
    if skipped:
        warnings.append(f"Unreadable: {', '.join(skipped)}.")
    return backup, " ".join(warnings)
