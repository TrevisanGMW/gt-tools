"""Attribute editor for the Blend Shapes build module."""

import math
from functools import partial

from gt.core import prefs
from gt.tools.auto_rigger.attr_widgets.attr_widget_base import AttrWidget
from gt.tools.auto_rigger.rig_constants import RiggerConstants
from gt.ui import file_dialog
from gt.ui import qt_import as ui_qt


class _NameDelegate(ui_qt.QtWidgets.QStyledItemDelegate):
    """Adds the import menu to the mesh and blend shape name editors."""

    menu_requested = ui_qt.QtCore.Signal(object, object, object)

    def createEditor(self, parent, option, index):
        """Connects the inline text editor to the path actions.

        Args:
            parent (QWidget): Table viewport.
            option (QStyleOptionViewItem): Display options.
            index (QModelIndex): Edited cell.

        Returns:
            QLineEdit: Standard editor for the source string.
        """
        editor = super().createEditor(parent, option, index)
        editor.setContextMenuPolicy(ui_qt.QtCore.Qt.CustomContextMenu)
        editor.customContextMenuRequested.connect(partial(self.menu_requested.emit, editor, index))
        return editor


class AttrWidgetModuleBlendShapes(AttrWidget):
    """Edits the base mesh, ordered sources and optional animator channels."""

    def __init__(self, parent=None, *args, **kwargs):
        """Constructs the editor for the selected module.

        Args:
            parent (QWidget or None): Parent widget.
            *args: Additional attribute editor arguments.
            **kwargs: Named arguments passed to the base editor.
        """
        super().__init__(parent, *args, **kwargs)
        self.add_widget_module_header()
        self.add_widget_code_data_editor()
        self._add_scene_field("target_mesh", "Base mesh name or DAG path")
        self.add_module_attr_widget_combobox("placement", ["Automatic", "Front of chain", "After"],
                                            tooltip="Placement of newly created deformers.")
        import_options = ui_qt.QtWidgets.QHBoxLayout()
        self.content_layout.addLayout(import_options)
        self.add_module_attr_widget_checkbox(
            "topology_check", layout=import_options, tooltip="Check topology for scene mesh targets.",
        )
        merge = self.add_module_attr_widget_checkbox(
            "replace_matching_shapes", nice_name="Replace matching .shp targets", layout=import_options,
            tooltip="Maya can replace existing target deltas with matching names.",
        )
        merge.toggled.connect(partial(self._confirm_merge, merge))
        self.add_widget_separator_line(label_text="Import List")
        self.table = ui_qt.QtWidgets.QTableWidget(0, 3)
        self.source_delegate = _NameDelegate(self.table)
        self.source_delegate.menu_requested.connect(self._show_editor_menu)
        self.table.setItemDelegateForColumn(0, self.source_delegate)
        self.table.setItemDelegateForColumn(1, self.source_delegate)
        self.table.setContextMenuPolicy(ui_qt.QtCore.Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_table_menu)
        self.table.setHorizontalHeaderLabels(["File or mesh", "Blend shape node", "Default"])
        self.table.setSelectionMode(ui_qt.QtLib.SelectionMode.SingleSelection)
        self.table.setToolTip("A blank node uses <base>_blendShape. Maya .shp imports require a matching "
                              "base mesh name and deformation order. Right-click a source to insert a path variable.")
        self.table.horizontalHeader().setSectionResizeMode(ui_qt.QtLib.QHeaderView.Interactive)
        self._initial_column_timer = ui_qt.QtCore.QTimer(self)
        self._initial_column_timer.setSingleShot(True)
        self._initial_column_timer.timeout.connect(self._fit_initial_columns)
        self.table.setMinimumHeight(145)
        self.content_layout.addWidget(self.table)
        self._refresh_rows()
        self.table.itemChanged.connect(self._edit_cell)
        buttons = ui_qt.QtWidgets.QHBoxLayout()
        for label, callback, tip in (
            ("Add .shp", self._add_files, "Choose one or more Shape Editor files."),
            ("Add Mesh", partial(self._add_meshes, True), "Add selected meshes, or a blank row to enter a name."),
            ("Up", partial(self._move_row, -1), "Import the selected source earlier."),
            ("Down", partial(self._move_row, 1), "Import the selected source later."),
            ("Remove", self._remove_row, "Remove the selected entry from this list."),
        ):
            button = ui_qt.QtWidgets.QPushButton(label)
            button.setToolTip(tip)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        self.content_layout.addLayout(buttons)
        self.add_module_attr_widget_dictionary_editor(
            "weight_defaults", nice_name="Per-shape defaults",
            dict_editor_tooltip='Use an alias or a node and alias, e.g. {"smile": 0.25, "eyes.blink": 0.1}.',
        )
        self.add_widget_separator_line(label_text="Animator Attributes")
        self._add_scene_field("control_object", "Optional object to receive weight attributes")
        for bound in ("minimum", "maximum"):
            layout = ui_qt.QtWidgets.QHBoxLayout()
            self.content_layout.addLayout(layout)
            enabled = self.add_module_attr_widget_checkbox(f"has_{bound}", layout=layout)
            field = self.add_module_attr_widget_double_spinbox(
                bound, layout=layout, min_double=-1e12, max_double=1e12, step=0.1,
            )
            field.setEnabled(enabled.isChecked())
            enabled.toggled.connect(field.setEnabled)
        channel_options = ui_qt.QtWidgets.QHBoxLayout()
        self.content_layout.addLayout(channel_options)
        self.add_module_attr_widget_checkbox("keyable", layout=channel_options, tooltip="Make new attributes keyable.")
        self.add_module_attr_widget_checkbox(
            "hidden", layout=channel_options, tooltip="Create new animator attributes with Maya's Hidden flag.",
        )

    def showEvent(self, event):
        """Schedules the first fit after the surrounding scroll area lays out its scrollbars.

        Args:
            event (QShowEvent): Widget show event.
        """
        super().showEvent(event)
        if self._initial_column_timer is not None:
            self._initial_column_timer.start(0)

    def _fit_initial_columns(self):
        """Fits the node and default to their contents and gives the source the remaining width."""
        self._initial_column_timer.deleteLater()
        self._initial_column_timer = None
        header = self.table.horizontalHeader()
        self.table.resizeColumnToContents(1)
        self.table.resizeColumnToContents(2)
        available = self.table.viewport().width() - self.table.columnWidth(2)
        source_minimum = header.sectionSizeHint(0)
        node_limit = max(header.sectionSizeHint(1), available - source_minimum)
        node_width = min(self.table.columnWidth(1), node_limit)
        self.table.setColumnWidth(1, node_width)
        self.table.setColumnWidth(0, max(source_minimum, available - node_width))

    def _add_scene_field(self, name, placeholder):
        """Adds an editable object name with a Maya selection picker.

        Args:
            name (str): Module property name.
            placeholder (str): Hint for an empty field.
        """
        layout = ui_qt.QtWidgets.QHBoxLayout()
        self.content_layout.addLayout(layout)
        field = self.add_module_attr_widget_text_field(name, placeholder=placeholder, layout=layout)
        button = ui_qt.QtWidgets.QPushButton("Use Selected")
        button.clicked.connect(partial(self._pick_object, field))
        layout.addWidget(button)

    def _pick_object(self, field):
        """Fills a field from the active Maya selection.

        Args:
            field (QLineEdit): Name field to update.
        """
        import maya.cmds as cmds

        selected = cmds.ls(selection=True, objectsOnly=True) or []
        if len(selected) == 1:
            field.setText(selected[0])
        else:
            cmds.warning("Select one object to fill this field.")

    def _confirm_merge(self, checkbox, enabled):
        """Confirms enabling Maya's native overwrite behavior for populated nodes.

        Args:
            checkbox (QCheckBox): Merge setting.
            enabled (bool): Requested state.
        """
        if enabled:
            dialog = ui_qt.QtWidgets.QMessageBox
            buttons = ui_qt.QtLib.StandardButton
            answer = dialog.question(self, "Replace Matching Shapes", "Allow .shp imports to replace matching "
                                     "target deltas on the configured nodes during builds?",
                                     buttons.Yes | buttons.No, buttons.No)
            if answer != buttons.Yes:
                checkbox.setChecked(False)

    def _refresh_rows(self, selected=-1):
        """Displays entries in build order.

        Args:
            selected (int): Row to select after rebuilding the table.
        """
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(len(self.module.import_list))
            for row, entry in enumerate(self.module.import_list):
                for column, value in enumerate((entry["source"], entry.get("node", ""), entry.get("default", 0.0))):
                    self.table.setItem(row, column, ui_qt.QtWidgets.QTableWidgetItem(str(value)))
        finally:
            self.table.blockSignals(False)
        if 0 <= selected < self.table.rowCount():
            self.table.setCurrentCell(selected, 0)

    @staticmethod
    def _convert_project_paths_enabled():
        """Reads the current Auto Rigger path automation preference.

        Returns:
            bool: Whether new shape paths should use the project directory token.
        """
        return prefs.Prefs(RiggerConstants.PREFS_FILENAME).get_bool(
            RiggerConstants.PREFS_KEY_ON_SET_PATH_ABS_TO_RELATIVE, default=True
        )

    def _show_table_menu(self, position):
        """Offers file import on the table and inline path editing on a source cell.

        Args:
            position (QPoint): Click position in the table viewport.
        """
        viewport = self.table.viewport()
        index = self.table.indexAt(position)
        if index.isValid() and index.column() in (0, 1):
            self.table.setCurrentIndex(index)
            self.table.edit(index)
            editor = self.table.indexWidget(index)
            if isinstance(editor, ui_qt.QtWidgets.QLineEdit):
                local = editor.mapFromGlobal(viewport.mapToGlobal(position))
                editor.setCursorPosition(editor.cursorPositionAt(local))
                self._show_editor_menu(editor, index, local)
                return
        menu = ui_qt.QtWidgets.QMenu(self.table)
        actions = self._add_import_actions(menu, index)
        chosen = menu.exec_(viewport.mapToGlobal(position))
        if chosen in actions:
            actions[chosen]()
        menu.deleteLater()

    def _add_import_actions(self, menu, index):
        """Adds selection actions for the clicked cell and append actions for the table.

        Args:
            menu (QMenu): Import menu.
            index (QModelIndex): Clicked cell, or an invalid index in empty table space.

        Returns:
            dict: Menu actions mapped to handlers to run after the popup closes.
        """
        actions = {}
        if index.isValid() and index.column() in (0, 1):
            label = "Use Selected Mesh" if index.column() == 0 else "Use Selected Blend Shape Node"
            actions[menu.addAction(label)] = partial(self._use_selected, index)
        actions[menu.addAction("Add Selected Meshes")] = partial(self._add_meshes, False)
        actions[menu.addAction("Add .shp Files…")] = self._add_files
        return actions

    def _show_editor_menu(self, editor, index, position):
        """Adds selection actions and source path variables to the standard text menu.

        Args:
            editor (QLineEdit): Source being edited.
            index (QModelIndex): Source cell associated with the editor.
            position (QPoint): Click position in the editor.
        """
        if not editor.hasSelectedText():
            editor.setCursorPosition(editor.cursorPositionAt(position))
        item = self.table.itemFromIndex(index)
        if item is None:
            return
        source = editor.text()
        cursor = editor.cursorPosition()
        start = editor.selectionStart()
        length = editor.selectionLength()
        menu = editor.createStandardContextMenu()
        menu.addSeparator()
        actions = self._add_import_actions(menu, index)
        if index.column() == 1:
            chosen = menu.exec_(editor.mapToGlobal(position))
            if chosen in actions:
                actions[chosen]()
            menu.deleteLater()
            return
        variable_menu = menu.addMenu("Insert Environment Variable")
        for token in sorted(self.module.get_module_environment_variables()):
            variable_menu.addAction(token).setData(token)
        portable = self.module.project_shape_path(source.strip())
        convert = menu.addAction("Convert to {project-dir}")
        convert.setEnabled(portable != source.strip())
        chosen = menu.exec_(editor.mapToGlobal(position))
        if chosen in actions:
            actions[chosen]()
        elif chosen == convert:
            current = self.table.indexWidget(index)
            if current:
                current.setText(portable)
            item.setText(portable)
        elif chosen in variable_menu.actions():
            # Dismissing a popup can commit and close Qt's transient cell editor.
            if not self.table.indexWidget(index):
                self.table.editItem(item)
            current = self.table.indexWidget(index)
            current.setText(source)
            if start >= 0:
                current.setSelection(start, length)
            else:
                current.setCursorPosition(cursor)
            current.insert(chosen.data())
            self.source_delegate.commitData.emit(current)
        menu.deleteLater()

    def _edit_cell(self, item):
        """Commits a cell edit and restores the previous value for invalid weights.

        Args:
            item (QTableWidgetItem): Edited cell.
        """
        key = ("source", "node", "default")[item.column()]
        value = item.text().strip()
        entry = self.module.import_list[item.row()]
        if key == "source" and value.lower().endswith(".shp") and self._convert_project_paths_enabled():
            value = self.module.project_shape_path(value)
            if item.text() != value:
                item.setText(value)
                return
        if key == "default":
            try:
                value = float(value)
                if not math.isfinite(value):
                    raise ValueError
            except ValueError:
                item.setText(str(entry.get(key, 0.0)))
                return
        entry[key] = value

    def _append_sources(self, sources):
        """Appends import entries and selects the last one.

        Args:
            sources (list): Paths or mesh names.
        """
        if sources:
            self.module.import_list.extend({"source": source, "node": "", "default": 0.0} for source in sources)
            self._refresh_rows(len(self.module.import_list) - 1)

    def _add_files(self):
        """Browses for native shape files and stores portable project paths."""
        files = file_dialog.file_dialog(parent=self, caption="Add Blend Shapes", file_filter="Shape files (*.shp)",
                                        multiple_files=True)
        if files and self._convert_project_paths_enabled():
            files = [self.module.project_shape_path(path) for path in files]
        self._append_sources(files)

    @staticmethod
    def _selected_meshes():
        """Resolves selected mesh shapes or transforms using Maya's shortest unique names.

        Returns:
            list: Valid source names in selection order.
        """
        import maya.cmds as cmds
        from gt.core import blendshape

        meshes = []
        for name in dict.fromkeys(cmds.ls(selection=True, objectsOnly=True) or []):
            try:
                blendshape.resolve_blendshape_mesh(name)
            except (ValueError, RuntimeError):
                continue
            meshes.append(name)
        return meshes

    def _use_selected(self, index):
        """Sets the clicked cell from a mesh or a blendShape deformer in the Maya selection.

        Args:
            index (QModelIndex): Destination cell.
        """
        import maya.cmds as cmds
        from gt.core import blendshape

        if index.column() == 0:
            names = self._selected_meshes()
            hint = "Select one polygon mesh to set this source."
        else:
            names = cmds.ls(selection=True, type="blendShape") or []
            if not names:
                meshes = self._selected_meshes()
                if len(meshes) == 1:
                    shape = blendshape.resolve_blendshape_mesh(meshes[0])
                    history = cmds.listHistory(shape, pruneDagObjects=True) or []
                    if history:
                        names = cmds.ls(history, type="blendShape") or []
            hint = "Select one blendShape node, or a mesh with exactly one blendShape deformer."
        if len(names) != 1:
            cmds.warning(hint)
            return
        editor = self.table.indexWidget(index)
        if editor:
            editor.setText(names[0])
        self.table.itemFromIndex(index).setText(names[0])

    def _add_meshes(self, allow_blank=True):
        """Appends selected meshes, optionally allowing a blank row for manual entry.

        Args:
            allow_blank (bool): Allow a blank entry when nothing is selected.
        """
        import maya.cmds as cmds

        meshes = self._selected_meshes()
        if not meshes and allow_blank and not cmds.ls(selection=True):
            meshes = [""]
        if meshes:
            self._append_sources(meshes)
        else:
            cmds.warning("Select polygon meshes to add to the import list.")

    def _move_row(self, direction):
        """Moves a selected entry by one position.

        Args:
            direction (int): Signed row offset.
        """
        row = self.table.currentRow()
        index = row + direction
        entries = self.module.import_list
        if row >= 0 and 0 <= index < len(entries):
            entries.insert(index, entries.pop(row))
            self._refresh_rows(index)

    def _remove_row(self):
        """Removes the selected entry from the module."""
        row = self.table.currentRow()
        if row >= 0:
            self.module.import_list.pop(row)
            self._refresh_rows(min(row, self.table.rowCount() - 2))
