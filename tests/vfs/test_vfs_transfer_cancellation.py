"""
Category 2 Fixes Tests:
2.1 Mid-transfer cancellation (VFSTransferCancelledError) across drivers & NetworkTransferWorker + WebDAV streaming
2.2 Async progress & cancellation for _download_vfs_temp and _upload_vfs_temp (F3/F4 remote file view/edit)
2.3 Safe cleanup of _test_worker / test_worker in dialog closeEvent
"""

from __future__ import annotations

import io
import os
from unittest.mock import MagicMock

import pytest

from atbcmder.vfs.base_network import VFSURL
from atbcmder.vfs.exceptions import VFSTransferCancelledError
from atbcmder.vfs.ftp_vfs import FTPVFS
from atbcmder.vfs.sftp_vfs import SFTPVFS
from atbcmder.vfs.webdav_vfs import WebDAVVFS
from atbcmder.vfs.network_transfer import NetworkTransferWorker


# ---------------------------------------------------------------------------
# 2.1 Mid-transfer Cancellation & WebDAV Chunked Streaming
# ---------------------------------------------------------------------------

def test_sftp_download_aborts_immediately_on_cancellation_and_removes_partial_file(tmp_path):
    """When progress_callback raises VFSTransferCancelledError during SFTPVFS.download, partial local file is removed."""
    drv = SFTPVFS(VFSURL("sftp", "u", "p", "host", 22, "/"))
    drv._connected = True
    mock_sftp = MagicMock()

    def fake_get(remote_path, local_path, callback=None):
        with open(local_path, "wb") as f:
            f.write(b"partial_chunk_1")
            if callback:
                callback(15, 100)
            f.write(b"partial_chunk_2")

    mock_sftp.get.side_effect = fake_get
    drv._sftp = mock_sftp

    dest_file = tmp_path / "downloaded.bin"

    def cancel_cb(transferred: int, total: int):
        raise VFSTransferCancelledError("User cancelled")

    ok = drv.download("/remote.bin", str(dest_file), progress_callback=cancel_cb)
    assert ok is False
    assert not dest_file.exists(), "Partial local file must be cleaned up on cancellation"


def test_ftp_download_aborts_immediately_on_cancellation_and_removes_partial_file(tmp_path):
    """When progress_callback raises VFSTransferCancelledError during FTPVFS.download, partial local file is removed."""
    drv = FTPVFS(VFSURL("ftp", "u", "p", "host", 21, "/"))
    drv._connected = True
    mock_ftp = MagicMock()

    def fake_retrbinary(cmd, callback):
        callback(b"chunk1")
        callback(b"chunk2")

    mock_ftp.retrbinary.side_effect = fake_retrbinary
    mock_ftp.voidcmd.return_value = "200 OK"
    drv._ftp = mock_ftp

    dest_file = tmp_path / "ftp_dl.bin"

    def cancel_cb(transferred: int, total: int):
        raise VFSTransferCancelledError("User cancelled")

    ok = drv.download("/remote.bin", str(dest_file), progress_callback=cancel_cb)
    assert ok is False
    assert not dest_file.exists(), "Partial local file must be cleaned up on cancellation"


def test_webdav_streaming_download_reports_chunk_progress_and_cleans_up_on_cancel(tmp_path):
    """WebDAVVFS.download should stream chunks via progress_callback and clean up partial file if cancelled."""
    drv = WebDAVVFS(VFSURL("webdavs", "u", "p", "host", 443, "/"))
    drv._connected = True

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.headers = {"Content-Length": "20"}
    mock_resp.iter_content.return_value = [b"0123456789", b"abcdefghij"]

    mock_client = MagicMock()
    mock_client.session.request.return_value = mock_resp
    mock_client.get_url.return_value = "https://host/file.bin"
    drv._client = mock_client

    dest_file = tmp_path / "dav_dl.bin"
    progress_calls = []

    def cancel_on_first_chunk(transferred: int, total: int):
        progress_calls.append((transferred, total))
        raise VFSTransferCancelledError("Cancel mid-stream")

    ok = drv.download("/file.bin", str(dest_file), progress_callback=cancel_on_first_chunk)
    assert ok is False
    assert progress_calls == [(10, 20)]
    assert not dest_file.exists(), "Partial WebDAV download file must be unlinked on cancel"


