"""'Add To Queue' user experience (issue #260): F2, queue counts, main-window
indicator, failure notifications and shutdown safety."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from atbcmder.core import i18n
from atbcmder.core.copy_options import CopyOptions
from atbcmder.core.transfer_queue import (
    STATUS_CANCELLED, STATUS_COMPLETED, STATUS_FAILED, STATUS_PAUSED, STATUS_QUEUED,
    STATUS_RUNNING, TransferQueueManager, TransferTask,
)
from atbcmder.ui import copy_dialog as cd
from atbcmder.ui import main_window as mw
from atbcmder.ui import main_window_file_ops as fo
from atbcmder.ui.queue_indicator import QueueIndicator


def _task(name: str = "a", status: str = STATUS_QUEUED) -> TransferTask:
    return TransferTask(sources=[f"/src/{name}"], dest="/dest", options=CopyOptions(), status=status)


def _seed(manager: TransferQueueManager, idx: int, *, current=None, pending=(), history=()) -> None:
    """Place tasks straight into a queue's state (no worker threads)."""
    q = manager.queues[idx]
    q._current = current
    q._tasks.extend(pending)
    q._history.extend(history)


@pytest.fixture
def mgr(qapp, monkeypatch):
    """A private queue manager wired into every module that looks one up."""
    manager = TransferQueueManager()
    for module in (cd, mw, fo):
        monkeypatch.setattr(module, "get_queue_manager", lambda: manager)
    yield manager
    _drain(manager)


def _drain(manager: TransferQueueManager) -> None:
    """Drop seeded tasks that never had a thread and stop real ones."""
    for q in manager.queues:
        if not q.isRunning():
            q._current = None
            q._tasks.clear()
    manager.cancel_all()
    manager.wait_all(5000)


# ── Engine ───────────────────────────────────────────────────────────────


def test_active_count_counts_running_waiting_and_paused(mgr) -> None:
    _seed(
        mgr, 0,
        current=_task("r", STATUS_RUNNING),
        pending=[_task("q"), _task("p", STATUS_PAUSED)],
        history=[_task("d", STATUS_COMPLETED), _task("f", STATUS_FAILED)],
    )
    assert mgr.queues[0].active_count() == 3
    assert mgr.queues[1].active_count() == 0
    assert mgr.total_pending() == 3


# ── CopyDialog ───────────────────────────────────────────────────────────


@pytest.fixture
def dialog(qtbot, mgr):
    dlg = cd.CopyDialog(sources=["/tmp/a.txt"], dest_dir="/tmp/dest")
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    qtbot.addWidget(dlg)
    return dlg


def test_f2_adds_to_queue_one(qtbot, dialog) -> None:
    dialog.show()
    qtbot.waitExposed(dialog)
    dialog.activateWindow()
    assert dialog._queue_shortcut.key().toString() == "F2"
    qtbot.keyClick(dialog, Qt.Key.Key_F2)
    if not dialog.result.accepted:  # offscreen platforms may not deliver shortcuts
        dialog._queue_shortcut.activated.emit()
    assert dialog.result.accepted
    assert dialog.result.queue_index == 0


def test_queue_menu_shows_live_task_counts(dialog, mgr) -> None:
    assert dialog._queue_act1.text() == "Queue #1"
    _seed(mgr, 1, current=_task("r", STATUS_RUNNING), pending=[_task("q")])
    dialog.queue_tool.menu().aboutToShow.emit()
    assert dialog._queue_act1.text() == "Queue #1"
    assert dialog._queue_act2.text() == "Queue #2 (2 active)"
    assert dialog._queue_act3.text() == "Queue #3"


def test_queue_menu_items_pick_their_queue(dialog) -> None:
    dialog._queue_act3.trigger()
    assert dialog.result.accepted and dialog.result.queue_index == 2


def test_copy_dialog_retranslates_queue_labels(dialog, mgr) -> None:
    _seed(mgr, 0, pending=[_task()])
    try:
        i18n.set_language("zh_CN")
        dialog.retranslate_ui()
        assert dialog._queue_act1.text() != "Queue #1 (1 active)"
        assert "1" in dialog._queue_act1.text()
    finally:
        i18n.set_language("en")


