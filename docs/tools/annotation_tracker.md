[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_annotation_tracker.svg" alt="" align="absmiddle" width="36" height="36"> Annotation Tracker

<p>Annotation Tracker annotates animation ranges with structured production metadata. It combines a visual range timeline with schema-driven file and frame fields, allowing teams to annotate clips consistently and run small Python automations against the selected ranges.</p>

![Annotation Tracker interface](../media/annotation_tracker.png)

<p><b>Main settings and workflow:</b></p>
<ol>
  <li>Open the tool and load a JSON schema. The bundled sample schema demonstrates file-level fields such as quality and source, plus range fields such as state, style, stance, interaction, and events.</li>
  <li>Use the <b>Tools</b> tab to choose <b>Navigate</b>, <b>Select</b>, <b>Edit</b>, or <b>Razor</b> mode. Enable magnet snapping, auto-crop, or auto-stretch when building adjacent ranges.</li>
  <li>Create or select a range, then fill its name, start/end frames, color, lock state, and schema-defined metadata in <b>Range Data</b>. File-level fields are edited in <b>File Data</b>.</li>
  <li>Use <b>Automations</b> to run configured Python scripts, and use <b>Preferences</b> to control schema/automation paths, display, colors, timeline behavior, scene-node writing, and JSON import/export.</li>
</ol>

<p><b>Important data settings:</b> <b>Write Data to Scene Node (animAnnotationData)</b> keeps the tracker data with the Maya scene. <b>Import JSON</b> and <b>Export JSON</b> exchange the current ranges and metadata, while schema validation warns when imported data no longer matches the active schema.</p>

<p><b>How to start:</b> Begin with the bundled sample schema, draw a range on the timeline, enter its metadata, and confirm the validation status. Create a copy of the sample schema when a project needs additional fields, and keep the schema with the animation data so future imports use the same field definitions.</p>

<br clear="all">

[← All tools](../README.md#tool-documentation)
