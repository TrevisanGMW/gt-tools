"""
Auto Rigger MetaHuman Body Module

Imports the MetaHuman body from a character package (created with the MetaHuman Manager tool) and drives its main
joints with the rig skeleton. Epic's body RigLogic node keeps moving the twist, muscle and corrective joints.

Which rig joint drives which MetaHuman joint is stored as guide (proxy) UUIDs, so renaming guides doesn't break
the link. "Export Biped Rig Project" in the MetaHuman Manager fills it in.
"""

from gt.tools.auto_rigger.modules.module_metahuman_face import get_metahuman_blockers
import gt.tools.auto_rigger.rig_framework as tools_rig_frm
import gt.tools.auto_rigger.rig_utils as tools_rig_utils
import gt.ui.resource_library as ui_res_lib
import maya.cmds as cmds
import logging

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

AUTOMATION_GROUP = "bodyAutomation"


class ModuleMetaHumanBody(tools_rig_frm.ModuleGeneric):
    __version__ = "1.2.0"
    icon = ui_res_lib.Icon.rigger_module_metahuman_body
    display_name = "MetaHuman Body"
    allow_parenting = False

    def __init__(self, name="MetaHuman Body", prefix=None, suffix=None):
        """
        Initialize a MetaHuman Body module.

        Args:
            name (str): Module name.
            prefix (str or None): Optional naming prefix.
            suffix (str or None): Optional naming suffix.
        """
        super().__init__(name=name, prefix=prefix, suffix=suffix)
        self.orientation = None  # No guides: orientation is not used.

        # Default Values
        self.package_dir = ""
        self.driver_map = {}  # MetaHuman joint (no namespace) to the UUID of the guide whose joint drives it.
        self.show_body_mesh = True
        self.skip_meshes = False  # Delete the MetaHuman body meshes after import (keep the joints only).
        self.parent_meshes_to_geometry = True
        self.parent_joints_to_skeleton = True
        self._body_info = None
        self._skip_reasons = []
        self.set_extra_callable_function(
            callable_func=self._drive_body, order=tools_rig_frm.CodeData.Order.post_build
        )

    # ------------------------------------------- Checks -------------------------------------------
    def get_package_path(self):
        """
        Gets the character package folder with environment variables (e.g. "{project-dir}") resolved.

        Returns:
            str: Resolved folder, or an empty string when not set.
        """
        if not self.package_dir:
            return ""
        return self.parse_path(path=self.package_dir)

    def get_build_blockers(self, check_dependencies=True):
        """
        Lists the reasons this module can't be built. An empty list means it's ready.

        Args:
            check_dependencies (bool, optional): Also load and check the MetaHuman for Maya dependencies.

        Returns:
            list: Blocking messages.
        """
        blockers = get_metahuman_blockers(self.get_package_path(), "body", check_dependencies)
        if not self.driver_map:
            blockers.append(
                "No joints are linked to the MetaHuman body. Create this project with MetaHuman Manager > Body Rig > "
                "Export Biped Rig Project."
            )
        return blockers

    def get_skip_reasons(self):
        """
        Gets the reasons the last build skipped this module.

        Returns:
            list: Messages (empty when the last build used this module or no build happened).
        """
        return list(self._skip_reasons)

    # ------------------------------------------- Build -------------------------------------------
    def build_skeleton_hierarchy(self):
        """
        Imports the body rig. Skipped with a warning when the package or the dependencies are missing.
        """
        from gt.core.metahuman import character_package
        from gt.core.metahuman import body_rig_runtime

        self._body_info = None
        self._skip_reasons = self.get_build_blockers()
        if self._skip_reasons:
            details = "\n  - ".join(self._skip_reasons)
            logger.warning(f'Module "{self.get_name()}" was skipped (it will not be built):\n  - {details}')
            return
        package_dir = character_package.resolve_package_dir(self.get_package_path())
        self.warn_if_path_outside_project(package_dir)
        manifest = character_package.read_manifest(package_dir)
        try:
            self._body_info = body_rig_runtime.import_body_rig(
                scene_path=character_package.get_file_path(package_dir, manifest, "body_scene"),
                dna_path=character_package.get_file_path(package_dir, manifest, "body_dna"),
                parent_group=tools_rig_utils.get_automation_group(AUTOMATION_GROUP),
            )
        except RuntimeError as error:
            self._skip_reasons = [str(error)]
            logger.warning(f'Module "{self.get_name()}" was skipped: {error}')
            return
        cmds.select(clear=True)

    def _drive_body(self):
        """
        Post-build step: moves the body meshes into the rig's geometry group and its joints into the skeleton
        group (each when enabled), then constrains the MetaHuman body joints to the rig joints (the rig is at its
        bind pose).
        """
        from gt.core.metahuman import body_rig_runtime

        if not self._body_info:
            return
        geometry_group = tools_rig_utils.find_geometry_group()
        skeleton_group = tools_rig_utils.find_skeleton_group()
        if self.skip_meshes:
            from gt.core.metahuman import metahuman_constants as constants
            from gt.core.metahuman import mesh_runtime

            body_geometry = f"{self._body_info.get('root', '')}|{constants.ASSEMBLED_BODY_GROUP}"
            deleted = mesh_runtime.delete_meshes_under(body_geometry)
            logger.info(f"Skipped {deleted} MetaHuman body meshes (joints only).")
        body_rig_runtime.move_body_to_rig_groups(
            self._body_info,
            geometry_group=(str(geometry_group) if geometry_group and self.parent_meshes_to_geometry
                            and not self.skip_meshes else None),
            skeleton_group=str(skeleton_group) if skeleton_group and self.parent_joints_to_skeleton else None,
        )
        if not self.skip_meshes:
            body_rig_runtime.set_body_meshes_visible(self._body_info, self.show_body_mesh)
        joint_pairs = []
        for body_joint, proxy_uuid in self.driver_map.items():
            rig_joint = tools_rig_utils.find_joint_from_uuid(proxy_uuid)
            joint_pairs.append((body_joint, str(rig_joint) if rig_joint else ""))
        driven, skipped = body_rig_runtime.drive_body_joints(joint_pairs)
        logger.info(f"The rig drives {len(driven)} MetaHuman body joints.")
        if skipped:
            names = ", ".join(body_joint for body_joint, _ in skipped)
            logger.warning(f"MetaHuman body joints without a rig joint (not driven): {names}")

    # ------------------------------------------- Extra Module Setters -------------------------------------------
    def set_package_dir(self, package_dir):
        """
        Sets the character package folder.

        Args:
            package_dir (str): Package folder (may use environment variables such as "{project-dir}").
        """
        if package_dir is None:
            package_dir = ""
        if not isinstance(package_dir, str):
            logger.warning("Unable to set character package folder. Invalid data type was provided.")
            return
        self.package_dir = package_dir

    def set_driver_map(self, driver_map):
        """
        Sets which guide drives each MetaHuman body joint.

        Args:
            driver_map (dict): MetaHuman joint name (no namespace) to guide (proxy) UUID.
        """
        if not isinstance(driver_map, dict):
            logger.warning("Unable to set driver map. A dictionary is required.")
            return
        self.driver_map = dict(driver_map)
