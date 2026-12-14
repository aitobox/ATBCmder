"""
Tests for Round 2 audit fixes:
1. VFSSessionCache and VFSManager mutual recursion elimination on disconnect.
2. WebDAV upload HTTP response closure and cancelled cleanup.
3. VFSDownloadWorker and VFSUploadWorker accurate boolean check (rejecting None as success).
4. VFSDeleteWorker error message context preservation.
5. VFSConfig force reload support.
6. SambaMounter error capturing on OSError.
"""
import os
import tempfile
from unittest.mock import MagicMock, patch
import pytest

from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager
from atbcmder.vfs.base_network import VFSURL, RemoteEntry
from atbcmder.vfs.exceptions import VFSTransferCancelledError
from atbcmder.vfs.webdav_vfs import WebDAVVFS
from atbcmder.vfs.samba_mounter import SambaMounter
from atbcmder.vfs.vfs_config import VFSConfig
from atbcmder.ui.main_window import VFSDownloadWorker, VFSUploadWorker
from atbcmder.core.file_ops import VFSDeleteWorker


def test_disconnect_no_mutual_recursion():
    """Verify that disconnecting from VFSSessionCache or VFSManager does not cause mutual recursion."""
    test_uri = "vfs://sftp://testuser@testhost:22/remote/path"
    
    disconnect_calls = 0
    orig_disconnect = VFSSessionCache.disconnect
    
    def tracked_disconnect(*args, **kwargs):
        nonlocal disconnect_calls
        disconnect_calls += 1
        return orig_disconnect(*args, **kwargs)
        
    with patch.object(VFSSessionCache, "disconnect", side_effect=tracked_disconnect):
        VFSSessionCache.disconnect(test_uri)
        
    # Previously, this recursed 333 times until RecursionError.
    # With mutual recursion guard, it must be called exactly once.
    assert disconnect_calls == 1


def test_vfs_manager_remove_from_cache_syncs_safely():
    """Verify that removing from VFSManager cache syncs to VFSSessionCache safely without recursion."""
    test_uri = "vfs://sftp://testuser@testhost:22/remote/path"
    vm = VFSManager.get_instance()
    
    remove_calls = 0
    orig_remove = vm.remove_from_cache
    
    def tracked_remove(*args, **kwargs):
        nonlocal remove_calls
        remove_calls += 1
        return orig_remove(*args, **kwargs)
        
    with patch.object(vm, "remove_from_cache", side_effect=tracked_remove):
        vm.remove_from_cache(test_uri)
        
    assert remove_calls == 1


def test_webdav_upload_closes_response_and_cleans_on_cancel():
    """Verify WebDAV upload properly closes HTTP responses and cleans partial remote file on cancellation."""
    url = VFSURL("webdav", "example.com", 80, "user", "pass", "/remote")
    vfs = WebDAVVFS(url)
    vfs._connected = True
    vfs._client = MagicMock()
    
    mock_resp = MagicMock()
    mock_resp.status_code = 200

    def _fake_request(method, url, data=None, **kwargs):
        for _ in data:  # consume the streaming generator like requests would
            pass
        return mock_resp

    vfs._client.session.request.side_effect = _fake_request
    vfs._client.get_url.return_value = "http://example.com/remote/file.txt"
    
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"hello world")
        tmp_name = f.name
        
    try:
        # 1. Normal upload with progress callback
        cb = MagicMock()
        ok = vfs.upload(tmp_name, "/remote/file.txt", progress_callback=cb)
        assert ok is True
        mock_resp.close.assert_called_once()
        
        # 2. Cancelled upload cleans remote target
        def cancel_cb(transferred, total):
            raise VFSTransferCancelledError("User cancelled")
            
        with patch.object(vfs, "remove") as mock_remove:
            ok_cancel = vfs.upload(tmp_name, "/remote/file.txt", progress_callback=cancel_cb)
            assert ok_cancel is False
            assert vfs.last_error == "Cancelled"
            mock_remove.assert_called_once()
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def test_workers_reject_none_as_success():
    """Verify VFSDownloadWorker and VFSUploadWorker treat None return from driver as failure, not success."""
    mock_driver = MagicMock()
    mock_driver.download.return_value = None
    mock_driver.upload.return_value = None
    mock_driver.last_error = "Driver returned nothing"
    
    # Download worker
    dl_worker = VFSDownloadWorker(mock_driver, "/remote/test.txt", "/tmp/local.txt")
    dl_worker.run()
    assert dl_worker.success is False
    assert "Driver returned nothing" in dl_worker.error_msg
    
    # Upload worker
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"data")
        loc_path = f.name
    try:
        ul_worker = VFSUploadWorker(mock_driver, loc_path, "/remote/test.txt")
        ul_worker.run()
        assert ul_worker.success is False
        assert "Driver returned nothing" in ul_worker.error_msg
    finally:
        if os.path.exists(loc_path):
            os.unlink(loc_path)


