"""
Control Picker Actions

Action data, the pluggable action-type registry, the execution context and the runner.
Actions are what a picker element does when clicked or picked from its right-click menu.

The module is importable outside Maya. Maya is only imported lazily when an action runs.
"""

import copy
import linecache
import logging
import os
import traceback

from gt.core.control_picker import picker_constants as constants

logger = logging.getLogger(__name__)

STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped"


def _new_id():
    """Generates a new action identifier.

    Returns:
        str: UUID4 string.
    """
    from gt.core.control_picker.picker_element import new_id

    return new_id()


def get_default_trigger(event=constants.TRIGGER_MENU):
    """Builds a trigger dictionary.

    Args:
        event (str, optional): Trigger event.

    Returns:
        dict: Trigger with event and modifier flags.
    """
    trigger = {"event": event if event in constants.ACTION_TRIGGERS else constants.TRIGGER_MENU}
    for modifier in constants.MODIFIER_KEYS:
        trigger[modifier] = False
    return trigger


def describe_trigger(trigger):
    """Builds a short readable trigger description, such as "Shift+Click".

    Args:
        trigger (dict): Trigger dictionary.

    Returns:
        str: Readable description.
    """
    trigger = trigger or {}
    event = trigger.get("event", constants.TRIGGER_MENU)
    event_label = constants.ACTION_TRIGGER_LABELS.get(event, event)
    if event == constants.TRIGGER_MENU:
        return event_label
    modifier_labels = [modifier.capitalize() for modifier in constants.MODIFIER_KEYS if trigger.get(modifier)]
    return "+".join(modifier_labels + [event_label])


class PickerAction:
    """Serializable description of one action attached to an element or to the canvas menu."""

    def __init__(
        self,
        action_type=constants.ACTION_RUN_PYTHON,
        label="",
        trigger=None,
        parameters=None,
        enabled=True,
        undo=constants.UNDO_SINGLE_CHUNK,
        deferred=False,
        action_id=None,
    ):
        """Initializes an action.

        Args:
            action_type (str, optional): Registered action type key.
            label (str, optional): User-facing label (menu caption).
            trigger (dict, optional): Trigger dictionary. Defaults to a right-click menu entry.
            parameters (dict, optional): Type-specific parameters. Missing keys use the type defaults.
            enabled (bool, optional): Disabled actions never run and are hidden from menus.
            undo (str, optional): Undo mode (default or single_chunk).
            deferred (bool, optional): Runs the action after Maya is idle when True.
            action_id (str, optional): Stable identifier.
        """
        self.id = action_id or _new_id()
        self.type = action_type
        self.label = label or ""
        self.trigger = get_default_trigger()
        self.trigger.update(copy.deepcopy(trigger or {}))
        action_type_object = get_action_type(action_type)
        self.parameters = action_type_object.get_default_parameters() if action_type_object else {}
        self.parameters.update(copy.deepcopy(parameters or {}))
        self.enabled = bool(enabled)
        self.undo = undo if undo in constants.UNDO_MODES else constants.UNDO_SINGLE_CHUNK
        self.deferred = bool(deferred)

    def get_label(self):
        """Gets the label, falling back to the action type label.

        Returns:
            str: Display label.
        """
        if self.label:
            return self.label
        action_type_object = get_action_type(self.type)
        return action_type_object.label if action_type_object else self.type

    def matches_trigger(self, event, modifiers=None):
        """Checks whether the action reacts to an event with the given modifiers.

        Args:
            event (str): Trigger event.
            modifiers (dict, optional): Pressed modifiers.

        Returns:
            bool: True when the action is enabled and the trigger matches.
        """
        if not self.enabled or self.trigger.get("event") != event:
            return False
        if event == constants.TRIGGER_MENU:
            return True
        modifiers = modifiers or {}
        return all(bool(self.trigger.get(key)) == bool(modifiers.get(key)) for key in constants.MODIFIER_KEYS)

    def to_dict(self):
        """Serializes the action.

        Returns:
            dict: JSON-compatible action data.
        """
        return {
            "id": self.id,
            "type": self.type,
            "label": self.label,
            "trigger": copy.deepcopy(self.trigger),
            "parameters": copy.deepcopy(self.parameters),
            "enabled": self.enabled,
            "undo": self.undo,
            "deferred": self.deferred,
        }

    @classmethod
    def from_dict(cls, data):
        """Creates an action from serialized data.

        Args:
            data (dict): Action data.

        Returns:
            PickerAction: New action.
        """
        data = data or {}
        return cls(
            action_type=data.get("type", constants.ACTION_RUN_PYTHON),
            label=data.get("label", ""),
            trigger=data.get("trigger"),
            parameters=data.get("parameters"),
            enabled=data.get("enabled", True),
            undo=data.get("undo", constants.UNDO_SINGLE_CHUNK),
            deferred=data.get("deferred", False),
            action_id=data.get("id"),
        )

    def duplicate(self):
        """Copies the action with a fresh id.

        Returns:
            PickerAction: Copy of the action.
        """
        action = PickerAction.from_dict(self.to_dict())
        action.id = _new_id()
        return action


