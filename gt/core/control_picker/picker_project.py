"""
Control Picker Project

The project is the top-level picker document: views (tabs), palette, layers, components,
canvas menu actions and settings. This module never imports Maya or Qt.
"""

import copy

from gt.core.control_picker import picker_constants as constants
from gt.core.control_picker.picker_actions import PickerAction
from gt.core.control_picker.picker_component import PickerComponent
from gt.core.control_picker.picker_element import new_id


def build_view(name=constants.DEFAULT_VIEW_NAME, view_id=None):
    """Builds a view (canvas tab) dictionary.

    Args:
        name (str, optional): View name.
        view_id (str, optional): Stable identifier.

    Returns:
        dict: View data.
    """
    return {
        "id": view_id or new_id(),
        "name": name,
        "background": constants.DEFAULT_VIEW_BACKGROUND,
        "zoom_locked": False,
    }


def build_layer(name, layer_id=None, visible=True):
    """Builds a layer dictionary.

    Args:
        name (str): Layer name.
        layer_id (str, optional): Stable identifier.
        visible (bool, optional): Default visibility.

    Returns:
        dict: Layer data.
    """
    return {"id": layer_id or new_id(), "name": name, "visible": bool(visible)}


def get_default_settings():
    """Gets default project settings.

    Returns:
        dict: Settings data.
    """
    return {
        "default_view": constants.DEFAULT_VIEW_ID,
        "mirror_rules": copy.deepcopy(constants.DEFAULT_MIRROR_RULES),
        "mirror_axis": 0.0,
        "variables": {},
    }


