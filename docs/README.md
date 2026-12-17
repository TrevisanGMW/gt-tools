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
| <a name="batch-processor"></a>[Batch Processor](tools/batch_processor.md) | Automate multi-file Maya workflows and monitor workers in the tracker. |
| <a name="attributes-to-python"></a>[Attributes to Python](tools/attributes_to_python.md) | Turn attribute values and definitions into reusable Python commands. |
| <a name="color-manager"></a>[Color Manager](tools/color_manager.md) | Set viewport and Outliner colors. |
| <a name="multi-file-importer"></a>[Multi-File Importer](tools/multi_file_importer.md) | Import multiple files and arrange their contents in a line or grid. |
| <a name="outliner-sorter"></a>[Outliner Sorter](tools/outliner_sorter.md) | Sort objects in the Outliner. |
| <a name="path-manager"></a>[Path Manager](tools/path_manager.md) | Inspect and repair file references. |
| <a name="renamer"></a>[Renamer](tools/renamer.md) | Rename objects with search, replacement, and numbering rules. |
| <a name="scene-evaluator"></a>[Scene Evaluator](tools/scene_evaluator.md) | Run a checklist of scene or selection checks before delivery. |
| <a name="selection-manager"></a>[Selection Manager](tools/selection_manager.md) | Save and recall groups of objects. |
| <a name="script-library"></a>[Script Library](tools/script_library.md) | Organize and run Python scripts. |
| <a name="transfer-transforms"></a>[Transfer Transforms](tools/transfer_transforms.md) | Copy, paste, and mirror transform values. |

### Curves