# ------------------------------------------------------------------ Parameter specs
def build_parameter_spec(key, label, value_type, default=None, tooltip="", options=None):
    """Builds a parameter description used to validate values and build editors.

    Args:
        key (str): Parameter key.
        label (str): User-facing label.
        value_type (str): One of str, bool, int, float, enum, code, path, list, attribute.
        default (object, optional): Default value.
        tooltip (str, optional): Tooltip text.
        options (list, optional): Allowed values for "enum" parameters as (value, label) tuples.

    Returns:
        dict: Parameter specification.
    """
    return {
        "key": key,
        "label": label,
        "type": value_type,
        "default": copy.deepcopy(default),
        "tooltip": tooltip,
        "options": list(options or []),
    }


TARGETS_PARAMETER = build_parameter_spec(
    "targets",
    "Override Targets",
    "list",
    default=[],
    tooltip=(
        "Leave empty to use the element targets.\n"
        "Otherwise, these names are used (namespace is added automatically)."
    ),
)


class ActionType:
    """Base class for action types. Subclasses implement ``run``."""

    key = ""
    label = ""
    description = ""
    icon_name = ""
    uses_targets = True
    parameter_specs = []

    def get_default_parameters(self):
        """Gets default parameters for this type.

        Returns:
            dict: Parameters keyed by spec key.
        """
        return {spec["key"]: copy.deepcopy(spec["default"]) for spec in self.parameter_specs}

    def validate(self, parameters):
        """Validates parameters.

        Args:
            parameters (dict): Action parameters.

        Returns:
            list: Readable issues. Empty when valid.
        """
        issues = []
        for spec in self.parameter_specs:
            value = (parameters or {}).get(spec["key"], spec["default"])
            if spec["type"] == "attribute" and not str(value or "").strip():
                issues.append(f'"{spec["label"]}" is required.')
            if spec["type"] == "enum" and spec["options"]:
                valid_values = [option[0] for option in spec["options"]]
                if value not in valid_values:
                    issues.append(f'"{spec["label"]}" has an unknown value "{value}".')
        return issues

    def run(self, context, parameters):
        """Runs the action.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Short result message.
        """
        raise NotImplementedError

    @staticmethod
    def get_target_nodes(context, parameters):
        """Gets namespace-resolved existing target nodes for an action.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters (may contain "targets").

        Returns:
            list: Existing node names.
        """
        override_targets = [name for name in (parameters or {}).get("targets") or [] if str(name).strip()]
        if override_targets:
            return context.resolve_existing(override_targets)
        return context.targets


# ------------------------------------------------------------------ Built-in types
class SelectTargetsAction(ActionType):
    """Selects the targets."""

    key = constants.ACTION_SELECT_TARGETS
    label = "Select Targets"
    description = "Selects the element targets (or the override targets)."
    icon_name = "picker_action_select"
    parameter_specs = [
        build_parameter_spec(
            "mode",
            "Selection Mode",
            "enum",
            default=constants.SELECT_REPLACE,
            options=[(mode, mode.capitalize()) for mode in constants.SELECTION_MODES],
        ),
        TARGETS_PARAMETER,
    ]

    def run(self, context, parameters):
        """Selects target nodes.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        nodes = self.get_target_nodes(context, parameters)
        context.select(nodes, mode=parameters.get("mode", constants.SELECT_REPLACE), resolve=False)
        return f"Selected {len(nodes)} node(s)."


class SelectHierarchyAction(ActionType):
    """Selects the targets of the element and all of its child elements."""

    key = constants.ACTION_SELECT_HIERARCHY
    label = "Select Element Hierarchy"
    description = "Selects the targets of this element and every child element below it."
    icon_name = "picker_action_select"
    parameter_specs = [
        build_parameter_spec(
            "mode",
            "Selection Mode",
            "enum",
            default=constants.SELECT_REPLACE,
            options=[(mode, mode.capitalize()) for mode in constants.SELECTION_MODES],
        )
    ]

    def run(self, context, parameters):
        """Selects hierarchy targets.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        nodes = context.resolve_existing(context.get_hierarchy_target_names())
        context.select(nodes, mode=parameters.get("mode", constants.SELECT_REPLACE), resolve=False)
        return f"Selected {len(nodes)} node(s)."


