"""Application close paths feed a shared scheduler, never individual full GCs."""
from __future__ import annotations

import gc
import weakref
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox
from pytestqt.qtbot import QtBot
from shiboken6 import isValid

from atbcmder.core.memory_reclaim import MemoryReclaimCoordinator, ReclaimReason
from atbcmder.platform.macos_memory import MemoryCompactionReport
from atbcmder.ui.editor import EditorWindow
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.main_window import MainWindow


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def drain_deletions() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()


@pytest.fixture
def scheduler(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[MemoryReclaimCoordinator, Clock, list[float]]]:
    clock = Clock()
    executions: list[float] = []

    def collect() -> MemoryCompactionReport:
        executions.append(clock.now)
        return MemoryCompactionReport(1, 1.0, False, None, 0.0)

    controller = MemoryReclaimCoordinator(qapp, clock=clock, collector=collect, sampler=lambda: None)
    with monkeypatch.context() as scope:
        scope.setattr(qapp, "_atbcmder_memory_reclaim", controller, raising=False)
        yield controller, clock, executions
    controller.stop()
    controller.deleteLater()
    drain_deletions()


def test_twenty_accepted_viewer_closes_are_one_batch_without_retaining_windows(
    scheduler: Any, qtbot: QtBot, tmp_path: Path,
) -> None:
    controller, clock, executions = scheduler
    path = tmp_path / "preview.png"
    Image.new("RGB", (64, 48), "red").save(path)
    owner = QMainWindow()
    qtbot.addWidget(owner)
    owner._open_viewers = []
    other = UniversalViewerDialog(str(path), parent=owner)
    MainWindow._show_viewer(owner, other)
    refs = []
    for _ in range(20):
        viewer = UniversalViewerDialog(str(path), parent=owner)
        MainWindow._show_viewer(owner, viewer)
        refs.append(weakref.ref(viewer))
        assert viewer.close()
        drain_deletions()
        assert not isValid(viewer)
        assert other.isVisible()
    del viewer
    gc.collect()
    assert all(reference() is None for reference in refs)
    assert controller.pending_count == 20
    assert not executions
    clock.now = 2.0
    controller._check_pending()
    assert executions == [2.0]
    assert controller.history[-1].request_count == 20
    assert controller.history[-1].reasons == (ReclaimReason.VIEWER_CLOSED,)
    assert owner._open_viewers == [other]
    other.close()
    drain_deletions()


def test_rejected_viewer_close_never_submits_a_reclamation_hint(
    scheduler: Any, qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, _, executions = scheduler
    path = tmp_path / "preview.png"
    Image.new("RGB", (64, 48), "red").save(path)
    owner = QMainWindow()
    qtbot.addWidget(owner)
    owner._open_viewers = []
    viewer = UniversalViewerDialog(str(path), parent=owner)
    MainWindow._show_viewer(owner, viewer)
    with monkeypatch.context() as scope:
        scope.setattr(QMainWindow, "closeEvent", lambda window, event: event.ignore())
        assert not viewer.close()
    assert controller.pending_count == 0 and not executions
    assert viewer.isVisible() and viewer.stack.currentWidget().view.has_image()
    viewer.close()
    assert controller.pending_count == 1
    drain_deletions()


def test_editor_cancel_preserves_unsaved_data_and_accepted_close_submits_hint(
    scheduler: Any, qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, clock, executions = scheduler
    path = tmp_path / "sample.txt"
    path.write_text("original", encoding="utf-8")
    owner = QMainWindow()
    qtbot.addWidget(owner)
    owner._open_editors = []
    editor = EditorWindow(str(path), owner)
    MainWindow._show_editor(owner, editor)
    editor.code_editor.setPlainText("unsaved edits")
    with monkeypatch.context() as scope:
        scope.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Cancel)
        assert not editor.close()
    assert controller.pending_count == 0
    assert editor.code_editor.toPlainText() == "unsaved edits"
    assert path.read_text(encoding="utf-8") == "original"
    assert owner._open_editors == [editor]
    with monkeypatch.context() as scope:
        scope.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Discard)
        assert editor.close()
    assert not owner._open_editors
    assert controller.pending_count == 1
    clock.now = 2.0
    controller._check_pending()
    assert executions == [2.0]
    assert controller.history[-1].reasons == (ReclaimReason.EDITOR_CLOSED,)


