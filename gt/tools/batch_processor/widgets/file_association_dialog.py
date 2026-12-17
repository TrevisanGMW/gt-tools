"""Manage Windows .batch file registration from Batch Processor Help."""

import logging

from gt.tools.batch_processor import batch_processor_file_association as association
from gt.ui import qt_import as ui_qt

logger = logging.getLogger(__name__)


class FileAssociationDialog(ui_qt.QtWidgets.QDialog):
    """Show the current handler and manage the standalone editor registration."""

    def __init__(self, parent=None):
        """Build the dialog and detect available Maya installations.

        Args:
            parent (QWidget, optional): Batch Processor window.
        """
        super().__init__(parent)
        widgets = ui_qt.QtWidgets
        self.setWindowTitle("File Association")
        self.setWindowIcon(ui_qt.QtGui.QIcon(association.ICON))
        self.setMinimumWidth(440)
        layout = widgets.QVBoxLayout(self)
        header = widgets.QHBoxLayout()
        icon = widgets.QLabel()
        icon.setPixmap(self.windowIcon().pixmap(40, 40))
        header.addWidget(icon)
        header.addWidget(widgets.QLabel("<b>Batch Processor Project</b><br>.batch"), 1)
        layout.addLayout(header)

        form = widgets.QFormLayout()
        self.application = widgets.QLabel()
        self.status = widgets.QLabel()
        self.versions = widgets.QComboBox()
        self.versions.setToolTip("Latest Available resolves when registering. Project task settings are unchanged.")
        self.path = widgets.QLineEdit()
        self.path.setReadOnly(True)
        form.addRow("Current application", self.application)
        form.addRow("Registration status", self.status)
        form.addRow("Python interpreter", self.versions)
        layout.addLayout(form)
        layout.addWidget(self.path)
        self.message = widgets.QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)

        buttons = widgets.QHBoxLayout()
        self.remove = widgets.QPushButton("Remove Registration")
        self.save = widgets.QPushButton()
        buttons.addWidget(self.remove)
        buttons.addWidget(self.save)
        layout.addLayout(buttons)
        settings = widgets.QPushButton("Open Windows Default Apps")
        layout.addWidget(settings)
        self.versions.currentIndexChanged.connect(self._update_path)
        self.remove.clicked.connect(self._remove)
        self.save.clicked.connect(self._register)
        settings.clicked.connect(self._open_settings)
        self._refresh()

    def _refresh(self):
        """Reload installed versions and reflect any previous registration."""
        self.save.setEnabled(False)
        self.remove.setEnabled(False)
        self.application.setText(association.default_application())
        try:
            self.interpreters = association.discover_interpreters()
            status, version = association.registration_status(self.interpreters)
        except OSError as error:
            self.status.setText("Unavailable")
            self.message.setText(str(error))
            return
        self.status.setText(status)
        self.remove.setEnabled(status != "Not registered")
        self.save.setText({
            "Not registered": "Register Association",
            "Registered": "Update Registration",
            "Repair needed": "Repair Registration",
        }[status])
        self.versions.clear()
        latest = next(iter(self.interpreters), "")
        self.versions.addItem(f"Latest Available (Maya {latest})" if latest else "Latest Available", "")
        for detected in self.interpreters:
            self.versions.addItem(f"Maya {detected}", detected)
        self.message.setText("Double-clicking a project opens the standalone editor without running tasks.")
        if version in self.interpreters:
            self.versions.setCurrentIndex(self.versions.findData(version))
        elif version:
            self.message.setText(f"Maya {version} is unavailable. Select a replacement before repairing.")
        if not latest:
            self.message.setText("No Maya Python interpreter found. Check your Maya installation.")
        self.versions.setEnabled(bool(latest))
        self.save.setEnabled(bool(latest))
        self._update_path()

    def _update_path(self):
        """Preview the executable that will be written to the open command."""
        version = self.versions.currentData() or next(iter(self.interpreters), "")
        path = self.interpreters.get(version, "")
        self.path.setText(path)
        self.path.setToolTip(path)

    def _register(self):
        """Register the selected interpreter and offer the Windows default chooser."""
        try:
            association.register(self.path.text(), self.versions.currentData() or "")
        except (OSError, ValueError) as error:
            logger.exception("Failed to register .batch files")
            self._refresh()
            self.message.setText(str(error))
            return
        self._refresh()
        self.message.setText("Registered. Choose Batch Processor for .batch in Windows Default Apps.")
        if self.application.text() != association.APP_NAME:
            self._open_settings()

    def _remove(self):
        """Confirm removal of this user's Batch Processor registration."""
        box = ui_qt.QtWidgets.QMessageBox
        answer = box.question(
            self, "Remove Registration",
            "Remove Batch Processor from the registered apps for .batch files?\n"
            "If it is your default, Windows may ask you to choose another app.",
            box.Yes | box.No, box.No,
        )
        if answer != box.Yes:
            return
        try:
            association.unregister()
        except OSError as error:
            logger.exception("Failed to remove .batch registration")
            self._refresh()
            self.message.setText(str(error))
            return
        self._refresh()

    def _open_settings(self):
        """Let the user choose the default handler in Windows Settings."""
        try:
            association.open_default_apps()
        except OSError as error:
            self.message.setText(f"Open Windows Settings > Apps > Default apps manually. {error}")

    def changeEvent(self, event):
        """Update the effective handler after returning from Windows Settings.

        Args:
            event (QEvent): Window state change.
        """
        super().changeEvent(event)
        if event.type() == ui_qt.QtCore.QEvent.ActivationChange and self.isActiveWindow():
            self.application.setText(association.default_application())