| Tool | Description |
| --- | --- |
| <a name="curve-library"></a>[Curve Library](tools/curve_library.md) | Browse, save, and build control curves. |
| <a name="curve-to-python"></a>[Curve to Python](tools/curve_to_python.md) | Recreate curves with Python commands. |
| <a name="generate-text-curve"></a>[Generate Text Curve](tools/shape_text_to_curve.md) | Create curves from text. |
| <a name="extract-curve-state"></a>[Extract Curve State](tools/extract_curve_state.md) | Record the shape of a curve for reuse. |
| [Curve utilities](tools/utilities.md#curves) | Combine or separate curve shapes. |

### Modeling

| Tool | Description |
| --- | --- |
| <a name="mesh-morpher"></a>[Mesh Morpher](tools/mesh_morpher.md) | Transfer shape changes to related meshes with RBF caches. |
| <a name="mesh-library"></a>[Mesh Library](tools/mesh_library.md) | Browse and build reusable polygon meshes. |
| <a name="transfer-uvs"></a><a name="-gt-transfer-uvs-"></a>[Transfer UVs](tools/transfer_uvs.md) | Copy UVs between meshes. |
| [Modeling utilities](tools/utilities.md#modeling) | Preview UDIMs, convert Bifrost meshes, and copy materials. |

### Rigging

| Tool | Description |
| --- | --- |
| <a name="auto-rigger"></a>[Auto Rigger](tools/auto_rigger.md) | Build a modular rig from a template or a custom hierarchy. |
| <a name="add-offset-transform"></a>[Add Offset Transform](tools/add_offset_transform.md) | Insert offset groups above selected objects. |
| <a name="add-sine-attributes"></a>[Add Sine Attributes](tools/sine_attributes.md) | Drive attributes with a sine wave. |
| <a name="connect-attributes"></a>[Connect Attributes](tools/connect_attributes.md) | Connect attributes across multiple objects. |
| <a name="create-fk-driver"></a>[Create FK Driver](tools/create_fk_driver.md) | Create an FK control hierarchy. |
| <a name="influences-to-python"></a>[Influences to Python](tools/influences_to_python.md) | Generate Python commands for skin influences. |
| <a name="make-ik-stretchy"></a>[Make IK Stretchy](tools/make_ik_stretchy.md) | Add stretch to an IK chain. |
| <a name="metahuman-manager"></a>[MetaHuman Manager](tools/metahuman_manager.md) | Build a character package, fit a custom face, and export an Auto Rigger project. |
| <a name="mirror-cluster-tool"></a>[Mirror Cluster Tool](tools/mirror_cluster_tool.md) | Mirror cluster weights. |
| <a name="morphing-attributes"></a>[Morphing Attributes](tools/morphing_attributes.md) | Create attributes that drive blend shape weights. |
| <a name="morphing-utilities"></a><a name="-gt-morphing-utilities-"></a>[Morphing Utilities](tools/morphing_utilities.md) | Manage and edit blend shape targets. |
| <a name="orient-joints"></a>[Orient Joints](tools/orient_joints.md) | Set joint axes and orient a chain. |
| <a name="ribbon-tool"></a>[Ribbon Tool](tools/ribbon_tool.md) | Build a ribbon rig. |
| [Rivet Locator](tools/utilities.md#rigging) | Attach a locator to polygon edges or a surface point. |

### Animation

| Tool | Description |
| --- | --- |
| <a name="anim-hik-utils"></a>[HumanIK Utilities](tools/anim_hik_utils.md) | Manage HumanIK definitions, mirror poses, and bake retargeted motion. |
| <a name="offset-keyframes"></a>[Offset Keyframes](tools/offset_keyframes.md) | Shift animation timing or stagger controls in selection order. |
| <a name="retargeter"></a>[Retargeter](tools/retargeter.md) | Map and transfer animation to another rig. |
| <a name="kimodo-generator"></a>[Kimodo Generator](tools/kimodo_generator.md) | Generate motion from text, poses, and paths. |
| <a name="animation-clip-tracker"></a>[Animation Clip Tracker](tools/anim_clip_tracker.md) | Organize named clips and play frame ranges. |
| <a name="annotation-tracker"></a>[Annotation Tracker](tools/annotation_tracker.md) | Label frame ranges and attach structured metadata. |
| <a name="animation-evaluator"></a>[Animation Evaluator](tools/anim_evaluator.md) | Score motion and inspect animation issues. |
| <a name="control-picker"></a>[Control Picker](tools/control_picker.md) | Select and drive rig controls from a visual layout. |
| <a name="anim-copy-paste"></a>[Copy/Paste Animation](tools/anim_copy_paste.md) | Transfer keys between objects and map controls across namespaces. |
| <a name="create-testing-keys"></a>[Create Testing Keys](tools/create_testing_keys.md) | Generate keys for testing controls. |
| <a name="world-space-baker"></a>[World Space Baker](tools/world_space_baker.md) | Bake world-space transforms over time. |

### Miscellaneous

| Tool | Description |
| --- | --- |
| <a name="maya-to-discord"></a>[Maya to Discord](tools/maya_to_discord.md) | Display Maya activity in Discord. |
| <a name="render-calculator"></a>[Render Calculator](tools/render_calculator.md) | Estimate render time and resource needs. |
| <a name="startup-booster"></a>[Startup Booster](tools/startup_booster.md) | Manage plug-ins that load at startup. |
| <a name="splash-manager"></a>[Splash Manager](tools/splash_manager.md) | Choose and rotate startup artwork across Maya versions. |
| <a name="startup-scripts"></a>[Startup Scripts](tools/startup_scripts.md) | Configure Python scripts to run at startup. |

### Utilities

| Tool | Description |
| --- | --- |
| [Utilities](tools/utilities.md) | Explore shortcuts and commands grouped by menu. |

### Legacy Tools

<p>These tools predate the current Auto Rigger and Retargeter. They remain available for older rigs and established workflows, but the Legacy menu is hidden by default. Enable it from <b>GT Tools → Settings → Show Legacy Menu</b>.</p>

| Tool | Description |
| --- | --- |
| <a name="fspy-importer"></a>[fSpy Importer](tools/legacy_fspy_importer.md) | Recreate a camera from an fSpy project. |
| <a name="render-checklist"></a>[Render Checklist](tools/legacy_render_checklist.md) | Review scene settings before rendering. |
| <a name="biped-auto-rigger"></a><a name="-gt-biped-auto-rigger-"></a><a name="-gt-auto-biped-rigger-"></a>[Biped Auto Rigger](tools/biped_auto_rigger.md) | Build a legacy biped rig. |
| <a name="biped-rig-interface"></a>[Biped Rig Interface](tools/biped_rig_interface.md) | Access controls on a legacy biped rig. |
| <a name="game-fbx-exporter"></a>[Game FBX Exporter](tools/game_fbx_exporter.md) | Export a legacy character to FBX. |
| <a name="retarget-assistant"></a>[Retarget Assistant](tools/retarget_assistant.md) | Apply HumanIK retargeting patches to legacy rigs. |
