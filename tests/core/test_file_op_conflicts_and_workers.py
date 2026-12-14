"""Regression tests for Batch 3 core file operations, verification, IO engine, trash, and utils (P1)."""
from __future__ import annotations

import errno

import hashlib
import os
import stat
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fsspec.implementations.memory import MemoryFileSystem
from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal, Slot

from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.file_ops import CopyMoveWorker, DeleteWorker
from atbcmder.core.stream_copy_worker import StreamCopyWorker
from atbcmder.core.transfer_dispatcher import ProcessTransferWorker
from atbcmder.core.trash import TrashTarget, TrashWorker
from atbcmder.core.verify_worker import (
    ALLOWED_VERIFY_ALGORITHMS,
    VerifyWorker,
    normalize_verify_algorithm,
    verify_file_pair,
)
from atbcmder.utils import atomic_write as atomic_mod
from atbcmder.utils.atomic_write import atomic_write_bytes, atomic_write_text
from atbcmder.utils.qt_utils import (
    _ORPHANED_RUNNING_QTHREADS,
    is_thread_running,
    reap_orphaned_qthreads,
    retire_cancelled_thread,
    safe_qthread_cleanup,
)
from atbcmder.vfs.vfs_manager import VFSManager
from atbcmder.worker.io_engine import ProcessIOEngine


# ---------------------------------------------------------------------------
# P1-09: CopyMoveWorker file-vs-directory type mismatch guards
# ---------------------------------------------------------------------------


def test_p1_09_file_cannot_overwrite_existing_directory(tmp_path: Path) -> None:
    src = tmp_path / "src" / "item"
    src.parent.mkdir()
    src.write_text("file payload", encoding="utf-8")

    dest_dir = tmp_path / "dst"
    existing_dir = dest_dir / "item"
    existing_dir.mkdir(parents=True)
    (existing_dir / "keep.txt").write_text("precious", encoding="utf-8")

    prompts: list[tuple[str, str]] = []
    worker = CopyMoveWorker(
        [str(src)],
        str(dest_dir),
        move=True,
        options=CopyOptions(conflict_file=ConflictMode.ASK),
    )
    worker.conflict_detected.connect(lambda s, d: prompts.append((s, d)))
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert prompts == []
    assert results and results[-1][0] is False
    assert src.read_text(encoding="utf-8") == "file payload"
    assert existing_dir.is_dir() and (existing_dir / "keep.txt").read_text(encoding="utf-8") == "precious"


def test_p1_09_followed_file_symlink_cannot_overwrite_directory(tmp_path: Path) -> None:
    real = tmp_path / "real.txt"
    real.write_text("real", encoding="utf-8")
    link = tmp_path / "src" / "item"
    link.parent.mkdir()
    link.symlink_to(real)

    dest_dir = tmp_path / "dst"
    existing_dir = dest_dir / "item"
    existing_dir.mkdir(parents=True)
    (existing_dir / "keep.txt").write_text("precious", encoding="utf-8")

    worker = CopyMoveWorker(
        [str(link)],
        str(dest_dir),
        move=False,
        options=CopyOptions(follow_links=True, conflict_file=ConflictMode.OVERWRITE),
    )
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert results and results[-1][0] is False
    assert (existing_dir / "keep.txt").read_text(encoding="utf-8") == "precious"


