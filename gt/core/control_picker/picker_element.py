"""
Control Picker Element

Pure data class describing one picker element (button, label or image).
This module never imports Maya or Qt.
"""

import copy
import uuid

from gt.core.control_picker import picker_constants as constants


def new_id():
    """Generates a new stable identifier.

    Returns:
        str: UUID4 string.
    """
    return str(uuid.uuid4())


def get_default_geometry(kind=constants.KIND_BUTTON):
    """Gets default center-based geometry for an element kind.

    Args:
        kind (str, optional): Element kind.

    Returns:
        dict: Geometry dictionary.
    """
    size_by_kind = {
        constants.KIND_BUTTON: constants.DEFAULT_BUTTON_SIZE,
        constants.KIND_LABEL: constants.DEFAULT_LABEL_SIZE,
        constants.KIND_IMAGE: constants.DEFAULT_IMAGE_SIZE,
    }
    width, height = size_by_kind.get(kind, constants.DEFAULT_BUTTON_SIZE)
    return {"x": 0.0, "y": 0.0, "width": width, "height": height, "pinned": constants.PIN_NONE}


def get_default_shape(kind=constants.KIND_BUTTON):
    """Gets the default shape for an element kind.

    Args:
        kind (str, optional): Element kind.

    Returns:
        dict: Shape dictionary.
    """
    shape_type = constants.SHAPE_ROUNDED if kind == constants.KIND_BUTTON else constants.SHAPE_RECT
    return {"type": shape_type, "radius": constants.DEFAULT_CORNER_RADIUS, "source": "", "subpaths": []}


def get_default_style(kind=constants.KIND_BUTTON):
    """Gets the default style for an element kind.

    Hover, pressed and selected colors are derived automatically when the override values are empty.

    Args:
        kind (str, optional): Element kind.

    Returns:
        dict: Style dictionary.
    """
    if kind == constants.KIND_BUTTON:
        fill_color = constants.DEFAULT_BUTTON_FILL
        border_color = constants.DEFAULT_BORDER_COLOR
        border_width = constants.DEFAULT_BORDER_WIDTH
    else:
        fill_color = constants.COLOR_TRANSPARENT
        border_color = constants.COLOR_TRANSPARENT
        border_width = 0.0
    return {
        "fill": fill_color,
        "border": border_color,
        "border_width": border_width,
        "opacity": 1.0,
        "hover_fill": "",
        "selected_fill": "",
        "selected_border": "",
    }


def get_default_text(kind=constants.KIND_BUTTON):
    """Gets default text settings for an element kind.

    Args:
        kind (str, optional): Element kind.

    Returns:
        dict: Text dictionary.
    """
    is_label = kind == constants.KIND_LABEL
    return {
        "content": "Label" if is_label else "",
        "size": 14 if is_label else constants.DEFAULT_TEXT_SIZE,
        "bold": is_label,
        "italic": False,
        "color": constants.DEFAULT_LABEL_TEXT_COLOR if is_label else "@text-dark",
        "halign": "center",
        "valign": "center",
    }


def get_default_image():
    """Gets default image settings.

    Returns:
        dict: Image dictionary.
    """
    return {"path": "", "mode": constants.IMAGE_FIT, "opacity": 1.0}


