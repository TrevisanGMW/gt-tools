"""
MetaHuman Manager Custom Face Mesh Tab

Handles the "Custom Face Mesh" tab: custom meshes, the landmark session in the scene (fit_runtime), the landmark guide
pictures (landmark_guides) and applying the fit to the character package.
"""

from gt.tools.metahuman_manager import metahuman_manager_constants as constants
from gt.core.metahuman import metahuman_constants as mh_constants
from gt.core.metahuman import character_package
from gt.core.metahuman import package_builder
from gt.core.metahuman import session_env
from gt.core.metahuman import landmarks
import gt.ui.qt_import as ui_qt
import logging
import os

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class FitTabController:
    """Runs the actions of the Custom Face Mesh tab."""

    def __init__(self, main_controller):
        """Initializes the fit tab controller.

        Args:
            main_controller (MetaHumanManagerController): Main controller (owns the view and the model).
        """
        self.main = main_controller
        self.view = main_controller.view
        self.model = main_controller.model
        self.fit_session = None
        self.last_solve = None
        self.guides_dir = ""
        self.guides_failed = False

    # ------------------------------------------------------------------ setup
    def load_view_values(self):
        """Copies the fit settings into the widgets."""
        self.view.snap_strength_spin.setValue(self.model.get_setting("snap_strength"))
        self.view.snap_distance_spin.setValue(self.model.get_setting("snap_distance"))
        self.view.smoothing_spin.setValue(self.model.get_setting("smoothing_iterations"))
        self.view.auto_mirror_chk.setChecked(self.model.get_setting("auto_mirror"))
        self.view.guide_image_lookup = self.get_guide_image

    def connect_signals(self):
        """Connects the fit tab signals."""
        view = self.view
        view.add_targets_btn.clicked.connect(self.add_selected_targets)
        view.remove_targets_btn.clicked.connect(self.remove_targets)
        view.start_fit_btn.clicked.connect(self.start_fitting)
        view.delete_fit_btn.clicked.connect(self.delete_fit_setup)
        view.landmark_tree.itemSelectionChanged.connect(self.select_landmark_locators)
        view.set_from_selection_btn.clicked.connect(self.set_landmark_from_selection)
        view.topology_btn.clicked.connect(self.auto_place)
        view.predict_btn.clicked.connect(self.predict_landmarks)
        view.snap_btn.clicked.connect(self.snap_landmarks)
        view.auto_mirror_chk.toggled.connect(lambda value: self.model.set_setting("auto_mirror", value))
        view.snap_strength_spin.valueChanged.connect(lambda value: self.model.set_setting("snap_strength", value))
        view.snap_distance_spin.valueChanged.connect(lambda value: self.model.set_setting("snap_distance", value))
        view.smoothing_spin.valueChanged.connect(
            lambda value: self.model.set_setting("smoothing_iterations", int(value)))
        view.preview_fit_btn.clicked.connect(self.preview_fit)
        view.apply_fit_btn.clicked.connect(self.apply_fit)
        view.tabs.currentChanged.connect(self.on_tab_changed)
        view.save_landmarks_btn.clicked.connect(self.save_landmarks)
        view.load_landmarks_btn.clicked.connect(self.load_landmarks)
        view.mirror_landmark_action.triggered.connect(self.mirror_selected_landmarks)
        view.mirror_left_action.triggered.connect(lambda: self.mirror_side("l_"))
        view.mirror_right_action.triggered.connect(lambda: self.mirror_side("r_"))
        view.select_locator_action.triggered.connect(self.select_landmark_locators)
        view.reset_landmark_action.triggered.connect(self.reset_landmarks)

    def on_tab_changed(self, tab_index):
        """Prepares the landmark pictures when the fit tab opens.

        Args:
            tab_index (int): New tab index.
        """
        if tab_index == constants.TAB_FIT:
            self.ensure_guides()

    # ------------------------------------------------------------------ guide pictures
    def reset_guides(self):
        """Forgets the guide pictures (the package changed)."""
        self.guides_dir = ""
        self.guides_failed = False

    def get_package_source_dna(self, quiet=False):
        """Gets the original head DNA of the current package.

        Args:
            quiet (bool, optional): Don't write a status message when unavailable.

        Returns:
            str: DNA path, or an empty string when unavailable.
        """
        package_dir = self.main.get_package_dir()
        manifest = character_package.read_manifest(package_dir) if package_dir else {}
        source_dna = character_package.get_file_path(package_dir, manifest, "source_head_dna") if manifest else ""
        if not source_dna or not os.path.isfile(source_dna) or not character_package.has_part(
                manifest, mh_constants.PART_FACE):
            if not quiet:
                self.view.set_status("Build a character package with 'Face' checked first (Character tab).")
            return ""
        return source_dna

    def ensure_guides(self):
        """Renders the landmark pictures for the current package when they are missing or outdated."""
        from gt.core.metahuman import landmark_guides

        if not self.model.get_setting("show_guides") or self.guides_dir or self.guides_failed:
            return
        source_dna = self.get_package_source_dna(quiet=True)
        if not source_dna:
            return
        guides_dir = character_package.get_guides_dir(self.main.get_package_dir())
        if landmark_guides.are_guides_current(guides_dir, source_dna):
            self.guides_dir = guides_dir
            return
        if not session_env.ensure_ready()[0]:
            return
        self.view.set_status("Creating landmark pictures from the package's MetaHuman head...")
        ui_qt.QtWidgets.QApplication.processEvents()
        try:
            from gt.core.metahuman import fit_runtime

            reference = fit_runtime.ReferenceData(source_dna)
            polygon_counts, polygon_vertices = reference.topology[mh_constants.ASSEMBLED_HEAD_MESH]
            landmark_guides.build_guide_images(
                guides_dir,
                reference.meshes[mh_constants.ASSEMBLED_HEAD_MESH],
                landmark_guides.triangulate(polygon_counts, polygon_vertices),
                {key: position.tolist() for key, position in reference.get_landmark_sources().items()},
                source_dna,
            )
        except Exception as error:
            self.guides_failed = True
            self.main.report_error("Creating landmark pictures", error)
            return
        self.guides_dir = guides_dir
        self.view.set_status("Landmark pictures ready. Hover a landmark to see where it goes.")

    def get_guide_image(self, landmark_key):
        """Gets the picture of a landmark (used by the landmark tooltips).

        Args:
            landmark_key (str): Landmark key.

        Returns:
            str: Image path, or an empty string.
        """
        from gt.core.metahuman import landmark_guides

        if not self.model.get_setting("show_guides") or not self.guides_dir:
            return ""
        return landmark_guides.get_guide_image_path(self.guides_dir, landmark_key)

    # ------------------------------------------------------------------ target meshes
    def refresh_target_list(self):
        """Shows the custom mesh list."""
        self.view.target_list.clear()
        self.view.target_list.addItems(self.model.target_meshes)
        self.check_topology()

    def check_topology(self):
        """Shows preliminary feedback without creating scene objects."""
        label = self.view.topology_label
        targets = self.model.target_meshes
        if not self.model.get_setting("check_topology") or not targets:
            label.setText("Topology unchecked")
            return
        if len(targets) > 1:
            label.setText("Topology requires one head mesh")
            return
        dna = self.get_package_source_dna(quiet=True)
        if not dna:
            label.setText("Topology unavailable. Select a face package.")
            return
        try:
            from gt.core.metahuman import fit_runtime

            reference = fit_runtime.ReferenceData(dna)
            reference.matching_points(targets[0])
            label.setText("Compatible head topology")
        except ValueError as error:
            label.setText(f"Incompatible. {error}")
        except Exception as error:
            label.setText("Topology unavailable")
            self.main.report_error("Checking topology", error)

    def auto_place(self):
        """Validates the live session before transferring any locators."""
        import maya.cmds as cmds
        from gt.core.metahuman import fit_runtime

        session = self.fit_session
        if len(self.model.target_meshes) != 1:
            self.view.set_status("Select a single head mesh for automatic placement.")
            return
        if (not session or not cmds.objExists(fit_runtime.LANDMARK_GROUP)
                or session.target_meshes != self.model.target_meshes
                or session.reference.dna_path != self.get_package_source_dna(quiet=True)):
            self.view.set_status("Start Fitting with the current package and head mesh first.")
            return

        def place(current):
            """Transfers matching vertices within the fit undo chunk.

            Args:
                current (FitSession): Active fit.

            Returns:
                str: Placement summary.
            """
            try:
                summary = current.place_from_topology(self.model.get_setting("preserve_placed"))
            except ValueError as error:
                self.view.topology_label.setText(f"Cannot place. {error}")
                return f"{error} Use manual placement or Predict Unplaced."
            self.view.topology_label.setText("Compatible head topology")
            return f"{summary} Use Predict Unplaced for remaining landmarks."

        self.run_fit_action("place from topology", place)

    def add_selected_targets(self):
        """Adds the selected meshes as fit targets."""
        import maya.cmds as cmds
        from gt.core.metahuman import mesh_runtime

        meshes = []
        for node in cmds.ls(selection=True, objectsOnly=True) or []:
            shape = mesh_runtime.get_mesh_shape(node)
            if shape:
                meshes.append(cmds.listRelatives(shape, parent=True)[0])
        added = self.model.add_target_meshes(meshes)
        self.refresh_target_list()
        self.view.set_status(f"Added {len(added)} mesh(es)." if added else "Select your head mesh(es) first.")

    def remove_targets(self):
        """Removes the highlighted meshes."""
        names = [item.text() for item in self.view.target_list.selectedItems()]
        self.model.remove_target_meshes(names)
        self.refresh_target_list()

    # ------------------------------------------------------------------ session
    def start_fitting(self):
        """Creates the reference head and landmark locators."""
        from gt.core.metahuman import fit_runtime
        import maya.cmds as cmds

        source_dna = self.get_package_source_dna()
        if not source_dna:
            return
        if not self.model.target_meshes:
            self.view.set_status("Add your head mesh(es) first (select them, then 'Add Selected').")
            return
        if not self.main.refresh_dependencies(apply_package=True, quiet=True):
            self.view.set_status("Finish Setup first: the DNA bindings are needed to read the face.")
            return
        saved = character_package.read_fit_data(self.main.get_package_dir()).get("landmarks") or {}
        cmds.undoInfo(openChunk=True, chunkName="gt_metahuman_fit_start")
        try:
            self.fit_session = fit_runtime.FitSession(source_dna, self.model.target_meshes)
            self.fit_session.build(saved_positions=saved if not cmds.objExists(fit_runtime.LANDMARK_GROUP) else None)
        except Exception as error:
            self.fit_session = None
            self.main.report_error("Starting the fit", error)
            return
        finally:
            cmds.undoInfo(closeChunk=True)
        self.ensure_guides()
        self.refresh_landmark_list()
        if self.model.get_setting("auto_place") and len(self.model.target_meshes) == 1:
            self.auto_place()
            return
        restored = " Restored the landmarks saved in the package." if saved else ""
        self.view.set_status(f"Fit setup created. Use Auto-Place or place the starred landmarks first.{restored}")

    def ensure_fit_session(self):
        """Gets the fit session, creating it when the scene already has a fit setup.

        Returns:
            FitSession or None: Session, or None with a status message.
        """
        from gt.core.metahuman import fit_runtime
        import maya.cmds as cmds

        if self.fit_session and cmds.objExists(fit_runtime.LANDMARK_GROUP):
            return self.fit_session
        if not cmds.objExists(fit_runtime.LANDMARK_GROUP):
            self.fit_session = None
            self.view.set_status("Click 'Start Fitting' first.")
            return None
        self.start_fitting()
        return self.fit_session

    def refresh_landmark_list(self):
        """Shows landmarks grouped, with their state when a fit setup exists."""
        states = {}
        key_landmarks = ()
        try:
            from gt.core.metahuman import fit_runtime
            import maya.cmds as cmds

            key_landmarks = fit_runtime.KEY_LANDMARKS
            if self.fit_session and cmds.objExists(fit_runtime.LANDMARK_GROUP):
                states = {key: cmds.getAttr(f"{fit_runtime.get_locator_name(key)}.{fit_runtime.ATTR_STATE}")
                          for key in self.fit_session.landmark_sources
                          if cmds.objExists(fit_runtime.get_locator_name(key))}
        except ImportError:
            pass
        groups = [(group, [landmark for landmark in landmarks.LANDMARKS if landmark["group"] == group])
                  for group in landmarks.get_groups()]
        self.view.set_landmarks(groups, states, key_landmarks)

    def select_landmark_locators(self):
        """Selects the locators of the highlighted landmarks."""
        from gt.core.metahuman import fit_runtime
        import maya.cmds as cmds

        locators = [fit_runtime.get_locator_name(key) for key in self.view.get_selected_landmark_keys()
                    if cmds.objExists(fit_runtime.get_locator_name(key))]
        if locators:
            cmds.select(locators, replace=True)

    def run_fit_action(self, action_name, function):
        """Runs a fit action in one undo chunk, then refreshes the landmark list.

        Args:
            action_name (str): Name used in messages.
            function (callable): Receives the session and returns a status message.
        """
        import maya.cmds as cmds

        session = self.ensure_fit_session()
        if not session:
            return
        cmds.undoInfo(openChunk=True, chunkName=f"gt_metahuman_fit_{action_name.replace(' ', '_')}")
        try:
            message = function(session)
        except Exception as error:
            self.main.report_error(action_name, error)
            return
        finally:
            cmds.undoInfo(closeChunk=True)
            self.refresh_landmark_list()
        self.view.set_status(message)

    # ------------------------------------------------------------------ landmark actions
    def set_landmark_from_selection(self):
        """Moves the highlighted landmark to the selection."""
        from gt.core.metahuman import fit_runtime

        keys = self.view.get_selected_landmark_keys()
        if len(keys) != 1:
            self.view.set_status("Highlight exactly one landmark in the list, then select vertices on your mesh.")
            return
        key = keys[0]
        landmark = landmarks.get_landmark(key)
        position = fit_runtime.get_selection_position(
            prefer_center=landmark["source_type"] == landmarks.SOURCE_MESH_CENTER)
        if position is None:
            self.view.set_status("Select vertices, a locator or (for eyeballs) a mesh first.")
            return

        def action(session):
            """Sets the landmark and mirrors it.

            Args:
                session (FitSession): Fit session.

            Returns:
                str: Status message.
            """
            session.set_landmark(key, position, fit_runtime.STATE_PLACED)
            mirrored = self.model.get_setting("auto_mirror") and session.mirror_landmark(key)
            return f"{landmark['label']} placed." + (" Its other side was mirrored." if mirrored else "")

        self.run_fit_action("set landmark", action)
        if self.model.get_setting("auto_next"):
            self.select_next_landmark(key)

    def select_next_landmark(self, key):
        """Highlights the next landmark that is not placed, to speed up placement.

        Args:
            key (str): Landmark that was just placed.
        """
        from gt.core.metahuman import fit_runtime

        keys = fit_runtime.KEY_LANDMARKS if key in fit_runtime.KEY_LANDMARKS else landmarks.get_landmark_keys()
        tree = self.view.landmark_tree
        items = {}
        for group_index in range(tree.topLevelItemCount()):
            group_item = tree.topLevelItem(group_index)
            for child_index in range(group_item.childCount()):
                item = group_item.child(child_index)
                items[item.data(0, ui_qt.QtLib.ItemDataRole.UserRole)] = item
        placed_label = constants.STATE_LABELS[2]
        for candidate in keys:
            item = items.get(candidate)
            if item and placed_label not in item.text(1) and candidate != key:
                tree.clearSelection()
                item.setSelected(True)
                tree.scrollToItem(item)
                return

    def predict_landmarks(self):
        """Predicts every landmark that wasn't placed by hand."""
        self.run_fit_action("predict", lambda session: f"Predicted {session.predict_unplaced()} landmarks. "
                                                       "Check the yellow ones and move any that look wrong.")

    def snap_landmarks(self):
        """Snaps the highlighted landmarks (or all of them) to the custom mesh surface."""
        keys = self.view.get_selected_landmark_keys()

        def action(session):
            """Snaps landmarks.

            Args:
                session (FitSession): Fit session.

            Returns:
                str: Status message.
            """
            surface_keys = keys or [key for key in session.landmark_sources
                                    if landmarks.get_landmark(key)["source_type"] == landmarks.SOURCE_JOINT]
            return f"Snapped {session.snap_to_surface(surface_keys)} landmarks to the surface."

        self.run_fit_action("snap", action)

    def mirror_selected_landmarks(self):
        """Mirrors the highlighted landmarks to their other side (replacing it)."""
        keys = self.view.get_selected_landmark_keys()

        def action(session):
            """Mirrors landmarks.

            Args:
                session (FitSession): Fit session.

            Returns:
                str: Status message.
            """
            count = sum(1 for key in keys if session.mirror_landmark(key, force=True))
            if not count:
                return "The highlighted landmarks are on the center line (nothing to mirror)."
            return f"Mirrored {count} landmark(s) to the other side and snapped them to your mesh."

        self.run_fit_action("mirror", action)

    def mirror_side(self, from_prefix):
        """Mirrors every placed landmark of one side to the other side.

        Args:
            from_prefix (str): "l_" (left to right) or "r_" (right to left).
        """
        side_text = "left to right" if from_prefix == "l_" else "right to left"
        self.run_fit_action("mirror side", lambda session: f"Mirrored {session.mirror_side(from_prefix)} placed "
                                                           f"landmark(s) {side_text}.")

    def reset_landmarks(self):
        """Moves the highlighted landmarks back to the reference head and marks them as not placed."""
        keys = self.view.get_selected_landmark_keys()
        self.run_fit_action("reset landmarks",
                            lambda session: f"Reset {session.unplace_landmarks(keys)} landmark(s) to not placed.")

    # ------------------------------------------------------------------ save and load
    def get_landmark_file_dir(self):
        """Gets the folder offered by the landmark file dialogs.

        Returns:
            str: Package folder, or an empty string.
        """
        package_dir = self.main.get_package_dir()
        return package_dir if package_dir and os.path.isdir(package_dir) else ""

    def save_landmarks(self):
        """Saves the custom meshes and the landmark positions to a JSON file."""
        import json

        session = self.ensure_fit_session()
        if not session:
            return
        default_path = os.path.join(self.get_landmark_file_dir(), f"landmarks{landmarks.LANDMARK_FILE_EXTENSION}")
        file_path, _ = ui_qt.QtWidgets.QFileDialog.getSaveFileName(
            self.view, "Save Landmarks", default_path, "Landmark Files (*.json)")
        if not file_path:
            return
        try:
            file_data = landmarks.build_landmark_file_data(self.model.target_meshes, session.get_landmark_data())
            with open(file_path, "w", encoding="utf-8") as json_file:
                json.dump(file_data, json_file, indent=4)
        except Exception as error:
            self.main.report_error("Saving the landmarks", error)
            return
        self.refresh_landmark_list()
        self.view.set_status(f"Saved {len(file_data['landmarks'])} landmarks to {file_path}")

    def load_landmarks(self):
        """Loads a landmark file: adds its meshes, creates the fit setup when needed and moves the landmarks."""
        import json
        import maya.cmds as cmds

        file_path, _ = ui_qt.QtWidgets.QFileDialog.getOpenFileName(
            self.view, "Load Landmarks", self.get_landmark_file_dir(), "Landmark Files (*.json)")
        if not file_path:
            return
        try:
            with open(file_path, "r", encoding="utf-8") as json_file:
                target_meshes, landmark_data = landmarks.parse_landmark_file_data(json.load(json_file))
        except Exception as error:
            self.view.set_status(f"Could not read {os.path.basename(file_path)}: {error}")
            return
        found_meshes = [name for name in target_meshes if cmds.objExists(name)]
        missing_meshes = [name for name in target_meshes if name not in found_meshes]
        self.model.add_target_meshes(found_meshes)
        self.refresh_target_list()
        session = self.ensure_fit_session() if self.fit_session or cmds.objExists(
            self.get_landmark_group_name()) else None
        if not session:
            self.start_fitting()
            session = self.fit_session
        if not session:
            return
        self.run_fit_action("load landmarks", lambda fit_session: f"Loaded "
                            f"{fit_session.apply_landmark_data(landmark_data)} landmarks from "
                            f"{os.path.basename(file_path)}.")
        if missing_meshes:
            self.view.set_status(f"{self.view.status_line.text()} Meshes not in the scene: "
                                 f"{', '.join(missing_meshes)}.")

    @staticmethod
    def get_landmark_group_name():
        """Gets the name of the landmark group in the scene.

        Returns:
            str: Group name.
        """
        from gt.core.metahuman import fit_runtime

        return fit_runtime.LANDMARK_GROUP

    # ------------------------------------------------------------------ solve and apply
    def solve_fit(self):
        """Solves the fit with the current settings.

        Returns:
            dict or None: Solve result.
        """
        session = self.ensure_fit_session()
        if not session:
            return None
        try:
            self.last_solve = session.solve(
                snap_strength=self.model.get_setting("snap_strength"),
                snap_distance=self.model.get_setting("snap_distance"),
                smoothing_iterations=self.model.get_setting("smoothing_iterations"),
            )
        except Exception as error:
            self.main.report_error("Solving the fit", error)
            return None
        result = self.last_solve
        text = (f"Average distance to your surface {result['mean_error']:.3f} cm (max {result['max_error']:.3f} cm). "
                f"Scale {result['scale']:.2f}x, {result['landmark_count']} landmarks.")
        for warning in result["warnings"]:
            text += f"\n⚠ {warning}"
        self.view.fit_result_label.setText(text)
        return result

    def preview_fit(self):
        """Solves the fit and shows the heatmap preview."""
        import maya.cmds as cmds

        result = self.solve_fit()
        if not result:
            return
        cmds.undoInfo(openChunk=True, chunkName="gt_metahuman_fit_preview")
        try:
            self.fit_session.build_preview(result)
        finally:
            cmds.undoInfo(closeChunk=True)
        self.refresh_landmark_list()
        self.view.set_status("Preview created (metahuman_fit_preview_mesh). Green is on your surface; red is far.")

    def apply_fit(self):
        """Writes the fit into the package and rebuilds the face rig."""
        package_dir = self.main.get_package_dir()
        if not self.get_package_source_dna():
            return
        result = self.solve_fit()
        if not result:
            return
        try:
            self.fit_session.apply_to_package(result, package_dir)
        except Exception as error:
            self.main.report_error("Writing the fitted DNA", error)
            return
        manifest = character_package.read_manifest(package_dir)
        request = package_builder.prepare_reassembly(
            package_dir, manifest, session_env.get_saved_package_dir(), session_env.get_maya_version())
        self.refresh_landmark_list()
        self.main.start_assembly(package_dir, manifest, request, "Rebuilding fitted face")

    def delete_fit_setup(self):
        """Deletes the fit setup from the scene."""
        from gt.core.metahuman import fit_runtime

        deleted = fit_runtime.delete_fit_setup()
        self.fit_session = None
        self.refresh_landmark_list()
        self.view.set_status("Fit setup deleted." if deleted else "There is no fit setup in the scene.")
