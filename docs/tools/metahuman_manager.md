[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_metahuman_manager.svg" alt="" align="absmiddle" width="36" height="36"> MetaHuman Manager

Build a Maya face or body rig from a MetaHuman DCC export. You can keep the original face, fit it to a custom head, or export a body rig project for [Auto Rigger](auto_rigger.md).

Open **GT Tools → Rigging → MetaHuman Manager**.

[Set up Maya](#set-up-maya) · [Export from Unreal](#export-from-unreal) · [Build a character](#build-a-character) · [Settings and paths](#settings-and-paths) · [Custom face](#custom-face-mesh-optional) · [Body rig](#body-rig-optional) · [Troubleshooting](#troubleshooting)

**First time here?** You will encounter three different packages. Keep them in separate locations.

| What you have | Where it goes | What to look for |
|---|---|---|
| Epic’s MetaHuman for Maya plugin | **Setup → Package** | The plugin ZIP or its extracted folder. Shared across characters. |
| Your character’s DCC export | **Character → DCC Export** | An extracted folder containing `head.dna`, `body.dna` and `Maps`. Keep this as your source. |
| The Maya character package | **Character → Package** | A separate folder that GT Tools creates. Reopen this folder later to continue working. |

## Set up Maya

If **Setup** already shows a check mark and the required checks pass, go straight to [Export from Unreal](#export-from-unreal). With automatic startup, the tool opens **Character** when the dependencies are ready.

### Get the plugin

1. Sign in to Epic and add [MetaHuman for Maya on Fab](https://www.fab.com/listings/9e3bf55e-d4c3-44fc-a3d4-ec4cb772ec29) to your library. **Open Fab Page** opens the same listing.
2. In the Epic Games Launcher’s Unreal Engine library, locate **MetaHuman for Maya** and install it to a compatible engine version. If you already have the plugin ZIP, you can use it directly.
3. In that engine installation, look under `Engine/Plugins/Marketplace/MetaHumanForMaya_*/Content/` for the MetaHuman for Maya ZIP. The version in the folder and archive names varies. See [Epic’s installation guide](https://dev.epicgames.com/documentation/en-us/metahuman/installing-metahuman-for-maya) for supported Maya versions, updates, and the separate manual module installation workflow.

### Connect the plugin to GT Tools

- **Plugin ZIP** — On **Setup**, click **Zip...** and choose the plugin archive. Extraction into the GT Tools local cache starts immediately. A character export ZIP belongs in the next section.
- **Already extracted** — Use the folder icon beside **Package** to select the extracted plugin folder. Choose **Copy Package To Local Cache** to keep a stable copy under the Maya preferences folder. If you use the external folder directly, keep it available.
- **Cached installation** — Leave **Package** empty to use the cached copy. **Open Local Cache** shows the installation folder. **Trust Local Cache** adds that location to Maya’s trusted paths during installation. Enable it only for a cache you control.

Click **Check**. Look for **OK** on Maya and Python support, the environment file, RigLogic (`embeddedRL4`), DNA bindings and the character assembler. **What Gets Loaded** lists the paths used in the current session. If Maya already loaded RigLogic from another installation, restart Maya and check again.

Enable **Load RigLogic On Startup** if you regularly open assembled rigs. The plugin evaluates the character’s deformations. Epic’s [MetaHuman for Maya overview](https://dev.epicgames.com/documentation/en-us/metahuman/metahuman-for-maya) explains its other tools.

![Setup with an extracted plugin folder and successful checks for Maya, DNA and RigLogic](../media/metahuman_manager_setup.png)

## Export from Unreal

Use a **MetaHuman Character** asset in Unreal Engine 5.6 or later. This version of GT Tools checks for **MH.6** head DNA.

1. Open the character in MetaHuman Creator inside Unreal Engine. Finish the face and body edits you want to use as your starting point.
2. Choose **DCC Export**. In versions with an **Export** category, follow Epic’s [Export Tool guide](https://dev.epicgames.com/documentation/en-us/metahuman/metahuman-creator-export-tool-in-unreal-engine). In UE 5.6, open **Assembly** and choose the **DCC Export** pipeline. [Epic’s 5.6 Assembly guide](https://dev.epicgames.com/documentation/en-us/metahuman/assembly?application_version=5.6) describes the rigging and high-resolution texture prerequisites.
3. Set **External Path** to a dedicated export folder. If offered, **Bake Makeup** includes makeup in the base color textures. Leave **Compress in Zip File** off for a folder you can browse immediately, or extract the resulting archive before proceeding.
4. Run the export. Open the resulting character folder and check that the two DNA files and the maps folder are together. Geometry-only and DNA-only exports omit parts of this input.

A typical workspace after the export and the later Maya build looks like this.

```text
Example/
├── 01_export/
│   └── ExampleCharacter/
│       ├── ExportManifest.json
│       ├── head.dna
│       ├── body.dna
│       ├── Maps/
│       └── Masks/
└── 02_packages/
    └── example_character/
        └── metahuman_character.json
```

The export manifest provides names, version information and file locations. A missing thumbnail is harmless. Keep **both DNA files and Maps** even if you intend to build only the face or leave textures off.

## Build a character

1. On **Character**, browse **DCC Export** to the folder that contains the DNA files. Check the detected name, DNA version and any warnings.
2. Review **Package**. For a first build, use an empty or new destination outside the export. Click **$** to see the exact location before writing. To reopen an existing build, select its folder containing `metahuman_character.json`.
3. Choose which parts to build. For a custom head, enable **Face**. For a later Auto Rigger project, include **Body**.
4. Click **Build Character Package** and follow the progress at the bottom of the window. Rebuilding replaces the selected parts after confirmation. Use a separate destination if you need to retain a previous fit.
5. Review **Report** for the completed package. In a saved or empty Maya scene, **Import Face** lets you try the facial controls and **Import Body** lets you inspect the skeleton and deformations. These buttons add rigs to your current scene. You can go directly to custom fitting without importing either rig.

![Character tab showing separate export and package paths with Face and Body selected](../media/metahuman_manager_character.png)

| Option | When to use it |
|---|---|
| **Keep Lower LODs** | Keep the lower-detail meshes if you need them. Leave this off for a lighter LOD0 rig. |
| **Import Textures** | Include textures when you need the character’s appearance for review. |
| **Standard Wrinkle Maps** | With textures enabled, build standard Maya shading for animated color and Arnold wrinkle normals. Epic’s original shaders remain in the scene. |

### Why grooms are marked Not Exported

**Grooms (hair, brows, beard)** appears in gray as **Not Exported**. Epic's [DCC Export](https://dev.epicgames.com/documentation/en-us/metahuman/metahuman-creator-export-tool-in-unreal-engine) omits groom assets, so the report counts them separately from lost items. This status also appears on characters without hair. It says nothing about which grooms the character wears in Unreal.

To identify the styles, open the assembled character in Unreal and inspect the **Groom Asset** and **Binding Asset** on its [groom components](https://dev.epicgames.com/documentation/en-us/unreal-engine/API/Plugins/HairStrandsCore/UGroomComponent). Epic's [MetaHuman assets overview](https://dev.epicgames.com/documentation/en-us/metahuman/assets-overview) shows where to find shared grooms and character-specific bindings. For editable hair in Maya, obtain the original groom or a separate compatible curves file. Epic's [Maya Groom Exporter](https://dev.epicgames.com/documentation/en-us/metahuman/metahuman-for-maya#groomexporter) sends XGen hair from Maya to Unreal.

## Settings and paths

**Settings → Preferences** controls startup, remembered inputs, output suggestions and fitting defaults. **Reset to Defaults** clears remembered paths and restores preferences. It leaves installed packages, scene objects and generated files in place.

Hover over a preference or a startup choice for an explanation. **Automatic** opens **Character** when Maya has the required plugins and Python modules ready. Otherwise it opens **Setup**. **Last Used** returns to the tab you had open when you closed the window. A specific tab requested by Auto Rigger takes priority.

![Preferences with custom directory, output templates and optional automatic landmark placement](../media/metahuman_manager_preferences.png)

Use the three buttons beside a path to inspect or change it.

- **$** opens **Path Information**. Compare **Configured Path** (your template) with **Parsed Path** (the resolved location). The highlighted **Exists**, **Directory** and **File** values show what is on disk now.
- **Arrow** opens the resolved directory or the folder containing a file.
- **Folder** browses for a new location. Automatic conversion can shorten a selection using a directory variable.

A new output can show three `False` values until the build or export creates it. If a variable is missing, the report names it. For existing folders, the report includes a file count and nested files. A partial-results notice appears if the scan reaches 1,000 files and folders.

![Path Information showing an output template, its resolved rig filename and highlighted checks before export](../media/metahuman_manager_path_information.png)

Right-click a field to insert a variable. A manual output override survives a change of export, but any variables inside it still resolve against the current character. Choose **Restore Default Path** to use the default template again.

### See what a variable means

Open **Settings → Get Environment Variables** or use the button in **Preferences**. Search by token, value or description. Select a row to read the full path below the table. Double-click a token to copy its braces and name, or double-click the value to copy the resolved text.

Enable **Show references** to inspect fields and preference templates that use each variable. **Used only** hides unused variables. A direct reference contains the token itself. An indirect reference uses another variable that depends on it.

![Environment variables showing the full package path and its use in the Body Rig project field](../media/metahuman_manager_variables.png)

A Windows path beginning with `C:\` can be your home or desktop even if your character is on another drive. These are optional shortcuts. A row marked `<no-value>` is waiting for its input. For example, `{rig-project-dir}` is empty when you launch the manager independently.

| Variable | Where the value comes from |
|---|---|
| `{custom-dir}` | **Custom Directory** saved in Preferences. |
| `{export-dir}` | The detected character export root. |
| `{export-parent-dir}`, `{export-grandparent-dir}` | One or two folders above that root. |
| `{character-name}` | Filename-safe character name. Package builds use the export name, and rig exports prefer the package name. |
| `{package-dir}`, `{package-parent-dir}` | The selected character package and its parent. |
| `{rig-project-dir}` | Rig project folder supplied by Auto Rigger. |
| `{home-dir}`, `{desktop-dir}` | Home and desktop folders for the current operating system user. |

To reproduce the example above, set **Custom Directory** to `D:/Characters/Example` and use these paths.

| Field | Template |
|---|---|
| DCC Export | `{custom-dir}/01_export/ExampleCharacter` |
| Default Character Package | `{export-grandparent-dir}/02_packages/{character-name}` |
| Default Body Rig Project | `{package-dir}/rigs/{character-name}.rig` |

The package resolves to `D:/Characters/Example/02_packages/example_character`. Start a path with a directory token or an absolute location. A field cannot use its own result, so `{package-dir}` works in **Rig Project** but cannot define **Package**.

<a name="custom-face-mesh-optional"></a>

## Custom Face Mesh (optional)

Skip this tab to retain the original face. Fitting adapts the MetaHuman head and joints to a target shape. The source sculpt stays in your Maya scene.

### Prepare the session

1. Build or open a character package with **Face** enabled. If you need both the original and fitted rigs, build a separate working package first.
2. In Maya, bring in your target head in a neutral expression. Check its scale and orientation. If you plan to mirror placements, center the face on the world X = 0 plane.
3. Select the target head and click **Add Selected** on **Custom Face Mesh**. For automatic placement, select just the head surface. Leave separate eyeballs, teeth and accessories out of that selection.
4. Click **Start Fitting**. The tool creates landmark locators and places a reference MetaHuman face beside your custom head in the same Maya scene.

### Where to place each landmark

**Hover over a landmark name in the list** to see a tooltip with an image showing where to place it. If the image is missing, check that the loaded character package includes a face and that **Settings → Preferences → Custom Face Mesh → Show Landmark Guide Images** is enabled.

You can also inspect the **reference face in the Maya viewport**. Its blue markers show the original landmark positions. Orbit around both heads to check placement from the front and side, especially around the eye corners and lips. Place or adjust the corresponding locator on your custom head.

### Matching MetaHuman topology

Use **Auto-Place from Topology** for a sculpt that retains the original head’s vertex IDs. The tool compares vertex and polygon counts and checks the polygon connections by vertex ID. A mesh can have the same number of vertices and still fail if it was reordered or triangulated.

The tool checks again before moving locators, even when preliminary validation is off. Placed landmarks are preserved by default. Undo the transfer in one Maya undo step. To run it on every **Start Fitting**, enable **Auto-Place from Topology on Start Fitting** in Preferences.

![Custom Face Mesh after transferring head landmarks, with both eyeball centers still unplaced](../media/metahuman_manager.png)

The example placed 33 surface landmarks. The two eye centers belong to separate eyeball meshes. Use **Predict Unplaced** to estimate them, or select each eye-center row and use **Set From Selection** with the corresponding eyeball mesh or center locator. Inspect both eyes from the side.

### Different topology or manual corrections

1. Highlight a starred landmark. Use the tooltip image or the reference face to find the matching vertex on your target. Select it and click **Set From Selection**.
2. Place the **nose tip**, **chin**, and **left and right outer eye corners**. With **Mirror** enabled, check the opposite prediction and explicitly place the point when needed. Prediction needs at least four placed landmarks.
3. Click **Predict Unplaced**. Check the yellow predictions around the eyelids, lip corners, nose and jaw. Move locators or use **Set From Selection** to correct them. **Snap To Surface** helps with surface points. Keep eyeball centers inside the eyes.
4. Use **Save Landmarks...** to store a JSON checkpoint. **Load Landmarks...** restores placements for further work. Right-click the list for mirror and reset actions.

### Preview and apply

Click **Preview Fit**. Green areas lie close to the target. Inspect red areas for gaps, especially around the lips and eyelids. Correct landmarks first, then fine-tune the fit.

| Control | Effect |
|---|---|
| **Surface Pull** | Controls how strongly the head moves toward the target surface. Zero uses the landmark fit alone. |
| **Max Pull (cm)** | Limits the distance over which vertices are pulled. A smaller distance can keep nearby surfaces apart. |
| **Smoothing** | Smooths the surface adjustment over neighboring vertices. |

**Apply Fit writes to the selected package.** It updates the working head DNA, saves fitting data and starts rebuilding the face rig. The original DNA copy in `source/head.dna` and the source DCC export remain available. Wait for the rebuild to finish, then test **Import Face** in a fresh scene. Check blinks, jaw motion and lip closure before handing off the rig.

<a name="body-rig-optional"></a>

## Body Rig (optional)

Build **Body** first. On **Body Rig**, choose a `.rig` file and decide whether to include **Add MetaHuman Face** and **Add MetaHuman Body**. **Export Biped Rig Project** writes a project with guides aligned to the character’s skeleton. Save your current scene before using **Open In Auto Rigger** and building the project there. The project includes a new-scene operation. See [Auto Rigger](auto_rigger.md) for the build workflow.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Setup cannot find DNA or RigLogic | Check the plugin folder and Maya version, then click **Check**. Inspect **What Gets Loaded** for an older installation. |
| Missing DNA or Maps | Extract the full character archive and browse to its inner character folder. Use DCC Export again if files are missing. |
| Unsupported DNA version | Re-export from a compatible MetaHuman Character asset. Renaming an older DNA file does not convert its rig definition. |
| Output path is unavailable | Use **$** to identify the missing value. Supply the input, set Custom Directory, or restore a default output. |
| Topology is incompatible | Check that a single head was added. If vertex IDs or connectivity changed, use manual landmark placement. |
| Preview reports unplaced points | Inspect the landmark list, including both eye centers. Place or predict every remaining point. |

[← All tools](../README.md#tool-documentation)
