"""
Rich Tooltip - Rounded tooltips with wrapped text and an optional image.

Regular Qt tooltips grow as wide as their longest line and can't show pictures. Rich tooltips wrap text at a
readable width (small monitors included) and can show an image, such as where to place a landmark.

Use Example:
    import gt.ui.rich_tooltip as ui_rich_tooltip
    ui_rich_tooltip.set_rich_tooltip(my_button, "Explains what the button does.", title="My Button")

    # Item views (trees, lists): provide the content per item.
    def get_item_tooltip(position):
        item = my_tree.itemAt(position)
        return {"text": item.text(0), "image": "path/to/image.png"} if item else None
    ui_rich_tooltip.set_rich_tooltip_provider(my_tree.viewport(), get_item_tooltip)
"""

import gt.ui.qt_import as ui_qt
import textwrap
import logging

# Logging Setup
logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

DEFAULT_WRAP_WIDTH = 60
MAX_TEXT_WIDTH = 380
MAX_IMAGE_SIZE = 300
CORNER_RADIUS = 8
CONTENT_MARGIN = 10
CURSOR_OFFSET = 16
BACKGROUND_COLOR = (43, 43, 43)
BORDER_COLOR = (90, 90, 90)
TITLE_STYLE = "color: rgb(235, 235, 235); font-weight: bold;"
TEXT_STYLE = "color: rgb(205, 205, 205);"
PROPERTY_TEXT = "gt_rich_tooltip_text"
PROPERTY_TITLE = "gt_rich_tooltip_title"
PROPERTY_IMAGE = "gt_rich_tooltip_image"


def wrap_tooltip_text(text, width=DEFAULT_WRAP_WIDTH):
    """Wraps tooltip text into short lines, keeping existing line breaks and empty lines.

    Args:
        text (str): Tooltip text.
        width (int, optional): Maximum characters per line.

    Returns:
        str: Wrapped text.
    """
    if not text:
        return ""
    wrapped_lines = []
    for line in str(text).split("\n"):
        if not line.strip():
            wrapped_lines.append("")
            continue
        indent = line[: len(line) - len(line.lstrip())]
        wrapped_lines.extend(
            textwrap.wrap(line, width=width, subsequent_indent=indent, break_long_words=False, break_on_hyphens=False)
            or [line]
        )
    return "\n".join(wrapped_lines)


def _get_enum(owner, scope_name, member_name):
    """Gets a Qt enum member in a PySide2 and PySide6 compatible way.

    Args:
        owner (object): Class that holds the enum. e.g. QtCore.QEvent.
        scope_name (str): Enum scope used by PySide6. e.g. "Type".
        member_name (str): Member name. e.g. "ToolTip".

    Returns:
        object: Enum member.
    """
    scope = getattr(owner, scope_name, None)
    if scope is not None and hasattr(scope, member_name):
        return getattr(scope, member_name)
    return getattr(owner, member_name)


EVENT_TOOLTIP = _get_enum(ui_qt.QtCore.QEvent, "Type", "ToolTip")
HIDE_EVENTS = tuple(
    _get_enum(ui_qt.QtCore.QEvent, "Type", name)
    for name in ("Leave", "MouseButtonPress", "Hide", "Wheel", "KeyPress", "FocusOut")
)
WINDOW_FLAGS = _get_enum(ui_qt.QtCore.Qt, "WindowType", "ToolTip") | _get_enum(
    ui_qt.QtCore.Qt, "WindowType", "FramelessWindowHint"
)
TRANSLUCENT_ATTRIBUTE = _get_enum(ui_qt.QtCore.Qt, "WidgetAttribute", "WA_TranslucentBackground")
SHOW_WITHOUT_ACTIVATING = _get_enum(ui_qt.QtCore.Qt, "WidgetAttribute", "WA_ShowWithoutActivating")
SMOOTH_TRANSFORMATION = _get_enum(ui_qt.QtCore.Qt, "TransformationMode", "SmoothTransformation")
KEEP_ASPECT_RATIO = _get_enum(ui_qt.QtCore.Qt, "AspectRatioMode", "KeepAspectRatio")
ANTIALIASING = _get_enum(ui_qt.QtGui.QPainter, "RenderHint", "Antialiasing")


