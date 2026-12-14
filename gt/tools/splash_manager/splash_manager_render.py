"""Crop and composite Splash Manager artwork for preview and publication."""

from functools import lru_cache
import math
from pathlib import Path

from gt.tools.splash_manager import splash_manager_appearance as appearance
from gt.tools.splash_manager import splash_manager_model as library

SIZES = {"": (860, 500), "_150": (1290, 750), "_200": (1720, 1000)}
# Width and edge insets measured on the 860 x 500 reference splash.
LOGO_LAYOUT = {"maya": (156, 31, 34), "autodesk": (163, 23, 20)}


def crop_extent(width, height, zoom=library.MIN_ZOOM):
    """Calculates a zoomed splash-aspect crop that fits inside the source.

    Args:
        width (int): Source width.
        height (int): Source height.
        zoom (int): Zoom as a percentage of the largest fitting crop.

    Returns:
        tuple: Crop width and height in pixels.
    """
    base_width, base_height = SIZES[""]
    scale = 100 / max(library.MIN_ZOOM, min(library.MAX_ZOOM, zoom))
    crop_width = min(width, height * base_width / base_height)
    crop_height = min(height, width * base_height / base_width)
    return max(1, round(crop_width * scale)), max(1, round(crop_height * scale))


def rotation_geometry(width, height, zoom, angle):
    """Fits a rotated viewport inside the source and measures available pan travel.

    Args:
        width (int): Source width in pixels.
        height (int): Source height in pixels.
        zoom (int): Framing zoom percentage.
        angle (int): Clockwise rotation in degrees.

    Returns:
        tuple: Source pixels per base splash pixel, signed cosine and sine, and free source X/Y travel.
    """
    cosine = round(math.cos(math.radians(angle)), 12)
    sine = round(math.sin(math.radians(angle)), 12)
    frame_width, frame_height = SIZES[""]
    footprint_x = abs(cosine) * frame_width + abs(sine) * frame_height
    footprint_y = abs(sine) * frame_width + abs(cosine) * frame_height
    ratio = min(width / footprint_x, height / footprint_y) * 100 / zoom
    return ratio, cosine, sine, max(0, width - footprint_x * ratio), max(0, height - footprint_y * ratio)


def crop_splash(image, framing=(50, 50), size=None):
    """Crops the artwork within its bounds using the selected framing.

    Args:
        image (QImage): Decoded source artwork.
        framing (sequence): Pan percentages, optional zoom and clockwise rotation.
        size (tuple, optional): Output resolution for a rotated crop. Defaults to the base splash size.

    Returns:
        QImage: Framed artwork, at source crop resolution for an unrotated image.
    """
    horizontal, vertical, zoom = library.framing_values(framing)
    angle = library.framing_rotation(framing)
    if angle:
        from gt.ui.qt_import import QtCore, QtGui

        ratio, cosine, sine, travel_x, travel_y = rotation_geometry(image.width(), image.height(), zoom, angle)
        # Map screen-facing pan controls into the available source-axis travel.
        denominator = (abs(cosine) + abs(sine)) * 100
        pan_x = ((horizontal - 50) * cosine + (vertical - 50) * sine) / denominator
        pan_y = ((vertical - 50) * cosine - (horizontal - 50) * sine) / denominator
        width, height = size or SIZES[""]
        frame = QtGui.QImage(width, height, QtGui.QImage.Format_ARGB32_Premultiplied)
        frame.fill(0)
        painter = QtGui.QPainter(frame)
        try:
            painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
            painter.translate(width / 2, height / 2)
            painter.scale(width / (ratio * SIZES[""][0]), height / (ratio * SIZES[""][1]))
            painter.rotate(angle)
            painter.translate(-image.width() / 2 - pan_x * travel_x, -image.height() / 2 - pan_y * travel_y)
            bounds = QtCore.QRectF(image.rect())
            painter.drawImage(bounds, image, bounds)
        finally:
            painter.end()
        return frame
    width, height = crop_extent(image.width(), image.height(), zoom)
    left = round((image.width() - width) * horizontal / 100)
    top = round((image.height() - height) * vertical / 100)
    return image.copy(left, top, width, height)


@lru_cache(maxsize=2)
def _logo_image(brand):
    """Loads one bundled transparent logo on first use.

    Args:
        brand (str): Logo key from LOGO_LAYOUT.

    Returns:
        QImage: Decoded logo with transparency.

    Raises:
        OSError: If the logo asset is missing or unreadable.
    """
    from gt.ui.qt_import import QtGui

    path = Path(__file__).with_name("logos") / f"{brand}.png"
    image = QtGui.QImage(str(path))
    if image.isNull():
        raise OSError(f"Unable to read splash logo: {path}")
    return image


