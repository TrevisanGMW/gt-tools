"""
Control Picker Component

A component is a named group of elements. It is either local (stored inside the project) or
linked (loaded from a ``.pickercomp`` file). Linked components are read-only in the editor, but
each instance can be offset, mirrored and have its target names remapped. One "Arm" component
can therefore be used for the left and the right side.

This module never imports Maya or Qt.
"""

import copy

from gt.core.control_picker import picker_constants as constants
from gt.core.control_picker import picker_geometry
from gt.core.control_picker.picker_element import PickerElement, new_id


def apply_remap_rules(text, rules):
    """Applies ordered search/replace rules to a text.

    Each rule is applied once to the original text. The first rule whose search string is found wins,
    so "L_" -> "R_" and "_L_" -> "_R_" do not both apply to the same name.

    Args:
        text (str): Text to remap.
        rules (list): Rules as {"search": str, "replace": str}.

    Returns:
        str: Remapped text.
    """
    text = str(text or "")
    for rule in rules or []:
        search_text = str(rule.get("search", ""))
        if search_text and search_text in text:
            return text.replace(search_text, str(rule.get("replace", "")))
    return text


def build_bidirectional_rules(rules):
    """Builds rules that swap in both directions (L_ <-> R_).

    Args:
        rules (list): One-direction rules as {"search": str, "replace": str}.

    Returns:
        list: Rules including their reversed counterparts.
    """
    bidirectional_rules = []
    for rule in rules or []:
        search_text = str(rule.get("search", ""))
        replace_text = str(rule.get("replace", ""))
        if not search_text:
            continue
        bidirectional_rules.append({"search": search_text, "replace": replace_text})
        if replace_text:
            bidirectional_rules.append({"search": replace_text, "replace": search_text})
    return bidirectional_rules


def mirror_element(element, axis_x=0.0, name_rules=None, palette_pairs=None):
    """Mirrors an element left/right in place.

    Position, custom shapes, text alignment, palette colors and (optionally) names and targets are mirrored.

    Args:
        element (PickerElement): Element to change.
        axis_x (float, optional): Vertical mirror axis.
        name_rules (list, optional): Bidirectional remap rules applied to the name and targets.
        palette_pairs (dict, optional): Palette key pairs, e.g. {"left": "right", "right": "left"}.
    """
    element.geometry["x"] = picker_geometry.mirror_x(element.geometry.get("x", 0.0), axis_x)
    pinned = element.geometry.get("pinned") or ""
    if pinned:
        element.geometry["pinned"] = (
            pinned.replace("left", "__side__").replace("right", "left").replace("__side__", "right")
        )
    if element.shape.get("subpaths"):
        element.shape["subpaths"] = picker_geometry.mirror_subpaths(element.shape["subpaths"], horizontal=True)
    halign = element.text.get("halign", "center")
    element.text["halign"] = {"left": "right", "right": "left"}.get(halign, halign)
    if palette_pairs:
        for section_name, key in (("style", "fill"), ("style", "border"), ("style", "hover_fill"), ("text", "color")):
            section = getattr(element, section_name)
            value = section.get(key) or ""
            if value.startswith(constants.PALETTE_PREFIX):
                palette_key = value[len(constants.PALETTE_PREFIX) :]
                if palette_pairs.get(palette_key):
                    section[key] = constants.PALETTE_PREFIX + palette_pairs[palette_key]
    if name_rules:
        element.name = apply_remap_rules(element.name, name_rules)
        element.targets = [apply_remap_rules(target, name_rules) for target in element.targets]
        content = element.text.get("content") or ""
        element.text["content"] = apply_remap_rules(content, name_rules)


