"""Edits a draft playlist and publishes it to Maya on Save Changes."""

from copy import deepcopy
from pathlib import Path
from gt.tools.splash_manager import splash_manager_appearance as appearance

from gt.tools.splash_manager import splash_manager_model as library
from gt.tools.splash_manager import splash_manager_rename as file_rename
from gt.tools.splash_manager import splash_manager_runtime as runtime
from gt.tools.splash_manager import splash_manager_transfer as transfer
from gt.tools.splash_manager.splash_manager_model import image_title
from gt.tools.splash_manager.splash_manager_preview import PlaybackPreview, source_label
from gt.ui import qt_import as qt


ROLE = qt.QtLib.ItemDataRole.UserRole
CHECKED = qt.QtLib.CheckState.Checked
ERRORS = (OSError, ValueError, TypeError, KeyError)


class SplashManagerController:
    """Keeps preview and editing independent of the next prepared splash."""

    def __init__(self, model, view):
        """Connects the manager and loads the current profile.

        Args:
            model (SplashManagerModel): Shared Maya user profile.
            view (SplashManagerView): Manager window.
        """
        self.model = model
        self.view = view
        view.controller = self
        self.paths = {}
        self.logo_files = []
        self.files = {}
        self.saved_files = {}
        self.renames = {}
        self.saved = library.default_settings()
        self.draft = deepcopy(self.saved)
        self.prepared = ""
        self.pause_reason = ""
        self.save_error = ""
        self.sample_settings = None
        self.sample = []
        self.preview = PlaybackPreview(view, self)
        self._connect()
        try:
            self.load()
        except ERRORS as error:
            self.save_error = str(error)
            self.update_actions()
        view.show()

    def _connect(self):
        """Connects editing, library and activation actions."""
        view = self.view
        view.enabled.toggled.connect(self.enabled_changed)
        view.save_changes.clicked.connect(self.save)
        view.import_setup.triggered.connect(self.import_setup)
        view.export_setup.triggered.connect(self.export_setup)
        view.import_button.clicked.connect(self.import_files)
        view.logos.import_button.clicked.connect(self.import_custom_logo)
        view.logos.delete_button.clicked.connect(self.delete_custom_logo)
        view.folder.clicked.connect(self.open_folder)
        view.refresh.clicked.connect(self.refresh_library)
        view.up.clicked.connect(lambda: self.move(-1))
        view.down.clicked.connect(lambda: self.move(1))
        view.images.currentItemChanged.connect(self.selection_changed)
        view.images.itemChanged.connect(self.check_changed)
        view.images.customContextMenuRequested.connect(self.context_menu)
        view.mode.currentTextChanged.connect(self.mode_changed)
        view.fixed.currentIndexChanged.connect(self.fixed_changed)
        view.package.toggled.connect(lambda value: self.filter_changed("package", value))
        view.original.toggled.connect(lambda value: self.filter_changed("original", value))

    def load(self, edits=None, selected=None, removed_logo=None):
        """Reads the saved profile and optionally reapplies pending edits.

        Args:
            edits (dict, optional): Unsaved fields to retain after deleting a library file.
            selected (str, optional): Preferred image ID after a library edit.
            removed_logo (str, optional): Confirmed deleted logo to clear from restored draft edits.
        """
        baseline = self.saved
        state = runtime.read_profile(self.model)
        if state.get("rename_rollback"):
            runtime.synchronize(self.model, {})
            state = self.model.read()
        self.renames = {}
        self.prepared = state.get("next", "")
        self.pause_reason = state.get("pause_reason", "")
        self.saved = state["settings"]
        self.draft = deepcopy(self.saved)
        self.draft.update(edits or {})
        for field in ("framing", "appearance"):
            if edits and field in edits:
                merged = library.merge_image_edits(self.saved[field], baseline[field], edits[field])
                self.draft[field] = deepcopy(merged)
        if removed_logo:
            appearance.detach_logo(self.draft, removed_logo)
        for widget, setter, value in (
            (self.view.enabled, self.view.enabled.setChecked, self.draft["enabled"]),
            (self.view.mode, self.view.mode.setCurrentText, self.draft["mode"]),
            (self.view.package, self.view.package.setChecked, self.draft["package"]),
            (self.view.original, self.view.original.setChecked, self.draft["original"]),
        ):
            widget.blockSignals(True)
            setter(value)
            widget.blockSignals(False)
        self.scan_files()
        self.saved_files = self.files
        self.populate(selected or self.selected_key() or self.draft["fixed"])

    def scan_files(self):
        """Indexes files and revision stamps so Refresh can detect external library edits."""
        paths = self.model.library()
        self.logo_files = self.model.logo_files()
        files = {}
        for key, path in paths.items():
            try:
                info = path.stat()
            except FileNotFoundError:
                continue
            files[key] = (info.st_mtime_ns, info.st_size)
        self.paths = {key: paths[key] for key in files}
        self.files = files

    def selected_key(self):
        """Gets the selected library entry.

        Returns:
            str: Selected ID or an empty string.
        """
        item = self.view.images.currentItem()
        return item.data(0, ROLE) if item else ""

    def preview_sequence(self):
        """Previews the saved rotation or remembers the draft shuffle for activation.

        Returns:
            list: Preview sequence.
        """
        state = self.model.read()
        if self.draft == state["settings"] and self.draft["enabled"]:
            return library.rotation_preview(self.draft, self.paths, state.get("next", ""), state.get("remaining", []))
        self.sample_settings = dict(deepcopy(self.draft), enabled=False)
        self.sample = library.rotation_preview(self.draft, self.paths)
        return self.sample

    def refresh_library(self):
        """Rescans the folders and retains selection and pending edits."""
        try:
            self.scan_files()
            self.populate(self.selected_key() or self.draft["fixed"])
        except ERRORS as error:
            self.view.status.setText(str(error))

    def populate(self, selected):
        """Builds the visible playlist with thumbnails and explicit source labels.

        Args:
            selected (str): Preferred selected entry.
        """
        widget = self.view.images
        widget.blockSignals(True)
        widget.clear()
        chosen = None
        for key in library.visible_keys(self.draft, self.paths):
            source = source_label(key)
            item = qt.QtWidgets.QTreeWidgetItem(widget, [image_title(key, self.draft["display_names"]), source])
            item.setData(0, ROLE, key)
            item.setForeground(1, qt.QtGui.QBrush(qt.QtGui.QColor(
                {"Maya": "#e5bd76", "Package": "#89c8d0", "Custom": "#b8cd96"}[source]
            )))
            if key == library.ORIGINAL:
                path = runtime.original_preview_path()
                tip = "Check to use the stock splash from whichever Maya version you launch."
            else:
                path = self.paths[key]
                tip = f"{source} artwork\n{path}"
            item.setCheckState(0, qt.QtLib.CheckState.Unchecked if key in self.draft["excluded"] else CHECKED)
            if path:
                item.setIcon(0, qt.QtGui.QIcon(str(path)))
            item.setToolTip(0, tip)
            item.setToolTip(1, tip)
            if key == selected:
                chosen = item
        widget.setCurrentItem(chosen or widget.topLevelItem(0))
        widget.blockSignals(False)
        self.sync_fixed()
        self.preview.stop()
        self.update_actions()

    def sync_fixed(self):
        """Updates the fixed-image selector independently of the browsed image."""
        combo = self.view.fixed
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Choose an Image…", "")
        for key in library.eligible_keys(self.draft, self.paths):
            combo.addItem(f"{image_title(key, self.draft['display_names'])}  ·  {source_label(key)}", key)
        combo.setCurrentIndex(max(0, combo.findData(self.draft["fixed"])))
        combo.blockSignals(False)
        self.view.fixed_row.setVisible(self.draft["mode"] == "Fixed Image")

    def has_changes(self):
        """Checks pending edits, external file changes and queued renames.

        Returns:
            bool: Whether a save is needed before transferring the setup.
        """
        return self.draft != self.saved or self.files != self.saved_files or bool(self.renames)

    def update_actions(self):
        """Updates activation availability, status and editing actions."""
        view = self.view
        active = self.saved["enabled"]
        dirty = self.has_changes()
        issue = library.activation_issue(self.draft, self.paths)
        row = view.images.indexOfTopLevelItem(view.images.currentItem())
        view.up.setEnabled(row > 0)
        view.down.setEnabled(0 <= row < view.images.topLevelItemCount() - 1)
        view.play.setEnabled(not issue and (dirty or not self.pause_reason))
        view.save_changes.setEnabled(bool(dirty or active or self.save_error))
        if self.save_error:
            status, message = "Unsaved Changes" if dirty else "Needs Attention", self.save_error
        elif dirty:
            status, message = "Unsaved Changes", "Save Changes to apply this setup to Maya."
        elif active and self.pause_reason:
            status, message = "Paused", f"Maya uses its normal splash. {self.pause_reason}"
        elif active:
            status = "Active"
            message = f"Next launch: {image_title(self.prepared, self.saved['display_names'])}."
        else:
            status, message = "Inactive", "Maya uses its normal splash."
        view.set_activity(status)
        view.status.setText(message)

    def enabled_changed(self, enabled):
        """Remembers the user's activation choice, including while the playlist is empty.

        Args:
            enabled (bool): Whether Maya should use this playlist when it is ready.
        """
        self.draft["enabled"] = enabled
        self.update_actions()

    def selection_changed(self, current, previous):
        """Shows the browsed image without changing the chosen fixed splash.

        Args:
            current (QTreeWidgetItem): Selected item.
            previous (QTreeWidgetItem): Previous item.
        """
        self.preview.stop()
        self.update_actions()

    def check_changed(self, item, column):
        """Includes or excludes the checked artwork.

        Args:
            item (QTreeWidgetItem): Edited entry.
            column (int): Edited column.
        """
        key = item.data(0, ROLE)
        excluded = self.draft["excluded"]
        if item.checkState(0) != CHECKED and key not in excluded:
            excluded.append(key)
        elif item.checkState(0) == CHECKED and key in excluded:
            excluded.remove(key)
        self.sync_fixed()
        self.preview.stop()
        self.update_actions()

    def filter_changed(self, field, value):
        """Changes the source filter and keeps hidden entries' settings.

        Args:
            field (str): Source option name.
            value (bool): Whether to include this source.
        """
        self.draft[field] = value
        self.populate(self.selected_key())

    def mode_changed(self, mode):
        """Updates playback and suggests the selected image on first entry into Fixed Image.

        Args:
            mode (str): Selected playback mode.
        """
        self.draft["mode"] = mode
        if mode == "Fixed Image" and not self.draft["fixed"]:
            choices = library.eligible_keys(self.draft, self.paths)
            selected = self.selected_key()
            self.draft["fixed"] = selected if selected in choices else next(iter(choices), "")
        self.sync_fixed()
        self.preview.stop()
        self.update_actions()

    def fixed_changed(self, index):
        """Selects and displays the image to be used on every launch.

        Args:
            index (int): Fixed selector index.
        """
        key = self.view.fixed.itemData(index) or ""
        self.draft["fixed"] = key
        self.populate(key)

    def move(self, offset):
        """Moves one visible entry while retaining hidden entries' relative positions.

        Args:
            offset (int): Signed row offset.
        """
        keys = library.visible_keys(self.draft, self.paths)
        key = self.selected_key()
        if key not in keys:
            return
        row = keys.index(key)
        target = row + offset
        if 0 <= target < len(keys):
            full = library.visible_keys(dict(self.draft, package=True, original=True), self.paths)
            first, second = full.index(key), full.index(keys[target])
            full[first], full[second] = full[second], full[first]
            self.draft["order"] = full
            self.populate(key)

    def save(self):
        """Commits only draft fields that changed and prepares the saved configuration."""
        changes = {key: value for key, value in self.draft.items() if value != self.saved[key]}
        if "display_names" in changes:
            names, saved = self.draft["display_names"], self.saved["display_names"]
            changes["display_names"] = {
                key: names.get(key) for key in names.keys() | saved.keys()
                if key not in self.renames and names.get(key) != saved.get(key)
            }
        try:
            comparable = dict(self.draft, enabled=False)
            sample = self.sample if self.sample_settings == comparable else None
            selected = self.selected_key()
            if selected in self.renames:
                selected = f"user/{self.renames[selected]}"
            message = runtime.synchronize(
                self.model, changes, preview_order=sample, renames=self.renames,
                previous_framing=self.saved["framing"], previous_appearance=self.saved["appearance"],
            )
            state = self.model.read()
            self.save_error = ""
            self.pause_reason = state.get("pause_reason", "")
            self.prepared = state["next"]
            self.saved = state["settings"]
            self.saved_files = self.files
            if self.renames or self.draft != self.saved:
                self.load(selected=selected)
            self.update_actions()
            self.view.status.setText(message)
        except ERRORS as error:
            self.save_error = f"Could not apply settings. {error}"
            self.update_actions()

    def _ready_to_transfer(self):
        """Offers to commit pending changes so the export or backup includes them.

        Returns:
            bool: True when the profile is ready to transfer.
        """
        if not self.has_changes() and not self.save_error:
            return True
        buttons = qt.QtLib.StandardButton
        answer = qt.QtWidgets.QMessageBox.question(
            self.view, "Unsaved Changes", "Save your changes before continuing?",
            buttons.Yes | buttons.Cancel, buttons.Cancel,
        )
        if answer != buttons.Yes:
            return False
        self.save()
        return not self.save_error and not self.has_changes()

    def export_setup(self):
        """Exports a complete ZIP using the native save dialog's overwrite confirmation."""
        path, _ = qt.QtWidgets.QFileDialog.getSaveFileName(
            self.view, "Export Setup", "splash_manager_setup.zip", "Splash Manager Setup (*.zip)"
        )
        if not path:
            return
        target = Path(path)
        overwrite = target.is_file()
        if target.suffix.lower() != ".zip":
            target = Path(f"{target}.zip")
            overwrite = False
        if not self._ready_to_transfer():
            return
        try:
            transfer.export_setup(self.model, target, overwrite)
            self.view.status.setText(f"Exported setup to {target}.")
        except ERRORS as error:
            self.view.status.setText(f"Could not export setup. {error}")

    def import_setup(self):
        """Previews the validated contents and replaces the local setup after confirmation."""
        path, _ = qt.QtWidgets.QFileDialog.getOpenFileName(
            self.view, "Import Setup", "", "Splash Manager Setup (*.zip)"
        )
        if not path:
            return
        try:
            with transfer.preview_setup(self.model, Path(path)) as (staged, settings, counts, missing):
                if not self.view.confirm_setup(settings, counts, missing) or not self._ready_to_transfer():
                    return
                self.preview.stop()
                backup, warning = transfer.replace_setup(self.model, staged, settings)
        except ERRORS as error:
            self.view.status.setText(f"Could not import setup. {error}")
            return
        self.sample_settings = None
        self.save_error = ""
        try:
            self.load(selected=settings["fixed"])
        except ERRORS as error:
            warning = f"Reopen the manager to refresh the library. {error}"
        self.view.status.setText(f"Imported setup. Backup saved to {backup}. {warning}".strip())

    def context_menu(self, position):
        """Opens actions for the right-clicked entry.

        Args:
            position (QPoint): Tree viewport position.
        """
        tree = self.view.images
        item = tree.itemAt(position)
        if not item:
            return
        tree.setCurrentItem(item)
        key = self.selected_key()
        menu = qt.QtWidgets.QMenu(tree)
        self.view.menu = menu
        up = menu.addAction("Move Up")
        down = menu.addAction("Move Down")
        up.setEnabled(self.view.up.isEnabled())
        down.setEnabled(self.view.down.isEnabled())
        up.triggered.connect(lambda: self.move(-1))
        down.triggered.connect(lambda: self.move(1))
        menu.addSeparator()
        rename = menu.addAction("Rename…")
        rename.setEnabled(key.startswith("user/"))
        rename.triggered.connect(lambda: self.rename_image(key))
        delete = menu.addAction("Delete Custom Image…")
        delete.setEnabled(key.startswith("user/"))
        delete.triggered.connect(lambda: self.delete_custom(key))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(tree.viewport().mapToGlobal(position))

    def rename_image(self, key):
        """Queues a custom library file rename for Save Changes.

        Args:
            key (str): Custom image ID.
        """
        if not key.startswith("user/") or key not in self.paths:
            return
        names = self.draft["display_names"]
        previous = image_title(key, names)
        path = self.paths[key]
        text, accepted = qt.QtWidgets.QInputDialog.getText(
            self.view, "Rename Image", f"File Name (Without {path.suffix})", text=previous
        )
        name = text.strip()
        if not accepted:
            return
        if name != path.stem and name.lower().endswith(path.suffix.lower()):
            name = name[:-len(path.suffix)]
        filename = f"{name}{path.suffix}"
        requests = dict(self.renames)
        requests[key] = filename
        try:
            file_rename.plan_renames(self.model, requests)
        except ERRORS as error:
            self.view.status.setText(str(error))
            return
        if filename == path.name:
            requests.pop(key)
        self.renames = requests
        self.save_error = ""
        if name == image_title(key):
            names.pop(key, None)
        else:
            names[key] = name
        self.populate(key)

    def delete_custom(self, key):
        """Confirms removal of the managed copy and refreshes active playback.

        Args:
            key (str): Custom entry ID.
        """
        if not key.startswith("user/") or key not in self.paths:
            return
        buttons = qt.QtLib.StandardButton
        answer = qt.QtWidgets.QMessageBox.question(
            self.view, "Delete Custom Image", f"Delete the library copy of {self.paths[key].name}?",
            buttons.Yes | buttons.No, buttons.No,
        )
        if answer == buttons.Yes:
            try:
                title = image_title(key, self.draft["display_names"])
                # Delete is a confirmed library action; retain other unsaved playlist edits.
                draft = deepcopy(self.draft)
                self.model.detach_custom(key, self.paths.copy(), draft)
                edits = {field: draft[field] for field in draft if self.draft[field] != self.saved[field]}
                baseline = {entry: stamp for entry, stamp in self.saved_files.items() if entry != key}
                message = runtime.synchronize(self.model, remove_key=key)
                renames = {entry: name for entry, name in self.renames.items() if entry != key}
                self.load(edits)
                self.renames = renames
                self.saved_files = baseline
                self.update_actions()
                self.view.status.setText(f"Deleted {title}. {message}")
            except ERRORS as error:
                self.view.status.setText(str(error))

    def open_folder(self):
        """Creates and opens the persistent GT-Tools custom artwork folder."""
        try:
            file_rename.check_folder(self.model)
            self.model.user_dir.mkdir(parents=True, exist_ok=True)
            url = qt.QtCore.QUrl.fromLocalFile(str(self.model.user_dir))
            if not qt.QtGui.QDesktopServices.openUrl(url):
                raise OSError(f"Unable to open {self.model.user_dir}")
        except OSError as error:
            self.view.status.setText(str(error))

    def delete_custom_logo(self):
        """Confirms deletion of one shared logo and retains unrelated draft edits."""
        name = self.view.logos.asset.currentData()
        if not name or name not in self.model.logo_files():
            return
        try:
            digest = runtime.file_digest(self.model.logo_dir / name)
            buttons = qt.QtLib.StandardButton
            answer = qt.QtWidgets.QMessageBox.question(
                self.view, "Delete Custom Logo",
                f'Delete the library copy of "{name}" and remove it from every splash that uses it?',
                buttons.Yes | buttons.No, buttons.No,
            )
            if answer != buttons.Yes:
                return
            edits = {field: deepcopy(value) for field, value in self.draft.items() if value != self.saved[field]}
            selected = self.selected_key()
            renames = self.renames
            baseline = self.saved_files
            message = runtime.synchronize(self.model, settings={}, remove_logo=(name, digest))
            self.load(edits, selected, removed_logo=name)
            self.renames = renames
            self.saved_files = baseline
            self.update_actions()
            self.view.status.setText(f"Deleted {name}. {message}")
        except ERRORS as error:
            self.view.status.setText(str(error))

    def import_custom_logo(self):
        """Imports a shared PNG and selects it in the current image's draft."""
        if self.preview.key not in self.paths or self.preview.sequence:
            return
        path, _ = qt.QtWidgets.QFileDialog.getOpenFileName(self.view, "Import Custom Logo", "", "PNG Images (*.png)")
        if not path:
            return
        try:
            name = runtime.import_logo(self.model, path)
            self.logo_files = self.model.logo_files()
            editor = self.view.logos
            editor.values.update(custom_file=name)
            editor.values["custom"]["enabled"] = True
            editor.set_values(editor.values, self.logo_files)
            self.preview.adjust_appearance()
            self.view.status.setText(f"Selected {name}. Save Changes to apply it to this image.")
        except ERRORS as error:
            self.view.status.setText(str(error))

    def import_files(self):
        """Imports readable images without replacing existing user files."""
        paths, _ = qt.QtWidgets.QFileDialog.getOpenFileNames(
            self.view, "Import Splash Images", "", "Images (*.png *.jpg *.jpeg)"
        )
        if paths:
            try:
                count, skipped = runtime.import_images(self.model, paths)
                self.scan_files()
                newest = next((f"user/{Path(path).name}" for path in paths if Path(path).name not in skipped), "")
                self.populate(newest or self.selected_key())
                message = f"Imported {count} images."
                if skipped:
                    message += f" Skipped: {', '.join(skipped)}."
                if not self.save_error:
                    self.view.status.setText(message)
            except ERRORS as error:
                self.view.status.setText(str(error))