class KeyTargetsAction(ActionType):
    """Sets keys on the targets."""

    key = constants.ACTION_KEY_TARGETS
    label = "Key Targets"
    description = "Keys every keyable attribute (or only translate/rotate/scale) on the targets."
    icon_name = "picker_action_key"
    parameter_specs = [
        build_parameter_spec(
            "trs_only", "Translate/Rotate/Scale Only", "bool", default=False, tooltip="Only keys TRS channels."
        ),
        TARGETS_PARAMETER,
    ]

    def run(self, context, parameters):
        """Keys target nodes.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        from gt.core.control_picker import picker_scene

        nodes = self.get_target_nodes(context, parameters)
        keyed_nodes = picker_scene.key_nodes(nodes, trs_only=bool(parameters.get("trs_only")))
        suffix = " (TRS only)" if parameters.get("trs_only") else ""
        message = f"Keyed {len(keyed_nodes)} control(s){suffix}."
        context.feedback(message)
        return message


class SetAttributeAction(ActionType):
    """Sets an attribute value on the targets."""

    key = constants.ACTION_SET_ATTRIBUTE
    label = "Set Attribute"
    description = "Sets an attribute to a value on every target."
    icon_name = "picker_action_set_attr"
    parameter_specs = [
        build_parameter_spec("attribute", "Attribute", "attribute", default="", tooltip="Attribute name, e.g. ikFk"),
        build_parameter_spec("value", "Value", "str", default="0", tooltip="Number, true/false or text."),
        TARGETS_PARAMETER,
    ]

    def run(self, context, parameters):
        """Sets attributes.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        from gt.core.control_picker import picker_scene

        nodes = self.get_target_nodes(context, parameters)
        attribute = str(parameters.get("attribute", "")).strip()
        changed_paths = picker_scene.set_attribute(nodes, attribute, parameters.get("value"))
        message = f'Set "{attribute}" on {len(changed_paths)} node(s).'
        context.feedback(message)
        return message


class ToggleAttributeAction(ActionType):
    """Toggles a boolean or 0/1 attribute on the targets."""

    key = constants.ACTION_TOGGLE_ATTRIBUTE
    label = "Toggle Attribute"
    description = "Flips a boolean or 0/1 attribute (for example a visibility switch)."
    icon_name = "picker_action_toggle_attr"
    parameter_specs = [
        build_parameter_spec("attribute", "Attribute", "attribute", default="", tooltip="Attribute name."),
        TARGETS_PARAMETER,
    ]

    def run(self, context, parameters):
        """Toggles attributes.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        from gt.core.control_picker import picker_scene

        nodes = self.get_target_nodes(context, parameters)
        attribute = str(parameters.get("attribute", "")).strip()
        changed_paths = picker_scene.toggle_attribute(nodes, attribute)
        message = f'Toggled "{attribute}" on {len(changed_paths)} node(s).'
        context.feedback(message)
        return message


class CycleEnumAction(ActionType):
    """Steps an enum (or integer) attribute to its next value."""

    key = constants.ACTION_CYCLE_ENUM
    label = "Cycle Enum"
    description = "Moves an enum attribute to its next value, wrapping around at the end."
    icon_name = "picker_action_set_attr"
    parameter_specs = [
        build_parameter_spec("attribute", "Attribute", "attribute", default="", tooltip="Enum attribute name."),
        TARGETS_PARAMETER,
    ]

    def run(self, context, parameters):
        """Cycles enum values.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        from gt.core.control_picker import picker_scene

        nodes = self.get_target_nodes(context, parameters)
        attribute = str(parameters.get("attribute", "")).strip()
        changed_paths = picker_scene.cycle_enum(nodes, attribute)
        message = f'Cycled "{attribute}" on {len(changed_paths)} node(s).'
        context.feedback(message)
        return message