class PickerProject:
    """Top-level picker document."""

    def __init__(self, name="Untitled Picker", project_id=None, create_defaults=True):
        """Initializes a project.

        Args:
            name (str, optional): Project name.
            project_id (str, optional): Stable identifier (used to group rig instances).
            create_defaults (bool, optional): Creates a default view, component and palette when True.
        """
        self.id = project_id or new_id()
        self.name = name
        self.schema = constants.SCHEMA_VERSION
        self.settings = get_default_settings()
        self.palette = copy.deepcopy(constants.DEFAULT_PALETTE) if create_defaults else []
        self.views = [build_view(view_id=constants.DEFAULT_VIEW_ID)] if create_defaults else []
        self.layers = []
        self.components = []
        self.menu_actions = []
        self.file_path = ""
        if create_defaults:
            self.components.append(PickerComponent(name=constants.DEFAULT_COMPONENT_NAME))

    # ------------------------------------------------------------------ Views
    def get_view(self, view_id):
        """Gets a view by id.

        Args:
            view_id (str): View id.

        Returns:
            dict or None: View data.
        """
        for view in self.views:
            if view["id"] == view_id:
                return view
        return None

    def get_default_view_id(self):
        """Gets the view shown first.

        Returns:
            str: View id ("" when the project has no views).
        """
        default_view_id = self.settings.get("default_view")
        if self.get_view(default_view_id):
            return default_view_id
        return self.views[0]["id"] if self.views else ""

    def add_view(self, name):
        """Adds a view.

        Args:
            name (str): View name.

        Returns:
            dict: New view.
        """
        view = build_view(name=name)
        self.views.append(view)
        return view

    def remove_view(self, view_id, move_to_view_id=None):
        """Removes a view. Components on it move to another view.

        Args:
            view_id (str): View to remove.
            move_to_view_id (str, optional): Destination view. Defaults to the first remaining view.

        Returns:
            bool: True when removed. The last view cannot be removed.
        """
        view = self.get_view(view_id)
        if not view or len(self.views) <= 1:
            return False
        self.views.remove(view)
        destination_id = move_to_view_id if self.get_view(move_to_view_id) else self.views[0]["id"]
        for component in self.components:
            if component.view == view_id:
                component.view = destination_id
        if self.settings.get("default_view") == view_id:
            self.settings["default_view"] = destination_id
        return True

    # ------------------------------------------------------------------ Palette
    def get_palette_entry(self, key):
        """Gets a palette entry, searching the project palette then component palettes.

        Args:
            key (str): Palette key (without "@").

        Returns:
            dict or None: Palette entry.
        """
        key = str(key or "").lstrip(constants.PALETTE_PREFIX)
        for entry in self.palette:
            if entry.get("key") == key:
                return entry
        for component in self.components:
            for entry in component.palette:
                if entry.get("key") == key:
                    return entry
        return None

    def resolve_color(self, value, fallback=constants.COLOR_TRANSPARENT):
        """Resolves a color value that may reference the palette.

        Args:
            value (str): "#RRGGBB", "#RRGGBBAA" or "@key".
            fallback (str, optional): Color used for empty or unknown values.

        Returns:
            str: Hex color.
        """
        value = str(value or "")
        if value.startswith(constants.PALETTE_PREFIX):
            entry = self.get_palette_entry(value)
            return entry.get("color", fallback) if entry else fallback
        return value or fallback

    def get_palette_pairs(self):
        """Gets mirror pairs from the palette.

        Returns:
            dict: Palette key -> mirrored palette key.
        """
        pairs = {}
        for entry in self.palette:
            if entry.get("mirror"):
                pairs[entry["key"]] = entry["mirror"]
        return pairs

    def get_unique_palette_key(self, base_key):
        """Builds a palette key that is not used yet.

        Args:
            base_key (str): Requested key.

        Returns:
            str: Unique key.
        """
        base_key = (base_key or "color").strip().lower().replace(" ", "-")
        existing_keys = {entry.get("key") for entry in self.palette}
        if base_key not in existing_keys:
            return base_key
        counter = 1
        while f"{base_key}-{counter}" in existing_keys:
            counter += 1
        return f"{base_key}-{counter}"

    # ------------------------------------------------------------------ Layers
    def find_layer(self, layer_key):
        """Finds a layer by id or name.

        Args:
            layer_key (str): Layer id or name.

        Returns:
            dict or None: Layer data.
        """
        for layer in self.layers:
            if layer["id"] == layer_key:
                return layer
        for layer in self.layers:
            if layer["name"] == layer_key:
                return layer
        return None

    def add_layer(self, name):
        """Adds a layer, reusing an existing layer with the same name.

        Args:
            name (str): Layer name.

        Returns:
            dict: Layer data.
        """
        existing_layer = self.find_layer(name)
        if existing_layer:
            return existing_layer
        layer = build_layer(name)
        self.layers.append(layer)
        return layer

    def remove_layer(self, layer_id):
        """Removes a layer and clears it from local elements.

        Args:
            layer_id (str): Layer id.

        Returns:
            bool: True when removed.
        """
        layer = self.find_layer(layer_id)
        if not layer:
            return False
        self.layers.remove(layer)
        for component in self.components:
            if not component.is_editable():
                continue
            for element in component.elements:
                if element.layer == layer["id"]:
                    element.layer = ""
        return True

    # ------------------------------------------------------------------ Components
    def find_component(self, component_key):
        """Finds a component by id or name.

        Args:
            component_key (str): Component id or name.

        Returns:
            PickerComponent or None: Found component.
        """
        for component in self.components:
            if component.id == component_key:
                return component
        for component in self.components:
            if component.name == component_key:
                return component
        return None

    def add_component(self, component, index=None):
        """Adds a component.

        Args:
            component (PickerComponent): Component to add.
            index (int, optional): Insert position (drawing order). Appends when omitted.

        Returns:
            PickerComponent: Added component.
        """
        if not self.get_view(component.view) and self.views:
            component.view = self.get_default_view_id()
        if index is None or index >= len(self.components):
            self.components.append(component)
        else:
            self.components.insert(max(0, index), component)
        return component

    def remove_component(self, component_id):
        """Removes a component.

        Args:
            component_id (str): Component id.

        Returns:
            PickerComponent or None: Removed component.
        """
        component = self.find_component(component_id)
        if component:
            self.components.remove(component)
        return component

    def get_unique_component_name(self, base_name):
        """Builds a component name that is unique in the project.

        Args:
            base_name (str): Requested name.

        Returns:
            str: Unique name.
        """
        base_name = base_name or constants.DEFAULT_COMPONENT_NAME
        existing_names = {component.name for component in self.components}
        if base_name not in existing_names:
            return base_name
        counter = 2
        while f"{base_name} {counter}" in existing_names:
            counter += 1
        return f"{base_name} {counter}"

    def get_first_editable_component(self, view_id=None):
        """Gets the first local component, optionally on a specific view.

        Args:
            view_id (str, optional): View filter.

        Returns:
            PickerComponent or None: Local component.
        """
        for component in self.components:
            if component.is_editable() and (view_id is None or component.view == view_id):
                return component
        return None

    def iter_effective_elements(self, view_id=None, include_disabled=False):
        """Yields displayed elements with their component.

        Args:
            view_id (str, optional): Only yields elements of this view.
            include_disabled (bool, optional): Includes disabled components.

        Yields:
            tuple: (PickerComponent, PickerElement)
        """
        mirror_rules = self.settings.get("mirror_rules") or []
        mirror_axis = float(self.settings.get("mirror_axis") or 0.0)
        palette_pairs = self.get_palette_pairs()
        for component in self.components:
            if not component.enabled and not include_disabled:
                continue
            if view_id is not None and component.view != view_id:
                continue
            for element in component.get_effective_elements(mirror_rules, mirror_axis, palette_pairs):
                yield component, element

    def find_element(self, element_path):
        """Finds a displayed element using "component/element" (names or ids) or an element id.

        Args:
            element_path (str): Element address.

        Returns:
            tuple: (PickerComponent, PickerElement), or (None, None) when not found.
        """
        element_path = str(element_path or "")
        if constants.ELEMENT_PATH_SEPARATOR in element_path:
            component_key, element_key = element_path.split(constants.ELEMENT_PATH_SEPARATOR, 1)
            component = self.find_component(component_key)
            if component:
                for _, element in self.iter_effective_elements(include_disabled=True):
                    if _ is component and (element.id == element_key or element.name == element_key):
                        return component, element
            return None, None
        for component, element in self.iter_effective_elements(include_disabled=True):
            if element.id == element_path:
                return component, element
        for component, element in self.iter_effective_elements(include_disabled=True):
            if element.name and element.name == element_path:
                return component, element
        return None, None

    def get_all_target_names(self, include_disabled=False):
        """Gets every unique target name used by displayed elements.

        Args:
            include_disabled (bool, optional): Includes disabled components.

        Returns:
            list: Target names in order of appearance.
        """
        target_names = []
        seen_names = set()
        for _, element in self.iter_effective_elements(include_disabled=include_disabled):
            for target in element.targets:
                if target not in seen_names:
                    seen_names.add(target)
                    target_names.append(target)
        return target_names

    # ------------------------------------------------------------------ Serialization
    def to_dict(self, include_cache=False):
        """Serializes the project.

        Args:
            include_cache (bool, optional): Embeds linked component content as fallback caches.

        Returns:
            dict: JSON-compatible project data.
        """
        return {
            "type": constants.DATA_TYPE_PROJECT,
            "schema": constants.SCHEMA_VERSION,
            "id": self.id,
            "name": self.name,
            "settings": copy.deepcopy(self.settings),
            "palette": copy.deepcopy(self.palette),
            "views": copy.deepcopy(self.views),
            "layers": copy.deepcopy(self.layers),
            "components": [component.to_dict(include_cache=include_cache) for component in self.components],
            "menu_actions": [action.to_dict() for action in self.menu_actions],
        }

    @classmethod
    def from_dict(cls, data):
        """Creates a project from serialized data. Linked components keep only their caches.

        Args:
            data (dict): Project data (already migrated to the current schema).

        Returns:
            PickerProject: New project.
        """
        data = data or {}
        project = cls(name=data.get("name") or "Untitled Picker", project_id=data.get("id"), create_defaults=False)
        settings = get_default_settings()
        settings.update(copy.deepcopy(data.get("settings") or {}))
        project.settings = settings
        project.palette = [dict(entry) for entry in data.get("palette") or [] if isinstance(entry, dict)]
        project.views = [dict(view) for view in data.get("views") or [] if isinstance(view, dict) and view.get("id")]
        if not project.views:
            project.views = [build_view(view_id=constants.DEFAULT_VIEW_ID)]
        project.layers = [dict(layer) for layer in data.get("layers") or [] if isinstance(layer, dict)]
        project.components = [PickerComponent.from_dict(item) for item in data.get("components") or []]
        project.menu_actions = [PickerAction.from_dict(item) for item in data.get("menu_actions") or []]
        return project

    def duplicate(self):
        """Creates a deep copy with the same ids.

        Returns:
            PickerProject: Copy of the project, including linked caches and runtime file path.
        """
        project = PickerProject.from_dict(self.to_dict(include_cache=True))
        project.file_path = self.file_path
        for original_component, copied_component in zip(self.components, project.components):
            copied_component.resolved_path = original_component.resolved_path
            copied_component.load_error = original_component.load_error
            copied_component.loaded_from_cache = original_component.loaded_from_cache
        return project
