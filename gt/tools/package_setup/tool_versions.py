"""Reads tool version declarations without importing the tools."""

import ast
from pathlib import Path
import tokenize

from gt.core.str import sanitize_maya_name


_PACKAGE_FIELDS = ("__version__", "__version_tuple__", "__version_suffix__")
_SCRIPT_FIELDS = ("SCRIPT_VERSION", "script_version", "SCRIPT_NAME", "script_name")
_LEGACY_PREFIX = "legacy_"


def _read_literals(source_path, fields):
    """Reads literal module-level assignments for the requested fields.

    Args:
        source_path (Path): Python source file.
        fields (tuple): Assignment names to look for.

    Returns:
        dict: Field names and their literal values.
    """
    try:
        with tokenize.open(source_path) as source_file:
            source = source_file.read()
        if not any(source.startswith(field) or f"\n{field}" in source for field in fields):
            return {}
        tree = ast.parse(source, filename=str(source_path))
    except (OSError, SyntaxError, UnicodeError, ValueError):
        return {}

    values = {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
        elif isinstance(statement, ast.AnnAssign):
            targets = [statement.target]
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name) and target.id in fields:
                try:
                    values[target.id] = ast.literal_eval(statement.value)
                except (ValueError, TypeError):
                    continue
    return values


def _read_package_version(source_path):
    """Reads a standard GT Tools version string or version tuple.

    Args:
        source_path (Path): Package initializer or standalone tool source.

    Returns:
        str or None: Declared version, if available.
    """
    fields = _read_literals(source_path, _PACKAGE_FIELDS)
    version = fields.get("__version__")
    if isinstance(version, str) and version.strip() and version != "?.?.?":
        return version

    parts = fields.get("__version_tuple__")
    suffix = fields.get("__version_suffix__", "")
    if isinstance(parts, tuple) and parts and all(type(part) is int for part in parts) and isinstance(suffix, str):
        return f"{'.'.join(str(part) for part in parts)}{suffix}"
    return None


def _read_legacy_script(source_path):
    """Reads a script's legacy display name and independently declared version.

    Args:
        source_path (Path): Python source file.

    Returns:
        tuple: Display name and version, each None when unavailable.
    """
    fields = _read_literals(source_path, _SCRIPT_FIELDS)
    name = fields.get("SCRIPT_NAME") or fields.get("script_name")
    version = fields.get("SCRIPT_VERSION") or fields.get("script_version")
    if not isinstance(name, str) or not name:
        name = None
    if not isinstance(version, str) or not version or version == "?.?.?":
        version = None
    return name, version


def get_tool_versions(tools_dir=None):
    """Discovers current tools and legacy tools by their package or module names.

    Args:
        tools_dir (Path, optional): Directory to scan. Defaults to the current GT Tools tools directory.

    Returns:
        tuple: Current and legacy version dictionaries, in that order.
    """
    tools_dir = Path(__file__).resolve().parents[1] if tools_dir is None else Path(tools_dir)
    current_versions = {}
    legacy_versions = {}
    for initializer in tools_dir.glob("*/__init__.py"):
        package_name = initializer.parent.name
        version = _read_package_version(initializer)
        if not package_name.startswith(_LEGACY_PREFIX):
            current_versions[package_name] = version
            continue

        label = sanitize_maya_name(package_name[len(_LEGACY_PREFIX):]).lower()
        legacy_versions[label] = version
        for source_path in initializer.parent.glob("*.py"):
            name, script_version = _read_legacy_script(source_path)
            if name and script_version and script_version != version:
                label = sanitize_maya_name(name, fallback_name=source_path.stem).lower()
                legacy_versions[label] = script_version

    for source_path in tools_dir.glob("*.py"):
        if source_path.stem == "__init__":
            continue
        version = _read_package_version(source_path)
        if source_path.stem.startswith(_LEGACY_PREFIX):
            name, script_version = _read_legacy_script(source_path)
            label = sanitize_maya_name(name, fallback_name=source_path.stem[len(_LEGACY_PREFIX):]).lower()
            legacy_versions[label] = version or script_version
        elif version:
            current_versions[source_path.stem] = version

    return current_versions, legacy_versions
