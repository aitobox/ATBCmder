# tests/test_network_credentials_helper.py
import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtWidgets import QApplication
from atbcmder.ui.network_credentials_helper import resolve_or_prompt_network_credentials
from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
from atbcmder.vfs.session_cache import VFSSessionCache

@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])

@pytest.fixture(autouse=True)
def clean_session_cache():
    VFSSessionCache._temp_passwords.clear()
    yield
    VFSSessionCache._temp_passwords.clear()

def test_resolve_credentials_skips_non_network_uri(qapp):
    proceed, uri = resolve_or_prompt_network_credentials(None, "/local/path")
    assert proceed is True
    assert uri == "/local/path"

def test_resolve_credentials_skips_cloud_and_archive(qapp):
    proceed, uri = resolve_or_prompt_network_credentials(None, "vfs://gdrive://account@domain.com/")
    assert proceed is True
    assert uri == "vfs://gdrive://account@domain.com/"

    proceed, uri = resolve_or_prompt_network_credentials(None, "vfs:///path/to/archive.zip/")
    assert proceed is True
    assert uri == "vfs:///path/to/archive.zip/"

def test_resolve_credentials_uses_cached_password(qapp):
    uri = "vfs://sftp://user@server.com:22/"
    VFSSessionCache.register_temp_password(uri, "cached_pass")
    try:
        proceed, target_uri = resolve_or_prompt_network_credentials(None, uri)
        assert proceed is True
        assert target_uri == uri
    finally:
        VFSSessionCache._temp_passwords.clear()

def test_resolve_credentials_prompts_and_caches_on_accept(qapp, monkeypatch):
    uri = "vfs://sftp://testuser@server.com:22/"
    cm = ConnectionManager()
    conn = ConnectionConfig(label="MyServer", scheme="sftp", host="server.com", user="testuser", port=22, save_password=False)
    cm.add_connection(conn)

    with patch("atbcmder.ui.network_credentials_helper.NetworkPasswordDialog") as mock_dlg_cls:
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = 1
        mock_dlg.password.return_value = "inputted_pwd"
        mock_dlg.save_password.return_value = False
        mock_dlg_cls.return_value = mock_dlg

        proceed, target_uri = resolve_or_prompt_network_credentials(None, uri, conn_manager=cm)
        assert proceed is True
        assert VFSSessionCache.get_temp_password("sftp://testuser@server.com:22") == "inputted_pwd"

def test_resolve_credentials_returns_false_on_cancel(qapp):
    uri = "vfs://sftp://testuser@server.com:22/"
    with patch("atbcmder.ui.network_credentials_helper.NetworkPasswordDialog") as mock_dlg_cls:
        mock_dlg = MagicMock()
        mock_dlg.exec.return_value = 0
        mock_dlg_cls.return_value = mock_dlg

        proceed, target_uri = resolve_or_prompt_network_credentials(None, uri)
        assert proceed is False
        assert target_uri == ""
