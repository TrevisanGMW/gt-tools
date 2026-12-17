[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_outliner_sorter.svg" alt="" align="absmiddle" width="36" height="36"> Outliner Sorter

<img src="../media/outliner_sorter.jpg" align="right"
     alt="Outliner Sorter GUI">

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

<br clear="all">

[← All tools](../README.md#tool-documentation)
