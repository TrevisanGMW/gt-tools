"""Tests Animation Clip Tracker timeline helpers."""
import sys
import unittest
from unittest import mock

from gt.tools.anim_clip_tracker import clip_tracker_timeline as clip_timeline


class TestClipTrackerTimeline(unittest.TestCase):
    """Tests timeline helpers and context-menu interactions."""

    @classmethod
    def setUpClass(cls):
        """Creates the shared Qt application used by widget tests."""
        application = clip_timeline.ui_qt.QtWidgets.QApplication.instance()
        if not application:
            cls.application = clip_timeline.ui_qt.QtWidgets.QApplication(sys.argv)
        else:
            cls.application = application

    def test_get_clip_span_supports_inverted_ranges(self):
        """Checks spans are returned from lowest to highest frame."""
        self.assertEqual((10, 20), clip_timeline.get_clip_span({"start": 10, "end": 20}))
        self.assertEqual((10, 20), clip_timeline.get_clip_span({"start": 20, "end": 10}))

    def test_is_inverted_clip_detects_reversed_ranges(self):
        """Checks inverted clips are detected."""
        self.assertEqual(False, clip_timeline.is_inverted_clip({"start": 5, "end": 5}))
        self.assertEqual(True, clip_timeline.is_inverted_clip({"start": 5, "end": 4}))

    def test_get_display_bounds_includes_clips_outside_playback_range(self):
        """Checks clips outside the playback range remain visible."""
        clips = [{"start": -20, "end": 5}, {"start": 200, "end": 150}]
        low_frame, high_frame = clip_timeline.get_display_bounds(clips, 1, 100)
        self.assertEqual(True, low_frame < -20)
        self.assertEqual(True, high_frame > 200)

    def test_get_display_bounds_handles_empty_range(self):
        """Checks a zero-length playback range still produces usable bounds."""
        low_frame, high_frame = clip_timeline.get_display_bounds([], 10, 10)
        self.assertEqual(True, high_frame > low_frame)

    def test_pack_clip_lanes_stacks_overlapping_clips(self):
        """Checks overlapping clips are placed in separate lanes."""
        clips = [
            {"start": 1, "end": 20},
            {"start": 15, "end": 40},
            {"start": 41, "end": 50},
        ]
        expected = {0: 0, 1: 1, 2: 0}
        self.assertEqual(expected, clip_timeline.pack_clip_lanes(clips))

    def test_pack_clip_lanes_uses_inverted_range_span(self):
        """Checks inverted clips are packed using their real frame span."""
        clips = [{"start": 20, "end": 1}, {"start": 10, "end": 30}]
        expected = {0: 0, 1: 1}
        self.assertEqual(expected, clip_timeline.pack_clip_lanes(clips))

    def test_pack_clip_lanes_ignores_clip_list_order(self):
        """Checks clips that do not overlap share a lane even when listed out of order."""
        clips = [{"start": 100, "end": 140}, {"start": 50, "end": 70}]
        expected = {0: 0, 1: 0}
        self.assertEqual(expected, clip_timeline.pack_clip_lanes(clips))

    def test_get_lane_count_defaults_to_one_lane(self):
        """Checks the lane count of an empty timeline."""
        self.assertEqual(1, clip_timeline.get_lane_count({}))
        self.assertEqual(3, clip_timeline.get_lane_count({0: 0, 1: 2}))

    def test_get_clip_display_name_uses_user_name_when_available(self):
        """Checks named clips keep their name."""
        self.assertEqual("Walk", clip_timeline.get_clip_display_name({"start": 1, "end": 24, "name": "Walk"}))

    def test_get_clip_display_name_falls_back_to_frame_range(self):
        """Checks unnamed clips show a padded frame range."""
        self.assertEqual("f0001-f0024", clip_timeline.get_clip_display_name({"start": 1, "end": 24, "name": ""}))
        self.assertEqual("f0060-f0050", clip_timeline.get_clip_display_name({"start": 60, "end": 50, "name": "  "}))

    def test_clamp_frame_keeps_values_inside_range(self):
        """Checks frames are limited to the timeline range."""
        self.assertEqual(10, clip_timeline.clamp_frame(5, 10, 20))
        self.assertEqual(20, clip_timeline.clamp_frame(25, 10, 20))
        self.assertEqual(15, clip_timeline.clamp_frame(15, 10, 20))

    def test_get_clamped_move_delta_preserves_clip_length(self):
        """Checks move offsets stop at the range limits."""
        self.assertEqual(-5, clip_timeline.get_clamped_move_delta(-20, 15, 25, 10, 100))
        self.assertEqual(75, clip_timeline.get_clamped_move_delta(200, 15, 25, 10, 100))
        self.assertEqual(3, clip_timeline.get_clamped_move_delta(3, 15, 25, 10, 100))

    def test_get_clamped_move_delta_supports_inverted_clips(self):
        """Checks inverted clips are limited using their real span."""
        self.assertEqual(-5, clip_timeline.get_clamped_move_delta(-20, 25, 15, 10, 100))

    def test_get_clamped_move_delta_blocks_clips_longer_than_range(self):
        """Checks clips longer than the allowed range do not move."""
        self.assertEqual(0, clip_timeline.get_clamped_move_delta(10, 1, 200, 10, 100))

    def test_get_clip_color_is_stable_and_cycles(self):
        """Checks clip colors are deterministic."""
        color_count = len(clip_timeline.CLIP_COLORS)
        self.assertEqual(clip_timeline.get_clip_color(0), clip_timeline.get_clip_color(color_count))
        self.assertEqual(clip_timeline.CLIP_COLORS[1], clip_timeline.get_clip_color(1))

    def make_zoomable_timeline(self, range_start=1, range_end=100):
        """Builds a resized timeline widget for view-window tests.

        Args:
            range_start (int): Playback range start.
            range_end (int): Playback range end.

        Returns:
            ClipTimelineWidget: Timeline sized for coordinate math.
        """
        timeline = clip_timeline.ClipTimelineWidget()
        timeline.resize(400, 100)
        timeline.set_frame_state(range_start, range_end, range_start)
        return timeline

    def test_set_view_range_zooms_without_changing_playback_range(self):
        """Checks zooming never alters the playback range or clip data."""
        timeline = self.make_zoomable_timeline()
        timeline.set_clips([{"start": 10, "end": 20}])

        timeline.set_view_range(20, 40)

        self.assertEqual(True, timeline.is_zoomed())
        self.assertEqual(1, timeline.range_start)
        self.assertEqual(100, timeline.range_end)
        self.assertEqual(10, timeline.clips[0]["start"])
        self.assertEqual(20, timeline.clips[0]["end"])

    def test_scrubbing_uses_content_bounds_while_zoomed_in(self):
        """Checks scrubbing reaches existing clips outside playback and skips the margins."""
        timeline = self.make_zoomable_timeline()
        timeline.set_clips([{"start": -20, "end": 200}])
        timeline.set_view_range(20, 40)
        low_frame, high_frame = timeline.get_full_display_range()
        emitted_frames = []
        timeline.frame_changed.connect(emitted_frames.append)

        for frame in (low_frame - 50, 200, high_frame + 50):
            timeline.set_current_frame_from_interaction(frame)

        self.assertEqual([-20, 200, 200], emitted_frames)
        self.assertEqual(200, timeline.current_frame)

    def test_scrubbing_stays_on_the_only_frame_of_a_single_frame_range(self):
        """Checks a one-frame playback range cannot be extended by display padding."""
        timeline = self.make_zoomable_timeline(range_start=10, range_end=10)

        for frame in timeline.get_full_display_range():
            timeline.set_current_frame_from_interaction(frame)
            self.assertEqual(10, timeline.current_frame)

    def test_unrestricted_scrubbing_and_maya_frame_updates_can_leave_the_full_view(self):
        """Checks the limit only applies to time changes initiated in the widget."""
        timeline = self.make_zoomable_timeline()
        offscreen_frame = timeline.get_full_display_range()[1] + 50
        emitted_frames = []
        timeline.frame_changed.connect(emitted_frames.append)

        timeline.set_frame_state(1, 100, offscreen_frame)
        self.assertEqual(offscreen_frame, timeline.current_frame)
        self.assertEqual([], emitted_frames)

        timeline.set_limit_scrubbing(False)
        timeline.set_current_frame_from_interaction(offscreen_frame + 10)
        self.assertEqual([offscreen_frame + 10], emitted_frames)

    def test_dragging_playhead_in_edit_mode_scrubs_without_creating_a_clip(self):
        """Checks a playhead drag stops at 1 and 120 even though the view shows -1 to 122."""
        timeline = self.make_zoomable_timeline(range_end=120)
        timeline.set_mode(clip_timeline.MODE_EDIT)
        timeline.set_sync_time_on_edit(False)
        self.assertEqual((-1, 122), timeline.get_full_display_range())
        emitted_frames = []
        timeline.frame_changed.connect(emitted_frames.append)
        clip_created = mock.Mock()
        timeline.clip_created.connect(clip_created)
        event = mock.Mock()
        event.button.return_value = clip_timeline.ui_qt.QtLib.MouseButton.LeftButton
        press_position = clip_timeline.ui_qt.QtCore.QPoint(timeline.frame_to_x(timeline.current_frame), 4)
        left_position = clip_timeline.ui_qt.QtCore.QPoint(timeline.frame_to_x(-1), 4)
        right_position = clip_timeline.ui_qt.QtCore.QPoint(timeline.frame_to_x(122), 4)

        with mock.patch.object(
            clip_timeline,
            "get_event_position",
            side_effect=[press_position, left_position, right_position, right_position],
        ):
            timeline.mousePressEvent(event)
            timeline.mouseMoveEvent(event)
            timeline.mouseMoveEvent(event)
            timeline.mouseReleaseEvent(event)

        self.assertEqual([1, 1, 120], emitted_frames)
        clip_created.assert_not_called()

    def test_set_view_range_clamps_to_display_bounds(self):
        """Checks the view window cannot leave the displayable frame range."""
        timeline = self.make_zoomable_timeline()
        low_frame, high_frame = timeline.get_full_display_range()

        timeline.set_view_range(low_frame - 500, low_frame - 480)

        view_low, view_high = timeline.get_display_range()
        self.assertEqual(float(low_frame), view_low)
        self.assertEqual(True, view_high <= high_frame)

    def test_set_view_range_full_span_resets_the_zoom(self):
        """Checks zooming all the way out returns to the dynamic bounds."""
        timeline = self.make_zoomable_timeline()
        timeline.set_view_range(20, 40)

        low_frame, high_frame = timeline.get_full_display_range()
        timeline.set_view_range(low_frame, high_frame)

        self.assertEqual(False, timeline.is_zoomed())
        self.assertEqual(None, timeline.view_start)
        self.assertEqual(None, timeline.view_end)

    def test_zoom_view_keeps_the_anchor_frame_stationary(self):
        """Checks the frame under the cursor stays put while zooming."""
        timeline = self.make_zoomable_timeline()
        anchor_x = clip_timeline.SIDE_MARGIN + 96
        usable_width = timeline.width() - (clip_timeline.SIDE_MARGIN * 2)
        anchor_ratio = 96.0 / usable_width
        view_low, view_high = timeline.get_display_range()
        anchor_frame = view_low + (view_high - view_low) * anchor_ratio

        timeline.zoom_view(2.0, anchor_x)

        view_low, view_high = timeline.get_display_range()
        zoomed_anchor = view_low + (view_high - view_low) * anchor_ratio
        self.assertAlmostEqual(anchor_frame, zoomed_anchor, places=6)

    def test_pan_view_preserves_span_at_display_edges(self):
        """Checks panning clamps to the end without shrinking the window."""
        timeline = self.make_zoomable_timeline()
        timeline.set_view_range(40, 60)
        low_frame, high_frame = timeline.get_full_display_range()

        timeline.pan_view(10000)

        view_low, view_high = timeline.get_display_range()
        self.assertEqual(float(high_frame), view_high)
        self.assertEqual(20.0, view_high - view_low)

    def test_zoom_to_clip_frames_the_clip_with_a_margin(self):
        """Checks the clip zoom action shows the whole clip plus a margin."""
        timeline = self.make_zoomable_timeline()
        timeline.set_clips([{"start": 30, "end": 50}])

        timeline.zoom_to_clip(0)

        view_low, view_high = timeline.get_display_range()
        self.assertEqual(True, timeline.is_zoomed())
        self.assertEqual(True, view_low < 30)
        self.assertEqual(True, view_high > 50)

    def test_context_menu_set_current_frame_as_start(self):
        """Checks the start action preserves the clip end frame."""
        expected = [(0, 15, 20)]
        actual = self.get_context_menu_modified_range("Set Current Frame as Start", 15)
        self.assertEqual(expected, actual)

    def test_context_menu_set_current_frame_as_end(self):
        """Checks the end action preserves the clip start frame."""
        expected = [(0, 10, 15)]
        actual = self.get_context_menu_modified_range("Set Current Frame as End", 15)
        self.assertEqual(expected, actual)

    def get_context_menu_modified_range(self, action_label, current_frame):
        """Runs a context-menu action and captures its edited frame range.

        Args:
            action_label (str): Label of the action to trigger.
            current_frame (int): Current timeline frame.

        Returns:
            list: Ranges emitted by the timeline widget.
        """
        timeline_widget = clip_timeline.ClipTimelineWidget()
        timeline_widget.set_clips([{"start": 10, "end": 20}])
        timeline_widget.set_frame_state(1, 100, current_frame)
        emitted_ranges = []
        timeline_widget.clip_modified.connect(
            lambda index, start, end: emitted_ranges.append((index, start, end))
        )
        with mock.patch.object(
            clip_timeline,
            "execute_menu",
            side_effect=lambda menu, position: next(
                action for action in menu.actions() if action.text() == action_label
            ),
        ):
            timeline_widget.show_context_menu(mock.MagicMock(), 0)
        timeline_widget.close()
        return emitted_ranges


if __name__ == "__main__":
    unittest.main()
