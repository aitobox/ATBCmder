"""The way from an archive file into the archives inside it."""
from __future__ import annotations

import html
import os
import shutil
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import font_px, insets, space
from .viewer_palette import ViewerPalette

#: How many archives may be opened inside each other.
MAX_NESTING = 5
#: Most bytes unpacked to disk for all open levels together.
MAX_NESTED_BYTES = 512 * 1024 * 1024


@dataclass
class ArchiveLevel:
    """One opened archive; for a nested one, *member* is its name in the level above."""

    path: str
    member: str = ""
    temp_dir: str = ""
    size: int = 0
    password: Optional[str] = None

    @property
    def title(self) -> str:
        return os.path.basename((self.member or self.path).rstrip("/"))


class ArchiveTrail(QWidget):
    """Row with the names of all open levels; hidden at the outermost one."""

    #: The index of the level the user wants to return to.
    level_chosen = Signal(int)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.levels: list[ArchiveLevel] = []
        self._link_color = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("lg", "xs"))
        layout.setSpacing(space("sm"))
        self.btn_back = QPushButton(tr("Back"), self)
        self.btn_back.clicked.connect(lambda: self.level_chosen.emit(len(self.levels) - 2))
        layout.addWidget(self.btn_back)
        self.label = QLabel("", self)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.linkActivated.connect(lambda index: self.level_chosen.emit(int(index)))
        layout.addWidget(self.label, 1)
        self.hide()

    @property
    def is_nested(self) -> bool:
        return len(self.levels) > 1

    @property
    def remaining_bytes(self) -> int:
        return MAX_NESTED_BYTES - sum(level.size for level in self.levels[1:])

    def start(self, path: str) -> None:
        """Begin at the archive file *path*; an empty path forgets everything."""
        self.cut(0)
        if path:
            self.levels.append(ArchiveLevel(path))
        self._refresh()

    def enter(self, level: ArchiveLevel) -> None:
        self.levels.append(level)
        self._refresh()

    def cut(self, count: int) -> Optional[ArchiveLevel]:
        """Keep the first *count* levels; returns the first one that was left."""
        left = self.levels[count:]
        del self.levels[count:]
        for level in left:
            if level.temp_dir:
                shutil.rmtree(level.temp_dir, ignore_errors=True)
        self._refresh()
        return left[0] if left else None

    def _refresh(self) -> None:
        names = [html.escape(level.title) for level in self.levels]
        links = [f'<a href="{index}" style="color: {self._link_color};">{name}</a>'
                 for index, name in enumerate(names[:-1])]
        self.label.setText(" › ".join([*links, *(f"<b>{name}</b>" for name in names[-1:])]))
        self.setVisible(self.is_nested)

    def apply_palette(self, palette: ViewerPalette) -> None:
        self._link_color = palette.link_fg
        self.label.setStyleSheet(
            f"color: {palette.body_fg}; font-size: {font_px('footnote')}px; background: transparent;")
        self._refresh()

    def retranslate_ui(self) -> None:
        self.btn_back.setText(tr("Back"))
