"""Regression tests for data-integrity fixes from the cm_SyncDirs audit."""
from __future__ import annotations

import filecmp
import os
import stat

import pytest
from PySide6.QtWidgets import QMessageBox

from atbcmder.ui.sync_dirs_dlg import (
    OP_COPY_LEFT,
    OP_COPY_RIGHT,
    OP_CONFLICT,
    OP_DELETE_RIGHT,
    OP_DO_NOTHING,
    OP_EQUAL,
    SyncCompareWorker,
    SyncDiffItem,
    SyncDirsDialog,
    SyncExecuteWorker,
)


@pytest.fixture()
def twin_dirs(tmp_path):
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    return left, right


@pytest.mark.parametrize("left_side,right_side", [(".", "."), ("child", "."), (".", "child")])
def test_sync_compare_rejects_same_or_nested_roots(
    qtbot, tmp_path, monkeypatch, left_side: str, right_side: str
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "child").mkdir()
    (root / "child" / "payload.txt").write_text("source data")

    calls: list[str] = []
    monkeypatch.setattr(SyncCompareWorker, "start", lambda self: calls.append("started"))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    dlg = SyncDirsDialog(str(root / left_side), str(root / right_side))
    qtbot.addWidget(dlg)

    dlg._on_compare()

    assert calls == []
    assert dlg.comp_worker is None
    dlg.close()


def test_incomplete_root_scan_disables_sync(
    qtbot, twin_dirs, monkeypatch
) -> None:
    left, right = twin_dirs
    (right / "right_only.txt").write_text("must not be inferred as deletable")
    real_listdir = os.listdir

    def fail_left_root(path):
        if os.path.abspath(os.fspath(path)) == os.path.abspath(str(left)):
            raise PermissionError("permission denied during scan")
        return real_listdir(path)

    monkeypatch.setattr(os, "listdir", fail_left_root)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    monkeypatch.setattr(SyncCompareWorker, "start", lambda self: self.run())
    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    dlg.asymmetric_cb.setChecked(True)

    dlg._on_compare()

    assert dlg.comp_worker is not None
    assert dlg.comp_worker.scan_errors
    assert dlg.sync_btn.isEnabled() is False
    assert all(item.operation != OP_DELETE_RIGHT for item in dlg.diffs)
    dlg.close()


def test_incomplete_nested_scan_disables_sync(qtbot, twin_dirs, monkeypatch) -> None:
    left, right = twin_dirs
    (left / "nested").mkdir()
    right_nested = right / "nested"
    right_nested.mkdir()
    (right_nested / "right_only.txt").write_text("must not be treated as an empty left directory")
    real_listdir = os.listdir

    def fail_nested(path):
        if os.path.abspath(os.fspath(path)) == os.path.abspath(str(left / "nested")):
            raise OSError("I/O error during nested scan")
        return real_listdir(path)

    monkeypatch.setattr(os, "listdir", fail_nested)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    monkeypatch.setattr(SyncCompareWorker, "start", lambda self: self.run())
    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    dlg.asymmetric_cb.setChecked(True)

    dlg._on_compare()

    assert dlg.comp_worker is not None and dlg.comp_worker.scan_errors
    assert dlg.sync_btn.isEnabled() is False
    assert all(item.operation != OP_DELETE_RIGHT for item in dlg.diffs)
    dlg.close()


def test_sync_compare_rejects_symlink_alias_roots(qtbot, tmp_path, monkeypatch) -> None:
    root = tmp_path / "root"
    root.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(root, target_is_directory=True)
    calls: list[str] = []
    monkeypatch.setattr(SyncCompareWorker, "start", lambda self: calls.append("started"))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    dlg = SyncDirsDialog(str(root), str(alias))
    qtbot.addWidget(dlg)

    dlg._on_compare()

    assert calls == []
    assert dlg.comp_worker is None
    dlg.close()


def test_virtual_filesystem_path_has_clear_unsupported_message(qtbot, twin_dirs, monkeypatch) -> None:
    left, right = twin_dirs
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _parent, _title, message, *args: messages.append(str(message)),
    )
    dlg = SyncDirsDialog("vfs://sftp://example.test/home", str(right))
    qtbot.addWidget(dlg)

    dlg._on_compare()

    assert dlg.comp_worker is None
    assert messages and "local filesystem paths only" in messages[0]
    dlg.close()


