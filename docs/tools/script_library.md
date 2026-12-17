[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_script_library.svg" alt="" align="absmiddle" width="36" height="36"> Script Library

<p>Script Library stores, organizes, and runs a personal collection of quick Python scripts. It is useful for small Maya actions that you run often but do not want to maintain as individual shelf buttons or separate files. The library stores its managed <code>.py</code> files and metadata in your GT Tools user files folder.</p>

![Script Library interface](../media/script_library.png)

<p><b>Quick workflow:</b></p>
<ol>
  <li>Enable <b>Edit Mode</b> and click <b>Add</b>, or import an existing Python script.</li>
  <li>Set the display name, edit the script content, and optionally add a description.</li>
  <li>Save the changes, or enable <b>Auto Save Changes</b> to save as fields are edited.</li>
  <li>Return to use mode, select the script, and click <b>Run</b>. You can also right-click a list item to run it, open its file, or add it to the current Maya shelf.</li>
</ol>

<p><b>Organizing scripts:</b><br>The search field matches display names, file names, and descriptions. Each item can have a package icon, a copied custom image, or a viewport snapshot; it can also be hidden from use mode without being deleted. The script file name and the display name are separate, so a file can retain a stable technical name while using a friendlier label in the library.</p>

<p><b>Importing and sharing:</b><br><b>Import Script</b> accepts Python files and individual <code>.gtscript</code> archives. <b>Export Script</b> creates a self-contained <code>.gtscript</code> archive containing the script and any managed custom icon or snapshot. <b>Export Library Backup</b> creates a <code>.gtscriptlib</code> archive for the complete library. When a library backup contains a script with the same stable ID, the import flow offers to replace that script while preserving other library entries.</p>

<p><b>Safety:</b><br>Running a library item executes its Python code in Maya. Only import or run scripts from trusted sources, and review scripts before adding them to a shared shelf or library backup.</p>

<br clear="all">

[← All tools](../README.md#tool-documentation)
