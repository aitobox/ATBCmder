"""Regression and safety tests for P0-07 (QuickView FIFO freeze) and P0-08 (SplitWorker streaming/cancel/overwrite)."""
from __future__ import annotations

import builtins
import hashlib
import os
import stat
import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QMessageBox

import atbcmder.ui.quick_view_panel as qv_mod
import atbcmder.ui.split_link_dlg as sl_mod
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.ui.quick_view_panel import (
    HashWorker,
    QuickViewContainer,
    QuickViewPropertiesWidget,
)
from atbcmder.ui.split_link_dlg import (
    _IO_BLOCK_SIZE,
    SplitLinkDialog,
    SplitWorker,
)


# ---------------------------------------------------------------------------
# P0-07: QuickViewContainer / QuickViewPropertiesWidget / HashWorker
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "filename",
    ["pipe_no_ext", "pipe_text.txt", "pipe_img.png", "pipe_doc.csv"],
)
def test_quick_view_container_skips_fifo_and_never_opens(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str
) -> None:
    fifo = tmp_path / filename
    os.mkfifo(fifo)

    opened_paths: list[str] = []
    list_dirs: list[str] = []
    real_open = builtins.open
    real_listdir = os.listdir

    def _spy_open(file, *args, **kwargs):
        if str(file) == str(fifo):
            opened_paths.append(str(file))
            raise AssertionError(f"Must not open FIFO: {file}")
        return real_open(file, *args, **kwargs)

    def _spy_listdir(path="."):
        if str(path) == str(fifo):
            list_dirs.append(str(path))
            raise AssertionError(f"Must not listdir FIFO: {path}")
        return real_listdir(path)

    monkeypatch.setattr(builtins, "open", _spy_open)
    monkeypatch.setattr(os, "listdir", _spy_listdir)

    qv = QuickViewContainer()
    qtbot.addWidget(qv)
    try:
        qv.load_file(str(fifo))
        assert qv.stack.currentWidget() is qv.properties_widget
        assert qv.properties_widget.lbl_md5_title.text() == tr("MD5:")
        assert qv.properties_widget.lbl_md5_val.text() == tr("N/A")
        assert qv.properties_widget.lbl_sha256_title.text() == tr("SHA256:")
        assert qv.properties_widget.lbl_sha256_val.text() == tr("N/A")
        assert opened_paths == []
        assert list_dirs == []
    finally:
        qv.cleanup()


def test_quick_view_container_skips_symlink_to_fifo_and_broken_symlink(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo = tmp_path / "real_pipe"
    os.mkfifo(fifo)
    fifo_link = tmp_path / "link_to_pipe.txt"
    fifo_link.symlink_to(fifo)

    broken_link = tmp_path / "broken_link.txt"
    broken_link.symlink_to(tmp_path / "does_not_exist.txt")

    opened_targets: list[str] = []
    real_open = builtins.open

    def _spy_open(file, *args, **kwargs):
        if str(file) in (str(fifo), str(fifo_link), str(broken_link)):
            opened_targets.append(str(file))
            raise AssertionError(f"Must not open special/broken path: {file}")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _spy_open)

    qv = QuickViewContainer()
    qtbot.addWidget(qv)
    try:
        # Start on a directory so labels switch to "Contents:" / "" first.
        subdir = tmp_path / "subdir"
        subdir.mkdir()
        (subdir / "a.txt").write_text("hi", encoding="utf-8")
        qv.load_file(str(subdir))
        assert qv.properties_widget.lbl_md5_title.text() == tr("Contents:")

        # Now load symlink-to-FIFO: must fall back and restore MD5/SHA256 labels.
        qv.load_file(str(fifo_link))
        assert qv.stack.currentWidget() is qv.properties_widget
        assert qv.properties_widget.lbl_md5_title.text() == tr("MD5:")
        assert qv.properties_widget.lbl_md5_val.text() == tr("N/A")
        assert qv.properties_widget.lbl_sha256_title.text() == tr("SHA256:")
        assert qv.properties_widget.lbl_sha256_val.text() == tr("N/A")

        # Now load broken symlink: must fall back cleanly without opening or listdir.
        qv.load_file(str(broken_link))
        assert qv.stack.currentWidget() is qv.properties_widget
        assert qv.properties_widget.lbl_md5_title.text() == tr("MD5:")
        assert qv.properties_widget.lbl_md5_val.text() == tr("N/A")
        assert qv.properties_widget.lbl_sha256_title.text() == tr("SHA256:")
        assert qv.properties_widget.lbl_sha256_val.text() == tr("N/A")
        assert opened_targets == []
    finally:
        qv.cleanup()


