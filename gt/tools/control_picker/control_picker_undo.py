"""
Control Picker Undo

Bounded undo stack for picker editing. Each step stores the before/after data of only the parts that
changed: the touched components and, when needed, the project-level data (palette, views, layers,
settings, canvas actions and component order). A full-document copy is never made per change.

This module is pure Python (no Maya, no Qt).
"""

import time

from gt.core.control_picker.picker_actions import PickerAction
from gt.core.control_picker.picker_component import PickerComponent

PROJECT_LEVEL_KEYS = ["name", "settings", "palette", "views", "layers", "menu_actions", "component_order"]


def capture_state(project, component_ids=None, project_level=False):
    """Captures the data needed to restore part of a project.

    Args:
        project (PickerProject): Project.
        component_ids (list, optional): Components to capture.
        project_level (bool, optional): Captures project-level data and component order when True.

    Returns:
        dict: {"components": {id: data or None}, "project": dict or None}
    """
    components_state = {}
    for component_id in component_ids or []:
        component = project.find_component(component_id)
        components_state[component_id] = component.to_dict(include_cache=True) if component else None
    project_state = None
    if project_level:
        project_data = project.to_dict(include_cache=False)
        project_state = {key: project_data.get(key) for key in PROJECT_LEVEL_KEYS if key in project_data}
        project_state["component_order"] = [component.id for component in project.components]
    return {"components": components_state, "project": project_state}


def restore_state(project, state):
    """Restores captured data into a project.

    Args:
        project (PickerProject): Project to change.
        state (dict): Data from ``capture_state``.
    """
    project_state = state.get("project")
    for component_id, component_data in (state.get("components") or {}).items():
        existing_component = project.find_component(component_id)
        if component_data is None:
            if existing_component:
                project.components.remove(existing_component)
            continue
        restored_component = PickerComponent.from_dict(component_data)
        if existing_component:
            restored_component.resolved_path = existing_component.resolved_path
            restored_component.load_error = existing_component.load_error
            restored_component.loaded_from_cache = existing_component.loaded_from_cache
            project.components[project.components.index(existing_component)] = restored_component
        else:
            project.components.append(restored_component)
    if project_state:
        project.name = project_state.get("name", project.name)
        project.settings = project_state.get("settings", project.settings)
        project.palette = project_state.get("palette", project.palette)
        project.views = project_state.get("views", project.views)
        project.layers = project_state.get("layers", project.layers)
        project.menu_actions = [PickerAction.from_dict(item) for item in project_state.get("menu_actions") or []]
        order = project_state.get("component_order") or []
        order_index = {component_id: index for index, component_id in enumerate(order)}
        project.components.sort(key=lambda component: order_index.get(component.id, len(order)))


class UndoStep:
    """One undoable change."""

    def __init__(self, label, before_state, after_state, merge_key=""):
        """Initializes the step.

        Args:
            label (str): Readable label.
            before_state (dict): State before the change.
            after_state (dict): State after the change.
            merge_key (str, optional): Steps with the same key, made quickly one after the other, are merged.
        """
        self.label = label
        self.before_state = before_state
        self.after_state = after_state
        self.merge_key = merge_key
        self.timestamp = time.time()