def test_vfs_delete_worker_preserves_error_details():
    """Verify VFSDeleteWorker includes driver.last_error in the error message when deletion fails."""
    mock_driver = MagicMock()
    mock_driver.stat.return_value = RemoteEntry(name="file.txt", path="/file.txt", is_dir=False, size=10, mtime=0.0)
    mock_driver.remove.return_value = False
    mock_driver.last_error = "Permission denied: access forbidden"
    
    with patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance") as mock_vm_get, \
         patch("atbcmder.vfs.session_cache.VFSSessionCache.get_or_connect", return_value=mock_driver):
        # Make VFSManager fail so it falls back to VFSSessionCache driver
        mock_vm = MagicMock()
        mock_vm.get_fs.side_effect = Exception("fsspec unsupported")
        mock_vm_get.return_value = mock_vm
        
        worker = VFSDeleteWorker(["vfs://sftp://host/file.txt"])
        
        finished_results = []
        worker.finished.connect(lambda ok, msg: finished_results.append((ok, msg)))
        worker.run()
        
        assert len(finished_results) == 1
        ok, msg = finished_results[0]
        assert ok is False
        assert "Permission denied: access forbidden" in msg


def test_vfs_config_force_reload(tmp_path, monkeypatch):
    """Verify VFSConfig.load(force=True) reloads from disk even if mtime matches."""
    import atbcmder.vfs.vfs_config as vcm

    cfg_file = tmp_path / "atbvfs.xml"
    monkeypatch.setattr(vcm, "_VFS_CONFIG_FILE", cfg_file)
    cfg = VFSConfig()
    cfg.set_connections([{"label": "one"}])
    cfg.save()
    cfg.load()
    assert any(c.get("label") == "one" for c in cfg.get_connections())

    # Mutate in-memory state; same mtime means a plain load() is a no-op.
    cfg._data["connections"] = []
    cfg.load()
    assert cfg.get_connections() == []

    cfg.load(force=True)
    assert any(c.get("label") == "one" for c in cfg.get_connections())


def test_samba_mounter_captures_os_error_message(tmp_path):
    """Verify SambaMounter sets last_error when OSError occurs during download or upload."""
    url = VFSURL("smb", "server", 445, "user", "pass", "/share")
    samba = SambaMounter(url)
    samba._connected = True
    samba.local_mount_path = str(tmp_path)
    
    # Source file does not exist -> OSError
    ok = samba.download("/share/nonexistent.txt", str(tmp_path / "target.txt"))
    assert ok is False
    assert len(samba.last_error) > 0
    assert "no such file" in samba.last_error.lower() or "not found" in samba.last_error.lower()


def test_webdav_upload_sends_content_length_over_real_http(tmp_path):
    """Streaming PUT must use Content-Length (not chunked), deliver the full body, and honour cancel."""
    import http.server
    import threading
    import requests

    seen: dict = {}

    class _H(http.server.BaseHTTPRequestHandler):
        def do_PUT(self):
            seen["cl"] = self.headers.get("Content-Length")
            seen["te"] = self.headers.get("Transfer-Encoding")
            seen["body"] = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(201)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        payload = os.urandom(200_000)
        src = tmp_path / "up.bin"
        src.write_bytes(payload)

        vfs = WebDAVVFS(VFSURL("webdav", "127.0.0.1", srv.server_port, "u", "p", "/"))
        vfs._connected = True
        vfs._client = MagicMock()
        vfs._client.session = requests.Session()
        vfs._client.get_url.return_value = f"http://127.0.0.1:{srv.server_port}/up.bin"

        progress = []
        assert vfs.upload(str(src), "/up.bin", progress_callback=lambda a, b: progress.append((a, b))) is True
        assert seen["cl"] == str(len(payload))
        assert seen["te"] is None
        assert seen["body"] == payload
        assert progress and progress[-1] == (len(payload), len(payload))

        def _cancel(a, b):
            raise VFSTransferCancelledError("stop")

        with patch.object(vfs, "remove") as rm:
            assert vfs.upload(str(src), "/up.bin", progress_callback=_cancel) is False
            rm.assert_called_once()
    finally:
        srv.shutdown()