def test_p1_09_directory_cannot_overwrite_existing_file_or_dangling_link(tmp_path: Path) -> None:
    src_dir = tmp_path / "src" / "item"
    src_dir.mkdir(parents=True)
    (src_dir / "a.txt").write_text("a", encoding="utf-8")

    dest_dir = tmp_path / "dst"
    dest_dir.mkdir()
    existing_file = dest_dir / "item"
    existing_file.write_text("keep file", encoding="utf-8")

    w1 = CopyMoveWorker(
        [str(src_dir)],
        str(dest_dir),
        options=CopyOptions(conflict_dir=ConflictMode.OVERWRITE),
    )
    res1: list[tuple[bool, str]] = []
    w1.finished.connect(lambda ok, msg: res1.append((ok, msg)))
    w1.run()

    assert res1 and res1[-1][0] is False
    assert existing_file.is_file() and existing_file.read_text(encoding="utf-8") == "keep file"

    # Also test dangling symlink at destination
    dest_dir2 = tmp_path / "dst2"
    dest_dir2.mkdir()
    dangling = dest_dir2 / "item"
    dangling.symlink_to(tmp_path / "missing_target")

    w2 = CopyMoveWorker(
        [str(src_dir)],
        str(dest_dir2),
        options=CopyOptions(conflict_dir=ConflictMode.OVERWRITE),
    )
    res2: list[tuple[bool, str]] = []
    w2.finished.connect(lambda ok, msg: res2.append((ok, msg)))
    w2.run()

    assert res2 and res2[-1][0] is False
    assert os.path.islink(dangling)


# ---------------------------------------------------------------------------
# P1-10: CopyMoveWorker.run() exception safety + strict algorithm allowlist
# ---------------------------------------------------------------------------


def test_p1_10_copy_move_worker_emits_finished_on_unhandled_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "a.txt"
    src.write_text("x", encoding="utf-8")
    dest = tmp_path / "dst"
    dest.mkdir()

    worker = CopyMoveWorker([str(src)], str(dest))
    monkeypatch.setattr(worker, "_scan_sources", lambda _s: (_ for _ in ()).throw(RuntimeError("scan boom")))
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert results == [(False, "scan boom")]


@pytest.mark.parametrize("bad_algo", ["pbkdf2_hmac", "algorithms_guaranteed", "__dict__", "bogus", ""])
def test_p1_10_verify_rejects_non_allowlisted_algorithms(tmp_path: Path, bad_algo: str) -> None:
    src = tmp_path / "src.txt"
    dest = tmp_path / "dst" / "src.txt"
    dest.parent.mkdir()
    src.write_text("hello", encoding="utf-8")

    with pytest.raises(ValueError, match="Unsupported verification algorithm"):
        normalize_verify_algorithm(bad_algo)

    with pytest.raises(ValueError, match="Unsupported verification algorithm"):
        verify_file_pair(str(src), str(src), algorithm=bad_algo)

    # CopyMoveWorker._verify_pairs must reject cleanly without calling getattr(hashlib, bad_algo)
    worker = CopyMoveWorker(
        [str(src)],
        str(dest.parent),
        options=CopyOptions(verify=True, verify_algorithm=bad_algo),
    )
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()
    assert len(results) == 1 and results[0][0] is False
    assert "Unsupported verification algorithm" in results[0][1]

    # VerifyWorker must also fail cleanly on unsupported algorithms
    vw = VerifyWorker([(str(src), str(src))], algorithm=bad_algo)
    v_results: list[tuple[bool, str]] = []
    vw.finished_verify.connect(lambda ok, msg: v_results.append((ok, msg)))
    vw.run()
    assert len(v_results) == 1 and v_results[0][0] is False


# ---------------------------------------------------------------------------
# P1-11: DeleteWorker cancellation on last item's no-trash prompt
# ---------------------------------------------------------------------------


def test_p1_11_delete_worker_cancel_on_last_no_trash_prompt_reports_cancelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "victim.txt"
    target.write_text("keep", encoding="utf-8")

    monkeypatch.setattr("atbcmder.platform.macos.send_to_trash", lambda _p: (_ for _ in ()).throw(OSError(errno.ENOTSUP, "ENOTSUP")))

    worker = DeleteWorker([str(target)], use_trash=True)
    prompted = threading.Event()
    results: list[tuple[bool, str]] = []

    def on_no_trash(_path: str, _msg: str) -> None:
        prompted.set()
        worker.cancel()

    worker.trash_unavailable.connect(on_no_trash)
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert prompted.is_set()
    assert results == [(False, "Cancelled")]
    assert target.exists() and target.read_text(encoding="utf-8") == "keep"


# ---------------------------------------------------------------------------
# P1-22: StreamCopyWorker ConflictMode.OVERWRITE_OLDER
# ---------------------------------------------------------------------------


