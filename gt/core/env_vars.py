"""Import-safe helpers for finding where environment-variable tokens are used.

Tools describe their data as a list of "sources". Each source is a dictionary
with the following keys:

    kind (str): Source category, such as "task", "module", "variable", or "project".
    id (str): Stable identifier used to navigate back to the source.
    label (str): User-facing name of the source.
    enabled (bool, optional): Whether the source is active. Defaults to True.
    data (object): JSON-compatible data scanned for tokens.
    defines (str, optional): Token key defined by this source. References found in
        a defining source make that token depend on the referenced tokens, which is
        used to report indirect uses.

References are returned as plain dictionaries so they remain easy to test,
serialize, and display.
"""

import importlib
import json
import logging
import ntpath
import os
import re

TOKEN_PATTERN = re.compile(r"\{([a-zA-Z0-9_-]+)\}")
SNIPPET_MAX_LENGTH = 160
MAX_RESOLVE_PASSES = 10

logger = logging.getLogger(__name__)


def strip_token_braces(token):
    """Removes surrounding whitespace and braces from a token.

    Args:
        token (str): Braced or unbraced token.

    Returns:
        str: Token key without braces.
    """
    return str(token or "").strip().strip("{}")


def build_code_access_pattern(code_names):
    """Builds a pattern that finds dictionary-style token access in code.

    Matches expressions such as ``env["output-dir"]`` and ``env.get('output-dir')``.

    Args:
        code_names (list, tuple): Names of variables exposing tokens in code.

    Returns:
        re.Pattern or None: Compiled pattern, or None when no names are provided.
    """
    names = [re.escape(name) for name in code_names or () if name]
    if not names:
        return None
    joined_names = "|".join(names)
    return re.compile(
        rf"\b(?:{joined_names})\s*(?:\[\s*|\.get\(\s*)(['\"])([a-zA-Z0-9_-]+)\1"
    )


def iter_text_fields(data, field_path=""):
    """Yields every string stored in nested JSON-compatible data.

    Args:
        data (object): Dictionary, list, tuple, string, or other value.
        field_path (str, optional): Path of ``data`` inside its source.

    Yields:
        tuple: Field path (str) and text value (str).
    """
    if isinstance(data, str):
        yield field_path, data
    elif isinstance(data, dict):
        for key, value in data.items():
            child_path = f"{field_path}.{key}" if field_path else str(key)
            for item in iter_text_fields(value, child_path):
                yield item
    elif isinstance(data, (list, tuple)):
        for index, value in enumerate(data):
            for item in iter_text_fields(value, f"{field_path}[{index}]"):
                yield item


