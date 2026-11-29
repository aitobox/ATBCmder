"""
Tests for archive operation background-mode support.

Covers:
  - ArchiveDialog has background_requested / progress_updated signals
  - bg_btn is hidden initially and becomes visible on _on_start
  - _on_progress emits progress_updated with correct values
  - _on_stop / _on_worker_finished hide bg_btn and restore io_group
  - _run_archive_dialog wires background_requested and refreshes panels on accept
  - _add_archive_bg_indicator registers mini indicator in bg_ops_container
  - Mini indicator is removed and panels refreshed when worker finishes in background
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch, call

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QDialog

from atbcmder.ui.archive_dlg import ArchiveDialog
from atbcmder.ui.main_window import MainWindow


# ---------------------------------------------------------------------------
# ArchiveDialog unit tests
# ---------------------------------------------------------------------------

class TestArchiveDialogBackgroundSignals:
    """ArchiveDialog must declare the signals required by the background machinery."""

    def test_background_requested_signal_exists(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        assert hasattr(dlg, "background_requested")

    def test_progress_updated_signal_exists(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        assert hasattr(dlg, "progress_updated")

    def test_cancel_pause_resume_signals_exist(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        assert hasattr(dlg, "cancel_requested")
        assert hasattr(dlg, "pause_requested")
        assert hasattr(dlg, "resume_requested")


class TestArchiveDialogBgBtn:
    """bg_btn visibility lifecycle."""

    def test_bg_btn_hidden_initially(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        # isHidden() checks the flag directly without requiring the parent to be shown.
        assert dlg.bg_btn.isHidden()

    def test_bg_btn_shown_during_execution(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        dlg.show()
        mock_worker = MagicMock()
        mock_worker.isRunning.return_value = True
        with patch("atbcmder.ui.archive_dlg.PackWorker", return_value=mock_worker):
            dlg._on_start()
        # After _on_start the bg_btn must no longer be hidden.
        assert not dlg.bg_btn.isHidden()

    def test_bg_btn_hidden_after_stop(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        mock_worker = MagicMock()
        mock_worker.isRunning.return_value = False
        dlg.worker = mock_worker
        dlg.bg_btn.setVisible(True)
        dlg._on_stop()
        assert dlg.bg_btn.isHidden()

    def test_bg_btn_hidden_after_failed_finish(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        dlg.bg_btn.setVisible(True)
        with patch("PySide6.QtWidgets.QMessageBox.critical"):
            dlg._on_worker_finished(False, "some error")
        assert dlg.bg_btn.isHidden()


class TestArchiveDialogProgressUpdated:
    """_on_progress must emit progress_updated for the mini indicator."""

    def test_progress_updated_emitted(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)

        received = []
        dlg.progress_updated.connect(lambda bd, bt, name: received.append((bd, bt, name)))

        dlg._on_progress("file.txt", 3, 10)
        assert len(received) == 1
        bd, bt, name = received[0]
        assert bd == pytest.approx(3.0)
        assert bt == pytest.approx(10.0)
        assert name == "file.txt"

    def test_progress_updated_fraction_correct(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)

        received = []
        dlg.progress_updated.connect(lambda bd, bt, name: received.append((bd / bt * 100)))

        dlg._on_progress("x", 5, 20)
        assert received[0] == pytest.approx(25.0)

    def test_progress_bar_value_updated(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        dlg._on_progress("f", 7, 10)
        assert dlg.progress_bar.value() == 70


class TestArchiveDialogIoGroupVisibility:
    """io_group hides on start and restores on stop/fail — checked via isHidden()."""

    def test_io_group_hidden_during_execution(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        dlg.show()
        # Initially io_group must not be hidden
        assert not dlg.io_group.isHidden()
        mock_worker = MagicMock()
        mock_worker.isRunning.return_value = True
        with patch("atbcmder.ui.archive_dlg.PackWorker", return_value=mock_worker):
            dlg._on_start()
        # After start, io_group should be hidden
        assert dlg.io_group.isHidden()

    def test_io_group_restored_after_stop(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        dlg.show()
        # Simulate execution phase
        dlg.io_group.setVisible(False)
        assert dlg.io_group.isHidden()
        dlg.worker = MagicMock()
        dlg.worker.isRunning.return_value = False
        dlg._on_stop()
        assert not dlg.io_group.isHidden()

    def test_io_group_restored_on_failure(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        dlg.show()
        dlg.io_group.setVisible(False)
        with patch("PySide6.QtWidgets.QMessageBox.critical"):
            dlg._on_worker_finished(False, "oops")
        assert not dlg.io_group.isHidden()


# ---------------------------------------------------------------------------
# MainWindow integration tests
# ---------------------------------------------------------------------------

@pytest.fixture
def main_win(qapp):
    with patch("atbcmder.core.config.Config.save"):
        win = MainWindow()
        yield win
        # Clear background ops before close so closeEvent doesn't pop up the
        # "file operation(s) still in progress — interrupt and exit?" dialog
        # which would block the test runner indefinitely.
        win._background_ops.clear()
        win.close()


class TestRunArchiveDialogBackground:
    """_run_archive_dialog wires the background machinery correctly."""

    def test_panel_refreshed_on_foreground_accept(self, main_win):
        main_win.left_panel.current_model()._path = "/left"
        main_win.right_panel.current_model()._path = "/right"
        main_win._set_active_panel(main_win.left_panel)

        with patch("atbcmder.ui.main_window.ArchiveDialog") as mock_cls:
            mock_dlg = MagicMock()
            mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
            mock_dlg.background_requested = MagicMock()
            mock_dlg.start_btn = MagicMock()
            mock_cls.return_value = mock_dlg

            mock_right_model = MagicMock()
            mock_left_model = MagicMock()

            right_panel = MagicMock()
            right_panel.current_model.return_value = mock_right_model
            left_panel = MagicMock()
            left_panel.current_model.return_value = mock_left_model

            main_win._run_archive_dialog(
                ["/left/f.txt"], "/right",
                extract_mode=False,
                panels_to_refresh=[right_panel, left_panel],
            )

            mock_right_model.refresh.assert_called_once()
            mock_left_model.refresh.assert_called_once()

    def test_panel_not_refreshed_on_reject(self, main_win):
        with patch("atbcmder.ui.main_window.ArchiveDialog") as mock_cls:
            mock_dlg = MagicMock()
            mock_dlg.exec.return_value = QDialog.DialogCode.Rejected
            mock_dlg.background_requested = MagicMock()
            mock_dlg.start_btn = MagicMock()
            mock_cls.return_value = mock_dlg

            mock_panel = MagicMock()
            mock_model = MagicMock()
            mock_panel.current_model.return_value = mock_model

            main_win._run_archive_dialog(
                ["/f.txt"], "/dest",
                extract_mode=False,
                panels_to_refresh=[mock_panel],
            )

            mock_model.refresh.assert_not_called()

    def test_background_requested_wired_to_dialog(self, main_win):
        """background_requested signal on dialog must be connected by _run_archive_dialog."""
        with patch("atbcmder.ui.main_window.ArchiveDialog") as mock_cls:
            mock_dlg = MagicMock()
            mock_dlg.exec.return_value = QDialog.DialogCode.Rejected
            mock_dlg.background_requested = MagicMock()
            mock_dlg.start_btn = MagicMock()
            mock_dlg.worker = None
            mock_cls.return_value = mock_dlg

            main_win._run_archive_dialog(
                ["/tmp/f.txt"], "/tmp", extract_mode=False, panels_to_refresh=[]
            )
            # background_requested.connect must have been called
            mock_dlg.background_requested.connect.assert_called_once()


class TestAddArchiveBgIndicator:
    """_add_archive_bg_indicator registers a mini indicator in bg_ops_container."""

    def test_indicator_added_to_bg_ops_container(self, main_win):
        worker = MagicMock()
        worker.finished_pack = MagicMock()
        dialog = MagicMock()
        dialog.progress_updated = MagicMock()

        initial_count = main_win.right_panel.bg_ops_container.layout().count()
        main_win._add_archive_bg_indicator(worker, dialog, "Pack", [])
        assert main_win.right_panel.bg_ops_container.layout().count() > initial_count

    def test_bg_ops_container_set_visible(self, main_win):
        """bg_ops_container.setVisible(True) must have been called (widget flag, not parent)."""
        worker = MagicMock()
        worker.finished_pack = MagicMock()
        dialog = MagicMock()
        dialog.progress_updated = MagicMock()

        main_win._add_archive_bg_indicator(worker, dialog, "Pack", [])
        # Check via layout count that the item was added (setVisible may be False if window not shown)
        assert main_win.right_panel.bg_ops_container.layout().count() >= 1
        # The widget should not be explicitly hidden (flag-level check)
        assert not main_win.right_panel.bg_ops_container.isHidden()

    def test_bg_entry_uses_real_worker(self, main_win):
        worker = MagicMock()
        worker.finished_pack = MagicMock()
        dialog = MagicMock()
        dialog.progress_updated = MagicMock()

        main_win._add_archive_bg_indicator(worker, dialog, "Pack", [])
        entry = main_win._background_ops[-1]
        assert entry["worker"] is worker

    def test_panel_refresh_on_bg_completion(self, main_win):
        mock_panel = MagicMock()
        mock_model = MagicMock()
        mock_panel.current_model.return_value = mock_model

        worker = MagicMock()

        # Capture the _on_finished callback wired to finished_pack
        finished_callbacks = []
        def capture_connect(cb):
            finished_callbacks.append(cb)
        worker.finished_pack = MagicMock()
        worker.finished_pack.connect = capture_connect
        worker.finished_extract = MagicMock()
        worker.finished_extract.connect = MagicMock()

        dialog = MagicMock()
        dialog.progress_updated = MagicMock()

        main_win._add_archive_bg_indicator(worker, dialog, "Pack", [mock_panel])

        assert len(finished_callbacks) == 1
        # Simulate worker finishing successfully
        finished_callbacks[0](True, "OK")
        mock_model.refresh.assert_called_once()

    def test_indicator_removed_on_bg_completion(self, main_win):
        worker = MagicMock()

        finished_callbacks = []
        worker.finished_pack = MagicMock()
        worker.finished_pack.connect = lambda cb: finished_callbacks.append(cb)
        worker.finished_extract = MagicMock()
        worker.finished_extract.connect = MagicMock()

        dialog = MagicMock()
        dialog.progress_updated = MagicMock()

        main_win._add_archive_bg_indicator(worker, dialog, "Pack", [])
        entry = main_win._background_ops[-1]

        finished_callbacks[0](True, "done")
        # Entry should be removed (or marked dead)
        assert entry.get("_dead") or entry not in main_win._background_ops

    def test_restore_and_rebackground_does_not_duplicate_indicators_or_callbacks(self, main_win):
        worker = MagicMock()
        worker._bg_finish_wired = False
        finished_callbacks = []
        worker.finished_pack = MagicMock()
        worker.finished_pack.connect = lambda cb: finished_callbacks.append(cb)
        worker.finished_extract = MagicMock()
        worker.finished_extract.connect = MagicMock()

        dialog = MagicMock()
        dialog._is_backgrounded = True
        dialog.progress_updated = MagicMock()
        dialog.progress_bar.value.return_value = 42
        dialog.isVisible.return_value = False

        # First background
        main_win._add_archive_bg_indicator(worker, dialog, "Pack", [])
        assert len(main_win._background_ops) == 1
        assert len(finished_callbacks) == 1
        assert main_win._background_ops[0]["progress_bar"].value() == 42

        # Restore to foreground
        main_win._restore_bg_dialog(main_win._background_ops[0])
        assert len(main_win._background_ops) == 0
        assert dialog._is_backgrounded is False
        dialog.show.assert_called_once()

        # Re-background the same worker
        dialog._is_backgrounded = True
        main_win._add_archive_bg_indicator(worker, dialog, "Pack", [])
        assert len(main_win._background_ops) == 1
        # finished_pack must NOT be connected a second time
        assert len(finished_callbacks) == 1


class TestArchiveDialogEdgeCases:
    """Edge cases: Close button disabled during execution, Esc/reject cancels worker,
    silent background completion, single error popup, ExtractWorker incremental progress, and i18n."""

    def test_close_button_disabled_during_execution_and_reenabled(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        assert dlg.btn_box.isEnabled()

        mock_worker = MagicMock()
        mock_worker.isRunning.return_value = True
        with patch("atbcmder.ui.archive_dlg.PackWorker", return_value=mock_worker):
            dlg._on_start()
        assert not dlg.btn_box.isEnabled()

        dlg._on_stop()
        assert dlg.btn_box.isEnabled()

    def test_reject_cancels_running_worker(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        mock_worker = MagicMock()
        mock_worker.isRunning.return_value = True
        dlg.worker = mock_worker

        dlg.reject()
        mock_worker.cancel.assert_called_once()
        # Issue #231: the dialog lets go of the worker instead of blocking on it.
        assert dlg.worker is None

    def test_background_completion_is_silent(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        dlg._is_backgrounded = True

        with patch("PySide6.QtWidgets.QMessageBox.information") as mock_info:
            dlg._on_worker_finished(True, "Done")
            mock_info.assert_not_called()

    def test_background_failure_does_not_popup_from_dialog(self, qtbot, tmp_path):
        dlg = ArchiveDialog(["/tmp/a.txt"], str(tmp_path))
        qtbot.addWidget(dlg)
        dlg._is_backgrounded = True

        with patch("PySide6.QtWidgets.QMessageBox.critical") as mock_crit:
            dlg._on_worker_finished(False, "Disk full")
            mock_crit.assert_not_called()

    def test_panel_not_refreshed_prematurely_when_backgrounded(self, main_win):
        mock_panel = MagicMock()
        mock_model = MagicMock()
        mock_panel.current_model.return_value = mock_model

        with patch("atbcmder.ui.main_window.ArchiveDialog") as mock_cls:
            mock_dlg = MagicMock()
            mock_dlg._is_backgrounded = True
            mock_dlg.exec.return_value = QDialog.DialogCode.Accepted
            mock_dlg.background_requested = MagicMock()
            mock_dlg.start_btn = MagicMock()
            mock_cls.return_value = mock_dlg

            main_win._run_archive_dialog(
                ["/left/f.txt"], "/right",
                extract_mode=False,
                panels_to_refresh=[mock_panel],
            )
            mock_model.refresh.assert_not_called()

    def test_extract_worker_incremental_progress_and_cancel(self, qtbot, tmp_path):
        from atbcmder.ui.archive_dlg import ExtractWorker
        from atbcmder.core.archive_drivers import ZipDriver

        zip_path = str(tmp_path / "bundle.zip")
        driver = ZipDriver(zip_path, "w")
        for i in range(4):
            f = tmp_path / f"item_{i}.txt"
            f.write_text(f"hello {i}")
            driver.add_file(str(f), f"item_{i}.txt")
        driver.close()

        out_dir = tmp_path / "extracted"
        out_dir.mkdir()
        worker = ExtractWorker(zip_path, str(out_dir))

        emitted = []
        def on_prog(name, cur, tot):
            emitted.append((name, cur, tot))
            if cur == 2:
                worker.cancel()

        worker.progress.connect(on_prog)
        results = []
        worker.finished_extract.connect(lambda s, m: results.append((s, m)))
        worker.run()

        assert results == [(False, results[0][1])]
        # Cancelled after 2 files extracted -> should not have extracted all 4 files
        extracted_files = list(out_dir.iterdir())
        assert len(extracted_files) == 2

    def test_pack_and_extract_translations(self):
        from atbcmder.core.i18n import change_language, current_language, tr
        orig = current_language()
        try:
            change_language("zh_CN")
            assert tr("Pack") == "压缩"
            assert tr("Extract") == "解压"
            change_language("zh_TW")
            assert tr("Pack") == "壓縮"
            assert tr("Extract") == "解壓縮"
        finally:
            change_language(orig)