def test_main_windows_share_coordinator_without_startup_or_periodic_full_gc(
    scheduler: Any, qtbot: QtBot,
) -> None:
    controller, clock, executions = scheduler
    left = MainWindow()
    qtbot.addWidget(left)
    right = MainWindow()
    qtbot.addWidget(right)
    assert left._memory_reclaim is right._memory_reclaim is controller
    for now in (60.0, 120.0, 1000.0):
        clock.now = now
        controller._maintenance_timer.timeout.emit()
    assert not executions and not controller.history


def test_confirmed_exit_stops_before_cancellation_processes_pending_events(
    scheduler: Any, qtbot: QtBot, qapp: QApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, clock, executions = scheduler
    window = MainWindow()
    qtbot.addWidget(window)
    observations = []
    quit_calls = []
    monkeypatch.setattr(window, "_should_quit_after_close", lambda: True, raising=False)
    monkeypatch.setattr(window, "_has_active_operations", lambda: True)
    monkeypatch.setattr(QMessageBox, "exec", lambda dialog: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(qapp, "quit", lambda: quit_calls.append(True))

    def cancel_with_event_pumping() -> None:
        clock.now = 10.0
        controller._timer.start(0)
        QCoreApplication.processEvents()
        observations.append((
            controller.pending_count, len(executions), controller._maintenance_timer.isActive(),
        ))

    monkeypatch.setattr(window, "_cancel_all_operations", cancel_with_event_pumping)
    controller.request_reclaim(ReclaimReason.VIEWER_CLOSED)
    assert window.close()
    QCoreApplication.processEvents()
    assert observations == [(0, 0, False)]
    assert not executions and not controller.history
    assert quit_calls


def test_rejected_exit_keeps_pending_reclamation_operational(
    scheduler: Any, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, clock, executions = scheduler
    window = MainWindow()
    qtbot.addWidget(window)
    cancelled = []
    monkeypatch.setattr(window, "_should_quit_after_close", lambda: True, raising=False)
    monkeypatch.setattr(window, "_has_active_operations", lambda: True)
    monkeypatch.setattr(window, "_cancel_all_operations", lambda: cancelled.append(True))
    monkeypatch.setattr(QMessageBox, "exec", lambda dialog: QMessageBox.StandardButton.No)
    controller.request_reclaim(ReclaimReason.VIEWER_CLOSED)
    assert not window.close()
    assert controller.pending_count == 1 and not cancelled
    clock.now = 10.0
    controller._check_pending()
    assert executions == [10.0]


def test_non_exiting_close_suspends_during_teardown_then_resumes(
    scheduler: Any, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller, clock, executions = scheduler
    window = MainWindow()
    qtbot.addWidget(window)
    window._skip_app_quit = True
    observations = []
    monkeypatch.setattr(window, "_has_active_operations", lambda: True)
    monkeypatch.setattr(QMessageBox, "exec", lambda dialog: QMessageBox.StandardButton.Yes)

    def cancel_with_event_pumping() -> None:
        clock.now = 10.0
        controller._timer.start(0)
        QCoreApplication.processEvents()
        observations.append(len(executions))

    monkeypatch.setattr(window, "_cancel_all_operations", cancel_with_event_pumping)
    controller.request_reclaim(ReclaimReason.VIEWER_CLOSED)
    assert window.close()
    assert observations == [0] and not executions
    assert controller.pending_count == 1 and controller._maintenance_timer.isActive()
    controller._check_pending()
    assert executions == [10.0]