def build_snippet(text, start_index):
    """Gets the trimmed line containing a match.

    Args:
        text (str): Full field text.
        start_index (int): Character index of the match.

    Returns:
        str: Single-line snippet around the match.
    """
    line_start = text.rfind("\n", 0, start_index) + 1
    line_end = text.find("\n", start_index)
    if line_end < 0:
        line_end = len(text)
    raw_line = text[line_start:line_end]
    line_text = raw_line.strip()
    if len(line_text) <= SNIPPET_MAX_LENGTH:
        return line_text
    leading_whitespace = len(raw_line) - len(raw_line.lstrip())
    match_offset = start_index - line_start - leading_whitespace
    window_start = max(0, match_offset - SNIPPET_MAX_LENGTH // 2)
    snippet = line_text[window_start:window_start + SNIPPET_MAX_LENGTH]
    prefix = "..." if window_start > 0 else ""
    suffix = "..." if window_start + SNIPPET_MAX_LENGTH < len(line_text) else ""
    return f"{prefix}{snippet}{suffix}"


def find_tokens_in_text(text, normalize_key=None, code_pattern=None):
    """Finds token keys used in a string.

    Args:
        text (str): Text to scan.
        normalize_key (callable, optional): Converts a raw token key to the key
            used by the tool. Defaults to removing braces only.
        code_pattern (re.Pattern, optional): Pattern from ``build_code_access_pattern``.

    Returns:
        list: Tuples of (key, first_index, count) in first-use order.
    """
    normalize_key = normalize_key or strip_token_braces
    found_tokens = {}
    raw_matches = [(match.group(1), match.start()) for match in TOKEN_PATTERN.finditer(text)]
    if code_pattern is not None:
        raw_matches.extend(
            (match.group(2), match.start()) for match in code_pattern.finditer(text)
        )
    for raw_key, start_index in sorted(raw_matches, key=lambda raw_match: raw_match[1]):
        key = normalize_key(raw_key)
        if not key:
            continue
        if key in found_tokens:
            found_tokens[key][1] += 1
        else:
            found_tokens[key] = [start_index, 1]
    return [(key, values[0], values[1]) for key, values in found_tokens.items()]


def find_direct_references(sources, normalize_key=None, code_names=()):
    """Finds every direct token use in the provided sources.

    Args:
        sources (list): Source dictionaries described in this module docstring.
        normalize_key (callable, optional): Converts raw token keys to tool keys.
        code_names (list, tuple, optional): Code variable names that expose tokens,
            such as ``("env",)``.

    Returns:
        list: Reference dictionaries with token, source, field, line, count, and snippet data.
    """
    code_pattern = build_code_access_pattern(code_names)
    references = []
    for source in sources or []:
        for field_path, text in iter_text_fields(source.get("data")):
            for key, start_index, count in find_tokens_in_text(
                text, normalize_key=normalize_key, code_pattern=code_pattern
            ):
                references.append(
                    {
                        "token": key,
                        "source_kind": source.get("kind", ""),
                        "source_id": source.get("id", ""),
                        "source_label": source.get("label", ""),
                        "enabled": bool(source.get("enabled", True)),
                        "defines": source.get("defines") or "",
                        "field": field_path,
                        "line": text.count("\n", 0, start_index) + 1,
                        "count": count,
                        "snippet": build_snippet(text, start_index),
                        "via": [],
                    }
                )
    return references


def find_indirect_references(direct_references):
    """Finds uses that reach a token through variables that reference it.

    For example, when ``{output-dir}`` is defined as ``{project-dir}/out`` and a task
    uses ``{output-dir}``, that task indirectly uses ``{project-dir}`` via
    ``output-dir``. Chains are followed with a loop guard.

    Args:
        direct_references (list): References returned by ``find_direct_references``.

    Returns:
        list: Indirect reference dictionaries whose ``via`` lists the variable chain.
    """
    dependents_by_token = {}
    uses_by_token = {}
    for reference in direct_references:
        defined_key = reference.get("defines")
        if defined_key:
            dependents = dependents_by_token.setdefault(reference["token"], [])
            if defined_key not in dependents and defined_key != reference["token"]:
                dependents.append(defined_key)
        else:
            uses_by_token.setdefault(reference["token"], []).append(reference)

    indirect_references = []
    for token in list(dependents_by_token):
        visited_keys = {token}
        pending_chains = [[dependent] for dependent in dependents_by_token[token]]
        while pending_chains:
            chain = pending_chains.pop(0)
            variable_key = chain[-1]
            if variable_key in visited_keys:
                continue
            visited_keys.add(variable_key)
            for reference in uses_by_token.get(variable_key, []):
                indirect_reference = dict(reference)
                indirect_reference["token"] = token
                indirect_reference["via"] = list(chain)
                indirect_references.append(indirect_reference)
            for dependent in dependents_by_token.get(variable_key, []):
                if dependent not in visited_keys:
                    pending_chains.append(chain + [dependent])
    return indirect_references


def find_references(sources, normalize_key=None, code_names=()):
    """Finds direct and indirect token uses grouped by token key.

    Args:
        sources (list): Source dictionaries described in this module docstring.
        normalize_key (callable, optional): Converts raw token keys to tool keys.
        code_names (list, tuple, optional): Code variable names that expose tokens.

    Returns:
        dict: Token key (str) mapped to a list of reference dictionaries. Direct
            references come first, followed by indirect ones, each in source order.
    """
    direct_references = find_direct_references(
        sources, normalize_key=normalize_key, code_names=code_names
    )
    references_by_token = {}
    for reference in direct_references + find_indirect_references(direct_references):
        references_by_token.setdefault(reference["token"], []).append(reference)
    return references_by_token


def summarize_references(references, kind_labels=None):
    """Builds a short, user-facing summary for a token's references.

    Args:
        references (list): References for one token.
        kind_labels (dict, optional): Source kind mapped to (singular, plural) labels.

    Returns:
        str: Summary such as "2 tasks, 1 variable (+3 indirect)", or "" when unused.
    """
    kind_labels = kind_labels or {}
    direct_sources = {}
    indirect_sources = set()
    for reference in references or []:
        source_key = (
            reference.get("source_kind"),
            reference.get("source_id"),
            reference.get("defines"),
        )
        if reference.get("via"):
            indirect_sources.add(source_key)
        else:
            direct_sources.setdefault(reference.get("source_kind"), set()).add(source_key)

    parts = []
    for kind, kind_sources in direct_sources.items():
        singular, plural = kind_labels.get(kind, ("reference", "references"))
        count = len(kind_sources)
        parts.append(f"{count} {singular if count == 1 else plural}")
    summary = ", ".join(parts)
    if indirect_sources:
        indirect_text = f"{len(indirect_sources)} indirect"
        summary = f"{summary} (+{indirect_text})" if summary else indirect_text
    return summary


def normalize_key(key):
    """Normalizes a variable key to its stored form.

    Braces and surrounding whitespace are removed, underscores become hyphens,
    and the result is lowercase. For example ``{Project_Dir}`` becomes ``project-dir``.

    Args:
        key (str): Variable key with or without braces.

    Returns:
        str: Normalized key.
    """
    return strip_token_braces(key).replace("_", "-").lower()


def format_key(key):
    """Formats a variable key using the braced token syntax.

    Args:
        key (str): Variable key with or without braces.

    Returns:
        str: Braced token, such as ``{project-dir}``.
    """
    return "{" + normalize_key(key) + "}"


def is_valid_variable_name(name):
    """Checks whether a custom variable name can be used as a token.

    Args:
        name (str): Name with or without braces.

    Returns:
        bool: True when the name only uses letters, digits, hyphens and underscores.
    """
    key = strip_token_braces(name)
    return bool(key) and bool(TOKEN_PATTERN.fullmatch("{" + key + "}"))


def resolve_template(template, variables, max_passes=MAX_RESOLVE_PASSES):
    """Replaces ``{token}`` occurrences with values from a variable dictionary.

    Resolution runs several passes so values that contain other tokens are expanded too.
    Unknown tokens are kept as written so they remain visible to the user.

    Args:
        template (str): Text that may contain tokens.
        variables (dict): Values keyed by normalized token names (no braces).
        max_passes (int, optional): Maximum number of nested expansion passes.

    Returns:
        str: Resolved text. None becomes an empty string.
    """
    if template is None:
        return ""
    resolved_text = str(template)
    normalized_variables = {normalize_key(key): value for key, value in (variables or {}).items()}

    def replace_token(match):
        """Replaces one token match.

        Args:
            match (re.Match): Regex match for a token.

        Returns:
            str: Replacement text, or the original token when unknown.
        """
        key = normalize_key(match.group(1))
        if key not in normalized_variables:
            return match.group(0)
        value = normalized_variables.get(key)
        return "" if value is None else str(value)

    for _ in range(max(1, int(max_passes))):
        new_text = TOKEN_PATTERN.sub(replace_token, resolved_text)
        if new_text == resolved_text:
            break
        resolved_text = new_text
    return resolved_text


def find_unresolved_tokens(text, variables=None):
    """Lists tokens in a text that have no value in the given variables.

    Args:
        text (str): Text to scan.
        variables (dict, optional): Known values keyed by normalized names.

    Returns:
        list: Normalized keys that are not defined, in order of appearance, without duplicates.
    """
    known_keys = {normalize_key(key) for key in (variables or {})}
    unresolved_keys = []
    for match in TOKEN_PATTERN.finditer(str(text or "")):
        key = normalize_key(match.group(1))
        if key not in known_keys and key not in unresolved_keys:
            unresolved_keys.append(key)
    return unresolved_keys


def evaluate_python_query(query, variables=None, extra_namespace=None):
    """Evaluates a single Python expression used as a variable value.

    The expression can read previously resolved values through ``env`` (a dictionary with
    unbraced keys) and has ``json`` and ``import_module`` available. ``cmds`` is available
    when running inside Maya and is None otherwise. Maya is never initialized here.

    Args:
        query (str): Python expression, such as ``cmds.ls(selection=True)``.
        variables (dict, optional): Values exposed as ``env``.
        extra_namespace (dict, optional): Extra names exposed to the expression.

    Returns:
        object: Expression result.

    Raises:
        Exception: Any error raised by the expression.
    """
    query_namespace = {
        "cmds": _get_maya_cmds_if_loaded(),
        "env": dict(variables or {}),
        "json": json,
        "import_module": importlib.import_module,
    }
    query_namespace.update(extra_namespace or {})
    return eval(str(query or "").strip(), query_namespace, query_namespace)


def _get_maya_cmds_if_loaded():
    """Gets maya.cmds only when Maya is already available.

    Returns:
        module or None: maya.cmds when importable, otherwise None.
    """
    try:
        import maya.cmds as cmds

        return cmds
    except Exception:
        return None


def resolve_custom_variables(
    definitions, base_variables=None, query_evaluator=None, raise_errors=False, extra_namespace=None
):
    """Resolves custom variable definitions in order.

    Each definition is ``{"value": str, "query": bool}``. Literal values may reference earlier
    variables with ``{token}`` syntax. Query values are Python expressions evaluated with
    ``query_evaluator`` and can read earlier values through ``env``. Failed queries are logged
    and resolve to an empty string unless ``raise_errors`` is True.

    Args:
        definitions (dict): Definitions keyed by variable name, in resolution order.
        base_variables (dict, optional): Built-in values available to every definition.
        query_evaluator (callable, optional): Function ``(query, variables, extra_namespace)``.
            Defaults to ``evaluate_python_query``.
        raise_errors (bool, optional): Whether query errors are raised instead of logged.
        extra_namespace (dict, optional): Extra names exposed to queries.

    Returns:
        dict: Resolved custom values keyed by normalized name.
    """
    query_evaluator = query_evaluator or evaluate_python_query
    available_variables = {normalize_key(key): value for key, value in (base_variables or {}).items()}
    resolved_variables = {}
    for name, definition in (definitions or {}).items():
        key = normalize_key(name)
        if not key:
            continue
        definition = definition if isinstance(definition, dict) else {"value": definition, "query": False}
        raw_value = definition.get("value", "")
        if definition.get("query"):
            try:
                value = query_evaluator(raw_value, available_variables, extra_namespace)
            except Exception as error:
                if raise_errors:
                    raise
                logger.warning(f'Unable to evaluate variable "{format_key(key)}". Issue: {error}')
                value = ""
        else:
            value = resolve_template(raw_value, available_variables)
        resolved_variables[key] = value
        available_variables[key] = value
    return resolved_variables


def collapse_path(path, variables, preferred_keys):
    """Replaces the start of an absolute path with the most specific matching token.

    Keys are tested in the given order, and the first variable whose folder contains the path
    wins. Paths outside every folder are returned unchanged (normalized to forward slashes).

    Args:
        path (str): Absolute file or folder path.
        variables (dict): Folder values keyed by normalized token names.
        preferred_keys (list): Token keys to try, most specific first.

    Returns:
        str: Tokenized path such as ``{project-dir}/images/body.png``, or the original path.
    """
    if not path:
        return ""
    normalized_path = str(path).replace("\\", "/")
    comparable_path = _get_comparable_path(normalized_path)
    for key in preferred_keys or []:
        folder = (variables or {}).get(normalize_key(key))
        if not folder:
            continue
        normalized_folder = str(folder).replace("\\", "/").rstrip("/")
        comparable_folder = _get_comparable_path(normalized_folder)
        if comparable_path == comparable_folder:
            return format_key(key)
        if comparable_path.startswith(comparable_folder + "/"):
            remainder = normalized_path[len(normalized_folder) + 1 :]
            return f"{format_key(key)}/{remainder}"
    return normalized_path


def _get_comparable_path(path):
    """Builds a case-insensitive comparable form of a path on Windows-style paths.

    Args:
        path (str): Path using forward slashes.

    Returns:
        str: Path normalized for prefix comparison.
    """
    normalized_path = ntpath.normpath(path).replace("\\", "/") if path else ""
    if os.name == "nt" or (len(normalized_path) > 1 and normalized_path[1] == ":"):
        return normalized_path.lower().rstrip("/")
    return normalized_path.rstrip("/")
