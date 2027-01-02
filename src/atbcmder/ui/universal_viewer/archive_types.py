"""Kinds of files inside an archive, and how much of it each kind takes up (Qt-free)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from atbcmder.core.file_type_registry import EXTENSION_TO_PANEL, TEXT_EXTENSIONS, PanelId
from .archive_listing import SUPPORTED_EXTENSIONS as ARCHIVE_EXTENSIONS
from .archive_listing import Entry

IMAGES, MEDIA, DOCUMENTS, CODE, ARCHIVES, PROGRAMS, OTHERS = KINDS = (
    "images", "media", "documents", "code", "archives", "programs", "others")

_PROGRAM_EXTENSIONS = (
    "exe", "dll", "so", "dylib", "class", "pyc", "pyo", "o", "a", "lib", "dex", "wasm", "node", "msi", "bin", "pyd")
_DOCUMENT_TEXTS = ("txt", "md", "markdown", "rst", "rtf", "tex", "log")
_PANEL_KINDS = {
    PanelId.IMAGE: IMAGES, PanelId.MEDIA: MEDIA, PanelId.ARCHIVE: ARCHIVES, PanelId.PDF: DOCUMENTS,
    PanelId.DOCUMENT: DOCUMENTS, PanelId.SPREADSHEET: DOCUMENTS, PanelId.PRESENTATION: DOCUMENTS,
    PanelId.EPUB: DOCUMENTS, PanelId.MARKDOWN: DOCUMENTS, PanelId.DATA: CODE, PanelId.NOTEBOOK: CODE,
    PanelId.CALENDAR: DOCUMENTS, PanelId.CONTACT: DOCUMENTS, PanelId.SUBTITLE: DOCUMENTS,
}


def _kinds_by_extension() -> dict[str, str]:
    kinds = {extension[1:]: CODE for extension in TEXT_EXTENSIONS}
    for extension, panel in EXTENSION_TO_PANEL.items():
        if panel in _PANEL_KINDS:
            kinds[extension[1:]] = _PANEL_KINDS[panel]
    kinds.update({extension[1:]: ARCHIVES for extension in ARCHIVE_EXTENSIONS})
    kinds.update(dict.fromkeys(_PROGRAM_EXTENSIONS, PROGRAMS))
    kinds.update(dict.fromkeys(_DOCUMENT_TEXTS, DOCUMENTS))
    return kinds


_KIND_OF = _kinds_by_extension()


def kind_of(name: str) -> str:
    """The kind of the member *name*, judged by its extension."""
    return _KIND_OF.get(name.rpartition(".")[2].lower(), OTHERS)


@dataclass
class KindShare:
    """Files of one kind: how many, and their uncompressed size."""

    kind: str
    files: int = 0
    size: int = 0


def shares_by_kind(entries: Iterable[Entry]) -> list[KindShare]:
    """Every kind that occurs, the one with the most bytes first."""
    shares = {kind: KindShare(kind) for kind in KINDS}
    for name, size, _packed, _modified, _mode, is_dir in entries:
        if not is_dir:
            share = shares[kind_of(name)]
            share.files += 1
            share.size += size
    found = [share for share in shares.values() if share.files]
    return sorted(found, key=lambda share: (-share.size, -share.files))
