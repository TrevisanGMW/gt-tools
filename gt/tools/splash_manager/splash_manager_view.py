"""Splash Manager's library, playback and framing controls."""

from gt.tools.splash_manager.splash_manager_model import MAX_ROTATION, MAX_ZOOM, MIN_ZOOM, MODES
from gt.tools.splash_manager.splash_manager_logo_editor import LogoEditor
from gt.ui.collapsible_section import CollapsibleSection
from gt.ui import qt_import as qt
from gt.ui import qt_utils
from gt.ui.resource_library import Font, Icon, Stylesheet


class SplashComboBox(qt.QtWidgets.QComboBox):
    """Keeps the longest choice clear of the arrow at the current font and DPI."""

    def changeEvent(self, event):
        """Updates the minimum width when Maya changes fonts or styling.

        Args:
            event (QEvent): Qt change event.
        """
        super().changeEvent(event)
        if self.count() and event.type() in (qt.QtCore.QEvent.FontChange, qt.QtCore.QEvent.StyleChange):
            self.setMinimumWidth(self.sizeHint().width())

    def sizeHint(self):
        """Measures the available text field after Qt allocates the arrow and frame.

        Returns:
            QSize: Preferred size for all choices.
        """
        size = super().sizeHint()
        option = qt.QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(option)
        option.rect = qt.QtCore.QRect(qt.QtCore.QPoint(), size)
        style = qt.QtWidgets.QStyle
        field = self.style().subControlRect(style.CC_ComboBox, option, style.SC_ComboBoxEditField, self)
        metrics = self.fontMetrics()
        widest = max((metrics.boundingRect(self.itemText(row)).width() for row in range(self.count())), default=0)
        size.setWidth(size.width() + max(0, widest + metrics.height() - field.width()))
        return size

    def minimumSizeHint(self):
        """Maintains the text-width guarantee in compact and docked layouts.

        Returns:
            QSize: Smallest usable size for the choices.
        """
        return self.sizeHint()


# Name used by earlier versions of the view.
PlaybackModeBox = SplashComboBox


