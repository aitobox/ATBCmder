"""Hex view of files of any size, log filters, white space marks, bookmarks and sections."""
from __future__ import annotations

import io
import json
import struct
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer import byte_search
from atbcmder.ui.universal_viewer.byte_search import byte_pattern, find_bytes, quick_needle
from atbcmder.ui.universal_viewer.hex_view import BLOCK_BYTES, MAX_BLOCKS
from atbcmder.ui.universal_viewer.log_levels import line_level, looks_like_log
from atbcmder.ui.universal_viewer.text_panel import TextPanel

GB = 1024 ** 3


def make_panel(qtbot: QtBot) -> TextPanel:
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.resize(800, 500)
    panel.show()
    return panel


def load(qtbot: QtBot, panel: TextPanel, path: Path, *, hex_mode: bool = False) -> None:
    panel.load(str(path), hex_mode=hex_mode)
    qtbot.waitUntil(lambda: not panel.is_loading, timeout=5000)
    qtbot.waitUntil(lambda: not panel.log_bar.is_working, timeout=5000)


@pytest.fixture
def huge_file(tmp_path: Path) -> Path:
    """Six sparse gigabytes with a few bytes at the end."""
    path = tmp_path / "huge.bin"
    with open(path, "wb") as stream:
        stream.write(bytes(range(256)))
        stream.seek(6 * GB)
        stream.write(struct.pack("<I", 0x12345678) + b"Needle" + bytes(6))
    return path


# -- hex view -----------------------------------------------------------------


