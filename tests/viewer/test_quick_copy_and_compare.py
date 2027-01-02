"""Copying path, name, text and details of a viewed file, and comparing it with the other panel's file."""
from __future__ import annotations

import os
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QGuiApplication, QImage, QKeyEvent
from PySide6.QtWidgets import QWidget

from atbcmder.ui.diff_viewer import DiffViewerDialog
from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.universal_viewer import quick_copy
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.opposite_file import find_opposite_file
from tests.viewer._epub import write_epub
from tests.viewer._loading import wait_loaded

CTRL_SHIFT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier


@pytest.fixture(autouse=True)
def _empty_clipboard(qapp) -> None:
    QGuiApplication.clipboard().clear()


def _clipboard() -> str:
    return QGuiApplication.clipboard().text()


def _copied_text(copy: quick_copy.QuickCopy) -> str:
    copy.copy_text.trigger()
    while copy._parts is not None:
        QCoreApplication.processEvents()
    return _clipboard()


def _dialog(path: Path, parent: QWidget | None = None) -> UniversalViewerDialog:
    window = UniversalViewerDialog(str(path), parent)
    window.show()
    wait_loaded(window)
    return window


# -- copying -----------------------------------------------------------------


def test_path_name_and_details(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("one\ntwo\n")
    window = _dialog(path)
    window._quick_copy.copy_path.trigger()
    assert _clipboard() == str(path)
    window._quick_copy.copy_name.trigger()
    assert _clipboard() == "notes.txt"
    window._quick_copy.copy_summary.trigger()
    lines = _clipboard().splitlines()
    assert lines[0].endswith(": notes.txt") and lines[1].endswith(f": {path}")
    assert len(lines) == 4  # size and time of change
    window.close()


def test_whole_text_is_copied_with_its_encoding(tmp_path):
    path = tmp_path / "wide.txt"
    path.write_bytes("Grüße\r\nзвезда\n".encode("utf-16"))
    window = _dialog(path)
    assert _copied_text(window._quick_copy) == "Grüße\r\nзвезда\n"
    window.close()


def test_picture_has_details_but_no_text(tmp_path):
    path = tmp_path / "dot.png"
    QImage(12, 7, QImage.Format.Format_RGB32).save(str(path))
    window = _dialog(path)
    QGuiApplication.clipboard().setText("before")
    assert _copied_text(window._quick_copy) == "before"
    window._quick_copy.copy_summary.trigger()
    assert "12" in _clipboard() and "7" in _clipboard()
    window.close()


def test_archive_and_book(tmp_path):
    archive = tmp_path / "pack.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("inner/readme.txt", "inside")
    window = _dialog(archive)
    assert "inner/readme.txt" in _copied_text(window._quick_copy)
    window.close()

    book = tmp_path / "book.epub"
    write_epub(book, chapters=[("One", "one.xhtml", "<p>Call me a chapter.</p>")])
    window = _dialog(book)
    assert "Call me a chapter." in _copied_text(window._quick_copy)
    window._quick_copy.copy_summary.trigger()
    assert len(_clipboard().splitlines()) > 4
    window.close()


def test_showing_another_file_drops_an_unfinished_copy(tmp_path):
    first, second = tmp_path / "a.txt", tmp_path / "b.txt"
    first.write_text("first")
    second.write_text("second")
    window = _dialog(first)
    window._quick_copy._parts = iter(["never copied"])
    window.open_file(str(second))
    assert window._quick_copy._parts is None and _clipboard() == ""
    window.close()


def test_downloaded_copy_is_known_by_its_address(tmp_path):
    copy = tmp_path / "x81.txt"
    copy.write_text("data")
    window = _dialog(copy)
    window.set_source_uri("vfs://sftp://host/docs/report.txt")
    assert "report.txt" in window.windowTitle()
    window._quick_copy.copy_path.trigger()
    assert _clipboard() == "vfs://sftp://host/docs/report.txt"
    window._quick_copy.copy_summary.trigger()
    assert len(_clipboard().splitlines()) == 3  # the time of the download means nothing
    other = tmp_path / "other.txt"
    other.write_text("x")
    window.open_file(str(other))
    assert window.source_path == str(other)
    window.close()


def test_quick_view_has_the_same_keys(qapp, tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("one\ntwo\n")
    view = QuickViewContainer()
    view.load_file(str(path))
    wait_loaded(view)
    for key, modifiers, expected in (
        (Qt.Key.Key_C, CTRL_SHIFT, str(path)),
        (Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier, "notes.txt"),
        (Qt.Key.Key_T, CTRL_SHIFT, "one\ntwo\n"),
    ):
        claim = QKeyEvent(QEvent.Type.ShortcutOverride, key, modifiers)
        claim.ignore()
        QCoreApplication.sendEvent(view, claim)
        assert claim.isAccepted()  # else the main window's own shortcut would run
        QCoreApplication.sendEvent(view, QKeyEvent(QEvent.Type.KeyPress, key, modifiers))
        assert _clipboard() == expected
    view.cleanup()


# -- comparing ---------------------------------------------------------------


class _Host(QWidget):
    """The parts of the main window that comparing looks at."""

    def __init__(self, left: Path, right: Path, cursor: dict[str, str]) -> None:
        super().__init__()
        self.left_panel, self.right_panel = (
            SimpleNamespace(current_model=lambda folder=folder: SimpleNamespace(current_path=str(folder)))
            for folder in (left, right))
        self.active_panel = self.left_panel
        self.cursor = cursor

    def _get_panel_cursor_file(self, panel: Any) -> str | None:
        return self.cursor.get("left" if panel is self.left_panel else "right")


@pytest.fixture
def sides(tmp_path, qapp) -> tuple[Path, Path]:
    for side in ("left", "right"):
        (tmp_path / side).mkdir()
        (tmp_path / side / "a.txt").write_text(f"{side}\nsame\n")
    return tmp_path / "left" / "a.txt", tmp_path / "right" / "a.txt"


def test_compare_opens_both_files_in_panel_order(sides):
    left, right = sides
    host = _Host(left.parent, right.parent, {"left": str(left), "right": str(right)})
    for viewed in sides:
        window = _dialog(viewed, host)
        assert window._action_compare.isEnabled()
        diff = window.compare_with_opposite()
        assert isinstance(diff, DiffViewerDialog) and not diff.isModal()
        assert (diff._left_path, diff._right_path) == (str(left), str(right))
        diff.close()
        window.close()


def test_compare_explains_why_it_is_off(sides, tmp_path):
    left, right = sides
    host = _Host(left.parent, right.parent, {"left": str(left)})
    window = _dialog(left, host)
    assert not window._action_compare.isEnabled()
    reason = window._action_compare.toolTip()
    assert reason and reason != window._action_compare.text()
    assert window.compare_with_opposite() is None

    host.cursor["right"] = str(right)  # the user moved the cursor in the panel
    window._menu_file.aboutToShow.emit()
    assert window._action_compare.isEnabled()

    for unusable in ("vfs://sftp://host/a.txt", str(left), str(tmp_path), str(tmp_path / "gone.txt")):
        host.cursor["right"] = unusable
        found = find_opposite_file(host, str(left), str(left))
        assert not found.path and found.reason
    window.close()
    alone = _dialog(left)
    assert not alone._action_compare.isEnabled()
    alone.close()


def test_active_panel_decides_when_both_show_the_folder(sides):
    left, _right = sides
    other = left.parent / "b.txt"
    other.write_text("b")
    host = _Host(left.parent, left.parent, {"left": str(left), "right": str(other)})
    assert find_opposite_file(host, str(left), str(left)).path == str(other)
    host.active_panel = host.right_panel
    assert find_opposite_file(host, str(other), str(other)).path == str(left)
    assert os.path.exists(other)