def test_sync_aborts_if_destination_appears_as_directory_after_compare(twin_dirs) -> None:
    left, right = twin_dirs
    source = left / "report.txt"
    source.write_text("new source")
    worker = SyncCompareWorker(str(left), str(right), True, False, False)
    captured = []
    worker.finished_compare.connect(captured.append)
    worker.run()
    (right / "report.txt").mkdir()
    marker = right / "report.txt" / "user-data.txt"
    marker.write_text("created after compare")

    executor = SyncExecuteWorker(captured[0], str(left), str(right))
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert marker.read_text() == "created after compare"
    assert results and results[0] == (False, 1)


def test_sync_aborts_if_delete_target_changes_after_compare(twin_dirs) -> None:
    left, right = twin_dirs
    target = right / "remote.txt"
    target.write_text("old remote data")
    worker = SyncCompareWorker(str(left), str(right), True, False, False, asymmetric=True)
    captured = []
    worker.finished_compare.connect(captured.append)
    worker.run()
    target.write_text("user update after compare")

    executor = SyncExecuteWorker(captured[0], str(left), str(right))
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert target.read_text() == "user update after compare"
    assert results and results[0] == (False, 1)


def test_delete_preserves_replacement_swapped_at_rename_boundary(
    twin_dirs, monkeypatch
) -> None:
    left, right = twin_dirs
    target = right / "remote.txt"
    target.write_text("comparison version")
    comparer = SyncCompareWorker(str(left), str(right), True, False, False, asymmetric=True)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()

    real_rename = os.rename
    swapped = False

    def swap_before_quarantine(src, dst, *args, **kwargs):
        nonlocal swapped
        if (
            not swapped
            and src == "remote.txt"
            and str(dst).startswith(".atbcmder-sync-delete-")
            and "src_dir_fd" in kwargs
        ):
            swapped = True
            parent_fd = kwargs["src_dir_fd"]
            real_rename(
                src,
                ".remote.txt-original-held",
                src_dir_fd=parent_fd,
                dst_dir_fd=parent_fd,
            )
            replacement_fd = os.open(
                src,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
                dir_fd=parent_fd,
            )
            with os.fdopen(replacement_fd, "w", encoding="utf-8") as replacement:
                replacement.write("user replacement")
        return real_rename(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "rename", swap_before_quarantine)
    executor = SyncExecuteWorker(captured[0], str(left), str(right))
    monkeypatch.setattr(executor, "_supports_dir_fd", lambda: True)
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert swapped
    assert target.read_text() == "user replacement"
    assert results and results[0] == (False, 1)
    assert not list(right.glob(".atbcmder-sync-delete-*"))
    (right / ".remote.txt-original-held").unlink()


def test_asymmetric_directory_delete_aborts_if_unreviewed_child_appears(
    twin_dirs, monkeypatch
) -> None:
    left, right = twin_dirs
    target_dir = right / "folder"
    target_dir.mkdir()
    original = target_dir / "original.txt"
    original.write_text("reviewed content")
    comparer = SyncCompareWorker(str(left), str(right), False, False, False, asymmetric=True)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()
    assert len(captured[0]) == 1 and captured[0][0].operation == OP_DELETE_RIGHT

    executor = SyncExecuteWorker(captured[0], str(left), str(right))
    real_delete = executor._delete_item
    inserted = False

    def add_unreviewed_child(*args, **kwargs):
        nonlocal inserted
        if not inserted:
            inserted = True
            (target_dir / "new.txt").write_text("user data added after compare")
        return real_delete(*args, **kwargs)

    monkeypatch.setattr(executor, "_delete_item", add_unreviewed_child)
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert original.read_text() == "reviewed content"
    assert (target_dir / "new.txt").read_text() == "user data added after compare"
    assert results and results[0] == (False, 1)


