"""
TextPanel — Enhanced plain-text and hex viewer panel for the Universal Viewer.

Assembles CodeViewerWidget, ViewerSearchBar, ViewerStatusBar, PygmentsHighlighter,
and FileTailWatcher to provide a modern, fast, and feature-rich text viewing experience.
Supports chunked streaming of massive files (> 1MB) with a pagination navigation bar.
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
from PySide6.QtGui import QColor, QTextCursor, QTextFormat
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
from .code_viewer import CodeViewerWidget
from .highlighter_pygments import PygmentsHighlighter
from .search_bar import ViewerSearchBar
from .status_bar import ViewerStatusBar
from .tail_watcher import FileTailWatcher
from atbcmder.core.theme_metrics import insets, space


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
                self.hex_mode = True
                self.hex_mode_detected.emit(True)

            if self.hex_mode:
                if not is_eof and actual_bytes > 16:
                    aligned_len = (actual_bytes // 16) * 16
                    raw = raw[:aligned_len]
                    actual_bytes = aligned_len
                content = _build_hex_dump(raw, start_offset=self.offset)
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


# Streaming chunk size and thresholds
CHUNK_SIZE: int = 1 * 1024 * 1024  # 1 MB chunk
MAX_TEXT_SIZE: int = CHUNK_SIZE  # Backward-compatible alias
AUTO_STREAM_THRESHOLD: int = 10 * 1024 * 1024  # 10 MB: auto-stream completely in background
MAX_STREAM_LIMIT: int = 50 * 1024 * 1024  # 50 MB: memory protection limit
SLIDER_MAX_STEPS: int = 10000  # Normalized steps to prevent QSlider int32 overflow for large files
MAX_SLIDER_INT: int = 2_147_483_647  # Maximum signed 32-bit integer for Qt controls


PLAIN_TEXT_EXTENSIONS: frozenset[str] = frozenset({
    ".log", ".txt", ".csv", ".tsv", ".out", ".err",
    ".trace", ".syslog", ".access", ".combined", ".ini",
    ".cfg", ".conf", ".properties",
})


class TextPanel(BaseViewerPanel):
    """Integrated text and hex viewer panel for Universal Viewer."""

    SUPPORTED_EXTENSIONS: frozenset[str] = PLAIN_TEXT_EXTENSIONS
    MAX_HIGHLIGHT_MATCHES: int = 1000
    MAX_SEARCH_MATCHES: int = 100_000

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.SEARCH_OPTIONS | ViewerCapabilities.ZOOM | ViewerCapabilities.EDIT_HANDOFF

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

        # Managed single-shot timer for seamless stream scheduling
        self._stream_timer: QTimer = QTimer(self)
        self._stream_timer.setSingleShot(True)
        self._stream_timer.timeout.connect(self._load_next_stream_chunk)

        # Search matches state
        self._search_matches: list[tuple[int, int]] = []
        self._current_match_index: int = -1

        self._setup_ui()
        self._connect_signals()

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
        self.highlighter.set_theme(ThemeManager.instance().is_dark())
        self._update_extra_selections()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self.highlighter.set_theme(self._is_dark_theme())
            self._update_extra_selections()

    def closeEvent(self, event: Any) -> None:
        self.cleanup()
        super().closeEvent(event)

    @property
    def is_hex_mode(self) -> bool:
        """Return True if hex viewing mode is currently active."""
        return self._hex_mode

    @property
    def _effective_stream_threshold(self) -> int:
        """Return auto-stream threshold (lowered to 2MB in hex mode due to ~5x formatted text expansion)."""
        if self._hex_mode:
            return min(self.auto_stream_threshold, 2 * 1024 * 1024)
        return self.auto_stream_threshold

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

        self._main_layout.addWidget(self.code_viewer, stretch=1)

        # Overlay Loading Label
        self.overlay_label = QLabel(self.code_viewer)
        self.overlay_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.overlay_label.setStyleSheet(
            "background-color: rgba(0, 0, 0, 128); color: white; font-weight: bold;"
        )
        self.overlay_label.hide()

        # 3. Interactive Search Bar (Hidden by default)
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        self._main_layout.addWidget(self.search_bar)

        # 4. Pagination/Chunking Navigation Bar (Visible only when file > auto_stream_threshold)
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

        # 5. Bottom Status Bar
        self.status_bar = ViewerStatusBar(self)
        self._main_layout.addWidget(self.status_bar)

        # 6. Tail Watcher
        self.tail_watcher = FileTailWatcher(self)

    def _connect_signals(self) -> None:
        """Connect all signals between components."""
        # Cursor & Selection tracking
        self.code_viewer.cursorPositionChanged.connect(self._on_cursor_changed)

        # Scrollbar tracking for infinite scroll
        self.code_viewer.verticalScrollBar().valueChanged.connect(self._on_vertical_scroll)

        # Search Bar signals
        self.search_bar.search_text_changed.connect(self._on_search_query_changed)
        self.search_bar.options_changed.connect(self._on_search_options_changed)
        self.search_bar.find_next_requested.connect(self.find_next)
        self.search_bar.find_prev_requested.connect(self.find_prev)
        self.search_bar.closed.connect(self._on_search_closed)

        # Pagination / Chunk navigation
        self.prev_btn.clicked.connect(self._go_prev)
        self.next_btn.clicked.connect(self._go_next)
        self.slider.valueChanged.connect(self._on_slider_changed)
        self.slider.sliderReleased.connect(self._load_current_chunk)

        # Status Bar dynamic encoding switch
        self.status_bar.encoding_changed.connect(self.change_encoding)

        # Tail Watcher signals
        self.tail_watcher.tail_appended.connect(self._on_tail_appended)
        self.tail_watcher.file_truncated.connect(self._on_file_truncated)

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
        if self._hex_mode:
            return offset - (offset % 16)
        if self._detected_encoding:
            unit_size, _ = _wide_codec_unit_info(resolve_codec_name(self._detected_encoding))
            if unit_size > 1:
                return offset - (offset % unit_size)
        return offset

    def _reset_on_load_error(self, message: str) -> None:
        """Retire active work, clear loaded state, and show an error message."""
        self._retire_active_worker()
        if self.tail_watcher.is_tailing:
            self.tail_watcher.stop_tail()
            self.status_bar.set_tail_status(False)
        self._filepath = ""
        self._file_size = 0
        self._stream_eof = True
        self.highlighter.setDocument(None)
        self.nav_widget.hide()
        self.overlay_label.hide()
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
        self.highlighter.set_theme(self._is_dark_theme())
        self._load_generation += 1
        self._stream_timer.stop()
        self._is_loaded = True
        self._filepath = os.path.abspath(filepath)
        self._hex_mode = hex_mode
        self._detected_encoding = encoding
        self._current_offset = 0
        self._loaded_bytes = 0
        self._is_streaming = False
        self._stream_eof = False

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

        # Configure highlighter according to file type & mode
        ext = Path(filepath).suffix.lower()
        if self._hex_mode or ext in PLAIN_TEXT_EXTENSIONS:
            self.highlighter.setDocument(None)
        else:
            self.highlighter.setDocument(self.code_viewer.document())
            self.highlighter.set_language(filepath)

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

        if self._file_size > self._effective_stream_threshold:
            self.nav_widget.show()
        else:
            self.nav_widget.hide()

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

        self._retire_active_worker()

        self._is_streaming = False
        self._stream_eof = False
        self._loaded_bytes = 0
        self._detected_encoding = None
        self._search_matches.clear()
        self._current_match_index = -1
        self.search_bar.clear_search()
        self.search_bar.hide()

        self.code_viewer.clear()
        self._filepath = ""
        self._file_size = 0
        self._current_offset = 0

    def toggle_hex_mode(self, enabled: Optional[bool] = None) -> None:
        """Toggle or set hex viewing mode."""
        if enabled is None:
            self._hex_mode = not self._hex_mode
        else:
            self._hex_mode = enabled

        if self._hex_mode:
            self.highlighter.setDocument(None)
        else:
            ext = Path(self._filepath).suffix.lower() if self._filepath else ""
            if ext in PLAIN_TEXT_EXTENSIONS:
                self.highlighter.setDocument(None)
            else:
                self.highlighter.setDocument(self.code_viewer.document())
                if self._filepath:
                    self.highlighter.set_language(self._filepath)

        self._load_current_chunk()

    def apply_viewer_settings(self, cfg: Any = None) -> None:
        """Apply viewer settings to internal code viewer."""
        self.code_viewer.apply_viewer_settings(cfg)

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
            # If large file and not at EOF, fast-forward view to near end before tailing
            if not self._stream_eof and self._file_size > 500 * 1024:
                self._current_offset = self._align_offset_for_encoding(max(0, self._file_size - 100 * 1024))
                self._sync_slider()
                self._load_current_chunk()
            enc = resolve_codec_name(self._detected_encoding)
            self.tail_watcher.start_tail(self._filepath, initial_offset=self._file_size, encoding=enc)
            self.status_bar.set_tail_status(True)
        else:
            self.tail_watcher.stop_tail()
            self.status_bar.set_tail_status(False)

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
        """Prompt user for a line number and navigate to it."""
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

    def zoom_out(self) -> None:
        """Decrease code viewer font size."""
        self.code_viewer.zoom_out()

    def zoom_reset(self) -> None:
        """Reset code viewer font size to default."""
        self.code_viewer.zoom_reset()

    def reset_zoom(self) -> None:
        self.zoom_reset()

    def retranslate_ui(self) -> None:
        """Re-apply localized strings to child widgets."""
        self.prev_btn.setText(tr("⏪ Prev 1MB"))
        self.next_btn.setText(tr("Next 1MB ⏩"))
        self._update_nav_state()

        self.search_bar.retranslate_ui()
        self.status_bar.retranslate_ui()

    def resizeEvent(self, event: Any) -> None:
        """Handle widget resize event and adjust overlay geometry."""
        super().resizeEvent(event)
        self.overlay_label.resize(self.code_viewer.size())

    # ------------------------------------------------------------------
    # Cursor & Selection Tracking
    # ------------------------------------------------------------------

    def _on_cursor_changed(self) -> None:
        """Update line/col and selection info on status bar when cursor moves."""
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
    # Search Implementation
    # ------------------------------------------------------------------

    def _on_search_query_changed(self, _: str) -> None:
        """Handle search input text modification."""
        self._perform_search()

    def _on_search_options_changed(self, *_: Any) -> None:
        """Handle search option checkbox toggling."""
        self._perform_search()

    def _perform_search(self) -> None:
        """Search current document buffer and highlight all matches."""
        query = self.search_bar.search_text
        if not query:
            self._search_matches.clear()
            self._current_match_index = -1
            self.search_bar.set_match_info(0, 0)
            self._update_extra_selections()
            return

        doc_text = self.code_viewer.toPlainText()
        case_sensitive = self.search_bar.case_sensitive
        whole_word = self.search_bar.whole_word
        is_regex = self.search_bar.is_regex

        matches: list[tuple[int, int]] = []
        regex_error = ""
        try:
            if is_regex:
                flags = 0 if case_sensitive else re.IGNORECASE
                pattern = r"\b(?:" + query + r")\b" if whole_word else query
            else:
                escaped = re.escape(query)
                flags = 0 if case_sensitive else re.IGNORECASE
                pattern = r"\b" + escaped + r"\b" if whole_word else escaped

            regex = re.compile(pattern, flags)
            prev_cp = 0
            u16_pos = 0
            for m in regex.finditer(doc_text):
                ms, me = m.start(), m.end()
                if ms > prev_cp:
                    u16_pos += _utf16_len(doc_text[prev_cp:ms])
                u16_start = u16_pos
                u16_len = _utf16_len(doc_text[ms:me]) if me > ms else 0
                u16_pos += u16_len
                prev_cp = me
                matches.append((u16_start, u16_len))
                if len(matches) >= self.MAX_SEARCH_MATCHES:
                    break
        except re.error as exc:
            matches = []
            regex_error = str(exc)

        self._search_matches = matches
        total_count = len(matches)

        if regex_error:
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
                    self._load_next_stream_chunk()
        else:
            # Pick match closest to current cursor position
            current_pos = self.code_viewer.textCursor().selectionStart()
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
            cursor = self.code_viewer.textCursor()
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            self.code_viewer.setTextCursor(cursor)
            self.code_viewer.centerCursor()

    def _update_extra_selections(self) -> None:
        """Combine current line highlight and search match highlights."""
        extra_selections: list[QTextEdit.ExtraSelection] = []
        is_dark = self._is_dark_theme()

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
        self._search_matches.clear()
        self._current_match_index = -1
        self._update_extra_selections()
        self.code_viewer.setFocus()

    # ------------------------------------------------------------------
    # Tail Watcher Handlers
    # ------------------------------------------------------------------

    def _on_tail_appended(self, chunk: str) -> None:
        """Append streamed text to viewer and scroll to end."""
        cursor = self.code_viewer.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(chunk)
        self.code_viewer.setTextCursor(cursor)
        self.code_viewer.ensureCursorVisible()

        try:
            self._file_size = os.path.getsize(self._filepath)
        except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
            pass
        self.status_bar.update_file_info(self._file_size)

    def _on_file_truncated(self) -> None:
        """Handle file truncation/rotation by reloading from beginning."""
        self._current_offset = 0
        self._load_current_chunk()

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
            hex_mode=self._hex_mode,
            align_lines=not self._hex_mode,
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
            self._hex_mode = True
            self.highlighter.setDocument(None)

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
        self.code_viewer.moveCursor(QTextCursor.MoveOperation.Start)
        self.code_viewer.ensureCursorVisible()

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
        if not self._stream_eof and self._file_size <= self._effective_stream_threshold:
            self._stream_timer.start(10)
        elif not self._stream_eof and self._file_size > self._effective_stream_threshold:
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
        """Detect scroll near bottom to lazily append next chunk (infinite scroll)."""
        if self._stream_eof or self._is_streaming or not self._filepath:
            return
        if self._loaded_bytes >= self.max_stream_limit:
            self.status_bar.show_message(
                tr("⚠️ Stream limit (50MB) reached. Use slider to navigate further."), 4000
            )
            return

        scrollbar = self.code_viewer.verticalScrollBar()
        max_val = scrollbar.maximum()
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
            hex_mode=self._hex_mode,
            align_lines=not self._hex_mode,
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

        # 4. Update status bar progress
        if self._file_size > 0:
            pct = min(100.0, (float(self._current_offset + self._loaded_bytes) / self._file_size) * 100.0)
        else:
            pct = 100.0
        self.status_bar.update_file_info(self._file_size, pct)
        self._sync_slider()

        # 5. If file is <= _effective_stream_threshold, continue auto-streaming sequentially until EOF
        if not self._stream_eof and self._file_size <= self._effective_stream_threshold:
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
        self.code_viewer.setPlainText(safe_tr("[Error reading file: %s]", error_msg))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_hex_dump(data: bytes, start_offset: int = 0) -> str:
    """Return a classic hex dump string for *data*.

    Each line has the format::

        00000000  68 65 6c 6c 6f 20 77 6f  72 6c 64 00 00 00 00 00  hello wo rld.....
    """
    lines: list[str] = []
    for i in range(0, len(data), 16):
        chunk = data[i : i + 16]
        hex_str = " ".join(f"{b:02x}" for b in chunk)
        ascii_str = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
        addr = start_offset + i
        lines.append(f"{addr:08x}  {hex_str:<47}  {ascii_str}")
    return "\n".join(lines)


def _decode_bytes(raw: bytes) -> str:
    """Decode *raw* bytes to a string using encoding auto-detection."""
    if not raw:
        return ""

    codec_name, _ = detect_text_encoding(raw[:65536])
    try:
        return raw.decode(codec_name, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")
