"""Path templates for MetaHuman Manager, in dependency order."""

import os
import re

DESCRIPTIONS = {
    "home-dir": "Home folder of the signed-in user. Independent of the character.",
    "desktop-dir": "Desktop folder reported by the operating system. It can be redirected.",
    "rig-project-dir": "Rig project folder supplied by Auto Rigger. Empty for a standalone launch.",
    "custom-dir": "Your saved root folder. Set Custom Directory in Preferences.",
    "export-dir": "Character folder containing the original DCC export, including head.dna and body.dna.",
    "export-parent-dir": "One folder above the DCC export. The default package is created here.",
    "export-grandparent-dir": "Two folders above the DCC export. Useful for adjacent export and rig folders.",
    "character-name": "Filename-safe name from the export for package builds or the loaded package for rigs.",
    "package-dir": "Character package destination or existing package selected on Character.",
    "package-parent-dir": "One folder above the character package. The default standalone rig is written here.",
}
ROOTS = ("home-dir", "desktop-dir", "rig-project-dir")
INPUTS = (*ROOTS, "custom-dir")
OUTPUTS = (*INPUTS, "export-dir", "export-parent-dir", "export-grandparent-dir", "character-name")
ALLOWED = {
    "custom": ROOTS,
    "setup": INPUTS,
    "export": INPUTS,
    "package": OUTPUTS,
    "project": (*OUTPUTS, "package-dir", "package-parent-dir"),
}
TOKEN = re.compile(r"\{([^{}]+)\}")


def parent(path):
    """Gets a parent without resolving an empty path.

    Args:
        path (str): Directory.

    Returns:
        str: Parent or empty string.
    """
    return os.path.dirname(os.path.normpath(path)) if path else ""


def context(project="", custom="", export="", character="", package="", desktop=""):
    """Collects available template values.

    Args:
        project (str): Auto Rigger folder.
        custom (str): Custom folder template.
        export (str): DCC folder.
        character (str): Safe character name.
        package (str): Package folder.
        desktop (str): Platform desktop location.

    Returns:
        dict: Token names and their concrete values.
    """
    home = os.path.expanduser("~")
    values = {
        "home-dir": home,
        "desktop-dir": desktop or os.path.join(home, "Desktop"),
        "rig-project-dir": project,
        "custom-dir": "",
        "export-dir": export,
        "export-parent-dir": parent(export),
        "export-grandparent-dir": parent(parent(export)),
        "character-name": character,
        "package-dir": package,
        "package-parent-dir": parent(package),
    }
    try:
        values["custom-dir"] = resolve(custom, values, "custom")
    except ValueError:
        pass
    return values


def resolve(template, values, role, validate_only=False):
    """Expands a path using only upstream variables to prevent cycles.

    Args:
        template (str): User input.
        values (dict): Resolved variables.
        role (str): Destination field.
        validate_only (bool): Allow missing upstream values in default templates.

    Returns:
        str: Absolute path or empty for an unset field.

    Raises:
        ValueError: Invalid template or missing variable.
    """
    def substitute(match):
        """Checks a single token.

        Args:
            match (re.Match): Token match.

        Returns:
            str: Variable value.
        """
        key = match.group(1)
        if key not in DESCRIPTIONS:
            raise ValueError(f"Unknown variable {match.group()}.")
        if key not in ALLOWED[role]:
            raise ValueError(f"{match.group()} cannot be used in the {role} path.")
        if key != "character-name" and match.start() != 0:
            raise ValueError("A directory variable must start the path.")
        if not values.get(key):
            if validate_only:
                return "character" if key == "character-name" else os.path.expanduser("~")
            raise ValueError(f"{match.group()} unavailable. {DESCRIPTIONS[key]}.")
        return values[key]

    if not template.strip():
        return ""
    path = TOKEN.sub(substitute, template.strip())
    if "{" in path or "}" in path or not os.path.isabs(path) or (os.name == "nt" and not os.path.splitdrive(path)[0]):
        raise ValueError("Use an absolute path or a directory variable.")
    if os.name == "nt" and any(symbol in os.path.splitdrive(path)[1] for symbol in '<>:"|?*'):
        raise ValueError("Path contains invalid Windows filename characters.")
    return os.path.normpath(path)


def shorten(path, values, role):
    """Finds the shortest equivalent upstream directory template.

    Args:
        path (str): Concrete absolute path.
        values (dict): Variable context.
        role (str): Field name.

    Returns:
        str: Compact path with the same resolved location.
    """
    options = [path]
    for key in ALLOWED[role]:
        root = values.get(key)
        if not root or key == "character-name" or not os.path.isabs(root):
            continue
        try:
            suffix = os.path.relpath(path, root)
        except ValueError:
            continue
        if suffix == os.pardir or suffix.startswith(os.pardir + os.sep):
            continue
        token = f"{{{key}}}"
        options.append(token if suffix == "." else f"{token}/{suffix.replace(os.sep, '/')}")
    return min(options, key=len)


def existing_folder(path):
    """Finds an existing directory for browsing.

    Args:
        path (str): Resolved path.

    Returns:
        str: Closest existing folder or home.
    """
    while path and not os.path.isdir(path):
        if parent(path) == path:
            break
        path = parent(path)
    return path if os.path.isdir(path) else os.path.expanduser("~")
