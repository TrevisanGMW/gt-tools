[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_rig_interface.svg" alt="" align="absmiddle" width="36" height="36"> Biped Rig Interface

<img src="../media/biped_rig_interface.jpg" align="right"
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

<br clear="all">

[← All tools](../README.md#tool-documentation)
