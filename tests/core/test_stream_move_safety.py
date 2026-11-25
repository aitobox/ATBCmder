"""Regression tests for issue #109: VFS directory move must never delete skipped or same-target sources."""

from __future__ import annotations

import uuid

import pytest

from atbcmder.core import stream_copy_worker as scw
from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.stream_copy_worker import StreamCopyWorker
from atbcmder.vfs.vfs_manager import VFSManager


@pytest.fixture
def mem():
    """Fresh VFSManager + unique memory:// root; returns (fs, root)."""
    VFSManager.reset_instance()
    vm = VFSManager.get_instance()
    root = f"/issue109_{uuid.uuid4().hex[:8]}"
    fs, _ = vm.get_fs(f"memory://{root}")
    yield fs, root
    try:
        fs.rm(root, recursive=True)
    except FileNotFoundError:
        pass


def _seed(fs, root: str) -> None:
    fs.pipe(f"{root}/src/dir/a.txt", b"A-new")
    fs.pipe(f"{root}/src/dir/sub/b.txt", b"B-new")
    fs.pipe(f"{root}/dst/dir/a.txt", b"A-old")  # conflicts with a.txt only


def _run(worker: StreamCopyWorker) -> list[tuple[bool, str]]:
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()
    return results


def _move_worker(root: str, options: CopyOptions | None = None) -> StreamCopyWorker:
    return StreamCopyWorker(
        sources=[f"memory://{root}/src/dir"],
        dest_dir=f"memory://{root}/dst",
        is_move=True,
        options=options or CopyOptions(conflict_file=ConflictMode.ASK),
    )


@pytest.mark.parametrize("resolution", ["skip", "skip_all"])
def test_move_keeps_files_skipped_via_prompt(mem, resolution: str) -> None:
    fs, root = mem
    _seed(fs, root)
    worker = _move_worker(root)
    worker.conflict_detected.connect(lambda s, d: worker.wake_for_conflict(resolution))

    _run(worker)

    # Skipped source survives, destination untouched
    assert fs.cat(f"{root}/src/dir/a.txt") == b"A-new"
    assert fs.cat(f"{root}/dst/dir/a.txt") == b"A-old"
    # Non-conflicting file was actually moved
    assert fs.cat(f"{root}/dst/dir/sub/b.txt") == b"B-new"
    assert not fs.exists(f"{root}/src/dir/sub/b.txt")


def test_move_keeps_files_skipped_via_conflict_mode(mem) -> None:
    fs, root = mem
    _seed(fs, root)
    worker = _move_worker(root, CopyOptions(conflict_file=ConflictMode.SKIP))

    _run(worker)

    assert fs.cat(f"{root}/src/dir/a.txt") == b"A-new"
    assert fs.cat(f"{root}/dst/dir/a.txt") == b"A-old"
    assert fs.cat(f"{root}/dst/dir/sub/b.txt") == b"B-new"
    assert not fs.exists(f"{root}/src/dir/sub/b.txt")


def test_move_without_skips_removes_whole_source_tree(mem) -> None:
    fs, root = mem
    fs.pipe(f"{root}/src/dir/a.txt", b"A")
    fs.pipe(f"{root}/src/dir/sub/b.txt", b"B")

    results = _run(_move_worker(root))

    assert results and results[-1][0] is True
    assert fs.cat(f"{root}/dst/dir/a.txt") == b"A"
    assert fs.cat(f"{root}/dst/dir/sub/b.txt") == b"B"
    assert not fs.exists(f"{root}/src/dir")


