"""Background Operations dialog (QueueViewerDialog) and its formatting helpers."""
from __future__ import annotations

import threading
import time

import pytest
from PySide6.QtCore import QThread, Signal

from atbcmder.core import i18n
from atbcmder.core.copy_options import CopyOptions
from atbcmder.core.transfer_dispatcher import TransferDispatcher
from atbcmder.core.transfer_queue import (
    STATUS_CANCELLED, STATUS_COMPLETED, STATUS_FAILED, STATUS_PAUSED, STATUS_QUEUED,
    STATUS_RUNNING, TransferQueueManager, TransferTask,
)
from atbcmder.ui import queue_viewer as qv
from atbcmder.ui.queue_viewer_format import (
    format_bytes, format_eta, format_speed, queue_tab_title, task_details,
)


# ── Formatting helpers ───────────────────────────────────────────────────


def _task(name: str = "a", status: str = STATUS_QUEUED) -> TransferTask:
    return TransferTask(sources=[f"/src/{name}"], dest="/dest", options=CopyOptions(), status=status)


def test_format_bytes_speed_and_eta() -> None:
    assert format_bytes(0) == "0 B"
    assert format_bytes(1023) == "1023 B"
    assert format_bytes(1536) == "1.5 KB"
    assert format_bytes(5 * 1024 ** 3) == "5.0 GB"
    assert format_bytes(3 * 1024 ** 5) == "3072.0 TB"
    assert format_speed(0) == ""
    assert format_speed(2 * 1024 * 1024) == "2.0 MB/s"
    assert format_eta(0) == ""
    assert format_eta(65) == "1:05"
    assert format_eta(3725) == "1:02:05"


def test_task_details_per_status() -> None:
    running = _task(status=STATUS_RUNNING)
    running.current_file = "big.iso"
    running.files_done, running.files_total = 1, 3
    running.speed_bps, running.eta_seconds = 1024.0, 90.0
    text = task_details(running)
    assert "big.iso" in text and "1 of 3 files" in text and "1.0 KB/s" in text and "1:30 left" in text

    failed = _task(status=STATUS_FAILED)
    failed.error_msg = "Disk full"
    assert task_details(failed) == "Disk full"
    assert task_details(_task(status=STATUS_FAILED)) == "The operation failed."
    paused = _task(status=STATUS_PAUSED)
    assert task_details(paused).startswith("Paused")
    assert task_details(_task(status=STATUS_RUNNING)) == "Preparing..."


def test_queue_tab_title_counts_only_active_tasks() -> None:
    tasks = [_task("a", STATUS_RUNNING), _task("b"), _task("c", STATUS_COMPLETED)]
    assert queue_tab_title(0, tasks) == "Queue #1 (2)"
    assert queue_tab_title(2, [_task(status=STATUS_FAILED)]) == "Queue #3"


# ── Dialog fixtures ──────────────────────────────────────────────────────


class _FakeWorker(QThread):
    """Worker double that blocks until cancelled or released."""

    finished = Signal(bool, str)
    progress_detailed = Signal(str, float, float, int, int, float, float)
    conflict_detected = Signal(str, str)

    def __init__(self, *args, **kwargs) -> None:
        super().__init__()
        self.release = threading.Event()
        self.cancelled = threading.Event()
        self.began = threading.Event()

    def run(self) -> None:
        self.began.set()
        self.progress_detailed.emit("f.txt", 25.0, 100.0, 0, 2, 10.0, 5.0)
        while not self.release.is_set() and not self.cancelled.is_set():
            time.sleep(0.005)
        self.finished.emit(not self.cancelled.is_set(), "Cancelled" if self.cancelled.is_set() else "")

    def cancel(self) -> None:
        self.cancelled.set()

    def pause(self) -> None:
        pass

    def resume(self) -> None:
        pass


@pytest.fixture
def mgr(qapp, monkeypatch):
    """A private queue manager wired into the dialog module; drained afterwards."""
    manager = TransferQueueManager()
    monkeypatch.setattr(qv, "get_queue_manager", lambda: manager)
    yield manager
    manager.cancel_all()
    manager.wait_all(5000)


@pytest.fixture
def workers(monkeypatch):
    created: dict[str, _FakeWorker] = {}

    def _create(sources, dest, move=False, options=None, **kw):
        w = _FakeWorker()
        created[sources[0]] = w
        return w

    monkeypatch.setattr(TransferDispatcher, "create_worker", staticmethod(_create))
    return created


@pytest.fixture
def dlg(qtbot, mgr):
    dialog = qv.QueueViewerDialog()
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def _seed(manager: TransferQueueManager, queue_idx: int, *, current=None, pending=(), history=()) -> None:
    """Place tasks straight into a queue's state (no worker threads)."""
    q = manager.queues[queue_idx]
    q._current = current
    q._tasks.extend(pending)
    q._history.extend(history)


def _select(dialog: qv.QueueViewerDialog, queue_idx: int, task: TransferTask) -> None:
    tab = dialog._tabs[queue_idx]
    item = tab.rows[task.task_id]
    tab.tree.setCurrentItem(item)
    item.setSelected(True)


