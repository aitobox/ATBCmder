"""Issue #231: Stop must never let Start replace a still-running search QThread."""

import threading

from atbcmder.core.search_backends import BaseSearchWorker
from atbcmder.ui.search_dlg import SearchDialog


class _StubbornWorker(BaseSearchWorker):
    """Ignores cancel() until the test releases it (a slow file read)."""

    release = threading.Event()
    started_count = 0

    def run(self) -> None:
        type(self).started_count += 1
        self.release.wait(5)
        self.finished_search.emit(0, self._cancelled)


def test_start_waits_for_cancelled_worker_to_finish(qtbot, tmp_path) -> None:
    _StubbornWorker.release.clear()
    _StubbornWorker.started_count = 0
    dlg = SearchDialog(str(tmp_path))
    qtbot.addWidget(dlg)

    dlg._start_search(_StubbornWorker)
    first = dlg.worker
    qtbot.waitUntil(lambda: _StubbornWorker.started_count == 1, timeout=2000)

    dlg._stop_search()
    assert first.isRunning()
    assert dlg.worker is None
    assert not dlg.search_btn.isEnabled()
    assert not dlg.deep_scan_btn.isEnabled()

    # Enter / Deep Scan must not start a second scan over the running one.
    dlg._start_search(_StubbornWorker)
    dlg._start_default_search()
    assert dlg.worker is None
    assert _StubbornWorker.started_count == 1
    assert dlg.status_label.text() == "Stopping search..."

    _StubbornWorker.release.set()
    qtbot.waitUntil(lambda: dlg.search_btn.isEnabled(), timeout=3000)
    assert dlg.deep_scan_btn.isEnabled()
    assert "Search stopped" in dlg.status_label.text()

    dlg._start_search(_StubbornWorker)
    assert dlg.worker is not None
    dlg.worker.wait(3000)


def test_closing_dialog_keeps_running_worker_alive(qtbot, tmp_path) -> None:
    _StubbornWorker.release.clear()
    dlg = SearchDialog(str(tmp_path))
    dlg._start_search(_StubbornWorker)
    worker = dlg.worker
    dlg.close()  # WA_DeleteOnClose: the dialog goes away while the worker runs
    del dlg
    import gc
    gc.collect()
    assert worker.isRunning()
    _StubbornWorker.release.set()
    assert worker.wait(3000)
    qtbot.wait(50)  # let the deferred deleteLater run without aborting
