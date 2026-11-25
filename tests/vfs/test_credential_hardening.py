"""Regression tests for issue #120: credential hardening.

Covers PBKDF2 iteration clamping and plaintext-export consent in credential
backups, keyring-backed LLM API keys (with XML migration and failure
fallbacks), and the OAuth loopback callback (HTML escaping, state-gated
errors, PKCE).
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from atbcmder.core import credential_backup as cb
from atbcmder.core import llm_config as llm_mod
from atbcmder.core.llm_config import LlmConfig
from atbcmder.vfs import cloud_auth as ca
from atbcmder.vfs.cloud_auth import CloudAuthManager


# ---------------------------------------------------------------------------
# Credential backup
# ---------------------------------------------------------------------------

@pytest.fixture
def fake_credential_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.vfs.connection_manager import ConnectionManager

    monkeypatch.setattr(ConnectionManager, "_load_all_passwords", lambda self, *a, **k: {"conn": "pw"})
    monkeypatch.setattr(CloudAuthManager, "_load_all_tokens", classmethod(lambda cls, *a, **k: {"t": "rt"}))


def _encrypted_payload(iterations: Any) -> dict[str, Any]:
    return {
        "version": 1,
        "encrypted": True,
        "kdf": "PBKDF2HMAC-SHA256",
        "salt": "00" * 16,
        "iterations": iterations,
        "nonce": "00" * 12,
        "ciphertext": "00" * 32,
    }


@pytest.mark.parametrize("iterations", [10**12, 2_000_001, 0, -5, 9_999, "abc", True, 1.5, None])
def test_out_of_range_iterations_rejected_without_deriving(iterations: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_a: Any, **_k: Any) -> None:
        raise AssertionError("key derivation must not run for an invalid iteration count")

    monkeypatch.setattr(cb, "PBKDF2HMAC", _boom)
    start = time.monotonic()
    with pytest.raises(ValueError):
        cb.decode_credentials(_encrypted_payload(iterations), "secret-pass")
    assert time.monotonic() - start < 1.0


def test_valid_iterations_round_trip(fake_credential_sources: None) -> None:
    payload = cb.export_credentials("secret-pass")
    assert cb.MIN_KDF_ITERATIONS <= payload["iterations"] <= cb.MAX_KDF_ITERATIONS
    pwds, tokens = cb.decode_credentials(payload, "secret-pass")
    assert pwds == {"conn": "pw"}
    assert tokens == {"t": "rt"}


def test_missing_iterations_uses_default(fake_credential_sources: None) -> None:
    payload = cb.export_credentials("secret-pass")
    del payload["iterations"]
    pwds, _ = cb.decode_credentials(payload, "secret-pass")
    assert pwds == {"conn": "pw"}


def test_plaintext_export_requires_explicit_consent(fake_credential_sources: None) -> None:
    with pytest.raises(ValueError):
        cb.export_credentials(None)
    with pytest.raises(ValueError):
        cb.export_credentials("")


def test_plaintext_export_with_consent(fake_credential_sources: None) -> None:
    payload = cb.export_credentials(None, allow_plaintext=True)
    assert payload["encrypted"] is False
    assert payload["passwords"] == {"conn": "pw"}


def test_zip_export_threads_plaintext_consent(fake_credential_sources: None, tmp_path: Path) -> None:
    import zipfile

    from atbcmder.core.config import Config

    cfg = Config()
    with pytest.raises(ValueError):
        cfg.export_all_to_zip(tmp_path / "a.zip", include_credentials=True)
    cfg.export_all_to_zip(tmp_path / "b.zip", include_credentials=True, allow_plaintext_credentials=True)
    with zipfile.ZipFile(tmp_path / "b.zip") as zf:
        assert json.loads(zf.read("credentials.json"))["encrypted"] is False


# ---------------------------------------------------------------------------
# LLM API keys in the keyring
# ---------------------------------------------------------------------------

class _FakeKeyring:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}
        self.fail_get = False
        self.fail_set = False
        self.set_calls = 0

    def get_password(self, service: str, user: str) -> str | None:
        if self.fail_get:
            raise RuntimeError("keychain locked")
        return self.store.get((service, user))

    def set_password(self, service: str, user: str, value: str) -> None:
        if self.fail_set:
            raise RuntimeError("keychain denied")
        self.set_calls += 1
        self.store[(service, user)] = value

    def delete_password(self, service: str, user: str) -> None:
        self.store.pop((service, user), None)

    def blob(self) -> dict[str, str]:
        raw = self.store.get((llm_mod.KEYRING_SERVICE, llm_mod.KEYRING_USER))
        return json.loads(raw) if raw else {}


@pytest.fixture
def fake_keyring(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _FakeKeyring:
    fk = _FakeKeyring()
    monkeypatch.setattr(llm_mod, "_keyring", lambda: fk)
    monkeypatch.setattr(llm_mod, "config_directory", lambda: tmp_path)
    LlmConfig._reset_instance()
    yield fk
    LlmConfig._reset_instance()


def _xml_keys(path: Path) -> dict[str, str]:
    root = ET.parse(path).getroot()
    return {el.tag: el.get("Value", "") for el in root.iter() if el.tag.endswith("_api_key")}


def test_save_moves_keys_to_keyring(fake_keyring: _FakeKeyring, tmp_path: Path) -> None:
    cfg = LlmConfig()
    cfg.set("openai_api_key", "sk-secret")
    cfg.save()

    assert fake_keyring.blob() == {"openai_api_key": "sk-secret"}
    assert all(v == "" for v in _xml_keys(tmp_path / "atbllm.xml").values())
    assert "sk-secret" not in (tmp_path / "atbllm.xml").read_text(encoding="utf-8")

    LlmConfig._reset_instance()
    assert LlmConfig().get("openai_api_key") == "sk-secret"


def test_legacy_plaintext_keys_migrate(fake_keyring: _FakeKeyring, tmp_path: Path) -> None:
    (tmp_path / "atbllm.xml").write_text(
        "<?xml version='1.0' encoding='utf-8'?><CONFIG>"
        "<provider Value=\"groq\" /><groq_api_key Value=\"gsk-legacy\" />"
        "</CONFIG>",
        encoding="utf-8",
    )
    fake_keyring.store[(llm_mod.KEYRING_SERVICE, llm_mod.KEYRING_USER)] = json.dumps({"openai_api_key": "sk-old"})

    cfg = LlmConfig()
    assert cfg.get("groq_api_key") == "gsk-legacy"
    assert cfg.get("openai_api_key") == "sk-old"
    assert cfg.get("provider") == "groq"
    assert fake_keyring.blob() == {"openai_api_key": "sk-old", "groq_api_key": "gsk-legacy"}
    assert "gsk-legacy" not in (tmp_path / "atbllm.xml").read_text(encoding="utf-8")


def test_keyring_write_failure_keeps_keys_in_xml(fake_keyring: _FakeKeyring, tmp_path: Path) -> None:
    fake_keyring.fail_set = True
    cfg = LlmConfig()
    cfg.set("deepseek_api_key", "ds-key")
    cfg.save()

    assert _xml_keys(tmp_path / "atbllm.xml")["deepseek_api_key"] == "ds-key"
    LlmConfig._reset_instance()
    assert LlmConfig().get("deepseek_api_key") == "ds-key"


def test_keyring_read_failure_never_wipes_stored_keys(fake_keyring: _FakeKeyring) -> None:
    fake_keyring.store[(llm_mod.KEYRING_SERVICE, llm_mod.KEYRING_USER)] = json.dumps({"openai_api_key": "sk-keep"})
    fake_keyring.fail_get = True
    cfg = LlmConfig()
    assert cfg.get("openai_api_key") == ""
    cfg.set("provider", "openai")
    cfg.save()
    assert fake_keyring.set_calls == 0
    assert fake_keyring.blob() == {"openai_api_key": "sk-keep"}

    # Once the keychain is reachable again, a later save keeps the stored key.
    fake_keyring.fail_get = False
    cfg.set("gemini_api_key", "g-new")
    cfg.save()
    assert fake_keyring.blob() == {"openai_api_key": "sk-keep", "gemini_api_key": "g-new"}
    assert cfg.get("openai_api_key") == "sk-keep"


def test_clearing_a_key_removes_it(fake_keyring: _FakeKeyring) -> None:
    cfg = LlmConfig()
    cfg.set("openai_api_key", "sk-1")
    cfg.save()
    cfg.set("openai_api_key", "")
    cfg.save()
    assert fake_keyring.blob() == {}


def test_clearing_keys_when_delete_fails_overwrites_blob(fake_keyring: _FakeKeyring, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = LlmConfig()
    cfg.set("openai_api_key", "sk-1")
    cfg.save()

    def _deny(*_a: Any) -> None:
        raise RuntimeError("delete denied")

    monkeypatch.setattr(fake_keyring, "delete_password", _deny)
    cfg.set("openai_api_key", "")
    cfg.save()
    assert fake_keyring.blob() == {}
    LlmConfig._reset_instance()
    assert LlmConfig().get("openai_api_key") == ""


def test_unchanged_keys_do_not_rewrite_keyring(fake_keyring: _FakeKeyring) -> None:
    cfg = LlmConfig()
    cfg.save()
    assert fake_keyring.set_calls == 0
    cfg.set("openai_api_key", "sk-1")
    cfg.save()
    cfg.set("provider", "openai")
    cfg.save()
    assert fake_keyring.set_calls == 1


def test_config_backup_excludes_llm_keys(fake_keyring: _FakeKeyring, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import zipfile

    from atbcmder.core.config import Config

    cfg = LlmConfig()
    cfg.set("openai_api_key", "sk-zip-secret")
    cfg.save()
    Config().export_all_to_zip(tmp_path / "backup.zip")
    with zipfile.ZipFile(tmp_path / "backup.zip") as zf:
        for name in zf.namelist():
            assert b"sk-zip-secret" not in zf.read(name)


# ---------------------------------------------------------------------------
# OAuth loopback callback
# ---------------------------------------------------------------------------

def _get(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as ex:
        return ex.code, ex.read().decode("utf-8")


def _run_flow(auth: CloudAuthManager, state: str, queries: list[str], timeout: float = 3) -> tuple[Any, list[tuple[int, str]]]:
    info = auth.create_loopback_server(state=state, timeout=int(timeout))
    port = info["port"]
    responses: list[tuple[int, str]] = []

    def _client() -> None:
        time.sleep(0.1)
        for q in queries:
            responses.append(_get(f"http://127.0.0.1:{port}/callback?{q}"))

    t = threading.Thread(target=_client, daemon=True)
    t.start()
    result = auth.wait_for_callback(info)
    t.join(timeout=3)
    return result, responses


def test_callback_error_is_html_escaped() -> None:
    state = "s-escape"
    payload = "<script>alert(1)</script>"
    result, responses = _run_flow(
        CloudAuthManager(), state, [urllib.parse.urlencode({"error": payload, "state": state})]
    )
    status, body = responses[0]
    assert status == 400
    assert "<script>" not in body
    assert "&lt;script&gt;" in body
    assert result is not None and result.get("error") == payload


def test_mismatched_state_requests_do_not_end_flow() -> None:
    state = "s-good"
    result, responses = _run_flow(
        CloudAuthManager(),
        state,
        [
            urllib.parse.urlencode({"error": "access_denied", "state": "evil"}),
            urllib.parse.urlencode({"error": "access_denied"}),
            urllib.parse.urlencode({"code": "attacker", "state": "evil"}),
            urllib.parse.urlencode({"code": "real-code", "state": state}),
        ],
    )
    assert [r[0] for r in responses] == [400, 400, 400, 200]
    assert result is not None
    assert result.get("code") == "real-code"
    assert "error" not in result


def test_pkce_pair_is_s256() -> None:
    verifier, challenge = ca.generate_pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    assert challenge == expected
    assert ca.generate_pkce_pair()[0] != verifier


@pytest.mark.parametrize("provider", ["gdrive", "dropbox"])
def test_auth_url_carries_pkce_challenge(provider: str) -> None:
    url = CloudAuthManager().get_auth_url(
        provider, "http://127.0.0.1:1/callback", "st", custom_client_id="cid", custom_client_secret="sec",
        code_challenge="CHAL",
    )
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["code_challenge"] == ["CHAL"]
    assert q["code_challenge_method"] == ["S256"]


def test_auth_url_without_challenge_omits_pkce() -> None:
    url = CloudAuthManager().get_auth_url(
        "dropbox", "http://127.0.0.1:1/callback", "st", custom_client_id="cid", custom_client_secret="sec",
    )
    assert "code_challenge" not in url


def test_dropbox_exchange_sends_code_verifier(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    sent: dict[str, Any] = {}

    class _Resp:
        def __enter__(self) -> "_Resp":
            return self

        def __exit__(self, *a: Any) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"access_token": "at", "refresh_token": "rt", "account_id": "acc"}).encode()

    def _urlopen(req: Any, timeout: float = 0) -> _Resp:
        sent.update(urllib.parse.parse_qs(req.data.decode()))
        return _Resp()

    fake_dropbox = types.ModuleType("dropbox")

    class _Dbx:
        def __init__(self, *_a: Any) -> None:
            pass

        def users_get_current_account(self) -> Any:
            raise RuntimeError("offline")

    fake_dropbox.Dropbox = _Dbx  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "dropbox", fake_dropbox)
    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)

    tokens = CloudAuthManager().exchange_code(
        "dropbox", "the-code", "http://127.0.0.1:1/callback",
        custom_client_id="cid", custom_client_secret="sec", code_verifier="VERIFIER",
    )
    assert tokens["refresh_token"] == "rt"
    assert sent["code_verifier"] == ["VERIFIER"]
