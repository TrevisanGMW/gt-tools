"""
Control Picker Edit Controller

Edit Mode operations: inspector, outliner and panel changes, element creation, layout tools, clipboard,
components, views, shapes from Maya curves, search and replace, validation and undo.
Every change goes through ``apply_edit`` so it is recorded in the picker undo stack.
"""

import logging
import os

from gt.core.control_picker import picker_actions
from gt.core.control_picker import picker_constants as core_constants
from gt.core.control_picker import picker_geometry
from gt.core.control_picker import picker_serialization
from gt.core.control_picker import picker_shapes
from gt.core.control_picker import picker_variables
from gt.core.control_picker.picker_component import PickerComponent
from gt.core.control_picker.picker_element import PickerElement
from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker import control_picker_dialogs as dialogs
from gt.tools.control_picker import control_picker_edit_ops as edit_ops
from gt.tools.control_picker import control_picker_inspector as inspector
from gt.tools.control_picker import control_picker_outliner as outliner
from gt.tools.control_picker import control_picker_project_panels as panels
from gt.tools.control_picker import control_picker_runtime as runtime
from gt.tools.control_picker import control_picker_templates as templates
from gt.tools.control_picker import control_picker_view as view_module
from gt.tools.control_picker import control_picker_widgets as widgets
from gt.tools.control_picker.control_picker_model import make_element_key, split_element_key
import gt.ui.file_dialog as ui_file_dialog
import gt.ui.qt_import as ui_qt
from gt.ui.color_swatch_button import hex_to_qcolor
from gt.ui.qt_utils import StatusLine

logger = logging.getLogger(__name__)

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets

CURVE_SCENE_SCALE = 0.1


