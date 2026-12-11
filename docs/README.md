<!-- GT Tools Docs -->

<body>

<p></p>
<!-- Table of Contents -->
<div>
<h1> Table of Contents</h1>
<a href="https://github.com/TrevisanGMW/gt-tools"><img src="./media/logo.png" align="right" alt="GT Tools Logo" width="400"></a>
<h3><b>General:</b></h3>
<ul>
  <li><a href="#package-setup">Package Setup</a></li>
  <li><a href="#gt-menu">GT Menu</a></li>
  <li><a href="#check-for-updates">Check for Updates</a></li>
</ul>
<h3><b>General:</b></h3>
<ul>
  <li><a href="#batch-processor">Batch Processor</a></li>
  <li><a href="#attributes-to-python">Attributes to Python</a></li>
  <li><a href="#color-manager">Color Manager</a></li>
  <li><a href="#outliner-sorter">Outliner Sorter</a></li>
  <li><a href="#path-manager">Path Manager</a></li>
  <li><a href="#renamer">Renamer</a></li>
  <li><a href="#selection-manager">Selection Manager</a></li>
  <li><a href="#script-library">Script Library</a></li>
  <li><a href="#transfer-transforms">Transfer Transforms</a></li>
</ul>
<h3><b>Curves:</b></h3>
<ul>
  <li><a href="#curve-library">Curve Library</a></li>
  <li><a href="#curve-to-python">Curve to Python</a></li>
  <li><a href="#generate-text-curve">Generate Text Curve</a></li>
  <li><a href="#extract-curve-state">Extract Curve State</a></li>
</ul>
<h3><b>Modeling:</b></h3>
<ul>
  <li><a href="#mesh-morpher">Mesh Morpher</a></li>
  <li><a href="#mesh-library">Mesh Library</a></li>
  <li><a href="#transfer-uvs">Transfer UVs</a></li>
</ul>

<div>
<h3><b>Rigging:</b></h3>
<ul>
  <li><a href="#auto-rigger">Auto Rigger</a></li>
  <li><a href="#add-offset-transform">Add Offset Transform</a></li>
  <li><a href="#add-sine-attributes">Add Sine Attributes</a></li>
  <li><a href="#connect-attributes">Connect Attributes</a></li>
  <li><a href="#create-fk-driver">Create FK Driver</a></li>
  <li><a href="#influences-to-python">Influences to Python</a></li>
  <li><a href="#make-ik-stretchy">Make IK Stretchy</a></li>
  <li><a href="#mirror-cluster-tool">Mirror Cluster Tool</a></li>
  <li><a href="#morphing-attributes">Morphing Attributes</a></li>
  <li><a href="#morphing-utilities">Morphing Utilities</a></li>
  <li><a href="#orient-joints">Orient Joints</a></li>
  <li><a href="#ribbon-tool">Ribbon Tool</a></li>
</ul>
<h3><b>Animation:</b></h3>
<ul>
  <li><a href="#retargeter">Retargeter</a></li>
  <li><a href="#kimodo-generator">Kimodo Generator</a></li>
  <li><a href="#animation-clip-tracker">Animation Clip Tracker</a></li>
  <li><a href="#annotation-tracker">Annotation Tracker</a></li>
  <li><a href="#animation-evaluator">Animation Evaluator</a></li>
  <li><a href="#create-testing-keys">Create Testing Keys</a></li>
  <li><a href="#world-space-baker">World Space Baker</a></li>
</ul>
<h3><b>Miscellaneous:</b></h3>
<ul>
  <li><a href="#fspy-importer">fSpy Importer</a></li>
  <li><a href="#maya-to-discord">Maya to Discord</a></li>
  <li><a href="#render-calculator">Render Calculator</a></li>
  <li><a href="#startup-booster">Startup Booster</a></li>
  <li><a href="#startup-scripts">Startup Scripts</a></li>
</ul>
<h3><b>Utilities:</b></h3>
<ul>
  <li><a href="#utilities">Utilities</a></li>
</ul>
<h3><b>Legacy Tools:</b></h3>
<ul>
  <li><a href="#render-checklist">Render Checklist</a></li>
  <li><a href="#biped-auto-rigger">Biped Auto Rigger</a></li>
  <li><a href="#biped-rig-interface">Biped Rig Interface</a></li>
  <li><a href="#game-fbx-exporter">Game FBX Exporter</a></li>
  <li><a href="#retarget-assistant">Retarget Assistant</a></li>
</ul>
</div>
</div>

<br>

<!-- Package Setup -->

<h1>Package Setup</h1>

<h3>Setup - Installation, Uninstallation, or Run Only</h3>
<p><b>TL;DR:</b> Download and extract the files; Drag and drop the file "setup_drag_drop_maya.py" onto the Maya viewport; 
Select the option "Install", "Uninstall" or "Run Only"; Enjoy! <br></p>

<img src="./media/setup_tutorial.svg"
     alt="GT Tools Installation Tutorial"
     width="1000"
     align="center">

<p>This script collection comes with an auto setup tool ("setup_drag_drop_maya.py") to call it drag and drop the file on your Maya viewport. From the setup window you can "Install", "Uninstall" or "Run Only".
<br>How to run it step by step:</p>

<ol>
	<li>Open Maya if it is closed.</li>
	<li>Download the latest release (or clone this repository).</li>
	<li>Extract the downloaded archive. Setup cannot run from the compressed file.</li>
	<li>Drag and drop "setup_drag_drop_maya.py" onto the Maya viewport.</li>
    <li>A user interface with the setup options will open.</li>
	<li>Select the desired operation. E.g. "Install", "Uninstall", or "Run Only"</li>
	<li>Enjoy!</li>
</ol>
<p>
After installing, you can delete the downloaded/extracted files (as they have already been copied)
</p>

<h3>Setup Window</h3>
<img src="./media/setup_window.jpg"
     alt="GT Tools Installation Setup Window"
     width="500"
     align="center">
<ol>
	<li><b>Install:</b> Copies the files to the installation path and loads (reloads) the package. </li>
	<li><b>Uninstall:</b> Deletes the files from the installation path and unloads the package.</li>
	<li><b>Run Only:</b> "One time use only"; Loads tools from current location without copying files.</li>
</ol>

<h3>Checksum Verification</h3>
<p>When installing it for the first time, Maya might show you a small dialog window saying "UserSetup Checksum Verification", you can confirm it with a "Yes". This window is only letting you know that the "userSetup.mel" script was modified. This is a security feature from Autodesk that is used to tell the user that the startup script was modified. This check is used to prevent infected scenes from modifying the startup script without the user knowing. In our case, we did it deliberately as part of the installation process, so you can just confirm it.
</p>

<h3>Run Only</h3>
<p>The setup window offers the option to run the tools without installing them. To do this, follow the same drag and drop steps and click on "Run Only" instead of "Install". This is going to load the tools from the location you have them, allowing you to run it one time only.</p>

<h3>Updating</h3>
<p>Simply install it again. The auto setup will handle the file changes.
<br>If updating a major version, it's recommended that you uninstall it first before installing it again. This will eliminate any unnecessary files.
<br>In case updating it manually, make sure to overwrite (replace) the files when moving them.</p>

<h3>Windows Only - Express Launcher</h3>
<p>Users running windows can also use the <b>"setup_express_launcher.bat"</b> file to run setup options without opening Maya. 
<br>The same file can be used with arguments to run a launching option directly. For example, a shortcut with the argument 
<b>"-launch"</b> ("..\setup_express_launcher.bat -launch") will open Maya directly with the option "Run Only" from the GUI Setup window, essentially creating a shortcut to use the tools without installing them.</p>

<!-- Dropdown Menu -->
<div>
<h1>GT Menu</h1>
<img src="./media/menu.jpg" align="right"
     alt="GT Dropdown Menu and Help">

<p>The package adds a dropdown menu to the main Maya window. It provides easy access to scripts grouped by purpose, such as modeling, rigging, animation, and utilities. Most tool controls include tooltips, so hover over an unfamiliar field or button for a short explanation of what it does.</p>

<p><b>How does Maya know to run the script and create the menu?:</b>
<br>When you install the script package, it adds a line of code to the "userSetup.mel" file. This file gets executed every time Maya opens.</p>

<p><b>Help > About: </b>
<br>This option opens a window showing basic information about GT Tools.</p>

<p><b>Help > Re-Build Menu: </b>It re-creates the GT Tools menu, and does a rehash to pick up any new scripts.</p>

<p><b>Help > Check for Updates: </b><br>Opens the script "gt_check_for_updates" to compare your version with the latest release.</p>

<p><b>Help > Toggle > Toggle Develop Menu: </b>Shows or hides the Develop submenu. Its checked state indicates whether the menu is active. Develop contains tools and functions used while creating or maintaining GT Tools.</p>

<p><b>Help > Toggle > Toggle Legacy Menu: </b>Shows or hides the Legacy submenu. It is hidden by default and contains older tools kept for compatibility with established workflows.</p>

<p><b>Help > Toggle > Toggle Automatic Dependency Installation: </b>Controls whether a tool can immediately install a missing Python package. When disabled, the dependency window waits for confirmation before installing anything.</p>

<p><b>Help > Installed Version: </b>What version is currently installed.</p>
<br>
</div>

<!-- Check for Updates -->
<div>
<h1>Check for Updates</h1>
<img src="./media/check_for_updates.jpg" align="right"
     alt="Check for Updates UI">

<p>This script compares your current GT Tools version with the latest release on GitHub. If the installed version is older, an update option becomes available.<br>You can also control how often the script automatically checks for updates.</p>

<p><b>Status: </b><br>Result from the comparison. In case you have an older version it will let you know that the script package can be updated.</p>

<p><b>Web Response: </b><br>The script requests the latest release information from GitHub. If the internet is unavailable or a firewall blocks the connection, the HTTP status code appears here.</p>

