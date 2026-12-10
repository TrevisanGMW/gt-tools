"""
Control Picker Controller

Connects the view and the model: picker documents (new/open/save/close), scene bindings and rig
instances, Maya selection sync, animator clicks and menus, and running actions.
Editing operations live in ``control_picker_edit_controller``.
"""

import logging
import os

from gt.core.control_picker import picker_actions
from gt.core.control_picker import picker_constants as core_constants
from gt.core.control_picker import picker_serialization
from gt.core.control_picker import picker_variables
from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker import control_picker_dialogs as dialogs
from gt.tools.control_picker import control_picker_runtime as runtime
from gt.tools.control_picker import control_picker_templates as templates
from gt.tools.control_picker import control_picker_widgets as widgets
from gt.tools.control_picker.control_picker_action_editor import get_action_icon
from gt.tools.control_picker.control_picker_canvas import build_render_style
from gt.tools.control_picker.control_picker_edit_controller import ControlPickerEditController
from gt.tools.control_picker.control_picker_model import make_element_key
import gt.ui.file_dialog as ui_file_dialog
import gt.ui.qt_import as ui_qt
from gt.ui.qt_utils import StatusLine

logger = logging.getLogger(__name__)

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets

VARIABLE_REFERENCES_TOOLTIP = (
    "Shows where each variable is used in the current picker and lists the uses of the selected variable "
    "below the table.\n"
    "Scanned: picker settings, canvas menu actions, components (path, remap) and every element "
    '(image paths and action parameters, including Python code that reads env["name"]).\n\n'
    "Not detected:\n"
    '\u2022 Contents of external files, such as scripts run by a "Run Script File" action.\n'
    "\u2022 Variable names built at runtime in Python code.\n\n"
    "Click Refresh after editing the picker to scan it again."
)
VARIABLE_REFERENCE_KIND_LABELS = {
    "project": ("picker setting", "picker settings"),
    "component": ("component", "components"),
    "element": ("element", "elements"),
    "variable": ("variable", "variables"),
}

HELP_TEXT = """<b>Animating</b><br>
Click a button to select its controls. Shift adds, Ctrl removes, Ctrl+Shift toggles.<br>
Drag on an empty area to select several buttons. Right-click a button for its actions,<br>
or an empty area for picker actions, layers and Frame All.<br>
Middle mouse pans, the wheel zooms, F frames everything.<br>
Pick the rig in the top-right list. With "Follow Selection" (on by default), selecting a control in Maya
switches to its rig. To drive several rigs at once, select a control of each rig in Maya and use
Scene > Use Rigs from Maya Selection (or the broadcast button).<br><br>
<b>Editing</b> (Edit > Enter Edit Mode or Ctrl+E; the pencil button can be shown in Preferences)<br>
Add elements with the "+" menu or by right-clicking an empty area of the canvas.
"One Button per Selected Control" creates a button for each control selected in Maya.
Drag to move, use handles to resize (Shift keeps proportions). Arrow keys nudge (Shift for larger steps).<br>
Structure: Picker (top tabs) > View (tabs above the canvas) > Component (bold outliner rows) > Element.
The bar above the canvas shows where the selection lives; click a part to open its settings.<br>
Lock background shapes (right-click > Lock) so they cannot be grabbed on the canvas; select them in the outliner.
Outliner right-click: Order in Outliner (move, sort by X/Y/name) and Outliner Color.
Element > Draw Order keeps backgrounds behind whatever the outliner order is.<br>
Mode buttons (framed group in the toolbar): Snap, Coordinates and Safe Frame. While Safe Frame is on,
right-click the canvas to size the frame.<br>
The crosshair button shows canvas coordinates; while it is on, right-click to set the mirror axis or a new center.
Picker > "Show parent/child lines" draws element parent links for animators too.<br>
Shapes come from Maya NURBS curves: draw a curve with Maya's tools, select it and use "From Selected Curve".
Curves are flattened on the plane chosen in Preferences.<br>
Components group elements. Export one as a .pickercomp file and link it in other pickers to reuse it,
with an offset, mirror or target remap per instance.<br><br>
<b>Storage</b><br>
Save the picker to a .picker file, then use Scene > Store Picker in Scene so it opens with the rig.<br>
Paths can use variables such as {picker-dir}, {scene-dir} or your own (Utilities > Environment Variables).
"""


