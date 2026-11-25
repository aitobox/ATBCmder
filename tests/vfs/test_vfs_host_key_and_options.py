"""
Category 1 Fixes Tests:
1.1 SFTP TOFU host key confirmation across VFSManager and VFSSessionCache
1.2 Advanced connection options (verify_ssl, passive_mode, timeout, encoding) propagation
1.3 BaseNetworkVFS.rmtree, CloudVFSAdapter.rm(recursive=True), and VFSDeleteWorker recursive non-empty directory deletion
1.4 NetworkPasswordDialog modified username rewritten back into target URI
1.5 FilePanel.cmd_EditNew creating empty files on VFS paths without local open() error
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.vfs.base_network import BaseNetworkVFS, RemoteEntry, VFSURL, parse_vfs_url
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import CloudVFSAdapter, VFSManager


# ---------------------------------------------------------------------------
# 1.1 SFTP TOFU Host Key Verification in SessionCache and VFSManager
# ---------------------------------------------------------------------------

def test_sftp_default_host_key_callback_injected_in_session_cache(monkeypatch):
    """VFSSessionCache.get_or_connect should pass a UI-aware TOFU host_key_callback to SFTPVFS."""
    captured_kwargs = {}

    class DummySFTP:
        def __init__(self, url, password="", **kwargs):
            captured_kwargs.update(kwargs)
            self.is_connected = True

        def connect(self):
            return True

        def close(self):
            pass

    monkeypatch.setattr("atbcmder.vfs.session_cache.create_driver", lambda url, **kw: DummySFTP(url, **kw))
    VFSSessionCache.close_all()
    driver = VFSSessionCache.get_or_connect("vfs://sftp://alice@example.com:22/home/alice")
    assert driver is not None
    assert "host_key_callback" in captured_kwargs
    assert callable(captured_kwargs["host_key_callback"])
    VFSSessionCache.close_all()


def test_vfs_manager_sftp_injects_tofu_host_key_policy(monkeypatch):
    """VFSManager.get_fs for sftp:// must use a client with _ATBHostKeyPolicy set before connect (#117)."""
    import atbcmder.vfs.sftp_fsspec as sftp_fsspec

    VFSManager.reset_instance()
    vm = VFSManager.get_instance()
    calls = []

    class FakeClient:
        def load_host_keys(self, path):
            calls.append("load")

        def set_missing_host_key_policy(self, policy):
            calls.append(("policy", policy.__class__.__name__))

        def connect(self, host, **kw):
            calls.append(("connect", host))

        def open_sftp(self):
            return MagicMock()

        def close(self):
            pass

    monkeypatch.setattr(sftp_fsspec.paramiko, "SSHClient", FakeClient)
    fs, clean_path = vm.get_fs("vfs://sftp://alice@example.com:22/data")
    assert isinstance(fs, sftp_fsspec.ATBSFTPFileSystem)
    assert clean_path == "/data"
    assert ("policy", "_ATBHostKeyPolicy") in calls
    assert calls.index(("policy", "_ATBHostKeyPolicy")) < calls.index(("connect", "example.com"))
    VFSManager.reset_instance()


# ---------------------------------------------------------------------------
# 1.2 Advanced Connection Options Propagation (verify_ssl, passive_mode, timeout, encoding)
# ---------------------------------------------------------------------------

