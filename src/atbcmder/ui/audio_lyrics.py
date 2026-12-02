"""Synced .lrc and embedded ID3/Vorbis/MP4 lyrics parser & panel widget for AudioPlayerDialog."""
from __future__ import annotations

import bisect
from dataclasses import dataclass
import logging
import os
import re
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QAbstractItemView, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, space

logger = logging.getLogger(__name__)

try:
    import mutagen
    MUTAGEN_AVAILABLE = True
except ImportError:
    MUTAGEN_AVAILABLE = False


_LRC_TIME_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_LRC_OFFSET_RE = re.compile(r"^\[offset\s*:\s*([+-]?\d+)\s*\]$", re.IGNORECASE)
_LRC_META_RE = re.compile(r"^\[[a-zA-Z]{2,12}\s*:[^\]]*\]$")


@dataclass(frozen=True, slots=True)
class LyricLine:
    """Single lyric line, optionally synced to a millisecond timestamp."""

    timestamp_ms: Optional[int]
    text: str


@dataclass
class LyricsDocument:
    """Collection of lyric lines with sync metadata."""

    lines: list[LyricLine]
    synced: bool = False
    source: str = ""

    def __post_init__(self) -> None:
        self._timestamps: list[int] = [
            line.timestamp_ms for line in self.lines if line.timestamp_ms is not None
        ]

    @property
    def timestamps(self) -> list[int]:
        return self._timestamps


def parse_lrc(content: str, *, source: str = "lrc") -> LyricsDocument:
    """Parse LRC content (supporting ``[mm:ss.xx]``, ``[mm:ss.xxx]``, multi-tag lines, and ``[offset:]``).

    If no timestamps are present, returns an unsynced :class:`LyricsDocument`
    preserving all non-empty lines.
    """
    offset_ms = 0
    for raw in content.splitlines():
        m = _LRC_OFFSET_RE.match(raw.strip())
        if m:
            try:
                offset_ms = int(m.group(1))
            except ValueError:
                pass
            break

    timed_lines: list[LyricLine] = []
    plain_lines: list[LyricLine] = []

    for raw in content.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        matches = list(_LRC_TIME_RE.finditer(stripped))
        if matches:
            text = _LRC_TIME_RE.sub("", stripped).strip()
            if not text:
                continue
            for m in matches:
                mins = int(m.group(1))
                secs = int(m.group(2))
                frac = m.group(3) or ""
                if len(frac) == 2:
                    ms = int(frac) * 10
                elif len(frac) == 1:
                    ms = int(frac) * 100
                elif len(frac) >= 3:
                    ms = int(frac[:3])
                else:
                    ms = 0
                ts = max(0, mins * 60000 + secs * 1000 + ms + offset_ms)
                timed_lines.append(LyricLine(timestamp_ms=ts, text=text))
        else:
            if _LRC_META_RE.match(stripped):
                continue
            plain_lines.append(LyricLine(timestamp_ms=None, text=stripped))

    if timed_lines:
        timed_lines.sort(key=lambda item: item.timestamp_ms or 0)
        return LyricsDocument(lines=timed_lines, synced=True, source=source)

    return LyricsDocument(lines=plain_lines, synced=False, source=source)


def find_lrc_file(audio_path: str) -> Optional[str]:
    """Find a sibling ``.lrc`` file matching *audio_path*'s filename stem."""
    if not audio_path:
        return None
    parent = os.path.dirname(os.path.abspath(audio_path))
    stem = os.path.splitext(os.path.basename(audio_path))[0].lower()
    if not stem or not os.path.isdir(parent):
        return None
    try:
        for entry in os.scandir(parent):
            if not entry.is_file():
                continue
            e_stem, e_ext = os.path.splitext(entry.name)
            if e_ext.lower() == ".lrc" and e_stem.lower() == stem:
                return os.path.abspath(entry.path)
    except OSError:  # unreadable directory; treat as no sibling .lrc
        return None
    return None


def extract_embedded_lyrics(audio_path: str) -> Optional[str]:
    """Extract embedded lyrics from ID3 ``USLT``, Vorbis ``LYRICS``, or MP4 ``©lyr`` tags."""
    if not MUTAGEN_AVAILABLE or not audio_path or not os.path.isfile(audio_path):
        return None
    try:
        f = mutagen.File(audio_path)
        if f is None or not getattr(f, "tags", None):
            return None
        tags = f.tags

        # ID3 USLT frames (e.g. "USLT::eng", "USLT::XXX", "USLT:")
        for key, val in tags.items():
            key_str = str(key)
            if key_str.startswith("USLT"):
                text = getattr(val, "text", None)
                if text:
                    cleaned = str(text).strip()
                    if cleaned:
                        return cleaned

        # Vorbis / FLAC / Opus / APE / MP4 tags
        for tag_key in ("LYRICS", "lyrics", "UNSYNCEDLYRICS", "unsyncedlyrics", "©lyr"):
            val = tags.get(tag_key)
            if val:
                raw = val[0] if isinstance(val, (list, tuple)) else val
                cleaned = str(raw).strip()
                if cleaned:
                    return cleaned
    except Exception as exc:  # malformed or unsupported audio tags; skip embedded lyrics
        logger.debug("Failed extracting embedded lyrics for %s: %s", audio_path, exc)
    return None


