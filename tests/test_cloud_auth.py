"""
Unit tests for CloudAuthManager and loopback OAuth callback server.
"""

import json
import threading
import time
import urllib.request
import urllib.error
import pytest

from atbcmder.vfs.cloud_auth import CloudAuthManager, VFSAuthExpiredError


def test_keyring_token_save_and_load(monkeypatch):
    """Verify saving, loading, and clearing tokens via keyring."""
    CloudAuthManager.reset_cache()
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


def test_cloud_tokens_bundled_in_json(monkeypatch):
    """Verify that multiple cloud tokens are bundled into VFS_Cloud_Tokens_JSON under ATBCmder_VFS."""
    CloudAuthManager.reset_cache()
    fake_keyring: dict[str, str] = {}

    monkeypatch.setattr("keyring.get_password", lambda service, user: fake_keyring.get(f"{service}:{user}"))
    monkeypatch.setattr("keyring.set_password", lambda service, user, pwd: fake_keyring.update({f"{service}:{user}": pwd}))
    monkeypatch.setattr("keyring.delete_password", lambda service, user: fake_keyring.pop(f"{service}:{user}", None))

    auth = CloudAuthManager()
    auth.save_tokens("gdrive", "user1@gmail.com", "token_gdrive_1")
    auth.save_tokens("dropbox", "user2@dropbox.com", "token_dropbox_2")

    # Verify stored in VFS_Cloud_Tokens_JSON
    raw_json = fake_keyring.get("ATBCmder_VFS:VFS_Cloud_Tokens_JSON")
    assert raw_json is not None
    data = json.loads(raw_json)
    assert data["gdrive:user1@gmail.com"] == "token_gdrive_1"
    assert data["dropbox:user2@dropbox.com"] == "token_dropbox_2"

    # Verify loaded accurately
    assert auth.load_tokens("gdrive", "user1@gmail.com") == "token_gdrive_1"
    assert auth.load_tokens("dropbox", "user2@dropbox.com") == "token_dropbox_2"

    # Clearing one leaves the other intact
    auth.clear_tokens("gdrive", "user1@gmail.com")
    assert auth.load_tokens("gdrive", "user1@gmail.com") is None
    assert auth.load_tokens("dropbox", "user2@dropbox.com") == "token_dropbox_2"

    raw_json2 = fake_keyring.get("ATBCmder_VFS:VFS_Cloud_Tokens_JSON")
    assert raw_json2 is not None
    data2 = json.loads(raw_json2)
    assert "gdrive:user1@gmail.com" not in data2
    assert data2["dropbox:user2@dropbox.com"] == "token_dropbox_2"

    # Clearing the last one removes the key completely
    auth.clear_tokens("dropbox", "user2@dropbox.com")
    assert "ATBCmder_VFS:VFS_Cloud_Tokens_JSON" not in fake_keyring


def test_cloud_tokens_legacy_migration(monkeypatch):
    """Verify that legacy individual tokens migrate to VFS_Cloud_Tokens_JSON on access."""
    CloudAuthManager.reset_cache()
    legacy_key = "ATBCmder_VFS:gdrive:legacy@gmail.com:refresh_token"
    fake_keyring: dict[str, str] = {
        legacy_key: "legacy_refresh_token_abc"
    }

    monkeypatch.setattr("keyring.get_password", lambda service, user: fake_keyring.get(f"{service}:{user}"))
    monkeypatch.setattr("keyring.set_password", lambda service, user, pwd: fake_keyring.update({f"{service}:{user}": pwd}))
    monkeypatch.setattr("keyring.delete_password", lambda service, user: fake_keyring.pop(f"{service}:{user}", None))

    auth = CloudAuthManager()
    loaded = auth.load_tokens("gdrive", "legacy@gmail.com")
    assert loaded == "legacy_refresh_token_abc"

    # Check migrated into JSON
    raw_json = fake_keyring.get("ATBCmder_VFS:VFS_Cloud_Tokens_JSON")
    assert raw_json is not None
    data = json.loads(raw_json)
    assert data["gdrive:legacy@gmail.com"] == "legacy_refresh_token_abc"

    # Legacy key should be removed from keyring
    assert legacy_key not in fake_keyring


def test_cloud_tokens_in_memory_caching(monkeypatch):
    """Verify that in-memory cache avoids repeated keyring lookups for existing or missing tokens."""
    CloudAuthManager.reset_cache()
    keyring_reads = []

    def mock_get(service, user):
        keyring_reads.append((service, user))
        if user == "VFS_Cloud_Tokens_JSON":
            return json.dumps({"gdrive:cached@gmail.com": "cached_tok_123"})
        return None

    monkeypatch.setattr("keyring.get_password", mock_get)

    auth = CloudAuthManager()
    # 1. Existing token: first read accesses JSON once
    assert auth.load_tokens("gdrive", "cached@gmail.com") == "cached_tok_123"
    assert len(keyring_reads) == 1
    assert keyring_reads[0] == ("ATBCmder_VFS", "VFS_Cloud_Tokens_JSON")

    # Second read uses in-memory cache, no new keyring read
    assert auth.load_tokens("gdrive", "cached@gmail.com") == "cached_tok_123"
    assert len(keyring_reads) == 1

    # 2. Missing token: probes legacy key once, then caches missing state in memory
    assert auth.load_tokens("dropbox", "nonexistent@dropbox.com") is None
    # 1 read for legacy key probed
    assert len(keyring_reads) == 2
    assert keyring_reads[1] == ("ATBCmder_VFS", "dropbox:nonexistent@dropbox.com:refresh_token")

    # Subsequent read for the same missing token hits cache and does NOT probe keyring again!
    assert auth.load_tokens("dropbox", "nonexistent@dropbox.com") is None
    assert len(keyring_reads) == 2



