[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_crv_python.svg" alt="" align="absmiddle" width="36" height="36"> Curve to Python

Open **GT Tools → Curves → Curve to Python**. Select one or more curves or their transforms, then choose what the generated code should do.

![Curve to Python showing the code for a diamond control](../media/curve_to_python.jpg)

## Extract Curve to Python

Use this button to create new curves from the selected shapes. For example, select a control you use frequently, extract its code, and choose **Save to Shelf** to create more copies in other scenes.

## Extract Shape State to Python

The former **Extract Curve State** tool is now part of this window. Use **Extract Shape State to Python** before editing a control's shape. The code records the positions of the existing control vertices in object space.

To restore the shape, review the output and click **Run Code**. The original shape names and control vertex (CV) indices must still match. Save the code before extracting another curve, since both actions replace the output.

[← All tools](../README.md#tool-documentation)
