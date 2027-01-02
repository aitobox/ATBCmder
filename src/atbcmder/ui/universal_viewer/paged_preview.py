"""Shows a long rendered document in a browser, one part at a time."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets, space
from .html_filler import HtmlFiller, Wrap, unwrapped
from .markdown_document import LoadedMarkdown, PreviewPart, PreviewPiece
from .preview_images import ImageRef, ImageTextBrowser

#: Slices below a heading that are in place before it is scrolled to the top.
_SLICES_BELOW_ANCHOR = 2


class PagedPreview(QObject):
    """Owns what the browser shows: the parts of a document, and the one in view."""

    #: The part in view, the number of parts, or whether all are known has changed.
    parts_changed = Signal()
    #: The content of the browser is about to be replaced.
    replaced = Signal()
    #: All of the part in view is in place.
    filled = Signal()

    def __init__(self, browser: ImageTextBrowser) -> None:
        super().__init__(browser)
        self._browser = browser
        self._filler = HtmlFiller(browser)
        self._wrap: Wrap = unwrapped
        self.parts: list[PreviewPart] = []
        self.index = 0
        self.is_complete = False
        self._anchors: dict[str, tuple[int, int]] = {}
        self._images: dict[str, ImageRef] = {}
        self._is_shown = False
        #: Where to scroll once the part is in place: an anchor, or a share of its height.
        self._anchor = ""
        self._place = 0.0
        self._scrolled_to: Optional[int] = None
        #: Source line to return to once the part that holds it has been rendered again.
        self._line: Optional[float] = None
        self._line_count = 0

    @property
    def browser(self) -> ImageTextBrowser:
        return self._browser

    @property
    def is_filling(self) -> bool:
        return self._filler.is_running

    def reset(self) -> None:
        """Forget the document; the browser itself is left alone."""
        self._filler.cancel()
        self._wrap = unwrapped
        self.parts = []
        self.index = 0
        self.is_complete = False
        self._anchors = {}
        self._images = {}
        self._is_shown = False
        self._anchor, self._place, self._scrolled_to = "", 0.0, None
        self._line, self._line_count = None, 0
        self.parts_changed.emit()

    def begin(self, wrap: Wrap) -> None:
        """Expect a document, or the same one again in another form.

        What is in the browser stays until the same place of the new document arrives.
        """
        if self._is_shown:
            self._place = self._scroll_share()
            if self.is_complete and self.index:
                # Highlighting adds more or less HTML in another theme, so the parts differ.
                first, end = self.lines_in_view(self._line_count)
                self._line = first + self._place * (end - first)
        self._filler.cancel()
        self._wrap = wrap
        self.parts = []
        self.is_complete = False
        self._images = {}
        self._is_shown = False
        self.parts_changed.emit()

    def add_piece(self, piece: PreviewPiece) -> None:
        """Take a stretch of the document while the rest is still being rendered."""
        before = len(self.parts)
        while len(self.parts) <= piece.part:
            self.parts.append(PreviewPart([], piece.line))
        self.parts[piece.part].slices.extend(piece.slices)
        self._images.update(piece.images)
        if self._line is not None:
            if self.parts[-1].line > self._line:
                self._return_to_line()
        elif piece.part == self.index:
            if self._is_shown:
                self._filler.append(piece.slices)
            else:
                self._fill()
        elif piece.part > self.index:
            self._filler.finish()
        if len(self.parts) != before:
            self.parts_changed.emit()

    def complete(self, loaded: LoadedMarkdown) -> None:
        """Take the whole document; pieces that arrived before were parts of it."""
        self.parts = loaded.parts
        self._anchors = loaded.anchors
        self._images.update(loaded.images)
        self.is_complete = True
        self._line_count = loaded.content.count("\n") + 1
        if self._line is not None:
            self._return_to_line()
        elif self._is_shown:
            self._filler.finish()
        else:
            self.index = min(self.index, len(self.parts) - 1)
            self._fill()
        self.parts_changed.emit()

    def show_part(self, index: int, *, anchor: str = "", place: float = 0.0) -> None:
        """Replace the part in view, and scroll to *anchor* or to *place*, a share of its height."""
        if not 0 <= index < len(self.parts):
            return
        self.index = index
        self._line = None
        self._anchor, self._place = anchor, place
        self._fill()
        self.parts_changed.emit()

    def refill(self) -> None:
        """Show the same part again, for instance with other font sizes."""
        if self._is_shown:
            self.show_part(self.index, place=self._scroll_share())

    def go_to_anchor(self, name: str) -> None:
        """Scroll to *name*, which may be in another part."""
        part, _slice = self._anchors.get(name, (self.index, 0))
        if part != self.index:
            self.show_part(part, anchor=name)
            return
        self._anchor = name if self.is_filling else ""
        self._browser.scrollToAnchor(name)

    def part_of_line(self, line: int) -> int:
        """The part that holds the 0-based source *line*."""
        return max(0, sum(part.line <= line for part in self.parts) - 1)

    def lines_in_view(self, total: int) -> tuple[int, int]:
        """First source line of the part in view, and the first one after it."""
        if len(self.parts) < 2 or self.index >= len(self.parts):
            return 0, total
        last = self.index + 1 >= len(self.parts)
        return self.parts[self.index].line, total if last else self.parts[self.index + 1].line

    # -- filling --------------------------------------------------------------

    def _return_to_line(self) -> None:
        line, self._line = self._line or 0.0, None
        self.index = self.part_of_line(int(line))
        first, end = self.lines_in_view(self._line_count)
        self._place = min(1.0, max(0.0, (line - first) / max(1, end - first)))
        self._fill()
        self.parts_changed.emit()

    def _fill(self) -> None:
        self._is_shown = True
        self._scrolled_to = None
        self.replaced.emit()
        self._browser.set_images(self._images)
        self._filler.fill_slices(
            self.parts[self.index].slices, self._wrap, self._on_filled,
            more_to_come=not self.is_complete and self.index == len(self.parts) - 1,
            on_slice=self._on_slice)

    def _on_slice(self, placed: int) -> None:
        """Scroll to the wanted heading as soon as it is there."""
        if not self._anchor or self._scrolled_to is not None:
            return
        part, index = self._anchors.get(self._anchor, (-1, 0))
        if part == self.index and placed > index + _SLICES_BELOW_ANCHOR:
            self._browser.scrollToAnchor(self._anchor)
            self._scrolled_to = self._browser.verticalScrollBar().value()

    def _on_filled(self) -> None:
        bar = self._browser.verticalScrollBar()
        anchor, place, scrolled_to = self._anchor, self._place, self._scrolled_to
        self._anchor, self._place, self._scrolled_to = "", 0.0, None
        if anchor:
            if scrolled_to is None or bar.value() == scrolled_to:  # else the reader has moved on
                self._browser.scrollToAnchor(anchor)
        elif place and bar.value() == 0:
            bar.setValue(round(place * (bar.maximum() + bar.pageStep())))
        self.filled.emit()

    def _scroll_share(self) -> float:
        """How much of the part is above the top of the window, as a share of its height."""
        bar = self._browser.verticalScrollBar()
        return bar.value() / max(1, bar.maximum() + bar.pageStep())


class _FittingLabel(QLabel):
    """Shows its short text where there is no room for the full one."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._full = self._short = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_texts(self, full: str, short: str) -> None:
        self._full, self._short = full, short
        self.setToolTip(full)
        self.setAccessibleName(full)
        self.setMinimumWidth(self.fontMetrics().horizontalAdvance(short))
        self._choose()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._choose()

    def _choose(self) -> None:
        fits = self.fontMetrics().horizontalAdvance(self._full) <= self.contentsRect().width()
        text = self._full if fits else self._short
        if text != self.text():
            self.setText(text)


