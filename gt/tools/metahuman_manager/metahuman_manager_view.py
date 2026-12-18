"""
MetaHuman Manager View

Widgets only. Five tabs follow the workflow:
    Setup        Get, install and load Epic's MetaHuman for Maya package.
    Character    Turn a DCC Export into a character package (face and body rigs).
    Custom Face Mesh  Optional: fit the face to your own head mesh (landmarks).
    Body Rig     Export an auto rigger biped project aligned to the MetaHuman.
    Report       What the package keeps, changes and loses.
"""

from gt.core.metahuman import capability_report
from gt.tools.metahuman_manager import metahuman_manager_constants as constants
from gt.tools.metahuman_manager import metahuman_manager_paths
import gt.ui.resource_library as ui_res_lib
import gt.ui.rich_tooltip as ui_rich_tooltip
import gt.ui.qt_utils as ui_qt_utils
import gt.ui.qt_import as ui_qt
import logging

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

STATUS_COLORS = {
    "ok": (124, 174, 122),
    "warning": (214, 182, 86),
    "error": (214, 106, 106),
    "info": (150, 150, 150),
    "kept": (124, 174, 122),
    "changed": (214, 182, 86),
    "lost": (214, 106, 106),
    capability_report.STATUS_NOT_EXPORTED: (165, 165, 165),
    "key_landmark": (255, 204, 51),  # Same yellow as the starred landmark names in the outliner.
}
LANDMARK_STATE_COLORS = {0: (150, 150, 150), 1: (214, 182, 86), 2: (124, 174, 122)}
HELP_STYLE = "color: rgb(165, 165, 165); padding: 2px;"
CACHE_IN_USE_STYLE = "color: rgb(150, 215, 150); padding: 2px;"
KEY_ROLE = ui_qt.QtLib.ItemDataRole.UserRole
WINDOW_MINIMUM_WIDTH = 540
BUTTON_HEIGHT = 28
PRIMARY_BUTTON_HEIGHT = 34
LABEL_WIDTH = 104
BUTTON_PADDING = "3px 10px"  # Small vertical padding: tall padding crops the text on scaled displays.


def get_button_stylesheet(highlighted=False):
    """Builds the push button stylesheet used by the tool.

    Args:
        highlighted (bool, optional): Bright style for the recommended action.

    Returns:
        str: Stylesheet.
    """
    if not highlighted:
        return f"QPushButton {{ padding: {BUTTON_PADDING}; }}"
    variables = dict(ui_res_lib.StylesheetVariables.btn_push_bright)
    variables["@button_padding;"] = BUTTON_PADDING
    return ui_res_lib.get_stylesheet_content(stylesheet_name="btn_push_base", stylesheet_variables=variables)


