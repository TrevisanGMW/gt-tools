"""
Control Picker Edit Operations

Pure editing helpers used by the edit controller: applying inspector values, building buttons from
selected controls, search and replace, palette/view/layer updates and mirrored copies.
No Maya or Qt imports so these functions can be unit tested.
"""

import copy
import re

from gt.core.control_picker import picker_actions
from gt.core.control_picker import picker_component
from gt.core.control_picker import picker_constants as core_constants
from gt.core.control_picker import picker_geometry
from gt.core.control_picker.picker_element import PickerElement
from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker.control_picker_model import make_element_key

LEFT_PATTERNS = [r"^L_", r"^l_", r"_L_", r"_l_", r"_L$", r"_l$", r"^left", r"^Left", r"_left", r"_Left"]
RIGHT_PATTERNS = [r"^R_", r"^r_", r"_R_", r"_r_", r"_R$", r"_r$", r"^right", r"^Right", r"_right", r"_Right"]


# ------------------------------------------------------------------ Element values
def apply_element_value(element, key_path, value):
    """Applies an inspector value to an element.

    Args:
        element (PickerElement): Element to change.
        key_path (str): Attribute or "section.key" path.
        value (object): New value. "actions" accepts PickerAction objects or dictionaries.

    Returns:
        bool: True when the element changed.
    """
    if key_path == "actions":
        new_actions = [
            action if isinstance(action, picker_actions.PickerAction) else picker_actions.PickerAction.from_dict(action)
            for action in value or []
        ]
        element.actions = [picker_actions.PickerAction.from_dict(action.to_dict()) for action in new_actions]
        return True
    if key_path == "targets":
        element.targets = [str(target).strip() for target in value or [] if str(target).strip()]
        return True
    if key_path in ("geometry.width", "geometry.height"):
        value = max(core_constants.MINIMUM_ELEMENT_SIZE, float(value or 0.0))
    if key_path == "parent" and value == element.id:
        return False
    if element.get_value(key_path) == value:
        return False
    return element.set_value(key_path, value)


def apply_values_to_elements(elements, values):
    """Applies several values to several elements.

    Args:
        elements (list): PickerElement objects.
        values (dict): Key paths mapped to values.

    Returns:
        int: Number of elements that changed.
    """
    changed_count = 0
    for element in elements:
        changed = False
        for key_path, value in values.items():
            changed = apply_element_value(element, key_path, value) or changed
        changed_count += int(changed)
    return changed_count


# ------------------------------------------------------------------ Generate from selection
def get_side_palette_value(name):
    """Guesses the side palette color from a control name.

    Args:
        name (str): Control name without namespace.

    Returns:
        str: "@left", "@right" or "@center".
    """
    short_name = str(name or "").split("|")[-1].split(":")[-1]
    if any(re.search(pattern, short_name) for pattern in LEFT_PATTERNS):
        return f"{core_constants.PALETTE_PREFIX}left"
    if any(re.search(pattern, short_name) for pattern in RIGHT_PATTERNS):
        return f"{core_constants.PALETTE_PREFIX}right"
    return f"{core_constants.PALETTE_PREFIX}center"


def build_label(node_name, strip_text):
    """Builds a button label from a control name.

    Args:
        node_name (str): Control name.
        strip_text (str): Comma-separated text removed from the name.

    Returns:
        str: Label.
    """
    label = str(node_name or "").split("|")[-1].split(":")[-1]
    for text in [part.strip() for part in str(strip_text or "").split(",") if part.strip()]:
        label = label.replace(text, "")
    return label.strip("_") or node_name


def _get_projection_bounds(items):
    """Gets the bounds of projected positions and curve points.

    Args:
        items (list): Projected items {"position", "subpaths"}.

    Returns:
        tuple: (center_x, center_y, scale_source) where scale_source is the largest extent.
    """
    points = []
    for item in items:
        points.append(item["position"])
        for subpath in item.get("subpaths") or []:
            points.extend(subpath)
    min_x = min(point[0] for point in points)
    max_x = max(point[0] for point in points)
    min_y = min(point[1] for point in points)
    max_y = max(point[1] for point in points)
    return (min_x + max_x) / 2.0, (min_y + max_y) / 2.0, max(max_x - min_x, max_y - min_y)