class RichToolTipPopup(ui_qt.QtWidgets.QWidget):
    """Frameless rounded popup that shows a title, wrapped text and an optional image."""

    def __init__(self):
        """Initializes the popup (hidden)."""
        super().__init__(None, WINDOW_FLAGS)
        self.setAttribute(TRANSLUCENT_ATTRIBUTE, True)
        self.setAttribute(SHOW_WITHOUT_ACTIVATING, True)
        layout = ui_qt.QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(CONTENT_MARGIN, CONTENT_MARGIN, CONTENT_MARGIN, CONTENT_MARGIN)
        layout.setSpacing(6)
        self.title_label = ui_qt.QtWidgets.QLabel()
        self.title_label.setStyleSheet(TITLE_STYLE)
        self.text_label = ui_qt.QtWidgets.QLabel()
        self.text_label.setStyleSheet(TEXT_STYLE)
        self.text_label.setWordWrap(True)
        self.text_label.setMaximumWidth(MAX_TEXT_WIDTH)
        self.image_label = ui_qt.QtWidgets.QLabel()
        layout.addWidget(self.title_label)
        layout.addWidget(self.text_label)
        layout.addWidget(self.image_label)

    def set_content(self, text, title="", image_path=""):
        """Updates the content.

        Args:
            text (str): Body text (wrapped automatically).
            title (str, optional): Bold first line.
            image_path (str, optional): Image file shown under the text.
        """
        self.title_label.setText(title or "")
        self.title_label.setVisible(bool(title))
        self.text_label.setText(wrap_tooltip_text(text))
        self.text_label.setVisible(bool(text))
        pixmap = ui_qt.QtGui.QPixmap(image_path) if image_path else ui_qt.QtGui.QPixmap()
        if pixmap.isNull():
            self.image_label.clear()
            self.image_label.setVisible(False)
        else:
            if pixmap.width() > MAX_IMAGE_SIZE or pixmap.height() > MAX_IMAGE_SIZE:
                pixmap = pixmap.scaled(MAX_IMAGE_SIZE, MAX_IMAGE_SIZE, KEEP_ASPECT_RATIO, SMOOTH_TRANSFORMATION)
            self.image_label.setPixmap(pixmap)
            self.image_label.setVisible(True)
        self.adjustSize()

    def show_at(self, global_position):
        """Shows the popup near a screen position, kept inside the screen.

        Args:
            global_position (QPoint): Cursor position in screen coordinates.
        """
        self.adjustSize()
        position = global_position + ui_qt.QtCore.QPoint(CURSOR_OFFSET, CURSOR_OFFSET)
        screen = ui_qt.QtGui.QGuiApplication.screenAt(global_position)
        if screen:
            available = screen.availableGeometry()
            if position.x() + self.width() > available.right():
                position.setX(max(available.left(), global_position.x() - self.width() - CURSOR_OFFSET))
            if position.y() + self.height() > available.bottom():
                position.setY(max(available.top(), global_position.y() - self.height() - CURSOR_OFFSET))
        self.move(position)
        self.show()
        self.raise_()

    def paintEvent(self, event):
        """Paints the rounded background.

        Args:
            event (QPaintEvent): Paint event.
        """
        painter = ui_qt.QtGui.QPainter(self)
        painter.setRenderHint(ANTIALIASING, True)
        path = ui_qt.QtGui.QPainterPath()
        path.addRoundedRect(ui_qt.QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), CORNER_RADIUS,
                            CORNER_RADIUS)
        painter.fillPath(path, ui_qt.QtGui.QColor(*BACKGROUND_COLOR))
        painter.setPen(ui_qt.QtGui.QPen(ui_qt.QtGui.QColor(*BORDER_COLOR), 1))
        painter.drawPath(path)
        painter.end()


