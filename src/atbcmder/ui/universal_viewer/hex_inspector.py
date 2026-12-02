"""Hex dump formatting, offset navigation helpers, and Hex Data Inspector widget."""
from __future__ import annotations

import re
import struct
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from ...core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import font_px, insets, space

FOUR_GIB: int = 0x1_0000_0000
_TWELVE_HEX_LIMIT: int = 0x1_0000_0000_0000

_HEX_LINE_ADDR_RE = re.compile(r"^([0-9a-fA-F]{8,16})  ")


def hex_address_width(max_offset: int) -> int:
    """Return hex address digit width: 8 for <4 GiB, 12 for <256 TiB, else 16."""
    if max_offset < FOUR_GIB:
        return 8
    if max_offset < _TWELVE_HEX_LIMIT:
        return 12
    return 16


def build_hex_dump(
    data: bytes,
    start_offset: int = 0,
    total_file_size: int = 0,
) -> str:
    """Return a formatted hex dump with 8+8 byte grouping and dynamic address width.

    Example line (<4 GiB)::

        00000000  68 65 6c 6c 6f 20 77 6f  72 6c 64 00 00 00 00 00  hello world.....
    """
    if not data:
        return ""

    max_addr = max(total_file_size, start_offset + len(data))
    addr_width = hex_address_width(max_addr)

    lines: list[str] = []
    for i in range(0, len(data), 16):
        chunk = data[i : i + 16]
        left = " ".join(f"{b:02x}" for b in chunk[:8])
        right = " ".join(f"{b:02x}" for b in chunk[8:16])
        hex_part = f"{left}  {right}" if right else left
        ascii_str = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
        addr = start_offset + i
        lines.append(f"{addr:0{addr_width}x}  {hex_part:<48}  {ascii_str}")
    return "\n".join(lines)


def parse_offset_input(raw: str, max_offset: int) -> Optional[int]:
    """Parse a hex (``0x...``) or decimal offset string within ``[0, max_offset]``."""
    text = (raw or "").strip().replace("_", "").replace(" ", "")
    if not text:
        return None

    try:
        if text.lower().startswith("0x"):
            value = int(text, 16)
        elif text.startswith("$"):
            value = int(text[1:], 16)
        else:
            value = int(text, 10)
    except ValueError:
        return None

    if value < 0:
        return None
    if max_offset >= 0 and value > max_offset:
        return max_offset
    return value


