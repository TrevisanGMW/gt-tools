[← All tools](../README.md#tool-documentation)

# Utilities

<img src="../media/utilities.jpg" align="right"
     alt="GT Utilities Menu">

These commands follow the order of the **GT Tools → Utilities** menu. For commands in other menus, see [Curves](#curves), [Modeling](#modeling), and [Rigging](#rigging).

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

<br clear="all">

## Curves

<img src="../media/utilities_curves.jpg" align="right"
     alt="GT Utilities Curves">

<h3>Combine Curves</h3>
<p>Moves the curve shapes of the selected curves into one transform. If a Bezier curve is found, the utility can convert it to NURBS before combining.</p>

<h3>Separate Curves</h3>
<p>Parents every curve shape under a new transform, separating the selected curves into individual transforms.</p>

<br clear="all">

## Modeling

<img src="../media/utilities_modeling.jpg" align="right"
     alt="GT Utilities Modeling">

<h3>Preview All UDIMs</h3>
<p>Generates previews for all file nodes that use UDIM textures.</p>

<h3>Convert Bif to Mesh</h3>
<p>Converts selected Bifrost meshes into standard Maya meshes.</p>

<h3>Copy Material</h3>
<p>Copies a material from the selection for later application to another object or component selection.</p>

<h3>Paste Material</h3>
<p>Applies the material captured by <b>Copy Material</b> to the current selection.</p>

<br clear="all">

## Rigging

**Rivet Locator** creates a rivet between two polygon edges or at a point on a surface. Select the two edges or one surface point and choose **GT Tools → Rigging → Rivet Locator**.

[← All tools](../README.md#tool-documentation)