def test_advanced_options_propagated_to_vfs_manager_and_session_cache(monkeypatch):
    """ConnectionConfig verify_ssl, passive_mode, timeout, encoding should be passed to VFSManager & VFSSessionCache."""
    fake_conn = ConnectionConfig(
        label="SelfSignedWebDAV",
        scheme="webdavs",
        host="nas.local",
        port=8443,
        user="admin",
        password="secret",
        verify_ssl=False,
        timeout=45,
    )
    fake_ftp_conn = ConnectionConfig(
        label="LegacyFTP",
        scheme="ftp",
        host="ftp.local",
        port=21,
        user="ftpuser",
        password="pw",
        passive_mode=False,
        encoding="gbk",
        timeout=20,
    )

    monkeypatch.setattr(
        ConnectionManager,
        "list_connections",
        lambda self: [fake_conn, fake_ftp_conn],
    )
    monkeypatch.setattr(
        ConnectionManager,
        "get_password",
        lambda self, lbl: "secret" if lbl == "SelfSignedWebDAV" else "pw",
    )

    vm = VFSManager.get_instance()
    parsed_dav = vm.parse_url("vfs://webdavs://admin@nas.local:8443/files")
    assert parsed_dav["fs_kwargs"].get("verify") is False

    parsed_ftp = vm.parse_url("vfs://ftp://ftpuser@ftp.local:21/pub")
    assert parsed_ftp["fs_kwargs"].get("timeout") == 20
    assert parsed_ftp["fs_kwargs"].get("encoding") == "gbk"

    # Also check VFSSessionCache passes verify_ssl / passive / encoding / timeout to drivers
    created_drivers = []

    def spy_create_driver(url, **kwargs):
        created_drivers.append((url.scheme, kwargs))
        m = MagicMock()
        m.connect.return_value = True
        m.is_connected = True
        return m

    monkeypatch.setattr("atbcmder.vfs.session_cache.create_driver", spy_create_driver)
    VFSSessionCache.close_all()
    VFSSessionCache.get_or_connect("vfs://webdavs://admin@nas.local:8443/files")
    VFSSessionCache.get_or_connect("vfs://ftp://ftpuser@ftp.local:21/pub")

    dav_kw = dict(created_drivers)[("webdavs")]
    assert dav_kw.get("verify_ssl") is False
    assert dav_kw.get("timeout") == 45

    ftp_kw = dict(created_drivers)[("ftp")]
    assert ftp_kw.get("passive") is False
    assert ftp_kw.get("encoding") == "gbk"
    assert ftp_kw.get("timeout") == 20
    VFSSessionCache.close_all()


# ---------------------------------------------------------------------------
# 1.3 Recursive Directory Deletion (BaseNetworkVFS.rmtree, CloudVFSAdapter.rm, VFSDeleteWorker)
# ---------------------------------------------------------------------------

class DummyHierarchyVFS(BaseNetworkVFS):
    def __init__(self):
        super().__init__(VFSURL("sftp", "u", "", "h", 22, "/"))
        self._connected = True
        self.dirs = {"/dir", "/dir/sub"}
        self.files = {"/dir/a.txt", "/dir/sub/b.txt"}

    def connect(self) -> bool:
        return True

    def close(self) -> None:
        pass

    def stat(self, path: str):
        path = path.rstrip("/") or "/"
        if path in self.dirs:
            return RemoteEntry(name=os.path.basename(path), path=path, is_dir=True)
        if path in self.files:
            return RemoteEntry(name=os.path.basename(path), path=path, is_dir=False, size=10)
        return None

    def listdir(self, path: str = ""):
        path = path.rstrip("/")
        res = []
        for d in sorted(self.dirs):
            if os.path.dirname(d) == path and d != path:
                res.append(RemoteEntry(name=os.path.basename(d), path=d, is_dir=True))
        for f in sorted(self.files):
            if os.path.dirname(f) == path:
                res.append(RemoteEntry(name=os.path.basename(f), path=f, is_dir=False, size=10))
        return res

    def download(self, remote_path, local_path, progress_callback=None) -> bool:
        return True

    def upload(self, local_path, remote_path, progress_callback=None) -> bool:
        return True

    def rmdir(self, path: str) -> bool:
        path = path.rstrip("/")
        # Fail if non-empty, just like real FTP/SFTP!
        if any(d.startswith(path + "/") for d in self.dirs) or any(f.startswith(path + "/") for f in self.files):
            self.last_error = "Directory not empty"
            return False
        if path in self.dirs:
            self.dirs.remove(path)
            return True
        return False

    def remove(self, path: str) -> bool:
        if path in self.files:
            self.files.remove(path)
            return True
        self.last_error = "Is a directory or not found"
        return False

    def mkdir(self, path: str) -> bool:
        self.dirs.add(path.rstrip("/"))
        return True

    def rename(self, old_path: str, new_path: str) -> bool:
        return True