class ResetToDefaultAction(ActionType):
    """Resets attributes to their default values."""

    key = constants.ACTION_RESET_TO_DEFAULT
    label = "Reset to Default"
    description = "Resets keyable, unlocked attributes (or the listed ones) to their default values."
    icon_name = "picker_action_reset"
    parameter_specs = [
        build_parameter_spec(
            "attributes",
            "Attributes",
            "list",
            default=[],
            tooltip="Leave empty to reset every keyable, unlocked attribute.",
        ),
        TARGETS_PARAMETER,
    ]

    def run(self, context, parameters):
        """Resets attributes.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        from gt.core.control_picker import picker_scene

        nodes = self.get_target_nodes(context, parameters)
        reset_paths = picker_scene.reset_to_default(nodes, attributes=parameters.get("attributes") or None)
        message = f"Reset {len(reset_paths)} attribute(s) on {len(nodes)} node(s)."
        context.feedback(message)
        return message


def get_switch_type_options():
    """Gets FK/IK switch types defined in gt.core.rig_switch (Maya only).

    Returns:
        list: Switch type keys. Empty when Maya is unavailable.
    """
    try:
        import gt.core.rig_switch as core_rig_switch

        return list(core_rig_switch.get_available_switch_types())
    except Exception:
        return []


SWITCH_TYPES_TOOLTIP = "Switch types defined in gt.core.rig_switch, e.g. biped_left_arm, biped_right_leg."
DIRECTION_OPTIONS = [("auto", "Auto (switch to the other)"), ("fk_to_ik", "FK to IK"), ("ik_to_fk", "IK to FK")]


class FkIkSwitchAction(ActionType):
    """Matches and switches FK/IK limbs at the current frame."""

    key = constants.ACTION_FK_IK_SWITCH
    label = "FK/IK Switch"
    description = "Matches FK/IK limbs and flips the switch at the current frame (gt-tools rig switch data)."
    icon_name = "picker_action_fk_ik"
    uses_targets = False
    parameter_specs = [
        build_parameter_spec(
            "switch_types",
            "Limbs",
            "list",
            default=[],
            tooltip=SWITCH_TYPES_TOOLTIP,
        ),
        build_parameter_spec("direction", "Direction", "enum", default="auto", options=DIRECTION_OPTIONS),
    ]

    def validate(self, parameters):
        """Validates limb input.

        Args:
            parameters (dict): Action parameters.

        Returns:
            list: Issues.
        """
        issues = super().validate(parameters)
        if not (parameters or {}).get("switch_types"):
            issues.append('"Limbs" needs at least one switch type.')
        return issues

    def run(self, context, parameters):
        """Switches limbs in every active namespace.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        from gt.core.control_picker import picker_scene

        switch_types = list(parameters.get("switch_types") or [])
        for namespace in context.namespaces:
            picker_scene.fk_ik_switch(switch_types, namespace=namespace, direction=parameters.get("direction", "auto"))
        message = f"Switched {', '.join(switch_types)}."
        context.feedback(message)
        return message


class FkIkBakeAction(ActionType):
    """Bakes an FK/IK switch over a frame range."""

    key = constants.ACTION_FK_IK_BAKE
    label = "FK/IK Bake"
    description = "Bakes FK/IK matching over the timeline, or asks for a custom range."
    icon_name = "picker_action_fk_ik"
    uses_targets = False
    parameter_specs = [
        build_parameter_spec("switch_types", "Limbs", "list", default=[], tooltip=SWITCH_TYPES_TOOLTIP),
        build_parameter_spec("direction", "Direction", "enum", default="auto", options=DIRECTION_OPTIONS),
        build_parameter_spec(
            "range_mode",
            "Frame Range",
            "enum",
            default="timeline",
            options=[("timeline", "Timeline"), ("ask", "Ask (opens options dialog)")],
            tooltip='"Ask" opens a dialog in the picker UI. Headless runs use the timeline.',
        ),
    ]

    def validate(self, parameters):
        """Validates limb input.

        Args:
            parameters (dict): Action parameters.

        Returns:
            list: Issues.
        """
        issues = super().validate(parameters)
        if not (parameters or {}).get("switch_types"):
            issues.append('"Limbs" needs at least one switch type.')
        return issues

    def run(self, context, parameters):
        """Bakes limbs, possibly asking the UI for options.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        from gt.core.control_picker import picker_scene

        switch_types = list(parameters.get("switch_types") or [])
        direction = parameters.get("direction", "auto")
        ask_hook = context.ui_hooks.get("fk_ik_bake_options")
        if parameters.get("range_mode") == "ask" and ask_hook:

            def perform_bake(namespace, start_frame, end_frame, selected_direction, selected_switch_types):
                """Runs the bake with options chosen in the dialog.

                Args:
                    namespace (str): Rig namespace.
                    start_frame (int): First frame.
                    end_frame (int): Last frame.
                    selected_direction (str): Switch direction.
                    selected_switch_types (list): Limb switch types.
                """
                picker_scene.fk_ik_bake(selected_switch_types, namespace, selected_direction, start_frame, end_frame)

            ask_hook(switch_types, context.namespace, direction, perform_bake)
            return "Opened bake options."
        start_frame, end_frame = picker_scene.get_timeline_range()
        for namespace in context.namespaces:
            picker_scene.fk_ik_bake(switch_types, namespace, direction, start_frame, end_frame)
        message = f"Baked {', '.join(switch_types)} ({start_frame}-{end_frame})."
        context.feedback(message)
        return message


class ToggleLayerAction(ActionType):
    """Shows or hides a picker layer."""

    key = constants.ACTION_TOGGLE_LAYER
    label = "Toggle Picker Layer"
    description = "Shows, hides or toggles a picker layer (for example tweaker controls)."
    icon_name = "picker_action_layer"
    uses_targets = False
    parameter_specs = [
        build_parameter_spec("layer", "Layer", "str", default="", tooltip="Layer name or id."),
        build_parameter_spec(
            "mode", "Mode", "enum", default="toggle", options=[("toggle", "Toggle"), ("show", "Show"), ("hide", "Hide")]
        ),
    ]

    def run(self, context, parameters):
        """Changes layer visibility through the context.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        layer_key = str(parameters.get("layer", "")).strip()
        mode = parameters.get("mode", "toggle")
        visible = None if mode == "toggle" else mode == "show"
        new_state = context.set_layer_visible(layer_key, visible)
        return f'Layer "{layer_key}" is now {"visible" if new_state else "hidden"}.'


