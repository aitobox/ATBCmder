"""Tests for GitHub Releases latest.json discovery, CDN fallback, macOS arch filtering, and preflight."""

from __future__ import annotations

import hashlib
import io
import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.core import upgrade_manager as um

SAMPLE_MANIFEST = {
    "version": "3.5.0",
    "notes": "- Faster search\n- Bug fixes",
    "pub_date": "2026-12-16T08:00:00.000Z",
    "release_url": "https://github.com/aitobox/ATBCmder/releases/tag/3.5.0",
    "platforms": {
        "darwin-aarch64": {
            "checksum": "1" * 64,
            "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/ATBCmder-3.5.0-arm64.dmg",
            "format": "dmg",
        },
        "darwin-x86_64": {
            "checksum": "2" * 64,
            "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/ATBCmder-3.5.0-x86_64.dmg",
            "format": "dmg",
        },
        "linux-x86_64": {
            "checksum": "3" * 64,
            "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/ATBCmder-3.5.0-x86_64.AppImage",
            "format": "appimage",
            "sig_url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/ATBCmder-3.5.0-x86_64.AppImage.sig",
        },
        "linux-x86_64-tarball": {
            "checksum": "4" * 64,
            "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/ATBCmder-3.5.0-linux-x86_64.tar.gz",
            "format": "tar.gz",
        },
        "linux-x86_64-deb": {
            "checksum": "5" * 64,
            "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/atbcmder_3.5.0_amd64.deb",
            "format": "deb",
        },
        "linux-x86_64-rpm": {
            "checksum": "6" * 64,
            "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/atbcmder-3.5.0-1.x86_64.rpm",
            "format": "rpm",
        },
        "linux-aarch64-tarball": {
            "checksum": "7" * 64,
            "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/ATBCmder-3.5.0-linux-arm64.tar.gz",
            "format": "tar.gz",
        },
        "linux-aarch64-deb": {
            "checksum": "8" * 64,
            "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/atbcmder_3.5.0_arm64.deb",
            "format": "deb",
        },
        "linux-aarch64-rpm": {
            "checksum": "9" * 64,
            "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/atbcmder-3.5.0-1.aarch64.rpm",
            "format": "rpm",
        },
    },
}


class _JsonResp(io.BytesIO):
    def __init__(self, payload: dict) -> None:
        super().__init__(json.dumps(payload).encode("utf-8"))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# ── latest.json parsing ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("arch", "expected_file", "expected_sha"),
    [
        ("arm64", "ATBCmder-3.5.0-arm64.dmg", "1" * 64),
        ("x86_64", "ATBCmder-3.5.0-x86_64.dmg", "2" * 64),
    ],
)
def test_fetch_manifest_macos_selects_arch(arch, expected_file, expected_sha):
    with patch("urllib.request.urlopen", return_value=_JsonResp(SAMPLE_MANIFEST)):
        info = um.fetch_latest_version(
            "https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json",
            platform_name="darwin",
            arch=arch,
        )
    assert info is not None
    assert info.version == "3.5.0"
    assert info.filename == expected_file
    assert info.expected_sha256 == expected_sha
    assert info.release_url == "https://github.com/aitobox/ATBCmder/releases/tag/3.5.0"
    assert info.source == "github"


def test_fetch_manifest_macos_falls_back_to_universal():
    manifest = {
        "version": "3.5.0",
        "platforms": {
            "darwin-universal": {
                "checksum": "a" * 64,
                "url": "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/ATBCmder-3.5.0-universal.dmg",
                "format": "dmg",
            }
        },
    }
    with patch("urllib.request.urlopen", side_effect=lambda *a, **kw: _JsonResp(manifest)):
        info = um.fetch_latest_version(
            "https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json",
            platform_name="darwin",
            arch="arm64",
        )
    assert info is not None
    assert info.filename == "ATBCmder-3.5.0-universal.dmg"


