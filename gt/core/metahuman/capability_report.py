"""
MetaHuman Capability Report - Explains what a character package keeps, changes and loses.

Each row has a group ("Face", "Body" or "General"), an item, a status from STATUS_LABELS and a detail
that explains why. The rows are saved in the package manifest and shown by the MetaHuman Manager tool and the
auto rigger modules.

Pure Python: importable and testable outside Maya.
"""

from gt.core.metahuman import metahuman_constants as constants

STATUS_KEPT = "kept"
STATUS_CHANGED = "changed"
STATUS_LOST = "lost"
STATUS_NOT_EXPORTED = "not_exported"
STATUS_LABELS = {
    STATUS_KEPT: "Kept",
    STATUS_CHANGED: "Changed",
    STATUS_LOST: "Lost",
    STATUS_NOT_EXPORTED: "Not Exported",
}
GROOMS_ITEM = "Grooms (hair, brows, beard)"
GROOMS_DETAIL = "DCC Export excludes groom assets. Hair, brows and beards remain in Unreal."


def make_row(item, status, detail, group="General"):
    """Creates one report row.

    Args:
        item (str): What the row is about.
        status (str): Status key from STATUS_LABELS.
        detail (str): Explanation.
        group (str, optional): "Face", "Body" or "General".

    Returns:
        dict: Row with "group", "item", "status" and "detail".
    """
    return {"group": group, "item": item, "status": status, "detail": detail}


def describe_fit_quality(fit_data):
    """Describes a fit's surface error in words.

    Args:
        fit_data (dict): Manifest "fit" entry with "mean_error" and "max_error" (scene units).

    Returns:
        str: Short description. e.g. "Average surface distance 0.050 cm (max 0.200 cm)."
    """
    if not fit_data:
        return ""
    mean_error = fit_data.get("mean_error")
    max_error = fit_data.get("max_error")
    if mean_error is None:
        return ""
    return f"Average surface distance {mean_error:.3f} cm (max {max_error:.3f} cm)."


def build_face_rows(manifest, face_data):
    """Builds the face rows.

    Args:
        manifest (dict): Character package manifest.
        face_data (dict): Face part summary from the assembly.

    Returns:
        list: Report rows.
    """
    group = "Face"
    fit_data = manifest.get("fit") or {}
    is_custom = manifest.get("mode") == constants.MODE_CUSTOM_MESH
    joint_count = face_data.get("joint_count", 0)
    target_count = face_data.get("blend_shape_targets", 0)
    rows = [
        make_row(
            "Face controls (animation compatibility)",
            STATUS_KEPT,
            f"Epic's face board with {face_data.get('control_count', 0)} controls, unchanged. Animation made for "
            "any MetaHuman (MetaHuman Animator, Live Link Face solved in Unreal, other MetaHuman rigs) transfers "
            "by control name.",
            group,
        ),
        make_row(
            "Face RigLogic",
            STATUS_KEPT,
            f"The embeddedRL4 plugin (version {face_data.get('rig_logic_version') or 'unknown'}) evaluates the "
            "face exactly like Unreal does. Everyone who opens the rig needs the plugin.",
            group,
        ),
    ]
    if is_custom:
        quality = describe_fit_quality(fit_data)
        target_meshes = ", ".join(fit_data.get("target_meshes") or []) or "your mesh"
        rows.extend(
            [
                make_row(
                    "Face joints",
                    STATUS_CHANGED,
                    f"{joint_count} joints moved to fit your mesh using {fit_data.get('landmark_count', 0)} "
                    f"landmarks (RBF). The new positions are written into the package's head.dna. {quality}".strip(),
                    group,
                ),
                make_row(
                    "Expressions (corrective shapes)",
                    STATUS_CHANGED,
                    f"{target_count} corrective shapes keep their original deltas on the fitted MetaHuman head. "
                    "Your mesh follows that head through a wrap, so detail depends on how closely the fit matches.",
                    group,
                ),
                make_row(
                    "Rendered face",
                    STATUS_CHANGED,
                    f"{target_meshes} is deformed by the fitted MetaHuman face (added before the skin, so the body "
                    "rig still moves it). The MetaHuman meshes stay hidden as drivers.",
                    group,
                ),
            ]
        )
    else:
        rows.extend(
            [
                make_row("Face joints", STATUS_KEPT, f"{joint_count} joints at the MetaHuman's positions.", group),
                make_row(
                    "Expressions (corrective shapes)",
                    STATUS_KEPT,
                    f"{target_count} corrective shapes driven by RigLogic, exactly as exported.",
                    group,
                ),
                make_row("Rendered face", STATUS_KEPT, "The MetaHuman head, eyes, teeth and eyelashes (LOD0).", group),
            ]
        )
    rows.append(describe_wrinkle_maps(manifest.get("options") or {}, face_data, group))
    return rows


