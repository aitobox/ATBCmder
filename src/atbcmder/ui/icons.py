"""
Vector SF Symbols-style Icon Generator for ATBCmder.
Renders crisp, resolution-independent monochrome vector icons with full theme adaptability.
"""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPainterPath, QColor, QPen, QBrush

logger = logging.getLogger(__name__)


def _get_theme_icon_color(color: QColor | str | None = None) -> QColor:
    if color is not None:
        return QColor(color) if isinstance(color, str) else color
    try:
        from ..core.theme_manager import ThemeManager
        manager = ThemeManager.instance()
        if manager.get_theme() == "stylish":
            return QColor(manager.tokens().text)
        if manager.is_dark():
            return QColor("#E5E5EA")
    except Exception as exc:  # Theme lookup is cosmetic; fall back to the light palette.
        logger.debug("ThemeManager icon color lookup failed: %s", exc)
    return QColor("#2C2C2E")


# Mac displays top out at DPR 2.0; a 3x raster is never shown there.
_SYMBOL_DPR = 2 if sys.platform == "darwin" else 3

_symbol_icon_cache: dict[tuple[str, int, str], QIcon] = {}
_alert_badge_cache: dict[tuple[str, int, str, bool], QIcon] = {}


def clear_symbol_icon_cache() -> None:
    """Clear the cached symbol vector icons."""
    _symbol_icon_cache.clear()
    _alert_badge_cache.clear()


