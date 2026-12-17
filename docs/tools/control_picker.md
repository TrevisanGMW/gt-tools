[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_control_picker.svg" alt="" align="absmiddle" width="36" height="36"> Control Picker

Open **GT Tools → Animation → Control Picker** to select rig controls from a visual layout. A button can select one control, select a group, or run an action such as keying its targets.

[Create a picker](#create-a-picker) · [Save and store](#save-and-store) · [Settings](#settings) · [Templates](#templates)

## Create a picker

1. Open your rig in Maya. Choose **File → New Picker** (`Ctrl+N`) to start in Edit Mode, or use **File → Templates** to start from an existing layout. Toggle Edit Mode with `Ctrl+E`.
2. Select a few controls in Maya. Right-click an empty spot on the picker and choose **Add Here → Buttons from Selection (Layout Options)**.
3. Choose **Grid**, enable **Write control names on buttons**, and click **Create**. For a layout that follows the character’s silhouette, try **Projected from Camera** with the front camera instead.
4. Drag the buttons into place. Select a button and use the **Element** tab to adjust its size, shape, color, and targets. Give the layout a name in the **Picker** tab.
5. Exit Edit Mode, choose the rig in the top bar, and click a button. In the example below, clicking **left_hand** selects `runner:left_hand_ctrl` in Maya.

![Edit Mode with eight controls arranged by body part and the left hand selected in the Element inspector](../media/control_picker_layout.png)

**To make one button select several controls**, select them together in Maya and choose **Add Here → Button**. To fix an existing button, select the correct controls in Maya, then right-click the button in Edit Mode and choose **Replace Targets with Maya Selection**.

## Using the picker

- **Selection** — Click to replace the selection, `Shift`-click to add, `Ctrl`-click to remove, or `Ctrl+Shift`-click to toggle. Double-click a parent button to select its picker hierarchy. Assigned actions can override these clicks.
- **Multiple characters** — Use **Scene → Follow Selection** to switch rigs when you select a control in Maya. **Scene → Control Several Rigs** sends the same clicks to additional rigs.
- **Missing controls** — Try **Scene → Refresh Rigs**, then **Utilities → Validate Picker**. If the rig uses different control names, use **Utilities → Search and Replace** to update the targets.

## Save and store

**File → Save As** writes a reusable `.picker` file. It contains the layout, button targets, actions, and picker settings. The rig and animation stay in Maya. Use **File → Open Picker** to load the file manually.

To have the picker open with a rig, choose **Scene → Store Picker in Scene**, check **Rig Namespace**, choose how and where to store it, then click **Store**. **Save the Maya scene** to keep that association. Save the `.picker` file first to enable the linked options.

![Store Picker in Scene with the runner namespace, linked file and embedded fallback, and a separate picker node](../media/control_picker_storage.png)

| Storage | What opens next time |
| --- | --- |
| **Linked File + Embedded Fallback** (default) | The latest file when available, or the copy stored in Maya if the file is missing. Useful for shared rigs and offline work. |
| **Linked File** | The scene stores only the path. Everyone needs access to the file. |
| **Embedded Snapshot** | The scene opens its saved copy. Later edits to the external picker do not propagate. |

For a shot-specific layout, choose **Separate Picker Node** to keep the picker in the animation scene. To distribute a picker with a character, open the editable rig file, choose **Rig Root Node**, and save the rig. Referenced nodes are read-only.

**File → Save** updates the file and any writable scene copies. **Scene → Update Scene Copy** updates the active rig’s stored data without writing the external file. A linked file still takes priority over its fallback. **Remove Picker from Scene** leaves the external file intact.

## Settings

In Edit Mode, the **Picker** tab controls this layout. Use **Views** to separate body and face controls, **Default View** to choose which opens first, and **Layers** to hide groups of buttons. The **Palette** defines reusable colors. **Mirroring** sets the center line and name pairs such as `left_` and `right_`. The **Component** tab lets you manage a reusable group of elements, such as a hand.

**Utilities → Preferences** saves your personal defaults across pickers.

| Tab | What to adjust |
| --- | --- |
| **Animation** | Automatically load stored pickers, group identical pickers into one tab, highlight selected controls, flag missing targets, and control whether empty clicks clear the selection. |
| **Storage** | Choose the default storage mode and node. If the same picker exists in a shot and a referenced rig, **Prefer** decides which copy opens. The animation scene copy wins by default. |
| **Editing** | Set new button dimensions, grid spacing and snapping, hierarchy lines, undo history, and the custom shape folder. **Curve Plane** controls how Maya curves are flattened into button shapes. |

If automatic loading is off, use **Scene → Load Pickers from Scene**.

## Templates

**File → Templates** opens an unsaved copy. Use **Save As** to keep your changes or **File → Templates → Save Current as Template** to reuse your layout on future characters.

### Biped Body

Select limb, spine, and finger controls from the body layout. The labeled IK and FK buttons select the corresponding controls.

![Biped Body picker template](../media/control_picker.png)

### MetaHuman Face

The face layout groups the brow, eye, mouth, and jaw controls. Use the tabs above the picker to switch between the body and face.

![MetaHuman Face picker template](../media/control_picker_face.png)

[← All tools](../README.md#tool-documentation)
