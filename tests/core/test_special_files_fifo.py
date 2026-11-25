"""Regression tests for #200: wipe/copy/move must never block on FIFOs.

Each operation runs in a daemon thread with a timeout, so a regression shows up
as a failed assertion instead of a hung test session.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable

import pytest

from atbcmder.core.copy_options import CopyOptions
from atbcmder.core.file_ops import CopyMoveWorker, wipe_path
from atbcmder.worker.io_engine import ProcessIOEngine

pytestmark = pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="requires os.mkfifo")

TIMEOUT = 5.0


def _run_bounded(fn: Callable[[], object]) -> object:
    result: list[object] = []
    errors: list[BaseException] = []

    def target() -> None:
        try:
            result.append(fn())
        except BaseException as exc:  # noqa: BLE001 - re-raised below
            errors.append(exc)

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(TIMEOUT)
    if t.is_alive():
        # Unblock the stuck open() so the daemon thread can finish.
        for fifo in _FIFOS:
            try:
                fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
                os.close(fd)
            except OSError:
                pass
        pytest.fail("operation blocked on a FIFO")
    if errors:
        raise errors[0]
    return result[0] if result else None


_FIFOS: list[str] = []


def _cross_device(_a: str, _b: str) -> None:
    raise OSError(18, "cross-device")


def _tree_with_fifo(root: Path) -> Path:
    src = root / "src"
    (src / "sub").mkdir(parents=True)
    (src / "a.txt").write_text("hello")
    (src / "sub" / "b.txt").write_text("world")
    fifo = src / "sub" / "pipe"
    os.mkfifo(fifo)
    _FIFOS.append(str(fifo))
    return src


class TestWipe:
    def test_wipe_tree_with_fifo_finishes_and_removes_everything(self, tmp_path):
        src = _tree_with_fifo(tmp_path)
        _run_bounded(lambda: wipe_path(str(src), passes=1))
        assert not src.exists()

    def test_wipe_single_fifo_is_unlinked(self, tmp_path):
        fifo = tmp_path / "pipe"
        os.mkfifo(fifo)
        _FIFOS.append(str(fifo))
        _run_bounded(lambda: wipe_path(str(fifo), passes=1))
        assert not os.path.lexists(fifo)

    def test_wipe_cancel_still_works(self, tmp_path):
        src = _tree_with_fifo(tmp_path)
        with pytest.raises(InterruptedError):
            _run_bounded(lambda: wipe_path(str(src), passes=1, cancelled=lambda: True))


class TestCopyMoveWorker:
    @pytest.mark.parametrize("move", [False, True])
    def test_tree_with_fifo_skips_special_file_and_reports_error(self, tmp_path, monkeypatch, move):
        src = _tree_with_fifo(tmp_path)
        dest = tmp_path / "dest"
        dest.mkdir()
        worker = CopyMoveWorker([str(src)], str(dest), move=move, options=CopyOptions())
        if move:
            # Force the chunked path, as on a cross-device move.
            monkeypatch.setattr("atbcmder.core.file_ops.os.rename", _cross_device)
        _run_bounded(worker.run)
        assert (dest / "src" / "a.txt").read_text() == "hello"
        assert (dest / "src" / "sub" / "b.txt").read_text() == "world"
        assert not os.path.lexists(dest / "src" / "sub" / "pipe")
        assert any("pipe" in e for e in worker._errors)
        if move:
            # The skipped FIFO is left in place in the source.
            assert os.path.lexists(src / "sub" / "pipe")

    def test_cancel_before_fifo_stops(self, tmp_path):
        src = _tree_with_fifo(tmp_path)
        dest = tmp_path / "dest"
        dest.mkdir()
        worker = CopyMoveWorker([str(src)], str(dest), options=CopyOptions())
        worker.cancel()
        _run_bounded(worker.run)
        assert not os.path.lexists(dest / "src" / "sub" / "pipe")


class TestProcessIOEngine:
    @pytest.mark.parametrize("move", [False, True])
    def test_tree_with_fifo_skips_and_records_error(self, tmp_path, monkeypatch, move):
        src = _tree_with_fifo(tmp_path)
        dest = tmp_path / "dest" / "src"
        engine = ProcessIOEngine()
        if move:
            monkeypatch.setattr("atbcmder.worker.io_engine.os.rename", _cross_device)
        ok, msg = _run_bounded(lambda: engine.copy_path(str(src), str(dest), CopyOptions(), is_move=move))
        assert ok
        assert msg != "Success"
        assert (dest / "a.txt").read_text() == "hello"
        assert (dest / "sub" / "b.txt").read_text() == "world"
        assert not os.path.lexists(dest / "sub" / "pipe")
        assert any("pipe" in e for e in engine.errors)
        if move:
            assert os.path.lexists(src / "sub" / "pipe")

    def test_single_fifo_copy_file(self, tmp_path):
        fifo = tmp_path / "pipe"
        os.mkfifo(fifo)
        _FIFOS.append(str(fifo))
        engine = ProcessIOEngine()
        ok, msg = _run_bounded(lambda: engine.copy_path(str(fifo), str(tmp_path / "out"), CopyOptions()))
        assert ok and msg != "Success"
        assert not os.path.lexists(tmp_path / "out")
        assert engine.errors
