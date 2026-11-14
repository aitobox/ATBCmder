"""Regression tests for #226: transfer engines honor Rename answers and conflict policy."""
from __future__ import annotations

import os
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from fsspec.implementations.memory import MemoryFileSystem

from atbcmder.core.copy_options import (
    ConflictMode,
    CopyOptions,
    rename_answer_name,
    rename_answer_target,
)
from atbcmder.core.stream_copy_worker import CancelledError, StreamCopyWorker, stream_copy_file
from atbcmder.vfs.network_transfer import NetworkTransferWorker
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager
from atbcmder.worker.io_engine import ProcessIOEngine
from tests.test_network_transfer_safety import ContentVFS


# --- shared helpers -------------------------------------------------------------------

@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("rename:new.txt", "new.txt"),
        ("rename:  spaced.txt ", "spaced.txt"),
        ("rename:../../etc/passwd", "passwd"),
        ("rename:a\\b.txt", "b.txt"),
        ("rename:", None),
        ("rename:..", None),
        ("rename:/", None),
        ("overwrite", None),
    ],
)
def test_rename_answer_name(answer: str, expected: str | None) -> None:
    assert rename_answer_name(answer) == expected


def test_rename_answer_target_lands_in_target_folder(tmp_path: Path) -> None:
    dest = tmp_path / "file.txt"
    assert rename_answer_target(str(dest), "rename:other.txt") == str(tmp_path / "other.txt")


def test_rename_answer_target_never_reuses_existing_name(tmp_path: Path) -> None:
    (tmp_path / "other.txt").write_text("keep")
    result = rename_answer_target(str(tmp_path / "file.txt"), "rename:other.txt")
    assert result == str(tmp_path / "other (1).txt")


# --- ProcessIOEngine --------------------------------------------------------------------

def _io_setup(tmp_path: Path) -> tuple[Path, Path]:
    src = tmp_path / "src" / "file.txt"
    dest = tmp_path / "dst" / "file.txt"
    src.parent.mkdir()
    dest.parent.mkdir()
    src.write_text("new")
    dest.write_text("original")
    return src, dest


def _io_engine(answer: str) -> ProcessIOEngine:
    engine = ProcessIOEngine()

    def on_conflict(_src: str, _dest: str) -> None:
        engine.resolution = answer

    engine.on_conflict = on_conflict
    return engine


def _ask() -> CopyOptions:
    return CopyOptions(conflict_file=ConflictMode.ASK, conflict_dir=ConflictMode.MERGE)


@pytest.mark.parametrize("answer", ["rename:renamed.txt", "rename_copied", "auto_rename", "bogus"])
def test_io_engine_answers_never_overwrite_target(tmp_path: Path, answer: str) -> None:
    src, dest = _io_setup(tmp_path)
    ok, _msg = _io_engine(answer).copy_path(str(src), str(dest), _ask())

    names = sorted(p.name for p in dest.parent.iterdir())
    contents = {p.name: p.read_text() for p in dest.parent.iterdir()}
    if answer == "rename:renamed.txt":
        assert ok and names == ["file.txt", "renamed.txt"]
        assert contents == {"file.txt": "original", "renamed.txt": "new"}
    elif answer == "rename_copied":
        assert ok and contents == {"file.txt": "original", "file (1).txt": "new"}
    elif answer == "auto_rename":
        assert ok and contents == {"file.txt": "new", "file (1).txt": "original"}
    else:
        assert contents == {"file.txt": "original"}


@pytest.mark.parametrize("via", ["policy", "answer"])
def test_io_engine_failed_target_rename_keeps_target(tmp_path: Path, via: str) -> None:
    src, dest = _io_setup(tmp_path)
    if via == "policy":
        engine = ProcessIOEngine()
        opts = CopyOptions(conflict_file=ConflictMode.AUTO_RENAME_TARGET, conflict_dir=ConflictMode.MERGE)
    else:
        engine = _io_engine("auto_rename")
        opts = _ask()
    real_rename = os.rename

    def refuse(a: str, b: str) -> None:
        if a == str(dest):
            raise PermissionError("denied")
        real_rename(a, b)

    with patch("atbcmder.worker.io_engine.os.rename", side_effect=refuse):
        engine.copy_path(str(src), str(dest), opts)

    assert dest.read_text() == "original"
    assert engine.errors and "file.txt" in engine.errors[-1]