class ToggleComponentAction(ActionType):
    """Shows or hides components (for example the finger controls) for the current session."""

    key = constants.ACTION_TOGGLE_COMPONENT
    label = "Show/Hide Component"
    description = (
        "Shows, hides or toggles one or more components, e.g. a button that hides the fingers to reduce clutter. "
        "Only the picker display changes; the state resets when the picker is reopened "
        "(components marked \"Start Hidden\" start hidden)."
    )
    icon_name = "picker_component"
    uses_targets = False
    parameter_specs = [
        build_parameter_spec(
            "components",
            "Components",
            "str",
            default="",
            tooltip="Component names or ids, separated by commas (e.g. \"L Fingers, R Fingers\").",
        ),
        build_parameter_spec(
            "mode", "Mode", "enum", default="toggle", options=[("toggle", "Toggle"), ("show", "Show"), ("hide", "Hide")]
        ),
    ]

    def run(self, context, parameters):
        """Changes component visibility through the context.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        component_keys = [key.strip() for key in str(parameters.get("components", "")).split(",") if key.strip()]
        if not component_keys:
            raise ValueError("No component was given.")
        mode = parameters.get("mode", "toggle")
        visible = None if mode == "toggle" else mode == "show"
        states = context.set_components_visible(component_keys, visible)
        shown = [name for name, state in states if state]
        hidden = [name for name, state in states if not state]
        parts = []
        if shown:
            parts.append(f"Shown: {', '.join(shown)}")
        if hidden:
            parts.append(f"Hidden: {', '.join(hidden)}")
        return ". ".join(parts) + "."


class RunPythonAction(ActionType):
    """Runs Python code."""

    key = constants.ACTION_RUN_PYTHON
    label = "Run Python"
    description = (
        "Runs Python code. Available names: cmds, picker (targets, namespace, resolve, select, key, "
        "set_layer_visible, set_components_visible, feedback), env (resolved variables)."
    )
    icon_name = "picker_action_python"
    uses_targets = False
    parameter_specs = [build_parameter_spec("code", "Code", "code", default="")]

    def run(self, context, parameters):
        """Executes the code.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        execute_python_code(parameters.get("code", ""), context, source_name=context.get_source_name())
        return "Python code executed."


class RunScriptFileAction(ActionType):
    """Runs a Python file."""

    key = constants.ACTION_RUN_SCRIPT_FILE
    label = "Run Script File"
    description = "Runs a Python file. The path supports variables such as {picker-dir}."
    icon_name = "picker_action_script_file"
    uses_targets = False
    parameter_specs = [
        build_parameter_spec("path", "Script Path", "path", default="", tooltip="Python file. Supports {variables}.")
    ]

    def validate(self, parameters):
        """Validates the path.

        Args:
            parameters (dict): Action parameters.

        Returns:
            list: Issues.
        """
        issues = super().validate(parameters)
        if not str((parameters or {}).get("path", "")).strip():
            issues.append('"Script Path" is required.')
        return issues

    def run(self, context, parameters):
        """Reads and executes the file.

        Args:
            context (ActionContext): Execution context.
            parameters (dict): Action parameters.

        Returns:
            str: Result message.
        """
        script_path = context.resolve_path(parameters.get("path", ""))
        if not script_path or not os.path.isfile(script_path):
            raise FileNotFoundError(f'Script file not found: "{parameters.get("path", "")}" -> "{script_path}"')
        with open(script_path, "r", encoding="utf-8") as script_file:
            code = script_file.read()
        execute_python_code(code, context, source_name=script_path)
        return f'Executed "{os.path.basename(script_path)}".'


