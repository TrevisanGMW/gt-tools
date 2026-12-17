"""Per-image splash appearance settings shared by the editor and startup renderer."""

from copy import deepcopy
from pathlib import PureWindowsPath


POSITIONS = {
    "Top Left": (0, 0), "Top Center": (50, 0), "Top Right": (100, 0),
    "Middle Left": (0, 50), "Center": (50, 50), "Middle Right": (100, 50),
    "Bottom Left": (0, 100), "Bottom Center": (50, 100), "Bottom Right": (100, 100),
}
DEFAULT_SOFTNESS = 50
DEFAULT_SHADOW_SOFTNESS = 25
MIN_LOGO_SIZE = 25
MAX_LOGO_SIZE = 200
DEFAULT_POSITIONS = {"maya": "Top Left", "autodesk": "Bottom Right", "custom": "Bottom Left"}


def percent(value, default=0):
    """Bounds a saved numeric percentage.

    Args:
        value (int): Requested percentage.
        default (int): Fallback for invalid settings.

    Returns:
        int: Percentage between zero and one hundred.
    """
    return round(max(0, min(100, value))) if isinstance(value, (int, float)) else default


def logo_filename(name):
    """Checks a portable PNG filename from preferences or the file picker.

    Args:
        name (str): Candidate filename relative to the logo library.

    Returns:
        str: Valid basename or an empty string.
    """
    if not isinstance(name, str) or not name or ":" in name or "\x00" in name:
        return ""
    path = PureWindowsPath(name)
    return name if path.name == name and path.suffix.lower() == ".png" else ""


def image_appearance(settings, key):
    """Resolves independent, editable values for one managed splash.

    Args:
        settings (dict): Current preferences or legacy global logo settings.
        key (str): Source-qualified image identifier.

    Returns:
        dict: Vignette strength, custom logo filename and logo configurations.
    """
    stored = settings.get("appearance", {}).get(key, {})
    if not isinstance(stored, dict):
        stored = {}
    result = {"vignette": percent(stored.get("vignette")),
              "softness": percent(stored.get("softness"), DEFAULT_SOFTNESS),
              "custom_file": logo_filename(stored.get("custom_file"))}
    for brand, default in DEFAULT_POSITIONS.items():
        logo = stored.get(brand, {})
        if not isinstance(logo, dict):
            logo = {}
        position = logo.get("position", settings.get(f"{brand}_logo_corner", default))
        if isinstance(position, (list, tuple)) and len(position) == 2:
            position = [percent(value, 50) for value in position]
        elif not isinstance(position, str) or position not in POSITIONS:
            position = default
        result[brand] = {"enabled": bool(logo.get("enabled", settings.get(f"show_{brand}_logo", False))),
                         "position": position}
        if logo.get("shadow"):
            result[brand]["shadow"] = True
        size = logo.get("size", 100)
        if isinstance(size, (int, float)) and size != 100:
            result[brand]["size"] = round(max(MIN_LOGO_SIZE, min(MAX_LOGO_SIZE, size)))
        softness = percent(logo.get("shadow_softness"), DEFAULT_SHADOW_SOFTNESS)
        if softness != DEFAULT_SHADOW_SOFTNESS:
            result[brand]["shadow_softness"] = softness
    return result


def detach_logo(settings, filename):
    """Clears references to a deleted shared logo while retaining all other adjustments.

    Args:
        settings (dict): Saved or draft settings to update.
        filename (str): Managed logo filename.
    """
    for style in settings["appearance"].values():
        if style.get("custom_file") == filename:
            style["custom_file"] = ""
            style.setdefault("custom", {})["enabled"] = False


def migrate_global_logos(settings, entries):
    """Copies the previous library-wide choices to the images present at upgrade.

    Args:
        settings (dict): Saved preferences to upgrade in place.
        entries (iterable): Existing managed image IDs.
    """
    appearance = image_appearance(settings, "")
    if appearance != image_appearance({}, ""):
        for key in entries:
            settings["appearance"].setdefault(key, deepcopy(appearance))
    for brand in ("maya", "autodesk"):
        settings.pop(f"show_{brand}_logo", None)
        settings.pop(f"{brand}_logo_corner", None)
