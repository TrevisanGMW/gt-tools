"""
Auto Rigger MetaHuman Attribute Widgets (MetaHuman Face and MetaHuman Body modules)
"""

from gt.tools.auto_rigger.attr_widgets.attr_widget_base import *
import gt.ui.rich_tooltip as ui_rich_tooltip

BANNER_STYLES = {
    "ready": "background-color: rgb(52, 82, 56); color: rgb(215, 240, 215); border-radius: 4px; padding: 6px;",
    "skip": "background-color: rgb(96, 56, 52); color: rgb(250, 220, 215); border-radius: 4px; padding: 6px;",
}
FACE_LOD_COUNT = 8  # MetaHuman faces have 8 LODs (the module clamps to the DNA's count when building).
PACKAGE_TOOLTIP = (
    "Character package folder created by the MetaHuman Manager tool (it contains metahuman_character.json, the DNA "
    "files and the assembled rigs).\nKeep it inside the project folder and use {project-dir} so the rig stays "
    "portable.\nClick 'Open MetaHuman Manager' to create one from a MetaHuman Creator DCC Export."
)


_FACE_JOINT_COUNT_CACHE = {}


def get_lod_item_text(lod, joint_count=None):
    """
    Builds the text of one "Face Joints To Copy" item.

    Args:
        lod (int): LOD index.
        joint_count (int, optional): Joints copied for the LOD.

    Returns:
        str: Item text. e.g. "LOD 1 (562 joints)".
    """
    name = "LOD 0 (all)" if lod == 0 else f"LOD {lod}"
    if joint_count is None:
        return name
    return f"LOD 0 (all, {joint_count} joints)" if lod == 0 else f"{name} ({joint_count} joints)"


def get_face_joint_counts(dna_path):
    """
    Counts the face joints copied for each LOD (cached per file and modification time).

    Args:
        dna_path (str): Head DNA.

    Returns:
        list: Joint count per LOD (empty when the DNA can't be read).
    """
    from gt.core.metahuman import metahuman_constants as constants
    from gt.core.metahuman import dna_info

    if not dna_path or not os.path.isfile(dna_path):
        return []
    cache_key = (os.path.normcase(dna_path), os.path.getmtime(dna_path))
    if cache_key not in _FACE_JOINT_COUNT_CACHE:
        lod_data = dna_info.read_lod_joints(dna_path)
        _FACE_JOINT_COUNT_CACHE[cache_key] = [
            len(dna_info.get_lod_joint_names(lod_data["joint_names"], lod_data["parent_indices"], indices,
                                             constants.FACE_ROOT_JOINT))
            for indices in lod_data["lod_joint_indices"]
        ]
    return _FACE_JOINT_COUNT_CACHE[cache_key]


