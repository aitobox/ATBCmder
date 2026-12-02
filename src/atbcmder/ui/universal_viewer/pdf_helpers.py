"""Modular helpers for PdfPanel: DPR-aware dark rendering, selection, links, printing, spread math, and LRU pruning."""
from __future__ import annotations

import logging
import math
import time
from typing import Any, Optional

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QTransform
from PySide6.QtWidgets import QGraphicsEffect, QWidget

from atbcmder.core.config import Config

_log = logging.getLogger(__name__)

MAX_PDF_STATE_ENTRIES: int = 100

try:
    from PySide6.QtPdf import QPdfDocumentRenderOptions, QPdfLinkModel
    from PySide6.QtPdfWidgets import QPdfView
    QTPDF_AVAILABLE = True
except ImportError:
    QTPDF_AVAILABLE = False


# ---------------------------------------------------------------------------
# DPR-aware dark / sepia image processing
# ---------------------------------------------------------------------------

def invert_qimage_dpr_aware(img: QImage) -> QImage:
    """Invert RGB pixels on a QImage while preserving its backing devicePixelRatio."""
    if img.isNull():
        return img
    dpr = img.devicePixelRatio()
    out = img.copy()
    if out.format() not in (QImage.Format.Format_ARGB32, QImage.Format.Format_RGB32, QImage.Format.Format_ARGB32_Premultiplied):
        out = out.convertToFormat(QImage.Format.Format_ARGB32)
    out.invertPixels(QImage.InvertMode.InvertRgb)
    out.setDevicePixelRatio(dpr)
    return out


def apply_sepia_qimage_dpr_aware(img: QImage) -> QImage:
    """Tint a QImage with a warm sepia wash while preserving devicePixelRatio."""
    if img.isNull():
        return img
    dpr = img.devicePixelRatio()
    out = img.convertToFormat(QImage.Format.Format_ARGB32)
    out.setDevicePixelRatio(1.0)
    painter = QPainter(out)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
    painter.fillRect(out.rect(), QColor(244, 232, 206))
    painter.end()
    out.setDevicePixelRatio(dpr)
    return out


class DprInvertColorEffect(QGraphicsEffect):
    """Crisp Retina/DPR-aware night mode effect inverting backing device pixels."""

    def draw(self, painter: QPainter) -> None:
        offset = QPoint()
        # DeviceCoordinates fetches the full Retina backing store instead of downscaling to 1x.
        pixmap = self.sourcePixmap(Qt.CoordinateSystem.DeviceCoordinates, offset)
        if pixmap.isNull():
            return
        img = invert_qimage_dpr_aware(pixmap.toImage())
        painter.save()
        painter.setWorldTransform(QTransform())
        painter.drawImage(offset, img)
        painter.restore()


# ---------------------------------------------------------------------------
# Rotation helpers
# ---------------------------------------------------------------------------

def rotation_to_render_option(angle: int) -> Any:
    """Map an angle in degrees (0, 90, 180, 270) to QPdfDocumentRenderOptions.Rotation."""
    if not QTPDF_AVAILABLE:
        return None
    norm = angle % 360
    rot_enum = QPdfDocumentRenderOptions.Rotation
    if norm == 90:
        return rot_enum.Clockwise90
    if norm == 180:
        return rot_enum.Clockwise180
    if norm == 270:
        return rot_enum.Clockwise270
    return rot_enum.None_


