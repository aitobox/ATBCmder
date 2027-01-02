"""Keeps the outline of a document in step with what is scrolled into view."""
from __future__ import annotations

from bisect import bisect_right
from typing import Optional, Sequence

from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtGui import QTextBlock
from PySide6.QtWidgets import QPlainTextEdit, QTextBrowser, QTreeWidget, QTreeWidgetItem

#: Data roles of an outline item: the anchor and the source line of its heading.
ANCHOR_ROLE = Qt.ItemDataRole.UserRole
LINE_ROLE = Qt.ItemDataRole.UserRole + 2
#: A heading this many pixels below the top edge already counts as reached.
LOOKAHEAD = 24


class OutlineTracker(QObject):
    """Selects the outline entry of the topmost heading while the user scrolls."""

    def __init__(self, tree: QTreeWidget, browser: QTextBrowser, source: QPlainTextEdit) -> None:
        super().__init__(tree)
        self._tree = tree
        self._browser = browser
        self._source = source
        self._items: dict[str, QTreeWidgetItem] = {}
        self._lines: list[tuple[int, QTreeWidgetItem]] = []
        #: Headings found so far: document positions and the anchors at them.
        self._positions: list[int] = []
        self._anchors: list[str] = []
        self._next_block: Optional[QTextBlock] = None
        browser.verticalScrollBar().valueChanged.connect(self._on_preview_scrolled)
        source.verticalScrollBar().valueChanged.connect(self._on_source_scrolled)

    def set_items(self, items: Sequence[QTreeWidgetItem]) -> None:
        """Follow the headings of the document now in the browser, in document order."""
        self._items = {str(item.data(0, ANCHOR_ROLE)): item for item in items}
        lines = ((item.data(0, LINE_ROLE), item) for item in items)
        self._lines = [(line, item) for line, item in lines if isinstance(line, int)]
        self._positions = []
        self._anchors = []
        self._next_block = self._browser.document().begin() if items else None
        if items:
            self._on_preview_scrolled()

    def _on_preview_scrolled(self, _value: int = 0) -> None:
        if not self._items or not self._browser.isVisible():
            return
        top = self._browser.cursorForPosition(QPoint(4, LOOKAHEAD)).position()
        self._index_until(top)
        index = bisect_right(self._positions, top) - 1
        self._select(self._items.get(self._anchors[index]) if index >= 0 else None)

    def _index_until(self, position: int) -> None:
        """Look for headings up to *position*; only new ground is searched."""
        block = self._next_block
        if block is None:
            return
        while block.isValid() and block.position() <= position:
            if block.blockFormat().headingLevel() > 0:
                fragments = block.begin()
                while not fragments.atEnd():
                    for anchor in fragments.fragment().charFormat().anchorNames():
                        if anchor in self._items:
                            self._positions.append(block.position())
                            self._anchors.append(anchor)
                    fragments += 1
            block = block.next()
        self._next_block = block if block.isValid() else None

    def _on_source_scrolled(self, _value: int = 0) -> None:
        if not self._lines or not self._source.isVisible() or self._browser.isVisible():
            return
        line = self._source.cursorForPosition(QPoint(4, LOOKAHEAD)).blockNumber() + 1
        index = bisect_right([number for number, _item in self._lines], line) - 1
        self._select(self._lines[index][1] if index >= 0 else None)

    def _select(self, item: Optional[QTreeWidgetItem]) -> None:
        if item is self._tree.currentItem():
            return
        self._tree.setCurrentItem(item)
        if item is not None and not item.isHidden():
            self._tree.scrollToItem(item)
