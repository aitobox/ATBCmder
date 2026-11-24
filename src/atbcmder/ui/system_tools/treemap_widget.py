"""Squarified Treemap layout algorithm and TreemapWidget.

Renders an interactive storage map (DaisyDisk style) using the squarified
treemap layout algorithm (Bruls, Huizing, van Wijk) minimizing aspect ratios.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import html
import os
from typing import Any

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFontMetrics,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import QWidget
import shiboken6

from atbcmder.core.i18n import tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.atbsys.schemas import AnalyzeNode, AnalyzeTree, format_bytes

# Modern Apple-inspired vibrant palette for disk blocks
TREEMAP_PALETTE: list[QColor] = [
    QColor(52, 120, 246),   # System Blue
    QColor(175, 82, 222),   # System Purple
    QColor(255, 149, 0),    # System Orange
    QColor(52, 199, 89),    # System Green
    QColor(255, 45, 85),    # System Pink
    QColor(0, 199, 190),    # System Mint
    QColor(88, 86, 214),    # System Indigo
    QColor(50, 173, 230),   # System Teal
    QColor(255, 204, 0),    # System Yellow
    QColor(162, 132, 94),   # System Brown
    QColor(245, 108, 108),  # Coral
    QColor(76, 175, 80),    # Light Green
]


@dataclass
class TreemapItem:
    """Item representing a block within the treemap."""

    label: str = ""
    size_bytes: int = 0
    path: str = ""
    is_file: bool = False
    color: QColor | str | None = None
    children: list[TreemapItem] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.path and self.label:
            self.path = self.label
        elif not self.label and self.path:
            self.label = os.path.basename(self.path) or self.path
        if isinstance(self.color, str):
            self.color = QColor(self.color)


def _worst_aspect_ratio(row_areas: list[float], side_length: float) -> float:
    """Calculate the worst aspect ratio of rectangles in a row along side_length.

    Formula from Bruls, Huizing, van Wijk (2000):
    max( (w^2 * s_max) / s_sum^2, s_sum^2 / (w^2 * s_min) )
    """
    if not row_areas or side_length <= 0:
        return float("inf")
    s_sum = sum(row_areas)
    if s_sum <= 0:
        return float("inf")
    s_max = max(row_areas)
    s_min = min(row_areas)
    if s_min <= 0:
        return float("inf")
    w2 = side_length * side_length
    s2 = s_sum * s_sum
    return max((w2 * s_max) / s2, s2 / (w2 * s_min))


def compute_squarified_layout(
    items: list[TreemapItem],
    width: float,
    height: float,
    x: float = 0.0,
    y: float = 0.0,
) -> list[tuple[TreemapItem, QRectF]]:
    """Compute squarified treemap layout bounding rectangles for items.

    Args:
        items: List of TreemapItem objects to lay out.
        width: Available layout width.
        height: Available layout height.
        x: Top-left X coordinate of container.
        y: Top-left Y coordinate of container.

    Returns:
        List of (TreemapItem, QRectF) tuples containing computed bounds.
    """
    if not items:
        return []

    if width <= 0 or height <= 0:
        return [(it, QRectF(x, y, 0.0, 0.0)) for it in items]

    # Handle total size
    total_size = sum(max(0, it.size_bytes) for it in items)
    if total_size == 0:
        # All items are zero/empty: treat each item with equal weight so they can still render
        effective_weights = {id(it): 1.0 for it in items}
        total_weight = float(len(items))
    else:
        effective_weights = {id(it): float(max(0, it.size_bytes)) for it in items}
        total_weight = float(total_size)

    # Separate items with positive weight from zero weight
    positive_items = [it for it in items if effective_weights[id(it)] > 0]
    zero_items = [it for it in items if effective_weights[id(it)] <= 0]

    # Sort positive items descending by weight
    sorted_items = sorted(
        positive_items,
        key=lambda it: effective_weights[id(it)],
        reverse=True,
    )

    total_area = float(width * height)
    areas = {
        id(it): (effective_weights[id(it)] / total_weight) * total_area
        for it in sorted_items
    }

    result: list[tuple[TreemapItem, QRectF]] = []

    cx = float(x)
    cy = float(y)
    cw = float(width)
    ch = float(height)

    rem = sorted_items[:]

    while rem:
        side = min(cw, ch)
        if side <= 0:
            for it in rem:
                result.append((it, QRectF(cx, cy, 0.0, 0.0)))
            break

        row = [rem[0]]
        rem = rem[1:]

        while rem:
            next_item = rem[0]
            curr_worst = _worst_aspect_ratio([areas[id(it)] for it in row], side)
            new_worst = _worst_aspect_ratio(
                [areas[id(it)] for it in row + [next_item]], side
            )
            if new_worst <= curr_worst:
                row.append(next_item)
                rem = rem[1:]
            else:
                break

        row_sum = sum(areas[id(it)] for it in row)

        if cw <= ch:
            # Shorter side is width: layout row horizontally across cw
            row_h = (row_sum / cw) if cw > 0 else 0.0
            if not rem:
                row_h = ch  # Snap to bottom edge

            rx = cx
            for idx, it in enumerate(row):
                if idx == len(row) - 1:
                    item_w = (cx + cw) - rx
                else:
                    item_w = (areas[id(it)] / row_sum) * cw if row_sum > 0 else 0.0
                rect = QRectF(rx, cy, max(0.0, item_w), max(0.0, row_h))
                result.append((it, rect))
                rx += item_w

            cy += row_h
            ch -= row_h
        else:
            # Shorter side is height: layout row vertically across ch
            row_w = (row_sum / ch) if ch > 0 else 0.0
            if not rem:
                row_w = cw  # Snap to right edge

            ry = cy
            for idx, it in enumerate(row):
                if idx == len(row) - 1:
                    item_h = (cy + ch) - ry
                else:
                    item_h = (areas[id(it)] / row_sum) * ch if row_sum > 0 else 0.0
                rect = QRectF(cx, ry, max(0.0, row_w), max(0.0, item_h))
                result.append((it, rect))
                ry += item_h

            cx += row_w
            cw -= row_w

    for it in zero_items:
        result.append((it, QRectF(x, y, 0.0, 0.0)))

    return result


class TreemapWidget(QWidget):
    """Interactive squarified treemap widget for disk space visualization."""

    node_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[TreemapItem] = []
        self._layout_rects: list[tuple[TreemapItem, QRectF]] = []
        self._selected_path: str = ""
        self._hovered_path: str = ""
        self._total_bytes: int = 0

        self.setMouseTracking(True)
        self.setMinimumSize(120, 80)
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, _theme: str) -> None:
        if shiboken6.isValid(self):
            self.update()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self.update()
        super().changeEvent(event)

    @property
    def items(self) -> list[TreemapItem]:
        """Current list of treemap items."""
        return self._items

    @property
    def layout_rects(self) -> list[tuple[TreemapItem, QRectF]]:
        """Current computed layout rectangles."""
        return self._layout_rects

    @property
    def total_bytes(self) -> int:
        """Total bytes across visualized items."""
        return self._total_bytes

    @property
    def selected_path(self) -> str:
        """Currently selected item path."""
        return self._selected_path

    @property
    def hovered_path(self) -> str:
        """Currently hovered item path."""
        return self._hovered_path

    def set_items(self, items: list[TreemapItem]) -> None:
        """Set items to be visualized in the treemap."""
        self._items = list(items)
        self._total_bytes = sum(max(0, it.size_bytes) for it in self._items)
        self._recompute_layout()
        self.update()

    def set_nodes(self, nodes: list[AnalyzeNode] | None) -> None:
        """Convert and visualize AnalyzeNode hierarchy."""
        if not nodes:
            self.set_items([])
            return

        def _convert(node: AnalyzeNode, idx: int) -> TreemapItem:
            color = TREEMAP_PALETTE[idx % len(TREEMAP_PALETTE)]
            children = [
                _convert(c, idx + i + 1) for i, c in enumerate(node.children or [])
            ]
            return TreemapItem(
                label=os.path.basename(node.path) or node.path,
                size_bytes=node.bytes,
                path=node.path,
                is_file=node.is_file,
                color=color,
                children=children,
            )

        items = [_convert(n, i) for i, n in enumerate(nodes)]
        self.set_items(items)

    def set_tree(self, tree: AnalyzeTree | None) -> None:
        """Populate treemap from an AnalyzeTree."""
        if tree is None:
            self.set_items([])
            return
        self.set_nodes(tree.nodes)
        if tree.total_bytes > 0 or not self._items:
            self._total_bytes = tree.total_bytes

    def select_path(self, path: str) -> None:
        """Highlight item corresponding to given path."""
        if self._selected_path != path:
            self._selected_path = path
            self.update()

    def _recompute_layout(self) -> None:
        """Recompute tile rectangles based on current widget dimensions."""
        margin = 2.0
        w = max(0.0, float(self.width()) - 2 * margin)
        h = max(0.0, float(self.height()) - 2 * margin)
        self._layout_rects = compute_squarified_layout(
            self._items, width=w, height=h, x=margin, y=margin
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._recompute_layout()

    def _item_at_position(self, pos: QPointF) -> tuple[TreemapItem, QRectF] | None:
        for it, r in self._layout_rects:
            if r.contains(pos):
                return it, r
        return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        found = self._item_at_position(pos)
        if found:
            item, rect = found
            if self._hovered_path != item.path:
                self._hovered_path = item.path
                tip_lines = [
                    f"<b>{html.escape(item.label)}</b>",
                    f"{tr('Size')}: {format_bytes(item.size_bytes)}",
                    f"{tr('Type')}: {tr('File') if item.is_file else tr('Folder')}",
                    f"{tr('Path')}: {html.escape(item.path)}",
                ]
                if self._total_bytes > 0 and item.size_bytes > 0:
                    pct = (item.size_bytes / self._total_bytes) * 100
                    tip_lines.append(f"{tr('Share')}: {pct:.1f}%")
                self.setToolTip("<br/>".join(tip_lines))
                self.update()
        else:
            if self._hovered_path:
                self._hovered_path = ""
                self.setToolTip("")
                self.update()

        super().mouseMoveEvent(event)

    def leaveEvent(self, event: Any) -> None:
        if self._hovered_path:
            self._hovered_path = ""
            self.setToolTip("")
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            found = self._item_at_position(pos)
            if found:
                item, _ = found
                self.select_path(item.path)
                self.node_selected.emit(item.path)
            else:
                self.select_path("")
                self.node_selected.emit("")
        super().mousePressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        manager = ThemeManager.instance()
        tokens = manager.tokens()
        is_dark = manager.is_dark()

        # Background follows active theme polarity
        bg_color = QColor(tokens.surface)
        painter.fillRect(self.rect(), bg_color)

        if not self._layout_rects or all(r.width() <= 0 or r.height() <= 0 for _, r in self._layout_rects):
            painter.setPen(QColor(tokens.secondary))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                tr("No disk usage data available"),
            )
            return

        for item, rect in self._layout_rects:
            if rect.width() <= 1.0 or rect.height() <= 1.0:
                continue

            tile_rect = rect.adjusted(1.0, 1.0, -1.0, -1.0)
            base_color = item.color if isinstance(item.color, QColor) else QColor(80, 120, 200)

            is_selected = item.path == self._selected_path
            is_hovered = item.path == self._hovered_path

            if is_selected:
                fill_color = base_color.lighter(125)
                border_color = QColor(255, 255, 255, 240) if is_dark else QColor(29, 29, 31, 230)
                border_width = 2.5
            elif is_hovered:
                fill_color = base_color.lighter(115)
                border_color = QColor(255, 255, 255, 180) if is_dark else QColor(29, 29, 31, 165)
                border_width = 1.5
            else:
                fill_color = base_color
                border_color = base_color.darker(130)
                border_width = 1.0

            painter.setPen(QPen(border_color, border_width))
            painter.setBrush(QBrush(fill_color))
            painter.drawRoundedRect(tile_rect, 4.0, 4.0)

            # Draw labels if block is large enough
            if tile_rect.width() >= 36.0 and tile_rect.height() >= 22.0:
                painter.save()
                painter.setClipRect(tile_rect.adjusted(2.0, 2.0, -2.0, -2.0))

                lum = (fill_color.red() * 299 + fill_color.green() * 587 + fill_color.blue() * 114) / 1000
                text_color = QColor(20, 20, 20) if lum > 165 else QColor(255, 255, 255)
                sub_color = QColor(60, 60, 60) if lum > 165 else QColor(225, 225, 225, 210)

                font_label = painter.font()
                font_label.setPointSize(max(8, min(11, int(tile_rect.height() / 4))))
                font_label.setBold(True)
                painter.setFont(font_label)
                painter.setPen(text_color)

                fm = QFontMetrics(font_label)
                elided_label = fm.elidedText(
                    item.label, Qt.TextElideMode.ElideMiddle, int(tile_rect.width() - 8.0)
                )

                if tile_rect.height() >= 42.0:
                    line1_rect = QRectF(
                        tile_rect.x() + 4.0,
                        tile_rect.y() + 4.0,
                        tile_rect.width() - 8.0,
                        float(fm.height()),
                    )
                    painter.drawText(
                        line1_rect,
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        elided_label,
                    )

                    font_size = painter.font()
                    font_size.setPointSize(max(7, font_label.pointSize() - 2))
                    font_size.setBold(False)
                    painter.setFont(font_size)
                    painter.setPen(sub_color)
                    fm_sub = QFontMetrics(font_size)
                    size_str = format_bytes(item.size_bytes)
                    line2_rect = QRectF(
                        tile_rect.x() + 4.0,
                        tile_rect.y() + 5.0 + float(fm.height()),
                        tile_rect.width() - 8.0,
                        float(fm_sub.height()),
                    )
                    painter.drawText(
                        line2_rect,
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        size_str,
                    )
                else:
                    painter.drawText(
                        tile_rect.adjusted(4.0, 2.0, -4.0, -2.0),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        elided_label,
                    )

                painter.restore()