@pytest.mark.parametrize(
    ("source", "arch", "expected_file", "has_sig"),
    [
        ("appimage", "x86_64", "ATBCmder-3.5.0-x86_64.AppImage", True),
        ("tarball", "x86_64", "ATBCmder-3.5.0-linux-x86_64.tar.gz", False),
        ("aur", "x86_64", "ATBCmder-3.5.0-linux-x86_64.tar.gz", False),
        ("deb", "x86_64", "atbcmder_3.5.0_amd64.deb", False),
        ("rpm", "x86_64", "atbcmder-3.5.0-1.x86_64.rpm", False),
        ("unknown", "x86_64", "ATBCmder-3.5.0-x86_64.AppImage", True),
        ("tarball", "aarch64", "ATBCmder-3.5.0-linux-arm64.tar.gz", False),
        ("deb", "aarch64", "atbcmder_3.5.0_arm64.deb", False),
        ("rpm", "aarch64", "atbcmder-3.5.0-1.aarch64.rpm", False),
    ],
)
def test_fetch_manifest_linux_selects_install_source_and_arch(source, arch, expected_file, has_sig):
    with patch("urllib.request.urlopen", return_value=_JsonResp(SAMPLE_MANIFEST)):
        info = um.fetch_latest_version(
            "https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json",
            platform_name="linux",
            install_source=source,
            arch=arch,
        )
    assert info is not None
    assert info.filename == expected_file
    assert bool(info.sig_url) is has_sig
    assert info.expected_sha256 is not None


def test_fetch_manifest_linux_arm64_ignores_x86_only_appimage():
    with patch("urllib.request.urlopen", return_value=_JsonResp(SAMPLE_MANIFEST)):
        info = um.fetch_latest_version(
            "https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json",
            platform_name="linux",
            install_source="appimage",
            arch="arm64",
        )
    assert info is None


def test_fetch_manifest_and_cdn_support_standardized_macos_and_linux_filenames():
    manifest = {
        "version": "3.6.0",
        "platforms": {
            "darwin-aarch64": {
                "checksum": "a" * 64,
                "url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-macos-arm64.dmg",
                "format": "dmg",
            },
            "darwin-x86_64": {
                "checksum": "b" * 64,
                "url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-macos-x86_64.dmg",
                "format": "dmg",
            },
            "linux-x86_64": {
                "checksum": "c" * 64,
                "url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-linux-x86_64.AppImage",
                "format": "appimage",
            },
            "linux-x86_64-deb": {
                "checksum": "d" * 64,
                "url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-linux-x86_64.deb",
                "format": "deb",
            },
            "linux-x86_64-rpm": {
                "checksum": "e" * 64,
                "url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-linux-x86_64.rpm",
                "format": "rpm",
            },
            "linux-aarch64-deb": {
                "checksum": "f" * 64,
                "url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-linux-arm64.deb",
                "format": "deb",
            },
            "linux-aarch64-rpm": {
                "checksum": "0" * 64,
                "url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-linux-arm64.rpm",
                "format": "rpm",
            },
        },
    }
    with patch("urllib.request.urlopen", side_effect=lambda *a, **kw: _JsonResp(manifest)):
        mac_arm = um.fetch_latest_version("https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json", platform_name="darwin", arch="arm64")
        mac_x86 = um.fetch_latest_version("https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json", platform_name="darwin", arch="x86_64")
        lin_app = um.fetch_latest_version("https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json", platform_name="linux", install_source="appimage", arch="x86_64")
        lin_x86_deb = um.fetch_latest_version("https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json", platform_name="linux", install_source="deb", arch="x86_64")
        lin_x86_rpm = um.fetch_latest_version("https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json", platform_name="linux", install_source="rpm", arch="x86_64")
        lin_arm_deb = um.fetch_latest_version("https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json", platform_name="linux", install_source="deb", arch="arm64")
        lin_arm_rpm = um.fetch_latest_version("https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json", platform_name="linux", install_source="rpm", arch="arm64")
    assert mac_arm is not None and mac_arm.filename == "ATBCmder-3.6.0-macos-arm64.dmg"
    assert mac_x86 is not None and mac_x86.filename == "ATBCmder-3.6.0-macos-x86_64.dmg"
    assert lin_app is not None and lin_app.filename == "ATBCmder-3.6.0-linux-x86_64.AppImage"
    assert lin_x86_deb is not None and lin_x86_deb.filename == "ATBCmder-3.6.0-linux-x86_64.deb"
    assert lin_x86_rpm is not None and lin_x86_rpm.filename == "ATBCmder-3.6.0-linux-x86_64.rpm"
    assert lin_arm_deb is not None and lin_arm_deb.filename == "ATBCmder-3.6.0-linux-arm64.deb"
    assert lin_arm_rpm is not None and lin_arm_rpm.filename == "ATBCmder-3.6.0-linux-arm64.rpm"


# ── macOS CDN architecture filtering ──────────────────────────────────────────


