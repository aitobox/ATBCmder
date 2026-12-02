"""Tests for Hex Data Inspector, 8+8/>4GB hex dump, Go to Offset, debounced/stream-continuing
search, tail rotation/auto-pause pill, log-level coloring, syntax selector, and CodeViewerWidget fidelity.
"""
from __future__ import annotations

import os
import struct
from pathlib import Path

import pytest
from PySide6.QtWidgets import QInputDialog

from atbcmder.core.i18n import change_language
from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
from atbcmder.ui.universal_viewer.hex_inspector import (
    FOUR_GIB,
    build_hex_dump,
    hex_address_width,
    inspect_bytes,
    offset_from_hex_line,
    parse_offset_input,
)
from atbcmder.ui.universal_viewer.tail_watcher import FileTailWatcher
from atbcmder.ui.universal_viewer.text_panel import CHUNK_SIZE, TextPanel

TIMEOUT_MS = 8000


# ===========================================================================
# Hex dump formatting, dynamic >4GB address width, offset parsing & inspector
# ===========================================================================


def test_hex_dump_8_plus_8_grouping_and_dynamic_address_width():
    data = bytes(range(16))
    dump_small = build_hex_dump(data, start_offset=0, total_file_size=16)
    assert dump_small.startswith("00000000  00 01 02 03 04 05 06 07  08 09 0a 0b 0c 0d 0e 0f  ")

    assert hex_address_width(FOUR_GIB - 1) == 8
    assert hex_address_width(FOUR_GIB) == 12
    assert hex_address_width(0x1_0000_0000_0000) == 16

    dump_over_4gb = build_hex_dump(data, start_offset=FOUR_GIB, total_file_size=FOUR_GIB + 16)
    assert dump_over_4gb.startswith("000100000000  00 01 02 03 04 05 06 07  08 09 0a 0b 0c 0d 0e 0f  ")


def test_parse_offset_input_hex_and_decimal():
    assert parse_offset_input("0x100", 1024) == 256
    assert parse_offset_input("0X1_000", 10000) == 4096
    assert parse_offset_input("512", 1024) == 512
    assert parse_offset_input("9999", 1024) == 1024  # clamped to max
    assert parse_offset_input("-5", 1024) is None
    assert parse_offset_input("not_a_number", 1024) is None
    assert parse_offset_input("", 1024) is None


def test_offset_from_hex_line_maps_both_hex_groups_and_ascii():
    line = build_hex_dump(b"0123456789ABCDEF", start_offset=0x20, total_file_size=0x40)
    # Address col -> byte 0
    assert offset_from_hex_line(line, 0) == 0x20
    # Byte 0 hex ("30") starts at col 10
    assert offset_from_hex_line(line, 10) == 0x20
    # Byte 7 hex ("37") at col 10 + 7*3 = 31
    assert offset_from_hex_line(line, 31) == 0x27
    # Byte 8 hex ("38") after extra space at col 10 + 25 = 35
    assert offset_from_hex_line(line, 35) == 0x28
    # ASCII column starts at col 10 + 50 = 60 -> byte 0; col 68 -> byte 8
    assert offset_from_hex_line(line, 60) == 0x20
    assert offset_from_hex_line(line, 68) == 0x28


def test_inspect_bytes_decodes_le_types_and_utf8():
    payload = struct.pack("<d", 3.5)  # 8 bytes
    info = inspect_bytes(payload)
    assert info["float64"] == "3.5"
    assert info["uint64"] == str(struct.unpack("<Q", payload)[0])
    assert info["int64"] == str(struct.unpack("<q", payload)[0])
    assert info["uint32"] == str(struct.unpack_from("<I", payload, 0)[0])
    assert info["uint16"] == str(struct.unpack_from("<H", payload, 0)[0])
    assert info["uint8"].startswith(str(payload[0]))

    # Short buffer near EOF shows dashes for wider types
    short_info = inspect_bytes("中".encode("utf-8"))  # 3 bytes
    assert short_info["uint32"] == "—"
    assert short_info["float64"] == "—"
    assert "中" in short_info["utf8"]


# ===========================================================================
# TextPanel Hex UI: hide/restore line numbers, Data Inspector, Go to Offset
# ===========================================================================


