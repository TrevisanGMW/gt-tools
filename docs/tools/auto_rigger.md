[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_auto_rigger.svg" alt="" align="absmiddle" width="36" height="36"> Auto Rigger

<p>Auto Rigger is a modular rig-building system. A project stores an ordered hierarchy of modules, proxy placement, module settings, and build options. Templates provide useful starting points, but modules can also be combined into custom character, creature, or prop rigs.</p>

![Auto Rigger interface](../media/auto_rigger.png)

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

<br clear="all">

[← All tools](../README.md#tool-documentation)
