"""Regression tests for #232: editor and diff viewer must not corrupt files on save."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.differ import TextDiffer
from atbcmder.ui.diff_viewer import DiffViewerDialog
from atbcmder.ui.editor import window as editor_window
from atbcmder.ui.editor.window import EditorWindow

_YES = QMessageBox.StandardButton.Yes
_NO = QMessageBox.StandardButton.No


def _editor(qtbot, path: Path) -> EditorWindow:
    win = EditorWindow(str(path))
    qtbot.addWidget(win)
    return win


# --- Editor: strict decode -------------------------------------------------

def test_invalid_bytes_open_read_only_and_save_is_refused(tmp_path: Path, qtbot) -> None:
    original = b"a" * 70000 + b"\nbad \xff\xfe byte\n"  # past the 64 KB detection sample
    f = tmp_path / "mixed.txt"
    f.write_bytes(original)

    win = _editor(qtbot, f)
    assert win._lossy_decode is True
    assert win.code_editor.isReadOnly() is True
    assert win.save_file() is False
    assert f.read_bytes() == original


def test_reopen_with_correct_encoding_clears_read_only(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "latin.txt"
    f.write_bytes(b"caf\xe9\n" * 10 + "é".encode() * 2)
    win = _editor(qtbot, f)
    win._lossy_decode = True
    win.code_editor.setReadOnly(True)
    assert win.reload_file(encoding="ISO-8859-1") is True
    assert win._lossy_decode is False
    assert win.code_editor.isReadOnly() is False


# --- Editor: reopen with encoding ------------------------------------------

def test_cancelled_reopen_keeps_old_save_encoding(tmp_path: Path, qtbot, monkeypatch) -> None:
    f = tmp_path / "u.txt"
    f.write_text("héllo\n", encoding="utf-8")
    win = _editor(qtbot, f)
    win.code_editor.setPlainText("héllo edited\n")
    assert win.is_dirty

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: _NO)
    win.status_bar._on_reload_encoding_triggered("GB18030")
    assert win.encoding == "UTF-8"
    assert win.save_file() is True
    assert f.read_text(encoding="utf-8") == "héllo edited\n"


def test_cancelled_auto_detect_reopen_does_not_break_saving(tmp_path: Path, qtbot, monkeypatch) -> None:
    f = tmp_path / "u.txt"
    f.write_text("abc\n", encoding="utf-8")
    win = _editor(qtbot, f)
    win.code_editor.setPlainText("abcd\n")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: _NO)
    win.status_bar._on_reload_encoding_triggered("Auto-detect")
    assert win.encoding == "UTF-8"
    assert win.save_file() is True


def test_auto_detect_reopen_resolves_to_real_encoding(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "u.txt"
    f.write_text("abc\n", encoding="utf-8")
    win = _editor(qtbot, f)
    win.status_bar._on_reload_encoding_triggered("Auto-detect")
    assert win.encoding == "UTF-8"
    assert win.save_file() is True


# --- Editor: codec map ------------------------------------------------------

@pytest.mark.parametrize(("label", "text"), [("Shift-JIS", "波ダッシュ～丸数字①\n"), ("EUC-KR", "한국어 ①\n")])
def test_windows_superset_codecs_round_trip(tmp_path: Path, qtbot, label: str, text: str) -> None:
    codec = {"Shift-JIS": "cp932", "EUC-KR": "cp949"}[label]
    f = tmp_path / "cjk.txt"
    f.write_bytes(text.encode(codec))
    win = _editor(qtbot, f)
    assert win.reload_file(encoding=label) is True
    assert win.code_editor.toPlainText() == text
    win.code_editor.setPlainText(text + "x")
    assert win.save_file() is True
    assert f.read_bytes() == (text + "x").encode(codec)


def test_editor_uses_shared_codec_map() -> None:
    from atbcmder.utils import encoding_utils

    assert editor_window.ENCODING_CODEC_MAP is encoding_utils.ENCODING_CODEC_MAP


# --- Editor: size cap -------------------------------------------------------

def test_large_file_prompts_and_can_be_declined(tmp_path: Path, qtbot, monkeypatch) -> None:
    f = tmp_path / "big.txt"
    f.write_text("x" * 2048)
    monkeypatch.setattr(editor_window, "MAX_EDIT_FILE_SIZE", 1024)
    asked: list[bool] = []

    def _ask(*_a, **_k):
        asked.append(True)
        return _NO

    monkeypatch.setattr(QMessageBox, "question", _ask)
    win = EditorWindow()
    qtbot.addWidget(win)
    assert win.load_file(str(f)) is False
    assert asked == [True]
    assert win.code_editor.toPlainText() == ""

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: _YES)
    assert win.load_file(str(f)) is True
    assert len(win.code_editor.toPlainText()) == 2048


def test_long_lines_are_not_split_on_load_or_save(tmp_path: Path, qtbot) -> None:
    content = "x" * 5000 + "\nshort\n"
    f = tmp_path / "minified.js"
    f.write_text(content)
    win = _editor(qtbot, f)
    assert win.code_editor.toPlainText() == content
    win.status_bar._on_eol_action_triggered("CRLF")
    assert win.save_file() is True
    assert f.read_bytes() == content.replace("\n", "\r\n").encode()


# --- Editor: dirty marking --------------------------------------------------

def test_eol_change_marks_clean_buffer_dirty_and_saves(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "e.txt"
    f.write_bytes(b"a\nb\n")
    win = _editor(qtbot, f)
    assert not win.is_dirty
    win.status_bar._on_eol_action_triggered("CRLF")
    assert win.is_dirty
    assert win.save_file() is True
    assert f.read_bytes() == b"a\r\nb\r\n"


def test_save_encoding_change_marks_clean_buffer_dirty(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "e.txt"
    f.write_text("中文\n", encoding="utf-8")
    win = _editor(qtbot, f)
    win.status_bar._on_save_encoding_triggered("GB18030")
    assert win.is_dirty
    assert win.save_file() is True
    assert f.read_bytes() == "中文\n".encode("gb18030")


def test_selecting_same_eol_keeps_buffer_clean(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "e.txt"
    f.write_bytes(b"a\nb\n")
    win = _editor(qtbot, f)
    win.status_bar._on_eol_action_triggered("LF")
    assert not win.is_dirty


# --- Diff viewer ------------------------------------------------------------

@pytest.mark.parametrize(
    ("raw", "newline", "final"),
    [
        (b"a\r\nb\r\n", "\r\n", True),
        (b"a\rb\r", "\r", True),
        (b"a\nb", "\n", False),
        (b"a\r\nb\r\nc\n", "\r\n", False),
        (b"", "\n", False),
    ],
)
def test_read_file_info_layout(tmp_path: Path, raw: bytes, newline: str, final: bool) -> None:
    f = tmp_path / "t.txt"
    f.write_bytes(raw)
    info = TextDiffer.read_file_info(str(f))
    assert info.newline == newline
    assert info.final_newline is (final or raw.endswith(b"c\n"))
    assert info.lossy is False
    if not raw:
        assert info.lines == []


def test_read_file_info_flags_lossy_decode(tmp_path: Path) -> None:
    f = tmp_path / "t.txt"
    f.write_bytes("é".encode() * 5000 + b"\xff\n")  # valid UTF-8 head, bad tail
    info = TextDiffer.read_file_info(str(f))
    assert info.encoding == "utf-8"
    assert info.lossy is True


@pytest.mark.parametrize(
    "raw",
    [b"one\r\ntwo\r\nthree\r\n", b"one\rtwo\rthree\r", b"one\ntwo\nthree", b"one\ntwo\nthree\n"],
)
def test_diff_save_keeps_final_newline_and_eol(qapp, tmp_path: Path, raw: bytes) -> None:
    left = tmp_path / "left.txt"
    right = tmp_path / "right.txt"
    left.write_bytes(raw)
    right.write_bytes(raw.replace(b"two", b"TWO"))
    dlg = DiffViewerDialog(str(left), str(right))
    try:
        dlg._copy_right_to_left()
        assert dlg._editor_left.is_modified()
        assert dlg._save_file("left") is True
        assert left.read_bytes() == raw.replace(b"two", b"TWO")
    finally:
        dlg.close()


def test_diff_lossy_side_is_read_only_and_not_saved(qapp, tmp_path: Path) -> None:
    left = tmp_path / "left.txt"
    right = tmp_path / "right.txt"
    original = "é".encode() * 5000 + b"\n\xff\n"
    left.write_bytes(original)
    right.write_text("other\n")
    dlg = DiffViewerDialog(str(left), str(right))
    try:
        assert dlg._editor_left.isReadOnly()
        dlg._editor_left.set_modified(True)
        assert dlg._save_file("left") is False
        assert left.read_bytes() == original
    finally:
        dlg.close()


# --- Editor: UTF-16/32 BOM, EOL detection, read-only targets ---------------

@pytest.mark.parametrize("codec,bom", [
    ("utf-16-le", b"\xff\xfe"),
    ("utf-16-be", b"\xfe\xff"),
    ("utf-32-le", b"\xff\xfe\x00\x00"),
])
def test_bom_stays_out_of_text_and_survives_save(tmp_path: Path, qtbot, codec: str, bom: bytes) -> None:
    original = bom + "line one\r\nline two\r\n".encode(codec)
    f = tmp_path / "bom.txt"
    f.write_bytes(original)
    win = _editor(qtbot, f)
    assert not win.code_editor.toPlainText().startswith("﻿")
    assert win.eol_format == "CRLF"  # detected on decoded text, not raw bytes
    assert win.save_file() is True
    assert f.read_bytes() == original


def test_read_only_file_is_not_overwritten(tmp_path: Path, qtbot, monkeypatch) -> None:
    f = tmp_path / "locked.txt"
    f.write_text("keep me\n", encoding="utf-8")
    f.chmod(0o444)
    try:
        win = _editor(qtbot, f)
        win.code_editor.setPlainText("changed\n")
        errors: list[str] = []
        monkeypatch.setattr(editor_window.QMessageBox, "critical", lambda _p, _t, msg, *a, **k: errors.append(msg))
        assert win.save_file() is False
        assert errors and "read-only" in errors[0]
        assert f.read_text(encoding="utf-8") == "keep me\n"
        assert oct(f.stat().st_mode & 0o777) == oct(0o444)
    finally:
        f.chmod(0o644)


def test_save_preserves_executable_bit(tmp_path: Path, qtbot) -> None:
    f = tmp_path / "run.sh"
    f.write_text("#!/bin/sh\n", encoding="utf-8")
    f.chmod(0o755)
    win = _editor(qtbot, f)
    win.code_editor.setPlainText("#!/bin/sh\necho hi\n")
    assert win.save_file() is True
    assert f.stat().st_mode & 0o777 == 0o755
