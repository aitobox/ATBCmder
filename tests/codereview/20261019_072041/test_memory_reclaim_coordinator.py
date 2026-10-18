"""Reclamation is batched, interaction-aware and safe to retire with Qt."""
from __future__ import annotations

import gc
import importlib
import importlib.util
import weakref
from dataclasses import asdict
from collections.abc import Iterator
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QTimer, Qt
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit
from pytestqt.qtbot import QtBot

from atbcmder.platform.macos_memory import MemoryCompactionReport


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def report(*, collected: int = 1, freed: int | None = 0) -> MemoryCompactionReport:
    return MemoryCompactionReport(collected, 1.0, freed is not None, freed, 2.0)


@pytest.fixture
def module() -> Any:
    assert importlib.util.find_spec("atbcmder.core.memory_reclaim") is not None
    return importlib.import_module("atbcmder.core.memory_reclaim")


@pytest.fixture
def rig(qapp: QApplication, module: Any) -> Iterator[tuple[Any, Clock, list[float], list[int]]]:
    clock = Clock()
    executions: list[float] = []
    samples: list[int] = []

    def collect() -> MemoryCompactionReport:
        executions.append(clock.now)
        return report()

    def sample() -> int:
        samples.append(1)
        return 123456

    controller = module.MemoryReclaimCoordinator(
        qapp, clock=clock, collector=collect, sampler=sample,
    )
    yield controller, clock, executions, samples
    controller.stop()
    controller.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_hundred_requests_form_one_batch_after_idle(rig: Any, module: Any) -> None:
    controller, clock, executions, samples = rig
    for _ in range(100):
        controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 0.5
    controller._check_pending()
    assert not executions and not samples
    clock.now = 2.0
    controller._check_pending()
    assert executions == [2.0]
    assert samples == [1, 1]
    assert controller.pending_count == 0
    record = controller.history[-1]
    assert record.request_count == 100
    assert record.reasons == (module.ReclaimReason.VIEWER_CLOSED,)
    assert record.rss_before == record.rss_after == 123456


def test_maintenance_without_requests_does_not_collect_or_sample(rig: Any) -> None:
    controller, clock, executions, samples = rig
    for now in (60.0, 120.0, 60000.0):
        clock.now = now
        controller._maintenance_timer.timeout.emit()
    assert not executions and not samples and not controller.history


def test_continuous_requests_do_not_postpone_oldest_batch(rig: Any, module: Any) -> None:
    controller, clock, executions, _ = rig
    clock.now = 10.0
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    for _ in range(100):
        clock.now += 0.004
        controller.request_reclaim(module.ReclaimReason.EDITOR_CLOSED)
    clock.now = 10.499
    controller._check_pending()
    assert not executions
    clock.now = 10.5
    controller._check_pending()
    assert executions == [10.5]
    assert controller.history[-1].request_count == 101
    assert set(controller.history[-1].reasons) == set(module.ReclaimReason)


def test_close_batches_respect_thirty_second_cooldown(rig: Any, module: Any) -> None:
    controller, clock, executions, _ = rig
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 2.0
    controller._check_pending()
    controller.request_reclaim(module.ReclaimReason.EDITOR_CLOSED)
    clock.now = 31.999
    controller._check_pending()
    assert executions == [2.0]
    clock.now = 32.0
    controller._check_pending()
    assert executions == [2.0, 32.0]


def test_new_request_during_collection_is_kept_without_reentry(rig: Any, module: Any) -> None:
    controller, clock, executions, _ = rig

    def collect() -> MemoryCompactionReport:
        executions.append(clock.now)
        if len(executions) == 1:
            controller.request_reclaim(module.ReclaimReason.EDITOR_CLOSED)
            controller._check_pending()
        return report()

    controller._collector = collect
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 2.0
    controller._check_pending()
    assert executions == [2.0]
    assert controller.pending_count == 1
    assert controller.history[-1].reasons == (module.ReclaimReason.VIEWER_CLOSED,)
    clock.now = 32.0
    controller._check_pending()
    assert executions == [2.0, 32.0]
    assert controller.history[-1].reasons == (module.ReclaimReason.EDITOR_CLOSED,)