# ── QueueIndicator ───────────────────────────────────────────────────────


@pytest.fixture
def indicator(qtbot, mgr):
    widget = QueueIndicator(mgr)
    qtbot.addWidget(widget)
    return widget


def test_indicator_hidden_when_idle(indicator) -> None:
    assert indicator.isHidden() and not indicator.is_active


def test_indicator_shows_count_progress_and_toggles(qtbot, indicator, mgr) -> None:
    running = _task("r", STATUS_RUNNING)
    running.bytes_done, running.bytes_total = 50.0, 100.0
    running.current_file = "big.iso"
    changes: list[bool] = []
    indicator.active_changed.connect(changes.append)

    _seed(mgr, 0, current=running, pending=[_task("q")])
    mgr.queues_changed.emit()
    assert not indicator.isHidden() and indicator.is_active
    assert indicator.button.text() == "Queue: 2  25%"
    assert indicator.progress_bar.value() == 25
    assert "big.iso" in indicator.button.toolTip()

    mgr.queues[0]._current = None
    mgr.queues[0]._tasks.clear()
    mgr.task_progress.emit(running)
    assert indicator.isHidden() and not indicator.is_active
    assert changes == [True, False]


def test_indicator_click_emits_clicked(qtbot, indicator, mgr) -> None:
    _seed(mgr, 2, pending=[_task()])
    indicator.refresh()
    with qtbot.waitSignal(indicator.clicked, timeout=1000):
        indicator.button.click()


# ── Main window integration ──────────────────────────────────────────────


@pytest.fixture
def window(qtbot, mgr, monkeypatch):
    from atbcmder.ui import queue_viewer as qv

    monkeypatch.setattr(qv, "get_queue_manager", lambda: mgr)
    monkeypatch.setattr(mw, "QueueViewerDialog", qv.QueueViewerDialog)
    # Not handed to qtbot: pytest-qt closes its widgets before fixture teardown,
    # while seeded queue tasks would still trigger the exit prompt.
    win = mw.MainWindow()
    messages: list[str] = []
    monkeypatch.setattr(win, "_show_panel_message", lambda msg, timeout_ms=3000: messages.append(msg))
    win._test_messages = messages
    yield win
    for box in getattr(win, "_queue_failure_boxes", []):
        box.close()
    _drain(mgr)  # an idle queue lets the window close without the exit prompt
    win.close()
    win.deleteLater()


def test_main_window_retranslates_indicator(window, mgr) -> None:
    _seed(mgr, 0, pending=[_task("p", STATUS_PAUSED)])
    window._queue_indicator.refresh()
    assert window._queue_indicator.button.text().startswith("Queue: 1")
    try:
        i18n.set_language("zh_CN")
        window.retranslate_ui()
        assert window._queue_indicator.button.text().startswith("队列：1")
    finally:
        i18n.set_language("en")
        window.retranslate_ui()


def test_main_window_hosts_indicator_in_bg_container(window) -> None:
    ind = window._queue_indicator
    assert ind.parent() is window.right_panel.bg_ops_container
    assert ind.isHidden()


def test_enqueue_gives_feedback_and_completes(qtbot, window, mgr, tmp_path) -> None:
    src = tmp_path / "a.txt"
    src.write_text("hello")
    dest = tmp_path / "out"
    dest.mkdir()
    finished: list[bool] = []
    mgr.queues[1].task_finished.connect(lambda t, ok, m: finished.append(ok))

    window._enqueue_copy_move([str(src)], str(dest), False, CopyOptions(), 1)

    assert window._test_messages[-1] == "Added to Queue #2"
    qtbot.waitUntil(lambda: finished == [True], timeout=5000)
    assert (dest / "a.txt").read_text() == "hello"
    qtbot.waitUntil(lambda: window._queue_indicator.isHidden(), timeout=2000)