class MetaHumanManagerView(metaclass=ui_qt_utils.MayaWindowMeta):
    """Main window of the MetaHuman Manager tool."""

    def __init__(self, parent=None, controller=None, version=None):
        """Initializes the view.

        Args:
            parent (QWidget, optional): Parent widget.
            controller (MetaHumanManagerController, optional): Kept here so it is not garbage collected.
            version (str, optional): Tool version shown in the title.
        """
        super().__init__(parent=parent)
        self.controller = controller
        self.close_func = None
        self.guide_image_lookup = None
        self.setWindowTitle(f"{constants.TOOL_NAME} - ({version})" if version else constants.TOOL_NAME)
        self.setWindowIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.tool_metahuman_manager))
        self.setMinimumWidth(WINDOW_MINIMUM_WIDTH)
        self.build_widgets()
        stylesheet = ui_res_lib.Stylesheet.scroll_bar_base + ui_res_lib.Stylesheet.maya_dialog_base
        self.setStyleSheet(
            stylesheet + get_button_stylesheet() + ui_res_lib.Stylesheet.menu_base
            + ui_res_lib.Stylesheet.tab_widget_base + ui_res_lib.Stylesheet.tree_widget_base
            + ui_res_lib.Stylesheet.table_widget_base
            + "QGroupBox, QCheckBox, QListWidget {color: #eeeeee;}"
            + "QPlainTextEdit {background: #363636; color: #eeeeee;}"
        )
        for button in (self.build_btn, self.apply_fit_btn, self.export_project_btn):
            self.set_highlighted(button, True)
        self.lock_button_widths()
        self.resize(640, 760)
        ui_qt_utils.center_window(self)

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def set_tip(widget, text, title=""):
        """Gives a widget a wrapped, rounded tooltip.

        Args:
            widget (QWidget): Widget.
            text (str): Tooltip text.
            title (str, optional): Bold title.
        """
        ui_rich_tooltip.set_rich_tooltip(widget, text, title=title)

    @staticmethod
    def create_help_label(text):
        """Creates a wrapped grey explanation label.

        Args:
            text (str): Help text.

        Returns:
            QLabel: Label.
        """
        label = ui_qt.QtWidgets.QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(HELP_STYLE)
        return label

    def create_button(self, text, tooltip, primary=False):
        """Creates a push button with a tooltip and a consistent height.

        Args:
            text (str): Button text.
            tooltip (str): Tooltip.
            primary (bool, optional): Taller button for the main action of a tab.

        Returns:
            QPushButton: Button.
        """
        button = ui_qt.QtWidgets.QPushButton(text)
        button.setMinimumHeight(PRIMARY_BUTTON_HEIGHT if primary else BUTTON_HEIGHT)
        self.set_tip(button, tooltip, title=text)
        return button

    def lock_button_widths(self):
        """Keeps buttons, checkboxes and single-line labels at least as wide as their (styled) text.

        The window grows instead of cropping text on scaled displays.
        """
        widget_types = (ui_qt.QtWidgets.QPushButton, ui_qt.QtWidgets.QCheckBox, ui_qt.QtWidgets.QLabel)
        for widget_type in widget_types:
            for widget in self.findChildren(widget_type):
                if isinstance(widget, ui_qt.QtWidgets.QLabel) and (widget.wordWrap() or not widget.text()):
                    continue
                widget.ensurePolished()
                widget.setMinimumWidth(max(widget.minimumWidth(), widget.sizeHint().width()))

    @staticmethod
    def set_highlighted(button, highlighted):
        """Shows a button with the bright "recommended action" style, or the regular style.

        Args:
            button (QPushButton): Button.
            highlighted (bool): Use the bright style.
        """
        button.setStyleSheet(get_button_stylesheet(highlighted=highlighted))

    def create_checkbox(self, text, tooltip):
        """Creates a checkbox with a tooltip.

        Args:
            text (str): Checkbox text.
            tooltip (str): Tooltip.

        Returns:
            QCheckBox: Checkbox.
        """
        checkbox = ui_qt.QtWidgets.QCheckBox(text)
        self.set_tip(checkbox, tooltip, title=text)
        return checkbox

    def create_path_row(self, label_text, placeholder, tooltip, browse_buttons=(("...", "Browse for a folder."),)):
        """Creates a label, path field and browse buttons row.

        Args:
            label_text (str): Label.
            placeholder (str): Field placeholder.
            tooltip (str): Tooltip for the label and field.
            browse_buttons (tuple, optional): (text, tooltip) per browse button.

        Returns:
            tuple: (QHBoxLayout, QLineEdit, list) Row, field and browse buttons.
        """
        row_layout = ui_qt.QtWidgets.QHBoxLayout()
        label = ui_qt.QtWidgets.QLabel(label_text)
        label.setMinimumWidth(LABEL_WIDTH)
        field = ui_qt.QtWidgets.QLineEdit()
        field.setPlaceholderText(placeholder)
        field.setMinimumHeight(BUTTON_HEIGHT)
        self.set_tip(label, tooltip, title=label_text.rstrip(":"))
        self.set_tip(field, tooltip, title=label_text.rstrip(":"))
        row_layout.addWidget(label)
        row_layout.addWidget(field, 1)
        buttons = []
        for button_text, button_tooltip in browse_buttons[:-1]:
            button = self.create_button(button_text, button_tooltip)
            button.setMinimumWidth(32)
            row_layout.addWidget(button)
            buttons.append(button)
        buttons.append(metahuman_manager_paths.add_buttons(row_layout, field))
        return row_layout, field, buttons

    @staticmethod
    def color_item(item, column, status):
        """Colors a tree item column by status.

        Args:
            item (QTreeWidgetItem): Item.
            column (int): Column index.
            status (str or int): Key in STATUS_COLORS or LANDMARK_STATE_COLORS.
        """
        colors = LANDMARK_STATE_COLORS if isinstance(status, int) else STATUS_COLORS
        red, green, blue = colors.get(status, (200, 200, 200))
        item.setForeground(column, ui_qt.QtGui.QBrush(ui_qt.QtGui.QColor(red, green, blue)))

    @staticmethod
    def add_row(layout, widgets, stretch=False):
        """Adds widgets to a new horizontal row.

        Args:
            layout (QBoxLayout): Parent layout.
            widgets (list): Widgets or layouts.
            stretch (bool, optional): Add a stretch at the end.

        Returns:
            QHBoxLayout: Row layout.
        """
        row_layout = ui_qt.QtWidgets.QHBoxLayout()
        for widget in widgets:
            if isinstance(widget, ui_qt.QtWidgets.QLayout):
                row_layout.addLayout(widget)
            else:
                row_layout.addWidget(widget)
        if stretch:
            row_layout.addStretch(1)
        layout.addLayout(row_layout)
        return row_layout

    # ------------------------------------------------------------------ build
    def build_widgets(self):
        """Builds every widget and layout."""
        main_layout = ui_qt.QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(6)
        self.menu_bar = ui_qt.QtWidgets.QMenuBar(self)
        self.menu_bar.setNativeMenuBar(False)
        self.settings_menu = self.menu_bar.addMenu("Settings")
        self.preferences_action = self.settings_menu.addAction("Preferences...")
        self.variables_action = self.settings_menu.addAction("Get Environment Variables...")
        self.variables_action.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_env_var))
        self.settings_menu.addSeparator()
        self.reset_action = self.settings_menu.addAction("Reset to Defaults...")
        self.help_menu = self.menu_bar.addMenu("Help")
        self.docs_action = self.help_menu.addAction("MetaHuman Manager Documentation")
        self.preferences_action.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.picker_preferences))
        self.reset_action.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_reset))
        self.docs_action.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_documentation))
        main_layout.setMenuBar(self.menu_bar)
        self.tabs = ui_qt.QtWidgets.QTabWidget()
        self.tabs.addTab(self.build_setup_tab(), "Setup")
        self.tabs.addTab(self.build_character_tab(), "Character")
        self.tabs.addTab(self.build_fit_tab(), "Custom Face Mesh")
        self.tabs.addTab(self.build_body_tab(), "Body Rig")
        self.tabs.addTab(self.build_report_tab(), "Report")
        tab_tips = {
            constants.TAB_SETUP: "Get, install and load Epic's MetaHuman for Maya package.",
            constants.TAB_CHARACTER: "Turn a MetaHuman Creator DCC Export into a character package (face and body).",
            constants.TAB_FIT: "Optional: fit the MetaHuman face to your own head mesh (any topology).",
            constants.TAB_BODY: "Export an auto rigger biped project aligned to the MetaHuman skeleton.",
            constants.TAB_REPORT: "What the character package keeps, changes and loses.",
        }
        for tab_index, tip in tab_tips.items():
            self.tabs.setTabToolTip(tab_index, tip)
        main_layout.addWidget(self.tabs, 1)
        progress_layout = ui_qt.QtWidgets.QHBoxLayout()
        self.progress_bar = ui_qt.QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, constants.ASSEMBLY_STEP_COUNT)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("Idle")
        self.progress_bar.setMinimumHeight(BUTTON_HEIGHT)
        self.set_tip(self.progress_bar, "Progress of background work: package copies and rig assembly (a separate "
                                        "mayapy process). Maya stays usable while it runs.", title="Progress")
        self.cancel_btn = self.create_button("Cancel", "Stops the background work. Partial results are discarded; "
                                                       "run the step again afterwards.")
        self.cancel_btn.setEnabled(False)
        progress_layout.addWidget(self.progress_bar, 1)
        progress_layout.addWidget(self.cancel_btn)
        main_layout.addLayout(progress_layout)
        self.status_line = ui_qt.QtWidgets.QLineEdit()
        self.status_line.setReadOnly(True)
        self.status_line.setPlaceholderText("Status")
        main_layout.addWidget(self.status_line)

    def build_setup_tab(self):
        """Builds the dependency setup tab.

        Returns:
            QWidget: Tab widget.
        """
        tab = ui_qt.QtWidgets.QWidget()
        layout = ui_qt.QtWidgets.QVBoxLayout(tab)
        layout.addWidget(self.create_help_label(constants.SETUP_HELP))
        self.open_fab_btn = self.create_button(
            "Open Fab Page", "Opens the MetaHuman for Maya page on Fab in your browser.\nSign in with your Epic "
                             "account, add it to your library and download the zip.")
        self.open_docs_btn = self.create_button("Documentation", "Opens Epic's MetaHuman for Maya documentation.")
        self.open_fab_btn.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_open_external))
        self.open_docs_btn.setIcon(ui_qt.QtGui.QIcon(ui_res_lib.Icon.ui_documentation))
        self.add_row(layout, [self.open_fab_btn, self.open_docs_btn])
        package_row, self.package_root_field, package_buttons = self.create_path_row(
            "Package:",
            "Downloaded zip or extracted folder (leave empty to use the local cache)",
            "Where to get the MetaHuman for Maya package from.\n"
            "Zip...: picks the downloaded zip and extracts it into the local cache right away.\n"
            "Folder icon: uses an extracted folder (a sub-folder or a parent folder also works). "
            "'Copy Package To Local Cache' then copies it.\n"
            "Empty: the copy in the local cache is used. The field is cleared after a copy, so the download can be "
            "deleted.\nTo update, pick the newer zip here: it is added to the local cache and the newest version "
            "is used.",
            browse_buttons=(("Zip...", "Picks the downloaded zip and extracts it into the local cache."),
                            ("Folder...", "Picks an extracted MetaHuman for Maya folder.")),
        )
        self.source_zip_btn, self.package_root_browse_btn = package_buttons
        layout.addLayout(package_row)
        self.install_btn = self.create_button(
            "Copy Package To Local Cache",
            "Copies the package from the 'Package' field into the local cache (gt-tools' external folder):\n"
            "<maya preferences>/gt-tools/external/MetaHumanForMaya_<version>\n\n"
            "Why: one stable place for every Maya version, the download can be deleted afterwards, and no "
            "'untrusted location' warning when 'Trust Local Cache' is on. gt-tools updates keep this folder.\n"
            "About 1.5 GB. Runs in the background. An existing copy of the same version is reused.\n"
            "Disabled when the 'Package' field is empty or already points at the local cache.",
        )
        self.trust_chk = self.create_checkbox(
            "Trust Local Cache",
            "Adds the local cache folder to Maya's trusted locations (Preferences > Security > Trusted Locations), "
            "so its plug-ins load without the 'untrusted location' warning.\n"
            "Applied when a package is copied or extracted. Only that folder is added; remove it there at any time.",
        )
        self.add_row(layout, [self.install_btn, self.trust_chk], stretch=True)
        self.cache_label = ui_qt.QtWidgets.QLabel()
        self.cache_label.setTextFormat(ui_qt.QtCore.Qt.TextFormat.PlainText)
        self.cache_label.setWordWrap(True)
        self.cache_label.setTextInteractionFlags(ui_qt.QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.set_tip(self.cache_label, "What the local cache (gt-tools' external folder) holds and which package "
                                       "this session uses.", title="Local Cache")
        layout.addWidget(self.cache_label)
        self.open_external_btn = self.create_button(
            "Open Local Cache", "Opens the local cache folder that holds the copied packages (created if missing).")
        self.remove_cache_btn = self.create_button(
            "Remove From Local Cache",
            "Deletes the MetaHuman for Maya copy from the local cache (asks first). Use it to reinstall or to free "
            "about 1.5 GB.\nFiles this Maya session still has open are deleted the next time the MetaHuman Manager "
            "opens.\nThe downloaded zip or folder is never touched. RigLogic auto load is turned off when it pointed "
            "at the removed copy.",
        )
        self.add_row(layout, [self.open_external_btn, self.remove_cache_btn], stretch=True)
        self.check_btn = self.create_button(
            "Check", "Validates the package for this Maya and Python version, loads it into this session and loads "
                     "the RigLogic plug-in. Nothing is copied or installed.")
        self.autoload_chk = self.create_checkbox(
            "Load RigLogic On Startup",
            "Sets the RigLogic plug-in (embeddedRL4) to auto load in Maya's Plug-in Manager.\n"
            "That is all an animator needs to open MetaHuman rigs. Everything else (DNA libraries, Epic's "
            "assembler) is only loaded by gt-tools when this tool or a MetaHuman rig module needs it.\n"
            "Available after a successful 'Check'.",
        )
        self.describe_btn = self.create_button(
            "What Gets Loaded", "Lists every folder the package adds to this Maya session when gt-tools needs it, "
                                "and what each plug-in does.")
        self.add_row(layout, [self.check_btn, self.describe_btn])
        self.add_row(layout, [self.autoload_chk], stretch=True)
        self.checks_tree = ui_qt.QtWidgets.QTreeWidget()
        self.checks_tree.setColumnCount(2)
        self.checks_tree.setHeaderLabels(["Check", "Result"])
        self.checks_tree.setRootIsDecorated(False)
        self.checks_tree.setColumnWidth(0, 280)
        layout.addWidget(self.checks_tree, 1)
        return tab

    def build_character_tab(self):
        """Builds the character package tab.

        Returns:
            QWidget: Tab widget.
        """
        tab = ui_qt.QtWidgets.QWidget()
        layout = ui_qt.QtWidgets.QVBoxLayout(tab)
        layout.addWidget(self.create_help_label(constants.CHARACTER_HELP))
        export_row, self.export_field, export_buttons = self.create_path_row(
            "DCC Export:",
            "Folder written by MetaHuman Creator > Export > DCC Export",
            "The folder written by DCC Export: it contains head.dna, body.dna, ExportManifest.json and Maps.\n"
            "The folder that contains it also works. The export is only read.",
        )
        self.export_browse_btn = export_buttons[0]
        layout.addLayout(export_row)
        info_layout = ui_qt.QtWidgets.QHBoxLayout()
        self.thumbnail_label = ui_qt.QtWidgets.QLabel()
        self.thumbnail_label.setFixedSize(96, 96)
        self.thumbnail_label.setAlignment(ui_qt.QtLib.AlignmentFlag.AlignCenter)
        self.thumbnail_label.setStyleSheet("background-color: rgb(40, 40, 40); border-radius: 4px;")
        self.export_info_label = ui_qt.QtWidgets.QLabel("No export selected.")
        self.export_info_label.setWordWrap(True)
        self.export_info_label.setAlignment(ui_qt.QtLib.AlignmentFlag.AlignTop)
        info_layout.addWidget(self.thumbnail_label)
        info_layout.addWidget(self.export_info_label, 1)
        layout.addLayout(info_layout)
        package_row, self.package_dir_field, package_buttons = self.create_path_row(
            "Package:",
            "Folder to create (suggested inside the rig project)",
            "Where the character package is written: copies of the DNA files, the assembled rigs (face_rig.mb, "
            "body_rig.mb) and metahuman_character.json.\nInside a rig project it defaults to "
            "'<project>/metahuman/<character>'. Building again replaces the parts you build.",
        )
        self.package_dir_browse_btn = package_buttons[0]
        layout.addLayout(package_row)
        self.build_face_chk = self.create_checkbox(
            "Face", "Builds the face rig: Epic's face board, RigLogic, face joints and expression shapes.")
        self.build_body_chk = self.create_checkbox(
            "Body", "Builds the body rig: Epic's skeleton, skinned body and the body RigLogic node (twist and "
                    "corrective joints). Needed for 'Body Rig'.")
        self.keep_lods_chk = self.create_checkbox(
            "Keep Lower LODs", "Keeps LOD1 and lower meshes. Off keeps only LOD0, which is lighter and enough for "
                               "animation (Unreal builds its own LODs).")
        self.textures_chk = self.create_checkbox(
            "Import Textures", "Imports Epic's viewport shaders and the exported maps. Off uses the default "
                               "material (faster, smaller rig scenes).")
        self.standard_wrinkles_chk = self.create_checkbox(
            "Standard Wrinkle Maps",
            "Epic's shaders (DirectX 11) blend the wrinkle and animated color maps, but only draw in the DirectX 11 "
            "viewport.\nThis also rebuilds them with standard Maya nodes (standardSurface): animated color in any "
            "viewport and in Arnold, wrinkle normals in Arnold.\nEpic's shaders stay in the rig scene, unassigned. "
            "Needs 'Import Textures'.")
        self.add_row(layout, [self.build_face_chk, self.build_body_chk, self.keep_lods_chk], stretch=True)
        self.add_row(layout, [self.textures_chk, self.standard_wrinkles_chk], stretch=True)
        self.build_btn = self.create_button(
            "Build Character Package",
            "Copies the export's DNA files into the package and assembles the checked parts with Epic's Character "
            "Assembler in a background mayapy process (about 30 seconds per part).\nYour current scene is not "
            "touched.",
            primary=True,
        )
        layout.addWidget(self.build_btn)
        self.package_info_label = self.create_help_label("")
        layout.addWidget(self.package_info_label)
        self.use_package_btn = self.create_button(
            "Use In Auto Rigger", "Sends this package's path to the auto rigger module that opened this tool.")
        self.open_package_btn = self.package_dir_field.open_button
        self.preview_face_btn = self.create_button(
            "Import Face", "Imports the face rig into the current scene so you can try the face board. Use a new "
                           "scene; this is not needed to build the rig.")
        self.preview_body_btn = self.create_button(
            "Import Body", "Imports the body rig into the current scene so you can inspect it. Use a new scene; "
                           "this is not needed to build the rig.")
        layout.addWidget(self.use_package_btn)
        self.add_row(layout, [self.preview_face_btn, self.preview_body_btn])
        layout.addStretch(1)
        return tab

    def build_fit_tab(self):
        """Builds the fitting tab.

        Returns:
            QWidget: Tab widget.
        """
        tab = ui_qt.QtWidgets.QWidget()
        layout = ui_qt.QtWidgets.QVBoxLayout(tab)
        layout.addWidget(self.create_help_label(constants.FIT_HELP))
        meshes_layout = ui_qt.QtWidgets.QHBoxLayout()
        self.target_list = ui_qt.QtWidgets.QListWidget()
        self.target_list.setMaximumHeight(62)
        self.target_list.setSelectionMode(ui_qt.QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.set_tip(self.target_list, "Your meshes that the face will deform. Usually one head (or full body) mesh.\n"
                                       "Their names are saved in the package; the rig finds them by name when it "
                                       "builds.", title="Your Meshes")
        mesh_buttons = ui_qt.QtWidgets.QVBoxLayout()
        self.add_targets_btn = self.create_button("Add Selected", "Adds the selected meshes.")
        self.remove_targets_btn = self.create_button("Remove", "Removes the highlighted meshes from the list.")
        mesh_buttons.addWidget(self.add_targets_btn)
        mesh_buttons.addWidget(self.remove_targets_btn)
        meshes_layout.addWidget(self.target_list, 1)
        meshes_layout.addLayout(mesh_buttons)
        layout.addLayout(meshes_layout)
        self.start_fit_btn = self.create_button(
            "Start Fitting", "Creates the reference MetaHuman head beside your mesh and one locator per landmark.\n"
                             "Landmarks saved in the package from a previous fit are restored.")
        self.delete_fit_btn = self.create_button(
            "Delete Fit Setup", "Deletes the reference head, locators and preview (metahuman_fit_grp).\nYour meshes "
                                "and the package are not touched.")
        self.auto_mirror_chk = self.create_checkbox(
            "Mirror", "When a left or right landmark is set, its other side is predicted by mirroring across X = 0 "
                      "(unless you placed it).\nTurn off for asymmetric faces or meshes not centered on X = 0.")
        self.add_row(layout, [self.start_fit_btn, self.delete_fit_btn, self.auto_mirror_chk])
        self.save_landmarks_btn = self.create_button(
            "Save Landmarks...", "Saves your meshes and every landmark position to a JSON file, so you can stop "
                                 "and continue later (or in another scene).\nSaving the Maya scene also keeps the "
                                 "fit setup; this file is a backup you can load anywhere.")
        self.load_landmarks_btn = self.create_button(
            "Load Landmarks...", "Loads a landmark file saved with 'Save Landmarks...'.\nIts meshes are added to "
                                 "the list, the fit setup is created when needed, and the landmarks move to the "
                                 "saved positions.")
        self.add_row(layout, [self.save_landmarks_btn, self.load_landmarks_btn])
        self.landmark_tree = ui_qt.QtWidgets.QTreeWidget()
        self.landmark_tree.setColumnCount(2)
        self.landmark_tree.setHeaderLabels(["Landmark (★ place first, hover for a picture)", "State"])
        self.landmark_tree.setColumnWidth(0, 280)
        self.landmark_tree.setSelectionMode(ui_qt.QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        ui_rich_tooltip.set_rich_tooltip_provider(self.landmark_tree.viewport(), self.get_landmark_tooltip)
        self.build_landmark_menu()
        layout.addWidget(self.landmark_tree, 1)
        self.set_from_selection_btn = self.create_button(
            "Set From Selection", "Moves the landmark highlighted in the list to the selection: the center of the "
                                  "selected vertices, a locator, or a mesh (eyeball landmarks use the mesh's "
                                  "center).")
        self.topology_btn = self.create_button(
            "Auto-Place from Topology", "Transfer head vertex landmarks after Start Fitting. Eye centers are skipped.")
        self.topology_label = ui_qt.QtWidgets.QLabel("Topology unchecked")
        self.topology_label.setWordWrap(True)
        self.add_row(layout, [self.topology_btn, self.topology_label])
        self.predict_btn = self.create_button(
            "Predict Unplaced", "Moves every landmark you did not place onto your mesh, guessed from the ones you "
                                "placed (needs at least 4).\nPredicted landmarks turn yellow; check them.")
        self.snap_btn = self.create_button(
            "Snap To Surface", "Moves the highlighted landmarks (or all, when none is highlighted) onto the closest "
                               "point of your meshes.")
        self.add_row(layout, [self.set_from_selection_btn, self.predict_btn, self.snap_btn])
        settings_layout = ui_qt.QtWidgets.QHBoxLayout()
        self.snap_strength_spin = self.create_spin(
            0.0, 1.0, 0.05, 2, "Surface Pull:",
            "How much the fitted MetaHuman head is pulled onto your mesh after the landmark warp.\n1 matches your "
            "surface closely; 0 uses only the smooth landmark warp.", settings_layout)
        self.snap_distance_spin = self.create_spin(
            0.1, 10.0, 0.1, 1, "Max Pull (cm):",
            "Only parts of the MetaHuman head closer than this to your mesh are pulled onto it.\nKeeps the mouth "
            "and eye interiors from collapsing onto the outer surface.", settings_layout)
        self.smoothing_spin = self.create_spin(
            0, 30, 1, 0, "Smoothing:", "Smoothing passes over the surface pull. Higher is smoother but less exact.",
            settings_layout)
        layout.addLayout(settings_layout)
        self.preview_fit_btn = self.create_button(
            "Preview Fit", "Shows the fitted MetaHuman head over your mesh, colored by distance:\ngreen on your "
                           "surface, yellow to red farther away, grey where it isn't pulled (mouth, eyes).",
            primary=True)
        self.apply_fit_btn = self.create_button(
            "Apply Fit", "Writes the fitted joints and meshes into the package's head.dna (the original copy in "
                         "'source' is kept), saves the landmarks, and rebuilds the face rig in the background.",
            primary=True)
        self.add_row(layout, [self.preview_fit_btn, self.apply_fit_btn])
        self.fit_result_label = self.create_help_label("")
        layout.addWidget(self.fit_result_label)
        return tab

    def build_landmark_menu(self):
        """Builds the right-click menu of the landmark list (the controller connects its actions)."""
        self.landmark_menu = ui_qt.QtWidgets.QMenu(self.landmark_tree)
        self.mirror_landmark_action = self.landmark_menu.addAction("Mirror To Other Side")
        self.mirror_landmark_action.setToolTip("Copies the highlighted landmarks to their other side (across X = 0) "
                                               "and snaps them to your mesh, replacing what is there.")
        self.landmark_menu.addSeparator()
        self.mirror_left_action = self.landmark_menu.addAction("Mirror All Left To Right")
        self.mirror_right_action = self.landmark_menu.addAction("Mirror All Right To Left")
        self.landmark_menu.addSeparator()
        self.select_locator_action = self.landmark_menu.addAction("Select Locators")
        self.reset_landmark_action = self.landmark_menu.addAction("Reset To Not Placed")
        self.landmark_menu.setToolTipsVisible(True)
        self.landmark_tree.setContextMenuPolicy(ui_qt.QtCore.Qt.CustomContextMenu)
        self.landmark_tree.customContextMenuRequested.connect(self.show_landmark_menu)

    def show_landmark_menu(self, position):
        """Shows the landmark menu under the cursor.

        Args:
            position (QPoint): Cursor position in viewport coordinates.
        """
        has_selection = bool(self.get_selected_landmark_keys())
        for action in (self.mirror_landmark_action, self.select_locator_action, self.reset_landmark_action):
            action.setEnabled(has_selection)
        global_position = self.landmark_tree.viewport().mapToGlobal(position)
        if hasattr(self.landmark_menu, "exec"):
            self.landmark_menu.exec(global_position)
        else:
            self.landmark_menu.exec_(global_position)

    def create_spin(self, minimum, maximum, step, decimals, label_text, tooltip, layout):
        """Creates a labeled numeric field.

        Args:
            minimum (float): Minimum value.
            maximum (float): Maximum value.
            step (float): Step.
            decimals (int): Decimals (0 creates an integer field).
            label_text (str): Label.
            tooltip (str): Tooltip.
            layout (QBoxLayout): Layout that receives the widgets.

        Returns:
            QAbstractSpinBox: Spin box.
        """
        if decimals:
            spin = ui_qt.QtWidgets.QDoubleSpinBox()
            spin.setDecimals(decimals)
        else:
            spin = ui_qt.QtWidgets.QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSingleStep(step)
        label = ui_qt.QtWidgets.QLabel(label_text)
        self.set_tip(spin, tooltip, title=label_text.rstrip(":"))
        self.set_tip(label, tooltip, title=label_text.rstrip(":"))
        layout.addWidget(label)
        layout.addWidget(spin)
        return spin

    def build_body_tab(self):
        """Builds the body rig tab.

        Returns:
            QWidget: Tab widget.
        """
        tab = ui_qt.QtWidgets.QWidget()
        layout = ui_qt.QtWidgets.QVBoxLayout(tab)
        layout.addWidget(self.create_help_label(constants.BODY_HELP))
        self.body_status_label = ui_qt.QtWidgets.QLabel("")
        self.body_status_label.setWordWrap(True)
        layout.addWidget(self.body_status_label)
        project_row, self.project_path_field, project_buttons = self.create_path_row(
            "Rig Project:",
            "Auto rigger project file to write (.rig)",
            "The auto rigger project file to create. Keep it in the folder that holds the 'metahuman' package "
            "folder, so the package path is saved relative to the project.",
            browse_buttons=(("...", "Choose where to save the project file."),),
        )
        self.project_path_browse_btn = project_buttons[0]
        layout.addLayout(project_row)
        self.include_face_chk = self.create_checkbox(
            "Add MetaHuman Face", "Adds a MetaHuman Face module under the head. It builds the face from this package "
                                  "and follows the rig's head and neck.")
        self.include_body_chk = self.create_checkbox(
            "Add MetaHuman Body", "Adds a MetaHuman Body module. It imports Epic's body and constrains its main "
                                  "joints to the rig skeleton (pelvis, spine, neck, head, arms, legs, fingers).\n"
                                  "Epic's body RigLogic keeps moving the twist and corrective joints.")
        self.add_row(layout, [self.include_face_chk, self.include_body_chk], stretch=True)
        self.export_project_btn = self.create_button(
            "Export Biped Rig Project",
            "Writes a biped project whose guides sit on the MetaHuman joints (spine with 4 joints plus the chest, to "
            "match MetaHuman), plus the modules checked above.\nNothing is built in your scene.",
            primary=True,
        )
        layout.addWidget(self.export_project_btn)
        self.open_rigger_btn = self.create_button(
            "Open In Auto Rigger", "Opens the exported project in the auto rigger. Build it there (a new scene is "
                                   "created by the project's New Scene module).")
        self.add_row(layout, [self.open_rigger_btn])
        self.body_result_label = self.create_help_label("")
        layout.addWidget(self.body_result_label)
        layout.addStretch(1)
        return tab

    def build_report_tab(self):
        """Builds the report tab.

        Returns:
            QWidget: Tab widget.
        """
        tab = ui_qt.QtWidgets.QWidget()
        layout = ui_qt.QtWidgets.QVBoxLayout(tab)
        layout.addWidget(self.create_help_label(constants.REPORT_HELP))
        self.report_summary_label = ui_qt.QtWidgets.QLabel("No character package loaded.")
        layout.addWidget(self.report_summary_label)
        self.report_tree = ui_qt.QtWidgets.QTreeWidget()
        self.report_tree.setColumnCount(3)
        self.report_tree.setHeaderLabels(["Item", "Status", "Details"])
        self.report_tree.setWordWrap(True)
        self.report_tree.setColumnWidth(0, 230)
        self.report_tree.setColumnWidth(1, 105)
        ui_rich_tooltip.set_rich_tooltip_provider(self.report_tree.viewport(), self.get_report_tooltip)
        layout.addWidget(self.report_tree, 1)
        return tab

    # ------------------------------------------------------------------ tooltip providers
    def get_landmark_tooltip(self, position):
        """Builds the tooltip of the landmark under the cursor.

        Args:
            position (QPoint): Cursor position in viewport coordinates.

        Returns:
            dict or None: Tooltip content.
        """
        item = self.landmark_tree.itemAt(position)
        if item is None:
            return None
        key = item.data(0, KEY_ROLE)
        if not key:
            return {"title": item.text(0), "text": "Hover a landmark to see where it goes."}
        description = item.data(1, KEY_ROLE) or ""
        image_path = self.guide_image_lookup(key) if callable(self.guide_image_lookup) else ""
        if not image_path:
            description += "\n\n(The picture appears after a character package with a face is loaded.)"
        if item.text(0).endswith(" ★"):
            description = (f"★ Place this one first. The other landmarks are predicted from the starred ones "
                           f"('Predict Unplaced').\n\n{description}")
        return {"title": item.text(0).replace(" ★", ""), "text": description, "image": image_path}

    def get_report_tooltip(self, position):
        """Builds the tooltip of the report row under the cursor.

        Args:
            position (QPoint): Cursor position in viewport coordinates.

        Returns:
            dict or None: Tooltip content.
        """
        item = self.report_tree.itemAt(position)
        if item is None or not item.text(2):
            return None
        return {"title": f"{item.text(0)} ({item.text(1)})", "text": item.text(2)}

    # ------------------------------------------------------------------ updates
    def set_status(self, message):
        """Shows a message in the status line.

        Args:
            message (str): Message.
        """
        self.status_line.setText(message)
        self.status_line.setToolTip(ui_rich_tooltip.wrap_tooltip_text(message))

    def set_cache_state(self, text, in_use):
        """Shows what the local cache holds.

        Args:
            text (str): Description.
            in_use (bool): True when this session uses the local cache copy (shown in green).
        """
        self.cache_label.setText(text)
        self.cache_label.setStyleSheet(CACHE_IN_USE_STYLE if in_use else HELP_STYLE)

    def set_checks(self, checks):
        """Fills the dependency check list.

        Args:
            checks (list): Check results (dicts with "label", "status" and "detail").
        """
        self.checks_tree.clear()
        for check in checks:
            item = ui_qt.QtWidgets.QTreeWidgetItem([check["label"], check["status"].upper()])
            wrapped_detail = ui_rich_tooltip.wrap_tooltip_text(check["detail"], width=70)
            item.setToolTip(0, wrapped_detail)
            item.setToolTip(1, wrapped_detail)
            self.color_item(item, 1, check["status"])
            self.checks_tree.addTopLevelItem(item)

    def set_thumbnail(self, image_path):
        """Shows the export thumbnail.

        Args:
            image_path (str): PNG path, or an empty string to clear.
        """
        pixmap = ui_qt.QtGui.QPixmap(image_path) if image_path else ui_qt.QtGui.QPixmap()
        if pixmap.isNull():
            self.thumbnail_label.clear()
            self.thumbnail_label.setText("No preview")
            return
        self.thumbnail_label.setPixmap(pixmap.scaledToHeight(96, ui_qt.QtLib.TransformationMode.SmoothTransformation))

    def set_landmarks(self, groups, states, key_landmarks):
        """Fills the landmark tree.

        Args:
            groups (list): (group name, list of landmark dicts) pairs.
            states (dict): Landmark key to state (0, 1 or 2). Missing keys show as not started.
            key_landmarks (tuple): Keys to mark as "place first".
        """
        selected_keys = self.get_selected_landmark_keys()
        self.landmark_tree.clear()
        for group_name, group_landmarks in groups:
            group_item = ui_qt.QtWidgets.QTreeWidgetItem([group_name, ""])
            self.landmark_tree.addTopLevelItem(group_item)
            for landmark in group_landmarks:
                state = states.get(landmark["key"])
                star = " ★" if landmark["key"] in key_landmarks else ""
                state_text = "-" if state is None else f"{constants.STATE_ICONS[state]} {constants.STATE_LABELS[state]}"
                item = ui_qt.QtWidgets.QTreeWidgetItem([f"{landmark['label']}{star}", state_text])
                item.setData(0, KEY_ROLE, landmark["key"])
                item.setData(1, KEY_ROLE, landmark["description"])
                if star:
                    self.color_item(item, 0, "key_landmark")
                if state is not None:
                    self.color_item(item, 1, state)
                group_item.addChild(item)
                if landmark["key"] in selected_keys:
                    item.setSelected(True)
            group_item.setExpanded(True)

    def get_selected_landmark_keys(self):
        """Gets the landmark keys highlighted in the tree.

        Returns:
            list: Landmark keys.
        """
        keys = []
        for item in self.landmark_tree.selectedItems():
            key = item.data(0, KEY_ROLE)
            if key:
                keys.append(key)
        return keys

    def set_report(self, rows, summary_text):
        """Fills the report tree, grouped by "Face", "Body" and "General".

        Args:
            rows (list): Report rows (dicts with "group", "item", "status" and "detail").
            summary_text (str): Summary shown above the tree.
        """
        self.report_tree.clear()
        self.report_summary_label.setText(summary_text)
        group_items = {}
        for row in rows:
            group_name = row.get("group") or "General"
            if group_name not in group_items:
                group_item = ui_qt.QtWidgets.QTreeWidgetItem([group_name, "", ""])
                self.report_tree.addTopLevelItem(group_item)
                group_item.setExpanded(True)
                group_items[group_name] = group_item
            status = capability_report.STATUS_LABELS.get(row["status"], row["status"].capitalize())
            item = ui_qt.QtWidgets.QTreeWidgetItem([row["item"], status, row["detail"]])
            self.color_item(item, 1, row["status"])
            group_items[group_name].addChild(item)

    def set_busy(self, busy):
        """Enables or disables actions while background work runs.

        Args:
            busy (bool): True while busy.
        """
        for widget in (self.menu_bar, self.build_btn, self.apply_fit_btn, self.check_btn, self.install_btn,
                       self.source_zip_btn, self.package_root_field, self.package_root_browse_btn,
                       self.export_project_btn, self.export_field, self.export_browse_btn, self.package_dir_field,
                       self.package_dir_browse_btn, self.remove_cache_btn):
            widget.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        if not busy:
            self.progress_bar.setRange(0, constants.ASSEMBLY_STEP_COUNT)
            self.progress_bar.setValue(0)
            self.progress_bar.setFormat("Idle")

    def set_progress(self, value, text, maximum=None):
        """Updates the progress bar.

        Args:
            value (int): Current step.
            text (str): Step description.
            maximum (int, optional): New maximum.
        """
        if maximum is not None:
            self.progress_bar.setRange(0, max(1, maximum))
        self.progress_bar.setValue(min(value, self.progress_bar.maximum()))
        self.progress_bar.setFormat(text)

    def show_text_window(self, title, text):
        """Shows read-only text in a small resizable window.

        Args:
            title (str): Window title.
            text (str): Text.
        """
        dialog = ui_qt.QtWidgets.QDialog(self)
        dialog.setWindowTitle(title)
        dialog_layout = ui_qt.QtWidgets.QVBoxLayout(dialog)
        text_field = ui_qt.QtWidgets.QPlainTextEdit()
        text_field.setReadOnly(True)
        text_field.setPlainText(text)
        dialog_layout.addWidget(text_field)
        close_btn = ui_qt.QtWidgets.QPushButton("Close")
        close_btn.clicked.connect(dialog.close)
        dialog_layout.addWidget(close_btn)
        dialog.resize(620, 520)
        dialog.show()
        self._text_window = dialog

    def set_close_callback(self, callback):
        """Sets a function called when the window closes.

        Args:
            callback (callable): Function called without arguments.
        """
        self.close_func = callback

    def _run_close_callback(self):
        """Runs the close callback, ignoring errors from deleted Qt objects."""
        close_callback = getattr(self, "close_func", None)
        if not callable(close_callback):
            return
        try:
            close_callback()
        except RuntimeError as exception:
            logger.debug(f"Ignored close callback error: {exception}")

    def closeEvent(self, event):
        """Runs the close callback before closing.

        Args:
            event (QCloseEvent): Close event.
        """
        self._run_close_callback()
        super().closeEvent(event)

    def dockCloseEventTriggered(self):
        """Runs the close callback when the docked window closes."""
        self._run_close_callback()
