"""Reads font files on a worker thread and turns web fonts into fonts that Qt can show."""
from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6.QtCore import QByteArray
from PySide6.QtGui import QFontDatabase

from atbcmder.core.i18n import safe_tr, tr
from . import font_helpers
from .font_woff import WoffError
from .panel_job import JobContext

FONT_EXTENSIONS = (".ttf", ".otf", ".ttc", ".woff", ".woff2")


@dataclass(frozen=True)
class FontData:
    """A readable font.  *sfnt* is empty when only the system can unpack the file."""

    sfnt: bytes
    #: Load these bytes instead of the file; None for the file itself.
    register: bytes | None = None


class FontLoadError(Exception):
    """A font that cannot be shown; *kind* selects the message."""

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(detail or kind)
        self.kind = kind
        self.detail = detail


def read_font(context: JobContext, filepath: str, max_bytes: int) -> FontData:
    """Read and unpack *filepath*; for worker threads."""
    extension = os.path.splitext(filepath)[1].lower()
    try:
        size = os.path.getsize(filepath)
        if size > max_bytes:
            raise FontLoadError("too_large", font_helpers.format_size(size))
        with open(filepath, "rb") as stream:
            raw = stream.read(max_bytes + 1)
    except OSError as exc:
        raise FontLoadError("load_failed", str(exc)) from exc
    if len(raw) > max_bytes:
        raise FontLoadError("too_large", font_helpers.format_size(len(raw)))
    context.check()
    if extension not in (".woff", ".woff2"):
        return FontData(raw)
    try:
        sfnt = font_helpers.normalize_font_bytes(raw, extension)
    except font_helpers.Woff2UnavailableError:
        return FontData(b"", raw)
    except (WoffError, font_helpers.Woff2Error) as exc:
        raise FontLoadError("load_failed", str(exc)) from exc
    return FontData(sfnt, sfnt)


def register_font(data: FontData, filepath: str) -> tuple[int, list[str]]:
    """Make the font available to Qt; its id and family names.  GUI thread only.

    Raises:
        FontLoadError: If the system cannot use the font.
    """
    if data.register is not None:
        font_id = QFontDatabase.addApplicationFontFromData(QByteArray(data.register))
    else:
        font_id = QFontDatabase.addApplicationFont(filepath)
    if font_id < 0:
        raise FontLoadError("load_failed" if data.sfnt else "woff2_unavailable")
    families = list(dict.fromkeys(QFontDatabase.applicationFontFamilies(font_id)))
    if not families:
        QFontDatabase.removeApplicationFont(font_id)
        raise FontLoadError("no_families")
    return font_id, families


def load_error_message(kind: str, detail: str) -> str:
    """What to tell the user about a :class:`FontLoadError`."""
    if kind == "empty":
        return tr("Font file is empty or missing.")
    if kind == "special":
        return safe_tr("Skipped special file '%s': not a regular file", detail)
    if kind == "too_large":
        return safe_tr("Font file is too large to load (%s).", detail)
    if kind == "woff2_unavailable":
        return tr("WOFF2 preview requires optional 'fonttools' and 'brotli' packages (pip install fonttools brotli).")
    if kind == "no_families":
        return tr("Font does not contain any valid family names.")
    return tr("Failed to load font from file.")