def test_macos_cdn_filters_opposite_arch_and_prefers_exact_match():
    html = (
        b'<a href="ATBCmder-3.5.0-x86_64.dmg">x86</a>'
        b'<a href="ATBCmder-3.5.0.dmg">generic</a>'
        b'<a href="ATBCmder-3.5.0-arm64.dmg">arm</a>'
        b'<a href="ATBCmder-9.0.0-x86_64.dmg">newer x86</a>'
    )
    resp = MagicMock()
    resp.__enter__.return_value.read.return_value = html
    with patch("urllib.request.urlopen", return_value=resp):
        arm = um.fetch_latest_version("https://cdn.example.com/rel/", platform_name="darwin", arch="arm64")
        x86 = um.fetch_latest_version("https://cdn.example.com/rel/", platform_name="darwin", arch="x86_64")
    assert arm is not None and arm.filename == "ATBCmder-3.5.0-arm64.dmg"
    assert x86 is not None and x86.filename == "ATBCmder-9.0.0-x86_64.dmg"


# ── Check-stage & Download-stage fallback ─────────────────────────────────────


def test_check_fallback_on_primary_network_or_missing_platform(monkeypatch):
    gh_url = "https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json"
    cdn_url = "https://storage.aitobox.com/@s/bNAshV6G/ATBCmder"
    cdn_info = um.VersionInfo("3.5.0", "https://cdn/ATBCmder-3.5.0-arm64.dmg", "ATBCmder-3.5.0-arm64.dmg", source="cdn")

    def fake_fetch(url, **kwargs):
        if url == gh_url:
            raise urllib.error.URLError("timed out")
        return cdn_info

    monkeypatch.setattr(um, "fetch_latest_version", fake_fetch)
    res = um.fetch_latest_version_with_fallback(gh_url, cdn_url, platform_name="darwin", arch="arm64")
    assert res is cdn_info

    # Primary returns None (missing platform) -> still checks fallback
    monkeypatch.setattr(um, "fetch_latest_version", lambda url, **kw: None if url == gh_url else cdn_info)
    assert um.fetch_latest_version_with_fallback(gh_url, cdn_url, platform_name="darwin", arch="arm64") is cdn_info

    # Both fail -> raises
    def always_fail(url, **kw):
        raise RuntimeError(f"down: {url}")

    monkeypatch.setattr(um, "fetch_latest_version", always_fail)
    with pytest.raises(RuntimeError):
        um.fetch_latest_version_with_fallback(gh_url, cdn_url, platform_name="darwin", arch="arm64")


def test_fetch_worker_uses_fallback(monkeypatch):
    cdn_info = um.VersionInfo("3.5.0", "https://cdn/a.dmg", "ATBCmder-3.5.0-arm64.dmg", source="cdn")
    monkeypatch.setattr(um, "fetch_latest_version_with_fallback", lambda *a, **kw: cdn_info)
    worker = um.FetchWorker(
        "https://github.com/aitobox/ATBCmder/releases/latest/download/latest.json",
        fallback_url="https://storage.aitobox.com/@s/bNAshV6G/ATBCmder",
        platform_name="darwin",
    )
    results, errors = [], []
    worker.result_ready.connect(results.append)
    worker.error.connect(errors.append)
    worker.run()
    assert results == [cdn_info] and not errors


def test_download_worker_falls_back_to_cdn_on_transfer_error(tmp_path, monkeypatch):
    payload = b"valid-installer-bytes"
    digest = hashlib.sha256(payload).hexdigest()
    gh_dl = "https://github.com/aitobox/ATBCmder/releases/download/3.5.0/ATBCmder-3.5.0-arm64.dmg"
    cdn_dl = "https://storage.aitobox.com/sd/bNAshV6G/ATBCmder/ATBCmder-3.5.0-arm64.dmg"
    cdn_check = "https://storage.aitobox.com/@s/bNAshV6G/ATBCmder"
    dest = tmp_path / "ATBCmder-3.5.0-arm64.dmg"

    worker = um.DownloadWorker(
        gh_dl,
        str(dest),
        expected_sha256=digest,
        fallback_check_url=cdn_check,
        version="3.5.0",
        platform_name="darwin",
    )

    def fake_download(part_path: str) -> str:
        if worker.url == gh_dl:
            raise urllib.error.URLError("connection reset")
        Path(part_path).write_bytes(payload)
        return digest

    monkeypatch.setattr(worker, "_download", fake_download)
    monkeypatch.setattr(
        um,
        "fetch_latest_version",
        lambda url, **kw: um.VersionInfo(
            "3.5.0", cdn_dl, "ATBCmder-3.5.0-arm64.dmg", sha256_url=cdn_dl + ".sha256", source="cdn"
        ),
    )
    monkeypatch.setattr(um, "fetch_expected_sha256", lambda url: digest)

    done, errors = [], []
    worker.finished.connect(done.append)
    worker.error.connect(errors.append)
    worker.run()
    assert not errors
    assert done == [str(dest)]
    assert dest.read_bytes() == payload


