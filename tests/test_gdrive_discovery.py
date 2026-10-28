"""Google Drive discovery recovery through the real SDK with controlled HTTP."""

from __future__ import annotations

import gettext
import json
from pathlib import Path
from unittest.mock import Mock

import httplib2
import pytest
from google.oauth2.credentials import Credentials
from googleapiclient import discovery_cache
from googleapiclient.errors import UnknownApiNameOrVersion

from atbcmder.core.i18n import set_language
from atbcmder.vfs import gdrive_vfs
from atbcmder.vfs.base_network import VFSURL
from atbcmder.vfs.cloud_auth import VFSAuthExpiredError


@pytest.fixture
def drive_http(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Replace only external HTTP and token storage, preserving SDK behavior."""
    doc = discovery_cache.get_static_doc("drive", "v3")
    assert doc
    state = {"requests": [], "discovery_error": None, "api_status": 200}

    def request(http: httplib2.Http, uri: str, method: str = "GET", **kwargs: object) -> tuple:
        state["requests"].append(uri)
        if "/discovery/" in uri:
            if state["discovery_error"]:
                raise state["discovery_error"]
            content = doc
            status = 200
        elif "/about" in uri:
            content = json.dumps({"storageQuota": {"limit": "100", "usage": "30"}})
            status = state["api_status"]
            if status != 200:
                content = json.dumps({"error": {"code": status, "message": "Unauthorized"}})
        elif "/files" in uri:
            content = json.dumps({"files": [{"id": "file1", "name": "notes.txt", "mimeType": "text/plain", "size": "12"}]})
            status = 200
        elif "oauth2.googleapis.com/token" in uri:
            content = json.dumps({"error": "invalid_grant", "error_description": "Token has been revoked"})
            status = 400
        else:
            raise AssertionError(f"Unexpected HTTP request: {uri}")
        return httplib2.Response({"status": str(status), "content-type": "application/json"}), content.encode()

    monkeypatch.setattr(httplib2.Http, "request", request)
    monkeypatch.setattr(gdrive_vfs.CloudAuthManager, "load_tokens", lambda *args: "offline-refresh")
    monkeypatch.setattr(gdrive_vfs, "Credentials", lambda **kwargs: Credentials(token="offline-access", **{k: v for k, v in kwargs.items() if k != "token"}))
    return state


def new_drive() -> gdrive_vfs.GDriveVFS:
    return gdrive_vfs.GDriveVFS(
        VFSURL(scheme="gdrive", user="offline@example.invalid", password="", host="", port=0, path="/"),
        custom_client_id="offline-client", custom_client_secret="offline-secret",
    )


def test_bundled_discovery_needs_no_discovery_http(drive_http: dict) -> None:
    drive = new_drive()
    try:
        assert drive.connect()
        assert drive.get_disk_usage() == (100, 30, 70)
        assert [entry.name for entry in drive.listdir("/")] == ["notes.txt"]
        assert not any("/discovery/" in uri for uri in drive_http["requests"])
    finally:
        drive.close()


def test_missing_static_doc_recovers_and_lists(drive_http: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery_cache, "get_static_doc", lambda *args: None)
    drive = new_drive()
    try:
        assert drive.connect()
        assert drive.is_connected
        assert drive.get_disk_usage() == (100, 30, 70)
        assert [entry.name for entry in drive.listdir("/")] == ["notes.txt"]
        assert sum("/discovery/" in uri for uri in drive_http["requests"]) == 1
    finally:
        drive.close()


def test_online_discovery_failure_is_actionable_and_clears_state(drive_http: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery_cache, "get_static_doc", lambda *args: None)
    drive_http["discovery_error"] = OSError("private-refresh-token")
    drive = new_drive()
    assert not drive.connect()
    assert not drive.is_connected
    assert drive._service is None
    assert "network connection" in drive.last_error
    assert "reinstall" in drive.last_error
    assert "private-refresh-token" not in drive.last_error
    assert sum("/discovery/" in uri for uri in drive_http["requests"]) == 1


def test_fallback_preserves_authorization_expired(drive_http: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery_cache, "get_static_doc", lambda *args: None)
    drive_http["api_status"] = 401
    drive = new_drive()
    with pytest.raises(VFSAuthExpiredError):
        drive.connect()
    assert not drive.is_connected
    assert drive._service is None


def test_other_build_errors_do_not_trigger_discovery_retry(drive_http: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    build = Mock(side_effect=ValueError("invalid client configuration"))
    monkeypatch.setattr(gdrive_vfs, "build", build)
    drive = new_drive()
    assert not drive.connect()
    assert build.call_count == 1
    assert not drive_http["requests"]


def test_fallback_repeated_unknown_api_stops(drive_http: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    build = Mock(side_effect=UnknownApiNameOrVersion("name: drive version: v3"))
    monkeypatch.setattr(gdrive_vfs, "build", build)
    drive = new_drive()
    assert not drive.connect()
    assert build.call_count == 2
    assert "name: drive" not in drive.last_error


def test_reconnect_clears_old_service_and_error(drive_http: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    drive = new_drive()
    assert drive.connect()
    old_service = drive._service
    close = Mock(wraps=old_service.close)
    monkeypatch.setattr(old_service, "close", close)
    drive._path_cache["/old"] = "old-id"
    drive.last_error = "old failure"
    assert drive.connect()
    assert drive.last_error == ""
    assert "/old" not in drive._path_cache
    close.assert_called_once()
    drive.close()


def test_reconnect_failure_cannot_reuse_old_service(drive_http: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    drive = new_drive()
    assert drive.connect()
    monkeypatch.setattr(discovery_cache, "get_static_doc", lambda *args: None)
    drive_http["discovery_error"] = OSError("offline")
    assert not drive.connect()
    assert not drive.is_connected
    assert drive._service is None
    assert drive.get_disk_usage() == (0, 0, 0)


def test_missing_sdk_offers_installed_app_guidance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gdrive_vfs, "HAS_GOOGLE_API", False)
    drive = new_drive()
    assert not drive.connect()
    assert "reinstall" in drive.last_error
    assert "pip install" not in drive.last_error


@pytest.mark.parametrize("catalog", sorted(Path("src/atbcmder/locale").glob("*/LC_MESSAGES/atbcmder.mo")), ids=lambda path: path.parent.parent.name)
def test_drive_guidance_localized_in_every_catalog(catalog: Path) -> None:
    with catalog.open("rb") as source:
        translations = gettext.GNUTranslations(source)
    for message in (
        "Google Drive support is unavailable in this installation. Please update or reinstall ATBCmder.",
        "Google Drive service information could not be loaded. Check your network connection, or update or reinstall ATBCmder.",
        "Could not connect to Google Drive. Please check your network connection and try again.",
    ):
        assert translations.gettext(message) != message


def test_discovery_failure_uses_current_language(drive_http: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery_cache, "get_static_doc", lambda *args: None)
    drive_http["discovery_error"] = OSError("offline")
    drive = new_drive()
    set_language("zh_CN")
    assert not drive.connect()
    assert drive.last_error == "无法加载 Google 云端硬盘的服务信息。请检查网络连接，或更新、重新安装 ATBCmder。"
    set_language("en")
    assert not drive.connect()
    assert "network connection" in drive.last_error