_ACTION_TYPES = {}


def register_action_type(action_type_object):
    """Registers an action type so it can be used by elements.

    Args:
        action_type_object (ActionType): Instance of an ActionType subclass.
    """
    _ACTION_TYPES[action_type_object.key] = action_type_object


def get_action_type(key):
    """Gets a registered action type.

    Args:
        key (str): Action type key.

    Returns:
        ActionType or None: Registered type.
    """
    return _ACTION_TYPES.get(key)


def get_action_types():
    """Lists registered action types in registration order.

    Returns:
        list: ActionType instances.
    """
    return list(_ACTION_TYPES.values())


for _action_type_class in (
    SelectTargetsAction,
    SelectHierarchyAction,
    KeyTargetsAction,
    SetAttributeAction,
    ToggleAttributeAction,
    CycleEnumAction,
    ResetToDefaultAction,
    FkIkSwitchAction,
    FkIkBakeAction,
    ToggleLayerAction,
    ToggleComponentAction,
    RunPythonAction,
    RunScriptFileAction,
):
    register_action_type(_action_type_class())


def validate_action(action):
    """Validates an action against its registered type.

    Args:
        action (PickerAction): Action to validate.

    Returns:
        list: Readable issues.
    """
    action_type_object = get_action_type(action.type)
    if not action_type_object:
        return [f'Unknown action type "{action.type}".']
    return action_type_object.validate(action.parameters)