class PickerComponent:
    """Named group of elements, local or linked from a file."""

    def __init__(self, name=constants.DEFAULT_COMPONENT_NAME, source=constants.SOURCE_LOCAL, component_id=None):
        """Initializes a component.

        Args:
            name (str, optional): Display name.
            source (str, optional): "local" or "linked".
            component_id (str, optional): Stable identifier.
        """
        self.id = component_id or new_id()
        self.name = name or constants.DEFAULT_COMPONENT_NAME
        self.source = source if source in constants.COMPONENT_SOURCES else constants.SOURCE_LOCAL
        self.path = ""
        self.view = constants.DEFAULT_VIEW_ID
        self.enabled = True
        self.start_hidden = False
        self.outliner_color = ""
        self.offset = [0.0, 0.0]
        self.mirror = False
        self.mirror_names = True
        self.remap = []
        self.elements = []
        self.palette = []
        self.variables = {}
        # Runtime-only state for linked components
        self.resolved_path = ""
        self.load_error = ""
        self.loaded_from_cache = False

    # ------------------------------------------------------------------ State
    def is_linked(self):
        """Checks whether the component is linked from a file.

        Returns:
            bool: True for linked components.
        """
        return self.source == constants.SOURCE_LINKED

    def is_editable(self):
        """Checks whether elements can be edited directly.

        Returns:
            bool: True for local components.
        """
        return not self.is_linked()

    def has_instance_transform(self):
        """Checks whether the instance changes the stored elements (offset, mirror or remap).

        Returns:
            bool: True when effective elements differ from stored ones.
        """
        return bool(self.offset[0] or self.offset[1] or self.mirror or self.remap)

    # ------------------------------------------------------------------ Elements
    def find_element(self, element_key):
        """Finds a stored element by id or name.

        Args:
            element_key (str): Element id or name.

        Returns:
            PickerElement or None: Found element.
        """
        for element in self.elements:
            if element.id == element_key:
                return element
        for element in self.elements:
            if element.name and element.name == element_key:
                return element
        return None

    def add_element(self, element, index=None):
        """Adds an element.

        Args:
            element (PickerElement): Element to add.
            index (int, optional): Insert position (z-order). Appends on top when omitted.

        Returns:
            PickerElement: Added element.
        """
        if index is None or index >= len(self.elements):
            self.elements.append(element)
        else:
            self.elements.insert(max(0, index), element)
        return element

    def remove_element(self, element_id):
        """Removes an element and clears parent links pointing to it.

        Args:
            element_id (str): Element id.

        Returns:
            PickerElement or None: Removed element.
        """
        element = self.find_element(element_id)
        if not element:
            return None
        self.elements.remove(element)
        for other_element in self.elements:
            if other_element.parent == element_id:
                other_element.parent = element.parent
        return element

    def get_children(self, element_id):
        """Gets direct child elements.

        Args:
            element_id (str): Parent element id.

        Returns:
            list: Child elements.
        """
        return [element for element in self.elements if element.parent == element_id]

    def get_descendants(self, element_id, include_self=False):
        """Gets every descendant element in depth-first order. Cycles are ignored.

        Args:
            element_id (str): Root element id.
            include_self (bool, optional): Includes the root element first when True.

        Returns:
            list: Elements.
        """
        descendants = []
        visited_ids = set()
        root_element = self.find_element(element_id)
        if include_self and root_element:
            descendants.append(root_element)
            visited_ids.add(root_element.id)
        pending_ids = [element_id]
        while pending_ids:
            current_id = pending_ids.pop(0)
            for child in self.get_children(current_id):
                if child.id in visited_ids:
                    continue
                visited_ids.add(child.id)
                descendants.append(child)
                pending_ids.append(child.id)
        return descendants

    def would_create_cycle(self, element_id, parent_id):
        """Checks whether parenting an element would create a cycle.

        Args:
            element_id (str): Child element id.
            parent_id (str): Proposed parent id.

        Returns:
            bool: True when the parent is the element itself or one of its descendants.
        """
        if not parent_id:
            return False
        if parent_id == element_id:
            return True
        return parent_id in [element.id for element in self.get_descendants(element_id)]

    def move_element(self, element_id, new_index):
        """Changes an element's z-order index.

        Args:
            element_id (str): Element id.
            new_index (int): New index (0 is the bottom).

        Returns:
            bool: True when the element moved.
        """
        element = self.find_element(element_id)
        if not element:
            return False
        current_index = self.elements.index(element)
        new_index = max(0, min(len(self.elements) - 1, int(new_index)))
        if new_index == current_index:
            return False
        self.elements.pop(current_index)
        self.elements.insert(new_index, element)
        return True

    def move_elements(self, element_ids, direction):
        """Moves elements one step, or to the top or bottom of the list (outliner order).

        Args:
            element_ids (list): Element ids to move. Their relative order is kept.
            direction (str): "up", "down", "top" or "bottom".

        Returns:
            bool: True when the order changed.
        """
        moving_ids = [element.id for element in self.elements if element.id in set(element_ids or [])]
        if not moving_ids:
            return False
        original_ids = [element.id for element in self.elements]
        if direction in ("top", "bottom"):
            moving = [element for element in self.elements if element.id in moving_ids]
            staying = [element for element in self.elements if element.id not in moving_ids]
            self.elements = moving + staying if direction == "top" else staying + moving
        else:
            step = -1 if direction == "up" else 1
            indices = [index for index, element in enumerate(self.elements) if element.id in moving_ids]
            for index in indices if step < 0 else reversed(indices):
                new_index = index + step
                if not 0 <= new_index < len(self.elements) or self.elements[new_index].id in moving_ids:
                    continue
                self.elements[index], self.elements[new_index] = self.elements[new_index], self.elements[index]
        return [element.id for element in self.elements] != original_ids

    def sort_elements(self, sort_key, element_ids=None):
        """Sorts elements (outliner order). Draw order groups keep backgrounds behind, see PickerElement.draw_layer.

        With element ids, only those elements are sorted, inside the slots they already use, so the other
        elements keep their place.

        Args:
            sort_key (str): "x" (left to right, then top), "y" (top to bottom, then left) or "name".
            element_ids (list, optional): Elements to sort. Every element when empty.

        Returns:
            bool: True when the order changed.
        """
        selected_ids = set(element_ids or [element.id for element in self.elements])
        slots = [index for index, element in enumerate(self.elements) if element.id in selected_ids]
        if len(slots) < 2:
            return False

        def get_sort_value(element):
            """Builds the sort value of an element.

            Args:
                element (PickerElement): Element.

            Returns:
                tuple: Sort value.
            """
            position_x = round(float(element.geometry.get("x", 0.0)), 3)
            position_y = round(float(element.geometry.get("y", 0.0)), 3)
            if sort_key == constants.SORT_BY_X:
                return (position_x, position_y, element.get_label().lower())
            if sort_key == constants.SORT_BY_Y:
                return (position_y, position_x, element.get_label().lower())
            return (element.get_label().lower(), position_y, position_x)

        sorted_elements = sorted((self.elements[index] for index in slots), key=get_sort_value)
        changed = False
        for slot_index, element in zip(slots, sorted_elements):
            if self.elements[slot_index] is not element:
                self.elements[slot_index] = element
                changed = True
        return changed

    def get_unique_element_name(self, base_name):
        """Builds an element name that is unique in this component.

        Args:
            base_name (str): Requested name.

        Returns:
            str: Unique name (base name, then base_name1, base_name2, ...).
        """
        base_name = base_name or "element"
        existing_names = {element.name for element in self.elements}
        if base_name not in existing_names:
            return base_name
        counter = 1
        while f"{base_name}{counter}" in existing_names:
            counter += 1
        return f"{base_name}{counter}"

    def get_effective_elements(self, mirror_rules=None, mirror_axis=0.0, palette_pairs=None):
        """Builds the elements as they are displayed (offset, mirror and remap applied).

        Stored elements are never modified. Ids are kept so the UI can map displayed items back.

        Args:
            mirror_rules (list, optional): Project mirror rules used when "mirror names" is on.
            mirror_axis (float, optional): Project mirror axis X.
            palette_pairs (dict, optional): Palette mirror pairs.

        Returns:
            list: PickerElement copies.
        """
        if not self.has_instance_transform():
            return list(self.elements)
        effective_elements = []
        name_rules = list(self.remap)
        for element in self.elements:
            element_copy = element.duplicate(keep_id=True)
            if self.mirror:
                bidirectional_rules = build_bidirectional_rules(mirror_rules) if self.mirror_names else []
                mirror_element(
                    element_copy,
                    axis_x=mirror_axis,
                    name_rules=bidirectional_rules,
                    palette_pairs=palette_pairs,
                )
            if name_rules:
                element_copy.name = apply_remap_rules(element_copy.name, name_rules)
                element_copy.targets = [apply_remap_rules(target, name_rules) for target in element_copy.targets]
            element_copy.geometry["x"] = float(element_copy.geometry.get("x", 0.0)) + float(self.offset[0])
            element_copy.geometry["y"] = float(element_copy.geometry.get("y", 0.0)) + float(self.offset[1])
            effective_elements.append(element_copy)
        return effective_elements

    def make_local(self):
        """Turns a linked component into a local one, keeping its current elements."""
        self.source = constants.SOURCE_LOCAL
        self.path = ""
        self.resolved_path = ""
        self.load_error = ""
        self.loaded_from_cache = False

    # ------------------------------------------------------------------ Serialization
    def to_dict(self, include_cache=False):
        """Serializes the component for a project.

        Linked components store only their link and instance settings, unless include_cache is True
        (used for scene snapshots so the picker keeps working without the component file).

        Args:
            include_cache (bool, optional): Stores linked elements as a fallback cache.

        Returns:
            dict: JSON-compatible data.
        """
        data = {
            "id": self.id,
            "name": self.name,
            "source": self.source,
            "view": self.view,
            "enabled": self.enabled,
            "start_hidden": self.start_hidden,
            "outliner_color": self.outliner_color,
            "offset": list(self.offset),
            "mirror": self.mirror,
            "mirror_names": self.mirror_names,
            "remap": copy.deepcopy(self.remap),
        }
        if self.is_linked():
            data["path"] = self.path
            if include_cache:
                data["cache"] = self.to_component_file_dict()
        else:
            data["elements"] = [element.to_dict() for element in self.elements]
        return data

    @classmethod
    def from_dict(cls, data):
        """Creates a component from project data. Linked elements are loaded separately.

        Args:
            data (dict): Component data.

        Returns:
            PickerComponent: New component.
        """
        data = data or {}
        component = cls(
            name=data.get("name", constants.DEFAULT_COMPONENT_NAME),
            source=data.get("source", constants.SOURCE_LOCAL),
            component_id=data.get("id"),
        )
        component.view = data.get("view") or constants.DEFAULT_VIEW_ID
        component.enabled = bool(data.get("enabled", True))
        component.start_hidden = bool(data.get("start_hidden", False))
        component.outliner_color = str(data.get("outliner_color") or "")
        offset = list(data.get("offset") or [0.0, 0.0]) + [0.0, 0.0]
        component.offset = [float(offset[0]), float(offset[1])]
        component.mirror = bool(data.get("mirror", False))
        component.mirror_names = bool(data.get("mirror_names", True))
        component.remap = [dict(rule) for rule in data.get("remap") or [] if isinstance(rule, dict)]
        if component.is_linked():
            component.path = data.get("path") or ""
            cache_data = data.get("cache")
            if isinstance(cache_data, dict):
                component.load_component_file_dict(cache_data)
                component.loaded_from_cache = True
        else:
            component.elements = [PickerElement.from_dict(item) for item in data.get("elements") or []]
        return component

    def to_component_file_dict(self):
        """Serializes the component content for a ``.pickercomp`` file.

        Returns:
            dict: JSON-compatible data.
        """
        return {
            "type": constants.DATA_TYPE_COMPONENT,
            "schema": constants.SCHEMA_VERSION,
            "name": self.name,
            "elements": [element.to_dict() for element in self.elements],
            "palette": copy.deepcopy(self.palette),
            "variables": copy.deepcopy(self.variables),
        }

    def load_component_file_dict(self, data):
        """Loads content from ``.pickercomp`` data, keeping the instance settings.

        Args:
            data (dict): Component file data.
        """
        data = data or {}
        self.elements = [PickerElement.from_dict(item) for item in data.get("elements") or []]
        self.palette = [dict(entry) for entry in data.get("palette") or [] if isinstance(entry, dict)]
        self.variables = dict(data.get("variables") or {})
        self.load_error = ""
        self.loaded_from_cache = False

    def duplicate(self):
        """Creates a copy with fresh component and element ids (parents are remapped).

        Returns:
            PickerComponent: Copy.
        """
        component = PickerComponent.from_dict(self.to_dict(include_cache=True))
        component.id = new_id()
        component.loaded_from_cache = self.loaded_from_cache
        component.palette = copy.deepcopy(self.palette)
        component.variables = copy.deepcopy(self.variables)
        if component.is_editable():
            id_map = {}
            for element in component.elements:
                old_id = element.id
                element.id = new_id()
                id_map[old_id] = element.id
                for action in element.actions:
                    action.id = new_id()
            for element in component.elements:
                element.parent = id_map.get(element.parent, "")
        return component
