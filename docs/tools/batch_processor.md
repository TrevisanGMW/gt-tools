[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_batch_processor.svg" alt="" align="absmiddle" width="36" height="36"> Batch Processor

<p>Batch Processor automates a repeatable sequence of work across one or more Maya scenes. It is intended for production jobs that would be slow or error-prone to perform manually, such as importing files, running scripts, validating scenes, retargeting animation, exporting deliverables, and capturing previews. Projects are saved as readable files, so the same process can be reviewed, reused, and run again without rebuilding the task list.</p>

## Example workflow

This example imports motion files, retargets the animation to a runner rig, validates the motion, captures a playblast, and exports FBX files. Select **Retarget** to configure the rig and namespaces.

![Batch Processor interface](../media/batch_processor.png)

The tracker below shows simulated progress for ten files across three workers. Expand a file to see which task is running.

![Batch Processor Tracker with Jump_Start.fbx expanded during retargeting](../media/batch_processor_tracker.png)

<p><b>Main settings and workflow:</b></p>
<ol>
  <li>Create a new batch project or open an existing project file.</li>
  <li>Configure the project directory and any path templates used by the tasks. Paths can use project and neighboring-task variables so outputs remain organized when the input changes.</li>
  <li>Add tasks to the tree, reorder or duplicate them, and disable optional steps when needed. Select a task to edit its settings in the attribute panel.</li>
  <li>Click <b>Validate</b> to check paths and task settings before processing. Use <b>Run</b> to start at the first enabled task or <b>Run Selected</b> to start at the selected task.</li>
  <li>Review the tracker and logs for succeeded, skipped, or failed work items before using the generated files.</li>
</ol>

<p><b>Project task numbering:</b> Use <code>{task-idx-padded}</code> for a padded task number
(<code>01</code>, <code>02</code>) or <code>{task-index}</code> for an unpadded number
(<code>1</code>, <code>2</code>). The task's regular <b>I/O Index</b> checkbox controls participation.</p>

<p><b>Task numbering within segments:</b> Use <code>{seg-task-idx-padded}</code> for a padded task number
(<code>01</code>, <code>02</code>) or <code>{seg-task-index}</code> for an unpadded number
(<code>1</code>, <code>2</code>). These counters restart at each <b>Start New Segment</b> input boundary
or <b>Add Separator</b> divider. For example, <code>{project-dir}/{task-dir}/{seg-task-idx-padded}_export</code>
lets corresponding tasks in separate segments use the same output folder. The regular <b>I/O Index</b>
checkbox controls participation in both project and segment numbering. An unchecked task resolves
to <code>00</code>/<code>0</code> and does not advance either counter.
<b>Ignore Disabled Tasks for Index</b> applies to both counters; disabled boundaries still
restart the segment counter.</p>

<p><b>Neighbor task numbering:</b> Use <code>{previous-task-idx-padded}</code>,
<code>{previous-previous-task-idx-padded}</code> (also <code>{pre-previous-task-idx-padded}</code>),
or <code>{next-task-idx-padded}</code> for padded project numbers. For each neighbor's number within
its own segment, use <code>{seg-previous-task-idx-padded}</code>,
<code>{seg-previous-previous-task-idx-padded}</code> (also <code>{seg-pre-previous-task-idx-padded}</code>),
or <code>{seg-next-task-idx-padded}</code>. Replace <code>-idx-padded</code> with <code>-index</code>
for unpadded values. Neighbor lookup skips disabled tasks; missing or excluded neighbors resolve to
<code>00</code>/<code>0</code>. Older neighbor <code>-idx</code> names remain available in Python script
environments and custom queries for compatibility.</p>

<p><b>Available tasks:</b> Tasks are grouped by purpose in the task menu.</p>
<ul>
  <li><b>Input Files:</b> Finds source files or folders and starts an input segment.</li>
  <li><b>Import/Open Maya:</b> Imports or opens a Maya scene for the current process.</li>
  <li><b>Python:</b> Runs inline Python or a configured Python script.</li>
  <li><b>Rename:</b> Applies a consistent name to the current work item.</li>
  <li><b>Map Hierarchy:</b> Maps relationships between source and target hierarchies.</li>
  <li><b>Command:</b> Runs a program or shell command (System Shell or PowerShell) and streams its output into the batch log. Supports arguments, a working directory, extra environment variables, accepted exit codes, and a Fail/Warning/Ignore failure action. <b>Wait Until Ready</b> waits for a URL, port, file, or check command (for example, start a Docker container and wait for its health URL). <b>Launch And Continue</b> opens a program without waiting for it. Runs once per item, or once before or after all jobs.</li>
  <li><b>MotionBuilder:</b> Runs a script in MotionBuilder.</li>
  <li><b>Blender:</b> Runs a script in Blender.</li>
  <li><b>Unreal Engine:</b> Runs a script in Unreal when the executable is configured.</li>
  <li><b>Save Maya File:</b> Saves the current Maya result to an output file.</li>
  <li><b>USD Export:</b> Exports the current scene or result as USD.</li>
  <li><b>FBX Export:</b> Exports the current scene or result as FBX.</li>
  <li><b>Retarget:</b> Applies a GT Retargeter definition to animation.</li>
  <li><b>HumanIK Retarget:</b> Retargets animation through Maya HumanIK.</li>
  <li><b>Build Auto Rig:</b> Builds an Auto Rigger project as a batch step.</li>
  <li><b>Clip Split:</b> Separates an animation range into individual clips.</li>
  <li><b>Clip Snapshot:</b> Creates a saved snapshot of an animation clip.</li>
  <li><b>Annotation Snapshot:</b> Stores and restores Annotation Tracker data for a sequence of files.</li>
  <li><b>Report:</b> Collects read-only information about the processed files into a report.</li>
  <li><b>Delete Path:</b> Deletes files under a configured project path.</li>
  <li><b>Archive:</b> Compresses selected results into an archive.</li>
  <li><b>Validate Scene:</b> Runs the configured Maya scene validators.</li>
  <li><b>Validate Integrity:</b> Checks files for expected integrity and availability.</li>
  <li><b>Validate Parity:</b> Compares folders for matching contents.</li>
  <li><b>Validate Animation:</b> Scores the animation of each Maya scene, FBX, or USD file from 0 to 100 with configurable checks (jitter, pops, foot sliding, ground contact, limb intersection, and more). Set <b>Skeleton</b> to None for General checks only, or pick a skeleton to add the Biped checks. Optionally stores the score as a Maya attribute, exports graphs, and runs a post-script. Can run once before or after all jobs, on its own, without input files.</li>
  <li><b>Repair Animation:</b> Patches the issues found by the animation checks (foot sliding, pops, jitter, ground contact, limits, and more) and keeps only repairs that raise the score. Issues come from an evaluation inside the task or from a Validate Animation report (batch or per-file JSON, or a folder of them). Choose which checks may be repaired and how (Auto ladder or a specific repair, with per-check score limits and parameter overrides), skip files by result, score, or name, and set the acceptance rules (one check at a time or all at once, minimum gain, check drop guard). Patched files go to the task folder (or over the incoming file with <b>Modify</b>); unpatched files are copied, passed on, or stopped. Supports <b>Dry Run</b>, a <b>Preview On Current Scene</b> action that restores the scene, repair summaries and JSON reports, and a patch manifest of the kept steps.</li>
  <li><b>Validate Python:</b> Runs a custom inline or external Python validation script that reports errors, warnings, and skips for each file.</li>
  <li><b>Capture Thumbnail:</b> Saves a representative image of the result.</li>
  <li><b>Capture Playblast:</b> Creates a playblast from the processed scene.</li>
</ul>
<p>Hover over task fields for accepted values and file-handling behavior. Keep destructive cleanup tasks disabled until the input, output, and validation steps have been tested on a small sample.</p>

<br clear="all">

[← All tools](../README.md#tool-documentation)