class UndoStack:
    """Bounded undo/redo stack with a clean (saved) marker."""

    def __init__(self, limit=100, merge_seconds=1.5):
        """Initializes the stack.

        Args:
            limit (int, optional): Maximum number of steps kept.
            merge_seconds (float, optional): Time window used to merge steps with the same merge key.
        """
        self.limit = max(1, int(limit))
        self.merge_seconds = merge_seconds
        self.steps = []
        self.index = 0
        self.clean_index = 0
        self._pending = None

    def begin(self, project, label, component_ids=None, project_level=False, merge_key=""):
        """Starts recording a change.

        Args:
            project (PickerProject): Project about to change.
            label (str): Readable label.
            component_ids (list, optional): Components that will change.
            project_level (bool, optional): Project-level data will change.
            merge_key (str, optional): Merge key for continuous edits (e.g. dragging a value).
        """
        self._pending = {
            "label": label,
            "component_ids": list(component_ids or []),
            "project_level": project_level,
            "merge_key": merge_key,
            "before": capture_state(project, component_ids, project_level),
        }

    def end(self, project, extra_component_ids=None):
        """Finishes recording a change and pushes it when something changed.

        Args:
            project (PickerProject): Changed project.
            extra_component_ids (list, optional): Components created during the change (e.g. pasted into
                a new component) that were not known when the change started.

        Returns:
            bool: True when a step was pushed or merged.
        """
        pending = self._pending
        self._pending = None
        if not pending:
            return False
        component_ids = pending["component_ids"] + [
            component_id for component_id in extra_component_ids or [] if component_id not in pending["component_ids"]
        ]
        for component_id in component_ids:
            pending["before"]["components"].setdefault(component_id, None)
        after_state = capture_state(project, component_ids, pending["project_level"])
        if after_state == pending["before"]:
            return False
        last_step = self.steps[self.index - 1] if self.index > 0 else None
        can_merge = (
            pending["merge_key"]
            and last_step is not None
            and last_step.merge_key == pending["merge_key"]
            and self.index != self.clean_index
            and time.time() - last_step.timestamp <= self.merge_seconds
            and set(last_step.after_state["components"]) == set(after_state["components"])
        )
        if can_merge:
            last_step.after_state = after_state
            last_step.timestamp = time.time()
            return True
        del self.steps[self.index :]
        if self.clean_index > self.index:
            self.clean_index = -1
        self.steps.append(UndoStep(pending["label"], pending["before"], after_state, pending["merge_key"]))
        self.index = len(self.steps)
        if len(self.steps) > self.limit:
            overflow = len(self.steps) - self.limit
            del self.steps[:overflow]
            self.index -= overflow
            self.clean_index = self.clean_index - overflow if self.clean_index >= overflow else -1
        return True

    def cancel(self):
        """Discards a change that was started but not finished."""
        self._pending = None

    def can_undo(self):
        """Checks whether a step can be undone.

        Returns:
            bool: True when undo is possible.
        """
        return self.index > 0

    def can_redo(self):
        """Checks whether a step can be redone.

        Returns:
            bool: True when redo is possible.
        """
        return self.index < len(self.steps)

    def undo(self, project):
        """Undoes the last step.

        Args:
            project (PickerProject): Project to change.

        Returns:
            str: Label of the undone step ("" when nothing was undone).
        """
        if not self.can_undo():
            return ""
        self.index -= 1
        step = self.steps[self.index]
        restore_state(project, step.before_state)
        return step.label

    def redo(self, project):
        """Redoes the next step.

        Args:
            project (PickerProject): Project to change.

        Returns:
            str: Label of the redone step ("" when nothing was redone).
        """
        if not self.can_redo():
            return ""
        step = self.steps[self.index]
        restore_state(project, step.after_state)
        self.index += 1
        return step.label

    def get_undo_label(self):
        """Gets the label of the step that undo would revert.

        Returns:
            str: Label or "".
        """
        return self.steps[self.index - 1].label if self.can_undo() else ""

    def get_redo_label(self):
        """Gets the label of the step that redo would apply.

        Returns:
            str: Label or "".
        """
        return self.steps[self.index].label if self.can_redo() else ""

    def set_clean(self):
        """Marks the current position as saved."""
        self.clean_index = self.index

    def is_clean(self):
        """Checks whether the project matches the last saved state.

        Returns:
            bool: True when there are no unsaved changes.
        """
        return self.index == self.clean_index

    def clear(self):
        """Removes every step and marks the stack clean."""
        self.steps = []
        self.index = 0
        self.clean_index = 0
        self._pending = None