class PickerElement:
    """One interactive or decorative item drawn on a picker view."""

    SECTIONS = ("geometry", "shape", "style", "text", "image")

    def __init__(self, kind=constants.KIND_BUTTON, name="", element_id=None):
        """Initializes an element with defaults for its kind.

        Args:
            kind (str, optional): Element kind (button, label or image).
            name (str, optional): Element name, unique inside its component.
            element_id (str, optional): Stable identifier. A new one is generated when omitted.
        """
        self.id = element_id or new_id()
        self.kind = kind if kind in constants.ELEMENT_KINDS else constants.KIND_BUTTON
        self.name = name or ""
        self.geometry = get_default_geometry(self.kind)
        self.shape = get_default_shape(self.kind)
        self.style = get_default_style(self.kind)
        self.text = get_default_text(self.kind)
        self.image = get_default_image()
        self.targets = []
        self.actions = []
        self.parent = ""
        self.layer = ""
        self.tooltip = ""
        self.interactive = self.kind != constants.KIND_IMAGE
        self.locked = False
        self.draw_layer = constants.DRAW_LAYER_NORMAL
        self.outliner_color = ""

    # ------------------------------------------------------------------ Properties
    def is_button(self):
        """Checks whether the element is a button.

        Returns:
            bool: True for buttons.
        """
        return self.kind == constants.KIND_BUTTON

    def get_label(self):
        """Gets a readable label for lists and messages.

        Returns:
            str: Name, text content, first target or kind label.
        """
        if self.name:
            return self.name
        if self.text.get("content"):
            return str(self.text.get("content"))
        if self.targets:
            return str(self.targets[0])
        return constants.ELEMENT_KIND_LABELS.get(self.kind, "Element")

    def get_value(self, key_path, default=None):
        """Gets a value using a dotted path such as ``style.fill``.

        Args:
            key_path (str): Attribute name or "section.key" path.
            default (object, optional): Value returned when the path is unknown.

        Returns:
            object: Stored value.
        """
        if "." not in key_path:
            return getattr(self, key_path, default)
        section_name, key = key_path.split(".", 1)
        section = getattr(self, section_name, None)
        if not isinstance(section, dict):
            return default
        return section.get(key, default)

    def set_value(self, key_path, value):
        """Sets a value using a dotted path such as ``style.fill``.

        Args:
            key_path (str): Attribute name or "section.key" path.
            value (object): New value (stored as a deep copy).

        Returns:
            bool: True when the path exists and was set.
        """
        value = copy.deepcopy(value)
        if "." not in key_path:
            if not hasattr(self, key_path) or key_path == "id":
                return False
            setattr(self, key_path, value)
            return True
        section_name, key = key_path.split(".", 1)
        section = getattr(self, section_name, None)
        if not isinstance(section, dict):
            return False
        section[key] = value
        return True

    def set_position(self, position_x, position_y):
        """Sets the element center.

        Args:
            position_x (float): Center X.
            position_y (float): Center Y.
        """
        self.geometry["x"] = float(position_x)
        self.geometry["y"] = float(position_y)

    def set_size(self, width, height):
        """Sets the element size, never below the minimum size.

        Args:
            width (float): New width.
            height (float): New height.
        """
        self.geometry["width"] = max(constants.MINIMUM_ELEMENT_SIZE, float(width))
        self.geometry["height"] = max(constants.MINIMUM_ELEMENT_SIZE, float(height))

    def get_draw_rank(self):
        """Gets the draw order group rank (background 0, normal 1, foreground 2).

        Returns:
            int: Rank used before the component order when drawing.
        """
        return constants.DRAW_LAYER_RANKS.get(self.draw_layer, 1)

    def get_actions_for_trigger(self, event, modifiers=None):
        """Gets enabled actions matching a trigger event and modifiers.

        Args:
            event (str): Trigger event (click, double_click or menu).
            modifiers (dict, optional): Pressed modifiers {"shift": bool, "ctrl": bool, "alt": bool}.

        Returns:
            list: Matching PickerAction objects.
        """
        return [action for action in self.actions if action.matches_trigger(event, modifiers)]

    # ------------------------------------------------------------------ Serialization
    def to_dict(self):
        """Serializes the element.

        Returns:
            dict: JSON-compatible element data.
        """
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "geometry": copy.deepcopy(self.geometry),
            "shape": copy.deepcopy(self.shape),
            "style": copy.deepcopy(self.style),
            "text": copy.deepcopy(self.text),
            "image": copy.deepcopy(self.image),
            "targets": list(self.targets),
            "actions": [action.to_dict() for action in self.actions],
            "parent": self.parent,
            "layer": self.layer,
            "tooltip": self.tooltip,
            "interactive": self.interactive,
            "locked": self.locked,
            "draw_layer": self.draw_layer,
            "outliner_color": self.outliner_color,
        }

    @classmethod
    def from_dict(cls, data):
        """Creates an element from serialized data, filling missing values with defaults.

        Args:
            data (dict): Element data.

        Returns:
            PickerElement: New element.
        """
        from gt.core.control_picker import picker_actions

        data = data or {}
        element = cls(
            kind=data.get("kind", constants.KIND_BUTTON), name=data.get("name", ""), element_id=data.get("id")
        )
        for section_name in cls.SECTIONS:
            section_data = data.get(section_name)
            if isinstance(section_data, dict):
                getattr(element, section_name).update(copy.deepcopy(section_data))
        element.targets = [str(target) for target in data.get("targets") or [] if str(target).strip()]
        element.actions = [picker_actions.PickerAction.from_dict(item) for item in data.get("actions") or []]
        element.parent = data.get("parent") or ""
        element.layer = data.get("layer") or ""
        element.tooltip = data.get("tooltip") or ""
        element.interactive = bool(data.get("interactive", element.kind != constants.KIND_IMAGE))
        element.locked = bool(data.get("locked", False))
        draw_layer = data.get("draw_layer") or constants.DRAW_LAYER_NORMAL
        element.draw_layer = draw_layer if draw_layer in constants.DRAW_LAYERS else constants.DRAW_LAYER_NORMAL
        element.outliner_color = str(data.get("outliner_color") or "")
        return element

    def duplicate(self, keep_id=False):
        """Creates a deep copy of the element.

        Args:
            keep_id (bool, optional): Keeps the same id when True. Action ids are always renewed
                unless keep_id is True.

        Returns:
            PickerElement: Copy of the element.
        """
        element = PickerElement.from_dict(self.to_dict())
        if not keep_id:
            element.id = new_id()
            for action in element.actions:
                action.id = new_id()
        return element
