"""
Batch Processor Cascadeur Task Attribute Widget
"""

from gt.tools.batch_processor.widgets.attr_widget_external_mobu import AttrWidgetMotionBuilderScriptTask
from gt.tools.batch_processor.widgets import attr_widget_base
from gt.tools.batch_processor.tasks import task_external_cascadeur
import gt.ui.resource_library as ui_res_lib
import gt.utils.cascadeur as utils_cascadeur
import gt.ui.qt_import as ui_qt
from functools import partial


class AttrWidgetCascadeurScriptTask(AttrWidgetMotionBuilderScriptTask):
    """Attribute widget for Cascadeur script tasks."""

    def add_motionbuilder_controls(self):
        """Adds Cascadeur executable controls."""
        self.add_widget_separator_line(
            label_text="Cascadeur",
            tooltip="Cascadeur executable used to run this task outside Maya.",
        )
        tooltip = (
            "Path to cascadeur.exe.\n"
            "Leave empty to use the first install found in common folders.\n"
            "Example: C:/Program Files/Cascadeur/cascadeur.exe"
        )
        layout = self.add_labeled_layout("Executable", label_width=100, tooltip=tooltip)
        field = self.create_text_field(
            text=self.task.settings.get("cascadeur_executable"),
            placeholder="Auto: C:/Program Files/Cascadeur/cascadeur.exe",
            tooltip=tooltip,
        )
        info_button = ui_qt.QtWidgets.QPushButton()
        info_button.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_env_var))
        info_button.setToolTip("Get more information about the resolved executable path.")
        open_button = ui_qt.QtWidgets.QPushButton()
        open_button.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_open_external))
        open_button.setToolTip("Open the resolved Cascadeur executable directory.")
        browse_button = ui_qt.QtWidgets.QPushButton()
        browse_button.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_open))
        browse_button.setToolTip("Browse for cascadeur.exe.")
        find_button = ui_qt.QtWidgets.QPushButton("Find")
        find_button.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_reset))
        find_button.setToolTip("Try to locate Cascadeur in common install folders.")
        for widget in (field, info_button, open_button, browse_button, find_button):
            layout.addWidget(widget)
        field.textChanged.connect(
            partial(
                self.set_path_field_value,
                field=field,
                setter=partial(self.set_task_setting, key="cascadeur_executable"),
            )
        )
        info_button.clicked.connect(partial(self.open_env_var_feedback_dialog, field=field))
        open_button.clicked.connect(partial(self.open_resolved_path_directory, field=field))
        browse_button.clicked.connect(
            partial(
                self.open_path_dialog,
                field=field,
                dir_only=False,
                file_filter="Cascadeur Executable (cascadeur.exe);;Executables (*.exe);;All Files (*);;",
            )
        )
        find_button.clicked.connect(partial(self.find_cascadeur_executable, field=field))
        self.motionbuilder_path_widgets = {
            "field": field,
            "info_button": info_button,
            "open_button": open_button,
            "browse_button": browse_button,
            "find_button": find_button,
        }

    def add_motionbuilder_execution_controls(self):
        """Adds Cascadeur scene and process controls."""
        self.add_combo_box(
            "Open Input",
            self.task.settings.get("open_input_mode", utils_cascadeur.OPEN_INPUT_AUTO),
            list(utils_cascadeur.OPEN_INPUT_MODES),
            partial(self.set_task_setting, key="open_input_mode"),
            tooltip=(
                "Auto: load .casc inputs as the scene and import .fbx inputs before the script runs.\n"
                "None: start from an empty scene. The script can use input_path itself."
            ),
        )
        self.add_combo_box(
            "Run Mode",
            self.task.settings.get("run_mode", utils_cascadeur.RUN_MODE_QUICK),
            list(utils_cascadeur.RUN_MODES),
            partial(self.set_task_setting, key="run_mode"),
            tooltip=(
                "Quick: Cascadeur quits as soon as the script returns (fastest).\n"
                "Session: Cascadeur stays open until the script's deferred steps finish.\n"
                "Use Session for scripts that call defer(), such as applying AutoPhysics."
            ),
        )
        scene_layout = self.add_labeled_layout(
            "Scene",
            label_width=100,
            tooltip="What happens to the scene after the script runs.",
        )
        self.add_checkbox(
            "Save Output",
            self.task.settings.get("save_output_scene", True),
            partial(self.set_task_setting, key="save_output_scene"),
            layout=scene_layout,
            tooltip=(
                "Save the scene to the output path when the script did not write it.\n"
                ".casc saves the scene. .fbx exports it (needs a license with export)."
            ),
        )
        self.add_checkbox(
            "Require Output",
            self.task.settings.get("require_output_file", True),
            partial(self.set_task_setting, key="require_output_file"),
            layout=scene_layout,
            tooltip="Fail the item when no output file exists after Cascadeur quits.",
        )
        self.add_checkbox(
            "Copy Input",
            self.task.settings.get("copy_input_if_output_missing", False),
            partial(self.set_task_setting, key="copy_input_if_output_missing"),
            layout=scene_layout,
            tooltip="Copy the input file to the output path if no output was written.",
        )
        scene_layout.addStretch()

        process_layout = self.add_labeled_layout(
            "Process",
            label_width=100,
            tooltip="Each item runs in its own temporary Cascadeur process that quits when done.",
        )
        self.add_checkbox(
            "Minimized",
            self.task.settings.get("start_minimized", True),
            partial(self.set_task_setting, key="start_minimized"),
            layout=process_layout,
            tooltip="Open Cascadeur minimized without taking focus.",
        )
        self.add_checkbox(
            "Pass Context",
            self.task.settings.get("pass_standard_arguments", True),
            partial(self.set_task_setting, key="pass_standard_arguments"),
            layout=process_layout,
            tooltip="Expose the batch context JSON to the script as the 'context' dictionary.",
        )
        self.add_checkbox(
            "Pass Env",
            self.task.settings.get("pass_environment_arguments", True),
            partial(self.set_task_setting, key="pass_environment_arguments"),
            layout=process_layout,
            tooltip="Expose project environment variables as the 'environment_variables' dictionary.",
        )
        timeout_label = ui_qt.QtWidgets.QLabel("Timeout:")
        attr_widget_base.configure_label_for_scaled_displays(timeout_label)
        timeout_tooltip = "Seconds before a stuck Cascadeur process is stopped.\nZero means no timeout."
        timeout_label.setToolTip(timeout_tooltip)
        process_layout.addWidget(timeout_label)
        timeout_spinbox = ui_qt.QtWidgets.QSpinBox()
        timeout_spinbox.setRange(0, 999999)
        timeout_spinbox.setValue(int(self.task.settings.get("timeout_seconds") or 0))
        timeout_spinbox.setMinimumHeight(35)
        timeout_spinbox.setToolTip(timeout_tooltip)
        timeout_spinbox.valueChanged.connect(partial(self.set_task_setting, key="timeout_seconds"))
        process_layout.addWidget(timeout_spinbox)
        process_layout.addStretch()

    def find_cascadeur_executable(self, field):
        """Finds Cascadeur and writes it to the executable field.

        Args:
            field (QLineEdit): Executable field to update.
        """
        found_path = task_external_cascadeur.find_cascadeur_executable()
        if not found_path:
            self.emit_status_message("Unable to find Cascadeur in common install folders.", status="warning")
            return
        field.setText(found_path)
        self.emit_status_message(f"Found Cascadeur executable: {found_path}")

    def on_button_run_code_clicked(self):
        """Prevents accidentally running Cascadeur code in Maya."""
        self.emit_status_message(
            "Cascadeur code is executed by running this task through the batch processor.",
            status="warning",
        )

    def on_insert_selection_clicked(self):
        """Prevents inserting Maya selection data into a Cascadeur task."""
        self.emit_status_message(
            "Maya selection insertion is not available for Cascadeur tasks.",
            status="warning",
        )

    def refresh_script_list(self, update_status=True):
        """Refreshes detected Cascadeur Python scripts.

        Args:
            update_status (bool, optional): Whether to emit a bottom status message.
        """
        super().refresh_script_list(update_status=update_status)
        if self.script_count_label:
            self.script_count_label.setToolTip("Detected Cascadeur Python scripts.")
