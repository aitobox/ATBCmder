"""HexView — hex dump of a file of any size, reading only the rows on screen.

Rows are painted straight from a small block cache. Missing blocks are read on a worker, so
a slow disk or network share never blocks the window.
"""
from __future__ import annotations

from collections import OrderedDict
from typing import Callable, Optional

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QContextMenuEvent,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QAbstractScrollArea, QMenu, QWidget

from atbcmder.core.i18n import tr

from .hex_inspector import build_hex_dump, hex_address_width, offset_from_hex_line
from .panel_job import JobContext, PanelJobSlot
from .viewer_palette import viewer_palette

ROW_BYTES = 16
BLOCK_BYTES = 64 * 1024
#: 4 MB of the file stay in memory at most.
MAX_BLOCKS = 64
#: Scroll bars count in ``int``; longer files scroll in steps of several rows.
MAX_SCROLL_STEPS = 1 << 30
MAX_COPY_BYTES = 4 * 1024 * 1024
_MARGIN = 6

Reader = Callable[[int, int], bytes]


class HexView(QAbstractScrollArea):
    """Shows address, bytes and text of each 16-byte row."""

    #: Offset of the byte under the cursor; ``object`` because a Qt ``int`` ends at 2 GB.
    offset_changed = Signal(object)
    #: Number of selected bytes.
    selection_changed = Signal(object)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("HexView")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        self._read: Optional[Reader] = None
        self._size = 0
        self._top_row = 0
        self._cursor = 0
        self._anchor = 0
        self._has_selection = False
        self._blocks: OrderedDict[int, bytes] = OrderedDict()
        self._wanted: set[int] = set()
        self._job = PanelJobSlot(self)
        self._error = ""
        self._syncing = False
        self._cursor_waits = False
        self._wheel_rest = 0
        self.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self.horizontalScrollBar().valueChanged.connect(lambda _value: self.viewport().update())

    # -- content -----------------------------------------------------------

    def set_source(self, size: int, read: Reader, offset: int = 0) -> None:
        """Show *size* bytes that *read(offset, count)* returns; it is called on a worker."""
        self.clear()
        self._read = read
        self._size = max(0, size)
        self._update_scroll_bars()
        self.go_to(offset)
        self._bytes(self.top_offset, self.page_rows * ROW_BYTES)  # read before the first paint

    def clear(self) -> None:
        self._job.cancel()
        self._read = None
        self._size = self._top_row = self._cursor = self._anchor = 0
        self._has_selection = False
        self._blocks.clear()
        self._wanted.clear()
        self._error = ""
        self._update_scroll_bars()
        self.viewport().update()

    @property
    def is_loading(self) -> bool:
        return self._job.is_running

    @property
    def error(self) -> str:
        """Why the file could not be read, or an empty text."""
        return self._error

    @property
    def cached_bytes(self) -> int:
        return sum(map(len, self._blocks.values()))

    @property
    def cursor_offset(self) -> int:
        return self._cursor

    @property
    def top_offset(self) -> int:
        return self._top_row * ROW_BYTES

    def selected_range(self) -> tuple[int, int]:
        """Start and length of the selection; a length of 0 without one."""
        if not self._has_selection:
            return self._cursor, 0
        start, end = sorted((self._anchor, self._cursor))
        return start, end - start + 1

    def _bytes(self, start: int, count: int) -> Optional[bytes]:
        """Cached bytes, or ``None`` after asking for the missing blocks."""
        end = min(self._size, start + count)
        if start >= end:
            return b""
        needed = range(start // BLOCK_BYTES, (end - 1) // BLOCK_BYTES + 1)
        missing = [block for block in needed if block not in self._blocks]
        if missing:
            self._request(missing)
            return None
        for block in needed:
            self._blocks.move_to_end(block)
        data = b"".join(self._blocks[block] for block in needed)
        skip = start - needed[0] * BLOCK_BYTES
        return data[skip:skip + end - start]

    def bytes_at_cursor(self, count: int) -> bytes:
        """Bytes from the cursor on. Empty while they are being read; ``offset_changed`` follows."""
        first, last = self._cursor // BLOCK_BYTES, (self._cursor + count - 1) // BLOCK_BYTES
        data = b"".join(self._blocks.get(block, b"") for block in range(first, last + 1))
        self._cursor_waits = first not in self._blocks
        skip = self._cursor - first * BLOCK_BYTES
        return b"" if self._cursor_waits else data[skip:skip + count]

    def _request(self, blocks: list[int]) -> None:
        if self._read is None or self._error or (self._job.is_running and self._wanted >= set(blocks)):
            return
        read = self._read
        self._wanted = set(blocks)

        def work(ctx: JobContext) -> dict[int, bytes]:
            found = {}
            for block in blocks:
                ctx.check()
                found[block] = read(block * BLOCK_BYTES, BLOCK_BYTES)
            return found

        self._job.start(work, on_done=self._on_blocks, on_error=self._on_error)

    def _on_blocks(self, blocks: dict[int, bytes]) -> None:
        self._blocks.update(blocks)
        while len(self._blocks) > MAX_BLOCKS:
            self._blocks.popitem(last=False)
        self.viewport().update()
        if self._cursor_waits:
            self.offset_changed.emit(self._cursor)

    def _on_error(self, error: Exception) -> None:
        self._error = str(error) or type(error).__name__
        self.viewport().update()

    # -- geometry ----------------------------------------------------------

    def _row_height(self) -> int:
        return max(1, self.fontMetrics().height())

    def _char_width(self) -> float:
        return max(1.0, self.fontMetrics().horizontalAdvance("0" * 64) / 64)

    @property
    def row_count(self) -> int:
        return -(-self._size // ROW_BYTES)

    @property
    def page_rows(self) -> int:
        return max(1, self.viewport().height() // self._row_height())

    def _max_top_row(self) -> int:
        return max(0, self.row_count - self.page_rows)

    def _step(self) -> int:
        return self._max_top_row() // MAX_SCROLL_STEPS + 1

    def _update_scroll_bars(self) -> None:
        self._syncing = True
        try:
            bar = self.verticalScrollBar()
            bar.setRange(0, self._max_top_row() // self._step())
            bar.setPageStep(max(1, self.page_rows // self._step()))
            bar.setValue(self._top_row // self._step())
            columns = hex_address_width(self._size) + 2 + 48 + 2 + ROW_BYTES
            width = int(columns * self._char_width()) + 2 * _MARGIN
            side = self.horizontalScrollBar()
            side.setRange(0, max(0, width - self.viewport().width()))
            side.setPageStep(self.viewport().width())
        finally:
            self._syncing = False

    def _on_scrolled(self, value: int) -> None:
        if not self._syncing:
            bar = self.verticalScrollBar()
            self._top_row = self._max_top_row() if value == bar.maximum() else value * self._step()
            self.viewport().update()

    def scroll_rows(self, rows: int) -> None:
        self._top_row = max(0, min(self._max_top_row(), self._top_row + rows))
        self._update_scroll_bars()
        self.viewport().update()

    def _offset_at(self, position: QPoint) -> int:
        row = self._top_row + max(0, position.y()) // self._row_height()
        row = min(row, max(0, self.row_count - 1))
        column = int((position.x() - _MARGIN + self.horizontalScrollBar().value()) / self._char_width())
        address = f"{row * ROW_BYTES:0{hex_address_width(self._size)}x}  "
        offset = offset_from_hex_line(address, max(0, column))
        return max(0, min(self._size - 1, row * ROW_BYTES if offset is None else offset))

    # -- navigation --------------------------------------------------------

    def go_to(self, offset: int, *, extend: bool = False, center: bool = False) -> None:
        """Move the cursor to *offset* and bring it into view."""
        if self._size <= 0:
            return
        self._cursor = max(0, min(self._size - 1, offset))
        if not extend:
            self._anchor = self._cursor
        self._has_selection = extend and self._anchor != self._cursor
        row = self._cursor // ROW_BYTES
        if center or not self._top_row <= row < self._top_row + self.page_rows:
            above = self.page_rows // 2 if center else (0 if row < self._top_row else self.page_rows - 1)
            self._top_row = max(0, min(self._max_top_row(), row - above))
        self._update_scroll_bars()
        self.viewport().update()
        self.offset_changed.emit(self._cursor)
        self.selection_changed.emit(self.selected_range()[1])

    def select_range(self, start: int, length: int) -> None:
        """Select *length* bytes from *start* and center them."""
        self.go_to(start, center=True)
        if length > 1:
            self._anchor, self._cursor = min(self._size - 1, start + length - 1), start
            self._has_selection = True
            self.selection_changed.emit(length)
            self.viewport().update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_hex()
            return
        modifiers = event.modifiers()
        control = bool(modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
        page = self.page_rows * ROW_BYTES
        row_start = self._cursor - self._cursor % ROW_BYTES
        targets = {
            Qt.Key.Key_Left: self._cursor - 1, Qt.Key.Key_Right: self._cursor + 1,
            Qt.Key.Key_Up: self._cursor - ROW_BYTES, Qt.Key.Key_Down: self._cursor + ROW_BYTES,
            Qt.Key.Key_PageUp: self._cursor - page, Qt.Key.Key_PageDown: self._cursor + page,
            Qt.Key.Key_Home: 0 if control else row_start,
            Qt.Key.Key_End: self._size - 1 if control else row_start + ROW_BYTES - 1,
        }
        target = targets.get(Qt.Key(event.key()))
        if target is None or self._size <= 0 or modifiers & Qt.KeyboardModifier.AltModifier:
            event.ignore()  # the viewer window has shortcuts of its own
            return
        if 0 <= target < self._size or event.key() not in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.go_to(target, extend=bool(modifiers & Qt.KeyboardModifier.ShiftModifier))

    def wheelEvent(self, event: QWheelEvent) -> None:
        pixels, angle = event.pixelDelta(), event.angleDelta()
        if abs(angle.x()) > abs(angle.y()):
            super().wheelEvent(event)
            return
        if not pixels.isNull():
            self._wheel_rest = self._wheel_rest - pixels.y()
            rows = int(self._wheel_rest / self._row_height())
            self._wheel_rest -= rows * self._row_height()
        else:
            rows = -round(angle.y() / 120 * 3)
        self.scroll_rows(rows)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._size > 0:
            extend = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self.go_to(self._offset_at(event.position().toPoint()), extend=extend)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and self._size > 0:
            position = event.position().toPoint()
            if position.y() < 0:
                self.scroll_rows(-1)
            elif position.y() > self.viewport().height():
                self.scroll_rows(1)
            self.go_to(self._offset_at(position), extend=True)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._top_row = min(self._top_row, self._max_top_row())
        self._update_scroll_bars()

    def refresh_metrics(self) -> None:
        """Lay out again after a font change."""
        self._update_scroll_bars()
        self.viewport().update()

    # -- clipboard ---------------------------------------------------------

    def _selected_bytes(self) -> bytes:
        start, length = self.selected_range()
        if self._read is None or self._size <= 0:
            return b""
        try:
            return self._read(start, min(max(1, length), MAX_COPY_BYTES))
        except OSError:  # unreadable bytes are shown as missing
            return b""

    def copy_hex(self) -> None:
        QGuiApplication.clipboard().setText(self._selected_bytes().hex(" "))

    def copy_text(self) -> None:
        QGuiApplication.clipboard().setText(self._selected_bytes().decode("utf-8", "replace").replace("\0", ""))

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = QMenu(self)
        for title, slot in ((tr("Copy as Hex"), self.copy_hex), (tr("Copy as Text"), self.copy_text)):
            action = QAction(title, menu)
            action.triggered.connect(slot)
            menu.addAction(action)
        menu.exec(event.globalPos())

    # -- painting ----------------------------------------------------------

    def visible_text(self) -> str:
        """The dump of the rows on screen; empty while they are being read."""
        data = self._bytes(self.top_offset, (self.page_rows + 1) * ROW_BYTES)
        return build_hex_dump(data, self.top_offset, self._size) if data else ""

    def paintEvent(self, event: QPaintEvent) -> None:
        pal = viewer_palette()
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), QColor(pal.canvas_bg))
        painter.setFont(self.font())
        if self._error:
            painter.setPen(QColor(pal.err_fg))
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, self._error)
            return
        char, height = self._char_width(), self._row_height()
        left = _MARGIN - self.horizontalScrollBar().value()
        ascent = self.fontMetrics().ascent()
        address_chars = hex_address_width(self._size) + 2
        start, length = self.selected_range()
        if self._size > 0:
            self._paint_selection(painter, start, max(1, length), QColor(pal.selected_bg))
        for number, line in enumerate(self.visible_text().splitlines()):
            baseline = number * height + ascent
            painter.setPen(QColor(pal.secondary_fg))
            painter.drawText(QPoint(left, baseline), line[:address_chars])
            painter.setPen(QColor(pal.body_fg))
            painter.drawText(QPoint(int(left + address_chars * char), baseline), line[address_chars:])

    def _paint_selection(self, painter: QPainter, start: int, length: int, color: QColor) -> None:
        char, height = self._char_width(), self._row_height()
        left = _MARGIN - self.horizontalScrollBar().value() + (hex_address_width(self._size) + 2) * char
        for row in range(self.page_rows + 1):
            base = (self._top_row + row) * ROW_BYTES
            first, last = max(start, base) - base, min(start + length, base + ROW_BYTES) - base - 1
            if first > last:
                continue
            hex_from, hex_to = (3 * column + (column >= 8) for column in (first, last))
            for begin, end in ((hex_from, hex_to + 2), (50 + first, 51 + last)):
                painter.fillRect(QRect(int(left + begin * char), row * height, int((end - begin) * char) + 1, height),
                                 color)