<p><b>Re-Build Menu: </b>It re-creates the GT Tools menu, and does a rehash to pick up any new scripts. (Good for when updating, so you don't need to restart Maya)</p>

<p><b>Installed Version: </b><br>Version currently installed on your computer. In case you never installed the menu, it will be (v0.0.0).</p>

<p><b>Latest Release: </b>Latest version available on GitHub.</p>

<p><b>Latest Release Changelog: </b>Here you can find a list showing all the main changes applied to the three latest versions. The version number can be found on the top left corner and the release date on the top right corner.</p>

<p><b>Auto Check For Updates: </b>This controls the automatic update check. When active, it uses the interval value to decide when to look for a new release. The update window appears only when an update is available. The check waits until Maya is idle and does not add work to the initial startup. Click the button to switch between Activated and Deactivated.</p>

<p><b>Interval: </b>This is how often the script will auto check for updates. Click on the button to change between the available intervals. (5 day, 15 days, 30 days, 3 months, 6 months, 1 year)</p>

<p><b>Refresh: </b>Checks for updates again.</p>

<p><b>Update: </b>This button is only available in case there is a new update available. When clicked it opens the page for you to download the latest version. Simply install it again to update.</p>

<p><b>Semantic Versioning: MAJOR.MINOR.PATCH</b>
<ul> 
	<li> <b>MAJOR</b>: Big changes that might be incompatible with older versions. </li>
	<li> <b>MINOR</b>: Significant changes, like adding new tools or big features. </li>
	<li> <b>PATCH</b>: Small changes used to fix issues or improve existing tools. </li>
</ul>

</p>

<br>
</div>

<!-- Batch Processor -->
<div>
<h1>Batch Processor</h1>
<p>Batch Processor automates a repeatable sequence of work across one or more Maya scenes. It is intended for production jobs that would be slow or error-prone to perform manually, such as importing files, running scripts, validating scenes, retargeting animation, exporting deliverables, and capturing previews. Projects are saved as readable files, so the same process can be reviewed, reused, and run again without rebuilding the task list.</p>

<p><b>Main settings and workflow:</b></p>
<ol>
  <li>Create a new batch project or open an existing project file.</li>
  <li>Configure the project directory and any path templates used by the tasks. Paths can use project and neighboring-task variables so outputs remain organized when the input changes.</li>
  <li>Add tasks to the tree, reorder or duplicate them, and disable optional steps when needed. Select a task to edit its settings in the attribute panel.</li>
  <li>Click <b>Validate</b> to check paths and task settings before processing. Use <b>Run</b> to start at the first enabled task or <b>Run Selected</b> to start at the selected task.</li>
  <li>Review the tracker and logs for succeeded, skipped, or failed work items before using the generated files.</li>
</ol>

<p><b>Project task numbering:</b> Use <code>{task-idx-padded}</code> for a padded task number
(<code>01</code>, <code>02</code>) or <code>{task-index}</code> for an unpadded number
(<code>1</code>, <code>2</code>). The task's regular <b>I/O Index</b> checkbox controls participation.</p>

<p><b>Task numbering within segments:</b> Use <code>{seg-task-idx-padded}</code> for a padded task number
(<code>01</code>, <code>02</code>) or <code>{seg-task-index}</code> for an unpadded number
(<code>1</code>, <code>2</code>). These counters restart at each <b>Start New Segment</b> input boundary
or <b>Add Separator</b> divider. For example, <code>{project-dir}/{task-dir}/{seg-task-idx-padded}_export</code>
lets corresponding tasks in separate segments use the same output folder. The regular <b>I/O Index</b>
checkbox controls participation in both project and segment numbering. An unchecked task resolves
to <code>00</code>/<code>0</code> and does not advance either counter.
<b>Ignore Disabled Tasks for Index</b> applies to both counters; disabled boundaries still
restart the segment counter.</p>

<p><b>Neighbor task numbering:</b> Use <code>{previous-task-idx-padded}</code>,
<code>{previous-previous-task-idx-padded}</code> (also <code>{pre-previous-task-idx-padded}</code>),
or <code>{next-task-idx-padded}</code> for padded project numbers. For each neighbor's number within
its own segment, use <code>{seg-previous-task-idx-padded}</code>,
<code>{seg-previous-previous-task-idx-padded}</code> (also <code>{seg-pre-previous-task-idx-padded}</code>),
or <code>{seg-next-task-idx-padded}</code>. Replace <code>-idx-padded</code> with <code>-index</code>
for unpadded values. Neighbor lookup skips disabled tasks; missing or excluded neighbors resolve to
<code>00</code>/<code>0</code>. Older neighbor <code>-idx</code> names remain available in Python script
environments and custom queries for compatibility.</p>

<p><b>Available tasks:</b> Tasks are grouped by purpose in the task menu.</p>
<ul>
  <li><b>Input Files:</b> Finds source files or folders and starts an input segment.</li>
  <li><b>Import/Open Maya:</b> Imports or opens a Maya scene for the current process.</li>
  <li><b>Python:</b> Runs inline Python or a configured Python script.</li>
  <li><b>Rename:</b> Applies a consistent name to the current work item.</li>
  <li><b>Map Hierarchy:</b> Maps relationships between source and target hierarchies.</li>
  <li><b>Command:</b> Runs a program or shell command (System Shell or PowerShell) and streams its output into the batch log. Supports arguments, a working directory, extra environment variables, accepted exit codes, and a Fail/Warning/Ignore failure action. <b>Wait Until Ready</b> waits for a URL, port, file, or check command (for example, start a Docker container and wait for its health URL). <b>Launch And Continue</b> opens a program without waiting for it. Runs once per item, or once before or after all jobs.</li>
  <li><b>MotionBuilder:</b> Runs a script in MotionBuilder.</li>
  <li><b>Blender:</b> Runs a script in Blender.</li>
  <li><b>Unreal Engine:</b> Runs a script in Unreal when the executable is configured.</li>
  <li><b>Save Maya File:</b> Saves the current Maya result to an output file.</li>
  <li><b>USD Export:</b> Exports the current scene or result as USD.</li>
  <li><b>FBX Export:</b> Exports the current scene or result as FBX.</li>
  <li><b>Retarget:</b> Applies a GT Retargeter definition to animation.</li>
  <li><b>HumanIK Retarget:</b> Retargets animation through Maya HumanIK.</li>
  <li><b>Build Auto Rig:</b> Builds an Auto Rigger project as a batch step.</li>
  <li><b>Clip Split:</b> Separates an animation range into individual clips.</li>
  <li><b>Clip Snapshot:</b> Creates a saved snapshot of an animation clip.</li>
  <li><b>Annotation Snapshot:</b> Stores and restores Annotation Tracker data for a sequence of files.</li>
  <li><b>Report:</b> Collects read-only information about the processed files into a report.</li>
  <li><b>Delete Path:</b> Deletes files under a configured project path.</li>
  <li><b>Archive:</b> Compresses selected results into an archive.</li>
  <li><b>Validate Scene:</b> Runs the configured Maya scene validators.</li>
  <li><b>Validate Integrity:</b> Checks files for expected integrity and availability.</li>
  <li><b>Validate Parity:</b> Compares folders for matching contents.</li>
  <li><b>Validate Animation:</b> Scores the animation of each Maya scene, FBX, or USD file from 0 to 100 with configurable checks (jitter, pops, foot sliding, ground contact, limb intersection, and more). Set <b>Skeleton</b> to None for General checks only, or pick a skeleton to add the Biped checks. Optionally stores the score as a Maya attribute, exports graphs, and runs a post-script. Can run once before or after all jobs, on its own, without input files.</li>
  <li><b>Repair Animation:</b> Patches the issues found by the animation checks (foot sliding, pops, jitter, ground contact, limits, and more) and keeps only repairs that raise the score. Issues come from an evaluation inside the task or from a Validate Animation report (batch or per-file JSON, or a folder of them). Choose which checks may be repaired and how (Auto ladder or a specific repair, with per-check score limits and parameter overrides), skip files by result, score, or name, and set the acceptance rules (one check at a time or all at once, minimum gain, check drop guard). Patched files go to the task folder (or over the incoming file with <b>Modify</b>); unpatched files are copied, passed on, or stopped. Supports <b>Dry Run</b>, a <b>Preview On Current Scene</b> action that restores the scene, repair summaries and JSON reports, and a patch manifest of the kept steps.</li>
  <li><b>Validate Python:</b> Runs a custom inline or external Python validation script that reports errors, warnings, and skips for each file.</li>
  <li><b>Capture Thumbnail:</b> Saves a representative image of the result.</li>
  <li><b>Capture Playblast:</b> Creates a playblast from the processed scene.</li>
</ul>
<p>Hover over task fields for accepted values and file-handling behavior. Keep destructive cleanup tasks disabled until the input, output, and validation steps have been tested on a small sample.</p>
</div>

<!-- Attributes to Python -->
<div>
<h1>Attributes to Python</h1>
<p>Attributes to Python converts channel box values and user-defined attributes into reusable Python commands. It is useful for recording a setup, reproducing attribute values on another object, or learning the equivalent <code>maya.cmds</code> operations.</p>
</div>

<!-- Color Manager -->
<div>
<h1>Color Manager</h1>

<img src="./media/color_manager.jpg" align="right"
     alt="Color Manager GUI">

<p>Script for quickly coloring elements in Maya.<br>Feedback is given through inView messages at the left bottom corner.</p>
<br>
<p><b>Modes: </b><br>- Drawing Override: Utilize "Object > Object Display > Drawing Overrides" to set color.<br>- Wireframe Color:  Utilize "Display > Wireframe Color..." to set color.</p>
<br>
<p><b>Target: </b><br>- Transform:  Colorize actual selection. Usually a "transform"<br>- Wireframe Color:  Colorize the shape node inside the transform</p>
<br>

<img src="./media/color_manager_sample_b.gif" align="right"
	 alt="Path Manager Sample B">
<img src="./media/color_manager_sample_a.gif" align="right"
	 alt="Path Manager Sample A">

<p><b>Current Color: </b><br>The color used in the operation. Click on the color to open Maya's color picker.</p>

<p><b>Color Presets: </b><br>A list of common colors. When clicked it sets the color.</p>

<p><b>Set Color For: </b><br>- Outliner:  Control the outliner color
<br>- Wireframe Color:  Control the wireframe color seen in the viewport</p>
<br><br><br><br><br>

</div>

<!-- Outliner Sorter -->
<div>
<h1>Outliner Sorter</h1>
<img src="./media/outliner_sorter.jpg" align="right"
     alt="Renamer GUI">

<p>Script for sorting outliner hierarchies. Options will not re-parent objects, only change their order.</p>

<p><b>Utilities / Settings: </b>
<br>- Move Up: Moves the selected objects up in the hierarchy order.
<br>- Move Down: Moves the selected objects down in the hierarchy order.
<br>- Move Front: Moves the selected objects to the top of the hierarchy order.
<br>- Move Back: Moves the selected objects to the bottom of the hierarchy order.
<br>- Shuffle: Randomizes the order of the selected objects.</p>

<p><b>Sort Ascending/Descending:</b>
<br>Determines if the output of the operations will be in an increasing order or decreasing.
</p>

<p><b>Sort by Name: </b>
<br>- Re-order selected elements based on their names. For example:
<br>"Object_B", "Object_C", "Object_A", would become:
<br>"Object_A", "Object_B", "Object_C"
<br>This also works with numbers. It reads the letters from left to right.</p>

<p><b>Sort by Attribute: </b>
<br>- Re-order selected elements based on an attribute. For example:
<br>"Object_B.ty" = 5, "Object_C.ty" = 10, "Object_A" = 1, would become:
<br>"Object_C.ty" = 10, "Object_B.ty" = 5, "Object_A" = 1 (matching the order of the values)
<br>You can also use user-defined/custom attributes by filling the text-field on top of the "Sort by Attribute" button.</p>

<br>

</div>

<!-- Path Manager -->
<div>
<h1>Path Manager</h1>
<img src="./media/path_manager.gif" align="right"
     alt="Path Manager GUI">
	 
<p>This script displays a list with the name, type and path of any common nodes found in Maya.<br><br>You can select the node listed by clicking on it or change its name or path by double clicking the cell.

The icon on the left describes the validity of the path. If the file or directory is found in the system it shows a green confirm icon otherwise it shows a red icon.</p>

<p><b>Auto Path Repair: </b>This function walks through the folders under the provided directory looking for missing files. If it finds a match, the path is updated.</p>

<p><b>Search and Replace: </b>This function allows you to search and replace strings in the listed paths.</p>

<p><b>Refresh: </b>Re-populates the list while re-checking for path validity.</p>

<p><b>Search Path: </b>A directory path used when looking for missing files.</p>

<p><b>Supported Nodes: </b>
<br>file (UDIMS and Image Sequences), audio, cacheFile, AlembicNode, BifMeshImportNode, gpuCache, MASH_Audio, aiPhotometricLight, aiStandIn, aiVolume, RedshiftProxyMesh, RedshiftVolumeShape, RedshiftNormalMap, RedshiftDomeLight, RedshiftIESLight, imagePlane</p>

<br><br>

</div>

<!-- Renamer -->
<div>
<h1>Renamer</h1>
<img src="./media/renamer.jpg" align="right"
     alt="Renamer GUI">
<img src="./media/renamer_sample.gif" align="right"
     alt="Renamer Sample">

<p>Script for quickly renaming multiple objects.<br>Feedback is given through inView messages at the left bottom corner.</p>

<p><b>Modes: </b><br>- Selected: uses selected objects when renaming.<br>- Hierarchy: uses hierarchy when renaming.<br>- All: uses everything in the scene (even hidden nodes)</p>

<p><b>Other Tools: </b><br>- Remove First Letter: removes the first letter of a name.<br>If the next character is a number, it will be deleted.<br>- Remove Last Letter: removes the last letter of a name.<br>- U-Case: makes all letters uppercase.<br>- Capitalize: makes the 1st letter of every word uppercase.<br>- L-Case: makes all letters lowercase</p>

<p><b>Rename and Number / Letter: </b>Renames selected objects and add a number or a letter to them.
<br>- Use Source : Keeps the original name and only adds the number/letter.
<br>- Start # : first number when counting the new names.
<br>- Padding : how many zeros before the number. e.g. "001".
<br>- Uppercase : Makes the letter uppercase.
</p>

<p><b>Prefix and Suffix: </b><br>Prefix: adds a string in front of a name.<br>Suffix: adds a string at the end of a name.<br> - Auto: Uses the provided strings to automatically name objects according to their type or position.<br>1st example: a mesh would automatically receive "_geo"<br>2nd example: an object in positive side of X, would automatically receive "left_: .<br> - Input: uses the provided text as a prefix or suffix.</p>

<p><b>Search and Replace: </b>Uses the well-known method of search and replace to rename objects.</p>
<br>
</div>

<!-- Selection Manager-->
<div>
<h1>Selection Manager</h1>
<img src="./media/selection_manager.jpg" align="right"
     alt="Selection Manager GUI">

<p>This script allows you to update selections to contain (or not) filtered elements. You can also save and load previous selections.</p>
<p><b>Element Name: </b>This option checks whether an object name contains or does not contain the provided text.</p>
<p><b>Element Type:  </b>This filter will check the type of the element to determine if it should be part of the selection or not.</p>
<p><b>Element Type > Behavior (Dropdown Menu): </b>Since most elements are transforms, you can use the dropdown menu "Behavior" to determine how to filter the shape element (usually hidden inside the transform). <br>(You can consider transform, shape, both or ignore it)</p>

<p><b>Visibility State: </b>Selection based on the current state of the node's visibility attribute.</p>

<p><b>Outliner Color (Transform): </b>Filters the option under Node > Display > Outliner Color. In case you're unsure about the exact color, you can use the "Get" button to automatically copy a color.</p>

<p><b>Store Selection Options: </b><br>Select objects and click on "Store Selection" to store them for later.<br>Use the "-" and "+" buttons to add or remove elements.<br>Use the "Reset" button to clear your selection.</p>

<p><b>You can save your selection in two ways: </b><br>As a set: creates a set containing your selection.<br> As text: creates a txt file containing  the code necessary to recreate selection.</p>

<p><b>Create New Selection: </b>Uses all objects as initial selection<br><b>Update Current Selection: </b>Considers only selected objects</p>
<br>
</div>

<!-- Script Library -->
<div>
<h1 id="script-library">Script Library</h1>

<p>Script Library stores, organizes, and runs a personal collection of quick Python scripts. It is useful for small Maya actions that you run often but do not want to maintain as individual shelf buttons or separate files. The library stores its managed <code>.py</code> files and metadata in your GT Tools user files folder.</p>

<p><b>Quick workflow:</b></p>
<ol>
  <li>Enable <b>Edit Mode</b> and click <b>Add</b>, or import an existing Python script.</li>
  <li>Set the display name, edit the script content, and optionally add a description.</li>
  <li>Save the changes, or enable <b>Auto Save Changes</b> to save as fields are edited.</li>
  <li>Return to use mode, select the script, and click <b>Run</b>. You can also right-click a list item to run it, open its file, or add it to the current Maya shelf.</li>
</ol>

<p><b>Organizing scripts:</b><br>The search field matches display names, file names, and descriptions. Each item can have a package icon, a copied custom image, or a viewport snapshot; it can also be hidden from use mode without being deleted. The script file name and the display name are separate, so a file can retain a stable technical name while using a friendlier label in the library.</p>

<p><b>Importing and sharing:</b><br><b>Import Script</b> accepts Python files and individual <code>.gtscript</code> archives. <b>Export Script</b> creates a self-contained <code>.gtscript</code> archive containing the script and any managed custom icon or snapshot. <b>Export Library Backup</b> creates a <code>.gtscriptlib</code> archive for the complete library. When a library backup contains a script with the same stable ID, the import flow offers to replace that script while preserving other library entries.</p>

<p><b>Safety:</b><br>Running a library item executes its Python code in Maya. Only import or run scripts from trusted sources, and review scripts before adding them to a shared shelf or library backup.</p>

<br>

</div>

<!-- Transfer Transforms -->
<div>
<h1>Transfer Transforms</h1>

<img src="./media/transfer_transforms.jpg" align="right"
     alt="Transfer Transforms GUI">

<p>Script for transferring translate, rotate or scale data from one object to another.</p>

<p><b>Transfer (Source/Targets): </b><br>1. Select Source 1st<br>- Wireframe Color:  Utilize "Display > Wireframe Color..." to set color.</p>

<p><b>Target: </b><br>- Transform:  Colorize actual selection. Usually a "transform"<br>2. Select Targets 2nd,3rd...<br>3. Select which transforms to transfer (or maybe invert)</p>

<p><b>Transfer from one side to the other: </b><br>"From Right to Left" and From Left To Right" functions.</p>
<p>1. Select all elements
<br>2. Select which transforms to transfer (or maybe invert)
<br>3. Select one of the "From > To" options
<br>e.g. "From Right to Left" : <br>Copy transforms from objects
with the provided prefix "Right Side Tag" to objects 
with the provided prefix "Left Side Tag".</p>

<p><b>Copy and Paste Transforms: </b>
<br>As the name suggests, it copy transforms, which populates the text fields, or it pastes transforms from selected fields back to selected objects.</p>

<p><b>Export and Import Transforms: </b>
<br>Exports a file containing Translate, Rotate, and Scale data for every selected object.
<br>When importing, it tries to find the same elements to apply the exported data.</p>

<br>

</div>

<!-- Curve Library -->
<div>
<h1>Curve Library</h1>
<p>Curve Library is a visual catalog for reusable Maya NURBS and Bezier curves. It gives animators and riggers a quick way to browse the curves shipped with GT Tools, the package's control shapes, and personal curves saved to the user library. Selecting an item shows its preview and description, while <b>Build</b> creates a new curve in the current scene.</p>

<p><b>Main settings and actions:</b></p>
<ul>
  <li><b>Search:</b> Filters the library as you type.</li>
  <li><b>Build:</b> Creates the selected curve or control in Maya. Package curves are read-only library content; building them creates the scene object.</li>
  <li><b>Save Curve:</b> Stores the selected NURBS or Bezier curve as a user-defined item.</li>
  <li><b>Delete Curve:</b> Removes the selected user-defined curve from the user library.</li>
  <li><b>Create Snapshot:</b> Updates the preview image for a user-defined curve.</li>
  <li><b>Edit Parameters:</b> Opens the parameter editor for controls that expose customizable build options.</li>
</ul>

<p><b>How to start:</b> Open the tool from <b>GT Tools &gt; Curves &gt; Curve Library</b>, search for a shape or browse the list, select an item, and click <b>Build</b>. To create a personal entry, select a curve in the scene, click <b>Save Curve</b>, provide a unique name, and refresh or select the new user item. Package curves and controls cannot be deleted; only user-defined entries expose the delete and snapshot actions.</p>
</div>

<!-- Extract Python Curve -->
<div>
<h1>Curve to Python</h1>

<img src="./media/curve_to_python.jpg" align="right"
     alt="Generate Python Curve GUI">

<p>This script generates the Python code necessary to create a selected curve.<br>Helpful for when you want to save a curve to your shelf or to add it to a script.</p>

<p><b>How to use it:</b>
<br>1. Make sure you delete the curve's history before generating the code.
<br>2. Select the curve you want to convert to code.
<br>3. Click on the "Generate" button to generate the code.</p>

<p><b>Add import "maya.cmds": </b><br>Adds a line that imports Maya's cmds API. This is necessary for when running python scripts.</p>

<p><b>Force Open: </b><br>Doesn't check if the curve is periodic leaving it open.</p>

<p><b>"Generate" button:</b><br>Outputs the python code necessary to create the curve inside the "Output PYthon Curve" box.</p>

<p><b>Run Code: </b><br>Attempts to run the code (or anything written) inside  "Output Python Curve" box  </p>
<p><b>Save to Shelf: </b><br>Saves the code (or anything written) inside "Output Python Curve" box as a shelf button.</p>

<br>

</div>

<!-- Generate Text Curve -->
<div>
<h1>Generate Text Curve</h1>

<img src="./media/generate_text_curve.jpg" align="right"
     alt="Generate Text Curve GUI">

<p>This script creates merged curves containing the input text from the text field. <br>(All shapes go under one transform)</p>

<p><b>How to use it:</b>
<br>1. Select what font you want to use.
<br>2. Type the word you want to create in the "Text:" text field.
<br>3. Click on the "Generate" button.</p>

<p>You can create multiple curves at the same time by separating them with commas ",".</p>

<p><b>Current Font: </b><br>Click on the button on its right to change the font</p>

<br>

</div>

<img src="./media/utilities_curves.jpg" align="right"
     alt="GT Utilities Curves">

<h3>Combine Curves</h3>
<p>Moves the curve shapes of the selected curves into one transform. If a Bezier curve is found, the utility can convert it to NURBS before combining.</p>

<h3>Separate Curves</h3>
<p>Parents every curve shape under a new transform, separating the selected curves into individual transforms.</p>

<!-- Extract Curve State -->
<div>
<h1>Extract Curve State</h1>

<img src="./media/extract_curve_state.jpg" align="right"
     alt="Extract Curve State GUI">

<p>This script generates the Python code necessary to recreate a curve shape state.</p>

<p><b>How to use it:</b>
<br>1. Select the curve (or curve's transform) you want to convert to code.
<br>2. Click on the "Generate" button to generate the code.</p>

<p><b>"Extract State" button:</b><br>Outputs the python code necessary to recreate the current curve shape inside the "Output PYthon Curve" box.</p>

<p><b>Run Code: </b><br>Attempts to run the code (or anything written) inside  "Output Python Code" box  </p>
<p><b>Save to Shelf: </b><br>Saves the code (or anything written) inside "Output Python Code" box as a shelf button.</p>

<br>

</div>

<!-- Kimodo Generator -->
<div>
<h1>Kimodo Generator</h1>
<img src="../gt/ui/resources/icons/tool_kimodo_generator.svg" height="72" align="right" alt="Kimodo Generator icon">

<p>Generate animation in Maya from text, timed poses, and root paths using Kimodo in Docker, WSL, a native Windows
Python environment, or an existing bridge server on another machine. Maya only needs GT Tools; Kimodo and Torch run
outside Maya. Docker packages a reproducible GPU environment, while existing WSL/Windows installations remain supported.</p>

<p><b>Docker setup:</b> choose <b>Start in Docker</b>, select a dedicated deployment folder, click
<b>Prepare Deployment</b>, configure its Hugging Face credential if needed, then <b>Build Image</b> and
<b>Connect / Start</b>. Configuration, secrets, model caches, jobs, and logs stay under the selected folder.
The encoder stays private inside Docker. For a container on another machine, use <b>Connect to existing bridge</b>
with its host URL and access token. See the
<a href="../gt/tools/kimodo_generator/docker/README.md">Docker deployment guide</a> for storage, updates, networking,
GPU settings, and Batch Processor configuration. On Windows, Docker Desktop GPU support uses WSL2.</p>

<p><b>Alternative setup: install Kimodo in WSL</b></p>
<ol>
  <li><b>Install WSL.</b> Follow Microsoft's
  <a href="https://learn.microsoft.com/en-us/windows/wsl/install">official WSL installation guide</a>.
  On a current Windows version, the quick-start command is <code>wsl --install</code> from an elevated PowerShell
  window. Restart Windows if prompted.</li>
  <li><b>Install a Linux distribution.</b> WSL runs a Linux distribution (often informally called an image) alongside
  Windows. To choose one, run <code>wsl --list --online</code>, then install it with
  <code>wsl --install -d Ubuntu</code> (or replace <code>Ubuntu</code> with the distribution name you chose).
  Launch the distribution once from the Start menu and create its Linux username and password. See Microsoft's
  <a href="https://learn.microsoft.com/en-us/windows/wsl/install">distribution installation instructions</a> and
  Canonical's <a href="https://ubuntu.com/wsl/docs/latest">official Ubuntu on WSL guide</a>.</li>
  <li><b>Install Kimodo inside that distribution.</b> Follow NVIDIA's
  <a href="https://research.nvidia.com/labs/sil/projects/kimodo/docs/getting_started/installation.html">official
  Kimodo installation guide</a>, including its environment and GPU prerequisites. Keep Kimodo and its dependencies
  in the Linux environment; do not install them into Maya's Python.</li>
</ol>

<p>After setup, launch Maya and connect using the WSL mode described below. The tool can query available WSL
distributions, launch the bridge with the selected Kimodo environment, and make requests from Maya. GT Tools does not
install WSL, a Linux distribution, CUDA, or Kimodo itself.</p>

<p><b>How to use it:</b></p>
<ol>
  <li>Open <b>GT Tools &gt; Animation &gt; Kimodo Generator</b>. In <b>Connection</b>, enter your bridge URL
  (normally <code>http://127.0.0.1:7861</code>). To launch locally, choose WSL or Windows and enter the Kimodo
  Python environment with <b>Browse Folder</b>; WSL distributions can be discovered with <b>Query WSL</b>.
  You may enter either the environment folder (for example <code>/home/user/kimodo_env</code>) or its Python
  executable; environment folders are resolved automatically. The last selected or entered WSL distribution is
  saved immediately, even if startup later fails. Optional <b>Auto-connect on launch</b> runs the same action from
  your saved connection settings when the tool opens. Click <b>Connect / Start</b> to connect manually.</li>
  <li>The Connection tab's <b>Bridge control</b> explains and manages the separate server process.
  <b>Test Bridge</b> reports its WSL/Windows location, PID, Python/code paths, job store, device, encoder URL,
  and activity. <b>Test Text Encoder</b> probes from the bridge's network, including private Docker services.
  <b>Stop Bridge</b> refuses active jobs;
  <b>Restart Bridge</b> redeploys current GT Tools code for WSL/Windows modes and reconnects. Both preserve jobs,
  model caches, downloads, and independently managed/detached encoders. A legacy child encoder may stop during its
  one-time manual upgrade and should be tested afterward. <b>Open bridge console window</b> is enabled and saved by
  default for local launches. Its banner identifies the Kimodo Bridge and shows its address, PID, job directory, and
  server output; closing that console stops the bridge. Known Torch and Hugging Face progress noise is hidden. Direct,
  flushed job lines always show the submission time and queue position, then only main stages, generation progress
  in 10% increments, and an explicit final 100%, failure, or cancellation. Internal encoder/preparation/finalization
  transitions are omitted. Disable the console to use
  a hidden process and the startup log reported in Bridge status. The workspace launch batch starts only the encoder
  and Demo UI.</li>
  <li>The <b>Summary</b> tab reviews the current connection, generation request, constraints, output automation,
  HumanIK configuration, and job counts. Its <b>Generate Motion</b> button submits the same validated request as the
  Generate tab. Tabs are ordered Connection, Generate, Constraints, HumanIK, Summary, and Results.</li>
  <li>In <b>Generate</b>, select a discovered model and enter one or more text segments with durations.
  Choose the seed and sample count. Open <b>Advanced Settings</b> for foot cleanup, guidance, transition overlap,
  and initial heading. <b>Download Model</b> queues an explicit model download
  in the server environment; model access must already be authorized there.</li>
  <li>For pose guidance, open <b>Constraints</b>, click <b>Create Pose Skeleton</b>, rotate its joints in Maya,
  set a destination clip frame, and click <b>Capture Pose</b>. Repeat for multiple poses. Edit timing,
  duplicate, enable/disable, or preview individual keys from the table's right-click menu. The same menu provides
  <b>Load Constraints JSON</b> (which accepts demo exports) and <b>Save Constraints JSON</b>.</li>
  <li>Use <b>Validate Request</b>, then <b>Generate Motion</b>. The interface stays available while the server
  processes the job. In <b>Results</b>, choose the <b>Download folder</b>, download the artifacts, choose a sample,
  and click <b>Import Sample</b>. Folder choices save immediately through Prefs; the default is
  <code>PackageCache/kimodo/downloads</code>, restored with the <b>Reset to Package Cache</b> button.
  <b>Auto-download finished results</b> is enabled by default and persistent. Status distinguishes ready-to-download,
  downloaded and missing local files; Download Results repairs missing files without overwriting existing artifacts.</li>
  <li><b>Auto-create Maya + HumanIK files</b> is also enabled by default and persistent. After download, a separate
  local Maya process saves <code>motion.ma</code> (and one scene per additional sample) beside the motion JSON.
  Scenes contain animation at its native FPS from frame 1 and a locked HumanIK definition, using HumanIK overrides
  or built-in defaults. Your open scene stays untouched. <b>Create Maya Files</b> runs/retries manually; existing
  verified exports are reused, edited files are never overwritten, and missing scenes are flagged. With
  <b>Auto-import Maya file</b> enabled, <b>Import all samples into one scene</b> (checked by default) imports each
  generated sample under its own namespace; <b>Force-clear scene before import</b> clears the scene once before that
  batch. Auto-adjust frame rate and auto-match frame range update Maya's scene settings for the generated motion.
  Automatic processing runs while the tool is open; disabling auto-download requires downloading manually first.</li>
  <li><b>Print Server Location</b> prints the selected job's actual server directory in the Script Editor and status
  field: a Linux path for WSL, or a Windows path for native Windows. Restart an older bridge with the updated code
  to enable this field. Automatic Maya export uses local mayapy and needs no additional WSL dependencies.</li>
  <li>The Results tab groups the normal flow into <b>Automatic Processing</b>, <b>Jobs</b>, and
  <b>Selected result</b>. Less common retry, cleanup, and diagnostic actions live in collapsed sections.
  The recovery area is titled <b>Recovery And Job Management</b>.
  Open Results Folder and current-scene import remain fixed at the bottom while the categorized controls scroll.
  Jobs include their bridge submission time in the local timezone. Status and stage text use title case; Stage / Model
  also summarizes the immutable model, duration, segment count, and step count. Right-click any Generate, Constraints,
  or Results table for actions suited to that table, including add/duplicate/copy/paste where the data is editable,
  pose-type changes for captured pose constraints, and refresh/download/import/copy/cleanup for server jobs. The Jobs
  menu also exposes Clear Finished and Clear All History. Status
  and constraint Use cells are centered. User-adjusted widths for the Generate,
  Constraints, and Results tables persist when the tool is reopened.
  Generate defaults to one motion, so the
  Sample chooser stays hidden; it appears only when a request explicitly asks for 2-8 alternatives.</li>
  <li><b>Clear Finished</b> or <b>Clear All History</b> confirms cleanup of tracked server/WSL job files and optional
  local artifacts. Active jobs are cancelled before deletion. Automatic Maya files and their verification receipts,
  edited/extra local files, imported Maya animation and
  model weights are preserved. Failed cleanup retains history for retry. An older Kimodo bridge must be restarted once
  with the updated code to support deletion; no additional WSL dependencies are required.</li>
  <li>The animation imports into a fresh namespace, preserving scene units and timing settings. Select its group
  or a joint and click <b>Add HumanIK Definition</b> to characterize it using the built-in SOMA77 mapping and
  rest T-pose, preserving existing animation. With nothing selected, the current pose source or latest import is used.</li>
  <li>The <b>HumanIK</b> tab offers optional character name, definition XML, T-pose file or reference frame,
  and definition locking. Leave overrides blank for automatic defaults. XML and .pose files use the same
  formats as the batch processor; pose values use current Maya scene units. Blank fields automatically use the
  default Kimodo definition and T-pose, with character name <b>kimodo</b> (numbered only if occupied).
  Settings persist in preferences. The tab is source-only: <b>Export Pose</b>, <b>Export Source HIK</b>,
  <b>Apply Pose To Source</b>, and <b>Import Source HIK</b>. Pose testing confirms current-frame key changes and supports Undo.
  There are no target-rig settings or retargeting actions in this tool.
  Kimodo Generator and GT Retargeter remain independent; neither opens or controls the other's window.</li>
</ol>

<p><b>Constraints and persistence:</b> UI clip frames start at 1; JSON frame indices start at 0. Full-body,
hand, and foot keys use Kimodo skeleton pose data. Root paths can be captured from ordered locators or a curve
with explicit destination frames. <b>Automatically add HumanIK to new pose skeletons</b> is checked by default;
new authoring skeletons are grounded and unkeyed, ready for manual posing or driving through Maya HumanIK.
The option persists with the generation definition and preferences. In Python, use
<code>KimodoGenerationDefinition(..., auto_humanik=True).create_pose_skeleton(client.skeleton())</code>.
HumanIK is a local authoring option, not a generation-server requirement. A placement group defines generation space.
Save/load setups preserve prompts
and named constraints; preferences retain connection settings and job history. Bearer tokens are not saved.</p>

<p><b>Connection notes:</b> Port 7860 belongs to Kimodo's browser demo and is not the GT generation API.
The bridge uses 7861 by default and can reuse/start the text encoder at 9550. Close the demo process if its
resident models leave insufficient GPU memory. GT Tools does not install CUDA or Kimodo dependencies.
The bridge runs inside the selected WSL distribution for WSL mode, or in native Windows Python for Windows mode.
Closing Maya does not stop it. A legacy bridge requires one manual process stop before management buttons become
available; after Connect / Start deploys the current code, future stop/restart operations are handled in Maya.
The detailed workspace guide is in <code>assets/kimodo/kimodo.md</code>. Constraint authoring uses SOMA77;
pose constraints must match the selected model's output skeleton.</p>
</div>

<!-- Mesh Morpher -->
<div>
<h1>Mesh Morpher</h1>
<p>Mesh Morpher uses cached RBF data to transfer a shape relationship from a source/target mesh pair onto one or more subject meshes with matching topology. This is useful for generating consistent variations, transferring a sculpted shape to another mesh, or producing a family of reshaped outputs without manually editing every vertex.</p>

<p><b>Main settings and workflow:</b></p>
<ol>
  <li>Create an RBF cache with <b>Create Cache from Selection...</b> by selecting the source mesh first and the target mesh second. Existing cache data can also be loaded with <b>Load Definitions</b>.</li>
  <li>In <b>Subject Meshes</b>, click <b>Add Selected</b> to add clean meshes with matching topology. Check the subjects that should be generated; double-click a name to edit it.</li>
  <li>Select a subject and configure its post-processing tabs. These settings are stored per subject.</li>
  <li>Use <b>Save Definitions</b> to preserve the cache, subject, and add-on configuration as JSON, then click <b>Generate Reshaped Meshes</b> to create duplicated outputs.</li>
</ol>

<p><b>Available post-processing add-ons:</b></p>
<ul>
  <li><b>Delta Mush:</b> Smooths selected vertex regions on the reshaped result with masked Delta Mush layers.</li>
  <li><b>Masking:</b> Limits the morph influence to selected vertex ranges and can preserve specified translations.</li>
  <li><b>Anchor:</b> Keeps a chosen vertex or anchor point aligned while applying the morph to a region.</li>
  <li><b>Renaming:</b> Applies search/replace layers, an override, prefix, or suffix to generated mesh names.</li>
</ul>

<p>Start with one cache and one subject to verify topology and output naming before generating a larger set. NumPy and SciPy may be requested when the tool is launched because the RBF calculation depends on them.</p>
</div>

<!-- Mesh Library -->
<div>
<h1>Mesh Library</h1>
<p>Mesh Library is a searchable visual catalog for reusable polygon meshes, parametric meshes, and user-created mesh assets. It helps artists build common geometry into the current scene without repeatedly importing files or recreating the same primitives.</p>

<p><b>Main settings and actions:</b></p>
<ul>
  <li><b>Search:</b> Filters the list of available meshes.</li>
  <li><b>Build:</b> Creates the selected base, parametric, or user mesh in the current Maya scene.</li>
  <li><b>Save Mesh:</b> Exports the selected polygon or surface mesh into the user library.</li>
  <li><b>Create Snapshot:</b> Captures a new preview image for a user mesh.</li>
  <li><b>Edit Parameters:</b> Opens the parameter editor for parametric meshes before building them.</li>
  <li><b>Delete Mesh:</b> Removes a user mesh and its preview files after confirmation. Package and parametric entries are not deleted from the library.</li>
</ul>

<p><b>How to start:</b> Open <b>GT Tools &gt; Modeling &gt; Mesh Library</b>, search or browse the list, select an item, and click <b>Build</b>. To add a personal asset, select its mesh in Maya and click <b>Save Mesh</b>; the new entry is stored in the user mesh folder and can be previewed or rebuilt later.</p>
</div>

<!-- Transfer UVs -->
<div>
<h1>Transfer UVs</h1>

<img src="./media/transfer_uvs.jpg" align="right"
     alt="Transfer UVs GUI">

<p>Script used to quickly transfer UVs between objects. It allows you to export or import UVs or transfer them from an object to other objects in the scene.<br> This script automatically bakes the UVs onto the intermediate object allowing you to transfer UVs without generating history.</p>

<p><b>Export UVs: </b><br>Exports an OBJ file containing the model and its UVs (similar to simply exporting and OBJ file through the file menu)</p>
<p><b>Import UVs: </b><br>Imports the previously exported OBJ file and transfers its UVs to the intermediate object of your selection. It allows you to import the UVs without generating history.</p>
<p><b>Transfer from Source to Target(s) </b><br>Allows you to quickly transfer UVs from the first object in your selection to the other objects in the same selection. Thus, you first select your source, then your targets. This method will also use the intermediate object, so no construction history will be left behind.</p>

<br>

</div>

<img src="./media/utilities_modeling.jpg" align="right"
     alt="GT Utilities Modeling">

<h3>Preview All UDIMs</h3>
<p>Generates previews for all file nodes that use UDIM textures.</p>

<h3>Convert Bif to Mesh</h3>
<p>Converts selected Bifrost meshes into standard Maya meshes.</p>

<h3>Copy Material</h3>
<p>Copies a material from the selection for later application to another object or component selection.</p>

<h3>Paste Material</h3>
<p>Applies the material captured by <b>Copy Material</b> to the current selection.</p>

<!-- Auto Rigger -->
<div>
<h1>Auto Rigger</h1>
<p>Auto Rigger is a modular rig-building system. A project stores an ordered hierarchy of modules, proxy placement, module settings, and build options. Templates provide useful starting points, but modules can also be combined into custom character, creature, or prop rigs.</p>

<p><b>How to start:</b> Open <b>GT Tools &gt; Rigging &gt; Auto Rigger</b>, create a new project or load an existing one, and add modules to the project tree. Select each module to edit its attributes, drag modules to organize their hierarchy, and use <b>Build Proxy</b> to create a guide skeleton. Adjust the proxies, run the available validation steps, and click <b>Build Rig</b> only after the proxy layout and module settings are correct.</p>

<p><b>Main settings:</b> The project tree controls module order and parenting; each selected module exposes its own attributes in the right panel. Project actions can save, load, import, or export rig data, while build options control proxy generation, rig generation, scene handling, skin weights, validation, and optional capture/export steps. Tooltips on individual fields describe module-specific behavior.</p>

<p><b>Available modules:</b></p>
<ul>
  <li><b>Generic:</b> Provides a flexible base module for custom rig elements.</li>
  <li><b>Generic FK:</b> Builds a reusable forward-kinematics control chain.</li>
  <li><b>Generic IK:</b> Builds a reusable inverse-kinematics control chain.</li>
  <li><b>Root:</b> Establishes the rig hierarchy and global controls.</li>
  <li><b>Spine:</b> Creates a biped-style torso and spine controls.</li>
  <li><b>Head:</b> Builds neck, head, jaw, and related controls.</li>
  <li><b>Arm:</b> Creates a general-purpose arm chain.</li>
  <li><b>Attribute Hub:</b> Collects animator-facing attributes in one place.</li>
  <li><b>Socket:</b> Provides an attachment point for another module.</li>
  <li><b>Chain:</b> Builds a flexible multi-joint chain.</li>
  <li><b>Ribbon:</b> Creates a distributed ribbon-based rig system.</li>
  <li><b>Piston:</b> Builds a two-ended mechanical linkage.</li>
  <li><b>Pivot:</b> Adds a controllable pivot setup.</li>
  <li><b>Biped Arm:</b> Adds biped clavicle, arm, and hand behavior.</li>
  <li><b>Biped Fingers:</b> Creates configurable finger chains.</li>
  <li><b>Biped Leg:</b> Builds a biped leg and foot setup.</li>
  <li><b>Face MetaHuman:</b> Connects supported MetaHuman facial rig data.</li>
  <li><b>Animation Mass References:</b> Creates reference geometry for judging movement volume.</li>
  <li><b>Quad Front Leg:</b> Builds a quadruped front-leg setup.</li>
  <li><b>Quad Rear Leg:</b> Builds a quadruped rear-leg setup.</li>
  <li><b>Quad Spine:</b> Creates a quadruped-style torso and spine.</li>
  <li><b>Corrective Generic:</b> Adds a general corrective deformation setup.</li>
  <li><b>Corrective FK:</b> Adds driven corrective behavior to an FK chain.</li>
  <li><b>RBF Pose Loader:</b> Restores pose-reader data from an RBF setup.</li>
  <li><b>Distance Probe:</b> Measures distance changes during the build.</li>
  <li><b>Rotation Probe:</b> Measures rotation changes during the build.</li>
  <li><b>Group:</b> Organizes related modules in the project.</li>
  <li><b>Notes:</b> Stores project-specific information alongside the rig.</li>
  <li><b>New Scene:</b> Starts the build from a clean Maya scene.</li>
  <li><b>Import File:</b> Brings external scene content into the build.</li>
  <li><b>Skin Weights:</b> Imports or exports skinning data.</li>
  <li><b>NG Skin Weights:</b> Handles ngSkinTools2 weight data.</li>
  <li><b>Python:</b> Runs a custom Python step during the build.</li>
  <li><b>Export Skeletal Mesh:</b> Prepares skeletal mesh output.</li>
  <li><b>Save Scene:</b> Writes the current build result to a scene file.</li>
  <li><b>Load Scene:</b> Loads a scene as part of the build process.</li>
  <li><b>Shapes Snapshot:</b> Preserves control-shape changes.</li>
  <li><b>Camera Setup:</b> Creates or configures a project camera.</li>
  <li><b>Thumbnail Capture:</b> Captures a project preview image.</li>
  <li><b>Playblast Capture:</b> Captures a project preview movie.</li>
  <li><b>ROM Loader:</b> Loads range-of-motion poses.</li>
  <li><b>Enum Variants:</b> Manages named configuration choices.</li>
  <li><b>Picker Data:</b> Stores picker information for the rig.</li>
  <li><b>Collections:</b> Groups modules for organization.</li>
  <li><b>Validation:</b> Checks the project or scene at a chosen point.</li>
</ul>




<p><b>Build and scene modules:</b> New Scene starts from a clean scene, while Load Scene and Import File bring scene content into the process. Save Scene writes the current build result. Export Skeletal Mesh prepares skeletal output. Python runs a custom build script, Group organizes project steps, Notes records project information, and Validation checks the scene or project at a chosen point.</p>

<p><b>Presentation and diagnostics modules:</b> Thumbnail Capture, Playblast Capture, and Camera Setup create consistent project previews. Distance Probe and Rotation Probe measure changes during a build. Enum Variants manages named configuration choices that can alter project behavior.</p>

<p>Many modules expose specialized options that depend on the chosen rig and build stage. Hover over a field to read its tooltip before changing an unfamiliar setting.</p>
</div>

<!-- Add Offset Transform -->
<div>
<h1>Add Offset Transform</h1>

<img src="./media/add_offset_transform.jpg" align="right"
     alt="GT Add Offset Transform GUI">

<p>This script creates a inbetween transform for the selected elements.</p>

<p><b>Layer Type: </b>
<br>This pull-down menu determines what type object will be created.</p>

<p><b>Parent Type: </b>
<br>This pull-down menu determines where the pivot point of the generated element will be extracted from.</p>

<p><b>Outliner Color: </b>
<br>Determines the outliner color of the generated element.</p>

<p><b>New Transform Suffix: </b>
<br>Determines the suffix to be added to generated transforms.</p>

<br>

</div>

<!-- Add Sine Attributes -->
<div>
<h1>Add Sine Attributes</h1>

<img src="./media/add_sine_attributes.jpg" align="right"
     alt="GT Add Sine Attributes GUI">

<p>Create Sine attributes without using third-party plugins or expressions.
<br>Just select and object, then click on "Add Sine Attributes"</p>

<br>
<p><b>- Sine Attributes:</b>: The attribute holder will receive custom attributes to control how the stretchy system behaves.
<ul>
	<li><b>Time:</b> Multiplier for the time input (tick)</li>
	<li><b>Amplitude:</b> Wave amplitude (how high it gets)</li>
	<li><b>Frequency:</b> Wave frequency (how often it happens)</li>
	<li><b>Offset:</b> Value added after calculation, offset.</li>
	<li><b>Tick:</b> Time as seen by the sine system.</li>
	<li><b>Output:</b> Result of the sine operation.</li>
	<li><b>Abs Output:</b> Absolute output. (no negative values).</li>
</ul>
<p>
Added attributes don't affect your attribute holder in any way, it's up to you do create necessary connections that will determine how these new values will be used.<br>For example, connecting "sideOutput" to "translateY" will case the object to move up and down according to the side curve.

</p>

<br><br>

<!-- Connect Attributes -->
<div>
<h1>Connect Attributes</h1>

<img src="./media/connect_attributes.jpg" align="right"
     alt="GT Connect Attributes GUI">

<p>This script automates the creation of connections between attributes from source (output) and target (input).</p>

<p><b>Use Selection for Source and Target (s): </b>
<br>When this option is activated, you no longer need to load sources/target (s).
<br>You can simply select: 1st: source, 2nd, 3rd... : target(s)</p>
<p><b>Add Reverse Node:  </b><br>Adds a reverse node between connections.</p>
<p><b>Disconnect: </b><br>Break connections between selected nodes.</p>
<p><b>Force Connection (Overrides Existing): </b><br>Connects nodes even if they already have a connection.</p>

<p><b>Add Custom Node Between Connection: </b>
<br>Allows user to create a node between connections. (Excellent for controlling dataflow.)
<br>-Custom Node: Which node to create
<br>-Add Input Node: Creates one master control to update all in betweens.</p>

<p><b>Load Source/Target Objects: </b>
<br>Use these buttons to load the objects you want to use as source and target (s).</p>

<p><b>Source Attribute and Target Attributes: </b>
<br>Name of the attribute you want to connect. <br>Requirement: Use long or short name (no nice names)</p>

<p><b>List All Attributes and List Keyable Attributes: </b>
<br>Returns a list of attributes that can be used to populate the Source and Target Attributes fields.</p>

<br>

</div>

<!-- Create FK Driver -->
<div>
<h1>Create FK Driver</h1>

<img src="./media/create_fk_driver.jpg" align="right"
     alt="GT Create FK Driver GUI">

<p>This script generates FK controls for joints while storing their transforms in groups.
<br>Just select the desired joints and run the script.</p>

<p><b>Colorize Controls: </b>
<br>Automatically colorize controls according to their names (prefix). It ignores uppercase/lowercase.
<br>No Prefix = Yellow
<br>"l_" or "left_" = Blue
<br>"r_" or "right_" = Red</p>

<p><b>Select Hierarchy:  </b>
<br>Automatically selects the rest of the hierarchy of the selected object, thus allowing you to only select the root joint before creating controls.</p>

<p><b>(Advanced) Custom Curve: </b>
<br>You can change the curve used for the creation of the controls. Use the script "GT Generate Python Curve" to generate the code you need to enter here.</p>

<p><b>Joint, Control, and Control Group Tag: </b>
<br>Used to determine the suffix of the elements.
<br>Joint Tag is removed from the joint name for the control.
<br>Control Tag is added to the generated control.
<br>Control Group Tag is added to the control group.
<br>(The control group is the transform carrying the transforms of the joint).</p>

<p><b>Ignore Joints Containing These Strings:  </b>
<br>The script will ignore joints containing these strings. To add multiple strings use commas - ",".</p>

<br>

</div>

<!-- Influences to Python -->
<div>
<h1>Influences to Python</h1>

<img src="./media/influences_to_python.jpg" align="right"
     alt="GT Influences to Python GUI">

<p>This script generates the Python code necessary to select all joints influencing a skinCluster node.</p>

<p><b>How to use it:</b>
<br>1. Select bound meshes or surfaces.
<br>2. Click on the "Influences to Python" button to generate the code.</p>

<p><b>"Extract Influence Python" button:</b><br>Outputs the python code necessary to reselect the joints into the "Output PYthon Curve" box.</p>
<p><b>"Extract Influence Selection Sets" button:</b><br>Saves the bound joints as selection sets instead of Python. One set per mesh. (May or may not include mesh, according to checkbox settings.</p>

<p><b>Run Code: </b><br>Attempts to run the code (or anything written) inside  "Output Selection Command" box  </p>
<p><b>Save to Shelf: </b><br>Saves the code (or anything written) inside "Output Selection Command" box as a shelf button.</p>

<br>

</div>

<!-- GT Make Stretchy Legs -->
<div>
<h1>Make IK Stretchy</h1>

<img src="./media/make_ik_stretchy.jpg" align="right"
     alt="GT Make IK Stretchy GUI">

<p>This script makes an IK setup stretchy.
<br>Load an ikHandle and an attribute holder then click on "Make Stretchy"
<br>To use this script to its full potential, provide an object to be the attribute holder. (Usually the control driving the ikHandle)</p>

<p><b>Stretchy System Prefix:</b>
<br>As the name suggests, it determined the prefix used when naming nodes for the stretchy system.<br>If nothing is provided, it will be automatically named "temp".</p>

<p><b>Load IK Handle:</b>
<br>Use this button to load your ikHandle.The joints will be automatically extracted from it.</p>

<p><b>Load Attribute Holder:</b>
<br>Use this button to load your attribute holder.
<br>This is usually a control. A few custom attributes will be added to this object, so the user can control the stretchy system.</p>

<br>
<p><b>- Stretchy Attributes</b>: The attribute holder will receive custom attributes to control how the stretchy system behaves.
<ul>
	<li><b>Stretch:</b> Controls the amount of influence the stretch system has.</li>
	<li><b>Squash:</b> Controls the amount of influence the squash system has. If activated the IK joints will no longer bend as they will become smaller.</li>
	<li><b>Stretch From Source:</b> Whether or not the system should stretch from the base of the IK system.</li>
	<li><b>Save Volume:</b> This will automatically attempt to shrink or inflate the joints in the middle of the IK system to simulate the loss or gain of volume.</li>
	<li><b>Base Volume Multiplier:</b> Controls how much of the "Save Volume" output should be transferred to the base of the IK system.</li>
	<li><b>Minimum Volume:</b> Controls the minimum save volume scale value allowed for the joints in the stretchy system. "0.4" would be 40% of its original scale.</li>
	<li><b>Maximum Volume:</b> Controls the maximum save volume scale value allowed for the joints in the stretchy system. "2" would be double of its original scale.</li>
</ul></p>

<p>By default, the attribute holder determines the stretch, to change this behavior, constraint or parent the object "stretchyTerm_end" to another object.</p>

<br><br>

</div>

<!-- Mirror Cluster Tool -->
<div>
<h1>Mirror Cluster Tool</h1>

<img src="./media/mirror_cluster_tool.jpg" align="right"
     alt="GT Mirror Cluster Tool GUI">

<p>Script for mirroring clusters on mesh objects.</p>

<p><b>Step 1: </b>
<br>Load your mesh by selecting it in the viewport or in the outliner,<br> then click on "Select Mesh".
<br>Requirements: Must be one single mesh transform.</p>

<p><b>Step 2: </b>
<br>Load your clusterHandle by selecting it in the viewport or in the outliner,<br> then click on "Select Cluster".
<br>Requirements: Must be one single clusterHandle.</p>

<p><b>Step 3: </b>
<br>Select your mirror axis X, Y or Z. It will always mirror on the negative direction</p>

<p><b>Step 4: </b>
<br>To save time you can automatically rename the mirrored clusters using the search and replace text fields.
<br>For example search for "left_" and replace with "right_"</p>

<br>

</div>

<!-- Morphing Attributes -->
<div>
<h1>Morphing Attributes</h1>

<img src="./media/morphing_attributes.jpg" align="right"
     alt="GT Morphing Attributes GUI">

<p>This script automates the creation of attributes used to drive blend shapes.</p>

<p><b>Load Morphing Object:</b>
<br>Determines the source of the morphing node. Runs basic validation and populates the scroll field with blend shape nodes.</p>

<p><b>Blend Shape Nodes:</b>
<br>Once the morphing object is loaded, this box shows a list of blend shape nodes. Click on the desired node to select it.</p>

<p><b>Load Attribute Holder:</b>
<br>This is the object to receive the driving attributes. Usually a curve control.</p>

<p><b>Desired Filter:</b>
<br>Strings in this text field will be included in the list of affected targets.
<br>If empty, everything will be included. (multiple strings can be separated using  commas ","</p>

<p><b>Undesired Filter:</b>
<br>Strings in this text field will be removed from the list of affected targets.
<br>If empty, filter will not take effect. (multiple strings can be separated using  commas ","</p>

<p><b>Drop-down Menu (Includes, Starts With, Ends With)</b>:
<br>These options determine how the desired or undesired strings will be filtered.
	<ul>
		<li><b>Includes:</b>  if the string is found in the text, it is accepted.</li>
		<li><b>Starts With:</b>  If found at the begging of the word, it is included.</li>
		<li><b>Ends With:</b>  If found at the end of the word, it\'s included.</li>
	</ul>
</p>

<p><b>Ignore Uppercase:</b>
<br>If active, the script will ignore the capitalization of the filter strings.',</p>

<p><b>Add Separator:</b>
<br>If active, the script will also attempt to create a locked attribute to be used as a separator.
<br>Example - "Blends: "-------------"</p>

<p><b>Ignore Connected:</b>
<br>If active, the script will ignore blend targets that already have incoming connections.</p>

<p><b>Sort Attributes:</b>
<br>If active, the script will sort the list of attributes before creating them.</p>

<p><b>Modify Range:</b>
<br>If active, the script will create an in-between node to remap the value according to what is provided under "old" and "new" minimum and maximum values</p>

<p><b>Modify Range:</b>
<br>If active, the script will create an in-between node to remap the value according to what is provided under "old" and "new" minimum and maximum values</p>

<p><b>Old Min/Max & New Min/Max:</b>
<br>This values are used for the remapping of the morphing attributes. Blend shapes are usually deactivated when as 0 and activated when at 1. If remapped to min: 0 and max: 10, the range would now be bigger but reflect the same values. For example 7.3 would actually load 0.73 of the blend target.</p>

<br>

</div>

<!-- Morphing Utilities -->
<div>
<h1>Morphing Utilities</h1>

<img src="./media/morphing_utilities.jpg" align="right"
     alt="GT Morphing Attributes GUI">

<p>This script offers utilities to handle blend shape nodes and targets.</p>

<p><b>Delete All Blend Shape Nodes:</b>
<br>Deletes all nodes of the type "blendShape" found in the opened Maya scene.</p>

<p><b>Delete All Blend Shape Targets:</b>
<br>Deletes all targets found inside the scene's blend shape nodes, but leave the nodes behind.</p>

<p><b>Load Morphing Object:</b>
<br>Determines the source of the morphing node. Runs basic validation and populates the scroll field with blend shape nodes found under the selected object.</p>

<p><b>Blend Shape Nodes:</b>
<br>A list of the blend shape nodes found under the selected object.</p>

<p><b>Search and Replace Target Names:</b>
<br>Allows you to search and replace strings used on blend shape target names (only the selected blend shape target will be affected).
	<ul>
		<li><b>Search:</b>  If the string is found in the text, it is replaced. (case sensitive)</li>
		<li><b>Replace:</b>  If found, the string is replace with the text provided here.</li>
	</ul>
</p>

<p><b>Search and Replace Target Names:</b>
<br>Runs search and replace operation.</p>

<br>

<!-- Orient Joints -->
<div>
<h1>Orient Joints</h1>
<p>Orient Joints gives a predictable way to orient a selected joint chain before rigging or skin binding. It can orient only the selected joints or the whole selected hierarchy, display their local rotation axes, copy a parent orientation, or reset orientations to world space.</p>

<p><b>Main settings:</b></p>
<ul>
  <li><b>Target:</b> Choose <b>Selected</b> to affect only the selected joints or <b>Hierarchy</b> to include descendant joints.</li>
  <li><b>Aim Axis:</b> Select the local axis that points down the joint chain and choose its positive or negative direction.</li>
  <li><b>Up Axis:</b> Select the local axis used to define the joint's up orientation and choose its direction.</li>
  <li><b>Up Dir:</b> Select the world or reference direction used to resolve the roll around the aim axis.</li>
</ul>

<p><b>How to start:</b> Select one or more joints, choose <b>Selected</b> or <b>Hierarchy</b>, set the aim/up axes and signs, and click <b>Orient Joints</b>. Use <b>Show Axis</b> and <b>Hide Axis</b> to inspect the result, <b>Copy Parent</b> to match parent orientation, or <b>Reset to World</b> to clear the current orientation before trying another setup.</p>
</div>

<!-- Ribbon Tool -->
<div>
<h1>Ribbon Tool</h1>

<img src="./media/ribbon_tool.jpg" align="right"
     alt="GT Ribbon Tool GUI">

<p>Tool for automating the process of creating ribbons. A ribbon is a commonly used setup in rigging that serves as a flexible surface for attaching joints and controls.

Ribbon rigging is particularly useful for creating smooth and natural-looking deformations, especially in areas of the character where complex movements are required, such as the spine, limbs, or facial features. By attaching joints and control objects to the ribbon, animators can easily manipulate and pose the character, achieving realistic movement and expressions.</p>

<ul>
	<li><b>Prefix:</b> Multiplier for the time input (tick)</li>
	<li><b>Source Mode:</b> What the ribbon should use as input data.<br>
          <ul>
               <li><b>No Source:</b> Creates a simple ribbon.</li>
               <li><b>Surface:</b> Uses provided surface as input.</li>
               <li><b>Transform List:</b> Creates ribbon using a provided transform list.</li>
          </ul>  
    </li>
	<li><b>Number of Controls:</b> How many ribbon controls should be created.</li>
	<li><b>Number of Joints:</b> How many skinned joints should be created.</li>
	<li><b>Dropoff Rate:</b> Dropoff rate used for binding controls to ribbon surface. Similar to dropoff rate when binding joints to surfaces.</li>
	<li><b>Span Multiplier:</b> If more than zero, it multiplies the number of spans on the target surface.</li>
	<li><b>Equidistant:</b> Ensures equidistant calculation between the distance of every follicle.</li>
	<li><b>Add FK:</b> Creates extra forward-kinematics controls to drive ribbon controls.</li>
	<li><b>Parent Skin Joints:</b> Creates a hierarchy with the generated driven joints.</li>
	<li><b>Constraint Source:</b> Constraint source transforms to follow the ribbon. (This skips joint creation)</li>
	<li><b>Source Surface / Transform List:</b> Determines what should be used as source data. (Different data depending on source mode)
          <ul>
               <li><b>No Source:</b> Option is disabled as no source is needed. (Ribbon is a simple surface going from -12 to 12 in the grid)</li>
               <li><b>Surface:</b> Expects the user to set an existing surface (nurbsSurface) to be used as ribbon.</li>
               <li><b>Transform List:</b> Expects the user to set a list of objects to be used as reference for when creating the ribbon.<br>Surface is created using the position of the selected objects. Order is important and is used to create the flow of the ribbon.</li>
          </ul> 
    </li>
    <li><b>Create Ribbon:</b> Creates a ribbon setup using the preferences above.</li>
</ul>

<br><br>


</div>

<!-- Retargeter -->
<div>
<h1>Retargeter</h1>
<p>Retargeter transfers animation from a source skeleton to a target rig through a reusable definition. It is designed for repeatable animation transfer between Maya scenes, FBX files, and compatible rigs while preserving control over namespaces, scene preparation, mapping methods, baking, and output files.</p>

<p><b>Main settings and workflow:</b></p>
<ol>
  <li>On the main tab, choose a source animation, a target rig, and a saved definition. Enable <b>Process a Folder (Batch)</b> when the same definition should be applied to several source files.</li>
  <li>Use the definition tab to load or create a definition, set source and target rig paths and namespaces, and edit the source-to-target mapping table. <b>Add Selected Controls</b>, <b>Remove Selected Targets</b>, and <b>Resolve Mapping Names</b> help maintain the mapping.</li>
  <li>Use <b>Load Definition in Scene</b> to inspect or edit the setup, then capture a source pose and save the definition when the mapping is ready.</li>
  <li>Review output options, including whether to reference the target, delete the source after processing, delete static channels, and oversample the animation. Click <b>Retarget</b> after checking the file paths and definition.</li>
</ol>

<p><b>Definition tabs and add-ons:</b></p>
<ul>
  <li><b>Mapping:</b> Stores source-to-target links and their targeting methods.</li>
  <li><b>Scene:</b> Controls scene preparation and options used when loading the source and target.</li>
  <li><b>Source Setup:</b> Prepares the source skeleton before links are created.</li>
  <li><b>Post Bake:</b> Applies cleanup or follow-up operations after animation is baked.</li>
  <li><b>Patches:</b> Enables targeted compatibility fixes for specific rigs or transfer problems.</li>
  <li><b>Scripts:</b> Runs configured Python steps as part of the retarget operation.</li>
</ul>

<p>The <b>Settings</b> tab stores the definition folder, skip-existing behavior, and the optional experimental multi-process batch mode. Increase concurrent Maya processes gradually and enable log files when diagnosing batch failures.</p>
</div>

<!-- Animation Clip Tracker -->
<div>
<h1>Animation Clip Tracker</h1>
<p>Animation Clip Tracker stores named animation ranges directly in the Maya scene. It provides a compact clip list and an optional interactive timeline so animators can mark, review, reorder, play, and export clips without maintaining frame notes outside the scene.</p>

<p><b>Main settings:</b></p>
<ul>
  <li><b>Clip list:</b> Edit clip names, start frames, and end frames; add, delete, play, or apply a clip range to Maya's playback range.</li>
  <li><b>Warnings:</b> Enable minimum/maximum frame checks and overlap detection to flag inconsistent clip ranges.</li>
  <li><b>Timeline View:</b> Show clip blocks, choose <b>Navigate</b>, <b>Select</b>, or <b>Edit</b> mode, move the current time while editing, allow clips outside the playback range, and enable magnet snapping.
    <b>Limit Scrubbing to Full Timeline</b> is on by default and keeps the playhead within the playback range and any existing clips beyond it, excluding the visual margins. Drag the top of the red playhead to scrub in <b>Edit</b> mode.</li>
  <li><b>Clip Behavior:</b> Refresh on focus, auto-add the current timeline, synchronize Maya bookmarks, auto-reorder clips, confirm deletes, or start new clips at the current frame.</li>
  <li><b>Data actions:</b> Synchronize bookmarks, reorder clips, import/export JSON, reset preferences, or delete the scene data node.</li>
</ul>

<p><b>How to start:</b> Open <b>GT Tools &gt; Animation &gt; Animation Clip Tracker</b>, click the add button or draw a range in <b>Edit</b> mode, give the clip a name, and adjust its start/end frames. Use the timeline to review and edit ranges, then export JSON when the clip list needs to be used by another process.</p>
</div>

<!-- Annotation Tracker -->
<div>
<h1>Annotation Tracker</h1>
<p>Annotation Tracker annotates animation ranges with structured production metadata. It combines a visual range timeline with schema-driven file and frame fields, allowing teams to annotate clips consistently and run small Python automations against the selected ranges.</p>

<p><b>Main settings and workflow:</b></p>
<ol>
  <li>Open the tool and load a JSON schema. The bundled sample schema demonstrates file-level fields such as quality and source, plus range fields such as state, style, stance, interaction, and events.</li>
  <li>Use the <b>Tools</b> tab to choose <b>Navigate</b>, <b>Select</b>, <b>Edit</b>, or <b>Razor</b> mode. Enable magnet snapping, auto-crop, or auto-stretch when building adjacent ranges.</li>
  <li>Create or select a range, then fill its name, start/end frames, color, lock state, and schema-defined metadata in <b>Range Data</b>. File-level fields are edited in <b>File Data</b>.</li>
  <li>Use <b>Automations</b> to run configured Python scripts, and use <b>Preferences</b> to control schema/automation paths, display, colors, timeline behavior, scene-node writing, and JSON import/export.</li>
</ol>

<p><b>Important data settings:</b> <b>Write Data to Scene Node (animAnnotationData)</b> keeps the tracker data with the Maya scene. <b>Import JSON</b> and <b>Export JSON</b> exchange the current ranges and metadata, while schema validation warns when imported data no longer matches the active schema.</p>

<p><b>How to start:</b> Begin with the bundled sample schema, draw a range on the timeline, enter its metadata, and confirm the validation status. Create a copy of the sample schema when a project needs additional fields, and keep the schema with the animation data so future imports use the same field definitions.</p>
</div>

<!-- Animation Evaluator -->
<div>
<h1>Animation Evaluator</h1>
<p>Animation Evaluator scores animation quality from 0 to 100. General mode works with any animated nodes (jitter, position and rotation pops, excessive speed, frozen motion, scale changes, bone stretch, invalid values). Biped mode adds foot sliding, planted-foot jitter, ground penetration, floating, contact flicker, knee hyperextension, limb intersection, balance, airborne gravity, and gait asymmetry. Every distance is scaled by the measured leg length, so the defaults work at any scene scale and frame rate.</p>

<p><b>Main settings and workflow:</b></p>
<ol>
  <li>Choose the <b>Mode</b>: <b>General</b> checks any animated nodes (pick them with <b>Nodes</b>), <b>Biped</b> adds the body checks. Controls that do not apply to the current choice are disabled.</li>
  <li>For Biped mode, pick a <b>Skeleton</b>. Maya HumanIK and Unreal Mannequin are built in. For any other rig, map the roles (hips, thighs, knees, feet, toes, arms) to joint names in the <b>Skeleton</b> tab, then use <b>Save As</b> to export a Custom Skeleton JSON file. Prefixes such as <code>Character1_</code> and namespaces are matched automatically.</li>
  <li>Choose the frame range, then click <b>Evaluate Scene</b>. Double-click a frame span in <b>Results</b> to jump to it, or an offender to select it.</li>
  <li>Tune the <b>Checks</b> tab: enable checks, set weights and warn/fail thresholds, allow failures, ignore frame ranges, and adjust each check's <b>Detection Settings</b>. Presets store only the values that differ from the defaults.</li>
  <li>Use <b>Write Score</b> to store the score on an integer attribute (a dedicated <code>motionEval</code> network node by default). Where the score goes, and whether a short JSON summary (<b>Store Report</b>) is saved next to it, is set in the <b>Preferences</b> tab. <b>Export Graphs</b> saves PNG graphs of what each check measured, with its threshold and flagged frames, to a folder you choose.</li>
</ol>

<p><b>Batch Processor:</b> The <b>Validate Animation</b> task runs the same evaluation on every incoming Maya scene, FBX, or USD file (other files in the source folder, such as reports, are ignored). USD files are imported at their own frame rate, and Z-up files are rotated into Maya's Y up when <b>Align USD Up</b> (Scene Load row) is on. The optional <b>Filters</b> section (off by default) evaluates only files whose name matches the <b>Include</b> patterns and none of the <b>Exclude</b> patterns. With <b>Run Once Before All Jobs</b> or <b>Run Once After All Jobs</b>, the task scores its source folder once; a project whose processing tasks all run once needs no input task or input files. Its <b>Skeleton</b> setting decides what is checked: <b>None</b> runs only the General checks, and a built-in skeleton or a Custom Skeleton file adds the Biped checks. Checks come from an inline or saved preset. The task can write the score attribute, write outputs into its task folder (a batch summary sorted by score by default; optionally a batch JSON report, a batch graph with one row per file and one cell per check, and per-file summaries, JSON reports, and graphs, which can be limited to failed files; per-file outputs go in one folder per file unless Per-File Folders is off), run a post-script (an example copies the score into the Annotation Tracker quality field), and save the scene in place. Saving never overwrites the original input unless explicitly allowed.</p>
<p><b>Without the Batch Processor:</b> <code>gt/core/motion_eval/README.md</code> shows how to run the same checks and outputs from Python or the command line (<code>mayapy -m ...motion_eval.runner job.json files...</code>), including headless servers. The package has no gt-tools imports, so the <code>motion_eval</code> folder can be copied on its own. Validate Animation task settings and their runner job keys:</p>
<table>
  <tr><th>Validate Animation task</th><th>Job key</th></tr>
  <tr><td>Skeleton (None / built-in / Custom Skeleton + Custom SKM File)</td><td><code>skeleton</code> (<code>"none"</code>, key, or JSON path)</td></tr>
  <tr><td>Checks and Thresholds (inline or Preset File)</td><td><code>preset</code> (dictionary or JSON path)</td></tr>
  <tr><td>Frame Range, Start, End</td><td><code>range_mode</code>, <code>custom_start</code>, <code>custom_end</code></td></tr>
  <tr><td>Nodes, Node List</td><td><code>general_scope</code>, <code>node_list</code></td></tr>
  <tr><td>Scene Load (Open / Import)</td><td><code>load_mode</code></td></tr>
  <tr><td>Scene Load &gt; Align USD Up</td><td><code>align_up_axis</code></td></tr>
  <tr><td>Filters &gt; Enable Filters / Include / Exclude</td><td><code>filter_enabled</code>, <code>filter_include_patterns</code>, <code>filter_exclude_patterns</code></td></tr>
  <tr><td>Output Folder</td><td><code>output_dir</code></td></tr>
  <tr><td>Output &gt; Summary / JSON Report / Graphs, Per-File Folders, Only On Failure</td><td><code>outputs</code></td></tr>
  <tr><td>Score Attribute &gt; Write Score, Target, Attributes, Policy</td><td><code>write_score</code>, <code>score</code></td></tr>
  <tr><td>Score Attribute &gt; Save Scene</td><td><code>save_copy_dir</code> (saves a copy; inputs are never overwritten)</td></tr>
</table>
<p>Not included in the runner: the task's post-script, tracker reporting, and the validation log.</p>
</div>

<!-- Create Testing Keys -->
<div>
<h1>Create Testing Keys</h1>

<img src="./media/create_testing_keys.jpg" align="right"
     alt="GT Create Testing Keys GUI">

<p>This script creates a sequence of keys with offset,
<br> usually used for testing controls or skin weights.</p>

<p><b>How to use:</b>
<br>1. Select Target Object(s)
<br>2. Provide Offset Value(s)
<br>3. Create Testing Keyframes</p>

<p><b>Offset Amount:</b>
<br>These are the values that will be added to the object.
<br>If set to "0.0" it will be ignored. (No keys will be created)</p>

<p><b>Reset All Offset Values:</b>
<br>Resets all offset text fields to "0.0"</p>

<p><b>Add Inverted Offset Movement:</b>
<br>Auto creates another key with the inverted offset value.
<br>For example, an offset of "1.0" will also create another offset at "-1.0"
<br>creating an oscillating movement like a sine function.</p>

<p><b>Use World Space (WS) Values:</b>
<br>Moves objects as if they were not part of a hierarchy, which mimics the behavior of the world space.</p>

<p><b>Delete Previously Created Keys:</b>
<br>Deletes all keys attached to the selected controls before creating new ones.
<br>(Doesn't include Set Driven Keys)</p>

<p><b>Create Testing Keyframes:</b>
<br>Creates keyframes according to the provided settings.</p>

<br><br>

</div>

<!-- World Space Baker -->
<div>
<h1>World Space Baker</h1>

<img src="./media/world_space_baker.jpg" align="right"
     alt="World Space Baker GUI">

<p>Script for storing then baking transforms using world-space data.</p>

<p><b>1. Target(s) </b>
<br>Use "Load Selection" to define targets (objects to extract transform from).</p>

<p><b>2. Animation Range </b>
<br>Enter animation range (Start & End). That's the range used by the script when extracting or baking transforms</p>

<p><b>3. Extract World Space </b>
<br>Extract and store transforms; This creates a dictionary with the transforms of the loaded objects throughout the animation range.</p>

<p><b>4. Bake transforms when necessary </b>
<br>Bake the transforms when necessary. For example, after updating the object's parent into another pose, you bake it forcing the loaded object to go back to the stored position (world-space)</p>

<br><br><br><br>

</div>

<!-- fSpy Importer -->
<div>
<h1>fSpy Importer</h1>

<img src="./media/fspy_importer.jpg" align="right"
     alt="GT fSpy Importer GUI">

<p>This script allows you import the data of a JSON file (exported out of fSpy) into Maya.</p>

<p><b>What is fSpy: </b>
<br>fSpy is a fantastic software that allows you to quickly and easily create a 3D camera match.<br>The files created with it can easily be imported in Blender, but not in Maya. That's what this script aims to address.<br>
<br>You can find more information and a tutorial on their website: <a href="https://fspy.io/">https://fspy.io/</a></p>

<p><b>How It works: </b>
<br>Using the JSON file, this script applies the exported matrix to a camera so it matches the position and rotation identified in fSpy.
<br>It also calculates the focal length assuming that the default camera in Maya is a 35mm camera.</p>

<p><b>How to use it:</b>
<br><b>Step 1:</b> Create a camera match in fSpy. (There is a tutorial about it on their website)
<br><b>Step 2:</b> Export the JSON file by going to "File > Export > Camera parameters as JSON".
<br><b>Step 3:</b> Load the files by opening the script and entering the path for your JSON and Image files.
<br><b>Step 4:</b> Use the Import button to generate the camera.</p>

<p><b>JSON File Path: </b>
<br>This is a path pointing to the JSON file you exported out of fSpy.<br>
In case the file was altered or exported/created using another program it might not work as expected.</p>

<p><b>Image File Path:</b>
<br>A path pointing to the image file you used for your camera match with in fSpy.<br>
Do not change the resolution of the image file or crop the image or it might not work properly.</p>

<p><b>Set Scene Resolution: </b>
<br>Uses the size of the image to determine the resolution of the scene.<br>This settings are found under "Render Settings > Image Size" (Resolution)</p>

<p><b>+Z Axis is +Y: </b>
<br>Rotates the camera so the default +Z axis becomes +Y.
<br>This might be necessary in case the default settings were used inside fSpy. This is because different softwares use different world coordinate systems.</p>

<p><b>Lock Camera </b>
<br>Locks the generated camera, so you don't accidentally move it.</p>

<br>

</div>

<!-- Maya to Discord -->
<div>
<h1>Maya to Discord</h1>

<img src="./media/maya_to_discord.jpg" align="right"
     alt="GT Maya to Discord GUI">

<p>This script allows you to quickly send images and videos (playblasts) from Maya to Discord using a Discord Webhook to bridge the two programs.</p>

<p><b>Webhooks: </b>
<br>A webhook (a.k.a. web callback or HTTP push API) is a way for an app to provide other applications with real-time information.
<br>You can use it to send messages to text channels without needing the discord application.</p>

<p><b>How to get a Webhook URL: </b>
<br>If you own a Discord server or you have the correct privileges, you can go to the settings to create a Webhook URL.</p>

<p><b>To create one go to: </b>
<br>"Discord > Server > Server Settings > Webhooks > Create Webhook"
<br>Give your webhook a name and select what channel it will operate.
<br>Copy the "Webhook URL" and load it in the settings for this script.<br>
<br>If you're just an user in the server, you'll have to ask the administrator of the server to provide you with a Webhook URL.</p>

<p><b>Send Buttons: </b>
<br>Send Message Only: Sends only the attached message.
<br>(Use the text-field above the buttons to type your message)</p>

<p><b>Send Desktop Screenshot: Sends a screenshot of your desktop. </b>
<br>(This includes other programs and windows that are open)</p>

<p><b>Send Maya Window: Sends only the main Maya window. </b>
<br>(This ignores other windows, even within Maya)</p>

<p><b>Send Viewport: Sends an image of the active viewport. </b>
<br>(Includes Heads Up Display text, but no UI elements)</p>

<p><b>Send Playblast: Sends a playblast video. </b>
<br>(Use the script settings to determine details about the video)</p>

<p><b>Send OBJ/FBX: Sends a model using the chosen format. </b>
<br>For settings, go to "File > Export Selection... > Options"</p>

<p><b>Settings: </b>
<br>The settings are persistent, which means they will stay the same between Maya sessions.</p>

<p><b>Custom Username: </b>
<br>Nickname used when posting content through the webhook.</p>

<p><b>Image and Video Format: </b>
<br>Extension used for the image and video files.</p>

<p><b>Video Options: </b>
<br>Determines the settings used when recording a playblast.</p>

<p><b>Feedback and Timestamp Options: </b>
<br>Determines feedback visibility and timestamp use.</p>

<p><b>Limitations: </b>
<br>Discord has a limit of 8MB for free users and 50MB for paid users for when uploading a file.
<br>If you get the error "Payload Too Large" it means your file exceeds the limits. Try changing the settings.</p>

<br>

</div>

<!-- Render Calculator -->
<div>
<h1>Render Calculator</h1>

<img src="./media/render_calculator.jpg" align="right"
     alt="GT Render Calculator GUI">

<p>This script helps you calculate the total render time of a task based on how long it takes to render a frame..</p>

<p><b>Average Time Per Frame: </b>
<br>Integer describing the average time used to render one frame of your animation.<br>The drop-down menu to the right describes the unit used for the provided number. Seconds, minutes or hours.</p>

<p><b>Total Number of Frames: </b>
<br>The total number of frames to be rendered.
<br>The "Get Current" button uses the timeline to determine how many frames are likely being rendered using the in and out values.</p>

<p><b>Total Number of Machines: </b>
<br>The number of computers rendering the same job.
<br>The render time may vary per machine based on the available setup.</p>

<br>

</div>

<!-- Startup Scripts -->
<div>
<h1 id="startup-scripts">Startup Scripts</h1>

<p>Startup Scripts is a preference-backed way to configure Python that runs after GT Tools has loaded. It is intended for personal or studio defaults that need Maya to be available first, without manually editing <code>userSetup.py</code>. Configure a script to run in Interactive Maya, in <code>mayapy</code>, after a scene finishes opening, or in any supported combination of those events.</p>

<p><b>Quick workflow:</b></p>
<ol>
  <li>Click <b>Add</b>, give the configuration a descriptive name, and leave it enabled.</li>
  <li>Choose the run mode that matches the code: Interactive Maya for UI or viewport work, <code>mayapy</code> for headless automation, and File Open for scene-dependent setup.</li>
  <li>Add inline Python, external <code>.py</code> files, and/or script directories. Sources execute in this order: inline code, external files in their list order, then every Python file in each enabled directory and subdirectory in alphabetical order.</li>
  <li>Use <b>Run Selected</b> to test the configuration immediately. This manual run ignores the selected trigger and any frequency limit.</li>
</ol>

<p><b>Frequency and source controls:</b><br>Each source file or directory can be disabled without removing its path. A configuration can also be limited to run every chosen number of days, weeks, months, or years; the date is recorded only after a successful scheduled run. If one source fails, the error is written to Maya's output while later sources in that configuration are still allowed to run.</p>

<p><b>Examples and backups:</b><br>The <b>Examples</b> menu loads editable samples for common Maya preferences, scene defaults, and timeline settings. <b>Export Backup</b> saves all Startup Scripts configurations as JSON. <b>Import Backup</b> replaces the current Startup Scripts configuration list after confirmation, so export a backup before importing a different setup.</p>

<p><b>Safety:</b><br>Startup Scripts executes arbitrary Python automatically. Test new configurations with <b>Run Selected</b> first, use trusted external files only, and keep destructive or scene-changing scripts disabled until their behavior has been verified.</p>

<br>

</div>

<!-- Startup Booster -->
<div>
<h1>Startup Booster</h1>

<img src="./media/startup_booster.jpg" align="right"
     alt="GT Startup Booster GUI">

<p>This script helps decrease the time Maya takes to load before becoming fully functional.</p>

<p><b>How It works: </b>
<br>Not all plugins are used every time Maya is opened, but they are usually still loaded during startup. This causes the startup time to be quite slow.
<br>This script aims to fix that, by helping you skip the heavy plugins while still having easy access to them.</p>

<p>1st: Optimize.
<br>2nd: Create Shelf Buttons.
<br>3rd: Enjoy faster startups.</p>

<p><b>Plugin List: </b>
<br>This is a list of common plugins that are usually automatically loaded by default.
<br>Plugin File: Name of the file used by the plugin.
<br>Auto Load: Is this plugin automatically loading?
<br>Installed: Is the plugin installed?
<br>Control: General name of the plugin.</p>

<p><b>"Shelf Button" and "Auto Load" Buttons: </b>
<br>Shelf Button: Creates a Shelf Button (under the current shelf) to load the plugin and give you feedback on its current state.
<br>Auto Load: Toggles the Auto Load function of the plugin.<br>(same as "Auto Load" in the plugin manager)</p>

<p><b>Custom Shelf Button: </b>
<br>This script couldn't account for every heavy 3rd party plug-in.This shouldn't be an issue as you can manually add any plugin.
<br>Just manually deactivate your third party plugin by going to "Windows > Settings/Preferences > Plug-in Manager"
<br>Then create a custom load button using the textField that says "Other Plugins"</p>

<br>

</div>

<!-- Utilities -->
<div>
<h1 id="utilities">Utilities</h1>

<img src="./media/utilities.jpg" align="right"
     alt="GT Utilities Menu">

<p>GT Utilities are a collection of quick functions that do not need a dedicated tool window. The entries below follow the order of the <b>GT Tools &gt; Utilities</b> menu. A few menu-specific utilities are documented in the Curves and Modeling sections where they appear in Maya.</p>

<p><b>Option windows: </b>
<br>Some menu items have a small option-box button next to them. Click the main menu item to run its default action, or click the option box to open a compact, dockable window with additional settings and related actions. These windows are non-modal, so you can keep working in Maya while they are open.
<br>For example, the <b>Reload File</b> option window provides force, file-format, previous-file, next-file, and directory-loop controls. The <b>Move Pivot to Base</b> and <b>Move Pivot to Top</b> windows provide anchor grids, while <b>Delete Keyframes</b> provides scope, keyframe-type, and current-frame options.</p>

<p><b>Standalone use: </b>
<br>In case you're using the standalone version of GT Utilities, you'll have to uncomment one of the functions at the bottom of the script.</p>

<h3>Reload File</h3>
<p>This utility reloads the current Maya file (scene).
<br>Reloading means re-opening it without attempting to save.
<br>It only works if the file was saved at least once.</p>

<h3>Open File Directory</h3>
<p>This utility attempts to open the current Maya file directory.
<br>In case it fails, the path for the file is printed to the script editor.
<br>It only works if the file was saved at least once.</p>

<h3>Full HUD Toggle</h3>
<p>Toggles most of the Heads-Up Display (HUD) options according to the state of the majority of them. <br>(Keeps default elements ON when toggling it OFF)</p>

<h3>Select Non-Unique Objects</h3>
<p>Selects all objects with the same short name. A short name is the node name without its hierarchy path.</p>

<h3>Set Joint Name as Label</h3>
<p>Sets the label of each selected joint to its short name.</p>

<h3>Unhide Default Channels</h3>
<p>Unhides the translate, rotate, scale, and visibility channels for the selected objects.</p>

<h3>Uniform Joint Label Toggle</h3>
<p>Uniformly toggles <b>Joint &gt; Joint Labelling &gt; Draw Label</b> for joints according to the state of the majority of them.</p>

<h3>Uniform LRA Toggle</h3>
<p>Makes local rotation axis visibility uniform across the selected objects. For example, if two out of three objects have their LRA visible, it makes all of them visible.</p>

<h3>Unlock Default Channels</h3>
<p>Unlocks the translate, rotate, scale, and visibility channels for the selected objects.</p>

<h3>Convert Joints to Mesh</h3>
<p>Converts a selected skeleton into a mesh representation for applications that do not display Maya joints. Select the root joint; the utility finds the hierarchy below it.</p>

<h3>Convert to Locators</h3>
<p>Creates locator representations for transforms using the utility's conversion behavior. Review the result before deleting or replacing the original transforms.</p>

<h3>Import References</h3>
<p>Attempts to import all loaded references.</p>

<h3>Remove References</h3>
<p>Attempts to remove all references.</p>

<h3>Move Object to Origin</h3>
<p>Moves the selected objects to the center of the grid (0,0,0) origin point.</p>

<h3>Move Pivot to Base</h3>
<p>Moves the pivot point of the selected objects to the base of their bounding box.</p>

<h3>Move Pivot to Top</h3>
<p>Moves the pivot point of the selected objects to the top of their bounding box.</p>

<h3>Reset Joints Display</h3>
<p>Resets the visibility of all joints. It sets the radius of all joints to one. (Unless the channel is locked) and sets the visibility to "On". It also changes the global joint display scale (multiplier) back to one.</p>

<h3>Reset "persp" Camera</h3>
<p>Resets most of the attributes for the default "persp" camera.</p>

<h3>Reset Transforms</h3>
<p>Resets translate, rotate, and scale back to zero where the channels can be changed. This is useful for resetting a control pose without changing joint translations.</p>

<h3>Delete Custom Attributes</h3>
<p>Deletes user-defined attributes found on the selected objects.</p>

<h3>Delete Namespaces</h3>
<p>Merges all namespaces back to the root, essentially deleting them.</p>

<h3>Delete Display Layers</h3>
<p>Deletes all display layers.</p>

<h3>Delete Unused Nodes</h3>
<p>Deletes nodes Maya reports as unused. Review the scene and save a backup before using cleanup utilities.</p>

<h3>Delete Nucleus Nodes</h3>
<p>Deletes all nodes related to the nucleus system.</p>

<h3>Delete Keyframes</h3>
<p>Deletes all keyframes. (It does not affect set driven keys)</p>
<br>

</div>

<!-- Legacy Tools -->
<div>
<h1>Legacy Tools</h1>
<p>These tools predate the current Auto Rigger and Retargeter. They remain available for older rigs and established workflows, but the Legacy menu is hidden by default. Enable it from <b>GT Tools > Help > Toggle > Toggle Legacy Menu</b>.</p>
</div>

<!-- Render Checklist -->
<div>
<h1>Render Checklist</h1>

<p><b>Legacy Tool:</b> Enable it from <b>GT Tools > Help > Toggle > Toggle Legacy Menu</b>, then open it from <b>GT Tools > Legacy > Render Checklist</b>.</p>

<img src="./media/render_checklist.gif" align="right"
     alt="Render Checklist GUI">

<p>This script performs a series of checks to detect common issues that are often accidentally ignored/unnoticed.</p>

<p><b>Checklist: </b>
<br>- Operation: Name of the check the script will perform
<br>- Status: Result received from the test
<br>- Info: Extra info or comments regarding the results
</p>

<p><b>Checklist Status: </b><br>These are also buttons, you can click on them for extra functions:
<br>- Grey: Default color, not yet tested.
<br>- Green: Pass color, no issues were found.
<br>- Yellow: Warning color, some possible issues were found.
<br>- Red: Error color, issues were found.
<br>- Black: Exception color, an issue caused the check to fail. (Likely because of a missing plug-in or unexpected value)
<br>- Question Mark, click on button for more help.</p>

<p><b>Settings: </b>
<br>Change what values cause the script to return a warnings and errors.
<br>- Apply: Stores the settings and go back to the main window (settings are persistent between Maya sessions)
<br>- Export Settings: Exports a txt file containing all current settings.
<br>- Import Settings: Imports a txt file exported using the previously mentioned function.
<br>- Reset to Default Values: Resets expected values to default values.
</p>

<p><b>Main Buttons: </b>
<br>- Generate Report: Creates a temporary txt file with all the information collected during the checks.
<br>- Refresh: Runs all checks again.</p>

<p><b>Checklist Operations:</b></p>
<ul>
	<li> Frame Rate: returns error if not matching expected frame rate, for example "film" (24fps).
		<br>Examples of custom values:"film" (24fps),"23.976fps", "ntsc" (30fps), "ntscf" (60fps), "29.97fps"
	</li>
	<li> Scene Units: returns error if not matching expected value, for example "cm".
		<br>Examples of custom values: "mm" (millimeter), "cm" (centimeter), "m" (meter).
	</li>
	<li> Output Resolution: returns error if not matching expected value, for example : ['1920', '1080'].
		<br>Please use a comma "," for entering a custom value. Examples of custom values: "1280, 720" (720p), "1920, 1080" (1080p), "2560, 1440" (1440p), "3840, 2160" (4K), "7680, 4320" (8K)
	</li>
	<li> Total Texture Count: error if more than expected value 50 (default value) and a warning if more than 40 (default value). (UDIM tiles are counted as individual textures)
	</li>
	<li> Network File Paths: must start with ['path']. Path is a list, you can enter all acceptable locations (usually in the network for render farms)
		<br>This function completely ignore slashes. You may use a list as custom value. Use a comma "," to separate multiple paths.
	</li>
	<li> Network Reference Paths: must start with ['path']. Path is a list, you can enter all acceptable locations (usually in the network for render farms)
		<br>This function completely ignore slashes. You may use a list as custom value. Use a comma "," to separate multiple paths
	</li>
	<li> Unparented Objects: returns an error if common objects are found outside hierarchies. For example a cube outside of a group.</li>
	<li> Total Triangle Count: : error if more than 2000000 (default value) warning if more than: 1800000 (default value).
	</li>
	<li> Total Poly Object Count: error if more than 100 (default value) warning if more than 90 (default value).
	</li>
	<li> Shadow Casting Lights: error if more than 3 (default value) warning if more than 2 (default value).
	</li>
	<li> RS Shadow Casting Lights: error if more than 4 (default value) warning if more than 3(default value).
	</li>
	<li> Ai Shadow Casting Lights: error if more than 4 (default value) warning if more than 3 (default value).
	</li>
		<li> Default Object Names: error if using default names. Warning if containing default names.
		<br>Examples of default names: "pCube1" = Error, "pointLight1" = Error, "nurbsPlane1" = Error, "my_pCube" = Warning
	</li>
	<li> Objects Assigned to lambert1: error if anything is assigned to the default shader "lambert1".
	</li>
	<li> Ngons: error if any ngons are found. (A polygon that is made up of five or more vertices. Anything over a quad (4 sides) is considered an ngon)
	</li>
	<li> Non-manifold Geometry: error if is found. A non-manifold geometry is a 3D shape that cannot be unfolded into a 2D surface with all its normals pointing the same direction.
		<br>For example, objects with faces inside of it or faces with edges extruded out of it.
	</li>
	<li> Empty UV Sets: error if multiples UV Sets and Empty UV Sets. It ignores objects without UVs if they have only one UV Set.
	</li>
	<li> Frozen Transforms: error if rotation(XYZ) not frozen. It doesn't check objects with incoming connections, for example, animations or rigs.
	</li>
	<li> Animated Visibility: error if animated visibility is found warning if hidden object is found.
	</li>
	<li> Non Deformer History: error if any non-deformer history found.
	</li>
	<li> Textures Color Space: error if incorrect color space found. It only checks commonly used nodes for Redshift and Arnold
		<br>Generally "sRGB" -> float3(color), and "Raw" -> float(value).
	</li>
	<li> Other Network Paths: must start with ['path']. Path is a list, you can enter all acceptable locations (usually in the network for render farms)
		<br>This function completely ignore slashes. You may use a list as custom value. Use a comma "," to separate multiple paths.
		<br>This function checks: Audio Nodes, Mash Audio Nodes, nCache Nodes, Maya Fluid Cache Nodes, Arnold Volumes/Standins/Lights, Redshift Proxy/Volume/Normal/Lights, Alembic/BIF/GPU Cache, Golaem Common and Cache Nodes.
	</li>
</ul>
<br>
</div>

<!-- Biped Auto Rigger -->
<div>
<h1>Biped Auto Rigger</h1>

<img src="./media/biped_auto_rigger.jpg" align="right"
     alt="Biped Auto Rigger GUI">

<p>Script for quickly generating an advanced biped rig.
<br>For more predictable results execute the script in a new scene containing only the geometry of the desired character. This solves most naming conflicts and data loss issues. In case you want the auto rigger to manage your geometry, parent it under a group called "geometry_grp".
<br>In case you experience any issues with the rig, let me know through the "Issues" tab on Github.
<br>
<p>Here are some highlights of what it creates:
<ul>
	<li> FK/IK switches with automated control visibility.</li>
	<li> Automated finger posing with offset (for a natural motion) </li>
	<li> A knuckle compression system so there are no gaps between the fingers.</li>
	<li> Abduction and Adduction for the fingers.</li>
	<li> Foot rolls (with manual limiters for more flexibility) </li>
	<li> Options to have pole vectors, IK controls and eyes follow parts of the body (like effectors) </li>
	<li> Stretchy and squash for the arms and legs (with automatic volume preservation) </li>
	<li> Automatic forearm rotation with support for stretched limbs.</li>
	<li> Shelf button with Seamless FK/IK Switch for arms and legs.</li>
	<li> Scalable controls that inflate/deflate the joints without affecting their children.</li>
	<li> Automatic HumanIK character definition with custom rig profiles for retargeting (mocap)</li>
	<li> Automatic breathing system without using expressions.</li>
</ul>
</p>

<p>Tabs: <br>The tabs "Facial", "Corrective" and  "Settings" control optional rigging steps and work in a similar way to the base rig.</p>

<p><h3>Step 1:</h3>
<b>- Create Proxy:</b><br>
This button will create many temporary curves that will later be used to generate the rig.
<br>In case you want to re-scale the proxy, use the root proxy control for that.
<br>The initial scale is the average height of a woman (160cm). The old packaged proxy-preset assets are no longer included, so use the root proxy to rescale the character or maintain project-specific proxy presets separately.
<br>
<br> The arrow found in the shape of the clavicles, hands and finger proxies indicate their up position.
<br>The bigger arrows in the shape of the knees and elbows show the direction of their up vector constraint. (that's the direction they will bend)
<br>
<br>To position the eye proxies: Center the pivot point of the eye geometry then display its Local Rotation Axes then snap the proxy to its center.
<br>To center the pivot of eye geometry go to <b>"Modify > Center Pivot"</b> (It's often already in the center, check it first)
<br>To show the Local Rotation Axes (so you have a point to snap it to) go to <b>"Display > Transform Display > Local Rotation Axes"</b>
<br>Hold "V" while moving the eye proxy to snap it to points.
<br>
<br>Some proxy curves have custom attributes on them that allow you to tweak their posing behavior or visibility.
<br>The ankle proxy curves have an attribute called "Follow Hip" when activated, they will follow the position of the hip allowing you to pose the character a bit faster while keeping a hip and ankle perfectly aligned.
<br>The Root proxy has an attribute called "Lines Visibility" that allows you to turn off the visibility of the lines
<br>
<br>Proxy curves are not joints. Please don't delete or rename them.
<br>For tips on how to position every proxy curve, open the attribute editor and read the information under "Transform Node > Notes:"
</p>

<p><h3>Step 2:</h3>
Pose the proxy (guide) to match your character.
<br><b>- Reset Proxy:</b>  Resets the position and rotation of the proxy elements, essentially "recreating" the proxy.
<br><b>- Mirror Right to Left:</b> Copies the transform data from the right side to the left side, mirroring the pose.
<br><b>- Mirror Left to Right:</b> Copies the transform data from one left side to the right side, mirroring the pose.
<br><b>- Import Pose:</b> Imports a JSON file containing the transforms of the proxy elements. This file is generated  using the "Export Pose" function.
<br><b>- Export Pose:</b> Exports a JSON file containing the transforms of the proxy elements.
<br><b>- Delete Proxy:</b> Simply deletes the proxy in case you no longer need it.</p>

<p><h3>Step 3:</h3>
<b>- Create Rig:</b> This button uses the proxy elements to automatically create the control rig.
<br>It uses the transform data found in the proxy to determine how to position, orient and setup the skeleton and controls.
<br>This function will delete the proxy. Make sure you export it first if you plan to reuse it later. </p>

<p><h3>Step 4:</h3>
Now that the rig has been created, it is time to attach it to the geometry.
<br><b>- Select Skinning Joints:</b>  Select only joints that should  be used when skinning the character. This means that it will not include end or toe joints. If you don't plan to include the eyes joints in the influences of the character's body, simply unselect them before skinning.
<br><b>- Bind Skin Options:</b>  Opens the options for the function "Bind Skin" so the desired geometry can attached to the skinning joints. Make sure to set the option "Bind to" as "Selected Joints" to guarantee that only the desired joints are part of the influence. </p>
<br>

<p><h3>Utilities:</h3>

<img src="./media/biped_auto_rigger_fk_ik.jpg" align="right"
     alt="Seamless FK/IK Switcher for Biped Auto Rigger GUI">

These are utilities and extra functions that you can use after creating your rig.
<br>
<br><b>- Add Seamless FK/IK Switch to Shelf:</b> Adds a new button to your current shelf. This button allows the animator to seamlessly switch between FK and IK for the arms and legs.
<br><b> - Toggle:</b> Seamlessly Toggles between FK and IK.
<br><b> - FK to IK:</b> Switches to IK and copies the FK pose into it.
<br><b> - IK to FK:</b> Switches to FK and copies the IK pose into it.
<br>
<br><b>- Toggle Label Visibility:</b> Uniformly toggles the option "Joint > Joint Labelling > Draw Label" (".drawLabel") for all joints in the scene (according to the state of the majority of them).
<br>
<br><b>- Attach to HumanIK:</b> Automatically creates a HumanIK character definition called "auto_biped" and assign all the available joints/bones to it. In case a character with the same name is already present in the scene, it will be overwritten.
<br>
<br><b>- Extract Proxy Pose From Generated Rig:</b> Attempts to extract the proxy pose from a generated rig. This function can't account for the scale set to the "root_proxy" as it gets baked when the rig is generated, so it should only be used in case you forgot to export the proxy pose during the creation of the character.</p>

<br>
<h3>Example of seamless FK/IK switch being used:</h3>
<img src="https://github.com/TrevisanGMW/maya-scripts/blob/master/gt_tools/media/gt_auto_biped_rigger_fkik.gif?raw=true"
     alt="Seamless FK/IK Switcher for Biped Auto Rigger Example">

<p><br><br><h3>How to attach motion capture data to the rig through HumanIK:</h3>
<b>- 1.</b> Start by defining a character and assigning all bones to the definition (You can do that in one click using the utility "Attach to HumanIK")
<br><b>2.</b> Create a custom rig by clicking on the custom rig button. <img src="./media/biped_auto_rigger_human_ik_custom_rig_button.jpg" alt="HumanIK Custom Rig Button">
<br><b>3.</b> Assign the desired controls or use one of the provided templates so HumanIK knows what controls to update.
<br>You can load a template by clicking on the button "Load Custom Rig Mapping". <img src="./media/biped_auto_rigger_human_ik_load_mapping_button.jpg" alt="HumanIK Load Custom Rig Mapping Button"> The old packaged HumanIK mapping is no longer included with GT Tools, so provide a mapping file from your project or create the custom HumanIK mapping manually.
<br><b>4.</b> Now you can source the motion from another character like you would normally do in HumanIK and it should automatically reverse engineer the control position to match the mocap data.
<br>In case the elbows or knees pole vector controls give you trouble, you might be able to fix it using their custom attribute "Follow Foot" or "Follow Wrist" instead of relying on HumanIK to position it. <a href="https://youtu.be/eBwYi8FeK3I">This video</a> explains in more details how this process works.
<br><b>5.</b> Now you can bake the movements to the custom rig by going to "HumanIK Button (blue button) > Bake > Bake to Custom Rig".
<br>Feel free to delete the HumanIK character definition and mocap data after that as the keyframes are now already baked to the controls.
</p>
<img src="https://github.com/TrevisanGMW/maya-scripts/blob/master/gt_tools/media/gt_auto_biped_rigger_hik.gif?raw=true"
     alt="Auto Biped attached to HumanIK Example">

<p><h3>Lock Attribute and Follow Object:</h3>
This rig comes with many custom attributes so you can tweak how much stability/flexibility you want and how the systems should behave.</p>
<p><b>- Lock Attribute</b>: Many controls come with channels automatically locked so they behave in an expected way, but in certain situations you might want to unlock these so you have more flexibility. For this, you can just change the "Lock ATTR" (ATTR could be channels TRS, XYZ) custom attribute. A good example is the foot rolls. They have their Y and Z rotations locked by default, but in case you want to rotate the foot in another direction you can change "Lock YZ" to "Off". </p>
<p><b>- Follow Object</b>: A few controls give you the option to follow other controls or move on their own. These are the pole vector controls (such as the IK knees and IK elbows) and the eye controls. Below you can see an example of the eye controls following or not the head. </p>

<img src="./media/biped_auto_rigger_lock_attribute.jpg"
     alt="Auto Biped Lock Attribute Example">
<img src="./media/biped_auto_rigger_follow_attribute.jpg" align="right"
     alt="Auto Biped Follow Attribute Example">

<img src="https://github.com/TrevisanGMW/maya-scripts/blob/master/gt_tools/media/gt_auto_biped_rigger_foot.gif?raw=true"
     alt="Auto Biped Foot Rolls Example">
<img src="https://github.com/TrevisanGMW/maya-scripts/blob/master/gt_tools/media/gt_auto_biped_rigger_eyes.gif?raw=true" align="right"
     alt="Auto Biped Follow Eye Example">

<p><h3>FK/IK Switch Control, Stretchy System, and Finger Automation:</h3><b>- FK/IK Switch</b>: To control which system is currently active, just change the value in the attribute "Influence Switch" (".influenceSwitch"), when set to "0" (Zero) the rig uses forward kinematics (FK) when set to "1" (One) it uses inverse kinematics (IK). By default the visibility of the controls is automatically managed, but in case you want to control it manually, you can deactivate the attribute "Auto Visibility" and pick which one you want to see through the attribute "System Visibility". </p>
<p><b>- Stretchy Attributes</b>: The custom attributes to control how the stretchy system behaves can be found under the FK/IK Switch Controls. In order to use the stretchy system the rig must be configured to to "IK".
<ul>
	<li><b>Stretch:</b> Controls the amount of influence the stretch system has.</li>
	<li><b>Squash:</b> Controls the amount of influence the squash system has. If activated the IK joints will no longer bend as they will become smaller.</li>
	<li><b>Stretch From Source:</b> Whether or not the system should stretch from the base of the IK system.</li>
	<li><b>Save Volume:</b> This will automatically attempt to shrink or inflate the joints in the middle of the IK system to simulate the loss or gain of volume.</li>
	<li><b>Base Volume Multiplier:</b> Controls how much of the "Save Volume" output should be transferred to the base of the IK system.</li>
	<li><b>Minimum Volume:</b> Controls the minimum save volume scale value allowed for the joints in the stretchy system. "0.4" would be 40% of its original scale.</li>
	<li><b>Maximum Volume:</b> Controls the maximum save volume scale value allowed for the joints in the stretchy system. "2" would be double of its original scale.</li>
</ul></p>
<p><b>- Finger Automation</b>: To pose the fingers more conveniently, you can use the finger controls. These will automatically rotate all the fingers according to the provided parameters.
<ul>
	<li><b>Activate System:</b> Simply turn the automatic rotation of the fingers on or off.</li>
	<li><b>Fist Pose Limit + Finger Name:</b> Determines the rotation considered the fist pose. It limits the rotation of the fingers so it stops at this value.</li>
	<li><b>Rot Multiplier + Finger Name:</b> How much of the rotation will be transferred to the finger. This offset helps create a more natural motion.</li>
</ul></p>
<br>

<img src="./media/biped_auto_rigger_stretchy_system.jpg"
     alt="Auto Biped Stretchy Attributes Example">
<img src="./media/biped_auto_rigger_finger_attributes.jpg" align="right"
     alt="Auto Biped Follow Attribute Example">

<img src="https://github.com/TrevisanGMW/maya-scripts/blob/master/gt_tools/media/gt_auto_biped_rigger_fingers.gif?raw=true" align="right"
     alt="Auto Biped Finger Automation Example">
<img src="https://github.com/TrevisanGMW/maya-scripts/blob/master/gt_tools/media/gt_auto_biped_rigger_stretchy.gif?raw=true"
     alt="Auto Biped Stretchy System Example">

<br>
<p><h3>Auto Breathing, Abduction/Adduction, and Knuckles Compression Systems:</h3>
<b>- Auto Breathing</b>: Causes the spine and clavicles joints to scale/translate up and down in a breathing rhythm. To control this system you can use the attributes found under the "main_ctrl".
<ul>
	<li><b>Breathing Time:</b> Amount of time transferred to the auto breathing system.</li>
	<li><b>Breathing Amplitude:</b> Maximum amount of air going in (peak of the wave).</li>
	<li><b>Breathing Frequency:</b> How often the character breaths in and out.</li>
	<li><b>Breathing Offset:</b> Value added after operation is calculated.</li>
	<li><b>Max Scale + Spine Joint:</b> Maximum value allow for the scale .</li>
	<li><b>Max Scale + Clavicle Joint:</b> Maximum value allow for the translation Y of the clavicles .</li>
</ul></p>
<br>
<p><b>- Abduction/Adduction System:</b>: You can control the abduction and adduction actions for the fingers by scaling the "finger_ctrl" in "Z".
<ul>
	<li><b>Arrow Visibility:</b> Whether or not the template arrow (abduction/adduction feedback) is visible.</li>
	<li><b>Abduction Influence:</b> How much influence the system has over the fingers.</li>
	<li><b>Rot Multiplier + Finger:</b> Direction and amount of rotation.</li>
</ul></p>
<br>
<p><b>- Auto Knuckles Compression:</b>: The auto knuckles compression system will make the knuckle joints (thumb01, index01...) move closer to one another as the hand closes in order to prevent gaps between the fingers.
<ul>
	<li><b>Auto Compression:</b> Influence of the knuckles auto compression system.</li>
	<li><b>Compression Amount:</b> Multiplier for the knuckles compression system.</li>
	<li><b>Trans Multiplier + Finger:</b> Direction and amount of translation.</li>
</ul>
</p>

<br>

<img src="./media/biped_auto_rigger_abduction_system.jpg"
     alt="Auto Biped Abduction Attribute Example">
<img src="./media/biped_auto_rigger_breathing_system.jpg" align="right"
     alt="Auto Biped Auto Breathing Attributes Example">

<img src="https://github.com/TrevisanGMW/maya-scripts/blob/master/gt_tools/media/gt_auto_biped_rigger_breathing.gif?raw=true" align="right"
     alt="Auto Biped Breathing Automation Example">
<img src="https://github.com/TrevisanGMW/maya-scripts/blob/master/gt_tools/media/gt_auto_biped_rigger_knuckles.gif?raw=true"
     alt="Auto Biped Abduction/Adduction System Example">

<h3>Settings:</h3>
<ul>
	<li><b>Use Real-time Skeleton:</b><br> Creates another skeleton without the parameter "Segment Scale Compensate" being active. This skeleton inherits the transforms from the controls while mimicking the behavior of the "Segment Scale Compensate" option, essentially creating a baked version of this Maya depended system.
	As this baked version does not yet fully support non-uniform scaling, it's recommended that you only use it if you are planning to later send this rig into a game engine or another 3d application. This will allow you to preserve the stretchy settings even in programs that do not support it.</li>
</ul>

<p><h3>Imports/Exporting Skin Weights:</h3>
This might be obvious, but when exporting and importing skin weights, don't forget to include all influences before importing it. This can be done by clicking on "Select Skinning Joints" then adding them as influences through "Rigging > Skin > Edit Influences > Add Influence"
<br></p>

<p><h3>Mirror Skin Weights with ngSkinTools:</h3>
If painting the skin weights with "ngSkinTools" (third party plugin) you might have to manually map some of the finger influences before mirroring it. This can be done through "ngSkinTools > Mirror > Influences Mapping > Edit influence associations... > Link, both ways" </p>

<br>
<p><h3>Auto Rigger Work Sample:</h3></p>
<p>Below you can watch a few animations that used Biped Auto Rigger to rig their characters.</p>
<img src="./media/biped_auto_rigger_home_remedy.jpg" alt="Biped Auto Rigger Home Remedy Promo">

<p>
<ul>
	<li><b>Home Remedy - Animated Short Film:</b><br><a href="https://vimeo.com/579130303">vimeo.com/579130303</a></li>
	<li><b>Art in the time of Corona:</b><br><a href="https://youtu.be/TtYRudIZBGQ?t=2023">youtu.be/TtYRudIZBGQ</a><br></li>
	<li><b>Short Horror Animation:</b><br><a href="https://youtu.be/pH62aGjf9-Y?t=1198">youtu.be/pH62aGjf9-Y</a></li>
</ul></p>

<p>Do you want to share your animation here? Send me a message!<br></p>

<br>

</div>

<!-- Biped Rig Interface -->
<div>
<h1>Biped Rig Interface</h1>

<img src="./media/biped_rig_interface.jpg" align="right"
     alt="Biped Rig Interface GUI">

<p>Extra functions and automation for rigs generated using GT Biped Auto Rigger.
<br>This script includes FK/IK Switchers, Pose managers, Animation managers and more.</p>

<p><b>How to use it:</b>
<br>1. Under "Namespace:" click on "Get" to use the character's namespace.<br>(In case you're not using a namespace, just click on "Clear")
<br>2. If the character is found, the FK/IK buttons will light up according to the current state.
<br>3. Use the desired function to animate or pose your character.</p>

<h3>FK/IK Tab:</h3>
<ul>
	<li><p>This is the FK/IK Switcher. When a button is colored light grey, it means that the system recognized its current state as FK or IK. Use Switch to toggle or click on the desired system to force it into that state. (Whatever pose found in one system will be copied into the other)
	</li>
	<li><b>Auto Key:</b> When transitioning from one system to the other you might want an animation to drive the transition. That's what this button will help you accomplish.<br>
	<b>Bake:</b> Uses the provided range to bake every frame while rematching one system into the other
	<br><b>Sparse:</b> Creates the first and last keys necessary to transition from one system to the other.
	<br><b>Get Selection Range (Button):</b> Gets the range of your current selection (from the timeline).
	<br><b>Get Timeline Range:</b> Gets the start and end frame from the beginning and ending of the timeline. Helpful when trying to transfer all data from one system to the other. When used in conjunction with the option "Key FK/IK Influence" (Under the Tab "Settings")</p>
	</li>
</ul>

<h3>Pose Tab:</h3>
<ul>
	<p>Used to manage static poses. It doesn't key the character, only poses it.</p>
	<li><b>Mirror:</b> Copies the transform data from one side of the rig into the other, mirroring its current pose.</li>
	<li><b>Reset Pose:</b> Resets the pose back to the rig default values.</li>
	<li><b>Import/Export Pose:</b> Allows you to import/export the current pose from/to a file.</li>

</ul>

<h3>Animation Tab:</h3>
<ul>
	<p>Used to manage static poses. It doesn't key the character, only poses it.</p>
	<li>
		<b>Mirror:</b> Copies the animation data from one side of the rig into the other, mirroring its values.
	</li>
	<li>
		<b>Reset Animation:</b> Deletes keyframes and Resets the pose back to the rig default values.
	</li>
	<li>
		<b>Import/Export Animation:</b> Allows you to import/export the current animation from/to a file.
	</li>
</ul>

<h3>Settings Tab:</h3>
<ul>
	<p>Overall Settings for this script. These are persistent and will retain their values in between sessions.</p>
	<li>
		<b>Allow Multiple Instances:</b> When active, you may open multiple instances of this script. Useful for when animating multiple character in the same scene.
	</li>
	<li>
		<b>Transfer Data to Offset Control:</b> Determines if the bake FK/IK data is transferred to the default Wrist/Ankle controls or their offset controls.
	</li>
	<li>
		<b>Key FK/IK Influence:</b> Creates a key in the influence values when switching between systems (FK/IK).
	</li>
	<li>
		<b>Reset Persistent Settings:</b> Resets current settings back to their default values.
	</li>
</ul>
<br>
</div>

<!-- Game FBX Exporter -->
<div>
<h1>Game FBX Exporter</h1>

<img src="./media/game_fbx_exporter.jpg" align="right"
     alt="GT Game FBX Exporter GUI">

<p>This script exports a biped rig into FBX while including only the necessary data for animation or model to work in a real-time engine. Any namespaces included in animation files (due to being references) are automatically stripped before exporting.</p>
<p>Generated FBX file uses real-time properties such as triangulation and SmoothingGroups and ContainerObjects</p>

<ul>
	<li><b>Export Model FBX File:</b> Exports the main skeleton (joints under "root_jnt") and skinned geometry (found under "geometry_grp")
	<br>This option is equivalent to exporting the skinned version of the model without animation into a real-time engine. It includes some keyframe data into it to be used a neutral pose.</li>
	<li><b>Export Animation FBX File:</b> Exports the main skeleton (joints under "root_jnt") after baking any interpolating keyframe data into individual keyframes.
	<br>This option doesn't include the model, only the root skeleton. It should be used to export animation only. Any namespaces will be automatically stripped from the rig in the export.</li>
</ul>
<br>

</div>

<!-- Retarget Assistant -->
<div>
<h1>Retarget Assistant</h1>

<img src="./media/retarget_assistant.jpg" align="right"
     alt="GT Retarget Assistant GUI">

<p>This script applies patches while HumanIK motion capture animation is transferred to a rig created with GT Biped Auto Rigger.
<br>For this script to work, the target rig should have a custom rig defined under HumanIK.</p>

<ul>
	<p><b>Patches:</b></p>
	<li>
		<b>Connect Toes:</b> Uses the HumanIK data to create a constraint connection between the source ball joint and the biped rig ball joint. Essentially transferring the ball joint motion from the source (mocap) to the target (rig)
	</li>
	<li>
		<b>Reconnect Spine:</b>This option will replace the data received from HumanIK and transfer the rotation directly from the spine joints to the rig controls.
		<br>WARNING: It might sometimes look funny or exaggerated because there is no scale compensation happening.
		To fix that, you can use the influence slider or compress/expand the entire animation till the desired result is achieved. (Found inside the "?" button)
	</li>
	<li>
		<b>Connect Fingers:</b>This option will extract the rotation of the finger joints that were defined through the HumanIK definition. If nothing was defined, nothing will be transferred. Much like the toe option, this option extracts whatever pose was left under the first frame of your timeline.<br>Invert Finger Rotation: Makes the main rotation (usually "Z") rotate in the opposite direction, which can help motion capture skeletons with unexpected orientations become compatible. (Found inside the "?" button)
	</li>
	<li>
		<b>Leg Stabilization:</b>This option will use the IK rig to collect the correct rotation data from the position of the mocap skeleton. This helps enforce the correct foot placement.
	</li>
	<li>
		<b>Unlock Rotations:</b>WARNING: This option should not be used for all bakes.
		It will unlock all rotations allowing for the knee and elbow to receive rotation data into any axis. This might be desired in some cases when counter rotation is happening, but keep in mind that the data will lose some precision when transferred to IK,due to plane rotation nature of the IK solver. Consider using the option "Merge FK axis" to re-bake the FK controls back into one single plane rotation.
	</li>
	<li>
		<b>Merge FX Axis:</b>This patch can only be used when "Unlock Rotations" options is active. It transfers the data to IK causing the channels to merge and then transfer it back into FK, making the animation live into only one channel instead of multiple channels.
		Even though it might look slightly incorrect, it might give you data that is easier to handle, essentially eliminating some counter rotations.
	</li>
</ul>

<p><b>HIK Character/Target Text Field </b><br> This is your final rigged character that will receive the animation. </p>
<p><b>HIK Mocap / Source Text Field </b><br> This is the motion capture skeleton to be sourced into the rig. </p>
<p><b>"P" (Properties) buttons </b><br> Selects the HumanIK properties of the character found in the text field. </p>
<p><b>Get Current Target/Source: </b><br>Populates the "HIK Character/Target" and "HIK Mocap / Source" text fields with the same data found under the HumanIK menu. </p>
<p><b>Bake Mocap with Fixes: </b><br>Bakes the Source character animation into the Target character while applying the active patches to the characters. </p>

<br>

</div>

</body>
