"""Qt tests for the Animation Evaluator view, dialogs, and tooltip formatting (no Maya scene needed)."""

import unittest


def get_application():
    """Gets or creates the Qt application.

    Returns:
        QApplication: Application.
    """
    import gt.ui.qt_import as ui_qt

    return ui_qt.QtWidgets.QApplication.instance() or ui_qt.QtWidgets.QApplication([])


class TestTooltipFormat(unittest.TestCase):
    def test_sentences_go_on_their_own_lines(self):
        from gt.tools.anim_evaluator.anim_evaluator_widgets import format_tooltip

        self.assertEqual("First sentence.\nSecond one (here).\nThird.",
                         format_tooltip("First sentence. Second one (here). Third."))

    def test_numbers_abbreviations_and_indentation_are_kept(self):
        from gt.tools.anim_evaluator.anim_evaluator_widgets import format_tooltip

        text = "Use 0.5 for half, e.g. 10-24.\n    Indented line."
        self.assertEqual(text, format_tooltip(text))

    def test_long_lines_wrap(self):
        from gt.tools.anim_evaluator.anim_evaluator_widgets import format_tooltip

        lines = format_tooltip("word " * 40).split("\n")
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(len(line) <= 90 for line in lines))


class TestAnimEvaluatorDialogs(unittest.TestCase):
    def setUp(self):
        self.application = get_application()

    def test_summary_window_copies(self):
        from gt.tools.anim_evaluator.anim_evaluator_dialogs import SummaryWindow
        import gt.ui.qt_import as ui_qt

        window = SummaryWindow()
        window.set_text("Score 80")
        window.copy_to_clipboard()
        self.assertEqual("Score 80", ui_qt.QtWidgets.QApplication.clipboard().text())
        window.deleteLater()

    def test_repair_dialog_reads_choices(self):
        from gt.tools.anim_evaluator.anim_evaluator_dialogs import RepairOptionsDialog
        from gt.core.motion_eval.repairs import planner

        entry = {"key": "forearm_twist", "label": "Forearm Twist", "status": "failed", "spans": [[5, 9]],
                 "offenders": [{"name": "left forearm", "frames": 5}]}
        report = {"roles": {"left_forearm": "|a", "left_hand": "|b"}}
        options = planner.get_repair_options(entry, report)
        dialog = RepairOptionsDialog(entry, options, report=report)
        # Exercise the bridge preset explicitly, independent of the suggested ladder order.
        bridge = next(index for index, option in enumerate(options)
                      if option["fix"] == "span_bridge" and option["preset"] == "partial")
        dialog.option_combo.setCurrentIndex(bridge)
        result = dialog.get_result()
        self.assertEqual("span_bridge", result["fix"])
        self.assertEqual("partial", result["preset"])
        self.assertEqual(0.5, result["params"]["strength"])
        self.assertEqual(["left_forearm", "left_hand"], result["nodes"])
        dialog.preset_combo.setCurrentIndex(dialog.preset_combo.findData("default"))
        self.assertEqual(1.0, dialog.get_result()["params"]["strength"])
        dialog.deleteLater()


class TestPresetEditorLayout(unittest.TestCase):
    def setUp(self):
        self.application = get_application()

    def test_check_list_grip_fits_rows(self):
        from gt.tools.anim_evaluator.anim_evaluator_widgets import PresetEditorWidget

        editor = PresetEditorWidget()
        start_height = editor.check_table.height()
        editor.table_grip.mouseDoubleClickEvent(None)
        self.assertGreaterEqual(editor.check_table.height(), start_height)
        self.assertEqual(editor.get_check_table_height(), editor.check_table.height())
        editor.select_check("jitter")
        self.assertEqual("Detection Settings - Jitter", editor.advanced_title.text())
        editor.deleteLater()


class TestAnimEvaluatorView(unittest.TestCase):
    def setUp(self):
        self.application = get_application()

    def test_result_menu(self):
        from gt.tools.anim_evaluator.anim_evaluator_view import AnimEvaluatorView

        view = AnimEvaluatorView()
        report = {"score": 50, "status": "failed", "checks": [
            {"key": "foot_slide", "label": "Foot Slide", "status": "failed", "score": 50, "spans": [[1, 9]],
             "offenders": [], "flagged_frames": 9, "events": 1}]}
        view.set_report(report)
        view.show()
        item = view.results_tree.topLevelItem(0)
        position = view.results_tree.visualItemRect(item).center()
        self.assertEqual("foot_slide", view.get_result_check_key(position))
        menu, actions = view.build_result_menu("", "Nothing to repair.", [])
        self.assertFalse(actions["repair"].isEnabled())
        self.assertFalse(actions["repair_all"].isEnabled())
        menu, actions = view.build_result_menu("Foot Lock", "", ["Contact Flicker: Contact Settle"])
        self.assertTrue(actions["repair_options"].isEnabled())
        self.assertEqual("Repair All: Contact Flicker...", actions["repair_all"].text())
        menu, actions = view.build_result_menu("Foot Lock", "", ["A: x", "B: y", "C: z"])
        self.assertIn("3 failed/warning checks", actions["repair_all"].text())
        self.assertIn("B: y", actions["repair_all"].toolTip())
        self.assertIn("\n", view.buttons["repair_all"].toolTip())
        view.close()
        view.deleteLater()


if __name__ == "__main__":
    unittest.main()
