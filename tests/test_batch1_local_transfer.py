"""Regression tests for batch 1 local-transfer fixes: P0-02 and P0-06."""
from __future__ import annotations

import io
import os
import stat
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from atbcmder.core import file_ops
from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.file_ops import CopyMoveWorker, DeleteWorker, remove_tree_cancellable
from atbcmder.core.transfer_dispatcher import ProcessTransferWorker, TransferDispatcher
from atbcmder.core.transfer_queue import TransferQueue, TransferTask
from atbcmder.ui.main_window import MainWindow
from atbcmder.worker import process_main
from atbcmder.worker.ipc_protocol import IPCMessageType, deserialize_ipc_message, serialize_ipc_message


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_main_window(qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MainWindow:
    from atbcmder.core.session_manager import SessionManager

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(exist_ok=True)
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(cfg_dir))
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    monkeypatch.setattr(SessionManager, "load", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_check_for_updates_on_startup", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_update_global_hotkey_status", lambda *a, **kw: None)

    win = MainWindow()
    qtbot.addWidget(win)
    return win


def _close_main_window(win: MainWindow) -> None:
    for panel in (win.left_panel, win.right_panel):
        for tab in panel.tabs:
            tab.model.shutdown()
    if hasattr(win, "_atbsys_bridge"):
        win._atbsys_bridge.stop_status_watch()
    win.close()


class _ControlledStdin(io.RawIOBase):
    """In-memory readable stream that blocks at EOF until trigger_eof() is called."""

    def __init__(self, initial: bytes) -> None:
        self._buf = initial
        self._eof_event = threading.Event()

    def readable(self) -> bool:
        return True

    def readinto(self, b: bytearray | memoryview) -> int:
        if self._buf:
            n = min(len(b), len(self._buf))
            b[:n] = self._buf[:n]
            self._buf = self._buf[n:]
            return n
        self._eof_event.wait(timeout=5.0)
        return 0

    def trigger_eof(self) -> None:
        self._eof_event.set()


