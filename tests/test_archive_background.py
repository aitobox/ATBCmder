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
