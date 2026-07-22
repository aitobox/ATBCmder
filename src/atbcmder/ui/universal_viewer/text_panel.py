"""
TextPanel — plain-text and hex viewer panel for the Universal Viewer.

Migrates text/hex display logic from ``atbcmder/ui/viewer.py`` into the new
universal viewer panel architecture.  Uses ``chardet`` for encoding detection
and reuses :class:`~atbcmder.ui.highlighter.CodeHighlighter` for syntax
highlighting.

Supports chunked streaming of massive files (up to 5GB+) by splitting them
into 10MB pages and providing a slider/navigation bar.
"""
from __future__ import annotations

import os

import chardet
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QPlainTextEdit, QSlider, QPushButton, QLabel, QWidget
)

from .base_panel import BaseViewerPanel
from atbcmder.ui.highlighter import CodeHighlighter

# Files larger than this limit are chunked/streamed.
# 1MB is a safe limit to prevent QPlainTextEdit from freezing on massive blocks.
MAX_TEXT_SIZE: int = 1 * 1024 * 1024  # 1 MB


class TextPanel(BaseViewerPanel):
    """Viewer panel for plain text files (with optional hex mode)."""

    SUPPORTED_EXTENSIONS: frozenset[str] = frozenset()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._filepath: str = ""
        self._file_size: int = 0
        self._current_offset: int = 0
        self._hex_mode: bool = False

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)

        self.text_edit = QPlainTextEdit(self)
        self.text_edit.setReadOnly(True)
        # Use a fixed-pitch font for consistent hex-mode rendering.
        font = self.text_edit.font()
        font.setFixedPitch(True)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.text_edit.setFont(font)
        # Disable line wrapping to prevent O(N^2) layout freezes on long binary lines
        self.text_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        self.highlighter = CodeHighlighter(self.text_edit.document())

        self.layout.addWidget(self.text_edit)

        # Pagination/Chunking Navigation Bar
        self.nav_widget = QWidget(self)
        self.nav_layout = QHBoxLayout(self.nav_widget)
        self.nav_layout.setContentsMargins(5, 5, 5, 5)

        self.prev_btn = QPushButton(self.tr("⏪ Prev 1MB"))
        self.prev_btn.clicked.connect(self._go_prev)
        
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.valueChanged.connect(self._on_slider_changed)
        self.slider.sliderReleased.connect(self._load_current_chunk)
        
        self.next_btn = QPushButton(self.tr("Next 1MB ⏩"))
        self.next_btn.clicked.connect(self._go_next)
        
        self.offset_label = QLabel(self.tr("Offset: 0"))

        self.nav_layout.addWidget(self.prev_btn)
        self.nav_layout.addWidget(self.slider)
        self.nav_layout.addWidget(self.next_btn)
        self.nav_layout.addWidget(self.offset_label)
        
        self.nav_widget.hide()
        self.layout.addWidget(self.nav_widget)

    # ------------------------------------------------------------------
    # BaseViewerPanel interface
    # ------------------------------------------------------------------

    def load(self, filepath: str, hex_mode: bool = False) -> None:  # type: ignore[override]
        """Load *filepath* and display its content."""
        self._filepath = filepath
        self._hex_mode = hex_mode
        self._current_offset = 0

        try:
            self._file_size = os.path.getsize(filepath)
        except OSError as exc:
            self.text_edit.setPlainText(f"[Error reading file size: {exc}]")
            return

        if self._file_size > MAX_TEXT_SIZE:
            self.nav_widget.show()
            self.slider.blockSignals(True)
            self.slider.setRange(0, self._file_size)
            self.slider.setValue(0)
            self.slider.blockSignals(False)
            self._update_nav_state()
        else:
            self.nav_widget.hide()

        self._load_current_chunk()

    def cleanup(self) -> None:
        self.text_edit.clear()
        self._filepath = ""
        self._file_size = 0
        self._current_offset = 0

    # ------------------------------------------------------------------
    # Chunking / Streaming Logic
    # ------------------------------------------------------------------

    def _go_prev(self):
        self._current_offset = max(0, self._current_offset - MAX_TEXT_SIZE)
        self._sync_slider()
        self._load_current_chunk()

    def _go_next(self):
        if self._current_offset + MAX_TEXT_SIZE < self._file_size:
            self._current_offset += MAX_TEXT_SIZE
            self._sync_slider()
            self._load_current_chunk()

    def _on_slider_changed(self, value: int):
        self._current_offset = value
        self._update_nav_state()

    def _sync_slider(self):
        self.slider.blockSignals(True)
        self.slider.setValue(self._current_offset)
        self.slider.blockSignals(False)
        self._update_nav_state()

    def _update_nav_state(self):
        mb_offset = self._current_offset / (1024 * 1024)
        mb_total = self._file_size / (1024 * 1024)
        self.offset_label.setText(f"Offset: {mb_offset:.1f} MB / {mb_total:.1f} MB")
        self.prev_btn.setEnabled(self._current_offset > 0)
        self.next_btn.setEnabled(self._current_offset + MAX_TEXT_SIZE < self._file_size)

    def _load_current_chunk(self):
        if not self._filepath:
            return
            
        offset = self._current_offset
        if self._hex_mode:
            offset = offset - (offset % 16)

        try:
            with open(self._filepath, "rb") as fh:
                fh.seek(offset)
                raw = fh.read(MAX_TEXT_SIZE)
        except OSError as exc:
            self.text_edit.setPlainText(f"[Error reading chunk: {exc}]")
            return

        # Auto-detect binary data to prevent massive single-line freezes in text layout
        # and disable the syntax highlighter which chokes on binary data.
        if b'\x00' in raw:
            self._hex_mode = True
            if self.highlighter:
                self.highlighter.setDocument(None)

        if self._hex_mode:
            content = _build_hex_dump(raw, start_offset=offset)
        else:
            content = _decode_bytes(raw)
            # Break up incredibly long lines that crash Qt's text engine
            if len(content) > 10000 and content.find('\n') == -1:
                content = '\n'.join(content[i:i+500] for i in range(0, len(content), 500))
            
        if self._file_size > MAX_TEXT_SIZE:
            header = f"--- [CHUNK PREVIEW: {offset} - {offset + len(raw)} bytes] ---\n\n"
            content = header + content

        self.text_edit.setPlainText(content)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_hex_dump(data: bytes, start_offset: int = 0) -> str:
    """Return a classic hex dump string for *data*.

    Each line has the format::

        00000000  68 65 6c 6c 6f 20 77 6f  72 6c 64 00 00 00 00 00  hello wo rld.....

    Args:
        data: Raw bytes to render.
        start_offset: The absolute offset in the file for the address column.

    Returns:
        Multi-line hex dump string.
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
    """Decode *raw* bytes to a string using chardet for encoding detection.

    Falls back to UTF-8 with replacement on any error.

    Args:
        raw: Raw file bytes.

    Returns:
        Decoded text string.
    """
    if not raw:
        return ""

    # We sample just the first 64KB for chardet.
    sample = raw[:65536]
    try:
        detected = chardet.detect(sample)
        encoding: str = detected.get("encoding") or "utf-8"
    except Exception:
        # Nuitka packaged apps may fail to load chardet models in App Store sandbox
        encoding = "utf-8"

    try:
        return raw.decode(encoding, errors="replace")
    except LookupError:
        # fallback if chardet gives an unknown encoding string
        return raw.decode("utf-8", errors="replace")
