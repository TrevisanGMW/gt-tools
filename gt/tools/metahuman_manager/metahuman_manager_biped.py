"""
MetaHuman Manager Biped Export - Writes an auto rigger biped project aligned to a MetaHuman character.

The project is the regular biped template with:
    - Every guide (proxy) moved onto the matching MetaHuman joint (positions saved by the package build).
    - A MetaHuman Face module (optional) that builds the face from the character package.
    - A MetaHuman Body module (optional) that imports the MetaHuman body and drives it with the rig skeleton.
    - IK hand controls aligned to the hands (MetaHuman arms are in an A-pose).
    - A "MetaHuman Rig Adjustments" Python module that resizes a few control shapes to MetaHuman proportions and
      sets thumb fist limits that close the MetaHuman thumb.

Nothing is built in the scene: the project file is written and can be opened in the auto rigger.
"""

from gt.core.metahuman import metahuman_constants as constants
from gt.core.metahuman import character_package
from gt.core.metahuman import biped_mapping
import logging
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def suggest_project_path(package_dir, project_dir=""):
    """Suggests where to save the biped project.

    Args:
        package_dir (str): Character package folder.
        project_dir (str, optional): Rig project folder. When empty, the package's parent folder is used.

    Returns:
        str: Project file path. e.g. "<folder>/<character>_biped.rig".
    """
    manifest = character_package.read_manifest(package_dir) if package_dir else {}
    name = character_package.sanitize_package_name(manifest.get("name") or os.path.basename(package_dir or ""))
    base_dir = project_dir
    if not base_dir and package_dir:
        base_dir = os.path.dirname(os.path.dirname(os.path.normpath(package_dir)))
    return os.path.normpath(os.path.join(base_dir or os.path.expanduser("~"), f"{name}_biped.rig"))


def get_head_module_guides(head_module):
    """Gets the head module guides keyed like biped_mapping guides.

    Args:
        head_module (ModuleHead): Head module.

    Returns:
        dict: (side, proxy name) to Proxy.
    """
    center = biped_mapping.SIDE_CENTER
    guides = {
        (center, "neck01"): head_module.neck_base_proxy,
        (center, "head"): head_module.head_proxy,
        (center, "headEnd"): head_module.head_end_proxy,
    }
    if head_module.neck_mid_proxies:
        guides[(center, "neck02")] = head_module.neck_mid_proxies[0]
    optional = {
        (center, "jaw"): getattr(head_module, "jaw_proxy", None),
        (center, "jawEnd"): getattr(head_module, "jaw_end_proxy", None),
        (biped_mapping.SIDE_LEFT, "eye"): getattr(head_module, "lt_eye_proxy", None),
        (biped_mapping.SIDE_RIGHT, "eye"): getattr(head_module, "rt_eye_proxy", None),
    }
    guides.update({key: proxy for key, proxy in optional.items() if proxy is not None})
    return guides


def collect_project_guides(project):
    """Collects every guide of a biped project keyed like biped_mapping guides.

    Args:
        project (RigProject): Biped project.

    Returns:
        tuple: (dict, ModuleHead or None) (side, proxy name) to Proxy, and the head module.
    """
    import gt.tools.auto_rigger.modules.module_head as module_head

    guides = {}
    head_module = None
    for module in project.get_modules():
        if isinstance(module, module_head.ModuleHead):
            head_module = module
            guides.update(get_head_module_guides(module))
            continue
        side = biped_mapping.get_side_from_class_name(type(module).__name__)
        for proxy in module.get_proxies() or []:
            guides[(side, proxy.get_name())] = proxy
    return guides, head_module