@lru_cache(maxsize=8)
def _custom_image(path, revision):
    """Decodes a custom logo once per file revision.

    Args:
        path (Path): Validated logo file in the preferences library.
        revision (tuple): Modification time and size used by the cache.

    Returns:
        QImage: Decoded custom PNG.
    """
    from gt.ui.qt_import import QtGui

    return QtGui.QImage(str(path), "PNG")


def resolve_artwork(settings, key, logo_dir):
    """Resolves per-image settings and any reusable custom logo for rendering.

    Args:
        settings (dict): Current library preferences.
        key (str): Image to prepare.
        logo_dir (Path): Shared custom logo folder.

    Returns:
        tuple: Appearance, optional custom image, and any missing-asset warning.
    """
    style = appearance.image_appearance(settings, key)
    if not style["custom"]["enabled"]:
        return style, None, ""
    name = style["custom_file"]
    if logo_dir and name:
        folder = Path(logo_dir)
        path = folder / name
        try:
            expected = folder.parent.parent.resolve() / folder.parent.name / folder.name / name
            if path.resolve() == expected and path.is_file():
                info = path.stat()
                image = _custom_image(path, (info.st_mtime_ns, info.st_size))
                if not image.isNull():
                    return style, image, ""
        except OSError:
            pass
    return style, None, f"Custom logo unavailable: {name or 'choose a PNG'}."


def _paint_vignette(painter, width, height, strength, softness):
    """Darkens the outer artwork with an elliptical gradient before drawing logos.

    Args:
        painter (QPainter): Active image painter.
        width (int): Splash width.
        height (int): Splash height.
        strength (int): Edge darkening as a percentage.
        softness (int): Width of the transition from clear to dark.
    """
    from gt.ui.qt_import import QtCore, QtGui

    painter.save()
    painter.scale(width, height)
    gradient = QtGui.QRadialGradient(0.5, 0.5, 0.71)
    inner = 0.25 + (50 - softness) * (0.0136 if softness < 50 else 0.005)
    gradient.setColorAt(inner, QtGui.QColor(0, 0, 0, 0))
    gradient.setColorAt(inner + (1 - inner) * (0.47 / 0.75), QtGui.QColor(0, 0, 0, round(strength * 1.12)))
    gradient.setColorAt(1.0, QtGui.QColor(0, 0, 0, round(strength * 2.4)))
    painter.setCompositionMode(QtGui.QPainter.CompositionMode_SourceAtop)
    painter.fillRect(QtCore.QRectF(0, 0, 1, 1), gradient)
    painter.restore()


def _shadow_mask(logo, size, radius):
    """Builds a padded black alpha mask using two small one-dimensional box filters.

    Args:
        logo (QImage): Logo with source transparency.
        size (QSize): Display size of the logo.
        radius (int): Shadow softness radius in output pixels.

    Returns:
        QImage: Black silhouette with transparent padding for the feathered edges.
    """
    from gt.ui.qt_import import QtGui, QtLib

    mask = logo.scaled(size, mode=QtLib.TransformationMode.SmoothTransformation)
    mask = mask.convertToFormat(QtGui.QImage.Format_ARGB32_Premultiplied)
    mask.setDevicePixelRatio(1.0)  # The mask size is already expressed in output pixels.
    brush = QtGui.QPainter(mask)
    brush.setCompositionMode(QtGui.QPainter.CompositionMode_SourceIn)
    brush.fillRect(mask.rect(), QtGui.QColor(0, 0, 0))
    brush.end()
    if not radius:
        return mask
    diameter = radius * 2
    for horizontal in (True, False):
        width = mask.width() + (diameter if horizontal else 0)
        height = mask.height() + (0 if horizontal else diameter)
        blurred = QtGui.QImage(width, height, mask.format())
        blurred.fill(0)
        brush = QtGui.QPainter(blurred)
        brush.setCompositionMode(QtGui.QPainter.CompositionMode_Plus)
        brush.setOpacity(1 / (diameter + 1))
        for offset in range(diameter + 1):
            brush.drawImage(offset if horizontal else 0, 0 if horizontal else offset, mask)
        brush.end()
        mask = blurred
    return mask


def _draw_logo(painter, rect, logo, config, scale):
    """Draws a logo and its configured shadow at the output resolution.

    Args:
        painter (QPainter): Active image painter.
        rect (QRect): Final logo bounds.
        logo (QImage): Decoded artwork with its original transparency.
        config (dict): Resolved appearance for this logo.
        scale (float): Output scale relative to the base splash.
    """
    if config.get("shadow"):
        softness = config.get("shadow_softness", appearance.DEFAULT_SHADOW_SOFTNESS)
        radius = round(8 * scale * softness / 100)
        mask = _shadow_mask(logo, rect.size(), radius)
        painter.save()
        painter.setOpacity(0.68)
        painter.drawImage(rect.left() + round(2 * scale) - radius, rect.top() + round(3 * scale) - radius, mask)
        painter.restore()
    painter.drawImage(rect, logo)


