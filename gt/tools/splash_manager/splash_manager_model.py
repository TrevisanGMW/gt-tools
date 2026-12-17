"""Shared splash library, preferences and rotation. Importable without Maya or Qt."""

import json
import os
import random
import tempfile
from pathlib import Path

from gt.tools.splash_manager import splash_manager_appearance as appearance


NAME = "splash_manager"
BUNDLED = Path(__file__).with_name("default_images")
BUNDLED_ORDER = ("bundled/robot_workshop.png",)
ORIGINAL = "maya:original"
EXTENSIONS = (".png", ".jpg", ".jpeg")
MODES = ("Shuffle", "In Order", "Fixed Image")
CORNERS = ("Top Left", "Top Right", "Bottom Left", "Bottom Right")
LOGO_CORNERS = {"maya": "Top Left", "autodesk": "Bottom Right"}
MIN_ZOOM = 100
MAX_ZOOM = 200
MAX_ROTATION = 180
REPLACED_IMAGES = {
    "bundled/amber_orbit.png": "",
    "bundled/teal_heron.png": "bundled/robot_workshop.png",
}


def image_title(key, display_names=None):
    """Formats a source-qualified entry for display.

    Args:
        key (str): Library entry ID.
        display_names (dict, optional): User-defined titles keyed by library entry ID.

    Returns:
        str: Display title.
    """
    if key == ORIGINAL:
        return "Original Maya"
    if key.startswith("user/") and display_names and key in display_names:
        return display_names[key]
    stem = Path(key).stem
    return stem.replace("_", " ").title() if key.startswith("bundled/") else stem


def replace_artwork_ids(state, replacements):
    """Preserves playlist positions and choices when library entry IDs change.

    Args:
        state (dict): Loaded state to update in place.
        replacements (dict): Retired IDs mapped to current entries, or an empty string for removal.
    """
    settings = state["settings"]
    for field in ("order", "excluded"):
        settings[field] = list(filter(None, (replacements.get(key, key) for key in settings[field])))
    settings["fixed"] = replacements.get(settings["fixed"], settings["fixed"])
    for old, new in replacements.items():
        for field in ("appearance", "framing"):
            if old in settings[field]:
                value = settings[field].pop(old)
                if new:
                    settings[field][new] = value
    if "next" in state:
        state["next"] = replacements.get(state["next"], state["next"]) or ORIGINAL
    if "remaining" in state:
        state["remaining"] = list(filter(None, (replacements.get(key, key) for key in state["remaining"])))


def default_settings():
    """Returns a fresh set of initial settings.

    Returns:
        dict: Editable settings shared by every Maya version.
    """
    settings = dict(
        enabled=False, mode=MODES[0], original=False, package=True, order=[], excluded=[], fixed="",
        framing={}, display_names={}, appearance={},
    )
    return settings


def merge_image_edits(latest, baseline, draft):
    """Reapplies edits by image ID while preserving other sessions' saved values.

    Args:
        latest (dict): Most recently saved values by image ID.
        baseline (dict): Values when the user started editing.
        draft (dict): Current editor values.

    Returns:
        dict: Merged values by image ID.
    """
    merged = dict(latest)
    for key in baseline.keys() - draft.keys():
        merged.pop(key, None)
    merged.update({key: value for key, value in draft.items() if value != baseline.get(key)})
    return merged


def framing_values(framing):
    """Reads bounded pan and zoom values, including older pan-only entries.

    Args:
        framing (sequence): Saved horizontal position, vertical position and optional zoom.

    Returns:
        tuple: Horizontal and vertical percentages and zoom percentage.
    """
    values = framing if isinstance(framing, (list, tuple)) else ()
    limits = ((0, 100, 50), (0, 100, 50), (MIN_ZOOM, MAX_ZOOM, MIN_ZOOM))
    bounded = []
    for index, (minimum, maximum, default) in enumerate(limits):
        value = values[index] if index < len(values) else default
        bounded.append(max(minimum, min(maximum, value)) if isinstance(value, (int, float)) else default)
    return tuple(bounded)