class SplashPreview(qt.QtWidgets.QLabel):
    """Draws a fitted preview whenever the manager is resized."""

    def set_image(self, image=None, message=""):
        """Updates the artwork or empty-state message.

        Args:
            image (QImage, optional): Framed artwork.
            message (str): Text for an empty preview.
        """
        self.image = image
        self.setText(message)
        self.update()

    def paintEvent(self, event):
        """Fits the full splash inside the preview area.

        Args:
            event (QPaintEvent): Qt paint event.
        """
        super().paintEvent(event)
        image = getattr(self, "image", None)
        if image is None or image.isNull():
            return
        scale = min(self.width() / image.width(), self.height() / image.height())
        width, height = round(image.width() * scale), round(image.height() * scale)
        rect = qt.QtCore.QRect((self.width() - width) // 2, (self.height() - height) // 2, width, height)
        painter = qt.QtGui.QPainter(self)
        painter.setRenderHint(qt.QtGui.QPainter.SmoothPixmapTransform)
        painter.drawImage(rect, image)
        painter.end()


def options_icon():
    """Draws the three menu dots independently of installed font glyphs.

    Returns:
        QIcon: Vertical ellipsis matching the library toolbar.
    """
    pixmap = qt.QtGui.QPixmap(36, 36)
    pixmap.fill(qt.QtGui.QColor("transparent"))
    painter = qt.QtGui.QPainter(pixmap)
    painter.setRenderHint(qt.QtGui.QPainter.Antialiasing)
    painter.setPen(qt.QtCore.Qt.NoPen)
    painter.setBrush(qt.QtGui.QColor("#dddddd"))
    for center in (6, 18, 30):
        painter.drawEllipse(qt.QtCore.QPoint(18, center), 4, 4)
    painter.end()
    return qt.QtGui.QIcon(pixmap)


def icon_button(title, icon, show_text=False):
    """Creates a compact keyboard-accessible toolbar action.

    Args:
        title (str): Accessible name and tooltip.
        icon (QIcon or str): Qt icon or repository icon path.
        show_text (bool): Show a spaced label next to the icon.

    Returns:
        QToolButton: Configured button.
    """
    button = qt.QtWidgets.QToolButton()
    button.setIcon(qt.QtGui.QIcon(icon))
    button.setToolTip(title)
    button.setAccessibleName(title)
    button.setIconSize(qt.QtCore.QSize(18, 18))
    if show_text:
        button.setToolButtonStyle(qt.QtCore.Qt.ToolButtonTextBesideIcon)
        button.setText(f"\u2002{title}")  # A font-scaled gap between the plus and its label.
    return button


class SplashManagerView(metaclass=qt_utils.MayaWindowMeta):
    """Displays the image library alongside a native-aspect splash preview."""

    def __init__(self, parent=None):
        """Builds the manager window.

        Args:
            parent (QWidget, optional): Maya parent window.
        """
        super().__init__(parent=parent)
        self.setWindowTitle("Splash Manager")
        self.setFont(qt_utils.get_font(Font.inter))
        self.setProperty("splashManagerWindow", True)
        self.setWindowIcon(qt.QtGui.QIcon(Icon.tool_splash_manager))
        self.resize(870, 540)
        self.menu = None
        main = qt.QtWidgets.QVBoxLayout(self)
        main.setContentsMargins(16, 14, 16, 14)
        main.setSpacing(12)
        bar = qt.QtWidgets.QHBoxLayout()
        self.enabled = qt.QtWidgets.QCheckBox("Enable Splash Manager")
        self.enabled.setToolTip("Use the shared playlist on Maya startup after saving changes.")
        self.activity_icon = qt.QtWidgets.QLabel()
        self.activity = qt.QtWidgets.QLabel()
        bar.addWidget(self.enabled)
        bar.addSpacing(12)
        bar.addWidget(qt.QtWidgets.QLabel("Status"))
        bar.addWidget(self.activity_icon)
        bar.addWidget(self.activity)
        bar.addStretch()
        bar.addWidget(qt.QtWidgets.QLabel("Playback Mode"))
        self.mode = SplashComboBox()
        self.mode.setObjectName("playbackMode")
        self.mode.setStyleSheet(Stylesheet.combobox_rounded + """
            QComboBox#playbackMode {padding: 4px 8px; min-height: 1.3em;}
            QComboBox#playbackMode::drop-down {width: 1.65em;}
        """)
        self.mode.addItems(MODES)
        bar.addWidget(self.mode)
        self.options = icon_button("More Options", options_icon())
        self.options.setToolTip("More Options — Import or Export Setup")
        self.options.setStyleSheet("QToolButton::menu-indicator {image: none; width: 0;}")
        self.options.setFixedWidth(self.options.iconSize().width() + 8)
        self.options_menu = qt.QtWidgets.QMenu(self.options)
        self.import_setup = self.options_menu.addAction("Import Setup…")
        self.export_setup = self.options_menu.addAction("Export Setup…")
        self.options.setMenu(self.options_menu)
        self.options.setPopupMode(qt.QtWidgets.QToolButton.InstantPopup)
        bar.addWidget(self.options)
        main.addLayout(bar)
        split = qt.QtWidgets.QSplitter(qt.QtLib.Orientation.Horizontal)
        split.addWidget(self._library_panel())
        split.addWidget(self._preview_panel())
        split.setChildrenCollapsible(False)
        split.setSizes([360, 475])
        main.addWidget(split, 1)
        footer = qt.QtWidgets.QHBoxLayout()
        self.status = qt.QtWidgets.QLabel()
        self.status.setTextFormat(qt.QtCore.Qt.PlainText)
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self.save_changes = qt.QtWidgets.QPushButton("Save Changes")
        self.save_changes.setToolTip("Save settings and prepare the next Maya splash.")
        footer.addWidget(self.save_changes)
        main.addLayout(footer)
        self.setStyleSheet(Stylesheet.maya_dialog_base + """
            QWidget[splashManagerWindow="true"] {background: #444444;}
            QLabel, QCheckBox, QTreeWidget {color: #dddddd;}
            QFrame#panel {background: #494949; border: 1px solid #555555; border-radius: 6px;}
            QLabel#section {color: #f0f0f0; font-weight: bold; font-size: 15px;}
            QLabel#canvas {background: #2b2b2b; color: #aaaaaa; border-radius: 4px;}
            QTreeWidget {background: #353535; border: 1px solid #555555; border-radius: 4px;}
            QTreeWidget::item {padding: 4px 2px;}
            QTreeWidget::item:selected {background: palette(highlight); color: palette(highlighted-text);}
            QToolButton {padding: 4px; border-radius: 4px; background: #5c5c5c;}
            QToolButton:hover {background: #696969;}
            QHeaderView::section {background: #505050; color: #dddddd; border: 0; padding: 5px;}
            QPushButton {padding: 5px 10px;}
        """)
        self.set_activity("Inactive")
        qt_utils.center_window(self)

    def confirm_setup(self, settings, counts, missing):
        """Summarizes the incoming library before replacing local preferences.

        Args:
            settings (dict): Validated incoming settings.
            counts (dict): Custom image and logo counts.
            missing (list): Unavailable artwork references.

        Returns:
            bool: Whether the user authorized the replacement.
        """
        summary = (
            f"{counts['image_count']} custom images, {counts['logo_count']} custom logos\n"
            f"Playback mode — {settings['mode']} ({'enabled' if settings['enabled'] else 'disabled'})\n\n"
            "Replace the current settings, custom images and logos for all Maya versions? "
            "A backup ZIP will be saved in the Splash Manager backups folder first."
        )
        if missing:
            summary += f"\n\nUnavailable artwork ({len(missing)})\n" + "\n".join(missing[:5])
            if len(missing) > 5:
                summary += "\n…"
        buttons = qt.QtLib.StandardButton
        return qt.QtWidgets.QMessageBox.question(
            self, "Import Setup", summary, buttons.Yes | buttons.Cancel, buttons.Cancel
        ) == buttons.Yes

    def set_activity(self, status):
        """Displays the effective startup state with a read-only icon and text.

        Args:
            status (str): Saved activity, Unsaved Changes or Needs Attention.
        """
        icons = {"Inactive": Icon.ui_grey_circle, "Active": Icon.ui_green_circle}
        if self.activity.text() == status:
            return
        self.activity.setText(status)
        self.activity_icon.setPixmap(qt.QtGui.QIcon(icons.get(status, Icon.ui_yellow_circle)).pixmap(14, 14))

    def _library_panel(self):
        """Creates the source filters, scrollable playlist and library actions.

        Returns:
            QFrame: Library panel.
        """
        panel = qt.QtWidgets.QFrame()
        panel.setObjectName("panel")
        layout = qt.QtWidgets.QVBoxLayout(panel)
        header = qt.QtWidgets.QHBoxLayout()
        title = qt.QtWidgets.QLabel("Image Library")
        title.setObjectName("section")
        header.addWidget(title, 1)
        self.up = icon_button("Move Up", Icon.ui_arrow_up)
        self.down = icon_button("Move Down", Icon.ui_arrow_down)
        header.addWidget(self.up)
        header.addWidget(self.down)
        layout.addLayout(header)
        self.package = qt.QtWidgets.QCheckBox("Include Package Images")
        self.package.setToolTip("Show package artwork and include checked package images in playback.")
        self.original = qt.QtWidgets.QCheckBox("Include Original Maya")
        self.original.setToolTip("Add the launching Maya version’s native splash to the playlist.")
        filters = qt.QtWidgets.QHBoxLayout()
        filters.addWidget(self.package)
        filters.addWidget(self.original)
        filters.addStretch()
        layout.addLayout(filters)
        self.images = qt.QtWidgets.QTreeWidget()
        self.images.setColumnCount(2)
        self.images.setHeaderLabels(["Artwork", "Source"])
        self.images.setRootIsDecorated(False)
        self.images.setIndentation(0)
        self.images.setUniformRowHeights(True)
        self.images.setIconSize(qt.QtCore.QSize(56, 33))
        header_view = self.images.header()
        header_view.setStretchLastSection(False)
        header_view.setSectionResizeMode(0, qt.QtWidgets.QHeaderView.Stretch)
        header_view.setSectionResizeMode(1, qt.QtWidgets.QHeaderView.ResizeToContents)
        self.images.setContextMenuPolicy(qt.QtCore.Qt.CustomContextMenu)
        layout.addWidget(self.images, 1)
        actions = qt.QtWidgets.QHBoxLayout()
        self.import_button = icon_button("Import Images", Icon.ui_plus, show_text=True)
        self.folder = icon_button("Open Images Folder", Icon.ui_open)
        self.refresh = icon_button("Refresh Library", Icon.ui_refresh)
        for button in (self.import_button, self.folder, self.refresh):
            button.setIconSize(qt.QtCore.QSize(18, 18))
        height = max(button.sizeHint().height() for button in (self.import_button, self.folder, self.refresh))
        for button in (self.import_button, self.folder, self.refresh):
            button.setMinimumHeight(height)
        actions.addWidget(self.import_button)
        actions.addStretch()
        actions.addWidget(self.folder)
        actions.addWidget(self.refresh)
        layout.addLayout(actions)
        return panel

    def _preview_panel(self):
        """Creates the playback preview, fixed-image selector and framing controls.

        Returns:
            QFrame: Preview panel.
        """
        panel = qt.QtWidgets.QFrame()
        panel.setObjectName("panel")
        layout = qt.QtWidgets.QVBoxLayout(panel)
        header = qt.QtWidgets.QHBoxLayout()
        title = qt.QtWidgets.QLabel("Splash Preview")
        title.setObjectName("section")
        self.play = qt.QtWidgets.QPushButton("Preview Rotation")
        self.play.setIcon(qt.QtGui.QIcon(Icon.ui_play))
        self.play.setToolTip("Play one sample cycle of your current settings. Fixed Image previews one entry.")
        header.addWidget(title, 1)
        header.addWidget(self.play)
        layout.addLayout(header)
        self.fixed_row = qt.QtWidgets.QWidget()
        row = qt.QtWidgets.QHBoxLayout(self.fixed_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(qt.QtWidgets.QLabel("Fixed Image"))
        self.fixed = qt.QtWidgets.QComboBox()
        self.fixed.setToolTip("This image will appear on every launch in Fixed Image mode.")
        row.addWidget(self.fixed, 1)
        layout.addWidget(self.fixed_row)
        self.preview = SplashPreview()
        self.preview.setObjectName("canvas")
        self.preview.setMinimumSize(215, 125)
        self.preview.setAlignment(qt.QtLib.AlignmentFlag.AlignCenter)
        layout.addWidget(self.preview, 1)
        self.caption = qt.QtWidgets.QLabel()
        self.caption.setWordWrap(True)
        self.caption.setTextFormat(qt.QtCore.Qt.PlainText)
        layout.addWidget(self.caption)
        self.adjustments = CollapsibleSection("Image Adjustments", expanded=False)
        self.tabs = qt.QtWidgets.QTabWidget()
        self.tabs.setStyleSheet(Stylesheet.slider_base + """
            QSlider:horizontal {min-height: 20px;}
            QSlider::groove:horizontal {height: 6px; margin: 0; border-radius: 3px;}
            QSlider::add-page:horizontal {background: #737b82; border: 1px solid #899098; border-radius: 3px;}
            QSlider::sub-page:horizontal {background: #56a3c2; border: 1px solid #76bad1; border-radius: 3px;}
            QSlider::handle:horizontal {background: #e1e8ec; border: 1px solid #303b43; width: 14px;
                                        margin: -4px 0; border-radius: 7px;}
            QSlider::handle:horizontal:hover, QSlider::handle:horizontal:focus {background: #ffffff;}
            QSlider::add-page:horizontal:disabled, QSlider::sub-page:horizontal:disabled {
                background: #595f64; border: 1px solid #686d71;}
            QSlider::handle:horizontal:disabled {background: #93999d; border: 1px solid #484e52;}
            QTabWidget::pane {border: 1px solid #555555; background: #494949;}
            QTabBar::tab {padding: 3px 12px; background: #393939; color: #cccccc;}
            QTabBar::tab:selected {background: #545454; color: #ffffff;}
        """)
        image_tab = qt.QtWidgets.QWidget()
        image_tab.setLayout(self._framing_controls())
        self.logos = LogoEditor(SplashComboBox, icon_button)
        self.tabs.addTab(image_tab, "Image")
        self.tabs.addTab(self.logos, "Logos")
        self.adjustments.content_layout.addWidget(self.tabs)
        layout.addWidget(self.adjustments)
        return panel

    def _framing_controls(self):
        """Builds the selected image's zoom and pan sliders.

        Returns:
            QGridLayout: Framing controls with the current zoom percentage.
        """
        positions = qt.QtWidgets.QGridLayout()
        self.zoom = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.rotation = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.horizontal = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.vertical = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.vignette = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.softness = qt.QtWidgets.QSlider(qt.QtLib.Orientation.Horizontal)
        self.zoom.setRange(MIN_ZOOM, MAX_ZOOM)
        self.rotation.setRange(-MAX_ROTATION, MAX_ROTATION)
        for slider in (self.horizontal, self.vertical, self.vignette, self.softness):
            slider.setRange(0, 100)
        self.zoom_value = qt.QtWidgets.QLabel()
        self.rotation_value = qt.QtWidgets.QLabel()
        self.vignette_value = qt.QtWidgets.QLabel()
        self.softness_value = qt.QtWidgets.QLabel()
        controls = (
            ("Zoom", self.zoom, self.zoom_value, "Zoom into the selected image."),
            ("Rotate", self.rotation, self.rotation_value, "Rotate the artwork clockwise and keep the frame filled."),
            ("Left / Right", self.horizontal, None, "Pan horizontally within the image."),
            ("Top / Bottom", self.vertical, None, "Pan vertically within the image."),
            ("Vignette", self.vignette, self.vignette_value, "Darken the edges. Set to 0% to turn the vignette off."),
            ("Softness", self.softness, self.softness_value, "Spread the vignette transition inward from the edges."),
        )
        for index, (title, slider, value, tip) in enumerate(controls):
            row, half = divmod(index, 2)
            column = half * 3
            slider.setAccessibleName(title)
            slider.setToolTip(tip)
            positions.addWidget(qt.QtWidgets.QLabel(title), row, column)
            positions.addWidget(slider, row, column + 1, 1, 1 if value is not None else 2)
            if value is not None:
                sample = "-180\u00b0" if slider is self.rotation else "100%"
                value.setMinimumWidth(value.fontMetrics().boundingRect(sample).width() + 2)
                positions.addWidget(value, row, column + 2)
        positions.setColumnStretch(1, 1)
        positions.setColumnStretch(4, 1)
        return positions