def test_hex_mode_hides_line_numbers_shows_inspector_and_goto_offset(
    tmp_path: Path, qtbot, monkeypatch: pytest.MonkeyPatch
):
    raw = bytearray(64)
    struct.pack_into("<I", raw, 32, 0x12345678)
    bin_file = tmp_path / "payload.bin"
    bin_file.write_bytes(bytes(raw))

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    assert panel.code_viewer.line_numbers_visible is True

    panel.load(str(bin_file), hex_mode=True)
    qtbot.waitUntil(lambda: "00000000" in panel.code_viewer.toPlainText(), timeout=TIMEOUT_MS)

    assert panel.code_viewer.line_numbers_visible is False
    assert panel.hex_inspector.isVisible() is True
    assert panel.status_bar.language_btn.isHidden() is True

    # Go to Offset via dialog (hex 0x20 = 32)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("0x20", True))
    panel.goto_line_dialog()  # delegates to goto_offset_dialog in hex mode
    assert panel.hex_inspector.current_values["uint32"] == str(0x12345678)
    assert "0x00000020" in panel.hex_inspector.offset_value_label.text()

    # Switch back to text mode -> line numbers restored, inspector hidden
    panel.toggle_hex_mode(False)
    qtbot.waitUntil(lambda: not panel.is_hex_mode, timeout=TIMEOUT_MS)
    assert panel.code_viewer.line_numbers_visible is True
    assert panel.hex_inspector.isHidden() is True
    assert panel.status_bar.language_btn.isVisible() is True
    panel.cleanup()


# ===========================================================================
# CodeViewerWidget non-destructive setPlainText & config syntax highlighting
# ===========================================================================


def test_code_viewer_set_plain_text_preserves_long_lines_without_newline_injection(qtbot):
    viewer = CodeViewerWidget()
    qtbot.addWidget(viewer)
    long_line = "A" * 5000
    viewer.setPlainText(long_line)
    assert viewer.document().blockCount() == 1
    assert viewer.toPlainText() == long_line


@pytest.mark.parametrize("filename,content", [
    ("app.ini", "[Section]\nkey = value\n"),
    ("settings.cfg", "[core]\ndebug = true\n"),
    ("nginx.conf", "[server]\nport = 8080\n"),
    ("app.properties", "server.port=8080\napp.name=ATBCmder\n"),
])
def test_config_extensions_enable_pygments_highlighting(tmp_path: Path, qtbot, filename: str, content: str):
    path = tmp_path / filename
    path.write_text(content, encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.load(str(path))
    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() != "", timeout=TIMEOUT_MS)

    assert panel.highlighter.document() is panel.code_viewer.document()
    assert panel.highlighter.is_using_pygments is True
    panel.cleanup()


def test_status_bar_syntax_language_override_in_text_panel(tmp_path: Path, qtbot):
    txt_file = tmp_path / "snippet.txt"
    txt_file.write_text("def greet():\n    return 42\n", encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(txt_file))
    qtbot.waitUntil(lambda: "def greet" in panel.code_viewer.toPlainText(), timeout=TIMEOUT_MS)

    # .txt defaults to unhighlighted plain text
    assert panel.highlighter.document() is None

    # User picks Python from status bar language menu
    py_action = next(
        a for a in panel.status_bar.language_menu.actions() if a.data() == "python"
    )
    py_action.trigger()
    assert panel.highlighter.document() is panel.code_viewer.document()
    assert panel.highlighter.current_language in ("python", "py")
    assert "Python" in panel.status_bar.language_btn.text()

    # Switch back to Auto -> restores Plain Text for .txt
    auto_action = next(
        a for a in panel.status_bar.language_menu.actions() if a.data() == "auto"
    )
    auto_action.trigger()
    assert panel.highlighter.document() is None
    panel.cleanup()


# ===========================================================================
# Debounced background search & auto-continue after stream chunk append
# ===========================================================================


def test_debounced_background_search_finds_matches_on_large_buffer(qtbot):
    panel = TextPanel()
    panel._search_sync_threshold = 100
    panel._search_debounce_ms = 20
    qtbot.addWidget(panel)
    panel.show()

    panel.code_viewer.setPlainText(("filler line 12345\n" * 40) + "TARGET_TOKEN\n" + ("filler\n" * 40))
    panel.show_search_bar()
    panel.search_bar.search_text = "TARGET_TOKEN"

    # Debounce timer should be active before worker finishes
    qtbot.waitUntil(lambda: panel.search_bar.match_label.text() == "1/1", timeout=TIMEOUT_MS)
    assert panel.code_viewer.textCursor().selectedText() == "TARGET_TOKEN"
    panel.cleanup()