def _run_process_main(payload: dict, monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Run process_main.main() synchronously with an in-memory stdin/stdout IPC pair."""
    raw_bytes = serialize_ipc_message(IPCMessageType.COMMAND, payload).encode("utf-8")
    raw_in = _ControlledStdin(raw_bytes)
    fake_stdin = io.TextIOWrapper(raw_in, encoding="utf-8")
    out_buf = io.BytesIO()
    fake_stdout = io.TextIOWrapper(out_buf, encoding="utf-8")

    monkeypatch.setattr("sys.stdin", fake_stdin)
    monkeypatch.setattr("sys.stdout", fake_stdout)
    try:
        process_main.main()
        fake_stdout.flush()
    finally:
        raw_in.trigger_eof()

    events: list[dict] = []
    for line in out_buf.getvalue().decode("utf-8").splitlines():
        if line.strip():
            _, evt_payload = deserialize_ipc_message(line)
            events.append(evt_payload)
    return events


def _simulate_top_level_junction(
    monkeypatch: pytest.MonkeyPatch,
    junction: Path,
    victim_dir: Path,
    scandir_calls: list[str],
    removed_junctions: list[str] | None = None,
) -> None:
    orig_isjunction = os.path.isjunction
    orig_islink = os.path.islink
    orig_isdir = os.path.isdir
    orig_scandir = os.scandir
    orig_rmdir = os.rmdir

    def fake_isjunction(p) -> bool:
        return str(p) == str(junction) or orig_isjunction(p)

    def fake_islink(p) -> bool:
        if str(p) == str(junction):
            return False
        return orig_islink(p)

    def fake_isdir(p) -> bool:
        if str(p) == str(junction):
            return True
        return orig_isdir(p)

    def fake_scandir(p="."):
        scandir_calls.append(str(p))
        if str(p) == str(junction):
            return orig_scandir(victim_dir)
        return orig_scandir(p)

    def fake_rmdir(p, *args, **kwargs) -> None:
        if str(p) == str(junction) and removed_junctions is not None:
            removed_junctions.append(str(p))
            return
        orig_rmdir(p, *args, **kwargs)

    monkeypatch.setattr(file_ops.os.path, "isjunction", fake_isjunction)
    monkeypatch.setattr(file_ops.os.path, "islink", fake_islink)
    monkeypatch.setattr(file_ops.os.path, "isdir", fake_isdir)
    monkeypatch.setattr(file_ops.os, "scandir", fake_scandir)
    if removed_junctions is not None:
        monkeypatch.setattr(file_ops.os, "rmdir", fake_rmdir)


# ---------------------------------------------------------------------------
# P0-02: Top-level NTFS junctions in remove_tree_cancellable & DeleteWorker
# ---------------------------------------------------------------------------

def test_p0_02_remove_tree_cancellable_top_level_junction_never_calls_scandir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    victim_dir = tmp_path / "victim"
    victim_dir.mkdir()
    victim_file = victim_dir / "keep.txt"
    victim_file.write_text("precious", encoding="utf-8")

    junction = tmp_path / "top_junction"
    junction.mkdir()

    scandir_calls: list[str] = []
    _simulate_top_level_junction(monkeypatch, junction, victim_dir, scandir_calls)

    remove_tree_cancellable(str(junction), lambda: False)

    assert not junction.exists()
    assert victim_file.exists() and victim_file.read_text(encoding="utf-8") == "precious"
    assert str(junction) not in scandir_calls


def test_p0_02_remove_tree_cancellable_junction_readonly_retry_and_notadir_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    junction = tmp_path / "ro_junction"
    junction.mkdir()
    victim_dir = tmp_path / "victim"
    victim_dir.mkdir()
    (victim_dir / "keep.txt").write_text("keep", encoding="utf-8")

    scandir_calls: list[str] = []
    _simulate_top_level_junction(monkeypatch, junction, victim_dir, scandir_calls)

    real_rmdir = os.rmdir
    chmod_calls: list[tuple[str, int]] = []
    rmdir_attempts = {"n": 0}

    def flaky_rmdir(p: str) -> None:
        if str(p) == str(junction):
            rmdir_attempts["n"] += 1
            if rmdir_attempts["n"] == 1:
                raise PermissionError(13, "readonly junction", p)
        real_rmdir(p)

    monkeypatch.setattr(file_ops.os, "rmdir", flaky_rmdir)
    monkeypatch.setattr(file_ops.os, "chmod", lambda p, mode: chmod_calls.append((str(p), mode)))

    remove_tree_cancellable(str(junction), lambda: False)
    assert rmdir_attempts["n"] == 2
    assert chmod_calls == [(str(junction), stat.S_IWRITE)]
    assert not junction.exists()
    assert str(junction) not in scandir_calls

    # NotADirectoryError fallback to os.unlink
    junction2 = tmp_path / "nad_junction"
    junction2.write_text("", encoding="utf-8")
    _simulate_top_level_junction(monkeypatch, junction2, victim_dir, scandir_calls)
    monkeypatch.setattr(file_ops.os, "rmdir", lambda p: (_ for _ in ()).throw(NotADirectoryError(p)))
    remove_tree_cancellable(str(junction2), lambda: False)
    assert not junction2.exists()
    assert (victim_dir / "keep.txt").exists()


def test_p0_02_delete_worker_top_level_junction_preserves_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    victim_dir = tmp_path / "victim"
    victim_dir.mkdir()
    victim_file = victim_dir / "important.txt"
    victim_file.write_text("survive", encoding="utf-8")

    junction = tmp_path / "top_junction"
    junction.mkdir()

    scandir_calls: list[str] = []
    removed_junctions: list[str] = []
    _simulate_top_level_junction(
        monkeypatch, junction, victim_dir, scandir_calls, removed_junctions=removed_junctions
    )

    worker = DeleteWorker([str(junction)], use_trash=False)
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert results and results[0][0] is True
    assert removed_junctions == [str(junction)]
    assert str(junction) not in scandir_calls
    assert victim_file.exists() and victim_file.read_text(encoding="utf-8") == "survive"


# ---------------------------------------------------------------------------
# P0-06: CopyMoveWorker, ProcessTransferWorker/process_main, TransferQueue, MainWindow
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_name", [".", "..", "a/b", "a\\b", "bad\0name"])
def test_p0_06_invalid_rename_to_rejected(tmp_path: Path, bad_name: str) -> None:
    with pytest.raises(ValueError, match="single filename"):
        CopyMoveWorker([str(tmp_path / "a.txt")], str(tmp_path), rename_to=bad_name)
    with pytest.raises(ValueError, match="single filename"):
        ProcessTransferWorker([str(tmp_path / "a.txt")], str(tmp_path), rename_to=bad_name)

    events = _run_process_main(
        {
            "cmd": "start",
            "sources": [str(tmp_path / "a.txt")],
            "dest": str(tmp_path),
            "move": False,
            "rename_to": bad_name,
        },
        pytest.MonkeyPatch(),
    )
    assert events[-1]["evt"] == "finished"
    assert events[-1]["success"] is False


def test_p0_06_copy_move_worker_rename_to_skip_overwrite_and_move(tmp_path: Path) -> None:
    # 1. Pre-existing dst/src_name + SKIP + rename_to="renamed.txt":
    #    dst/src_name stays untouched and dst/renamed.txt gets copied.
    src_dir = tmp_path / "src1"
    dst_dir = tmp_path / "dst1"
    src_dir.mkdir()
    dst_dir.mkdir()
    src = src_dir / "a.txt"
    src.write_text("from_src", encoding="utf-8")
    dst_orig = dst_dir / "a.txt"
    dst_orig.write_text("must_stay_a", encoding="utf-8")

    w1 = CopyMoveWorker(
        [str(src)],
        str(dst_dir),
        move=False,
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
        rename_to="renamed.txt",
    )
    res1: list[tuple[bool, str]] = []
    w1.finished.connect(lambda ok, msg: res1.append((ok, msg)))
    w1.run()
    assert res1[0][0] is True
    assert dst_orig.read_text(encoding="utf-8") == "must_stay_a"
    assert (dst_dir / "renamed.txt").read_text(encoding="utf-8") == "from_src"

    # 2. Pre-existing dst/renamed.txt + SKIP + move=True:
    #    dst/renamed.txt keeps original, no dst/src_name orphan, src/src_name NOT deleted.
    src_dir2 = tmp_path / "src2"
    dst_dir2 = tmp_path / "dst2"
    src_dir2.mkdir()
    dst_dir2.mkdir()
    src2 = src_dir2 / "a.txt"
    src2.write_text("from_src2", encoding="utf-8")
    dst_target2 = dst_dir2 / "renamed.txt"
    dst_target2.write_text("keep_target", encoding="utf-8")

    w2 = CopyMoveWorker(
        [str(src2)],
        str(dst_dir2),
        move=True,
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
        rename_to="renamed.txt",
    )
    res2: list[tuple[bool, str]] = []
    w2.finished.connect(lambda ok, msg: res2.append((ok, msg)))
    w2.run()
    assert res2[0][0] is True
    assert dst_target2.read_text(encoding="utf-8") == "keep_target"
    assert not (dst_dir2 / "a.txt").exists()
    assert src2.exists() and src2.read_text(encoding="utf-8") == "from_src2"

    # 3. Pre-existing dst/renamed.txt + OVERWRITE + move=True:
    #    dst/renamed.txt overwritten atomically and src/src_name deleted.
    w3 = CopyMoveWorker(
        [str(src2)],
        str(dst_dir2),
        move=True,
        options=CopyOptions(conflict_file=ConflictMode.OVERWRITE),
        rename_to="renamed.txt",
    )
    res3: list[tuple[bool, str]] = []
    w3.finished.connect(lambda ok, msg: res3.append((ok, msg)))
    w3.run()
    assert res3[0][0] is True
    assert dst_target2.read_text(encoding="utf-8") == "from_src2"
    assert not src2.exists()
    assert not (dst_dir2 / "a.txt").exists()


def test_p0_06_copy_move_worker_fast_dir_move_respects_dangling_symlink(tmp_path: Path) -> None:
    src_dir = tmp_path / "src_folder"
    src_dir.mkdir()
    (src_dir / "item.txt").write_text("data", encoding="utf-8")

    dst_parent = tmp_path / "dst"
    dst_parent.mkdir()
    dangling = dst_parent / "renamed_folder"
    dangling.symlink_to(tmp_path / "missing_target")

    worker = CopyMoveWorker(
        [str(src_dir)],
        str(dst_parent),
        move=True,
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
        rename_to="renamed_folder",
    )
    results: list[tuple[bool, str]] = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert results[0][0] is False
    assert os.path.islink(dangling)
    assert (src_dir / "item.txt").read_text(encoding="utf-8") == "data"


def test_p0_06_process_main_rename_to_skip_and_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Pre-existing dst/src_name + SKIP + rename_to="renamed.txt"
    src_dir = tmp_path / "src1"
    dst_dir = tmp_path / "dst1"
    src_dir.mkdir()
    dst_dir.mkdir()
    src1 = src_dir / "a.txt"
    src1.write_text("new_content", encoding="utf-8")
    dst_orig = dst_dir / "a.txt"
    dst_orig.write_text("untouched_a", encoding="utf-8")

    ev1 = _run_process_main(
        {
            "cmd": "start",
            "sources": [str(src1)],
            "dest": str(dst_dir),
            "move": False,
            "rename_to": "renamed.txt",
            "options": CopyOptions(conflict_file=ConflictMode.SKIP).to_dict(),
        },
        monkeypatch,
    )
    assert ev1[-1] == {"evt": "finished", "success": True, "message": "Completed successfully"}
    assert dst_orig.read_text(encoding="utf-8") == "untouched_a"
    assert (dst_dir / "renamed.txt").read_text(encoding="utf-8") == "new_content"

    # 2. Pre-existing dst/renamed.txt + SKIP + move=True -> target kept, source kept, no orphan
    src_dir2 = tmp_path / "src2"
    dst_dir2 = tmp_path / "dst2"
    src_dir2.mkdir()
    dst_dir2.mkdir()
    src2 = src_dir2 / "a.txt"
    src2.write_text("from_src", encoding="utf-8")
    dst_target2 = dst_dir2 / "renamed.txt"
    dst_target2.write_text("keep_me", encoding="utf-8")

    ev2 = _run_process_main(
        {
            "cmd": "start",
            "sources": [str(src2)],
            "dest": str(dst_dir2),
            "move": True,
            "rename_to": "renamed.txt",
            "options": CopyOptions(conflict_file=ConflictMode.SKIP).to_dict(),
        },
        monkeypatch,
    )
    assert ev2[-1]["success"] is True
    assert dst_target2.read_text(encoding="utf-8") == "keep_me"
    assert not (dst_dir2 / "a.txt").exists()
    assert src2.exists() and src2.read_text(encoding="utf-8") == "from_src"

    # 3. Pre-existing dst/renamed.txt + OVERWRITE + move=True -> overwritten & source deleted
    ev3 = _run_process_main(
        {
            "cmd": "start",
            "sources": [str(src2)],
            "dest": str(dst_dir2),
            "move": True,
            "rename_to": "renamed.txt",
            "options": CopyOptions(conflict_file=ConflictMode.OVERWRITE).to_dict(),
        },
        monkeypatch,
    )
    assert ev3[-1]["success"] is True
    assert dst_target2.read_text(encoding="utf-8") == "from_src"
    assert not src2.exists()
    assert not (dst_dir2 / "a.txt").exists()


def test_p0_06_dispatcher_and_process_worker_forward_rename_to() -> None:
    w_inproc = TransferDispatcher.create_worker(
        ["/tmp/a.txt"], "/tmp/dst", move=False, rename_to="b.txt"
    )
    assert isinstance(w_inproc, CopyMoveWorker)
    assert w_inproc._rename_to == "b.txt"

    w_proc = TransferDispatcher.create_worker(
        ["/tmp/a.txt"], "/tmp/dst", move=True, low_impact=True, rename_to="b.txt"
    )
    assert isinstance(w_proc, ProcessTransferWorker)
    assert w_proc.rename_to == "b.txt"

    # Check IPC start payload carries rename_to
    written: list[str] = []

    class _FakePipe:
        def write(self, data: str) -> None:
            written.append(data)

        def flush(self) -> None:
            pass

        def close(self) -> None:
            pass

    w_proc.process = SimpleNamespace(
        stdin=_FakePipe(),
        stdout=io.StringIO(
            serialize_ipc_message(IPCMessageType.EVENT, {"evt": "finished", "success": True, "message": "ok"})
        ),
        stderr=None,
        poll=lambda: 0,
        terminate=lambda: None,
        kill=lambda: None,
        wait=lambda **kw: 0,
    )
    w_proc._run_transfer()
    _, sent_payload = deserialize_ipc_message(written[0])
    assert sent_payload["rename_to"] == "b.txt"


def test_p0_06_main_window_execute_copy_move_does_not_post_rename(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()
    src_file = src_dir / "a.txt"
    src_file.write_text("from_src", encoding="utf-8")
    dst_orig = dst_dir / "a.txt"
    dst_orig.write_text("must_stay", encoding="utf-8")

    win = _make_main_window(qtbot, tmp_path, monkeypatch)
    try:
        # Mocked finished simulates SKIP without running worker: dst/a.txt must NOT be renamed.
        monkeypatch.setattr(win, "_start_copy_move_worker", lambda w, title: w.finished.emit(True, "Skipped"))
        win._execute_copy_move(
            [str(src_file)],
            str(dst_dir),
            move=False,
            opts=CopyOptions(conflict_file=ConflictMode.SKIP),
            rename_to="renamed.txt",
        )
        assert dst_orig.read_text(encoding="utf-8") == "must_stay"
        assert not (dst_dir / "renamed.txt").exists()

        # Real worker execution via _execute_copy_move copies to renamed.txt and leaves dst/a.txt intact.
        def run_worker(worker, title: str) -> None:
            worker.run()

        monkeypatch.setattr(win, "_start_copy_move_worker", run_worker)
        win._execute_copy_move(
            [str(src_file)],
            str(dst_dir),
            move=False,
            opts=CopyOptions(conflict_file=ConflictMode.SKIP),
            rename_to="renamed.txt",
        )
        assert dst_orig.read_text(encoding="utf-8") == "must_stay"
        assert (dst_dir / "renamed.txt").read_text(encoding="utf-8") == "from_src"
    finally:
        _close_main_window(win)


def test_p0_06_handle_copy_move_vfs_no_gui_probe_and_respects_queue(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    win = _make_main_window(qtbot, tmp_path, monkeypatch)
    try:
        src_file = tmp_path / "a.txt"
        src_file.write_text("hello", encoding="utf-8")
        vfs_dir = "vfs://sftp://user@host/remote/dir"
        vfs_renamed = "vfs://sftp://user@host/remote/dir/renamed.txt"

        monkeypatch.setattr(win, "_get_selected_or_current_paths", lambda: [str(src_file)])
        fake_opp = SimpleNamespace(
            current_model=lambda: SimpleNamespace(current_path=vfs_dir)
        )
        monkeypatch.setattr(win, "_opposite_panel", lambda: fake_opp)

        # Fail immediately if VFSManager.get_instance is touched on the GUI thread.
        from atbcmder.vfs.vfs_manager import VFSManager
        monkeypatch.setattr(
            VFSManager,
            "get_instance",
            staticmethod(lambda: (_ for _ in ()).throw(AssertionError("VFSManager called on GUI thread"))),
        )

        # Case 1: queued VFS copy-and-rename (dest_path != dest_dir)
        opts = CopyOptions(conflict_file=ConflictMode.SKIP)
        fake_dlg = SimpleNamespace(
            exec=lambda: None,
            result=SimpleNamespace(accepted=True, dest_path=vfs_renamed, options=opts, queue_index=1),
        )
        enqueued: list[tuple] = []
        executed: list[tuple] = []
        monkeypatch.setattr("atbcmder.ui.main_window.CopyDialog", lambda *a, **kw: fake_dlg)
        monkeypatch.setattr(win, "_enqueue_copy_move", lambda *a, **kw: enqueued.append((a, kw)))
        monkeypatch.setattr(win, "_execute_copy_move", lambda *a, **kw: executed.append((a, kw)))

        win._handle_copy_move(move=False)
        assert len(enqueued) == 1
        assert executed == []
        assert enqueued[0][0] == ([str(src_file)], vfs_renamed, False, opts, 1)
        assert enqueued[0][1] == {"dest_may_be_file": True}

        # Case 2: queued local copy-and-rename (respects queue_index!)
        enqueued.clear()
        local_dst = tmp_path / "local_dst"
        local_dst.mkdir()
        fake_opp_local = SimpleNamespace(
            current_model=lambda: SimpleNamespace(current_path=str(local_dst))
        )
        monkeypatch.setattr(win, "_opposite_panel", lambda: fake_opp_local)
        fake_dlg.result = SimpleNamespace(
            accepted=True,
            dest_path=str(local_dst / "renamed.txt"),
            options=opts,
            queue_index=2,
        )
        win._handle_copy_move(move=True)
        assert len(enqueued) == 1
        assert enqueued[0][0] == ([str(src_file)], str(local_dst), True, opts, 2)
        assert enqueued[0][1] == {"rename_to": "renamed.txt"}

        # Case 3: relative local dest_path resolves against dest_dir, and same-name file target omits rename_to
        executed.clear()
        fake_dlg.result = SimpleNamespace(
            accepted=True,
            dest_path="a.txt",
            options=opts,
            queue_index=None,
        )
        win._handle_copy_move(move=False)
        assert len(executed) == 1
        assert executed[0][0] == ([str(src_file)], str(local_dst), False, opts)
        assert executed[0][1] == {"rename_to": ""}

        # Case 4: foreground VFS copy when dest_path == dest_dir -> dest_may_be_file=False
        executed.clear()
        monkeypatch.setattr(win, "_opposite_panel", lambda: fake_opp)
        fake_dlg.result = SimpleNamespace(
            accepted=True,
            dest_path=vfs_dir,
            options=opts,
            queue_index=None,
        )
        win._handle_copy_move(move=False)
        assert len(executed) == 1
        assert executed[0][0] == ([str(src_file)], vfs_dir, False, opts)
        assert executed[0][1] == {"dest_may_be_file": False}
    finally:
        _close_main_window(win)


def test_p0_06_transfer_queue_forwards_optional_kwargs_compatibly(tmp_path: Path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("data", encoding="utf-8")
    dst = tmp_path / "dst"
    dst.mkdir()

    # Local queued task with rename_to runs through TransferQueue -> CopyMoveWorker
    q = TransferQueue(0)
    task = TransferTask(
        sources=[str(src)],
        dest=str(dst),
        move=False,
        options=CopyOptions(conflict_file=ConflictMode.SKIP),
        rename_to="queued_renamed.txt",
    )
    results: list[tuple[bool, str]] = []
    q.task_finished.connect(lambda _t, ok, msg: results.append((ok, msg)))
    q.enqueue(task)
    q.wait(5000)
    assert (dst / "queued_renamed.txt").read_text(encoding="utf-8") == "data"

    # Strict 4/5-arg worker doubles stay compatible when rename_to/dest_may_be_file are default,
    # and receive only non-default kwargs when set.
    seen_calls: list[dict] = []

    class _FakeSignal:
        def connect(self, *a, **kw) -> None:
            pass

    class _StrictWorker:
        finished = _FakeSignal()

        def __init__(self, sources, dest_dir, move=False, options=None) -> None:
            seen_calls.append({"default_ctor": True, "sources": sources, "dest_dir": dest_dir})

        def start(self) -> None:
            pass

        def wait(self) -> None:
            pass

    class _RenameWorker:
        finished = _FakeSignal()

        def __init__(self, sources, dest_dir, move=False, options=None, **kw) -> None:
            seen_calls.append({"kwargs": kw, "sources": sources, "dest_dir": dest_dir})

        def start(self) -> None:
            pass

        def wait(self) -> None:
            pass

    with patch("atbcmder.vfs.network_transfer.NetworkTransferWorker", _StrictWorker):
        q2 = TransferQueue(1)
        q2.enqueue(TransferTask(sources=["vfs://sftp://h/a.txt"], dest=str(dst)))
        q2.wait(5000)
    assert seen_calls[-1]["default_ctor"] is True

    with patch("atbcmder.vfs.network_transfer.NetworkTransferWorker", _RenameWorker):
        q3 = TransferQueue(2)
        q3.enqueue(
            TransferTask(
                sources=[str(src)],
                dest="vfs://sftp://h/dir/renamed.txt",
                dest_may_be_file=True,
            )
        )
        q3.wait(5000)
    assert seen_calls[-1]["kwargs"] == {"dest_may_be_file": True}
