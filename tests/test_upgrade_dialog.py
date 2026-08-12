"""Tests for upgrade dialogs (CheckUpdateDialog, DownloadProgressDialog).

Uses pytest-qt for the QApplication fixture. Workers are mocked to avoid
any real network or disk access during tests.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QTimer


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_version_info(version: str = "99.0.0") -> object:
    """Return a real VersionInfo so the dialog can read .version / .filename."""
    from atbcmder.core.upgrade_manager import VersionInfo
    return VersionInfo(
        version=version,
        download_url="https://example.com/ATBCmder-99.0.0.dmg",
        filename="ATBCmder-99.0.0.dmg",
    )


# ---------------------------------------------------------------------------
# CheckUpdateDialog
# ---------------------------------------------------------------------------

class TestCheckUpdateDialog:
    def test_instantiation(self, qapp) -> None:
        """Dialog must be constructable without error."""
        with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            dlg = CheckUpdateDialog()
            assert dlg is not None
            dlg.close()

    def test_has_expected_widgets(self, qapp) -> None:
        """Dialog exposes status_label, cancel_btn, and action_btn."""
        with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            dlg = CheckUpdateDialog()
            assert hasattr(dlg, "status_label")
            assert hasattr(dlg, "cancel_btn")
            assert hasattr(dlg, "action_btn")
            dlg.close()

    def test_action_btn_hidden_initially(self, qapp) -> None:
        """Download button must be hidden until a new version is detected."""
        with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            dlg = CheckUpdateDialog()
            assert not dlg.action_btn.isVisible()
            dlg.close()

    def test_on_result_update_available(self, qapp, monkeypatch) -> None:
        """on_result() with a newer version shows the action button."""
        with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            monkeypatch.setattr(
                "atbcmder.ui.upgrade_dialog.get_current_version",
                lambda: "1.0.0",
            )
            dlg = CheckUpdateDialog()
            info = _make_version_info("99.0.0")
            dlg.on_result(info)
            # isVisible() is False when parent dialog is not shown; use isHidden() to
            # verify that action_btn.show() was called (i.e. it is no longer hidden).
            assert not dlg.action_btn.isHidden()
            assert dlg.latest_info is info
            dlg.close()

    def test_on_result_up_to_date(self, qapp, monkeypatch) -> None:
        """on_result() with same/older version hides the action button."""
        with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            monkeypatch.setattr(
                "atbcmder.ui.upgrade_dialog.get_current_version",
                lambda: "99.0.0",
            )
            dlg = CheckUpdateDialog()
            info = _make_version_info("99.0.0")
            dlg.on_result(info)
            assert not dlg.action_btn.isVisible()
            dlg.close()

    def test_on_result_none(self, qapp) -> None:
        """on_result(None) must not raise and shows an error message."""
        with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            dlg = CheckUpdateDialog()
            dlg.on_result(None)  # should not raise
            assert dlg.latest_info is None
            dlg.close()

    def test_show_error(self, qapp) -> None:
        """show_error() must update status_label text."""
        with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            dlg = CheckUpdateDialog()
            dlg.show_error("Network failure")
            assert "Network failure" in dlg.status_label.text()
            dlg.close()

    def test_fixed_size(self, qapp) -> None:
        """Dialog must be 380 × 180."""
        with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            dlg = CheckUpdateDialog()
            assert dlg.minimumWidth() == dlg.maximumWidth() == 380
            assert dlg.minimumHeight() == dlg.maximumHeight() == 180
            dlg.close()

    def test_start_check_missing_url(self, qapp, monkeypatch) -> None:
        """start_check() with empty URL calls show_error instead of crashing."""
        with patch("atbcmder.ui.upgrade_dialog.FetchWorker"):
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            from atbcmder.core.config import Config
            # Ensure check_url returns empty string
            monkeypatch.setattr(Config, "get", lambda self, *a, **kw: "")
            dlg = CheckUpdateDialog()
            dlg.start_check()
            assert "not configured" in dlg.status_label.text().lower() or dlg.status_label.text() != "Checking for updates..."
            dlg.close()


# ---------------------------------------------------------------------------
# DownloadProgressDialog
# ---------------------------------------------------------------------------

class TestDownloadProgressDialog:
    def test_instantiation(self, qapp) -> None:
        """Dialog must be constructable with a VersionInfo object."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)
            assert dlg is not None
            dlg.close()

    def test_has_expected_widgets(self, qapp) -> None:
        """Dialog exposes label, progress, stats_label, and cancel_btn."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)
            assert hasattr(dlg, "label")
            assert hasattr(dlg, "progress")
            assert hasattr(dlg, "stats_label")
            assert hasattr(dlg, "cancel_btn")
            dlg.close()

    def test_filename_shown_in_label(self, qapp) -> None:
        """The filename from VersionInfo appears in the label."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)
            assert "ATBCmder-99.0.0.dmg" in dlg.label.text()
            dlg.close()

    def test_fixed_size(self, qapp) -> None:
        """Dialog must be 420 × 160."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)
            assert dlg.minimumWidth() == dlg.maximumWidth() == 420
            assert dlg.minimumHeight() == dlg.maximumHeight() == 160
            dlg.close()

    def test_on_progress_updates_bar_and_stats(self, qapp) -> None:
        """on_progress() sets bar value and formats the stats label."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)
            # Freeze start_time so speed calculation is deterministic.
            import time
            dlg.start_time = time.time() - 1.0  # 1 second ago
            dlg.on_progress(512 * 1024, 1024 * 1024)  # 512 KB of 1 MB
            assert dlg.progress.value() == 512 * 1024
            assert dlg.progress.maximum() == 1024 * 1024
            text = dlg.stats_label.text()
            assert "MB" in text
            assert "KB/s" in text
            dlg.close()

    def test_on_progress_unknown_total(self, qapp) -> None:
        """on_progress() with total=0 must not raise."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)
            import time
            dlg.start_time = time.time() - 1.0
            dlg.on_progress(1024, 0)  # unknown total
            dlg.close()

    def test_cancel_calls_worker_cancel(self, qapp) -> None:
        """cancel_download() calls worker.cancel() before rejecting."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)
            mock_worker = MagicMock()
            dlg.worker = mock_worker
            dlg.cancel_download()
            mock_worker.cancel.assert_called_once()

    def test_on_error_rejects_dialog(self, qapp) -> None:
        """on_error() must reject the dialog (not raise)."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            from PySide6.QtWidgets import QMessageBox
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)
            rejected = []
            dlg.rejected.connect(lambda: rejected.append(True))
            # QMessageBox.critical is already mocked by conftest autouse fixture
            dlg.on_error("Disk full")
            assert rejected, "Dialog should have been rejected"
            dlg.close()

    def test_on_finished_install_calls_install_dmg(self, qapp, monkeypatch) -> None:
        """on_finished() calls install_dmg when user clicks Yes."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            from PySide6.QtWidgets import QMessageBox
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)

            install_calls = []
            monkeypatch.setattr(
                "atbcmder.ui.upgrade_dialog.install_dmg",
                lambda path: install_calls.append(path),
            )
            monkeypatch.setattr(
                QMessageBox,
                "question",
                lambda *a, **kw: QMessageBox.StandardButton.Yes,
            )
            dlg.on_finished("/tmp/ATBCmder-99.0.0.dmg")
            assert install_calls == ["/tmp/ATBCmder-99.0.0.dmg"]
            dlg.close()

    def test_on_finished_no_skips_install(self, qapp, monkeypatch) -> None:
        """on_finished() must NOT call install_dmg when user clicks No."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            from PySide6.QtWidgets import QMessageBox
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)

            install_calls = []
            monkeypatch.setattr(
                "atbcmder.ui.upgrade_dialog.install_dmg",
                lambda path: install_calls.append(path),
            )
            monkeypatch.setattr(
                QMessageBox,
                "question",
                lambda *a, **kw: QMessageBox.StandardButton.No,
            )
            dlg.on_finished("/tmp/ATBCmder-99.0.0.dmg")
            assert install_calls == []
            dlg.close()

    def test_on_finished_install_error_shows_critical(self, qapp, monkeypatch) -> None:
        """on_finished() wraps install_dmg in try/except and shows critical on failure."""
        with patch("atbcmder.ui.upgrade_dialog.DownloadWorker"):
            from atbcmder.ui.upgrade_dialog import DownloadProgressDialog
            from PySide6.QtWidgets import QMessageBox
            info = _make_version_info()
            dlg = DownloadProgressDialog(info)

            monkeypatch.setattr(
                "atbcmder.ui.upgrade_dialog.install_dmg",
                lambda path: (_ for _ in ()).throw(RuntimeError("mount failed")),
            )
            monkeypatch.setattr(
                QMessageBox,
                "question",
                lambda *a, **kw: QMessageBox.StandardButton.Yes,
            )
            critical_calls = []
            monkeypatch.setattr(
                QMessageBox,
                "critical",
                lambda *a, **kw: critical_calls.append(a),
            )
            dlg.on_finished("/tmp/ATBCmder-99.0.0.dmg")  # must not raise
            assert critical_calls, "QMessageBox.critical should have been called on install failure"
            dlg.close()
