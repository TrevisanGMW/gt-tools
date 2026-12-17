"""
Control Picker - Animator picker panels that drive one or many rigs.

Files live in this package:
    __init__.py                          Entry point (launch_tool).
    control_picker_view.py               Main window widgets only.
    control_picker_controller.py         Documents, scene bindings, rigs, animator clicks and actions.
    control_picker_edit_controller.py    Edit Mode operations (always under the picker undo stack).
    control_picker_model.py              Open documents, preferences and clipboards.
    control_picker_constants.py          Tool names, preference keys, defaults and UI sizes.
    control_picker_canvas.py             Drawing surface (QGraphicsView) and mouse interaction.
    control_picker_inspector.py          Element properties panel.
    control_picker_project_panels.py     Component and picker settings panels.
    control_picker_outliner.py           Component and element tree.
    control_picker_action_editor.py      Action list and action editor dialog.
    control_picker_dialogs.py            Preferences, binding, generate, bake, search and validation dialogs.
    control_picker_edit_ops.py           Pure editing helpers (unit tested).
    control_picker_undo.py               Undo stack based on component snapshots.
    control_picker_runtime.py            Small Maya helpers (scene jobs, channel box, focus).
    control_picker_widgets.py            Shared widgets (list editors, shape browser, form helpers).

The headless backend (data, files, scene bindings, actions) lives in ``gt.core.control_picker``.
"""

import logging

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Tool Version
__version_tuple__ = (1, 0, 0)
__version_suffix__ = ""
__version__ = ".".join(str(number) for number in __version_tuple__) + __version_suffix__


def launch_tool():
    """Launches the Control Picker (entry point used by the menu).

    Returns:
        ControlPickerController: Controller of the launched tool.
    """
    return build_gui_control_picker()


def build_gui_control_picker():
    """Builds the Control Picker view, model and controller.

    Returns:
        ControlPickerController: Controller of the launched tool.
    """
    from gt.tools.control_picker import control_picker_controller
    from gt.tools.control_picker import control_picker_model
    from gt.tools.control_picker import control_picker_view
    from gt.ui import qt_utils

    with qt_utils.QtApplicationContext() as context:
        model = control_picker_model.ControlPickerModel()
        hooks_holder = {}
        view = control_picker_view.ControlPickerView(
            parent=context.get_parent(),
            version=__version__,
            action_hooks=_build_deferred_hooks(hooks_holder),
        )
        controller = control_picker_controller.ControlPickerController(model=model, view=view)
        hooks_holder.update(controller.get_action_hooks())
    return controller


def _build_deferred_hooks(hooks_holder):
    """Builds action editor hooks that forward to the controller once it exists.

    Args:
        hooks_holder (dict): Filled with the controller hooks after the controller is created.

    Returns:
        dict: Hook callables.
    """
    hook_names = ["get_selection", "get_channel_box", "get_switch_types", "test_run", "collapse_path"]
    return {name: (lambda *args, hook_name=name: hooks_holder[hook_name](*args)) for name in hook_names}


if __name__ == "__main__":
    logger.setLevel(logging.DEBUG)
    launch_tool()
