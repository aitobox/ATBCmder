"""Regression tests for #159: CopyMoveWorker symlink/verify data-safety and VFS case-only rename."""
from __future__ import annotations

import os

from atbcmder.core import file_ops
from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.file_ops import CopyMoveWorker, rename_file


def _run(qtbot, worker: CopyMoveWorker) -> tuple[bool, str]:
    with qtbot.waitSignal(worker.finished, timeout=10000) as blocker:
        worker.start()
    worker.wait()
    return blocker.args[0], blocker.args[1]


def test_move_dir_symlink_with_skipped_children_keeps_source_link(qtbot, tmp_path) -> None:
    target = tmp_path / "real"
    target.mkdir()
    (target / "a.txt").write_text("NEW")
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    link = src_dir / "link"
    link.symlink_to(target)
    dest_dir = tmp_path / "dest"
    (dest_dir / "link").mkdir(parents=True)
    (dest_dir / "link" / "a.txt").write_text("OLD")

    opts = CopyOptions(follow_links=True, conflict_file=ConflictMode.SKIP,
                       conflict_dir=ConflictMode.MERGE)
    _run(qtbot, CopyMoveWorker([str(link)], str(dest_dir), move=True, options=opts))

    assert os.path.islink(link), "source symlink deleted although its content was skipped"
    assert (dest_dir / "link" / "a.txt").read_text() == "OLD"
    assert (target / "a.txt").read_text() == "NEW"