class PartBar(QWidget):
    """Says which part of a long document is in view, with buttons to go on and back."""

    def __init__(self, preview: PagedPreview, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._preview = preview
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("sm", "xxs"))
        layout.setSpacing(space("sm"))
        self.label = _FittingLabel(self)
        self.previous_button = QPushButton(self)
        self.next_button = QPushButton(self)
        self.previous_button.clicked.connect(lambda: preview.show_part(preview.index - 1))
        self.next_button.clicked.connect(lambda: preview.show_part(preview.index + 1))
        layout.addWidget(self.label, 1)
        layout.addWidget(self.previous_button)
        layout.addWidget(self.next_button)
        preview.parts_changed.connect(self.refresh)
        self._is_wanted = True
        self.refresh()

    def set_wanted(self, is_wanted: bool) -> None:
        """Hide the bar even for a long document, or show it again."""
        self._is_wanted = is_wanted
        self.refresh()

    def refresh(self) -> None:
        """Follow the preview, and the language."""
        preview, count = self._preview, len(self._preview.parts)
        number = preview.index + 1
        if preview.is_complete:
            self.label.set_texts(safe_tr("Long document: part %d of %d", number, count), f"{number}/{count}")
        else:
            self.label.set_texts(
                safe_tr("Long document: part %d. The rest is still loading…", number), f"{number}/…")
        self.previous_button.setText(tr("Previous Part"))
        self.next_button.setText(tr("Next Part"))
        self.previous_button.setEnabled(0 < preview.index <= count)
        self.next_button.setEnabled(number < count)
        self.setVisible(count > 1 and self._is_wanted)
