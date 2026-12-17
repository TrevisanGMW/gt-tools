"""
Control Picker Canvas

The drawing surface of the Control Picker: a QGraphicsView that shows picker elements and turns mouse input
into signals. It never touches Maya or the picker data directly; the controller listens to the signals.

Animator mode: click/rubber-band selection, double-click, right-click menus, pan and zoom.
Edit mode: selection, drag to move, handles to resize, rubber band, snapping.
"""

from gt.core.control_picker import picker_constants as core_constants
from gt.core.control_picker import picker_geometry
from gt.tools.control_picker import control_picker_constants as constants
from gt.ui.color_swatch_button import hex_to_qcolor
import gt.ui.qt_import as ui_qt

QtCore = ui_qt.QtCore
QtGui = ui_qt.QtGui
QtWidgets = ui_qt.QtWidgets

DRAG_THRESHOLD = 4
HANDLE_NAMES = ["top_left", "top", "top_right", "right", "bottom_right", "bottom", "bottom_left", "left"]


def get_event_position(event):
    """Gets a mouse or wheel event position in widget coordinates (PySide2 and PySide6).

    Args:
        event (QEvent): Mouse or wheel event.

    Returns:
        QPoint: Position.
    """
    if hasattr(event, "position"):
        return event.position().toPoint()
    return event.pos()


def get_event_position_f(event):
    """Gets a mouse event position with sub-pixel precision (PySide2 and PySide6).

    Args:
        event (QEvent): Mouse event.

    Returns:
        QPointF: Position in widget coordinates.
    """
    if hasattr(event, "position"):
        return QtCore.QPointF(event.position())
    if hasattr(event, "localPos"):
        return QtCore.QPointF(event.localPos())
    return QtCore.QPointF(event.pos())


def get_modifiers(event=None):
    """Gets pressed modifiers as a dictionary.

    Args:
        event (QEvent, optional): Event providing modifiers. Uses the application state when None.

    Returns:
        dict: {"shift": bool, "ctrl": bool, "alt": bool}
    """
    modifiers = event.modifiers() if event is not None else QtWidgets.QApplication.keyboardModifiers()
    keyboard_modifier = QtCore.Qt.KeyboardModifier
    return {
        "shift": bool(modifiers & keyboard_modifier.ShiftModifier),
        "ctrl": bool(modifiers & keyboard_modifier.ControlModifier),
        "alt": bool(modifiers & keyboard_modifier.AltModifier),
    }


def adjust_color(color, factor, lighten=True):
    """Lightens or darkens a color, keeping alpha.

    Args:
        color (QColor): Base color.
        factor (int): Qt lighter/darker factor (100 = unchanged).
        lighten (bool, optional): Lightens when True, darkens otherwise.

    Returns:
        QColor: Adjusted color.
    """
    adjusted_color = color.lighter(factor) if lighten else color.darker(factor)
    if color.value() < 30 and lighten:
        adjusted_color = QtGui.QColor(70, 70, 70, color.alpha())
    adjusted_color.setAlpha(color.alpha())
    return adjusted_color


def build_render_style(project, element, image_loader=None):
    """Resolves element colors and images into a render style.

    Args:
        project (PickerProject): Project (palette).
        element (PickerElement): Element to draw.
        image_loader (callable, optional): Function ``(path) -> QPixmap or None``.

    Returns:
        dict: Colors (QColor), widths and the optional image pixmap.
    """
    style = element.style
    fill_color = hex_to_qcolor(project.resolve_color(style.get("fill")))
    border_color = hex_to_qcolor(project.resolve_color(style.get("border")))
    hover_override = style.get("hover_fill")
    selected_override = style.get("selected_fill")
    selected_border_override = style.get("selected_border")
    hover_color = hex_to_qcolor(project.resolve_color(hover_override)) if hover_override else None
    if hover_color is None:
        hover_color = adjust_color(fill_color, core_constants.HOVER_LIGHTEN_FACTOR)
    selected_color = hex_to_qcolor(project.resolve_color(selected_override)) if selected_override else None
    if selected_color is None:
        selected_color = adjust_color(fill_color, 150)
    selected_border = (
        hex_to_qcolor(project.resolve_color(selected_border_override))
        if selected_border_override
        else hex_to_qcolor(core_constants.SELECTED_BORDER_COLOR)
    )
    text_color = hex_to_qcolor(project.resolve_color(element.text.get("color"), fallback="#1A1A1AFF"))
    image_pixmap = None
    if element.image.get("path") and image_loader:
        image_pixmap = image_loader(element.image.get("path"))
    return {
        "fill": fill_color,
        "border": border_color,
        "border_width": float(style.get("border_width") or 0.0),
        "hover": hover_color,
        "pressed": adjust_color(fill_color, core_constants.PRESSED_DARKEN_FACTOR, lighten=False),
        "selected": selected_color,
        "selected_border": selected_border,
        "text": text_color,
        "opacity": max(0.0, min(1.0, float(style.get("opacity", 1.0)))),
        "image": image_pixmap,
    }


def build_element_path(element, width, height):
    """Builds the local QPainterPath of an element centered on the origin.

    Args:
        element (PickerElement): Element.
        width (float): Width.
        height (float): Height.

    Returns:
        QPainterPath: Shape path.
    """
    painter_path = QtGui.QPainterPath()
    rect = QtCore.QRectF(-width / 2.0, -height / 2.0, width, height)
    shape_type = element.shape.get("type", core_constants.SHAPE_RECT)
    if shape_type == core_constants.SHAPE_ELLIPSE:
        painter_path.addEllipse(rect)
    elif shape_type == core_constants.SHAPE_ROUNDED:
        radius = max(0.0, min(float(element.shape.get("radius", 4.0)), width / 2.0, height / 2.0))
        painter_path.addRoundedRect(rect, radius, radius)
    elif shape_type == core_constants.SHAPE_PATH and element.shape.get("subpaths"):
        painter_path.setFillRule(QtCore.Qt.FillRule.OddEvenFill)
        for subpath in element.shape.get("subpaths") or []:
            if len(subpath) < 2:
                continue
            polygon = QtGui.QPolygonF([QtCore.QPointF(point[0] * width, point[1] * height) for point in subpath])
            painter_path.addPolygon(polygon)
            painter_path.closeSubpath()
    else:
        painter_path.addRect(rect)
    return painter_path