def test_move_broken_file_symlink_follow_records_error_and_continues(qtbot, tmp_path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    broken = src_dir / "broken"
    broken.symlink_to(tmp_path / "missing.txt")
    ok_file = src_dir / "ok.txt"
    ok_file.write_text("ok")
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    opts = CopyOptions(follow_links=True)
    success, msg = _run(qtbot, CopyMoveWorker([str(broken), str(ok_file)], str(dest_dir),
                                              move=True, options=opts))

    assert success is False
    assert "broken" in msg
    assert os.path.islink(broken), "broken source symlink must be kept"
    assert (dest_dir / "ok.txt").read_text() == "ok", "batch aborted on broken symlink"


def test_move_file_symlink_onto_its_own_target_keeps_link(qtbot, tmp_path) -> None:
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    target = dest_dir / "f.txt"
    target.write_text("data")
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    link = src_dir / "f.txt"
    link.symlink_to(target)

    opts = CopyOptions(follow_links=True, conflict_file=ConflictMode.OVERWRITE)
    _run(qtbot, CopyMoveWorker([str(link)], str(dest_dir), move=True, options=opts))

    assert os.path.islink(link), "source symlink deleted although nothing was copied"
    assert target.read_text() == "data"


def test_copy_file_chunked_samefile_reports_not_written(qtbot, tmp_path) -> None:
    f = tmp_path / "f.txt"
    f.write_text("data")
    worker = CopyMoveWorker([str(f)], str(tmp_path))
    assert worker._copy_file_chunked(str(f), str(f)) is False
    assert f.read_text() == "data"


def test_verified_move_failure_preserves_source_and_existing_dest(qtbot, tmp_path, monkeypatch) -> None:
    import errno

    src = tmp_path / "src" / "a.txt"
    src.parent.mkdir()
    src.write_text("NEW")
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()
    (dest_dir / "a.txt").write_text("OLD")

    def fake_rename(s: str, d: str) -> None:
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(os, "rename", fake_rename)
    opts = CopyOptions(verify=True, verify_algorithm="sha256", conflict_file=ConflictMode.OVERWRITE)
    worker = CopyMoveWorker([str(src)], str(dest_dir), move=True, options=opts)
    monkeypatch.setattr(worker, "_verify_pairs", lambda pairs: (False, "Verify failed: a.txt"))

    success, msg = _run(qtbot, worker)

    assert success is False
    assert "Verify failed" in msg
    assert src.read_text() == "NEW"
    assert (dest_dir / "a.txt").read_text() == "OLD", "pre-existing destination destroyed"
    assert [p.name for p in dest_dir.iterdir()] == ["a.txt"], "temp file left behind"


def test_symlink_onto_real_directory_skip_mode_is_silent_skip(qtbot, tmp_path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    link = src_dir / "item"
    link.symlink_to(tmp_path / "elsewhere")
    dest_dir = tmp_path / "dest"
    (dest_dir / "item").mkdir(parents=True)

    opts = CopyOptions(follow_links=False, conflict_file=ConflictMode.SKIP)
    success, msg = _run(qtbot, CopyMoveWorker([str(link)], str(dest_dir), options=opts))

    assert success is True, msg
    assert (dest_dir / "item").is_dir() and not (dest_dir / "item").is_symlink()


def test_symlink_onto_real_directory_rename_copied(qtbot, tmp_path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    link = src_dir / "item"
    link.symlink_to("../elsewhere")
    dest_dir = tmp_path / "dest"
    (dest_dir / "item").mkdir(parents=True)

    opts = CopyOptions(follow_links=False, conflict_file=ConflictMode.RENAME_COPIED)
    success, msg = _run(qtbot, CopyMoveWorker([str(link)], str(dest_dir), options=opts))

    assert success is True, msg
    assert (dest_dir / "item").is_dir()
    renamed = [p for p in dest_dir.iterdir() if p.is_symlink()]
    assert len(renamed) == 1 and os.readlink(renamed[0]) == "../elsewhere"


def test_symlink_onto_real_directory_overwrite_never_deletes_directory(qtbot, tmp_path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    link = src_dir / "item"
    link.symlink_to(tmp_path / "elsewhere")
    dest_dir = tmp_path / "dest"
    (dest_dir / "item").mkdir(parents=True)
    (dest_dir / "item" / "keep.txt").write_text("keep")

    opts = CopyOptions(follow_links=False, conflict_file=ConflictMode.OVERWRITE)
    success, _msg = _run(qtbot, CopyMoveWorker([str(link)], str(dest_dir), options=opts))

    assert success is False
    assert (dest_dir / "item" / "keep.txt").read_text() == "keep"


def test_copy_symlink_to_ancestor_without_follow_succeeds(qtbot, tmp_path) -> None:
    src_dir = tmp_path / "src"
    (src_dir / "sub").mkdir(parents=True)
    up = src_dir / "sub" / "up"
    up.symlink_to("..")
    dest_dir = src_dir / "sub" / "out"
    dest_dir.mkdir()

    opts = CopyOptions(follow_links=False)
    success, msg = _run(qtbot, CopyMoveWorker([str(up)], str(dest_dir), options=opts))

    assert success is True, msg
    assert os.readlink(dest_dir / "up") == ".."


def test_move_dir_symlink_follow_copies_content_not_link(qtbot, tmp_path) -> None:
    target = tmp_path / "real"
    target.mkdir()
    (target / "a.txt").write_text("a")
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    link = src_dir / "link"
    link.symlink_to(target)
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    opts = CopyOptions(follow_links=True)
    success, msg = _run(qtbot, CopyMoveWorker([str(link)], str(dest_dir), move=True, options=opts))

    assert success is True, msg
    assert not (dest_dir / "link").is_symlink()
    assert (dest_dir / "link" / "a.txt").read_text() == "a"
    assert (target / "a.txt").read_text() == "a", "link target must not be moved"
    assert not os.path.lexists(link)


def test_follow_links_detects_cycle_back_to_root_directory(qtbot, tmp_path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.txt").write_text("a")
    (root / "loop").symlink_to(root)
    dest_dir = tmp_path / "dest"
    dest_dir.mkdir()

    opts = CopyOptions(follow_links=True)
    success, msg = _run(qtbot, CopyMoveWorker([str(root)], str(dest_dir), options=opts))

    assert success is False
    assert "cycle" in msg.lower()
    assert (dest_dir / "root" / "a.txt").read_text() == "a"
    assert not (dest_dir / "root" / "loop").exists()


class _CaseInsensitiveFS:
    """Minimal fsspec-like FS that resolves names case-insensitively."""

    def __init__(self, names: list[str]) -> None:
        self.names = list(names)
        self.moves: list[tuple[str, str]] = []

    def exists(self, path: str) -> bool:
        return any(n.lower() == path.lower() for n in self.names)

    def ls(self, path: str, detail: bool = False) -> list[str]:
        return [n for n in self.names if os.path.dirname(n) == path]

    def mv(self, old: str, new: str) -> None:
        self.moves.append((old, new))
        self.names = [new if n == old else n for n in self.names]


def _patch_vfs(monkeypatch, fs: _CaseInsensitiveFS) -> None:
    from atbcmder.vfs import vfs_manager

    class _VM:
        def get_fs(self, path: str):
            # "smb://host/share/a.txt" -> "/share/a.txt"
            return fs, "/" + path.split("://", 1)[1].split("/", 1)[1]

    monkeypatch.setattr(vfs_manager.VFSManager, "get_instance", staticmethod(lambda: _VM()))
    monkeypatch.setattr(file_ops, "parse_vfs_url", lambda url: None)


def test_vfs_case_only_rename_succeeds(monkeypatch) -> None:
    fs = _CaseInsensitiveFS(["/share/a.txt"])
    _patch_vfs(monkeypatch, fs)

    result = rename_file("smb://host/share/a.txt", "smb://host/share/A.txt")

    assert result.success, result.message
    assert fs.moves == [("/share/a.txt", "/share/A.txt")]


def test_vfs_rename_onto_distinct_case_variant_is_blocked(monkeypatch) -> None:
    fs = _CaseInsensitiveFS(["/share/a.txt", "/share/A.txt"])
    _patch_vfs(monkeypatch, fs)

    result = rename_file("smb://host/share/a.txt", "smb://host/share/A.txt")

    assert not result.success
    assert fs.moves == []
