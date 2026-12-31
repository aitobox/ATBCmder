"""Cursor item details in the center of the Stylish panel footer.

:class:`PanelCursorDetailWidget` paints up to three texts on one line.
:class:`CursorDetailController` fills it in two phases: an instant prefix with
text the list cuts off, then content details probed on a background thread.
Nothing that is already readable in the list is repeated.
"""
from __future__ import annotations

import html
import logging
from collections import OrderedDict
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPaintEvent
from PySide6.QtWidgets import QAbstractItemView, QSizePolicy, QStyleOptionViewItem, QWidget

from ..core.cursor_detail_probe import (
    NO_DETAIL,
    CursorDetailData,
    DetailKind,
    format_cursor_detail,
    is_probeable_path,
    probe_cursor_detail,
)
from ..core.fs_entry import COL_IDX, FileEntry
from ..core.theme_manager import ThemeManager
from ..core.theme_metrics import space
from ..utils.qt_utils import safe_disconnect
from .panel_footer import _caption_tabular_font

if TYPE_CHECKING:
    from .file_panel_tab import FilePanelTab

logger = logging.getLogger(__name__)

_SEPARATOR = " · "
_DIVIDER_WIDTH = 1
_MIN_PART_WIDTH = 28  # px; a shorter elided text is unreadable, so it is dropped


