"""Regression tests for P0-09 (TextPanel FIFO/worker lifecycle) and P0-10 (ViewerStatusBar.show_message)."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QThread

import atbcmder.ui.universal_viewer.text_panel as text_panel_mod
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.ui.universal_viewer.status_bar import ViewerStatusBar
from atbcmder.ui.universal_viewer.text_panel import FileLoaderWorker, TextPanel
from atbcmder.utils.qt_utils import _PENDING_DELETE_QTHREADS


DEFAULT_TIMEOUT_MS: int = 5000


class _StalledWorker(QThread):
    """Test worker that blocks on an event until released so retirement paths can be exercised."""

    from PySide6.QtCore import Signal

    chunk_loaded = Signal(str, int, bool)
    chunk_ready = Signal(str)
    error = Signal(str)
    encoding_detected = Signal(str)
    hex_mode_detected = Signal(bool)

    def __init__(self, release_event: threading.Event, parent=None) -> None:
        super().__init__(parent)
        self._release_event = release_event
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def run(self) -> None:
        self._release_event.wait(timeout=3.0)
        # Emit after wait to confirm retired workers cannot mutate the panel.
        self.chunk_loaded.emit("stale content", 13, True)
        self.error.emit("stale error")


@pytest.mark.parametrize("filename", ["pipe.txt", "pipe_no_ext"])
def test_text_panel_load_rejects_fifo_without_starting_worker(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str
) -> None:
    fifo = tmp_path / filename
    os.mkfifo(fifo)

    started = False

    def _spy_start(self, *args, **kwargs):
        nonlocal started
        started = True

    monkeypatch.setattr(QThread, "start", _spy_start)

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.nav_widget.show()
    panel.overlay_label.show()

    panel.load(str(fifo))

    assert not started
    assert panel._active_worker is None
    assert panel._filepath == ""
    assert panel._file_size == 0
    assert panel._stream_eof is True
    assert panel.nav_widget.isHidden()
    assert panel.overlay_label.isHidden()
    assert safe_tr("Skipped special file '%s': not a regular file", str(fifo)) in panel.code_viewer.toPlainText()
    assert "0" in panel.status_bar.size_label.text()
    panel.cleanup()


def test_text_panel_load_rejects_directory_without_starting_worker(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subdir = tmp_path / "folder"
    subdir.mkdir()

    started = False

    def _spy_start(self, *args, **kwargs):
        nonlocal started
        started = True

    monkeypatch.setattr(QThread, "start", _spy_start)

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.load(str(subdir))

    assert not started
    assert panel._active_worker is None
    assert panel._filepath == ""
    assert panel._file_size == 0
    assert panel._stream_eof is True
    assert safe_tr("Skipped special file '%s': not a regular file", str(subdir)) in panel.code_viewer.toPlainText()
    panel.cleanup()


def test_text_panel_load_rejects_symlink_to_fifo_and_allows_symlink_to_regular_file(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo = tmp_path / "target_fifo"
    os.mkfifo(fifo)
    fifo_link = tmp_path / "link_to_fifo.txt"
    fifo_link.symlink_to(fifo)

    real_file = tmp_path / "real.txt"
    real_file.write_text("regular target content", encoding="utf-8")
    file_link = tmp_path / "link_to_file.txt"
    file_link.symlink_to(real_file)

    started_paths: list[str] = []
    orig_start = QThread.start

    def _spy_start(self, *args, **kwargs):
        if isinstance(self, FileLoaderWorker):
            started_paths.append(self.filepath)
        return orig_start(self, *args, **kwargs)

    monkeypatch.setattr(QThread, "start", _spy_start)

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.load(str(fifo_link))
    assert started_paths == []
    assert safe_tr("Skipped special file '%s': not a regular file", str(fifo_link)) in panel.code_viewer.toPlainText()

    panel.load(str(file_link))
    assert len(started_paths) == 1
    qtbot.waitUntil(lambda: "regular target content" in panel.code_viewer.toPlainText(), timeout=DEFAULT_TIMEOUT_MS)
    panel.cleanup()


def test_text_panel_load_fifo_retires_previous_worker(qtbot, tmp_path: Path) -> None:
    release_event = threading.Event()
    fifo = tmp_path / "pipe.txt"
    os.mkfifo(fifo)

    panel = TextPanel()
    qtbot.addWidget(panel)
    stalled = _StalledWorker(release_event, parent=panel)
    panel._active_worker = stalled  # type: ignore[assignment]
    stalled.start()

    try:
        panel.load(str(fifo))
        assert stalled.cancelled is True
        assert stalled.isInterruptionRequested() is True
        assert panel._active_worker is None
        assert panel._filepath == ""
    finally:
        release_event.set()
        stalled.wait(2000)
        qtbot.waitUntil(lambda: stalled not in _PENDING_DELETE_QTHREADS, timeout=DEFAULT_TIMEOUT_MS)
        panel.cleanup()


def test_file_loader_worker_run_rejects_fifo_with_error_signal(tmp_path: Path) -> None:
    fifo = tmp_path / "worker_pipe"
    os.mkfifo(fifo)

    errors: list[str] = []
    loaded: list[tuple[str, int, bool]] = []
    worker = FileLoaderWorker(str(fifo), offset=0, size=1024)
    worker.error.connect(errors.append)
    worker.chunk_loaded.connect(lambda c, n, e: loaded.append((c, n, e)))

    worker.run()

    assert loaded == []
    assert errors == [safe_tr("Skipped special file '%s': not a regular file", str(fifo))]


def test_file_loader_worker_run_cancelled_exits_early_and_toctou_fifo_does_not_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo = tmp_path / "toctou_pipe"
    os.mkfifo(fifo)

    # Cancelled upfront -> exits without touching filesystem or emitting signals
    cancelled_worker = FileLoaderWorker(str(fifo), offset=0, size=1024)
    cancelled_worker.cancel()
    cancelled_errors: list[str] = []
    cancelled_worker.error.connect(cancelled_errors.append)
    cancelled_worker.run()
    assert cancelled_errors == []

    # Simulate TOCTOU race: initial os.stat passes S_ISREG, then os.open hits FIFO with O_NONBLOCK
    monkeypatch.setattr(
        text_panel_mod,
        "_is_regular_file_stat",
        lambda _p: type("FakeSt", (), {"st_mode": 0o100644})(),
    )
    errors: list[str] = []
    loaded: list[tuple[str, int, bool]] = []
    race_worker = FileLoaderWorker(str(fifo), offset=0, size=1024)
    race_worker.error.connect(errors.append)
    race_worker.chunk_loaded.connect(lambda c, n, e: loaded.append((c, n, e)))

    race_worker.run()

    assert loaded == []
    assert errors == [safe_tr("Skipped special file '%s': not a regular file", str(fifo))]


def test_text_panel_cleanup_retires_stalled_worker_without_hanging(
    qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    release_event = threading.Event()
    retired_calls: list[tuple[object, int]] = []
    orig_retire = text_panel_mod.retire_cancelled_thread

    def _spy_retire(worker, wait_ms: int, *args, **kwargs):
        retired_calls.append((worker, wait_ms))
        return orig_retire(worker, wait_ms, *args, **kwargs)

    monkeypatch.setattr(text_panel_mod, "retire_cancelled_thread", _spy_retire)

    panel = TextPanel()
    qtbot.addWidget(panel)
    stalled = _StalledWorker(release_event, parent=panel)
    panel._active_worker = stalled  # type: ignore[assignment]
    stalled.chunk_loaded.connect(panel._on_initial_chunk_loaded)
    stalled.error.connect(panel._on_error)
    stalled.start()

    start_ts = time.monotonic()
    try:
        panel.cleanup()
        elapsed = time.monotonic() - start_ts

        assert elapsed < 1.0
        assert retired_calls == [(stalled, 200)]
        assert stalled.cancelled is True
        assert stalled.isInterruptionRequested() is True
        assert stalled.parent() is None
        assert panel._active_worker is None
    finally:
        release_event.set()
        stalled.wait(2000)
        qtbot.waitUntil(lambda: stalled not in _PENDING_DELETE_QTHREADS, timeout=DEFAULT_TIMEOUT_MS)
        assert panel.code_viewer.toPlainText() == ""


def test_text_panel_load_current_chunk_retires_stalled_worker_without_hanging(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    f = tmp_path / "next.txt"
    f.write_text("fresh content", encoding="utf-8")

    release_event = threading.Event()
    retired_calls: list[tuple[object, int]] = []
    orig_retire = text_panel_mod.retire_cancelled_thread

    def _spy_retire(worker, wait_ms: int, *args, **kwargs):
        retired_calls.append((worker, wait_ms))
        return orig_retire(worker, wait_ms, *args, **kwargs)

    monkeypatch.setattr(text_panel_mod, "retire_cancelled_thread", _spy_retire)

    panel = TextPanel()
    qtbot.addWidget(panel)
    stalled = _StalledWorker(release_event, parent=panel)
    panel._active_worker = stalled  # type: ignore[assignment]
    stalled.chunk_loaded.connect(panel._on_initial_chunk_loaded)
    stalled.error.connect(panel._on_error)
    stalled.start()

    panel._filepath = str(f)
    panel._file_size = f.stat().st_size

    start_ts = time.monotonic()
    try:
        panel._load_current_chunk()
        elapsed = time.monotonic() - start_ts

        assert elapsed < 1.0
        assert retired_calls == [(stalled, 200)]
        assert stalled.cancelled is True
        assert stalled.isInterruptionRequested() is True
        qtbot.waitUntil(lambda: "fresh content" in panel.code_viewer.toPlainText(), timeout=DEFAULT_TIMEOUT_MS)
    finally:
        release_event.set()
        stalled.wait(2000)
        qtbot.waitUntil(lambda: stalled not in _PENDING_DELETE_QTHREADS, timeout=DEFAULT_TIMEOUT_MS)
        panel.cleanup()


def test_text_panel_load_next_stream_chunk_retires_previous_worker(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    f = tmp_path / "stream.txt"
    f.write_text("chunk1\nchunk2\n", encoding="utf-8")

    retired_calls: list[tuple[object, int]] = []
    orig_retire = text_panel_mod.retire_cancelled_thread

    def _spy_retire(worker, wait_ms: int, *args, **kwargs):
        retired_calls.append((worker, wait_ms))
        return orig_retire(worker, wait_ms, *args, **kwargs)

    monkeypatch.setattr(text_panel_mod, "retire_cancelled_thread", _spy_retire)

    panel = TextPanel()
    qtbot.addWidget(panel)
    prev_worker = FileLoaderWorker(str(f), 0, 7, parent=panel)
    panel._active_worker = prev_worker
    panel._filepath = str(f)
    panel._file_size = f.stat().st_size
    panel._loaded_bytes = 7
    panel._stream_eof = False
    panel._is_streaming = False

    panel._load_next_stream_chunk()
    assert retired_calls == [(prev_worker, 200)]
    assert panel._active_worker is not None and panel._active_worker is not prev_worker
    qtbot.waitUntil(lambda: not panel._is_streaming, timeout=DEFAULT_TIMEOUT_MS)
    panel.cleanup()


def test_viewer_status_bar_show_and_clear_message(qtbot) -> None:
    bar = ViewerStatusBar()
    qtbot.addWidget(bar)
    bar.show()

    layout = bar.layout()
    assert layout is not None
    assert layout.indexOf(bar.sel_label) < layout.indexOf(bar.message_label) < layout.indexOf(bar.tail_label)
    assert bar.message_label.objectName() == "StatusMessageLabel"
    assert bar.message_label.isHidden()

    # Timed message shows and auto-clears
    bar.show_message("Searching deeper...", timeout_ms=80)
    assert bar.message_label.isVisible()
    assert bar.message_label.text() == "Searching deeper..."
    qtbot.waitUntil(lambda: bar.message_label.isHidden() and bar.message_label.text() == "", timeout=2000)

    # Persistent message (timeout_ms <= 0) stays until clear_message() or empty text
    bar.show_message("Sticky notice", timeout_ms=0)
    assert bar.message_label.isVisible()
    assert not bar._message_timer.isActive()
    qtbot.wait(120)
    assert bar.message_label.isVisible()
    assert bar.message_label.text() == "Sticky notice"

    bar.clear_message()
    assert bar.message_label.isHidden()
    assert bar.message_label.text() == ""

    # Empty string clears immediately
    bar.show_message("Temporary", timeout_ms=5000)
    assert bar.message_label.isVisible()
    bar.show_message("", timeout_ms=5000)
    assert bar.message_label.isHidden()
    assert not bar._message_timer.isActive()


def test_text_panel_perform_search_unmatched_partial_stream_shows_status_message(
    qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel._stream_eof = False
    panel._file_size = 10 * 1024 * 1024
    panel._loaded_bytes = 1024 * 1024
    panel.max_stream_limit = 50 * 1024 * 1024
    panel.code_viewer.setPlainText("hello world\n")

    stream_next_called = 0

    def _spy_next():
        nonlocal stream_next_called
        stream_next_called += 1

    monkeypatch.setattr(panel, "_load_next_stream_chunk", _spy_next)
    panel.search_bar.search_input.blockSignals(True)
    panel.search_bar.search_input.setText("nonexistent_needle")
    panel.search_bar.search_input.blockSignals(False)

    panel._perform_search()

    assert stream_next_called == 1
    assert panel.status_bar.message_label.isVisible()
    assert safe_tr("No match in loaded segment (%.1f/%.1f MB). Searching deeper...", 1.0, 10.0) == panel.status_bar.message_label.text()
    panel.cleanup()


def test_text_panel_stream_limit_shows_status_message_on_scroll_and_load_next(qtbot) -> None:
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel._filepath = "/tmp/dummy.txt"
    panel._stream_eof = False
    panel._is_streaming = False
    panel._loaded_bytes = panel.max_stream_limit

    expected_msg = tr("⚠️ Stream limit (50MB) reached. Use slider to navigate further.")

    panel._on_vertical_scroll(100)
    assert panel.status_bar.message_label.isVisible()
    assert panel.status_bar.message_label.text() == expected_msg

    panel.status_bar.clear_message()
    assert panel.status_bar.message_label.isHidden()

    panel._load_next_stream_chunk()
    assert panel.status_bar.message_label.isVisible()
    assert panel.status_bar.message_label.text() == expected_msg
    panel.cleanup()
