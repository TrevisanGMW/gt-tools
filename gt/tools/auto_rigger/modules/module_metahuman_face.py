"""
Auto Rigger MetaHuman Face Module

Builds a MetaHuman face from a character package (created with the MetaHuman Manager tool) and connects it to the
head. The module is skipped, with a clear warning, when the package or the MetaHuman for Maya dependencies are
missing.
"""

import gt.tools.auto_rigger.rig_framework as tools_rig_frm
import gt.tools.auto_rigger.rig_utils as tools_rig_utils
import gt.ui.resource_library as ui_res_lib
import maya.cmds as cmds
import logging

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

AUTOMATION_GROUP = "faceAutomation"


def get_metahuman_blockers(package_path, part, check_dependencies=True):
    """
    Lists the reasons a MetaHuman module can't be built. An empty list means it's ready.

    Args:
        package_path (str): Resolved character package folder.
        part (str): "face" or "body".
        check_dependencies (bool, optional): Also load and check the MetaHuman for Maya dependencies.

    Returns:
        list: Blocking messages.
    """
    from gt.core.metahuman import character_package
    from gt.core.metahuman import session_env

    blockers = list(character_package.get_package_issues(package_path, part))
    if check_dependencies:
        ready, checks = session_env.ensure_ready()
        if not ready:
            blockers.extend(session_env.get_blocker_messages(checks) or ["MetaHuman for Maya is not set up."])
    return blockers


