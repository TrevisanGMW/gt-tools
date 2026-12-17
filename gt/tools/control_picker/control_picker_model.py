"""
Control Picker Model

UI state of the Control Picker tool: open picker documents, active rig instances, edit mode,
clipboards, undo stacks and preferences. Pure Python (no Maya, no Qt) so it can be unit tested.
"""

import copy
import logging
import os

from gt.core.control_picker import picker_constants as core_constants
from gt.core.control_picker import picker_serialization
from gt.core.control_picker import picker_variables
from gt.core.control_picker.picker_element import PickerElement
from gt.core.control_picker.picker_project import PickerProject
from gt.tools.control_picker import control_picker_constants as constants
from gt.tools.control_picker.control_picker_undo import UndoStack

logger = logging.getLogger(__name__)

KEY_SEPARATOR = "::"


def make_element_key(component_id, element_id):
    """Builds the key identifying a displayed element (components can share element ids when instanced).

    Args:
        component_id (str): Component id.
        element_id (str): Element id.

    Returns:
        str: Element key.
    """
    return f"{component_id}{KEY_SEPARATOR}{element_id}"


def split_element_key(element_key):
    """Splits an element key.

    Args:
        element_key (str): Key from ``make_element_key``.

    Returns:
        tuple: (component_id, element_id).
    """
    component_id, _, element_id = str(element_key).partition(KEY_SEPARATOR)
    return component_id, element_id


class MemoryPrefs:
    """In-memory preferences used when gt-tools preferences are unavailable (tests, outside Maya)."""

    def __init__(self, data=None):
        """Initializes the storage.

        Args:
            data (dict, optional): Initial values.
        """
        self.data = dict(data or {})

    def get_raw_preferences(self):
        """Gets the mutable preference dictionary.

        Returns:
            dict: Preferences.
        """
        return self.data

    def save(self):
        """Keeps values in memory (nothing to write)."""


def create_preferences():
    """Creates the tool preferences lazily.

    Returns:
        object: gt.core.prefs.Prefs, or MemoryPrefs when unavailable.
    """
    try:
        from gt.core.prefs import Prefs

        return Prefs(constants.PREFS_NAME)
    except Exception as error:
        logger.debug(f"Control picker preferences unavailable, using memory. Issue: {error}")
        return MemoryPrefs()