def render_pdf_page_image(
    doc: Any,
    page: int,
    *,
    zoom_factor: float = 1.0,
    rotation_angle: int = 0,
    dpr: float = 1.0,
    theme: str = "normal",
    dpi_scale: float = 1.0,
) -> QImage:
    """Render a PDF page to a DPR-aware QImage with rotation and theme applied."""
    if doc is None or page < 0 or page >= doc.pageCount():
        return QImage()
    pt_size = doc.pagePointSize(page)
    if not pt_size or pt_size.width() <= 0 or pt_size.height() <= 0:
        return QImage()

    scale = max(0.1, float(zoom_factor)) * max(1.0, float(dpr)) * max(0.5, float(dpi_scale))
    norm = rotation_angle % 360
    base_w = pt_size.height() if norm in (90, 270) else pt_size.width()
    base_h = pt_size.width() if norm in (90, 270) else pt_size.height()
    pixel_w = max(1, int(math.ceil(base_w * scale)))
    pixel_h = max(1, int(math.ceil(base_h * scale)))

    if QTPDF_AVAILABLE:
        opts = QPdfDocumentRenderOptions()
        rot = rotation_to_render_option(norm)
        if rot is not None:
            opts.setRotation(rot)
        img = doc.render(page, QSize(pixel_w, pixel_h), opts)
    else:
        img = doc.render(page, QSize(pixel_w, pixel_h))

    if img.isNull():
        return img
    img.setDevicePixelRatio(max(1.0, float(dpr)))
    if theme == "night":
        img = invert_qimage_dpr_aware(img)
    elif theme == "sepia":
        img = apply_sepia_qimage_dpr_aware(img)
    return img


# ---------------------------------------------------------------------------
# Dual-view spread math
# ---------------------------------------------------------------------------

def compute_dual_spread(page: int, page_count: int, cover_offset: bool) -> tuple[int, Optional[int]]:
    """Compute ``(left_page, right_page_or_None)`` for Dual View.

    - Without cover offset: pairs ``(0, 1), (2, 3), ...``; last odd-count page
      yields ``(page_count - 1, None)``.
    - With cover offset: cover page 0 is solo ``(0, None)``, then ``(1, 2), (3, 4), ...``;
      an unpaired trailing page yields ``(page_count - 1, None)``.
    """
    if page_count <= 0:
        return (0, None)
    clamped = max(0, min(page, page_count - 1))
    if cover_offset:
        if clamped == 0:
            return (0, None)
        left = clamped if (clamped % 2 == 1) else (clamped - 1)
        right = left + 1 if (left + 1) < page_count else None
        return (left, right)
    left = clamped if (clamped % 2 == 0) else (clamped - 1)
    right = left + 1 if (left + 1) < page_count else None
    return (left, right)


# ---------------------------------------------------------------------------
# Viewport <-> PDF page point coordinate mapping & selection overlay
# ---------------------------------------------------------------------------

def _effective_scale(view: Any, doc: Any, page: int) -> float:
    """Estimate logical pixels per PDF point for *page* in *view*."""
    pt_size = doc.pagePointSize(page)
    if not pt_size or pt_size.width() <= 0 or pt_size.height() <= 0:
        return 1.0
    if QTPDF_AVAILABLE:
        mode = view.zoomMode()
        margins = view.documentMargins()
        vp = view.viewport()
        vp_w = max(1, vp.width() - margins.left() - margins.right())
        vp_h = max(1, vp.height() - margins.top() - margins.bottom())
        if mode == QPdfView.ZoomMode.FitToWidth:
            return vp_w / pt_size.width()
        if mode == QPdfView.ZoomMode.FitInView:
            return min(vp_w / pt_size.width(), vp_h / pt_size.height())
    # Qt QPdfView renders at ~96/72 = 4/3 logical px per point at zoomFactor 1.0
    return max(0.05, float(view.zoomFactor())) * (96.0 / 72.0)


def viewport_to_pdf_point(view: Any, doc: Any, vp_pos: QPointF) -> tuple[int, QPointF]:
    """Map a viewport logical position to ``(page_index, QPointF in PDF points)``."""
    if doc is None or doc.pageCount() <= 0:
        return (-1, QPointF())

    margins = view.documentMargins()
    spacing = view.pageSpacing()
    vp = view.viewport()
    vp_w = max(1, vp.width())
    scroll_x = view.horizontalScrollBar().value()
    scroll_y = view.verticalScrollBar().value()

    is_single = QTPDF_AVAILABLE and view.pageMode() == QPdfView.PageMode.SinglePage
    if is_single:
        page = max(0, min(view.pageNavigator().currentPage(), doc.pageCount() - 1))
        pt_size = doc.pagePointSize(page)
        scale = _effective_scale(view, doc, page)
        page_w = pt_size.width() * scale
        page_h = pt_size.height() * scale
        origin_x = max(float(margins.left()), (vp_w - page_w) / 2.0) - scroll_x
        origin_y = max(float(margins.top()), (vp.height() - page_h) / 2.0) - scroll_y
        pdf_x = max(0.0, min(pt_size.width(), (vp_pos.x() - origin_x) / scale))
        pdf_y = max(0.0, min(pt_size.height(), (vp_pos.y() - origin_y) / scale))
        return (page, QPointF(pdf_x, pdf_y))

    # MultiPage vertical layout
    y_cursor = float(margins.top())
    content_y = vp_pos.y() + scroll_y
    count = doc.pageCount()
    for page in range(count):
        pt_size = doc.pagePointSize(page)
        scale = _effective_scale(view, doc, page)
        page_w = pt_size.width() * scale
        page_h = pt_size.height() * scale
        if content_y <= y_cursor + page_h or page == count - 1:
            origin_x = max(float(margins.left()), (vp_w - page_w) / 2.0) - scroll_x
            pdf_x = max(0.0, min(pt_size.width(), (vp_pos.x() - origin_x) / scale))
            pdf_y = max(0.0, min(pt_size.height(), (content_y - y_cursor) / scale))
            return (page, QPointF(pdf_x, pdf_y))
        y_cursor += page_h + spacing

    return (-1, QPointF())


