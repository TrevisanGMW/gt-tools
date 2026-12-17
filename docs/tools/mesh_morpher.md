[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_mesh_morpher.svg" alt="" align="absmiddle" width="36" height="36"> Mesh Morpher

<p>Mesh Morpher uses cached RBF data to transfer a shape relationship from a source/target mesh pair onto one or more subject meshes with matching topology. This is useful for generating consistent variations, transferring a sculpted shape to another mesh, or producing a family of reshaped outputs without manually editing every vertex.</p>

![Mesh Morpher interface](../media/mesh_morpher.png)

<p><b>Main settings and workflow:</b></p>
<ol>
  <li>Create an RBF cache with <b>Create Cache from Selection...</b> by selecting the source mesh first and the target mesh second. Existing cache data can also be loaded with <b>Load Definitions</b>.</li>
  <li>In <b>Subject Meshes</b>, click <b>Add Selected</b> to add clean meshes with matching topology. Check the subjects that should be generated; double-click a name to edit it.</li>
  <li>Select a subject and configure its post-processing tabs. These settings are stored per subject.</li>
  <li>Use <b>Save Definitions</b> to preserve the cache, subject, and add-on configuration as JSON, then click <b>Generate Reshaped Meshes</b> to create duplicated outputs.</li>
</ol>

<p><b>Available post-processing add-ons:</b></p>
<ul>
  <li><b>Delta Mush:</b> Smooths selected vertex regions on the reshaped result with masked Delta Mush layers.</li>
  <li><b>Masking:</b> Limits the morph influence to selected vertex ranges and can preserve specified translations.</li>
  <li><b>Anchor:</b> Keeps a chosen vertex or anchor point aligned while applying the morph to a region.</li>
  <li><b>Renaming:</b> Applies search/replace layers, an override, prefix, or suffix to generated mesh names.</li>
</ul>

<p>Start with one cache and one subject to verify topology and output naming before generating a larger set. NumPy and SciPy may be requested when the tool is launched because the RBF calculation depends on them.</p>

<br clear="all">

[← All tools](../README.md#tool-documentation)