def build_elements_from_nodes(items, settings, origin=(0.0, 0.0)):
    """Builds buttons for selected controls.

    Args:
        items (list): Dictionaries {"node" (name without namespace), "position" [x, y] or None,
            "subpaths" (projected curve points) or []}.
        settings (dict): Generate settings (see DEFAULT_GENERATE_SETTINGS).
        origin (tuple, optional): Canvas position of the layout center (camera) or first cell.

    Returns:
        list: PickerElement objects.
    """
    values = dict(constants.DEFAULT_GENERATE_SETTINGS)
    values.update(settings or {})
    button_size = float(values["button_size"])
    elements = []
    if not items:
        return elements
    use_camera = values["layout"] == constants.LAYOUT_CAMERA and all(item.get("position") for item in items)
    if use_camera:
        center_x, center_y, extent = _get_projection_bounds(items)
        scale = float(values["layout_size"]) / extent if extent > 1e-6 else 1.0
    else:
        step = button_size + float(values["spacing"])
        columns = {constants.LAYOUT_ROW: len(items), constants.LAYOUT_COLUMN: 1}.get(
            values["layout"], values["columns"]
        )
        positions = picker_geometry.layout_grid_positions(len(items), columns, step, step, origin=origin)
    for index, item in enumerate(items):
        node_name = item["node"]
        element = PickerElement(kind=core_constants.KIND_BUTTON, name=build_label(node_name, values["strip_suffixes"]))
        element.targets = [node_name]
        element.set_size(button_size, button_size)
        if use_camera:
            position_x = (item["position"][0] - center_x) * scale + origin[0]
            position_y = (item["position"][1] - center_y) * scale + origin[1]
            subpaths = item.get("subpaths") if values["use_curve_shapes"] else []
            if subpaths:
                normalized_subpaths, width, height, shape_center = picker_geometry.normalize_subpaths(subpaths)
                if normalized_subpaths:
                    element.shape = {
                        "type": core_constants.SHAPE_PATH,
                        "radius": core_constants.DEFAULT_CORNER_RADIUS,
                        "source": "",
                        "subpaths": normalized_subpaths,
                    }
                    element.set_size(width * scale, height * scale)
                    position_x = (shape_center[0] - center_x) * scale + origin[0]
                    position_y = (shape_center[1] - center_y) * scale + origin[1]
            element.set_position(position_x, position_y)
        else:
            element.set_position(*positions[index])
        if values["use_labels"]:
            element.text["content"] = element.name
        if values["color_by_side"]:
            element.style["fill"] = get_side_palette_value(node_name)
        elements.append(element)
    return elements


# ------------------------------------------------------------------ Search and replace
def _replace_text(text, search, replace, match_case):
    """Replaces text with optional case-insensitive matching.

    Args:
        text (str): Source text.
        search (str): Search text.
        replace (str): Replacement.
        match_case (bool): Case-sensitive when True.

    Returns:
        str: New text.
    """
    if match_case:
        return text.replace(search, replace)
    return re.sub(re.escape(search), lambda match: replace, text, flags=re.IGNORECASE)


def _build_change(location, old_value, new_value, apply_callback):
    """Builds a change record.

    Args:
        location (str): Readable location.
        old_value (str): Current value.
        new_value (str): New value.
        apply_callback (callable): Applies the change.

    Returns:
        dict: Change record.
    """
    return {"location": location, "old": old_value, "new": new_value, "apply": apply_callback}