def test_search_auto_continues_after_stream_chunk_append(tmp_path: Path, qtbot):
    big = tmp_path / "stream_search.txt"
    # Chunk 1 (~1.1 MB) has no needle; chunk 2 has the needle
    chunk1 = ("alpha line 0123456789\n" * ((CHUNK_SIZE // 22) + 200))
    chunk2 = "beta line\nFOUND_IN_SECOND_CHUNK\nend line\n"
    big.write_text(chunk1 + chunk2, encoding="utf-8")

    panel = TextPanel()
    panel.auto_stream_threshold = 100  # keep chunk 2 unloaded initially
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(big))
    qtbot.waitUntil(lambda: len(panel.code_viewer.toPlainText()) > 500_000, timeout=TIMEOUT_MS)
    assert not panel._stream_eof

    panel.show_search_bar()
    panel.search_bar.search_input.blockSignals(True)
    panel.search_bar.search_input.setText("FOUND_IN_SECOND_CHUNK")
    panel.search_bar.search_input.blockSignals(False)
    panel._perform_search()

    # Should automatically load chunk 2 and resume search until matched
    qtbot.waitUntil(
        lambda: panel.search_bar.match_label.text() == "1/1"
        and panel.code_viewer.textCursor().selectedText() == "FOUND_IN_SECOND_CHUNK",
        timeout=TIMEOUT_MS,
    )
    panel.cleanup()


# ===========================================================================
# Tail watcher rotation detection, auto-pause pill & log-level coloring
# ===========================================================================


def test_tail_watcher_detects_inode_rotation_even_when_new_file_is_larger(tmp_path: Path, qtbot):
    log_path = tmp_path / "service.log"
    log_path.write_text("old line 1\n", encoding="utf-8")

    watcher = FileTailWatcher()
    watcher.start_tail(str(log_path), initial_offset=os.path.getsize(log_path), encoding="utf-8")

    rotated_path = tmp_path / "service.log.1"
    os.rename(log_path, rotated_path)
    # Create brand-new inode that is LARGER than the old offset
    log_path.write_text("rotated brand new log content larger than previous file\n", encoding="utf-8")

    with qtbot.waitSignal(watcher.file_rotated, timeout=2000):
        watcher.poll_now()

    assert watcher.current_offset == 0
    with qtbot.waitSignal(watcher.tail_appended, timeout=2000) as blocker:
        watcher.poll_now()
    assert "rotated brand new log content" in blocker.args[0]
    watcher.stop_tail()


def test_tail_auto_pause_pill_and_log_level_coloring(tmp_path: Path, qtbot):
    log_file = tmp_path / "app.log"
    lines = [
        f"2026-12-02 10:00:{i:02d} {'ERROR' if i % 4 == 0 else ('WARN' if i % 4 == 1 else ('INFO' if i % 4 == 2 else 'DEBUG'))} message {i}\n"
        for i in range(80)
    ]
    log_file.write_text("".join(lines), encoding="utf-8")

    panel = TextPanel()
    panel.resize(700, 300)
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(log_file))
    qtbot.waitUntil(lambda: "message 79" in panel.code_viewer.toPlainText(), timeout=TIMEOUT_MS)

    # Log-level coloring should produce multiple ExtraSelections beyond current-line highlight
    assert len(panel.code_viewer.extraSelections()) > 1

    panel.toggle_tail_mode(True)
    sb = panel.code_viewer.verticalScrollBar()
    qtbot.waitUntil(lambda: sb.maximum() > 0, timeout=2000)

    # Move to bottom first, then simulate user scrolling up away from bottom
    panel.resume_tail()
    assert panel.tail_pause_pill.isHidden() is True
    sb.setValue(0)
    assert panel._tail_paused is True
    assert panel.tail_pause_pill.isVisible() is True

    # Appending new log lines while paused does NOT yank scroll back to bottom
    with open(log_file, "a", encoding="utf-8") as fh:
        fh.write("2026-12-02 10:05:00 ERROR paused append\n")
    panel.tail_watcher.poll_now()
    qtbot.waitUntil(lambda: "paused append" in panel.code_viewer.toPlainText(), timeout=TIMEOUT_MS)
    assert sb.value() == 0

    # Clicking pill resumes tail and jumps to bottom
    panel.tail_pause_pill.click()
    assert panel._tail_paused is False
    assert panel.tail_pause_pill.isHidden() is True
    assert sb.value() == sb.maximum()

    # Verify zh_CN translation runs cleanly
    try:
        change_language("zh_CN")
        panel.retranslate_ui()
        assert "恢复" in panel.tail_pause_pill.text()
    finally:
        change_language("en")
        panel.cleanup()
