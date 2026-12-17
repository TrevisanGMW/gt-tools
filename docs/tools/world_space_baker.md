[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_world_space_baker.svg" alt="" align="absmiddle" width="36" height="36"> World Space Baker

<img src="../media/world_space_baker.jpg" align="right"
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

<br clear="all">

[← All tools](../README.md#tool-documentation)