def test_quick_view_create_viewer_panel_defensively_rejects_fifo(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo_no_ext = tmp_path / "raw_pipe"
    fifo_txt = tmp_path / "text_pipe.txt"
    os.mkfifo(fifo_no_ext)
    os.mkfifo(fifo_txt)

    opened: list[str] = []
    real_open = builtins.open

    def _spy_open(file, *args, **kwargs):
        if str(file) in (str(fifo_no_ext), str(fifo_txt)):
            opened.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _spy_open)

    qv = QuickViewContainer()
    qtbot.addWidget(qv)
    try:
        assert qv._create_viewer_panel("", str(fifo_no_ext)) is None
        assert qv._create_viewer_panel(".txt", str(fifo_txt)) is None
        assert opened == []
    finally:
        qv.cleanup()


def test_hash_worker_rejects_fifo_and_hashes_regular_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo = tmp_path / "hash_pipe"
    os.mkfifo(fifo)

    opened_fifo = False
    real_open = builtins.open

    def _spy_open(file, *args, **kwargs):
        nonlocal opened_fifo
        if str(file) == str(fifo):
            opened_fifo = True
            raise AssertionError("HashWorker must not open FIFO")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _spy_open)

    fifo_results: list[tuple[str, str]] = []
    w_fifo = HashWorker(str(fifo))
    w_fifo.finished_hash.connect(lambda m, s: fifo_results.append((m, s)))
    w_fifo.run()
    assert not opened_fifo
    assert fifo_results == [("N/A", "N/A")]

    reg = tmp_path / "regular.bin"
    payload = b"hello quick view hash"
    reg.write_bytes(payload)
    reg_results: list[tuple[str, str]] = []
    w_reg = HashWorker(str(reg))
    w_reg.finished_hash.connect(lambda m, s: reg_results.append((m, s)))
    w_reg.run()
    assert reg_results == [
        (hashlib.md5(payload).hexdigest(), hashlib.sha256(payload).hexdigest())
    ]