def get_symbol_icon(name: str, size: int = 32, color: QColor | str | None = None) -> QIcon:
    """
    Generate a crisp vector QIcon for the given symbol name with caching.
    """
    icon_color = _get_theme_icon_color(color)
    color_hex = icon_color.name(QColor.NameFormat.HexArgb)
    cache_key = (name, size, color_hex)
    if cache_key in _symbol_icon_cache:
        return _symbol_icon_cache[cache_key]

    pixmap = QPixmap(size * _SYMBOL_DPR, size * _SYMBOL_DPR)
    pixmap.setDevicePixelRatio(_SYMBOL_DPR)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    pen = QPen(icon_color)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

    s = float(size)
    c = s / 2.0

    if name in ("up", "arrow_up", "chevron_up"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        path = QPainterPath()
        path.moveTo(s * 0.16, s * 0.62)
        path.lineTo(c, s * 0.28)
        path.lineTo(s * 0.84, s * 0.62)
        painter.drawPath(path)

    elif name == "home":
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Roof
        path = QPainterPath()
        path.moveTo(s * 0.12, s * 0.46)
        path.lineTo(c, s * 0.16)
        path.lineTo(s * 0.88, s * 0.46)
        painter.drawPath(path)
        # Body
        body = QRectF(s * 0.22, s * 0.46, s * 0.56, s * 0.40)
        painter.drawRoundedRect(body, 2.0, 2.0)
        # Door
        door = QRectF(s * 0.40, s * 0.60, s * 0.20, s * 0.26)
        painter.drawRoundedRect(door, 1.0, 1.0)

    elif name in ("root", "slash"):
        pen.setWidthF(max(1.6, s * 0.075))
        painter.setPen(pen)
        painter.drawLine(QPointF(s * 0.72, s * 0.16), QPointF(s * 0.28, s * 0.84))

    elif name in ("star", "hotlist", "bookmark"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        points = [
            (c, s * 0.12),
            (s * 0.61, s * 0.35),
            (s * 0.88, s * 0.38),
            (s * 0.67, s * 0.58),
            (s * 0.74, s * 0.86),
            (c, s * 0.72),
            (s * 0.26, s * 0.86),
            (s * 0.33, s * 0.58),
            (s * 0.12, s * 0.38),
            (s * 0.39, s * 0.35),
        ]
        path.moveTo(points[0][0], points[0][1])
        for x, y in points[1:]:
            path.lineTo(x, y)
        path.closeSubpath()
        painter.drawPath(path)

    elif name in ("history", "clock"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        r = s * 0.38
        painter.drawEllipse(QPointF(c, c), r, r)
        # Clock hands (10:10)
        painter.drawLine(QPointF(c, c), QPointF(c, s * 0.24))
        painter.drawLine(QPointF(c, c), QPointF(s * 0.72, c))

    elif name in ("equal", "sync"):
        pen.setWidthF(max(1.6, s * 0.075))
        painter.setPen(pen)
        painter.drawLine(QPointF(s * 0.18, s * 0.38), QPointF(s * 0.82, s * 0.38))
        painter.drawLine(QPointF(s * 0.18, s * 0.62), QPointF(s * 0.82, s * 0.62))

    elif name in ("search", "magnifier"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        mr = s * 0.26
        mc = QPointF(s * 0.42, s * 0.42)
        painter.drawEllipse(mc, mr, mr)
        painter.drawLine(QPointF(s * 0.58, s * 0.58), QPointF(s * 0.84, s * 0.84))

    elif name == "zoom_in":
        pen.setWidthF(max(1.6, s * 0.08))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        mr = s * 0.28
        mc = QPointF(s * 0.40, s * 0.40)
        painter.drawEllipse(mc, mr, mr)
        painter.drawLine(QPointF(s * 0.58, s * 0.58), QPointF(s * 0.86, s * 0.86))
        # Plus
        painter.drawLine(QPointF(s * 0.28, s * 0.40), QPointF(s * 0.52, s * 0.40))
        painter.drawLine(QPointF(s * 0.40, s * 0.28), QPointF(s * 0.40, s * 0.52))

    elif name == "zoom_out":
        pen.setWidthF(max(1.6, s * 0.08))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        mr = s * 0.28
        mc = QPointF(s * 0.40, s * 0.40)
        painter.drawEllipse(mc, mr, mr)
        painter.drawLine(QPointF(s * 0.58, s * 0.58), QPointF(s * 0.86, s * 0.86))
        # Minus
        painter.drawLine(QPointF(s * 0.28, s * 0.40), QPointF(s * 0.52, s * 0.40))

    elif name in ("rotate_left", "rotate_ccw"):
        pen.setWidthF(max(1.8, s * 0.085))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        rect_arc = QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68)
        painter.drawArc(rect_arc, 45 * 16, 270 * 16)
        # Arrowhead
        path = QPainterPath()
        path.moveTo(s * 0.10, s * 0.42)
        path.lineTo(s * 0.24, s * 0.18)
        path.lineTo(s * 0.38, s * 0.42)
        painter.drawPath(path)

    elif name in ("rotate_right", "rotate_cw"):
        pen.setWidthF(max(1.8, s * 0.085))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        rect_arc = QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68)
        painter.drawArc(rect_arc, 65 * 16, -270 * 16)
        # Arrowhead
        path = QPainterPath()
        path.moveTo(s * 0.90, s * 0.42)
        path.lineTo(s * 0.76, s * 0.18)
        path.lineTo(s * 0.62, s * 0.42)
        painter.drawPath(path)

    elif name in ("plus", "add"):
        pen.setWidthF(max(2.0, s * 0.10))
        painter.setPen(pen)
        painter.drawLine(QPointF(c, s * 0.18), QPointF(c, s * 0.82))
        painter.drawLine(QPointF(s * 0.18, c), QPointF(s * 0.82, c))

    elif name == "settings":
        import math
        pen.setWidthF(max(1.5, s * 0.08))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        outer_r = s * 0.36
        inner_r = s * 0.25
        hole_r = s * 0.13
        gear = QPainterPath()
        teeth = 8
        for i in range(teeth * 2):
            angle = (i * math.pi) / teeth
            r = outer_r if i % 2 == 0 else inner_r
            pt = QPointF(c + r * math.cos(angle), c + r * math.sin(angle))
            if i == 0:
                gear.moveTo(pt)
            else:
                gear.lineTo(pt)
        gear.closeSubpath()
        painter.drawPath(gear)
        painter.drawEllipse(QPointF(c, c), hole_r, hole_r)

    elif name in ("app", "window"):
        pen.setWidthF(max(1.5, s * 0.08))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(s * 0.14, s * 0.16, s * 0.72, s * 0.68), 2.0, 2.0)
        painter.drawLine(QPointF(s * 0.14, s * 0.34), QPointF(s * 0.86, s * 0.34))

    elif name in ("document", "file", "view_doc"):
        pen.setWidthF(max(1.5, s * 0.08))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        doc = QPainterPath()
        doc.moveTo(s * 0.22, s * 0.14)
        doc.lineTo(s * 0.62, s * 0.14)
        doc.lineTo(s * 0.78, s * 0.30)
        doc.lineTo(s * 0.78, s * 0.86)
        doc.lineTo(s * 0.22, s * 0.86)
        doc.closeSubpath()
        painter.drawPath(doc)
        painter.drawLine(QPointF(s * 0.34, s * 0.48), QPointF(s * 0.66, s * 0.48))
        painter.drawLine(QPointF(s * 0.34, s * 0.64), QPointF(s * 0.66, s * 0.64))

    elif name == "save":
        pen.setWidthF(max(1.5, s * 0.08))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68), 1.8, 1.8)
        painter.drawRect(QRectF(s * 0.30, s * 0.16, s * 0.36, s * 0.24))
        painter.drawRect(QRectF(s * 0.30, s * 0.56, s * 0.40, s * 0.28))

    elif name in ("folder", "dir"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(s * 0.14, s * 0.78)
        path.lineTo(s * 0.14, s * 0.28)
        path.lineTo(s * 0.40, s * 0.28)
        path.lineTo(s * 0.50, s * 0.38)
        path.lineTo(s * 0.86, s * 0.38)
        path.lineTo(s * 0.86, s * 0.78)
        path.closeSubpath()
        painter.drawPath(path)

    elif name in ("lock", "padlock"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Shackle (top loop)
        shackle = QPainterPath()
        shackle_rect = QRectF(s * 0.30, s * 0.16, s * 0.40, s * 0.38)
        shackle.arcMoveTo(shackle_rect, 0)
        shackle.arcTo(shackle_rect, 0, 180)
        shackle.lineTo(s * 0.30, s * 0.50)
        painter.drawPath(shackle)
        # Lock body
        body = QRectF(s * 0.22, s * 0.46, s * 0.56, s * 0.42)
        painter.drawRoundedRect(body, 2.0, 2.0)
        # Keyhole / pin dot
        painter.setBrush(QBrush(icon_color))
        painter.drawEllipse(QPointF(c, s * 0.62), s * 0.06, s * 0.06)
        painter.drawLine(QPointF(c, s * 0.62), QPointF(c, s * 0.74))

    elif name in ("edit_path", "pencil"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Angled pencil body + nib pointing down-left, plus short path baseline
        pencil = QPainterPath()
        pencil.moveTo(s * 0.64, s * 0.16)
        pencil.lineTo(s * 0.84, s * 0.36)
        pencil.lineTo(s * 0.36, s * 0.84)
        pencil.lineTo(s * 0.14, s * 0.86)
        pencil.lineTo(s * 0.16, s * 0.64)
        pencil.closeSubpath()
        painter.drawPath(pencil)
        painter.drawLine(QPointF(s * 0.54, s * 0.26), QPointF(s * 0.74, s * 0.46))
        painter.drawLine(QPointF(s * 0.48, s * 0.84), QPointF(s * 0.86, s * 0.84))

    elif name == "empty_box":
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(s * 0.16, s * 0.34)
        path.lineTo(s * 0.84, s * 0.34)
        path.lineTo(s * 0.74, s * 0.82)
        path.lineTo(s * 0.26, s * 0.82)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(s * 0.10, s * 0.34), QPointF(s * 0.90, s * 0.34))

    elif name == "desktop":
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(s * 0.12, s * 0.18, s * 0.76, s * 0.50), 2.0, 2.0)
        painter.drawLine(QPointF(c, s * 0.68), QPointF(c, s * 0.84))
        painter.drawLine(QPointF(s * 0.32, s * 0.84), QPointF(s * 0.68, s * 0.84))

    elif name == "downloads":
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QPointF(c, s * 0.16), QPointF(c, s * 0.66))
        arrow = QPainterPath()
        arrow.moveTo(s * 0.30, s * 0.48)
        arrow.lineTo(c, s * 0.68)
        arrow.lineTo(s * 0.70, s * 0.48)
        painter.drawPath(arrow)
        tray = QPainterPath()
        tray.moveTo(s * 0.16, s * 0.68)
        tray.lineTo(s * 0.16, s * 0.84)
        tray.lineTo(s * 0.84, s * 0.84)
        tray.lineTo(s * 0.84, s * 0.68)
        painter.drawPath(tray)

    elif name == "applications":
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        tile = s * 0.30
        painter.drawRoundedRect(QRectF(s * 0.14, s * 0.14, tile, tile), 2.0, 2.0)
        painter.drawRoundedRect(QRectF(s * 0.56, s * 0.14, tile, tile), 2.0, 2.0)
        painter.drawRoundedRect(QRectF(s * 0.14, s * 0.56, tile, tile), 2.0, 2.0)
        painter.drawRoundedRect(QRectF(s * 0.56, s * 0.56, tile, tile), 2.0, 2.0)

    elif name == "pictures":
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(s * 0.14, s * 0.20, s * 0.72, s * 0.60), 2.0, 2.0)
        painter.drawEllipse(QPointF(s * 0.34, s * 0.38), s * 0.065, s * 0.065)
        mountain = QPainterPath()
        mountain.moveTo(s * 0.16, s * 0.72)
        mountain.lineTo(s * 0.42, s * 0.48)
        mountain.lineTo(s * 0.58, s * 0.62)
        mountain.lineTo(s * 0.72, s * 0.48)
        mountain.lineTo(s * 0.84, s * 0.64)
        painter.drawPath(mountain)

    elif name == "music":
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        beam = QPainterPath()
        beam.moveTo(s * 0.38, s * 0.72)
        beam.lineTo(s * 0.38, s * 0.24)
        beam.lineTo(s * 0.78, s * 0.16)
        beam.lineTo(s * 0.78, s * 0.64)
        painter.drawPath(beam)
        painter.drawEllipse(QPointF(s * 0.28, s * 0.74), s * 0.10, s * 0.08)
        painter.drawEllipse(QPointF(s * 0.68, s * 0.66), s * 0.10, s * 0.08)

    elif name in ("movies", "videos"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(s * 0.12, s * 0.22, s * 0.76, s * 0.56), 2.2, 2.2)
        play = QPainterPath()
        play.moveTo(s * 0.42, s * 0.36)
        play.lineTo(s * 0.64, c)
        play.lineTo(s * 0.42, s * 0.64)
        play.closeSubpath()
        painter.drawPath(play)

    elif name == "cloud":
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        cloud = QPainterPath()
        cloud.moveTo(s * 0.26, s * 0.74)
        cloud.cubicTo(s * 0.10, s * 0.74, s * 0.08, s * 0.48, s * 0.26, s * 0.44)
        cloud.cubicTo(s * 0.28, s * 0.24, s * 0.56, s * 0.18, s * 0.68, s * 0.36)
        cloud.cubicTo(s * 0.88, s * 0.36, s * 0.92, s * 0.74, s * 0.74, s * 0.74)
        cloud.closeSubpath()
        painter.drawPath(cloud)

    elif name in ("computer", "mac"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(s * 0.18, s * 0.20, s * 0.64, s * 0.46), 2.0, 2.0)
        painter.drawLine(QPointF(s * 0.10, s * 0.76), QPointF(s * 0.90, s * 0.76))

    elif name in ("drive", "external_drive"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(s * 0.14, s * 0.28, s * 0.72, s * 0.46), 2.4, 2.4)
        painter.drawLine(QPointF(s * 0.16, s * 0.56), QPointF(s * 0.84, s * 0.56))
        painter.setBrush(QBrush(icon_color))
        painter.drawEllipse(QPointF(s * 0.70, s * 0.65), s * 0.035, s * 0.035)

    elif name in ("network", "globe"):
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        r = s * 0.36
        painter.drawEllipse(QPointF(c, c), r, r)
        painter.drawEllipse(QPointF(c, c), s * 0.17, r)
        painter.drawLine(QPointF(s * 0.14, c), QPointF(s * 0.86, c))

    elif name == "eject":
        pen.setWidthF(max(1.5, s * 0.068))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        tri = QPainterPath()
        tri.moveTo(c, s * 0.18)
        tri.lineTo(s * 0.80, s * 0.58)
        tri.lineTo(s * 0.20, s * 0.58)
        tri.closeSubpath()
        painter.drawPath(tri)
        painter.drawLine(QPointF(s * 0.20, s * 0.76), QPointF(s * 0.80, s * 0.76))

    else:
        # Fallback default square
        pen.setWidthF(1.5)
        painter.setPen(pen)
        painter.drawRect(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60))

    painter.end()
    icon = QIcon(pixmap)
    if len(_symbol_icon_cache) >= 128:
        _symbol_icon_cache.clear()
    _symbol_icon_cache[cache_key] = icon
    return icon