def _row_ids(dialog: qv.QueueViewerDialog, queue_idx: int) -> list[int]:
    tree = dialog._tabs[queue_idx].tree
    return [tree.topLevelItem(i).data(qv.COL_STATUS, qv.TASK_ID_ROLE) for i in range(tree.topLevelItemCount())]


# ── Dialog behaviour ─────────────────────────────────────────────────────


def test_selection_survives_rapid_refreshes_and_progress(dlg, mgr) -> None:
    running = _task("run", STATUS_RUNNING)
    waiting = [_task(f"w{i}") for i in range(3)]
    _seed(mgr, 0, current=running, pending=waiting)
    dlg._refresh()
    _select(dlg, 0, waiting[1])
    tab = dlg._tabs[0]
    item = tab.rows[waiting[1].task_id]
    rows_before = [tab.rows[t.task_id] for t in [running, *waiting]]

    calls: list[int] = []
    tab.tree.setCurrentItem = lambda *a, **k: calls.append(1)  # must not be needed
    for i in range(50):
        running.bytes_total, running.bytes_done = 100.0, float(i)
        running.current_file = f"file{i}"
        dlg._refresh()

    assert calls == []
    assert tab.selected_task_id() == waiting[1].task_id
    assert tab.tree.currentItem() is item
    assert [tab.rows[t.task_id] for t in [running, *waiting]] == rows_before
    assert tab.rows[running.task_id].data(qv.COL_PROGRESS, qv.PROGRESS_ROLE) == 49
    assert "file49" in tab.rows[running.task_id].text(qv.COL_DETAILS)


def test_selection_is_kept_when_rows_are_reordered(dlg, mgr) -> None:
    a, b, c = _task("a"), _task("b"), _task("c")
    _seed(mgr, 0, pending=[a, b, c])
    dlg._refresh()
    _select(dlg, 0, c)
    dlg._tabs[0].up_btn.click()
    assert _row_ids(dlg, 0) == [a.task_id, c.task_id, b.task_id]
    assert dlg._tabs[0].selected_task_id() == c.task_id


def test_signals_are_coalesced_into_one_refresh(qtbot, dlg, mgr, monkeypatch) -> None:
    count: list[int] = []
    original = dlg._refresh
    monkeypatch.setattr(dlg, "_refresh", lambda: (count.append(1), original()))
    dlg._refresh_timer.timeout.disconnect()
    dlg._refresh_timer.timeout.connect(dlg._refresh)
    for _ in range(20):
        mgr.queues_changed.emit()
        mgr.task_progress.emit(None)
    qtbot.waitUntil(lambda: count == [1], timeout=2000)
    qtbot.wait(qv.REFRESH_DELAY_MS * 2)
    assert count == [1]


def test_hidden_dialog_defers_refresh_until_shown(qtbot, dlg, mgr) -> None:
    dlg.hide()
    task = _task("late")
    _seed(mgr, 1, pending=[task])
    mgr.queues_changed.emit()
    assert not dlg._refresh_timer.isActive()
    assert task.task_id not in dlg._tabs[1].rows
    dlg.show()
    assert task.task_id in dlg._tabs[1].rows


def test_button_enablement_follows_selection(dlg, mgr) -> None:
    running = _task("r", STATUS_RUNNING)
    first, last = _task("p1"), _task("p2")
    done = _task("d", STATUS_COMPLETED)
    _seed(mgr, 0, current=running, pending=[first, last], history=[done])
    dlg._refresh()
    tab = dlg._tabs[0]

    tab.tree.clearSelection()
    assert not tab.cancel_btn.isEnabled() and not tab.pause_btn.isEnabled()
    assert not tab.up_btn.isEnabled() and not tab.down_btn.isEnabled()
    assert tab.clear_btn.isEnabled()

    _select(dlg, 0, running)
    assert tab.cancel_btn.isEnabled() and tab.pause_btn.isEnabled()
    assert not tab.up_btn.isEnabled() and not tab.down_btn.isEnabled()

    _select(dlg, 0, first)
    assert not tab.up_btn.isEnabled() and tab.down_btn.isEnabled()
    _select(dlg, 0, last)
    assert tab.up_btn.isEnabled() and not tab.down_btn.isEnabled()

    _select(dlg, 0, done)
    assert not tab.cancel_btn.isEnabled() and not tab.pause_btn.isEnabled()

    assert not dlg._tabs[1].clear_btn.isEnabled()


def test_cancel_queued_task_via_button(dlg, mgr) -> None:
    a, b = _task("a"), _task("b")
    _seed(mgr, 2, pending=[a, b])
    dlg._refresh()
    _select(dlg, 2, b)
    dlg._tabs[2].cancel_btn.click()
    assert b.status == STATUS_CANCELLED
    assert mgr.queues[2].pending_tasks == [a]
    assert dlg._tabs[2].rows[b.task_id].text(qv.COL_STATUS) == "Cancelled"
    assert not dlg._tabs[2].cancel_btn.isEnabled()
    assert dlg.tab_widget.tabText(2) == "Queue #3 (1)"


