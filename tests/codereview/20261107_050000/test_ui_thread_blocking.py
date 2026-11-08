"""Regression tests for issue #127: UI-thread blocking.

* ``BackgroundCall`` returns fast results synchronously and delivers slow
  results later through ``finished`` (never both).
* The breadcrumb cascade menu scans folders off the GUI thread, shows a
  "Loading…" placeholder for slow mounts, drops results for closed columns,
  and no longer performs a per-subfolder icon lookup.
* ``DirTreeModel`` caches icons and fetches children asynchronously.
* Opening a remote VFS file never calls ``get_or_connect`` on the GUI thread
  and surfaces connection errors.
"""
from __future__ import annotations

import threading
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QModelIndex, Qt

from atbcmder.core import tree_model as tree_model_mod
from atbcmder.core.i18n import tr
from atbcmder.core.background_call import BackgroundCall
from atbcmder.core.tree_model import DirTreeModel
from atbcmder.ui import breadcrumb_bar as bb


# ---------------------------------------------------------------------------
# BackgroundCall
# ---------------------------------------------------------------------------

def test_background_call_fast_result_is_synchronous(qtbot):
    call = BackgroundCall(lambda: 42)
    emitted: list[object] = []
    call.finished.connect(emitted.append)
    assert call.start(2000) == (True, 42)
    qtbot.wait(50)
    assert emitted == []  # delivered synchronously only, not twice


def test_background_call_slow_result_is_delivered_later(qtbot):
    gate = threading.Event()
    call = BackgroundCall(lambda: (gate.wait(5), "late")[1])
    emitted: list[object] = []
    on_main: list[bool] = []

    def slot(result: object) -> None:
        on_main.append(threading.current_thread() is threading.main_thread())
        emitted.append(result)

    call.finished.connect(slot)
    assert call.start(10) == (False, None)
    gate.set()
    qtbot.waitUntil(lambda: emitted == ["late"], timeout=3000)
    assert on_main == [True]  # delivered on the GUI thread, safe for widgets/models


def test_background_call_exception_delivers_none(qtbot):
    def boom() -> None:
        raise OSError("dead mount")

    call = BackgroundCall(boom)
    assert call.start(2000) == (True, None)


# ---------------------------------------------------------------------------
# Breadcrumb cascade menu
# ---------------------------------------------------------------------------

def _slow_scanner(gate: threading.Event):
    real = bb._scan_subfolders

    def scan(path: str):
        gate.wait(5)
        return real(path)

    return scan


def test_breadcrumb_slow_scan_shows_placeholder_then_fills(qtbot, tmp_path, monkeypatch):
    for name in ("Alpha", "Beta"):
        (tmp_path / name).mkdir()
    gate = threading.Event()
    monkeypatch.setattr(bb, "_scan_subfolders", _slow_scanner(gate))
    monkeypatch.setattr(bb, "_SCAN_GRACE_MS", 10)

    menu = bb.BreadcrumbFolderMenu(str(tmp_path))
    qtbot.addWidget(menu)
    menu.show()  # must return promptly despite the blocked scan
    col0 = menu._columns[0][0]
    assert col0.count() == 1
    assert col0.item(0).text() == tr("Loading…")
    assert not (col0.item(0).flags() & Qt.ItemFlag.ItemIsEnabled)

    gate.set()
    qtbot.waitUntil(lambda: col0.count() == 2, timeout=3000)
    assert [col0.item(i).text() for i in range(2)] == ["Alpha", "Beta"]
    assert not menu._pending_scans


def test_breadcrumb_stale_scan_for_closed_column_is_ignored(qtbot, tmp_path, monkeypatch):
    (tmp_path / "Parent" / "Child").mkdir(parents=True)
    (tmp_path / "Other").mkdir()
    menu = bb.BreadcrumbFolderMenu(str(tmp_path))
    qtbot.addWidget(menu)
    menu.show()
    col0 = menu._columns[0][0]
    parent_item = next(col0.item(i) for i in range(col0.count()) if col0.item(i).text() == "Parent")
    other_item = next(col0.item(i) for i in range(col0.count()) if col0.item(i).text() == "Other")

    gate = threading.Event()
    monkeypatch.setattr(bb, "_scan_subfolders", _slow_scanner(gate))
    monkeypatch.setattr(bb, "_SCAN_GRACE_MS", 10)
    menu._on_item_entered(parent_item, 0)  # opens column 2 (pending)
    assert len(menu._columns) == 2
    menu._on_item_entered(other_item, 0)   # closes it before the scan returns
    assert len(menu._columns) == 1

    gate.set()
    qtbot.waitUntil(lambda: not menu._pending_scans, timeout=3000)
    assert len(menu._columns) == 1


def test_breadcrumb_does_not_look_up_icons_per_subfolder(qtbot, tmp_path):
    for i in range(5):
        (tmp_path / f"d{i}").mkdir()
    menu = bb.BreadcrumbFolderMenu(str(tmp_path))
    qtbot.addWidget(menu)
    with patch.object(menu._icon_provider, "icon", wraps=menu._icon_provider.icon) as icon_spy:
        menu._populate()
        menu._populate()
    assert menu._columns[0][0].count() == 5
    assert icon_spy.call_count <= 1  # one cached generic folder icon


def test_scan_subfolders_reports_children_and_skips_hidden(tmp_path):
    (tmp_path / "b" / "inner").mkdir(parents=True)
    (tmp_path / "A").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "file.txt").write_text("x")
    assert bb._scan_subfolders(str(tmp_path)) == [("A", False), ("b", True)]
    assert bb._scan_subfolders(str(tmp_path / "missing")) == []


