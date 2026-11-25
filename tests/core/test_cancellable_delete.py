"""Regression tests for issue #202: cancellable permanent directory delete."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from atbcmder.core import file_ops
from atbcmder.core.file_ops import DeleteWorker, remove_tree_cancellable


def _make_tree(root: Path, n_dirs: int = 5, n_files: int = 20) -> None:
    for d in range(n_dirs):
        sub = root / f"d{d}"
        sub.mkdir(parents=True)
        for f in range(n_files):
            (sub / f"f{f}.txt").write_text("x")


def _run(worker: DeleteWorker) -> list[tuple[bool, str]]:
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()
    return results


def test_remove_tree_removes_everything(tmp_path: Path) -> None:
    root = tmp_path / "tree"
    _make_tree(root)
    remove_tree_cancellable(str(root), lambda: False)
    assert not root.exists()


def test_remove_tree_cancel_mid_tree_leaves_rest(tmp_path: Path) -> None:
    root = tmp_path / "tree"
    _make_tree(root)
    calls = {"n": 0}

    def cancelled() -> bool:
        calls["n"] += 1
        return calls["n"] > 10

    with pytest.raises(InterruptedError):
        remove_tree_cancellable(str(root), cancelled)
    remaining = sum(len(files) for _, _, files in os.walk(root))
    assert root.exists()
    assert remaining == 100 - 10


def test_remove_tree_does_not_follow_dir_symlinks(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    root = tmp_path / "tree"
    _make_tree(root, n_dirs=1, n_files=1)
    os.symlink(outside, root / "link_dir")
    os.symlink(outside / "keep.txt", root / "link_file")
    remove_tree_cancellable(str(root), lambda: False)
    assert not root.exists()
    assert (outside / "keep.txt").read_text() == "keep"


def test_remove_tree_propagates_os_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "tree"
    _make_tree(root, n_dirs=1, n_files=2)

    def boom(path: str) -> None:
        raise PermissionError(13, "denied", path)

    monkeypatch.setattr(file_ops.os, "unlink", boom)
    with pytest.raises(PermissionError):
        remove_tree_cancellable(str(root), lambda: False)
    assert root.exists()


def test_delete_worker_cancel_inside_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "tree"
    _make_tree(root)
    worker = DeleteWorker([str(root)], use_trash=False)
    real_unlink = os.unlink
    count = {"n": 0}

    def unlink_then_cancel(path: str, *a: object, **kw: object) -> None:
        real_unlink(path)
        count["n"] += 1
        if count["n"] == 5:
            worker.cancel()

    monkeypatch.setattr(file_ops.os, "unlink", unlink_then_cancel)
    results = _run(worker)
    assert results == [(False, "Cancelled")]
    assert count["n"] == 5
    assert root.exists()


def test_delete_worker_permanent_directory_delete(tmp_path: Path) -> None:
    root = tmp_path / "tree"
    _make_tree(root, n_dirs=2, n_files=3)
    results = _run(DeleteWorker([str(root)], use_trash=False))
    assert results and results[0][0] is True
    assert not root.exists()


def test_remove_tree_does_not_enter_junctions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A Windows junction is removed as an entry; its target's contents are never touched."""
    root = tmp_path / "tree"
    junction = root / "junction"
    junction.mkdir(parents=True)
    (junction / "target_file.txt").write_text("keep")
    real_isjunction = os.path.isjunction
    real_rmdir = os.rmdir
    removed_junctions: list[str] = []

    def fake_isjunction(p: str) -> bool:
        return p == str(junction) or real_isjunction(p)

    def fake_rmdir(p: str, *a: object, **kw: object) -> None:
        if p == str(junction):
            removed_junctions.append(p)
            return
        real_rmdir(p)

    monkeypatch.setattr(file_ops.os.path, "isjunction", fake_isjunction)
    monkeypatch.setattr(file_ops.os, "rmdir", fake_rmdir)
    with pytest.raises(OSError):
        # root still holds the (simulated) junction dir, so the final rmdir fails
        remove_tree_cancellable(str(root), lambda: False)
    assert removed_junctions == [str(junction)]
    assert (junction / "target_file.txt").read_text() == "keep"