def test_delete_rejects_same_size_and_mtime_file_update_after_compare(twin_dirs) -> None:
    left, right = twin_dirs
    target = right / "remote.txt"
    target.write_text("old-content")
    comparer = SyncCompareWorker(str(left), str(right), True, False, False, asymmetric=True)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()
    original_stat = target.stat()
    target.write_text("new-content")
    os.utime(target, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))

    executor = SyncExecuteWorker(captured[0], str(left), str(right))
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert target.read_text() == "new-content"
    assert results and results[0] == (False, 1)


def test_real_directory_file_conflict_copy_includes_directory_contents(twin_dirs) -> None:
    left, right = twin_dirs
    source_dir = left / "conflict"
    source_dir.mkdir()
    (source_dir / "child.txt").write_text("nested source data")
    (right / "conflict").write_text("destination file")
    comparer = SyncCompareWorker(str(left), str(right), True, False, False)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()
    assert len(captured[0]) == 1 and captured[0][0].operation == OP_CONFLICT
    diff = captured[0][0]._replace(
        operation=OP_COPY_RIGHT, original_operation=OP_COPY_RIGHT
    )

    executor = SyncExecuteWorker(
        [diff], str(left), str(right), allow_type_replacement=True
    )
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert (right / "conflict").is_dir()
    assert (right / "conflict" / "child.txt").read_text() == "nested source data"
    assert results and results[0] == (True, 0)


def test_staging_stays_inside_sync_root_if_destination_parent_moves(
    twin_dirs, tmp_path
) -> None:
    left, right = twin_dirs
    (left / "nested").mkdir()
    payload = left / "nested" / "large.bin"
    payload.write_bytes(b"x" * (2 * 1024 * 1024))
    (right / "nested").mkdir()
    comparer = SyncCompareWorker(str(left), str(right), True, False, False)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()
    diff = next(item for item in captured[0] if item.rel_path == os.path.join("nested", "large.bin"))

    moved_parent = tmp_path / "moved-parent"
    changed = False
    executor = SyncExecuteWorker([diff], str(left), str(right))

    def redirect_on_first_chunk(_path, _copied, _total):
        nonlocal changed
        if changed:
            return
        changed = True
        (right / "nested").rename(moved_parent)
        (right / "nested").symlink_to(moved_parent, target_is_directory=True)

    executor.progress_bytes.connect(redirect_on_first_chunk)
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert changed
    assert not (moved_parent / "large.bin").exists()
    assert not list(moved_parent.glob(".atbcmder-sync-*"))
    assert not list(right.glob(".atbcmder-sync-*"))
    assert results and results[0] == (False, 1)


def test_delete_fails_closed_without_dir_fd_support(twin_dirs, monkeypatch) -> None:
    left, right = twin_dirs
    target = right / "remote.txt"
    target.write_text("preserve me")
    comparer = SyncCompareWorker(str(left), str(right), True, False, False, asymmetric=True)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()

    real_rename = os.rename
    rename_calls = []

    def track_rename(src, dst, *args, **kwargs):
        rename_calls.append((src, dst))
        return real_rename(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "rename", track_rename)
    executor = SyncExecuteWorker(captured[0], str(left), str(right))
    monkeypatch.setattr(executor, "_supports_dir_fd", lambda: False)
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert target.read_text() == "preserve me"
    assert rename_calls == []
    assert results and results[0] == (False, 1)
    assert executor.errors and str(target) in executor.errors[0]


def test_delete_rejects_directory_mode_change_at_quarantine_boundary(
    twin_dirs, monkeypatch
) -> None:
    left, right = twin_dirs
    target = right / "empty-folder"
    target.mkdir(mode=0o755)
    (target / "reviewed.txt").write_text("reviewed content")
    comparer = SyncCompareWorker(str(left), str(right), False, False, False, asymmetric=True)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()

    real_rename = os.rename
    changed = False

    def chmod_before_directory_quarantine(src, dst, *args, **kwargs):
        nonlocal changed
        if (
            not changed
            and src == "empty-folder"
            and str(dst).startswith(".atbcmder-sync-delete-")
            and "src_dir_fd" in kwargs
        ):
            changed = True
            os.chmod(target, 0o711)
        return real_rename(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "rename", chmod_before_directory_quarantine)
    executor = SyncExecuteWorker(captured[0], str(left), str(right))
    monkeypatch.setattr(executor, "_supports_dir_fd", lambda: True)
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert changed
    assert target.is_dir()
    assert stat.S_IMODE(target.stat().st_mode) == 0o711
    assert results and results[0] == (False, 1)


