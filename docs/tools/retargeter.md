[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_retarget_animation.svg" alt="" align="absmiddle" width="36" height="36"> Retargeter

<p>Retargeter transfers animation from a source skeleton to a target rig through a reusable definition. It is designed for repeatable animation transfer between Maya scenes, FBX files, and compatible rigs while preserving control over namespaces, scene preparation, mapping methods, baking, and output files.</p>

![Retargeter interface](../media/retargeter.png)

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

<br clear="all">

[← All tools](../README.md#tool-documentation)