def framing_rotation(framing):
    """Reads clockwise rotation from a framing entry, including older entries.

    Args:
        framing (sequence): Pan, optional zoom and optional rotation in degrees.

    Returns:
        int: Clockwise rotation between -180 and 180 degrees.
    """
    if isinstance(framing, (list, tuple)) and len(framing) > 3 and isinstance(framing[3], (int, float)):
        return round(max(-MAX_ROTATION, min(MAX_ROTATION, framing[3])))
    return 0


class SplashManagerModel:
    """Locates artwork and persists the shared rotation in the GT preferences directory."""

    def __init__(self, prefs_dir, maya_app_dir, bundled_dir=BUNDLED):
        """Defines paths without creating any user files.

        Args:
            prefs_dir (str or Path): Shared GT-Tools preferences directory.
            maya_app_dir (str or Path): Maya's unversioned user application directory.
            bundled_dir (str or Path): Packaged artwork directory.
        """
        self.file = Path(prefs_dir) / f"{NAME}.json"
        self.library_dir = Path(prefs_dir) / NAME
        self.user_dir = self.library_dir / "images"
        self.logo_dir = self.library_dir / "logos"
        self.icons = Path(maya_app_dir) / "prefs" / "icons"
        self.bundled_dir = Path(bundled_dir)

    def library(self, order=()):
        """Discovers images directly in the bundled and user folders.

        Args:
            order (iterable): Saved source-qualified image IDs in playlist order.

        Returns:
            dict: Ordered mapping of stable image IDs to their files.
        """
        entries = {}
        for source, folder in (("bundled", self.bundled_dir), ("user", self.user_dir)):
            if folder.is_dir():
                for path in sorted(folder.iterdir(), key=lambda item: item.name.casefold()):
                    if path.suffix.lower() in EXTENSIONS and path.is_file():
                        entries[f"{source}/{path.name}"] = path
        return {key: entries[key] for key in (*order, *BUNDLED_ORDER, *entries) if key in entries}

    def logo_files(self):
        """Lists reusable custom PNGs in the dedicated preference subfolder.

        Returns:
            list: Available filenames in display order.
        """
        if not self.logo_dir.is_dir() or self.logo_dir.resolve() != self.file.parent.resolve() / NAME / "logos":
            return []
        return sorted((path.name for path in self.logo_dir.iterdir()
                       if appearance.logo_filename(path.name) and not path.is_symlink() and path.is_file()),
                      key=str.casefold)

    def read(self, persist_upgrade=False):
        """Reads current settings and rotation data after obtaining a write lock for edits.

        Args:
            persist_upgrade (bool): Commit a legacy logo migration while the caller holds the profile lock.

        Returns:
            dict: Saved state, or defaults for a new library.
        """
        try:
            with self.file.open(encoding="utf-8") as stream:
                state = json.load(stream)
        except FileNotFoundError:
            state = {}
        if not isinstance(state, dict):
            raise ValueError(f"Invalid splash settings in {self.file}")
        saved = state.get("settings", {})
        state["settings"] = dict(default_settings(), **saved)
        if not isinstance(state["settings"]["appearance"], dict):
            state["settings"]["appearance"] = {}
        legacy_logos = any(f"{brand}_logo_corner" in saved or f"show_{brand}_logo" in saved for brand in LOGO_CORNERS)
        if legacy_logos:
            appearance.migrate_global_logos(state["settings"], self.library())
        names = state["settings"]["display_names"]
        state["settings"]["display_names"] = {key: name for key, name in names.items() if key.startswith("user/")}
        replace_artwork_ids(state, {
            "bundled/topology_nautilus.png": "",
            "bundled/neon_blockout.png": "",
            "bundled/dragon_sculpt.png": "",
        })
        if legacy_logos and persist_upgrade:
            self.write(state)
        return state

    def write(self, state):
        """Publishes one complete preferences file, including the ownership journal.

        Args:
            state (dict): Settings and rotation data to commit under the writer lock.
        """
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.file.parent, delete=False) as stream:
            temp_path = Path(stream.name)
        try:
            temp_path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(temp_path, self.file)
        finally:
            if temp_path.exists():
                temp_path.unlink()

    def detach_custom(self, key, entries, settings):
        """Removes a confirmed custom entry from playback before its file is deleted.

        Args:
            key (str): Confirmed library entry ID.
            entries (dict): Discovered entries for this update.
            settings (dict): Saved configuration being updated under the writer lock.

        Returns:
            Path: Managed file inside the user artwork directory.
        """
        path = entries.get(key)
        if (not path or not key.startswith("user/") or path.is_symlink()
                or path.parent.resolve() != self.file.parent.resolve() / NAME / "images"):
            raise ValueError("Only a custom image in this library can be deleted.")
        del entries[key]
        for field in ("order", "excluded"):
            settings[field] = [entry for entry in settings[field] if entry != key]
        settings["framing"].pop(key, None)
        settings["appearance"].pop(key, None)
        settings["display_names"].pop(key, None)
        if settings["fixed"] == key:
            settings["fixed"] = ""
        return path