# --- core/file_ops.py ASK answers (aligned with Double Commander) ---------------------------

def _file_ops_worker(answer: str):
    from atbcmder.core.file_ops import CopyMoveWorker

    worker = CopyMoveWorker([], "", options=_ask())
    worker.conflict_detected.connect(lambda _s, _d: worker.wake_for_conflict(answer))
    return worker


def test_file_ops_rename_answer_uses_target_folder(tmp_path: Path) -> None:
    src, dest = _io_setup(tmp_path)
    ok, final = _file_ops_worker("rename:renamed.txt")._handle_conflict(str(src), str(dest))
    assert ok and final == str(dest.parent / "renamed.txt")


def test_file_ops_auto_rename_answer_moves_target_aside(tmp_path: Path) -> None:
    src, dest = _io_setup(tmp_path)
    ok, final = _file_ops_worker("auto_rename")._handle_conflict(str(src), str(dest))
    assert ok and final == str(dest)
    assert not dest.exists()
    assert (dest.parent / "file (1).txt").read_text() == "original"


def test_file_ops_unknown_answer_skips(tmp_path: Path) -> None:
    src, dest = _io_setup(tmp_path)
    ok, _final = _file_ops_worker("bogus")._handle_conflict(str(src), str(dest))
    assert not ok


# --- StreamCopyWorker ---------------------------------------------------------------------

@pytest.fixture
def mem_root() -> str:
    VFSManager.reset_instance()
    root = f"/sc226_{uuid.uuid4().hex[:8]}"
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/src/file.txt", b"new")
    mem.pipe(f"{root}/dst/file.txt", b"original")
    return root


def _run_stream(root: str, answer: str) -> dict[str, bytes]:
    worker = StreamCopyWorker([f"memory://{root}/src/file.txt"], f"memory://{root}/dst", options=_ask())
    worker.conflict_detected.connect(lambda _s, _d: worker.wake_for_conflict(answer))
    worker.run()
    mem = MemoryFileSystem()
    return {os.path.basename(p): mem.cat(p) for p in mem.ls(f"{root}/dst", detail=False)}


def test_stream_rename_answer(mem_root: str) -> None:
    assert _run_stream(mem_root, "rename:renamed.txt") == {"file.txt": b"original", "renamed.txt": b"new"}


def test_stream_rename_answer_collision_auto_renames(mem_root: str) -> None:
    MemoryFileSystem().pipe(f"{mem_root}/dst/renamed.txt", b"keep")
    assert _run_stream(mem_root, "rename:renamed.txt") == {
        "file.txt": b"original", "renamed.txt": b"keep", "renamed (1).txt": b"new",
    }


def test_stream_rename_copied_answer(mem_root: str) -> None:
    assert _run_stream(mem_root, "rename_copied") == {"file.txt": b"original", "file (1).txt": b"new"}


def test_stream_auto_rename_answer(mem_root: str) -> None:
    assert _run_stream(mem_root, "auto_rename") == {"file.txt": b"new", "file (1).txt": b"original"}


def test_stream_unknown_answer_skips(mem_root: str) -> None:
    assert _run_stream(mem_root, "bogus") == {"file.txt": b"original"}


def test_stream_ls_failure_falls_back_to_exists(mem_root: str) -> None:
    worker = StreamCopyWorker([], f"memory://{mem_root}/dst", options=CopyOptions(conflict_file=ConflictMode.SKIP))
    mem = MemoryFileSystem()
    with patch.object(MemoryFileSystem, "ls", side_effect=OSError("listing denied")):
        ok, _path = worker._should_copy_file(f"{mem_root}/src/file.txt", mem, f"{mem_root}/dst/file.txt", mem)
    assert ok is False  # target exists, SKIP policy applied
    assert worker._dir_ls_cache == {}


def test_stream_failed_remote_overwrite_keeps_original(mem_root: str) -> None:
    mem = MemoryFileSystem()

    def boom(_n: int) -> None:
        raise CancelledError()

    with pytest.raises(CancelledError):
        stream_copy_file(mem, f"{mem_root}/src/file.txt", mem, f"{mem_root}/dst/file.txt",
                         chunk_size=1, progress_callback=boom)
    assert mem.cat(f"{mem_root}/dst/file.txt") == b"original"
    assert [os.path.basename(p) for p in mem.ls(f"{mem_root}/dst", detail=False)] == ["file.txt"]