def test_network_transfer_worker_raises_cancel_in_progress_callback(monkeypatch, tmp_path):
    """NetworkTransferWorker._dl_cb should raise VFSTransferCancelledError when cancelled so driver aborts immediately."""
    worker = NetworkTransferWorker(["vfs://sftp://u@h:22/big.iso"], str(tmp_path))

    mock_vfs = MagicMock()
    mock_stat = MagicMock()
    mock_stat.is_dir = False
    mock_stat.size = 1000
    mock_vfs.stat.return_value = mock_stat

    def fake_download(remote_path, local_path, progress_callback=None):
        # Trigger cancellation before callback
        worker._cancelled = True
        with pytest.raises(VFSTransferCancelledError):
            progress_callback(100, 1000)
        return False

    mock_vfs.download.side_effect = fake_download
    worker._copy_or_move_vfs_to_local_recursive(mock_vfs, "/big.iso", str(tmp_path / "big.iso"), False)
    assert mock_vfs.download.called


# ---------------------------------------------------------------------------
# 2.2 Non-blocking F3/F4 _download_vfs_temp with Progress & Cancellation
# ---------------------------------------------------------------------------

def test_download_vfs_temp_runs_in_background_worker_with_cancel_support(monkeypatch, qapp, tmp_path):
    """MainWindow._download_vfs_temp should use a background worker + progress dialog instead of blocking main thread."""
    from atbcmder.ui.main_window import MainWindow

    dummy_win = MagicMock()
    dummy_win._download_vfs_temp = MainWindow._download_vfs_temp.__get__(dummy_win, MainWindow)

    dialog_shown = {"called": False}

    class FakeProgressDialog:
        def __init__(self, title, parent=None):
            dialog_shown["called"] = True
            self.cancel_requested = MagicMock()
            self.rejected = MagicMock()
            self.update_progress = MagicMock()
            self.update_detailed_progress = MagicMock()

        def show(self):
            pass

        def close(self):
            pass

        def accept(self):
            pass

        def deleteLater(self):
            pass

    monkeypatch.setattr("atbcmder.ui.main_window.FileOpProgressDialog", FakeProgressDialog)

    mock_fs = MagicMock(spec=["size", "open", "exists", "makedirs", "protocol"])
    mock_fs.protocol = "sftp"
    mock_fs.size.return_value = 12
    mock_fs.open.return_value.__enter__.return_value = io.BytesIO(b"hello world!")

    from atbcmder.vfs.vfs_manager import VFSManager
    # Patch the class so undoing it leaves no instance attribute on the shared manager.
    monkeypatch.setattr(VFSManager, "get_fs", lambda _self, p: (mock_fs, "/remote/test.txt"))

    res_path = dummy_win._download_vfs_temp("vfs://sftp://u@h:22/remote/test.txt")
    assert dialog_shown["called"] is True
    assert res_path is not None and os.path.exists(res_path)
    with open(res_path, "rb") as f:
        assert f.read() == b"hello world!"
    os.unlink(res_path)


# ---------------------------------------------------------------------------
# 2.3 Dialog closeEvent Cleans Up Running Test Worker
# ---------------------------------------------------------------------------

def test_connection_dialogs_cleanup_test_worker_on_close(qapp, monkeypatch):
    """ConnectionManagerDialog and NetworkConnectionDialog closeEvent must cancel and retire running test worker."""
    from atbcmder.ui import connection_manager_dialog as cm_mod
    from atbcmder.ui import network_connection_dialog as nc_mod
    from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog
    from atbcmder.ui.network_connection_dialog import NetworkConnectionDialog
    from PySide6.QtGui import QCloseEvent

    retire_cm = MagicMock()
    retire_nc = MagicMock()
    monkeypatch.setattr(cm_mod, "retire_cancelled_thread", retire_cm)
    monkeypatch.setattr(nc_mod, "retire_cancelled_thread", retire_nc)

    dlg1 = ConnectionManagerDialog()
    mock_tw1 = MagicMock()
    mock_tw1.isRunning.return_value = True
    dlg1._test_worker = mock_tw1
    dlg1.closeEvent(QCloseEvent())
    assert dlg1._test_worker is None
    mock_tw1.cancel.assert_called_once()
    retire_cm.assert_called_once_with(mock_tw1, 250)
    dlg1.deleteLater()

    dlg2 = NetworkConnectionDialog()
    mock_tw2 = MagicMock()
    mock_tw2.isRunning.return_value = True
    dlg2.test_worker = mock_tw2
    dlg2.closeEvent(QCloseEvent())
    assert dlg2.test_worker is None
    mock_tw2.cancel.assert_called_once()
    retire_nc.assert_called_once_with(mock_tw2, 250)
    dlg2.deleteLater()
