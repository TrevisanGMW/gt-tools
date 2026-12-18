"""Path controls shared by the window and preferences."""

import os
from functools import partial

from gt.tools.metahuman_manager import metahuman_manager_variables as variables
from gt.ui import qt_import as qt
from gt.ui import resource_library as resources
from gt.utils import system


def add_buttons(layout, field):
    """Adds the Batch Processor path actions.

    Args:
        layout (QHBoxLayout): Field row.
        field (QLineEdit): Template editor.

    Returns:
        QPushButton: Browse button.
    """
    buttons = []
    for icon, tip in ((resources.Icon.ui_env_var, "Show resolved path information"),
                      (resources.Icon.ui_open_external, "Open resolved directory"),
                      (resources.Icon.ui_open, "Browse for a new location")):
        button = qt.QtWidgets.QPushButton()
        button.setIcon(qt.QtGui.QIcon(icon))
        button.setToolTip(tip)
        button.setFixedSize(30, 26)
        layout.addWidget(button)
        buttons.append(button)
    field.info_button, field.open_button, field.browse_button = buttons
    return field.browse_button


class PathActions:
    """Connects field actions to a live variable provider and status sink."""

    def __init__(self, field, role, context, status, shorten, changed=None, restore=None):
        """Binds a row.

        Args:
            field (QLineEdit): Template editor.
            role (str): Path role.
            context (callable): Gets resolved values.
            status (callable): Displays feedback.
            shorten (callable): Gets conversion preference.
            changed (callable): Refresh after browsing.
            restore (callable): Restore automatic output.
        """
        self.field = field
        self.role = role
        self.context = context
        self.status = status
        self.shorten = shorten
        self.changed = changed
        self.restore = restore
        self.hint = field.toolTip()
        field.textChanged.connect(self.update_hint)
        field.info_button.clicked.connect(self.info)
        field.open_button.clicked.connect(self.open_directory)
        field.browse_button.clicked.connect(self.browse)
        field.setContextMenuPolicy(qt.QtCore.Qt.CustomContextMenu)
        field.customContextMenuRequested.connect(self.menu)

    def update_hint(self):
        """Shows the current absolute destination without changing the template."""
        try:
            path = variables.resolve(self.field.text(), self.context(), self.role)
        except ValueError as error:
            path = str(error)
        self.field.setToolTip("\n\n".join(filter(None, (self.hint, path))))

    def menu(self, point):
        """Extends the standard editor menu.

        Args:
            point (QPoint): Local menu location.
        """
        menu = self.field.createStandardContextMenu()
        tokens = menu.addMenu("Insert Environment Variable")
        tokens.setIcon(qt.QtGui.QIcon(resources.Icon.ui_env_var))
        for key in variables.ALLOWED[self.role]:
            token = f"{{{key}}}"
            tokens.addAction(token).triggered.connect(partial(self.insert, token))
        if self.restore:
            restore = menu.addAction("Restore Default Path")
            restore.setIcon(qt.QtGui.QIcon(resources.Icon.ui_reset))
            restore.triggered.connect(self.restore)
        menu.exec_(self.field.mapToGlobal(point))
        menu.deleteLater()

    def insert(self, token, checked=False):
        """Inserts a token in the editor.

        Args:
            token (str): Variable.
            checked (bool): Qt action state.
        """
        self.field.insert(token)
        self.field.setFocus()

    def resolved(self):
        """Resolves current input and reports invalid templates.

        Returns:
            str: Absolute path or empty.
        """
        try:
            return variables.resolve(self.field.text(), self.context(), self.role)
        except ValueError as error:
            self.status(str(error))
            return ""

    def open_directory(self):
        """Opens only an existing destination or containing directory."""
        path = self.resolved()
        if not path:
            return
        if self.role == "project" or os.path.isfile(path):
            path = os.path.dirname(path)
        if os.path.isdir(path):
            system.open_file_dir(path)
        else:
            self.status(f"Directory does not exist. {path}")

    def info(self):
        """Shows the same highlighted path report used by Auto Rigger."""
        from gt.ui.path_information import show_path_information

        configured = self.field.text()
        message = ""
        try:
            path = variables.resolve(configured, self.context(), self.role)
            if not path:
                message = "No path specified."
        except ValueError as error:
            path = ""
            message = str(error)
        self.info_window = show_path_information(
            self.field.window(), configured, path, message=message, max_entries=1000
        )

    def browse(self):
        """Browses from the nearest existing parent and optionally abbreviates."""
        path = self.resolved()
        start = variables.existing_folder(path)
        picker = qt.QtWidgets.QFileDialog
        if self.role == "project":
            location = os.path.join(start, os.path.basename(path)) if path else start
            result, _ = picker.getSaveFileName(self.field, "Body Rig Project", location, "Rig Project (*.rig)")
        else:
            result = picker.getExistingDirectory(self.field, "Choose Directory", start)
        if result:
            value = os.path.normpath(result)
            if self.shorten():
                value = variables.shorten(value, self.context(), self.role)
            self.field.setText(value)
            if self.changed:
                self.changed()