class ElementItem(QtWidgets.QGraphicsItem):
    """Graphics item drawing one picker element."""

    def __init__(self, element_key, element, render_style, editable=True, linked=False):
        """Initializes the item.

        Args:
            element_key (str): Element key (component and element ids).
            element (PickerElement): Displayed element (effective copy).
            render_style (dict): Style from ``build_render_style``.
            editable (bool, optional): Whether the element can be moved in edit mode.
            linked (bool, optional): Whether it belongs to a linked component.
        """
        super().__init__()
        self.element_key = element_key
        self.element = element
        self.render_style = render_style
        self.editable = editable
        self.linked = linked
        self.hovered = False
        self.pressed = False
        self.highlighted = False
        self.edit_selected = False
        self.missing = False
        self.dimmed = False
        self.edit_mode = False
        self.width = float(element.geometry.get("width", 30.0))
        self.height = float(element.geometry.get("height", 30.0))
        self.painter_path = QtGui.QPainterPath()
        self.pinned = element.geometry.get("pinned") or ""
        if self.pinned:
            self.setFlag(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self.setAcceptHoverEvents(False)
        self.set_size(self.width, self.height)
        if not self.pinned:
            self.setPos(float(element.geometry.get("x", 0.0)), float(element.geometry.get("y", 0.0)))

    def is_interactive(self):
        """Checks whether the element reacts to clicks in animator mode.

        Returns:
            bool: True for interactive, visible elements.
        """
        return bool(self.element.interactive) and self.isVisible()

    def set_size(self, width, height):
        """Changes the drawn size (used for live resize previews).

        Args:
            width (float): Width.
            height (float): Height.
        """
        self.prepareGeometryChange()
        self.width = max(core_constants.MINIMUM_ELEMENT_SIZE, float(width))
        self.height = max(core_constants.MINIMUM_ELEMENT_SIZE, float(height))
        self.painter_path = build_element_path(self.element, self.width, self.height)

    def boundingRect(self):
        """Gets the bounding rectangle, including border and selection outline.

        Returns:
            QRectF: Bounds.
        """
        margin = self.render_style.get("border_width", 1.0) + 4.0
        return self.painter_path.boundingRect().adjusted(-margin, -margin, margin, margin)

    def shape(self):
        """Gets the hit-test shape.

        Returns:
            QPainterPath: Shape path.
        """
        return self.painter_path

    def get_scene_rect(self):
        """Gets the element rectangle in scene coordinates.

        Returns:
            QRectF: Rectangle.
        """
        return self.mapRectToScene(QtCore.QRectF(-self.width / 2.0, -self.height / 2.0, self.width, self.height))

    def paint(self, painter, option, widget=None):
        """Paints the element.

        Args:
            painter (QPainter): Painter.
            option (QStyleOptionGraphicsItem): Style option.
            widget (QWidget, optional): Target widget.
        """
        render_style = self.render_style
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)
        opacity = render_style.get("opacity", 1.0)
        if self.dimmed:
            opacity *= constants.DIMMED_OPACITY
        painter.setOpacity(opacity)
        fill_color = render_style["fill"]
        if self.pressed:
            fill_color = render_style["pressed"]
        elif self.highlighted:
            fill_color = render_style["selected"]
        elif self.hovered and self.element.interactive:
            fill_color = render_style["hover"]
        painter.fillPath(self.painter_path, fill_color)
        self.paint_image(painter)
        self.paint_text(painter)
        if self.missing and not self.edit_mode:
            self.paint_missing(painter)
        border_width = render_style.get("border_width", 0.0)
        border_color = render_style["border"]
        if self.highlighted:
            border_color = render_style["selected_border"]
            border_width = max(border_width, 1.0) + 1.0
        elif self.hovered and self.element.interactive:
            border_width = border_width * 1.25 if border_width else 0.0
        if border_width > 0 and border_color.alpha() > 0:
            pen = QtGui.QPen(border_color, border_width)
            pen.setCosmetic(False)
            pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
            painter.strokePath(self.painter_path, pen)
        painter.setOpacity(1.0)
        if self.edit_mode:
            self.paint_edit_overlay(painter)

    def paint_image(self, painter):
        """Paints the element image clipped to its shape.

        Args:
            painter (QPainter): Painter.
        """
        pixmap = self.render_style.get("image")
        if pixmap is None or pixmap.isNull():
            return
        target_rect = QtCore.QRectF(-self.width / 2.0, -self.height / 2.0, self.width, self.height)
        source_rect = QtCore.QRectF(pixmap.rect())
        mode = self.element.image.get("mode", core_constants.IMAGE_FIT)
        if mode == core_constants.IMAGE_FIT:
            scale = min(target_rect.width() / source_rect.width(), target_rect.height() / source_rect.height())
            fitted_size = QtCore.QSizeF(source_rect.width() * scale, source_rect.height() * scale)
            target_rect = QtCore.QRectF(
                -fitted_size.width() / 2.0, -fitted_size.height() / 2.0, fitted_size.width(), fitted_size.height()
            )
        elif mode == core_constants.IMAGE_FILL:
            scale = max(target_rect.width() / source_rect.width(), target_rect.height() / source_rect.height())
            cropped_width = target_rect.width() / scale
            cropped_height = target_rect.height() / scale
            source_rect = QtCore.QRectF(
                (source_rect.width() - cropped_width) / 2.0,
                (source_rect.height() - cropped_height) / 2.0,
                cropped_width,
                cropped_height,
            )
        painter.save()
        painter.setClipPath(self.painter_path)
        painter.setOpacity(painter.opacity() * float(self.element.image.get("opacity", 1.0)))
        painter.drawPixmap(target_rect, pixmap, source_rect)
        painter.restore()

    def paint_text(self, painter):
        """Paints the element label.

        Args:
            painter (QPainter): Painter.
        """
        text_content = str(self.element.text.get("content") or "")
        if not text_content:
            return
        font = QtGui.QFont()
        font.setPixelSize(max(1, int(round(float(self.element.text.get("size", 12))))))
        font.setBold(bool(self.element.text.get("bold")))
        font.setItalic(bool(self.element.text.get("italic")))
        painter.setFont(font)
        painter.setPen(self.render_style["text"])
        text_rect = QtCore.QRectF(-self.width / 2.0, -self.height / 2.0, self.width, self.height)
        if self.element.shape.get("type") == core_constants.SHAPE_ELLIPSE:
            text_rect = QtCore.QRectF(-self.width * 0.35, -self.height * 0.35, self.width * 0.7, self.height * 0.7)
        text_rect = text_rect.adjusted(2, 1, -2, -1)
        alignment_flag = QtCore.Qt.AlignmentFlag
        horizontal = {"left": alignment_flag.AlignLeft, "right": alignment_flag.AlignRight}.get(
            self.element.text.get("halign"), alignment_flag.AlignHCenter
        )
        vertical = {"top": alignment_flag.AlignTop, "bottom": alignment_flag.AlignBottom}.get(
            self.element.text.get("valign"), alignment_flag.AlignVCenter
        )
        painter.drawText(text_rect, horizontal | vertical | QtCore.Qt.TextFlag.TextWordWrap, text_content)

    def paint_missing(self, painter):
        """Paints a hatch over elements whose targets are missing in the active rig.

        Args:
            painter (QPainter): Painter.
        """
        painter.save()
        painter.setClipPath(self.painter_path)
        brush = QtGui.QBrush(QtGui.QColor(*constants.MISSING_TARGET_COLOR), QtCore.Qt.BrushStyle.BDiagPattern)
        painter.fillPath(self.painter_path, brush)
        painter.restore()

    def paint_edit_overlay(self, painter):
        """Paints edit-mode outlines (selection and linked/read-only marker).

        Args:
            painter (QPainter): Painter.
        """
        rect = QtCore.QRectF(-self.width / 2.0, -self.height / 2.0, self.width, self.height)
        if self.edit_selected:
            pen = QtGui.QPen(hex_to_qcolor(constants.EDIT_SELECTION_COLOR), 0)
            pen.setCosmetic(True)
            pen.setWidthF(1.5)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawRect(rect.adjusted(-2, -2, 2, 2))
        elif self.linked:
            pen = QtGui.QPen(QtGui.QColor(*constants.LINKED_OUTLINE_COLOR), 0)
            pen.setCosmetic(True)
            pen.setStyle(QtCore.Qt.PenStyle.DotLine)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawRect(rect.adjusted(-1, -1, 1, 1))