def build_biped_project(package_dir, project_dir, include_face=True, include_body=True):
    """Builds a biped project aligned to the character package's skeleton.

    Args:
        package_dir (str): Character package folder.
        project_dir (str): Folder of the project file (used to store the package path relative to it).
        include_face (bool, optional): Add a MetaHuman Face module.
        include_body (bool, optional): Add a MetaHuman Body module that drives the MetaHuman body.

    Returns:
        tuple: (RigProject, dict) Project and a summary with "aligned", "missing" and "modules".

    Raises:
        ValueError: When the package has no body skeleton positions.
    """
    import gt.tools.auto_rigger.templates.template_biped as template_biped
    import gt.tools.auto_rigger.modules.module_spine as module_spine
    import gt.tools.auto_rigger.modules.module_biped_arm as module_biped_arm
    import gt.tools.auto_rigger.modules.module_utils as module_utils
    import gt.tools.auto_rigger.modules.module_metahuman_face as module_metahuman_face
    import gt.tools.auto_rigger.modules.module_metahuman_body as module_metahuman_body

    manifest = character_package.read_manifest(package_dir)
    positions = character_package.read_skeleton_positions(package_dir)
    if not manifest or "pelvis" not in positions:
        raise ValueError("The package has no body skeleton. Build the character package with the Body option on.")
    guide_positions, missing = biped_mapping.compute_guide_positions(positions)
    guide_rotations = biped_mapping.compute_guide_rotations(positions)
    parts = manifest.get("parts") or {}
    add_face = bool(include_face and parts.get(constants.PART_FACE))
    project = template_biped.create_template_biped()
    project.set_name(f"{manifest.get('name') or 'MetaHuman'} Biped")
    for module in project.get_modules():
        if isinstance(module, module_spine.ModuleSpine):
            module.set_spine_number(biped_mapping.SPINE_COUNT)
        if isinstance(module, module_biped_arm.ModuleBipedArm):
            module.ik_hand_aligned = True  # MetaHuman arms are in an A-pose: world aligned IK hands look rotated.
    guides, head_module = collect_project_guides(project)
    aligned_count = 0
    for key, position in guide_positions.items():
        proxy = guides.get(key)
        if proxy is None:
            continue
        proxy.set_initial_position(xyz=position)
        aligned_count += 1
    for key, rotation in guide_rotations.items():
        proxy = guides.get(key)
        if proxy is not None:
            proxy.set_rotation(xyz=rotation)
            proxy.set_offset_rotation(xyz=rotation)
    if add_face and head_module is not None:
        # The MetaHuman face board already animates the jaw and the eyes.
        head_module.set_jaw_build_status(False)
        head_module.set_eyes_build_status(False)
    package_value = biped_mapping.build_project_path_value(package_dir, project_dir)
    added_modules = []
    if add_face:
        face_module = module_metahuman_face.ModuleMetaHumanFace()
        face_module.set_package_dir(package_value)
        if head_module is not None:
            face_module.set_parent_uuid(head_module.head_proxy.get_uuid())
        project.add_to_modules(face_module)
        added_modules.append(face_module.get_name())
    if include_body and parts.get(constants.PART_BODY):
        body_module = module_metahuman_body.ModuleMetaHumanBody()
        body_module.set_package_dir(package_value)
        driver_map = {}
        for body_joint, guide_key in biped_mapping.get_driven_joints():
            proxy = guides.get(guide_key)
            if proxy is not None and body_joint in positions:
                driver_map[body_joint] = proxy.get_uuid()
        body_module.set_driver_map(driver_map)
        project.add_to_modules(body_module)
        added_modules.append(body_module.get_name())
    shapes_module = module_utils.ModulePython(name=biped_mapping.ADJUSTMENTS_MODULE_NAME)
    shapes_module.set_execution_code(biped_mapping.build_adjustments_code(
        biped_mapping.CONTROL_SHAPE_SCALES,
        biped_mapping.CONTROL_ATTRIBUTE_VALUES,
        biped_mapping.CONTROL_SHAPE_SLIDES,
    ))
    project.add_to_modules(shapes_module)
    added_modules.append(shapes_module.get_name())
    summary = {"aligned": aligned_count, "missing": missing, "modules": added_modules}
    return project, summary


def export_biped_project(package_dir, project_path, include_face=True, include_body=True):
    """Writes a biped project aligned to the character package's skeleton.

    Args:
        package_dir (str): Character package folder.
        project_path (str): Project file to write (".rig").
        include_face (bool, optional): Add a MetaHuman Face module.
        include_body (bool, optional): Add a MetaHuman Body module.

    Returns:
        dict: Summary with "path", "aligned", "missing" and "modules".
    """
    import gt.core.io as core_io

    project_dir = os.path.dirname(os.path.abspath(project_path))
    project, summary = build_biped_project(package_dir, project_dir, include_face, include_body)
    os.makedirs(project_dir, exist_ok=True)
    core_io.write_json(path=project_path, data=project.get_project_as_dict())
    summary["path"] = project_path
    return summary