def test_p1_22_stream_copy_overwrite_older_local_files(tmp_path: Path) -> None:
    VFSManager.reset_instance()
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()

    newer_src = src_dir / "newer.txt"
    newer_src.write_bytes(b"from_newer_src")
    older_dst = dst_dir / "newer.txt"
    older_dst.write_bytes(b"old_dst")
    os.utime(older_dst, (1000.0, 1000.0))
    os.utime(newer_src, (2000.0, 2000.0))

    older_src = src_dir / "older.txt"
    older_src.write_bytes(b"from_older_src")
    newer_dst = dst_dir / "older.txt"
    newer_dst.write_bytes(b"fresh_dst")
    os.utime(older_src, (1000.0, 1000.0))
    os.utime(newer_dst, (2000.0, 2000.0))

    opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE_OLDER, conflict_dir=ConflictMode.MERGE)
    worker = StreamCopyWorker([str(newer_src), str(older_src)], str(dst_dir), is_move=True, options=opts)
    finished: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: finished.append((ok, msg)))
    worker.run()

    assert finished and finished[-1][0] is True
    assert older_dst.read_bytes() == b"from_newer_src"
    assert not newer_src.exists()  # moved because source was newer
    assert newer_dst.read_bytes() == b"fresh_dst"
    assert older_src.exists()  # skipped because source was older, not deleted on move


def test_p1_22_stream_copy_overwrite_older_remote_vfs(monkeypatch: pytest.MonkeyPatch) -> None:
    VFSManager.reset_instance()
    root = f"/p1_22_{uuid.uuid4().hex[:8]}"
    mem = MemoryFileSystem()
    mem.pipe(f"{root}/src/a.txt", b"src_a")
    mem.pipe(f"{root}/dst/a.txt", b"dst_a")
    mem.pipe(f"{root}/src/b.txt", b"src_b")
    mem.pipe(f"{root}/dst/b.txt", b"dst_b")

    orig_info = mem.info
    mtimes = {
        f"{root}/src/a.txt": 3000.0,
        f"{root}/dst/a.txt": 1000.0,
        f"{root}/src/b.txt": 1000.0,
        f"{root}/dst/b.txt": 3000.0,
    }

    def fake_info(path: str, **kwargs: object) -> dict:
        d = dict(orig_info(path, **kwargs))
        if path in mtimes:
            d["mtime"] = mtimes[path]
        return d

    monkeypatch.setattr(mem, "info", fake_info)

    opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE_OLDER)
    worker = StreamCopyWorker(
        [f"memory://{root}/src/a.txt", f"memory://{root}/src/b.txt"],
        f"memory://{root}/dst",
        options=opts,
    )
    finished: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: finished.append((ok, msg)))
    worker.run()

    assert finished and finished[-1][0] is True
    assert mem.cat(f"{root}/dst/a.txt") == b"src_a"
    assert mem.cat(f"{root}/dst/b.txt") == b"dst_b"


# ---------------------------------------------------------------------------
# P1-23: Conflict dialog 'cancel' sets cancelled flag in StreamCopyWorker & ProcessIOEngine
# ---------------------------------------------------------------------------


def test_p1_23_stream_copy_conflict_cancel_aborts_operation(tmp_path: Path) -> None:
    VFSManager.reset_instance()
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()

    f1 = src_dir / "1.txt"
    f2 = src_dir / "2.txt"
    f1.write_bytes(b"new1")
    f2.write_bytes(b"new2")
    (dst_dir / "1.txt").write_bytes(b"old1")

    worker = StreamCopyWorker(
        [str(f1), str(f2)],
        str(dst_dir),
        is_move=True,
        options=CopyOptions(conflict_file=ConflictMode.ASK),
    )
    finished: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: finished.append((ok, msg)))
    worker.conflict_detected.connect(lambda _s, _d: worker.wake_for_conflict("cancel"))
    worker.run()

    assert worker._cancelled is True
    assert finished and finished[-1][0] is False
    assert (dst_dir / "1.txt").read_bytes() == b"old1"
    assert not (dst_dir / "2.txt").exists()
    assert f1.exists() and f2.exists()


