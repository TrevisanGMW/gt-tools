[← All tools](../README.md#tool-documentation)

# <img src="../../gt/ui/resources/icons/tool_clip_tracker.svg" alt="" align="absmiddle" width="36" height="36"> Clip Tracker

<p>Animation Clip Tracker stores named animation ranges directly in the Maya scene. It provides a compact clip list and an optional interactive timeline so animators can mark, review, reorder, play, and export clips without maintaining frame notes outside the scene.</p>

![Animation Clip Tracker interface](../media/anim_clip_tracker.png)

<p><b>Main settings:</b></p>
<ul>
  <li><b>Clip list:</b> Edit clip names, start frames, and end frames; add, delete, play, or apply a clip range to Maya's playback range.</li>
  <li><b>Warnings:</b> Enable minimum/maximum frame checks and overlap detection to flag inconsistent clip ranges.</li>
  <li><b>Timeline View:</b> Show clip blocks, choose <b>Navigate</b>, <b>Select</b>, or <b>Edit</b> mode, move the current time while editing, allow clips outside the playback range, and enable magnet snapping.
    <b>Limit Scrubbing to Full Timeline</b> is on by default and keeps the playhead within the playback range and any existing clips beyond it, excluding the visual margins. Drag the top of the red playhead to scrub in <b>Edit</b> mode.</li>
  <li><b>Clip Behavior:</b> Refresh on focus, auto-add the current timeline, synchronize Maya bookmarks, auto-reorder clips, confirm deletes, or start new clips at the current frame.</li>
  <li><b>Data actions:</b> Synchronize bookmarks, reorder clips, import/export JSON, reset preferences, or delete the scene data node.</li>
</ul>

<p><b>How to start:</b> Open <b>GT Tools &gt; Animation &gt; Clip Tracker</b>, click the add button or draw a range in <b>Edit</b> mode, give the clip a name, and adjust its start/end frames. Use the timeline to review and edit ranges, then export JSON when the clip list needs to be used by another process.</p>

<br clear="all">

[← All tools](../README.md#tool-documentation)
