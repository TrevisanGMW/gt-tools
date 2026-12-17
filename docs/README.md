<a href="https://github.com/TrevisanGMW/gt-tools"><img src="media/logo.png" align="right" alt="GT Tools" width="260"></a>

# GT Tools Documentation

[Download the latest release](https://github.com/TrevisanGMW/gt-tools/releases), extract the archive, then drag `setup_drag_drop_maya.py` onto the Maya viewport and choose **Install**.

[Package Setup](#package-setup) · [GT Menu](#gt-menu) · [Check for Updates](#check-for-updates) · [Tool Documentation](#tool-documentation)

## Package Setup

1. Open Maya and extract the [release archive](https://github.com/TrevisanGMW/gt-tools/releases) to a folder.
2. Drag `setup_drag_drop_maya.py` from that folder onto the Maya viewport.
3. Choose an option in the setup window and follow the prompts.

![Drag the setup script onto the Maya viewport](media/setup_tutorial.svg)

<img src="media/setup_window.jpg" align="right" alt="GT Tools setup window" width="380">

- **Install** copies the package and loads GT Tools. Once installation finishes, you can remove the downloaded archive and extracted copy.
- **Run Only** loads the tools from the extracted folder for this Maya session. Keep that folder if you plan to run them again.
- **Uninstall** removes the installed package and unloads GT Tools.

During installation, Maya may show **UserSetup Checksum Verification** because setup adds a startup command to `userSetup.mel`. If the change matches the installation you just started, choose **Yes** to continue.

<br clear="all">

On Windows, `setup_express_launcher.bat` opens setup without requiring you to open Maya first. Use `setup_express_launcher.bat -launch` to start Maya with **Run Only**.

## GT Menu

<img src="media/menu.jpg" align="right" alt="GT Tools menu in Maya" width="260">

Open **GT Tools** in Maya’s main menu. Choose a category, then a tool. Hover over a control for details or [browse the tool index](#tool-documentation).

### Settings

- **Show Legacy Menu** reveals older tools for existing rigs and workflows.
- **Show Develop Menu** reveals utilities for maintaining GT Tools.
- **Automatic Dependency Installation** lets tools install missing Python packages automatically. Turn it off to review installation requests first.

### Help

- **About** shows package information.
- **Re-Build Menu** refreshes the menu and picks up new scripts without restarting Maya.
- **Check for Updates** opens the package updater.
- **Installed Version** shows the current package version.

<br clear="all">

## Check for Updates

<img src="media/check_for_updates.jpg" align="right" alt="Package updater" width="360">

Open **GT Tools → Help → Check for Updates**. Compare **Installed Version** with **Latest Release** and review the changelog. Choose **Update** when a newer release is available.

- **Status** shows whether an update is needed. **Web Response** helps diagnose connection issues.
- **Refresh** checks GitHub again.
- **Auto Check For Updates** runs when Maya is idle. Use **Interval** to choose how often to check.
- **Re-Build Menu** refreshes the menu after an update.

The three version numbers indicate major changes, new features, and fixes, respectively. For a manual update, run setup from the new release and choose **Install**. For major upgrades, uninstall the previous version first to remove obsolete files.

<br clear="all">

## Tool Documentation

[General](#general) · [Curves](#curves) · [Modeling](#modeling) · [Rigging](#rigging) · [Animation](#animation) · [Miscellaneous](#miscellaneous) · [Utilities](#utilities) · [Legacy Tools](#legacy-tools)

### General

| Tool | Description |
| --- | --- |
| <a name="batch-processor"></a><img src="../gt/ui/resources/icons/tool_batch_processor.svg" alt="" align="absmiddle" width="20" height="20"> [Batch Processor](tools/batch_processor.md) | Automate multi-file Maya workflows and monitor workers in the tracker. |
| <a name="attributes-to-python"></a><img src="../gt/ui/resources/icons/tool_attributes_to_python.svg" alt="" align="absmiddle" width="20" height="20"> [Attributes to Python](tools/attributes_to_python.md) | Turn attribute values and definitions into reusable Python commands. |
| <a name="color-manager"></a><img src="../gt/ui/resources/icons/tool_color_manager_roller.svg" alt="" align="absmiddle" width="20" height="20"> [Color Manager](tools/color_manager.md) | Set viewport and Outliner colors. |
| <a name="multi-file-importer"></a><img src="../gt/ui/resources/icons/tool_multi_file_importer.svg" alt="" align="absmiddle" width="20" height="20"> [Multi-File Importer](tools/multi_file_importer.md) | Import multiple files and arrange their contents in a line or grid. |
| <a name="outliner-sorter"></a><img src="../gt/ui/resources/icons/tool_outliner_sorter.svg" alt="" align="absmiddle" width="20" height="20"> [Outliner Sorter](tools/outliner_sorter.md) | Sort objects in the Outliner. |
| <a name="path-manager"></a><img src="../gt/ui/resources/icons/tool_path_manager.svg" alt="" align="absmiddle" width="20" height="20"> [Path Manager](tools/path_manager.md) | Inspect and repair file references. |
| <a name="renamer"></a><img src="../gt/ui/resources/icons/tool_renamer.svg" alt="" align="absmiddle" width="20" height="20"> [Renamer](tools/renamer.md) | Rename objects with search, replacement, and numbering rules. |
| <a name="scene-evaluator"></a><img src="../gt/ui/resources/icons/tool_scene_evaluator.svg" alt="" align="absmiddle" width="20" height="20"> [Scene Evaluator](tools/scene_evaluator.md) | Run a checklist of scene or selection checks before delivery. |
| <a name="selection-manager"></a><img src="../gt/ui/resources/icons/tool_selection_manager.svg" alt="" align="absmiddle" width="20" height="20"> [Selection Manager](tools/selection_manager.md) | Save and recall groups of objects. |
| <a name="script-library"></a><img src="../gt/ui/resources/icons/tool_script_library.svg" alt="" align="absmiddle" width="20" height="20"> [Script Library](tools/script_library.md) | Organize and run Python scripts. |
| <a name="transfer-transforms"></a><img src="../gt/ui/resources/icons/tool_transfer_transforms.svg" alt="" align="absmiddle" width="20" height="20"> [Transfer Transforms](tools/transfer_transforms.md) | Copy, paste, and mirror transform values. |

### Curves

| Tool | Description |
| --- | --- |
| <a name="curve-library"></a><img src="../gt/ui/resources/icons/tool_crv_library.svg" alt="" align="absmiddle" width="20" height="20"> [Curve Library](tools/curve_library.md) | Browse, save, and build control curves. |
| <a name="curve-to-python"></a><a name="extract-curve-state"></a><img src="../gt/ui/resources/icons/tool_crv_python.svg" alt="" align="absmiddle" width="20" height="20"> [Curve to Python](tools/curve_to_python.md) | Generate Python to build curves or restore their shape. |
| <a name="generate-text-curve"></a><a name="text-curve-generator"></a><img src="../gt/ui/resources/icons/tool_crv_text.svg" alt="" align="absmiddle" width="20" height="20"> [Text Curve Generator](tools/shape_text_to_curve.md) | Create curves from text using **Generate Text Curve**. |
| <img src="../gt/ui/resources/icons/root_curves.svg" alt="" align="absmiddle" width="20" height="20"> [Curve utilities](tools/utilities.md#curves) | Combine or separate curve shapes. |

### Modeling

| Tool | Description |
| --- | --- |
| <a name="mesh-morpher"></a><img src="../gt/ui/resources/icons/tool_mesh_morpher.svg" alt="" align="absmiddle" width="20" height="20"> [Mesh Morpher](tools/mesh_morpher.md) | Transfer shape changes to related meshes with RBF caches. |
| <a name="mesh-library"></a><img src="../gt/ui/resources/icons/tool_sphere_types.svg" alt="" align="absmiddle" width="20" height="20"> [Mesh Library](tools/mesh_library.md) | Browse and build reusable polygon meshes. |
| <a name="transfer-uvs"></a><a name="-gt-transfer-uvs-"></a><img src="../gt/ui/resources/icons/tool_transfer_uvs.svg" alt="" align="absmiddle" width="20" height="20"> [Transfer UVs](tools/transfer_uvs.md) | Copy UVs between meshes. |
| <a name="copy-paste-material"></a><img src="../gt/ui/resources/icons/util_mod_copy_material.svg" alt="" align="absmiddle" width="20" height="20"> [Copy/Paste Material](tools/copy_paste_material.md) | Transfer one material or per-face assignments between meshes. |
| <img src="../gt/ui/resources/icons/root_modeling.svg" alt="" align="absmiddle" width="20" height="20"> [Modeling utilities](tools/utilities.md#modeling) | Preview UDIMs and convert Bifrost meshes. |

### Rigging

| Tool | Description |
| --- | --- |
| <a name="auto-rigger"></a><img src="../gt/ui/resources/icons/tool_auto_rigger.svg" alt="" align="absmiddle" width="20" height="20"> [Auto Rigger](tools/auto_rigger.md) | Build a modular rig from a template or a custom hierarchy. |
| <a name="add-offset-transform"></a><img src="../gt/ui/resources/icons/tool_add_inbetween.svg" alt="" align="absmiddle" width="20" height="20"> [Add Offset Transform](tools/add_offset_transform.md) | Insert offset groups above selected objects. |
| <a name="add-sine-attributes"></a><img src="../gt/ui/resources/icons/tool_sine_attributes.svg" alt="" align="absmiddle" width="20" height="20"> [Add Sine Attributes](tools/sine_attributes.md) | Drive attributes with a sine wave. |
| <a name="connect-attributes"></a><img src="../gt/ui/resources/icons/tool_connect_attributes.svg" alt="" align="absmiddle" width="20" height="20"> [Connect Attributes](tools/connect_attributes.md) | Connect attributes across multiple objects. |
| <a name="create-fk-driver"></a><img src="../gt/ui/resources/icons/tool_create_fk.svg" alt="" align="absmiddle" width="20" height="20"> [Create FK Driver](tools/create_fk_driver.md) | Create an FK control hierarchy. |
| <a name="influences-to-python"></a><img src="../gt/ui/resources/icons/tool_influence_joints.svg" alt="" align="absmiddle" width="20" height="20"> [Influences to Python](tools/influences_to_python.md) | Generate Python commands for skin influences. |
| <a name="make-ik-stretchy"></a><img src="../gt/ui/resources/icons/tool_make_ik_stretchy.svg" alt="" align="absmiddle" width="20" height="20"> [Make IK Stretchy](tools/make_ik_stretchy.md) | Add stretch to an IK chain. |
| <a name="metahuman-manager"></a><img src="../gt/ui/resources/icons/tool_metahuman_manager.svg" alt="" align="absmiddle" width="20" height="20"> [MetaHuman Manager](tools/metahuman_manager.md) | Build a character package, fit a custom face, and export an Auto Rigger project. |
| <a name="mirror-cluster-tool"></a><img src="../gt/ui/resources/icons/tool_mirror_cluster.svg" alt="" align="absmiddle" width="20" height="20"> [Mirror Cluster Tool](tools/mirror_cluster_tool.md) | Mirror cluster weights. |
| <a name="morphing-attributes"></a><img src="../gt/ui/resources/icons/tool_morphing_attributes.svg" alt="" align="absmiddle" width="20" height="20"> [Morphing Attributes](tools/morphing_attributes.md) | Create attributes that drive blend shape weights. |
| <a name="morphing-utilities"></a><a name="-gt-morphing-utilities-"></a><img src="../gt/ui/resources/icons/tool_morphing_utils.svg" alt="" align="absmiddle" width="20" height="20"> [Morphing Utilities](tools/morphing_utilities.md) | Manage and edit blend shape targets. |
| <a name="orient-joints"></a><img src="../gt/ui/resources/icons/tool_orient_joints.svg" alt="" align="absmiddle" width="20" height="20"> [Orient Joints](tools/orient_joints.md) | Set joint axes and orient a chain. |
| <a name="ribbon-tool"></a><img src="../gt/ui/resources/icons/tool_ribbon.svg" alt="" align="absmiddle" width="20" height="20"> [Ribbon Tool](tools/ribbon_tool.md) | Build a ribbon rig. |
| <img src="../gt/ui/resources/icons/util_rivet.svg" alt="" align="absmiddle" width="20" height="20"> [Rivet Locator](tools/utilities.md#rigging) | Attach a locator to polygon edges or a surface point. |

### Animation

| Tool | Description |
| --- | --- |
| <a name="animation-evaluator"></a><img src="../gt/ui/resources/icons/tool_anim_evaluator.svg" alt="" align="absmiddle" width="20" height="20"> [Animation Evaluator](tools/anim_evaluator.md) | Score motion and inspect animation issues. |
| <a name="annotation-tracker"></a><img src="../gt/ui/resources/icons/tool_annotation_tracker.svg" alt="" align="absmiddle" width="20" height="20"> [Annotation Tracker](tools/annotation_tracker.md) | Label frame ranges and attach structured metadata. |
| <a name="animation-clip-tracker"></a><a name="clip-tracker"></a><img src="../gt/ui/resources/icons/tool_clip_tracker.svg" alt="" align="absmiddle" width="20" height="20"> [Clip Tracker](tools/anim_clip_tracker.md) | Organize named clips and play frame ranges. |
| <a name="control-picker"></a><img src="../gt/ui/resources/icons/tool_control_picker.svg" alt="" align="absmiddle" width="20" height="20"> [Control Picker](tools/control_picker.md) | Select and drive rig controls from a visual layout. |
| <a name="anim-copy-paste"></a><img src="../gt/ui/resources/icons/tool_anim_copy_paste.svg" alt="" align="absmiddle" width="20" height="20"> [Copy/Paste Animation](tools/anim_copy_paste.md) | Transfer keys between objects and map controls across namespaces. |
| <a name="create-testing-keys"></a><img src="../gt/ui/resources/icons/tool_testing_keys.svg" alt="" align="absmiddle" width="20" height="20"> [Create Testing Keys](tools/create_testing_keys.md) | Generate keys for testing controls. |
| <a name="anim-hik-utils"></a><img src="../gt/ui/resources/icons/tool_anim_hik_utils.svg" alt="" align="absmiddle" width="20" height="20"> [HumanIK Utilities](tools/anim_hik_utils.md) | Manage HumanIK definitions, mirror poses, and bake retargeted motion. |
| <a name="offset-keyframes"></a><img src="../gt/ui/resources/icons/tool_offset_keyframes.svg" alt="" align="absmiddle" width="20" height="20"> [Offset Keyframes](tools/offset_keyframes.md) | Shift animation timing or stagger controls in selection order. |
| <a name="retargeter"></a><img src="../gt/ui/resources/icons/tool_retarget_animation.svg" alt="" align="absmiddle" width="20" height="20"> [Retargeter](tools/retargeter.md) | Map and transfer animation to another rig. |
| <a name="kimodo-generator"></a><img src="../gt/ui/resources/icons/tool_kimodo_generator.svg" alt="" align="absmiddle" width="20" height="20"> [Kimodo Generator](tools/kimodo_generator.md) | Generate motion from text, poses, and paths. |
| <a name="world-space-baker"></a><img src="../gt/ui/resources/icons/tool_world_space_baker.svg" alt="" align="absmiddle" width="20" height="20"> [World Space Baker](tools/world_space_baker.md) | Bake world-space transforms over time. |

### Miscellaneous

| Tool | Description |
| --- | --- |
| <a name="maya-to-discord"></a><img src="../gt/ui/resources/icons/tool_maya_to_discord.svg" alt="" align="absmiddle" width="20" height="20"> [Maya to Discord](tools/maya_to_discord.md) | Display Maya activity in Discord. |
| <a name="render-calculator"></a><img src="../gt/ui/resources/icons/tool_render_calculator.svg" alt="" align="absmiddle" width="20" height="20"> [Render Calculator](tools/render_calculator.md) | Estimate render time and resource needs. |
| <a name="splash-manager"></a><img src="../gt/ui/resources/icons/tool_splash_manager.svg" alt="" align="absmiddle" width="20" height="20"> [Splash Manager](tools/splash_manager.md) | Choose and rotate startup artwork across Maya versions. |
| <a name="startup-scripts"></a><img src="../gt/ui/resources/icons/tool_startup_scripts.svg" alt="" align="absmiddle" width="20" height="20"> [Startup Scripts](tools/startup_scripts.md) | Configure Python scripts to run at startup. |
| <a name="startup-booster"></a><img src="../gt/ui/resources/icons/tool_startup_booster.svg" alt="" align="absmiddle" width="20" height="20"> [Startup Booster](tools/startup_booster.md) | Manage plug-ins that load at startup. |

### Utilities

| Tool | Description |
| --- | --- |
| <img src="../gt/ui/resources/icons/root_utilities.svg" alt="" align="absmiddle" width="20" height="20"> [Utilities](tools/utilities.md) | Explore shortcuts and commands grouped by menu. |

### Legacy Tools

<p>These tools predate the current Auto Rigger and Retargeter. They remain available for older rigs and established workflows, but the Legacy menu is hidden by default. Enable it from <b>GT Tools → Settings → Show Legacy Menu</b>.</p>

| Tool | Description |
| --- | --- |
| <a name="fspy-importer"></a><img src="../gt/ui/resources/icons/tool_fspy_importer.svg" alt="" align="absmiddle" width="20" height="20"> [fSpy Importer](tools/legacy_fspy_importer.md) | Recreate a camera from an fSpy project. |
| <a name="render-checklist"></a><img src="../gt/ui/resources/icons/tool_render_checklist.svg" alt="" align="absmiddle" width="20" height="20"> [Render Checklist](tools/legacy_render_checklist.md) | Review scene settings before rendering. |
| <a name="biped-auto-rigger"></a><a name="-gt-biped-auto-rigger-"></a><a name="-gt-auto-biped-rigger-"></a><img src="../gt/ui/resources/icons/tool_auto_rigger_legacy.svg" alt="" align="absmiddle" width="20" height="20"> [Biped Auto Rigger](tools/biped_auto_rigger.md) | Build a legacy biped rig. |
| <a name="biped-rig-interface"></a><img src="../gt/ui/resources/icons/tool_rig_interface.svg" alt="" align="absmiddle" width="20" height="20"> [Biped Rig Interface](tools/biped_rig_interface.md) | Access controls on a legacy biped rig. |
| <a name="game-fbx-exporter"></a><img src="../gt/ui/resources/icons/tool_game_fbx_exporter.svg" alt="" align="absmiddle" width="20" height="20"> [Game FBX Exporter](tools/game_fbx_exporter.md) | Export a legacy character to FBX. |
| <a name="retarget-assistant"></a><img src="../gt/ui/resources/icons/tool_retarget_assistant.svg" alt="" align="absmiddle" width="20" height="20"> [Retarget Assistant](tools/retarget_assistant.md) | Apply HumanIK retargeting patches to legacy rigs. |
