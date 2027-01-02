"""
TextPanel — Enhanced plain-text and hex viewer panel for the Universal Viewer.

Assembles CodeViewerWidget, ViewerSearchBar, ViewerStatusBar, PygmentsHighlighter,
and FileTailWatcher to provide a modern, fast, and feature-rich text viewing experience.
Supports chunked streaming of massive files (> 1MB) with a pagination navigation bar.
Hex mode shows a HexView, which reads only the rows on screen.
"""
from __future__ import annotations

import io
import os
import re
import stat
import sys
import warnings
from pathlib import Path
from typing import Any, BinaryIO, Optional

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeyEvent, QKeySequence, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QPushButton, QSlider,
    QTextEdit, QVBoxLayout, QWidget
)

from ...core.i18n import safe_tr, tr
from ...core.theme_manager import ThemeManager
from ...utils.encoding_utils import (
    detect_text_encoding,
    format_display_encoding,
    resolve_codec_name,
    trim_incomplete_multibyte_tail,
)
from ...utils.qt_utils import retire_cancelled_thread
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .byte_search import Match, byte_pattern, find_bytes, quick_needle
from .code_viewer import CodeViewerWidget
from .hex_inspector import HexDataInspector, build_hex_dump, parse_offset_input
from .hex_view import HexView
from .highlighter_pygments import PygmentsHighlighter
from .log_filter_bar import LogFilterBar, level_colors
from .log_levels import line_level, looks_like_log
from .panel_job import JobContext, PanelJobSlot
from .search_bar import ViewerSearchBar
from .status_bar import ViewerStatusBar
from .tail_watcher import FileTailWatcher
from .text_sections import find_section
from .viewer_palette import viewer_palette
from atbcmder.core.theme_metrics import font_px, insets, space


class _SpecialFileError(OSError):
    """Raised when a path resolves to a non-regular file (FIFO, socket, device, dir)."""


def _is_regular_file_stat(filepath: str) -> os.stat_result | None:
    """Return ``os.stat(filepath)`` iff *filepath* resolves to a regular file, else ``None``."""
    st = os.stat(filepath)
    if stat.S_ISREG(st.st_mode):
        return st
    return None


