"""Regression tests for #230: flat-view rename, refresh vs navigation, selection and model fixes."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QPersistentModelIndex, Qt

from atbcmder.core import fs_model as fs_model_mod
from atbcmder.core.fs_entry import FileEntry
from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.vfs_table_model import VfsTableModel
from atbcmder.ui import main_window_file_ops as file_ops_mod
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.main_window_file_commands import FileCommandsMixin
from atbcmder.vfs.vfs_manager import sibling_path


# ---------------------------------------------------------------- sibling_path

@pytest.mark.parametrize(
    "path, expected",
    [
        ("/a/b/c.txt", "/a/b/N"),
        ("/c.txt", "/N"),
        ("vfs://sftp://host/x/y.txt", "vfs://sftp://host/x/N"),
        ("vfs://sftp://host/y.txt", "vfs://sftp://host/N"),
        ("vfs://zip:///d/e.txt::/tmp/a.zip", "vfs://zip:///d/N::/tmp/a.zip"),
        ("vfs://zip:///e.txt::sftp://host/a.zip", "vfs://zip:///N::sftp://host/a.zip"),
        ("vfs:///tmp/a.zip/sub/f", "vfs:///tmp/a.zip/sub/N"),
    ],
)
def test_sibling_path_keeps_parent(path: str, expected: str) -> None:
    assert sibling_path(path, "N") == expected


# ---------------------------------------------------------------- flat-view rename

def _flat_model(qtbot, root: Path) -> FileSystemModel:
    model = FileSystemModel()
    model.navigate_to(str(root))
    qtbot.waitUntil(lambda: not model.is_loading and model.current_path == str(root), timeout=5000)
    model.set_flat_view(True)
    qtbot.waitUntil(lambda: not model.is_loading and any(e.name == "a.txt" for e in model._entries), timeout=5000)
    return model


def _row_of(model: FileSystemModel, path: str) -> int:
    return next(i for i, e in enumerate(model._entries) if e.path == path)


def test_flat_view_inline_rename_stays_in_subdirectory(qtbot, tmp_path: Path) -> None:
    sub = tmp_path / "sub" / "dir"
    sub.mkdir(parents=True)
    (sub / "a.txt").write_text("x")
    model = _flat_model(qtbot, tmp_path)

    row = _row_of(model, str(sub / "a.txt"))
    assert model.setData(model.index(row, 0), "b.txt", Qt.ItemDataRole.EditRole)

    assert (sub / "b.txt").exists()
    assert not (tmp_path / "b.txt").exists()
    assert model._entries[row].path == str(sub / "b.txt")


def test_flat_view_dialog_rename_stays_in_subdirectory(qtbot, tmp_path: Path) -> None:
    sub = tmp_path / "sub" / "dir"
    sub.mkdir(parents=True)
    (sub / "a.txt").write_text("x")
    model = _flat_model(qtbot, tmp_path)
    row = _row_of(model, str(sub / "a.txt"))

    view = MagicMock()
    view.currentIndex.return_value = model.index(row, 0)
    panel = MagicMock()
    panel.current_model.return_value = model
    panel.current_view.return_value = view
    host = SimpleNamespace(active_panel=panel)

    with patch("atbcmder.ui.main_window_file_commands.QInputDialog.getText", return_value=("b.txt", True)), \
            patch("atbcmder.ui.main_window_file_commands.QMessageBox.critical") as critical:
        FileCommandsMixin.cmd_RenameDialog(host)

    critical.assert_not_called()
    assert (sub / "b.txt").exists()
    assert not (tmp_path / "b.txt").exists()


def test_search_results_rename_uses_entry_directory(qtbot, tmp_path: Path) -> None:
    sub = tmp_path / "deep"
    sub.mkdir()
    (sub / "hit.txt").write_text("x")
    model = FileSystemModel()
    model.set_search_results([str(sub / "hit.txt")], search_name="q")
    assert model.current_path.startswith("search://")
    row = _row_of(model, str(sub / "hit.txt"))

    assert model.setData(model.index(row, 0), "renamed.txt", Qt.ItemDataRole.EditRole)
    assert (sub / "renamed.txt").exists()


# ---------------------------------------------------------------- refresh vs navigation

def test_refresh_during_pending_isdir_check_is_absorbed(qtbot, tmp_path: Path) -> None:
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    model = FileSystemModel()
    model.navigate_to(str(a))
    qtbot.waitUntil(lambda: not model.is_loading and model.current_path == str(a), timeout=5000)

    model._pending_nav_token = 99  # an is-dir check is in flight
    with patch.object(model, "_load_directory") as load:
        model.refresh()
        model._do_refresh()
    load.assert_not_called()


def test_refresh_during_navigation_load_restarts_as_navigation(qtbot, tmp_path: Path, monkeypatch) -> None:
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)

    model._pending_nav_token = None
    model._is_navigation = True
    monkeypatch.setattr(fs_model_mod, "is_thread_running", lambda _t: True)
    with patch.object(model, "_load_directory") as load:
        model.refresh()
        model._do_refresh()
    assert load.call_count == 2
    assert model._is_navigation is True


def test_plain_refresh_still_reloads(qtbot, tmp_path: Path) -> None:
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)
    with patch.object(model, "_load_directory") as load:
        model.refresh()
    load.assert_called_once()
    assert model._is_navigation is False


def test_navigation_end_to_end_with_refresh_commits_new_dir(qtbot, tmp_path: Path) -> None:
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    for i in range(5):
        (b / f"f{i}.txt").write_text("x")
    model = FileSystemModel()
    model.navigate_to(str(a))
    qtbot.waitUntil(lambda: not model.is_loading and model.current_path == str(a), timeout=5000)

    model.navigate_to(str(b))
    model.refresh()
    qtbot.waitUntil(lambda: not model.is_loading and model.current_path == str(b), timeout=5000)
    qtbot.waitUntil(lambda: model._nav_rollback is None, timeout=5000)
    assert {e.name for e in model._entries} >= {f"f{i}.txt" for i in range(5)}


# ---------------------------------------------------------------- pending focus on veto

def test_pending_focus_cleared_when_guard_vetoes(qtbot, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)

    model.navigation_guard = lambda _p: False
    model.request_focus("x.txt")
    model.navigate_to(str(other))

    assert model.current_path == str(tmp_path)
    assert model._pending_focus_name == ""


# ---------------------------------------------------------------- post-move selection clearing

def _fake_model(path: str, flat: bool = False) -> SimpleNamespace:
    return SimpleNamespace(current_path=path, flat_view=flat)


@pytest.mark.parametrize(
    "panel_path, flat, sources, expected",
    [
        ("/", False, ["/foo/bar.txt"], False),
        ("/", False, ["/bar.txt"], True),
        ("/foo", False, ["/foobar/x.txt"], False),
        ("/foo", False, ["/foo/x.txt"], True),
        ("/foo/", False, ["/foo/x.txt"], True),
        ("/foo", True, ["/foo/deep/x.txt"], True),
        ("/foo", True, ["/foobar/x.txt"], False),
        ("search://q", False, ["/foo/x.txt"], False),
        ("vfs://sftp://h/d", False, ["vfs://sftp://h/d/x"], True),
        ("vfs://sftp://h/d", False, ["vfs://sftp://h/dd/x"], False),
        ("/foo", False, [], False),
    ],
)
def test_model_shows_any_compares_parents(panel_path, flat, sources, expected) -> None:
    if not panel_path.startswith(("search://", "vfs://")):
        panel_path = panel_path.replace("/", os.sep)
        sources = [s.replace("/", os.sep) for s in sources]
    assert file_ops_mod._model_shows_any(_fake_model(panel_path, flat), sources) is expected


# ---------------------------------------------------------------- VFS sort keeps persistent indexes

def test_vfs_sort_remaps_persistent_indexes(qapp) -> None:
    model = VfsTableModel()
    names = ["c.txt", "a.txt", "b.txt"]
    model._entries = [FileEntry.virtual(n, size=i, path=f"/{n}") for i, n in enumerate(names)]
    current = QPersistentModelIndex(model.index(0, 0))   # c.txt
    selected = QPersistentModelIndex(model.index(2, 1))  # b.txt, size column

    model.sort(0, Qt.SortOrder.AscendingOrder)

    assert [e.name for e in model._entries] == ["a.txt", "b.txt", "c.txt"]
    assert model._entries[current.row()].name == "c.txt"
    assert model._entries[selected.row()].name == "b.txt"
    assert selected.column() == 1


# ---------------------------------------------------------------- CopyNoAsk into search tab

def test_copy_no_ask_refuses_search_destination(qapp) -> None:
    opposite = MagicMock()
    opposite.current_model.return_value.current_path = "search://results"
    host = SimpleNamespace(
        _get_selected_or_current_paths=lambda: ["/tmp/x.txt"],
        _opposite_panel=lambda: opposite,
        _start_copy_move_worker=MagicMock(),
    )
    host._transfer_to_opposite_without_dialog = (
        lambda move: MainWindow._transfer_to_opposite_without_dialog(host, move)
    )
    with patch("atbcmder.ui.main_window.QMessageBox.warning") as warning:
        MainWindow.cmd_CopyNoAsk(host)
    warning.assert_called_once()
    host._start_copy_move_worker.assert_not_called()
