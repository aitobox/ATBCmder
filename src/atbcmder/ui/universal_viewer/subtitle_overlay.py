"""Subtitle overlay widget rendered on top of the video surface with outline and background styling."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainter, QFont, QColor, QPainterPath, QPen, QBrush
from PySide6.QtWidgets import QWidget


class SubtitleOverlayWidget(QWidget):
    """Transparent overlay that renders subtitle text directly over the video widget."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        # Mouse events must pass straight through to video container
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._text: str = ""
        self._font_scale_ratio: float = 0.042

    def set_text(self, text: Optional[str]) -> None:
        """Update subtitle text and trigger repaint if changed."""
        new_text = text.strip() if text else ""
        if self._text != new_text:
            self._text = new_text
            self.update()

    def clear_text(self) -> None:
        """Clear subtitle text."""
        self.set_text("")

    @staticmethod
    def _wrap_lines(raw_lines: list[str], metrics, max_text_width: int) -> list[str]:
        """Word-wrap lines (falling back to character breaks) so text stays inside the overlay."""
        if max_text_width <= 0:
            return raw_lines
        wrapped: list[str] = []
        for raw in raw_lines:
            if not raw or metrics.horizontalAdvance(raw) <= max_text_width:
                wrapped.append(raw)
                continue
            words = raw.split(" ")
            current = ""
            for word in words:
                candidate = word if not current else f"{current} {word}"
                if metrics.horizontalAdvance(candidate) <= max_text_width:
                    current = candidate
                    continue
                if current:
                    wrapped.append(current)
                    current = ""
                if metrics.horizontalAdvance(word) <= max_text_width:
                    current = word
                    continue
                # Character wrap for long unbroken words or CJK runs.
                chunk = ""
                for ch in word:
                    nxt = chunk + ch
                    if chunk and metrics.horizontalAdvance(nxt) > max_text_width:
                        wrapped.append(chunk)
                        chunk = ch
                    else:
                        chunk = nxt
                current = chunk
            if current:
                wrapped.append(current)
        return wrapped

    def paintEvent(self, event) -> None:
        if not self._text or self.width() <= 0 or self.height() <= 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        # Dynamic font size based on current overlay height
        font_size = max(14, int(self.height() * self._font_scale_ratio))
        font = QFont()
        font.setFamilies(["Helvetica Neue", "Arial", "sans-serif"])
        font.setPointSize(font_size)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)

        padding_x = max(16, int(font_size * 0.8))
        padding_y = max(8, int(font_size * 0.4))
        side_margin = 16
        max_text_width = max(1, self.width() - padding_x * 2 - side_margin * 2)

        # Compute wrapped lines and bounding rectangle
        metrics = painter.fontMetrics()
        lines = self._wrap_lines(self._text.split("\n"), metrics, max_text_width)
        line_height = metrics.lineSpacing()
        total_height = line_height * len(lines)
        max_line_width = max((metrics.horizontalAdvance(line) for line in lines), default=0)

        box_width = min(float(self.width()), float(max_line_width + padding_x * 2))
        box_height = total_height + padding_y * 2

        center_x = self.width() / 2.0
        bottom_margin = max(24, int(self.height() * 0.07))
        box_top = max(0.0, float(self.height() - bottom_margin - box_height))
        box_left = max(0.0, center_x - (box_width / 2.0))

        rect = QRectF(box_left, box_top, box_width, box_height)

        # Draw rounded semi-transparent dark background pill/box
        bg_color = QColor(0, 0, 0, 160)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bg_color))
        painter.drawRoundedRect(rect, 8.0, 8.0)

        # Draw each line with subtle outline/stroke + crisp white text
        painter.setBrush(QBrush(QColor(255, 255, 255)))
        curr_y = box_top + padding_y + metrics.ascent()

        for line in lines:
            line_width = metrics.horizontalAdvance(line)
            line_x = center_x - (line_width / 2.0)

            # Draw text outline for maximum legibility
            path = QPainterPath()
            path.addText(line_x, curr_y, font, line)

            pen = QPen(QColor(0, 0, 0, 220), max(2.0, font_size * 0.08))
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.strokePath(path, pen)
            painter.fillPath(path, QBrush(QColor(255, 255, 255)))

            curr_y += line_height

        painter.end()