@pytest.mark.parametrize("failure", [False, True])
def test_ineffective_or_failed_collection_backs_off_and_can_recover(
    rig: Any, module: Any, failure: bool,
) -> None:
    controller, clock, executions, _ = rig

    def collect() -> MemoryCompactionReport:
        executions.append(clock.now)
        if failure:
            raise RuntimeError("synthetic collector failure")
        return report(collected=0, freed=0)

    controller._collector = collect
    for now, interval in [(2.0, 60), (62.0, 120), (182.0, 240), (422.0, 300), (722.0, 300)]:
        clock.now = now
        controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
        clock.now += 0.5
        controller._check_pending()
        next_at = clock.now + interval
        controller.request_reclaim(module.ReclaimReason.EDITOR_CLOSED)
        clock.now = next_at - 0.001
        before = len(executions)
        controller._check_pending()
        assert len(executions) == before
    assert len(executions) == 5
    assert controller.history[-1].status == ("failed" if failure else "no_effect")
    controller._collector = lambda: executions.append(clock.now) or report()
    clock.now = 1023.0
    controller._check_pending()
    assert len(executions) == 6
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 1053.0
    controller._check_pending()
    assert len(executions) == 7


def test_sampler_failure_is_unavailable_and_does_not_block_reclamation(
    rig: Any, module: Any,
) -> None:
    controller, clock, executions, _ = rig

    def fail() -> int:
        raise OSError("unavailable RSS")

    controller._sampler = fail
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 2.0
    controller._check_pending()
    assert executions == [2.0]
    assert controller.history[-1].rss_before is None
    assert controller.history[-1].rss_after is None
    assert controller.history[-1].report.gc_collected == 1


def test_gc_start_during_sampling_defers_and_merges_claimed_hints(
    rig: Any, module: Any,
) -> None:
    controller, clock, executions, _ = rig
    first = True

    def sample() -> int:
        nonlocal first
        if first:
            first = False
            # Simulate the observer flag changing while the OS sampler yields.
            # The separate real-GC test covers delivery of the observer itself.
            controller._gc_active[0] = True
            controller.request_reclaim(module.ReclaimReason.EDITOR_CLOSED)
        return 123456

    controller._sampler = sample
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 10.0
    controller._check_pending()
    assert not executions and not controller.history
    assert controller.pending_count == 2
    controller._gc_active[0] = False
    clock.now = 11.0
    controller._check_pending()
    assert executions == [11.0]
    assert controller.history[-1].request_count == 2
    assert set(controller.history[-1].reasons) == set(module.ReclaimReason)


def test_nested_suspension_resumes_pending_work_after_exception(rig: Any, module: Any) -> None:
    controller, clock, executions, _ = rig
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 10.0
    with controller.suspend():
        with pytest.raises(ValueError), controller.suspend():
            controller._timer.timeout.emit()
            raise ValueError("synthetic close failure")
        controller._maintenance_timer.timeout.emit()
        assert not executions and controller.pending_count == 1
    assert not executions  # Resuming must schedule, not collect inline.
    controller._check_pending()
    assert executions == [10.0]


def test_input_delays_reclamation_without_consuming_the_event(
    rig: Any, module: Any, qtbot: QtBot,
) -> None:
    controller, clock, executions, _ = rig
    widget = QLineEdit()
    qtbot.addWidget(widget)
    widget.show()
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 1.75
    qtbot.keyClick(widget, Qt.Key.Key_A)
    assert widget.text() == "a"
    clock.now = 3.749
    controller._check_pending()
    assert not executions
    clock.now = 3.75
    controller._check_pending()
    assert executions == [3.75]


def test_modal_confirmation_delays_reclamation(rig: Any, module: Any, qtbot: QtBot) -> None:
    controller, clock, executions, _ = rig
    modal = QDialog()
    qtbot.addWidget(modal)
    modal.setModal(True)
    modal.show()
    assert QApplication.activeModalWidget() is modal
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 10.0
    controller._check_pending()
    assert not executions
    modal.close()
    controller._check_pending()
    assert executions == [10.0]


