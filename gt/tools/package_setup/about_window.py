"""Displays GT Tools version and troubleshooting information."""

import platform

from gt import __version__
from gt.core import session as core_session
from gt.core import version as core_version
from gt.tools.package_setup.tool_versions import get_tool_versions
from gt.ui import qt_import as ui_qt
from gt.ui import qt_utils
from gt.ui.resource_library import Icon
from gt.utils.request import open_url_in_browser


ABOUT_TEXT = (
    "GT Tools is a free collection of Python scripts for Autodesk Maya designed to automate repetitive tasks, "
    "streamline workflows, and extend Maya’s native capabilities. Tools are accessible through a dedicated GT Tools "
    "menu organized into categories including modeling, rigging, and utilities, or they can be called directly via "
    "Python for custom pipeline integration. Developed by Guilherme Trevisan and provided as is."
)


def build_support_details(tool_name=None, tool_version=None, include_tool_versions=True):
    """Collects version and environment details for troubleshooting.

    Args:
        tool_name (str, optional): Display name of the tool that opened About.
        tool_version (str, optional): Version of that tool.
        include_tool_versions (bool): Include the package-wide tool lists.

    Returns:
        str: Plain text that can be pasted into a support report.
    """
    details = ["System Versions:", f"GT Tools package: {__version__}"]

    try:
        from maya import cmds

        maya_version = cmds.about(version=True)
        maya_api_version = cmds.about(apiVersion=True)
    except (ImportError, AttributeError, RuntimeError):
        details.append("Session: Standalone")
    else:
        details.append(f"Maya: {maya_version} (API {maya_api_version})")
        installed_version = core_version.get_installed_version(verbose=False)
        if installed_version and installed_version != __version__:
            details.append(f"Installed GT Tools version: {installed_version}")

    details.extend(
        [
            f"Python: {platform.python_version()}",
            f"Qt: {ui_qt.QtCore.qVersion()} ({ui_qt.PySide.__name__} {ui_qt.PySide.__version__})",
            f"OS: {platform.platform(terse=True)}",
        ]
    )

    if not include_tool_versions:
        if tool_name and tool_version:
            details.insert(1, f"{tool_name} version: {tool_version}")
        return "\n".join(details)

    details.extend(["", "Tool Versions:"])
    tool_versions, legacy_versions = get_tool_versions()
    if tool_name and tool_version:
        tool_versions.pop(tool_name.lower().replace(" ", "_"), None)
        details.append(f"{tool_name} version: {tool_version}")
    for name in sorted(tool_versions, key=str.casefold):
        version = tool_versions[name] or "Version unavailable"
        details.append(f"{name}: {version}")
    if legacy_versions:
        details.extend(["", "Legacy Tools:"])
        for name in sorted(legacy_versions, key=str.casefold):
            version = legacy_versions[name] or "Version unavailable"
            details.append(f"{name}: {version}")

    return "\n".join(details)


def show_about_window(
    parent=None, tool_name=None, tool_version=None, description=ABOUT_TEXT, include_tool_versions=True
):
    """Shows the copyable About dialog in an existing Qt session.

    Args:
        parent (QWidget, optional): Window that owns the dialog.
        tool_name (str, optional): Display name of the tool that opened About.
        tool_version (str, optional): Version of that tool.
        description (str): Introduction displayed above the version details.
        include_tool_versions (bool): Include the package-wide tool lists.

    Returns:
        QDialog: The open About dialog.
    """
    application = ui_qt.QtWidgets.QApplication.instance()
    title = f"About {tool_name or 'GT Tools'}"
    object_name = f"gt_tools_about_{tool_name}" if tool_name else "build_gui_about_gt_tools"
    for window in application.topLevelWidgets():
        if window.objectName() == object_name and window.parent() == parent and window.isVisible():
            window.raise_()
            window.activateWindow()
            return window

    details = build_support_details(
        tool_name=tool_name, tool_version=tool_version, include_tool_versions=include_tool_versions
    )
    dialog = ui_qt.QtWidgets.QDialog(parent)
    dialog.setObjectName(object_name)
    dialog.setWindowTitle(title)
    dialog.setWindowIcon(ui_qt.QtGui.QIcon(Icon.misc_about))
    dialog.setAttribute(ui_qt.QtCore.Qt.WA_DeleteOnClose)
    dialog.resize(520, 400)

    about_text = ui_qt.QtWidgets.QPlainTextEdit(f"{description}\n\n{details}", dialog)
    about_text.setReadOnly(True)
    about_text.setAccessibleName("About and troubleshooting details")

    project_button = ui_qt.QtWidgets.QPushButton("Project on GitHub", dialog)
    project_button.clicked.connect(lambda: open_url_in_browser("https://github.com/TrevisanGMW/gt-tools"))
    copy_button = ui_qt.QtWidgets.QPushButton("Copy Details", dialog)
    copy_button.clicked.connect(lambda: application.clipboard().setText(details))
    close_button = ui_qt.QtWidgets.QPushButton("Close", dialog)
    close_button.clicked.connect(dialog.close)
    buttons = ui_qt.QtWidgets.QHBoxLayout()
    buttons.addWidget(project_button)
    buttons.addStretch()
    buttons.addWidget(copy_button)
    buttons.addWidget(close_button)

    layout = ui_qt.QtWidgets.QVBoxLayout(dialog)
    layout.addWidget(about_text)
    layout.addLayout(buttons)
    dialog.show()
    return dialog


def build_gui_about_gt_tools():
    """Opens the About dialog from the GT Tools menu.

    Returns:
        QDialog: The open About dialog.
    """
    parent = qt_utils.get_maya_main_window() if core_session.is_script_in_interactive_maya() else None
    return show_about_window(parent=parent)
