"""Compact right-aligned summary widgets for the Stylish per-panel footer."""
from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from ..core.config import Config
from ..core.fs_model import PanelSummaryStats, _format_size
from ..core.i18n import safe_tr, tr
from ..core.theme_manager import ThemeManager
from ..core.theme_metrics import space
from ..utils.qt_utils import safe_disconnect
from .icons import get_symbol_icon
from .panel_card_frame import is_high_contrast_tokens
from .typography import font_for

logger = logging.getLogger(__name__)


def _caption_tabular_font(*, bold: bool = False) -> QFont:
    base_size = int(Config().get("ui", "font_size", default=14))
    font = font_for("caption", base_size)
    if bold:
        font.setWeight(QFont.Weight.DemiBold)
    return font


class MarkedSummaryChip(QWidget):
    """Warm amber selection chip displaying a check icon and ``count · size``."""

    _ICON_SIZE = 13
    _PAD_X = 6
    _PAD_Y = 2
    _GAP = 4

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("FooterMarkedChip")
        self._count: int = 0
        self._size_bytes: int = 0
        self._text: str = ""
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.hide()

    def set_marked(self, count: int, size_bytes: int) -> None:
        count = max(0, int(count))
        size_bytes = max(0, int(size_bytes))
        self._count = count
        self._size_bytes = size_bytes
        if count <= 0:
            self._text = ""
            self.setToolTip("")
            self.setAccessibleName("")
            self.hide()
            return
        if size_bytes > 0:
            formatted = _format_size(size_bytes)
            self._text = f"{count} \u00b7 {formatted}"
            desc = f"{safe_tr('%d selected', count)} ({formatted})"
        else:
            self._text = str(count)
            desc = safe_tr("%d selected", count)
        self.setToolTip(desc)
        self.setAccessibleName(desc)
        self.show()
        self.updateGeometry()
        self.update()

    def count(self) -> int:
        return self._count

    def selected_size(self) -> int:
        return self._size_bytes

    def text(self) -> str:
        return self._text

    def sizeHint(self) -> QSize:
        font = _caption_tabular_font(bold=True)
        fm = QFontMetrics(font)
        text_w = fm.horizontalAdvance(self._text) if self._text else 0
        w = self._PAD_X * 2 + self._ICON_SIZE + (self._GAP + text_w if text_w else 0)
        h = max(20, fm.height() + self._PAD_Y * 2 + 2)
        return QSize(w, h)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event: QPaintEvent) -> None:
        if not self._text:
            return
        tokens = ThemeManager.instance().tokens()
        font = _caption_tabular_font(bold=True)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            stroke_w = 2.0 if is_high_contrast_tokens(tokens) else 1.0
            half = stroke_w / 2.0
            rect = QRectF(self.rect()).adjusted(half, half, -half, -half)

            painter.setBrush(QColor(tokens.marked))
            pen = QPen(QColor(tokens.marked_border), stroke_w)
            painter.setPen(pen)
            painter.drawRoundedRect(rect, 6.0, 6.0)

            rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
            cy = self.height() / 2.0
            icon_s = float(self._ICON_SIZE)
            if rtl:
                icon_x = self.width() - self._PAD_X - icon_s
                text_rect = QRectF(
                    self._PAD_X,
                    0.0,
                    max(0.0, icon_x - self._GAP - self._PAD_X),
                    float(self.height()),
                )
            else:
                icon_x = float(self._PAD_X)
                text_left = icon_x + icon_s + self._GAP
                text_rect = QRectF(
                    text_left,
                    0.0,
                    max(0.0, self.width() - self._PAD_X - text_left),
                    float(self.height()),
                )

            badge_rect = QRectF(icon_x, cy - icon_s / 2.0, icon_s, icon_s)
            badge_pen = QPen(QColor(tokens.marked_border), 1.35)
            badge_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            badge_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(badge_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(badge_rect.adjusted(0.5, 0.5, -0.5, -0.5), 3.5, 3.5)

            check_pen = QPen(QColor(tokens.marked_text), 1.5)
            check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(check_pen)
            bx, by, bs = badge_rect.x(), badge_rect.y(), badge_rect.width()
            p1 = QPointF(bx + bs * 0.26, by + bs * 0.53)
            p2 = QPointF(bx + bs * 0.44, by + bs * 0.72)
            p3 = QPointF(bx + bs * 0.76, by + bs * 0.31)
            painter.drawLine(p1, p2)
            painter.drawLine(p2, p3)

            painter.setFont(font)
            painter.setPen(QColor(tokens.marked_text))
            painter.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self._text,
            )
        finally:
            painter.end()