def load_lyrics_for_track(audio_path: str) -> Optional[LyricsDocument]:
    """Load lyrics for *audio_path*: sibling ``.lrc`` preferred, then embedded tags."""
    if not audio_path:
        return None

    lrc_path = find_lrc_file(audio_path)
    if lrc_path:
        for enc in ("utf-8-sig", "utf-8", "gb18030", "latin1"):
            try:
                with open(lrc_path, "r", encoding=enc) as fh:
                    content = fh.read()
                doc = parse_lrc(content, source=os.path.basename(lrc_path))
                if doc.lines:
                    return doc
                break
            except (UnicodeDecodeError, OSError):  # try next fallback encoding for .lrc file
                continue

    embedded = extract_embedded_lyrics(audio_path)
    if embedded:
        doc = parse_lrc(embedded, source="embedded")
        if doc.lines:
            return doc

    return None


def active_line_index(doc: Optional[LyricsDocument], pos_ms: int) -> int:
    """Return the index of the active synced lyric line for *pos_ms*, or ``-1``."""
    if doc is None or not doc.synced or not doc.lines:
        return -1
    idx = bisect.bisect_right(doc.timestamps, pos_ms) - 1
    return idx if idx >= 0 else -1


class LyricsPanelWidget(QWidget):
    """Synced/unsynced lyrics display panel with active-line highlighting and click-to-seek."""

    seek_requested = Signal(int)  # ms

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._doc: Optional[LyricsDocument] = None
        self._active_index: int = -1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(space("xs"))

        self.header_label = QLabel(tr("Lyrics"), self)
        hdr_font = QFont()
        hdr_font.setBold(True)
        self.header_label.setFont(hdr_font)
        layout.addWidget(self.header_label)

        self.empty_label = QLabel(tr("No lyrics found for this track"), self)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label, 1)

        self.list_widget = QListWidget(self)
        self.list_widget.setWordWrap(True)
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        self.list_widget.hide()
        layout.addWidget(self.list_widget, 1)

        self.apply_theme()

    @property
    def document(self) -> Optional[LyricsDocument]:
        return self._doc

    @property
    def active_index(self) -> int:
        return self._active_index

    def set_lyrics(self, doc: Optional[LyricsDocument]) -> None:
        self._doc = doc
        self._active_index = -1
        self.list_widget.clear()

        if doc is None or not doc.lines:
            self.list_widget.hide()
            self.empty_label.show()
            return

        for line in doc.lines:
            item = QListWidgetItem(line.text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if line.timestamp_ms is not None:
                item.setData(Qt.ItemDataRole.UserRole, line.timestamp_ms)
            self.list_widget.addItem(item)

        self.empty_label.hide()
        self.list_widget.show()
        self._apply_line_styles()

    def update_position(self, pos_ms: int) -> None:
        if self._doc is None or not self._doc.synced:
            return
        idx = active_line_index(self._doc, pos_ms)
        if idx == self._active_index:
            return
        prev_idx = self._active_index
        self._active_index = idx
        self._style_row(prev_idx, active=False)
        self._style_row(idx, active=True)
        if 0 <= idx < self.list_widget.count():
            item = self.list_widget.item(idx)
            if item is not None:
                self.list_widget.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        ts = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(ts, int) and ts >= 0:
            self.seek_requested.emit(ts)

    def _style_row(self, row: int, *, active: bool) -> None:
        if not (0 <= row < self.list_widget.count()):
            return
        item = self.list_widget.item(row)
        if item is None:
            return
        tokens = ThemeManager.instance().tokens()
        font = QFont()
        font.setPointSize(13 if active else 11)
        font.setBold(active)
        item.setFont(font)
        item.setForeground(QColor(tokens.selection if active else tokens.secondary))

    def _apply_line_styles(self) -> None:
        for row in range(self.list_widget.count()):
            self._style_row(row, active=(row == self._active_index))

    def apply_theme(self) -> None:
        tokens = ThemeManager.instance().tokens()
        self.empty_label.setStyleSheet(f"color: {tokens.secondary}; font-size: {font_px('body')}px;")
        self.list_widget.setStyleSheet(
            f"QListWidget {{ background: transparent; border: 1px solid {tokens.separator}; border-radius: 8px; padding: 6px; }}"
            "QListWidget::item { padding: 4px 8px; border-radius: 4px; }"
        )
        self._apply_line_styles()

    def retranslate_ui(self) -> None:
        self.header_label.setText(tr("Lyrics"))
        self.empty_label.setText(tr("No lyrics found for this track"))