def test_compare_marks_entry_changed_during_decision_as_incomplete(
    twin_dirs, monkeypatch
) -> None:
    from atbcmder.ui.sync_dirs_dlg import _path_snapshot

    left, right = twin_dirs
    target = right / "remote.txt"
    target.write_text("initial state")
    real_snapshot = _path_snapshot
    changed = False

    def change_before_snapshot(path: str, cancel_check=None):
        nonlocal changed
        if os.path.abspath(path) == os.path.abspath(target) and not changed:
            changed = True
            target.write_text("changed during comparison")
        return real_snapshot(path, cancel_check)

    monkeypatch.setattr("atbcmder.core.sync_dirs_workers._path_snapshot", change_before_snapshot)
    worker = SyncCompareWorker(str(left), str(right), True, False, False, asymmetric=True)
    captured = []
    worker.finished_compare.connect(captured.append)
    worker.run()

    assert worker.scan_errors
    assert captured[0][0].snapshot_captured is False


def test_compare_marks_listed_entry_that_disappears_as_incomplete(
    twin_dirs, monkeypatch
) -> None:
    left, right = twin_dirs
    target = right / "remote.txt"
    target.write_text("listed before removal")
    worker = SyncCompareWorker(str(left), str(right), True, False, False, asymmetric=True)
    real_observe = worker._observe_entry

    def remove_before_observe(path: str):
        if os.path.abspath(path) == os.path.abspath(target):
            target.unlink()
        return real_observe(path)

    monkeypatch.setattr(worker, "_observe_entry", remove_before_observe)
    captured = []
    worker.finished_compare.connect(captured.append)
    worker.run()

    assert worker.scan_errors
    assert captured[0] == []


def test_compare_marks_disappeared_nested_directory_as_incomplete(
    twin_dirs, monkeypatch
) -> None:
    left, right = twin_dirs
    target_dir = right / "nested"
    target_dir.mkdir()
    (target_dir / "orphan.txt").write_text("do not infer a deletion")
    worker = SyncCompareWorker(str(left), str(right), True, False, False, asymmetric=True)
    real_list = worker._list_directory
    removed = False

    def remove_before_listing(path: str, expected_to_exist: bool = True):
        nonlocal removed
        if os.path.abspath(path) == os.path.abspath(target_dir) and not removed:
            removed = True
            (target_dir / "orphan.txt").unlink()
            target_dir.rmdir()
        return real_list(path, expected_to_exist)

    monkeypatch.setattr(worker, "_list_directory", remove_before_listing)
    captured = []
    worker.finished_compare.connect(captured.append)
    worker.run()

    assert worker.scan_errors
    assert captured[0] == []


def test_sync_aborts_if_sync_root_is_replaced_after_compare(twin_dirs) -> None:
    left, right = twin_dirs
    (left / "new.txt").write_text("left content")
    comparer = SyncCompareWorker(str(left), str(right), True, False, False)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()

    moved_root = right.parent / "original-right"
    outside_root = right.parent / "outside-right"
    outside_root.mkdir()
    right.rename(moved_root)
    right.symlink_to(outside_root, target_is_directory=True)
    executor = SyncExecuteWorker(captured[0], str(left), str(right))
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert not (outside_root / "new.txt").exists()
    assert results and results[0] == (False, 1)


def test_compare_cancellation_during_snapshot_is_reported_as_cancelled(
    twin_dirs, monkeypatch
) -> None:
    from atbcmder.ui.sync_dirs_dlg import _path_snapshot

    left, right = twin_dirs
    (left / "large-tree").mkdir()
    (left / "large-tree" / "file.txt").write_text("payload")
    worker = SyncCompareWorker(str(left), str(right), True, False, False)
    real_snapshot = _path_snapshot

    def cancel_before_snapshot(path: str, cancel_check=None):
        worker.cancel()
        return real_snapshot(path, cancel_check)

    monkeypatch.setattr("atbcmder.core.sync_dirs_workers._path_snapshot", cancel_before_snapshot)
    captured = []
    worker.finished_compare.connect(captured.append)
    worker.run()

    assert worker.cancelled is True
    assert worker.scan_errors == []
    assert captured == [[]]