def test_move_with_copy_error_keeps_only_failed_file(mem, monkeypatch) -> None:
    fs, root = mem
    fs.pipe(f"{root}/src/dir/a.txt", b"A")
    fs.pipe(f"{root}/src/dir/sub/b.txt", b"B")
    real_copy = scw.stream_copy_file

    def flaky_copy(src_fs, src_path, dst_fs, dst_path, *args, **kwargs):
        if src_path.endswith("b.txt"):
            raise OSError("disk full")
        return real_copy(src_fs, src_path, dst_fs, dst_path, *args, **kwargs)

    monkeypatch.setattr(scw, "stream_copy_file", flaky_copy)
    worker = _move_worker(root)
    errors: list[str] = []
    worker.operation_failed.connect(errors.append)

    _run(worker)

    assert fs.cat(f"{root}/src/dir/sub/b.txt") == b"B"
    assert not fs.exists(f"{root}/src/dir/a.txt")
    assert fs.cat(f"{root}/dst/dir/a.txt") == b"A"
    assert any("1" in e for e in errors)


def test_same_target_directory_move_is_rejected(mem) -> None:
    fs, root = mem
    fs.pipe(f"{root}/src/dir/a.txt", b"A")
    worker = StreamCopyWorker(
        sources=[f"memory://{root}/src/dir"],
        dest_dir=f"memory://{root}/src",
        is_move=True,
        options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
    )
    errors: list[str] = []
    worker.operation_failed.connect(errors.append)

    results = _run(worker)

    assert results == [(False, errors[-1])]
    assert "itself" in errors[-1]
    assert fs.cat(f"{root}/src/dir/a.txt") == b"A"


def test_move_into_own_subfolder_is_rejected(mem) -> None:
    fs, root = mem
    fs.pipe(f"{root}/src/dir/a.txt", b"A")
    fs.pipe(f"{root}/src/dir/sub/b.txt", b"B")
    worker = StreamCopyWorker(
        sources=[f"memory://{root}/src/dir"],
        dest_dir=f"memory://{root}/src/dir/sub",
        is_move=True,
    )

    results = _run(worker)

    assert results and results[-1][0] is False
    assert fs.cat(f"{root}/src/dir/a.txt") == b"A"
    assert fs.cat(f"{root}/src/dir/sub/b.txt") == b"B"
    assert not fs.exists(f"{root}/src/dir/sub/dir")


def test_rejection_happens_before_any_other_source_is_moved(mem) -> None:
    fs, root = mem
    fs.pipe(f"{root}/src/first.txt", b"F")
    fs.pipe(f"{root}/src/dir/a.txt", b"A")
    worker = StreamCopyWorker(
        sources=[f"memory://{root}/src/first.txt", f"memory://{root}/src/dir"],
        dest_dir=f"memory://{root}/src/dir",
        is_move=True,
    )

    results = _run(worker)

    assert results and results[-1][0] is False
    assert fs.cat(f"{root}/src/first.txt") == b"F"
    assert not fs.exists(f"{root}/src/dir/first.txt")


def test_same_named_sibling_is_not_treated_as_descendant(mem) -> None:
    fs, root = mem
    fs.pipe(f"{root}/src/dir/a.txt", b"A")
    fs.makedirs(f"{root}/src/dir2", exist_ok=True)
    worker = StreamCopyWorker(
        sources=[f"memory://{root}/src/dir"],
        dest_dir=f"memory://{root}/src/dir2",
        is_move=True,
    )

    results = _run(worker)

    assert results and results[-1][0] is True
    assert fs.cat(f"{root}/src/dir2/dir/a.txt") == b"A"
    assert not fs.exists(f"{root}/src/dir")


def test_local_self_or_descendant_detection(tmp_path) -> None:
    from fsspec.implementations.local import LocalFileSystem

    fs = LocalFileSystem()
    src = tmp_path / "dir"
    (src / "sub").mkdir(parents=True)
    (tmp_path / "dir2").mkdir()
    check = StreamCopyWorker._is_self_or_descendant

    assert check(fs, str(src), fs, str(src))
    assert check(fs, str(src), fs, str(src / "sub" / "dir"))
    assert not check(fs, str(src), fs, str(tmp_path / "dir2" / "dir"))
