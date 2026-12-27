"""Direct tests for core.base_transfer_worker.BaseTransferWorker.

Covers progress reporting, pause/resume, cancellation, the conflict
prompt handshake and error propagation through ``finished``. Offscreen, no network.
"""
from __future__ import annotations

import threading
import time

from PySide6.QtCore import QMutexLocker

from atbcmder.core.base_transfer_worker import BaseTransferWorker


class _Worker(BaseTransferWorker):
    """Minimal subclass driving the base class the way real workers do."""

    def __init__(self, items: list[str], fail_on: str | None = None, conflict_on: str | None = None) -> None:
        super().__init__()
        self.items = items
        self.fail_on = fail_on
        self.conflict_on = conflict_on
        self.done: list[str] = []
        self.answers: list[str | None] = []
        self._bytes_total = 10 * len(items)
        self._files_total = len(items)

    def _wait_for_resolution(self, src: str, dst: str) -> str | None:
        with QMutexLocker(self._mutex):
            self._resolution = None
            self.conflict_detected.emit(src, dst)
            while self._resolution is None and not self._cancelled:
                self._wait_cond.wait(self._mutex, 50)
            return self._resolution

    def run(self) -> None:
        for item in self.items:
            self._check_paused()
            if self._cancelled:
                self.finished.emit(False, "Cancelled")
                return
            if item == self.conflict_on:
                answer = self._wait_for_resolution(item, item + ".dst")
                self.answers.append(answer)
                if answer in ("skip", "cancel"):
                    continue
            if item == self.fail_on:
                self._errors.append(f"Cannot copy '{item}': Input/output error")
                continue
            self.done.append(item)
            self._files_copied += 1
            self._bytes_copied += 10
            self._emit_detailed_progress(item)
        self.finished.emit(not self._errors, "\n".join(self._errors))


def _collect(worker: _Worker) -> list[tuple]:
    events: list[tuple] = []
    worker.progress_detailed.connect(lambda *a: events.append(a))
    return events


class TestProgress:
    def test_progress_reports_counts_and_totals(self) -> None:
        worker = _Worker(["a", "b"])
        events = _collect(worker)
        worker.run()

        assert [e[0] for e in events] == ["a", "b"]
        last = events[-1]
        assert last[1:5] == (20.0, 20.0, 2, 2)

    def test_speed_and_eta_are_zero_right_after_start(self) -> None:
        worker = _Worker(["a"])
        events = _collect(worker)
        worker._bytes_copied = 5
        worker._emit_detailed_progress("a")

        assert events[0][5] == 0.0 and events[0][6] == 0.0

    def test_speed_and_eta_from_elapsed_time(self) -> None:
        worker = _Worker(["a", "b"])
        events = _collect(worker)
        worker._start_time = time.time() - 2.0
        worker._bytes_copied = 10
        worker._emit_detailed_progress("a")

        speed, eta = events[0][5], events[0][6]
        assert 4.0 < speed <= 5.0  # 10 bytes over ~2 s
        assert 1.5 < eta < 2.5  # 10 bytes left at ~5 B/s

    def test_paused_time_is_excluded_from_speed(self) -> None:
        worker = _Worker(["a", "b"])
        events = _collect(worker)
        worker._start_time = time.time() - 4.0
        worker._total_paused_time = 2.0
        worker._bytes_copied = 10
        worker._emit_detailed_progress("a")

        assert 4.0 < events[0][5] <= 5.0

    def test_legacy_total_aliases_are_used_when_new_fields_are_unset(self) -> None:
        worker = _Worker([])
        events = _collect(worker)
        worker._bytes_total = 0
        worker._files_total = 0
        worker._total_bytes = 99
        worker._total_files = 7
        worker._emit_detailed_progress("x")

        assert events[0][2] == 99.0 and events[0][4] == 7

    def test_eta_never_negative_when_copied_exceeds_total(self) -> None:
        worker = _Worker(["a"])
        events = _collect(worker)
        worker._start_time = time.time() - 1.0
        worker._bytes_copied = 50  # source grew during the copy
        worker._emit_detailed_progress("a")

        assert events[0][6] == 0.0


class TestPauseResume:
    def test_pause_blocks_until_resume(self, qtbot) -> None:
        worker = _Worker(["a", "b"])
        worker.pause()
        assert worker.is_paused()
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
            time.sleep(0.2)
            assert worker.done == []  # still parked in _check_paused
            worker.resume()
        worker.wait()

        assert blocker.args == [True, ""]
        assert worker.done == ["a", "b"]
        assert not worker.is_paused()

    def test_paused_time_is_accumulated(self) -> None:
        worker = _Worker(["a"])
        worker.pause()
        threading.Timer(0.15, worker.resume).start()
        worker._check_paused()

        assert worker._total_paused_time >= 0.1


class TestCancellation:
    def test_cancel_wakes_a_paused_worker(self, qtbot) -> None:
        worker = _Worker(["a", "b"])
        worker.pause()
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
            time.sleep(0.1)
            worker.cancel()
        worker.wait()

        assert blocker.args == [False, "Cancelled"]
        assert worker.done == []

    def test_cancel_answers_a_pending_conflict_prompt(self, qtbot) -> None:
        worker = _Worker(["a", "b"], conflict_on="a")
        worker.conflict_detected.connect(lambda *_: worker.cancel())
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        worker.wait()

        assert worker.answers == ["cancel"]
        assert blocker.args == [False, "Cancelled"]
        assert worker.done == []

    def test_cancel_sets_resolution_before_exposing_cancelled_under_mutex(self) -> None:
        worker = _Worker(["a"])
        canceller = threading.Thread(target=worker.cancel)
        worker._mutex.lock()
        try:
            worker._resolution = None
            canceller.start()
            time.sleep(0.02)
            # cancel() must wait for _mutex so _cancelled is never visible while _resolution is None.
            assert worker._cancelled is False
            while worker._resolution is None and not worker._cancelled:
                worker._wait_cond.wait(worker._mutex, 500)
            assert worker._resolution == "cancel"
            assert worker._cancelled is True
        finally:
            worker._mutex.unlock()
        canceller.join(timeout=1.0)
        assert not canceller.is_alive()


class TestConflictPrompt:
    def test_resolution_reaches_the_waiting_worker(self, qtbot) -> None:
        worker = _Worker(["a", "b"], conflict_on="a")
        prompts: list[tuple[str, str]] = []

        def on_conflict(src: str, dst: str) -> None:
            prompts.append((src, dst))
            worker.wake_for_conflict("skip")

        worker.conflict_detected.connect(on_conflict)
        with qtbot.waitSignal(worker.finished, timeout=5000):
            worker.start()
        worker.wait()

        assert prompts == [("a", "a.dst")]
        assert worker.answers == ["skip"]
        assert worker.done == ["b"]

    def test_overwrite_answer_continues_with_the_item(self, qtbot) -> None:
        worker = _Worker(["a"], conflict_on="a")
        worker.conflict_detected.connect(lambda *_: worker.wake_for_conflict("overwrite"))
        with qtbot.waitSignal(worker.finished, timeout=5000) as blocker:
            worker.start()
        worker.wait()

        assert blocker.args == [True, ""]
        assert worker.done == ["a"]


class TestErrorPropagation:
    def test_item_errors_fail_the_operation_with_messages(self) -> None:
        worker = _Worker(["a", "bad", "c"], fail_on="bad")
        results: list[tuple[bool, str]] = []
        worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
        worker.run()

        assert results == [(False, "Cannot copy 'bad': Input/output error")]
        assert worker.done == ["a", "c"]