class AttrWidgetMetaHumanBase(AttrWidget):
    """Shared status banner, package field, report summary and tool button for MetaHuman modules."""

    part = "face"
    section_label = "MetaHuman"

    def build_metahuman_widgets(self):
        """
        Adds the banner and the package field. Call before adding module specific options.
        """
        self.add_widget_separator_line(label_text=self.section_label)
        self.status_banner = ui_qt.QtWidgets.QLabel()
        self.status_banner.setWordWrap(True)
        self.content_layout.addWidget(self.status_banner)
        self.package_field = self.add_module_attr_widget_path(
            attr_name="package_dir",
            nice_name="Package",
            placeholder="{project-dir}/metahuman/<character>",
            dir_only=True,
        )
        ui_rich_tooltip.set_rich_tooltip(self.package_field, PACKAGE_TOOLTIP, title="Character Package")
        self.package_field.textChanged.connect(self.refresh_status_light)

    def build_metahuman_footer(self):
        """
        Adds the report summary, the tool buttons and the module action buttons. Call after module options.
        """
        self.report_label = ui_qt.QtWidgets.QLabel()
        self.report_label.setWordWrap(True)
        self.report_label.setStyleSheet("color: rgb(170, 170, 170);")
        self.content_layout.addWidget(self.report_label)
        buttons_layout = ui_qt.QtWidgets.QHBoxLayout()
        open_tool_btn = ui_qt.QtWidgets.QPushButton("Open MetaHuman Manager")
        ui_rich_tooltip.set_rich_tooltip(
            open_tool_btn,
            "Opens MetaHuman Manager: set up MetaHuman for Maya, turn a MetaHuman Creator DCC Export into a "
            "character package, fit the face to your own mesh, or export a biped project.\nThe package path is "
            "filled in here when a package is built.",
            title="Open MetaHuman Manager",
        )
        open_tool_btn.clicked.connect(self.open_metahuman_manager)
        refresh_btn = ui_qt.QtWidgets.QPushButton("Check Again")
        ui_rich_tooltip.set_rich_tooltip(
            refresh_btn,
            "Checks the package and loads the MetaHuman for Maya plug-ins again. Use it after installing the "
            "package or rebuilding the character.",
            title="Check Again",
        )
        refresh_btn.clicked.connect(self.refresh_status)
        buttons_layout.addWidget(open_tool_btn)
        buttons_layout.addWidget(refresh_btn)
        self.content_layout.addLayout(buttons_layout)
        self.add_widget_action_buttons()
        self.refresh_status()
        self.update_mesh_options()
        self.lock_label_widths()

    def add_option_checkbox(self, attr_name, nice_name, tooltip, layout):
        """
        Adds a module option checkbox with a rich tooltip.

        Args:
            attr_name (str): Module attribute.
            nice_name (str): Checkbox text.
            tooltip (str): Tooltip text.
            layout (QBoxLayout): Layout that receives the checkbox.

        Returns:
            QCheckBox: Checkbox.
        """
        checkbox = self.add_module_attr_widget_checkbox(attr_name=attr_name, nice_name=nice_name, layout=layout)
        label = layout.itemAt(layout.count() - 2).widget()
        ui_rich_tooltip.set_rich_tooltip(checkbox, tooltip, title=nice_name)
        if label is not None:
            ui_rich_tooltip.set_rich_tooltip(label, tooltip, title=nice_name)
        if not hasattr(self, "option_widgets"):
            self.option_widgets = {}
        self.option_widgets[attr_name] = (label, checkbox)
        return checkbox

    def set_option_enabled(self, attr_name, enabled):
        """
        Enables or disables an option checkbox and its label.

        Args:
            attr_name (str): Module attribute of the option.
            enabled (bool): Enabled state.
        """
        for widget in getattr(self, "option_widgets", {}).get(attr_name, ()):
            if widget is not None:
                widget.setEnabled(bool(enabled))

    def add_skip_meshes_option(self, mesh_text, layout, dependent_options):
        """
        Adds the "Skip Meshes" checkbox (off by default). While it is on, the mesh options are disabled.

        Args:
            mesh_text (str): Which meshes are skipped (tooltip).
            layout (QBoxLayout): Layout that receives the checkbox.
            dependent_options (list): Module attributes of the options that only apply to meshes.
        """
        checkbox = self.add_option_checkbox(
            "skip_meshes",
            "Skip Meshes",
            f"Deletes {mesh_text} right after the import, keeping only the joints and RigLogic.\nUse it when the "
            "meshes are already in your scene (for example skinned by you). Off by default.",
            layout,
        )
        self.skip_meshes_dependents = list(dependent_options)
        checkbox.toggled.connect(self.update_mesh_options)

    def update_mesh_options(self, *args):
        """
        Disables the mesh options while "Skip Meshes" is on.

        Args:
            *args: Ignored (signal arguments).
        """
        skip = bool(getattr(self.module, "skip_meshes", False))
        widgets = getattr(self, "option_widgets", {}).get("skip_meshes")
        if widgets:
            skip = widgets[1].isChecked()
        for attr_name in getattr(self, "skip_meshes_dependents", []):
            self.set_option_enabled(attr_name, not skip)

    @staticmethod
    def finish_row(layout):
        """
        Adds an option row to the end of a layout with a stretch, so labels keep their full width.

        Args:
            layout (QHBoxLayout): Row.

        Returns:
            QHBoxLayout: The row.
        """
        layout.addStretch(1)
        return layout

    def lock_label_widths(self):
        """
        Keeps single-line labels, checkboxes and drop-downs at least as wide as their text (no cropping on scaled
        displays).
        """
        for widget_type in (ui_qt.QtWidgets.QLabel, ui_qt.QtWidgets.QComboBox):
            for widget in self.findChildren(widget_type):
                if isinstance(widget, ui_qt.QtWidgets.QLabel) and (widget.wordWrap() or not widget.text()):
                    continue
                widget.ensurePolished()
                widget.setMinimumWidth(widget.sizeHint().width())

    def add_parent_options(self, mesh_text, joint_text, layout):
        """
        Adds the "Parent Meshes To Geometry" and "Parent Joints To Skeleton" checkboxes.

        Args:
            mesh_text (str): Which meshes are moved (tooltip).
            joint_text (str): Which joints are moved (tooltip).
            layout (QBoxLayout): Layout that receives the checkboxes.
        """
        self.add_option_checkbox(
            "parent_meshes_to_geometry",
            "Parent Meshes To Geometry",
            f"Moves {mesh_text} into the rig's 'geometry' group after the build.\nTheir deformation doesn't change. "
            "Turn off to keep them in the module's automation group.",
            layout,
        )
        self.add_option_checkbox(
            "parent_joints_to_skeleton",
            "Parent Joints To Skeleton",
            f"Moves {joint_text} into the rig's 'skeleton' group after the build, where they are hidden like the "
            "rest of the skeleton.\nConstraints and RigLogic keep working. Turn off to keep them (visible) in the "
            "module's automation group.",
            layout,
        )

    # ------------------------------------------- Status -------------------------------------------
    def set_banner(self, style_key, text, tooltip=""):
        """
        Updates the status banner.

        Args:
            style_key (str): Key in BANNER_STYLES.
            text (str): Banner text.
            tooltip (str, optional): Banner tooltip.
        """
        self.status_banner.setStyleSheet(BANNER_STYLES[style_key])
        self.status_banner.setText(text)
        ui_rich_tooltip.set_rich_tooltip(self.status_banner, tooltip)

    def refresh_status_light(self, *args):
        """
        Updates the banner from the package only (fast; does not load plug-ins).

        Args:
            *args: Ignored (signal arguments).
        """
        self.refresh_status(check_dependencies=False)

    def describe_ready_state(self, manifest):
        """
        Builds the "ready" banner text.

        Args:
            manifest (dict): Package manifest.

        Returns:
            str: Banner text.
        """
        version = manifest.get("engine_version") or "unknown"
        return f"Ready: {manifest.get('name') or 'MetaHuman'} {self.part}. Exported from Unreal Engine {version}."

    def refresh_status(self, check_dependencies=True):
        """
        Updates the banner and the report summary.

        Args:
            check_dependencies (bool, optional): Also load and check the MetaHuman for Maya dependencies.
        """
        from gt.core.metahuman import capability_report
        from gt.core.metahuman import character_package

        if not isinstance(check_dependencies, bool):
            check_dependencies = True
        try:
            blockers = self.module.get_build_blockers(check_dependencies=check_dependencies)
        except Exception as error:
            blockers = [f"Unable to check the module: {error}"]
        package_dir = character_package.resolve_package_dir(self.module.get_package_path())
        manifest = character_package.read_manifest(package_dir) if package_dir else {}
        if blockers:
            self.set_banner(
                "skip",
                "This module will be skipped when the rig is built:\n- " + "\n- ".join(blockers),
                "Fix the items above, then click 'Check Again'. The rest of the rig still builds normally.",
            )
        else:
            self.set_banner("ready", self.describe_ready_state(manifest), f"Package: {package_dir}")
        group_name = self.part.capitalize()
        rows = [row for row in manifest.get("report") or [] if row.get("group") in (group_name, "General")]
        if rows:
            self.report_label.setText(f"{group_name}: {capability_report.build_summary_text(rows)} (hover for details)")
            tooltip_lines = [
                f"[{capability_report.STATUS_LABELS.get(row['status'], row['status'])}] {row['item']}: {row['detail']}"
                for row in rows
            ]
            ui_rich_tooltip.set_rich_tooltip(self.report_label, "\n\n".join(tooltip_lines), title="What is kept")
        else:
            self.report_label.setText("")
            ui_rich_tooltip.set_rich_tooltip(self.report_label, "")

    # ------------------------------------------- Actions -------------------------------------------
    def open_metahuman_manager(self):
        """
        Opens MetaHuman Manager with this project's folder and package, and updates the path when a package is ready.
        """
        import gt.tools.metahuman_manager as tools_metahuman_manager

        project_dir = ""
        if self.project:
            project_dir = self.project.get_project_dir_path(parse_vars=True) or ""

        def on_package_ready(package_dir):
            """
            Stores the new package path (relative to the project when possible).

            Args:
                package_dir (str): Character package folder.
            """
            relative_path = self.module.parse_absolute_project_path_to_relative(package_dir)
            self.module.set_package_dir(relative_path)
            self.package_field.setText(relative_path)
            self.refresh_status()

        tools_metahuman_manager.launch_tool(
            project_dir=project_dir,
            package_dir=self.module.get_package_path(),
            on_package_ready=on_package_ready,
        )


