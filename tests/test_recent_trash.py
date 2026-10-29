"""Trash-only recent-result actions and their asynchronous lifecycle."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from threading import Event

import pytest
from shiboken6 import isValid
from PySide6.QtCore import QElapsedTimer, QThread, Qt
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.atbsys.recent import RecentEntry, RecentSummary
from atbcmder.ui.system_tools.recent_changes_panel import RecentChangesPanel


def _entry(path: Path, size: int = 4096) -> RecentEntry:
    return RecentEntry(str(path), path.is_dir(), size, datetime.now(timezone.utc))


def _select(panel: RecentChangesPanel, path: Path) -> None:
    for row in range(panel.proxy.rowCount()):
        index = panel.proxy.index(row, 0)
        if index.data(Qt.ItemDataRole.UserRole) == str(path):
            panel.tree.setCurrentIndex(index)
            return
    raise AssertionError(f"Missing result: {path}")


@pytest.fixture
def panel(qtbot, monkeypatch):
    dialog = RecentChangesPanel()
    qtbot.addWidget(dialog)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    yield dialog
    if isValid(dialog):
        dialog.close()


def test_trash_folder_removes_descendants_and_invalidates_only_ancestors(panel, qtbot, monkeypatch, tmp_path):
    """A move must not leave stale descendant rows or overestimated ancestor sizes."""
    parent = tmp_path / "parent"
    target = parent / "folder"
    target.mkdir(parents=True)
    child = target / "file"
    child.touch()
    sibling = tmp_path / "parent-other"
    sibling.mkdir()
    panel.model.append_entries([_entry(path) for path in (parent, target, child, sibling)])
    panel.model.finish_scan()
    panel._state = "complete"
    _select(panel, target)
    destination = tmp_path / "trash"

    def native_trash(path: str) -> None:
        assert QThread.currentThread() != panel.thread()
        os.rename(path, destination)

    monkeypatch.setattr("send2trash.send2trash", native_trash)
    panel.btn_move_trash.click()
    qtbot.waitUntil(lambda: destination.exists() and panel.model.rowCount() == 2)
    rows = {row.path: row for row in panel.model.entries}
    assert set(rows) == {str(parent), str(sibling)}
    assert rows[str(parent)].disk_bytes is None
    assert rows[str(sibling)].disk_bytes == 4096
    assert panel.model.files == 0 and panel.model.folders == 2
    assert panel.scan_button.isEnabled()
    assert not target.exists() and (destination / "file").exists()


def test_trash_failure_keeps_file_and_result(panel, qtbot, monkeypatch, tmp_path):
    """Unavailable Trash must never fall back to permanent deletion."""
    target = tmp_path / "file"
    target.write_text("keep me")
    panel.model.append_entries([_entry(target)])
    _select(panel, target)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))

    def unavailable(path: str) -> None:
        raise OSError("Trash unavailable on this volume")

    monkeypatch.setattr("send2trash.send2trash", unavailable)
    panel.btn_move_trash.click()
    qtbot.waitUntil(lambda: bool(warnings))
    assert target.read_text() == "keep me"
    assert panel.model.rowCount() == 1
    assert panel.btn_move_trash.isEnabled()
    assert panel.scan_button.isEnabled()


def test_declined_trash_preserves_file_and_results(panel, monkeypatch, tmp_path):
    target = tmp_path / "file"
    target.touch()
    panel.model.append_entries([_entry(target)])
    _select(panel, target)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.No)
    panel.btn_move_trash.click()
    assert target.exists() and panel.model.rowCount() == 1
    assert panel.scan_button.isEnabled()


def test_trash_waits_for_scan_drain_and_ignores_later_items(panel, qtbot, monkeypatch, tmp_path):
    """The scan must finish cancellation before Trash starts, without resurrecting rows."""
    target = tmp_path / "file"
    target.touch()
    destination = tmp_path / "trash"
    entry = _entry(target)
    panel.model.append_entries([entry])
    _select(panel, target)
    panel._scanning, panel._state = True, "scanning"
    monkeypatch.setattr(panel._bridge, "cancel_recent", lambda **kwargs: None)
    monkeypatch.setattr("send2trash.send2trash", lambda path: os.rename(path, destination))
    panel.btn_move_trash.click()
    assert target.exists() and not destination.exists()
    assert not panel.btn_move_trash.isEnabled() and not panel.scan_button.isEnabled()
    panel._on_items([entry] * 600)
    panel._on_finished(RecentSummary(cancelled=True))
    qtbot.waitUntil(lambda: destination.exists() and panel.model.rowCount() == 0)
    panel._on_items([entry])
    panel._flush_rows()
    assert panel.model.rowCount() == 0


def test_close_while_trash_runs_does_not_destroy_running_worker(panel, qtbot, monkeypatch, tmp_path):
    target = tmp_path / "file"
    target.touch()
    destination = tmp_path / "trash"
    panel.model.append_entries([_entry(target)])
    _select(panel, target)
    started, release = Event(), Event()

    def slow_trash(path: str) -> None:
        started.set()
        assert release.wait(5)
        os.rename(path, destination)

    monkeypatch.setattr("send2trash.send2trash", slow_trash)
    panel.btn_move_trash.click()
    try:
        qtbot.waitUntil(started.is_set)
        panel.close()
    finally:
        release.set()
    qtbot.waitUntil(destination.exists)
    # Let native QThread.finished and deferred deletion run after the dialog closes.
    qtbot.wait(30)


def test_target_replaced_during_confirmation_is_not_trashed(panel, qtbot, monkeypatch, tmp_path):
    target = tmp_path / "file"
    target.write_text("original")
    original = tmp_path / "original"
    panel.model.append_entries([_entry(target)])
    _select(panel, target)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))

    def replace_target(*args, **kwargs):
        target.rename(original)
        target.write_text("replacement")
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", replace_target)
    panel.btn_move_trash.click()
    qtbot.waitUntil(lambda: bool(warnings))
    assert target.read_text() == "replacement"
    assert original.read_text() == "original"
    assert panel.model.rowCount() == 1


def test_symlink_replacement_cannot_trash_its_target(panel, qtbot, monkeypatch, tmp_path):
    target = tmp_path / "file"
    target.touch()
    other = tmp_path / "other"
    other.write_text("keep")
    panel.model.append_entries([_entry(target)])
    _select(panel, target)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))

    def replace_target(*args, **kwargs):
        target.unlink()
        target.symlink_to(other)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", replace_target)
    panel.btn_move_trash.click()
    qtbot.waitUntil(lambda: bool(warnings))
    assert target.is_symlink() and other.read_text() == "keep"


def test_missing_trash_backend_keeps_file(panel, qtbot, monkeypatch, tmp_path):
    import sys

    target = tmp_path / "file"
    target.write_text("keep")
    panel.model.append_entries([_entry(target)])
    _select(panel, target)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    monkeypatch.setitem(sys.modules, "send2trash", None)
    panel.btn_move_trash.click()
    qtbot.waitUntil(lambda: bool(warnings))
    assert target.read_text() == "keep"
    assert panel.model.rowCount() == 1


def test_close_while_waiting_for_scan_does_not_move_file(panel, qtbot, monkeypatch, tmp_path):
    target = tmp_path / "file"
    target.write_text("keep")
    panel.model.append_entries([_entry(target)])
    _select(panel, target)
    panel._scanning, panel._state = True, "scanning"
    monkeypatch.setattr(panel._bridge, "cancel_recent", lambda **kwargs: None)
    panel.btn_move_trash.click()
    panel.close()
    qtbot.wait(30)
    assert target.read_text() == "keep"


def test_large_trashed_subtree_does_not_stall_result_updates(panel):
    """Interleaved descendants must not trigger quadratic proxy row shifting."""
    stamp = datetime.now(timezone.utc)
    entries = []
    for number in range(20_000):
        entries.append(RecentEntry(f"/tree/moved/{number}", False, 2 * number, stamp))
        entries.append(RecentEntry(f"/tree/kept/{number}", False, 2 * number + 1, stamp))
    panel.model.append_entries(entries)
    # Materialize the actual proxy mapping, as a populated table does.
    assert panel.proxy.index(39_999, 0).isValid()
    elapsed = QElapsedTimer()
    elapsed.start()
    panel.model.remove_trashed("/tree/moved")
    milliseconds = elapsed.elapsed()
    assert panel.proxy.rowCount() == 20_000
    assert all(entry.path.startswith("/tree/kept/") for entry in panel.model.entries)
    assert milliseconds < 1000, f"Removing a subtree blocked the GUI for {milliseconds} ms"


def test_trash_preserves_selection_switched_to_an_unrelated_result(panel, qtbot, monkeypatch, tmp_path):
    target, other = tmp_path / "file", tmp_path / "other"
    target.touch()
    other.touch()
    panel.model.append_entries([_entry(target), _entry(other)])
    _select(panel, target)
    started, release = Event(), Event()

    def slow_trash(path: str) -> None:
        started.set()
        assert release.wait(5)
        os.rename(path, tmp_path / "trash")

    monkeypatch.setattr("send2trash.send2trash", slow_trash)
    panel.btn_move_trash.click()
    try:
        qtbot.waitUntil(started.is_set)
        _select(panel, other)
    finally:
        release.set()
    qtbot.waitUntil(lambda: panel.model.rowCount() == 1)
    assert panel.tree.currentIndex().data(Qt.ItemDataRole.UserRole) == str(other)