def test_cancel_running_task_via_button(qtbot, dlg, mgr, workers) -> None:
    task = _task("live")
    mgr.enqueue(task, 0)
    qtbot.waitUntil(lambda: "/src/live" in workers and workers["/src/live"].began.is_set(), timeout=5000)
    qtbot.waitUntil(lambda: task.task_id in dlg._tabs[0].rows, timeout=2000)
    qtbot.waitUntil(lambda: dlg._tabs[0].rows[task.task_id].data(qv.COL_PROGRESS, qv.PROGRESS_ROLE) == 25,
                    timeout=2000)
    _select(dlg, 0, task)
    assert dlg._tabs[0].cancel_btn.isEnabled()
    dlg._tabs[0].cancel_btn.click()
    assert task.status == STATUS_CANCELLED
    assert workers["/src/live"].cancelled.is_set()
    qtbot.waitUntil(lambda: not mgr.queues[0].has_active_tasks(), timeout=5000)
    qtbot.waitUntil(lambda: dlg.tab_widget.tabText(0) == "Queue #1", timeout=2000)
    assert dlg._tabs[0].rows[task.task_id].text(qv.COL_STATUS) == "Cancelled"


def test_pause_resume_toggle(dlg, mgr) -> None:
    a = _task("a")
    _seed(mgr, 0, pending=[a])
    dlg._refresh()
    _select(dlg, 0, a)
    tab = dlg._tabs[0]
    assert tab.pause_btn.text() == "Pause"
    tab.pause_btn.click()
    assert a.paused and a.status == STATUS_PAUSED
    assert tab.pause_btn.text() == "Resume"
    a.paused = False  # keep the queue from starting a real worker on resume
    a.status = STATUS_QUEUED
    dlg._refresh()
    assert tab.pause_btn.text() == "Pause"


def test_failed_task_shows_error(dlg, mgr) -> None:
    bad = _task("bad", STATUS_FAILED)
    bad.error_msg = "Permission denied"
    _seed(mgr, 0, history=[bad])
    dlg._refresh()
    item = dlg._tabs[0].rows[bad.task_id]
    assert item.text(qv.COL_DETAILS) == "Permission denied"
    assert item.data(qv.COL_PROGRESS, qv.PROGRESS_ROLE) is None


def test_clear_completed_removes_finished_rows(dlg, mgr) -> None:
    waiting = _task("w")
    done, failed = _task("d", STATUS_COMPLETED), _task("f", STATUS_FAILED)
    _seed(mgr, 1, pending=[waiting], history=[done, failed])
    dlg._refresh()
    dlg._tabs[1].clear_btn.click()
    assert _row_ids(dlg, 1) == [waiting.task_id]
    assert not dlg._tabs[1].clear_btn.isEnabled()


def test_empty_queue_shows_empty_state(dlg) -> None:
    tab = dlg._tabs[0]
    assert tab.tree.isHidden() and not tab.empty.isHidden()


def test_progress_delegate_row_height_fits_percentage_text(qapp, dlg, mgr) -> None:
    from atbcmder.core.theme_manager import ThemeManager

    tm = ThemeManager.instance()
    prev_theme = tm.get_theme()
    try:
        tm.apply("stylish")
        waiting = _task("waiting", STATUS_QUEUED)
        running = _task("running", STATUS_RUNNING)
        running.bytes_total = 100.0
        running.bytes_done = 50.0
        _seed(mgr, 0, current=running, pending=[waiting])
        dlg._refresh()
        dlg.show()
        qapp.processEvents()

        tab = dlg._tabs[0]
        # Ensure uniform row height fits the progress bar text even if row 0 has no progress bar.
        item = tab.rows[running.task_id]
        bar_rect = tab.tree.visualItemRect(item).adjusted(4, 3, -4, -3)
        assert bar_rect.height() >= tab.tree.fontMetrics().height() + 4
    finally:
        tm.apply(prev_theme)


def test_retranslate_ui(dlg, mgr) -> None:
    en_close = dlg.close_btn.text()
    i18n.set_language("zh_CN")
    dlg.retranslate_ui()
    assert dlg.close_btn.text() != en_close
    assert dlg._tabs[0].cancel_btn.text() != "Cancel Task"
    assert dlg.windowTitle() != "Background Operations"


def test_main_window_opens_one_modeless_viewer(qtbot, mgr, monkeypatch) -> None:
    from atbcmder.ui import main_window as mw

    from PySide6.QtWidgets import QMainWindow

    monkeypatch.setattr(mw, "QueueViewerDialog", qv.QueueViewerDialog)
    open_viewer = mw.MainWindow.cmd_OperationsViewer
    host = QMainWindow()
    qtbot.addWidget(host)
    open_viewer(host)
    first = host._queue_viewer_dlg
    assert first.isVisible() and not first.isModal()
    first.close()
    assert not first.isVisible()
    open_viewer(host)
    assert host._queue_viewer_dlg is first and first.isVisible()
    first.close()


def test_every_catalog_translates_queue_viewer_strings() -> None:
    import gettext

    from scripts.translations_queue_viewer import MESSAGES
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