def test_quick_view_properties_cleanup_retires_thread_without_terminate(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    widget = QuickViewPropertiesWidget()
    qtbot.addWidget(widget)

    terminate_called = False

    def _forbid_terminate(self):
        nonlocal terminate_called
        terminate_called = True
        raise AssertionError("QThread.terminate() must never be called")

    monkeypatch.setattr(QThread, "terminate", _forbid_terminate)

    retired_calls: list[tuple[object, int]] = []
    real_retire = qv_mod.retire_cancelled_thread

    def _spy_retire(thread, wait_ms, on_finished=None):
        retired_calls.append((thread, wait_ms))
        return real_retire(thread, wait_ms, on_finished)

    monkeypatch.setattr(qv_mod, "retire_cancelled_thread", _spy_retire)

    gate = threading.Event()

    class _SlowHashThread(QThread):
        finished_hash = Signal(str, str)

        def __init__(self) -> None:
            super().__init__()
            self.cancelled = False

        def cancel(self) -> None:
            self.cancelled = True
            self.requestInterruption()

        def run(self) -> None:
            gate.wait(2.0)

    worker = _SlowHashThread()
    worker.start()
    widget._hash_worker = worker  # type: ignore[assignment]

    try:
        widget.cleanup()
        assert not terminate_called
        assert widget._hash_worker is None
        assert worker.cancelled is True
        assert retired_calls == [(worker, 300)]
    finally:
        gate.set()
        worker.wait(2000)
        qtbot.waitUntil(lambda: not worker.isRunning(), timeout=2000)


# ---------------------------------------------------------------------------
# P0-08: SplitWorker & SplitLinkDialog
# ---------------------------------------------------------------------------


def test_split_worker_streams_bounded_buffers_and_recombines_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _IO_BLOCK_SIZE <= 65_536

    # 300,000 bytes split at 262,144 -> 2 parts (262,144 + 37,856), multiple reads <= 64 KiB
    payload = bytes((i * 31) % 251 for i in range(300_000))
    src = tmp_path / "large.bin"
    src.write_bytes(payload)
    dest = tmp_path / "nested" / "parts"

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

        def __exit__(self, *args):
            return self._f.__exit__(*args)

    def _spy_open(file, mode="r", *args, **kwargs):
        fh = real_open(file, mode, *args, **kwargs)
        if str(file) == str(src) and "r" in mode:
            return _SpyReader(fh)
        return fh

    monkeypatch.setattr(builtins, "open", _spy_open)

    # Ensure SplitWorker does not mutate global umask.
    monkeypatch.setattr(
        os,
        "umask",
        lambda *_a: (_ for _ in ()).throw(AssertionError("Must not mutate os.umask")),
    )

    progress_values: list[int] = []
    results: list[tuple[bool, str]] = []
    worker = SplitWorker(str(src), str(dest), chunk_size=262_144)
    worker.progress.connect(progress_values.append)
    worker.finished_split.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert results == [(True, safe_tr("Successfully split into %d parts.", 2))]
    assert read_sizes and max(read_sizes) <= 65_536
    assert progress_values == sorted(progress_values)
    assert progress_values[-1] == 100

    p1 = dest / "large.bin.001"
    p2 = dest / "large.bin.002"
    assert p1.exists() and p2.exists()
    assert p1.stat().st_size == 262_144
    assert p2.stat().st_size == 300_000 - 262_144
    assert p1.read_bytes() + p2.read_bytes() == payload
    assert stat.S_IMODE(p1.stat().st_mode) == 0o644
    assert not [n for n in os.listdir(dest) if n.startswith(".atb_split_")]


def test_split_worker_preserves_existing_mode_on_overwrite(tmp_path: Path) -> None:
    src = tmp_path / "data.bin"
    src.write_bytes(b"X" * 1024)
    dest = tmp_path / "out"
    dest.mkdir()
    existing_part = dest / "data.bin.001"
    existing_part.write_bytes(b"old")
    os.chmod(existing_part, 0o640)

    results: list[tuple[bool, str]] = []
    worker = SplitWorker(str(src), str(dest), chunk_size=1024)
    worker.finished_split.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert results == [(True, safe_tr("Successfully split into %d parts.", 1))]
    assert existing_part.read_bytes() == b"X" * 1024
    assert stat.S_IMODE(existing_part.stat().st_mode) == 0o640


def test_split_worker_rejects_fifo_and_directory_and_invalid_chunk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fifo = tmp_path / "input_pipe"
    os.mkfifo(fifo)
    subdir = tmp_path / "adir"
    subdir.mkdir()
    dest = tmp_path / "out"

    real_open = builtins.open

    def _forbid_fifo_open(file, *args, **kwargs):
        if str(file) == str(fifo):
            raise AssertionError("SplitWorker must not open FIFO")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _forbid_fifo_open)

    for special in (fifo, subdir):
        results: list[tuple[bool, str]] = []
        w = SplitWorker(str(special), str(dest), chunk_size=1024)
        w.finished_split.connect(
            lambda ok, msg, out=results: out.append((ok, msg))
        )
        w.run()
        assert results == [
            (False, safe_tr("Skipped special file '%s': not a regular file", str(special)))
        ]

    reg = tmp_path / "ok.bin"
    reg.write_bytes(b"abc")
    bad_chunk_results: list[tuple[bool, str]] = []
    w_bad = SplitWorker(str(reg), str(dest), chunk_size=0)
    w_bad.finished_split.connect(lambda ok, msg: bad_chunk_results.append((ok, msg)))
    w_bad.run()
    assert len(bad_chunk_results) == 1 and bad_chunk_results[0][0] is False


def test_split_worker_cancel_mid_part_cleans_temp_and_created_parts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 3 blocks per part, 2 parts total (393,216 bytes, chunk_size=196,608)
    src = tmp_path / "cancel.bin"
    src.write_bytes(b"Z" * (65_536 * 6))
    dest = tmp_path / "out"
    dest.mkdir()

    # Cancel during Part 2 (after Part 1 was finalized and Part 2 temp file is open)
    real_open = builtins.open
    read_count = 0

    class _CancelOnFourthRead:
        def __init__(self, f, worker: SplitWorker) -> None:
            self._f = f
            self._worker = worker

        def read(self, n: int = -1) -> bytes:
            nonlocal read_count
            read_count += 1
            if read_count == 4:
                self._worker.cancel()
            return self._f.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self._f.__exit__(*args)

    results: list[tuple[bool, str]] = []
    worker = SplitWorker(str(src), str(dest), chunk_size=65_536 * 3)
    worker.finished_split.connect(lambda ok, msg: results.append((ok, msg)))

    def _spy_open(file, mode="r", *args, **kwargs):
        fh = real_open(file, mode, *args, **kwargs)
        if str(file) == str(src) and "r" in mode:
            return _CancelOnFourthRead(fh, worker)
        return fh

    monkeypatch.setattr(builtins, "open", _spy_open)
    worker.run()

    assert results == [(False, tr("Cancelled."))]
    assert os.listdir(dest) == []


