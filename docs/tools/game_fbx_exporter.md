[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_game_fbx_exporter.svg" alt="" align="absmiddle" width="36" height="36"> Game FBX Exporter

<img src="../media/game_fbx_exporter.jpg" align="right"
     alt="GT Game FBX Exporter GUI">

<p>This script exports a biped rig into FBX while including only the necessary data for animation or model to work in a real-time engine. Any namespaces included in animation files (due to being references) are automatically stripped before exporting.</p>
<p>Generated FBX file uses real-time properties such as triangulation and SmoothingGroups and ContainerObjects</p>

<ul>
	<li><b>Export Rig FBX File:</b> Exports the main skeleton (joints under "root_jnt") and skinned geometry (found under "geometry_grp")
	<br>This option is equivalent to exporting the skinned version of the model without animation into a real-time engine. It includes some keyframe data into it to be used a neutral pose.</li>
	<li><b>Export Animation FBX File:</b> Exports the main skeleton (joints under "root_jnt") after baking any interpolating keyframe data into individual keyframes.
	<br>This option doesn't include the model, only the root skeleton. It should be used to export animation only. Any namespaces will be automatically stripped from the rig in the export.</li>
  <li><b>Export Everything to FBX File</b> currently runs the same export as <b>Export Rig FBX File</b>. Use the animation button for baked motion.</li>
</ul>

<br clear="all">

[← All tools](../README.md#tool-documentation)
