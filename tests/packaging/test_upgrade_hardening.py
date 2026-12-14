"""Issue #116: updater must verify TLS, bound/verify downloads and install atomically."""
import hashlib
import io
import os
import ssl
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.core import upgrade_manager as um


class _Resp(io.BytesIO):
    def __init__(self, data: bytes, length: int | None = None) -> None:
        super().__init__(data)
        self._len = length

    def info(self):
        return {"Content-Length": str(self._len)} if self._len is not None else {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _cp(rc=0, out="", err=""):
    return subprocess.CompletedProcess([], rc, out, err)


# ── TLS ─────────────────────────────────────────────────────────────────────

def test_ssl_context_verifies_certificates():
    ctx = um.make_ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True


def test_fetch_uses_verifying_context():
    with patch("urllib.request.urlopen", return_value=_Resp(b"<html></html>")) as m:
        um.fetch_latest_version("https://example.com/releases")
    ctx = m.call_args.kwargs["context"]
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname


# ── Filename sanitising / sidecar discovery ─────────────────────────────────

@pytest.mark.parametrize("name", [
    "../../ATBCmder-9.9.9.dmg", "/etc/ATBCmder-9.9.9.dmg", "..\\ATBCmder-9.9.9.dmg",
])
def test_sanitize_strips_directories(name):
    assert um.sanitize_dmg_filename(name) == "ATBCmder-9.9.9.dmg"


@pytest.mark.parametrize("name", [
    "evil-ATBCmder-9.9.9.dmg", "ATBCmder-9.9.9.dmg.app", "ATBCmder-9.9.9 x.dmg", "..", "",
])
def test_sanitize_rejects_malformed(name):
    assert um.sanitize_dmg_filename(name) is None


def test_alist_traversal_name_is_contained():
    body = (b'{"code":200,"data":{"content":[{"name":"../../../tmp/ATBCmder-9.9.9.dmg",'
            b'"is_dir":false,"raw_url":"https://h/x.dmg"}]}}')
    with patch("urllib.request.urlopen", return_value=_Resp(body)):
        info = um.fetch_latest_version("https://h/@s/abc")
    assert info is not None and info.filename == "ATBCmder-9.9.9.dmg"


def test_html_sidecar_is_discovered():
    html = (b'<a href="ATBCmder-2.0.0.dmg">x</a>'
            b'<a href="ATBCmder-2.0.0.dmg.sha256">s</a>')
    with patch("urllib.request.urlopen", return_value=_Resp(html)):
        info = um.fetch_latest_version("https://h/rel/")
    assert info.sha256_url == "https://h/rel/ATBCmder-2.0.0.dmg.sha256"


# ── Download bounds and integrity ───────────────────────────────────────────

def _run_download(tmp_path, responses, sha_url=None):
    dest = str(tmp_path / "ATBCmder-2.0.0.dmg")
    w = um.DownloadWorker("https://h/ATBCmder-2.0.0.dmg", dest, sha_url)
    done, errors = [], []
    w.finished.connect(done.append)
    w.error.connect(errors.append)
    with patch("urllib.request.urlopen", side_effect=responses):
        w.run()
    return dest, done, errors


def test_download_rejects_http(tmp_path):
    w = um.DownloadWorker("http://h/ATBCmder-2.0.0.dmg", str(tmp_path / "a.dmg"))
    errors = []
    w.error.connect(errors.append)
    with patch("urllib.request.urlopen") as m:
        w.run()
    m.assert_not_called()
    assert errors


def test_download_rejects_oversized_content_length(tmp_path):
    dest, done, errors = _run_download(tmp_path, [_Resp(b"x", um.MAX_DOWNLOAD_BYTES + 1)])
    assert errors and not done and not os.path.exists(dest) and not os.path.exists(dest + ".part")


def test_download_enforces_cap_without_content_length(tmp_path, monkeypatch):
    monkeypatch.setattr(um, "MAX_DOWNLOAD_BYTES", 10)
    dest, done, errors = _run_download(tmp_path, [_Resp(b"x" * 100)])
    assert errors and not done and not os.path.exists(dest + ".part")


def test_download_detects_truncation(tmp_path):
    dest, done, errors = _run_download(tmp_path, [_Resp(b"abc", 10)])
    assert errors and not done and not os.path.exists(dest)


def test_download_checksum_mismatch_deletes_file(tmp_path):
    dest, done, errors = _run_download(
        tmp_path, [_Resp(b"payload", 7), _Resp(b"0" * 64 + b"  ATBCmder-2.0.0.dmg\n")],
        sha_url="https://h/ATBCmder-2.0.0.dmg.sha256")
    assert errors and "checksum" in errors[0].lower()
    assert not done and not os.path.exists(dest) and not os.path.exists(dest + ".part")


def test_download_checksum_match_succeeds(tmp_path):
    digest = hashlib.sha256(b"payload").hexdigest().encode()
    dest, done, errors = _run_download(
        tmp_path, [_Resp(b"payload", 7), _Resp(digest + b"\n")],
        sha_url="https://h/ATBCmder-2.0.0.dmg.sha256")
    assert not errors and done == [dest]
    assert open(dest, "rb").read() == b"payload"


# ── Signature verification ──────────────────────────────────────────────────

def test_verify_rejects_wrong_team(monkeypatch):
    seq = [_cp(), _cp(), _cp(err="TeamIdentifier=EVIL123456\n")]
    monkeypatch.setattr(um, "_run", lambda cmd: seq.pop(0))
    with pytest.raises(um.UpgradeError):
        um.verify_app_bundle("/x/ATBCmder.app", team_id=um.RELEASE_TEAM_ID)


def test_verify_rejects_bad_signature(monkeypatch):
    monkeypatch.setattr(um, "_run", lambda cmd: _cp(rc=1, err="invalid signature"))
    with pytest.raises(um.UpgradeError):
        um.verify_app_bundle("/x/ATBCmder.app", team_id=um.RELEASE_TEAM_ID)


def test_verify_accepts_release_team(monkeypatch):
    seq = [_cp(), _cp(), _cp(err=f"TeamIdentifier={um.RELEASE_TEAM_ID}\n")]
    monkeypatch.setattr(um, "_run", lambda cmd: seq.pop(0))
    um.verify_app_bundle("/x/ATBCmder.app", team_id=um.RELEASE_TEAM_ID)


# ── Install: atomic swap, detach, real errors ───────────────────────────────

@pytest.fixture
def fake_mac(tmp_path, monkeypatch):
    """Simulate hdiutil/ditto with a local 'mounted' directory."""
    monkeypatch.setattr(um.sys, "platform", "darwin")
    mount = tmp_path / "vol"
    (mount / "ATBCmder.app").mkdir(parents=True)
    (mount / "ATBCmder.app" / "new.txt").write_text("new")
    apps = tmp_path / "Applications"
    (apps / "ATBCmder.app").mkdir(parents=True)
    (apps / "ATBCmder.app" / "old.txt").write_text("old")
    dmg = tmp_path / "ATBCmder-2.0.0.dmg"
    dmg.write_bytes(b"dmg")
    calls = []

    def fake_run(cmd):
        calls.append(cmd)
        if cmd[:2] == ["hdiutil", "attach"]:
            import plistlib
            return _cp(out=plistlib.dumps({"system-entities": [{"mount-point": str(mount)}]}).decode())
        if cmd[0] == "ditto":
            import shutil
            shutil.copytree(cmd[1], cmd[2])
        return _cp()

    monkeypatch.setattr(um, "_run", fake_run)
    return {"mount": mount, "apps": apps, "dmg": dmg, "calls": calls}


def _detached(calls):
    return any(c[:2] == ["hdiutil", "detach"] for c in calls)


def test_install_swaps_and_cleans_up(fake_mac, monkeypatch):
    monkeypatch.setattr(um, "verify_app_bundle", lambda p: None)
    assert um.install_dmg(str(fake_mac["dmg"]), str(fake_mac["apps"])) is True
    app = fake_mac["apps"] / "ATBCmder.app"
    assert (app / "new.txt").exists() and not (app / "old.txt").exists()
    assert sorted(os.listdir(fake_mac["apps"])) == ["ATBCmder.app"]
    assert not fake_mac["dmg"].exists() and _detached(fake_mac["calls"])


def test_install_verification_failure_keeps_old_app(fake_mac, monkeypatch):
    def boom(p):
        raise um.UpgradeError("unsigned")
    monkeypatch.setattr(um, "verify_app_bundle", boom)
    with pytest.raises(um.UpgradeError):
        um.install_dmg(str(fake_mac["dmg"]), str(fake_mac["apps"]))
    assert (fake_mac["apps"] / "ATBCmder.app" / "old.txt").exists()
    assert fake_mac["dmg"].exists() and _detached(fake_mac["calls"])
    assert not any(c[0] == "open" for c in fake_mac["calls"])


def test_install_swap_failure_rolls_back(fake_mac, monkeypatch):
    monkeypatch.setattr(um, "verify_app_bundle", lambda p: None)
    real_rename = os.rename

    def flaky(src, dst):
        if ".new-" in str(src):
            raise PermissionError(13, "Permission denied")
        return real_rename(src, dst)
    monkeypatch.setattr(um.os, "rename", flaky)
    with pytest.raises(um.UpgradeError):
        um.install_dmg(str(fake_mac["dmg"]), str(fake_mac["apps"]))
    assert (fake_mac["apps"] / "ATBCmder.app" / "old.txt").exists()
    assert sorted(os.listdir(fake_mac["apps"])) == ["ATBCmder.app"]
    assert _detached(fake_mac["calls"])


def test_install_non_darwin_reports_manual(monkeypatch, tmp_path):
    monkeypatch.setattr(um.sys, "platform", "linux")
    with patch("PySide6.QtGui.QDesktopServices.openUrl") as op:
        assert um.install_dmg(str(tmp_path / "ATBCmder-2.0.0.dmg")) is False
    op.assert_called_once()


def test_install_worker_emits_error(monkeypatch):
    monkeypatch.setattr(um, "install_dmg", MagicMock(side_effect=um.UpgradeError("nope")))
    w = um.InstallWorker("/tmp/x.dmg", platform_name="darwin")
    errors, ok = [], []
    w.error.connect(errors.append)
    w.installed.connect(ok.append)
    w.run()
    assert errors == ["nope"] and not ok