def visible_keys(settings, library):
    """Orders the artwork and optional native Maya entry for the list and playback.

    Args:
        settings (dict): Current playlist settings.
        library (dict): Discovered artwork.

    Returns:
        list: Visible entry IDs in display order.
    """
    entries = {key: None for key in library if settings["package"] or not key.startswith("bundled/")}
    if settings["original"]:
        entries[ORIGINAL] = None
    return list(dict.fromkeys(key for key in (*settings["order"], *entries) if key in entries))


def eligible_keys(settings, library):
    """Gets the checked entries used by playback.

    Args:
        settings (dict): Current playlist settings.
        library (dict): Discovered artwork.

    Returns:
        list: Playable IDs in display order.
    """
    return [key for key in visible_keys(settings, library) if key not in settings["excluded"]]


def activation_issue(settings, library):
    """Explains why activation is unavailable.

    Args:
        settings (dict): Current playlist settings.
        library (dict): Available artwork.

    Returns:
        str: User-facing reason, empty for valid settings.
    """
    choices = eligible_keys(settings, library)
    if not any(key != ORIGINAL for key in choices):
        if not settings["package"]:
            return "Import and check a custom image, or turn on Include Package Images."
        return "Check a package or custom image to use a custom splash."
    if settings["mode"] == "Fixed Image" and settings["fixed"] not in choices:
        return "Choose a checked image in the Fixed Image selector."
    return ""


def rotation_preview(settings, library, prepared="", remaining=()):
    """Simulates playback until every eligible entry has appeared.

    Args:
        settings (dict): Draft settings.
        library (dict): Available artwork.
        prepared (str): Currently prepared entry when previewing the active playlist.
        remaining (sequence): Unplayed entries in the active shuffle bag.

    Returns:
        list: Image IDs to play in the preview.
    """
    choices = eligible_keys(settings, library)
    if not choices:
        return []
    if settings["mode"] == "Fixed Image":
        return [settings["fixed"]] if settings["fixed"] in choices else []
    result = [prepared] if prepared in choices else []
    previous = prepared
    missing = set(choices).difference(result)
    while missing:
        previous, remaining = choose_next(settings, library, previous, remaining)
        result.append(previous)
        missing.discard(previous)
    return result


def choose_next(settings, library, previous, remaining):
    """Chooses the next shared entry and updates the shuffle bag.

    Args:
        settings (dict): Editable settings.
        library (dict): Ordered mapping of valid source IDs to files.
        previous (str): Last prepared entry.
        remaining (list): Unplayed IDs from this shuffle cycle.

    Returns:
        tuple: Selected ID and remaining shuffle bag.
    """
    choices = eligible_keys(settings, library)
    if not choices:
        return ORIGINAL, []
    if settings["mode"] == "Fixed Image":
        return settings["fixed"] if settings["fixed"] in choices else ORIGINAL, []
    if settings["mode"] == "In Order":
        index = choices.index(previous) + 1 if previous in choices else 0
        return choices[index % len(choices)], []
    bag = [key for key in remaining if key in choices]
    if not bag:
        bag = choices[:]
        random.shuffle(bag)
        if len(bag) > 1 and bag[-1] == previous:
            bag[0], bag[-1] = bag[-1], bag[0]
    return bag.pop(), bag
