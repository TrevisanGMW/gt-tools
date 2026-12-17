"""Auto Rigger module for Maya Shape Editor files and scene mesh targets."""

import logging
import math
import os

from gt.tools.auto_rigger import rig_framework
from gt.ui import resource_library

logger = logging.getLogger(__name__)


class ModuleBlendShapes(rig_framework.ModuleGeneric):
    """Adds ordered blend shape sources after the rig and its controls are built."""

    __version__ = "1.0.0"
    icon = resource_library.Icon.rigger_module_blend_shapes
    allow_multiple = True

    def __init__(self, name="Blend Shapes", prefix=None, suffix=None):
        """Initializes the module and registers its build operation.

        Args:
            name (str): Module display name.
            prefix (str or None): Module naming prefix.
            suffix (str or None): Module naming suffix.
        """
        super().__init__(name=name, prefix=prefix, suffix=suffix)
        self.orientation = None
        self.target_mesh = ""
        self.import_list = []
        self.placement = "Automatic"
        self.topology_check = True
        self.replace_matching_shapes = False
        self.weight_defaults = {}
        self.control_object = ""
        self.has_minimum = True
        self.minimum = 0.0
        self.has_maximum = True
        self.maximum = 1.0
        self.keyable = True
        self.hidden = False
        self.set_extra_callable_function(self.import_shapes, order=rig_framework.CodeData.Order.post_build)

    def _validate_default(self, value):
        """Validates a weight against the active controller limits.

        Args:
            value (float): Requested default.

        Returns:
            float: Finite weight value.
        """
        value = float(value)
        if not math.isfinite(value):
            raise ValueError("Weight defaults must be finite.")
        if self.control_object:
            if self.has_minimum and not self.minimum <= value:
                raise ValueError(f"Default {value} is below the controller minimum {self.minimum}.")
            if self.has_maximum and not value <= self.maximum:
                raise ValueError(f"Default {value} exceeds the controller maximum {self.maximum}.")
        return value

    def project_shape_path(self, source):
        """Uses the project directory token for a shape file inside the current rig project.

        Args:
            source (str): Source cell text.

        Returns:
            str: Portable project path, or the original source when conversion does not apply.
        """
        if not source.lower().endswith(".shp") or source.startswith(("{", "$", "%")) or not self._project:
            return source
        project_dir = self._project.get_project_dir_path(parse_vars=True)
        if not project_dir or not os.path.isabs(project_dir):
            return source
        candidate = os.path.join(project_dir, source)
        portable = self.parse_absolute_project_path_to_relative(candidate)
        return portable if portable.startswith("{project-dir}/") else source

    def _shape_file_path(self, source):
        """Resolves a project-relative or tokenized shape file path.

        Args:
            source (str): File path from an import entry.

        Returns:
            str: Absolute file path.
        """
        variables = self.get_module_environment_variables()
        for token, replacement in variables.items():
            if token in source and not replacement:
                raise ValueError(f'Path variable "{token}" is unset.')
        path = os.path.normpath(os.path.expandvars(self.parse_path(source, normalize_path=False)))
        if not os.path.isabs(path):
            project_dir = variables.get("{project-dir}")
            if not project_dir or not os.path.isabs(project_dir):
                raise ValueError(f'Set the project directory to resolve "{source}".')
            path = os.path.join(project_dir, path)
        return path

    def _import_entry(self, base, entry):
        """Resolves an entry, checks its default and runs the requested Maya import.

        Args:
            base (str): Full DAG path of the destination mesh shape.
            entry (dict): Source, optional deformer name and initial weight.

        Returns:
            tuple: Newly added weight plugs and their entry default.
        """
        from gt.core import blendshape

        source = entry["source"].strip()
        if not source:
            raise ValueError("Source is empty.")
        node = entry.get("node", "").strip() or f"{base.rsplit('|', 2)[-2]}_blendShape"
        default = self._validate_default(entry.get("default", 0.0))
        from_file = source.lower().endswith(".shp") or source.startswith(("{", "$", "%"))
        weights = blendshape.add_blendshape_source(
            base, node, self._shape_file_path(source) if from_file else source,
            from_file=from_file, topology_check=self.topology_check,
            placement=self.placement, replace_matching_shapes=self.replace_matching_shapes,
        )
        return weights, default

    def import_shapes(self):
        """Adds each source and configures only the weights created by that import.

        Returns:
            list: Weight plugs added, including targets with controller setup warnings.
        """
        import maya.cmds as cmds
        from gt.core import blendshape

        if not self.import_list:
            return []
        control = None
        try:
            base = blendshape.resolve_blendshape_mesh(self.target_mesh)
            if self.control_object:
                controls = cmds.ls(self.control_object, long=True, objectsOnly=True) or []
                if len(controls) != 1 or any(char in self.control_object for char in "*?[."):
                    raise ValueError(f'Expected one attribute host for "{self.control_object}".')
                control = controls[0]
                if self.has_minimum and not math.isfinite(self.minimum):
                    raise ValueError("Controller minimum must be finite.")
                if self.has_maximum and not math.isfinite(self.maximum):
                    raise ValueError("Controller maximum must be finite.")
                if self.has_minimum and self.has_maximum and self.minimum > self.maximum:
                    raise ValueError("Controller minimum exceeds its maximum.")
            overrides = {alias: self._validate_default(value) for alias, value in self.weight_defaults.items()}
        except (ValueError, TypeError, RuntimeError, AttributeError) as error:
            logger.warning(f'Blend Shapes "{self.name}": {error}')
            return []

        selection = cmds.ls(selection=True, long=True) or []
        added = []
        cmds.undoInfo(openChunk=True, chunkName="Import Blend Shapes")
        try:
            for entry in self.import_list:
                try:
                    weights, default = self._import_entry(base, entry)
                except (KeyError, ValueError, TypeError, RuntimeError, AttributeError, OSError) as error:
                    logger.warning(f'Blend Shapes "{self.name}", entry {entry!r}: {error}')
                    continue
                added.extend(weights)
                for weight in weights:
                    value = overrides.get(weight, overrides.get(weight.split(".", 1)[1], default))
                    try:
                        cmds.setAttr(weight, value)
                        if control:
                            blendshape.add_weight_control(
                                weight, control, value, self.minimum if self.has_minimum else None,
                                self.maximum if self.has_maximum else None, keyable=self.keyable, hidden=self.hidden,
                            )
                    except (ValueError, RuntimeError) as error:
                        logger.warning(f'Imported "{weight}" with a setup warning: {error}')
        finally:
            try:
                if selection:
                    cmds.select(selection, replace=True, noExpand=True)
                else:
                    cmds.select(clear=True)
            finally:
                cmds.undoInfo(closeChunk=True)
        logger.info(f'Blend Shapes "{self.name}" added {len(added)} weight(s) to "{base}".')
        return added