def test_split_worker_cancel_on_first_part_final_block_cleans_temp(
    tmp_path: Path,
) -> None:
    src = tmp_path / "one_part.bin"
    src.write_bytes(b"Q" * 65_536)
    dest = tmp_path / "out"
    dest.mkdir()

    results: list[tuple[bool, str]] = []
    worker = SplitWorker(str(src), str(dest), chunk_size=65_536)
    worker.progress.connect(lambda _pct: worker.cancel())
    worker.finished_split.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert results == [(False, tr("Cancelled."))]
    assert os.listdir(dest) == []


def test_split_worker_zero_byte_file(tmp_path: Path) -> None:
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    dest = tmp_path / "out"

    progress_values: list[int] = []
    results: list[tuple[bool, str]] = []
    worker = SplitWorker(str(empty), str(dest), chunk_size=1024)
    worker.progress.connect(progress_values.append)
    worker.finished_split.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert progress_values == [100]
    assert results == [(True, safe_tr("Successfully split into %d parts.", 0))]
    assert dest.is_dir()
    assert os.listdir(dest) == []


def test_split_link_dialog_prompts_overwrite_in_split_mode(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "movie.bin"
    src.write_bytes(b"M" * 4096)
    dest = tmp_path / "parts"
    dest.mkdir()
    part1 = dest / "movie.bin.001"
    part1.write_bytes(b"EXISTING")

    dlg = SplitLinkDialog(str(src))
    qtbot.addWidget(dlg)
    dlg.output_input.setText(str(dest))
    dlg.radio_split.setChecked(True)

    prompts: list[tuple[str, str]] = []

    def _decline(_parent, title, text, *_args, **_kwargs):
        prompts.append((title, text))
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", _decline)

    started_workers: list[object] = []

    class _FakeSplitWorker:
        def __init__(self, *args, **kwargs) -> None:
            started_workers.append(args)
            self.progress = MagicMock()
            self.finished_split = MagicMock()

        def start(self) -> None:
            pass

    monkeypatch.setattr(sl_mod, "SplitWorker", _FakeSplitWorker)

    dlg._on_start()
    assert prompts == [
        (tr("Overwrite File"), safe_tr("'%s' already exists. Overwrite it?", str(part1)))
    ]
    assert started_workers == []
    assert dlg.start_btn.isEnabled() is True
    assert dlg.stop_btn.isEnabled() is False
    assert dlg.progress_bar.isVisible() is False

    # Accepting the prompt proceeds to create and start SplitWorker.
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_a, **_kw: QMessageBox.StandardButton.Yes,
    )
    dlg._on_start()
    assert len(started_workers) == 1
    dlg.split_worker = None
    dlg.close()


