[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_create_fk.svg" alt="" align="absmiddle" width="36" height="36"> Create FK Driver

Create controls and offset groups for a joint chain.

![Create FK Driver with hierarchy and naming options](../media/create_fk_driver.jpg)

1. Select the joints. To start from a root joint, enable **Include Joint Hierarchy**. Use **Ignore joints containing** to exclude names such as `endJnt`.
2. Enable **Mimic Joint Hierarchy** to parent the controls in the same order as the joints. **Constrain Joints** makes the controls drive the joints.
3. Choose a shape and radius. For **Custom Python**, use [Curve to Python](curve_to_python.md) to generate its creation code.
4. Set the joint, control, and group suffixes, then click **Create FK Drivers**.

**Colorize Controls** uses blue for left prefixes (`l_`, `left_`), red for right prefixes (`r_`, `right_`), and yellow for center controls.

[← All tools](../README.md#tool-documentation)