# ------------------------------------------------------------------ Context
class ActionContext:
    """Everything an action needs to run, shared by the UI and headless calls.

    Python actions receive this object as ``picker``.
    """

    def __init__(
        self,
        project=None,
        component=None,
        element=None,
        namespaces=None,
        variables=None,
        layer_state=None,
        ui_hooks=None,
        action=None,
        component_state=None,
    ):
        """Initializes the context.

        Args:
            project (PickerProject, optional): Project that owns the element.
            component (PickerComponent, optional): Component that owns the element.
            element (PickerElement, optional): Clicked element (None for canvas menu actions).
            namespaces (list, optional): Rig namespaces to act on. The first is the active one.
                Several namespaces are used when broadcasting to multiple rigs.
            variables (dict, optional): Resolved variables, exposed as ``env``.
            layer_state (dict, optional): Layer visibility keyed by layer id, updated by layer actions.
            ui_hooks (dict, optional): Optional UI callbacks (e.g. "fk_ik_bake_options", "layer_changed").
            action (PickerAction, optional): Action being executed.
            component_state (dict, optional): Component visibility keyed by component id, updated by
                component actions.
        """
        self.project = project
        self.component = component
        self.element = element
        self.namespaces = list(namespaces) if namespaces else [""]
        self.env = dict(variables or {})
        self.layer_state = layer_state if layer_state is not None else {}
        self.component_state = component_state if component_state is not None else {}
        self.ui_hooks = dict(ui_hooks or {})
        self.action = action
        self._targets_cache = None

    @property
    def namespace(self):
        """Gets the active rig namespace.

        Returns:
            str: Namespace without a trailing colon ("" for the root namespace).
        """
        return self.namespaces[0] if self.namespaces else ""

    @property
    def target_names(self):
        """Gets the element target names without namespaces.

        Returns:
            list: Stored target names.
        """
        return list(self.element.targets) if self.element else []

    @property
    def targets(self):
        """Gets existing, namespace-resolved element targets for every active namespace.

        Returns:
            list: Node names.
        """
        if self._targets_cache is None:
            self._targets_cache = self.resolve_existing(self.target_names)
        return list(self._targets_cache)

    def resolve(self, name, namespace=None):
        """Adds the active (or given) namespace to a stored name.

        Args:
            name (str): Name without namespace.
            namespace (str, optional): Namespace override.

        Returns:
            str: Namespaced name.
        """
        from gt.core.control_picker import picker_scene

        return picker_scene.join_namespace(self.namespace if namespace is None else namespace, name)

    def resolve_existing(self, names):
        """Resolves names in every active namespace, keeping only existing nodes.

        Args:
            names (list or str): Names without namespaces.

        Returns:
            list: Existing node names.
        """
        from gt.core.control_picker import picker_scene

        if isinstance(names, str):
            names = [names]
        found_nodes, _ = picker_scene.resolve_targets(names, self.namespaces)
        return found_nodes

    def select(self, names=None, mode=constants.SELECT_REPLACE, resolve=True):
        """Selects nodes.

        Args:
            names (list, optional): Names to select. Defaults to the element targets.
            mode (str, optional): Selection mode (replace, add, remove or toggle).
            resolve (bool, optional): Adds namespaces and drops missing nodes when True.

        Returns:
            list: Nodes passed to the selection command.
        """
        from gt.core.control_picker import picker_scene

        if names is None:
            nodes = self.targets
        else:
            nodes = self.resolve_existing(names) if resolve else list(names)
        picker_scene.select_nodes(nodes, mode=mode)
        return nodes

    def key(self, names=None, trs_only=False):
        """Keys nodes.

        Args:
            names (list, optional): Names to key. Defaults to the element targets.
            trs_only (bool, optional): Only keys translate/rotate/scale.

        Returns:
            list: Keyed nodes.
        """
        from gt.core.control_picker import picker_scene

        nodes = self.targets if names is None else self.resolve_existing(names)
        return picker_scene.key_nodes(nodes, trs_only=trs_only)

    def get_hierarchy_target_names(self):
        """Gets target names of the element and all of its descendants.

        Returns:
            list: Unique target names in hierarchy order.
        """
        if not self.element:
            return []
        if self.component is None:
            return list(self.element.targets)
        target_names = []
        for element in self.component.get_descendants(self.element.id, include_self=True):
            for target in element.targets:
                if target not in target_names:
                    target_names.append(target)
        return target_names

    def set_layer_visible(self, layer_key, visible=None):
        """Changes a picker layer visibility.

        Args:
            layer_key (str): Layer id or name.
            visible (bool or None, optional): New visibility. None toggles.

        Returns:
            bool: New visibility.
        """
        layer_id = layer_key
        if self.project is not None:
            layer = self.project.find_layer(layer_key)
            if layer:
                layer_id = layer["id"]
        current_state = self.layer_state.get(layer_id, True)
        new_state = (not current_state) if visible is None else bool(visible)
        self.layer_state[layer_id] = new_state
        layer_hook = self.ui_hooks.get("layer_changed")
        if layer_hook:
            layer_hook(layer_id, new_state)
        return new_state

    def set_components_visible(self, component_keys, visible=None):
        """Changes the session visibility of components.

        Args:
            component_keys (list or str): Component names or ids.
            visible (bool or None, optional): New visibility. None toggles each component.

        Returns:
            list: Tuples (component name, new visibility) for the components found.

        Raises:
            KeyError: If none of the components exist.
        """
        if isinstance(component_keys, str):
            component_keys = [component_keys]
        states = []
        missing_keys = []
        for component_key in component_keys:
            component = self.project.find_component(component_key) if self.project is not None else None
            if component is None:
                missing_keys.append(component_key)
                continue
            current_state = self.component_state.get(component.id, not component.start_hidden)
            new_state = (not current_state) if visible is None else bool(visible)
            self.component_state[component.id] = new_state
            states.append((component.name, new_state))
        if not states:
            raise KeyError(f"Component not found: {', '.join(missing_keys)}")
        component_hook = self.ui_hooks.get("component_visibility_changed")
        if component_hook:
            component_hook()
        return states

    def resolve_path(self, path):
        """Resolves a path that may contain variables.

        Args:
            path (str): Path or template.

        Returns:
            str: Resolved path, or "" when tokens remain unresolved.
        """
        from gt.core.control_picker import picker_variables

        return picker_variables.resolve_path(path, self.env)

    def feedback(self, message):
        """Shows a short viewport message (Maya only) and logs it.

        Args:
            message (str): Message text.
        """
        logger.debug(message)
        feedback_hook = self.ui_hooks.get("feedback")
        if feedback_hook:
            feedback_hook(message)
            return
        try:
            from gt.core.control_picker import picker_scene

            picker_scene.show_viewport_message(message)
        except Exception:
            pass

    def get_source_name(self):
        """Builds a readable source name used in tracebacks.

        Returns:
            str: Name such as ``<picker:Body/L_hand:Key>``.
        """
        component_name = self.component.name if self.component else "canvas"
        element_name = self.element.get_label() if self.element else "menu"
        action_name = self.action.get_label() if self.action else "code"
        return f"<picker:{component_name}/{element_name}:{action_name}>"


# ------------------------------------------------------------------ Execution
def execute_python_code(code, context, source_name="<picker>"):
    """Executes Python code in a fresh namespace.

    The code sees ``cmds`` (when available), ``picker`` (the ActionContext) and ``env``.
    Nothing leaks between runs. Tracebacks show the action source lines.

    Args:
        code (str): Python source.
        context (ActionContext): Execution context.
        source_name (str, optional): Name used in tracebacks.
    """
    code = str(code or "")
    if not code.strip():
        return
    linecache.cache[source_name] = (len(code), None, code.splitlines(True), source_name)
    compiled_code = compile(code, source_name, "exec")
    try:
        import maya.cmds as cmds
    except Exception:
        cmds = None
    execution_namespace = {
        "__name__": "__picker_action__",
        "cmds": cmds,
        "picker": context,
        "env": context.env,
    }
    exec(compiled_code, execution_namespace)