class ControlPickerController:
    """Connects the Control Picker view and model."""

    def __init__(self, model, view):
        """Initializes the controller and shows the view.

        Args:
            model (ControlPickerModel): Model instance.
            view (ControlPickerView): View instance.
        """
        self.model = model
        self.view = view
        self.view.controller = self
        self.display_elements = {}
        self.image_cache = {}
        self.scene_job_ids = []
        self.reference_callback_ids = []
        self.is_scene_rescan_pending = False
        self.open_dialogs = []
        self.variables_dialog = None
        self.scanned_namespaces = set()
        self.is_closing = False
        self.edit = ControlPickerEditController(self)
        self.connect_view()
        self.apply_display_preferences()
        self.view.show()
        if self.model.get_preference(constants.PREF_AUTO_LOAD_SCENE):
            self.load_scene_pickers(quiet=True)
        if not self.model.documents:
            self.model.add_document(self.model.create_document())
        self.refresh_document(frame=True)
        self.setup_scene_jobs()

    # ------------------------------------------------------------------ Setup
    def get_action_hooks(self):
        """Gets hooks used by the action editors.

        Returns:
            dict: Hook callables.
        """
        return {
            "get_selection": runtime.get_selected_names,
            "get_channel_box": runtime.get_channel_box_attributes,
            "get_switch_types": picker_actions.get_switch_type_options,
            "test_run": self.test_run_action,
            "collapse_path": self.collapse_path,
        }

    def connect_view(self):
        """Connects view signals."""
        view = self.view
        menu_handlers = {
            "new": self.new_document,
            "open": self.open_document,
            "save": lambda: self.save_document(),
            "save_as": lambda: self.save_document(save_as=True),
            "close": lambda: self.close_document(self.model.current_index),
            "preferences": self.open_preferences,
            "edit_mode": lambda: self.set_edit_mode(view.menu_actions["edit_mode"].isChecked()),
            "frame_all": self.view.canvas.frame_all,
            "frame_selection": self.frame_selection,
            "reset_zoom": lambda: (self.view.canvas.stop_auto_framing(), self.view.canvas.set_zoom(1.0)),
            "bind": self.bind_to_scene,
            "update_binding": self.update_scene_binding,
            "unbind": self.unbind_from_scene,
            "load_scene": lambda: self.load_scene_pickers(quiet=False),
            "refresh_rigs": self.refresh_rigs,
            "follow_selection": lambda: self.set_follow_selection(view.menu_actions["follow_selection"].isChecked()),
            "broadcast": self.show_broadcast_menu,
            "use_selected_rigs": self.use_rigs_from_selection,
            "open_templates_dir": lambda: self.open_folder(templates.get_user_template_dir()),
            "open_shapes_dir": lambda: self.open_folder(self.edit.get_user_shape_folder(create=True)),
            "variables": self.show_variables,
            "help": self.show_help,
        }
        for key, handler in menu_handlers.items():
            view.menu_actions[key].triggered.connect(lambda checked=False, function=handler: function())
        view.menu_actions["show_top_bar"].toggled.connect(self.toggle_top_bar)
        view.menu_actions["frame_on_resize"].toggled.connect(self.set_frame_on_resize)
        view.recent_menu.aboutToShow.connect(self.build_recent_menu)
        view.templates_menu.aboutToShow.connect(self.build_templates_menu)
        self.build_templates_menu()
        view.title_changed_callback = lambda title: runtime.set_workspace_control_label(view, title)
        view.layers_menu.aboutToShow.connect(lambda: self.build_layers_menu(view.layers_menu))
        view.document_tabs.currentChanged.connect(self.on_document_tab_changed)
        view.document_tabs.tabCloseRequested.connect(self.close_document)
        view.view_tabs.currentChanged.connect(self.on_view_tab_changed)
        view.rig_combo.currentIndexChanged.connect(self.on_rig_changed)
        view.follow_button.toggled.connect(self.set_follow_selection)
        view.broadcast_button.clicked.connect(lambda checked=False: self.show_broadcast_menu())
        view.refresh_button.clicked.connect(lambda checked=False: self.refresh_rigs())
        view.outliner.filter_changed.connect(self.on_search_changed)
        view.edit_mode_button.toggled.connect(self.set_edit_mode)
        canvas = view.canvas
        canvas.element_clicked.connect(self.on_element_clicked)
        canvas.element_double_clicked.connect(self.on_element_double_clicked)
        canvas.area_selected.connect(self.on_area_selected)
        canvas.empty_clicked.connect(self.on_empty_clicked)
        canvas.context_menu_requested.connect(self.on_context_menu)
        canvas.mouse_left.connect(self.on_mouse_left)
        self.edit.connect_view()
        view.set_close_callback(self.on_close)
        follow_enabled = bool(self.model.get_preference(constants.PREF_FOLLOW_SELECTION))
        self.set_toggle_state(view.follow_button, follow_enabled)
        self.set_toggle_state(view.menu_actions["follow_selection"], follow_enabled)
        frame_on_resize = bool(self.model.get_preference(constants.PREF_FRAME_ON_RESIZE))
        self.set_toggle_state(view.menu_actions["frame_on_resize"], frame_on_resize)
        view.canvas.set_frame_on_resize(frame_on_resize)

    def apply_display_preferences(self):
        """Applies canvas preferences."""
        self.view.canvas.set_display_options(
            show_grid=self.model.get_preference(constants.PREF_SHOW_GRID),
            snap_enabled=self.model.get_preference(constants.PREF_SNAP_ENABLED),
            snap_step=self.model.get_preference(constants.PREF_SNAP_STEP),
            zoom_sensitivity=self.model.get_preference(constants.PREF_ZOOM_SENSITIVITY),
        )
        self.view.set_snap_state(bool(self.model.get_preference(constants.PREF_SNAP_ENABLED)))
        self.view.set_interface_visibility(
            show_top_bar=self.model.get_preference(constants.PREF_SHOW_TOP_BAR),
            show_status_bar=self.model.get_preference(constants.PREF_SHOW_STATUS_BAR),
            show_edit_button=self.model.get_preference(constants.PREF_SHOW_EDIT_BUTTON),
        )

    def set_frame_on_resize(self, enabled):
        """Turns "Frame on Window Resize" on or off and remembers it.

        Args:
            enabled (bool): State.
        """
        self.model.set_preference(constants.PREF_FRAME_ON_RESIZE, bool(enabled))
        self.view.canvas.set_frame_on_resize(enabled)
        if enabled:
            self.set_status("Frame on Window Resize: on. The picker is framed again whenever the window changes size.")
        else:
            self.set_status("Frame on Window Resize: off.")

    def toggle_top_bar(self, checked):
        """Shows or hides the top bar (picker tabs and active rig) and remembers the choice.

        Args:
            checked (bool): Visible when True.
        """
        self.model.set_preferences({constants.PREF_SHOW_TOP_BAR: bool(checked)})
        self.apply_display_preferences()
        if not checked:
            self.set_status("Top bar hidden. Show it again with View > Show Top Bar.")

    def setup_scene_jobs(self):
        """Listens to selection and scene changes (jobs die with the window)."""
        runtime.kill_scene_jobs(self.scene_job_ids)
        parent = runtime.get_workspace_control_name(self.view)
        self.scene_job_ids = runtime.create_scene_jobs(
            {
                "SelectionChanged": self.on_maya_selection_changed,
                "SceneOpened": lambda: runtime.eval_deferred(self.on_scene_changed),
                "NewSceneOpened": lambda: runtime.eval_deferred(self.on_scene_changed),
            },
            parent=parent,
        )
        runtime.remove_reference_callbacks(self.reference_callback_ids)
        self.reference_callback_ids = runtime.create_reference_callbacks(self.request_scene_rescan)

    def request_scene_rescan(self):
        """Schedules one rescan after rigs are referenced, imported, unloaded or removed.

        A single file operation sends several notifications, so they are merged into one deferred rescan.
        """
        if self.is_closing or self.is_scene_rescan_pending:
            return
        try:
            self.view.objectName()
        except RuntimeError:
            # The window was deleted without closing normally: stop listening.
            self.is_closing = True
            runtime.remove_reference_callbacks(self.reference_callback_ids)
            self.reference_callback_ids = []
            return
        self.is_scene_rescan_pending = True
        runtime.eval_deferred(self.on_scene_contents_changed)

    @staticmethod
    def set_toggle_state(widget, checked):
        """Sets a checkable widget or action without emitting signals.

        Args:
            widget (QObject): Checkable button or action.
            checked (bool): State.
        """
        blocked = widget.blockSignals(True)
        widget.setChecked(bool(checked))
        widget.blockSignals(blocked)

    def set_status(self, text, status=StatusLine.INFO):
        """Shows a status message.

        Args:
            text (str): Message.
            status (str, optional): StatusLine value.
        """
        if not self.model.get_preference(constants.PREF_SHOW_STATUS_BAR):
            runtime.write_maya_status(text, status, prefix=constants.TOOL_NAME)
            return
        try:
            self.view.set_status(text, status)
        except RuntimeError:
            logger.info(text)

    def get_document(self):
        """Gets the current document.

        Returns:
            PickerDocument or None: Document.
        """
        return self.model.get_current_document()

    # ------------------------------------------------------------------ Documents
    def new_document(self):
        """Creates a new picker."""
        document = self.model.create_document()
        self.model.add_document(document)
        self.refresh_document(frame=True)
        self.set_edit_mode(True)
        self.set_status("New picker. Add buttons with the toolbar or from the selected controls.")

    def open_document(self, file_path=None):
        """Opens a picker file.

        Args:
            file_path (str, optional): File to open. Asks when None.
        """
        if not file_path:
            file_path = ui_file_dialog.file_dialog(
                caption="Open Picker",
                parent=self.view,
                starting_directory=self.model.get_preference(constants.PREF_LAST_DIRECTORY) or None,
                file_filter=core_constants.PROJECT_FILE_FILTER,
            )
        if not file_path:
            return
        existing_document = self.model.find_document_by_file(file_path)
        if existing_document:
            self.model.set_current_index(self.model.documents.index(existing_document))
            self.refresh_document(frame=True)
            self.set_status(f'"{existing_document.project.name}" is already open.')
            return
        try:
            document = self.model.read_document(file_path, scene_context=self.get_scene_context())
        except Exception as error:
            self.set_status(f"Unable to open picker: {error}", StatusLine.ERROR)
            return
        self.attach_scene_bindings(document)
        self.model.add_document(document, replace_placeholder=True)
        self.model.add_recent_file(file_path)
        self.refresh_document(frame=True)
        self.report_load_messages(document, f'Opened "{os.path.basename(file_path)}".')

    def report_load_messages(self, document, success_text):
        """Shows load warnings or a success message.

        Args:
            document (PickerDocument): Loaded document.
            success_text (str): Message when nothing went wrong.
        """
        if document.load_messages:
            self.set_status(" | ".join(document.load_messages), StatusLine.WARNING)
        else:
            self.set_status(success_text, StatusLine.SUCCESS)

    def build_templates_menu(self):
        """Fills the templates menu with package and user templates."""
        from gt.ui import qt_utils as ui_qt_utils

        menu = self.view.templates_menu
        menu.clear()
        sections = (
            ("Package Templates", templates.list_package_templates(), "ui_templates_package"),
            ("User Templates", templates.list_user_templates(), "ui_templates"),
        )
        for section_title, section_templates, icon_name in sections:
            ui_qt_utils.add_labeled_separator(menu=menu, text=section_title)
            for template in section_templates:
                template_action = widgets.add_icon_action(
                    menu,
                    icon_name,
                    template["name"],
                    callback=lambda path=template["path"]: self.new_document_from_template(path),
                    tooltip=f'Creates a new, unsaved picker from this template.\n{template["path"]}',
                )
                template_action.setStatusTip(template["path"])
            if not section_templates:
                menu.addAction("No Templates Found").setEnabled(False)
        ui_qt_utils.add_labeled_separator(menu=menu, text="Template Folder")
        widgets.add_icon_action(
            menu,
            "ui_open_external",
            "Open Templates Folder",
            callback=lambda: self.open_folder(templates.get_user_template_dir()),
            tooltip="Opens the folder of your templates (created when missing).\n"
            "Pickers saved there appear under User Templates.",
        )
        widgets.add_icon_action(
            menu,
            "ui_templates",
            "Save Current as Template...",
            callback=self.save_current_as_template,
            tooltip="Saves a copy of the current picker in your templates folder.",
        )

    def new_document_from_template(self, template_path):
        """Opens a template as a new, unsaved picker (the template file is never modified).

        Args:
            template_path (str): Template file.
        """
        try:
            document = self.model.read_document(template_path, scene_context=self.get_scene_context())
        except Exception as error:
            self.set_status(f"Unable to open template: {error}", StatusLine.ERROR)
            return
        document.project.file_path = ""
        document.source = constants.SOURCE_NEW
        self.model.add_document(document, replace_placeholder=True)
        self.refresh_instances(document)
        self.refresh_document(frame=True)
        self.report_load_messages(
            document, f'Created "{document.project.name}" from a template. Use File > Save As to keep it.'
        )

    def save_current_as_template(self):
        """Saves a copy of the current picker as a user template."""
        document = self.get_document()
        if document is None:
            return
        template_name, accepted = QtWidgets.QInputDialog.getText(
            self.view, "Save as Template", "Template name:", text=document.project.name
        )
        template_path = templates.build_user_template_path(template_name) if accepted else ""
        if not template_path:
            return
        if os.path.isfile(template_path):
            answer = QtWidgets.QMessageBox.question(
                self.view,
                "Save as Template",
                f'The template "{os.path.basename(template_path)}" already exists. Replace it?',
            )
            if answer != QtWidgets.QMessageBox.StandardButton.Yes:
                self.set_status("Template not saved.")
                return
        original_path = document.project.file_path
        try:
            os.makedirs(os.path.dirname(template_path), exist_ok=True)
            picker_serialization.write_project_file(document.project, template_path)
        except Exception as error:
            self.set_status(f"Unable to save template: {error}", StatusLine.ERROR)
            return
        finally:
            document.project.file_path = original_path
        self.set_status(f'Saved template "{template_path}".', StatusLine.SUCCESS)

    def open_folder(self, folder_path):
        """Creates a folder when missing and opens it in the file browser.

        Args:
            folder_path (str): Folder.
        """
        folder_path = self.normalize_folder_path(folder_path)
        if not folder_path:
            self.set_status("Unable to resolve the folder.", StatusLine.WARNING)
            return
        try:
            if not os.path.isdir(folder_path):
                os.makedirs(folder_path)
                self.set_status(f'Created "{folder_path}".')
        except OSError as error:
            self.set_status(f'Unable to create "{folder_path}": {error}', StatusLine.ERROR)
            return
        from gt.utils.system import open_file_dir

        open_file_dir(folder_path)
        self.set_status(f'Opened "{folder_path}".')

    @staticmethod
    def normalize_folder_path(folder_path):
        """Normalizes a folder path for the file browser (mixed slashes make Explorer open another folder).

        Args:
            folder_path (str): Folder path.

        Returns:
            str: Absolute, normalized path, or "" for empty or relative paths.
        """
        folder_path = os.path.expanduser(str(folder_path or "").strip())
        if not folder_path or not os.path.isabs(folder_path):
            return ""
        return os.path.normpath(folder_path)

    def build_recent_menu(self):
        """Fills the recent files menu."""
        self.view.set_recent_files(self.model.get_recent_files(), open_callback=self.open_document)

    def save_document(self, save_as=False, document=None):
        """Saves a picker file and updates writable scene bindings.

        Args:
            save_as (bool, optional): Always asks for a destination.
            document (PickerDocument, optional): Document to save. Defaults to the current one.

        Returns:
            bool: True when saved.
        """
        document = document or self.get_document()
        if document is None:
            return False
        file_path = document.project.file_path
        if save_as or not file_path:
            default_name = f"{document.project.name or 'picker'}{core_constants.PROJECT_EXTENSION}"
            starting_directory = (
                os.path.dirname(file_path) if file_path else self.model.get_preference(constants.PREF_LAST_DIRECTORY)
            )
            file_path = ui_file_dialog.file_dialog(
                caption="Save Picker",
                parent=self.view,
                write_mode=True,
                starting_directory=os.path.join(starting_directory or "", default_name),
                file_filter=core_constants.PROJECT_FILE_FILTER,
            )
            if not file_path:
                return False
            if not file_path.lower().endswith(core_constants.PROJECT_EXTENSION):
                file_path += core_constants.PROJECT_EXTENSION
        try:
            from gt.core.control_picker import picker_serialization

            picker_serialization.write_project_file(document.project, file_path)
        except Exception as error:
            self.set_status(f"Unable to save picker: {error}", StatusLine.ERROR)
            return False
        document.project.file_path = file_path
        document.source = constants.SOURCE_FILE
        document.undo.set_clean()
        self.model.add_recent_file(file_path)
        binding_message = self.write_document_bindings(document)
        self.refresh_tabs()
        self.edit.refresh_project_panel()
        self.set_status(f'Saved "{file_path}".{binding_message}', StatusLine.SUCCESS)
        return True

    def write_document_bindings(self, document):
        """Updates the scene copies of a document after saving.

        Args:
            document (PickerDocument): Saved document.

        Returns:
            str: Extra status text.
        """
        from gt.core.control_picker import picker_scene

        updated_count = 0
        skipped_nodes = []
        for binding in document.bindings:
            if binding.is_referenced:
                skipped_nodes.append(binding.node)
                continue
            try:
                picker_scene.write_binding(binding.node, document.project)
                updated_count += 1
            except Exception as error:
                logger.warning(f'Unable to update binding "{binding.node}". Issue: {error}')
                skipped_nodes.append(binding.node)
        document.has_unsaved_binding_changes = bool(skipped_nodes)
        text = f" Scene copy updated ({updated_count})." if updated_count else ""
        if skipped_nodes:
            text += f" Referenced bindings not updated: {', '.join(skipped_nodes)}."
        return text

    def confirm_close_document(self, document):
        """Asks to save unsaved changes.

        Args:
            document (PickerDocument): Document to close.

        Returns:
            bool: True when closing can continue.
        """
        if not document.is_dirty():
            return True
        buttons = QtWidgets.QMessageBox.StandardButton
        answer = QtWidgets.QMessageBox.question(
            self.view,
            "Unsaved Changes",
            f'"{document.project.name}" has unsaved changes. Save them?',
            buttons.Save | buttons.Discard | buttons.Cancel,
            buttons.Save,
        )
        if answer == buttons.Cancel:
            return False
        if answer == buttons.Save:
            return self.save_document(document=document)
        return True

    def close_document(self, index):
        """Closes a document.

        Args:
            index (int): Document index.
        """
        if not 0 <= index < len(self.model.documents):
            return
        if not self.confirm_close_document(self.model.documents[index]):
            return
        self.model.remove_document(index)
        if not self.model.documents:
            self.model.add_document(self.model.create_document())
        self.refresh_document(frame=True)

    def on_document_tab_changed(self, index):
        """Switches documents.

        Args:
            index (int): Tab index.
        """
        if index < 0 or index == self.model.current_index:
            return
        self.model.set_current_index(index)
        self.refresh_document(frame=True)

    def on_view_tab_changed(self, index):
        """Switches views.

        Args:
            index (int): Tab index.
        """
        document = self.get_document()
        view_id = self.view.view_tabs.tabData(index)
        if document is None or not view_id or view_id == document.view_id:
            return
        document.view_id = view_id
        document.edit_selection = []
        self.refresh_canvas(frame=True)
        self.edit.refresh_edit_panels()

    # ------------------------------------------------------------------ Scene bindings
    def get_scene_context(self):
        """Gets the scene context (empty outside Maya).

        Returns:
            dict: {"scene_path", "maya_project_dir"}.
        """
        from gt.core.control_picker import picker_scene

        return picker_scene.get_scene_context()

    def load_scene_pickers(self, quiet=True):
        """Opens every picker bound in the scene, grouping identical pickers into one tab.

        Pickers are found through their binding attribute, so namespaces, references and imports do not matter.

        Args:
            quiet (bool, optional): Skips the "nothing found" message.

        Returns:
            list: Documents that were added or received new picker data (new binding or grouped picker).
        """
        if runtime.get_cmds() is None:
            return []
        import gt.core.control_picker as core_picker

        loaded_names = []
        changed_documents = []
        merged_count = 0
        messages = []
        prefer_scene_copies = (
            self.model.get_preference(constants.PREF_SCENE_COPY_PRIORITY) != constants.SCENE_COPY_PRIORITY_RIG
        )
        override_notes = []
        for binding, project, message in core_picker.read_scene_projects(prefer_scene_copies=prefer_scene_copies):
            if message:
                messages.append(message)
            if project is None:
                continue
            document = self.find_matching_document(project)
            if document is None:
                document = self.model.create_document(project, source=constants.SOURCE_SCENE)
                self.model.add_document(document, make_current=not loaded_names, replace_placeholder=True)
                loaded_names.append(project.name)
            elif project.id not in document.get_project_ids():
                document.merged_project_ids.add(project.id)
                merged_count += 1
            elif document.bindings and any(
                existing.is_referenced != binding.is_referenced for existing in document.bindings
            ):
                used_copy = "animation scene" if prefer_scene_copies else "rig file"
                override_notes.append(f'"{document.project.name}" uses the {used_copy} copy')
            if all(existing.node != binding.node for existing in document.bindings):
                document.bindings.append(binding)
                if document not in changed_documents:
                    changed_documents.append(document)
        for document in self.model.documents:
            self.refresh_instances(document)
        merged_text = f" {merged_count} identical picker(s) grouped." if merged_count else ""
        if override_notes:
            merged_text += f" {'; '.join(override_notes)} (Preferences > Storage > Prefer)."
        if messages:
            self.set_status(" | ".join(messages), StatusLine.WARNING)
        elif loaded_names:
            self.set_status(f"Loaded from scene: {', '.join(loaded_names)}.{merged_text}", StatusLine.SUCCESS)
        elif merged_count:
            self.set_status(merged_text.strip())
        elif not quiet:
            self.set_status("No new picker found in the scene.")
        if not quiet:
            self.refresh_document(frame=True)
        return changed_documents

    def find_matching_document(self, project):
        """Finds the open document that a scene picker should be grouped into.

        Args:
            project (PickerProject): Picker read from the scene.

        Returns:
            PickerDocument or None: Document with the same id, or with the same content when the
                "Group Pickers" preference allows it.
        """
        document = self.model.find_document_by_project_id(project.id)
        if document is not None:
            return document
        if self.model.get_preference(constants.PREF_SCENE_DUPLICATES) != constants.SCENE_DUPLICATES_SAME_CONTENT:
            return None
        from gt.core.control_picker import picker_serialization

        signature = picker_serialization.get_project_content_signature(project)
        for document in self.model.documents:
            if document.source != constants.SOURCE_SCENE or document.is_dirty():
                continue
            if picker_serialization.get_project_content_signature(document.project) == signature:
                return document
        return None

    def attach_scene_bindings(self, document):
        """Attaches scene bindings that belong to a document's project.

        Args:
            document (PickerDocument): Document.
        """
        self.refresh_instances(document)

    def refresh_instances(self, document):
        """Finds the rigs a document can drive.

        Args:
            document (PickerDocument): Document.
        """
        if runtime.get_cmds() is None:
            return
        from gt.core.control_picker import picker_scene

        project_ids = document.get_project_ids()
        bindings = [binding for binding in picker_scene.list_bindings() if binding.project_id in project_ids]
        document.bindings = bindings
        try:
            document.set_instances(
                picker_scene.find_rig_instances(document.project, bindings=bindings, project_ids=project_ids)
            )
        except Exception as error:
            logger.warning(f"Unable to list rigs. Issue: {error}")

    def refresh_rigs(self):
        """Refreshes rigs for the current document."""
        document = self.get_document()
        if document is None:
            return
        self.refresh_instances(document)
        self.refresh_rig_selector()
        self.refresh_scene_state()
        self.set_status(f'{len(document.instances)} rig(s) found for "{document.project.name}".')

    def bind_to_scene(self):
        """Stores the current picker in the scene."""
        document = self.get_document()
        if document is None or runtime.get_cmds() is None:
            self.set_status("Storing a picker requires Maya.", StatusLine.WARNING)
            return
        namespaces = [instance.namespace for instance in document.instances] or [document.active_namespace]
        dialog = dialogs.BindingDialog(
            document.project.name,
            namespaces,
            self.model.get_preference(constants.PREF_STORAGE_MODE),
            self.model.get_preference(constants.PREF_BINDING_TARGET),
            has_file=bool(document.project.file_path),
            parent=self.view,
            current_namespace=document.active_namespace,
            rig_root_finder=lambda namespace: runtime.find_rig_root(namespace, document.project.get_all_target_names()),
        )
        if not widgets.is_accepted(widgets.exec_dialog(dialog)):
            return
        values = dialog.get_values()
        import gt.core.control_picker as core_picker

        rig_root = runtime.find_rig_root(values["namespace"], document.project.get_all_target_names())
        try:
            node = core_picker.bind_project(
                document.project,
                namespace=values["namespace"],
                rig_root=rig_root,
                storage_mode=values["storage_mode"],
                binding_target=values["binding_target"],
            )
        except Exception as error:
            self.set_status(f"Unable to store picker: {error}", StatusLine.ERROR)
            return
        self.model.set_preferences(
            {
                constants.PREF_STORAGE_MODE: values["storage_mode"],
                constants.PREF_BINDING_TARGET: values["binding_target"],
            }
        )
        self.refresh_instances(document)
        document.active_namespace = values["namespace"]
        self.refresh_rig_selector()
        label = core_constants.STORAGE_MODE_LABELS.get(values["storage_mode"], values["storage_mode"])
        self.set_status(f'Stored on "{node}" ({label}).', StatusLine.SUCCESS)

    def update_scene_binding(self):
        """Writes the current picker into the active rig's binding."""
        document = self.get_document()
        binding = document.get_active_binding() if document else None
        if binding is None:
            self.set_status(
                "The active rig has no stored picker. Use Scene > Store Picker in Scene.", StatusLine.WARNING
            )
            return
        from gt.core.control_picker import picker_scene

        try:
            picker_scene.write_binding(binding.node, document.project)
        except Exception as error:
            self.set_status(str(error), StatusLine.ERROR)
            return
        self.set_status(f'Scene copy updated on "{binding.node}".', StatusLine.SUCCESS)

    def unbind_from_scene(self):
        """Removes the active rig's binding after confirmation."""
        document = self.get_document()
        binding = document.get_active_binding() if document else None
        if binding is None:
            self.set_status("The active rig has no stored picker.", StatusLine.WARNING)
            return
        buttons = QtWidgets.QMessageBox.StandardButton
        answer = QtWidgets.QMessageBox.question(
            self.view,
            "Remove Picker from Scene",
            f'Remove the picker stored on "{binding.node}"?\nThe picker file is not changed.',
            buttons.Yes | buttons.No,
            buttons.No,
        )
        if answer != buttons.Yes:
            return
        from gt.core.control_picker import picker_scene

        try:
            picker_scene.delete_binding(binding.node)
        except Exception as error:
            self.set_status(str(error), StatusLine.ERROR)
            return
        self.refresh_instances(document)
        self.refresh_rig_selector()
        self.set_status(f'Removed the picker stored on "{binding.node}".', StatusLine.SUCCESS)

    # ------------------------------------------------------------------ Rig selection
    def on_rig_changed(self, index):
        """Switches the active rig.

        Args:
            index (int): Combo index.
        """
        document = self.get_document()
        namespace = self.view.rig_combo.itemData(index)
        if document is None or namespace is None:
            return
        document.active_namespace = namespace
        self.refresh_scene_state()
        self.refresh_rig_selector()

    def set_follow_selection(self, enabled):
        """Enables follow selection.

        Args:
            enabled (bool): State.
        """
        self.set_toggle_state(self.view.follow_button, enabled)
        self.set_toggle_state(self.view.menu_actions["follow_selection"], enabled)
        self.model.set_preference(constants.PREF_FOLLOW_SELECTION, bool(enabled))
        self.set_status("Follow selection on." if enabled else "Follow selection off.")

    def show_broadcast_menu(self):
        """Shows the menu used to control several rigs at once."""
        document = self.get_document()
        if document is None:
            return
        menu = QtWidgets.QMenu(self.view)
        menu.setToolTipsVisible(True)
        widgets.add_icon_action(
            menu,
            "picker_from_selection",
            "Use Rigs from Maya Selection",
            callback=self.use_rigs_from_selection,
            tooltip="Select controls of several rigs in Maya first.\n"
            "The first selected rig becomes active, the others get linked and the mode turns on.",
        )
        menu.addSeparator()
        if document.broadcast_enabled:
            toggle_text, toggle_icon = "Turn Off: Control Several Rigs", "picker_broadcast_off"
        else:
            toggle_text, toggle_icon = "Turn On: Control Several Rigs", "picker_broadcast_on"
        widgets.add_icon_action(
            menu,
            toggle_icon,
            toggle_text,
            callback=lambda: self.set_broadcast_enabled(not document.broadcast_enabled),
            tooltip=constants.BROADCAST_MENU_TOGGLE_TOOLTIP,
        )
        menu.addSeparator()
        other_instances = [
            instance for instance in document.instances if instance.namespace != document.active_namespace
        ]
        if other_instances:
            header_action = menu.addAction("Rigs that receive the same clicks:")
            header_action.setEnabled(False)
        for instance in other_instances:
            # No icon: Qt then draws a real check box, so the state is visible.
            namespace_action = menu.addAction(instance.get_label())
            namespace_action.setToolTip(constants.BROADCAST_MENU_RIG_TOOLTIP)
            namespace_action.setCheckable(True)
            namespace_action.setChecked(instance.namespace in document.broadcast_namespaces)
            namespace_action.toggled.connect(
                lambda checked, namespace=instance.namespace: self.set_broadcast_namespace(namespace, checked)
            )
        if not other_instances:
            menu.addAction("No other rig found").setEnabled(False)
        self.view.keep_menu(menu)
        anchor = self.view.broadcast_button
        widgets.exec_menu(menu, anchor.mapToGlobal(anchor.rect().bottomLeft()))
        self.refresh_broadcast_state()

    def use_rigs_from_selection(self):
        """Uses the rigs selected in Maya: the first becomes active, the others receive the same clicks."""
        document = self.get_document()
        if document is None:
            return
        namespaces = runtime.get_selection_namespaces()
        if not namespaces:
            self.set_status("Select controls of one or more rigs in Maya first.", StatusLine.WARNING)
            return
        known_namespaces = {instance.namespace for instance in document.instances}
        if any(namespace not in known_namespaces for namespace in namespaces):
            self.refresh_instances(document)
            known_namespaces = {instance.namespace for instance in document.instances}
        namespaces = [namespace for namespace in namespaces if namespace in known_namespaces]
        if not namespaces:
            self.set_status("The selected controls do not belong to a rig this picker can drive.", StatusLine.WARNING)
            return
        document.active_namespace = namespaces[0]
        document.broadcast_namespaces = namespaces[1:]
        self.refresh_rig_selector()
        self.refresh_scene_state()
        self.set_broadcast_enabled(len(namespaces) > 1)

    def set_broadcast_enabled(self, enabled):
        """Turns broadcasting on or off.

        Args:
            enabled (bool): State.
        """
        document = self.get_document()
        document.broadcast_enabled = bool(enabled)
        self.refresh_rig_selector()
        count = len(document.get_namespaces())
        self.set_status(f"Clicks drive {count} rig(s)." if enabled else "Clicks drive the active rig only.")

    def refresh_broadcast_state(self):
        """Updates the "Control Several Rigs" button for the current document."""
        document = self.get_document()
        if document is None:
            self.view.set_broadcast_state("the active rig", [], False)
            return
        display_names = {instance.namespace: instance.get_display_name() for instance in document.instances}
        target_names = [
            display_names[namespace]
            for namespace in document.broadcast_namespaces
            if namespace in display_names and namespace != document.active_namespace
        ]
        active_name = display_names.get(document.active_namespace, document.active_namespace or "No Namespace")
        self.view.set_broadcast_state(active_name, target_names, document.broadcast_enabled)

    def set_broadcast_namespace(self, namespace, enabled):
        """Adds or removes a rig from broadcasting.

        Args:
            namespace (str): Rig namespace.
            enabled (bool): Included when True.
        """
        document = self.get_document()
        if enabled and namespace not in document.broadcast_namespaces:
            document.broadcast_namespaces.append(namespace)
        elif not enabled and namespace in document.broadcast_namespaces:
            document.broadcast_namespaces.remove(namespace)
        if enabled:
            self.set_broadcast_enabled(True)
        else:
            self.refresh_rig_selector()

    # ------------------------------------------------------------------ Refresh
    def refresh_document(self, frame=False):
        """Refreshes everything for the current document.

        Args:
            frame (bool, optional): Frames the canvas.
        """
        document = self.get_document()
        if document is not None:
            document.ensure_view()
            document.sync_layer_state()
            if not document.instances:
                self.refresh_instances(document)
        self.refresh_tabs()
        self.refresh_rig_selector()
        self.refresh_canvas(frame=frame)
        self.edit.refresh_edit_panels()

    def refresh_tabs(self):
        """Refreshes document and view tabs."""
        titles = [document.get_title() for document in self.model.documents]
        self.view.set_document_tabs(titles, self.model.current_index)
        for index, document in enumerate(self.model.documents):
            project = document.project
            lines = [f"Picker: {project.name}", f"File: {project.file_path or 'not saved'}"]
            if document.bindings:
                lines.append("Stored in scene: " + ", ".join(binding.node for binding in document.bindings))
            lines.append(
                f"Contains {len(project.views)} view(s), {len(project.components)} component(s), "
                f"{sum(len(component.elements) for component in project.components)} element(s)."
            )
            lines.append(constants.PICKER_TABS_TOOLTIP)
            self.view.document_tabs.setTabToolTip(index, "\n".join(lines))
        document = self.get_document()
        if document is not None:
            view_tooltips = []
            for view_data in document.project.views:
                view_components = [
                    component.name for component in document.project.components if component.view == view_data["id"]
                ]
                view_tooltips.append(
                    f"View: {view_data['name']} (in picker \"{document.project.name}\")\n"
                    f"Components: {', '.join(view_components) or 'none'}\n{constants.VIEW_TABS_TOOLTIP}"
                )
            self.view.set_view_tabs(document.project.views, document.view_id, tooltips=view_tooltips)
        self.refresh_title()

    def refresh_title(self):
        """Shows the current picker name in the window title when the preference is on."""
        document = self.get_document()
        show_name = bool(self.model.get_preference(constants.PREF_TITLE_SHOWS_PICKER))
        self.view.set_title(document.get_title() if document is not None and show_name else "")

    def refresh_rig_selector(self):
        """Refreshes the rig combo box."""
        document = self.get_document()
        if document is None:
            self.view.set_rig_items([], None)
            return
        items = []
        for instance in document.instances:
            is_linked = (
                document.broadcast_enabled
                and instance.namespace in document.broadcast_namespaces
                and instance.namespace != document.active_namespace
            )
            linked_suffix = constants.BROADCAST_LINKED_SUFFIX if is_linked else ""
            percentage = int(round(instance.match_ratio * 100))
            tooltip = f"{instance.get_display_name()}: {instance.found_count} of {instance.total_count} targets found"
            tooltip += f" ({percentage}%)."
            if instance.match_ratio >= constants.MATCH_FULL_RATIO:
                tooltip += "\nGreen dot: every target exists in this rig."
            elif instance.found_count:
                tooltip += "\nYellow dot: some targets are missing. Their buttons get a red hatch."
            else:
                tooltip += "\nGray dot: no target exists in this rig."
            if linked_suffix:
                tooltip += "\nLinked: receives the same clicks as the active rig."
            if instance.binding:
                tooltip += f"\nPicker stored on: {instance.binding.node}"
            items.append(
                {
                    "label": instance.get_display_name() + linked_suffix,
                    "namespace": instance.namespace,
                    "ratio": instance.match_ratio,
                    "tooltip": tooltip,
                }
            )
        self.view.set_rig_items(items, document.active_namespace)
        self.refresh_broadcast_state()

    def load_image(self, path, component=None):
        """Loads an element image (cached).

        Args:
            path (str): Image path template.
            component (PickerComponent, optional): Component owning the path (linked components resolve
                relative paths against their own folder).

        Returns:
            QPixmap or None: Image.
        """
        document = self.get_document()
        variables = self.model.build_variables(
            document, self.get_scene_context(), component=component, evaluate_queries=False
        )
        resolved_path = picker_variables.resolve_path(path, variables)
        if not resolved_path or not os.path.isfile(resolved_path):
            return None
        if resolved_path not in self.image_cache:
            pixmap = QtGui.QPixmap(resolved_path)
            self.image_cache[resolved_path] = pixmap if not pixmap.isNull() else None
        return self.image_cache[resolved_path]

    def refresh_canvas(self, frame=False):
        """Redraws the canvas for the current document and view.

        Args:
            frame (bool, optional): Frames all elements afterwards.
        """
        canvas = self.view.canvas
        document = self.get_document()
        self.display_elements = {}
        if document is None:
            canvas.set_elements([])
            return
        project = document.project
        entries = []
        for component, element in project.iter_effective_elements(view_id=document.view_id):
            key = make_element_key(component.id, element.id)
            self.display_elements[key] = (component, element)
            entries.append(
                {
                    "key": key,
                    "element": element,
                    "style": build_render_style(
                        project, element, lambda path, owner=component: self.load_image(path, owner)
                    ),
                    "editable": component.is_editable(),
                    "linked": component.is_linked(),
                    "visible": document.is_layer_visible(element.layer) and document.is_component_shown(component),
                }
            )
        # Background elements first and foreground last; the component order decides inside each group.
        entries.sort(key=lambda entry: entry["element"].get_draw_rank())
        view_data = project.get_view(document.view_id) or {}
        canvas.set_view_settings(
            background=view_data.get("background", core_constants.DEFAULT_VIEW_BACKGROUND),
            zoom_locked=bool(view_data.get("zoom_locked")),
        )
        canvas.set_mirror_axis(project.settings.get("mirror_axis", 0.0))
        canvas.set_safe_frame_size(project.settings.get("safe_frame") or core_constants.DEFAULT_SAFE_FRAME)
        canvas.edit_selection = list(document.edit_selection)
        canvas.set_elements(entries)
        canvas.set_edit_selection(document.edit_selection)
        self.refresh_hierarchy_lines()
        self.refresh_scene_state()
        self.on_search_changed(self.view.outliner.get_filter_text())
        self.refresh_placeholder()
        if frame:
            canvas.request_frame_all()

    def refresh_hierarchy_lines(self):
        """Updates parent lines (picker setting for everyone, or the edit-mode preference)."""
        lines = []
        document = self.get_document()
        picker_shows_lines = bool(document and document.project.settings.get("show_hierarchy_lines"))
        editor_shows_lines = self.model.edit_mode and self.model.get_preference(constants.PREF_SHOW_HIERARCHY)
        if picker_shows_lines or editor_shows_lines:
            for key, (component, element) in self.display_elements.items():
                if element.parent:
                    parent_key = make_element_key(component.id, element.parent)
                    if parent_key in self.display_elements:
                        lines.append((parent_key, key))
        self.view.canvas.set_hierarchy_lines(lines)

    def refresh_scene_state(self):
        """Refreshes highlights and missing target markers from the scene."""
        self.refresh_highlight()
        self.refresh_missing_targets()

    def refresh_highlight(self):
        """Highlights buttons whose targets are selected."""
        document = self.get_document()
        if (
            document is None
            or runtime.get_cmds() is None
            or not self.model.get_preference(constants.PREF_SELECTION_SYNC)
        ):
            self.view.canvas.set_highlighted(set())
            return
        from gt.core.control_picker import picker_scene

        selected_names = picker_scene.get_selected_names_by_namespace()
        self.view.canvas.set_highlighted(self.model.get_highlighted_keys(document, selected_names))

    def refresh_missing_targets(self):
        """Marks buttons with targets missing in the active rig."""
        document = self.get_document()
        canvas = self.view.canvas
        if document is None or runtime.get_cmds() is None or not document.instances:
            if document is not None:
                document.missing_targets = set()
            canvas.set_missing(set())
            return
        from gt.core.control_picker import picker_scene

        target_names = document.project.get_all_target_names()
        document.missing_targets = set(picker_scene.get_missing_target_names(target_names, document.active_namespace))
        if not self.model.get_preference(constants.PREF_SHOW_MISSING_TARGETS):
            canvas.set_missing(set())
            return
        missing_keys = {
            key
            for key, (_, element) in self.display_elements.items()
            if any(target in document.missing_targets for target in element.targets)
        }
        canvas.set_missing(missing_keys)

    def on_search_changed(self, text):
        """Dims canvas elements that do not match the outliner filter (Edit Mode only).

        Args:
            text (str): Filter text.
        """
        document = self.get_document()
        if document is None or not self.model.edit_mode:
            self.view.canvas.set_dimmed(None)
            return
        self.view.canvas.set_dimmed(self.model.get_filtered_keys(document, text))

    def refresh_placeholder(self):
        """Shows a hint on empty pickers explaining how to add elements."""
        if self.display_elements:
            self.view.canvas.set_placeholder_text("")
        elif self.model.edit_mode:
            self.view.canvas.set_placeholder_text(constants.EMPTY_PICKER_EDIT_HINT)
        else:
            self.view.canvas.set_placeholder_text(constants.EMPTY_PICKER_HINT)

    def frame_selection(self):
        """Frames the edit selection or highlighted buttons."""
        document = self.get_document()
        keys = list(document.edit_selection) if document and self.model.edit_mode else []
        if not keys:
            keys = [key for key, item in self.view.canvas.items_by_key.items() if item.highlighted]
        self.view.canvas.frame_selection(keys)

    # ------------------------------------------------------------------ Mode
    def set_edit_mode(self, enabled):
        """Switches between animator and edit mode.

        Args:
            enabled (bool): Edit mode state.
        """
        enabled = bool(enabled)
        self.model.edit_mode = enabled
        self.view.set_edit_mode(enabled)
        document = self.get_document()
        if document is not None and not enabled:
            document.edit_selection = []
            self.view.canvas.set_edit_selection([])
        self.refresh_tabs()
        self.refresh_hierarchy_lines()
        self.on_search_changed(self.view.outliner.get_filter_text())
        self.refresh_placeholder()
        self.edit.refresh_edit_panels()
        self.set_status("Edit Mode: changes are saved with File > Save." if enabled else "Animation mode.")

    # ------------------------------------------------------------------ Actions
    def get_ui_hooks(self):
        """Gets UI callbacks passed to action contexts.

        Returns:
            dict: Hooks.
        """
        return {
            "feedback": lambda message: self.set_status(str(message)),
            "layer_changed": lambda layer_id, visible: self.refresh_canvas(),
            "component_visibility_changed": self.refresh_canvas,
            "fk_ik_bake_options": self.open_bake_options,
        }

    def build_action_context(self, component=None, element=None):
        """Builds an action context for the current document.

        Args:
            component (PickerComponent, optional): Element component.
            element (PickerElement, optional): Effective (displayed) element.

        Returns:
            ActionContext: Context.
        """
        document = self.get_document()
        variables = self.model.build_variables(document, self.get_scene_context(), component=component)
        return picker_actions.ActionContext(
            project=document.project,
            component=component,
            element=element,
            namespaces=document.get_namespaces(),
            variables=variables,
            layer_state=document.layer_state,
            ui_hooks=self.get_ui_hooks(),
            component_state=document.component_state,
        )

    def run_actions(self, actions, component=None, element=None):
        """Runs actions and reports the result.

        Args:
            actions (list): PickerAction objects.
            component (PickerComponent, optional): Element component.
            element (PickerElement, optional): Displayed element.

        Returns:
            list: Results.
        """
        results = []
        for action in actions:
            context = self.build_action_context(component, element)
            results.append(picker_actions.run_action(action, context))
        failures = [result["message"] for result in results if result["status"] == picker_actions.STATUS_FAILED]
        if failures:
            self.set_status(" | ".join(failures) + " (see Script Editor)", StatusLine.ERROR)
        else:
            messages = [result["message"] for result in results if result.get("message")]
            if messages:
                self.set_status(" | ".join(messages))
        return results

    def test_run_action(self, action):
        """Runs an action from the editors using the first edit-selected element.

        Args:
            action (PickerAction): Action to test.

        Returns:
            dict: Result.
        """
        document = self.get_document()
        component, element = None, None
        if document and document.edit_selection:
            component, element = self.display_elements.get(document.edit_selection[0], (None, None))
        result = picker_actions.run_action(action, self.build_action_context(component, element))
        level = StatusLine.ERROR if result["status"] == picker_actions.STATUS_FAILED else StatusLine.SUCCESS
        self.set_status(result["message"] or f'"{action.get_label()}" ran.', level)
        return result

    def open_bake_options(self, switch_types, namespace, direction, bake_callback):
        """Opens the FK/IK bake options dialog (hook used by the FK/IK Bake action).

        Args:
            switch_types (list): Limb switch types.
            namespace (str): Rig namespace.
            direction (str): Switch direction.
            bake_callback (callable): Called with (namespace, start, end, direction, switch_types).
        """
        dialog = dialogs.BakeOptionsDialog(
            switch_types,
            namespace,
            direction,
            bake_callback,
            parent=self.view,
            namespace_provider=runtime.get_selection_namespace,
            range_provider=runtime.get_timeline_range,
            selected_range_provider=runtime.get_selected_time_range,
            switch_type_options=picker_actions.get_switch_type_options(),
        )
        self.open_dialogs = [existing for existing in self.open_dialogs if existing.isVisible()] + [dialog]
        dialog.show()

    # ------------------------------------------------------------------ Animator interactions
    @staticmethod
    def get_selection_mode(modifiers):
        """Maps modifiers to a selection mode.

        Args:
            modifiers (dict): Pressed modifiers.

        Returns:
            str: Selection mode.
        """
        if modifiers.get("ctrl") and modifiers.get("shift"):
            return core_constants.SELECT_TOGGLE
        if modifiers.get("ctrl"):
            return core_constants.SELECT_REMOVE
        if modifiers.get("shift"):
            return core_constants.SELECT_ADD
        return core_constants.SELECT_REPLACE

    def select_element_targets(self, keys, mode):
        """Selects the targets of displayed elements in every driven rig.

        Args:
            keys (list): Element keys.
            mode (str): Selection mode.
        """
        if runtime.get_cmds() is None:
            return
        from gt.core.control_picker import picker_scene

        document = self.get_document()
        target_names = []
        for key in keys:
            _, element = self.display_elements.get(key, (None, None))
            if element is None:
                continue
            for target in element.targets:
                if target not in target_names:
                    target_names.append(target)
        nodes, missing = picker_scene.resolve_targets(target_names, document.get_namespaces())
        picker_scene.select_nodes(nodes, mode=mode)
        if missing:
            self.set_status(
                f"Missing in the rig: {', '.join(missing[:6])}{'...' if len(missing) > 6 else ''}", StatusLine.WARNING
            )

    def on_element_clicked(self, key, modifiers):
        """Handles a click in animator mode.

        Args:
            key (str): Element key.
            modifiers (dict): Pressed modifiers.
        """
        if self.model.edit_mode:
            return
        component, element = self.display_elements.get(key, (None, None))
        if element is None:
            return
        actions = element.get_actions_for_trigger(core_constants.TRIGGER_CLICK, modifiers)
        if actions:
            self.run_actions(actions, component, element)
        elif element.targets:
            self.select_element_targets([key], self.get_selection_mode(modifiers))

    def on_element_double_clicked(self, key, modifiers):
        """Runs double-click actions, or selects the element hierarchy.

        Args:
            key (str): Element key.
            modifiers (dict): Pressed modifiers.
        """
        component, element = self.display_elements.get(key, (None, None))
        if element is None:
            return
        actions = element.get_actions_for_trigger(core_constants.TRIGGER_DOUBLE_CLICK, modifiers)
        if actions:
            self.run_actions(actions, component, element)
            return
        self.select_element_targets(self.get_hierarchy_keys(key), self.get_selection_mode(modifiers))

    def get_hierarchy_keys(self, key):
        """Gets an element key and the keys of its descendants.

        Args:
            key (str): Element key.

        Returns:
            list: Keys.
        """
        component, element = self.display_elements.get(key, (None, None))
        if element is None:
            return []
        keys = [key]
        for descendant in component.get_descendants(element.id):
            descendant_key = make_element_key(component.id, descendant.id)
            if descendant_key in self.display_elements:
                keys.append(descendant_key)
        return keys

    def on_area_selected(self, keys, modifiers):
        """Selects targets of elements inside a rubber band.

        Args:
            keys (list): Element keys.
            modifiers (dict): Pressed modifiers.
        """
        if keys:
            self.select_element_targets(keys, self.get_selection_mode(modifiers))
        elif not any(modifiers.values()):
            self.on_empty_clicked(modifiers)

    def on_empty_clicked(self, modifiers):
        """Clears the selection when clicking an empty area.

        Args:
            modifiers (dict): Pressed modifiers.
        """
        if any(modifiers.values()) or not self.model.get_preference(constants.PREF_CLEAR_ON_EMPTY_CLICK):
            return
        runtime.clear_selection()

    def on_mouse_left(self):
        """Gives focus back to Maya when configured."""
        if not self.model.edit_mode and self.model.get_preference(constants.PREF_FOCUS_MAYA_ON_LEAVE):
            runtime.focus_maya_viewport()

    def on_context_menu(self, key, global_position, scene_position):
        """Shows the right-click menu.

        Args:
            key (str or None): Element under the cursor.
            global_position (QPoint): Screen position.
            scene_position (list): Canvas position [x, y].
        """
        if self.model.edit_mode:
            self.edit.show_context_menu(key, global_position, scene_position)
            return
        menu = QtWidgets.QMenu(self.view)
        component, element = self.display_elements.get(key, (None, None)) if key else (None, None)
        if element is not None:
            self.add_element_menu_actions(menu, key, component, element)
        else:
            self.add_canvas_menu_actions(menu)
        if menu.isEmpty():
            return
        self.view.keep_menu(menu)
        widgets.exec_menu(menu, global_position)

    def add_element_menu_actions(self, menu, key, component, element):
        """Adds the right-click entries of a clicked element (only its own options).

        Args:
            menu (QMenu): Menu to fill.
            key (str): Element key.
            component (PickerComponent): Owner component.
            element (PickerElement): Clicked element.
        """
        for action in element.get_actions_for_trigger(core_constants.TRIGGER_MENU):
            menu_action = menu.addAction(get_action_icon(action.type), action.get_label())
            menu_action.triggered.connect(
                lambda checked=False, picked=action: self.run_actions([picked], component, element)
            )
        if element.targets and self.model.get_preference(constants.PREF_SHOW_SELECT_HIERARCHY):
            if not menu.isEmpty():
                menu.addSeparator()
            select_action = widgets.add_icon_action(menu, "picker_action_select", "Select Hierarchy")
            select_action.triggered.connect(
                lambda checked=False: self.select_element_targets(
                    self.get_hierarchy_keys(key), core_constants.SELECT_REPLACE
                )
            )

    def add_canvas_menu_actions(self, menu):
        """Adds the right-click entries of the empty canvas (picker actions, layers and framing).

        Args:
            menu (QMenu): Menu to fill.
        """
        document = self.get_document()
        for action in document.project.menu_actions if document else []:
            if action.enabled:
                menu_action = menu.addAction(get_action_icon(action.type), action.get_label())
                menu_action.triggered.connect(lambda checked=False, picked=action: self.run_actions([picked]))
        if document and document.project.layers:
            self.build_layers_menu(widgets.add_icon_menu(menu, "picker_layer", "Layers"))
        view_components = [
            component
            for component in (document.project.components if document else [])
            if component.view == document.view_id and component.enabled
        ]
        if len(view_components) > 1:
            self.build_components_menu(widgets.add_icon_menu(menu, "picker_component", "Show Components"))
        if not menu.isEmpty():
            menu.addSeparator()
        widgets.add_icon_action(menu, "picker_frame", "Frame All", callback=self.view.canvas.frame_all)

    def build_components_menu(self, menu):
        """Fills a menu with show/hide toggles for the components of the current view.

        Args:
            menu (QMenu): Menu.
        """
        menu.clear()
        menu.setToolTipsVisible(True)
        document = self.get_document()
        for component in document.project.components:
            if component.view != document.view_id or not component.enabled:
                continue
            component_action = menu.addAction(component.name)
            component_action.setCheckable(True)
            component_action.setChecked(document.is_component_shown(component))
            component_action.setToolTip("Shows or hides this group of buttons until the picker is reopened.")
            component_action.toggled.connect(
                lambda checked, component_id=component.id: self.set_component_shown(component_id, checked)
            )

    def set_component_shown(self, component_id, shown):
        """Shows or hides a component for the current session.

        Args:
            component_id (str): Component id.
            shown (bool): Visibility.
        """
        document = self.get_document()
        document.set_component_shown(component_id, shown)
        self.refresh_canvas()

    def build_layers_menu(self, menu):
        """Fills a menu with layer visibility toggles.

        Args:
            menu (QMenu): Menu.
        """
        menu.clear()
        document = self.get_document()
        layers = document.project.layers if document else []
        for layer in layers:
            layer_action = menu.addAction(layer["name"])  # No icon, so the check box shows the state.
            layer_action.setCheckable(True)
            layer_action.setChecked(document.is_layer_visible(layer["id"]))
            layer_action.toggled.connect(
                lambda checked, layer_id=layer["id"]: self.set_layer_visible(layer_id, checked)
            )
        if not layers:
            menu.addAction("No layers (add them in Edit Mode > Picker tab)").setEnabled(False)

    def set_layer_visible(self, layer_id, visible):
        """Shows or hides a layer for the current session.

        Args:
            layer_id (str): Layer id.
            visible (bool): Visibility.
        """
        document = self.get_document()
        document.layer_state[layer_id] = bool(visible)
        self.refresh_canvas()

    # ------------------------------------------------------------------ Maya events
    def on_maya_selection_changed(self):
        """Updates highlights and follows the selection."""
        if self.is_closing:
            return
        try:
            if self.model.get_preference(constants.PREF_FOLLOW_SELECTION):
                self.follow_selection()
            self.refresh_highlight()
        except RuntimeError:
            return

    def follow_selection(self):
        """Switches the active rig (or picker) to the namespace of the selection."""
        namespace = runtime.get_selection_namespace()
        document = self.get_document()
        if namespace is None or document is None or namespace == document.active_namespace:
            return
        scan_key = (document.project.id, namespace)
        if scan_key not in self.scanned_namespaces and not any(
            instance.namespace == namespace for instance in document.instances
        ):
            # A rig referenced after the picker was opened: scan once per namespace until the scene changes.
            self.scanned_namespaces.add(scan_key)
            self.refresh_instances(document)
        if any(instance.namespace == namespace for instance in document.instances):
            document.active_namespace = namespace
            self.refresh_rig_selector()
            self.refresh_missing_targets()
            return
        for index, other_document in enumerate(self.model.documents):
            if any(instance.namespace == namespace for instance in other_document.instances):
                other_document.active_namespace = namespace
                self.model.set_current_index(index)
                self.refresh_document(frame=True)
                return

    def on_scene_changed(self):
        """Reloads scene pickers after a scene is opened or created."""
        if self.is_closing:
            return
        self.scanned_namespaces = set()
        try:
            kept_documents = [
                document
                for document in self.model.documents
                if document.source != constants.SOURCE_SCENE or document.is_dirty()
            ]
            self.model.documents = kept_documents
            self.model.set_current_index(0)
            self.image_cache = {}
            if self.model.get_preference(constants.PREF_AUTO_LOAD_SCENE):
                self.load_scene_pickers(quiet=True)
            for document in self.model.documents:
                document.bindings = []
                document.instances = []
                self.refresh_instances(document)
            if not self.model.documents:
                self.model.add_document(self.model.create_document())
            self.refresh_document(frame=True)
        except RuntimeError:
            return

    def on_scene_contents_changed(self):
        """Adds pickers of new rigs and drops untouched scene pickers whose rigs are gone.

        The canvas is framed when the shown picker changes or receives new data (a new rig was opened,
        referenced or imported).
        """
        self.is_scene_rescan_pending = False
        if self.is_closing:
            return
        self.scanned_namespaces = set()
        try:
            previous_document = self.get_document()
            changed_documents = []
            if self.model.get_preference(constants.PREF_AUTO_LOAD_SCENE):
                changed_documents = self.load_scene_pickers(quiet=True)
            else:
                for document in self.model.documents:
                    self.refresh_instances(document)
            current_document = self.get_document()
            kept_documents = [
                document
                for document in self.model.documents
                if document.source != constants.SOURCE_SCENE or document.is_dirty() or document.bindings
            ]
            if len(kept_documents) != len(self.model.documents):
                self.model.documents = kept_documents
                if current_document in kept_documents:
                    self.model.set_current_index(kept_documents.index(current_document))
                else:
                    self.model.set_current_index(0)
            if not self.model.documents:
                self.model.add_document(self.model.create_document())
            shown_document = self.get_document()
            frame = shown_document is not previous_document or shown_document in changed_documents
            self.refresh_document(frame=frame)
        except RuntimeError:
            return

    # ------------------------------------------------------------------ Preferences and help
    def collapse_path(self, file_path):
        """Collapses a browsed path into variables when possible.

        Args:
            file_path (str): Absolute path.

        Returns:
            str: Path with tokens, or the original path.
        """
        document = self.get_document()
        if document is None:
            return file_path
        variables = self.model.build_variables(document, self.get_scene_context(), evaluate_queries=False)
        custom_tokens = picker_variables.get_custom_folder_tokens(
            document.project.settings.get("variables") or {}, variables
        )
        return picker_variables.collapse_path(file_path, variables, custom_tokens=custom_tokens)

    def open_preferences(self):
        """Opens the preferences dialog."""
        dialog = dialogs.PreferencesDialog(
            self.model.get_preferences(), parent=self.view
        )
        if not widgets.is_accepted(widgets.exec_dialog(dialog)):
            return
        if dialog.reset_requested:
            self.model.reset_preferences()
            self.set_status("Preferences reset to defaults.")
        else:
            self.model.set_preferences(dialog.get_preferences())
            self.set_status("Preferences saved.", StatusLine.SUCCESS)
        self.apply_display_preferences()
        self.refresh_canvas()
        self.refresh_title()

    def build_variables_dialog(self, definitions, title, description):
        """Creates a variables dialog with built-in values and a query runner.

        Args:
            definitions (dict): Definitions to edit.
            title (str): Window title.
            description (str): Text above the table.

        Returns:
            CustomVariablesDialog: Dialog.
        """
        from gt.core import env_vars as core_env_vars
        from gt.ui.custom_variables_dialog import CustomVariablesDialog

        document = self.get_document()
        builtin_variables = (
            self.model.build_variables(document, self.get_scene_context(), evaluate_queries=False) if document else {}
        )

        def evaluate_variable(name, all_definitions):
            """Resolves one variable using the rows above it.

            Args:
                name (str): Variable name.
                all_definitions (dict): Every row.

            Returns:
                object: Value.
            """
            resolved = core_env_vars.resolve_custom_variables(
                all_definitions,
                base_variables=builtin_variables,
                raise_errors=True,
                extra_namespace={"project": document.project if document else None},
            )
            return resolved.get(name, "")

        return CustomVariablesDialog(
            definitions=definitions,
            parent=self.view,
            title=title,
            description=description,
            evaluate_callback=evaluate_variable,
            builtin_variables=builtin_variables,
            builtin_descriptions=picker_variables.get_variable_descriptions(),
        )

    def show_variables(self):
        """Shows the variables of the current picker in a filterable table, with the places that use them."""
        from gt.ui.env_vars_dialog import EnvironmentVariablesDialog

        if self.variables_dialog is None:
            self.variables_dialog = EnvironmentVariablesDialog(
                refresh_callback=self.get_current_variables,
                parent=self.view,
                title=f"{constants.TOOL_NAME} Environment Variables",
                descriptions=picker_variables.get_variable_descriptions(include_braces=False),
                custom_description="Custom variable (picker, component or user preferences).",
                references_callback=self.get_variable_references,
                references_tooltip=VARIABLE_REFERENCES_TOOLTIP,
                reference_activated_callback=self.select_variable_reference,
                reference_kind_labels=VARIABLE_REFERENCE_KIND_LABELS,
            )
            self.open_dialogs.append(self.variables_dialog)
        self.variables_dialog.refresh()
        self.variables_dialog.show()
        self.variables_dialog.raise_()
        self.variables_dialog.activateWindow()

    def get_current_variables(self):
        """Gets the variables of the current picker.

        Returns:
            dict: "{token}" -> value.
        """
        document = self.get_document()
        if document is None:
            return {}
        variables = self.model.build_variables(document, self.get_scene_context())
        return {f"{{{key}}}": value for key, value in variables.items()}

    def get_variable_references(self):
        """Finds where the current picker uses each variable.

        Returns:
            dict: Unbraced token -> list of references.
        """
        document = self.get_document()
        if document is None:
            return {}
        return picker_variables.find_project_references(document.project)

    def select_variable_reference(self, reference):
        """Shows the component or element that uses a variable (double-click in the variables window).

        Args:
            reference (dict): Reference from ``picker_variables.find_project_references``.
        """
        if reference.get("source_kind") == "element" and reference.get("component_id"):
            self.edit.select_issue_element(make_element_key(reference["component_id"], reference["element_id"]))
            return
        if reference.get("source_kind") == "component":
            if not self.model.edit_mode:
                self.set_edit_mode(True)
            self.view.outliner.set_selection(reference.get("source_id", ""), [])
            self.edit.on_outliner_selection_changed(reference.get("source_id", ""), [])
            return
        if not self.model.edit_mode:
            self.set_edit_mode(True)
        self.view.show_inspector_tab(self.view.INSPECTOR_TAB_PROJECT_INDEX)

    def show_help(self):
        """Shows quick help."""
        QtWidgets.QMessageBox.information(self.view, f"{constants.TOOL_NAME} Help", HELP_TEXT)

    # ------------------------------------------------------------------ Close
    def on_close(self):
        """Asks about unsaved pickers and removes scene jobs.

        Returns:
            bool: False to cancel closing.
        """
        for index, document in enumerate(list(self.model.documents)):
            if document.is_dirty():
                self.model.set_current_index(index)
                if not self.confirm_close_document(document):
                    return False
        self.is_closing = True
        runtime.kill_scene_jobs(self.scene_job_ids)
        self.scene_job_ids = []
        runtime.remove_reference_callbacks(self.reference_callback_ids)
        self.reference_callback_ids = []
        for dialog in self.open_dialogs:
            try:
                dialog.close()
            except RuntimeError:
                continue
        self.model.save_preferences()
        return True
