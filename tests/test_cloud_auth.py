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
