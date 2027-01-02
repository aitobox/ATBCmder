"""TorrentPanel — metadata, trackers and files of a ``.torrent`` file."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr

from .bencode import BencodeError, TorrentInfo, read_torrent
from .fact_card import Badge, CardArea, Fact
from .panel_job import JobContext
from .path_tree import Folder, PathTree, build_folders
from .structured_panel import StructuredPanel, ViewerFileError, format_size, local_date
from .viewer_palette import ViewerPalette

MAX_FILE_BYTES = 64 * 1024 * 1024


class TorrentPanel(StructuredPanel):
    """Cards above, the folder tree of the content below. Nothing is downloaded."""

    SUPPORTED_EXTENSIONS = frozenset({".torrent"})

    def build_ui(self, content: QWidget) -> None:
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.splitter = QSplitter(Qt.Orientation.Vertical, content)
        self.cards = CardArea(2, self.splitter)
        self.tree = PathTree(self.splitter)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        layout.addWidget(self.splitter)

    def read_file(self, ctx: JobContext, filepath: str) -> tuple[TorrentInfo, Folder]:
        if os.path.getsize(filepath) > MAX_FILE_BYTES:
            raise ViewerFileError(tr("File too large"))
        with open(filepath, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES)
        ctx.check()
        try:
            info = read_torrent(data)
        except BencodeError as exc:
            raise ViewerFileError(tr("This is not a valid torrent file.") + f" ({exc})") from exc
        ctx.check()
        return info, build_folders(info.files)

    def show_result(self, result: tuple[TorrentInfo, Folder]) -> None:
        info, folders = result
        pieces = f"{info.piece_count:,} × {format_size(info.piece_length)}" if info.piece_length else ""
        self.cards.set_card(0, info.name or os.path.basename(self.filepath), [
            Fact("InfoHash (SHA-1)", info.info_hash, mono=True, copyable=True),
            Fact("InfoHash (SHA-256)", info.info_hash_v2, mono=True, copyable=True),
            Fact(tr("Size"), f"{format_size(info.total_size)} ({info.total_size:,} B)"),
            Fact(tr("Files"), f"{len(info.files):,}"),
            Fact(tr("Pieces"), pieces),
            Fact(tr("Created"), local_date(info.created)),
            Fact(tr("Created by"), info.created_by),
            Fact(tr("Publisher"), info.publisher),
            Fact(tr("Source"), info.source),
            Fact(tr("Comment"), info.comment),
        ], [Badge(tr("Private"), "warn")] if info.private else [])
        trackers = [Fact(str(tier), "\n".join(urls)) for tier, urls in enumerate(info.trackers, 1)]
        trackers += [Fact(tr("Web seeds"), "\n".join(info.web_seeds))]
        self.cards.set_card(1, tr("Trackers"), trackers)
        self.tree.set_root(folders)

    def clear_content(self) -> None:
        self.cards.clear_cards()
        self.tree.set_root(Folder())

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.cards.apply_palette(pal)
        self.tree.apply_palette(pal)

    def focus_content(self) -> None:
        self.tree.setFocus()

    def retranslate_ui(self) -> None:
        self.tree.retranslate_ui()
        super().retranslate_ui()