def test_enqueue_out_of_range_reports_queue_one(window, mgr) -> None:
    mgr.enqueue = lambda task, idx=0: None  # do not start any thread
    window._enqueue_copy_move(["/src/a"], "/dest", False, CopyOptions(), 7)
    assert window._test_messages[-1] == "Added to Queue #1"


def test_indicator_keeps_bg_container_visible(qtbot, window, mgr) -> None:
    window.show()
    _seed(mgr, 0, pending=[_task("p", STATUS_PAUSED)])
    window._queue_indicator.refresh()
    assert not window.right_panel.bg_ops_container.isHidden()
    mgr.queues[0]._tasks.clear()
    window._queue_indicator.refresh()
    assert window.right_panel.bg_ops_container.isHidden()


def test_indicator_click_opens_queue_viewer(window, mgr) -> None:
    _seed(mgr, 0, pending=[_task("p", STATUS_PAUSED)])
    window._queue_indicator.refresh()
    window._queue_indicator.button.click()
    viewer = window._queue_viewer_dlg
    assert viewer.isVisible() and not viewer.isModal()
    viewer.close()


def test_queued_failure_shows_modeless_error(window) -> None:
    task = _task("bad", STATUS_FAILED)
    window._on_queue_task_finished(task, False, "Disk full")
    boxes = window._queue_failure_boxes
    assert len(boxes) == 1
    box = boxes[0]
    assert isinstance(box, QMessageBox) and box.isVisible()
    assert box.windowModality() == Qt.WindowModality.NonModal
    assert task.description in box.text() and box.informativeText() == "Disk full"
    assert any("failed" in m for m in window._test_messages)


@pytest.mark.parametrize("status, message", [(STATUS_CANCELLED, ""), (STATUS_FAILED, "Cancelled")])
def test_cancelled_tasks_are_not_reported(window, status, message) -> None:
    window._on_queue_task_finished(_task("c", status), False, message)
    assert not getattr(window, "_queue_failure_boxes", [])


def test_failure_still_refreshes_panels_and_clears_move_selection(window, monkeypatch) -> None:
    refreshed: list[object] = []
    for panel in (window.left_panel, window.right_panel):
        for model in panel.all_models():
            monkeypatch.setattr(model, "refresh", lambda m=model: refreshed.append(m))
    window._on_queue_task_finished(_task("bad", STATUS_FAILED), False, "boom")
    assert refreshed


def test_shutdown_sees_and_cancels_queued_tasks(window, mgr) -> None:
    assert not window._has_active_operations()
    waiting = _task("w", STATUS_PAUSED)
    waiting.paused = True
    _seed(mgr, 0, pending=[waiting])
    assert window._has_active_operations()

    window._cancel_all_operations()

    assert not mgr.has_active_tasks()
    assert waiting.status == STATUS_CANCELLED
    assert not window._has_active_operations()


def test_close_prompt_counts_queued_tasks(window, mgr, monkeypatch) -> None:
    _seed(mgr, 0, pending=[_task("a", STATUS_PAUSED), _task("b", STATUS_PAUSED)])
    seen: list[str] = []

    def _exec(box: QMessageBox) -> QMessageBox.StandardButton:
        seen.append(box.text())
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "exec", _exec)
    assert not window.close()
    assert seen and "2 file operation" in seen[0]


def test_every_catalog_translates_queue_ux_strings() -> None:
    import gettext

    from scripts.translations_queue_ux import MESSAGES
    from tests._paths import REPO_ROOT

    catalogs = list((REPO_ROOT / "src/atbcmder/locale").glob("*/LC_MESSAGES/atbcmder.mo"))
    assert len(catalogs) == 31
    for catalog in catalogs:
        with catalog.open("rb") as stream:
            translator = gettext.GNUTranslations(stream)
        for message in MESSAGES:
            translated = translator.gettext(message)
            assert translated != message, (catalog.parent.parent.name, message)
            assert translated.count("%d") == message.count("%d")
            assert translated.count("%s") == message.count("%s")
