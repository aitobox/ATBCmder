"""Data-safety regression tests for ProcessIOEngine (issue #161)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.worker.io_engine import ProcessIOEngine


def _leftover_temps(directory: Path) -> list[str]:
    return [p.name for p in directory.iterdir() if p.name.endswith(".atbtmp")]


def _overwrite_opts(**kwargs) -> CopyOptions:
    return CopyOptions(conflict_file=ConflictMode.OVERWRITE, conflict_dir=ConflictMode.MERGE, **kwargs)


def test_cancel_mid_overwrite_preserves_original(tmp_path: Path) -> None:
    src = tmp_path / "src.bin"
    dest = tmp_path / "dest.bin"
    src.write_bytes(b"N" * (3 * 1024 * 1024))
    dest.write_bytes(b"ORIGINAL")

    engine = ProcessIOEngine()
    engine.buffer_size = 64 * 1024

    def on_progress(_path: str, done: int, _total: int) -> None:
        engine.cancelled = True

    engine.on_progress = on_progress
    ok, msg = engine.copy_path(str(src), str(dest), _overwrite_opts())

    assert not ok and msg == "Cancelled"
    assert dest.read_bytes() == b"ORIGINAL"
    assert _leftover_temps(tmp_path) == []
    assert engine.bytes_copied == 0


def test_read_error_mid_overwrite_preserves_original(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src.bin"
    dest = tmp_path / "dest.bin"
    src.write_bytes(b"N" * 1024)
    dest.write_bytes(b"ORIGINAL")

    import builtins
    real_open = builtins.open

    class _Broken:
        def __init__(self, fh):
            self._fh = fh

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._fh.close()
            return False

        def fileno(self):
            return self._fh.fileno()

        def read(self, _n):
            raise OSError("simulated read failure")

    def fake_open(path, mode="r", *args, **kwargs):
        fh = real_open(path, mode, *args, **kwargs)
        if os.fspath(path) == str(src) and "r" in mode:
            return _Broken(fh)
        return fh

    monkeypatch.setattr(builtins, "open", fake_open)
    ok, msg = ProcessIOEngine().copy_path(str(src), str(dest), _overwrite_opts())
    monkeypatch.undo()

    assert not ok and "simulated read failure" in msg
    assert dest.read_bytes() == b"ORIGINAL"
    assert _leftover_temps(tmp_path) == []


def test_successful_overwrite_replaces_content(tmp_path: Path) -> None:
    src = tmp_path / "src.txt"
    dest = tmp_path / "dest.txt"
    src.write_text("new")
    dest.write_text("old content")

    ok, _ = ProcessIOEngine().copy_file(str(src), str(dest), _overwrite_opts())

    assert ok
    assert dest.read_text() == "new"
    assert _leftover_temps(tmp_path) == []


def test_cancel_fresh_copy_removes_partial_file(tmp_path: Path) -> None:
    src = tmp_path / "src.bin"
    dest = tmp_path / "out" / "dest.bin"
    src.write_bytes(b"N" * (1024 * 1024))
    engine = ProcessIOEngine()
    engine.buffer_size = 64 * 1024
    engine.on_progress = lambda *_: setattr(engine, "cancelled", True)

    ok, _ = engine.copy_file(str(src), str(dest), _overwrite_opts())

    assert not ok
    assert not dest.exists()


def test_dir_overwrite_refuses_overlapping_destination(tmp_path: Path) -> None:
    outer = tmp_path / "outer"
    inner = outer / "outer"
    inner.mkdir(parents=True)
    (inner / "keep.txt").write_text("keep")
    (outer / "top.txt").write_text("top")

    opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE, conflict_dir=ConflictMode.OVERWRITE)
    ok, msg = ProcessIOEngine().copy_path(str(inner), str(outer), opts)

    assert not ok
    assert "overlaps" in msg
    assert (inner / "keep.txt").read_text() == "keep"
    assert (outer / "top.txt").read_text() == "top"


def test_dir_overwrite_replaces_unrelated_destination(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dest = tmp_path / "dest"
    src.mkdir()
    dest.mkdir()
    (src / "a.txt").write_text("a")
    (dest / "stale.txt").write_text("stale")

    opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE, conflict_dir=ConflictMode.OVERWRITE)
    ok, msg = ProcessIOEngine().copy_path(str(src), str(dest), opts)

    assert ok, msg
    assert (dest / "a.txt").read_text() == "a"
    assert not (dest / "stale.txt").exists()


def test_copy_directory_into_itself_is_refused(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("a")

    ok, msg = ProcessIOEngine().copy_path(str(src), str(src / "src"), _overwrite_opts())

    assert not ok
    assert "itself" in msg
    assert sorted(os.listdir(src)) == ["a.txt"]


def test_move_followed_directory_symlink_keeps_target(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    (target / "data.txt").write_text("precious")
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    dest = tmp_path / "out" / "link"

    ok, msg = ProcessIOEngine().copy_path(str(link), str(dest), _overwrite_opts(follow_links=True), is_move=True)

    assert ok, msg
    assert (target / "data.txt").read_text() == "precious"
    assert (dest / "data.txt").read_text() == "precious"
    assert not dest.is_symlink()
    assert not os.path.lexists(link)


def test_move_followed_file_symlink_keeps_target(tmp_path: Path) -> None:
    target = tmp_path / "target.txt"
    target.write_text("precious")
    link = tmp_path / "link.txt"
    link.symlink_to(target)
    dest = tmp_path / "out" / "link.txt"

    ok, msg = ProcessIOEngine().copy_path(str(link), str(dest), _overwrite_opts(follow_links=True), is_move=True)

    assert ok, msg
    assert target.read_text() == "precious"
    assert dest.read_text() == "precious"
    assert not os.path.lexists(link)


def test_followed_file_symlink_respects_skip_conflict(tmp_path: Path) -> None:
    target = tmp_path / "target.txt"
    target.write_text("new")
    link = tmp_path / "link.txt"
    link.symlink_to(target)
    dest = tmp_path / "dest.txt"
    dest.write_text("existing")

    opts = CopyOptions(conflict_file=ConflictMode.SKIP, follow_links=True)
    ok, msg = ProcessIOEngine().copy_path(str(link), str(dest), opts, is_move=True)

    assert ok and msg == "Skipped"
    assert dest.read_text() == "existing"
    assert os.path.islink(link)


def test_followed_symlink_cycle_is_reported(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.txt").write_text("a")
    (src / "loop").symlink_to(src, target_is_directory=True)

    ok, msg = ProcessIOEngine().copy_path(str(src), str(tmp_path / "dest"), _overwrite_opts(follow_links=True))

    assert not ok
    assert "cycle" in msg.lower()


def test_preserved_symlink_never_replaces_real_directory(tmp_path: Path) -> None:
    target = tmp_path / "t.txt"
    target.write_text("t")
    link = tmp_path / "item"
    link.symlink_to(target)
    dest = tmp_path / "out" / "item"
    dest.mkdir(parents=True)
    (dest / "keep.txt").write_text("keep")

    ok, msg = ProcessIOEngine().copy_path(str(link), str(dest), _overwrite_opts(follow_links=False))

    assert not ok
    assert (dest / "keep.txt").read_text() == "keep"
