[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_anim_evaluator.svg" alt="" align="absmiddle" width="36" height="36"> Animation Evaluator

<p>Animation Evaluator scores animation quality from 0 to 100. General mode works with any animated nodes (jitter, position and rotation pops, excessive speed, frozen motion, scale changes, bone stretch, invalid values). Biped mode adds foot sliding, planted-foot jitter, ground penetration, floating, contact flicker, knee hyperextension, limb intersection, balance, airborne gravity, and gait asymmetry. Every distance is scaled by the measured leg length, so the defaults work at any scene scale and frame rate.</p>

This example uses a test joint with an abrupt change in height. Expand a result to find the affected frames and node.

![Animation Evaluator interface](../media/anim_evaluator.png)

<p><b>Main settings and workflow:</b></p>
<ol>
  <li>Choose the <b>Mode</b>: <b>General</b> checks any animated nodes (pick them with <b>Nodes</b>), <b>Biped</b> adds the body checks. Controls that do not apply to the current choice are disabled.</li>
  <li>For Biped mode, pick a <b>Skeleton</b>. Maya HumanIK and Unreal Mannequin are built in. For any other rig, map the roles (hips, thighs, knees, feet, toes, arms) to joint names in the <b>Skeleton</b> tab, then use <b>Save As</b> to export a Custom Skeleton JSON file. Prefixes such as <code>Character1_</code> and namespaces are matched automatically.</li>
  <li>Choose the frame range, then click <b>Evaluate Scene</b>. Double-click a frame span in <b>Results</b> to jump to it, or an offender to select it.</li>
  <li>Tune the <b>Checks</b> tab: enable checks, set weights and warn/fail thresholds, allow failures, ignore frame ranges, and adjust each check's <b>Detection Settings</b>. Presets store only the values that differ from the defaults.</li>
  <li>Use <b>Write Score</b> to store the score on an integer attribute (a dedicated <code>motionEval</code> network node by default). Where the score goes, and whether a short JSON summary (<b>Store Report</b>) is saved next to it, is set in the <b>Preferences</b> tab. <b>Export Graphs</b> saves PNG graphs of what each check measured, with its threshold and flagged frames, to a folder you choose.</li>
</ol>

<p><b>Batch Processor:</b> The <b>Validate Animation</b> task runs the same evaluation on every incoming Maya scene, FBX, or USD file (other files in the source folder, such as reports, are ignored). USD files are imported at their own frame rate, and Z-up files are rotated into Maya's Y up when <b>Align USD Up</b> (Scene Load row) is on. The optional <b>Filters</b> section (off by default) evaluates only files whose name matches the <b>Include</b> patterns and none of the <b>Exclude</b> patterns. With <b>Run Once Before All Jobs</b> or <b>Run Once After All Jobs</b>, the task scores its source folder once; a project whose processing tasks all run once needs no input task or input files. Its <b>Skeleton</b> setting decides what is checked: <b>None</b> runs only the General checks, and a built-in skeleton or a Custom Skeleton file adds the Biped checks. Checks come from an inline or saved preset. The task can write the score attribute, write outputs into its task folder (a batch summary sorted by score by default; optionally a batch JSON report, a batch graph with one row per file and one cell per check, and per-file summaries, JSON reports, and graphs, which can be limited to failed files; per-file outputs go in one folder per file unless Per-File Folders is off), run a post-script (an example copies the score into the Annotation Tracker quality field), and save the scene in place. Saving never overwrites the original input unless explicitly allowed.</p>
<p><b>Without the Batch Processor:</b> <code>gt/core/motion_eval/README.md</code> shows how to run the same checks and outputs from Python or the command line (<code>mayapy -m ...motion_eval.runner job.json files...</code>), including headless servers. The package has no gt-tools imports, so the <code>motion_eval</code> folder can be copied on its own. Validate Animation task settings and their runner job keys:</p>
<table>
  <tr><th>Validate Animation task</th><th>Job key</th></tr>
  <tr><td>Skeleton (None / built-in / Custom Skeleton + Custom SKM File)</td><td><code>skeleton</code> (<code>"none"</code>, key, or JSON path)</td></tr>
  <tr><td>Checks and Thresholds (inline or Preset File)</td><td><code>preset</code> (dictionary or JSON path)</td></tr>
  <tr><td>Frame Range, Start, End</td><td><code>range_mode</code>, <code>custom_start</code>, <code>custom_end</code></td></tr>
  <tr><td>Nodes, Node List</td><td><code>general_scope</code>, <code>node_list</code></td></tr>
  <tr><td>Scene Load (Open / Import)</td><td><code>load_mode</code></td></tr>
  <tr><td>Scene Load &gt; Align USD Up</td><td><code>align_up_axis</code></td></tr>
  <tr><td>Filters &gt; Enable Filters / Include / Exclude</td><td><code>filter_enabled</code>, <code>filter_include_patterns</code>, <code>filter_exclude_patterns</code></td></tr>
  <tr><td>Output Folder</td><td><code>output_dir</code></td></tr>
  <tr><td>Output &gt; Summary / JSON Report / Graphs, Per-File Folders, Only On Failure</td><td><code>outputs</code></td></tr>
  <tr><td>Score Attribute &gt; Write Score, Target, Attributes, Policy</td><td><code>write_score</code>, <code>score</code></td></tr>
  <tr><td>Score Attribute &gt; Save Scene</td><td><code>save_copy_dir</code> (saves a copy; inputs are never overwritten)</td></tr>
</table>
<p>Not included in the runner: the task's post-script, tracker reporting, and the validation log.</p>

<br clear="all">

[← All tools](../README.md#tool-documentation)
