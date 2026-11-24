"""Regression tests (xfail) for confirmed P0 file-op, viewer, and thread-lifecycle findings (2026-11-23)."""
from __future__ import annotations

import builtins
import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QThread

from atbcmder.core.copy_options import ConflictMode, CopyOptions
from atbcmder.core.file_ops import remove_tree_cancellable
from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.stream_copy_worker import StreamCopyWorker
from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.split_link_dlg import SplitWorker
from atbcmder.ui.universal_viewer.text_panel import TextPanel


def test_p0_02_remove_tree_cancellable_top_level_junction_preserves_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_target = tmp_path / "real_target"
    real_target.mkdir()
    victim = real_target / "important.txt"
    victim.write_text("keep", encoding="utf-8")

    # Simulate a top-level Windows NTFS junction: isdir=True, islink=False, isjunction=True,
    # whose directory listing exposes the target directory's contents.
    fake_junction = tmp_path / "junction_dir"
    fake_junction.mkdir()

    orig_isjunction = os.path.isjunction
    orig_scandir = os.scandir
    monkeypatch.setattr(os.path, "isjunction", lambda p: str(p) == str(fake_junction) or orig_isjunction(p))
    monkeypatch.setattr(
        os,
        "scandir",
        lambda p=".": orig_scandir(real_target) if str(p) == str(fake_junction) else orig_scandir(p),
    )

    try:
        remove_tree_cancellable(str(fake_junction), lambda: False)
    except OSError:
        pass
    assert victim.exists()