def test_p1_23_io_engine_conflict_cancel_sets_cancelled_and_aborts(tmp_path: Path) -> None:
    src = tmp_path / "src.txt"
    dest = tmp_path / "dest.txt"
    src.write_bytes(b"new")
    dest.write_bytes(b"old")

    engine = ProcessIOEngine()
    engine.on_conflict = lambda _s, _d: setattr(engine, "resolution", "cancel")
    ok, msg = engine.copy_path(str(src), str(dest), CopyOptions(conflict_file=ConflictMode.ASK), is_move=True)

    assert engine.cancelled is True
    assert not ok and msg == "Cancelled"
    assert dest.read_bytes() == b"old"
    assert src.exists()


# ---------------------------------------------------------------------------
# P1-27: ProcessTransferWorker synchronized stdin & _start_sent access
# ---------------------------------------------------------------------------


def test_p1_27_process_transfer_worker_concurrent_stdin_access_and_cleanup() -> None:
    written: list[str] = []
    closed_flag = False
    lock = threading.Lock()

    class _CheckingPipe:
        def write(self, data: str) -> int:
            with lock:
                if closed_flag:
                    raise ValueError("I/O operation on closed file.")
                written.append(data)
                return len(data)

        def flush(self) -> None:
            with lock:
                if closed_flag:
                    raise ValueError("I/O operation on closed file.")

        def close(self) -> None:
            nonlocal closed_flag
            with lock:
                closed_flag = True

    worker = ProcessTransferWorker(["/tmp/a"], "/tmp/b")
    proc = SimpleNamespace(
        stdin=_CheckingPipe(),
        stdout=None,
        stderr=None,
        poll=lambda: None,
        terminate=lambda: None,
        kill=lambda: None,
        wait=lambda **_kw: 0,
    )
    worker.process = proc

    errors: list[Exception] = []

    def spam_commands() -> None:
        try:
            for _ in range(50):
                worker.pause()
                worker.resume()
                worker.resolve_conflict("overwrite")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=spam_commands)
    t2 = threading.Thread(target=worker._cleanup_process)
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)

    assert not errors
    assert closed_flag is True
    count_before = len(written)
    # Subsequent writes after cleanup must be no-ops without touching closed stdin
    worker.pause()
    worker.resume()
    worker.cancel()
    assert len(written) == count_before


def test_p1_27_invalid_rename_to_del_does_not_raise_attribute_error() -> None:
    with pytest.raises(ValueError):
        w = ProcessTransferWorker(["/tmp/a"], "/tmp/b", rename_to="../evil")
        del w
    # Explicit manual construction check for __del__ when validate_rename_to failed
    w_obj = ProcessTransferWorker.__new__(ProcessTransferWorker)
    try:
        ProcessTransferWorker.__init__(w_obj, ["/tmp/a"], "/tmp/b", rename_to="bad/name")
    except ValueError:
        pass
    w_obj.__del__()


# ---------------------------------------------------------------------------
# P1-28: TrashWorker accepts symlinks while guarding TOCTOU swaps
# ---------------------------------------------------------------------------


def test_p1_28_trash_worker_symlink_accepts_link_and_rejects_toctou_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "real.txt"
    target.write_text("keep", encoding="utf-8")
    link = tmp_path / "link.txt"
    link.symlink_to(target)

    # Dangling symlink too
    dangling = tmp_path / "dangling.txt"
    dangling.symlink_to(tmp_path / "nonexistent.txt")

    trashed: list[str] = []
    monkeypatch.setattr("send2trash.send2trash", lambda p: trashed.append(p))

    for p in (link, dangling):
        worker = TrashWorker(TrashTarget.capture(str(p)))
        worker.run()
        assert not worker.changed
        assert worker.result.success is True
    assert trashed == [str(link), str(dangling)]

    # TOCTOU: regular file swapped to symlink after capture must still be rejected
    victim = tmp_path / "victim.txt"
    victim.write_text("v", encoding="utf-8")
    captured = TrashTarget.capture(str(victim))
    victim.unlink()
    victim.symlink_to(target)

    swapped_worker = TrashWorker(captured)
    swapped_worker.run()
    assert swapped_worker.changed is True
    assert swapped_worker.result.success is False
    assert str(victim) not in trashed