def test_webdav_alist_subpath_copy_over_real_http(tmp_path):
    """End-to-end WebDAV test against an AList-style HTTP server:
    - Root ``/`` returns 405 on PROPFIND/HEAD (only ``/dav`` is WebDAV).
    - ``HEAD`` on files under ``/dav`` returns 403 (only ``PROPFIND`` and ``GET`` work).
    - Basic auth is required on every ``/dav`` request.
    """
    import base64
    import http.server
    import threading
    from atbcmder.core.stream_copy_worker import stream_copy_file

    expected_auth = "Basic " + base64.b64encode(b"admin:secret").decode("ascii")
    payload = b"hello from alist webdav"

    class _AListHandler(http.server.BaseHTTPRequestHandler):
        def _require_auth(self) -> bool:
            if self.headers.get("Authorization") != expected_auth:
                self.send_response(401)
                self.end_headers()
                return False
            return True

        def do_HEAD(self) -> None:
            if not self.path.startswith("/dav"):
                self.send_response(405)
                self.end_headers()
                return
            if not self._require_auth():
                return
            if self.path.rstrip("/") in ("/dav", "/dav/sub"):
                self.send_response(200)
                self.end_headers()
                return
            # AList/Tianyi Cloud rejects HEAD on files with 403
            self.send_response(403)
            self.end_headers()

        def do_PROPFIND(self) -> None:
            if not self.path.startswith("/dav"):
                self.send_response(405)
                self.end_headers()
                return
            if not self._require_auth():
                return
            norm = self.path.rstrip("/")
            if norm in ("/dav", "/dav/sub"):
                xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<D:multistatus xmlns:D="DAV:">'
                    f'<D:response><D:href>{norm}/</D:href>'
                    '<D:propstat><D:prop><D:displayname>sub</D:displayname>'
                    '<D:resourcetype><D:collection/></D:resourcetype>'
                    '</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>'
                    '</D:multistatus>'
                ).encode("utf-8")
            elif norm == "/dav/sub/demo.bin":
                xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<D:multistatus xmlns:D="DAV:">'
                    '<D:response><D:href>/dav/sub/demo.bin</D:href>'
                    '<D:propstat><D:prop><D:displayname>demo.bin</D:displayname>'
                    f'<D:getcontentlength>{len(payload)}</D:getcontentlength>'
                    '<D:resourcetype/></D:prop>'
                    '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>'
                    '</D:multistatus>'
                ).encode("utf-8")
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(207)
            self.send_header("Content-Type", "application/xml; charset=utf-8")
            self.send_header("Content-Length", str(len(xml)))
            self.end_headers()
            self.wfile.write(xml)

        def do_GET(self) -> None:
            if not self._require_auth():
                return
            if self.path == "/dav/sub/demo.bin":
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args) -> None:
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), _AListHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    VFSManager.reset_instance()
    VFSSessionCache.close_all()
    try:
        base_uri = f"vfs://webdav://admin@127.0.0.1:{srv.server_port}/dav"
        file_uri = f"vfs://webdav://admin@127.0.0.1:{srv.server_port}/dav/sub/demo.bin"
        dir_uri = f"vfs://webdav://admin@127.0.0.1:{srv.server_port}/dav/sub/"
        VFSSessionCache.register_temp_password(base_uri, "secret")

        panel_drv = VFSSessionCache.get_or_connect(base_uri)
        assert panel_drv is not None and panel_drv.is_connected

        vm = VFSManager.get_instance()
        src_fs, clean_file = vm.get_fs(file_uri)
        _, clean_dir = vm.get_fs(dir_uri)

        assert src_fs.isfile(clean_file) is True
        assert src_fs.isdir(clean_file) is False
        assert src_fs.size(clean_file) == len(payload)
        assert src_fs.isdir(clean_dir) is True
        assert src_fs.isfile(clean_dir) is False

        dst_path = str(tmp_path / "demo.bin")
        dst_fs, clean_dst = vm.get_fs(dst_path)
        chunks: list[int] = []
        stream_copy_file(src_fs, clean_file, dst_fs, clean_dst, progress_callback=chunks.append)
        assert (tmp_path / "demo.bin").read_bytes() == payload
        assert sum(chunks) == len(payload)
    finally:
        VFSSessionCache.close_all()
        VFSManager.reset_instance()
        srv.shutdown()
