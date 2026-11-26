"""Floating circular arrow overlay for trackpad swipe history navigation (#267)."""
from __future__ import annotations

import logging
from typing import Final

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPalette, QPen
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget
import shiboken6

from ..core.theme_manager import ThemeManager
from .trackpad_navigation import BACK, FORWARD

logger = logging.getLogger(__name__)

BADGE_SIZE: Final[int] = 56
SHADOW_PAD: Final[int] = 6
WIDGET_SIZE: Final[int] = BADGE_SIZE + 2 * SHADOW_PAD
EDGE_MARGIN: Final[int] = 20

DEFAULT_FADE_IN_MS: Final[int] = 120
DEFAULT_HOLD_MS: Final[int] = 450
DEFAULT_FADE_OUT_MS: Final[int] = 220


class SwipeGestureIndicatorOverlay(QWidget):
    """Translucent, mouse-transparent floating badge showing swipe direction."""

    def __init__(
        self,
        parent: QWidget,
        *,
        fade_in_ms: int = DEFAULT_FADE_IN_MS,
        hold_ms: int = DEFAULT_HOLD_MS,
        fade_out_ms: int = DEFAULT_FADE_OUT_MS,
    ) -> None:
        super().__init__(parent)
        self._direction: str = BACK
        self._fade_in_ms = max(1, fade_in_ms)
        self._hold_ms = max(1, hold_ms)
        self._fade_out_ms = max(1, fade_out_ms)
        self._generation: int = 0

        self.setFixedSize(WIDGET_SIZE, WIDGET_SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity_effect)

        self._fade_anim = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        self._fade_anim.finished.connect(self._on_anim_finished)
        self._anim_phase: str = "idle"

        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.timeout.connect(self._start_fade_out)

        parent.installEventFilter(self)
        self.hide()

    @property
    def direction(self) -> str:
        return self._direction

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parent() and event.type() == QEvent.Type.Resize:
            if self.isVisible():
                self._reposition()
        return super().eventFilter(watched, event)

    def show_direction(self, direction: str) -> None:
        """Display the floating badge for *direction* (``back`` or ``forward``)."""
        if direction not in (BACK, FORWARD):
            raise ValueError(f"Unsupported swipe direction: {direction!r}")

        self._direction = direction
        self._generation += 1
        self._hold_timer.stop()
        self._fade_anim.stop()

        self._reposition()
        start_opacity = self._opacity_effect.opacity() if self.isVisible() else 0.0
        self.show()
        self.raise_()
        self.update()

        self._anim_phase = "fade_in"
        self._fade_anim.setDuration(self._fade_in_ms)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.setStartValue(start_opacity)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()

    def _reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        pw = parent.width()
        ph = parent.height()
        y = max(4, (ph - self.height()) // 2)
        if self._direction == BACK:
            max_left = max(0, (pw - self.width()) // 2)
            x = min(EDGE_MARGIN, max_left)
        else:
            x = max(0, pw - self.width() - EDGE_MARGIN)
        self.move(x, y)

    def _on_anim_finished(self) -> None:
        if not shiboken6.isValid(self):
            return
        if self._anim_phase == "fade_in":
            self._anim_phase = "hold"
            self._hold_timer.start(self._hold_ms)
        elif self._anim_phase == "fade_out":
            self._anim_phase = "idle"
            self.hide()

    def _start_fade_out(self) -> None:
        if not shiboken6.isValid(self):
            return
        self._anim_phase = "fade_out"
        self._fade_anim.stop()
        self._fade_anim.setDuration(self._fade_out_ms)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._fade_anim.setStartValue(self._opacity_effect.opacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.start()

    def _resolve_colors(self) -> tuple[QColor, QColor, QColor, bool]:
        """Return (fill, border, arrow, is_dark) adapted to the active theme."""
        try:
            tokens = ThemeManager.instance().tokens()
            surface = QColor(tokens.surface)
            border = QColor(tokens.border)
            text = QColor(tokens.text)
            is_dark = surface.lightness() < 128
        except Exception:
            pal = self.palette()
            surface = QColor(pal.color(QPalette.ColorRole.Window))
            border = QColor(pal.color(QPalette.ColorRole.Mid))
            text = QColor(pal.color(QPalette.ColorRole.WindowText))
            is_dark = surface.lightness() < 128

        surface.setAlpha(228 if is_dark else 238)
        border.setAlpha(180 if is_dark else 160)
        return surface, border, text, is_dark

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        fill_color, border_color, arrow_color, is_dark = self._resolve_colors()
        badge_rect = QRectF(SHADOW_PAD, SHADOW_PAD, BADGE_SIZE, BADGE_SIZE)

        # Painted soft drop shadow rings (avoids stacking a second QGraphicsEffect).
        shadow_alpha_base = 38 if is_dark else 26
        for step in range(3, 0, -1):
            ring = badge_rect.adjusted(-step, -step + 1.5, step, step + 1.5)
            shadow = QColor(0, 0, 0, max(6, shadow_alpha_base // step))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow)
            painter.drawEllipse(ring)

        # Translucent circular surface with subtle 1px border.
        painter.setBrush(fill_color)
        painter.setPen(QPen(border_color, 1.0))
        painter.drawEllipse(badge_rect)

        # Crisp vector arrow centered inside the badge.
        cx = badge_rect.center().x()
        cy = badge_rect.center().y()
        half_shaft = 9.0
        head_dx = 6.5
        head_dy = 6.5

        path = QPainterPath()
        if self._direction == BACK:
            tip_x = cx - half_shaft
            tail_x = cx + half_shaft
            path.moveTo(QPointF(tail_x, cy))
            path.lineTo(QPointF(tip_x, cy))
            path.moveTo(QPointF(tip_x + head_dx, cy - head_dy))
            path.lineTo(QPointF(tip_x, cy))
            path.lineTo(QPointF(tip_x + head_dx, cy + head_dy))
        else:
            tip_x = cx + half_shaft
            tail_x = cx - half_shaft
            path.moveTo(QPointF(tail_x, cy))
            path.lineTo(QPointF(tip_x, cy))
            path.moveTo(QPointF(tip_x - head_dx, cy - head_dy))
            path.lineTo(QPointF(tip_x, cy))
            path.lineTo(QPointF(tip_x - head_dx, cy + head_dy))

        arrow_pen = QPen(arrow_color, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(arrow_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


def show_swipe_indicator(host: QWidget, direction: str) -> SwipeGestureIndicatorOverlay:
    """Show or reuse the floating swipe indicator overlay on *host*."""
    overlay = getattr(host, "_swipe_indicator", None)
    if overlay is None or not shiboken6.isValid(overlay):
        overlay = SwipeGestureIndicatorOverlay(host)
        host._swipe_indicator = overlay  # type: ignore[attr-defined]
    overlay.show_direction(direction)
    return overlay