def test_type_replacement_requires_explicit_worker_approval(twin_dirs) -> None:
    left, right = twin_dirs
    (left / "conflict").write_text("source file")
    (right / "conflict").mkdir()
    (right / "conflict" / "keep.txt").write_text("existing data")
    comparer = SyncCompareWorker(str(left), str(right), True, False, False)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()
    diff = captured[0][0]._replace(operation=OP_COPY_LEFT)

    executor = SyncExecuteWorker([diff], str(left), str(right))
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert (left / "conflict").read_text() == "source file"
    assert (right / "conflict" / "keep.txt").read_text() == "existing data"
    assert results and results[0] == (False, 1)


def test_failed_type_replacement_commit_restores_existing_directory(twin_dirs, monkeypatch) -> None:
    left, right = twin_dirs
    (left / "conflict").write_text("source file")
    (right / "conflict").mkdir()
    (right / "conflict" / "keep.txt").write_text("existing data")
    comparer = SyncCompareWorker(str(left), str(right), True, False, False)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()
    diff = captured[0][0]._replace(operation=OP_COPY_RIGHT, original_operation=OP_COPY_RIGHT)

    import atbcmder.ui.sync_dirs_dlg as sync_module

    real_link = sync_module.os.link
    failed = False

    def fail_payload_commit(src, dst, *args, **kwargs):
        nonlocal failed
        if src == "payload" and not failed:
            failed = True
            raise OSError("injected commit failure")
        return real_link(src, dst, *args, **kwargs)

    monkeypatch.setattr(sync_module.os, "link", fail_payload_commit)
    executor = SyncExecuteWorker(
        [diff], str(left), str(right), allow_type_replacement=True
    )
    monkeypatch.setattr(executor, "_supports_dir_fd", lambda: True)
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert failed is True
    assert (right / "conflict").is_dir()
    assert (right / "conflict" / "keep.txt").read_text() == "existing data"
    assert not list(right.glob(".atbcmder-sync-backup-*"))
    assert results and results[0] == (False, 1)


def test_asymmetric_toggle_preserves_manual_operation(qtbot, twin_dirs, monkeypatch) -> None:
    left, right = twin_dirs
    (right / "remote.txt").write_text("right only")
    monkeypatch.setattr(SyncCompareWorker, "start", lambda self: self.run())
    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)

    dlg._on_compare()
    row = next(i for i in range(dlg.table.rowCount()) if dlg.table.item(i, 0).text() == "remote.txt")
    item = dlg._find_diff("remote.txt")
    assert item is not None
    dlg._cycle_operation(item, row)
    manual_operation = next(item.operation for item in dlg.diffs if item.rel_path == "remote.txt")

    dlg.asymmetric_cb.setChecked(True)
    dlg.asymmetric_cb.setChecked(False)

    item = next(item for item in dlg.diffs if item.rel_path == "remote.txt")
    assert item.operation == manual_operation
    dlg._restore_default_directions([row])
    assert next(item.operation for item in dlg.diffs if item.rel_path == "remote.txt") == OP_COPY_LEFT
    dlg.close()


def test_sync_does_not_follow_replaced_parent_symlink_outside_root(twin_dirs) -> None:
    left, right = twin_dirs
    nested = right / "nested"
    nested.mkdir()
    target = nested / "remote.txt"
    target.write_text("keep outside-root data")
    comparer = SyncCompareWorker(str(left), str(right), True, False, False, asymmetric=True)
    captured = []
    comparer.finished_compare.connect(captured.append)
    comparer.run()

    moved_tree = right.parent / "moved-tree"
    nested.rename(moved_tree)
    nested.symlink_to(moved_tree, target_is_directory=True)

    executor = SyncExecuteWorker(captured[0], str(left), str(right))
    results = []
    executor.finished_sync.connect(lambda success, message, errors: results.append((success, errors)))
    executor.run()

    assert (moved_tree / "remote.txt").read_text() == "keep outside-root data"
    assert results and results[0] == (False, 1)


