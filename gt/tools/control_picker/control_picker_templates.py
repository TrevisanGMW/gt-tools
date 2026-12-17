"""
Control Picker Templates

Finds picker templates and the user folders of the tool. Package templates ship with gt-tools
(``control_picker/templates``). User templates (``prefs/control_picker_templates``) and user shapes
(``prefs/control_picker_shapes``) live in the gt-tools preferences folder, like the Batch Processor and
Auto Rigger resources.

This module is pure Python (no Maya, no Qt). The preferences folder is resolved lazily.
"""

import logging
import os

from gt.core.control_picker import picker_constants as core_constants
from gt.tools.control_picker import control_picker_constants as constants

logger = logging.getLogger(__name__)

TEMPLATE_SOURCE_PACKAGE = "package"
TEMPLATE_SOURCE_USER = "user"


def get_package_template_dir():
    """Gets the folder of the templates shipped with gt-tools.

    Returns:
        str: Folder path.
    """
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")


def get_prefs_dir():
    """Gets the gt-tools preferences folder (e.g. ".../Documents/maya/gt-tools/prefs").

    Returns:
        str: Normalized folder path, or "" when it cannot be resolved.
    """
    try:
        from gt.utils.system import get_maya_preferences_dir, get_system

        maya_preferences_dir = get_maya_preferences_dir(get_system())
    except Exception as error:
        logger.debug(f"Unable to resolve the Maya preferences folder: {error}")
        maya_preferences_dir = os.path.join(os.path.expanduser("~"), "Documents", "maya")
    if not maya_preferences_dir:
        return ""
    return os.path.normpath(os.path.join(maya_preferences_dir, "gt-tools", "prefs"))


def get_user_template_dir():
    """Gets the folder of the user templates (inside the gt-tools preferences). It is not created here.

    Returns:
        str: Folder path, or "" when the preferences folder cannot be resolved.
    """
    prefs_dir = get_prefs_dir()
    if not prefs_dir:
        return ""
    return os.path.join(prefs_dir, f"{constants.PREFS_NAME}_templates")


def get_default_shape_dir():
    """Gets the default folder of the user shapes (inside the gt-tools preferences). It is not created here.

    Returns:
        str: Folder path, or "" when the preferences folder cannot be resolved.
    """
    prefs_dir = get_prefs_dir()
    if not prefs_dir:
        return ""
    return os.path.join(prefs_dir, f"{constants.PREFS_NAME}_shapes")


def format_template_name(file_name):
    """Builds a display name from a template file name.

    Args:
        file_name (str): File name such as "Biped Body.picker" or "metahuman_face.picker".

    Returns:
        str: Display name such as "Biped Body" or "Metahuman Face".
    """
    base_name = os.path.splitext(os.path.basename(file_name))[0]
    if " " in base_name:
        return base_name
    return " ".join(word.capitalize() for word in base_name.replace("-", "_").split("_") if word)


def list_templates_in_dir(folder_path, source):
    """Lists the picker templates of a folder, sorted by display name.

    Args:
        folder_path (str): Folder to scan (missing folders return an empty list).
        source (str): TEMPLATE_SOURCE_PACKAGE or TEMPLATE_SOURCE_USER.

    Returns:
        list: Dictionaries {"name", "path", "source"}.
    """
    if not folder_path or not os.path.isdir(folder_path):
        return []
    templates = []
    for file_name in os.listdir(folder_path):
        if not file_name.lower().endswith(core_constants.PROJECT_EXTENSION):
            continue
        file_path = os.path.join(folder_path, file_name)
        if os.path.isfile(file_path):
            templates.append({"name": format_template_name(file_name), "path": file_path, "source": source})
    return sorted(templates, key=lambda template: template["name"].lower())


def list_package_templates():
    """Lists the templates shipped with gt-tools.

    Returns:
        list: Dictionaries {"name", "path", "source"}.
    """
    return list_templates_in_dir(get_package_template_dir(), TEMPLATE_SOURCE_PACKAGE)


def list_user_templates():
    """Lists the user templates.

    Returns:
        list: Dictionaries {"name", "path", "source"}.
    """
    return list_templates_in_dir(get_user_template_dir(), TEMPLATE_SOURCE_USER)


def build_user_template_path(template_name):
    """Builds the destination of a new user template.

    Args:
        template_name (str): Template name typed by the user.

    Returns:
        str: File path, or "" when the name is empty or the folder is unknown.
    """
    template_dir = get_user_template_dir()
    clean_name = "".join(character for character in str(template_name or "") if character not in '\\/:*?"<>|')
    clean_name = clean_name.strip().strip(".")
    if not template_dir or not clean_name:
        return ""
    return os.path.join(template_dir, f"{clean_name}{core_constants.PROJECT_EXTENSION}")