def _collect_element_changes(element, location, settings):
    """Collects search and replace changes for one element.

    Args:
        element (PickerElement): Element.
        location (str): Element location label.
        settings (dict): Search settings.

    Returns:
        list: Change records.
    """
    search, replace, match_case = settings["search"], settings["replace"], settings.get("match_case", True)
    fields = set(settings.get("fields") or [])
    changes = []

    def check_value(field_location, value, setter):
        """Adds a change when a value contains the search text.

        Args:
            field_location (str): Location label.
            value (str): Current value.
            setter (callable): Called with the new value.
        """
        value = str(value or "")
        new_value = _replace_text(value, search, replace, match_case)
        if new_value != value:
            changes.append(_build_change(field_location, value, new_value, lambda: setter(new_value)))

    if constants.SEARCH_FIELD_NAMES in fields:
        check_value(f"{location} name", element.name, lambda value: setattr(element, "name", value))
    if constants.SEARCH_FIELD_TEXT in fields:
        check_value(f"{location} text", element.text.get("content"), lambda value: element.text.update(content=value))
    if constants.SEARCH_FIELD_IMAGES in fields:
        check_value(f"{location} image", element.image.get("path"), lambda value: element.image.update(path=value))
    if constants.SEARCH_FIELD_TARGETS in fields:
        for target_index, target in enumerate(element.targets):
            check_value(
                f"{location} target",
                target,
                lambda value, index=target_index: element.targets.__setitem__(index, value),
            )
    for action in element.actions:
        changes.extend(_collect_action_changes(action, f"{location} > {action.get_label()}", settings))
    return changes


def _collect_action_changes(action, location, settings):
    """Collects search and replace changes inside action parameters.

    Args:
        action (PickerAction): Action.
        location (str): Location label.
        settings (dict): Search settings.

    Returns:
        list: Change records.
    """
    search, replace, match_case = settings["search"], settings["replace"], settings.get("match_case", True)
    fields = set(settings.get("fields") or [])
    changes = []
    for key, value in action.parameters.items():
        is_code = key == "code"
        is_target_list = key == "targets"
        if is_code and constants.SEARCH_FIELD_CODE not in fields:
            continue
        if is_target_list and constants.SEARCH_FIELD_TARGETS not in fields:
            continue
        if not is_code and not is_target_list and constants.SEARCH_FIELD_PARAMETERS not in fields:
            continue
        if isinstance(value, str):
            new_value = _replace_text(value, search, replace, match_case)
            if new_value != value:
                changes.append(
                    _build_change(
                        f"{location} {key}",
                        value,
                        new_value,
                        lambda parameter=key, text=new_value: action.parameters.__setitem__(parameter, text),
                    )
                )
        elif isinstance(value, list):
            new_list = [_replace_text(str(item), search, replace, match_case) for item in value]
            if new_list != [str(item) for item in value]:
                changes.append(
                    _build_change(
                        f"{location} {key}",
                        ", ".join(map(str, value)),
                        ", ".join(new_list),
                        lambda parameter=key, items=new_list: action.parameters.__setitem__(parameter, items),
                    )
                )
    return changes


def collect_search_changes(project, settings, element_keys=None, view_id=None):
    """Collects search and replace changes in local components.

    Args:
        project (PickerProject): Project.
        settings (dict): {"search", "replace", "fields", "match_case"}.
        element_keys (list, optional): Limits changes to these element keys.
        view_id (str, optional): Limits changes to one view.

    Returns:
        list: Change records {"location", "old", "new", "apply"}.
    """
    if not settings.get("search"):
        return []
    allowed_keys = set(element_keys) if element_keys is not None else None
    changes = []
    for component in project.components:
        if not component.is_editable() or (view_id and component.view != view_id):
            continue
        for element in component.elements:
            if allowed_keys is not None and make_element_key(component.id, element.id) not in allowed_keys:
                continue
            changes.extend(_collect_element_changes(element, f"{component.name}/{element.get_label()}", settings))
    if allowed_keys is None:
        for action in project.menu_actions:
            changes.extend(_collect_action_changes(action, f"Canvas menu > {action.get_label()}", settings))
    return changes


# ------------------------------------------------------------------ Project collections
def _iter_local_color_sections(project):
    """Yields color dictionaries of local elements.

    Args:
        project (PickerProject): Project.

    Yields:
        tuple: (section dict, key).
    """
    for component in project.components:
        if not component.is_editable():
            continue
        for element in component.elements:
            for key in ("fill", "border", "hover_fill", "selected_fill", "selected_border"):
                yield element.style, key
            yield element.text, "color"