def pdf_rects_to_viewport(view: Any, doc: Any, page: int, rects: list[QRectF]) -> list[QRectF]:
    """Map PDF point rectangles on *page* into viewport logical coordinates."""
    if doc is None or page < 0 or page >= doc.pageCount() or not rects:
        return []
    margins = view.documentMargins()
    spacing = view.pageSpacing()
    vp = view.viewport()
    vp_w = max(1, vp.width())
    scroll_x = view.horizontalScrollBar().value()
    scroll_y = view.verticalScrollBar().value()

    is_single = QTPDF_AVAILABLE and view.pageMode() == QPdfView.PageMode.SinglePage
    pt_size = doc.pagePointSize(page)
    scale = _effective_scale(view, doc, page)
    page_w = pt_size.width() * scale
    page_h = pt_size.height() * scale
    origin_x = max(float(margins.left()), (vp_w - page_w) / 2.0) - scroll_x

    if is_single:
        origin_y = max(float(margins.top()), (vp.height() - page_h) / 2.0) - scroll_y
    else:
        y_cursor = float(margins.top())
        for p in range(page):
            s = _effective_scale(view, doc, p)
            y_cursor += doc.pagePointSize(p).height() * s + spacing
        origin_y = y_cursor - scroll_y

    return [
        QRectF(
            origin_x + r.x() * scale,
            origin_y + r.y() * scale,
            r.width() * scale,
            r.height() * scale,
        )
        for r in rects
    ]