def test_mouse_drag_delays_reclamation(
    rig: Any, module: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, clock, executions, _ = rig
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 10.0
    with monkeypatch.context() as patch:
        patch.setattr(QApplication, "mouseButtons", staticmethod(lambda: Qt.MouseButton.LeftButton))
        controller._check_pending()
    assert not executions
    controller._check_pending()
    assert executions == [10.0]


def test_request_inside_automatic_gc_does_not_start_nested_collection(
    rig: Any, module: Any,
) -> None:
    controller, clock, executions, _ = rig
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 10.0

    def on_gc(phase: str, info: dict[str, int]) -> None:
        if phase == "start":
            controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
            controller._check_pending()

    gc.callbacks.append(on_gc)
    try:
        gc.collect()
    finally:
        gc.callbacks.remove(on_gc)
    assert not executions
    clock.now = 10.5
    controller._check_pending()
    assert executions == [10.5]


def test_stop_discards_pending_and_already_posted_checks(rig: Any, module: Any) -> None:
    controller, clock, executions, samples = rig
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    controller.stop()
    clock.now = 100.0
    controller._timer.timeout.emit()
    controller._maintenance_timer.timeout.emit()
    controller.request_reclaim(module.ReclaimReason.EDITOR_CLOSED)
    assert not executions and not samples
    assert controller.pending_count == 0
    assert not controller._timer.isActive() and not controller._maintenance_timer.isActive()


def test_stop_during_sampling_does_not_start_collection(rig: Any, module: Any) -> None:
    controller, clock, executions, _ = rig

    def sample_and_stop() -> int:
        controller.stop()
        return 123456

    controller._sampler = sample_and_stop
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 10.0
    controller._check_pending()
    assert not executions and not controller.history


def test_stop_during_collection_does_not_reschedule_or_sample_afterwards(
    rig: Any, module: Any,
) -> None:
    controller, clock, executions, samples = rig

    def collect_and_stop() -> MemoryCompactionReport:
        executions.append(clock.now)
        controller.request_reclaim(module.ReclaimReason.EDITOR_CLOSED)
        controller.stop()
        return report()

    controller._collector = collect_and_stop
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 10.0
    controller._check_pending()
    assert executions == [10.0] and len(samples) == 1
    assert not controller.history and controller.pending_count == 0
    assert not controller._timer.isActive()


def test_native_destruction_unregisters_gc_callback(qapp: QApplication, module: Any) -> None:
    before = len(gc.callbacks)
    controller = module.MemoryReclaimCoordinator(qapp)
    assert len(gc.callbacks) == before + 1
    controller.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert len(gc.callbacks) == before
    reference = weakref.ref(controller)
    del controller
    gc.collect()
    assert reference() is None


def test_history_and_pending_state_are_bounded(rig: Any, module: Any) -> None:
    controller, clock, _, _ = rig
    for _ in range(70):
        controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
        clock.now += 301
        controller._check_pending()
    assert len(controller.history) == 64
    for record in controller.history:
        assert all(not isinstance(value, BaseException) for value in asdict(record).values())
    for _ in range(70000):
        controller.request_reclaim(module.ReclaimReason.EDITOR_CLOSED)
    assert controller.pending_count == 65535


def test_real_timer_delivers_the_batched_check(rig: Any, module: Any, qtbot: QtBot) -> None:
    controller, clock, executions, _ = rig
    controller.request_reclaim(module.ReclaimReason.VIEWER_CLOSED)
    clock.now = 2.0
    controller._timer.start(0)
    qtbot.waitUntil(lambda: len(executions) == 1, timeout=1000)
    assert executions == [2.0]


def test_quit_signal_stops_pending_reclamation_in_disposable_app(module: Any) -> None:
    # aboutToQuit is tested in an isolated subprocess, not emitted on pytest's app.
    import os
    import subprocess
    import sys

    code = """
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from atbcmder.core.memory_reclaim import get_memory_reclaim_coordinator, ReclaimReason
app = QApplication([])
controller = get_memory_reclaim_coordinator(app)
controller.request_reclaim(ReclaimReason.VIEWER_CLOSED)
QTimer.singleShot(0, app.quit)
app.exec()
assert controller.pending_count == 0
assert not controller._timer.isActive()
assert not controller._maintenance_timer.isActive()
assert not controller.history
"""
    completed = subprocess.run(
        [sys.executable, "-c", code], env=os.environ.copy(),
        capture_output=True, text=True, timeout=20,
    )
    assert completed.returncode == 0, completed.stderr