def test_default_direction_uses_current_asymmetric_mode(qtbot, twin_dirs, monkeypatch) -> None:
    left, right = twin_dirs
    (left / "same.txt").write_text("older")
    (right / "same.txt").write_text("newer")
    os.utime(left / "same.txt", (1_700_000_000, 1_700_000_000))
    os.utime(right / "same.txt", (1_700_000_100, 1_700_000_100))
    monkeypatch.setattr(SyncCompareWorker, "start", lambda self: self.run())
    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    dlg.asymmetric_cb.setChecked(False)

    dlg._on_compare()
    assert dlg.diffs[0].operation != OP_DO_NOTHING

    dlg.asymmetric_cb.setChecked(True)
    row = next(i for i in range(dlg.table.rowCount()) if dlg.table.item(i, 0).text() == "same.txt")
    dlg._restore_default_directions([row])

    assert dlg.diffs[0].operation == OP_DO_NOTHING
    dlg.close()


def test_content_compare_does_not_reuse_stale_stat_cache(twin_dirs) -> None:
    left, right = twin_dirs
    l_file = left / "same.txt"
    r_file = right / "same.txt"
    l_file.write_text("same")
    r_file.write_text("same")
    fixed_time = 1_700_000_000
    os.utime(l_file, (fixed_time, fixed_time))
    os.utime(r_file, (fixed_time, fixed_time))
    filecmp.clear_cache()

    first = SyncCompareWorker(str(left), str(right), True, True, False)
    first_results = []
    first.finished_compare.connect(first_results.append)
    first.run()
    assert first_results[0][0].operation == OP_EQUAL

    l_file.write_text("diff")
    os.utime(l_file, (fixed_time, fixed_time))
    second = SyncCompareWorker(str(left), str(right), True, True, False)
    second_results = []
    second.finished_compare.connect(second_results.append)
    second.run()

    assert second_results[0][0].operation == OP_CONFLICT


def test_content_compare_checks_symlink_targets_instead_of_link_file_metadata(twin_dirs) -> None:
    left, right = twin_dirs
    (left / "link").symlink_to("left-target")
    (right / "link").symlink_to("rght-target")
    fixed_time = 1_700_000_000
    os.utime(left / "link", (fixed_time, fixed_time), follow_symlinks=False)
    os.utime(right / "link", (fixed_time, fixed_time), follow_symlinks=False)

    worker = SyncCompareWorker(str(left), str(right), True, True, False)
    results = []
    worker.finished_compare.connect(results.append)
    worker.run()

    assert results[0][0].operation == OP_CONFLICT


def test_diff_lookup_index_tracks_bulk_replacements(twin_dirs) -> None:
    left, right = twin_dirs
    dlg = SyncDirsDialog(str(left), str(right))
    item = SyncDiffItem("one.txt", OP_DO_NOTHING, "skip", str(left / "one.txt"), str(right / "one.txt"))
    dlg._set_diffs([item])

    assert dlg._find_diff("one.txt") == item
    updated = item._replace(operation=OP_DELETE_RIGHT)
    dlg._replace_diff("one.txt", updated)
    assert dlg._find_diff("one.txt") == updated
    dlg.close()


def test_sync_requires_comparison_after_settings_change(qtbot, twin_dirs, monkeypatch) -> None:
    left, right = twin_dirs
    (left / "source.txt").write_text("data")
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _parent, _title, message, *args: messages.append(str(message)),
    )
    dlg = SyncDirsDialog(str(left), str(right))
    qtbot.addWidget(dlg)
    dlg._on_compare()
    qtbot.waitUntil(lambda: dlg._comparison_complete and dlg.compare_btn.isEnabled(), timeout=5000)
    assert dlg.sync_btn.isEnabled() is True
    dlg.recursive_cb.setChecked(not dlg.recursive_cb.isChecked())

    assert dlg.sync_btn.isEnabled() is False
    dlg._on_sync()

    assert messages and "Compare again" in messages[0]
    assert dlg.exec_worker is None
    dlg.close()
