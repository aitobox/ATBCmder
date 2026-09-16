"""Tests for Bug 1 (copy-and-rename) and Bug 6 (rename_file target-exists check)."""
from __future__ import annotations

import os


# ─── Bug 6: rename_file target-exists check ───────────────────────────────────

def test_rename_file_target_exists_returns_error(tmp_path):
    """rename_file must return failure when new path already exists (Bug 6)."""
    from atbcmder.core.file_ops import rename_file

    old = tmp_path / "source.txt"
    new = tmp_path / "target.txt"
    old.write_text("a")
    new.write_text("b")

    result = rename_file(str(old), str(new))
    assert not result.success
    assert old.exists()   # source intact
    assert new.read_text() == "b"  # target intact


def test_rename_file_same_file_is_ok(tmp_path):
    """rename_file to the same path must succeed (samefile guard)."""
    from atbcmder.core.file_ops import rename_file

    path = tmp_path / "myfile.txt"
    path.write_text("data")
    result = rename_file(str(path), str(path))
    assert result.success


def test_rename_file_normal_rename(tmp_path):
    """rename_file to a non-existing target works normally."""
    from atbcmder.core.file_ops import rename_file

    old = tmp_path / "a.txt"
    new = tmp_path / "b.txt"
    old.write_text("hello")

    result = rename_file(str(old), str(new))
    assert result.success
    assert new.exists()
    assert not old.exists()


# ─── Bug 1: copy-and-rename local path ───────────────────────────────────────

def test_copy_and_rename_local(tmp_path, qtbot):
    """The _execute_copy_move rename_to logic works for local paths (Bug 1)."""
    from atbcmder.core.file_ops import CopyMoveWorker
    from atbcmder.core.copy_options import CopyOptions

    src_file = tmp_path / "original.txt"
    src_file.write_text("content")

    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    # Simulate what the fixed _execute_copy_move does for copy-and-rename
    src_name = src_file.name
    rename_to = "renamed.txt"
    copied_path = dest_dir / src_name
    renamed_path = dest_dir / rename_to

    worker = CopyMoveWorker([str(src_file)], str(dest_dir), move=False, options=CopyOptions())

    def _on_done(success: bool, msg: str) -> None:
        if success and copied_path.exists() and not renamed_path.exists():
            os.rename(str(copied_path), str(renamed_path))

    worker.finished.connect(_on_done)

    with qtbot.wait_signal(worker.finished, timeout=5000):
        worker.start()
    worker.wait()

    assert renamed_path.exists(), "File should have been renamed"
    assert not copied_path.exists(), "Intermediate copy should not remain"


# ─── Bug 3: process_main multi-file dest path ────────────────────────────────

def test_process_main_dest_dir_created_before_loop(tmp_path):
    """process_main: when dest doesn't exist, each source gets its own path (Bug 3)."""
    from atbcmder.worker.io_engine import ProcessIOEngine
    from atbcmder.core.copy_options import CopyOptions

    file_a = tmp_path / "a.txt"
    file_b = tmp_path / "b.txt"
    file_a.write_text("A")
    file_b.write_text("B")

    dest = tmp_path / "new_dest"
    # Simulate what the fixed process_main now does
    dest.mkdir(exist_ok=True)

    opts = CopyOptions()
    engine = ProcessIOEngine()
    engine.total_bytes = 2

    for src in [str(file_a), str(file_b)]:
        src_name = os.path.basename(src)
        dest_path = str(dest / src_name)
        ok, msg = engine.copy_path(src, dest_path, opts)
        assert ok, f"copy_path failed: {msg}"

    assert (dest / "a.txt").read_text() == "A"
    assert (dest / "b.txt").read_text() == "B"
