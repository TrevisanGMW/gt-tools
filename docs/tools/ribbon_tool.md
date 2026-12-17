[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_ribbon.svg" alt="" align="absmiddle" width="36" height="36"> Ribbon Tool

<img src="../media/ribbon_tool.jpg" align="right"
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

<br clear="all">

[← All tools](../README.md#tool-documentation)