# ---------------------------------------------------------------------------
# P1-143: atomic_write does not mutate global umask at runtime
# ---------------------------------------------------------------------------


def test_p1_143_atomic_write_does_not_call_os_umask_at_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        atomic_mod.os,
        "umask",
        lambda *_a: (_ for _ in ()).throw(AssertionError("os.umask must not be called at runtime")),
    )

    new_file = tmp_path / "fresh.txt"
    atomic_write_text(new_file, "hello")
    assert new_file.read_text(encoding="utf-8") == "hello"
    assert stat.S_IMODE(new_file.stat().st_mode) == atomic_mod._DEFAULT_FILE_MODE

    existing = tmp_path / "exec.sh"
    existing.write_bytes(b"old")
    existing.chmod(0o750)
    atomic_write_bytes(existing, b"new")
    assert existing.read_bytes() == b"new"
    assert stat.S_IMODE(existing.stat().st_mode) == 0o750


# ---------------------------------------------------------------------------
# P1-144: safe_qthread_cleanup / retire_cancelled_thread native finished() binding
# ---------------------------------------------------------------------------


class _ShadowedFinishedWorker(QThread):
    finished = Signal(bool, str)

    def __init__(self, gate: threading.Event) -> None:
        super().__init__()
        self._gate = gate
        self.early_signal_emitted = threading.Event()

    def run(self) -> None:
        # Shadowed Signal(bool, str) fires long before run() unwinds.
        self.finished.emit(True, "early")
        self.early_signal_emitted.set()
        self._gate.wait(timeout=2.0)


class _AttrShadowedWorker(QThread):
    finished = "not_a_signal"

    def __init__(self, gate: threading.Event) -> None:
        super().__init__()
        self._gate = gate

    def run(self) -> None:
        self._gate.wait(timeout=2.0)


def test_p1_144_safe_qthread_cleanup_uses_native_finished_signal(qtbot) -> None:
    gate = threading.Event()
    worker = _ShadowedFinishedWorker(gate)
    worker.start()
    assert worker.early_signal_emitted.wait(timeout=2.0)
    QCoreApplication.processEvents()

    # Worker is still blocked on gate: safe_qthread_cleanup must retain it in _ORPHANED_RUNNING_QTHREADS
    # even though shadowed finished(bool, str) already emitted.
    safe_qthread_cleanup(worker, wait_ms=10)
    QCoreApplication.processEvents()
    assert worker in _ORPHANED_RUNNING_QTHREADS
    assert worker.isRunning()

    # Release the OS thread and wait for native QThread::finished() to discard it.
    gate.set()
    qtbot.waitUntil(lambda: not worker.isRunning() and worker not in _ORPHANED_RUNNING_QTHREADS, timeout=3000)
    reap_orphaned_qthreads()
    worker.wait(1000)

    # Also verify non-Signal `finished` attribute works without throwing.
    gate2 = threading.Event()
    attr_worker = _AttrShadowedWorker(gate2)
    attr_worker.start()
    safe_qthread_cleanup(attr_worker, wait_ms=10)
    assert attr_worker in _ORPHANED_RUNNING_QTHREADS
    gate2.set()
    qtbot.waitUntil(lambda: not attr_worker.isRunning() and attr_worker not in _ORPHANED_RUNNING_QTHREADS, timeout=3000)
    attr_worker.wait(1000)


