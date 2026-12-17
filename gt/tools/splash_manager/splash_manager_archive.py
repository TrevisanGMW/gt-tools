"""Portable Splash Manager settings and artwork. No Maya or Qt dependencies."""

import hashlib
import json
import math
import os
import stat
import tempfile
import zipfile
import zlib
from pathlib import Path

from gt.tools.splash_manager import __version__
from gt.tools.splash_manager import splash_manager_appearance as appearance
from gt.tools.splash_manager import splash_manager_model as library
from gt.tools.splash_manager import splash_manager_rename as file_rename


VERSION = 1
METADATA = ("manifest.json", "settings.json")
MAX_FILES = 10000
MAX_JSON = 8 * 1024 ** 2
MAX_IMAGE = 128 * 1024 ** 2
MAX_TOTAL = 2 * 1024 ** 3


def validate_settings(settings):
    """Checks the portable schema and gathers references for the import preview.

    Args:
        settings (dict): Decoded editable settings.

    Returns:
        set: Referenced artwork IDs.
    """
    defaults = library.default_settings()
    if not isinstance(settings, dict) or settings.keys() != defaults.keys():
        raise ValueError("Invalid Splash Manager settings.")
    for field, default in defaults.items():
        if not isinstance(settings[field], type(default)):
            raise ValueError(f"Invalid setting: {field}.")
    if settings["mode"] not in library.MODES:
        raise ValueError("Unknown playback mode.")
    keys = set()
    if settings["fixed"]:
        keys.add(settings["fixed"])
    for field in ("order", "excluded", "framing", "appearance", "display_names"):
        for key in settings[field]:
            if not isinstance(key, str):
                raise ValueError(f"Invalid artwork ID in {field}.")
            keys.add(key)
    for key in keys - {library.ORIGINAL}:
        if not key.startswith(("user/", "bundled/")):
            raise ValueError("Invalid artwork source.")
        file_rename.image_filename(key.split("/", 1)[1])
    for key, name in settings["display_names"].items():
        if not key.startswith("user/") or not isinstance(name, str):
            raise ValueError("Invalid custom artwork name.")
    for values in settings["framing"].values():
        if (not isinstance(values, list) or not 2 <= len(values) <= 4
                or not all(type(value) in (int, float) and math.isfinite(value) for value in values)):
            raise ValueError("Invalid artwork framing.")
    for key, style in settings["appearance"].items():
        _validate_appearance(style, appearance.image_appearance(settings, key))
    return keys


def _validate_appearance(style, normalized):
    """Checks stored fields against the editor's supported values, including sparse logo settings.

    Args:
        style (dict): Decoded settings for one image.
        normalized (dict): Resolved values from the appearance model.
    """
    if not isinstance(style, dict):
        raise ValueError("Invalid artwork appearance.")
    for field, value in style.items():
        if field in appearance.DEFAULT_POSITIONS:
            if not isinstance(value, dict):
                raise ValueError("Invalid logo options.")
            expected = {"size": 100, "shadow": False, "shadow_softness": appearance.DEFAULT_SHADOW_SOFTNESS}
            expected.update(normalized[field])
            for option, setting in value.items():
                if (option not in expected or type(setting) is not type(expected[option])
                        or setting != expected[option]):
                    raise ValueError(f"Invalid logo setting: {option}.")
        elif field not in normalized or value != normalized[field]:
            raise ValueError(f"Invalid appearance setting: {field}.")
    if style.get("custom_file"):
        file_rename.image_filename(style["custom_file"])


def managed_files(model):
    """Indexes only regular managed files. Other library contents stay in place.

    Args:
        model (SplashManagerModel): Profile to inspect.

    Returns:
        dict: Archive names mapped to local paths.
    """
    file_rename.check_folder(model)
    if model.logo_dir.resolve() != model.file.parent.resolve() / library.NAME / "logos":
        raise ValueError("The logo folder points outside the splash library.")
    files = {}
    for folder, extensions in ((model.user_dir, library.EXTENSIONS), (model.logo_dir, (".png",))):
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.suffix.lower() in extensions and path.is_file():
                file_rename.identity(path)
                files[f"{folder.name}/{file_rename.image_filename(path.name)}"] = path
    return files


def _check_sizes(sizes):
    """Applies identical limits to incoming and outgoing archives.

    Args:
        sizes (dict): Member names mapped to uncompressed byte counts.
    """
    if len(sizes) > MAX_FILES or sum(sizes.values()) > MAX_TOTAL:
        raise ValueError("This setup exceeds the archive size or file count limit.")
    if len({name.casefold() for name in sizes}) != len(sizes):
        raise ValueError("The setup contains conflicting filenames.")
    for name, size in sizes.items():
        if size > (MAX_JSON if name in METADATA else MAX_IMAGE):
            raise ValueError(f"Setup file too large: {name}.")


