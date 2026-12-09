"""
Auto Rigger Picker Data Module

Stores Control Picker files (.picker) in the rig after it is built, so the pickers open automatically
with the rig. The scene storage uses the Control Picker backend (gt.core.control_picker).
"""

import gt.tools.auto_rigger.rig_framework as tools_rig_frm
import gt.core.control_picker.picker_constants as picker_constants
import gt.ui.resource_library as ui_res_lib
import maya.cmds as cmds
import logging
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class ModulePickerData(tools_rig_frm.ModuleGeneric):
    __version__ = "2.0.0"
    icon = ui_res_lib.Icon.rigger_module_picker_data
    allow_parenting = True
    allow_multiple = True

    def __init__(self, name="Picker Data", prefix=None, suffix=None):
        """
        Initializes the Picker Data module.

        Args:
            name (str, optional): The module name.
            prefix (str, optional): Prefix string for naming. Defaults to None.
            suffix (str, optional): Suffix string for naming. Defaults to None.
        """
        super().__init__(name=name, prefix=prefix, suffix=suffix)
        self.set_extra_callable_function(self.add_picker_data, order=tools_rig_frm.CodeData.Order.post_build)

        self.pickers = [r"{project-dir}\control_pickers\standard_humanoid_body.picker"]
        self.storage_mode = picker_constants.STORAGE_EMBEDDED

    def get_rig_root(self):
        """
        Gets the rig root group, which receives the picker binding so it travels with the rig file.

        Returns:
            str: Rig root group, or "" when the rig was not built.
        """
        import gt.tools.auto_rigger.rig_utils as tools_rig_utils

        return tools_rig_utils.find_root_group_rig() or ""

    def add_picker_data(self):
        """
        Binds every picker file to the rig root.

        Embedded storage keeps a full copy in the rig, so animators do not need access to the picker files.
        Linked modes store the path (with variables) and load the file when the rig opens.

        Returns:
            list: Pickers that were stored (project names).
        """
        import gt.core.control_picker as core_picker

        rig_root = self.get_rig_root()
        if not rig_root:
            cmds.warning("Unable to add control picker data. The rig root group was not found.")
            return []
        stored_names = []
        for picker_path in self.pickers:
            parsed_path = self.parse_path(path=picker_path)
            if not parsed_path or not os.path.isfile(parsed_path):
                logger.warning(f'Unable to add missing picker file: "{parsed_path}".')
                continue
            try:
                project = core_picker.read_project(parsed_path)
                core_picker.bind_project(
                    project,
                    rig_root=rig_root,
                    storage_mode=self.storage_mode,
                    binding_target=picker_constants.BINDING_TARGET_RIG_ROOT,
                )
            except Exception as error:
                cmds.warning(f'Unable to add control picker "{parsed_path}". Issue: {error}')
                continue
            stored_names.append(project.name)
            logger.info(f'Control picker "{project.name}" was stored in the rig.')
        return stored_names

    @staticmethod
    def remove_picker_data():
        """
        Removes every control picker stored in the current scene (referenced pickers are skipped).

        Returns:
            int: Number of removed bindings.
        """
        from gt.core.control_picker import picker_scene

        removed_count = 0
        for binding in picker_scene.list_bindings():
            if binding.is_referenced:
                continue
            try:
                picker_scene.delete_binding(binding.node)
                removed_count += 1
            except Exception as error:
                logger.warning(f'Unable to remove picker from "{binding.node}". Issue: {error}')
        return removed_count


if __name__ == "__main__":  # pragma: no cover
    logger.setLevel(logging.DEBUG)

    cmds.file(new=True, force=True)

    import gt.tools.auto_rigger.rig_framework as tools_rig_fmr
    import gt.utils.system as utils_sys

    test_picker = os.path.join(utils_sys.get_desktop_path(), "standard_humanoid_body.picker")

    a_picker_data_mod = ModulePickerData()
    a_picker_data_mod.pickers = [test_picker]

    a_project = tools_rig_fmr.RigProject()
    a_project.add_to_modules(a_picker_data_mod)

    a_project.build_proxy()
    a_project.build_rig()
