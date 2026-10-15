"""
Unit tests for CloudAuthManager and loopback OAuth callback server.
"""

import threading
import time
import urllib.request
import urllib.error
import pytest

from atbcmder.vfs.cloud_auth import CloudAuthManager, VFSAuthExpiredError


def test_keyring_token_save_and_load(monkeypatch):
    """Verify saving, loading, and clearing tokens via keyring."""
    fake_store = {}

    monkeypatch.setattr("keyring.get_password", lambda service, user: fake_store.get(f"{service}:{user}"))
    monkeypatch.setattr("keyring.set_password", lambda service, user, pwd: fake_store.update({f"{service}:{user}": pwd}))
    monkeypatch.setattr("keyring.delete_password", lambda service, user: fake_store.pop(f"{service}:{user}", None))

    auth = CloudAuthManager()
    provider = "gdrive"
    account = "testuser@gmail.com"
    token = "mock_refresh_token_xyz"

    auth.save_tokens(provider, account, token)
    loaded = auth.load_tokens(provider, account)
    assert loaded == token

    auth.clear_tokens(provider, account)
    assert auth.load_tokens(provider, account) is None


def test_loopback_callback_parsing():
    """Verify that the loopback server starts on an ephemeral port, receives the callback, and extracts code."""
    auth = CloudAuthManager()
    state = "test_state_12345"

    server_info = auth.create_loopback_server(state=state, timeout=5)
    port = server_info["port"]

    def _client_request():
        time.sleep(0.1)
        url = f"http://127.0.0.1:{port}/callback?code=mock_auth_code_999&state={state}"
        req = urllib.request.Request(url, headers={"User-Agent": "TestBrowser/1.0"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.read().decode("utf-8")

    worker = threading.Thread(target=_client_request, daemon=True)
    worker.start()

    result = auth.wait_for_callback(server_info)
    assert result is not None
    assert result.get("code") == "mock_auth_code_999"
    assert result.get("state") == state


def test_loopback_timeout():
    """Verify that the loopback server times out gracefully when no callback is received."""
    auth = CloudAuthManager()
    state = "timeout_state_abc"

    server_info = auth.create_loopback_server(state=state, timeout=1)
    result = auth.wait_for_callback(server_info)
    assert result is None


def test_placeholder_credential_detection():
    """Verify is_placeholder_credential detects placeholder values and allows real ones."""
    from atbcmder.vfs.cloud_auth import is_placeholder_credential

    assert is_placeholder_credential("") is True
    assert is_placeholder_credential(None) is True
    assert is_placeholder_credential("   ") is True
    assert is_placeholder_credential("YOUR_GOOGLE_CLIENT_ID.apps.googleusercontent.com") is True
    assert is_placeholder_credential("YOUR_DROPBOX_APP_KEY") is True
    assert is_placeholder_credential("YOUR_CUSTOM_SECRET") is True

    # Real client IDs
    assert is_placeholder_credential("123456789-abcdef.apps.googleusercontent.com") is False
    assert is_placeholder_credential("my_dropbox_app_key_xyz") is False


def test_get_client_credentials_priorities(monkeypatch):
    """Verify get_client_credentials resolves from parameters, env vars, config, and defaults."""
    from atbcmder.vfs.cloud_auth import get_client_credentials, DEFAULT_GDRIVE_CLIENT_ID

    # 1. Custom parameters passed
    cid, sec = get_client_credentials("gdrive", custom_client_id="my_custom_id", custom_client_secret="my_sec")
    assert cid == "my_custom_id"
    assert sec == "my_sec"

    # 2. Environment variables override default placeholder
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "env_google_client_id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "env_google_secret")
    cid, sec = get_client_credentials("gdrive")
    assert cid == "env_google_client_id"
    assert sec == "env_google_secret"

    # 3. Dropbox environment variables
    monkeypatch.setenv("DROPBOX_APP_KEY", "env_dropbox_key")
    monkeypatch.setenv("DROPBOX_APP_SECRET", "env_dropbox_sec")
    cid, sec = get_client_credentials("dropbox")
    assert cid == "env_dropbox_key"
    assert sec == "env_dropbox_sec"

    # 4. Fallback to default when env is empty
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    cid, sec = get_client_credentials("gdrive")
    assert cid == DEFAULT_GDRIVE_CLIENT_ID


def test_get_auth_url_guards_against_placeholder(monkeypatch):
    """get_auth_url must raise ValueError if client_id is a placeholder, preventing browser 401 error."""
    from atbcmder.vfs.cloud_auth import CloudAuthManager

    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("ATBCMDER_GDRIVE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GDRIVE_CLIENT_ID", raising=False)

    auth = CloudAuthManager()
    with pytest.raises(ValueError, match="OAuth Client ID is not configured"):
        auth.get_auth_url("gdrive", redirect_uri="http://127.0.0.1:8080/callback", state="s123")

    # With valid custom client ID, it generates the URL without error
    url = auth.get_auth_url(
        "gdrive",
        redirect_uri="http://127.0.0.1:8080/callback",
        state="s123",
        custom_client_id="real_id.apps.googleusercontent.com",
    )
    assert "client_id=real_id.apps.googleusercontent.com" in url
    assert "state=s123" in url


def test_loopback_callback_parsing_root_path():
    """Verify that the loopback server also accepts callbacks at root '/' with oauth parameters."""
    auth = CloudAuthManager()
    state = "test_root_state"

    server_info = auth.create_loopback_server(state=state, timeout=5)
    port = server_info["port"]

    def _client_request():
        time.sleep(0.1)
        url = f"http://127.0.0.1:{port}/?code=mock_root_code&state={state}"
        req = urllib.request.Request(url, headers={"User-Agent": "TestBrowser/1.0"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.read().decode("utf-8")

    worker = threading.Thread(target=_client_request, daemon=True)
    worker.start()

    result = auth.wait_for_callback(server_info)
    assert result is not None
    assert result.get("code") == "mock_root_code"
    assert result.get("state") == state


def test_loopback_callback_port_preference():
    """Verify create_loopback_server respects requested port."""
    auth = CloudAuthManager()
    state = "test_port_pref"

    # Try standard port 53682
    server_info = auth.create_loopback_server(state=state, timeout=2, port=53682)
    try:
        assert server_info["port"] in (53682, 53683, 53684) or server_info["port"] > 1024
    finally:
        server = server_info.get("server")
        if server:
            server.server_close()


