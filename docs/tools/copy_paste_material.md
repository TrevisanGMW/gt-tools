[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/util_mod_copy_material.svg" alt="" align="absmiddle" width="36" height="36"> Copy/Paste Material

Open **GT Tools → Modeling → Copy/Paste Material**. Both actions share one window.

![Copy/Paste Material with component matching by position](../media/utilities_modeling.jpg)

1. Choose a mode and select the source geometry or components.
2. Click **Copy Material** and check the clipboard status.
3. Select the destination geometry or components and click **Paste Material**.

## Choosing a mode

| Mode | When to use it |
| --- | --- |
| Single Material | Apply one material to the target objects or selected faces. |
| Components - Matching IDs | Transfer per-face assignments between meshes with matching face indices. |
| Components - By Position | Match faces spatially when the indices differ. |

For position matching, choose **Object (Local)** for duplicates moved apart in the scene, or **World** for meshes that overlap in the viewport. **Tolerance** sets the distance for an exact match. Turn off **Assign closest component when outside tolerance** to leave unmatched components alone.

[← All tools](../README.md#tool-documentation)