def apply_palette_change(project, new_palette):
    """Replaces the project palette and follows renamed keys in local elements.

    Keys are matched by row order: when the entry at the same position changed key, references are updated.

    Args:
        project (PickerProject): Project.
        new_palette (list): New palette entries.

    Returns:
        dict: Renamed keys (old -> new).
    """
    renamed_keys = {}
    if len(new_palette) == len(project.palette):
        for old_entry, new_entry in zip(project.palette, new_palette):
            if old_entry.get("key") != new_entry.get("key"):
                renamed_keys[old_entry.get("key")] = new_entry.get("key")
    if renamed_keys:
        prefix = core_constants.PALETTE_PREFIX
        for section, key in _iter_local_color_sections(project):
            value = section.get(key) or ""
            if value.startswith(prefix) and value[len(prefix) :] in renamed_keys:
                section[key] = prefix + renamed_keys[value[len(prefix) :]]
        for entry in new_palette:
            if entry.get("mirror") in renamed_keys:
                entry["mirror"] = renamed_keys[entry["mirror"]]
    project.palette = copy.deepcopy(new_palette)
    return renamed_keys


def apply_views_change(project, new_views):
    """Replaces project views, moving components of removed views.

    Args:
        project (PickerProject): Project.
        new_views (list): New view dictionaries (at least one).

    Returns:
        bool: True when applied.
    """
    if not new_views:
        return False
    new_ids = {view["id"] for view in new_views}
    for view in list(project.views):
        if view["id"] not in new_ids:
            project.remove_view(view["id"])
    project.views = copy.deepcopy(new_views)
    for component in project.components:
        if component.view not in new_ids:
            component.view = new_views[0]["id"]
    if project.settings.get("default_view") not in new_ids:
        project.settings["default_view"] = new_views[0]["id"]
    return True


def apply_layers_change(project, new_layers):
    """Replaces project layers, clearing references to removed layers.

    Args:
        project (PickerProject): Project.
        new_layers (list): New layer dictionaries.
    """
    new_ids = {layer["id"] for layer in new_layers}
    for layer in list(project.layers):
        if layer["id"] not in new_ids:
            project.remove_layer(layer["id"])
    project.layers = copy.deepcopy(new_layers)


# ------------------------------------------------------------------ Layout helpers
def build_mirrored_copies(elements, project):
    """Builds mirrored copies of elements (name rules, palette pairs and mirror axis of the project).

    Args:
        elements (list): PickerElement objects.
        project (PickerProject): Project.

    Returns:
        list: New PickerElement objects with fresh ids (parents remapped inside the copied set).
    """
    rules = picker_component.build_bidirectional_rules(project.settings.get("mirror_rules"))
    id_map = {}
    copies = []
    for element in elements:
        element_copy = element.duplicate()
        id_map[element.id] = element_copy.id
        picker_component.mirror_element(
            element_copy,
            axis_x=float(project.settings.get("mirror_axis", 0.0)),
            name_rules=rules,
            palette_pairs=project.get_palette_pairs(),
        )
        copies.append(element_copy)
    for element_copy in copies:
        element_copy.parent = id_map.get(element_copy.parent, element_copy.parent)
    return copies


def move_elements_to(elements, position_x, position_y):
    """Moves elements so their union center lands on a position.

    Args:
        elements (list): PickerElement objects.
        position_x (float): Target center X.
        position_y (float): Target center Y.
    """
    union_rect = picker_geometry.get_union_rect([picker_geometry.get_rect(element.geometry) for element in elements])
    if not union_rect:
        return
    offset_x = position_x - (union_rect[0] + union_rect[2]) / 2.0
    offset_y = position_y - (union_rect[1] + union_rect[3]) / 2.0
    for element in elements:
        element.set_position(element.geometry["x"] + offset_x, element.geometry["y"] + offset_y)


def get_parent_options(component, excluded_ids=None):
    """Gets parent choices for the inspector.

    Args:
        component (PickerComponent): Component.
        excluded_ids (set, optional): Element ids that cannot be parents (the edited elements).

    Returns:
        list: Tuples (element id, label).
    """
    excluded_ids = excluded_ids or set()
    return [(element.id, element.get_label()) for element in component.elements if element.id not in excluded_ids]
