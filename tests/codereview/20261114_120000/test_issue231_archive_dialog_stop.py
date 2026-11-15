"""Issue #231: archive Stop/Start and the preview worker never drop a running QThread."""

import threading
from unittest.mock import patch

from PySide6.QtCore import QThread, Signal

from atbcmder.ui import archive_dlg
from atbcmder.ui.archive_dlg import ArchiveDialog


class _StubbornPackWorker(QThread):
    conflict_detected = Signal(str)
    progress = Signal(str, int, int)
    finished_pack = Signal(bool, str)

    release = threading.Event()
    created = 0

    def __init__(self, *args, **kwargs) -> None:
        super().__init__()
        type(self).created += 1

    def cancel(self) -> None:
        pass  # e.g. blocked inside a single large compress call

    def run(self) -> None:
        self.release.wait(5)
        self.finished_pack.emit(False, "Cancelled.")


def test_start_is_gated_until_stopped_job_finishes(qtbot, tmp_path) -> None:
    _StubbornPackWorker.release.clear()
    _StubbornPackWorker.created = 0
    src = tmp_path / "a.txt"
    src.write_text("a")
    dlg = ArchiveDialog([str(src)], str(tmp_path))
    qtbot.addWidget(dlg)
    with patch.object(archive_dlg, "PackWorker", _StubbornPackWorker):
        dlg._on_start()
        first = dlg.worker
        qtbot.waitUntil(first.isRunning, timeout=2000)

        dlg._on_stop()
        assert first.isRunning()
        assert dlg.worker is None
        assert not dlg.start_btn.isEnabled()

        dlg._on_start()  # must not replace the running worker
        assert _StubbornPackWorker.created == 1

        _StubbornPackWorker.release.set()
        qtbot.waitUntil(dlg.start_btn.isEnabled, timeout=3000)
        assert dlg.status_lbl.text() == archive_dlg.tr("Operation stopped by user.")


def test_reloading_preview_retires_the_old_preview_worker(qtbot, tmp_path, monkeypatch) -> None:
    release = threading.Event()

    class _SlowPreview(QThread):
        preview_loaded = Signal(list)
        preview_failed = Signal(str)

        def __init__(self, path: str) -> None:
            super().__init__()
            self.path = path

        def run(self) -> None:
            release.wait(5)
            self.preview_loaded.emit([self.path])

    monkeypatch.setattr(archive_dlg, "PreviewWorker", _SlowPreview)
    a = tmp_path / "a.zip"
    b = tmp_path / "b.zip"
    a.write_bytes(b"x")
    b.write_bytes(b"x")
    dlg = ArchiveDialog([str(a)], str(tmp_path), extract_mode=True)
    qtbot.addWidget(dlg)
    old = dlg.preview_worker
    dlg._load_preview(str(b))
    assert dlg.preview_worker is not old
    release.set()
    assert old.wait(3000)
    dlg.preview_worker.wait(3000)
    qtbot.waitUntil(lambda: dlg.preview_list.count() == 1, timeout=3000)
    # Only the current archive's listing reaches the dialog.
    assert dlg.preview_list.item(0).text() == str(b)
    dlg.reject()
