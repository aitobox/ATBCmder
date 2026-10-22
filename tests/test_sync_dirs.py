"""
Tests for atbcmder.ui.sync_dirs_dlg.

Exercises the comparison engine (SyncCompareWorker) and execution engine
(SyncExecuteWorker) to ensure accuracy, robustness, and safety.
"""
from __future__ import annotations

import os
import stat
import time

import pytest

from atbcmder.ui.sync_dirs_dlg import (
    SyncCompareWorker,
    SyncExecuteWorker,
    SyncDiffItem,
    SyncTableWidgetItem,
    SyncPerformDialog,
    SyncErrorsDialog,
    OverwriteConfirmDialog,
    SyncDirsDialog,
    OP_EQUAL,
    OP_COPY_RIGHT,
    OP_COPY_LEFT,
    OP_DELETE_RIGHT,
    OP_DELETE_LEFT,
    OP_DELETE_BOTH,
    OP_CONFLICT,
    OP_DO_NOTHING,
    _format_file_size,
    _format_mtime,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run_compare(
    left: str,
    right: str,
    *,
    recursive: bool = True,
    by_content: bool = False,
    ignore_date: bool = False,
    asymmetric: bool = False,
    file_filter: str = "",
    selected_items: set[str] | list[str] | None = None,
) -> list[SyncDiffItem]:
    """Create a worker, run it synchronously, and return results."""
    captured: list[list[SyncDiffItem]] = []

    worker = SyncCompareWorker(
        left_dir=left,
        right_dir=right,
        recursive=recursive,
        by_content=by_content,
        ignore_date=ignore_date,
        asymmetric=asymmetric,
        file_filter=file_filter,
        selected_items=selected_items,
    )
    worker.finished_compare.connect(lambda r: captured.append(r))
    worker.run()

    assert len(captured) == 1, "finished_compare must fire exactly once"
    return captured[0]


def _run_execute(
    diffs: list[SyncDiffItem],
    *,
    left_dir: str = "",
    right_dir: str = "",
    confirm_overwrites: bool = False,
    allow_type_replacement: bool = False,
) -> tuple[bool, str, int]:
    """Execute a list of diffs synchronously and return (success, message, error_count)."""
    captured: list[tuple[bool, str, int]] = []

    worker = SyncExecuteWorker(
        diffs,
        left_dir=left_dir,
        right_dir=right_dir,
        confirm_overwrites=confirm_overwrites,
        allow_type_replacement=allow_type_replacement,
    )
    worker.finished_sync.connect(lambda s, m, e: captured.append((s, m, e)))
    worker.run()

    assert len(captured) == 1, "finished_sync must fire exactly once"
    return captured[0]


def _op_set(results: list[SyncDiffItem]) -> dict[str, str]:
    """Return {rel_path: operation} dict from results."""
    return {r.rel_path: r.operation for r in results}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def twin_dirs(tmp_path):
    """Create left/ and right/ directories under tmp_path and return them."""
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    return left, right


# ---------------------------------------------------------------------------
# Tests — basic comparison & path integrity
# ---------------------------------------------------------------------------

class TestSyncCompareBasic:
    """Core comparison scenarios."""

    def test_identical_files(self, twin_dirs):
        """Two identical files → OP_EQUAL."""
        left, right = twin_dirs
        (left / "a.txt").write_text("hello")
        (right / "a.txt").write_text("hello")
        t = time.time()
        os.utime(left / "a.txt", (t, t))
        os.utime(right / "a.txt", (t, t))

        results = _run_compare(str(left), str(right))
        ops = _op_set(results)
        assert ops["a.txt"] == OP_EQUAL

    def test_left_only_file(self, twin_dirs):
        """File only in left → OP_COPY_RIGHT (Both paths must be valid absolute paths)."""
        left, right = twin_dirs
        (left / "only_left.txt").write_text("data")

        results = _run_compare(str(left), str(right))
        assert len(results) == 1
        item = results[0]
        assert item.rel_path == "only_left.txt"
        assert item.operation == OP_COPY_RIGHT
        assert item.left_path == str(left / "only_left.txt")
        assert item.right_path == str(right / "only_left.txt")
        assert os.path.exists(item.left_path)
        assert not os.path.exists(item.right_path)

    def test_right_only_file_symmetric(self, twin_dirs):
        """File only in right in symmetric mode → OP_COPY_LEFT."""
        left, right = twin_dirs
        (right / "only_right.txt").write_text("data")

        results = _run_compare(str(left), str(right), asymmetric=False)
        assert len(results) == 1
        item = results[0]
        assert item.rel_path == "only_right.txt"
        assert item.operation == OP_COPY_LEFT
        assert item.left_path == str(left / "only_right.txt")
        assert item.right_path == str(right / "only_right.txt")
        assert not os.path.exists(item.left_path)
        assert os.path.exists(item.right_path)

    def test_left_newer(self, twin_dirs):
        """Left is newer → OP_COPY_RIGHT."""
        left, right = twin_dirs
        (left / "f.txt").write_text("new content")
        (right / "f.txt").write_text("old content")
        now = time.time()
        os.utime(right / "f.txt", (now - 100, now - 100))
        os.utime(left / "f.txt", (now, now))

        results = _run_compare(str(left), str(right))
        ops = _op_set(results)
        assert ops["f.txt"] == OP_COPY_RIGHT

    def test_right_newer_symmetric(self, twin_dirs):
        """Right is newer in symmetric mode → OP_COPY_LEFT."""
        left, right = twin_dirs
        (left / "f.txt").write_text("old content")
        (right / "f.txt").write_text("new content")
        now = time.time()
        os.utime(left / "f.txt", (now - 100, now - 100))
        os.utime(right / "f.txt", (now, now))

        results = _run_compare(str(left), str(right), asymmetric=False)
        ops = _op_set(results)
        assert ops["f.txt"] == OP_COPY_LEFT

    def test_by_content_equal(self, twin_dirs):
        """Same content with different mtime → OP_EQUAL when by_content=True."""
        left, right = twin_dirs
        (left / "f.txt").write_text("same")
        (right / "f.txt").write_text("same")
        now = time.time()
        os.utime(left / "f.txt", (now - 100, now - 100))
        os.utime(right / "f.txt", (now, now))

        results = _run_compare(str(left), str(right), by_content=True)
        ops = _op_set(results)
        assert ops["f.txt"] == OP_EQUAL

    def test_by_content_different(self, twin_dirs):
        """Different content with by_content=True → respects mtime."""
        left, right = twin_dirs
        (left / "f.txt").write_text("aaa")
        (right / "f.txt").write_text("bbb")
        now = time.time()
        os.utime(left / "f.txt", (now, now))
        os.utime(right / "f.txt", (now - 100, now - 100))

        results = _run_compare(str(left), str(right), by_content=True)
        ops = _op_set(results)
        assert ops["f.txt"] == OP_COPY_RIGHT


# ---------------------------------------------------------------------------
# Tests — Asymmetric Sync Safety (Critical Regression)
# ---------------------------------------------------------------------------

class TestSyncAsymmetricSafety:
    """Ensure asymmetric mode (Left -> Right Mirror) does not delete newer right files."""

    def test_asymmetric_right_only_is_marked_for_deletion(self, twin_dirs):
        """Right-only file in asymmetric mode → OP_DELETE_RIGHT."""
        left, right = twin_dirs
        (right / "extra.txt").write_text("should be deleted")

        results = _run_compare(str(left), str(right), asymmetric=True)
        assert len(results) == 1
        assert results[0].operation == OP_DELETE_RIGHT
        assert results[0].rel_path == "extra.txt"

    def test_asymmetric_right_newer_is_protected_and_skipped(self, twin_dirs):
        """CRITICAL: If a file exists on both sides but right is newer,
        asymmetric mode MUST NOT delete it or copy it left. It must be OP_DO_NOTHING."""
        left, right = twin_dirs
        (left / "work.txt").write_text("older")
        (right / "work.txt").write_text("newer user edits")
        now = time.time()
        os.utime(left / "work.txt", (now - 100, now - 100))
        os.utime(right / "work.txt", (now, now))

        results = _run_compare(str(left), str(right), asymmetric=True)
        assert len(results) == 1
        assert results[0].operation == OP_DO_NOTHING


# ---------------------------------------------------------------------------
# Tests — Execution Engine & SameFileError Prevention
# ---------------------------------------------------------------------------

class TestSyncExecution:
    """Verify actual file sync execution."""

    def test_sync_execute_left_only_no_same_file_error(self, twin_dirs):
        """CRITICAL: Copying a left-only file must succeed without SameFileError."""
        left, right = twin_dirs
        (left / "new_file.txt").write_text("content from left")

        results = _run_compare(str(left), str(right))
        assert len(results) == 1
        assert results[0].operation == OP_COPY_RIGHT

        success, msg, errors = _run_execute(results)
        assert success is True
        assert errors == 0
        assert (right / "new_file.txt").exists()
        assert (right / "new_file.txt").read_text() == "content from left"

    def test_sync_execute_asymmetric_deletes_right_only(self, twin_dirs):
        """Asymmetric sync must delete right-only files."""
        left, right = twin_dirs
        (right / "orphan.txt").write_text("to delete")

        results = _run_compare(str(left), str(right), asymmetric=True)
        assert len(results) == 1
        assert results[0].operation == OP_DELETE_RIGHT

        success, msg, errors = _run_execute(results)
        assert success is True
        assert errors == 0
        assert not (right / "orphan.txt").exists()

    def test_sync_execute_handles_readonly_target(self, twin_dirs):
        """Overwriting a read-only file at destination must succeed."""
        left, right = twin_dirs
        l_file = left / "doc.txt"
        r_file = right / "doc.txt"
        l_file.write_text("new version")
        r_file.write_text("old read-only version")

        # Set read-only on destination
        os.chmod(r_file, stat.S_IREAD)

        now = time.time()
        os.utime(l_file, (now, now))
        os.utime(r_file, (now - 100, now - 100))

        results = _run_compare(str(left), str(right))
        success, msg, errors = _run_execute(results)
        assert success is True
        assert errors == 0
        assert r_file.read_text() == "new version"

    def test_sync_execute_empty_directory(self, twin_dirs):
        """Empty directory on left is created on right."""
        left, right = twin_dirs
        (left / "empty_dir").mkdir()

        results = _run_compare(str(left), str(right))
        assert len(results) == 1
        assert results[0].is_directory is True

        success, msg, errors = _run_execute(results)
        assert success is True
        assert errors == 0
        assert (right / "empty_dir").is_dir()


# ---------------------------------------------------------------------------
# Tests — Directory recursion & filtering
# ---------------------------------------------------------------------------

class TestSyncDirectoriesAndFilters:
    """Directory tree traversal and filtering tests."""

    def test_recursive_discovery_into_subdirectories(self, twin_dirs):
        """When a folder exists on left, its files are individual records."""
        left, right = twin_dirs
        sub = left / "package"
        sub.mkdir()
        (sub / "mod1.py").write_text("a")
        (sub / "mod2.py").write_text("b")

        results = _run_compare(str(left), str(right), recursive=True)
        rel_paths = {r.rel_path for r in results}
        assert os.path.join("package", "mod1.py") in rel_paths
        assert os.path.join("package", "mod2.py") in rel_paths

    def test_filter_applies_inside_subdirectories(self, twin_dirs):
        """File filter must apply to files inside subdirectories."""
        left, right = twin_dirs
        sub = left / "src"
        sub.mkdir()
        (sub / "code.py").write_text("python")
        (sub / "notes.txt").write_text("text")

        results = _run_compare(str(left), str(right), file_filter="*.py")
        rel_paths = {r.rel_path for r in results}
        assert os.path.join("src", "code.py") in rel_paths
        assert os.path.join("src", "notes.txt") not in rel_paths

    def test_semicolon_separated_filter(self, twin_dirs):
        """Multiple extensions separated by semicolon."""
        left, right = twin_dirs
        (left / "a.py").write_text("1")
        (left / "b.txt").write_text("2")
        (left / "c.log").write_text("3")

        results = _run_compare(str(left), str(right), file_filter="*.py;*.txt")
        rel_paths = {r.rel_path for r in results}
        assert "a.py" in rel_paths
        assert "b.txt" in rel_paths
        assert "c.log" not in rel_paths


# ---------------------------------------------------------------------------
# Tests — Metadata Formatting
# ---------------------------------------------------------------------------

class TestSyncMetadata:
    """Metadata extraction and formatting."""

    def test_stat_populated_correctly(self, twin_dirs):
        """Size and mtime must be populated in SyncDiffItem."""
        left, right = twin_dirs
        (left / "doc.txt").write_text("12345")

        results = _run_compare(str(left), str(right))
        assert len(results) == 1
        item = results[0]
        assert item.left_size == 5
        assert item.left_mtime > 0
        assert item.right_size == -1

    def test_format_helpers(self):
        """Test formatting utilities."""
        assert _format_file_size(-1) == ""
        assert _format_file_size(100) == "100 B"
        assert _format_file_size(2048) == "2.0 KB"
        assert _format_file_size(5 * 1024 * 1024) == "5.0 MB"

        assert _format_mtime(0) == ""
        assert len(_format_mtime(1700000000)) == 19


# ---------------------------------------------------------------------------
# Tests — Dialog UI Interaction (qtbot)
# ---------------------------------------------------------------------------

from atbcmder.ui.sync_dirs_dlg import SyncDirsDialog


class TestSyncDialogUI:
    """UI integration tests for SyncDirsDialog using qtbot."""

    def test_dialog_layout_and_columns(self, qtbot, twin_dirs):
        left, right = twin_dirs
        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        # Check 7 columns
        assert dlg.table.columnCount() == 7
        assert dlg.left_dir_edit.text() == str(left)
        assert dlg.right_dir_edit.text() == str(right)

    def test_dialog_compare_and_filter(self, qtbot, twin_dirs):
        left, right = twin_dirs
        (left / "f1.txt").write_text("aaa")
        (right / "f2.txt").write_text("bbb")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        # Trigger compare
        dlg._on_compare()
        # Wait until the worker finishes AND the main thread processes the signal and populates the table
        qtbot.waitUntil(
            lambda: dlg.compare_btn.isEnabled() and dlg.table.rowCount() == 2,
            timeout=20000,
        )

        assert len(dlg.diffs) == 2
        assert dlg.table.rowCount() == 2
        dlg.close()

    def test_dialog_operation_cycling(self, qtbot, twin_dirs):
        left, right = twin_dirs
        (left / "f1.txt").write_text("aaa")
        (right / "f1.txt").write_text("bbbb")
        os.utime(str(left / "f1.txt"), (2000000000, 2000000000))
        os.utime(str(right / "f1.txt"), (1000000000, 1000000000))

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        dlg._on_compare()
        qtbot.waitUntil(
            lambda: dlg.compare_btn.isEnabled() and dlg.table.rowCount() == 1,
            timeout=20000,
        )

        assert dlg.table.rowCount() == 1
        assert dlg.table.item(0, 3) is not None
        # Initial operation is OP_COPY_RIGHT ("->")
        assert dlg.table.item(0, 3).text() == OP_COPY_RIGHT

        # Double click col 3 (Direction) -> OP_COPY_LEFT ("<-")
        dlg._on_cell_double_clicked(0, 3)
        assert dlg.table.item(0, 3) is not None
        assert dlg.table.item(0, 3).text() == OP_COPY_LEFT

        # Double click col 3 again -> OP_DO_NOTHING ("--")
        dlg._on_cell_double_clicked(0, 3)
        assert dlg.table.item(0, 3) is not None
        assert dlg.table.item(0, 3).text() == OP_DO_NOTHING

        # Double click col 3 -> OP_DELETE_RIGHT ("X-")
        dlg._on_cell_double_clicked(0, 3)
        assert dlg.table.item(0, 3).text() == OP_DELETE_RIGHT

        # Double click col 3 -> OP_DELETE_LEFT ("-X")
        dlg._on_cell_double_clicked(0, 3)
        assert dlg.table.item(0, 3).text() == OP_DELETE_LEFT

        # Double click col 3 -> OP_DELETE_BOTH ("X-X")
        dlg._on_cell_double_clicked(0, 3)
        assert dlg.table.item(0, 3).text() == OP_DELETE_BOTH
        assert dlg.table.item(0, 6).text() == "Delete on Both"
        from PySide6.QtGui import QColor
        assert dlg.table.item(0, 3).foreground().color() == QColor(204, 0, 0)

        # Double click col 3 -> wraps back to OP_COPY_RIGHT ("->")
        dlg._on_cell_double_clicked(0, 3)
        assert dlg.table.item(0, 3).text() == OP_COPY_RIGHT
        dlg.close()

    def test_dialog_asymmetric_checkbox_updates_table(self, qtbot, twin_dirs):
        left, right = twin_dirs
        (right / "orphan.txt").write_text("only on right")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        # In symmetric mode, right-only is OP_COPY_LEFT
        dlg._on_compare()
        qtbot.waitUntil(
            lambda: dlg.compare_btn.isEnabled() and dlg.table.rowCount() == 1,
            timeout=20000,
        )

        assert dlg.table.item(0, 3) is not None
        assert dlg.table.item(0, 3).text() == OP_COPY_LEFT

        # Toggle asymmetric checkbox
        dlg.asymmetric_cb.setChecked(True)
        # Should now be OP_DELETE_RIGHT ("X-")
        assert dlg.table.item(0, 3) is not None
        assert dlg.table.item(0, 3).text() == OP_DELETE_RIGHT
        dlg.close()

    def test_dialog_has_synced_accept_behavior(self, qtbot, twin_dirs):
        left, right = twin_dirs
        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        assert dlg.has_synced is False
        dlg.has_synced = True
        dlg.close()
        assert dlg.result() == SyncDirsDialog.DialogCode.Accepted


# ---------------------------------------------------------------------------
# Tests — Advanced Compare & Selection
# ---------------------------------------------------------------------------

class TestSyncCompareAdvanced:
    """Advanced comparison tests including selected items filtering and heterogeneous flags."""

    def test_compare_selected_items_filter(self, twin_dirs):
        """Selected items parameter restricts root scanning to only those names."""
        left, right = twin_dirs
        (left / "include1.txt").write_text("1")
        (left / "include2.txt").write_text("2")
        (left / "exclude.txt").write_text("3")

        results = _run_compare(str(left), str(right), selected_items=["include1.txt", "include2.txt"])
        rel_paths = {r.rel_path for r in results}
        assert rel_paths == {"include1.txt", "include2.txt"}

    def test_compare_heterogeneous_flags(self, twin_dirs):
        """Heterogeneous items record left_is_dir and right_is_dir properly."""
        left, right = twin_dirs
        # left is file, right is directory
        (left / "item").write_text("hello")
        (right / "item").mkdir()
        (right / "item" / "sub.txt").write_text("child")

        results = _run_compare(str(left), str(right))
        item_diff = [r for r in results if r.rel_path == "item"]
        assert len(item_diff) == 1
        assert item_diff[0].left_is_dir is False
        assert item_diff[0].right_is_dir is True


# ---------------------------------------------------------------------------
# Tests — Advanced Execution (Heterogeneous & Empty Directory Cleanup)
# ---------------------------------------------------------------------------

class TestSyncExecutionAdvanced:
    """Execution edge cases: heterogeneous overwrites, asymmetric parent dir pruning, overwrite confirmation."""

    def test_asymmetric_cleans_up_parent_empty_directories(self, twin_dirs):
        """In asymmetric mode, deleting nested orphan files on right prunes empty parent directories."""
        left, right = twin_dirs
        nested_dir = right / "a" / "b" / "c"
        nested_dir.mkdir(parents=True)
        orphan_file = nested_dir / "orphan.txt"
        orphan_file.write_text("delete me")

        results = _run_compare(str(left), str(right), asymmetric=True)
        assert len(results) == 1
        assert results[0].operation == OP_DELETE_RIGHT

        success, msg, errors = _run_execute(results, left_dir=str(left), right_dir=str(right))
        assert success is True
        assert errors == 0
        assert not orphan_file.exists()
        # Parent directories a/b/c, a/b, and a should all be pruned since they are now empty
        assert not (right / "a").exists()

    def test_heterogeneous_file_overwrites_directory(self, twin_dirs):
        """A file replacing an existing directory cleans up the directory first."""
        left, right = twin_dirs
        # Left has a file
        (left / "conflict").write_text("i am a file")
        # Right has a directory with content
        target_dir = right / "conflict"
        target_dir.mkdir()
        (target_dir / "sub.txt").write_text("sub")

        diff = SyncDiffItem(
            rel_path="conflict",
            operation=OP_COPY_RIGHT,
            description="Type conflict",
            left_path=str(left / "conflict"),
            right_path=str(right / "conflict"),
            is_directory=False,
            left_is_dir=False,
            right_is_dir=True,
        )

        success, msg, errors = _run_execute(
            [diff], left_dir=str(left), right_dir=str(right), allow_type_replacement=True
        )
        assert success is True
        assert errors == 0
        assert (right / "conflict").is_file()
        assert (right / "conflict").read_text() == "i am a file"

    def test_heterogeneous_directory_overwrites_file(self, twin_dirs):
        """A directory replacing an existing file unlinks the file first."""
        left, right = twin_dirs
        # Left has a directory with content
        src_dir = left / "conflict"
        src_dir.mkdir()
        (src_dir / "sub.txt").write_text("sub content")
        # Right has a file
        (right / "conflict").write_text("i am a file")

        diff_dir = SyncDiffItem(
            rel_path="conflict",
            operation=OP_COPY_RIGHT,
            description="Type conflict",
            left_path=str(src_dir),
            right_path=str(right / "conflict"),
            is_directory=True,
            left_is_dir=True,
            right_is_dir=False,
        )
        diff_file = SyncDiffItem(
            rel_path=os.path.join("conflict", "sub.txt"),
            operation=OP_COPY_RIGHT,
            description="New file",
            left_path=str(src_dir / "sub.txt"),
            right_path=str(right / "conflict" / "sub.txt"),
            is_directory=False,
            left_is_dir=False,
            right_is_dir=False,
        )

        success, msg, errors = _run_execute(
            [diff_dir, diff_file], left_dir=str(left), right_dir=str(right), allow_type_replacement=True
        )
        assert success is True
        assert errors == 0
        assert (right / "conflict").is_dir()
        assert (right / "conflict" / "sub.txt").read_text() == "sub content"

    def test_execute_overwrite_confirm_skip(self, twin_dirs):
        """When confirm_overwrites is True and user selects skip, file is skipped."""
        left, right = twin_dirs
        (left / "f.txt").write_text("new content")
        (right / "f.txt").write_text("old content")

        diff = SyncDiffItem(
            rel_path="f.txt",
            operation=OP_COPY_RIGHT,
            description="Left is newer",
            left_path=str(left / "f.txt"),
            right_path=str(right / "f.txt"),
        )

        worker = SyncExecuteWorker(
            [diff],
            left_dir=str(left),
            right_dir=str(right),
            confirm_overwrites=True,
        )

        def handle_confirm(src, dst, src_sz, src_mt, dst_sz, dst_mt, event, response_holder):
            response_holder[0] = "skip"
            event.set()

        worker.request_overwrite_confirm.connect(handle_confirm)
        captured = []
        worker.finished_sync.connect(lambda s, m, e: captured.append((s, m, e)))
        worker.run()

        assert len(captured) == 1
        assert (right / "f.txt").read_text() == "old content"

    def test_sync_execute_delete_both(self, twin_dirs):
        """OP_DELETE_BOTH must delete the item on both left and right sides."""
        left, right = twin_dirs
        (left / "obsolete.txt").write_text("left copy")
        (right / "obsolete.txt").write_text("right copy")

        diff = SyncDiffItem(
            rel_path="obsolete.txt",
            operation=OP_DELETE_BOTH,
            description="Delete on Both",
            left_path=str(left / "obsolete.txt"),
            right_path=str(right / "obsolete.txt"),
            left_size=9,
            right_size=10,
        )

        success, msg, errors = _run_execute([diff], left_dir=str(left), right_dir=str(right))
        assert success is True
        assert errors == 0
        assert not (left / "obsolete.txt").exists()
        assert not (right / "obsolete.txt").exists()

    def test_sync_execute_delete_both_directory_and_pruning(self, twin_dirs):
        """OP_DELETE_BOTH handles directories and prunes empty parents on both sides."""
        left, right = twin_dirs
        left_sub = left / "parent" / "sub"
        right_sub = right / "parent" / "sub"
        left_sub.mkdir(parents=True)
        right_sub.mkdir(parents=True)
        (left_sub / "file.txt").write_text("left")
        (right_sub / "file.txt").write_text("right")

        diff = SyncDiffItem(
            rel_path="parent/sub",
            operation=OP_DELETE_BOTH,
            description="Delete on Both",
            left_path=str(left_sub),
            right_path=str(right_sub),
            is_directory=True,
            left_is_dir=True,
            right_is_dir=True,
        )

        success, msg, errors = _run_execute([diff], left_dir=str(left), right_dir=str(right))
        assert success is True
        assert errors == 0
        assert not left_sub.exists()
        assert not right_sub.exists()
        assert not (left / "parent").exists()
        assert not (right / "parent").exists()


# ---------------------------------------------------------------------------
# Tests — SyncPerformDialog and Table Sorting
# ---------------------------------------------------------------------------

class TestSyncPerformDialogAndSorting:
    """Tests for SyncPerformDialog options and SyncTableWidgetItem numeric sorting."""

    def test_sync_perform_dialog_filtering(self, qtbot, twin_dirs):
        left, right = twin_dirs
        (left / "l_file.txt").write_text("left")
        (right / "r_file.txt").write_text("right")

        diffs = [
            SyncDiffItem("r_file.txt", OP_COPY_LEFT, "Right only", str(left / "r_file.txt"), str(right / "r_file.txt")),
            SyncDiffItem("l_file.txt", OP_COPY_RIGHT, "Left only", str(left / "l_file.txt"), str(right / "l_file.txt")),
            SyncDiffItem("del_r.txt", OP_DELETE_RIGHT, "Delete right", str(left / "del_r.txt"), str(right / "del_r.txt")),
            SyncDiffItem("del_l.txt", OP_DELETE_LEFT, "Delete left", str(left / "del_l.txt"), str(right / "del_l.txt")),
        ]
        dlg = SyncPerformDialog(
            diffs=diffs,
            left_dir=str(left),
            right_dir=str(right),
        )
        qtbot.addWidget(dlg)

        # Default all enabled
        enabled = dlg.enabled_operations()
        assert OP_COPY_RIGHT in enabled
        assert OP_COPY_LEFT in enabled
        assert OP_DELETE_RIGHT in enabled
        assert OP_DELETE_LEFT in enabled

        # Uncheck copy left
        dlg.chk_copy_left.setChecked(False)
        enabled = dlg.enabled_operations()
        assert OP_COPY_LEFT not in enabled
        assert OP_COPY_RIGHT in enabled

    def test_sync_perform_dialog_delete_both(self, qtbot, twin_dirs):
        left, right = twin_dirs
        diffs = [
            SyncDiffItem(
                "del_b.txt",
                OP_DELETE_BOTH,
                "Delete both",
                str(left / "del_b.txt"),
                str(right / "del_b.txt"),
            ),
        ]
        dlg = SyncPerformDialog(
            diffs=diffs,
            left_dir=str(left),
            right_dir=str(right),
        )
        qtbot.addWidget(dlg)

        assert dlg.del_b == 1
        assert dlg.chk_delete_both.isChecked() is True
        assert dlg.chk_delete_both.isEnabled() is True
        assert OP_DELETE_BOTH in dlg.enabled_operations()

        dlg.chk_delete_both.setChecked(False)
        assert OP_DELETE_BOTH not in dlg.enabled_operations()

    def test_table_sorting_numeric(self):
        """SyncTableWidgetItem sorts values numerically using UserRole."""
        from PySide6.QtCore import Qt

        item_small = SyncTableWidgetItem("500 B")
        item_small.setData(Qt.ItemDataRole.UserRole, 500)

        item_large = SyncTableWidgetItem("20 KB")
        item_large.setData(Qt.ItemDataRole.UserRole, 20480)

        # Lexicographically, "20 KB" < "500 B" (2 < 5).
        # But numerically item_small (500) < item_large (20480).
        assert item_small < item_large
        assert not (item_large < item_small)


# ---------------------------------------------------------------------------
# Tests — Dialog UI Context Menu & Selected Filtering
# ---------------------------------------------------------------------------

class TestSyncDialogAdvancedUI:
    """UI actions: context menu operations, reverse, default, clipboard."""

    def test_dialog_only_selected_mode(self, qtbot, twin_dirs):
        left, right = twin_dirs
        (left / "f1.txt").write_text("1")
        (left / "f2.txt").write_text("2")

        dlg = SyncDirsDialog(str(left), str(right), selected_items=["f1.txt"])
        qtbot.addWidget(dlg)

        assert dlg.only_selected_cb.isChecked() is True

        dlg._on_compare()
        qtbot.waitUntil(
            lambda: dlg.compare_btn.isEnabled() and dlg.table.rowCount() == 1,
            timeout=20000,
        )
        assert dlg.table.rowCount() == 1
        assert dlg.table.item(0, 0).text() == "f1.txt"
        dlg.close()

    def test_dialog_context_menu_actions(self, qtbot, monkeypatch, twin_dirs):
        left, right = twin_dirs
        (left / "f1.txt").write_text("hello")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        dlg._on_compare()
        qtbot.waitUntil(
            lambda: dlg.compare_btn.isEnabled() and dlg.table.rowCount() == 1,
            timeout=20000,
        )

        # Select row 0
        dlg.table.selectRow(0)

        # Reverse direction (-> becomes <-)
        dlg._reverse_directions([0])
        assert dlg.diffs[0].operation == OP_COPY_LEFT
        assert dlg.table.item(0, 3).text() == OP_COPY_LEFT

        # Reset to default direction (was OP_COPY_RIGHT ->)
        dlg._restore_default_directions([0])
        assert dlg.diffs[0].operation == OP_COPY_RIGHT
        assert dlg.table.item(0, 3).text() == OP_COPY_RIGHT

        # Test Delete on Both (X-X) via context menu
        dlg.table.selectRow(0)
        from PySide6.QtWidgets import QMenu
        from PySide6.QtCore import QPoint
        executed_menu = None

        class MockMenu(QMenu):
            def exec(self, *args):
                nonlocal executed_menu
                executed_menu = self
                return None

        monkeypatch.setattr("atbcmder.ui.sync_dirs_dlg.QMenu", MockMenu)
        dlg._show_context_menu(QPoint(10, 10))
        assert executed_menu is not None
        act_db = next(a for a in executed_menu.actions() if "X-X" in a.text())
        act_db.trigger()
        assert dlg.diffs[0].operation == OP_DELETE_BOTH
        assert dlg.table.item(0, 3).text() == OP_DELETE_BOTH

        # Test copy to clipboard
        dlg._copy_selection_to_clipboard()
        from PySide6.QtWidgets import QApplication
        clip_text = QApplication.clipboard().text()
        assert "f1.txt" in clip_text
        dlg.close()

    def test_filter_decoupling_and_duplicates_singles(self, qtbot, twin_dirs):
        """Check that delete filter is separated from copy left and duplicates/singles can filter."""
        left, right = twin_dirs
        (left / "f_equal.txt").write_text("same")
        (right / "f_equal.txt").write_text("same")
        (left / "f_left.txt").write_text("left")
        (right / "f_right.txt").write_text("right")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 3, timeout=20000)

        # By default, duplicates and singles are checked
        assert dlg.show_duplicates_cb.isChecked() is True
        assert dlg.show_singles_cb.isChecked() is True

        # Uncheck singles -> only duplicates should remain visible (if matching op filter)
        dlg.show_equal_cb.setChecked(True)
        dlg.show_singles_cb.setChecked(False)
        # Only f_equal.txt is a duplicate
        visible_rel_paths = [dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())]
        assert "f_equal.txt" in visible_rel_paths
        assert "f_left.txt" not in visible_rel_paths
        assert "f_right.txt" not in visible_rel_paths

        # Re-check singles, reset equal filter
        dlg.show_singles_cb.setChecked(True)
        dlg.show_equal_cb.setChecked(False)

        # Set f_right.txt to OP_DELETE_BOTH and f_left.txt to OP_COPY_LEFT
        for i, d in enumerate(dlg.diffs):
            if d.rel_path == "f_right.txt":
                dlg.diffs[i] = d._replace(operation=OP_DELETE_BOTH)
            elif d.rel_path == "f_left.txt":
                dlg.diffs[i] = d._replace(operation=OP_COPY_LEFT)

        dlg._apply_display_filter()
        # Both copy left and delete are checked
        visible_rel_paths = [dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())]
        assert "f_right.txt" in visible_rel_paths
        assert "f_left.txt" in visible_rel_paths

        # Uncheck delete filter -> f_right.txt (OP_DELETE_BOTH) hidden even though show_copy_left_cb is checked
        dlg.show_delete_cb.setChecked(False)
        visible_rel_paths = [dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())]
        assert "f_right.txt" not in visible_rel_paths
        assert "f_left.txt" in visible_rel_paths

        # Uncheck copy left, check delete -> f_left.txt hidden, f_right.txt visible
        dlg.show_copy_left_cb.setChecked(False)
        dlg.show_delete_cb.setChecked(True)
        visible_rel_paths = [dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())]
        assert "f_right.txt" in visible_rel_paths
        assert "f_left.txt" not in visible_rel_paths

        dlg.close()

    def test_sync_dialog_config_persistence_and_interlock(self, qtbot, twin_dirs):
        """Test that sync dialog loads/saves settings to Config and interlocks options."""
        from atbcmder.core.config import Config
        left, right = twin_dirs

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        # Change settings
        dlg.asymmetric_cb.setChecked(True)
        dlg.filter_edit.setCurrentText("*.log;*.tmp")
        dlg._save_settings()
        dlg.close()

        # Re-open dialog and check if restored
        dlg2 = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg2)
        assert dlg2.asymmetric_cb.isChecked() is True
        assert dlg2.filter_edit.currentText() == "*.log;*.tmp"

        # Test independent options: checking by_content does NOT disable ignore_date
        dlg2.content_cb.setChecked(True)
        assert dlg2.ignore_date_cb.isEnabled() is True
        dlg2.ignore_date_cb.setChecked(True)
        assert dlg2.ignore_date_cb.isChecked() is True
        dlg2.close()

    def test_sync_dialog_filter_history_and_display_settings_persistence(self, qtbot, twin_dirs):
        """Test filter history insertion on compare and display filter checkbox persistence."""
        from atbcmder.core.config import Config
        left, right = twin_dirs
        (left / "a.py").write_text("a")
        (right / "b.txt").write_text("b")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        # Change display filters
        dlg.show_equal_cb.setChecked(True)
        dlg.show_delete_cb.setChecked(False)
        dlg.show_copy_right_cb.setChecked(False)

        # Set filter and run compare
        dlg.filter_edit.setCurrentText("*.py")
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled(), timeout=10000)

        # Verify filter was pushed to history in combo box
        assert dlg.filter_edit.itemText(0) == "*.py"

        # Reject / close dialog
        dlg.reject()

        # Reopen dialog
        dlg2 = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg2)
        assert dlg2.show_equal_cb.isChecked() is True
        assert dlg2.show_delete_cb.isChecked() is False
        assert dlg2.show_copy_right_cb.isChecked() is False
        assert dlg2.filter_edit.currentText() == "*.py"
        assert dlg2.filter_edit.findText("*.py") != -1
        dlg2.close()

    def test_sync_error_button_recovery_and_errors_dialog(self, qtbot, twin_dirs, monkeypatch):
        """Test that sync_btn and compare_btn are properly recovered on sync error."""
        from atbcmder.ui.sync_dirs_dlg import SyncErrorsDialog
        left, right = twin_dirs
        (left / "f1.txt").write_text("data")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

        # Simulate sync running state and subsequent error
        dlg.sync_btn.setEnabled(False)
        dlg.stop_btn.setEnabled(True)
        dlg.exec_worker = SyncExecuteWorker(dlg.diffs, str(left), str(right))
        dlg.exec_worker.errors = ["Error writing /test/file1: Permission denied", "Error 2: Disk full"]

        dialogs_opened = []
        monkeypatch.setattr(SyncErrorsDialog, "exec", lambda self: dialogs_opened.append(self) or 1)
        monkeypatch.setattr("atbcmder.ui.sync_dirs_dlg.QMessageBox.warning", lambda *a, **kw: None)

        dlg._on_sync_finished(False, "Sync failed with errors", 2)

        assert dlg.compare_btn.isEnabled() is True
        assert dlg.stop_btn.isEnabled() is False
        assert dlg.sync_btn.isEnabled() is True
        assert len(dialogs_opened) == 1
        dlg.close()

    def test_sync_errors_dialog_widget(self, qtbot):
        """Test SyncErrorsDialog display, clipboard copy, and close button."""
        from PySide6.QtWidgets import QApplication
        errors = [
            "Error copying /src/a.txt -> /dst/a.txt: Permission denied",
            "Error deleting /dst/b.txt: File not found",
        ]
        summary = "Sync encountered 2 errors"
        dlg = SyncErrorsDialog(errors, summary)
        qtbot.addWidget(dlg)

        assert "Sync Errors Summary" in dlg.windowTitle()
        assert dlg._error_text.toPlainText() == "\n".join(errors)
        assert dlg._error_text.isReadOnly() is True

        # Test Copy All
        dlg._copy_all()
        assert QApplication.clipboard().text() == "\n".join(errors)

        dlg.accept()

    def test_asymmetric_toggle_pure_state_no_io(self, qtbot, twin_dirs, monkeypatch):
        """Test that toggling asymmetric checkbox does not perform disk I/O and updates diffs correctly."""
        left, right = twin_dirs
        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        # Set up synthetic diffs:
        # 1. Right-only file: left_size < 0, left_is_dir is False
        d_right_only = SyncDiffItem(
            rel_path="right_only.txt",
            operation=OP_COPY_LEFT,
            description="Left missing",
            left_path=str(left / "right_only.txt"),
            right_path=str(right / "right_only.txt"),
            left_size=-1,
            left_mtime=0.0,
            right_size=10,
            right_mtime=100.0,
            left_is_dir=False,
            right_is_dir=False,
        )
        # 2. Right is newer: left_size >= 0, right_size >= 0, right_mtime > left_mtime
        d_right_newer = SyncDiffItem(
            rel_path="right_newer.txt",
            operation=OP_COPY_LEFT,
            description="Right is newer",
            left_path=str(left / "right_newer.txt"),
            right_path=str(right / "right_newer.txt"),
            left_size=10,
            left_mtime=50.0,
            right_size=10,
            right_mtime=100.0,
            left_is_dir=False,
            right_is_dir=False,
        )
        # 3. Equal item: should not change
        d_equal = SyncDiffItem(
            rel_path="equal.txt",
            operation=OP_EQUAL,
            description="Equal",
            left_path=str(left / "equal.txt"),
            right_path=str(right / "equal.txt"),
            left_size=10,
            left_mtime=100.0,
            right_size=10,
            right_mtime=100.0,
            left_is_dir=False,
            right_is_dir=False,
        )
        dlg.diffs = [d_right_only, d_right_newer, d_equal]
        dlg._apply_display_filter()

        # Monkeypatch os.path.lexists to forbid disk I/O during toggle
        def fail_on_lexists(*args, **kwargs):
            raise AssertionError("Disk I/O detected in _on_asymmetric_changed!")
        monkeypatch.setattr(os.path, "lexists", fail_on_lexists)

        # Toggle asymmetric ON
        dlg.asymmetric_cb.setChecked(True)
        assert dlg.diffs[0].operation == OP_DELETE_RIGHT
        assert dlg.diffs[1].operation == OP_DO_NOTHING
        assert "skipped in asymmetric" in dlg.diffs[1].description
        assert dlg.diffs[2].operation == OP_EQUAL

        # Toggle asymmetric OFF
        dlg.asymmetric_cb.setChecked(False)
        assert dlg.diffs[0].operation == OP_COPY_LEFT
        assert dlg.diffs[1].operation == OP_COPY_LEFT
        assert dlg.diffs[1].description == "Right is newer"
        assert dlg.diffs[2].operation == OP_EQUAL

        dlg.close()

    def test_compare_worker_progress_counter(self, twin_dirs):
        """Test that SyncCompareWorker counts scanned items and emits progress with count."""
        left, right = twin_dirs
        for i in range(5):
            (left / f"file_{i}.txt").write_text(f"content {i}")
            (right / f"file_{i}.txt").write_text(f"content {i}")

        worker = SyncCompareWorker(
            left_dir=str(left),
            right_dir=str(right),
            recursive=True,
            by_content=False,
            ignore_date=False,
        )
        progress_messages = []
        worker.progress.connect(progress_messages.append)
        worker.run()

        assert worker._scanned_count == 5
        assert len(progress_messages) >= 1
        # Check that progress message contains item count format
        assert any("items)" in msg for msg in progress_messages)

    def test_sync_finished_no_actionable_items_disables_sync_btn(self, qtbot, twin_dirs, monkeypatch):
        """Test that _on_sync_finished disables sync_btn if there are no actionable items remaining."""
        left, right = twin_dirs
        (left / "same.txt").write_text("data")
        (right / "same.txt").write_text("data")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

        # Items are equal -> no actionable items
        dlg.sync_btn.setEnabled(True)  # simulate prior state
        monkeypatch.setattr("atbcmder.ui.sync_dirs_dlg.QMessageBox.warning", lambda *a, **kw: None)

        dlg._on_sync_finished(False, "Sync finished with no actionable items", 0)

        assert dlg.sync_btn.isEnabled() is False
        assert dlg.compare_btn.isEnabled() is True
        assert dlg.stop_btn.isEnabled() is False
        dlg.close()

    def test_swap_dirs_button_and_recompare(self, qtbot, twin_dirs):
        """Test that swap_btn swaps left and right directory paths and re-compares."""
        left, right = twin_dirs
        (left / "only_in_left.txt").write_text("left")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

        assert dlg.diffs[0].operation == OP_COPY_RIGHT

        # Click swap_btn
        assert hasattr(dlg, "swap_btn")
        dlg.swap_btn.click()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

        # Left and Right paths should be swapped
        assert dlg.left_dir_edit.text() == str(right)
        assert dlg.right_dir_edit.text() == str(left)
        # Now only_in_left.txt is on the right side -> operation should be copy left
        assert dlg.diffs[0].operation == OP_COPY_LEFT
        dlg.close()

    def test_dynamic_status_bar_and_delete_both_count(self, qtbot, twin_dirs):
        """Test that modifying item operations dynamically recalculates status bar and sync_btn."""
        left, right = twin_dirs
        (left / "f1.txt").write_text("left")
        (right / "f2.txt").write_text("right")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 2, timeout=20000)

        # Check status bar includes Delete Both count
        assert "Delete Both: 0" in dlg.status_lbl.text()
        assert dlg.sync_btn.isEnabled() is True

        # Manually change both items to OP_DO_NOTHING via cycling or context action
        dlg._cycle_operation(dlg.diffs[0], 0)  # cycle first item
        # Cycle until both are DO_NOTHING
        for idx in range(len(dlg.diffs)):
            item = dlg.diffs[idx]
            new_item = item._replace(operation=OP_DO_NOTHING)
            dlg.diffs[idx] = new_item
        dlg._apply_display_filter()
        dlg._update_status_bar()

        # sync_btn should now be disabled because 0 actionable items remain
        assert dlg.sync_btn.isEnabled() is False

        # Set an item to OP_DELETE_BOTH
        dlg.diffs[0] = dlg.diffs[0]._replace(operation=OP_DELETE_BOTH)
        dlg._apply_display_filter()
        dlg._update_status_bar()

        assert "Delete Both: 1" in dlg.status_lbl.text()
        assert dlg.sync_btn.isEnabled() is True
        dlg.close()

    def test_whole_row_coloring(self, qtbot, twin_dirs):
        """Test that all 7 columns in table row are colored with the operation's theme color."""
        from PySide6.QtGui import QColor
        left, right = twin_dirs
        (left / "f_copy_r.txt").write_text("data")
        (right / "f_copy_l.txt").write_text("data")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 2, timeout=20000)

        # Find row for copy right
        row_cr = None
        row_cl = None
        for r in range(dlg.table.rowCount()):
            op_text = dlg.table.item(r, 3).text()
            if op_text == OP_COPY_RIGHT:
                row_cr = r
            elif op_text == OP_COPY_LEFT:
                row_cl = r

        assert row_cr is not None
        assert row_cl is not None

        # Verify all 7 columns for copy right row have green foreground (0, 128, 0)
        expected_green = QColor(0, 128, 0)
        for c in range(7):
            cell_item = dlg.table.item(row_cr, c)
            assert cell_item.foreground().color() == expected_green

        # Verify all 7 columns for copy left row have blue foreground (0, 102, 204)
        expected_blue = QColor(0, 102, 204)
        for c in range(7):
            cell_item = dlg.table.item(row_cl, c)
            assert cell_item.foreground().color() == expected_blue

        dlg.close()

    def test_keyboard_shortcuts_f5_delete_esc(self, qtbot, twin_dirs):
        """Test F5 (re-compare), Delete (mark delete), and Esc (close/stop)."""
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        left, right = twin_dirs
        (left / "f1.txt").write_text("left")
        (right / "f1.txt").write_text("right")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

        # Select row 0 and press Delete key
        dlg.table.selectRow(0)
        del_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier)
        dlg.keyPressEvent(del_event)

        # Item should now be marked for deletion (OP_DELETE_BOTH since symmetric and exists on both)
        assert dlg.diffs[0].operation == OP_DELETE_BOTH
        assert "Delete Both: 1" in dlg.status_lbl.text()

        # Press F5 to re-compare -> should trigger comparison and restore diff
        f5_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F5, Qt.KeyboardModifier.NoModifier)
        dlg.keyPressEvent(f5_event)
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled(), timeout=20000)

        # Press Esc -> should close dialog
        esc_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        dlg.keyPressEvent(esc_event)
        assert not dlg.isVisible()

    def test_perform_dialog_shows_skipped_conflicts_count(self, twin_dirs):
        """Test that SyncPerformDialog renders skipped/conflicts summary if skipped_count > 0."""
        from atbcmder.ui.sync_dirs_dlg import SyncPerformDialog
        left, right = twin_dirs
        diff = SyncDiffItem(
            rel_path="f.txt",
            operation=OP_COPY_RIGHT,
            description="Copy to Right",
            left_path=str(left / "f.txt"),
            right_path=str(right / "f.txt"),
            left_size=10,
            right_size=-1,
        )

        dlg = SyncPerformDialog([diff], str(left), str(right), skipped_count=5)
        assert hasattr(dlg, "lbl_skipped")
        assert "5" in dlg.lbl_skipped.text()

    def test_selection_and_scroll_preserved_on_filter_apply(self, qtbot, twin_dirs):
        """Test that selected items and scroll position are preserved across filter reapplications."""
        from PySide6.QtCore import Qt
        left, right = twin_dirs
        for i in range(10):
            (left / f"file_{i:02d}.txt").write_text(f"content {i}")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 10, timeout=20000)

        # Select rows 2 and 5
        dlg.table.selectRow(2)
        dlg.table.selectRow(5)
        sel_paths = {
            dlg.table.item(idx.row(), 0).data(Qt.ItemDataRole.UserRole)
            for idx in dlg.table.selectedIndexes()
            if idx.column() == 0
        }
        assert len(sel_paths) >= 1

        # Set vertical scrollbar
        dlg.table.verticalScrollBar().setValue(3)
        saved_scroll = dlg.table.verticalScrollBar().value()

        # Reapply display filter
        dlg._apply_display_filter()

        new_sel_paths = {
            dlg.table.item(idx.row(), 0).data(Qt.ItemDataRole.UserRole)
            for idx in dlg.table.selectedIndexes()
            if idx.column() == 0
        }
        assert new_sel_paths == sel_paths
        assert dlg.table.verticalScrollBar().value() == saved_scroll
        dlg.close()

    def test_context_menu_reveal_in_finder(self, qtbot, twin_dirs, monkeypatch):
        """Test that right-click context menu includes Reveal in Finder / File Manager action."""
        from PySide6.QtWidgets import QMenu
        left, right = twin_dirs
        (left / "f1.txt").write_text("left")
        (right / "f2.txt").write_text("right")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 2, timeout=20000)

        # Select row 0 and construct menu
        dlg.table.selectRow(0)
        executed_menu = None

        class MockMenu(QMenu):
            def exec(self, *args):
                nonlocal executed_menu
                executed_menu = self
                return None

        monkeypatch.setattr("atbcmder.ui.sync_dirs_dlg.QMenu", MockMenu)

        from PySide6.QtCore import QPoint
        dlg._show_context_menu(QPoint(10, 10))

        assert executed_menu is not None
        menu_actions = [a.text() for a in executed_menu.actions()]
        assert any("File Manager" in a or "Finder" in a for a in menu_actions)
        dlg.close()

    def test_sync_finished_partial_error_triggers_recompare(self, qtbot, twin_dirs, monkeypatch):
        """Test that _on_sync_finished triggers re-compare when partial items succeeded despite errors."""
        from atbcmder.ui.sync_dirs_dlg import SyncErrorsDialog
        left, right = twin_dirs
        (left / "f1.txt").write_text("left")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

        dlg.exec_worker = SyncExecuteWorker(dlg.diffs, str(left), str(right))
        dlg.exec_worker.success_count = 1
        dlg.exec_worker.errors = ["Some error"]

        monkeypatch.setattr(SyncErrorsDialog, "exec", lambda self: 1)
        recompare_called = []
        monkeypatch.setattr(dlg, "_on_compare", lambda: recompare_called.append(True))

        dlg._on_sync_finished(False, "Sync failed with 1 error", 1)

        assert dlg.has_synced is True
        assert len(recompare_called) == 1
        dlg.close()

    def test_selection_statistics_in_status_bar(self, qtbot, twin_dirs):
        """Test that selecting rows dynamically updates the status bar with selected count and sizes."""
        left, right = twin_dirs
        (left / "f1.txt").write_text("12345")  # 5 bytes
        (right / "f1.txt").write_text("12345678")  # 8 bytes

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

        assert "Selected:" not in dlg.status_lbl.text()

        # Select row 0
        dlg.table.selectRow(0)
        assert "Selected: 1 / 1 items" in dlg.status_lbl.text()
        assert "Left: 5 B" in dlg.status_lbl.text()
        assert "Right: 8 B" in dlg.status_lbl.text()

        # Clear selection
        dlg.table.clearSelection()
        assert "Selected:" not in dlg.status_lbl.text()
        dlg.close()

    def test_window_geometry_and_col_widths_persistence(self, qtbot, twin_dirs):
        """Test that window width/height and column widths are saved and restored via Config."""
        left, right = twin_dirs
        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        dlg.resize(1150, 720)
        dlg.table.setColumnWidth(1, 110)
        dlg.table.setColumnWidth(2, 175)
        dlg.close()

        dlg2 = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg2)
        assert dlg2.width() == 1150
        assert dlg2.height() == 720
        assert dlg2.table.columnWidth(1) == 110
        assert dlg2.table.columnWidth(2) == 175
        dlg2.close()

    def test_column_resize_mode_interactive(self, qtbot, twin_dirs):
        """Test that column 0 is Stretch and columns 1-6 are Interactive."""
        from PySide6.QtWidgets import QHeaderView
        left, right = twin_dirs
        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        assert dlg.table.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.Stretch
        for col in range(1, 7):
            assert dlg.table.horizontalHeader().sectionResizeMode(col) == QHeaderView.ResizeMode.Interactive
        dlg.close()

    def test_context_aware_direction_cycling(self, qtbot, twin_dirs):
        """Test that cycling operation is constrained to physically valid operations for left-only, right-only, and both."""
        left, right = twin_dirs
        (left / "only_left.txt").write_text("left")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

        item = dlg.diffs[0]
        assert item.operation == OP_COPY_RIGHT

        # Left-only cycle sequence: OP_COPY_RIGHT -> OP_DO_NOTHING -> OP_DELETE_LEFT -> OP_COPY_RIGHT
        dlg._cycle_operation(dlg.diffs[0], 0)
        assert dlg.diffs[0].operation == OP_DO_NOTHING
        dlg._cycle_operation(dlg.diffs[0], 0)
        assert dlg.diffs[0].operation == OP_DELETE_LEFT
        dlg._cycle_operation(dlg.diffs[0], 0)
        assert dlg.diffs[0].operation == OP_COPY_RIGHT
        dlg.close()

    def test_filter_with_pipe_exclude_syntax(self, qtbot, twin_dirs):
        """Test that file filter supports '|' exclusion syntax (e.g. '*.txt | temp* ; *.bak')."""
        left, right = twin_dirs
        (left / "good.txt").write_text("1")
        (left / "temp_file.txt").write_text("2")
        (left / "old.bak").write_text("3")
        (left / "code.py").write_text("4")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg.filter_edit.setCurrentText("*.txt | temp* ; *.bak")
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled(), timeout=20000)

        # Only good.txt should be matched
        assert len(dlg.diffs) == 1
        assert dlg.diffs[0].rel_path == "good.txt"
        dlg.close()

    def test_directory_row_double_click_opens_in_finder(self, qtbot, twin_dirs, monkeypatch):
        """Test that double clicking or pressing Enter on a directory row reveals it in the file manager."""
        left, right = twin_dirs
        os.makedirs(left / "sub_folder", exist_ok=True)

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 1, timeout=20000)

        assert dlg.diffs[0].is_directory is True

        revealed_paths = []
        monkeypatch.setattr("atbcmder.ui.sync_dirs_dlg._reveal_in_finder", lambda p: revealed_paths.append(p))

        # Double click col 0 on the directory row
        dlg._on_cell_double_clicked(0, 0)
        assert len(revealed_paths) == 1
        assert "sub_folder" in revealed_paths[0]
        dlg.close()

    def test_copy_all_to_clipboard(self, qtbot, twin_dirs):
        """Test copying all comparison results to clipboard as TSV."""
        from PySide6.QtWidgets import QApplication
        left, right = twin_dirs
        (left / "f1.txt").write_text("1")
        (right / "f2.txt").write_text("2")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 2, timeout=20000)

        dlg._copy_all_to_clipboard()
        clip_text = QApplication.clipboard().text()
        assert dlg.table.horizontalHeaderItem(0).text() in clip_text
        assert "f1.txt" in clip_text
        assert "f2.txt" in clip_text
        dlg.close()

    def test_export_to_csv(self, qtbot, twin_dirs, tmp_path, monkeypatch):
        """Test exporting comparison results to a CSV file."""
        from PySide6.QtWidgets import QFileDialog
        left, right = twin_dirs
        (left / "file_a.txt").write_text("aaa")
        (right / "file_b.txt").write_text("bbb")

        csv_out = str(tmp_path / "diff_report.csv")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (csv_out, "CSV Files (*.csv)"))

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and len(dlg.diffs) == 2, timeout=20000)

        dlg._export_to_csv()
        assert os.path.exists(csv_out)
        with open(csv_out, "r", encoding="utf-8-sig") as f:
            content = f.read()
        assert dlg.table.horizontalHeaderItem(0).text() in content
        assert "file_a.txt" in content
        assert "file_b.txt" in content
        dlg.close()

    def test_selection_menu_select_all_and_invert(self, qtbot, twin_dirs):
        """Test select all and invert selection helpers."""
        from PySide6.QtCore import QItemSelectionModel
        left, right = twin_dirs
        for i in range(4):
            (left / f"f{i}.txt").write_text(str(i))

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and dlg.table.rowCount() == 4, timeout=20000)

        # Select rows 0 and 1
        for r in (0, 1):
            dlg.table.selectionModel().select(
                dlg.table.model().index(r, 0),
                QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
            )

        # Invert selection -> rows 2 and 3 should be selected
        dlg._invert_selection()
        selected_rows = sorted({idx.row() for idx in dlg.table.selectedIndexes()})
        assert selected_rows == [2, 3]

        # Select all -> all 4 rows selected
        dlg._select_all()
        selected_rows = sorted({idx.row() for idx in dlg.table.selectedIndexes()})
        assert selected_rows == [0, 1, 2, 3]
        dlg.close()

    def test_sync_dirs_dialog_retranslate_ui(self, qtbot, twin_dirs):
        """Verify dynamic retranslation of dialog title, controls, table headers, and rows."""
        from atbcmder.core.i18n import setup as setup_i18n

        left, right = twin_dirs
        (left / "sample.txt").write_text("hello")

        setup_i18n(language="en")
        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)
        dlg._on_compare()
        qtbot.waitUntil(lambda: dlg.compare_btn.isEnabled() and dlg.table.rowCount() == 1, timeout=20000)

        assert dlg.windowTitle() == "Synchronize Directories"
        assert dlg.table.horizontalHeaderItem(0).text() == "Relative Path"
        assert dlg.table.horizontalHeaderItem(6).text() == "Status"
        assert "sample.txt" in dlg.table.item(0, 0).text()
        assert dlg.table.item(0, 6).text() == "Copy to Right"
        assert dlg.compare_btn.toolTip() == "", "Native tooltip must be empty to avoid duplicate popup"
        assert "Scan both directories" in dlg.compare_btn.property("_rich_tooltip_data").description
        assert "Recursively dive into all subdirectories" in dlg.recursive_cb.toolTip()
        assert "*.*|*.tmp;*.bak" in dlg.filter_edit.toolTip()
        assert "disabled because no files were selected" in dlg.only_selected_cb.toolTip()
        assert "Double-click to change sync action" in dlg.table.horizontalHeaderItem(3).toolTip()
        assert "Double-click to change sync action" in dlg.table.item(0, 3).toolTip()

        # Switch to zh_CN
        setup_i18n(language="zh_CN")
        dlg.retranslate_ui()

        assert dlg.windowTitle() == "同步目录"
        assert dlg.table.horizontalHeaderItem(0).text() == "相对路径"
        assert dlg.table.horizontalHeaderItem(1).text() == "左侧大小"
        assert dlg.table.horizontalHeaderItem(2).text() == "左侧时间"
        assert dlg.table.horizontalHeaderItem(3).text() == "同步方向"
        assert dlg.table.horizontalHeaderItem(4).text() == "右侧时间"
        assert dlg.table.horizontalHeaderItem(5).text() == "右侧大小"
        assert dlg.table.horizontalHeaderItem(6).text() == "状态"
        assert dlg.left_label.text() == "左侧:"
        assert dlg.right_label.text() == "右侧:"
        assert dlg.show_label.text() == "显示:"
        assert dlg.show_duplicates_cb.text() == "两侧共有"
        assert dlg.show_singles_cb.text() == "单侧独有"
        assert dlg.compare_btn.text() == "比较"
        assert dlg.sync_btn.text() == "同步"
        assert dlg.stop_btn.text() == "停止"
        assert dlg.table.item(0, 6).text() == "复制到右侧"
        assert "找到文件:" in dlg.status_lbl.text()

        # Verify lively tooltips in zh_CN
        assert "选择左侧目录作为比对源" in dlg.left_browse_btn.toolTip()
        assert "选择右侧目录作为比对目标" in dlg.right_browse_btn.toolTip()
        assert "深入递归对比所有子目录" in dlg.recursive_cb.toolTip()
        assert "逐字节比对文件内容" in dlg.content_cb.toolTip()
        assert "不看修改时间" in dlg.ignore_date_cb.toolTip()
        assert "以左边为准做单向镜像" in dlg.asymmetric_cb.toolTip()
        assert dlg.compare_btn.toolTip() == "", "Native tooltip must be empty to avoid duplicate popup"
        assert "扫描双侧目录" in dlg.compare_btn.property("_rich_tooltip_data").description
        assert dlg.sync_btn.toolTip() == "", "Native tooltip must be empty to avoid duplicate popup"
        assert "根据比较结果传输" in dlg.sync_btn.property("_rich_tooltip_data").description
        assert "立刻叫停当前正在进行" in dlg.stop_btn.toolTip()
        assert "排除规则" in dlg.filter_edit.toolTip()
        assert "*.*|*.tmp;*.bak" in dlg.filter_edit.toolTip()
        assert "双击改变同步行为" in dlg.table.horizontalHeaderItem(3).toolTip()
        assert "双击改变同步行为" in dlg.table.item(0, 3).toolTip()

        # Switch back to English to restore test environment
        setup_i18n(language="en")
        dlg.retranslate_ui()
        assert dlg.windowTitle() == "Synchronize Directories"
        assert dlg.table.horizontalHeaderItem(0).text() == "Relative Path"
        assert dlg.table.item(0, 6).text() == "Copy to Right"
        assert dlg.compare_btn.toolTip() == ""
        assert "Scan both directories" in dlg.compare_btn.property("_rich_tooltip_data").description
        assert "Double-click to change sync action" in dlg.table.horizontalHeaderItem(3).toolTip()
        assert "Double-click to change sync action" in dlg.table.item(0, 3).toolTip()
        dlg.close()