class FooterCountItem(QWidget):
    """Monochrome icon + integer count item (directory count or file count)."""

    def __init__(self, symbol_name: str, label_msgid: str, object_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self._symbol_name = symbol_name
        self._label_msgid = label_msgid
        self._count: int = 0

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(space("xs"))

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(13, 13)
        self.value_label = QLabel("0", self)
        layout.addWidget(self.icon_label)
        layout.addWidget(self.value_label)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.apply_theme()

    def set_count(self, count: int) -> None:
        self._count = max(0, int(count))
        self.value_label.setText(str(self._count))
        self._sync_accessibility()

    def count(self) -> int:
        return self._count

    def text(self) -> str:
        return self.value_label.text()

    def _sync_accessibility(self) -> None:
        desc = f"{tr(self._label_msgid)}: {self._count}"
        self.setToolTip(desc)
        self.setAccessibleName(desc)

    def retranslate_ui(self) -> None:
        self._sync_accessibility()

    def apply_theme(self) -> None:
        tokens = ThemeManager.instance().tokens()
        icon = get_symbol_icon(self._symbol_name, size=26, color=tokens.secondary)
        self.icon_label.setPixmap(icon.pixmap(13, 13))
        self.value_label.setFont(_caption_tabular_font(bold=False))
        self.value_label.setStyleSheet(f"color: {tokens.secondary}; background: transparent; border: none;")
        self._sync_accessibility()


class TotalSizePill(QLabel):
    """Rounded total-size pill styled with ``tokens.pill_bg`` and ``tokens.pill_fg``."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("FooterTotalSizePill")
        self._total_bytes: int = 0
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.apply_theme()
        self.hide()

    def set_total_size(self, total_bytes: int) -> None:
        total_bytes = max(0, int(total_bytes))
        self._total_bytes = total_bytes
        if total_bytes <= 0:
            self.setText("")
            self.setToolTip("")
            self.setAccessibleName("")
            self.hide()
            return
        formatted = _format_size(total_bytes)
        self.setText(formatted)
        self._sync_accessibility()
        self.show()
        self.updateGeometry()

    def total_size(self) -> int:
        return self._total_bytes

    def _sync_accessibility(self) -> None:
        if self._total_bytes <= 0:
            return
        desc = f"{tr('Size')}: {self.text()}"
        self.setToolTip(desc)
        self.setAccessibleName(desc)

    def retranslate_ui(self) -> None:
        self._sync_accessibility()

    def apply_theme(self) -> None:
        tokens = ThemeManager.instance().tokens()
        self.setFont(_caption_tabular_font(bold=True))
        self.setStyleSheet(
            f"QLabel#FooterTotalSizePill {{ background: {tokens.pill_bg}; color: {tokens.pill_fg}; "
            f"border: none; border-radius: 6px; padding: 2px 7px; font-weight: 600; }}"
        )
        self._sync_accessibility()


class PanelFooterSummary(QWidget):
    """Right-aligned Stylish footer cluster: marked chip, dir/file counts, total-size pill."""

    COMPACT_WIDTH_THRESHOLD = 420

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelFooterSummary")
        self._model: Any = None
        self._connections: list[tuple[Any, Any]] = []
        self._compact_counts: bool = False
        self._last_stats = PanelSummaryStats(0, 0, 0, 0, 0, 0)

        self._coalesce_timer = QTimer(self)
        self._coalesce_timer.setSingleShot(True)
        self._coalesce_timer.setInterval(40)
        self._coalesce_timer.timeout.connect(self.refresh_now)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.marked_chip = MarkedSummaryChip(self)
        self.dir_item = FooterCountItem("folder", "Folders", "FooterDirCount", self)
        self.file_item = FooterCountItem("file", "Files", "FooterFileCount", self)
        self.total_size_pill = TotalSizePill(self)

        layout.addWidget(self.marked_chip)
        layout.addWidget(self.dir_item)
        layout.addWidget(self.file_item)
        layout.addWidget(self.total_size_pill)

        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self.apply_theme()

    def set_model(self, model: Any) -> None:
        if model is self._model:
            self.refresh_now()
            return
        self._disconnect_model()
        self._model = model
        if model is not None:
            for sig_name in (
                "summary_changed",
                "path_changed",
                "selection_changed",
                "modelReset",
                "rowsInserted",
                "rowsRemoved",
                "layoutChanged",
                "loading_changed",
            ):
                sig = getattr(model, sig_name, None)
                if sig is not None and hasattr(sig, "connect"):
                    sig.connect(self._on_model_updated)
                    self._connections.append((sig, self._on_model_updated))
        self.refresh_now()

    def _disconnect_model(self) -> None:
        self._coalesce_timer.stop()
        for sig, slot in self._connections:
            safe_disconnect(sig, slot)
        self._connections.clear()
        self._model = None

    def _on_model_updated(self, *_args: object) -> None:
        model = self._model
        if model is not None and bool(getattr(model, "is_loading", False)):
            if not self._coalesce_timer.isActive():
                self._coalesce_timer.start()
            return
        self._coalesce_timer.stop()
        self.refresh_now()

    def refresh_now(self) -> None:
        self._coalesce_timer.stop()
        stats = self._read_stats()
        self._last_stats = stats
        self.apply_stats(stats)

    def _read_stats(self) -> PanelSummaryStats:
        model = self._model
        if model is not None and hasattr(model, "summary_stats"):
            try:
                return model.summary_stats()
            except Exception as exc:  # Custom or transient models may fail; show zeroed summary instead of crashing paint.
                logger.debug("Failed to read summary_stats from model: %s", exc)
        return PanelSummaryStats(0, 0, 0, 0, 0, 0)

    def apply_stats(self, stats: PanelSummaryStats) -> None:
        self._last_stats = stats
        self.marked_chip.set_marked(stats.selected_count, stats.selected_size)
        self.dir_item.set_count(stats.dir_count)
        self.file_item.set_count(stats.file_count)
        self.dir_item.setVisible(not self._compact_counts)
        self.file_item.setVisible(not self._compact_counts)
        self.total_size_pill.set_total_size(stats.total_size)
        self.updateGeometry()

    def stats(self) -> PanelSummaryStats:
        return self._last_stats

    def set_panel_width(self, width: int) -> None:
        self.set_compact_counts(width < self.COMPACT_WIDTH_THRESHOLD)

    def set_compact_counts(self, compact: bool) -> None:
        compact = bool(compact)
        if self._compact_counts == compact:
            return
        self._compact_counts = compact
        self.dir_item.setVisible(not compact)
        self.file_item.setVisible(not compact)
        self.updateGeometry()

    def is_compact_counts(self) -> bool:
        return self._compact_counts

    def _on_theme_changed(self, _theme: str) -> None:
        self.apply_theme()

    def apply_theme(self) -> None:
        self.dir_item.apply_theme()
        self.file_item.apply_theme()
        self.total_size_pill.apply_theme()
        self.marked_chip.set_marked(self._last_stats.selected_count, self._last_stats.selected_size)
        self.marked_chip.update()

    def retranslate_ui(self) -> None:
        self.marked_chip.set_marked(self._last_stats.selected_count, self._last_stats.selected_size)
        self.dir_item.retranslate_ui()
        self.file_item.retranslate_ui()
        self.total_size_pill.retranslate_ui()