class RichToolTipFilter(ui_qt.QtCore.QObject):
    """Event filter that replaces regular tooltips with the rich tooltip popup."""

    def __init__(self):
        """Initializes the filter and its popup."""
        super().__init__()
        self.popup = None
        self.providers = {}

    def get_popup(self):
        """Gets the shared popup, creating it on first use.

        Returns:
            RichToolTipPopup: Popup.
        """
        if self.popup is None:
            self.popup = RichToolTipPopup()
        return self.popup

    def get_content(self, watched, event):
        """Gets the tooltip content for a widget.

        Args:
            watched (QWidget): Widget under the cursor.
            event (QHelpEvent): Tooltip event.

        Returns:
            dict or None: Keys "text", "title" and "image", or None when there is nothing to show.
        """
        provider = self.providers.get(id(watched))
        if provider is not None:
            try:
                return provider(event.pos())
            except Exception as error:
                logger.debug(f"Rich tooltip provider failed: {error}")
                return None
        text = watched.property(PROPERTY_TEXT)
        if not text and not watched.property(PROPERTY_IMAGE):
            return None
        return {
            "text": text or "",
            "title": watched.property(PROPERTY_TITLE) or "",
            "image": watched.property(PROPERTY_IMAGE) or "",
        }

    def eventFilter(self, watched, event):
        """Shows the popup on tooltip events and hides it when the cursor leaves.

        Args:
            watched (QObject): Watched object.
            event (QEvent): Event.

        Returns:
            bool: True when the event was handled (the regular tooltip is not shown).
        """
        event_type = event.type()
        if event_type == EVENT_TOOLTIP:
            content = self.get_content(watched, event)
            if not content:
                self.hide_popup()
                return False
            popup = self.get_popup()
            popup.set_content(content.get("text", ""), content.get("title", ""), content.get("image", ""))
            popup.show_at(event.globalPos())
            return True
        if event_type in HIDE_EVENTS:
            self.hide_popup()
        return False

    def hide_popup(self):
        """Hides the popup when it is visible."""
        if self.popup is not None and self.popup.isVisible():
            self.popup.hide()


_FILTER = []  # Holds the shared filter so it is not garbage collected.


def get_tooltip_filter():
    """Gets the shared rich tooltip filter.

    Returns:
        RichToolTipFilter: Filter.
    """
    if not _FILTER:
        _FILTER.append(RichToolTipFilter())
    return _FILTER[0]


def set_rich_tooltip(widget, text, title="", image_path=""):
    """Gives a widget a rich tooltip.

    Args:
        widget (QWidget): Widget.
        text (str): Tooltip text. Long lines are wrapped.
        title (str, optional): Bold title shown above the text.
        image_path (str, optional): Image shown under the text.
    """
    tooltip_filter = get_tooltip_filter()
    widget.setProperty(PROPERTY_TEXT, text or "")
    widget.setProperty(PROPERTY_TITLE, title or "")
    widget.setProperty(PROPERTY_IMAGE, image_path or "")
    widget.setToolTip("")
    widget.removeEventFilter(tooltip_filter)
    widget.installEventFilter(tooltip_filter)


def set_rich_tooltip_provider(widget, provider):
    """Gives a widget rich tooltips computed when they are shown (e.g. per item of a tree).

    Args:
        widget (QWidget): Widget that receives the tooltip events. For item views, pass the viewport.
        provider (callable): Receives the cursor position (QPoint, widget coordinates) and returns a dict with
                             "text", "title" and "image" keys, or None.
    """
    tooltip_filter = get_tooltip_filter()
    tooltip_filter.providers[id(widget)] = provider
    widget.removeEventFilter(tooltip_filter)
    widget.installEventFilter(tooltip_filter)

    def forget_provider(*args):
        """Removes the provider when the widget is destroyed.

        Args:
            *args: Ignored (signal arguments).
        """
        tooltip_filter.providers.pop(id(widget), None)

    widget.destroyed.connect(forget_provider)