def _open_regular_binary(filepath: str) -> BinaryIO:
    """Open *filepath* for binary reading while guarding against blocking on special files."""
    if open is not io.open:
        return open(filepath, "rb")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(filepath, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise _SpecialFileError(filepath)
        if hasattr(os, "set_blocking"):
            os.set_blocking(fd, True)
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _detect_bom_encoding(raw: bytes) -> tuple[str, str] | None:
    """Detect wide UTF BOMs, checking 4-byte UTF-32 BOMs before 2-byte UTF-16 BOMs."""
    if raw.startswith(b"\xff\xfe\x00\x00"):
        return "UTF-32 LE", "utf-32-le"
    if raw.startswith(b"\x00\x00\xfe\xff"):
        return "UTF-32 BE", "utf-32-be"
    if raw.startswith(b"\xff\xfe"):
        return "UTF-16 LE", "utf-16-le"
    if raw.startswith(b"\xfe\xff"):
        return "UTF-16 BE", "utf-16-be"
    return None


def _is_wide_utf_encoding(encoding: str | None) -> bool:
    """Return True if *encoding* refers to UTF-16 or UTF-32."""
    if not encoding:
        return False
    norm = encoding.lower().replace("-", "").replace("_", "").replace(" ", "")
    return norm.startswith(("utf16", "utf32"))


def _wide_codec_unit_info(codec_name: str, raw: bytes = b"") -> tuple[int, bytes]:
    """Return ``(code_unit_bytes, newline_bytes)`` for *codec_name*."""
    norm = (codec_name or "").lower().replace("-", "").replace("_", "").replace(" ", "")
    if norm == "utf32le":
        return 4, b"\n\x00\x00\x00"
    if norm == "utf32be":
        return 4, b"\x00\x00\x00\n"
    if norm == "utf32":
        if raw.startswith(b"\x00\x00\xfe\xff") or (
            not raw.startswith(b"\xff\xfe\x00\x00") and sys.byteorder == "big"
        ):
            return 4, b"\x00\x00\x00\n"
        return 4, b"\n\x00\x00\x00"
    if norm == "utf16le":
        return 2, b"\n\x00"
    if norm == "utf16be":
        return 2, b"\x00\n"
    if norm == "utf16":
        if raw.startswith(b"\xfe\xff") or (
            not raw.startswith(b"\xff\xfe") and sys.byteorder == "big"
        ):
            return 2, b"\x00\n"
        return 2, b"\n\x00"
    return 1, b"\n"


def _find_aligned_newline(
    raw: bytes,
    nl_bytes: bytes,
    unit_size: int,
    *,
    reverse: bool = False,
) -> int:
    """Find a newline sequence aligned to a *unit_size*-byte code-unit boundary."""
    if unit_size <= 1:
        return raw.rfind(nl_bytes) if reverse else raw.find(nl_bytes)

    nl_len = len(nl_bytes)
    if reverse:
        end = len(raw) - (len(raw) % unit_size)
        while end >= nl_len:
            idx = raw.rfind(nl_bytes, 0, end)
            if idx == -1:
                return -1
            if idx % unit_size == 0:
                return idx
            end = idx + nl_len - 1
        return -1

    pos = 0
    while True:
        idx = raw.find(nl_bytes, pos)
        if idx == -1:
            return -1
        if idx % unit_size == 0:
            return idx
        pos = idx + 1


def _trim_wide_incomplete_tail(raw: bytes, codec_name: str, unit_size: int) -> tuple[bytes, int]:
    """Trim trailing partial code units (or split UTF-16 surrogate pairs) at chunk end."""
    if unit_size <= 1:
        return trim_incomplete_multibyte_tail(raw, codec_name)

    trimmed = len(raw) % unit_size
    if trimmed:
        raw = raw[:-trimmed]
    if unit_size == 2 and len(raw) >= 2:
        endian = "big" if "be" in codec_name.lower() or (
            "le" not in codec_name.lower() and sys.byteorder == "big"
        ) else "little"
        last_unit = int.from_bytes(raw[-2:], endian)
        if 0xD800 <= last_unit <= 0xDBFF:
            raw = raw[:-2]
            trimmed += 2
    return raw, trimmed


def _utf16_len(text: str) -> int:
    """Return UTF-16 code-unit length of *text* without allocating whole-document index maps."""
    if text.isascii():
        return len(text)
    return len(text.encode("utf-16-le", errors="surrogatepass")) >> 1


class FileLoaderWorker(QThread):
    """Background worker thread for asynchronous file loading and decoding."""

    chunk_ready = Signal(str)
    chunk_loaded = Signal(str, int, bool)  # (content, actual_bytes_read, is_eof)
    error = Signal(str)
    encoding_detected = Signal(str)
    hex_mode_detected = Signal(bool)

    def __init__(
        self,
        filepath: str,
        offset: int,
        size: int,
        encoding: str | None = None,
        hex_mode: bool = False,
        align_lines: bool = True,
        is_jump: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.filepath: str = filepath
        self.offset: int = offset
        self.size: int = size
        self.encoding: str | None = encoding
        self.hex_mode: bool = hex_mode
        self.align_lines: bool = align_lines
        self.is_jump: bool = is_jump
        self._cancelled: bool = False

    def cancel(self) -> None:
        """Flag the worker thread for cancellation."""
        self._cancelled = True

    def run(self) -> None:
        """Read bytes, perform auto-detection, decode content, and emit signals."""
        if self._cancelled or self.isInterruptionRequested():
            return
        try:
            if _is_regular_file_stat(self.filepath) is None:
                if not self._cancelled:
                    self.error.emit(
                        safe_tr("Skipped special file '%s': not a regular file", self.filepath)
                    )
                return

            with _open_regular_binary(self.filepath) as fh:
                fh.seek(0, os.SEEK_END)
                total_file_size = fh.tell()

                fh.seek(self.offset)
                raw = fh.read(self.size)

            if self._cancelled or self.isInterruptionRequested():
                return

            actual_bytes = len(raw)
            is_eof = (self.offset + actual_bytes >= total_file_size)

            # Check UTF-32 BOMs before UTF-16 BOMs so b"\xff\xfe\x00\x00" is not misread as UTF-16 LE.
            bom_match = _detect_bom_encoding(raw)
            is_wide_utf = (bom_match is not None) or _is_wide_utf_encoding(self.encoding)

            if b"\x00" in raw and not self.hex_mode and not is_wide_utf:
                self.hex_mode_detected.emit(True)  # the panel reads the bytes itself
                return

            if self.hex_mode:
                if not is_eof and actual_bytes > 16:
                    aligned_len = (actual_bytes // 16) * 16
                    raw = raw[:aligned_len]
                    actual_bytes = aligned_len
                content = build_hex_dump(
                    raw,
                    start_offset=self.offset,
                    total_file_size=total_file_size,
                )
            else:
                # 1. Detect encoding first so line-boundary snapping matches code-unit width.
                if self.encoding is None or self.encoding.lower() == "auto-detect":
                    if bom_match is not None:
                        self.encoding, codec_name = bom_match
                    else:
                        codec_name, display_name = detect_text_encoding(raw[:65536])
                        self.encoding = format_display_encoding(display_name, preserve_bom=False)
                    self.encoding_detected.emit(self.encoding)
                else:
                    if self.encoding.lower() in ("ascii", "us-ascii"):
                        self.encoding = "UTF-8"
                    codec_name = resolve_codec_name(self.encoding)

                unit_size, nl_bytes = _wide_codec_unit_info(codec_name, raw)

                # 2. Arbitrary offset jump: skip leading partial line on code-unit boundary
                if self.is_jump and self.offset > 0 and self.align_lines and actual_bytes > 4096:
                    first_newline = _find_aligned_newline(raw, nl_bytes, unit_size, reverse=False)
                    if 0 <= first_newline < 4096:
                        skip_leading = first_newline + len(nl_bytes)
                        raw = raw[skip_leading:]

                # 3. Line snapping / code-unit alignment at chunk boundary
                if not is_eof and self.align_lines:
                    snapped = False
                    if len(raw) > 4096:
                        last_newline = _find_aligned_newline(raw, nl_bytes, unit_size, reverse=True)
                        if last_newline != -1 and (len(raw) - last_newline) < 65536:
                            aligned_len = last_newline + len(nl_bytes)
                            diff = len(raw) - aligned_len
                            raw = raw[:aligned_len]
                            actual_bytes -= diff
                            snapped = True
                    if not snapped:
                        raw, trimmed = _trim_wide_incomplete_tail(raw, codec_name, unit_size)
                        actual_bytes -= trimmed

                if self._cancelled or self.isInterruptionRequested():
                    return

                content = raw.decode(codec_name, errors="replace")

                # Break extremely long unbroken lines for UI responsiveness
                if len(content) > 10000 and content.find("\n") == -1:
                    content = "\n".join(content[i : i + 500] for i in range(0, len(content), 500))

            if self._cancelled or self.isInterruptionRequested():
                return

            self.chunk_loaded.emit(content, actual_bytes, is_eof)
            self.chunk_ready.emit(content)
        except _SpecialFileError:
            if not self._cancelled:
                self.error.emit(
                    safe_tr("Skipped special file '%s': not a regular file", self.filepath)
                )
        except Exception as e:
            if not self._cancelled:
                self.error.emit(str(e))


def _compute_search_matches(
    doc_text: str,
    query: str,
    *,
    case_sensitive: bool,
    whole_word: bool,
    is_regex: bool,
    max_matches: int,
    should_cancel: Any = None,
) -> tuple[list[tuple[int, int]], str]:
    """Find UTF-16 ``(start, length)`` match spans for *query* in *doc_text*."""
    matches: list[tuple[int, int]] = []
    try:
        flags = 0 if case_sensitive else re.IGNORECASE
        if is_regex:
            pattern = r"\b(?:" + query + r")\b" if whole_word else query
        else:
            escaped = re.escape(query)
            pattern = r"\b" + escaped + r"\b" if whole_word else escaped

        regex = re.compile(pattern, flags)
        prev_cp = 0
        u16_pos = 0
        for idx, m in enumerate(regex.finditer(doc_text)):
            if should_cancel is not None and (idx & 0xFF) == 0 and should_cancel():
                return [], ""
            ms, me = m.start(), m.end()
            if ms > prev_cp:
                u16_pos += _utf16_len(doc_text[prev_cp:ms])
            u16_start = u16_pos
            u16_len = _utf16_len(doc_text[ms:me]) if me > ms else 0
            u16_pos += u16_len
            prev_cp = me
            matches.append((u16_start, u16_len))
            if len(matches) >= max_matches:
                break
        return matches, ""
    except re.error as exc:
        return [], str(exc)


class _SearchWorker(QThread):
    """Background search thread for large text documents."""

    search_finished = Signal(int, object, str)  # (generation, matches, regex_error)

    def __init__(
        self,
        generation: int,
        doc_text: str,
        query: str,
        *,
        case_sensitive: bool,
        whole_word: bool,
        is_regex: bool,
        max_matches: int,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._generation = generation
        self._doc_text = doc_text
        self._query = query
        self._case_sensitive = case_sensitive
        self._whole_word = whole_word
        self._is_regex = is_regex
        self._max_matches = max_matches
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _is_cancelled(self) -> bool:
        return self._cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        if self._is_cancelled():
            return
        matches, regex_error = _compute_search_matches(
            self._doc_text,
            self._query,
            case_sensitive=self._case_sensitive,
            whole_word=self._whole_word,
            is_regex=self._is_regex,
            max_matches=self._max_matches,
            should_cancel=self._is_cancelled,
        )
        if not self._is_cancelled():
            self.search_finished.emit(self._generation, matches, regex_error)


# Streaming chunk size and thresholds
CHUNK_SIZE: int = 1 * 1024 * 1024  # 1 MB chunk
MAX_TEXT_SIZE: int = CHUNK_SIZE  # Backward-compatible alias
AUTO_STREAM_THRESHOLD: int = 10 * 1024 * 1024  # 10 MB: auto-stream completely in background
MAX_STREAM_LIMIT: int = 50 * 1024 * 1024  # 50 MB: memory protection limit
SLIDER_MAX_STEPS: int = 10000  # Normalized steps to prevent QSlider int32 overflow for large files
MAX_SLIDER_INT: int = 2_147_483_647  # Maximum signed 32-bit integer for Qt controls
SEARCH_DEBOUNCE_MS: int = 120
SEARCH_SYNC_THRESHOLD: int = 8192

PLAIN_TEXT_EXTENSIONS: frozenset[str] = frozenset({
    ".log", ".txt", ".csv", ".tsv", ".out", ".err",
    ".trace", ".syslog", ".access", ".combined", ".ini",
    ".cfg", ".conf", ".properties",
})

# Extensions that stay unhighlighted by default (config files like .ini/.cfg/.conf/.properties
# now receive Pygments syntax highlighting).
_UNHIGHLIGHTED_EXTENSIONS: frozenset[str] = frozenset({
    ".log", ".txt", ".csv", ".tsv", ".out", ".err",
    ".trace", ".syslog", ".access", ".combined",
})

_LOG_COLOR_EXTENSIONS: frozenset[str] = frozenset({
    ".log", ".out", ".err", ".trace", ".syslog", ".access", ".combined",
})

#: Characters looked at to recognise a log.
LOG_SAMPLE_CHARS: int = 64 * 1024


class TextPanel(BaseViewerPanel):
    """Integrated text and hex viewer panel for Universal Viewer."""

    SUPPORTED_EXTENSIONS: frozenset[str] = PLAIN_TEXT_EXTENSIONS
    MAX_HIGHLIGHT_MATCHES: int = 1000
    MAX_SEARCH_MATCHES: int = 100_000

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.SEARCH_OPTIONS | ViewerCapabilities.ZOOM | ViewerCapabilities.EDIT_HANDOFF
    REUSABLE = True

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("TextPanel")

        self._filepath: str = ""
        self._file_size: int = 0
        self._slider_scale: float = 1.0
        self._current_offset: int = 0
        self._loaded_bytes: int = 0
        self._is_streaming: bool = False
        self._stream_eof: bool = False
        self._hex_mode: bool = False
        self._detected_encoding: Optional[str] = None
        self._active_worker: Optional[FileLoaderWorker] = None
        self.auto_stream_threshold: int = AUTO_STREAM_THRESHOLD
        self.max_stream_limit: int = MAX_STREAM_LIMIT
        self._load_generation: int = 0
        self._theme_connected: bool = False
        self._saved_line_numbers_visible: bool = True
        self._syntax_language_override: Optional[str] = None
        self._tail_paused: bool = False
        self._programmatic_scroll: bool = False
        self._is_log: bool = False
        #: Bookmarked lines of each loaded chunk, by its offset in the file.
        self._bookmarks: dict[int, set[int]] = {}
        self._hex_search = PanelJobSlot(self)

        # Managed single-shot timer for seamless stream scheduling
        self._stream_timer: QTimer = QTimer(self)
        self._stream_timer.setSingleShot(True)
        self._stream_timer.timeout.connect(self._load_next_stream_chunk)

        # Debounced / background search state
        self._search_matches: list[tuple[int, int]] = []
        self._current_match_index: int = -1
        self._search_generation: int = 0
        self._search_worker: Optional[_SearchWorker] = None
        self._pending_search_continue: bool = False
        self._search_debounce_ms: int = SEARCH_DEBOUNCE_MS
        self._search_sync_threshold: int = SEARCH_SYNC_THRESHOLD
        self._search_debounce_timer: QTimer = QTimer(self)
        self._search_debounce_timer.setSingleShot(True)
        self._search_debounce_timer.timeout.connect(self._run_debounced_search)

        self._setup_ui()
        self._connect_signals()

    @property
    def is_loading(self) -> bool:
        return self._is_streaming or (self._hex_mode and self.hex_view.is_loading)

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        palette = self.code_viewer.palette()
        base_bg = palette.color(self.code_viewer.backgroundRole())
        return base_bg.lightness() < 128

    def _connect_theme_signal(self) -> None:
        if self._theme_connected:
            return
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True

    def _disconnect_theme_signal(self) -> None:
        if not self._theme_connected:
            return
        self._theme_connected = False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
            except (RuntimeError, TypeError):
                pass

    def _on_theme_changed(self, _theme: str = "") -> None:
        dark = ThemeManager.instance().is_dark()
        self.highlighter.set_theme(dark)
        self.hex_inspector.apply_theme(dark)
        self._style_tail_pause_pill(dark)
        self.log_bar.apply_theme()
        self.hex_view.viewport().update()
        self._update_extra_selections()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            dark = self._is_dark_theme()
            self.highlighter.set_theme(dark)
            self.hex_inspector.apply_theme(dark)
            self._style_tail_pause_pill(dark)
            self._update_extra_selections()

    def closeEvent(self, event: Any) -> None:
        self.cleanup()
        super().closeEvent(event)

    @property
    def is_hex_mode(self) -> bool:
        """Return True if hex viewing mode is currently active."""
        return self._hex_mode

    @property
    def active_view(self) -> QWidget:
        """The widget that shows the file: the text or the hex view."""
        return self.hex_view if self._hex_mode else self.code_viewer

    def _setup_ui(self) -> None:
        """Initialize UI layout, code viewer, search bar, nav bar, and status bar."""
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        # 1. Main Code & Text Viewer Widget
        self.code_viewer = CodeViewerWidget(self)
        self.code_viewer.setReadOnly(True)
        # Programmatic stream/tail appends still record undo in a read-only widget.
        self.code_viewer.setUndoRedoEnabled(False)
        self.code_viewer.apply_viewer_settings()
        self.setFocusProxy(self.code_viewer)
        # Backward-compatible alias
        self.text_edit = self.code_viewer

        # 2. Pygments Syntax Highlighter
        self.highlighter = PygmentsHighlighter(self.code_viewer.document())
        self.highlighter.set_theme(ThemeManager.instance().is_dark())

        self.log_bar = LogFilterBar(self.code_viewer, self)
        self._main_layout.addWidget(self.log_bar)
        self._main_layout.addWidget(self.code_viewer, stretch=1)

        self.hex_view = HexView(self)
        self.hex_view.setFont(self.code_viewer.font())
        self.hex_view.hide()
        self._main_layout.addWidget(self.hex_view, stretch=1)

        # Overlay Loading Label
        self.overlay_label = QLabel(self.code_viewer)
        self.overlay_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.overlay_label.setStyleSheet(
            "background-color: rgba(0, 0, 0, 128); color: white; font-weight: bold;"
        )
        self.overlay_label.hide()

        # Floating Tail Auto-Pause Pill (shown when user scrolls up during tailing)
        self.tail_pause_pill = QPushButton(tr("Paused — Resume Tail"), self.code_viewer)
        self.tail_pause_pill.setObjectName("TailPausePill")
        self.tail_pause_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self._style_tail_pause_pill(self._is_dark_theme())
        self.tail_pause_pill.hide()

        # 3. Interactive Search Bar (Hidden by default)
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        self._main_layout.addWidget(self.search_bar)

        # 4. Hex Data Inspector Footer (Visible only in hex mode)
        self.hex_inspector = HexDataInspector(self)
        self.hex_inspector.apply_theme(self._is_dark_theme())
        self.hex_inspector.hide()
        self._main_layout.addWidget(self.hex_inspector)

        # 5. Pagination/Chunking Navigation Bar (Visible only when file > auto_stream_threshold)
        self.nav_widget = QWidget(self)
        self.nav_layout = QHBoxLayout(self.nav_widget)
        self.nav_layout.setContentsMargins(*insets("sm", "xs"))
        self.nav_layout.setSpacing(space("md"))

        self.prev_btn = QPushButton(tr("⏪ Prev 1MB"), self.nav_widget)
        self.slider = QSlider(Qt.Orientation.Horizontal, self.nav_widget)
        self.next_btn = QPushButton(tr("Next 1MB ⏩"), self.nav_widget)
        self.offset_label = QLabel(tr("Offset: 0"), self.nav_widget)

        self.nav_layout.addWidget(self.prev_btn)
        self.nav_layout.addWidget(self.slider)
        self.nav_layout.addWidget(self.next_btn)
        self.nav_layout.addWidget(self.offset_label)

        self.nav_widget.hide()
        self._main_layout.addWidget(self.nav_widget)

        # 6. Bottom Status Bar
        self.status_bar = ViewerStatusBar(self)
        self._main_layout.addWidget(self.status_bar)

        # 7. Tail Watcher
        self.tail_watcher = FileTailWatcher(self)

        # 8. Whitespace, bookmarks and sections: context menu and Alt+letter keys
        self._action_whitespace = QAction(self)
        self._action_whitespace.setCheckable(True)
        self._action_whitespace.toggled.connect(self.code_viewer.set_whitespace_visible)
        self._key_actions: dict[Qt.Key, QAction] = {}
        for key, slot in (
            (Qt.Key.Key_I, self._action_whitespace.toggle),
            (Qt.Key.Key_B, self.toggle_bookmark),
            (Qt.Key.Key_N, lambda: self.go_to_bookmark(1)),
            (Qt.Key.Key_P, lambda: self.go_to_bookmark(-1)),
            (Qt.Key.Key_J, lambda: self.go_to_section(1)),
            (Qt.Key.Key_K, lambda: self.go_to_section(-1)),
        ):
            action = QAction(self)
            action.triggered.connect(lambda _checked=False, run=slot: run())
            self._key_actions[key] = action
        self._retranslate_actions()

    def _style_tail_pause_pill(self, is_dark: bool) -> None:
        if is_dark:
            bg, fg, border, hover = "#3b2e13", "#ffd580", "#d29922", "#4f3d18"
        else:
            bg, fg, border, hover = "#fff8c5", "#7d4e00", "#d4a72c", "#ffef9e"
        self.tail_pause_pill.setStyleSheet(
            f"QPushButton#TailPausePill {{"
            f" background-color: {bg}; color: {fg}; border: 1px solid {border};"
            f" border-radius: 12px; padding: 4px 12px; font-weight: 600;"
            f" font-size: {font_px('caption')}px; }}"
            f"QPushButton#TailPausePill:hover {{ background-color: {hover}; }}"
        )

    def _position_tail_pause_pill(self) -> None:
        self.tail_pause_pill.adjustSize()
        vp = self.code_viewer.viewport()
        x = max(8, vp.width() - self.tail_pause_pill.width() - 18)
        y = max(8, vp.height() - self.tail_pause_pill.height() - 14)
        self.tail_pause_pill.move(x, y)
        self.tail_pause_pill.raise_()

    def _connect_signals(self) -> None:
        """Connect all signals between components."""
        # Cursor & Selection tracking
        self.code_viewer.cursorPositionChanged.connect(self._on_cursor_changed)

        # Scrollbar tracking for infinite scroll & tail auto-pause
        self.code_viewer.verticalScrollBar().valueChanged.connect(self._on_vertical_scroll)

        # Search Bar signals
        self.search_bar.search_text_changed.connect(self._on_search_query_changed)
        self.search_bar.options_changed.connect(self._on_search_options_changed)
        self.search_bar.find_next_requested.connect(self.find_next)
        self.search_bar.find_prev_requested.connect(self.find_prev)
        self.search_bar.closed.connect(self._on_search_closed)

        self.hex_view.offset_changed.connect(self._on_hex_offset_changed)
        self.hex_view.selection_changed.connect(lambda _count: self._show_hex_position())
        self.code_viewer.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.code_viewer.customContextMenuRequested.connect(self._show_context_menu)
        self.log_bar.finished.connect(self._on_lines_filtered)

        # Hex Data Inspector Go to Offset trigger
        self.hex_inspector.goto_offset_requested.connect(self.goto_offset_dialog)

        # Tail auto-pause pill resume trigger
        self.tail_pause_pill.clicked.connect(self.resume_tail)

        # Pagination / Chunk navigation
        self.prev_btn.clicked.connect(self._go_prev)
        self.next_btn.clicked.connect(self._go_next)
        self.slider.valueChanged.connect(self._on_slider_changed)
        self.slider.sliderReleased.connect(self._load_current_chunk)

        # Status Bar dynamic encoding & syntax language switch
        self.status_bar.encoding_changed.connect(self.change_encoding)
        self.status_bar.language_changed.connect(self.set_syntax_language)

        # Tail Watcher signals
        self.tail_watcher.tail_appended.connect(self._on_tail_appended)
        self.tail_watcher.file_truncated.connect(self._on_file_truncated)
        self.tail_watcher.file_rotated.connect(self._on_file_rotated)
        self.tail_watcher.file_deleted.connect(self._on_file_deleted)

        # Theme synchronization
        self._connect_theme_signal()

    # ------------------------------------------------------------------
    # BaseViewerPanel interface & Public API
    # ------------------------------------------------------------------

    def _retire_active_worker(self) -> None:
        """Cancel, detach, and safely retire any active background loader worker."""
        worker = self._active_worker
        if worker is None:
            return
        self._active_worker = None
        try:
            worker.blockSignals(True)
        except RuntimeError:
            return
        for sig_name in (
            "chunk_loaded",
            "chunk_ready",
            "error",
            "encoding_detected",
            "hex_mode_detected",
        ):
            sig = getattr(worker, sig_name, None)
            if sig is not None:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    try:
                        sig.disconnect()
                    except (RuntimeError, TypeError):
                        pass
        if hasattr(worker, "cancel"):
            worker.cancel()
        try:
            worker.requestInterruption()
        except RuntimeError:
            pass
        try:
            worker.setParent(None)
        except RuntimeError:
            pass
        if isinstance(worker, QThread):
            try:
                if worker.isRunning():
                    # Re-enable QThread::finished() so delete_thread_when_finished
                    # can call deleteLater() once the thread exits.
                    worker.blockSignals(False)
            except RuntimeError:
                pass
        retire_cancelled_thread(worker, 200)

    def _is_active_worker_sender(self) -> bool:
        """Return True for direct calls or signals from the current active worker."""
        sender = self.sender()
        return sender is None or sender is self._active_worker

    def _is_valid_worker_callback(
        self,
        gen: Optional[int] = None,
        worker: Optional[QThread] = None,
    ) -> bool:
        """Return True only when a worker callback belongs to the current generation and worker."""
        if gen is not None and gen != self._load_generation:
            return False
        if worker is not None:
            return worker is self._active_worker
        return self._is_active_worker_sender()

    def _align_offset_for_encoding(self, offset: int) -> int:
        """Snap *offset* to 16-byte hex row or wide UTF code-unit boundaries."""
        if offset <= 0:
            return 0
        if self._detected_encoding:
            unit_size, _ = _wide_codec_unit_info(resolve_codec_name(self._detected_encoding))
            if unit_size > 1:
                return offset - (offset % unit_size)
        return offset

    def _retire_search_worker(self) -> None:
        """Cancel, detach, and retire any active background search worker."""
        self._hex_search.cancel()
        self._search_debounce_timer.stop()
        worker = self._search_worker
        if worker is None:
            return
        self._search_worker = None
        try:
            worker.blockSignals(True)
        except RuntimeError:
            return
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                worker.search_finished.disconnect()
            except (RuntimeError, TypeError):
                pass
        worker.cancel()
        try:
            worker.requestInterruption()
        except RuntimeError:
            pass
        try:
            worker.setParent(None)
        except RuntimeError:
            pass
        try:
            if worker.isRunning():
                worker.blockSignals(False)
        except RuntimeError:
            pass
        retire_cancelled_thread(worker, 200)

    def _sync_hex_ui_state(self) -> None:
        """Synchronize line-number gutter, Hex Data Inspector, language selector, and nav bar."""
        hex_mode = self._hex_mode
        if hex_mode and self.code_viewer.line_numbers_visible:
            self._saved_line_numbers_visible = True
        self.code_viewer.toggle_line_numbers(self._saved_line_numbers_visible and not hex_mode)
        self.hex_inspector.setVisible(hex_mode)
        self.status_bar.set_language_visible(not hex_mode)
        had_focus = self.code_viewer.hasFocus() or self.hex_view.hasFocus()
        self.hex_view.setVisible(hex_mode)
        self.code_viewer.setVisible(not hex_mode)
        self.setFocusProxy(self.active_view)
        if had_focus:
            self.active_view.setFocus()
        if hex_mode:
            self.log_bar.stop()
        else:
            self.hex_view.clear()
            self.hex_inspector.clear()
        self.nav_widget.setVisible(not hex_mode and self._file_size > self.auto_stream_threshold)

    def _apply_syntax_highlighting(self) -> None:
        """Configure syntax highlighter & status bar from mode, override, and file path."""
        if self._hex_mode:
            self.highlighter.setDocument(None)
            self.status_bar.set_language_visible(False)
            return

        self.status_bar.set_language_visible(True)
        override = self._syntax_language_override
        if override is not None:
            if override in ("text", "plain", ""):
                self.highlighter.setDocument(None)
                self.status_bar.update_language("text", is_auto=False)
            else:
                self.highlighter.setDocument(self.code_viewer.document())
                self.highlighter.set_language(override)
                self.status_bar.update_language(override, is_auto=False)
            return

        ext = Path(self._filepath).suffix.lower() if self._filepath else ""
        if not self._filepath or self._is_log or ext in _UNHIGHLIGHTED_EXTENSIONS:
            self.highlighter.setDocument(None)
            self.status_bar.update_language("text", is_auto=True)
        else:
            self.highlighter.setDocument(self.code_viewer.document())
            self.highlighter.set_language(self._filepath)
            self.status_bar.update_language(self.highlighter.current_language, is_auto=True)

    def set_syntax_language(self, lang_key: str) -> None:
        """Override or auto-detect syntax highlighting language from status bar or caller."""
        norm = (lang_key or "").strip().lower()
        if norm == "auto":
            self._syntax_language_override = None
        else:
            self._syntax_language_override = norm or "text"
        self._apply_syntax_highlighting()
        self._update_extra_selections()

    def _reset_on_load_error(self, message: str) -> None:
        """Retire active work, clear loaded state, and show an error message."""
        self._retire_active_worker()
        self._retire_search_worker()
        if self.tail_watcher.is_tailing:
            self.tail_watcher.stop_tail()
            self.status_bar.set_tail_status(False)
        self._tail_paused = False
        self.tail_pause_pill.hide()
        self._filepath = ""
        self._file_size = 0
        self._stream_eof = True
        self._pending_search_continue = False
        self.highlighter.setDocument(None)
        self.hex_inspector.hide()
        self.hex_inspector.clear()
        self.nav_widget.hide()
        self.overlay_label.hide()
        self._hex_mode = False
        self._sync_hex_ui_state()
        self.log_bar.stop()
        self.code_viewer.setPlainText(message)
        self.status_bar.update_file_info(0)

    def load(
        self,
        filepath: str,
        hex_mode: bool = False,
        encoding: Optional[str] = None,
    ) -> None:
        """Load *filepath* and display its content in text or hex mode."""
        self._connect_theme_signal()
        dark = self._is_dark_theme()
        self.highlighter.set_theme(dark)
        self.hex_inspector.apply_theme(dark)
        self._style_tail_pause_pill(dark)
        self._load_generation += 1
        self._stream_timer.stop()
        self._retire_search_worker()
        self._is_loaded = True
        self._filepath = os.path.abspath(filepath)
        self._hex_mode = hex_mode
        self._detected_encoding = encoding
        self._syntax_language_override = None
        self._pending_search_continue = False
        self._tail_paused = False
        self.tail_pause_pill.hide()
        self._current_offset = 0
        self._loaded_bytes = 0
        self._is_streaming = False
        self._stream_eof = False
        self._is_log = False
        self._bookmarks = {}
        self.code_viewer.set_bookmarks(set())
        self.log_bar.stop()

        if encoding:
            self.status_bar.update_encoding(encoding)

        try:
            st = _is_regular_file_stat(filepath)
            if st is None:
                self._reset_on_load_error(
                    safe_tr("Skipped special file '%s': not a regular file", filepath)
                )
                return
            self._file_size = os.path.getsize(filepath)
        except OSError as exc:
            self._reset_on_load_error(safe_tr("[Error reading file: %s]", str(exc)))
            return

        # Configure highlighter and hex UI according to file type & mode
        self._apply_syntax_highlighting()
        self._sync_hex_ui_state()

        self.status_bar.update_file_info(self._file_size)

        if self._file_size > MAX_SLIDER_INT:
            self._slider_scale = self._file_size / float(SLIDER_MAX_STEPS)
            max_slider_val = SLIDER_MAX_STEPS
        else:
            self._slider_scale = 1.0
            max_slider_val = self._file_size

        self.slider.blockSignals(True)
        self.slider.setRange(0, max_slider_val)
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self._update_nav_state()

        self._load_current_chunk()

    def cleanup(self) -> None:
        """Release background threads, stop tail watcher, and clear buffer."""
        super().cleanup()
        self._load_generation += 1
        self._stream_timer.stop()
        self._disconnect_theme_signal()

        if self.tail_watcher.is_tailing:
            self.tail_watcher.stop_tail()
        self.status_bar.set_tail_status(False)
        self.status_bar.clear_message()
        self._tail_paused = False
        self.tail_pause_pill.hide()

        self._retire_active_worker()
        self._retire_search_worker()

        self._is_streaming = False
        self._stream_eof = False
        self._loaded_bytes = 0
        self._detected_encoding = None
        self._syntax_language_override = None
        self._pending_search_continue = False
        self._search_matches.clear()
        self._current_match_index = -1
        self.search_bar.clear_search()
        self.search_bar.hide()
        self.hex_inspector.hide()
        self.hex_inspector.clear()
        self.hex_view.clear()
        self.log_bar.stop()
        self._is_log = False
        self._bookmarks = {}
        self.code_viewer.set_bookmarks(set())

        self.code_viewer.clear()
        self._filepath = ""
        self._file_size = 0
        self._current_offset = 0

    def toggle_hex_mode(self, enabled: Optional[bool] = None) -> None:
        """Toggle or set hex viewing mode, staying at about the same place of a long file."""
        was_hex = self._hex_mode
        self._hex_mode = not was_hex if enabled is None else enabled
        if was_hex and not self._hex_mode:
            long = self._file_size > self.auto_stream_threshold
            self._current_offset = self.hex_view.top_offset if long else 0

        if self._hex_mode and self.tail_watcher.is_tailing:
            self.toggle_tail_mode(False)

        self._apply_syntax_highlighting()
        self._sync_hex_ui_state()
        self._load_current_chunk()

    def apply_viewer_settings(self, cfg: Any = None) -> None:
        """Apply viewer settings to internal code viewer."""
        self.code_viewer.apply_viewer_settings(cfg)
        self._sync_hex_font()

    def toggle_word_wrap(self, enabled: Optional[bool] = None) -> None:
        """Toggle or set word wrap mode in code viewer."""
        if enabled is None:
            new_state = not self.code_viewer.is_word_wrap_enabled
        else:
            new_state = enabled
        self.code_viewer.toggle_word_wrap(new_state)

    def toggle_line_numbers(self, enabled: Optional[bool] = None) -> None:
        """Toggle or set line numbers gutter visibility."""
        if enabled is None:
            new_state = not self.code_viewer.line_numbers_visible
        else:
            new_state = enabled
        if not self._hex_mode:
            self._saved_line_numbers_visible = new_state
        self.code_viewer.toggle_line_numbers(new_state)

    def toggle_tail_mode(self, enabled: Optional[bool] = None) -> None:
        """Toggle or set log tail monitoring mode."""
        if not self._filepath:
            return

        if enabled is None:
            new_state = not self.tail_watcher.is_tailing
        else:
            new_state = enabled

        if new_state:
            if self._hex_mode:
                self._hex_mode = False
                self._apply_syntax_highlighting()
                self._sync_hex_ui_state()
                self._load_current_chunk()
            # If large file and not at EOF, fast-forward view to near end before tailing
            if not self._stream_eof and self._file_size > 500 * 1024:
                self._current_offset = self._align_offset_for_encoding(max(0, self._file_size - 100 * 1024))
                self._sync_slider()
                self._load_current_chunk()
            self._tail_paused = False
            self.tail_pause_pill.hide()
            enc = resolve_codec_name(self._detected_encoding)
            self.tail_watcher.start_tail(self._filepath, initial_offset=self._file_size, encoding=enc)
            self.status_bar.set_tail_status(True)
            self._update_extra_selections()
        else:
            self.tail_watcher.stop_tail()
            self.status_bar.set_tail_status(False)
            self._tail_paused = False
            self.tail_pause_pill.hide()
            self._update_extra_selections()

    def show_search_bar(self) -> None:
        """Display search bar and give it focus."""
        self.search_bar.show_and_focus()

    def find_next(self) -> None:
        """Navigate to next search match."""
        if not self._search_matches:
            self._perform_search()
            return

        # If navigating near end of current matches in incomplete file, stream deeper
        if self._current_match_index >= len(self._search_matches) - 1 and not self._stream_eof:
            if self._loaded_bytes < self.max_stream_limit:
                self._load_next_stream_chunk()

        self._current_match_index = (self._current_match_index + 1) % len(self._search_matches)
        self.search_bar.set_match_info(self._current_match_index + 1, len(self._search_matches))
        self._highlight_and_scroll_to_current_match()
        self._update_extra_selections()

    def find_prev(self) -> None:
        """Navigate to previous search match."""
        if not self._search_matches:
            self._perform_search()
            return

        self._current_match_index = (self._current_match_index - 1 + len(self._search_matches)) % len(
            self._search_matches
        )
        self.search_bar.set_match_info(self._current_match_index + 1, len(self._search_matches))
        self._highlight_and_scroll_to_current_match()
        self._update_extra_selections()

    def goto_line_dialog(self) -> None:
        """Prompt user for a line number (or byte offset in hex mode) and navigate."""
        if self._hex_mode:
            self.goto_offset_dialog()
            return

        total_lines = max(1, self.code_viewer.document().blockCount())
        current_line = self.code_viewer.textCursor().blockNumber() + 1

        line, ok = QInputDialog.getInt(
            self,
            tr("Go to Line"),
            safe_tr("Enter line number (1-%d):", total_lines),
            current_line,
            1,
            total_lines,
            1,
        )
        if ok:
            self.code_viewer.goto_line(line)

    def goto_offset_dialog(self) -> None:
        """Prompt user for a byte offset (hex 0x... or decimal) and jump to it."""
        if not self._filepath or self._file_size <= 0:
            return
        max_off = max(0, self._file_size - 1)
        default_text = f"0x{self._current_offset:X}"
        raw, ok = QInputDialog.getText(
            self,
            tr("Go to Offset"),
            safe_tr("Enter byte offset in hex (0x...) or decimal (0 - 0x%X):", max_off),
            text=default_text,
        )
        if not ok:
            return
        parsed = parse_offset_input(raw, max_off)
        if parsed is None:
            self.status_bar.show_message(tr("Invalid offset value"), 3000)
            return
        self.goto_offset(parsed)

    def goto_offset(self, offset: int) -> bool:
        """Jump to *offset* in hex mode, loading the containing chunk if necessary."""
        if not self._filepath or offset < 0:
            return False
        max_off = max(0, self._file_size - 1) if self._file_size > 0 else 0
        target = min(offset, max_off)

        if not self._hex_mode:
            self.toggle_hex_mode(True)

        self.hex_view.go_to(target, center=True)
        return True

    def _sync_hex_font(self) -> None:
        self.hex_view.setFont(self.code_viewer.font())
        self.hex_view.refresh_metrics()

    def _open_hex_view(self) -> None:
        """Show the file in the hex view, at the offset the text view had."""
        self._load_generation += 1
        self._stream_timer.stop()
        self._retire_active_worker()
        self._retire_search_worker()
        self._is_streaming = False
        self._stream_eof = True
        self._search_matches.clear()
        self._current_match_index = -1
        self.overlay_label.hide()
        self.code_viewer.clear()
        self.status_bar.update_eol_format("")
        self.status_bar.update_file_info(self._file_size)
        path = self._filepath

        def read(offset: int, count: int) -> bytes:
            with _open_regular_binary(path) as stream:
                stream.seek(offset)
                return stream.read(count)

        self.hex_view.set_source(self._file_size, read, self._current_offset)
        if self.search_bar.isVisible() and self.search_bar.search_text:
            self._perform_search()

    def _on_hex_offset_changed(self, offset: int) -> None:
        if self._hex_mode:
            self.hex_inspector.inspect_offset(offset, self.hex_view.bytes_at_cursor(16))
            self._show_hex_position()

    def _show_hex_position(self) -> None:
        if self._hex_mode:
            self.status_bar.update_hex_position(self.hex_view.cursor_offset, self.hex_view.selected_range()[1])

    # -- whitespace, bookmarks and sections --------------------------------

    def _show_context_menu(self, position: Any) -> None:
        menu = self.code_viewer.createStandardContextMenu()
        menu.addSeparator()
        for action in self._key_actions.values():
            menu.addAction(action)
        menu.exec(self.code_viewer.viewport().mapToGlobal(position))
        menu.deleteLater()

    def event(self, event: QEvent) -> bool:
        # Claim the keys below before window shortcuts see them.
        if event.type() == QEvent.Type.ShortcutOverride and self._key_action(event) is not None:
            event.accept()
            return True
        return super().event(event)

    def _key_action(self, event: Any) -> Optional[QAction]:
        if self._hex_mode or event.modifiers() != Qt.KeyboardModifier.AltModifier or not self.code_viewer.hasFocus():
            return None
        return self._key_actions.get(event.key())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        action = self._key_action(event)
        if action is None:
            super().keyPressEvent(event)
            return
        action.trigger()
        event.accept()

    def toggle_bookmark(self) -> None:
        """Mark the current line, or remove its mark."""
        if not self._hex_mode:
            self.code_viewer.toggle_bookmark()

    def go_to_bookmark(self, step: int) -> None:
        """Go to the next (1) or previous (-1) marked line."""
        if self._hex_mode:
            return
        if self.code_viewer.go_to_bookmark(step):
            self.log_bar.reveal(self.code_viewer.textCursor().block())
        else:
            self.status_bar.show_message(tr("No Bookmarks Found"))

    def go_to_section(self, step: int) -> None:
        """Go to the next (1) or previous (-1) heading, definition or, in logs, problem."""
        if not self._hex_mode:
            block = find_section(self.code_viewer.textCursor().block(), step, log=self._is_log)
            if block is not None:
                self.code_viewer.goto_line(block.blockNumber() + 1)

    # -- logs --------------------------------------------------------------

    def _detect_log(self, content: str) -> None:
        """Offer severity filters when *content*, the start of the loaded text, is a log."""
        if not self._is_log and looks_like_log(content[:LOG_SAMPLE_CHARS].splitlines()):
            self._is_log = True
            self._apply_syntax_highlighting()
        if self._is_log:
            self.log_bar.start()

    def _on_lines_filtered(self) -> None:
        """Read on when the filter leaves too few lines to scroll."""
        self._update_extra_selections()
        if (not self._stream_eof and not self._is_streaming and self._loaded_bytes < self.max_stream_limit
                and self.code_viewer.verticalScrollBar().maximum() <= 0):
            self._load_next_stream_chunk()

    def change_encoding(self, encoding_name: str) -> None:
        """Switch character decoding scheme and reload current chunk."""
        if encoding_name.lower() == "auto-detect":
            self._detected_encoding = None
        else:
            self._detected_encoding = encoding_name
            self.status_bar.update_encoding(encoding_name)

        if self.tail_watcher.is_tailing and self._detected_encoding:
            self.tail_watcher.set_encoding(resolve_codec_name(self._detected_encoding))

        self._load_current_chunk()

    def zoom_in(self) -> None:
        """Increase code viewer font size."""
        self.code_viewer.zoom_in()
        self._sync_hex_font()

    def zoom_out(self) -> None:
        """Decrease code viewer font size."""
        self.code_viewer.zoom_out()
        self._sync_hex_font()

    def zoom_reset(self) -> None:
        """Reset code viewer font size to default."""
        self.code_viewer.zoom_reset()
        self._sync_hex_font()

    def reset_zoom(self) -> None:
        self.zoom_reset()

    def retranslate_ui(self) -> None:
        """Re-apply localized strings to child widgets."""
        self.prev_btn.setText(tr("⏪ Prev 1MB"))
        self.next_btn.setText(tr("Next 1MB ⏩"))
        self.tail_pause_pill.setText(tr("Paused — Resume Tail"))
        if self.tail_pause_pill.isVisible():
            self._position_tail_pause_pill()
        self._update_nav_state()

        self.hex_inspector.retranslate_ui()
        self.search_bar.retranslate_ui()
        self.status_bar.retranslate_ui()
        self.log_bar.retranslate_ui()
        self._retranslate_actions()
        self._show_hex_position()

    def _retranslate_actions(self) -> None:
        self._action_whitespace.setText(tr("Show &Whitespace and EOL"))
        titles = {
            Qt.Key.Key_I: tr("Show &Whitespace and EOL"),
            Qt.Key.Key_B: tr("Toggle Bookmark"),
            Qt.Key.Key_N: tr("Next Bookmark"),
            Qt.Key.Key_P: tr("Previous Bookmark"),
            Qt.Key.Key_J: tr("Next Section"),
            Qt.Key.Key_K: tr("Previous Section"),
        }
        for key, title in titles.items():
            shortcut = QKeySequence(Qt.KeyboardModifier.AltModifier | key)
            self._key_actions[key].setText(f"{title}\t{shortcut.toString(QKeySequence.SequenceFormat.NativeText)}")

    def resizeEvent(self, event: Any) -> None:
        """Handle widget resize event and adjust overlay geometry."""
        super().resizeEvent(event)
        self.overlay_label.resize(self.code_viewer.size())
        if self.tail_pause_pill.isVisible():
            self._position_tail_pause_pill()

    # ------------------------------------------------------------------
    # Cursor & Selection Tracking
    # ------------------------------------------------------------------

    def _on_cursor_changed(self) -> None:
        """Update line/col, selection info, and Hex Data Inspector when cursor moves."""
        if self._hex_mode:
            return
        cursor = self.code_viewer.textCursor()
        line = cursor.blockNumber() + 1
        col = cursor.positionInBlock() + 1
        total_lines = self.code_viewer.document().blockCount()
        self.status_bar.update_position(line, col, total_lines)

        sel_text = cursor.selectedText()
        char_count = len(sel_text)
        byte_count = len(sel_text.encode("utf-8")) if char_count > 0 else 0
        self.status_bar.update_selection(char_count, byte_count)

        self._update_extra_selections()

    # ------------------------------------------------------------------
    # Search Implementation (debounced + background worker + stream continuation)
    # ------------------------------------------------------------------

    def _on_search_query_changed(self, _: str) -> None:
        """Handle search input text modification."""
        self._pending_search_continue = False
        self._schedule_search()

    def _on_search_options_changed(self, *_: Any) -> None:
        """Handle search option checkbox toggling."""
        self._pending_search_continue = False
        self._schedule_search()

    def _schedule_search(self) -> None:
        """Run small-buffer searches immediately and debounce/offload large ones."""
        query = self.search_bar.search_text
        if not query:
            self._search_generation += 1
            self._retire_search_worker()
            self._pending_search_continue = False
            self._search_matches.clear()
            self._current_match_index = -1
            self.search_bar.set_match_info(0, 0)
            self._update_extra_selections()
            return

        char_count = self.code_viewer.document().characterCount()
        if not self._hex_mode and char_count <= self._search_sync_threshold:
            self._perform_search()
        else:
            self._search_debounce_timer.start(self._search_debounce_ms)

    def _run_debounced_search(self) -> None:
        """Start background search after debounce delay."""
        self._start_async_search()

    def _start_async_search(self) -> None:
        """Launch a generation-guarded background search worker over the current buffer."""
        if self._hex_mode:
            self._search_bytes()
            return
        query = self.search_bar.search_text
        if not query:
            self._search_matches.clear()
            self._current_match_index = -1
            self.search_bar.set_match_info(0, 0)
            self._update_extra_selections()
            return

        self._search_generation += 1
        gen = self._search_generation
        self._retire_search_worker()

        worker = _SearchWorker(
            generation=gen,
            doc_text=self.code_viewer.toPlainText(),
            query=query,
            case_sensitive=self.search_bar.case_sensitive,
            whole_word=self.search_bar.whole_word,
            is_regex=self.search_bar.is_regex,
            max_matches=self.MAX_SEARCH_MATCHES,
            parent=self,
        )
        self._search_worker = worker
        worker.search_finished.connect(self._on_async_search_finished)
        worker.start()

    def _on_async_search_finished(self, generation: int, matches: Any, regex_error: str) -> None:
        """Receive results from background search worker if still current."""
        if generation != self._search_generation:
            return
        self._search_worker = None
        self._apply_search_results(matches, regex_error)

    def _search_bytes(self) -> None:
        """Search the whole file for the query; the first match is shown while reading goes on."""
        self._retire_search_worker()
        bar, path, limit = self.search_bar, self._filepath, self.MAX_SEARCH_MATCHES
        if not bar.search_text or not path:
            self._apply_search_results([], "")
            return
        try:
            pattern = byte_pattern(
                bar.search_text, case_sensitive=bar.case_sensitive, whole_word=bar.whole_word, is_regex=bar.is_regex)
        except re.error as exc:
            self._apply_search_results([], str(exc))
            return
        needle = quick_needle(bar.search_text, is_regex=bar.is_regex)

        def work(ctx: JobContext) -> list[Match]:
            with _open_regular_binary(path) as stream:
                return find_bytes(
                    stream, pattern, limit=limit, needle=needle, check=ctx.check, publish=ctx.publish)

        def show(matches: list[Match]) -> None:
            if self._search_matches and matches:  # more of the matches already shown
                self._search_matches = matches
                bar.set_match_info(self._current_match_index + 1, len(matches))
            else:
                self._apply_search_results(matches, "")

        self._search_matches = []
        self._hex_search.start(
            work, on_done=show, on_partial=show, on_error=lambda _error: self._apply_search_results([], ""))

    def _perform_search(self) -> None:
        """Search current document buffer synchronously and highlight all matches."""
        if self._hex_mode:
            self._search_bytes()
            return
        self._search_generation += 1
        self._retire_search_worker()

        query = self.search_bar.search_text
        if not query:
            self._pending_search_continue = False
            self._search_matches.clear()
            self._current_match_index = -1
            self.search_bar.set_match_info(0, 0)
            self._update_extra_selections()
            return

        matches, regex_error = _compute_search_matches(
            self.code_viewer.toPlainText(),
            query,
            case_sensitive=self.search_bar.case_sensitive,
            whole_word=self.search_bar.whole_word,
            is_regex=self.search_bar.is_regex,
            max_matches=self.MAX_SEARCH_MATCHES,
        )
        self._apply_search_results(matches, regex_error)

    def _apply_search_results(self, matches: list[tuple[int, int]], regex_error: str) -> None:
        """Apply computed search matches, triggering deeper stream loading when needed."""
        self._search_matches = matches
        total_count = len(matches)

        if regex_error:
            self._pending_search_continue = False
            self._current_match_index = -1
            self.search_bar.set_match_info(0, 0)
            self.search_bar.set_regex_error(regex_error)
        elif total_count == 0:
            self._current_match_index = -1
            self.search_bar.set_match_info(0, 0)
            if not self._stream_eof and self._file_size > 0:
                mb_loaded = (self._current_offset + self._loaded_bytes) / (1024 * 1024)
                mb_total = self._file_size / (1024 * 1024)
                self.status_bar.show_message(
                    safe_tr("No match in loaded segment (%.1f/%.1f MB). Searching deeper...", mb_loaded, mb_total),
                    3000,
                )
                if self._loaded_bytes < self.max_stream_limit:
                    self._pending_search_continue = True
                    self._load_next_stream_chunk()
                else:
                    self._pending_search_continue = False
            else:
                self._pending_search_continue = False
        else:
            self._pending_search_continue = False
            self.status_bar.clear_message()
            # Pick match closest to current cursor position
            current_pos = (self.hex_view.cursor_offset if self._hex_mode
                           else self.code_viewer.textCursor().selectionStart())
            idx = 0
            for i, (start, _length) in enumerate(matches):
                if start >= current_pos:
                    idx = i
                    break
            self._current_match_index = idx
            self.search_bar.set_match_info(self._current_match_index + 1, total_count)
            self._highlight_and_scroll_to_current_match()

        self._update_extra_selections()

    def _highlight_and_scroll_to_current_match(self) -> None:
        """Move cursor to current search match and center viewport."""
        if 0 <= self._current_match_index < len(self._search_matches):
            start, length = self._search_matches[self._current_match_index]
            if self._hex_mode:
                self.hex_view.select_range(start, length)
                return
            self.log_bar.reveal(self.code_viewer.document().findBlock(start))
            cursor = self.code_viewer.textCursor()
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            self.code_viewer.setTextCursor(cursor)
            self.code_viewer.centerCursor()

    def _is_log_coloring_active(self) -> bool:
        """Return True when subtle log-level coloring should be painted on visible lines."""
        if self._hex_mode:
            return False
        if self.highlighter.document() is not None:
            return False
        if self._is_log or self.tail_watcher.is_tailing:
            return True
        ext = Path(self._filepath).suffix.lower() if self._filepath else ""
        return ext in _LOG_COLOR_EXTENSIONS

    def _collect_log_level_selections(self) -> list[QTextEdit.ExtraSelection]:
        """Build subtle theme-aware ExtraSelections for visible log lines."""
        if not self._is_log_coloring_active():
            return []

        colors = level_colors(viewer_palette())
        selections: list[QTextEdit.ExtraSelection] = []
        block = self.code_viewer.firstVisibleBlock()
        if not block.isValid():
            block = self.code_viewer.document().firstBlock()

        shown = scanned = 0
        while block.isValid() and shown < 120 and scanned < 20_000:  # the filter can hide long runs
            scanned += 1
            if block.isVisible():
                shown += 1
                level = line_level(block.text())
                if level is not None:
                    foreground, background = colors[level]
                    selection = QTextEdit.ExtraSelection()
                    selection.format.setForeground(QColor(foreground))
                    if background:
                        selection.format.setBackground(QColor(background))
                        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                    cursor = QTextCursor(block)
                    cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                    selection.cursor = cursor
                    selections.append(selection)
            block = block.next()
        return selections

    def _update_extra_selections(self) -> None:
        """Combine log-level tinting, current line highlight, and search match highlights."""
        if self._hex_mode:
            return
        extra_selections: list[QTextEdit.ExtraSelection] = []
        is_dark = self._is_dark_theme()

        # 0. Log-level coloring for visible lines in tail/log mode
        extra_selections.extend(self._collect_log_level_selections())

        # 1. Current line highlight
        current_line_sel = QTextEdit.ExtraSelection()
        line_color = QColor(48, 56, 70) if is_dark else QColor(235, 243, 255)
        current_line_sel.format.setBackground(line_color)
        current_line_sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        current_line_sel.cursor = self.code_viewer.textCursor()
        current_line_sel.cursor.clearSelection()
        extra_selections.append(current_line_sel)

        # 2. Search match highlights (capped to keep GUI painting fast on huge result sets)
        if self._search_matches:
            match_color = QColor(180, 140, 20, 140) if is_dark else QColor(255, 235, 59, 150)
            active_color = QColor(255, 179, 0, 220) if is_dark else QColor(255, 152, 0, 200)

            total_matches = len(self._search_matches)
            max_hl = max(1, self.MAX_HIGHLIGHT_MATCHES)
            if total_matches <= max_hl:
                start_idx, end_idx = 0, total_matches
            else:
                center = max(0, self._current_match_index)
                half = max_hl // 2
                start_idx = max(0, min(center - half, total_matches - max_hl))
                end_idx = start_idx + max_hl

            for i in range(start_idx, end_idx):
                start, length = self._search_matches[i]
                sel = QTextEdit.ExtraSelection()
                sel.format.setBackground(active_color if i == self._current_match_index else match_color)
                c = self.code_viewer.textCursor()
                c.setPosition(start)
                c.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
                sel.cursor = c
                extra_selections.append(sel)

        self.code_viewer.setExtraSelections(extra_selections)

    def _on_search_closed(self) -> None:
        """Handle search bar dismissal."""
        self._search_generation += 1
        self._retire_search_worker()
        self._pending_search_continue = False
        self._search_matches.clear()
        self._current_match_index = -1
        self._update_extra_selections()
        self.active_view.setFocus()

    # ------------------------------------------------------------------
    # Tail Watcher Handlers
    # ------------------------------------------------------------------

    def _pause_tail(self) -> None:
        """Pause automatic tail scrolling when the user scrolls away from bottom."""
        if not self.tail_watcher.is_tailing:
            return
        self._tail_paused = True
        self._position_tail_pause_pill()
        self.tail_pause_pill.show()

    def resume_tail(self) -> None:
        """Jump back to the bottom of the log and resume automatic tail scrolling."""
        self._tail_paused = False
        self.tail_pause_pill.hide()
        self._programmatic_scroll = True
        try:
            cursor = self.code_viewer.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.code_viewer.setTextCursor(cursor)
            sb = self.code_viewer.verticalScrollBar()
            sb.setValue(sb.maximum())
        finally:
            self._programmatic_scroll = False

    def _on_tail_appended(self, chunk: str) -> None:
        """Append streamed text to viewer; auto-scroll only when tail is not paused."""
        sb = self.code_viewer.verticalScrollBar()
        saved_scroll = sb.value()

        self._programmatic_scroll = True
        try:
            if self._tail_paused:
                end_cursor = QTextCursor(self.code_viewer.document())
                end_cursor.movePosition(QTextCursor.MoveOperation.End)
                end_cursor.insertText(chunk)
                sb.setValue(saved_scroll)
            else:
                cursor = self.code_viewer.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                cursor.insertText(chunk)
                self.code_viewer.setTextCursor(cursor)
                self.code_viewer.ensureCursorVisible()
                sb.setValue(sb.maximum())
        finally:
            self._programmatic_scroll = False

        try:
            self._file_size = os.path.getsize(self._filepath)
        except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
            pass
        self.status_bar.update_file_info(self._file_size)
        self.log_bar.document_grew()
        self._update_extra_selections()

    def _on_file_truncated(self) -> None:
        """Handle in-place file truncation by reloading from beginning."""
        self._current_offset = 0
        self.status_bar.show_message(tr("File truncated — reloaded from start"), 3000)
        self._load_current_chunk()

    def _on_file_rotated(self) -> None:
        """Handle log file rotation (inode change) by reloading from beginning."""
        self._current_offset = 0
        self.status_bar.show_message(tr("File rotated — reloaded from start"), 3000)
        self._load_current_chunk()

    def _on_file_deleted(self) -> None:
        """Notify the user when the tailed file is removed or unlinked."""
        self.status_bar.show_message(tr("Watched file was deleted or moved"), 4000)

    # ------------------------------------------------------------------
    # Chunking / Streaming Navigation Logic
    # ------------------------------------------------------------------

    def _go_prev(self) -> None:
        """Navigate to previous chunk."""
        self._current_offset = max(0, self._current_offset - CHUNK_SIZE)
        self._sync_slider()
        self._load_current_chunk()

    def _go_next(self) -> None:
        """Navigate to next chunk."""
        step = max(CHUNK_SIZE, self._loaded_bytes)
        if self._current_offset + step < self._file_size:
            self._current_offset += step
            self._sync_slider()
            self._load_current_chunk()
        elif self._current_offset + CHUNK_SIZE < self._file_size:
            self._current_offset += CHUNK_SIZE
            self._sync_slider()
            self._load_current_chunk()

    def _on_slider_changed(self, value: int) -> None:
        """Handle slider position change."""
        if self._file_size > 0:
            if self._slider_scale != 1.0:
                target_offset = int(value * self._slider_scale)
            else:
                target_offset = value
            self._current_offset = self._align_offset_for_encoding(target_offset)
        else:
            self._current_offset = 0
        self._loaded_bytes = 0
        self._update_nav_state()

    def _sync_slider(self) -> None:
        """Sync slider handle position to current byte offset."""
        self.slider.blockSignals(True)
        if self._file_size > 0:
            current_pos = min(self._file_size, self._current_offset + self._loaded_bytes)
            if self._slider_scale != 1.0:
                val = int(round(current_pos / self._slider_scale))
            else:
                val = int(current_pos)
            self.slider.setValue(val)
        else:
            self.slider.setValue(0)
        self.slider.blockSignals(False)
        self._update_nav_state()

    def _update_nav_state(self) -> None:
        """Update pagination buttons and offset label."""
        mb_offset = (self._current_offset + self._loaded_bytes) / (1024 * 1024)
        mb_total = self._file_size / (1024 * 1024) if self._file_size else 0.0
        self.offset_label.setText(safe_tr("Offset: %.1f MB / %.1f MB", mb_offset, mb_total))
        self.prev_btn.setEnabled(self._current_offset > 0)
        self.next_btn.setEnabled(self._current_offset + self._loaded_bytes < self._file_size)

    def _load_current_chunk(self) -> None:
        """Spawn background worker to load current file chunk."""
        if not self._filepath:
            return
        if self._hex_mode:
            self._open_hex_view()
            return

        self._load_generation += 1
        self._stream_timer.stop()

        offset = self._align_offset_for_encoding(self._current_offset)
        self._current_offset = offset

        self._retire_active_worker()

        self._is_streaming = True
        self._loaded_bytes = 0
        self._stream_eof = False
        current_gen = self._load_generation

        mb_total = self._file_size / (1024 * 1024) if self._file_size else 0.0
        self.overlay_label.setText(safe_tr("⏳ Loading... (%0.1f MB)", mb_total))
        self.overlay_label.resize(self.code_viewer.size())
        self.overlay_label.show()

        worker = FileLoaderWorker(
            filepath=self._filepath,
            offset=offset,
            size=CHUNK_SIZE,
            encoding=self._detected_encoding,
            is_jump=(offset > 0),
            parent=self,
        )
        self._active_worker = worker
        worker.chunk_loaded.connect(
            lambda content, bytes_read, is_eof, g=current_gen, w=worker: self._on_initial_chunk_loaded(
                content, bytes_read, is_eof, gen=g, worker=w
            )
        )
        worker.error.connect(
            lambda err, g=current_gen, w=worker: self._on_error(err, gen=g, worker=w)
        )
        worker.encoding_detected.connect(
            lambda enc, g=current_gen, w=worker: self._on_encoding_detected(enc, gen=g, worker=w)
        )
        worker.hex_mode_detected.connect(
            lambda detected, g=current_gen, w=worker: self._on_hex_mode_detected(detected, gen=g, worker=w)
        )
        worker.start()

    def _on_hex_mode_detected(
        self,
        detected: bool,
        gen: Optional[int] = None,
        worker: Optional[QThread] = None,
    ) -> None:
        """Handle null byte auto-detection and switch to hex view."""
        if not self._is_valid_worker_callback(gen, worker):
            return
        if detected:
            self.toggle_hex_mode(True)

    def _on_encoding_detected(
        self,
        encoding: str,
        gen: Optional[int] = None,
        worker: Optional[QThread] = None,
    ) -> None:
        """Handle encoding detection from worker, promoting ASCII to UTF-8."""
        if not self._is_valid_worker_callback(gen, worker):
            return
        if encoding.lower() in ("ascii", "us-ascii"):
            encoding = "UTF-8"
        self._detected_encoding = encoding
        self.status_bar.update_encoding(encoding)
        if self.tail_watcher.is_tailing:
            self.tail_watcher.set_encoding(resolve_codec_name(encoding))

    def _on_initial_chunk_loaded(
        self,
        content: str,
        bytes_read: int,
        is_eof: bool,
        gen: Optional[int] = None,
        worker: Optional[QThread] = None,
    ) -> None:
        """Receive loaded initial text chunk, update status indicators, and display text."""
        if not self._is_valid_worker_callback(gen, worker):
            return
        self.overlay_label.hide()
        self._is_streaming = False
        self._loaded_bytes = bytes_read
        self._stream_eof = is_eof or (self._current_offset + self._loaded_bytes >= self._file_size)

        # EOL format detection
        if "\r\n" in content:
            eol = "CRLF"
        elif "\r" in content:
            eol = "CR"
        elif "\n" in content:
            eol = "LF"
        else:
            eol = "LF"
        self.status_bar.update_eol_format(eol)

        self.code_viewer.setPlainText(content)
        self.code_viewer.set_bookmarks(self._bookmarks.setdefault(self._current_offset, set()))
        self._detect_log(content)
        self._programmatic_scroll = True
        try:
            self.code_viewer.moveCursor(QTextCursor.MoveOperation.Start)
            self.code_viewer.ensureCursorVisible()
        finally:
            self._programmatic_scroll = False

        # Calculate progress %
        if self._file_size > 0:
            pct = min(100.0, (float(self._current_offset + self._loaded_bytes) / self._file_size) * 100.0)
        else:
            pct = 100.0
        self.status_bar.update_file_info(self._file_size, pct)
        self._sync_slider()

        self._on_cursor_changed()

        if self.search_bar.isVisible() and self.search_bar.search_text:
            self._perform_search()

        # Seamless auto-streaming:
        if not self._stream_eof and self._file_size <= self.auto_stream_threshold:
            self._stream_timer.start(10)
        elif not self._stream_eof and self._file_size > self.auto_stream_threshold:
            if self.code_viewer.verticalScrollBar().maximum() <= 0:
                self._stream_timer.start(50)

    def _on_chunk_ready(self, content: str) -> None:
        """Backward compatibility stub for tests or direct callers."""
        self._on_initial_chunk_loaded(
            content,
            len(content.encode(resolve_codec_name(self._detected_encoding), errors="ignore")),
            False,
        )

    def _on_vertical_scroll(self, value: int) -> None:
        """Handle tail auto-pause, visible log coloring, and infinite-scroll chunk loading."""
        scrollbar = self.code_viewer.verticalScrollBar()
        max_val = scrollbar.maximum()

        # 1. Tail mode auto-pause when user scrolls away from bottom
        if self.tail_watcher.is_tailing and not self._programmatic_scroll:
            at_bottom = max_val <= 0 or value >= max_val - 2
            if not at_bottom and not self._tail_paused:
                self._pause_tail()
            elif at_bottom and self._tail_paused:
                self.resume_tail()

        # 2. Refresh visible log-level coloring as viewport scrolls
        if self._is_log_coloring_active():
            self._update_extra_selections()

        # 3. Infinite scroll for partially loaded files
        if self._stream_eof or self._is_streaming or not self._filepath:
            return
        if self._loaded_bytes >= self.max_stream_limit:
            self.status_bar.show_message(
                tr("⚠️ Stream limit (50MB) reached. Use slider to navigate further."), 4000
            )
            return

        if max_val <= 0:
            return

        # Scrolled past 85% of scrollbar height
        if value >= int(max_val * 0.85):
            self._load_next_stream_chunk()

    def _load_next_stream_chunk(self) -> None:
        """Load and append next chunk silently in the background."""
        if self._is_streaming or self._stream_eof or not self._filepath:
            return
        if self._loaded_bytes >= self.max_stream_limit:
            self.status_bar.show_message(
                tr("⚠️ Stream limit (50MB) reached. Use slider to navigate further."), 4000
            )
            return

        next_offset = self._current_offset + self._loaded_bytes
        if next_offset >= self._file_size:
            self._stream_eof = True
            return

        self._retire_active_worker()
        self._is_streaming = True
        current_gen = self._load_generation

        worker = FileLoaderWorker(
            filepath=self._filepath,
            offset=next_offset,
            size=CHUNK_SIZE,
            encoding=self._detected_encoding,
            parent=self,
        )
        self._active_worker = worker
        worker.chunk_loaded.connect(
            lambda content, bytes_read, is_eof, g=current_gen, w=worker: self._on_append_chunk_loaded(
                content, bytes_read, is_eof, gen=g, worker=w
            )
        )
        worker.error.connect(
            lambda err, g=current_gen, w=worker: self._on_append_chunk_error(err, gen=g, worker=w)
        )
        worker.start()

    def _on_append_chunk_loaded(
        self,
        content: str,
        bytes_read: int,
        is_eof: bool,
        gen: Optional[int] = None,
        worker: Optional[QThread] = None,
    ) -> None:
        """Append newly loaded chunk to the end of the text viewer seamlessly."""
        if not self._is_valid_worker_callback(gen, worker):
            return
        self._is_streaming = False
        if bytes_read <= 0:
            self._stream_eof = True
            return

        self._loaded_bytes += bytes_read
        self._stream_eof = is_eof or (self._current_offset + self._loaded_bytes >= self._file_size)

        # 1. Preserve scroll position so viewport doesn't jump
        scrollbar = self.code_viewer.verticalScrollBar()
        saved_scroll = scrollbar.value()

        # 2. Append content to document end using QTextCursor
        cursor = self.code_viewer.textCursor()
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(content)
        cursor.endEditBlock()

        # 3. Restore scroll position
        scrollbar.setValue(saved_scroll)

        self.log_bar.document_grew()

        # 4. Update status bar progress
        if self._file_size > 0:
            pct = min(100.0, (float(self._current_offset + self._loaded_bytes) / self._file_size) * 100.0)
        else:
            pct = 100.0
        self.status_bar.update_file_info(self._file_size, pct)
        self._sync_slider()

        # 5. Auto-continue deeper search if a search triggered this chunk append
        if self._pending_search_continue and self.search_bar.isVisible() and self.search_bar.search_text:
            self._perform_search()
            return

        # 6. If file is <= _effective_stream_threshold, continue auto-streaming sequentially until EOF
        if not self._stream_eof and self._file_size <= self.auto_stream_threshold:
            self._stream_timer.start(10)

    def _on_append_chunk_error(
        self,
        error_msg: str,
        gen: Optional[int] = None,
        worker: Optional[QThread] = None,
    ) -> None:
        """Handle error when loading subsequent stream chunk."""
        if not self._is_valid_worker_callback(gen, worker):
            return
        self._is_streaming = False
        self._pending_search_continue = False

    def _on_error(
        self,
        error_msg: str,
        gen: Optional[int] = None,
        worker: Optional[QThread] = None,
    ) -> None:
        """Handle file loading error from worker."""
        if not self._is_valid_worker_callback(gen, worker):
            return
        self.overlay_label.hide()
        self._is_streaming = False
        self._pending_search_continue = False
        self.code_viewer.setPlainText(safe_tr("[Error reading file: %s]", error_msg))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_hex_dump(data: bytes, start_offset: int = 0, total_file_size: int = 0) -> str:
    """Return a formatted hex dump string with 8+8 grouping and dynamic address width."""
    return build_hex_dump(data, start_offset=start_offset, total_file_size=total_file_size)


def _decode_bytes(raw: bytes) -> str:
    """Decode *raw* bytes to a string using encoding auto-detection."""
    if not raw:
        return ""

    codec_name, _ = detect_text_encoding(raw[:65536])
    try:
        return raw.decode(codec_name, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")
