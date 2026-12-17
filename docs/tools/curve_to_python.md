[← All tools](../README.md#tool-documentation)

# Curve to Python

To capture an existing curve's shape, see [Extract Curve State](extract_curve_state.md).

<img src="../media/curve_to_python.jpg" align="right"
     alt="Generate Python Curve GUI">

<p>This script generates the Python code necessary to create a selected curve.<br>Helpful for when you want to save a curve to your shelf or to add it to a script.</p>

<p><b>How to use it:</b>
<br>1. Make sure you delete the curve's history before generating the code.
<br>2. Select the curve you want to convert to code.
<br>3. Click on the "Generate" button to generate the code.</p>

<p><b>Add import "maya.cmds": </b><br>Adds a line that imports Maya's cmds API. This is necessary for when running python scripts.</p>

<p><b>Force Open: </b><br>Doesn't check if the curve is periodic leaving it open.</p>

<p><b>"Generate" button:</b><br>Outputs the python code necessary to create the curve inside the "Output PYthon Curve" box.</p>

<p><b>Run Code: </b><br>Attempts to run the code (or anything written) inside  "Output Python Curve" box  </p>
<p><b>Save to Shelf: </b><br>Saves the code (or anything written) inside "Output Python Curve" box as a shelf button.</p>

<br clear="all">

[← All tools](../README.md#tool-documentation)