def offset_from_hex_line(line_text: str, col_in_line: int) -> Optional[int]:
    """Map a hex-dump line and column position to an exact byte offset."""
    match = _HEX_LINE_ADDR_RE.match(line_text)
    if not match:
        return None

    base_addr = int(match.group(1), 16)
    hex_start = match.end()  # After "<addr>  "
    # Hex section layout (48 chars wide):
    #   Bytes 0..7:  col - hex_start in [0..22]   (3 chars per byte: "xx ")
    #   Extra gap:   col - hex_start == 23..24
    #   Bytes 8..15: col - hex_start in [25..47]  (3 chars per byte)
    #   Separator:   col - hex_start in [48..49]
    #   ASCII:       col - hex_start in [50..65]
    rel = col_in_line - hex_start
    if rel < 0:
        return base_addr
    if rel < 24:
        byte_idx = min(7, rel // 3)
        return base_addr + byte_idx
    if rel < 49:
        byte_idx = 8 + min(7, max(0, rel - 25) // 3)
        return base_addr + byte_idx
    if rel >= 50:
        byte_idx = min(15, rel - 50)
        return base_addr + byte_idx
    return base_addr


def _format_utf8_preview(raw: bytes) -> str:
    """Decode the leading UTF-8 codepoint(s) from *raw* for inspector display."""
    if not raw:
        return "—"
    for n in (1, 2, 3, 4):
        if len(raw) < n:
            break
        try:
            ch = raw[:n].decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            continue
        code = ord(ch)
        if code < 32 or code == 127:
            return f"U+{code:04X} ({repr(ch)})"
        return f"'{ch}' (U+{code:04X})"
    return f"0x{raw[0]:02X} (invalid UTF-8)"


def inspect_bytes(raw: bytes) -> dict[str, str]:
    """Decode little-endian integer, float, and UTF-8 interpretations of *raw*."""
    dash = "—"
    out: dict[str, str] = {
        "uint8": dash,
        "int8": dash,
        "uint16": dash,
        "int16": dash,
        "uint32": dash,
        "int32": dash,
        "uint64": dash,
        "int64": dash,
        "float32": dash,
        "float64": dash,
        "utf8": _format_utf8_preview(raw),
    }
    n = len(raw)
    if n >= 1:
        (u8,) = struct.unpack_from("<B", raw, 0)
        (i8,) = struct.unpack_from("<b", raw, 0)
        out["uint8"] = f"{u8} (0x{u8:02X})"
        out["int8"] = str(i8)
    if n >= 2:
        (u16,) = struct.unpack_from("<H", raw, 0)
        (i16,) = struct.unpack_from("<h", raw, 0)
        out["uint16"] = str(u16)
        out["int16"] = str(i16)
    if n >= 4:
        (u32,) = struct.unpack_from("<I", raw, 0)
        (i32,) = struct.unpack_from("<i", raw, 0)
        (f32,) = struct.unpack_from("<f", raw, 0)
        out["uint32"] = str(u32)
        out["int32"] = str(i32)
        out["float32"] = f"{f32:.6g}"
    if n >= 8:
        (u64,) = struct.unpack_from("<Q", raw, 0)
        (i64,) = struct.unpack_from("<q", raw, 0)
        (f64,) = struct.unpack_from("<d", raw, 0)
        out["uint64"] = str(u64)
        out["int64"] = str(i64)
        out["float64"] = f"{f64:.10g}"
    return out


class HexDataInspector(QFrame):
    """Compact footer widget inspecting typed binary values at the current hex cursor."""

    goto_offset_requested = Signal()

    _FIELDS: tuple[tuple[str, str], ...] = (
        ("uint8", "uint8"),
        ("int8", "int8"),
        ("uint16", "uint16 LE"),
        ("int16", "int16 LE"),
        ("uint32", "uint32 LE"),
        ("int32", "int32 LE"),
        ("uint64", "uint64 LE"),
        ("int64", "int64 LE"),
        ("float32", "float32 LE"),
        ("float64", "float64 LE"),
        ("utf8", "UTF-8"),
    )

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("HexDataInspector")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._last_offset: Optional[int] = None
        self._last_values: dict[str, str] = {}
        self._value_labels: dict[str, QLabel] = {}
        self._key_labels: dict[str, QLabel] = {}

        self._setup_ui()
        self.retranslate_ui()
        self.apply_theme(False)

    def _setup_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(*insets("md", "xs"))
        outer.setSpacing(space("md"))

        left = QWidget(self)
        left_layout = QHBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(space("sm"))

        self.offset_title_label = QLabel(left)
        self.offset_title_label.setObjectName("HexInspectorTitle")
        left_layout.addWidget(self.offset_title_label)

        self.offset_value_label = QLabel("—", left)
        self.offset_value_label.setObjectName("HexInspectorOffset")
        self.offset_value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        left_layout.addWidget(self.offset_value_label)

        self.btn_goto_offset = QPushButton(left)
        self.btn_goto_offset.setObjectName("HexGotoOffsetButton")
        self.btn_goto_offset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_goto_offset.clicked.connect(self.goto_offset_requested.emit)
        left_layout.addWidget(self.btn_goto_offset)

        outer.addWidget(left)

        grid_host = QWidget(self)
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(space("md"))
        grid.setVerticalSpacing(2)

        for idx, (key, label_text) in enumerate(self._FIELDS):
            row = idx // 6
            col = (idx % 6) * 2
            k_lbl = QLabel(f"{label_text}:", grid_host)
            k_lbl.setObjectName("HexInspectorKey")
            v_lbl = QLabel("—", grid_host)
            v_lbl.setObjectName("HexInspectorVal")
            v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(k_lbl, row, col)
            grid.addWidget(v_lbl, row, col + 1)
            self._key_labels[key] = k_lbl
            self._value_labels[key] = v_lbl

        outer.addWidget(grid_host, stretch=1)

    @property
    def current_values(self) -> dict[str, str]:
        """Return the last inspected field map."""
        return dict(self._last_values)

    def inspect_offset(self, offset: int, raw: bytes) -> dict[str, str]:
        """Update displayed inspector fields for *offset* and *raw* bytes."""
        self._last_offset = offset
        values = inspect_bytes(raw)
        self._last_values = values

        width = hex_address_width(offset)
        self.offset_value_label.setText(f"0x{offset:0{width}X} ({offset})")
        for key, lbl in self._value_labels.items():
            lbl.setText(values.get(key, "—"))
        return values

    def clear(self) -> None:
        """Reset all inspector readouts."""
        self._last_offset = None
        self._last_values.clear()
        self.offset_value_label.setText("—")
        for lbl in self._value_labels.values():
            lbl.setText("—")

    def apply_theme(self, is_dark: bool) -> None:
        """Apply light or dark styling."""
        if is_dark:
            bg, border = "#1e2228", "#3a3d42"
            key_fg, val_fg, accent_fg = "#9da7b3", "#e6edf3", "#58a6ff"
            btn_bg, btn_border = "#2d333b", "#444c56"
        else:
            bg, border = "#f6f8fa", "#d0d7de"
            key_fg, val_fg, accent_fg = "#57606a", "#1f2328", "#0969da"
            btn_bg, btn_border = "#ffffff", "#d0d7de"

        fs = font_px("caption")
        self.setStyleSheet(
            f"QFrame#HexDataInspector {{ background-color: {bg}; border-top: 1px solid {border}; }}"
            f"QLabel#HexInspectorTitle {{ color: {key_fg}; font-size: {fs}px; font-weight: 600; background: transparent; }}"
            f"QLabel#HexInspectorOffset {{ color: {accent_fg}; font-size: {fs}px; font-weight: 600; font-family: Menlo, Monaco, Consolas, monospace; background: transparent; }}"
            f"QLabel#HexInspectorKey {{ color: {key_fg}; font-size: {fs}px; background: transparent; }}"
            f"QLabel#HexInspectorVal {{ color: {val_fg}; font-size: {fs}px; font-family: Menlo, Monaco, Consolas, monospace; background: transparent; }}"
            f"QPushButton#HexGotoOffsetButton {{ background-color: {btn_bg}; color: {val_fg}; border: 1px solid {btn_border}; border-radius: 4px; padding: 2px 8px; font-size: {fs}px; }}"
        )

    def retranslate_ui(self) -> None:
        """Update localized labels and tooltips."""
        self.offset_title_label.setText(tr("Data Inspector:"))
        self.btn_goto_offset.setText(tr("Go to Offset…"))
        self.btn_goto_offset.setToolTip(
            safe_tr("Jump to a byte offset in hex (0x...) or decimal")
        )