class PickerDocument:
    """A picker opened in the tool, with its rig instances and editing state."""

    def __init__(self, project, source=constants.SOURCE_NEW, undo_limit=100):
        """Initializes the document.

        Args:
            project (PickerProject): Picker project.
            source (str, optional): new, file or scene.
            undo_limit (int, optional): Maximum undo steps.
        """
        self.project = project
        self.source = source
        self.bindings = []
        self.instances = []
        self.active_namespace = ""
        self.broadcast_namespaces = []
        self.broadcast_enabled = False
        self.layer_state = {layer["id"]: bool(layer.get("visible", True)) for layer in project.layers}
        self.component_state = {}
        self.view_id = project.get_default_view_id()
        self.undo = UndoStack(limit=undo_limit, merge_seconds=constants.UNDO_MERGE_SECONDS)
        self.edit_selection = []
        self.selected_component_id = ""
        self.missing_targets = set()
        self.load_messages = []
        self.has_unsaved_binding_changes = False
        self.merged_project_ids = set()

    # ------------------------------------------------------------------ State
    def get_title(self):
        """Gets the tab title.

        Returns:
            str: Project name with a "*" when there are unsaved changes.
        """
        return f"{self.project.name}{'*' if self.is_dirty() else ''}"

    def is_dirty(self):
        """Checks for unsaved changes.

        Returns:
            bool: True when the project changed since it was saved or loaded.
        """
        return not self.undo.is_clean()

    def is_unused_placeholder(self):
        """Checks whether this is the untouched, empty picker created when nothing else is open.

        Returns:
            bool: True for a new, unsaved document without changes, file or elements.
        """
        if self.source != constants.SOURCE_NEW or self.project.file_path or self.is_dirty():
            return False
        return not any(component.elements for component in self.project.components)

    def get_project_ids(self):
        """Gets the picker ids this document stands for (its own and identical pickers merged into it).

        Returns:
            set: Project ids.
        """
        return {self.project.id} | set(self.merged_project_ids)

    def get_namespaces(self):
        """Gets the namespaces actions apply to (active first, then broadcast targets).

        Returns:
            list: Namespaces.
        """
        namespaces = [self.active_namespace]
        if self.broadcast_enabled:
            for namespace in self.broadcast_namespaces:
                if namespace not in namespaces:
                    namespaces.append(namespace)
        return namespaces

    def get_active_instance(self):
        """Gets the active rig instance.

        Returns:
            RigInstance or None: Active instance.
        """
        for instance in self.instances:
            if instance.namespace == self.active_namespace:
                return instance
        return None

    def get_active_binding(self):
        """Gets the binding of the active rig instance.

        Returns:
            SceneBinding or None: Binding.
        """
        instance = self.get_active_instance()
        return instance.binding if instance else None

    def set_instances(self, instances):
        """Replaces rig instances, keeping the active namespace when it still exists.

        Args:
            instances (list): RigInstance objects.
        """
        self.instances = list(instances)
        namespaces = [instance.namespace for instance in self.instances]
        if self.active_namespace not in namespaces:
            self.active_namespace = namespaces[0] if namespaces else ""
        self.broadcast_namespaces = [namespace for namespace in self.broadcast_namespaces if namespace in namespaces]
        self.bindings = [instance.binding for instance in self.instances if instance.binding]

    def ensure_view(self):
        """Makes sure the current view exists.

        Returns:
            str: Current view id.
        """
        if not self.project.get_view(self.view_id):
            self.view_id = self.project.get_default_view_id()
        return self.view_id

    def sync_layer_state(self):
        """Adds missing layers to the runtime layer state and drops removed ones."""
        layer_ids = [layer["id"] for layer in self.project.layers]
        for layer in self.project.layers:
            self.layer_state.setdefault(layer["id"], bool(layer.get("visible", True)))
        for layer_id in list(self.layer_state):
            if layer_id not in layer_ids:
                self.layer_state.pop(layer_id)

    def is_layer_visible(self, layer_id):
        """Checks runtime layer visibility.

        Args:
            layer_id (str): Layer id ("" means no layer).

        Returns:
            bool: True when visible.
        """
        if not layer_id:
            return True
        return self.layer_state.get(layer_id, True)

    def is_component_shown(self, component):
        """Checks the session visibility of a component (Show/Hide Component actions).

        Args:
            component (PickerComponent): Component.

        Returns:
            bool: True when shown. Components marked "Start Hidden" are hidden until shown.
        """
        return self.component_state.get(component.id, not component.start_hidden)

    def set_component_shown(self, component_id, shown):
        """Sets the session visibility of a component.

        Args:
            component_id (str): Component id.
            shown (bool): New visibility.
        """
        self.component_state[component_id] = bool(shown)

    # ------------------------------------------------------------------ Editing
    def begin_edit(self, label, component_ids=None, project_level=False, merge_key=""):
        """Starts an undoable edit.

        Args:
            label (str): Readable label.
            component_ids (list, optional): Components that will change.
            project_level (bool, optional): Project-level data will change.
            merge_key (str, optional): Merge key for continuous edits.
        """
        self.undo.begin(self.project, label, component_ids, project_level, merge_key)

    def end_edit(self, extra_component_ids=None):
        """Finishes an undoable edit.

        Args:
            extra_component_ids (list, optional): Components created during the edit.

        Returns:
            bool: True when the edit was recorded.
        """
        changed = self.undo.end(self.project, extra_component_ids)
        if changed:
            self.has_unsaved_binding_changes = True
            self.sync_layer_state()
        return changed

    def get_selected_elements(self):
        """Gets edit-selected stored elements that still exist.

        Returns:
            list: Tuples (PickerComponent, PickerElement) for local components only.
        """
        selected_items = []
        valid_keys = []
        for element_key in self.edit_selection:
            component_id, element_id = split_element_key(element_key)
            component = self.project.find_component(component_id)
            if not component:
                continue
            element = component.find_element(element_id)
            if not element:
                continue
            valid_keys.append(element_key)
            selected_items.append((component, element))
        self.edit_selection = valid_keys
        return selected_items

    def get_editable_selected_elements(self):
        """Gets edit-selected elements that belong to local components.

        Returns:
            list: Tuples (PickerComponent, PickerElement).
        """
        return [(component, element) for component, element in self.get_selected_elements() if component.is_editable()]

    def get_target_component(self):
        """Gets the local component that receives new elements.

        The selected component in the outliner wins, then the component of the first selected element,
        then the first local component of the current view.

        Returns:
            PickerComponent or None: Local component.
        """
        component = self.project.find_component(self.selected_component_id)
        if component and component.is_editable() and component.view == self.view_id:
            return component
        for selected_component, _ in self.get_selected_elements():
            if selected_component.is_editable():
                return selected_component
        return self.project.get_first_editable_component(view_id=self.view_id)