class PickerCanvas(QtWidgets.QGraphicsView):
    """Picker drawing surface with animator and edit interactions."""

    element_clicked = QtCore.Signal(object, object)
    element_double_clicked = QtCore.Signal(object, object)
    area_selected = QtCore.Signal(object, object)
    empty_clicked = QtCore.Signal(object)
    context_menu_requested = QtCore.Signal(object, object, object)
    edit_selection_changed = QtCore.Signal(object)
    elements_moved = QtCore.Signal(object, float, float, float, float)
    elements_resized = QtCore.Signal(object)
    view_changed = QtCore.Signal()
    mouse_left = QtCore.Signal()

    def __init__(self, parent=None):
        """Initializes the canvas.

        Args:
            parent (QWidget, optional): Parent widget.
        """
        self.graphics_scene = QtWidgets.QGraphicsScene()
        super().__init__(self.graphics_scene, parent)
        self.items_by_key = {}
        self.placeholder_text = ""
        self.edit_mode = False
        self.edit_selection = []
        self.background_color = hex_to_qcolor(core_constants.DEFAULT_VIEW_BACKGROUND)
        self.zoom_locked = False
        self.show_grid = True
        self.snap_enabled = True
        self.snap_step = 5.0
        self.zoom_sensitivity = 1.0
        self.hierarchy_lines = []
        self.is_auto_framing = False
        self.frame_on_resize = False
        self.crosshair_enabled = False
        self.safe_frame_enabled = False
        self.safe_frame_size = (600.0, 800.0)
        self.mirror_axis = 0.0
        self._crosshair_position = None
        self._interaction = None
        self._press_position = None
        self._press_item = None
        self._last_position = None
        self._pan_remainder = (0.0, 0.0)
        self._last_precise_position = None
        self._rubber_band_rect = None
        self._hover_item = None
        self._move_origins = {}
        self._resize_data = None
        self.setRenderHints(QtGui.QPainter.RenderHint.Antialiasing | QtGui.QPainter.RenderHint.TextAntialiasing)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QtWidgets.QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QtWidgets.QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setDragMode(QtWidgets.QGraphicsView.DragMode.NoDrag)
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setMinimumSize(120, 120)
        self.graphics_scene.setSceneRect(-100000, -100000, 200000, 200000)
        self.centerOn(0, 0)

    # ------------------------------------------------------------------ Content
    def clear_elements(self):
        """Removes every element item."""
        self._hover_item = None
        self._press_item = None
        for item in list(self.items_by_key.values()):
            self.graphics_scene.removeItem(item)
        self.items_by_key = {}

    def set_elements(self, element_entries):
        """Replaces every element item.

        Args:
            element_entries (list): Dictionaries {"key", "element", "style", "editable", "linked", "visible"}.
        """
        self.clear_elements()
        for z_index, entry in enumerate(element_entries):
            item = ElementItem(
                entry["key"],
                entry["element"],
                entry["style"],
                editable=entry.get("editable", True),
                linked=entry.get("linked", False),
            )
            item.setZValue(z_index)
            item.setVisible(entry.get("visible", True))
            item.edit_mode = self.edit_mode
            item.edit_selected = entry["key"] in self.edit_selection
            self.graphics_scene.addItem(item)
            self.items_by_key[entry["key"]] = item
        self.update_pinned_items()
        self.viewport().update()

    def set_placeholder_text(self, text):
        """Sets a hint drawn in the middle of the canvas while it has no elements.

        Args:
            text (str): Hint text. Empty to hide it.
        """
        self.placeholder_text = str(text or "")
        self.viewport().update()

    def set_edit_mode(self, enabled):
        """Switches edit mode.

        Args:
            enabled (bool): Edit mode state.
        """
        self.edit_mode = bool(enabled)
        for item in self.items_by_key.values():
            item.edit_mode = self.edit_mode
            item.pressed = False
            item.hovered = False
        self.viewport().update()

    def set_edit_selection(self, keys, emit=False):
        """Sets the edit selection.

        Args:
            keys (list): Element keys.
            emit (bool, optional): Emits edit_selection_changed when True.
        """
        self.edit_selection = [key for key in keys if key in self.items_by_key]
        for key, item in self.items_by_key.items():
            item.edit_selected = key in self.edit_selection
            item.update()
        self.viewport().update()
        if emit:
            self.edit_selection_changed.emit(list(self.edit_selection))

    def set_highlighted(self, keys):
        """Highlights elements whose targets are selected in Maya.

        Args:
            keys (set): Element keys.
        """
        for key, item in self.items_by_key.items():
            highlighted = key in keys
            if item.highlighted != highlighted:
                item.highlighted = highlighted
                item.update()

    def set_missing(self, keys):
        """Marks elements with targets missing in the active rig.

        Args:
            keys (set): Element keys.
        """
        for key, item in self.items_by_key.items():
            missing = key in keys
            if item.missing != missing:
                item.missing = missing
                item.update()

    def set_dimmed(self, matching_keys):
        """Dims elements that do not match a search filter.

        Args:
            matching_keys (set or None): Keys to keep bright. None removes dimming.
        """
        for key, item in self.items_by_key.items():
            dimmed = matching_keys is not None and key not in matching_keys
            if item.dimmed != dimmed:
                item.dimmed = dimmed
                item.update()

    def set_view_settings(self, background=None, zoom_locked=None):
        """Applies view settings.

        Args:
            background (str, optional): Background hex color.
            zoom_locked (bool, optional): Disables zooming when True.
        """
        if background is not None:
            self.background_color = hex_to_qcolor(background)
        if zoom_locked is not None:
            self.zoom_locked = bool(zoom_locked)
            if self.zoom_locked:
                self.set_zoom(1.0)
        self.resetCachedContent()
        self.viewport().update()

    def set_display_options(self, show_grid=None, snap_enabled=None, snap_step=None, zoom_sensitivity=None):
        """Applies display options.

        Args:
            show_grid (bool, optional): Shows the grid in edit mode.
            snap_enabled (bool, optional): Snaps moves to the grid.
            snap_step (float, optional): Grid step.
            zoom_sensitivity (float, optional): Wheel zoom multiplier.
        """
        if show_grid is not None:
            self.show_grid = bool(show_grid)
        if snap_enabled is not None:
            self.snap_enabled = bool(snap_enabled)
        if snap_step is not None:
            self.snap_step = max(0.5, float(snap_step))
        if zoom_sensitivity is not None:
            self.zoom_sensitivity = max(0.1, float(zoom_sensitivity))
        self.resetCachedContent()
        self.viewport().update()

    def set_crosshair_enabled(self, enabled):
        """Shows or hides the coordinates crosshair (edit mode only).

        Args:
            enabled (bool): State.
        """
        self.crosshair_enabled = bool(enabled)
        if not self.crosshair_enabled:
            self._crosshair_position = None
        self.viewport().update()

    def set_mirror_axis(self, axis_x):
        """Sets the mirror axis drawn while the crosshair is on.

        Args:
            axis_x (float): Canvas X of the mirror line.
        """
        self.mirror_axis = float(axis_x or 0.0)
        self.viewport().update()

    def set_safe_frame_enabled(self, enabled):
        """Shows or hides the safe frame guide (edit mode only).

        Args:
            enabled (bool): State.
        """
        self.safe_frame_enabled = bool(enabled)
        self.viewport().update()

    def set_safe_frame_size(self, size):
        """Sets the safe frame size (centered on the canvas origin).

        Args:
            size (dict or tuple): {"width", "height"} or (width, height).
        """
        if isinstance(size, dict):
            size = (size.get("width", 0.0), size.get("height", 0.0))
        self.safe_frame_size = (max(1.0, float(size[0] or 0.0)), max(1.0, float(size[1] or 0.0)))
        self.viewport().update()

    def is_safe_frame_active(self):
        """Checks whether the safe frame is drawn.

        Returns:
            bool: True in edit mode with the safe frame on.
        """
        return self.safe_frame_enabled and self.edit_mode

    def get_safe_frame_rect(self):
        """Gets the safe frame rectangle in canvas coordinates.

        Returns:
            QRectF: Rectangle centered on (0, 0).
        """
        width, height = self.safe_frame_size
        return QtCore.QRectF(-width / 2.0, -height / 2.0, width, height)

    def get_crosshair_position(self, view_position):
        """Gets the canvas position used by the crosshair (snapped to the grid when snapping is on).

        Args:
            view_position (QPoint): Viewport position.

        Returns:
            QPointF: Canvas position.
        """
        scene_point = self.mapToScene(view_position)
        if self.snap_enabled:
            return QtCore.QPointF(self.snap(scene_point.x()), self.snap(scene_point.y()))
        return QtCore.QPointF(round(scene_point.x(), 1), round(scene_point.y(), 1))

    def is_crosshair_active(self):
        """Checks whether the crosshair is drawn.

        Returns:
            bool: True in edit mode with the crosshair on.
        """
        return self.crosshair_enabled and self.edit_mode

    def set_hierarchy_lines(self, lines):
        """Sets parent/child lines drawn behind elements.

        Args:
            lines (list): (parent key, child key) tuples. Empty hides the lines.
        """
        self.hierarchy_lines = list(lines or [])
        self.viewport().update()

    # ------------------------------------------------------------------ View helpers
    def get_zoom(self):
        """Gets the current zoom factor.

        Returns:
            float: Zoom.
        """
        return self.transform().m11()

    def set_zoom(self, zoom, anchor_view_position=None):
        """Sets the zoom, keeping a viewport point fixed.

        Args:
            zoom (float): New zoom factor.
            anchor_view_position (QPoint, optional): Viewport point kept under the cursor. Center when None.
        """
        zoom = max(constants.ZOOM_MINIMUM, min(constants.ZOOM_MAXIMUM, float(zoom)))
        if anchor_view_position is None:
            anchor_view_position = self.viewport().rect().center()
        scene_anchor = self.mapToScene(anchor_view_position)
        self.setTransform(QtGui.QTransform.fromScale(zoom, zoom))
        delta = self.mapToScene(anchor_view_position) - scene_anchor
        self.translate_view(-delta.x(), -delta.y())
        self.update_pinned_items()
        self.view_changed.emit()

    def translate_view(self, delta_x, delta_y):
        """Pans the view by a scene-space delta.

        Args:
            delta_x (float): Scene delta X.
            delta_y (float): Scene delta Y.
        """
        zoom = self.get_zoom() or 1.0
        self.pan_view_pixels(delta_x * zoom, delta_y * zoom)

    def pan_view_pixels(self, delta_x, delta_y):
        """Pans the view by a viewport-pixel delta (content follows the delta).

        Moves the hidden scroll bars directly. Fractions of a pixel are carried over to the next call, so
        small mouse steps (high-DPI displays, remote desktops) pan evenly in every direction. Using
        centerOn() here rounds the center each call, which drifts and can block 1-pixel moves.

        Args:
            delta_x (float): Viewport delta X in pixels.
            delta_y (float): Viewport delta Y in pixels.
        """
        remainder_x, remainder_y = self._pan_remainder
        total_x = remainder_x + delta_x
        total_y = remainder_y + delta_y
        step_x = int(round(total_x))
        step_y = int(round(total_y))
        self._pan_remainder = (total_x - step_x, total_y - step_y)
        if step_x:
            horizontal_bar = self.horizontalScrollBar()
            horizontal_bar.setValue(horizontal_bar.value() - step_x)
        if step_y:
            vertical_bar = self.verticalScrollBar()
            vertical_bar.setValue(vertical_bar.value() - step_y)

    def get_view_center(self):
        """Gets the scene position at the center of the view.

        Returns:
            list: [x, y].
        """
        center = self.mapToScene(self.viewport().rect().center())
        return [center.x(), center.y()]

    def frame_rect(self, rect):
        """Frames a scene rectangle.

        Args:
            rect (QRectF): Scene rectangle.
        """
        if rect is None or rect.isNull():
            self.set_zoom(1.0)
            self.centerOn(0, 0)
            self.update_pinned_items()
            return
        if self.zoom_locked:
            self.centerOn(rect.center())
            self.update_pinned_items()
            self.view_changed.emit()
            return
        margin = max(rect.width(), rect.height()) * constants.FRAME_MARGIN + 10
        rect = rect.adjusted(-margin, -margin, margin, margin)
        viewport_rect = self.viewport().rect()
        zoom = min(viewport_rect.width() / max(rect.width(), 1.0), viewport_rect.height() / max(rect.height(), 1.0))
        self.setTransform(QtGui.QTransform.fromScale(1, 1))
        self.set_zoom(zoom)
        self.centerOn(rect.center())
        self.update_pinned_items()
        self.view_changed.emit()

    def get_items_rect(self, keys=None):
        """Gets the union rectangle of items (pinned items are ignored).

        Args:
            keys (list, optional): Keys to include. Visible items when None. Background images are ignored when
                other items exist.

        Returns:
            QRectF or None: Union rectangle.
        """
        candidate_items = [
            item
            for key, item in self.items_by_key.items()
            if item.isVisible() and not item.pinned and (keys is None or key in keys)
        ]
        if keys is None:
            interactive_items = [item for item in candidate_items if item.element.interactive]
            candidate_items = interactive_items or candidate_items
        union_rect = None
        for item in candidate_items:
            item_rect = item.get_scene_rect()
            union_rect = item_rect if union_rect is None else union_rect.united(item_rect)
        return union_rect

    def frame_all(self):
        """Frames every visible element."""
        self.frame_rect(self.get_items_rect())

    def request_frame_all(self):
        """Frames everything now and keeps it framed while the window settles.

        A docked window often gets its final size after the picker loads, which left the picker off-center.
        Until the user pans or zooms, every resize frames the picker again. Delayed passes cover windows that
        finish their layout later (floating or maximized windows on another screen).
        """
        self.is_auto_framing = True
        self.frame_all()
        for delay in constants.AUTO_FRAME_DELAYS:
            QtCore.QTimer.singleShot(delay, self.frame_if_auto)

    def frame_if_auto(self):
        """Frames everything when automatic framing is still active."""
        try:
            if self.is_auto_framing and self.isVisible():
                self.frame_all()
        except RuntimeError:
            return  # The canvas was deleted before a delayed frame.

    def set_frame_on_resize(self, enabled):
        """Frames the picker again every time the window changes size ("Frame on Window Resize").

        Docking, undocking and maximizing are resizes too. Zooming and panning still work until the next resize.
        Edit Mode is never forced.

        Args:
            enabled (bool): State.
        """
        self.frame_on_resize = bool(enabled)
        self.frame_if_resize_framing()

    def is_frame_on_resize_active(self):
        """Checks whether "Frame on Window Resize" applies now (outside Edit Mode).

        Returns:
            bool: True when the picker must stay framed.
        """
        return self.frame_on_resize and not self.edit_mode

    def frame_if_resize_framing(self):
        """Frames everything when "Frame on Window Resize" applies."""
        try:
            if self.is_frame_on_resize_active() and self.isVisible():
                self.frame_all()
        except RuntimeError:
            return  # The canvas was deleted before a delayed frame.

    def stop_auto_framing(self):
        """Stops automatic framing (the user navigated)."""
        self.is_auto_framing = False

    def frame_selection(self, keys):
        """Frames specific elements, or everything when nothing is given.

        Args:
            keys (list): Element keys.
        """
        self.stop_auto_framing()
        rect = self.get_items_rect(keys) if keys else None
        self.frame_rect(rect or self.get_items_rect())

    def update_pinned_items(self):
        """Repositions pinned items relative to their viewport corner."""
        viewport_rect = self.viewport().rect()
        for item in self.items_by_key.values():
            if not item.pinned:
                continue
            offset_x = float(item.element.geometry.get("x", 0.0))
            offset_y = float(item.element.geometry.get("y", 0.0))
            anchor_x = viewport_rect.right() if "right" in item.pinned else viewport_rect.left()
            anchor_y = viewport_rect.bottom() if "bottom" in item.pinned else viewport_rect.top()
            item.setPos(self.mapToScene(QtCore.QPoint(int(anchor_x + offset_x), int(anchor_y + offset_y))))

    def scene_position(self, event):
        """Gets an event position in scene coordinates.

        Args:
            event (QEvent): Mouse event.

        Returns:
            QPointF: Scene position.
        """
        return self.mapToScene(get_event_position(event))

    def get_item_at(self, view_position, interactive_only=True):
        """Gets the top element item under a viewport position.

        Args:
            view_position (QPoint): Viewport position.
            interactive_only (bool, optional): Skips non-interactive items when True.
                Locked elements are always skipped in edit mode.

        Returns:
            ElementItem or None: Item.
        """
        for item in self.items(view_position):
            if not isinstance(item, ElementItem) or not item.isVisible():
                continue
            if interactive_only and not item.element.interactive:
                continue
            if self.edit_mode and item.element.locked:
                continue
            return item
        return None

    # ------------------------------------------------------------------ Edit helpers
    def get_selected_items(self, movable_only=False):
        """Gets edit-selected items.

        Args:
            movable_only (bool, optional): Only items from editable components.

        Returns:
            list: ElementItem objects.
        """
        selected_items = [self.items_by_key[key] for key in self.edit_selection if key in self.items_by_key]
        if movable_only:
            selected_items = [item for item in selected_items if item.editable]
        return selected_items

    def get_selection_rect(self):
        """Gets the union rectangle of movable, non-pinned selected items.

        Returns:
            QRectF or None: Rectangle.
        """
        union_rect = None
        for item in self.get_selected_items(movable_only=True):
            if item.pinned:
                continue
            item_rect = item.get_scene_rect()
            union_rect = item_rect if union_rect is None else union_rect.united(item_rect)
        return union_rect

    def get_handle_rects(self):
        """Gets resize handle rectangles in viewport coordinates.

        Returns:
            dict: Handle name -> QRectF.
        """
        selection_rect = self.get_selection_rect()
        if selection_rect is None:
            return {}
        view_rect = self.mapFromScene(selection_rect).boundingRect()
        handle_size = constants.HANDLE_SIZE
        half_size = handle_size / 2.0
        left, top, right, bottom = view_rect.left(), view_rect.top(), view_rect.right(), view_rect.bottom()
        center_x = (left + right) / 2.0
        center_y = (top + bottom) / 2.0
        positions = {
            "top_left": (left, top),
            "top": (center_x, top),
            "top_right": (right, top),
            "right": (right, center_y),
            "bottom_right": (right, bottom),
            "bottom": (center_x, bottom),
            "bottom_left": (left, bottom),
            "left": (left, center_y),
        }
        return {
            name: QtCore.QRectF(position[0] - half_size, position[1] - half_size, handle_size, handle_size)
            for name, position in positions.items()
        }

    def get_handle_at(self, view_position):
        """Gets the resize handle under a viewport position.

        Args:
            view_position (QPoint): Viewport position.

        Returns:
            str: Handle name or "".
        """
        for name, rect in self.get_handle_rects().items():
            if rect.adjusted(-2, -2, 2, 2).contains(QtCore.QPointF(view_position)):
                return name
        return ""

    def snap(self, value):
        """Snaps a scene value to the grid when snapping is on.

        Args:
            value (float): Value.

        Returns:
            float: Snapped value.
        """
        if not self.snap_enabled:
            return value
        return picker_geometry.snap_value(value, self.snap_step)

    # ------------------------------------------------------------------ Events
    def wheelEvent(self, event):
        """Zooms around the cursor.

        Args:
            event (QWheelEvent): Wheel event.
        """
        if self.zoom_locked:
            return
        self.stop_auto_framing()
        delta = event.angleDelta().y()
        if not delta:
            return
        step = constants.ZOOM_WHEEL_STEP**self.zoom_sensitivity
        factor = step if delta > 0 else 1.0 / step
        self.set_zoom(self.get_zoom() * factor, get_event_position(event))

    def resizeEvent(self, event):
        """Keeps pinned items in their corners.

        Args:
            event (QResizeEvent): Resize event.
        """
        super().resizeEvent(event)
        if self.is_auto_framing or self.is_frame_on_resize_active():
            self.frame_all()
        self.update_pinned_items()

    def showEvent(self, event):
        """Frames the picker when the canvas becomes visible and automatic framing is on.

        Args:
            event (QShowEvent): Show event.
        """
        super().showEvent(event)
        if self.is_auto_framing:
            QtCore.QTimer.singleShot(0, self.frame_if_auto)
        if self.is_frame_on_resize_active():
            QtCore.QTimer.singleShot(0, self.frame_if_resize_framing)

    def leaveEvent(self, event):
        """Clears hover state and reports that the mouse left.

        Args:
            event (QEvent): Leave event.
        """
        self.set_hover_item(None)
        if self._crosshair_position is not None:
            self._crosshair_position = None
            self.viewport().update()
        self.mouse_left.emit()
        super().leaveEvent(event)

    def set_hover_item(self, item):
        """Updates the hovered item.

        Args:
            item (ElementItem or None): Hovered item.
        """
        if item is self._hover_item:
            return
        if self._hover_item is not None:
            self._hover_item.hovered = False
            self._hover_item.update()
        self._hover_item = item
        if item is not None:
            item.hovered = True
            item.update()
            self.setToolTip(self.build_tooltip(item))
        else:
            self.setToolTip("")

    def build_tooltip(self, item):
        """Builds the tooltip of an element.

        Args:
            item (ElementItem): Item.

        Returns:
            str: Tooltip text.
        """
        element = item.element
        lines = []
        if element.tooltip:
            lines.append(element.tooltip)
        if self.edit_mode:
            lines.append(
                f"{element.get_label()} ({core_constants.ELEMENT_KIND_LABELS.get(element.kind, element.kind)})"
            )
            if item.linked:
                lines.append("Linked component (read-only). Use Make Local to edit.")
        if element.targets and (self.edit_mode or not element.tooltip):
            shown_targets = element.targets[:8]
            more_text = f"\n... (+{len(element.targets) - 8})" if len(element.targets) > 8 else ""
            lines.append("Targets: " + ", ".join(shown_targets) + more_text)
        if item.missing and not self.edit_mode:
            lines.append("Some targets are missing in the active rig.")
        return "\n".join(lines)

    def mousePressEvent(self, event):
        """Starts pan, zoom, selection, move or resize interactions.

        Args:
            event (QMouseEvent): Mouse event.
        """
        position = get_event_position(event)
        self._press_position = position
        self._last_position = position
        mouse_button = QtCore.Qt.MouseButton
        modifiers = get_modifiers(event)
        if event.button() == mouse_button.MiddleButton:
            self.stop_auto_framing()
            self._interaction = "pan"
            self._last_precise_position = get_event_position_f(event)
            self._pan_remainder = (0.0, 0.0)
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() == mouse_button.RightButton:
            self._interaction = "zoom" if modifiers["alt"] and not self.zoom_locked else "right_press"
            if self._interaction == "zoom":
                self.stop_auto_framing()
            return
        if event.button() != mouse_button.LeftButton:
            return
        self.setFocus()
        if self.edit_mode:
            self.start_edit_press(position, modifiers)
            return
        item = self.get_item_at(position)
        self._press_item = item
        if item is not None:
            item.pressed = True
            item.update()
            self._interaction = "element_press"
        else:
            self._interaction = "empty_press"

    def start_edit_press(self, position, modifiers):
        """Handles a left press in edit mode.

        Args:
            position (QPoint): Viewport position.
            modifiers (dict): Pressed modifiers.
        """
        handle_name = self.get_handle_at(position)
        if handle_name:
            selection_rect = self.get_selection_rect()
            self._interaction = "resize"
            self._resize_data = {
                "handle": handle_name,
                "origin_rect": QtCore.QRectF(selection_rect),
                "items": {
                    item.element_key: (item.pos(), item.width, item.height)
                    for item in self.get_selected_items(movable_only=True)
                    if not item.pinned
                },
            }
            return
        item = self.get_item_at(position, interactive_only=False)
        if item is None:
            self._interaction = "edit_rubber_band"
            return
        selection = list(self.edit_selection)
        if modifiers["ctrl"]:
            if item.element_key in selection:
                selection.remove(item.element_key)
            else:
                selection.append(item.element_key)
            self.set_edit_selection(selection, emit=True)
            self._interaction = "edit_none"
            return
        if modifiers["shift"]:
            if item.element_key not in selection:
                selection.append(item.element_key)
                self.set_edit_selection(selection, emit=True)
        elif item.element_key not in selection:
            self.set_edit_selection([item.element_key], emit=True)
        self._interaction = "edit_move_pending"
        self._move_origins = {
            selected_item.element_key: QtCore.QPointF(selected_item.pos())
            for selected_item in self.get_selected_items(movable_only=True)
        }

    def mouseMoveEvent(self, event):
        """Updates the active interaction or the hover state.

        Args:
            event (QMouseEvent): Mouse event.
        """
        position = get_event_position(event)
        previous_position = self._last_position or position
        self._last_position = position
        interaction = self._interaction
        if self.is_crosshair_active():
            self._crosshair_position = self.get_crosshair_position(position)
            self.viewport().update()
        if interaction == "pan":
            precise_position = get_event_position_f(event)
            previous_precise_position = self._last_precise_position
            if previous_precise_position is None:
                previous_precise_position = precise_position
            self._last_precise_position = precise_position
            self.pan_view_pixels(
                precise_position.x() - previous_precise_position.x(),
                precise_position.y() - previous_precise_position.y(),
            )
            self.update_pinned_items()
            self.view_changed.emit()
            return
        if interaction == "zoom":
            delta = (position.x() - previous_position.x()) - (position.y() - previous_position.y())
            self.set_zoom(self.get_zoom() * (1.0 + delta * 0.005 * self.zoom_sensitivity), self._press_position)
            return
        dragged = self._press_position is not None and (
            (position - self._press_position).manhattanLength() > DRAG_THRESHOLD
        )
        if interaction in ("element_press", "empty_press") and dragged:
            if self._press_item is not None:
                self._press_item.pressed = False
                self._press_item.update()
            self._interaction = "rubber_band"
            interaction = "rubber_band"
        if interaction == "edit_move_pending" and dragged:
            self._interaction = "edit_move"
            interaction = "edit_move"
        if interaction in ("rubber_band", "edit_rubber_band"):
            self._rubber_band_rect = QtCore.QRectF(
                self.mapToScene(self._press_position), self.mapToScene(position)
            ).normalized()
            self.viewport().update()
            return
        if interaction == "edit_move":
            self.preview_move(position)
            return
        if interaction == "resize":
            self.preview_resize(position, get_modifiers(event))
            return
        if interaction is None:
            if self.edit_mode:
                handle_name = self.get_handle_at(position)
                self.setCursor(self.get_handle_cursor(handle_name))
                self.set_hover_item(self.get_item_at(position, interactive_only=False))
            else:
                self.set_hover_item(self.get_item_at(position))

    @staticmethod
    def get_handle_cursor(handle_name):
        """Gets the cursor for a resize handle.

        Args:
            handle_name (str): Handle name ("" for none).

        Returns:
            QCursor: Cursor shape.
        """
        cursor_shape = QtCore.Qt.CursorShape
        cursor_by_handle = {
            "top_left": cursor_shape.SizeFDiagCursor,
            "bottom_right": cursor_shape.SizeFDiagCursor,
            "top_right": cursor_shape.SizeBDiagCursor,
            "bottom_left": cursor_shape.SizeBDiagCursor,
            "top": cursor_shape.SizeVerCursor,
            "bottom": cursor_shape.SizeVerCursor,
            "left": cursor_shape.SizeHorCursor,
            "right": cursor_shape.SizeHorCursor,
        }
        return QtGui.QCursor(cursor_by_handle.get(handle_name, cursor_shape.ArrowCursor))

    def get_move_delta(self, position):
        """Computes the snapped move delta in scene units and viewport pixels.

        Args:
            position (QPoint): Current viewport position.

        Returns:
            tuple: (scene dx, scene dy, pixel dx, pixel dy).
        """
        scene_start = self.mapToScene(self._press_position)
        scene_now = self.mapToScene(position)
        delta_x = scene_now.x() - scene_start.x()
        delta_y = scene_now.y() - scene_start.y()
        reference_key = next((key for key in self.edit_selection if key in self._move_origins), None)
        reference_item = self.items_by_key.get(reference_key) if reference_key else None
        if reference_item is not None and not reference_item.pinned and self.snap_enabled:
            origin = self._move_origins[reference_key]
            delta_x = self.snap(origin.x() + delta_x) - origin.x()
            delta_y = self.snap(origin.y() + delta_y) - origin.y()
        pixel_delta = position - self._press_position
        return delta_x, delta_y, float(pixel_delta.x()), float(pixel_delta.y())

    def preview_move(self, position):
        """Moves selected items visually while dragging.

        Args:
            position (QPoint): Current viewport position.
        """
        delta_x, delta_y, pixel_x, pixel_y = self.get_move_delta(position)
        zoom = self.get_zoom()
        for key, origin in self._move_origins.items():
            item = self.items_by_key.get(key)
            if item is None:
                continue
            if item.pinned:
                item.setPos(origin + QtCore.QPointF(pixel_x / zoom, pixel_y / zoom))
            else:
                item.setPos(origin + QtCore.QPointF(delta_x, delta_y))
        self.viewport().update()

    def preview_resize(self, position, modifiers):
        """Resizes selected items visually while dragging a handle.

        Args:
            position (QPoint): Current viewport position.
            modifiers (dict): Pressed modifiers (Shift keeps proportions).
        """
        data = self._resize_data
        origin_rect = data["origin_rect"]
        handle_name = data["handle"]
        scene_position = self.mapToScene(position)
        left, top, right, bottom = origin_rect.left(), origin_rect.top(), origin_rect.right(), origin_rect.bottom()
        minimum = core_constants.MINIMUM_ELEMENT_SIZE
        if "left" in handle_name:
            left = min(self.snap(scene_position.x()), right - minimum)
        if "right" in handle_name:
            right = max(self.snap(scene_position.x()), left + minimum)
        if "top" in handle_name:
            top = min(self.snap(scene_position.y()), bottom - minimum)
        if "bottom" in handle_name:
            bottom = max(self.snap(scene_position.y()), top + minimum)
        scale_x = (right - left) / max(origin_rect.width(), 1e-6)
        scale_y = (bottom - top) / max(origin_rect.height(), 1e-6)
        if modifiers.get("shift"):
            uniform_scale = (
                max(scale_x, scale_y)
                if handle_name not in ("top", "bottom", "left", "right")
                else (scale_y if handle_name in ("top", "bottom") else scale_x)
            )
            scale_x = scale_y = uniform_scale
            if "left" in handle_name:
                left = right - origin_rect.width() * scale_x
            else:
                right = left + origin_rect.width() * scale_x
            if "top" in handle_name:
                top = bottom - origin_rect.height() * scale_y
            else:
                bottom = top + origin_rect.height() * scale_y
        new_geometries = {}
        for key, (origin_position, origin_width, origin_height) in data["items"].items():
            item = self.items_by_key.get(key)
            if item is None:
                continue
            new_x = left + (origin_position.x() - origin_rect.left()) * scale_x
            new_y = top + (origin_position.y() - origin_rect.top()) * scale_y
            new_width = origin_width * scale_x
            new_height = origin_height * scale_y
            item.setPos(new_x, new_y)
            item.set_size(new_width, new_height)
            new_geometries[key] = {"x": new_x, "y": new_y, "width": item.width, "height": item.height}
        data["result"] = new_geometries
        self.viewport().update()

    def mouseReleaseEvent(self, event):
        """Finishes the active interaction and emits signals.

        Args:
            event (QMouseEvent): Mouse event.
        """
        position = get_event_position(event)
        modifiers = get_modifiers(event)
        interaction = self._interaction
        self._interaction = None
        self.unsetCursor()
        if interaction == "right_press":
            item = self.get_item_at(position, interactive_only=not self.edit_mode)
            if self.is_crosshair_active():
                scene_point = self.get_crosshair_position(position)
            else:
                scene_point = self.mapToScene(position)
            self.context_menu_requested.emit(
                item.element_key if item else None,
                self.viewport().mapToGlobal(position),
                [scene_point.x(), scene_point.y()],
            )
        elif interaction == "element_press":
            item = self._press_item
            if item is not None:
                item.pressed = False
                item.update()
                if self.get_item_at(position) is item:
                    self.element_clicked.emit(item.element_key, modifiers)
        elif interaction == "empty_press":
            self.empty_clicked.emit(modifiers)
        elif interaction == "rubber_band":
            keys = self.get_keys_in_rect(self._rubber_band_rect, interactive_only=True)
            self.area_selected.emit(keys, modifiers)
        elif interaction == "edit_rubber_band":
            self.finish_edit_rubber_band(modifiers)
        elif interaction == "edit_move_pending":
            item = self.get_item_at(position, interactive_only=False)
            if item is not None and not modifiers["shift"] and len(self.edit_selection) > 1:
                self.set_edit_selection([item.element_key], emit=True)
        elif interaction == "edit_move":
            delta_x, delta_y, pixel_x, pixel_y = self.get_move_delta(position)
            moved_keys = list(self._move_origins)
            self._move_origins = {}
            if moved_keys and (delta_x or delta_y or pixel_x or pixel_y):
                self.elements_moved.emit(moved_keys, delta_x, delta_y, pixel_x, pixel_y)
        elif interaction == "resize":
            result = (self._resize_data or {}).get("result")
            self._resize_data = None
            if result:
                self.elements_resized.emit(result)
        self._press_item = None
        self._rubber_band_rect = None
        self.viewport().update()

    def finish_edit_rubber_band(self, modifiers):
        """Applies an edit-mode rubber band selection.

        Args:
            modifiers (dict): Pressed modifiers (Shift adds, Ctrl removes).
        """
        if self._rubber_band_rect is None:
            if not modifiers["shift"] and not modifiers["ctrl"]:
                self.set_edit_selection([], emit=True)
            return
        keys = self.get_keys_in_rect(self._rubber_band_rect, interactive_only=False)
        selection = list(self.edit_selection)
        if modifiers["ctrl"]:
            selection = [key for key in selection if key not in keys]
        elif modifiers["shift"]:
            selection += [key for key in keys if key not in selection]
        else:
            selection = keys
        self.set_edit_selection(selection, emit=True)

    def mouseDoubleClickEvent(self, event):
        """Emits double clicks on elements (animator mode).

        Args:
            event (QMouseEvent): Mouse event.
        """
        if event.button() != QtCore.Qt.MouseButton.LeftButton or self.edit_mode:
            super().mouseDoubleClickEvent(event)
            return
        item = self.get_item_at(get_event_position(event))
        if item is not None:
            self.element_double_clicked.emit(item.element_key, get_modifiers(event))

    def get_keys_in_rect(self, scene_rect, interactive_only=True):
        """Gets element keys intersecting a scene rectangle.

        Args:
            scene_rect (QRectF): Scene rectangle.
            interactive_only (bool, optional): Skips non-interactive items.

        Returns:
            list: Element keys in drawing order.
        """
        if scene_rect is None:
            return []
        keys = []
        for key, item in self.items_by_key.items():
            if not item.isVisible() or (interactive_only and not item.element.interactive):
                continue
            if self.edit_mode and item.element.locked:
                continue
            item_path = item.mapToScene(item.painter_path)
            if item_path.intersects(scene_rect):
                keys.append(key)
        return keys

    # ------------------------------------------------------------------ Drawing
    def drawBackground(self, painter, rect):
        """Draws the background color, grid, axes and hierarchy lines.

        Args:
            painter (QPainter): Painter.
            rect (QRectF): Exposed scene rectangle.
        """
        painter.fillRect(rect, self.background_color)
        if self.edit_mode and self.show_grid:
            self.draw_grid(painter, rect)
        if self.hierarchy_lines:
            self.draw_hierarchy_lines(painter)

    def draw_grid(self, painter, rect):
        """Draws the snap grid and the origin axes.

        Args:
            painter (QPainter): Painter.
            rect (QRectF): Exposed scene rectangle.
        """
        zoom = self.get_zoom()
        step = self.snap_step
        while step * zoom < 8:
            step *= 2
        grid_pen = QtGui.QPen(QtGui.QColor(*constants.GRID_COLOR), 0)
        grid_pen.setCosmetic(True)
        painter.setPen(grid_pen)
        start_x = int(rect.left() / step) * step
        start_y = int(rect.top() / step) * step
        lines = []
        position_x = start_x
        while position_x <= rect.right():
            lines.append(QtCore.QLineF(position_x, rect.top(), position_x, rect.bottom()))
            position_x += step
        position_y = start_y
        while position_y <= rect.bottom():
            lines.append(QtCore.QLineF(rect.left(), position_y, rect.right(), position_y))
            position_y += step
        painter.drawLines(lines)
        axis_pen = QtGui.QPen(QtGui.QColor(*constants.AXIS_COLOR), 0)
        axis_pen.setCosmetic(True)
        painter.setPen(axis_pen)
        painter.drawLine(QtCore.QLineF(0, rect.top(), 0, rect.bottom()))
        painter.drawLine(QtCore.QLineF(rect.left(), 0, rect.right(), 0))

    def draw_hierarchy_lines(self, painter):
        """Draws parent/child lines.

        Args:
            painter (QPainter): Painter.
        """
        line_pen = QtGui.QPen(QtGui.QColor(*constants.HIERARCHY_LINE_COLOR), 0)
        line_pen.setCosmetic(True)
        line_pen.setWidthF(1.5)
        painter.setPen(line_pen)
        for parent_key, child_key in self.hierarchy_lines:
            parent_item = self.items_by_key.get(parent_key)
            child_item = self.items_by_key.get(child_key)
            if parent_item is None or child_item is None or not parent_item.isVisible() or not child_item.isVisible():
                continue
            painter.drawLine(parent_item.scenePos(), child_item.scenePos())

    def draw_placeholder(self, painter):
        """Draws the placeholder hint centered in the viewport.

        Args:
            painter (QPainter): Painter.
        """
        painter.save()
        painter.resetTransform()
        painter.setPen(QtGui.QColor(*constants.PLACEHOLDER_TEXT_COLOR))
        text_rect = QtCore.QRectF(self.viewport().rect()).adjusted(24, 24, -24, -24)
        painter.drawText(
            text_rect,
            int(QtCore.Qt.AlignmentFlag.AlignCenter) | int(QtCore.Qt.TextFlag.TextWordWrap),
            self.placeholder_text,
        )
        painter.restore()

    def draw_crosshair(self, painter):
        """Draws the mirror axis and the coordinates crosshair with its label.

        Args:
            painter (QPainter): Painter.
        """
        viewport_rect = self.viewport().rect()
        painter.save()
        painter.resetTransform()
        axis_view_x = self.mapFromScene(QtCore.QPointF(self.mirror_axis, 0.0)).x()
        axis_pen = QtGui.QPen(QtGui.QColor(*constants.MIRROR_AXIS_COLOR), 1, QtCore.Qt.PenStyle.DashLine)
        painter.setPen(axis_pen)
        painter.drawLine(axis_view_x, viewport_rect.top(), axis_view_x, viewport_rect.bottom())
        painter.drawText(axis_view_x + 4, viewport_rect.top() + 14, f"Mirror X {self.mirror_axis:g}")
        if self._crosshair_position is not None:
            view_point = self.mapFromScene(self._crosshair_position)
            line_pen = QtGui.QPen(QtGui.QColor(*constants.CROSSHAIR_COLOR), 1)
            painter.setPen(line_pen)
            painter.drawLine(view_point.x(), viewport_rect.top(), view_point.x(), viewport_rect.bottom())
            painter.drawLine(viewport_rect.left(), view_point.y(), viewport_rect.right(), view_point.y())
            label = f"X {self._crosshair_position.x():g}   Y {self._crosshair_position.y():g}"
            metrics = painter.fontMetrics()
            label_rect = QtCore.QRectF(
                view_point.x() + 10, view_point.y() + 10, metrics.horizontalAdvance(label) + 10, metrics.height() + 4
            )
            if label_rect.right() > viewport_rect.right():
                label_rect.moveRight(view_point.x() - 10)
            if label_rect.bottom() > viewport_rect.bottom():
                label_rect.moveBottom(view_point.y() - 10)
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(20, 20, 20, 200))
            painter.drawRoundedRect(label_rect, 3, 3)
            painter.setPen(QtGui.QColor(*constants.CROSSHAIR_COLOR))
            painter.drawText(label_rect, int(QtCore.Qt.AlignmentFlag.AlignCenter), label)
        painter.restore()

    def draw_safe_frame(self, painter, rect):
        """Draws the safe frame: a dashed rectangle centered on the origin, with the outside slightly darkened.

        Args:
            painter (QPainter): Painter.
            rect (QRectF): Exposed scene rectangle.
        """
        frame_rect = self.get_safe_frame_rect()
        painter.save()
        outside_path = QtGui.QPainterPath()
        outside_path.addRect(rect.united(frame_rect))
        inside_path = QtGui.QPainterPath()
        inside_path.addRect(frame_rect)
        painter.fillPath(outside_path.subtracted(inside_path), QtGui.QColor(*constants.SAFE_FRAME_OUTSIDE_COLOR))
        frame_pen = QtGui.QPen(QtGui.QColor(*constants.SAFE_FRAME_COLOR), 0, QtCore.Qt.PenStyle.DashLine)
        frame_pen.setCosmetic(True)
        frame_pen.setWidthF(1.5)
        painter.setPen(frame_pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawRect(frame_rect)
        tick_pen = QtGui.QPen(QtGui.QColor(*constants.SAFE_FRAME_COLOR), 0)
        tick_pen.setCosmetic(True)
        painter.setPen(tick_pen)
        tick_length = 8.0 / max(self.get_zoom(), 0.01)
        for position_x, position_y, delta_x, delta_y in (
            (0.0, frame_rect.top(), 0.0, tick_length),
            (0.0, frame_rect.bottom(), 0.0, -tick_length),
            (frame_rect.left(), 0.0, tick_length, 0.0),
            (frame_rect.right(), 0.0, -tick_length, 0.0),
        ):
            painter.drawLine(QtCore.QLineF(position_x, position_y, position_x + delta_x, position_y + delta_y))
        painter.restore()
        painter.save()
        painter.resetTransform()
        label_point = self.mapFromScene(frame_rect.topLeft())
        painter.setPen(QtGui.QColor(*constants.SAFE_FRAME_COLOR))
        painter.drawText(
            label_point.x() + 4,
            label_point.y() - 5,
            f"Safe Frame {frame_rect.width():g} x {frame_rect.height():g}",
        )
        painter.restore()

    def drawForeground(self, painter, rect):
        """Draws the placeholder hint, rubber band and resize handles.

        Args:
            painter (QPainter): Painter.
            rect (QRectF): Exposed scene rectangle.
        """
        if self.placeholder_text and not self.items_by_key:
            self.draw_placeholder(painter)
        if self.is_safe_frame_active():
            self.draw_safe_frame(painter, rect)
        if self.is_crosshair_active():
            self.draw_crosshair(painter)
        if self._rubber_band_rect is not None:
            border_pen = QtGui.QPen(QtGui.QColor(*constants.RUBBER_BAND_BORDER_COLOR), 0)
            border_pen.setCosmetic(True)
            painter.setPen(border_pen)
            painter.setBrush(QtGui.QColor(*constants.RUBBER_BAND_COLOR))
            painter.drawRect(self._rubber_band_rect)
        if not self.edit_mode or self._interaction in ("edit_move",):
            return
        handle_rects = self.get_handle_rects()
        if not handle_rects:
            return
        painter.save()
        painter.resetTransform()
        selection_rect = self.mapFromScene(self.get_selection_rect()).boundingRect()
        outline_pen = QtGui.QPen(hex_to_qcolor(constants.EDIT_SELECTION_COLOR), 1, QtCore.Qt.PenStyle.DashLine)
        painter.setPen(outline_pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawRect(selection_rect)
        painter.setPen(QtGui.QPen(QtGui.QColor(20, 20, 20), 1))
        painter.setBrush(hex_to_qcolor(constants.EDIT_SELECTION_COLOR))
        for handle_rect in handle_rects.values():
            painter.drawRect(handle_rect)
        painter.restore()
