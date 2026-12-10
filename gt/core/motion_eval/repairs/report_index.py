"""
Report index: loads evaluation reports written earlier and finds the one that belongs to a file.

Accepted sources:
    - a batch report (``{"files": [entry, ...]}``, batch_report.json),
    - a single-file report (``{"checks": [...], "source": "..."}``, <file>_report.json),
    - a JSON list of entries or reports,
    - a folder: every JSON report inside it (sub-folders included).

Single-file reports are complete (they include the resolved roles), so they win over batch entries
of the same file. Files are matched by full path, then by file name, then by name without extension.

    index = report_index.load_report_index("output/batch_report.json")
    entry = index.find("D:/takes/walk_042.ma")
"""

import json
import os

REPORT_FILE_SUFFIX = "_report.json"


def normalize_path_key(path):
    """Builds a comparable key for a full path.

    Args:
        path (str): File path.

    Returns:
        str: Normalized, case-folded absolute path ("" for empty paths).
    """
    if not path:
        return ""
    return os.path.normcase(os.path.normpath(os.path.abspath(str(path)))).replace("\\", "/")


def get_name_keys(path):
    """Builds the file name keys of a path.

    Args:
        path (str): File path or file name.

    Returns:
        tuple: (lowercase file name, lowercase name without extension).
    """
    name = os.path.basename(str(path or "").replace("\\", "/")).lower()
    return name, os.path.splitext(name)[0]


def is_report(data):
    """Checks whether JSON data looks like one file's report or batch entry.

    Args:
        data (object): Parsed JSON.

    Returns:
        bool: True for a dictionary with a list of checks.
    """
    return isinstance(data, dict) and isinstance(data.get("checks"), list)


def get_report_source(report, report_path=""):
    """Gets the file a report describes.

    Args:
        report (dict): Report or batch entry.
        report_path (str, optional): JSON file the report came from (fallback for the name).

    Returns:
        str: Source path or name.
    """
    source = report.get("source") or report.get("name") or ""
    if source:
        return str(source)
    file_name = os.path.basename(str(report_path or ""))
    if file_name.lower().endswith(REPORT_FILE_SUFFIX):
        return file_name[:-len(REPORT_FILE_SUFFIX)]
    return ""


class ReportIndex:
    """Reports of earlier evaluations, looked up by file."""

    def __init__(self):
        """Initializes an empty index."""
        self.entries = []
        self.by_path = {}
        self.by_name = {}
        self.by_stem = {}
        self.sources = []

    def add(self, report, report_path="", complete=False):
        """Adds one report or batch entry.

        Args:
            report (dict): Report or batch entry.
            report_path (str, optional): JSON file it came from.
            complete (bool, optional): True for full single-file reports, which replace batch entries.
        """
        source = get_report_source(report, report_path)
        record = {"source": source, "report": report, "report_path": report_path, "complete": bool(complete)}
        name_key, stem_key = get_name_keys(source)
        path_key = normalize_path_key(source) if os.path.dirname(source.replace("\\", "/")) else ""
        for table, key in ((self.by_path, path_key), (self.by_name, name_key), (self.by_stem, stem_key)):
            if not key:
                continue
            existing = table.get(key)
            if existing is None or (record["complete"] and not existing["complete"]):
                table[key] = record
        self.entries.append(record)

    def find_record(self, file_path):
        """Finds the record of a file.

        Args:
            file_path (str): File path.

        Returns:
            dict or None: {"source", "report", "report_path", "complete"}.
        """
        name_key, stem_key = get_name_keys(file_path)
        for table, key in ((self.by_path, normalize_path_key(file_path)), (self.by_name, name_key),
                           (self.by_stem, stem_key)):
            if key and key in table:
                return table[key]
        return None

    def find(self, file_path):
        """Finds the report of a file.

        Args:
            file_path (str): File path.

        Returns:
            dict or None: Report or batch entry.
        """
        record = self.find_record(file_path)
        return record["report"] if record else None

    def __len__(self):
        """Counts the loaded reports.

        Returns:
            int: Number of reports.
        """
        return len(self.entries)


def read_json(file_path):
    """Reads a JSON file.

    Args:
        file_path (str): Path.

    Returns:
        object: Parsed data.
    """
    with open(file_path, "r", encoding="utf-8") as stream:
        return json.load(stream)


def add_json_data(index, data, report_path):
    """Adds every report found in parsed JSON data.

    Args:
        index (ReportIndex): Index to fill.
        data (object): Parsed JSON.
        report_path (str): JSON file path.

    Returns:
        int: Number of reports added.
    """
    if isinstance(data, dict) and isinstance(data.get("files"), list):
        items, complete = data["files"], False
    elif is_report(data):
        items, complete = [data], True
    elif isinstance(data, list):
        items, complete = data, False
    else:
        return 0
    added = 0
    for item in items:
        if is_report(item):
            index.add(item, report_path, complete=complete and "roles" in item)
            added += 1
    return added


def list_json_files(folder_path):
    """Lists the JSON files of a folder and its sub-folders.

    Args:
        folder_path (str): Folder.

    Returns:
        list: Sorted file paths.
    """
    found = []
    for root, _, file_names in os.walk(folder_path):
        found.extend(os.path.join(root, name) for name in file_names if name.lower().endswith(".json"))
    return sorted(found)


def load_report_index(source_path):
    """Loads every report of a JSON file or folder.

    Args:
        source_path (str): JSON file or folder.

    Returns:
        ReportIndex: Loaded reports.

    Raises:
        IOError: When the path does not exist.
        ValueError: When a JSON file holds no report.
    """
    index = ReportIndex()
    if os.path.isdir(source_path):
        for file_path in list_json_files(source_path):
            try:
                add_json_data(index, read_json(file_path), file_path)
            except (ValueError, OSError):
                continue
        index.sources.append(source_path)
        return index
    if not os.path.isfile(source_path):
        raise IOError(f"Report file or folder not found: {source_path}")
    if not add_json_data(index, read_json(source_path), source_path):
        raise ValueError(f"No evaluation report found in: {source_path}")
    index.sources.append(source_path)
    return index