def _paint_logos(painter, width, height, style, custom):
    """Draws manual placements independently and stacks logos sharing a preset.

    Args:
        painter (QPainter): Active image painter.
        width (int): Output width.
        height (int): Output height.
        style (dict): Resolved per-image appearance.
        custom (QImage): Optional user logo.
    """
    from gt.ui.qt_import import QtCore

    scale = width / SIZES[""][0]
    gap = round(8 * scale)
    groups = {}
    for brand in appearance.DEFAULT_POSITIONS:
        config = style[brand]
        if not config["enabled"] or (brand == "custom" and custom is None):
            continue
        logo = custom if brand == "custom" else _logo_image(brand)
        base_width, margin_x, margin_y = LOGO_LAYOUT.get(brand, (156, 23, 20))
        ratio = base_width * scale / logo.width()
        if brand == "custom":
            ratio = min(ratio, 80 * scale / logo.height())
        ratio *= config.get("size", 100) / 100
        logo_width, logo_height = max(1, round(logo.width() * ratio)), max(1, round(logo.height() * ratio))
        margin_x, margin_y = round(margin_x * scale), round(margin_y * scale)
        position = config["position"]
        manual = isinstance(position, list)
        horizontal, vertical = position if manual else appearance.POSITIONS[position]
        left = round(margin_x + (width - 2 * margin_x - logo_width) * horizontal / 100)
        if manual:
            top = round(margin_y + (height - 2 * margin_y - logo_height) * vertical / 100)
            _draw_logo(painter, QtCore.QRect(left, top, logo_width, logo_height), logo, config, scale)
        else:
            layer = (logo, left, logo_width, logo_height, margin_y, config)
            groups.setdefault(position, []).append(layer)

    for position, layers in groups.items():
        vertical = appearance.POSITIONS[position][1]
        total = sum(layer[3] for layer in layers) + gap * (len(layers) - 1)
        offset = round((height - total) / 2) if vertical == 50 else 0
        for logo, left, logo_width, logo_height, margin_y, config in layers:
            if vertical != 50:
                offset = max(offset, margin_y)
            top = height - offset - logo_height if vertical == 100 else offset
            _draw_logo(painter, QtCore.QRect(left, top, logo_width, logo_height), logo, config, scale)
            offset += logo_height + gap


def compose_splash(cropped, size, settings=None, custom=None):
    """Composes a frame in output coordinates for preview or publication.

    Args:
        cropped (QImage): Framed background artwork.
        size (tuple): Requested width and height.
        settings (dict, optional): Resolved appearance or legacy global logo settings.
        custom (QImage, optional): Resolved custom PNG.

    Returns:
        QImage: Finished splash image.
    """
    from gt.ui.qt_import import QtGui, QtLib

    width, height = size
    frame = cropped.scaled(width, height, mode=QtLib.TransformationMode.SmoothTransformation)
    style = settings if settings and "maya" in settings else appearance.image_appearance(settings or {}, "")
    if not style["vignette"] and not any(style[brand]["enabled"] for brand in appearance.DEFAULT_POSITIONS):
        return frame
    frame = frame.convertToFormat(QtGui.QImage.Format_ARGB32_Premultiplied)
    painter = QtGui.QPainter(frame)
    try:
        if style["vignette"]:
            softness = style.get("softness", appearance.DEFAULT_SOFTNESS)
            _paint_vignette(painter, width, height, style["vignette"], softness)
        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        _paint_logos(painter, width, height, style, custom)
    finally:
        painter.end()
    return frame


def render_sizes(image, framing=(50, 50), settings=None, custom=None):
    """Encodes the composed splash at Maya's three supported display scales.

    Args:
        image (QImage): Decoded artwork.
        framing (sequence): Horizontal and vertical percentages, optional zoom and clockwise rotation.
        settings (dict, optional): Resolved per-image appearance.
        custom (QImage, optional): Resolved custom PNG.

    Returns:
        dict: PNG bytes keyed by size suffix.
    """
    from gt.ui.qt_import import QtCore

    unrotated = None if library.framing_rotation(framing) else crop_splash(image, framing)
    images = {}
    for suffix, size in SIZES.items():
        cropped = unrotated if unrotated is not None else crop_splash(image, framing, size)
        frame = compose_splash(cropped, size, settings, custom)
        buffer = QtCore.QBuffer()
        buffer.open(QtCore.QIODevice.WriteOnly)
        if not frame.save(buffer, "PNG"):
            raise OSError("Unable to encode splash PNG.")
        images[suffix] = bytes(buffer.data())
    return images
