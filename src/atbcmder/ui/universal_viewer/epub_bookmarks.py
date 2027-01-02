"""Bookmarks of an EPUB reader: the stored list and its toolbar menu.

A bookmark is a chapter and how far down that chapter the reader was, as a
fraction, so it still points to the same passage after the font size or the
column width changes.  The list is kept in the configuration beside the reading
progress, under a key derived from the file path.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMenu, QToolButton, QWidget

from atbcmder.core.config import Config
from atbcmder.core.i18n import tr

from ..utils import lucide_icon

#: Two positions closer than this are the same bookmark.
SAME_PLACE = 0.02


@dataclass(frozen=True, order=True)
class EpubBookmark:
    """A place in the book, *percent* (0 to 1) of the way down *chapter*."""

    chapter: int
    percent: float
    title: str = ""


def bookmarks_key(filepath: str) -> str:
    return f"epub_bookmarks_{hashlib.sha256(filepath.encode('utf-8')).hexdigest()}"


def load_bookmarks(filepath: str) -> list[EpubBookmark]:
    """The bookmarks of a book in reading order; damaged entries are dropped."""
    saved = Config().get("viewer", bookmarks_key(filepath), default=[])
    found = []
    for entry in saved if isinstance(saved, list) else []:
        try:
            percent = min(1.0, max(0.0, float(entry["percent"])))
            found.append(EpubBookmark(max(0, int(entry["chapter"])), percent, str(entry.get("title", ""))))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return sorted(found)


def toggle_bookmark(filepath: str, place: EpubBookmark) -> bool:
    """Add *place*, or remove the bookmark already there; True when it was added."""
    bookmarks = load_bookmarks(filepath)
    kept = [
        b for b in bookmarks
        if b.chapter != place.chapter or abs(b.percent - place.percent) > SAME_PLACE
    ]
    added = len(kept) == len(bookmarks)
    if added:
        kept.append(place)
    Config().set(
        "viewer",
        bookmarks_key(filepath),
        [{"chapter": b.chapter, "percent": round(b.percent, 4), "title": b.title} for b in sorted(kept)],
    )
    return added


class EpubBookmarkButton(QToolButton):
    """Toolbar button whose menu toggles a bookmark here and lists the others."""

    def __init__(
        self,
        parent: QWidget,
        *,
        filepath: Callable[[], str],
        place: Callable[[], Optional[EpubBookmark]],
        page_of: Callable[[EpubBookmark], int],
        open_bookmark: Callable[[EpubBookmark], None],
    ) -> None:
        super().__init__(parent)
        self._filepath = filepath
        self._place = place
        self._page_of = page_of
        self._open = open_bookmark
        icon = lucide_icon("bookmark", 16)
        if icon is not None:
            self.setIcon(icon)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        menu.aboutToShow.connect(self.rebuild_menu)
        self.setMenu(menu)
        #: Also reachable from the keyboard while the book has the focus.
        self.toggle_action = QAction(self)
        self.toggle_action.setShortcut(QKeySequence("Alt+B"))
        self.toggle_action.triggered.connect(self.toggle)
        self.retranslate_ui()

    def toggle(self) -> None:
        """Set a bookmark at the current place, or remove the one that is there."""
        place = self._place()
        if place is not None:
            toggle_bookmark(self._filepath(), place)

    def rebuild_menu(self) -> None:
        menu = self.menu()
        menu.clear()
        place = self._place()
        self.toggle_action.setEnabled(place is not None)
        menu.addAction(self.toggle_action)
        menu.addSeparator()
        bookmarks = load_bookmarks(self._filepath()) if place is not None else []
        for bookmark in bookmarks:
            title = bookmark.title.replace("&", "&&")
            action = menu.addAction(f"{title}\t{self._page_of(bookmark)}")
            action.triggered.connect(lambda _checked=False, b=bookmark: self._open(b))
        if not bookmarks:
            menu.addAction(tr("No Bookmarks Found")).setEnabled(False)

    def retranslate_ui(self) -> None:
        self.setToolTip(tr("Bookmarks"))
        self.setAccessibleName(tr("Bookmarks"))
        self.toggle_action.setText(tr("Toggle Bookmark"))