# ---------------------------------------------------------------------------
# DirTreeModel
# ---------------------------------------------------------------------------

def test_tree_model_caches_icons(qtbot, tmp_path):
    (tmp_path / "sub").mkdir()
    model = DirTreeModel(str(tmp_path))
    idx = model.index(0, 0)
    with patch.object(model.icon_provider, "icon", wraps=model.icon_provider.icon) as icon_spy:
        for _ in range(5):
            assert model.data(idx, Qt.ItemDataRole.DecorationRole) is not None
    assert icon_spy.call_count == 1


def test_tree_model_fetch_more_is_asynchronous_for_slow_dirs(qtbot, tmp_path, monkeypatch):
    sub = tmp_path / "sub"
    sub.mkdir()
    for name in ("b", "a"):
        (sub / name).mkdir()
    model = DirTreeModel(str(tmp_path))
    sub_idx = model.index(0, 0)

    gate = threading.Event()
    real = tree_model_mod._scan_entries
    monkeypatch.setattr(tree_model_mod, "_scan_entries", lambda p, f: (gate.wait(5), real(p, f))[1])
    monkeypatch.setattr(tree_model_mod, "_FETCH_GRACE_MS", 10)

    model.fetchMore(sub_idx)  # returns without waiting for the scan
    assert model.rowCount(sub_idx) == 0
    assert not model.canFetchMore(sub_idx)  # no duplicate scans while loading
    assert model.hasChildren(sub_idx)

    model.sort(0, Qt.SortOrder.DescendingOrder)  # sort changes mid-load
    gate.set()
    qtbot.waitUntil(lambda: model.rowCount(sub_idx) == 2, timeout=3000)
    assert [model.data(model.index(r, 0, sub_idx)) for r in range(2)] == ["b", "a"]
    assert not model._pending_fetches


def test_tree_model_index_from_path_waits_for_pending_fetch(qtbot, tmp_path, monkeypatch):
    (tmp_path / "sub" / "deep").mkdir(parents=True)
    model = DirTreeModel(str(tmp_path))
    sub_idx = model.index(0, 0)

    gate = threading.Event()
    real = tree_model_mod._scan_entries
    monkeypatch.setattr(tree_model_mod, "_FETCH_GRACE_MS", 10)
    monkeypatch.setattr(tree_model_mod, "_scan_entries", lambda p, f: (gate.wait(5), real(p, f))[1])
    model.fetchMore(sub_idx)
    monkeypatch.setattr(tree_model_mod, "_scan_entries", real)

    target = str(tmp_path / "sub" / "deep")
    # Issue #163: path sync never scans on the GUI thread; it resumes via path_ready.
    assert not model.index_from_path(target).isValid()
    with qtbot.waitSignal(model.path_ready, timeout=3000) as blocker:
        gate.set()
    assert blocker.args == [target]
    idx = model.index_from_path(target)
    assert idx.isValid() and model.data(idx) == "deep"
    assert model.rowCount(sub_idx) == 1  # no duplicated rows


# ---------------------------------------------------------------------------
# VFS open: connect off the GUI thread, errors surfaced
# ---------------------------------------------------------------------------

def _dummy_window():
    from atbcmder.ui.main_window import MainWindow

    win = MagicMock()
    for name in ("_open_vfs_file", "_connect_vfs_in_background", "_download_vfs_temp"):
        setattr(win, name, getattr(MainWindow, name).__get__(win, MainWindow))
    return win


def test_open_vfs_file_connects_off_gui_thread_and_surfaces_error(qapp):
    calls: list[bool] = []

    def fake_connect(uri: str):
        calls.append(threading.current_thread() is threading.main_thread())
        raise ConnectionError("Host unreachable")

    win = _dummy_window()
    with patch("atbcmder.ui.main_window.VFSSessionCache") as cache, \
         patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance", side_effect=RuntimeError("fsspec noise")), \
         patch("atbcmder.ui.main_window.QMessageBox.critical") as critical:
        cache.get_session.return_value = None
        cache.get_or_connect.side_effect = fake_connect
        win._open_vfs_file("vfs://sftp://user@host/path/file.txt")

    # Connected exactly once, on a worker thread; the fsspec fallback did not reconnect.
    assert calls == [False]
    critical.assert_called_once()
    assert "Host unreachable" in critical.call_args[0][2]
    win._show_viewer.assert_not_called()


def test_open_vfs_file_reuses_live_session_without_connecting(qapp, tmp_path):
    win = _dummy_window()
    driver = MagicMock()
    driver.local_path.return_value = None
    driver.download.return_value = True
    with patch("atbcmder.ui.main_window.VFSSessionCache") as cache, \
         patch("atbcmder.ui.main_window.UniversalViewerDialog"), \
         patch("atbcmder.ui.main_window.vfs_temp_dir", return_value=str(tmp_path)):
        cache.get_session.return_value = driver
        win._open_vfs_file("vfs://sftp://user@host/path/file.txt")
        cache.get_or_connect.assert_not_called()
    driver.download.assert_called_once()


def test_download_worker_surfaces_connect_error(qapp):
    from atbcmder.ui.main_window import VFSDownloadWorker

    with patch("atbcmder.ui.main_window.VFSSessionCache") as cache, \
         patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance", side_effect=RuntimeError("fsspec noise")):
        cache.get_or_connect.return_value = None
        cache.last_error = "Authentication failed"
        worker = VFSDownloadWorker(None, "/f.txt", "/tmp/never", vfs_uri="vfs://sftp://u@h/f.txt")
        worker.run()
    assert not worker.success
    assert worker.error_msg == "Authentication failed"