class AttrWidgetModuleMetaHumanFace(AttrWidgetMetaHumanBase):
    part = "face"
    section_label = "MetaHuman Face"

    def __init__(self, parent=None, *args, **kwargs):
        """
        Initialize the attribute widget for the module described in its name.
        Args:
            parent (QWidget, optional): The parent widget for this attribute widget.
            *args: Additional positional arguments passed to the base class.
            **kwargs: Additional keyword arguments passed to the base class.
        """
        super().__init__(parent, *args, **kwargs)
        self.add_widget_module_header()
        self.add_widget_module_parent()
        self.build_metahuman_widgets()
        options_layout = ui_qt.QtWidgets.QHBoxLayout()
        self.add_option_checkbox(
            "follow_head",
            "Follow Head",
            "MetaHuman mesh: the MetaHuman head, neck and spine joints follow the rig's head joint (the parent of this "
            "module) and its parents.\nFitted (custom mesh) packages ignore this: the MetaHuman face stays at the "
            "bind pose and deforms your mesh before its skin.",
            options_layout,
        )
        self.add_skip_meshes_option(
            "the MetaHuman face meshes (head, eyes, teeth...)", options_layout, ["parent_meshes_to_geometry"])
        self.content_layout.addLayout(self.finish_row(options_layout))
        options_layout = ui_qt.QtWidgets.QHBoxLayout()
        copy_checkbox = self.add_option_checkbox(
            "copy_face_joints",
            "Copy Face Joints To Skeleton",
            "Copies the face joints (FACIAL_C_FacialRoot and its children) under the head joint of the rig "
            "skeleton.\nEach copy reads its MetaHuman joint's transforms, so exported skeletons (FBX, Unreal) carry "
            "the facial animation. 'Face Joints To Copy' picks how many.",
            options_layout,
        )
        self.add_face_lod_combobox(options_layout)
        copy_checkbox.toggled.connect(self.update_face_lod_enabled)
        self.content_layout.addLayout(self.finish_row(options_layout))
        options_layout = ui_qt.QtWidgets.QHBoxLayout()
        self.add_parent_options(
            "the MetaHuman face meshes (head, eyes, teeth...; MetaHuman mesh packages only)",
            "the MetaHuman head skeleton (MHHead:spine_04 and its children, including the face joints)",
            options_layout,
        )
        self.content_layout.addLayout(self.finish_row(options_layout))
        self.build_metahuman_footer()
        self.update_face_lod_enabled()

    def add_face_lod_combobox(self, layout):
        """
        Adds the "Face Joints To Copy" drop-down (which LOD's joints are copied to the skeleton).

        Args:
            layout (QHBoxLayout): Row that receives the label and the drop-down.
        """
        self.face_lod_label = ui_qt.QtWidgets.QLabel("Face Joints To Copy:")
        self.face_lod_combobox = ui_qt.QtWidgets.QComboBox()
        self.face_lod_combobox.setSizeAdjustPolicy(ui_qt.QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.face_lod_combobox.setMinimumHeight(26)
        for lod in range(FACE_LOD_COUNT):
            self.face_lod_combobox.addItem(get_lod_item_text(lod), lod)
        current_lod = int(getattr(self.module, "face_joints_lod", 0) or 0)
        self.face_lod_combobox.setCurrentIndex(max(0, min(current_lod, FACE_LOD_COUNT - 1)))
        self.face_lod_combobox.currentIndexChanged.connect(self.set_face_joints_lod)
        tooltip = (
            "Copies only the face joints the chosen LOD uses (plus their parents), so fewer joints drive an "
            "exported lower LOD face.\nThe joint counts are read from the package's head DNA (shown once the "
            "package is found).\nThe MetaHuman face rig itself is unchanged; RigLogic still moves every joint.\n"
            "Disabled while 'Copy Face Joints To Skeleton' is off."
        )
        ui_rich_tooltip.set_rich_tooltip(self.face_lod_label, tooltip, title="Face Joints To Copy")
        ui_rich_tooltip.set_rich_tooltip(self.face_lod_combobox, tooltip, title="Face Joints To Copy")
        layout.addSpacing(12)
        layout.addWidget(self.face_lod_label)
        layout.addWidget(self.face_lod_combobox)

    def update_face_lod_enabled(self, *args):
        """
        Enables the "Face Joints To Copy" drop-down only while face joints are copied.

        Args:
            *args: Ignored (signal arguments).
        """
        enabled = self.option_widgets["copy_face_joints"][1].isChecked()
        self.face_lod_label.setEnabled(enabled)
        self.face_lod_combobox.setEnabled(enabled)

    def update_face_joint_counts(self):
        """
        Shows how many joints each LOD copies (read from the package's head DNA when it can be read).
        """
        from gt.core.metahuman import character_package

        counts = []
        try:
            package_dir = character_package.resolve_package_dir(self.module.get_package_path())
            manifest = character_package.read_manifest(package_dir) if package_dir else {}
            dna_path = character_package.get_file_path(package_dir, manifest, "head_dna") if manifest else ""
            counts = get_face_joint_counts(dna_path)
        except Exception as error:
            logger.debug(f"Unable to count the face joints per LOD: {error}")
        for lod in range(self.face_lod_combobox.count()):
            count = counts[lod] if lod < len(counts) else None
            self.face_lod_combobox.setItemText(lod, get_lod_item_text(lod, count))
        self.face_lod_combobox.setMinimumWidth(self.face_lod_combobox.sizeHint().width())

    def refresh_status(self, check_dependencies=True):
        """
        Updates the banner, the report summary and the joint counts of the drop-down.

        Args:
            check_dependencies (bool, optional): Also load and check the MetaHuman for Maya dependencies.
        """
        super().refresh_status(check_dependencies=check_dependencies)
        if hasattr(self, "face_lod_combobox"):
            self.update_face_joint_counts()

    def set_face_joints_lod(self, *args):
        """
        Stores the selected LOD in the module.

        Args:
            *args: Ignored (signal arguments).
        """
        self.module.face_joints_lod = int(self.face_lod_combobox.currentData() or 0)

    def describe_ready_state(self, manifest):
        """
        Builds the "ready" banner text.

        Args:
            manifest (dict): Package manifest.

        Returns:
            str: Banner text.
        """
        mode = "your mesh (fitted)" if manifest.get("mode") == "custom_mesh" else "the MetaHuman mesh"
        version = manifest.get("engine_version") or "unknown"
        return (f"Ready: {manifest.get('name') or 'MetaHuman'} face, rendered with {mode}. "
                f"Exported from Unreal Engine {version}.")


class AttrWidgetModuleMetaHumanBody(AttrWidgetMetaHumanBase):
    part = "body"
    section_label = "MetaHuman Body"

    def __init__(self, parent=None, *args, **kwargs):
        """
        Initialize the attribute widget for the module described in its name.
        Args:
            parent (QWidget, optional): The parent widget for this attribute widget.
            *args: Additional positional arguments passed to the base class.
            **kwargs: Additional keyword arguments passed to the base class.
        """
        super().__init__(parent, *args, **kwargs)
        self.add_widget_module_header()
        self.build_metahuman_widgets()
        options_layout = ui_qt.QtWidgets.QHBoxLayout()
        self.add_option_checkbox(
            "show_body_mesh",
            "Show Body Mesh",
            "Keeps Epic's MetaHuman body mesh (body, clothes...) visible after the build.\nTurn off to hide it "
            "(it stays in the scene); the MetaHuman body joints still move with the rig.",
            options_layout,
        )
        self.add_skip_meshes_option(
            "the MetaHuman body meshes", options_layout, ["parent_meshes_to_geometry", "show_body_mesh"])
        self.content_layout.addLayout(self.finish_row(options_layout))
        options_layout = ui_qt.QtWidgets.QHBoxLayout()
        self.add_parent_options(
            "the MetaHuman body meshes",
            "the MetaHuman body skeleton (MHBody:root and its children)",
            options_layout,
        )
        self.content_layout.addLayout(self.finish_row(options_layout))
        linked_count = len(self.module.driver_map or {})
        self.links_label = ui_qt.QtWidgets.QLabel(f"{linked_count} MetaHuman joints are linked to rig joints.")
        self.links_label.setStyleSheet("color: rgb(170, 170, 170);")
        ui_rich_tooltip.set_rich_tooltip(
            self.links_label,
            "Each linked MetaHuman joint is constrained to the rig joint made by a guide (stored by guide UUID, so "
            "renaming guides is safe).\nThe links are created by MetaHuman Manager > Body Rig > Export Biped Rig "
            "Project.",
            title="Linked joints",
        )
        self.content_layout.addWidget(self.links_label)
        self.build_metahuman_footer()
