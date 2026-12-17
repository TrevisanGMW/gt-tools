"""Playback and framing for the Splash Manager preview."""

from copy import deepcopy

from gt.tools.splash_manager import splash_manager_appearance as appearance
from gt.tools.splash_manager import splash_manager_model as library
from gt.tools.splash_manager import splash_manager_render as render
from gt.tools.splash_manager import splash_manager_runtime as runtime
from gt.ui import qt_import as qt


def source_label(key):
    """Identifies the source of an entry.

    Args:
        key (str): Library entry ID.

    Returns:
        str: Source label for the list and preview.
    """
    if key == library.ORIGINAL:
        return "Maya"
    return "Package" if key.startswith("bundled/") else "Custom"


class PlaybackPreview:
    """Displays one selected image or plays a temporary preview of the draft playlist."""

    def __init__(self, view, controller):
        """Connects playback and crop position controls.

        Args:
            view (SplashManagerView): Manager window.
            controller (SplashManagerController): Owner of the editable playlist.
        """
        self.view = view
        self.controller = controller
        self.timer = qt.QtCore.QTimer(view)
        self.timer.setInterval(1250)
        self.timer.timeout.connect(self.advance)
        self.sequence = []
        self.index = 0
        self.key = ""
        self.image = None
        self.source_revision = None
        view.play.clicked.connect(self.toggle)
        view.horizontal.valueChanged.connect(self.adjust)
        view.vertical.valueChanged.connect(self.adjust)
        view.zoom.valueChanged.connect(self.adjust)
        view.rotation.valueChanged.connect(self.adjust)
        view.vignette.valueChanged.connect(self.adjust_appearance)
        view.softness.valueChanged.connect(self.adjust_appearance)
        view.logos.changed.connect(self.adjust_appearance)

    def toggle(self):
        """Starts a preview from the draft settings or returns to the selected artwork."""
        if self.sequence:
            self.stop()
            return
        try:
            self.sequence = self.controller.preview_sequence()
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.view.status.setText(str(error))
            return
        if self.sequence:
            self.index = 0
            self.view.play.setText("Stop Preview")
            self.advance()
            self.timer.start()

    def advance(self):
        """Shows the next entry and ends playback after the final frame's interval."""
        if self.index >= len(self.sequence):
            self.stop()
            return
        key = self.sequence[self.index]
        self.index += 1
        self.show(key)

    def stop(self):
        """Stops timed playback and restores the selected library entry."""
        self.timer.stop()
        self.sequence = []
        self.view.play.setText("Preview Rotation")
        self.show(self.controller.selected_key())

    def show(self, key):
        """Loads the requested entry and refreshes its applicable crop controls.

        Args:
            key (str): Image ID, or an empty string for no selection.
        """
        self.key = key
        path = runtime.original_preview_path() if key == library.ORIGINAL else self.controller.paths.get(key)
        revision = (path, self.controller.files.get(key))
        if revision != self.source_revision:
            self.image = runtime.read_image(path) if path else None
            self.source_revision = revision
        self.sync_framing()
        self.sync_appearance()
        title = library.image_title(key, self.controller.draft["display_names"])
        caption = f"{title}  ·  {source_label(key)}" if key else ""
        if self.sequence:
            caption = f"{self.index} / {len(self.sequence)}    {caption}"
        elif key and self.controller.draft["mode"] == "Fixed Image" and key == self.controller.draft["fixed"]:
            caption = f"Fixed Image  ·  {caption}"
        self.caption = caption
        self.draw()

    def sync_framing(self):
        """Refreshes zoom and enables each pan axis only when it can move."""
        framing = self.controller.draft["framing"].get(self.key)
        horizontal, vertical, zoom = library.framing_values(framing)
        rotation = library.framing_rotation(framing)
        editable = self.key in self.controller.paths and self.image is not None and not self.image.isNull()
        width, height = (self.image.width(), self.image.height()) if editable else (0, 0)
        if editable and rotation:
            _, cosine, sine, travel_x, travel_y = render.rotation_geometry(width, height, zoom, rotation)
            can_pan_x = abs(cosine) * travel_x + abs(sine) * travel_y >= 0.5
            can_pan_y = abs(sine) * travel_x + abs(cosine) * travel_y >= 0.5
        else:
            crop_width, crop_height = render.crop_extent(width, height, zoom)
            can_pan_x, can_pan_y = width > crop_width, height > crop_height
        self.view.zoom_value.setText(f"{zoom}%")
        self.view.rotation_value.setText(f"{rotation}°")
        for slider, value, allowed in (
            (self.view.horizontal, horizontal, can_pan_x),
            (self.view.vertical, vertical, can_pan_y),
            (self.view.zoom, zoom, editable),
            (self.view.rotation, rotation, editable),
        ):
            slider.blockSignals(True)
            slider.setValue(round(value))
            slider.blockSignals(False)
            slider.setEnabled(allowed and not self.sequence)

    def sync_appearance(self):
        """Loads the selected image's appearance without generating draft edits."""
        style = appearance.image_appearance(self.controller.draft, self.key)
        self.view.tabs.setEnabled(self.key in self.controller.paths and not self.sequence)
        self.view.logos.set_values(style, self.controller.logo_files)
        for slider, value in ((self.view.vignette, style["vignette"]), (self.view.softness, style["softness"])):
            slider.blockSignals(True)
            slider.setValue(value)
            slider.blockSignals(False)
        self.update_vignette_controls()

    def update_vignette_controls(self):
        """Reflects vignette strength and the available softness adjustment."""
        strength = self.view.vignette.value()
        self.view.vignette_value.setText(f"{strength}%")
        self.view.softness_value.setText(f"{self.view.softness.value()}%")
        self.view.softness.setEnabled(strength > 0)

    def adjust(self):
        """Stores pan and zoom for the selected artwork and previews the draft."""
        if self.key not in self.controller.paths or self.sequence:
            return
        framing = self.controller.draft["framing"]
        values = [self.view.horizontal.value(), self.view.vertical.value()]
        if self.view.zoom.value() != library.MIN_ZOOM or self.view.rotation.value():
            values.append(self.view.zoom.value())
        if self.view.rotation.value():
            values.append(self.view.rotation.value())
        if values == [50, 50] and self.key not in self.controller.saved["framing"]:
            framing.pop(self.key, None)
        else:
            framing[self.key] = values
        self.sync_framing()
        self.draw()
        self.controller.update_actions()

    def adjust_appearance(self):
        """Updates only the current image and draws the unsaved result."""
        if self.key not in self.controller.paths or self.sequence:
            return
        style = deepcopy(self.view.logos.values)
        style["vignette"] = self.view.vignette.value()
        style["softness"] = self.view.softness.value()
        appearances = self.controller.draft["appearance"]
        if style == appearance.image_appearance({}, self.key):
            appearances.pop(self.key, None)
        else:
            appearances[self.key] = style
        self.update_vignette_controls()
        self.draw()
        self.controller.update_actions()

    def draw(self):
        """Displays the installed native image or the composed managed splash."""
        self.view.caption.setText(self.caption)
        if self.image is None or self.image.isNull():
            if self.key == library.ORIGINAL:
                message = "Maya Uses Its Installed Splash"
            else:
                message = "Unreadable Image" if self.key else "Select an Image"
            self.view.preview.set_image(message=message)
            return
        if self.key == library.ORIGINAL:
            self.view.preview.set_image(self.image)
            return
        settings = self.controller.draft
        framing = settings["framing"].get(self.key)
        horizontal, vertical, zoom = library.framing_values(framing)
        cropped = render.crop_splash(self.image, framing)
        try:
            style, custom, warning = render.resolve_artwork(settings, self.key, self.controller.model.logo_dir)
            count = sum(bool(style[brand]["enabled"]) for brand in ("maya", "autodesk")) + (custom is not None)
            labels = [self.caption]
            if count:
                labels.append(f"+{count} Logo" if count == 1 else f"+{count} Logos")
            panned = ((horizontal != 50 and cropped.width() < self.image.width())
                      or (vertical != 50 and cropped.height() < self.image.height()))
            if zoom != library.MIN_ZOOM or library.framing_rotation(framing) or panned or style["vignette"]:
                labels.append("+ Edits")
            if warning:
                labels.append(warning)
            self.view.caption.setText("  ·  ".join(labels))
            image = render.compose_splash(cropped, render.SIZES[""], style, custom)
        except OSError as error:
            self.view.preview.set_image(message=str(error))
        else:
            self.view.preview.set_image(image)