def describe_wrinkle_maps(options, face_data, group):
    """Builds the "Wrinkle and animated color maps" row.

    Args:
        options (dict): Manifest options ("textures" and "standard_wrinkles").
        face_data (dict): Face part summary from the assembly (may hold "standard_shaders").
        group (str): Report group.

    Returns:
        dict: Report row.
    """
    item = "Wrinkle and animated color maps"
    if not options.get("textures"):
        return make_row(item, STATUS_LOST, "Turn on 'Import Textures' to keep them. RigLogic still outputs their "
                                           "weights (FRM_WMmultipliers).", group)
    standard = face_data.get("standard_shaders") or {}
    if options.get("standard_wrinkles") and standard.get("converted") and not standard.get("error"):
        normals = ("wrinkle normals in Arnold (aiNormalMap)" if standard.get("arnold")
                   else "the base normal map (Arnold was not available for wrinkle normals)")
        return make_row(item, STATUS_KEPT, f"Rebuilt with standard nodes (standardSurface): animated color in the "
                                           f"viewport and Arnold, {normals}. Epic's DX11 shaders stay in the scene "
                                           "(unassigned).", group)
    detail = ("Kept in Epic's DX11 shaders, which only draw in the DirectX 11 viewport (not OpenGL or Arnold). Turn "
              "on 'Standard Wrinkle Maps' to rebuild them with standard nodes.")
    if standard.get("error"):
        detail += f" The standard node rebuild failed: {standard['error']}"
    return make_row(item, STATUS_CHANGED, detail, group)


def build_body_rows(body_data):
    """Builds the body rows.

    Args:
        body_data (dict): Body part summary from the assembly.

    Returns:
        list: Report rows.
    """
    group = "Body"
    return [
        make_row(
            "Body skeleton and skin",
            STATUS_KEPT,
            f"{body_data.get('joint_count', 0)} joints and the skinned body mesh, exactly as exported. The joint "
            "names match Unreal's MetaHuman skeleton, so animation exports without retargeting.",
            group,
        ),
        make_row(
            "Body correctives (twist and helper joints)",
            STATUS_KEPT,
            f"The body's RigLogic node (version {body_data.get('rig_logic_version') or 'unknown'}) moves the "
            "twist, muscle and corrective joints from the main joint rotations, like in Unreal.",
            group,
        ),
        make_row(
            "Body controls",
            STATUS_CHANGED,
            "Epic's body has no animation controls. Export a biped rig project (MetaHuman Manager > Body Rig) "
            "to drive it with auto rigger controls (FK/IK arms and legs, spine and fingers).",
            group,
        ),
    ]


def build_report(manifest):
    """Builds the kept/changed/lost rows for a character package.

    Args:
        manifest (dict): Character package manifest.

    Returns:
        list: Report rows (see make_row).
    """
    parts = manifest.get("parts") or {}
    options = manifest.get("options") or {}
    rows = []
    if parts.get(constants.PART_FACE):
        rows.extend(build_face_rows(manifest, parts[constants.PART_FACE]))
    if parts.get(constants.PART_BODY):
        rows.extend(build_body_rows(parts[constants.PART_BODY]))
    else:
        rows.append(
            make_row(
                "Body",
                STATUS_LOST,
                "Not built (Body option off). The face still follows the auto rigger head and neck.",
                "Body",
            )
        )
    if options.get("keep_lods"):
        rows.append(make_row("Lower LODs", STATUS_KEPT, "LOD1 and lower meshes are kept in the rig scenes."))
    else:
        rows.append(
            make_row(
                "Lower LODs",
                STATUS_LOST,
                "LOD1 and lower meshes are removed to keep the rig light. Unreal generates its own LODs.",
            )
        )
    if options.get("textures"):
        rows.append(make_row("Shaders and textures", STATUS_KEPT, "Epic's viewport shaders and exported maps."))
    else:
        rows.append(
            make_row("Shaders and textures", STATUS_LOST, "Not imported (option off). Meshes use the default material.")
        )
    rows.append(make_row(GROOMS_ITEM, STATUS_NOT_EXPORTED, GROOMS_DETAIL))
    return rows


def count_statuses(rows):
    """Counts rows per status.

    Args:
        rows (list): Report rows.

    Returns:
        dict: Status to count. e.g. {"kept": 5, "changed": 0, "lost": 4}.
    """
    counts = dict.fromkeys(STATUS_LABELS, 0)
    for row in rows or []:
        status = row.get("status")
        if status in counts:
            counts[status] += 1
    return counts


def build_summary_text(rows):
    """Builds a one-line summary of a report.

    Args:
        rows (list): Report rows.

    Returns:
        str: Summary. e.g. "5 kept, 3 changed, 4 lost".
    """
    counts = count_statuses(rows)
    summary = f"{counts[STATUS_KEPT]} kept, {counts[STATUS_CHANGED]} changed, {counts[STATUS_LOST]} lost"
    if counts[STATUS_NOT_EXPORTED]:
        summary += f", {counts[STATUS_NOT_EXPORTED]} not exported"
    return summary