class ModuleMetaHumanFace(tools_rig_frm.ModuleGeneric):
    __version__ = "3.3.0"
    icon = ui_res_lib.Icon.rigger_module_metahuman_face
    display_name = "MetaHuman Face"
    allow_parenting = True

    def __init__(self, name="MetaHuman Face", prefix=None, suffix=None):
        """
        Initialize a MetaHuman Face module.

        Args:
            name (str): Module name.
            prefix (str or None): Optional naming prefix.
            suffix (str or None): Optional naming suffix.
        """
        super().__init__(name=name, prefix=prefix, suffix=suffix)

        # Default Values
        self.package_dir = ""
        self.follow_head = True
        self.copy_face_joints = True
        self.face_joints_lod = 0  # Copy only the face joints this LOD uses (0 copies all of them).
        self.skip_meshes = False  # Delete the MetaHuman face meshes after import (keep the joints only).
        self.parent_meshes_to_geometry = True
        self.parent_joints_to_skeleton = True
        self._face_info = None
        self._skip_reasons = []
        self.set_extra_callable_function(
            callable_func=self._finish_face, order=tools_rig_frm.CodeData.Order.post_build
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
        return get_metahuman_blockers(self.get_package_path(), "face", check_dependencies)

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
        Imports the face rig, attaches it to the head and copies the face joints into the skeleton.
        Skipped with a warning when the character package or dependencies are missing.
        """
        from gt.core.metahuman import metahuman_constants as constants
        from gt.core.metahuman import character_package
        from gt.core.metahuman import face_rig_runtime

        self._face_info = None
        self._skip_reasons = self.get_build_blockers()
        if self._skip_reasons:
            details = "\n  - ".join(self._skip_reasons)
            logger.warning(f'Module "{self.get_name()}" was skipped (it will not be built):\n  - {details}')
            return
        package_dir = character_package.resolve_package_dir(self.get_package_path())
        self.warn_if_path_outside_project(package_dir)
        manifest = character_package.read_manifest(package_dir)
        is_custom = manifest.get("mode") == constants.MODE_CUSTOM_MESH
        try:
            self._face_info = face_rig_runtime.import_face_rig(
                scene_path=character_package.get_file_path(package_dir, manifest, "face_scene"),
                dna_path=character_package.get_file_path(package_dir, manifest, "head_dna"),
                parent_group=tools_rig_utils.get_automation_group(AUTOMATION_GROUP),
            )
        except RuntimeError as error:
            self._skip_reasons = [str(error)]
            logger.warning(f'Module "{self.get_name()}" was skipped: {error}')
            return
        self._face_info["is_custom"] = is_custom
        self._face_info["target_meshes"] = (manifest.get("fit") or {}).get("target_meshes") or []
        head_joint = tools_rig_utils.find_joint_from_uuid(self.get_parent_uuid())
        if not head_joint:
            logger.warning(
                f'Module "{self.get_name()}" has no parent joint. The face is imported but not attached. '
                "Set its parent to the head module's head joint."
            )
        if head_joint and self.follow_head and not is_custom:
            pairs = face_rig_runtime.attach_to_skeleton(head_joint)
            logger.info(f"MetaHuman face follows {len(pairs)} rig joints.")
        if head_joint and self.copy_face_joints:
            joint_filter = self.get_face_joint_filter(
                character_package.get_file_path(package_dir, manifest, "head_dna"))
            face_rig_runtime.copy_face_joints(head_joint, joint_filter=joint_filter)
        if self.skip_meshes and is_custom:
            logger.warning("'Skip Meshes' is ignored for fitted (custom mesh) packages: the hidden MetaHuman head "
                           "drives your meshes.")
        elif self.skip_meshes:
            from gt.core.metahuman import mesh_runtime

            deleted = mesh_runtime.delete_meshes_under(self._face_info.get("geometry_group"))
            self._face_info["geometry_group"] = ""
            logger.info(f"Skipped {deleted} MetaHuman face meshes (joints only).")
        if is_custom:
            face_rig_runtime.set_metahuman_meshes_visible(self._face_info, False)
        cmds.select(clear=True)

    def get_face_joint_filter(self, dna_path):
        """
        Gets the face joints to copy for the selected LOD.

        Args:
            dna_path (str): Head DNA of the package.

        Returns:
            set or None: Joint names to copy, or None to copy every joint (LOD 0 or unreadable DNA).
        """
        from gt.core.metahuman import metahuman_constants as constants
        from gt.core.metahuman import dna_info

        lod = int(self.face_joints_lod or 0)
        if lod <= 0:
            return None
        try:
            lod_data = dna_info.read_lod_joints(dna_path)
        except Exception as error:
            logger.warning(f"Unable to read the face LODs, copying every face joint: {error}")
            return None
        lod_lists = lod_data["lod_joint_indices"]
        if lod >= len(lod_lists):
            logger.warning(f"The face has {len(lod_lists)} LODs; using LOD {len(lod_lists) - 1} instead of {lod}.")
            lod = len(lod_lists) - 1
        joint_filter = dna_info.get_lod_joint_names(
            lod_data["joint_names"], lod_data["parent_indices"], lod_lists[lod], constants.FACE_ROOT_JOINT)
        logger.info(f"Copying the {len(joint_filter)} face joints used by LOD {lod}.")
        return joint_filter or None

    def _finish_face(self):
        """
        Post-build step: moves the MetaHuman head skeleton into the rig's skeleton group and the MetaHuman face
        meshes into its geometry group (each when enabled), or (custom mesh packages) wraps the custom meshes so the
        MetaHuman face deforms them.
        """
        from gt.core.metahuman import face_rig_runtime

        if not self._face_info:
            return
        if self.parent_joints_to_skeleton:
            skeleton_group = tools_rig_utils.find_skeleton_group()
            if skeleton_group:
                face_rig_runtime.move_face_joints_to_group(self._face_info, str(skeleton_group))
        if not self._face_info.get("is_custom"):
            geometry_group = tools_rig_utils.find_geometry_group()
            if geometry_group and self.parent_meshes_to_geometry and self._face_info.get("geometry_group"):
                face_rig_runtime.move_face_meshes_to_group(self._face_info, str(geometry_group))
            return
        target_meshes = self._face_info.get("target_meshes") or []
        wraps, missing = face_rig_runtime.wrap_custom_meshes(target_meshes)
        if wraps:
            logger.info(f"MetaHuman face drives {len(wraps)} custom mesh(es): {', '.join(wraps)}")
        if missing:
            logger.warning(
                f"Custom meshes from the character package were not found in the scene: {', '.join(missing)}. "
                "Load them before this module builds (for example with an Import File module)."
            )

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