class ControlPickerModel:
    """State of the Control Picker tool."""

    def __init__(self, prefs=None):
        """Initializes the model.

        Args:
            prefs (object, optional): Preference storage (Prefs-like). None creates gt-tools preferences,
                False uses memory only.
        """
        if prefs is None:
            prefs = create_preferences()
        elif prefs is False:
            prefs = MemoryPrefs()
        self.prefs = prefs
        self.documents = []
        self.current_index = -1
        self.edit_mode = False
        self.element_clipboard = []
        self.style_clipboard = None
        self.action_clipboard = []

    # ------------------------------------------------------------------ Preferences
    def get_preference(self, key):
        """Gets a preference value with its default.

        Args:
            key (str): Preference key.

        Returns:
            object: Stored value or the default.
        """
        raw_preferences = self.prefs.get_raw_preferences()
        if key in raw_preferences:
            return copy.deepcopy(raw_preferences[key])
        return copy.deepcopy(constants.DEFAULT_PREFERENCES.get(key))

    def set_preference(self, key, value, save=True):
        """Sets a preference value.

        Args:
            key (str): Preference key.
            value (object): JSON-compatible value.
            save (bool, optional): Writes preferences to disk when True.
        """
        self.prefs.get_raw_preferences()[key] = copy.deepcopy(value)
        if save:
            self.save_preferences()

    def get_preferences(self):
        """Gets every visible preference with defaults applied.

        Returns:
            dict: Preferences.
        """
        return {
            key: self.get_preference(key)
            for key in constants.DEFAULT_PREFERENCES
            if key not in constants.INTERNAL_PREFERENCES
        }

    def set_preferences(self, values):
        """Sets several preferences and saves once.

        Args:
            values (dict): Preference values.
        """
        for key, value in (values or {}).items():
            self.set_preference(key, value, save=False)
        self.save_preferences()

    def reset_preferences(self):
        """Resets visible preferences to their defaults (recent files and similar internal data are kept)."""
        raw_preferences = self.prefs.get_raw_preferences()
        for key in list(raw_preferences):
            if key in constants.DEFAULT_PREFERENCES and key not in constants.INTERNAL_PREFERENCES:
                raw_preferences.pop(key)
        self.save_preferences()

    def save_preferences(self):
        """Writes preferences, ignoring storage errors."""
        try:
            self.prefs.save()
        except Exception as error:
            logger.warning(f"Unable to save control picker preferences. Issue: {error}")

    def get_recent_files(self):
        """Gets recent picker files that still exist.

        Returns:
            list: File paths, newest first.
        """
        return [path for path in self.get_preference(constants.PREF_RECENT_FILES) or [] if os.path.isfile(path)]

    def add_recent_file(self, file_path):
        """Adds a file to the recent list.

        Args:
            file_path (str): Picker file.
        """
        normalized_path = os.path.normpath(file_path)
        recent_files = [
            path for path in self.get_preference(constants.PREF_RECENT_FILES) or [] if path != normalized_path
        ]
        recent_files.insert(0, normalized_path)
        self.set_preference(constants.PREF_RECENT_FILES, recent_files[: constants.MAX_RECENT_FILES])
        self.set_preference(constants.PREF_LAST_DIRECTORY, os.path.dirname(normalized_path))

    # ------------------------------------------------------------------ Documents
    def get_current_document(self):
        """Gets the current document.

        Returns:
            PickerDocument or None: Current document.
        """
        if 0 <= self.current_index < len(self.documents):
            return self.documents[self.current_index]
        return None

    def set_current_index(self, index):
        """Sets the current document index (clamped).

        Args:
            index (int): Document index.
        """
        if not self.documents:
            self.current_index = -1
            return
        self.current_index = max(0, min(len(self.documents) - 1, int(index)))

    def add_document(self, document, make_current=True, replace_placeholder=False):
        """Adds a document.

        Args:
            document (PickerDocument): Document to add.
            make_current (bool, optional): Makes it current when True.
            replace_placeholder (bool, optional): Removes untouched empty "Untitled" documents first, so opening
                a picker does not leave an extra empty tab.

        Returns:
            PickerDocument: Added document.
        """
        if replace_placeholder:
            self.remove_unused_placeholders()
        self.documents.append(document)
        if make_current or self.current_index < 0:
            self.current_index = len(self.documents) - 1
        return document

    def remove_unused_placeholders(self):
        """Removes untouched, empty, unsaved documents (see PickerDocument.is_unused_placeholder).

        Returns:
            int: Number of removed documents.
        """
        current_document = self.get_current_document()
        kept_documents = [document for document in self.documents if not document.is_unused_placeholder()]
        removed_count = len(self.documents) - len(kept_documents)
        if not removed_count:
            return 0
        self.documents = kept_documents
        if current_document in kept_documents:
            self.current_index = kept_documents.index(current_document)
        else:
            self.current_index = len(kept_documents) - 1
        return removed_count

    def remove_document(self, index):
        """Removes a document.

        Args:
            index (int): Document index.

        Returns:
            PickerDocument or None: Removed document.
        """
        if not 0 <= index < len(self.documents):
            return None
        document = self.documents.pop(index)
        if self.current_index >= len(self.documents):
            self.current_index = len(self.documents) - 1
        return document

    def find_document_by_project_id(self, project_id):
        """Finds an open document by project id.

        Args:
            project_id (str): Project id.

        Returns:
            PickerDocument or None: Document.
        """
        for document in self.documents:
            if project_id in document.get_project_ids():
                return document
        return None

    def find_document_by_file(self, file_path):
        """Finds an open document by file path.

        Args:
            file_path (str): Picker file path.

        Returns:
            PickerDocument or None: Document.
        """
        normalized_path = os.path.normcase(os.path.normpath(file_path))
        for document in self.documents:
            if document.project.file_path and os.path.normcase(document.project.file_path) == normalized_path:
                return document
        return None

    def create_document(self, project=None, source=constants.SOURCE_NEW):
        """Creates a document (not added to the model).

        Args:
            project (PickerProject, optional): Project. A new project is created when None.
            source (str, optional): Document source.

        Returns:
            PickerDocument: New document.
        """
        project = project or PickerProject(name=constants.UNTITLED_NAME)
        return PickerDocument(project, source=source, undo_limit=self.get_preference(constants.PREF_UNDO_LIMIT))

    def read_document(self, file_path, scene_context=None):
        """Reads a picker file into a new document (not added to the model).

        Args:
            file_path (str): Picker file.
            scene_context (dict, optional): Scene info used to resolve linked components.

        Returns:
            PickerDocument: New document. ``load_messages`` lists linked components that failed to load.
        """
        project = picker_serialization.read_project_file(file_path, scene_context=scene_context)
        document = self.create_document(project, source=constants.SOURCE_FILE)
        document.load_messages = [
            f'"{component.name}": {component.load_error}' for component in project.components if component.load_error
        ]
        return document

    def get_dirty_documents(self):
        """Gets documents with unsaved changes.

        Returns:
            list: PickerDocument objects.
        """
        return [document for document in self.documents if document.is_dirty()]

    # ------------------------------------------------------------------ Variables
    def build_variables(self, document, scene_context=None, component=None, evaluate_queries=True):
        """Builds variables for a document.

        Args:
            document (PickerDocument): Document.
            scene_context (dict, optional): Scene information.
            component (PickerComponent, optional): Linked component owning a value.
            evaluate_queries (bool, optional): Evaluates Python query variables.

        Returns:
            dict: Variable values.
        """
        return picker_variables.build_variables(
            project=document.project,
            scene_context=scene_context,
            namespace=document.active_namespace,
            component=component,
            evaluate_queries=evaluate_queries,
        )

    # ------------------------------------------------------------------ Display helpers
    def get_highlighted_keys(self, document, selected_names_by_namespace):
        """Gets displayed elements whose targets are all selected in Maya.

        Args:
            document (PickerDocument): Document.
            selected_names_by_namespace (dict): Namespace -> set of selected short names.

        Returns:
            set: Element keys.
        """
        highlighted_keys = set()
        namespaces = document.get_namespaces()
        for component, element in document.project.iter_effective_elements(view_id=document.view_id):
            if not element.targets:
                continue
            for namespace in namespaces:
                selected_names = selected_names_by_namespace.get(namespace) or set()
                if all(target.split("|")[-1] in selected_names for target in element.targets):
                    highlighted_keys.add(make_element_key(component.id, element.id))
                    break
        return highlighted_keys

    def get_filtered_keys(self, document, search_text):
        """Gets displayed elements matching a search text (name, label or targets).

        Args:
            document (PickerDocument): Document.
            search_text (str): Case-insensitive text. Empty matches nothing.

        Returns:
            set or None: Matching element keys, or None when the filter is empty.
        """
        search_text = str(search_text or "").strip().lower()
        if not search_text:
            return None
        matching_keys = set()
        for component, element in document.project.iter_effective_elements(view_id=document.view_id):
            searchable_values = [element.name, str(element.text.get("content") or "")] + list(element.targets)
            if any(search_text in str(value).lower() for value in searchable_values):
                matching_keys.add(make_element_key(component.id, element.id))
        return matching_keys

    def get_namespace_for_node(self, document, node_namespace):
        """Gets the rig instance namespace matching a selected node namespace.

        Args:
            document (PickerDocument): Document.
            node_namespace (str): Namespace of a selected node.

        Returns:
            str or None: Instance namespace, or None when no instance matches.
        """
        for instance in document.instances:
            if instance.namespace == node_namespace:
                return instance.namespace
        return None

    # ------------------------------------------------------------------ Clipboards
    def copy_elements(self, elements):
        """Copies elements to the internal clipboard.

        Args:
            elements (list): PickerElement objects.
        """
        self.element_clipboard = [element.to_dict() for element in elements]

    def get_clipboard_elements(self, offset=0.0):
        """Builds new elements from the clipboard with fresh ids (parents remapped inside the pasted set).

        Args:
            offset (float, optional): Position offset applied to every pasted element.

        Returns:
            list: PickerElement objects.
        """
        pasted_elements = []
        id_map = {}
        for element_data in self.element_clipboard:
            element = PickerElement.from_dict(element_data).duplicate()
            id_map[element_data.get("id")] = element.id
            element.geometry["x"] = float(element.geometry.get("x", 0.0)) + offset
            element.geometry["y"] = float(element.geometry.get("y", 0.0)) + offset
            pasted_elements.append(element)
        for element in pasted_elements:
            element.parent = id_map.get(element.parent, "")
        return pasted_elements

    def copy_style(self, element):
        """Copies an element's settings for "Paste Style".

        Args:
            element (PickerElement): Source element.
        """
        self.style_clipboard = element.to_dict()

    def build_style_values(self, sections):
        """Gets values to paste for the chosen sections.

        Args:
            sections (list): Section keys (see STYLE_SECTIONS).

        Returns:
            dict: Attribute or "section.key" paths mapped to values.
        """
        if not self.style_clipboard:
            return {}
        values = {}
        for section in sections:
            if section == "geometry":
                geometry = self.style_clipboard.get("geometry") or {}
                values["geometry.width"] = geometry.get("width")
                values["geometry.height"] = geometry.get("height")
            elif section in ("shape", "style", "text", "image"):
                for key, value in (self.style_clipboard.get(section) or {}).items():
                    values[f"{section}.{key}"] = value
            elif section in ("targets", "layer"):
                values[section] = self.style_clipboard.get(section)
            elif section == "actions":
                values["actions"] = self.style_clipboard.get("actions") or []
        return values
