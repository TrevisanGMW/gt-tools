[← All tools](../README.md#tool-documentation)

# Create FK Driver

<img src="../media/create_fk_driver.jpg" align="right"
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

<br clear="all">

[← All tools](../README.md#tool-documentation)