def test_rmtree_and_cloud_vfs_adapter_recursive_rm():
    """BaseNetworkVFS.rmtree and CloudVFSAdapter.rm(recursive=True) should delete non-empty directories."""
    drv = DummyHierarchyVFS()
    adapter = CloudVFSAdapter(drv)
    adapter.rm("/dir", recursive=True)
    assert "/dir" not in drv.dirs
    assert not drv.files


def test_vfs_delete_worker_fallback_deletes_non_empty_directory(monkeypatch):
    """VFSDeleteWorker fallback via VFSSessionCache must recursively delete non-empty remote directories."""
    from atbcmder.core.file_ops import VFSDeleteWorker

    drv = DummyHierarchyVFS()

    # Force VFSManager to fail so VFSDeleteWorker uses VFSSessionCache fallback
    monkeypatch.setattr(VFSManager, "get_fs", lambda self, p: (_ for _ in ()).throw(RuntimeError("force fallback")))
    monkeypatch.setattr(VFSSessionCache, "get_or_connect", lambda uri: drv)

    worker = VFSDeleteWorker(["vfs://sftp://u@h:22/dir"])
    results = []
    worker.finished.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()

    assert results == [(True, results[0][1])]
    assert "/dir" not in drv.dirs
    assert not drv.files


# ---------------------------------------------------------------------------
# 1.4 NetworkPasswordDialog Username Rewrite in Credentials Helper
# ---------------------------------------------------------------------------

def test_resolve_or_prompt_network_credentials_rewrites_uri_when_username_entered(monkeypatch):
    """When user enters/modifies username in NetworkPasswordDialog, returned target_uri must include new username."""
    from atbcmder.ui.network_credentials_helper import resolve_or_prompt_network_credentials

    monkeypatch.setattr("atbcmder.ui.network_credentials_helper._resolve_password", lambda *a, **kw: "")
    monkeypatch.setattr(ConnectionManager, "list_connections", lambda self: [])

    class FakePwdDialog:
        def __init__(self, **kwargs):
            pass

        def exec(self):
            return 1

        def password(self):
            return "s3cr3t"

        def username(self):
            return "bob"

        def save_password(self):
            return False

    monkeypatch.setattr("atbcmder.ui.network_credentials_helper.NetworkPasswordDialog", FakePwdDialog)
    VFSSessionCache.close_all()

    proceed, target_uri = resolve_or_prompt_network_credentials(None, "vfs://sftp://192.168.1.10:22/share")
    assert proceed is True
    assert "bob@192.168.1.10" in target_uri
    # Also ensure the temp password is registered under bob's key
    url_obj = parse_vfs_url(target_uri)
    key = VFSSessionCache._get_key(url_obj)
    assert VFSSessionCache.get_temp_password(key) == "s3cr3t"


# ---------------------------------------------------------------------------
# 1.5 FilePanel.cmd_EditNew on VFS Path
# ---------------------------------------------------------------------------

def test_file_panel_cmd_edit_new_on_vfs_creates_remote_file(monkeypatch, qapp, tmp_path):
    """FilePanel.cmd_EditNew on a vfs:// path should create the empty file via VFSManager instead of local open()."""
    from atbcmder.ui.file_panel import FilePanel

    panel = FilePanel(str(tmp_path), side="left")
    model = panel.current_model()
    model._path = "vfs://sftp://alice@host:22/remote/dir"

    monkeypatch.setattr("PySide6.QtWidgets.QInputDialog.getText", lambda *a, **kw: ("newfile.txt", True))

    mock_fs = MagicMock()
    mock_fs.isdir.return_value = False
    mock_fs.exists.return_value = False
    mock_file = MagicMock()
    mock_fs.open.return_value.__enter__.return_value = mock_file

    vm = VFSManager.get_instance()
    monkeypatch.setattr(vm, "get_fs", lambda uri: (mock_fs, "/remote/dir/newfile.txt"))
    monkeypatch.setattr(model, "refresh", lambda: None)
    monkeypatch.setattr(model, "request_focus", lambda name: None)

    panel.cmd_EditNew()
    mock_fs.open.assert_called_once_with("/remote/dir/newfile.txt", "wb")