def write_setup(model, settings, target, check_image, overwrite=False):
    """Publishes a ZIP only after all portable files have been validated.

    Args:
        model (SplashManagerModel): Locked source profile.
        settings (dict): Saved editable settings.
        target (Path): Requested ZIP location.
        check_image (callable): Validates encoded image bytes and their filename.
        overwrite (bool): An existing ZIP replacement was confirmed.

    Returns:
        dict: Local paths and hashes of the exact bytes archived.
    """
    if target.suffix.lower() != ".zip" or target.is_symlink():
        raise ValueError("Choose a regular .zip file.")
    portable = {field: settings[field] for field in library.default_settings()}
    validate_settings(portable)
    files = managed_files(model)
    manifest = {
        "format": library.NAME, "version": VERSION, "tool_version": __version__,
        "image_count": sum(path.parent == model.user_dir for path in files.values()),
        "logo_count": sum(path.parent == model.logo_dir for path in files.values()),
        "bundled": [key for key in model.library() if key.startswith("bundled/")],
    }
    metadata = {name: json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
                for name, data in zip(METADATA, (manifest, portable))}
    sizes = {name: path.stat().st_size for name, path in files.items()}
    sizes.update({name: len(data) for name, data in metadata.items()})
    _check_sizes(sizes)
    digests = {}
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with zipfile.ZipFile(temporary, "w") as archive:
            for name, data in metadata.items():
                archive.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
            for name, path in files.items():
                data = path.read_bytes()
                if len(data) != sizes[name]:
                    raise OSError(f"File changed while exporting: {path.name}")
                check_image(data, name)
                archive.writestr(name, data)
                digests[path] = hashlib.sha256(data).hexdigest()
        if overwrite:
            os.replace(temporary, target)
        else:
            file_rename.move_file(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()
    return digests


def _members(archive):
    """Whitelists flat image and logo members before reading any data.

    Args:
        archive (ZipFile): Open archive.

    Returns:
        dict: Validated member names mapped to ZIP entries.
    """
    members = {}
    for info in archive.infolist():
        name = info.filename
        if (name in members or name != info.orig_filename or info.flag_bits & 1
                or stat.S_ISLNK(info.external_attr >> 16)
                or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
            raise ValueError(f"Unsupported or duplicate setup entry: {name}")
        if name not in METADATA:
            folder, separator, filename = name.partition("/")
            if folder not in ("images", "logos") or not separator:
                raise ValueError(f"Unexpected setup entry: {name}")
            file_rename.image_filename(filename)
            if folder == "logos" and not appearance.logo_filename(filename):
                raise ValueError("Custom logos must be PNG files.")
        members[name] = info
    if not set(METADATA).issubset(members):
        raise ValueError("This ZIP is missing Splash Manager setup files.")
    _check_sizes({name: info.file_size for name, info in members.items()})
    return members


def read_setup(source, staged, check_image):
    """Reads a validated archive into an empty temporary library for preview.

    Args:
        source (Path): ZIP selected by the user.
        staged (SplashManagerModel): Disposable profile sharing the local bundled artwork.
        check_image (callable): Validates encoded image bytes and their filename.

    Returns:
        tuple: Settings, counts and missing artwork names.
    """
    try:
        with zipfile.ZipFile(source) as archive:
            members = _members(archive)
            manifest, settings = (json.loads(archive.read(name).decode("utf-8")) for name in METADATA)
            if (not isinstance(manifest, dict) or manifest.get("format") != library.NAME
                    or type(manifest.get("version")) is not int or manifest["version"] != VERSION):
                raise ValueError("Unsupported Splash Manager setup format or version.")
            keys = validate_settings(settings)
            bundled = manifest.get("bundled", [])
            if not isinstance(bundled, list) or not all(
                    isinstance(key, str) and key.startswith("bundled/") for key in bundled):
                raise ValueError("Invalid package artwork list.")
            for key in bundled:
                file_rename.image_filename(key.split("/", 1)[1])
            keys.update(bundled)
            counts = {}
            for folder, field in (("images", "image_count"), ("logos", "logo_count")):
                counts[field] = sum(name.startswith(f"{folder}/") for name in members)
                if type(manifest.get(field)) is not int or manifest[field] != counts[field]:
                    raise ValueError(f"Unexpected number of {folder} in setup.")
            for name, info in members.items():
                if name in METADATA:
                    continue
                data = archive.read(info)
                check_image(data, name)
                path = staged.library_dir / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(data)
    except (zipfile.BadZipFile, zlib.error, EOFError, RecursionError, OverflowError) as error:
        raise ValueError("The setup ZIP is damaged or invalid.") from error
    missing = keys - set(staged.library()) - {library.ORIGINAL}
    logos = set(staged.logo_files())
    for style in settings["appearance"].values():
        name = style.get("custom_file")
        if name and name not in logos:
            missing.add(f"logos/{name}")
    return settings, counts, sorted(missing)