def run_action(action, context):
    """Runs one action with undo, deferral and error handling.

    Args:
        action (PickerAction): Action to run.
        context (ActionContext): Execution context.

    Returns:
        dict: {"status": succeeded/failed/skipped, "message": str}
    """
    if not action.enabled:
        return {"status": STATUS_SKIPPED, "message": f'"{action.get_label()}" is disabled.'}
    action_type_object = get_action_type(action.type)
    if not action_type_object:
        return {"status": STATUS_FAILED, "message": f'Unknown action type "{action.type}".'}
    issues = action_type_object.validate(action.parameters)
    if issues:
        return {"status": STATUS_FAILED, "message": f'"{action.get_label()}": ' + " ".join(issues)}
    context.action = action
    parameters = copy.deepcopy(action.parameters)

    def execute():
        """Runs the action body.

        Returns:
            dict: Execution result.
        """
        try:
            if action.undo == constants.UNDO_SINGLE_CHUNK:
                with _undo_chunk(action.get_label()):
                    message = action_type_object.run(context, parameters)
            else:
                message = action_type_object.run(context, parameters)
            return {"status": STATUS_SUCCEEDED, "message": message or ""}
        except Exception as error:
            logger.error(f'Control picker action "{action.get_label()}" failed: {error}\n{traceback.format_exc()}')
            return {"status": STATUS_FAILED, "message": f'"{action.get_label()}" failed: {error}'}

    if action.deferred:
        try:
            import maya.cmds as cmds

            cmds.evalDeferred(execute, lowestPriority=True)
            return {"status": STATUS_SUCCEEDED, "message": f'"{action.get_label()}" deferred.'}
        except ImportError:
            pass
    return execute()


class _undo_chunk:
    """Context manager wrapping operations in one Maya undo chunk (no-op outside Maya)."""

    def __init__(self, name):
        """Stores the chunk name.

        Args:
            name (str): Undo chunk name.
        """
        self.name = name
        self.cmds = None

    def __enter__(self):
        """Opens the undo chunk.

        Returns:
            _undo_chunk: This context manager.
        """
        try:
            import maya.cmds as cmds

            self.cmds = cmds
            cmds.undoInfo(openChunk=True, chunkName=f"Control Picker: {self.name}")
        except Exception:
            self.cmds = None
        return self

    def __exit__(self, exc_type, exc_value, exc_traceback):
        """Closes the undo chunk.

        Args:
            exc_type (type): Exception type.
            exc_value (Exception): Exception instance.
            exc_traceback (traceback): Traceback.

        Returns:
            bool: False so exceptions propagate.
        """
        if self.cmds:
            try:
                self.cmds.undoInfo(closeChunk=True)
            except Exception:
                pass
        return False


# ------------------------------------------------------------------ Import / export
def export_actions_data(actions):
    """Builds an export payload for actions.

    Args:
        actions (list): PickerAction objects.

    Returns:
        dict: JSON-compatible payload.
    """
    return {
        "type": constants.DATA_TYPE_ACTIONS,
        "schema": constants.SCHEMA_VERSION,
        "actions": [action.to_dict() for action in actions],
    }


def import_actions_data(data):
    """Reads actions from an export payload. Imported actions get fresh ids.

    Args:
        data (dict or list): Payload created by ``export_actions_data`` or a list of action dicts.

    Returns:
        list: PickerAction objects.

    Raises:
        ValueError: If the payload is not an action export.
    """
    if isinstance(data, list):
        action_items = data
    elif isinstance(data, dict) and data.get("type") == constants.DATA_TYPE_ACTIONS:
        action_items = data.get("actions") or []
    elif isinstance(data, dict) and "type" in data and "parameters" in data:
        action_items = [data]
    else:
        raise ValueError("The file does not contain control picker actions.")
    imported_actions = []
    for item in action_items:
        action = PickerAction.from_dict(item)
        action.id = _new_id()
        imported_actions.append(action)
    return imported_actions


def build_python_action_from_code(code, label=""):
    """Creates a Python action from code (used when importing .py files).

    Args:
        code (str): Python source.
        label (str, optional): Action label.

    Returns:
        PickerAction: New action.
    """
    return PickerAction(constants.ACTION_RUN_PYTHON, label=label, parameters={"code": code})
