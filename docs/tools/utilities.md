[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/root_utilities.svg" alt="" align="absmiddle" width="36" height="36"> Utilities

<img src="../media/utilities.jpg" align="right" alt="GT Tools Utilities menu with small square option boxes at the right of some commands">

## Using option boxes

In **GT Tools → Utilities**, a small square **□** to the right of a command opens an optional window with extra settings and actions. Maya calls this square the **option box**.

- **Click the name** to run the default action immediately.
- **Click the square** to open the options without running the action. You can dock the window or leave it open while you work in Maya.

For example, click the square beside [Reload File](#reload-file) to browse neighboring files, [Move Pivot to Base](#move-pivot-to-base) to choose a corner, or [Delete Keyframes](#delete-keyframes) to limit which keys are removed.

Other commands with option boxes include **Convert to Locators**, **Move Pivot to Top**, **Reset Joints Display**, **Delete Namespaces**, and **Delete Display Layers**.

For utility commands in other menus, see [Curves](#curves), [Modeling](#modeling), and [Rigging](#rigging).

<p><b>Standalone use: </b>
<br>In case you're using the standalone version of GT Utilities, you'll have to uncomment one of the functions at the bottom of the script.</p>

### Reload File

**Clicking the command name discards unsaved changes** and reopens the current scene from disk. The scene must have been saved at least once.

Click the option box to open this window. Leave **Force Operation** off to keep Maya’s save prompt when switching or reloading files.

![Reload File options with Force Operation and Loop Directory unchecked](../media/reload_file_options.png)

Use **Previous** and **Next** to move through files in the same folder. **File Formats** filters the list by extension. Enable **Loop Directory** to wrap from the last matching file to the first, or vice versa.

<br clear="all">

<h3>Open File Directory</h3>
<p>This utility attempts to open the current Maya file directory.
<br>In case it fails, the path for the file is printed to the script editor.
<br>It only works if the file was saved at least once.</p>

<h3>Complete HUD Toggle</h3>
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

### Move Pivot to Base

Click the command name to move the pivot to the base of the selection’s bounding box. Click the option box to choose a specific position on the base.

![Move Pivot to Base options showing nine anchor positions](../media/move_pivot_base_options.png)

For example, click **Front-Left** to place the pivot at the lower front-left corner.

### Move Pivot to Top

The same nine positions are available on the top of the bounding box. Click the option box beside **Move Pivot to Top** to choose one.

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

### Delete Keyframes

**Clicking the command name deletes time-based animation keys across the entire scene**, even if you have objects selected. It leaves Set Driven Keys intact.

To limit the operation, click the option box. The window defaults to **All Objects**. The example below shows **Selected Objects**.

![Delete Keyframes options set to Selected Objects and Time (Animation)](../media/delete_keyframes_options.png)

#### Remove keys after a frame on selected controls

1. Set **Scope** to **Selected Objects** and **Keyframe Type** to **Time (Animation)**.
2. Select the controls in Maya and move the playhead to the last frame you want to keep.
3. Click **Delete After Current Frame**. The window uses the selection at the moment you click.

Use **Delete Outside Timeline** to keep the animation start-to-end range, or **Delete Outside Playback Range** to keep the playback range. For driven keys, choose **Double (Driven)**. **Both** includes animation and driven keys.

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

<h3>Preview All UDIMs</h3>
<p>Generates previews for all file nodes that use UDIM textures.</p>

<h3>Convert Bif to Mesh</h3>
<p>Converts selected Bifrost meshes into standard Maya meshes.</p>

[Copy/Paste Material](copy_paste_material.md) transfers single materials and per-face assignments from one selection to another.

## Rigging

**Rivet Locator** creates a rivet between two polygon edges or at a point on a surface. Select the two edges or one surface point and choose **GT Tools → Rigging → Rivet Locator**.

[← All tools](../README.md#tool-documentation)