def test_split_link_dialog_stop_and_close_use_retire_cancelled_thread(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "dummy.bin"
    src.write_bytes(b"abc")

    dlg = SplitLinkDialog(str(src))
    qtbot.addWidget(dlg)

    retire_calls: list[tuple[object, int, object]] = []
    real_retire = sl_mod.retire_cancelled_thread

    def _spy_retire(thread, wait_ms, on_finished=None):
        retire_calls.append((thread, wait_ms, on_finished))
        return real_retire(thread, wait_ms, on_finished)

    monkeypatch.setattr(sl_mod, "retire_cancelled_thread", _spy_retire)

    gate1 = threading.Event()
    gate2 = threading.Event()

    class _SlowWorker(QThread):
        def __init__(self, gate: threading.Event) -> None:
            super().__init__()
            self._gate = gate
            self.cancelled = False

        def cancel(self) -> None:
            self.cancelled = True
            self.requestInterruption()

        def run(self) -> None:
            self._gate.wait(2.0)

    w1 = _SlowWorker(gate1)
    w1.start()
    dlg.split_worker = w1  # type: ignore[assignment]

    try:
        # Stop completes cleanly after releasing gate1, invoking retire_cancelled_thread(w1, 1000, ...)
        gate1.set()
        dlg._on_stop()
        assert w1.cancelled is True
        assert dlg.split_worker is None
        assert len(retire_calls) == 1
        assert retire_calls[0][0] is w1
        assert retire_calls[0][1] == 1000
        assert retire_calls[0][2] == dlg._on_stopped_worker_finished

        w2 = _SlowWorker(gate2)
        w2.start()
        dlg.combine_worker = w2  # type: ignore[assignment]
        gate2.set()
        dlg.close()
        assert w2.cancelled is True
        assert dlg.combine_worker is None
        assert len(retire_calls) == 2
        assert retire_calls[1][0] is w2
        assert retire_calls[1][1] == 1000
    finally:
        gate1.set()
        gate2.set()
        w1.wait(2000)
        w2.wait(2000)


def test_split_worker_exception_mid_split_cleans_up_parts_and_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "fail.bin"
    src.write_bytes(b"F" * 2048)
    dest = tmp_path / "out"
    dest.mkdir()

    real_replace = os.replace
    replace_calls = 0

    def _fail_second_replace(src_p, dst_p):
        nonlocal replace_calls
        replace_calls += 1
        if replace_calls == 2:
            raise OSError("Simulated disk full on part 2")
        return real_replace(src_p, dst_p)

    monkeypatch.setattr(os, "replace", _fail_second_replace)

    results: list[tuple[bool, str]] = []
    worker = SplitWorker(str(src), str(dest), chunk_size=1024)
    worker.finished_split.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert len(results) == 1
    assert results[0][0] is False
    assert "Simulated disk full" in results[0][1]
    assert os.listdir(dest) == []


def test_split_link_dialog_overwrite_ignores_out_of_range_and_malformed_parts(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "clip.bin"
    src.write_bytes(b"C" * 1024)
    dest = tmp_path / "parts"
    dest.mkdir()

    # expected_parts = 1 for chunk_size >= 1024, so .002 / .099 / .0001 must NOT trigger overwrite prompt.
    (dest / "clip.bin.002").write_bytes(b"out of range")
    (dest / "clip.bin.099").write_bytes(b"out of range")
    (dest / "clip.bin.0001").write_bytes(b"wrong width")

    assert SplitLinkDialog._find_existing_split_part(str(src), str(dest), 1024) is None

    # Now create .001 -> must find .001 (lowest matching part).
    (dest / "clip.bin.001").write_bytes(b"exists")
    assert SplitLinkDialog._find_existing_split_part(str(src), str(dest), 1024) == str(
        dest / "clip.bin.001"
    )

    dlg = SplitLinkDialog(str(src))
    qtbot.addWidget(dlg)
    dlg.output_input.setText(str(dest))
    dlg.radio_split.setChecked(True)
    # Remove .001 again: _on_start should not prompt when only .002/.099/.0001 exist.
    (dest / "clip.bin.001").unlink()

    prompts: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda _p, title, *_a, **_kw: prompts.append(title) or QMessageBox.StandardButton.No,
    )

    class _FakeWorker:
        def __init__(self, *args, **kwargs) -> None:
            self.progress = MagicMock()
            self.finished_split = MagicMock()

        def start(self) -> None:
            pass

    monkeypatch.setattr(sl_mod, "SplitWorker", _FakeWorker)
    dlg._on_start()
    assert prompts == []
    dlg.split_worker = None
    dlg.close()


def test_split_link_dialog_keeps_start_disabled_while_worker_still_stopping(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "slow.bin"
    src.write_bytes(b"abc")

    dlg = SplitLinkDialog(str(src))
    qtbot.addWidget(dlg)

    class _StubbornWorker:
        def __init__(self) -> None:
            self.cancelled = False
            self.running = True

        def isRunning(self) -> bool:
            return self.running

        def cancel(self) -> None:
            self.cancelled = True

    w = _StubbornWorker()
    dlg.split_worker = w  # type: ignore[assignment]
    monkeypatch.setattr(sl_mod, "retire_cancelled_thread", lambda *_a, **_kw: True)

    dlg._on_stop()
    assert w.cancelled is True
    assert dlg.start_btn.isEnabled() is False
    assert dlg.status_label.text() == tr("Stopping...")

    # Once the worker finishes, _on_stopped_worker_finished re-enables Start.
    w.running = False
    dlg._on_stopped_worker_finished()
    assert dlg.start_btn.isEnabled() is True
    assert dlg.status_label.text() == tr("Operation stopped by user.")
    dlg.close()