def test_p1_144_retire_cancelled_thread_waits_for_native_finished(qtbot) -> None:
    class _Receiver(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.called = False

        @Slot()
        def on_done(self) -> None:
            self.called = True

    gate = threading.Event()
    worker = _ShadowedFinishedWorker(gate)
    recv = _Receiver()
    worker.start()
    assert worker.early_signal_emitted.wait(timeout=2.0)
    QCoreApplication.processEvents()

    still_running = retire_cancelled_thread(worker, 10, recv.on_done)
    QCoreApplication.processEvents()
    assert still_running is True
    assert recv.called is False  # must NOT fire on early shadowed Signal(bool, str)

    gate.set()
    qtbot.waitUntil(lambda: recv.called and not is_thread_running(worker), timeout=3000)


def test_p1_23_directory_conflict_cancel_aborts_both_workers(tmp_path: Path) -> None:
    VFSManager.reset_instance()
    src_dir = tmp_path / "src" / "sub"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir(parents=True)
    (dst_dir / "sub").mkdir(parents=True)
    (src_dir / "1.txt").write_bytes(b"s1")
    (src_dir / "2.txt").write_bytes(b"s2")
    (dst_dir / "sub" / "1.txt").write_bytes(b"d1")
    (dst_dir / "sub" / "2.txt").write_bytes(b"d2")

    sw = StreamCopyWorker(
        [str(src_dir)],
        str(dst_dir),
        is_move=True,
        options=CopyOptions(conflict_file=ConflictMode.ASK, conflict_dir=ConflictMode.MERGE),
    )
    sw_prompts: list[tuple[str, str]] = []
    sw_res: list[tuple[bool, str]] = []
    sw.finished.connect(lambda ok, msg: sw_res.append((ok, msg)))
    sw.conflict_detected.connect(lambda s, d: (sw_prompts.append((s, d)), sw.wake_for_conflict("cancel")))
    sw.run()
    assert sw._cancelled is True
    assert len(sw_prompts) == 1
    assert sw_res and sw_res[-1][0] is False
    assert (src_dir / "1.txt").exists() and (src_dir / "2.txt").exists()
    assert (dst_dir / "sub" / "1.txt").read_bytes() == b"d1"
    assert (dst_dir / "sub" / "2.txt").read_bytes() == b"d2"

    engine = ProcessIOEngine()
    io_prompts: list[tuple[str, str]] = []
    engine.on_conflict = lambda s, d: (io_prompts.append((s, d)), setattr(engine, "resolution", "cancel"))
    ok, msg = engine.copy_path(
        str(src_dir),
        str(dst_dir / "sub"),
        CopyOptions(conflict_file=ConflictMode.ASK, conflict_dir=ConflictMode.MERGE),
        is_move=True,
    )
    assert engine.cancelled is True
    assert len(io_prompts) == 1
    assert not ok and msg == "Cancelled"
    assert (src_dir / "1.txt").exists() and (src_dir / "2.txt").exists()
    assert (dst_dir / "sub" / "1.txt").read_bytes() == b"d1"
    assert (dst_dir / "sub" / "2.txt").read_bytes() == b"d2"


def test_p1_156_io_engine_symlink_move_reports_unlink_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = tmp_path / "real.txt"
    real.write_bytes(b"target")
    link = tmp_path / "link.txt"
    link.symlink_to(real)
    dst = tmp_path / "dst.txt"

    engine = ProcessIOEngine()
    monkeypatch.setattr(os, "unlink", lambda *_a, **_kw: (_ for _ in ()).throw(PermissionError("locked")))
    ok, msg = engine.copy_path(str(link), str(dst), CopyOptions(follow_links=False), is_move=True)

    assert not ok
    assert len(engine.errors) == 1 and "link.txt" in msg
    assert os.path.islink(dst)


# ---------------------------------------------------------------------------
# P1-156: ProcessIOEngine._remove_file symlink safety and move error reporting
# ---------------------------------------------------------------------------


def test_p1_156_remove_file_never_chmods_symlink_and_propagates_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = tmp_path / "real.txt"
    real.write_text("target", encoding="utf-8")
    real.chmod(0o444)
    link = tmp_path / "link.txt"
    link.symlink_to(real)

    chmod_calls: list[str] = []
    real_chmod = os.chmod

    def spy_chmod(path: str | bytes, mode: int, *args: object, **kwargs: object) -> None:
        chmod_calls.append(os.fspath(path))
        real_chmod(path, mode, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "chmod", spy_chmod)
    monkeypatch.setattr(os, "unlink", lambda *_a, **_kw: (_ for _ in ()).throw(PermissionError("locked")))

    try:
        with pytest.raises(PermissionError):
            ProcessIOEngine._remove_file(str(link))
        assert chmod_calls == []
        assert stat.S_IMODE(real.stat().st_mode) == 0o444
    finally:
        real.chmod(0o644)


def test_p1_156_io_engine_move_reports_source_unlink_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_bytes(b"data")

    engine = ProcessIOEngine()
    monkeypatch.setattr(os, "rename", lambda *_a, **_kw: (_ for _ in ()).throw(OSError("EXDEV")))
    monkeypatch.setattr(os, "unlink", lambda *_a, **_kw: (_ for _ in ()).throw(PermissionError("locked")))

    ok, msg = engine.copy_path(str(src), str(dst), CopyOptions(), is_move=True)

    assert not ok
    assert len(engine.errors) > 0 and "src.txt" in msg
    assert dst.read_bytes() == b"data"


# ---------------------------------------------------------------------------
# P1-157: verify_file_pair + ProcessIOEngine.copy_file verification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("algo", sorted(ALLOWED_VERIFY_ALGORITHMS))
def test_p1_157_verify_file_pair_algorithms_and_mismatch(tmp_path: Path, algo: str) -> None:
    a = tmp_path / "a.bin"
    b = tmp_path / "b.bin"
    c = tmp_path / "c.bin"
    payload = b"ATBCmder checksum payload " * 100
    a.write_bytes(payload)
    b.write_bytes(payload)
    c.write_bytes(payload + b"!")

    assert verify_file_pair(str(a), str(b), algorithm=algo) is True
    assert verify_file_pair(str(a), str(c), algorithm=algo) is False
    assert verify_file_pair(str(a), str(b), algorithm=algo, is_cancelled=lambda: True) is False

    # Symlink dest rejected
    link = tmp_path / "link.bin"
    link.symlink_to(b)
    assert verify_file_pair(str(a), str(link), algorithm=algo) is False

    # Sanity check against hashlib for sha256
    if algo == "sha256":
        assert hashlib.sha256(a.read_bytes()).hexdigest() == hashlib.sha256(b.read_bytes()).hexdigest()


def test_p1_157_io_engine_verify_failure_preserves_target_and_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_bytes(b"new precious content")
    dst.write_bytes(b"original target content")

    seen_calls: list[tuple[str, str, str]] = []

    def fake_verify(s: str, d: str, algorithm: str = "sha256", is_cancelled: object = None) -> bool:
        seen_calls.append((s, d, algorithm))
        return False

    monkeypatch.setattr("atbcmder.core.verify_worker.verify_file_pair", fake_verify)

    engine = ProcessIOEngine()
    opts = CopyOptions(verify=True, verify_algorithm="sha256", conflict_file=ConflictMode.OVERWRITE)
    ok, msg = engine.copy_file(str(src), str(dst), opts, is_move=True)

    assert not ok
    assert "Verify failed" in msg and len(engine.errors) == 1
    assert len(seen_calls) == 1
    assert seen_calls[0][0] == str(src)
    assert seen_calls[0][1] != str(dst)  # staged temp file verified BEFORE os.replace
    assert seen_calls[0][2] == "sha256"
    # Original dest and move source must both remain intact, with no .atbtmp left behind
    assert dst.read_bytes() == b"original target content"
    assert src.read_bytes() == b"new precious content"
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".atbtmp")] == []


def test_p1_157_io_engine_verify_fresh_move_preserves_source_on_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_bytes(b"move payload")

    monkeypatch.setattr("atbcmder.core.verify_worker.verify_file_pair", lambda *_a, **_kw: False)

    engine = ProcessIOEngine()
    opts = CopyOptions(verify=True, verify_algorithm="md5", conflict_file=ConflictMode.OVERWRITE)
    ok, _msg = engine.copy_file(str(src), str(dst), opts, is_move=True)

    assert not ok
    assert src.exists() and src.read_bytes() == b"move payload"
    assert not dst.exists()
