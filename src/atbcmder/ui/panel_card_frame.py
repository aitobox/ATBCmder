"""Continuous rounded card + active folder-tab frame for Stylish file panels."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    from ..core.theme_tokens import ThemeTokens
    from .file_panel import FilePanel

TabPositionMode = Literal["top", "bottom"]

CARD_RADIUS: float = 10.0
TAB_RADIUS: float = 9.0
ALIGN_TOLERANCE: float = 1.5


@dataclass(frozen=True, slots=True)
class PanelCardGeometry:
    """Resolved panel card and active tab rectangles in FilePanel coordinates."""

    card_rect: QRectF
    tab_rect: QRectF | None = None
    tab_position: TabPositionMode = "top"
    rtl: bool = False
    active: bool = False
    high_contrast: bool = False


def is_high_contrast_tokens(tokens: ThemeTokens) -> bool:
    """Return True when *tokens* were resolved in Increase Contrast mode."""
    return tokens.hairline == tokens.border


def panel_card_stroke_width(*, active: bool, high_contrast: bool) -> float:
    """Return stroke width in logical pixels for active / inactive / HC state."""
    if active:
        return 2.0 if high_contrast else 1.5
    return 1.0


def panel_card_border_color(tokens: ThemeTokens, *, active: bool) -> str:
    """Return semantic border token for active or inactive panel state."""
    return tokens.active_panel_border if active else tokens.inactive_panel_border


def compute_card_corner_radii(
    card_rect: QRectF,
    tab_rect: QRectF | None,
    *,
    tab_position: TabPositionMode = "top",
    card_radius: float = CARD_RADIUS,
    align_tolerance: float = ALIGN_TOLERANCE,
) -> tuple[float, float, float, float]:
    """Return ``(top_left, top_right, bottom_right, bottom_left)`` card corner radii.

    When the active tab's outer edge aligns with the card's outer edge (e.g. tab 0
    on the left in LTR or on the right in RTL), that card corner becomes square
    (``0.0``) so the vertical border flows straight from the tab's rounded corner.
    """
    if card_rect.isEmpty():
        return (0.0, 0.0, 0.0, 0.0)
    rc = min(card_radius, card_rect.width() / 2.0, card_rect.height() / 2.0)
    if tab_rect is None or tab_rect.isEmpty():
        return (rc, rc, rc, rc)

    tl = max(card_rect.left(), tab_rect.left())
    tr_x = min(card_rect.right(), tab_rect.right())
    if tr_x - tl < 2.0:
        return (rc, rc, rc, rc)

    flush_left = abs(tl - card_rect.left()) <= align_tolerance
    flush_right = abs(card_rect.right() - tr_x) <= align_tolerance
    r_left = 0.0 if flush_left else min(rc, max(0.0, tl - card_rect.left()))
    r_right = 0.0 if flush_right else min(rc, max(0.0, card_rect.right() - tr_x))

    if tab_position == "bottom":
        return (rc, rc, r_right, r_left)
    return (r_left, r_right, rc, rc)


def compute_start_corner_radius(
    card_rect: QRectF,
    tab_rect: QRectF | None,
    *,
    rtl: bool = False,
    tab_position: TabPositionMode = "top",
    card_radius: float = CARD_RADIUS,
    align_tolerance: float = ALIGN_TOLERANCE,
) -> float:
    """Return the start-side tab-facing card corner radius (0 when flush, 10 otherwise)."""
    tl_r, tr_r, br_r, bl_r = compute_card_corner_radii(
        card_rect,
        tab_rect,
        tab_position=tab_position,
        card_radius=card_radius,
        align_tolerance=align_tolerance,
    )
    if tab_position == "bottom":
        return br_r if rtl else bl_r
    return tr_r if rtl else tl_r


def build_panel_card_path(
    card_rect: QRectF,
    tab_rect: QRectF | None = None,
    *,
    tab_position: TabPositionMode = "top",
    card_radius: float = CARD_RADIUS,
    tab_radius: float = TAB_RADIUS,
    stroke_width: float = 1.0,
    align_tolerance: float = ALIGN_TOLERANCE,
) -> QPainterPath:
    """Build ONE closed continuous ``QPainterPath`` fusing *card_rect* and *tab_rect*.

    Coordinates are inset by ``stroke_width / 2`` (``0.5px`` for ``1px`` strokes,
    ``0.75px`` for ``1.5px`` strokes, ``1.0px`` for ``2px`` HC strokes) so 1x and
    2x Retina renders stay crisp within widget bounds with zero horizontal seam.
    """
    path = QPainterPath()
    if card_rect.isEmpty() or card_rect.width() <= stroke_width or card_rect.height() <= stroke_width:
        return path

    half = max(0.0, stroke_width / 2.0)
    cl = round(card_rect.left()) + half
    cr = round(card_rect.right()) - half
    ct = round(card_rect.top()) + half
    cb = round(card_rect.bottom()) - half
    if cr <= cl or cb <= ct:
        return path

    rc = min(card_radius, (cr - cl) / 2.0, (cb - ct) / 2.0)

    # 4-corner rounded card when tab bar is hidden, Quick View is active, or no valid tab.
    if tab_rect is None or tab_rect.isEmpty():
        path.addRoundedRect(QRectF(cl, ct, cr - cl, cb - ct), rc, rc)
        return path

    raw_tl = max(round(card_rect.left()), round(tab_rect.left()))
    raw_tr = min(round(card_rect.right()), round(tab_rect.right()))
    tl = raw_tl + half
    tr_x = raw_tr - half
    if tr_x - tl < 4.0:
        path.addRoundedRect(QRectF(cl, ct, cr - cl, cb - ct), rc, rc)
        return path

    flush_left = abs(tl - cl) <= align_tolerance
    flush_right = abs(cr - tr_x) <= align_tolerance
    if flush_left:
        tl = cl
    if flush_right:
        tr_x = cr

    if tab_position == "top":
        tt = round(tab_rect.top()) + half
        if ct - tt <= 1.0:
            path.addRoundedRect(QRectF(cl, ct, cr - cl, cb - ct), rc, rc)
            return path
        rt = min(tab_radius, (tr_x - tl) / 2.0, max(0.0, ct - tt))
        r_tl = 0.0 if flush_left else min(rc, max(0.0, tl - cl))
        r_tr = 0.0 if flush_right else min(rc, max(0.0, cr - tr_x))

        # Start at bottom-left arc end on left vertical wall, trace clockwise.
        path.moveTo(cl, cb - rc)
        if flush_left:
            path.lineTo(cl, tt + rt)
        else:
            path.lineTo(cl, ct + r_tl)
            if r_tl > 0.0:
                path.arcTo(QRectF(cl, ct, 2.0 * r_tl, 2.0 * r_tl), 180.0, -90.0)
            path.lineTo(tl, ct)
            path.lineTo(tl, tt + rt)

        # Active tab top-left arc, top edge, top-right arc.
        if rt > 0.0:
            path.arcTo(QRectF(tl, tt, 2.0 * rt, 2.0 * rt), 180.0, -90.0)
        path.lineTo(tr_x - rt, tt)
        if rt > 0.0:
            path.arcTo(QRectF(tr_x - 2.0 * rt, tt, 2.0 * rt, 2.0 * rt), 90.0, -90.0)

        if flush_right:
            path.lineTo(cr, cb - rc)
        else:
            path.lineTo(tr_x, ct)
            path.lineTo(cr - r_tr, ct)
            if r_tr > 0.0:
                path.arcTo(QRectF(cr - 2.0 * r_tr, ct, 2.0 * r_tr, 2.0 * r_tr), 90.0, -90.0)
            path.lineTo(cr, cb - rc)

        # Card bottom-right arc, bottom edge, bottom-left arc.
        if rc > 0.0:
            path.arcTo(QRectF(cr - 2.0 * rc, cb - 2.0 * rc, 2.0 * rc, 2.0 * rc), 0.0, -90.0)
        path.lineTo(cl + rc, cb)
        if rc > 0.0:
            path.arcTo(QRectF(cl, cb - 2.0 * rc, 2.0 * rc, 2.0 * rc), 270.0, -90.0)
        path.closeSubpath()
        return path

    # tab_position == "bottom": top corners round (rc); bottom edge fuses with bottom tab.
    tb = round(tab_rect.bottom()) - half
    if tb - cb <= 1.0:
        path.addRoundedRect(QRectF(cl, ct, cr - cl, cb - ct), rc, rc)
        return path
    rt = min(tab_radius, (tr_x - tl) / 2.0, max(0.0, tb - cb))
    r_bl = 0.0 if flush_left else min(rc, max(0.0, tl - cl))
    r_br = 0.0 if flush_right else min(rc, max(0.0, cr - tr_x))

    # Start at top-left arc start on left vertical wall, trace clockwise.
    path.moveTo(cl, ct + rc)
    if rc > 0.0:
        path.arcTo(QRectF(cl, ct, 2.0 * rc, 2.0 * rc), 180.0, -90.0)
    path.lineTo(cr - rc, ct)
    if rc > 0.0:
        path.arcTo(QRectF(cr - 2.0 * rc, ct, 2.0 * rc, 2.0 * rc), 90.0, -90.0)

    if flush_right:
        path.lineTo(cr, tb - rt)
    else:
        path.lineTo(cr, cb - r_br)
        if r_br > 0.0:
            path.arcTo(QRectF(cr - 2.0 * r_br, cb - 2.0 * r_br, 2.0 * r_br, 2.0 * r_br), 0.0, -90.0)
        path.lineTo(tr_x, cb)
        path.lineTo(tr_x, tb - rt)

    # Bottom active tab bottom-right arc, bottom edge, bottom-left arc.
    if rt > 0.0:
        path.arcTo(QRectF(tr_x - 2.0 * rt, tb - 2.0 * rt, 2.0 * rt, 2.0 * rt), 0.0, -90.0)
    path.lineTo(tl + rt, tb)
    if rt > 0.0:
        path.arcTo(QRectF(tl, tb - 2.0 * rt, 2.0 * rt, 2.0 * rt), 270.0, -90.0)

    if flush_left:
        path.lineTo(cl, ct + rc)
    else:
        path.lineTo(tl, cb)
        path.lineTo(cl + r_bl, cb)
        if r_bl > 0.0:
            path.arcTo(QRectF(cl, cb - 2.0 * r_bl, 2.0 * r_bl, 2.0 * r_bl), 270.0, -90.0)
        path.lineTo(cl, ct + rc)
    path.closeSubpath()
    return path


def paint_panel_card_background(
    painter: QPainter,
    panel_rect: QRectF,
    geom: PanelCardGeometry,
    tokens: ThemeTokens,
) -> None:
    """Fill window canvas and continuous card + active tab surface behind children."""
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(panel_rect, QColor(tokens.window))
        width = panel_card_stroke_width(active=geom.active, high_contrast=geom.high_contrast)
        unified = build_panel_card_path(
            geom.card_rect,
            geom.tab_rect,
            tab_position=geom.tab_position,
            stroke_width=width,
        )
        if not unified.isEmpty():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.surface))
            painter.drawPath(unified)
    finally:
        painter.restore()


def paint_panel_card_foreground(
    painter: QPainter,
    geom: PanelCardGeometry,
    tokens: ThemeTokens,
) -> None:
    """Trim stray square child corners outside rounded card arcs and stroke perimeter."""
    if geom.card_rect.isEmpty():
        return
    width = panel_card_stroke_width(active=geom.active, high_contrast=geom.high_contrast)
    unified = build_panel_card_path(
        geom.card_rect,
        geom.tab_rect,
        tab_position=geom.tab_position,
        stroke_width=width,
    )
    if unified.isEmpty():
        return

    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Mask any child pixels inside card_rect that poke outside the rounded corners.
        card_box = QPainterPath()
        card_box.addRect(geom.card_rect)
        corner_cutout = card_box.subtracted(unified)
        if not corner_cutout.isEmpty():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.window))
            painter.drawPath(corner_cutout)

        pen = QPen(QColor(panel_card_border_color(tokens, active=geom.active)), width)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(unified)
    finally:
        painter.restore()


class PanelCardOverlay(QWidget):
    """Mouse-transparent overlay painting the rounded corner clip and card border."""

    def __init__(self, panel: FilePanel) -> None:
        super().__init__(panel)
        self._panel = panel
        self.setObjectName("PanelCardOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAcceptDrops(False)

    def event(self, ev: QEvent) -> bool:
        return super().event(ev)

    def paintEvent(self, _event: QPaintEvent) -> None:
        self._panel._paint_card_overlay(self)