def test_multi_gigabyte_file_is_read_only_where_it_is_shown(qtbot: QtBot, huge_file: Path) -> None:
    panel = make_panel(qtbot)
    load(qtbot, panel, huge_file, hex_mode=True)
    assert panel.hex_view.visible_text().startswith("000000000000  00 01 02")

    assert panel.goto_offset(6 * GB)
    qtbot.waitUntil(lambda: panel.hex_inspector.current_values.get("uint32") == str(0x12345678), timeout=5000)
    assert "000180000000  78 56 34 12 4e 65 65 64" in panel.hex_view.visible_text()
    assert "6,442,450,944" in panel.status_bar.pos_label.text()

    for step in range(0, 3 * GB, GB // 64):
        panel.hex_view.go_to(step)
        panel.hex_view.visible_text()
        qtbot.waitUntil(lambda: not panel.hex_view.is_loading, timeout=5000)
    assert panel.hex_view.cached_bytes <= MAX_BLOCKS * BLOCK_BYTES
    panel.cleanup()
    assert panel.hex_view.cached_bytes == 0


def test_scroll_bar_reaches_the_last_row_of_a_huge_file(qtbot: QtBot, huge_file: Path) -> None:
    panel = make_panel(qtbot)
    load(qtbot, panel, huge_file, hex_mode=True)
    bar = panel.hex_view.verticalScrollBar()
    bar.setValue(bar.maximum())
    qtbot.waitUntil(lambda: "Needle" in panel.hex_view.visible_text(), timeout=5000)
    panel.cleanup()


def test_hex_keys_move_and_select_and_copy(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "small.bin"
    path.write_bytes(bytes(range(64)))
    panel = make_panel(qtbot)
    load(qtbot, panel, path, hex_mode=True)
    view = panel.hex_view
    qtbot.waitUntil(lambda: bool(view.visible_text()), timeout=5000)
    for key, offset in ((Qt.Key.Key_Right, 1), (Qt.Key.Key_Down, 17), (Qt.Key.Key_End, 31), (Qt.Key.Key_Home, 16)):
        QTest.keyClick(view, key)
        assert view.cursor_offset == offset
    QTest.keyClick(view, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(view, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert view.selected_range() == (16, 3)
    assert not panel.status_bar.sel_label.isHidden()
    view.copy_hex()
    assert QApplication.clipboard().text() == "10 11 12"
    panel.cleanup()


def test_hex_search_covers_the_whole_file(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "data.bin"
    path.write_bytes(bytes(3_000_000) + b"Needle" + bytes(10) + b"\x4d\x5a\x90")
    panel = make_panel(qtbot)
    load(qtbot, panel, path, hex_mode=True)
    panel.show_search_bar()
    for query, offset, length in (("needle", 3_000_000, 6), ("0x4D5A90", 3_000_016, 3), ("4d 5a", 3_000_016, 2)):
        panel.search_bar.search_text = query
        qtbot.waitUntil(lambda o=offset, n=length: panel.hex_view.selected_range() == (o, n), timeout=5000)
    panel.search_bar.search_text = "missing"
    qtbot.waitUntil(lambda: panel.search_bar.has_no_match, timeout=5000)
    panel.cleanup()


@pytest.mark.parametrize("chunk", [9, 16, 33])
def test_matches_across_chunk_borders_are_found_once(monkeypatch: pytest.MonkeyPatch, chunk: int) -> None:
    monkeypatch.setattr(byte_search, "CHUNK_BYTES", chunk)
    monkeypatch.setattr(byte_search, "OVERLAP_BYTES", 8)
    data = b"xxabaXababaxx aba" * 9
    pattern = byte_pattern("aba")
    expected = [(match.start(), 3) for match in pattern.finditer(data)]
    assert find_bytes(io.BytesIO(data), pattern, limit=1000, needle=quick_needle("ABA")) == expected
    whole = byte_pattern("aba", whole_word=True)
    assert find_bytes(io.BytesIO(data), whole, limit=1000) == [(m.start(), 3) for m in whole.finditer(data)]


def test_leaving_hex_mode_shows_the_text_again(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("first\nsecond\n", encoding="utf-8")
    panel = make_panel(qtbot)
    load(qtbot, panel, path)
    panel.toggle_hex_mode(True)
    qtbot.waitUntil(lambda: "first.second." in panel.hex_view.visible_text(), timeout=5000)
    assert panel.code_viewer.isHidden()
    panel.toggle_hex_mode(False)
    qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() == "first\nsecond\n", timeout=5000)
    assert panel.hex_view.isHidden()
    panel.cleanup()


def test_unreadable_file_shows_its_error_in_the_hex_view(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "gone.bin"
    path.write_bytes(bytes(200_000))
    panel = make_panel(qtbot)
    load(qtbot, panel, path, hex_mode=True)
    path.unlink()
    panel.goto_offset(190_000)
    qtbot.waitUntil(lambda: bool(panel.hex_view.error), timeout=5000)
    assert panel.hex_view.visible_text() == ""
    panel.cleanup()


# -- logs ---------------------------------------------------------------------


@pytest.mark.parametrize(("line", "level"), [
    ("2026-11-03T10:00:00Z ERROR cannot open", "ERROR"),
    ('{"ts": 1, "level": "warning", "msg": "error rate fine"}', "WARN"),
    ('{"level":50,"msg":"pino"}', "ERROR"),
    ("time=1 level=debug msg=x", "DEBUG"),
    ("Nov  3 10:00:00 host kernel: [error] bad", "ERROR"),
    ("  File \"a.py\", line 3", None),
    ("an error in lower case prose", None),
])
def test_severity_of_a_line(line: str, level: str | None) -> None:
    assert line_level(line) == level


def test_source_code_and_prose_are_not_logs() -> None:
    assert not looks_like_log(["import logging", "log.ERROR", "INFO = 1", "ERROR = 2", "def f():", "    pass"])
    assert not looks_like_log(["WARNING: read this first.", "", "The INFO page tells more.", "Enjoy.", "Bye."])


@pytest.fixture
def log_file(tmp_path: Path) -> Path:
    lines = []
    for number in range(40):
        lines.append(f"2026-11-03T10:00:{number:02d}Z {['INFO', 'WARN', 'ERROR', 'DEBUG'][number % 4]} job {number}")
        if number % 4 == 2:
            lines.append("  File \"job.py\", line 7")
    path = tmp_path / "service.txt"  # recognised by its content
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def visible_lines(panel: TextPanel) -> list[str]:
    block, found = panel.code_viewer.document().begin(), []
    while block.isValid():
        if block.isVisible():
            found.append(block.text())
        block = block.next()
    return found


def test_log_levels_are_counted_and_filtered(qtbot: QtBot, log_file: Path) -> None:
    panel = make_panel(qtbot)
    load(qtbot, panel, log_file)
    assert not panel.log_bar.isHidden()
    assert panel.log_bar.counts == {"ERROR": 10, "WARN": 10, "INFO": 10, "DEBUG": 10}

    for level in ("INFO", "WARN", "DEBUG"):
        panel.log_bar.chips[level].setChecked(False)
    qtbot.waitUntil(lambda: not panel.log_bar.is_working, timeout=5000)
    shown = visible_lines(panel)
    assert len(shown) == 20  # each error keeps the line below it
    assert all("ERROR" in line or "job.py" in line for line in shown)

    panel.search_bar.search_text = "job 21"  # a hidden line that a search finds is shown
    assert any("job 21" in line for line in visible_lines(panel))
    panel.cleanup()


def test_appended_lines_are_counted_once(qtbot: QtBot, log_file: Path) -> None:
    panel = make_panel(qtbot)
    load(qtbot, panel, log_file)
    panel.log_bar.chips["DEBUG"].setChecked(False)
    panel._on_tail_appended("\n2026-11-03T10:01:00Z ERR")
    qtbot.waitUntil(lambda: not panel.log_bar.is_working, timeout=5000)
    panel._on_tail_appended("OR late\n2026-11-03T10:01:01Z DEBUG hidden")
    qtbot.waitUntil(lambda: not panel.log_bar.is_working, timeout=5000)
    assert panel.log_bar.counts == {"ERROR": 11, "WARN": 10, "INFO": 10, "DEBUG": 11}
    assert "hidden" not in "\n".join(visible_lines(panel))
    panel.cleanup()


def test_the_next_file_starts_without_the_filter(qtbot: QtBot, log_file: Path, tmp_path: Path) -> None:
    panel = make_panel(qtbot)
    load(qtbot, panel, log_file)
    panel.log_bar.chips["INFO"].setChecked(False)
    other = tmp_path / "plain.txt"
    other.write_text("just\nsome\ntext\n", encoding="utf-8")
    load(qtbot, panel, other)
    assert panel.log_bar.isHidden()
    assert visible_lines(panel) == ["just", "some", "text", ""]
    load(qtbot, panel, log_file)
    assert all(chip.isChecked() for chip in panel.log_bar.chips.values())
    panel.cleanup()


def test_json_log_is_recognised(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "svc.log"
    path.write_text("\n".join(json.dumps({"level": level, "msg": "x"}) for level in ("info", "error", "info")),
                    encoding="utf-8")
    panel = make_panel(qtbot)
    load(qtbot, panel, path)
    assert panel.log_bar.counts == {"ERROR": 1, "WARN": 0, "INFO": 2, "DEBUG": 0}
    panel.cleanup()


# -- white space, bookmarks and sections --------------------------------------


def test_white_space_marks_can_be_switched(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_text("a \tb\n", encoding="utf-8")
    panel = make_panel(qtbot)
    load(qtbot, panel, path)
    panel.code_viewer.setFocus()
    QTest.keyClick(panel.code_viewer, Qt.Key.Key_I, Qt.KeyboardModifier.AltModifier)
    assert panel.code_viewer.whitespace_visible
    load(qtbot, panel, path)
    assert panel.code_viewer.whitespace_visible
    QTest.keyClick(panel.code_viewer, Qt.Key.Key_I, Qt.KeyboardModifier.AltModifier)
    assert not panel.code_viewer.whitespace_visible
    panel.cleanup()


def test_bookmarks_cycle_and_survive_hex_mode(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_text("\n".join(f"line {n}" for n in range(30)), encoding="utf-8")
    panel = make_panel(qtbot)
    load(qtbot, panel, path)
    viewer = panel.code_viewer
    for line in (3, 20):
        viewer.goto_line(line)
        panel.toggle_bookmark()

    def go(step: int) -> int:
        panel.go_to_bookmark(step)
        return viewer.textCursor().blockNumber() + 1

    assert [go(1), go(1), go(-1)] == [3, 20, 3]
    panel.toggle_hex_mode(True)
    panel.toggle_hex_mode(False)
    qtbot.waitUntil(lambda: "line 29" in viewer.toPlainText(), timeout=5000)
    assert go(1) == 3
    panel.toggle_bookmark()
    assert go(1) == 20
    load(qtbot, panel, path)
    panel.go_to_bookmark(1)
    assert viewer.textCursor().blockNumber() == 0  # another load starts without bookmarks
    panel.cleanup()


def test_sections_of_source_files_and_logs(qtbot: QtBot, tmp_path: Path, log_file: Path) -> None:
    path = tmp_path / "code.py"
    path.write_text("import os\nX = 1\n\ndef one():\n    pass\n\nclass Two:\n    def three(self):\n        pass\n",
                    encoding="utf-8")
    panel = make_panel(qtbot)

    def walk(step: int, count: int) -> list[int]:
        lines = []
        for _ in range(count):
            panel.go_to_section(step)
            lines.append(panel.code_viewer.textCursor().blockNumber() + 1)
        return lines

    load(qtbot, panel, path)
    assert walk(1, 4) == [4, 7, 8, 8]
    assert walk(-1, 3) == [7, 4, 1]
    load(qtbot, panel, log_file)
    assert walk(1, 3) == [2, 3, 7]  # each warning and error
    panel.cleanup()