class PdfSelectionOverlay(QWidget):
    """Transparent overlay painting translucent text-selection rectangles on a QPdfView viewport."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._rects: list[QRectF] = []

    def set_selection_rects(self, rects: list[QRectF]) -> None:
        self._rects = list(rects)
        self.setVisible(bool(self._rects))
        self.update()

    def clear_selection(self) -> None:
        if self._rects:
            self._rects.clear()
            self.hide()
            self.update()

    def paintEvent(self, _event: Any) -> None:
        if not self._rects:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fill = QColor(0, 122, 255, 76)
        border = QColor(0, 122, 255, 140)
        painter.setBrush(fill)
        painter.setPen(border)
        for rect in self._rects:
            painter.drawRoundedRect(rect, 2.0, 2.0)
        painter.end()


# ---------------------------------------------------------------------------
# Link hit-testing via QPdfLinkModel
# ---------------------------------------------------------------------------

def find_link_at(link_model: Any, page: int, pdf_point: QPointF) -> Optional[Any]:
    """Query *link_model* for a valid QPdfLink covering *pdf_point* on *page*."""
    if link_model is None or page < 0:
        return None
    try:
        if link_model.page() != page:
            link_model.setPage(page)
        link = link_model.linkAt(pdf_point)
        if link is not None and link.isValid():
            return link
        # Fallback scan through model rows in case linkAt uses strict bounds
        if QTPDF_AVAILABLE:
            rect_role = int(QPdfLinkModel.Role.Rectangle)
            link_role = int(QPdfLinkModel.Role.Link)
            for row in range(link_model.rowCount()):
                idx = link_model.index(row, 0)
                rect = idx.data(rect_role)
                if isinstance(rect, QRectF) and rect.contains(pdf_point):
                    found = idx.data(link_role)
                    if found is not None and found.isValid():
                        return found
    except Exception as exc:  # QtPdf link model lookup failed; treat position as non-link
        _log.debug("Link lookup failed at page %d: %s", page, exc)
    return None


# ---------------------------------------------------------------------------
# Native QPrinter printing
# ---------------------------------------------------------------------------

def print_pdf_document(doc: Any, printer: Any, *, rotation_angle: int = 0) -> bool:
    """Render pages from *doc* onto *printer* using native QtPdf rendering."""
    if doc is None or doc.pageCount() <= 0:
        return False

    total = doc.pageCount()
    from_page = max(1, printer.fromPage()) if printer.fromPage() > 0 else 1
    to_page = min(total, printer.toPage()) if printer.toPage() > 0 else total
    if from_page > to_page:
        from_page, to_page = 1, total

    painter = QPainter()
    if not painter.begin(printer):
        return False

    try:
        page_rect = printer.pageRect(printer.Unit.DevicePixel)
        target_w = max(1, int(page_rect.width()))
        target_h = max(1, int(page_rect.height()))
        norm = rotation_angle % 360

        for idx, page in enumerate(range(from_page - 1, to_page)):
            if idx > 0:
                printer.newPage()
            pt_size = doc.pagePointSize(page)
            if not pt_size or pt_size.width() <= 0 or pt_size.height() <= 0:
                continue
            src_w = pt_size.height() if norm in (90, 270) else pt_size.width()
            src_h = pt_size.width() if norm in (90, 270) else pt_size.height()
            scale = min(target_w / src_w, target_h / src_h)
            render_w = max(1, int(src_w * scale))
            render_h = max(1, int(src_h * scale))

            if QTPDF_AVAILABLE:
                opts = QPdfDocumentRenderOptions()
                rot = rotation_to_render_option(norm)
                if rot is not None:
                    opts.setRotation(rot)
                img = doc.render(page, QSize(render_w, render_h), opts)
            else:
                img = doc.render(page, QSize(render_w, render_h))

            if not img.isNull():
                x = (target_w - img.width()) // 2
                y = (target_h - img.height()) // 2
                painter.drawImage(x, y, img)
        return True
    finally:
        painter.end()


# ---------------------------------------------------------------------------
# 100-entry LRU pruning for pdf_state_* config keys
# ---------------------------------------------------------------------------

def prune_pdf_state_entries(
    config: Optional[Config] = None,
    *,
    max_entries: int = MAX_PDF_STATE_ENTRIES,
) -> list[str]:
    """Prune oldest ``pdf_state_*`` entries from ``viewer`` section beyond *max_entries*.

    Returns the list of removed keys.
    """
    cfg = config if config is not None else Config()
    lock = getattr(cfg, "_lock", None)
    data = getattr(cfg, "_data", None)
    if not isinstance(data, dict):
        return []

    def _prune() -> list[str]:
        viewer = data.get("viewer")
        if not isinstance(viewer, dict):
            return []
        pdf_items: list[tuple[float, str]] = []
        for k, v in viewer.items():
            if isinstance(k, str) and k.startswith("pdf_state_"):
                ts = 0.0
                if isinstance(v, dict):
                    raw_ts = v.get("last_accessed", 0.0)
                    try:
                        ts = float(raw_ts)
                    except (TypeError, ValueError):
                        ts = 0.0
                pdf_items.append((ts, k))
        if len(pdf_items) <= max_entries:
            return []
        pdf_items.sort(key=lambda pair: (pair[0], pair[1]))
        excess = len(pdf_items) - max(0, max_entries)
        removed: list[str] = []
        for _, key in pdf_items[:excess]:
            viewer.pop(key, None)
            removed.append(key)
        return removed

    if lock is not None:
        with lock:
            return _prune()
    return _prune()


def stamp_pdf_state(state: dict[str, Any]) -> dict[str, Any]:
    """Attach a monotonic/wall ``last_accessed`` timestamp to a PDF reading state dict."""
    stamped = dict(state)
    stamped["last_accessed"] = time.time()
    return stamped
