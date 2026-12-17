[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_startup_scripts.svg" alt="" align="absmiddle" width="36" height="36"> Startup Scripts

<p>Startup Scripts is a preference-backed way to configure Python that runs after GT Tools has loaded. It is intended for personal or studio defaults that need Maya to be available first, without manually editing <code>userSetup.py</code>. Configure a script to run in Interactive Maya, in <code>mayapy</code>, after a scene finishes opening, or in any supported combination of those events.</p>

![Startup Scripts interface](../media/startup_scripts.png)

<p><b>Quick workflow:</b></p>
<ol>
  <li>Click <b>Add</b>, give the configuration a descriptive name, and leave it enabled.</li>
  <li>Choose the run mode that matches the code: Interactive Maya for UI or viewport work, <code>mayapy</code> for headless automation, and File Open for scene-dependent setup.</li>
  <li>Add inline Python, external <code>.py</code> files, and/or script directories. Sources execute in this order: inline code, external files in their list order, then every Python file in each enabled directory and subdirectory in alphabetical order.</li>
  <li>Use <b>Run Selected</b> to test the configuration immediately. This manual run ignores the selected trigger and any frequency limit.</li>
</ol>

<p><b>Frequency and source controls:</b><br>Each source file or directory can be disabled without removing its path. A configuration can also be limited to run every chosen number of days, weeks, months, or years; the date is recorded only after a successful scheduled run. If one source fails, the error is written to Maya's output while later sources in that configuration are still allowed to run.</p>

<p><b>Examples and backups:</b><br>The <b>Examples</b> menu loads editable samples for common Maya preferences, scene defaults, and timeline settings. <b>Export Backup</b> saves all Startup Scripts configurations as JSON. <b>Import Backup</b> replaces the current Startup Scripts configuration list after confirmation, so export a backup before importing a different setup.</p>

<p><b>Safety:</b><br>Startup Scripts executes arbitrary Python automatically. Test new configurations with <b>Run Selected</b> first, use trusted external files only, and keep destructive or scene-changing scripts disabled until their behavior has been verified.</p>

<br clear="all">

[← All tools](../README.md#tool-documentation)
