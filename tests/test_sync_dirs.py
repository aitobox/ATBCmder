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
    OP_EQUAL,
    OP_COPY_RIGHT,
    OP_COPY_LEFT,
    OP_DELETE_RIGHT,
    OP_DELETE_LEFT,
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
    )
    worker.finished_compare.connect(lambda r: captured.append(r))
    worker.run()

    assert len(captured) == 1, "finished_compare must fire exactly once"
    return captured[0]


def _run_execute(diffs: list[SyncDiffItem]) -> tuple[bool, str, int]:
    """Execute a list of diffs synchronously and return (success, message, error_count)."""
    captured: list[tuple[bool, str, int]] = []

    worker = SyncExecuteWorker(diffs)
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
            timeout=10000,
        )

        assert len(dlg.diffs) == 2
        assert dlg.table.rowCount() == 2
        dlg.close()

    def test_dialog_operation_cycling(self, qtbot, twin_dirs):
        left, right = twin_dirs
        (left / "f1.txt").write_text("aaa")

        dlg = SyncDirsDialog(str(left), str(right))
        qtbot.addWidget(dlg)

        dlg._on_compare()
        qtbot.waitUntil(
            lambda: dlg.compare_btn.isEnabled() and dlg.table.rowCount() == 1,
            timeout=10000,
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
            timeout=10000,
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