_PROTOCOL_ICON_NAMES: dict[str, str] = {
    "sftp": "lock",
    "ftps": "lock",
    "ftp": "folder",
    "smb": "computer",
    "webdav": "globe",
    "webdavs": "globe",
    "gdrive": "cloud",
    "dropbox": "cloud",
}


def get_protocol_icon(
    scheme: str,
    size: int = 18,
    color: QColor | str | None = None,
) -> QIcon:
    """Return a crisp monochrome vector icon for a network VFS protocol scheme."""
    icon_name = _PROTOCOL_ICON_NAMES.get((scheme or "").lower(), "network")
    return get_symbol_icon(icon_name, size=size, color=color)


def get_alert_badge_icon(kind: str, size: int = 40) -> QIcon:
    """Return a high-DPI tinted circular semantic alert badge icon.

    Supported *kind* values: ``"info"``, ``"question"``, ``"warning"``,
    ``"critical"``, ``"conflict"``. Colors are sourced from ``ThemeTokens``
    so light, dark, and high-contrast modes all stay legible.
    """
    from ..core.theme_manager import ThemeManager

    tm = ThemeManager.instance()
    tokens = tm.tokens()
    dark = tm.is_dark()
    normalized = (kind or "info").lower()
    if normalized == "critical":
        tint = QColor(tokens.danger)
    elif normalized in ("warning", "conflict"):
        tint = QColor(tokens.warning)
    else:
        tint = QColor(tokens.accent)

    cache_key = (normalized, size, tint.name(QColor.NameFormat.HexArgb), dark)
    cached = _alert_badge_cache.get(cache_key)
    if cached is not None:
        return cached

    pixmap = QPixmap(size * _SYMBOL_DPR, size * _SYMBOL_DPR)
    pixmap.setDevicePixelRatio(_SYMBOL_DPR)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    try:
        s = float(size)
        c = s / 2.0
        radius = s * 0.44

        # Soft tinted circular surface + subtle ring
        fill_color = QColor(tint)
        fill_color.setAlpha(52 if dark else 36)
        ring_color = QColor(tint)
        ring_color.setAlpha(95)

        painter.setBrush(QBrush(fill_color))
        ring_pen = QPen(ring_color, max(1.0, s * 0.03))
        painter.setPen(ring_pen)
        painter.drawEllipse(QPointF(c, c), radius, radius)

        glyph_pen = QPen(tint, max(1.8, s * 0.068))
        glyph_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        glyph_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(glyph_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if normalized == "info":
            painter.setBrush(QBrush(tint))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(c, s * 0.31), s * 0.048, s * 0.048)
            painter.setPen(glyph_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(QPointF(c, s * 0.45), QPointF(c, s * 0.69))

        elif normalized == "question":
            arc_rect = QRectF(s * 0.38, s * 0.27, s * 0.24, s * 0.20)
            q_path = QPainterPath()
            q_path.arcMoveTo(arc_rect, 175)
            q_path.arcTo(arc_rect, 175, -235)
            q_path.quadTo(QPointF(c, s * 0.51), QPointF(c, s * 0.56))
            painter.drawPath(q_path)
            painter.setBrush(QBrush(tint))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(c, s * 0.69), s * 0.046, s * 0.046)

        elif normalized == "warning":
            tri = QPainterPath()
            tri.moveTo(c, s * 0.27)
            tri.lineTo(s * 0.72, s * 0.68)
            tri.lineTo(s * 0.28, s * 0.68)
            tri.closeSubpath()
            painter.drawPath(tri)
            inner_pen = QPen(tint, max(1.6, s * 0.056))
            inner_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(inner_pen)
            painter.drawLine(QPointF(c, s * 0.42), QPointF(c, s * 0.54))
            painter.setBrush(QBrush(tint))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(c, s * 0.615), s * 0.036, s * 0.036)

        elif normalized == "critical":
            off = s * 0.16
            painter.drawLine(QPointF(c - off, c - off), QPointF(c + off, c + off))
            painter.drawLine(QPointF(c + off, c - off), QPointF(c - off, c + off))

        elif normalized == "conflict":
            # Overlapping rounded document outlines symbolizing a file/dir collision
            doc_pen = QPen(tint, max(1.4, s * 0.052))
            doc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            doc_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(doc_pen)
            back_doc = QRectF(s * 0.28, s * 0.28, s * 0.30, s * 0.36)
            painter.drawRoundedRect(back_doc, s * 0.05, s * 0.05)
            front_fill = QColor(tokens.surface)
            painter.setBrush(QBrush(front_fill))
            front_doc = QRectF(s * 0.42, s * 0.36, s * 0.30, s * 0.36)
            painter.drawRoundedRect(front_doc, s * 0.05, s * 0.05)
            # Small swap/arrow cue inside front document
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(QPointF(s * 0.49, s * 0.50), QPointF(s * 0.65, s * 0.50))
            painter.drawLine(QPointF(s * 0.49, s * 0.59), QPointF(s * 0.61, s * 0.59))

        else:
            painter.setBrush(QBrush(tint))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(c, s * 0.31), s * 0.048, s * 0.048)
            painter.setPen(glyph_pen)
            painter.drawLine(QPointF(c, s * 0.45), QPointF(c, s * 0.69))
    finally:
        painter.end()

    icon = QIcon(pixmap)
    if len(_alert_badge_cache) >= 64:
        _alert_badge_cache.clear()
    _alert_badge_cache[cache_key] = icon
    return icon