def test_stream_remote_overwrite_replaces_content(mem_root: str) -> None:
    mem = MemoryFileSystem()
    stream_copy_file(mem, f"{mem_root}/src/file.txt", mem, f"{mem_root}/dst/file.txt")
    assert mem.cat(f"{mem_root}/dst/file.txt") == b"new"
    assert [os.path.basename(p) for p in mem.ls(f"{mem_root}/dst", detail=False)] == ["file.txt"]


# --- NetworkTransferWorker ------------------------------------------------------------------

def _confirm_overwrite():
    """Force the "confirm overwrite" setting on so conflicts reach the policy/prompt."""
    from atbcmder.core.config import Config

    real_get = Config.get

    def fake_get(self, section, key, *args, **kwargs):
        if (section, key) == ("operations", "confirm_overwrite"):
            return True
        return real_get(self, section, key, *args, **kwargs)

    return patch.object(Config, "get", fake_get)


def _net_run(worker: NetworkTransferWorker, answer: str | None = None) -> list[tuple[str, str]]:
    prompts: list[tuple[str, str]] = []

    def on_conflict(src: str, dest: str) -> None:
        prompts.append((src, dest))
        worker.resolve_conflict(answer if answer is not None else "cancel")

    worker.conflict_detected.connect(on_conflict)
    worker.run()
    return prompts


def _local_pair(tmp_path: Path) -> tuple[Path, Path]:
    src, dest = _io_setup(tmp_path)
    return src, dest.parent


def _dir_contents(directory: Path) -> dict[str, str]:
    return {p.name: p.read_text() for p in directory.iterdir() if not p.name.endswith(".atbtmp")}


EXPECTED_LOCAL = {
    "rename:renamed.txt": {"file.txt": "original", "renamed.txt": "new"},
    "rename_copied": {"file.txt": "original", "file (1).txt": "new"},
    "auto_rename": {"file.txt": "new", "file (1).txt": "original"},
    "bogus": {"file.txt": "original"},
    "skip": {"file.txt": "original"},
    "overwrite": {"file.txt": "new"},
}


@pytest.mark.parametrize("answer", sorted(EXPECTED_LOCAL))
@pytest.mark.parametrize("move", [False, True])
def test_network_local_to_local_answers(tmp_path: Path, answer: str, move: bool) -> None:
    src, dst_dir = _local_pair(tmp_path)
    worker = NetworkTransferWorker([str(src)], str(dst_dir), move=move, options=_ask())
    with _confirm_overwrite():
        prompts = _net_run(worker, answer)
    assert len(prompts) == 1
    assert _dir_contents(dst_dir) == EXPECTED_LOCAL[answer]


POLICY_LOCAL = {
    ConflictMode.SKIP: {"file.txt": "original"},
    ConflictMode.OVERWRITE: {"file.txt": "new"},
    ConflictMode.RENAME_COPIED: {"file.txt": "original", "file (1).txt": "new"},
    ConflictMode.AUTO_RENAME_TARGET: {"file.txt": "new", "file (1).txt": "original"},
}


@pytest.mark.parametrize("mode", sorted(POLICY_LOCAL))
def test_network_local_policy_applied_without_prompt(tmp_path: Path, mode: str) -> None:
    src, dst_dir = _local_pair(tmp_path)
    worker = NetworkTransferWorker([str(src)], str(dst_dir), options=CopyOptions(conflict_file=mode))
    with _confirm_overwrite():
        prompts = _net_run(worker)
    assert prompts == []
    assert _dir_contents(dst_dir) == POLICY_LOCAL[mode]


@pytest.mark.parametrize("src_newer", [True, False])
def test_network_local_overwrite_older_policy(tmp_path: Path, src_newer: bool) -> None:
    src, dst_dir = _local_pair(tmp_path)
    now = time.time()
    os.utime(src, (now, now + (100 if src_newer else -100)))
    os.utime(dst_dir / "file.txt", (now, now))
    worker = NetworkTransferWorker([str(src)], str(dst_dir),
                                   options=CopyOptions(conflict_file=ConflictMode.OVERWRITE_OLDER))
    with _confirm_overwrite():
        prompts = _net_run(worker)
    assert prompts == []
    assert _dir_contents(dst_dir) == {"file.txt": "new" if src_newer else "original"}


