"""
Repair session: applies repair steps to the open scene and reverts them, for auto_repair.

Each apply is one edit block (an undo chunk in Maya), so a rejected repair is reverted with a single
undo. When the host cannot undo (or the next undo item is not the repair), the file is
loaded again and the repairs still kept are applied again, which gives the same result because
repairs are deterministic.

    with RepairSceneSession(template, reload_scene) as session:
        result = auto_repair.run_auto_repair(baseline, evaluate, session.apply_steps, session.revert, policy)

Undo goes through the scene host, so this module never imports a DCC.
"""

from . import apply
from .. import hosts

CHUNK_PREFIX = "patch_"


class RepairSceneSession:
    """Applies and reverts repair steps on one loaded file."""

    def __init__(self, template, reload_scene, log=None, host=None):
        """Initializes the session.

        Args:
            template (dict or None): Skeleton template used to resolve roles.
            reload_scene (callable): Loads the unpatched file again (revert fallback).
            log (callable, optional): Message printer.
            host (SceneHost, optional): Scene host. Defaults to the active host.
        """
        self.template = template
        self.reload_scene = reload_scene
        self.log = log or (lambda text: None)
        self.host = host
        self.applied = []
        self.reload_count = 0
        self.undo_context = None

    def get_host(self):
        """Gets the scene host.

        Returns:
            SceneHost: Host given on creation, or the active host.
        """
        return self.host or hosts.get_host()

    def __enter__(self):
        """Turns undo on with a queue large enough for every repair of the file.

        Returns:
            RepairSceneSession: This session.
        """
        self.undo_context = self.get_host().undo_session()
        self.undo_context.__enter__()
        return self

    def __exit__(self, exception_type, exception, traceback_value):
        """Restores the undo settings found on entry.

        Args:
            exception_type (type): Exception type, if any.
            exception (Exception): Exception, if any.
            traceback_value (traceback): Traceback, if any.

        Returns:
            bool: False, so exceptions are not swallowed.
        """
        if self.undo_context is not None:
            self.undo_context.__exit__(exception_type, exception, traceback_value)
            self.undo_context = None
        return False

    def apply_steps(self, steps, label):
        """Applies repair steps as one undo chunk.

        Args:
            steps (list): Steps from the planner.
            label (str): Unique label (also the undo chunk name).

        Returns:
            dict: apply.apply_entry summary.
        """
        summary = apply.apply_entry({"steps": steps}, base_dir="", take_name=label, template=self.template,
                                    on_error="warn", log=self.log)
        # A failed step may have keyed part of its work, so only a clean no-op counts as unchanged.
        clean = all(step.get("status") != "failed" for step in summary.get("steps") or [])
        keys = sum(int(step.get("keys") or 0) for step in summary.get("steps") or []) if clean else None
        self.applied.append({"label": label, "steps": list(steps), "keys": keys})
        return summary

    def revert(self, label):
        """Reverts the steps applied under a label.

        Args:
            label (str): Label given to apply_steps.
        """
        index = next((position for position, item in enumerate(self.applied) if item["label"] == label), None)
        if index is None:
            return
        if self.applied[index].get("keys", 1) == 0:
            # Nothing was keyed, so there is nothing to undo (and no undo chunk to match).
            self.applied.pop(index)
            return
        is_last = index == len(self.applied) - 1
        if is_last and self.undo_last(label):
            self.applied.pop()
            return
        self.applied.pop(index)
        self.rebuild()

    def undo_last(self, label):
        """Undoes the last repair when it is the next undo item.

        Args:
            label (str): Label of the last repair.

        Returns:
            bool: True when it was undone.
        """
        return bool(self.get_host().undo_edit_block(f"{CHUNK_PREFIX}{label}"))

    def rebuild(self):
        """Loads the file again and re-applies the repairs that are still kept."""
        self.reload_count += 1
        self.log("Reverting by loading the file again (undo was not available).")
        self.reload_scene()
        kept = list(self.applied)
        self.applied = []
        for item in kept:
            self.apply_steps(item["steps"], item["label"])
