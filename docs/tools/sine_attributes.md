[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_sine_attributes.svg" alt="" align="absmiddle" width="36" height="36"> Add Sine Attributes

<img src="../media/add_sine_attributes.jpg" align="right"
     alt="GT Add Sine Attributes GUI">

<p>Create Sine attributes without using third-party plugins or expressions.
<br>Just select and object, then click on "Add Sine Attributes"</p>

<br>
<p>The selected object receives the following attributes.</p>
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

<br clear="all">

[← All tools](../README.md#tool-documentation)