def test_network_local_failed_target_rename_keeps_target(tmp_path: Path) -> None:
    src, dst_dir = _local_pair(tmp_path)
    target = dst_dir / "file.txt"
    worker = NetworkTransferWorker([str(src)], str(dst_dir),
                                   options=CopyOptions(conflict_file=ConflictMode.AUTO_RENAME_TARGET))
    real_rename = os.rename

    def refuse(a: str, b: str) -> None:
        if a == str(target):
            raise PermissionError("denied")
        real_rename(a, b)

    with _confirm_overwrite(), \
            patch("atbcmder.vfs.network_transfer.os.rename", side_effect=refuse):
        _net_run(worker)
    assert _dir_contents(dst_dir) == {"file.txt": "original"}
    assert worker._errors


@pytest.fixture
def cvfs():
    instance = ContentVFS()
    instance.mkdir("/remote")
    with patch.object(VFSSessionCache, "get_or_connect", return_value=instance):
        yield instance


def _remote_contents(v: ContentVFS) -> dict[str, bytes]:
    return {os.path.basename(p): data for p, data in v.data.items() if p.startswith("/remote/")}


EXPECTED_REMOTE = {
    "rename:renamed.txt": {"file.txt": b"original", "renamed.txt": b"new"},
    "rename_copied": {"file.txt": b"original", "file (1).txt": b"new"},
    "auto_rename": {"file.txt": b"new", "file (1).txt": b"original"},
    "bogus": {"file.txt": b"original"},
}


@pytest.mark.parametrize("answer", sorted(EXPECTED_REMOTE))
def test_network_local_to_vfs_answers(tmp_path: Path, cvfs: ContentVFS, answer: str) -> None:
    src = tmp_path / "file.txt"
    src.write_text("new")
    cvfs.put("/remote/file.txt", b"original")
    worker = NetworkTransferWorker([str(src)], "vfs://mock://user@host/remote", options=_ask())
    with _confirm_overwrite():
        _net_run(worker, answer)
    assert _remote_contents(cvfs) == EXPECTED_REMOTE[answer]


@pytest.mark.parametrize("answer", sorted(EXPECTED_REMOTE))
def test_network_vfs_to_vfs_answers(cvfs: ContentVFS, answer: str) -> None:
    cvfs.mkdir("/other")
    cvfs.put("/other/file.txt", b"new")
    cvfs.put("/remote/file.txt", b"original")
    # A different VFS instance for the source forces the download/upload path.
    worker = NetworkTransferWorker(["vfs://mock://user@host/other/file.txt"], "vfs://mock://user@host/remote",
                                   options=_ask())
    with _confirm_overwrite():
        _net_run(worker, answer)
    assert _remote_contents(cvfs) == EXPECTED_REMOTE[answer]


@pytest.mark.parametrize("answer", sorted(EXPECTED_REMOTE))
def test_network_same_vfs_move_answers(cvfs: ContentVFS, answer: str) -> None:
    cvfs.mkdir("/other")
    cvfs.put("/other/file.txt", b"new")
    cvfs.put("/remote/file.txt", b"original")
    worker = NetworkTransferWorker(["vfs://mock://user@host/other/file.txt"], "vfs://mock://user@host/remote",
                                   move=True, options=_ask())
    with _confirm_overwrite():
        _net_run(worker, answer)
    assert _remote_contents(cvfs) == EXPECTED_REMOTE[answer]


@pytest.mark.parametrize("answer", ["rename:renamed.txt", "rename_copied", "auto_rename", "bogus"])
def test_network_vfs_to_local_answers(tmp_path: Path, cvfs: ContentVFS, answer: str) -> None:
    cvfs.put("/remote/file.txt", b"new")
    dst_dir = tmp_path / "dst"
    dst_dir.mkdir()
    (dst_dir / "file.txt").write_text("original")
    worker = NetworkTransferWorker(["vfs://mock://user@host/remote/file.txt"], str(dst_dir), options=_ask())
    with _confirm_overwrite():
        _net_run(worker, answer)
    assert _dir_contents(dst_dir) == EXPECTED_LOCAL[answer]