class PanelCursorDetailWidget(QWidget):
    """Single-line renderer: instant prefix, primary and secondary detail."""

    FULL_WIDTH = 640
    COMPACT_WIDTH = 480

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelCursorDetail")
        self._instant = ""
        self._data: CursorDetailData = NO_DETAIL
        self._primary = ""
        self._secondary = ""
        self._warning = False
        self._active = False
        self._panel_width = self.FULL_WIDTH
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)

    # -- content -----------------------------------------------------------

    def set_detail(self, instant: str, data: CursorDetailData = NO_DETAIL) -> None:
        """Show *instant* followed by the formatted *data*."""
        if instant == self._instant and data == self._data:
            return
        self._instant = instant
        self._data = data
        self._sync_text()

    def clear(self) -> None:
        self.set_detail("")

    def detail(self) -> CursorDetailData:
        return self._data

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def set_panel_width(self, width: int) -> bool:
        """Apply the breakpoint for *width*; True when the visible parts changed."""
        before = self._breakpoint()
        self._panel_width = width
        if self._breakpoint() == before:
            return False
        self._sync_text()
        return True

    def _breakpoint(self) -> int:
        return (self._panel_width >= self.COMPACT_WIDTH) + (self._panel_width >= self.FULL_WIDTH)

    def is_blank_width(self) -> bool:
        """True when the panel is too narrow to show anything."""
        return self._breakpoint() == 0

    def visible_parts(self) -> tuple[str, str, str]:
        """``(instant, primary, secondary)`` as shown at the current panel width."""
        level = self._breakpoint()
        if level == 0:
            return "", "", ""
        return self._instant, self._primary, self._secondary if level == 2 else ""

    def _sync_text(self) -> None:
        self._primary, self._secondary, self._warning = format_cursor_detail(self._data)
        text = "" if self.is_blank_width() else _SEPARATOR.join(
            part for part in (self._instant, self._primary, self._secondary) if part)
        # File names may contain markup characters; show them literally.
        self.setToolTip(f"<qt>{html.escape(text)}</qt>" if "<" in text or "&" in text else text)
        self.setAccessibleName(text)
        self.update()

    def retranslate_ui(self) -> None:
        self._sync_text()

    # -- appearance --------------------------------------------------------

    def _on_theme_changed(self, _theme: str) -> None:
        self.apply_theme()

    def apply_theme(self) -> None:
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(0, QFontMetrics(_caption_tabular_font(bold=False)).height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _layout_parts(self, metrics: QFontMetrics, available: int) -> list[tuple[str, str]]:
        """Fit the visible parts into *available* px as ``(role, text)`` pairs.

        The secondary text gives way first, then the instant prefix; the
        primary detail keeps its full width as long as possible.
        """
        instant, primary, secondary = self.visible_parts()
        separator = metrics.horizontalAdvance(_SEPARATOR)
        middle, right = Qt.TextElideMode.ElideMiddle, Qt.TextElideMode.ElideRight
        if instant and primary:
            wanted = metrics.horizontalAdvance(primary) + separator
            # A long primary (a symlink target) leaves the prefix a third.
            room = max(available - wanted, available // 3)
            instant = metrics.elidedText(instant, middle, room) if room >= _MIN_PART_WIDTH else ""
        parts: list[tuple[str, str]] = []
        left = available
        for role, text, mode in (
            ("instant", instant, middle), ("primary", primary, middle), ("secondary", secondary, right),
        ):
            if not text:
                continue
            room = left - (separator if parts else 0)
            width = metrics.horizontalAdvance(text)
            if width > room:
                if room < _MIN_PART_WIDTH:
                    break
                text = metrics.elidedText(text, mode, room)
                width = metrics.horizontalAdvance(text)
            parts.append((role, text))
            left = room - width
        return parts

    def paintEvent(self, _event: QPaintEvent) -> None:
        if not any(self.visible_parts()):
            return
        tokens = ThemeManager.instance().tokens()
        font = _caption_tabular_font(bold=False)
        metrics = QFontMetrics(font)
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        offset = _DIVIDER_WIDTH + space("md")
        parts = self._layout_parts(metrics, self.width() - offset)
        if not parts:
            return
        secondary = QColor(tokens.secondary)
        primary = QColor(tokens.text) if self._active else secondary
        colors = {
            "instant": primary,
            "primary": QColor(tokens.danger) if self._warning else primary,
            "secondary": QColor(tokens.danger) if self._warning else secondary,
        }
        painter = QPainter(self)
        try:
            inset = space("xxs")
            divider_x = self.width() - _DIVIDER_WIDTH if rtl else 0
            painter.fillRect(
                divider_x, inset, _DIVIDER_WIDTH, self.height() - 2 * inset, QColor(tokens.hairline))
            painter.setFont(font)
            # Each text keeps its own direction: paths stay LTR in an RTL layout.
            painter.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
            flags = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
                        | Qt.AlignmentFlag.AlignAbsolute) | int(Qt.TextFlag.TextSingleLine)

            def draw(text: str, color: QColor) -> None:
                nonlocal offset
                width = metrics.horizontalAdvance(text)
                x = self.width() - offset - width if rtl else offset
                painter.setPen(color)
                painter.drawText(QRectF(x, 0, width + 1, self.height()), flags, text)
                offset += width

            for i, (role, text) in enumerate(parts):
                if i:
                    draw(_SEPARATOR, secondary)
                draw(text, colors[role])
        finally:
            painter.end()


class _ProbeBridge(QObject):
    """Carries results to the GUI thread and the newest generation to workers.

    Owned by the controller and by each running task, so a task that outlives
    the panel still has a valid object to emit from.
    """

    finished = Signal(int, object, object)  # generation, cache key, CursorDetailData

    def __init__(self) -> None:
        super().__init__()
        self.generation = 0


_CacheKey = tuple[str, float, int]


class _ProbeTask(QRunnable):
    def __init__(self, bridge: _ProbeBridge, key: _CacheKey, is_dir: bool, is_link: bool) -> None:
        super().__init__()
        self._bridge = bridge
        self._generation = bridge.generation
        self._key = key
        self._is_dir = is_dir
        self._is_link = is_link

    def run(self) -> None:
        if self._generation != self._bridge.generation:
            return  # the cursor moved on while this task was queued
        path, _mtime, size = self._key
        data = probe_cursor_detail(path, is_dir=self._is_dir, is_link=self._is_link, size=size)
        self._bridge.finished.emit(self._generation, self._key, data)


class CursorDetailController(QObject):
    """Keeps a :class:`PanelCursorDetailWidget` in sync with a tab's cursor."""

    DEBOUNCE_MS = 120
    CACHE_SIZE = 256

    def __init__(
        self,
        widget: PanelCursorDetailWidget,
        parent: QObject | None = None,
        *,
        is_suppressed: Callable[[], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self._widget = widget
        self._is_suppressed = is_suppressed
        self._tab: FilePanelTab | None = None
        self._connections: list[tuple] = []
        self._thumb_view: QAbstractItemView | None = None
        self._cache: OrderedDict[_CacheKey, CursorDetailData] = OrderedDict()
        self._key: _CacheKey | None = None
        self._entry: FileEntry | None = None
        self._data: CursorDetailData = NO_DETAIL
        self._bridge = _ProbeBridge()
        self._bridge.finished.connect(self._on_probed, Qt.ConnectionType.QueuedConnection)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(self.DEBOUNCE_MS)
        self._debounce.timeout.connect(self._start_probe)

    # -- binding -----------------------------------------------------------

    def bind(self, tab: FilePanelTab | None) -> None:
        """Follow the cursor of *tab*; the previous tab is released."""
        if tab is not self._tab:
            self._unbind()
            self._tab = tab
            if tab is not None:
                header = tab.table_view.horizontalHeader()
                for signal in (
                    tab.model.active_entry_changed,
                    tab.model.loading_changed,
                    tab.model.flat_view_changed,
                    tab.stacked.currentChanged,
                    header.sectionResized,
                ):
                    self._connect(signal)
        self.refresh()

    def _connect(self, signal) -> None:
        signal.connect(self.refresh)
        self._connections.append((signal, self.refresh))

    def _unbind(self) -> None:
        for signal, slot in self._connections:
            safe_disconnect(signal, slot)
        self._connections.clear()
        self._thumb_view = None
        self._tab = None

    def watch_status_labels(self, *labels: QWidget) -> None:
        """Refresh whenever one of the transient status *labels* shows or hides."""
        for label in labels:
            label.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self.refresh()
        return False

    def set_panel_width(self, width: int) -> None:
        if self._widget.set_panel_width(width):
            self.refresh()

    def retranslate_ui(self) -> None:
        self._widget.retranslate_ui()

    def shutdown(self) -> None:
        """Stop following the cursor and wait briefly for a running probe.

        :meth:`bind` starts the controller again.
        """
        self._unbind()
        self._reset()
        self._pool.clear()
        self._pool.waitForDone(500)

    # -- phase 1: instant --------------------------------------------------

    def refresh(self, *_args: object) -> None:
        """Re-evaluate the cursor entry; probes only when the entry changed."""
        tab = self._tab
        entry = tab.model.get_active_entry() if tab is not None else None
        if (
            tab is None or entry is None or self._widget.is_blank_width()
            or (self._is_suppressed is not None and self._is_suppressed())
        ):
            self._reset()
            return
        key = (entry.path, entry.mtime, entry.size)
        # "..", when compared by path alone, equals its parent folder.
        if key != self._key or self._entry is None or (entry.name == "..") != (self._entry.name == ".."):
            self._select(entry, key)
        self._widget.set_detail(self._instant_prefix(tab, entry), self._data)

    def _reset(self) -> None:
        self._debounce.stop()
        self._bridge.generation += 1
        self._key = None
        self._entry = None
        self._data = NO_DETAIL
        self._widget.clear()

    def _select(self, entry: FileEntry, key: _CacheKey) -> None:
        self._debounce.stop()
        self._bridge.generation += 1
        self._key = key
        self._entry = entry
        self._data = NO_DETAIL
        if entry.name == ".." or not is_probeable_path(entry.path):
            return
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            self._data = cached
        else:
            self._debounce.start()

    def _instant_prefix(self, tab: FilePanelTab, entry: FileEntry) -> str:
        """Text of the cursor entry that the current view hides or cuts off."""
        if entry.name == "..":
            return entry.path.removeprefix("vfs://")
        view = tab.stacked.currentWidget()
        row = tab.model.active_row
        if view is tab.table_view:
            name_cut = self._is_column_cut(view, row, COL_IDX["name"])
            path_cut = view.isColumnHidden(COL_IDX["path"]) or self._is_column_cut(view, row, COL_IDX["path"])
        else:
            self._watch_thumbnail_view(view)
            name_cut = self._is_card_label_cut(view, row)
            path_cut = True
        name = entry.name if name_cut else ""
        if not (tab.model.is_search_results or tab.is_flat_view()):
            return name
        if not path_cut:
            return ""  # the Path column already spells out folder and name
        folder = "" if entry.rel_dir in ("", ".") else entry.rel_dir
        return f"{folder.rstrip('/')}/{name}" if folder and name else folder or name

    @staticmethod
    def _view_option(view: QAbstractItemView) -> QStyleOptionViewItem:
        option = QStyleOptionViewItem()
        view.initViewItemOption(option)
        return option

    def _is_column_cut(self, view: QAbstractItemView, row: int, column: int) -> bool:
        # Same measure as the cell tooltip, so both agree on what is cut off.
        index = view.model().index(row, column)
        needed = view.itemDelegateForIndex(index).sizeHint(self._view_option(view), index).width()
        return needed > view.columnWidth(column)  # type: ignore[attr-defined]

    def _is_card_label_cut(self, view: QAbstractItemView, row: int) -> bool:
        index = view.model().index(row, COL_IDX["name"])
        option = self._view_option(view)
        delegate = view.itemDelegateForIndex(index)
        option.rect.setSize(delegate.sizeHint(option, index))
        return delegate.is_text_truncated(option, index, option.rect)  # type: ignore[attr-defined]

    def _watch_thumbnail_view(self, view: QAbstractItemView) -> None:
        """Follow zoom changes of the lazily created thumbnail view."""
        if view is not self._thumb_view:
            self._thumb_view = view
            self._connect(view.iconSizeChanged)

    # -- phase 2: background probe -----------------------------------------

    def _start_probe(self) -> None:
        if self._key is not None and self._entry is not None:
            self._pool.clear()
            self._pool.start(_ProbeTask(self._bridge, self._key, self._entry.is_dir, self._entry.is_link))

    def _on_probed(self, generation: int, key: _CacheKey, data: CursorDetailData) -> None:
        # A link's target and folder permissions can change without touching the
        # entry itself, so those results are never reused.
        if data.kind is not DetailKind.SYMLINK and not data.access_denied:
            self._cache[key] = data
            self._cache.move_to_end(key)
            while len(self._cache) > self.CACHE_SIZE:
                self._cache.popitem(last=False)
        if generation == self._bridge.generation:
            self._data = data
            self.refresh()