def test_download_worker_does_not_fallback_on_checksum_mismatch_or_cancel(tmp_path, monkeypatch):
    dest = tmp_path / "ATBCmder-3.5.0-arm64.dmg"
    worker = um.DownloadWorker(
        "https://github.com/a.dmg",
        str(dest),
        expected_sha256="f" * 64,
        fallback_check_url="https://storage.aitobox.com/@s/bNAshV6G/ATBCmder",
        version="3.5.0",
        platform_name="darwin",
    )
    fb_called = []
    monkeypatch.setattr(um, "fetch_latest_version", lambda *a, **kw: fb_called.append(True))

    def bad_hash(part_path: str) -> str:
        Path(part_path).write_bytes(b"corrupt")
        return "0" * 64

    monkeypatch.setattr(worker, "_download", bad_hash)
    errors = []
    worker.error.connect(errors.append)
    worker.run()
    assert len(errors) == 1
    assert not fb_called
    assert not dest.exists()

    # Cancel also never falls back
    worker2 = um.DownloadWorker(
        "https://github.com/a.dmg",
        str(dest),
        fallback_check_url="https://storage.aitobox.com/@s/bNAshV6G/ATBCmder",
        version="3.5.0",
        platform_name="darwin",
    )
    monkeypatch.setattr(worker2, "_download", lambda part_path: None)
    done2, err2 = [], []
    worker2.finished.connect(done2.append)
    worker2.error.connect(err2.append)
    worker2.run()
    assert not done2 and not err2 and not fb_called


# ── macOS preflight_macos_dmg ─────────────────────────────────────────────────


def test_preflight_macos_dmg_guards(tmp_path):
    with pytest.raises(um.UpgradeError, match="Translocation"):
        um.preflight_macos_dmg(
            target_app=Path("/private/var/folders/xx/AppTranslocation/UUID/d/ATBCmder.app")
        )

    with pytest.raises(um.UpgradeError, match="read-only disk image"):
        um.preflight_macos_dmg(target_app=Path("/Volumes/ATBCmder-nonexistent/ATBCmder.app"))

    ro_dir = tmp_path / "ro_apps"
    ro_dir.mkdir()
    ro_dir.chmod(0o555)
    try:
        with pytest.raises(um.UpgradeError, match="No write permission"):
            um.preflight_macos_dmg(target_app=ro_dir / "ATBCmder.app")
    finally:
        ro_dir.chmod(0o755)

    rw_dir = tmp_path / "rw_apps"
    rw_dir.mkdir()
    assert um.preflight_macos_dmg(target_app=rw_dir / "ATBCmder.app") == rw_dir


# ── Local HTTP server end-to-end fallback check ───────────────────────────────


def test_local_http_server_primary_failure_falls_back_to_cdn():
    class _PrimaryHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(503)
            self.end_headers()

        def log_message(self, *args):
            pass

    class _CdnHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'<a href="ATBCmder-3.6.0-arm64.dmg">dmg</a><a href="ATBCmder-3.6.0-arm64.dmg.sha256">sum</a>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    primary_srv = ThreadingHTTPServer(("127.0.0.1", 0), _PrimaryHandler)
    cdn_srv = ThreadingHTTPServer(("127.0.0.1", 0), _CdnHandler)
    t1 = threading.Thread(target=primary_srv.serve_forever, daemon=True)
    t2 = threading.Thread(target=cdn_srv.serve_forever, daemon=True)
    t1.start()
    t2.start()
    try:
        primary_url = f"http://127.0.0.1:{primary_srv.server_port}/releases/latest/download/latest.json"
        cdn_url = f"http://127.0.0.1:{cdn_srv.server_port}/ATBCmder/"
        info = um.fetch_latest_version_with_fallback(
            primary_url, cdn_url, timeout=3, platform_name="darwin", arch="arm64"
        )
        assert info is not None
        assert info.version == "3.6.0"
        assert info.filename == "ATBCmder-3.6.0-arm64.dmg"
        assert info.source == "cdn"
    finally:
        primary_srv.shutdown()
        cdn_srv.shutdown()
        primary_srv.server_close()
        cdn_srv.server_close()