class ControlPickerEditController:
    """Edit Mode logic of the Control Picker."""

    def __init__(self, main_controller):
        """Initializes the edit controller.

        Args:
            main_controller (ControlPickerController): Main controller (view, model and refresh helpers).
        """
        self.main = main_controller
        self.model = main_controller.model
        self.view = main_controller.view
        self.edited_curve = None
        self.validation_dialog = None
        self.shortcuts = []

    # ------------------------------------------------------------------ Setup
    def connect_view(self):
        """Connects edit widgets and menu actions."""
        view = self.view
        canvas = view.canvas
        canvas.edit_selection_changed.connect(self.on_canvas_selection_changed)
        canvas.elements_moved.connect(self.on_elements_moved)
        canvas.elements_resized.connect(self.on_elements_resized)
        element_inspector = view.element_inspector
        element_inspector.value_changed.connect(self.on_element_value_changed)
        element_inspector.targets_changed.connect(lambda targets: self.on_element_value_changed("targets", targets))
        element_inspector.actions_changed.connect(lambda actions: self.on_element_value_changed("actions", actions))
        element_inspector.request_triggered.connect(self.on_inspector_request)
        view.component_panel.value_changed.connect(self.on_component_value_changed)
        view.component_panel.request_triggered.connect(self.on_component_panel_request)
        view.project_panel.value_changed.connect(self.on_project_value_changed)
        view.project_panel.request_triggered.connect(self.on_project_panel_request)
        view.outliner.selection_changed.connect(self.on_outliner_selection_changed)
        view.outliner.element_renamed.connect(lambda key, name: self.apply_to_keys([key], "name", name, "Rename"))
        view.outliner.request_triggered.connect(self.on_outliner_request)
        view.outliner.element_request_triggered.connect(self.on_outliner_element_request)
        menu_handlers = {
            "undo": self.undo,
            "redo": self.redo,
            "copy": self.copy_elements,
            "paste": lambda: self.paste_elements(),
            "duplicate": self.duplicate_elements,
            "delete": self.delete_elements,
            "select_all": self.select_all,
            "copy_style": self.copy_style,
            "paste_style": self.paste_style,
            "search_replace": self.search_replace,
            "validate": self.validate,
            "add_view": self.add_view,
            "rename_view": self.rename_view,
            "remove_view": self.remove_view,
            "link_component": lambda: self.on_outliner_request(outliner.REQUEST_LINK_COMPONENT, ""),
            "import_component": lambda: self.on_outliner_request(outliner.REQUEST_IMPORT_COMPONENT, ""),
            "new_component": lambda: self.on_outliner_request(outliner.REQUEST_NEW_COMPONENT, ""),
            "picker_variables": lambda: self.on_project_panel_request(panels.REQUEST_EDIT_VARIABLES),
        }
        for key, handler in menu_handlers.items():
            view.menu_actions[key].triggered.connect(lambda checked=False, function=handler: function())
        button_handlers = {
            "add_button": lambda: self.add_element(core_constants.KIND_BUTTON),
            "add_label": lambda: self.add_element(core_constants.KIND_LABEL),
            "add_image": lambda: self.add_element(core_constants.KIND_IMAGE),
            "add_multiple": lambda: self.add_buttons_for_selection(),
            "from_selection": self.add_from_selection,
            "from_curve": self.add_from_curve,
            "shape_library": lambda: self.on_inspector_request(inspector.REQUEST_SHAPE_BROWSE),
            "mirror": self.mirror_elements,
            "bring_front": lambda: self.change_z_order(True),
            "send_back": lambda: self.change_z_order(False),
            "undo": self.undo,
            "redo": self.redo,
            "search_replace": self.search_replace,
            "validate": self.validate,
        }
        for mode in ("left", "hcenter", "right", "top", "vcenter", "bottom"):
            button_handlers[f"align_{mode}"] = lambda align_mode=mode: self.align_elements(align_mode)
        button_handlers["distribute_h"] = lambda: self.distribute_elements(True)
        button_handlers["distribute_v"] = lambda: self.distribute_elements(False)
        for key, handler in button_handlers.items():
            if key in view.edit_buttons:
                view.edit_buttons[key].clicked.connect(lambda checked=False, function=handler: function())
            else:
                view.edit_actions[key].triggered.connect(lambda checked=False, function=handler: function())
        view.snap_button.toggled.connect(self.set_snap_enabled)
        view.crosshair_button.toggled.connect(self.set_crosshair_enabled)
        view.safe_frame_button.toggled.connect(self.set_safe_frame_enabled)
        view.mode_group.set_expanded(bool(self.model.get_preference(constants.PREF_MODE_TOGGLES_EXPANDED)), emit=False)
        view.mode_group.expanded_changed.connect(
            lambda expanded: self.model.set_preference(constants.PREF_MODE_TOGGLES_EXPANDED, bool(expanded))
        )
        view.breadcrumb_bar.part_clicked.connect(self.on_breadcrumb_clicked)
        self.create_nudge_shortcuts()

    def create_nudge_shortcuts(self):
        """Creates arrow key shortcuts that nudge the edit selection."""
        key_by_direction = {
            "Left": (-1, 0),
            "Right": (1, 0),
            "Up": (0, -1),
            "Down": (0, 1),
        }
        for key_name, (direction_x, direction_y) in key_by_direction.items():
            for prefix, step in (("", constants.NUDGE_STEP), ("Shift+", constants.NUDGE_STEP_LARGE)):
                shortcut = (
                    QtWidgets.QShortcut(QtGui.QKeySequence(f"{prefix}{key_name}"), self.view.canvas)
                    if hasattr(QtWidgets, "QShortcut")
                    else QtGui.QShortcut(QtGui.QKeySequence(f"{prefix}{key_name}"), self.view.canvas)
                )
                shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetShortcut)
                shortcut.activated.connect(
                    lambda offset_x=direction_x * step, offset_y=direction_y * step: self.nudge(offset_x, offset_y)
                )
                self.shortcuts.append(shortcut)

    def set_snap_enabled(self, enabled):
        """Turns snapping on or off.

        Args:
            enabled (bool): State.
        """
        self.model.set_preference(constants.PREF_SNAP_ENABLED, bool(enabled))
        self.view.canvas.set_display_options(snap_enabled=enabled)
        self.view.set_snap_state(enabled)
        self.set_status("Snap to grid on." if enabled else "Snap to grid off.")

    def set_crosshair_enabled(self, enabled):
        """Shows or hides the coordinates crosshair.

        Args:
            enabled (bool): State.
        """
        self.view.canvas.set_crosshair_enabled(enabled)
        self.view.set_crosshair_state(enabled)
        if enabled:
            self.set_status("Coordinates on. Right-click the canvas for mirror axis and center options.")
        else:
            self.set_status("Coordinates off.")

    def set_safe_frame_enabled(self, enabled):
        """Shows or hides the safe frame guide.

        Args:
            enabled (bool): State.
        """
        self.view.canvas.set_safe_frame_enabled(enabled)
        self.view.set_safe_frame_state(enabled)
        if enabled:
            width, height = self.view.canvas.safe_frame_size
            self.set_status(
                f"Safe Frame on ({width:g} x {height:g}). Right-click the canvas to size it; Picker tab > Guides too."
            )
        else:
            self.set_status("Safe Frame off.")

    def add_safe_frame_actions(self, menu, position):
        """Adds the safe frame entries of the canvas right-click menu (while the Safe Frame mode is on).

        Args:
            menu (QMenu): Menu.
            position (list): Clicked canvas position [x, y].
        """
        width, height = self.view.canvas.safe_frame_size
        safe_frame_color = constants.SAFE_FRAME_COLOR
        widgets.add_mode_row(
            menu,
            f"Safe Frame  {width:g} x {height:g}",
            safe_frame_color,
            icon_name="picker_safe_frame",
            tooltip=constants.MODE_MENU_TOOLTIP,
            is_header=True,
        )
        entries = [
            (
                "picker_safe_frame",
                "Set Size...",
                self.ask_safe_frame_size,
                "Types the width and height (the frame stays centered on 0, 0).",
            ),
            (
                "picker_safe_frame",
                "Put Corner Here",
                lambda: self.set_safe_frame_size(abs(position[0]) * 2.0, abs(position[1]) * 2.0),
                "Resizes the frame so one of its corners is the clicked point.",
            ),
            (
                "picker_frame",
                "Fit to All Elements",
                lambda: self.fit_safe_frame(selected_only=False),
                "Smallest centered frame that contains every element of this view.",
            ),
            (
                "picker_frame",
                "Fit to Selection",
                lambda: self.fit_safe_frame(selected_only=True),
                "Smallest centered frame that contains the selected elements.",
            ),
            (
                "ui_reset",
                "Reset Size",
                lambda: self.set_safe_frame_size(
                    core_constants.DEFAULT_SAFE_FRAME["width"], core_constants.DEFAULT_SAFE_FRAME["height"]
                ),
                f"{core_constants.DEFAULT_SAFE_FRAME['width']:g} x {core_constants.DEFAULT_SAFE_FRAME['height']:g}.",
            ),
        ]
        for icon_name, label, handler, tooltip in entries:
            widgets.add_mode_row(menu, label, safe_frame_color, icon_name=icon_name, callback=handler, tooltip=tooltip)
        menu.addSeparator()

    def set_safe_frame_size(self, width, height):
        """Stores a new safe frame size in the picker (undoable).

        Args:
            width (float): Width.
            height (float): Height.
        """
        minimum = core_constants.MINIMUM_SAFE_FRAME_SIZE
        size = {"width": round(max(minimum, float(width)), 2), "height": round(max(minimum, float(height)), 2)}
        self.on_project_value_changed("settings.safe_frame", size)
        self.set_status(f"Safe Frame: {size['width']:g} x {size['height']:g}.")

    def ask_safe_frame_size(self):
        """Asks for the safe frame width and height."""
        width, height = self.view.canvas.safe_frame_size
        dialog = dialogs.SizeDialog("Safe Frame Size", width, height, parent=self.view)
        if widgets.is_accepted(widgets.exec_dialog(dialog)):
            self.set_safe_frame_size(*dialog.get_size())

    def fit_safe_frame(self, selected_only):
        """Fits the centered safe frame around elements.

        Args:
            selected_only (bool): Uses the edit selection instead of every element.
        """
        document = self.get_document()
        keys = list(document.edit_selection) if selected_only else None
        if selected_only and not keys:
            self.set_status("Select elements first.", StatusLine.WARNING)
            return
        rect = self.view.canvas.get_items_rect(keys)
        if rect is None:
            self.set_status("Nothing to fit.", StatusLine.WARNING)
            return
        half_width = max(abs(rect.left()), abs(rect.right()))
        half_height = max(abs(rect.top()), abs(rect.bottom()))
        self.set_safe_frame_size(half_width * 2.0, half_height * 2.0)

    # ------------------------------------------------------------------ Helpers
    def get_document(self):
        """Gets the current document.

        Returns:
            PickerDocument or None: Document.
        """
        return self.model.get_current_document()

    def set_status(self, text, status=StatusLine.INFO):
        """Shows a status message.

        Args:
            text (str): Message.
            status (str, optional): StatusLine value.
        """
        self.main.set_status(text, status)

    def apply_edit(self, label, function, component_ids=None, project_level=False, merge_key="", refresh=True):
        """Runs a change under undo and refreshes the UI.

        Args:
            label (str): Undo label.
            function (callable): Change. May return a list of new component ids.
            component_ids (list, optional): Components that change.
            project_level (bool, optional): Project-level data changes.
            merge_key (str, optional): Merges continuous edits.
            refresh (bool, optional): Refreshes the canvas and panels.

        Returns:
            bool: True when something changed.
        """
        document = self.get_document()
        if document is None:
            return False
        document.begin_edit(label, component_ids, project_level, merge_key)
        try:
            new_component_ids = function()
        except Exception as error:
            document.undo.cancel()
            logger.exception(f"Control picker edit failed: {label}")
            self.set_status(f"{label} failed: {error}", StatusLine.ERROR)
            return False
        changed = document.end_edit(
            extra_component_ids=new_component_ids if isinstance(new_component_ids, list) else None
        )
        if changed and refresh:
            self.refresh_after_edit()
        return changed

    def refresh_after_edit(self):
        """Refreshes the canvas, tabs and panels after a change."""
        self.main.image_cache = {}
        self.main.refresh_tabs()
        self.main.refresh_canvas()
        self.refresh_edit_panels()

    def get_selected_items(self, editable_only=True):
        """Gets edit-selected stored elements.

        Args:
            editable_only (bool, optional): Skips linked components.

        Returns:
            list: Tuples (PickerComponent, PickerElement).
        """
        document = self.get_document()
        if document is None:
            return []
        if editable_only:
            return document.get_editable_selected_elements()
        return document.get_selected_elements()

    def get_target_component(self, create=True):
        """Gets the local component that receives new elements, creating one when needed.

        Args:
            create (bool, optional): Creates a local component on the current view when none exists.

        Returns:
            PickerComponent or None: Component.
        """
        document = self.get_document()
        component = document.get_target_component()
        if component is None and create:
            component = PickerComponent(name=document.project.get_unique_component_name(constants.UNTITLED_NAME))
            component.view = document.view_id
            document.project.add_component(component)
        return component

    def set_edit_selection(self, keys):
        """Sets the edit selection everywhere.

        Args:
            keys (list): Element keys.
        """
        document = self.get_document()
        document.edit_selection = list(keys)
        if keys:
            document.selected_component_id = split_element_key(keys[0])[0]
        self.view.canvas.set_edit_selection(keys)
        self.refresh_edit_panels()

    def get_view_center(self):
        """Gets the canvas position at the center of the view (snapped).

        Returns:
            list: [x, y].
        """
        center_x, center_y = self.view.canvas.get_view_center()
        step = (
            self.model.get_preference(constants.PREF_SNAP_STEP)
            if self.model.get_preference(constants.PREF_SNAP_ENABLED)
            else 0
        )
        return [picker_geometry.snap_value(center_x, step), picker_geometry.snap_value(center_y, step)]

    def get_authoring_plane(self):
        """Gets the curve authoring plane preference.

        Returns:
            str: Plane.
        """
        return self.model.get_preference(constants.PREF_AUTHORING_PLANE) or core_constants.DEFAULT_AUTHORING_PLANE

    # ------------------------------------------------------------------ Refresh
    def refresh_edit_panels(self):
        """Refreshes the outliner, inspector panels and undo actions."""
        document = self.get_document()
        if document is None:
            return
        if not self.model.edit_mode:
            self.update_undo_actions()
            return
        self.view.outliner.set_project(
            document.project, document.view_id, document.selected_component_id, document.edit_selection
        )
        self.refresh_inspector()
        self.refresh_component_panel()
        self.refresh_project_panel()
        self.update_undo_actions()

    def refresh_inspector(self):
        """Shows the edit-selected elements in the inspector."""
        document = self.get_document()
        element_inspector = self.view.element_inspector
        selected_items = self.get_selected_items(editable_only=False)
        element_inspector.set_palette(document.project.palette)
        if not selected_items:
            element_inspector.set_elements([])
            return
        component, element = selected_items[0]
        excluded_ids = {item_element.id for _, item_element in selected_items}
        element_inspector.set_choices(document.project.layers, edit_ops.get_parent_options(component, excluded_ids))
        read_only = any(not item_component.is_editable() for item_component, _ in selected_items)
        fill_color = hex_to_qcolor(document.project.resolve_color(element.style.get("fill")))
        shape_pixmap = None
        if element.shape.get("type") == core_constants.SHAPE_PATH and element.shape.get("subpaths"):
            shape_pixmap = widgets.draw_shape_pixmap(
                element.shape["subpaths"],
                fill_color=fill_color,
                width=element.geometry.get("width", 1.0),
                height=element.geometry.get("height", 1.0),
            )
        element_inspector.set_elements(
            [item_element for _, item_element in selected_items],
            read_only=read_only,
            missing_targets=document.missing_targets,
            shape_pixmap=shape_pixmap,
        )

    def refresh_component_panel(self):
        """Shows the selected component."""
        document = self.get_document()
        component = document.project.find_component(document.selected_component_id)
        if component is None:
            component = document.get_target_component()
            document.selected_component_id = component.id if component else ""
        path_status = None
        if component is not None and component.is_linked():
            variables = self.model.build_variables(document, self.main.get_scene_context(), evaluate_queries=False)
            path_status = picker_variables.get_path_status(component.path, variables)
            self.view.component_panel.set_variable_tokens(self.get_path_tokens(document, variables))
        self.view.component_panel.set_component(component, document.project.views, path_status=path_status)
        self.refresh_breadcrumb()

    def get_path_tokens(self, document, variables):
        """Lists the tokens offered by the "insert variable" menu of path fields.

        Args:
            document (PickerDocument): Document.
            variables (dict): Resolved variables.

        Returns:
            list: Tuples (token, description).
        """
        tokens = []
        for name in document.project.settings.get("variables") or {}:
            value = variables.get(name.replace("_", "-").lower(), "")
            tokens.append((f"{{{name}}}", f"Picker Variable = {value}"))
        descriptions = picker_variables.get_variable_descriptions(include_braces=False)
        for token in core_constants.COLLAPSE_TOKEN_ORDER:
            tokens.append((f"{{{token}}}", f"{descriptions.get(token, '')} = {variables.get(token, '')}"))
        tokens.append(("{ENVIRONMENT_VARIABLE}", "Any environment variable, e.g. {RIG_COMPONENTS} (edit the name)."))
        return tokens

    def refresh_breadcrumb(self):
        """Shows Picker > View > Component > Element for the current selection."""
        document = self.get_document()
        if document is None:
            self.view.breadcrumb_bar.set_parts([])
            return
        project = document.project
        view_data = project.get_view(document.view_id) or {}
        parts = [
            {
                "level": "picker",
                "kind": "Picker",
                "name": project.name,
                "icon": "tool_control_picker",
                "tooltip": "Top tab. Click for picker settings (views, palette, variables, guides).",
            },
            {
                "level": "view",
                "kind": "View",
                "name": view_data.get("name", ""),
                "icon": "picker_frame",
                "tooltip": "Tab above the canvas. Click to rename or manage views (Picker tab > Views).",
            },
        ]
        component = project.find_component(document.selected_component_id)
        if component is not None:
            parts.append(
                {
                    "level": "component",
                    "kind": "Component",
                    "name": component.name,
                    "icon": outliner.get_component_icon_name(component),
                    "tooltip": "Bold outliner row. Click for component settings (source, mirror, visibility).",
                }
            )
        selected_items = self.get_selected_items(editable_only=False)
        if selected_items:
            element_name = selected_items[0][1].get_label()
            if len(selected_items) > 1:
                element_name += f" (+{len(selected_items) - 1})"
            parts.append(
                {
                    "level": "element",
                    "kind": "Element",
                    "name": element_name,
                    "icon": outliner.KIND_ICONS.get(selected_items[0][1].kind, "picker_add_button"),
                    "tooltip": "Button, label or image. Click to frame it and show its settings.",
                }
            )
        self.view.breadcrumb_bar.set_parts(parts)

    def on_breadcrumb_clicked(self, level):
        """Opens the settings of a breadcrumb level.

        Args:
            level (str): "picker", "view", "component" or "element".
        """
        if level in ("picker", "view"):
            self.view.show_inspector_tab(view_module.INSPECTOR_TAB_PROJECT)
        elif level == "component":
            self.view.show_inspector_tab(view_module.INSPECTOR_TAB_COMPONENT)
        elif level == "element":
            self.view.show_inspector_tab(view_module.INSPECTOR_TAB_ELEMENT)
            self.view.canvas.frame_selection(list(self.get_document().edit_selection))

    def refresh_project_panel(self):
        """Shows project settings."""
        document = self.get_document()
        self.view.project_panel.set_project(document.project if document else None)

    def update_undo_actions(self):
        """Updates undo/redo tooltips and enabled states."""
        document = self.get_document()
        if document is None:
            return
        undo_label = document.undo.get_undo_label()
        redo_label = document.undo.get_redo_label()
        for key, label, enabled in (
            ("undo", undo_label, document.undo.can_undo()),
            ("redo", redo_label, document.undo.can_redo()),
        ):
            text = f"{key.capitalize()} {label}" if label else key.capitalize()
            self.view.menu_actions[key].setText(text)
            self.view.menu_actions[key].setEnabled(enabled and self.model.edit_mode)
            self.view.edit_buttons[key].setEnabled(enabled)
            self.view.edit_buttons[key].setToolTip(text)

    # ------------------------------------------------------------------ Selection
    def on_canvas_selection_changed(self, keys):
        """Syncs the canvas edit selection.

        Args:
            keys (list): Selected element keys.
        """
        document = self.get_document()
        if document is None:
            return
        document.edit_selection = list(keys)
        if keys:
            document.selected_component_id = split_element_key(keys[0])[0]
            self.view.show_inspector_tab(view_module.INSPECTOR_TAB_ELEMENT)
        self.view.outliner.set_selection(document.selected_component_id, keys)
        self.refresh_inspector()
        self.refresh_component_panel()

    def on_outliner_selection_changed(self, component_id, keys):
        """Syncs the outliner selection.

        Args:
            component_id (str): Selected component.
            keys (list): Selected element keys.
        """
        document = self.get_document()
        document.selected_component_id = component_id
        document.edit_selection = list(keys)
        self.view.canvas.set_edit_selection(keys)
        self.view.show_inspector_tab(view_module.INSPECTOR_TAB_ELEMENT if keys else view_module.INSPECTOR_TAB_COMPONENT)
        self.refresh_inspector()
        self.refresh_component_panel()

    def select_all(self):
        """Selects every element of the current view, except locked ones."""
        self.set_edit_selection(
            [key for key, (component, element) in self.main.display_elements.items() if not element.locked]
        )

    # ------------------------------------------------------------------ Element values
    def on_element_value_changed(self, key_path, value):
        """Applies an inspector change to every editable selected element.

        Args:
            key_path (str): Element key path.
            value (object): New value.
        """
        document = self.get_document()
        self.apply_to_keys(
            document.edit_selection, key_path, value, f"Change {key_path.split('.')[-1].replace('_', ' ')}"
        )

    def apply_to_keys(self, keys, key_path, value, label):
        """Applies one value to elements by key.

        Args:
            keys (list): Element keys.
            key_path (str): Element key path.
            value (object): New value.
            label (str): Undo label.
        """
        document = self.get_document()
        items = []
        for key in keys:
            component_id, element_id = split_element_key(key)
            component = document.project.find_component(component_id)
            element = component.find_element(element_id) if component and component.is_editable() else None
            if element is not None:
                items.append((component, element))
        if not items:
            self.set_status("Linked elements are read-only. Use Make Local to edit them.", StatusLine.WARNING)
            return
        if key_path == "parent" and value:
            items = [
                (component, element)
                for component, element in items
                if not component.would_create_cycle(element.id, value)
            ]

        def change():
            """Applies the value."""
            for _, element in items:
                edit_ops.apply_element_value(element, key_path, value)

        merge_key = f"{key_path}:{','.join(sorted(keys))}"
        self.apply_edit(
            label, change, component_ids=sorted({component.id for component, _ in items}), merge_key=merge_key
        )

    def on_elements_moved(self, keys, delta_x, delta_y, pixel_x, pixel_y):
        """Stores moved positions.

        Args:
            keys (list): Moved element keys.
            delta_x (float): Scene delta X.
            delta_y (float): Scene delta Y.
            pixel_x (float): Viewport delta X (pinned elements).
            pixel_y (float): Viewport delta Y (pinned elements).
        """
        self.move_keys(keys, delta_x, delta_y, pixel_x, pixel_y, "Move")

    def move_keys(self, keys, delta_x, delta_y, pixel_x, pixel_y, label, merge_key=""):
        """Moves stored elements.

        Args:
            keys (list): Element keys.
            delta_x (float): Canvas delta X.
            delta_y (float): Canvas delta Y.
            pixel_x (float): Pixel delta X for pinned elements.
            pixel_y (float): Pixel delta Y for pinned elements.
            label (str): Undo label.
            merge_key (str, optional): Merge key.
        """
        document = self.get_document()
        items = [
            (component, element)
            for component, element in document.get_editable_selected_elements()
            if make_element_key(component.id, element.id) in keys
        ]

        def change():
            """Moves the elements."""
            for component, element in items:
                if element.geometry.get("pinned"):
                    element.set_position(element.geometry["x"] + pixel_x, element.geometry["y"] + pixel_y)
                    continue
                direction = -1.0 if component.mirror else 1.0
                element.set_position(element.geometry["x"] + delta_x * direction, element.geometry["y"] + delta_y)

        self.apply_edit(
            label, change, component_ids=sorted({component.id for component, _ in items}), merge_key=merge_key
        )

    def nudge(self, offset_x, offset_y):
        """Nudges the edit selection with the arrow keys.

        Args:
            offset_x (float): Offset X.
            offset_y (float): Offset Y.
        """
        if not self.model.edit_mode:
            return
        document = self.get_document()
        self.move_keys(document.edit_selection, offset_x, offset_y, offset_x, offset_y, "Nudge", merge_key="nudge")

    def on_elements_resized(self, geometries):
        """Stores resized geometry.

        Args:
            geometries (dict): Element key -> displayed {"x", "y", "width", "height"}.
        """
        document = self.get_document()
        items = []
        for key, geometry in geometries.items():
            component_id, element_id = split_element_key(key)
            component = document.project.find_component(component_id)
            element = component.find_element(element_id) if component and component.is_editable() else None
            if element is not None:
                items.append((component, element, geometry))

        def change():
            """Applies sizes and positions."""
            axis_x = float(document.project.settings.get("mirror_axis", 0.0))
            for component, element, geometry in items:
                element.set_size(geometry["width"], geometry["height"])
                if element.geometry.get("pinned"):
                    continue
                stored_x = geometry["x"] - component.offset[0]
                if component.mirror:
                    stored_x = picker_geometry.mirror_x(stored_x, axis_x)
                element.set_position(stored_x, geometry["y"] - component.offset[1])

        self.apply_edit("Resize", change, component_ids=sorted({item[0].id for item in items}))

    # ------------------------------------------------------------------ Creation
    def add_elements(self, elements, label, component=None):
        """Adds elements to the target component and selects them.

        Args:
            elements (list): PickerElement objects.
            label (str): Undo label.
            component (PickerComponent, optional): Destination. Defaults to the target component.
        """
        document = self.get_document()
        if not elements:
            return
        existing_ids = {item.id for item in document.project.components}
        holder = {}

        def change():
            """Adds the elements.

            Returns:
                list: New component ids.
            """
            destination = component or self.get_target_component()
            holder["component"] = destination
            for element in elements:
                if element.name:
                    element.name = destination.get_unique_element_name(element.name)
                destination.add_element(element)
            return [destination.id] if destination.id not in existing_ids else []

        target = component or document.get_target_component()
        if self.apply_edit(label, change, component_ids=[target.id] if target else [], project_level=target is None):
            destination = holder["component"]
            self.set_edit_selection([make_element_key(destination.id, element.id) for element in elements])
            self.set_status(f"{label}: {len(elements)} element(s).", StatusLine.SUCCESS)

    def add_element(self, kind, position=None):
        """Adds a button, label or image.

        Args:
            kind (str): Element kind.
            position (list, optional): Canvas center. Defaults to the view center.
        """
        element = PickerElement(kind=kind, name=kind)
        if kind == core_constants.KIND_BUTTON:
            element.set_size(
                self.model.get_preference(constants.PREF_DEFAULT_BUTTON_WIDTH),
                self.model.get_preference(constants.PREF_DEFAULT_BUTTON_HEIGHT),
            )
            element.targets = runtime.get_selected_names()
        elif kind == core_constants.KIND_IMAGE:
            image_path = self.browse_image()
            if not image_path:
                return
            element.image["path"] = image_path
            pixmap = self.main.load_image(image_path)
            if pixmap is not None and not pixmap.isNull():
                element.set_size(pixmap.width(), pixmap.height())
        element.set_position(*(position or self.get_view_center()))
        self.add_elements([element], f"Add {core_constants.ELEMENT_KIND_LABELS[kind]}")

    def browse_image(self):
        """Browses for an image and collapses its path into variables.

        Returns:
            str: Image path ("" when cancelled).
        """
        file_path = ui_file_dialog.file_dialog(
            caption="Select Image", parent=self.view, file_filter=core_constants.IMAGE_FILE_FILTER
        )
        return self.main.collapse_path(file_path) if file_path else ""

    def add_from_selection(self):
        """Creates buttons from the selected Maya controls."""
        nodes = runtime.get_selected_transforms()
        if not nodes:
            self.set_status("Select controls in Maya first.", StatusLine.WARNING)
            return
        dialog = dialogs.GenerateFromSelectionDialog(
            self.model.get_preference(constants.PREF_GENERATE_SETTINGS), len(nodes), parent=self.view
        )
        if not widgets.is_accepted(widgets.exec_dialog(dialog)):
            return
        settings = dialog.get_settings()
        self.model.set_preference(constants.PREF_GENERATE_SETTINGS, settings)
        items = [{"node": node.split("|")[-1].split(":")[-1], "position": None, "subpaths": []} for node in nodes]
        if settings["layout"] == constants.LAYOUT_CAMERA:
            from gt.core.control_picker import picker_curves

            camera = settings["camera"]
            if camera.startswith("<"):
                camera = picker_curves.get_active_viewport_camera()
            try:
                projected = picker_curves.project_nodes_through_camera(nodes, camera, settings["use_curve_shapes"])
            except Exception as error:
                self.set_status(f'Unable to project from "{camera}": {error}', StatusLine.ERROR)
                return
            items = [
                {
                    "node": item["node"].split("|")[-1].split(":")[-1],
                    "position": item["position"],
                    "subpaths": item["subpaths"],
                }
                for item in projected
            ]
        elements = edit_ops.build_elements_from_nodes(items, settings, origin=tuple(self.get_view_center()))
        self.add_elements(elements, "Create Buttons from Selection")
        QtCore.QTimer.singleShot(0, lambda: self.view.canvas.frame_selection(self.get_document().edit_selection))

    def add_buttons_for_selection(self, position=None):
        """Creates one button per control selected in Maya, in a grid, without asking for layout options.

        Uses the last "Buttons from Selection" settings for size, spacing, columns, labels and side colors.

        Args:
            position (list, optional): Canvas position of the first button. Defaults to the view center.
        """
        nodes = runtime.get_selected_transforms()
        if not nodes:
            self.set_status("Select controls in Maya first.", StatusLine.WARNING)
            return
        settings = dict(constants.DEFAULT_GENERATE_SETTINGS)
        settings.update(self.model.get_preference(constants.PREF_GENERATE_SETTINGS) or {})
        settings["layout"] = constants.LAYOUT_GRID
        items = [{"node": node.split("|")[-1].split(":")[-1], "position": None, "subpaths": []} for node in nodes]
        origin = tuple(position) if position else tuple(self.get_view_center())
        elements = edit_ops.build_elements_from_nodes(items, settings, origin=origin)
        self.add_elements(elements, "Add Buttons for Selection")
        self.set_status(f"Created {len(elements)} button(s) from the Maya selection.")

    def capture_curve_shape(self, node=None):
        """Captures a Maya curve as a shape and shows the flatten notice when needed.

        Args:
            node (str, optional): Curve transform. Uses the selection when None.

        Returns:
            dict or None: Shape info (with "node"), or None on failure.
        """
        if runtime.get_cmds() is None:
            self.set_status("Curves can only be captured inside Maya.", StatusLine.WARNING)
            return None
        from gt.core.control_picker import picker_curves

        plane = self.get_authoring_plane()
        try:
            if node:
                subpaths, dropped_value = picker_curves.capture_curve(node, plane=plane)
                shape_info = picker_shapes.build_shape_from_subpaths(subpaths, name=node.split("|")[-1].split(":")[-1])
                shape_info["dropped"] = dropped_value
                shape_info["node"] = node
            else:
                shape_info = picker_curves.capture_selected_curve(plane=plane)
        except Exception as error:
            self.set_status(str(error), StatusLine.WARNING)
            return None
        if not shape_info.get("subpaths"):
            self.set_status("The curve has no usable points.", StatusLine.WARNING)
            return None
        if shape_info.get("dropped", 0.0) > 1e-4 and self.model.get_preference(constants.PREF_SHOW_FLATTEN_NOTICE):
            notice = dialogs.FlattenNoticeDialog(
                shape_info.get("name", "Curve"), plane, shape_info["dropped"], parent=self.view
            )
            widgets.exec_dialog(notice)
            if notice.should_hide_next_time():
                self.model.set_preference(constants.PREF_SHOW_FLATTEN_NOTICE, False)
        return shape_info

    def add_from_curve(self):
        """Creates a button shaped like the selected curve (the curve becomes its target)."""
        shape_info = self.capture_curve_shape()
        if not shape_info:
            return
        element = PickerElement(kind=core_constants.KIND_BUTTON, name=shape_info.get("name") or "button")
        element.shape = picker_shapes.build_shape_dict(shape_info, source=shape_info.get("name", ""))
        longest_side = max(self.model.get_preference(constants.PREF_DEFAULT_BUTTON_WIDTH), 40.0)
        element.set_size(*picker_shapes.get_fitted_size(shape_info, longest_side))
        element.targets = [shape_info["node"].split("|")[-1].split(":")[-1]]
        element.set_position(*self.get_view_center())
        self.add_elements([element], "Add Button from Curve")

    # ------------------------------------------------------------------ Shapes
    def apply_shape(self, shape_info, label, keep_size=False):
        """Applies a shape to the selected elements.

        Args:
            shape_info (dict): Shape info.
            label (str): Undo label.
            keep_size (bool, optional): Keeps the current size instead of fitting the shape proportions.
        """
        items = self.get_selected_items()
        if not items:
            self.set_status("Select elements to apply the shape to.", StatusLine.WARNING)
            return

        def change():
            """Applies the shape."""
            for _, element in items:
                element.shape = picker_shapes.build_shape_dict(
                    shape_info, source=shape_info.get("source") or shape_info.get("name", "")
                )
                if not keep_size:
                    longest_side = max(element.geometry["width"], element.geometry["height"])
                    element.set_size(*picker_shapes.get_fitted_size(shape_info, longest_side))

        self.apply_edit(label, change, component_ids=sorted({component.id for component, _ in items}))

    def get_user_shape_folder(self, create=False):
        """Gets the user shape folder, resolving variables at call time.

        Args:
            create (bool, optional): Creates the folder when missing.

        Returns:
            str: Folder path ("" when it cannot be resolved).
        """
        folder_template = self.model.get_preference(constants.PREF_USER_SHAPE_DIR)
        if not folder_template:
            folder_path = templates.get_default_shape_dir()
        else:
            document = self.get_document()
            variables = self.model.build_variables(document, self.main.get_scene_context(), evaluate_queries=False)
            folder_path = picker_variables.resolve_path(folder_template, variables)
        if folder_path and not os.path.isabs(folder_path):
            self.set_status(f'The shape folder must be an absolute path: "{folder_path}".', StatusLine.WARNING)
            return ""
        folder_path = os.path.normpath(folder_path) if folder_path else ""
        if folder_path and create and not os.path.isdir(folder_path):
            try:
                os.makedirs(folder_path)
            except OSError as error:
                self.set_status(f"Unable to create shape folder: {error}", StatusLine.ERROR)
                return ""
        return folder_path

    def get_shape_subpaths(self, element):
        """Gets normalized subpaths for any element shape.

        Args:
            element (PickerElement): Element.

        Returns:
            list: Normalized subpaths.
        """
        shape_type = element.shape.get("type")
        if shape_type == core_constants.SHAPE_PATH and element.shape.get("subpaths"):
            return element.shape["subpaths"]
        if shape_type == core_constants.SHAPE_ELLIPSE:
            return [[[point[0] * 0.5, point[1] * 0.5] for point in picker_geometry.build_regular_polygon(32)]]
        return [[[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]]]

    def on_inspector_request(self, request_name):
        """Handles inspector buttons.

        Args:
            request_name (str): Request name.
        """
        handlers = {
            inspector.REQUEST_SHAPE_BROWSE: self.browse_shape,
            inspector.REQUEST_SHAPE_FROM_CURVE: self.shape_from_curve,
            inspector.REQUEST_SHAPE_TO_MAYA: self.shape_to_maya,
            inspector.REQUEST_SHAPE_UPDATE_FROM_CURVE: self.shape_update_from_curve,
            inspector.REQUEST_SHAPE_SAVE: self.save_shape,
            inspector.REQUEST_IMAGE_BROWSE: self.browse_element_image,
            inspector.REQUEST_TARGETS_ADD_SELECTED: lambda: self.set_targets_from_selection(replace=False),
            inspector.REQUEST_TARGETS_REPLACE_SELECTED: lambda: self.set_targets_from_selection(replace=True),
            inspector.REQUEST_TARGETS_SELECT: self.select_targets_of_selection,
        }
        handler = handlers.get(request_name)
        if handler:
            handler()

    def browse_shape(self):
        """Opens the shape browser."""
        dialog = widgets.ShapeBrowserDialog(
            self.view, user_folder=self.get_user_shape_folder(), plane=self.get_authoring_plane()
        )
        if widgets.is_accepted(widgets.exec_dialog(dialog)) and dialog.selected_shape:
            self.apply_shape(dialog.selected_shape, "Apply Shape")

    def shape_from_curve(self):
        """Uses the selected Maya curve as the shape of the selected elements."""
        shape_info = self.capture_curve_shape()
        if shape_info:
            self.apply_shape(shape_info, "Shape from Curve")

    def shape_to_maya(self):
        """Creates a Maya curve from the first selected element's shape for editing."""
        items = self.get_selected_items(editable_only=False)
        if not items or runtime.get_cmds() is None:
            self.set_status("Select an element (Maya is required).", StatusLine.WARNING)
            return
        from gt.core.control_picker import picker_curves

        component, element = items[0]
        try:
            transform = picker_curves.build_curve(
                self.get_shape_subpaths(element),
                element.geometry["width"] * CURVE_SCENE_SCALE,
                element.geometry["height"] * CURVE_SCENE_SCALE,
                name=f"{element.name or 'picker'}_shape_crv",
                plane=self.get_authoring_plane(),
            )
        except Exception as error:
            self.set_status(f"Unable to create curve: {error}", StatusLine.ERROR)
            return
        self.edited_curve = {"key": make_element_key(component.id, element.id), "node": transform}
        self.set_status(
            f'Created "{transform}". Edit it with Maya tools, then click "Update from Curve".', StatusLine.SUCCESS
        )

    def shape_update_from_curve(self):
        """Reads the edited (or selected) curve back into the selected elements."""
        cmds = runtime.get_cmds()
        node = None
        selected_curves = runtime.get_selected_transforms()
        if selected_curves:
            node = selected_curves[0]
        elif self.edited_curve and cmds is not None and cmds.objExists(self.edited_curve["node"]):
            node = self.edited_curve["node"]
        if node is None:
            self.set_status('Select a curve or use "Edit as Maya Curve" first.', StatusLine.WARNING)
            return
        shape_info = self.capture_curve_shape(node)
        if shape_info:
            self.apply_shape(shape_info, "Update Shape from Curve")

    def save_shape(self):
        """Saves the first selected element's shape to the user shape folder."""
        items = self.get_selected_items(editable_only=False)
        if not items:
            return
        _, element = items[0]
        folder_path = self.get_user_shape_folder(create=True)
        if not folder_path:
            return
        default_name = element.shape.get("source") or element.name or "shape"
        file_path = ui_file_dialog.file_dialog(
            caption="Save Shape",
            parent=self.view,
            write_mode=True,
            starting_directory=os.path.join(folder_path, f"{default_name}{core_constants.SHAPE_EXTENSION}"),
            file_filter=core_constants.SHAPE_FILE_FILTER,
        )
        if not file_path:
            return
        width = element.geometry["width"] * CURVE_SCENE_SCALE
        height = element.geometry["height"] * CURVE_SCENE_SCALE
        try:
            written_path = picker_shapes.save_shape_file(
                file_path, self.get_shape_subpaths(element), width, height, self.get_authoring_plane()
            )
        except Exception as error:
            self.set_status(f"Unable to save shape: {error}", StatusLine.ERROR)
            return
        self.set_status(f'Saved shape "{written_path}".', StatusLine.SUCCESS)

    def browse_element_image(self):
        """Browses an image for the selected elements."""
        image_path = self.browse_image()
        if image_path:
            self.on_element_value_changed("image.path", image_path)

    def set_targets_from_selection(self, replace):
        """Sets or adds the selected Maya nodes as targets.

        Args:
            replace (bool): Replaces existing targets when True.
        """
        selected_names = runtime.get_selected_names()
        if not selected_names:
            self.set_status("Select nodes in Maya first.", StatusLine.WARNING)
            return
        items = self.get_selected_items()
        if not items:
            return

        def change():
            """Updates targets."""
            for _, element in items:
                targets = [] if replace else list(element.targets)
                targets += [name for name in selected_names if name not in targets]
                element.targets = targets

        label = "Replace Targets" if replace else "Add Targets"
        self.apply_edit(label, change, component_ids=sorted({component.id for component, _ in items}))

    def select_targets_of_selection(self):
        """Selects the targets of the edit-selected elements in Maya."""
        document = self.get_document()
        self.main.select_element_targets(document.edit_selection, core_constants.SELECT_REPLACE)

    # ------------------------------------------------------------------ Layout tools
    def get_unpinned_items(self):
        """Gets editable selected elements that are not pinned.

        Returns:
            list: Tuples (PickerComponent, PickerElement).
        """
        return [
            (component, element)
            for component, element in self.get_selected_items()
            if not element.geometry.get("pinned")
        ]

    def align_elements(self, mode):
        """Aligns selected elements.

        Args:
            mode (str): left, hcenter, right, top, vcenter or bottom.
        """
        items = self.get_unpinned_items()
        if len(items) < 2:
            self.set_status("Select two or more elements to align.", StatusLine.WARNING)
            return
        centers = picker_geometry.align_geometries([element.geometry for _, element in items], mode)

        def change():
            """Moves the elements."""
            for (_, element), center in zip(items, centers):
                element.set_position(*center)

        self.apply_edit("Align", change, component_ids=sorted({component.id for component, _ in items}))

    def distribute_elements(self, horizontal):
        """Distributes selected elements evenly.

        Args:
            horizontal (bool): Distributes along X when True.
        """
        items = self.get_unpinned_items()
        if len(items) < 3:
            self.set_status("Select three or more elements to distribute.", StatusLine.WARNING)
            return
        centers = picker_geometry.distribute_geometries([element.geometry for _, element in items], horizontal)

        def change():
            """Moves the elements."""
            for (_, element), center in zip(items, centers):
                element.set_position(*center)

        self.apply_edit("Distribute", change, component_ids=sorted({component.id for component, _ in items}))

    def mirror_elements(self):
        """Creates mirrored copies of the selected elements."""
        items = self.get_selected_items()
        if not items:
            self.set_status("Select elements to mirror.", StatusLine.WARNING)
            return
        document = self.get_document()
        component = items[0][0]
        copies = edit_ops.build_mirrored_copies(
            [element for item_component, element in items if item_component is component], document.project
        )
        self.add_elements(copies, "Mirror", component=component)

    def change_z_order(self, to_front):
        """Moves selected elements to the front or back.

        Args:
            to_front (bool): Front when True, back otherwise.
        """
        items = self.get_selected_items()
        if not items:
            return

        def change():
            """Reorders the elements."""
            ordered_items = items if to_front else list(reversed(items))
            for component, element in ordered_items:
                component.move_element(element.id, len(component.elements) - 1 if to_front else 0)

        self.apply_edit(
            "Bring to Front" if to_front else "Send to Back",
            change,
            component_ids=sorted({component.id for component, _ in items}),
        )

    # ------------------------------------------------------------------ Clipboard
    def copy_elements(self):
        """Copies selected elements (linked elements can be copied too)."""
        items = self.get_selected_items(editable_only=False)
        if items:
            self.model.copy_elements([element for _, element in items])
            self.set_status(f"Copied {len(items)} element(s).")

    def paste_elements(self, position=None):
        """Pastes copied elements.

        Args:
            position (list, optional): Canvas position of the pasted group center.
        """
        elements = self.model.get_clipboard_elements(offset=0.0 if position else constants.PASTE_OFFSET)
        if not elements:
            self.set_status("Nothing to paste.", StatusLine.WARNING)
            return
        if position:
            edit_ops.move_elements_to(elements, position[0], position[1])
        self.add_elements(elements, "Paste")

    def duplicate_elements(self):
        """Duplicates selected elements."""
        self.copy_elements()
        self.paste_elements()

    def delete_elements(self):
        """Deletes selected elements of local components."""
        items = self.get_selected_items()
        if not items:
            return

        def change():
            """Removes the elements."""
            for component, element in items:
                component.remove_element(element.id)

        if self.apply_edit("Delete", change, component_ids=sorted({component.id for component, _ in items})):
            self.set_edit_selection([])
            self.set_status(f"Deleted {len(items)} element(s).")

    def copy_style(self):
        """Copies the first selected element's settings."""
        items = self.get_selected_items(editable_only=False)
        if items:
            self.model.copy_style(items[0][1])
            self.set_status(f'Copied style of "{items[0][1].get_label()}".')

    def paste_style(self):
        """Pastes chosen settings on the selected elements."""
        items = self.get_selected_items()
        if not items or not self.model.style_clipboard:
            self.set_status("Copy a style and select elements first.", StatusLine.WARNING)
            return
        dialog = dialogs.PasteStyleDialog(
            self.model.get_preference(constants.PREF_PASTE_STYLE_SECTIONS), parent=self.view
        )
        if not widgets.is_accepted(widgets.exec_dialog(dialog)):
            return
        sections = dialog.get_sections()
        self.model.set_preference(constants.PREF_PASTE_STYLE_SECTIONS, sections)
        values = self.model.build_style_values(sections)
        if "actions" in values:
            values["actions"] = [picker_actions.PickerAction.from_dict(data).duplicate() for data in values["actions"]]

        def change():
            """Applies the values."""
            edit_ops.apply_values_to_elements([element for _, element in items], values)

        self.apply_edit("Paste Style", change, component_ids=sorted({component.id for component, _ in items}))

    # ------------------------------------------------------------------ Undo
    def undo(self):
        """Undoes the last picker edit."""
        document = self.get_document()
        label = document.undo.undo(document.project) if document else None
        if label:
            document.has_unsaved_binding_changes = True
            self.refresh_after_edit()
            self.set_status(f"Undo: {label}")

    def redo(self):
        """Redoes the last undone picker edit."""
        document = self.get_document()
        label = document.undo.redo(document.project) if document else None
        if label:
            document.has_unsaved_binding_changes = True
            self.refresh_after_edit()
            self.set_status(f"Redo: {label}")

    # ------------------------------------------------------------------ Components
    def on_outliner_request(self, request_name, component_id):
        """Handles component requests from the outliner and menus.

        Args:
            request_name (str): Request name.
            component_id (str): Selected component id ("" when none).
        """
        document = self.get_document()
        component = document.project.find_component(component_id) if component_id else None
        if request_name.startswith(outliner.REQUEST_COMPONENT_COLOR_PREFIX) and component is not None:
            color = self.pick_outliner_color(request_name[len(outliner.REQUEST_COMPONENT_COLOR_PREFIX) :])
            if color is not None:
                self.set_component_value(component, "outliner_color", color)
            return
        handlers = {
            outliner.REQUEST_NEW_COMPONENT: self.new_component,
            outliner.REQUEST_LINK_COMPONENT: self.link_component,
            outliner.REQUEST_IMPORT_COMPONENT: self.import_component,
        }
        if request_name in handlers:
            handlers[request_name]()
            return
        if component is None:
            self.set_status("Select a component first.", StatusLine.WARNING)
            return
        component_handlers = {
            outliner.REQUEST_EXPORT_COMPONENT: self.export_component,
            outliner.REQUEST_DUPLICATE_COMPONENT: lambda item: self.duplicate_component(item, mirrored=False),
            outliner.REQUEST_MIRROR_COMPONENT: lambda item: self.duplicate_component(item, mirrored=True),
            outliner.REQUEST_REMOVE_COMPONENT: self.remove_component,
            outliner.REQUEST_TOGGLE_COMPONENT: lambda item: self.set_component_value(item, "enabled", not item.enabled),
            outliner.REQUEST_MAKE_LOCAL: self.make_component_local,
        }
        handler = component_handlers.get(request_name)
        if handler:
            handler(component)

    def add_component(self, component, label):
        """Adds a component to the current view and selects it.

        Args:
            component (PickerComponent): Component.
            label (str): Undo label.
        """
        document = self.get_document()
        component.view = document.view_id
        component.name = document.project.get_unique_component_name(component.name)

        def change():
            """Adds the component.

            Returns:
                list: New component id.
            """
            document.project.add_component(component)
            return [component.id]

        if self.apply_edit(label, change, project_level=True):
            document.selected_component_id = component.id
            self.view.show_inspector_tab(view_module.INSPECTOR_TAB_COMPONENT)
            self.refresh_edit_panels()
            self.set_status(f'{label}: "{component.name}".', StatusLine.SUCCESS)

    def new_component(self):
        """Adds an empty local component."""
        self.add_component(PickerComponent(name="Component"), "New Component")

    def browse_component_file(self, caption, write_mode=False, default_name=""):
        """Browses for a component file.

        Args:
            caption (str): Dialog caption.
            write_mode (bool, optional): Save dialog.
            default_name (str, optional): Default file name.

        Returns:
            str: File path ("" when cancelled).
        """
        starting_directory = self.model.get_preference(constants.PREF_LAST_DIRECTORY) or ""
        if default_name:
            starting_directory = os.path.join(starting_directory, f"{default_name}{core_constants.COMPONENT_EXTENSION}")
        file_path = ui_file_dialog.file_dialog(
            caption=caption,
            parent=self.view,
            write_mode=write_mode,
            starting_directory=starting_directory or None,
            file_filter=core_constants.COMPONENT_FILE_FILTER,
        )
        if file_path and write_mode and not file_path.lower().endswith(core_constants.COMPONENT_EXTENSION):
            file_path += core_constants.COMPONENT_EXTENSION
        return file_path or ""

    def link_component(self):
        """Links a component file (read-only, updates with the file)."""
        file_path = self.browse_component_file("Link Component")
        if not file_path:
            return
        try:
            component = picker_serialization.build_linked_component(
                file_path, stored_path=self.main.collapse_path(file_path)
            )
        except Exception as error:
            self.set_status(f"Unable to link component: {error}", StatusLine.ERROR)
            return
        self.add_component(component, "Link Component")

    def import_component(self):
        """Imports a copy of a component file as a local component."""
        file_path = self.browse_component_file("Import Component Copy")
        if not file_path:
            return
        try:
            component = picker_serialization.read_component_file(file_path).duplicate()
        except Exception as error:
            self.set_status(f"Unable to import component: {error}", StatusLine.ERROR)
            return
        self.add_component(component, "Import Component")

    def export_component(self, component):
        """Exports a component to a .pickercomp file.

        Args:
            component (PickerComponent): Component.
        """
        file_path = self.browse_component_file("Export Component", write_mode=True, default_name=component.name)
        if not file_path:
            return
        try:
            picker_serialization.write_component_file(component, file_path)
        except Exception as error:
            self.set_status(f"Unable to export component: {error}", StatusLine.ERROR)
            return
        self.set_status(
            f'Exported "{file_path}". Link it in other pickers with Edit > Add Component > Link Component File.',
            StatusLine.SUCCESS,
        )

    def duplicate_component(self, component, mirrored):
        """Duplicates a component (mirrored copies flip the mirror setting).

        Args:
            component (PickerComponent): Component.
            mirrored (bool): Toggles the instance mirror on the copy.
        """
        copy_component = component.duplicate()
        if mirrored:
            copy_component.mirror = not component.mirror
            copy_component.name = f"{component.name} Mirrored"
        self.add_component(copy_component, "Duplicate Mirrored Component" if mirrored else "Duplicate Component")

    def remove_component(self, component):
        """Removes a component after confirmation.

        Args:
            component (PickerComponent): Component.
        """
        buttons = QtWidgets.QMessageBox.StandardButton
        answer = QtWidgets.QMessageBox.question(
            self.view,
            "Remove Component",
            f'Remove "{component.name}" and its {len(component.elements)} element(s)?',
            buttons.Yes | buttons.No,
            buttons.No,
        )
        if answer != buttons.Yes:
            return
        document = self.get_document()
        if self.apply_edit(
            "Remove Component",
            lambda: document.project.remove_component(component.id) and None,
            component_ids=[component.id],
            project_level=True,
        ):
            document.selected_component_id = ""
            self.set_edit_selection([])

    def make_component_local(self, component):
        """Turns a linked component into a local one.

        Args:
            component (PickerComponent): Component.
        """
        if not component.is_linked():
            return
        if self.apply_edit("Make Local", component.make_local, component_ids=[component.id]):
            self.set_status(f'"{component.name}" is now local and editable.', StatusLine.SUCCESS)

    def set_component_value(self, component, key, value):
        """Sets a component attribute under undo.

        Args:
            component (PickerComponent): Component.
            key (str): Attribute name.
            value (object): New value.
        """
        if key == "name":
            value = str(value or "").strip()
            if not value:
                return
        if key == "offset":
            value = [float(value[0]), float(value[1])]
        if key == "path":
            if not component.is_linked() or not str(value or "").strip():
                return
            self.apply_edit("Component Path", lambda: self.set_linked_path(component, value), [component.id])
            self.report_component_load(component)
            return
        if key == "start_hidden":
            self.get_document().component_state.pop(component.id, None)

        def change():
            """Sets the attribute."""
            setattr(component, key, value)

        label = f"Component {key.replace('_', ' ')}"
        self.apply_edit(label, change, component_ids=[component.id], merge_key=f"component:{component.id}:{key}")
        if key == "view":
            self.set_edit_selection([])

    def on_component_value_changed(self, key, value):
        """Applies a component panel change.

        Args:
            key (str): Component attribute.
            value (object): New value.
        """
        document = self.get_document()
        component = document.project.find_component(document.selected_component_id)
        if component is not None:
            self.set_component_value(component, key, value)

    def on_component_panel_request(self, request_name):
        """Handles component panel buttons.

        Args:
            request_name (str): Request name.
        """
        document = self.get_document()
        component = document.project.find_component(document.selected_component_id)
        if component is None:
            return
        if request_name == panels.REQUEST_MAKE_LOCAL:
            self.make_component_local(component)
        elif request_name == panels.REQUEST_EXPORT_COMPONENT:
            self.export_component(component)
        elif request_name == panels.REQUEST_RELOAD_COMPONENT:
            self.reload_component(component)
        elif request_name == panels.REQUEST_RELINK_COMPONENT:
            file_path = self.browse_component_file("Change Component File")
            if file_path:
                self.apply_edit(
                    "Change Component File",
                    lambda: self.relink_component(component, file_path),
                    component_ids=[component.id],
                )
                self.report_component_load(component)

    def relink_component(self, component, file_path):
        """Points a linked component to another file and loads it.

        Args:
            component (PickerComponent): Linked component.
            file_path (str): New component file.
        """
        self.set_linked_path(component, self.main.collapse_path(file_path))

    def set_linked_path(self, component, path):
        """Changes the stored path of a linked component and loads the file when it is found.

        Args:
            component (PickerComponent): Linked component.
            path (str): Path template (tokens allowed).
        """
        component.path = str(path).strip().replace("\\", "/")
        self.load_component(component)

    def report_component_load(self, component):
        """Shows whether a linked component file was found.

        Args:
            component (PickerComponent): Linked component.
        """
        if component.load_error:
            self.set_status(f'"{component.name}": {component.load_error}', StatusLine.WARNING)
        else:
            self.set_status(f'"{component.name}" loaded from "{component.resolved_path}".', StatusLine.SUCCESS)

    def reload_linked_components(self):
        """Reloads every linked component (after picker variables change), keeping copies when a file is missing.

        Returns:
            list: Problem messages.
        """
        document = self.get_document()
        messages = []
        for component in document.project.components:
            if component.is_linked():
                message = self.load_component(component)
                if message:
                    messages.append(message)
        return messages

    def load_component(self, component):
        """Loads a linked component from its file.

        Args:
            component (PickerComponent): Linked component.

        Returns:
            str: Problem description or "".
        """
        document = self.get_document()
        variables = self.model.build_variables(document, self.main.get_scene_context(), evaluate_queries=False)
        component.load_error = ""
        return picker_serialization.load_linked_component(component, variables)

    def reload_component(self, component):
        """Reloads a linked component from its file.

        Args:
            component (PickerComponent): Linked component.
        """
        message = self.load_component(component)
        self.refresh_after_edit()
        if message:
            self.set_status(message, StatusLine.WARNING)
        else:
            self.set_status(f'Reloaded "{component.name}".', StatusLine.SUCCESS)

    # ------------------------------------------------------------------ Project
    def on_project_value_changed(self, key, value):
        """Applies a project panel change.

        Args:
            key (str): Project key.
            value (object): New value.
        """
        project = self.get_document().project

        def change():
            """Applies the value."""
            if key == "name":
                project.name = str(value or "").strip() or project.name
            elif key.startswith("settings."):
                project.settings[key.split(".", 1)[1]] = value
            elif key == "palette":
                edit_ops.apply_palette_change(project, value)
            elif key == "views":
                edit_ops.apply_views_change(project, value)
            elif key == "layers":
                edit_ops.apply_layers_change(project, value)
            elif key == "menu_actions":
                project.menu_actions = [picker_actions.PickerAction.from_dict(action.to_dict()) for action in value]

        all_component_ids = [component.id for component in project.components]
        component_ids = all_component_ids if key in ("palette", "views", "layers") else []
        self.apply_edit(
            f"Picker {key.split('.')[-1].replace('_', ' ')}",
            change,
            component_ids=component_ids,
            project_level=True,
            merge_key=f"project:{key}",
        )

    def on_project_panel_request(self, request_name):
        """Handles project panel buttons.

        Args:
            request_name (str): Request name.
        """
        if request_name == panels.REQUEST_EDIT_VARIABLES:
            project = self.get_document().project
            dialog = self.main.build_variables_dialog(
                project.settings.get("variables") or {},
                "Picker Variables",
                "Variables saved with this picker. Use them in image, script and component paths as {name}.",
            )
            if widgets.is_accepted(widgets.exec_dialog(dialog)):
                self.on_project_value_changed("settings.variables", dialog.get_definitions())
                messages = self.reload_linked_components()
                self.refresh_after_edit()
                if messages:
                    self.set_status(" | ".join(messages), StatusLine.WARNING)
        elif request_name == panels.REQUEST_IMPORT_PALETTE:
            self.import_palette()
        elif request_name == panels.REQUEST_EXPORT_PALETTE:
            self.export_palette()

    def browse_palette_file(self, caption, write_mode):
        """Browses for a palette file.

        Args:
            caption (str): Dialog caption.
            write_mode (bool): Save dialog when True.

        Returns:
            str: File path ("" when cancelled).
        """
        file_filter = core_constants.PALETTE_FILE_FILTER
        if not write_mode:
            file_filter = (
                f"Palettes (*{core_constants.PALETTE_EXTENSION} *{core_constants.PROJECT_EXTENSION} "
                f"*{core_constants.COMPONENT_EXTENSION})"
            )
        file_path = ui_file_dialog.file_dialog(
            caption=caption,
            parent=self.view,
            write_mode=write_mode,
            starting_directory=self.model.get_preference(constants.PREF_LAST_DIRECTORY) or None,
            file_filter=file_filter,
        )
        if file_path and write_mode and not file_path.lower().endswith(core_constants.PALETTE_EXTENSION):
            file_path += core_constants.PALETTE_EXTENSION
        return file_path or ""

    def export_palette(self):
        """Saves the picker palette to a .pickerpalette file."""
        file_path = self.browse_palette_file("Export Palette", write_mode=True)
        if not file_path:
            return
        try:
            picker_serialization.write_palette_file(self.get_document().project.palette, file_path)
        except Exception as error:
            self.set_status(f"Unable to export the palette: {error}", StatusLine.ERROR)
            return
        self.set_status(f'Palette exported to "{file_path}".', StatusLine.SUCCESS)

    def import_palette(self):
        """Loads palette colors from a file, replacing or merging (asks)."""
        file_path = self.browse_palette_file("Import Palette", write_mode=False)
        if not file_path:
            return
        try:
            imported_entries = picker_serialization.read_palette_file(file_path)
        except Exception as error:
            self.set_status(f"Unable to import the palette: {error}", StatusLine.ERROR)
            return
        buttons = QtWidgets.QMessageBox.StandardButton
        message_box = QtWidgets.QMessageBox(self.view)
        message_box.setWindowTitle("Import Palette")
        message_box.setText(f"{len(imported_entries)} color(s) found. How should they be applied?")
        message_box.setInformativeText(
            "Merge: colors with the same key are updated, new keys are added.\n"
            "Replace: the palette becomes exactly the imported colors (elements using removed keys keep "
            "their key and show as missing)."
        )
        merge_button = message_box.addButton("Merge", QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        replace_button = message_box.addButton("Replace", QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
        message_box.addButton(buttons.Cancel)
        message_box.setDefaultButton(merge_button)
        widgets.exec_dialog(message_box)
        clicked_button = message_box.clickedButton()
        if clicked_button not in (merge_button, replace_button):
            return
        project = self.get_document().project
        new_palette = picker_serialization.merge_palettes(
            project.palette, imported_entries, replace=clicked_button is replace_button
        )
        self.on_project_value_changed("palette", new_palette)
        self.set_status(f'Palette imported from "{os.path.basename(file_path)}".', StatusLine.SUCCESS)

    def add_view(self):
        """Adds a view."""
        name, accepted = QtWidgets.QInputDialog.getText(self.view, "Add View", "View name:", text="New View")
        if not accepted or not name.strip():
            return
        document = self.get_document()
        holder = {}

        def change():
            """Adds the view."""
            holder["view"] = document.project.add_view(name.strip())

        if self.apply_edit("Add View", change, project_level=True, refresh=False):
            document.view_id = holder["view"]["id"]
            document.edit_selection = []
            self.main.refresh_document(frame=True)

    def rename_view(self):
        """Renames the current view."""
        document = self.get_document()
        view_data = document.project.get_view(document.view_id)
        if view_data is None:
            return
        name, accepted = QtWidgets.QInputDialog.getText(self.view, "Rename View", "View name:", text=view_data["name"])
        if accepted and name.strip():
            self.apply_edit("Rename View", lambda: view_data.update(name=name.strip()), project_level=True)

    def remove_view(self):
        """Removes the current view (its components move to the first remaining view)."""
        document = self.get_document()
        if len(document.project.views) <= 1:
            self.set_status("A picker needs at least one view.", StatusLine.WARNING)
            return
        view_data = document.project.get_view(document.view_id)
        buttons = QtWidgets.QMessageBox.StandardButton
        answer = QtWidgets.QMessageBox.question(
            self.view,
            "Remove View",
            f'Remove view "{view_data["name"]}"? Its components move to another view.',
            buttons.Yes | buttons.No,
            buttons.No,
        )
        if answer != buttons.Yes:
            return
        component_ids = [component.id for component in document.project.components]
        if self.apply_edit(
            "Remove View",
            lambda: document.project.remove_view(view_data["id"]) and None,
            component_ids=component_ids,
            project_level=True,
            refresh=False,
        ):
            document.view_id = document.project.get_default_view_id()
            document.edit_selection = []
            self.main.refresh_document(frame=True)

    # ------------------------------------------------------------------ Search, validation and menus
    def search_replace(self):
        """Opens search and replace with a live preview."""
        document = self.get_document()

        def preview(settings):
            """Builds preview rows.

            Args:
                settings (dict): Search settings.

            Returns:
                list: (location, old, new) tuples.
            """
            keys = document.edit_selection if settings.get("selected_only") else None
            changes = edit_ops.collect_search_changes(document.project, settings, element_keys=keys)
            return [(change["location"], change["old"], change["new"]) for change in changes]

        dialog = dialogs.SearchReplaceDialog(preview, parent=self.view, has_selection=bool(document.edit_selection))
        if not widgets.is_accepted(widgets.exec_dialog(dialog)):
            return
        settings = dialog.get_settings()
        keys = document.edit_selection if settings.get("selected_only") else None
        count_holder = {}

        def change():
            """Applies every change."""
            changes = edit_ops.collect_search_changes(document.project, settings, element_keys=keys)
            for change_record in changes:
                change_record["apply"]()
            count_holder["count"] = len(changes)

        component_ids = [component.id for component in document.project.components if component.is_editable()]
        self.apply_edit("Search and Replace", change, component_ids=component_ids, project_level=True)
        self.set_status(f"Replaced {count_holder.get('count', 0)} value(s).", StatusLine.SUCCESS)

    def validate(self):
        """Validates the picker and shows the issues."""
        document = self.get_document()
        variables = self.model.build_variables(document, self.main.get_scene_context(), evaluate_queries=False)
        missing_targets = document.missing_targets if document.instances else None
        issues = picker_serialization.validate_project(
            document.project, variables=variables, missing_targets=missing_targets
        )
        if self.validation_dialog is not None:
            try:
                self.validation_dialog.close()
            except RuntimeError:
                pass
        self.validation_dialog = dialogs.ValidationDialog(issues, parent=self.view)
        self.validation_dialog.issue_activated.connect(self.select_issue_element)
        self.validation_dialog.show()
        level = StatusLine.WARNING if issues else StatusLine.SUCCESS
        self.set_status(f"{len(issues)} issue(s) found." if issues else "No issues found.", level)

    def select_issue_element(self, key):
        """Selects and frames the element of a validation issue.

        Args:
            key (str): Element key.
        """
        if not key:
            return
        document = self.get_document()
        component = document.project.find_component(split_element_key(key)[0])
        if component is not None and component.view != document.view_id:
            document.view_id = component.view
            self.main.refresh_document()
        if not self.model.edit_mode:
            self.main.set_edit_mode(True)
        self.set_edit_selection([key])
        self.view.canvas.frame_selection([key])

    def show_context_menu(self, key, global_position, scene_position):
        """Shows the Edit Mode right-click menu.

        Args:
            key (str or None): Element under the cursor.
            global_position (QPoint): Screen position.
            scene_position (list): Canvas position.
        """
        document = self.get_document()
        if key and key not in document.edit_selection:
            self.set_edit_selection([key])
        position = list(scene_position)
        menu = QtWidgets.QMenu(self.view)
        menu.setToolTipsVisible(True)
        if self.view.canvas.is_crosshair_active():
            self.add_coordinate_actions(menu, position)
        if self.view.canvas.is_safe_frame_active() and not key:
            self.add_safe_frame_actions(menu, position)
        if not key:
            self.add_canvas_create_actions(menu, position)
        if document.edit_selection:
            self.add_selection_menu_actions(menu, key, document)
        if not key:
            self.add_unlock_all_action(menu)
        if menu.isEmpty():
            return
        self.view.keep_menu(menu)
        widgets.exec_menu(menu, global_position)

    def add_canvas_create_actions(self, menu, position):
        """Adds the "Add Here" and "Paste Here" entries (empty canvas only).

        Args:
            menu (QMenu): Menu to fill.
            position (list): Canvas position [x, y].
        """
        add_menu = widgets.add_icon_menu(menu, "picker_add", "Add Here")
        kind_icons = {
            core_constants.KIND_BUTTON: "picker_add_button",
            core_constants.KIND_LABEL: "picker_add_label",
            core_constants.KIND_IMAGE: "picker_add_image",
        }
        for kind in core_constants.ELEMENT_KINDS:
            widgets.add_icon_action(
                add_menu,
                kind_icons.get(kind, "picker_add"),
                core_constants.ELEMENT_KIND_LABELS[kind],
                callback=lambda element_kind=kind: self.add_element(element_kind, position),
            )
        add_menu.addSeparator()
        widgets.add_icon_action(
            add_menu,
            "picker_add_multiple",
            "One Button per Selected Control",
            callback=lambda: self.add_buttons_for_selection(position),
            tooltip="Creates a button for each control selected in Maya, starting here.",
        )
        widgets.add_icon_action(
            add_menu, "picker_from_selection", "Buttons from Selection (Layout Options)...", self.add_from_selection
        )
        widgets.add_icon_action(add_menu, "picker_from_curve", "Button from Selected Curve", self.add_from_curve)
        paste_action = widgets.add_icon_action(
            menu, "rigger_action_paste_grayscale", "Paste Here", callback=lambda: self.paste_elements(position)
        )
        paste_action.setEnabled(bool(self.model.element_clipboard))

    def add_selection_menu_actions(self, menu, key, document):
        """Adds the entries that act on the selected elements.

        Args:
            menu (QMenu): Menu to fill.
            key (str or None): Clicked element, None on the empty canvas.
            document (PickerDocument): Current document.
        """
        if not menu.isEmpty():
            menu.addSeparator()
        entries = [
            ("rigger_action_copy_grayscale", "Copy", self.copy_elements),
            ("rigger_action_duplicate_grayscale", "Duplicate", self.duplicate_elements),
            ("ui_trash", "Delete", self.delete_elements),
            None,
            (
                "picker_action_select",
                "Add Selected Maya Nodes as Targets",
                lambda: self.set_targets_from_selection(replace=False),
            ),
            (
                "picker_from_selection",
                "Replace Targets with Maya Selection",
                lambda: self.set_targets_from_selection(replace=True),
            ),
            None,
            ("picker_palette", "Copy Style", self.copy_style),
            ("picker_palette", "Paste Style...", self.paste_style),
            ("picker_mirror", "Mirror Copy", self.mirror_elements),
            ("picker_bring_front", "Bring to Front", lambda: self.change_z_order(True)),
            ("picker_send_back", "Send to Back", lambda: self.change_z_order(False)),
            None,
            ("ui_lock_closed", "Lock (Not Clickable in Edit Mode)", lambda: self.set_selection_locked(True)),
            ("ui_lock_open", "Unlock", lambda: self.set_selection_locked(False)),
            None,
        ]
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            icon_name, label, handler = entry
            widgets.add_icon_action(menu, icon_name, label, callback=handler)
        if key and len(document.edit_selection) > 1:
            widgets.add_icon_action(
                menu, "picker_parent", "Parent Selection to This", callback=lambda: self.parent_selection_to(key)
            )
        widgets.add_icon_action(
            menu,
            "rigger_action_unparent",
            "Unparent",
            callback=lambda: self.apply_to_keys(document.edit_selection, "parent", "", "Unparent"),
        )

    def add_unlock_all_action(self, menu):
        """Adds "Unlock All in This View" when the current view has locked elements (empty canvas only).

        Args:
            menu (QMenu): Menu to fill.
        """
        locked_keys = self.get_locked_keys()
        if not locked_keys:
            return
        if not menu.isEmpty():
            menu.addSeparator()
        widgets.add_icon_action(
            menu,
            "ui_lock_open",
            f"Unlock All in This View ({len(locked_keys)})",
            callback=lambda: self.apply_to_keys(locked_keys, "locked", False, "Unlock All"),
            tooltip="Locked elements can also be selected and unlocked from the outliner.",
        )

    def pick_outliner_color(self, value):
        """Resolves an outliner color request.

        Args:
            value (str): Hex color, "custom" (asks) or "" (no color).

        Returns:
            str or None: Color, "" to clear, or None when cancelled.
        """
        if value != outliner.REQUEST_COLOR_CUSTOM:
            return value
        color = QtWidgets.QColorDialog.getColor(QtGui.QColor("#4FA3E0"), self.view, "Outliner Color")
        return color.name().upper() if color.isValid() else None

    def get_selected_ids_by_component(self):
        """Groups the edit-selected elements of local components.

        Returns:
            dict: Component -> list of element ids.
        """
        ids_by_component = {}
        for component, element in self.get_selected_items():
            ids_by_component.setdefault(component, []).append(element.id)
        return ids_by_component

    def move_elements(self, direction):
        """Moves the selected elements in the outliner order.

        Args:
            direction (str): "up", "down", "top" or "bottom".
        """
        ids_by_component = self.get_selected_ids_by_component()
        if not ids_by_component:
            self.set_status("Select elements of a local component first.", StatusLine.WARNING)
            return

        def change():
            """Moves the elements."""
            for component, element_ids in ids_by_component.items():
                component.move_elements(element_ids, direction)

        self.apply_edit(
            f"Move {direction.capitalize()}", change, component_ids=[component.id for component in ids_by_component]
        )

    def sort_elements(self, sort_key):
        """Sorts the selected elements, the whole component when one or none is selected.

        Args:
            sort_key (str): "x", "y" or "name".
        """
        document = self.get_document()
        ids_by_component = self.get_selected_ids_by_component()
        if not ids_by_component or all(len(element_ids) < 2 for element_ids in ids_by_component.values()):
            component = document.project.find_component(document.selected_component_id)
            if component is None or not component.is_editable():
                self.set_status("Select a local component or several elements first.", StatusLine.WARNING)
                return
            ids_by_component = {component: None}

        def change():
            """Sorts the elements."""
            for component, element_ids in ids_by_component.items():
                component.sort_elements(sort_key, element_ids)

        label = core_constants.SORT_KEY_LABELS.get(sort_key, "Sort")
        if self.apply_edit(label, change, component_ids=[component.id for component in ids_by_component]):
            self.set_status(f"{label}: done (drawing keeps backgrounds behind through Draw Order).")
        else:
            self.set_status(f"{label}: already sorted.")

    def get_locked_keys(self):
        """Gets the locked elements of the current view.

        Returns:
            list: Element keys.
        """
        return [key for key, (component, element) in self.main.display_elements.items() if element.locked]

    def set_selection_locked(self, locked):
        """Locks or unlocks the selected elements (locked elements ignore canvas clicks in Edit Mode).

        Args:
            locked (bool): New state.
        """
        document = self.get_document()
        keys = list(document.edit_selection)
        if not keys:
            self.set_status("Select elements first (the outliner can select locked ones).", StatusLine.WARNING)
            return
        self.apply_to_keys(keys, "locked", bool(locked), "Lock" if locked else "Unlock")
        if locked:
            self.set_status(f"Locked {len(keys)} element(s). Select them in the outliner to change them.")
        else:
            self.set_status(f"Unlocked {len(keys)} element(s).")

    def on_outliner_element_request(self, request_name):
        """Handles element entries of the outliner right-click menu (they act on the selected elements).

        Args:
            request_name (str): Request name from control_picker_outliner.
        """
        if request_name.startswith(outliner.REQUEST_SORT_PREFIX):
            self.sort_elements(request_name[len(outliner.REQUEST_SORT_PREFIX) :])
            return
        if request_name.startswith(outliner.REQUEST_ELEMENT_COLOR_PREFIX):
            color = self.pick_outliner_color(request_name[len(outliner.REQUEST_ELEMENT_COLOR_PREFIX) :])
            if color is not None:
                self.apply_to_keys(self.get_document().edit_selection, "outliner_color", color, "Outliner Color")
            return
        move_directions = {
            outliner.REQUEST_ELEMENT_MOVE_UP: "up",
            outliner.REQUEST_ELEMENT_MOVE_DOWN: "down",
            outliner.REQUEST_ELEMENT_MOVE_TOP: "top",
            outliner.REQUEST_ELEMENT_MOVE_BOTTOM: "bottom",
        }
        if request_name in move_directions:
            self.move_elements(move_directions[request_name])
            return
        handlers = {
            outliner.REQUEST_ELEMENT_COPY: self.copy_elements,
            outliner.REQUEST_ELEMENT_DUPLICATE: self.duplicate_elements,
            outliner.REQUEST_ELEMENT_DELETE: self.delete_elements,
            outliner.REQUEST_ELEMENT_MIRROR: self.mirror_elements,
            outliner.REQUEST_ELEMENT_LOCK: lambda: self.set_selection_locked(True),
            outliner.REQUEST_ELEMENT_UNLOCK: lambda: self.set_selection_locked(False),
            outliner.REQUEST_ELEMENT_FRAME: lambda: self.view.canvas.frame_selection(
                list(self.get_document().edit_selection)
            ),
            outliner.REQUEST_ELEMENT_TARGETS: lambda: self.set_targets_from_selection(replace=True),
        }
        handler = handlers.get(request_name)
        if handler:
            handler()

    def add_coordinate_actions(self, menu, position):
        """Adds the Coordinates tool entries (shown while the crosshair is on).

        Args:
            menu (QMenu): Menu.
            position (list): Canvas position [x, y] (already snapped when snapping is on).
        """
        position_x, position_y = float(position[0]), float(position[1])
        crosshair_color = constants.CROSSHAIR_COLOR
        widgets.add_mode_row(
            menu,
            f"Coordinates  X {position_x:g}, Y {position_y:g}",
            crosshair_color,
            icon_name="picker_crosshair",
            tooltip=constants.MODE_MENU_TOOLTIP,
            is_header=True,
        )
        widgets.add_mode_row(
            menu,
            f"Set Mirror Axis Here (X = {position_x:g})",
            crosshair_color,
            icon_name="picker_mirror",
            callback=lambda: self.on_project_value_changed("settings.mirror_axis", position_x),
            tooltip="Mirror Copy and mirrored components flip around this vertical line.",
        )
        widgets.add_mode_row(
            menu,
            "Make This the New Center (0, 0)",
            crosshair_color,
            icon_name="picker_crosshair",
            callback=lambda: self.recenter_view_at(position_x, position_y),
            tooltip="Moves every element of this view so this point becomes X 0, Y 0.\n"
            "Linked components move through their offset. The mirror axis is not changed.",
        )
        move_action = widgets.add_mode_row(
            menu,
            "Move Selection Center Here",
            crosshair_color,
            icon_name="picker_arrange",
            callback=lambda: self.move_selection_center_to(position_x, position_y),
        )
        move_action.setEnabled(bool(self.get_document().edit_selection))
        widgets.add_mode_row(
            menu,
            "Copy Coordinates",
            crosshair_color,
            icon_name="ui_copy_text",
            callback=lambda: QtWidgets.QApplication.clipboard().setText(f"{position_x:g}, {position_y:g}"),
        )
        menu.addSeparator()

    def recenter_view_at(self, position_x, position_y):
        """Moves every element of the current view so a point becomes the origin.

        Args:
            position_x (float): Canvas X that becomes 0.
            position_y (float): Canvas Y that becomes 0.
        """
        document = self.get_document()
        components = [component for component in document.project.components if component.view == document.view_id]
        if not components or (not position_x and not position_y):
            return

        def change():
            """Shifts local elements and linked component offsets."""
            for component in components:
                if not component.is_editable():
                    component.offset = [component.offset[0] - position_x, component.offset[1] - position_y]
                    continue
                direction = -1.0 if component.mirror else 1.0
                for element in component.elements:
                    if element.geometry.get("pinned"):
                        continue
                    element.set_position(
                        element.geometry["x"] - position_x * direction, element.geometry["y"] - position_y
                    )

        self.apply_edit("Set New Center", change, component_ids=[component.id for component in components])
        self.view.canvas.frame_all()
        self.set_status(f"Moved the view so X {position_x:g}, Y {position_y:g} is the new center.")

    def move_selection_center_to(self, position_x, position_y):
        """Moves the edit selection so its center lands on a point.

        Args:
            position_x (float): Canvas X.
            position_y (float): Canvas Y.
        """
        selection_rect = self.view.canvas.get_selection_rect()
        if selection_rect is None:
            return
        center = selection_rect.center()
        document = self.get_document()
        self.move_keys(
            document.edit_selection, position_x - center.x(), position_y - center.y(), 0.0, 0.0, "Move Selection Here"
        )

    def parent_selection_to(self, parent_key):
        """Parents the other selected elements to one element (same component only).

        Args:
            parent_key (str): Parent element key.
        """
        document = self.get_document()
        parent_component_id, parent_id = split_element_key(parent_key)
        child_keys = [
            key
            for key in document.edit_selection
            if key != parent_key and split_element_key(key)[0] == parent_component_id
        ]
        if not child_keys:
            self.set_status("Parents only work inside the same component.", StatusLine.WARNING)
            return
        self.apply_to_keys(child_keys, "parent", parent_id, "Set Parent")