@pytest.mark.xfail(strict=True, reason="P0-03: set_search_results calls deleteLater directly on still-running IsDirChecker QThread")
def test_p0_03_set_search_results_retires_running_isdir_checker_safely(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FileSystemModel(str(tmp_path))

    class _FakeRunningThread:
        def __init__(self) -> None:
            self.result_ready = MagicMock()
            self.deleted_immediately = False
            self.retired_safely = False

        def isRunning(self) -> bool:
            return True

        def deleteLater(self) -> None:
            self.deleted_immediately = True

    fake_ch = _FakeRunningThread()
    model._isdir_checkers.add(fake_ch)  # type: ignore[arg-type]

    retired: list[object] = []
    monkeypatch.setattr(
        "atbcmder.core.fs_model.delete_thread_when_finished",
        lambda t: (retired.append(t), setattr(t, "retired_safely", True)),
    )

    model.set_search_results([])
    model.shutdown()
    assert fake_ch.retired_safely and not fake_ch.deleted_immediately


def test_p0_05_stream_copy_safe_exists_case_insensitive_apfs(tmp_path: Path) -> None:
    src = tmp_path / "src" / "file.txt"
    dst_dir = tmp_path / "dst"
    src.parent.mkdir()
    dst_dir.mkdir()
    src.write_bytes(b"new")
    existing = dst_dir / "File.txt"
    existing.write_bytes(b"old")

    # Skip only if underlying FS is case-sensitive (on macOS APFS default is case-insensitive)
    if not (dst_dir / "file.txt").exists():
        pytest.skip("Filesystem is case-sensitive")

    opts = CopyOptions(conflict_file=ConflictMode.SKIP)
    worker = StreamCopyWorker([str(src)], str(dst_dir), is_move=False, options=opts)
    worker.run()
    assert existing.read_bytes() == b"old"


def test_p0_06_copy_and_rename_does_not_rename_existing_skipped_file(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atbcmder.core.session_manager import SessionManager
    from atbcmder.ui.main_window import MainWindow

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(cfg_dir))
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    monkeypatch.setattr(SessionManager, "load", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_check_for_updates_on_startup", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_update_global_hotkey_status", lambda *a, **kw: None)

    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()
    src_file = src_dir / "a.txt"
    src_file.write_text("from_src", encoding="utf-8")
    pre_existing = dst_dir / "a.txt"
    pre_existing.write_text("must_stay_a", encoding="utf-8")

    win = MainWindow()
    qtbot.addWidget(win)
    monkeypatch.setattr(win, "_start_copy_move_worker", lambda w, title: w.finished.emit(True, "Skipped"))
    win._execute_copy_move(
        [str(src_file)],
        str(dst_dir),
        move=False,
        opts=CopyOptions(conflict_file=ConflictMode.SKIP),
        rename_to="renamed.txt",
    )
    for panel in (win.left_panel, win.right_panel):
        for tab in panel.tabs:
            tab.model.shutdown()
    if hasattr(win, "_atbsys_bridge"):
        win._atbsys_bridge.stop_status_watch()
    win.close()

    assert pre_existing.exists() and not (dst_dir / "renamed.txt").exists()


@pytest.mark.xfail(strict=True, reason="P0-07: QuickViewContainer synchronously calls open() on FIFOs on GUI thread")
def test_p0_07_quick_view_skips_fifo_before_opening(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo = tmp_path / "pipe_no_ext"
    os.mkfifo(fifo)

    opened_fifo = False
    real_open = builtins.open

    def _guarded_open(file, *args, **kwargs):
        nonlocal opened_fifo
        if str(file) == str(fifo):
            opened_fifo = True
            raise OSError("Blocked opening FIFO on GUI thread")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _guarded_open)
    qv = QuickViewContainer()
    qtbot.addWidget(qv)
    qv.load_file(str(fifo))
    qv.cleanup()
    assert not opened_fifo


@pytest.mark.xfail(strict=True, reason="P0-08: SplitWorker reads entire chunk_size into RAM in a single read()")
def test_p0_08_split_worker_streams_in_bounded_buffers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "big.bin"
    src.write_bytes(b"A" * 262_144)
    dst = tmp_path / "parts"
    dst.mkdir()

    read_sizes: list[int] = []
    real_open = builtins.open

    class _SpyReader:
        def __init__(self, f) -> None:
            self._f = f

        def read(self, n: int = -1) -> bytes:
            read_sizes.append(n)
            return self._f.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return self._f.__exit__(*a)

    def _spy_open(file, mode="r", *args, **kwargs):
        fh = real_open(file, mode, *args, **kwargs)
        if str(file) == str(src) and "r" in mode:
            return _SpyReader(fh)
        return fh

    monkeypatch.setattr(builtins, "open", _spy_open)
    worker = SplitWorker(str(src), str(dst), chunk_size=262_144)
    worker.run()
    # Streaming split should read in bounded I/O buffers (e.g. <= 64 KiB), not one chunk_size read().
    assert max(read_sizes) <= 65_536


@pytest.mark.xfail(strict=True, reason="P0-09: TextPanel does not guard against FIFO/special files before opening")
def test_p0_09_text_panel_rejects_fifo_before_starting_worker(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo = tmp_path / "pipe.txt"
    os.mkfifo(fifo)

    started_worker = False

    def _spy_start(self, *args, **kwargs):
        nonlocal started_worker
        started_worker = True

    monkeypatch.setattr(QThread, "start", _spy_start)
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.load(str(fifo))
    assert not started_worker


@pytest.mark.xfail(strict=True, reason="P0-10: TextPanel._perform_search calls nonexistent ViewerStatusBar.show_message")
def test_p0_10_text_panel_perform_search_status_notification_does_not_raise(qtbot) -> None:
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel._stream_eof = False
    panel._file_size = 10 * 1024 * 1024
    panel._loaded_bytes = 1024 * 1024
    panel._max_stream_limit = 50 * 1024 * 1024
    panel.code_viewer.setPlainText("hello world\n")
    panel._load_next_stream_chunk = lambda: None  # type: ignore[method-assign]

    # Searching for an unmatched string when more stream chunks exist hits status_bar.show_message(...)
    panel._perform_search("nonexistent_needle")
