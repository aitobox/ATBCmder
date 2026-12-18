"""Linux release discovery, install-source detection and signed self-update in upgrade_manager."""

from __future__ import annotations

import io
import json
import os
import stat
import tarfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from atbcmder.core import upgrade_manager as um
from atbcmder.core.update_signing import build_signed_message, compute_file_sha256

APPIMAGE = "ATBCmder-2.1.0-x86_64.AppImage"
TARBALL = "ATBCmder-2.1.0-linux-x86_64.tar.gz"
LISTING = """
<a href="ATBCmder-2.1.0.dmg">dmg</a>
<a href="ATBCmder-2.1.0.dmg.sha256">dmg sum</a>
<a href="ATBCmder-2.1.0-x86_64.AppImage">appimage</a>
<a href="ATBCmder-2.1.0-x86_64.AppImage.sha256">appimage sum</a>
<a href="ATBCmder-2.1.0-x86_64.AppImage.sig">appimage sig</a>
<a href="ATBCmder-2.0.0-x86_64.AppImage">old appimage</a>
<a href="ATBCmder-2.1.0-linux-x86_64.tar.gz">tarball</a>
<a href="ATBCmder-2.1.0-linux-x86_64.tar.gz.sig">tarball sig</a>
<a href="atbcmder_2.2.0_amd64.deb">deb</a>
<a href="atbcmder-2.0.5-1.x86_64.rpm">rpm</a>
"""
URL = "https://storage.example.com/releases/"


def _keypair() -> tuple[Ed25519PrivateKey, str]:
    private_key = Ed25519PrivateKey.generate()
    public = private_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return private_key, public.hex()


def _sign(private_key: Ed25519PrivateKey, path: Path, filename: str) -> bytes:
    return private_key.sign(build_signed_message(filename, compute_file_sha256(path))).hex().encode()


def _mock_listing(mock_urlopen: MagicMock, html: str = LISTING) -> None:
    mock_urlopen.return_value.__enter__.return_value.read.return_value = html.encode()


# ── Release discovery ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("source", "filename", "version"),
    [
        ("appimage", APPIMAGE, "2.1.0"),
        ("tarball", TARBALL, "2.1.0"),
        ("aur", TARBALL, "2.1.0"),
        ("deb", "atbcmder_2.2.0_amd64.deb", "2.2.0"),
        ("rpm", "atbcmder-2.0.5-1.x86_64.rpm", "2.0.5"),
        ("unknown", "atbcmder_2.2.0_amd64.deb", "2.2.0"),
    ],
)
@patch("urllib.request.urlopen")
def test_linux_fetch_picks_artifact_for_install_source(mock_urlopen, source, filename, version):
    _mock_listing(mock_urlopen)
    info = um.fetch_latest_version(URL, platform_name="linux", install_source=source, arch="x86_64")
    assert info is not None
    assert (info.filename, info.version) == (filename, version)
    assert info.download_url == URL + filename


@patch("urllib.request.urlopen")
def test_linux_fetch_collects_checksum_and_signature_sidecars(mock_urlopen):
    _mock_listing(mock_urlopen)
    info = um.fetch_latest_version(URL, platform_name="linux", install_source="appimage", arch="x86_64")
    assert info is not None
    assert info.sha256_url == URL + APPIMAGE + ".sha256"
    assert info.sig_url == URL + APPIMAGE + ".sig"


@patch("urllib.request.urlopen")
def test_macos_fetch_still_ignores_linux_artifacts(mock_urlopen):
    _mock_listing(mock_urlopen)
    for platform_name in (None, "darwin"):
        info = um.fetch_latest_version(URL, platform_name=platform_name)
        assert info is not None
        assert info.filename == "ATBCmder-2.1.0.dmg"
        assert info.sha256_url == URL + "ATBCmder-2.1.0.dmg.sha256"
        assert info.sig_url is None


@patch("urllib.request.urlopen")
def test_linux_fetch_ignores_near_miss_names(mock_urlopen):
    _mock_listing(mock_urlopen, '<a href="ATBCmder-2.1.0-aarch64.AppImage">x</a>'
                                '<a href="ATBCmder-2.1.0-x86_64.AppImage.zsync">y</a>')
    assert um.fetch_latest_version(URL, platform_name="linux", install_source="appimage", arch="x86_64") is None


@patch("urllib.request.urlopen")
def test_linux_fetch_alist_api(mock_urlopen):
    payload = {"code": 200, "data": {"content": [
        {"name": APPIMAGE, "is_dir": False, "raw_url": "https://cdn.example.com/a"},
        {"name": APPIMAGE + ".sig", "is_dir": False, "raw_url": "https://cdn.example.com/a.sig"},
        {"name": APPIMAGE + ".sha256", "is_dir": False, "raw_url": "https://cdn.example.com/a.sha256"},
        {"name": "ATBCmder-9.9.9.dmg", "is_dir": False, "raw_url": "https://cdn.example.com/d"},
    ]}}
    mock_urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(payload).encode()
    info = um.fetch_latest_version("https://storage.example.com/@s/abc", platform_name="linux",
                                   install_source="appimage", arch="x86_64")
    assert info is not None
    assert (info.filename, info.download_url) == (APPIMAGE, "https://cdn.example.com/a")
    assert info.sig_url == "https://cdn.example.com/a.sig"
    assert info.sha256_url == "https://cdn.example.com/a.sha256"


def test_linux_fetch_detects_install_source_when_omitted(monkeypatch):
    monkeypatch.setattr(um, "detect_linux_install_source", lambda: "deb")
    monkeypatch.setattr(um.platform, "machine", lambda: "x86_64")
    with patch("urllib.request.urlopen") as mock_urlopen:
        _mock_listing(mock_urlopen)
        info = um.fetch_latest_version(URL, platform_name="linux")
    assert info is not None and info.filename == "atbcmder_2.2.0_amd64.deb"


# ── CPU architecture ──────────────────────────────────────────────────────────

ARM64_TARBALL = "ATBCmder-2.1.0-linux-arm64.tar.gz"
# x86_64 and arm64 releases share one CDN directory; each side has a newer build the other
# must never pick.
MIXED_ARCH_LISTING = """
<a href="ATBCmder-2.1.0-linux-arm64.tar.gz">arm64 tarball</a>
<a href="ATBCmder-2.1.0-linux-arm64.tar.gz.sha256">arm64 sum</a>
<a href="ATBCmder-2.1.0-linux-arm64.tar.gz.sig">arm64 sig</a>
<a href="atbcmder_2.1.0_arm64.deb">arm64 deb</a>
<a href="atbcmder-2.1.0-1.aarch64.rpm">arm64 rpm</a>
<a href="ATBCmder-2.3.0-linux-x86_64.tar.gz">x86_64 tarball</a>
<a href="ATBCmder-2.3.0-linux-x86_64.tar.gz.sha256">x86_64 sum</a>
<a href="ATBCmder-2.3.0-linux-x86_64.tar.gz.sig">x86_64 sig</a>
<a href="ATBCmder-2.2.0-linux-x86_64.tar.gz">old x86_64 tarball</a>
<a href="ATBCmder-2.4.0-x86_64.AppImage">appimage</a>
<a href="atbcmder_2.4.0_amd64.deb">deb</a>
<a href="ATBCmder-2.4.0.dmg">dmg</a>
"""


@pytest.mark.parametrize(
    ("machine", "expected"),
    [("x86_64", "x86_64"), ("amd64", "x86_64"), ("AMD64", "x86_64"), ("aarch64", "arm64"), ("arm64", "arm64"),
     ("riscv64", "riscv64")],
)
def test_normalize_linux_arch(machine, expected):
    assert um.normalize_linux_arch(machine) == expected


def test_normalize_linux_arch_detects_this_machine(monkeypatch):
    monkeypatch.setattr(um.platform, "machine", lambda: "aarch64")
    assert um.normalize_linux_arch() == "arm64"


@pytest.mark.parametrize(
    ("source", "expected_file", "expected_version"),
    [
        ("tarball", ARM64_TARBALL, "2.1.0"),
        ("unknown", ARM64_TARBALL, "2.1.0"),
        ("deb", "atbcmder_2.1.0_arm64.deb", "2.1.0"),
        ("rpm", "atbcmder-2.1.0-1.aarch64.rpm", "2.1.0"),
    ],
)
@patch("urllib.request.urlopen")
def test_arm64_fetch_picks_only_arm64_packages(mock_urlopen, source, expected_file, expected_version):
    _mock_listing(mock_urlopen, MIXED_ARCH_LISTING)
    info = um.fetch_latest_version(URL, platform_name="linux", install_source=source, arch="arm64")
    assert info is not None
    assert (info.filename, info.version) == (expected_file, expected_version)


@patch("urllib.request.urlopen")
def test_arm64_fetch_never_offers_x86_only_appimage(mock_urlopen):
    _mock_listing(mock_urlopen, MIXED_ARCH_LISTING)
    assert um.fetch_latest_version(URL, platform_name="linux", install_source="appimage", arch="aarch64") is None


@patch("urllib.request.urlopen")
def test_x86_64_fetch_picks_standardized_linux_appimage_name(mock_urlopen):
    listing = '<a href="ATBCmder-3.6.0-linux-x86_64.AppImage">new</a><a href="ATBCmder-3.5.0-x86_64.AppImage">old</a>'
    _mock_listing(mock_urlopen, listing)
    info = um.fetch_latest_version(URL, platform_name="linux", install_source="appimage", arch="x86_64")
    assert info is not None
    assert (info.filename, info.version) == ("ATBCmder-3.6.0-linux-x86_64.AppImage", "3.6.0")


@pytest.mark.parametrize(
    ("arch", "source", "new_name", "legacy_name"),
    [
        ("x86_64", "deb", "ATBCmder-3.6.0-linux-x86_64.deb", "atbcmder_3.5.0_amd64.deb"),
        ("x86_64", "rpm", "ATBCmder-3.6.0-linux-x86_64.rpm", "atbcmder-3.5.0-1.x86_64.rpm"),
        ("arm64", "deb", "ATBCmder-3.6.0-linux-arm64.deb", "atbcmder_3.5.0_arm64.deb"),
        ("arm64", "rpm", "ATBCmder-3.6.0-linux-arm64.rpm", "atbcmder-3.5.0-1.aarch64.rpm"),
    ],
)
@patch("urllib.request.urlopen")
def test_linux_fetch_picks_unified_and_legacy_deb_rpm_names(mock_urlopen, arch, source, new_name, legacy_name):
    listing = f'<a href="{new_name}">new</a><a href="{legacy_name}">legacy</a>'
    _mock_listing(mock_urlopen, listing)
    info = um.fetch_latest_version(URL, platform_name="linux", install_source=source, arch=arch)
    assert info is not None
    assert (info.filename, info.version) == (new_name, "3.6.0")

    _mock_listing(mock_urlopen, f'<a href="{legacy_name}">legacy</a>')
    legacy_info = um.fetch_latest_version(URL, platform_name="linux", install_source=source, arch=arch)
    assert legacy_info is not None
    assert (legacy_info.filename, legacy_info.version) == (legacy_name, "3.5.0")


@patch("urllib.request.urlopen")
def test_x86_64_tarball_fetch_ignores_a_newer_arm64_tarball(mock_urlopen):
    listing = MIXED_ARCH_LISTING.replace("2.1.0-linux-arm64", "9.0.0-linux-arm64")
    _mock_listing(mock_urlopen, listing)
    info = um.fetch_latest_version(URL, platform_name="linux", install_source="tarball", arch="x86_64")
    assert info is not None
    assert info.filename == "ATBCmder-2.3.0-linux-x86_64.tar.gz"


@patch("urllib.request.urlopen")
def test_arm64_fetch_alist_api(mock_urlopen):
    payload = {"code": 200, "data": {"content": [
        {"name": "ATBCmder-2.3.0-linux-x86_64.tar.gz", "is_dir": False, "raw_url": "https://cdn.example.com/x"},
        {"name": ARM64_TARBALL, "is_dir": False, "raw_url": "https://cdn.example.com/a"},
        {"name": ARM64_TARBALL + ".sig", "is_dir": False, "raw_url": "https://cdn.example.com/a.sig"},
    ]}}
    mock_urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(payload).encode()
    info = um.fetch_latest_version("https://storage.example.com/@s/abc", platform_name="linux",
                                   install_source="tarball", arch="arm64")
    assert info is not None
    assert (info.filename, info.download_url, info.sig_url) == (
        ARM64_TARBALL, "https://cdn.example.com/a", "https://cdn.example.com/a.sig")


@pytest.mark.parametrize(
    ("machine", "filename"),
    [("aarch64", ARM64_TARBALL), ("x86_64", "ATBCmder-2.3.0-linux-x86_64.tar.gz")],
)
def test_linux_fetch_detects_arch_when_omitted(monkeypatch, machine, filename):
    monkeypatch.setattr(um.platform, "machine", lambda: machine)
    with patch("urllib.request.urlopen") as mock_urlopen:
        _mock_listing(mock_urlopen, MIXED_ARCH_LISTING)
        info = um.fetch_latest_version(URL, platform_name="linux", install_source="tarball")
    assert info is not None and info.filename == filename


@patch("urllib.request.urlopen")
def test_unsupported_linux_arch_matches_nothing(mock_urlopen):
    _mock_listing(mock_urlopen, MIXED_ARCH_LISTING)
    assert um.fetch_latest_version(URL, platform_name="linux", install_source="unknown", arch="riscv64") is None


@patch("urllib.request.urlopen")
def test_macos_fetch_ignores_arm64_tarballs(mock_urlopen):
    _mock_listing(mock_urlopen, MIXED_ARCH_LISTING)
    info = um.fetch_latest_version(URL, platform_name="darwin", arch="arm64")
    assert info is not None and info.filename == "ATBCmder-2.4.0.dmg"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (ARM64_TARBALL, ARM64_TARBALL),
        ("ATBCmder-2.1.0-linux-x86_64.tar.gz", "ATBCmder-2.1.0-linux-x86_64.tar.gz"),
        ("ATBCmder-3.6.0-linux-x86_64.AppImage", "ATBCmder-3.6.0-linux-x86_64.AppImage"),
        ("ATBCmder-3.6.0-linux-x86_64.deb", "ATBCmder-3.6.0-linux-x86_64.deb"),
        ("ATBCmder-3.6.0-linux-x86_64.rpm", "ATBCmder-3.6.0-linux-x86_64.rpm"),
        ("ATBCmder-3.6.0-linux-arm64.deb", "ATBCmder-3.6.0-linux-arm64.deb"),
        ("ATBCmder-3.6.0-linux-arm64.rpm", "ATBCmder-3.6.0-linux-arm64.rpm"),
        ("atbcmder_3.6.0_arm64.deb", "atbcmder_3.6.0_arm64.deb"),
        ("atbcmder-3.6.0-1.aarch64.rpm", "atbcmder-3.6.0-1.aarch64.rpm"),
        ("../ATBCmder-2.1.0-linux-arm64.tar.gz", ARM64_TARBALL),
        ("ATBCmder-2.1.0-linux-aarch64.tar.gz", None),
        ("ATBCmder-2.1.0-arm64.AppImage", None),
        ("ATBCmder-2.1.0.dmg", None),
    ],
)
def test_sanitize_linux_artifact_filename_accepts_both_architectures(name, expected):
    assert um.sanitize_linux_artifact_filename(name) == expected


# ── Install source ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("value", ["deb", "rpm", "aur", "tarball", "appimage"])
def test_detect_install_source_reads_marker_next_to_executable(tmp_path, value):
    exe = tmp_path / "ATBCmder"
    exe.write_text("")
    (tmp_path / "install_source").write_text(value + "\n")
    assert um.detect_linux_install_source(env={}, exe_path=exe) == value


def test_detect_install_source_falls_back_to_appimage_env_then_unknown(tmp_path):
    exe = tmp_path / "ATBCmder"
    exe.write_text("")
    assert um.detect_linux_install_source(env={"APPIMAGE": "/x/a.AppImage"}, exe_path=exe) == "appimage"
    assert um.detect_linux_install_source(env={}, exe_path=exe) == "unknown"
    (tmp_path / "install_source").write_text("snap\n")
    assert um.detect_linux_install_source(env={}, exe_path=exe) == "unknown"


def test_can_self_update_writable_appimage_or_tarball_and_auto_install_checks(tmp_path):
    _private, public = _keypair()
    appimage = tmp_path / APPIMAGE
    appimage.write_text("")
    env = {"APPIMAGE": str(appimage)}
    exe = tmp_path / "opt" / "ATBCmder"
    exe.parent.mkdir()
    exe.write_text("")
    # Under Scheme A, writable AppImage/tarball can self-update even without a signing key.
    assert um.can_self_update_linux("appimage", env=env, public_key_hex=public)
    assert um.can_self_update_linux("tarball", env={}, exe_path=exe, public_key_hex=public)
    assert um.can_self_update_linux("appimage", env=env, public_key_hex="")
    assert not um.can_self_update_linux("appimage", env={}, public_key_hex=public)
    for source in ("deb", "rpm", "aur", "unknown"):
        assert not um.can_self_update_linux(source, env=env, exe_path=exe, public_key_hex=public)

    sha_only = um.VersionInfo("2.1.0", "https://h/" + APPIMAGE, APPIMAGE, expected_sha256="a" * 64)
    sig_and_sha = um.VersionInfo(
        "2.1.0", "https://h/" + APPIMAGE, APPIMAGE, sig_url="https://h/" + APPIMAGE + ".sig", expected_sha256="a" * 64
    )
    no_integrity = um.VersionInfo("2.1.0", "https://h/" + APPIMAGE, APPIMAGE)

    # Key configured -> requires .sig; key empty -> requires SHA-256 (inline or sidecar).
    assert not um.can_auto_install_linux(sha_only, "appimage", env=env, public_key_hex=public)
    assert um.can_auto_install_linux(sig_and_sha, "appimage", env=env, public_key_hex=public)
    assert um.can_auto_install_linux(sha_only, "appimage", env=env, public_key_hex="")
    assert not um.can_auto_install_linux(no_integrity, "appimage", env=env, public_key_hex="")


def test_install_appimage_scheme_a_sha256(appimage_update):
    downloaded, target, _sig, _public = appimage_update
    expected_sha = compute_file_sha256(downloaded)
    assert um.install_linux_appimage(
        str(downloaded), str(target), None, APPIMAGE, public_key_hex="", expected_sha256=expected_sha
    )
    assert target.read_bytes() == b"new appimage"

    with pytest.raises(um.UpdateVerificationError):
        um.install_linux_appimage(
            str(downloaded), str(target), None, APPIMAGE, public_key_hex="", expected_sha256="0" * 64
        )


def test_install_tarball_scheme_a_sha256(tarball_install):
    _private_key, _public2, install_dir, downloads = tarball_install
    archive = _tarball(downloads / TARBALL, _good_tarball)
    tar_sha = compute_file_sha256(archive)
    assert um.install_linux_tarball(
        str(archive), str(install_dir), None, TARBALL, public_key_hex="", expected_sha256=tar_sha
    )
    assert (install_dir / "data" / "data.txt").read_text() == "new data"

    with pytest.raises(um.UpdateVerificationError):
        um.install_linux_tarball(
            str(archive), str(install_dir), None, TARBALL, public_key_hex="", expected_sha256="f" * 64
        )


# ── Signature download ────────────────────────────────────────────────────────


def test_fetch_signature_requires_https():
    with pytest.raises(um.UpgradeError):
        um.fetch_signature("http://example.com/a.sig")


@patch("urllib.request.urlopen")
def test_fetch_signature_rejects_oversized_or_empty(mock_urlopen):
    response = mock_urlopen.return_value.__enter__.return_value
    response.read.return_value = b"a" * (um.MAX_CHECKSUM_BYTES + 1)
    with pytest.raises(um.UpgradeError):
        um.fetch_signature("https://example.com/a.sig")
    response.read.return_value = b""
    with pytest.raises(um.UpgradeError):
        um.fetch_signature("https://example.com/a.sig")
    response.read.return_value = b"ab" * 64
    assert um.fetch_signature("https://example.com/a.sig") == b"ab" * 64


def test_download_worker_saves_signature_next_to_download(tmp_path, monkeypatch):
    dest = tmp_path / APPIMAGE
    worker = um.DownloadWorker("https://h/" + APPIMAGE, str(dest), sig_url="https://h/" + APPIMAGE + ".sig")

    def fake_download(part_path):
        Path(part_path).write_bytes(b"new")
        return "0" * 64

    monkeypatch.setattr(worker, "_download", fake_download)
    monkeypatch.setattr(um, "fetch_signature", lambda url: b"sig-bytes")
    done = []
    worker.finished.connect(done.append)
    worker.run()
    assert done == [str(dest)]
    assert (tmp_path / (APPIMAGE + ".sig")).read_bytes() == b"sig-bytes"


# ── AppImage self-update ──────────────────────────────────────────────────────


@pytest.fixture
def appimage_update(tmp_path):
    private_key, public = _keypair()
    downloaded = tmp_path / "dl" / APPIMAGE
    downloaded.parent.mkdir()
    downloaded.write_bytes(b"new appimage")
    target = tmp_path / "apps" / "ATBCmder.AppImage"
    target.parent.mkdir()
    target.write_bytes(b"old appimage")
    return downloaded, target, _sign(private_key, downloaded, APPIMAGE), public


def test_install_appimage_replaces_target_atomically(appimage_update):
    downloaded, target, sig, public = appimage_update
    assert um.install_linux_appimage(str(downloaded), str(target), sig, APPIMAGE, public_key_hex=public)
    assert target.read_bytes() == b"new appimage"
    assert stat.S_IMODE(target.stat().st_mode) == 0o755
    assert [p.name for p in target.parent.iterdir()] == [target.name]


def test_install_appimage_rejects_bad_signature_and_keeps_old(appimage_update):
    downloaded, target, _sig, public = appimage_update
    other_key, _ = _keypair()
    for sig, name in ((_sign(other_key, downloaded, APPIMAGE), APPIMAGE),
                      (_sign(other_key, downloaded, APPIMAGE), "ATBCmder-9.9.9-x86_64.AppImage"),
                      (b"not a signature", APPIMAGE)):
        with pytest.raises(um.UpgradeError):
            um.install_linux_appimage(str(downloaded), str(target), sig, name, public_key_hex=public)
    assert target.read_bytes() == b"old appimage"


def test_install_appimage_rejects_renamed_artifact(appimage_update):
    downloaded, target, sig, public = appimage_update
    with pytest.raises(um.UpgradeError):
        um.install_linux_appimage(str(downloaded), str(target), sig, "ATBCmder-9.9.9-x86_64.AppImage",
                                  public_key_hex=public)
    assert target.read_bytes() == b"old appimage"


def test_install_appimage_refuses_without_release_key(appimage_update):
    downloaded, target, sig, _public = appimage_update
    with pytest.raises(um.UpgradeError):
        um.install_linux_appimage(str(downloaded), str(target), sig, APPIMAGE, public_key_hex="")
    assert target.read_bytes() == b"old appimage"


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores directory permissions")
def test_install_appimage_read_only_location_leaves_no_partial_file(appimage_update):
    downloaded, target, sig, public = appimage_update
    target.parent.chmod(0o555)
    try:
        with pytest.raises(um.UpgradeError):
            um.install_linux_appimage(str(downloaded), str(target), sig, APPIMAGE, public_key_hex=public)
        assert [p.name for p in target.parent.iterdir()] == [target.name]
    finally:
        target.parent.chmod(0o755)
    assert target.read_bytes() == b"old appimage"


# ── Tarball self-update ───────────────────────────────────────────────────────

ROOT = TARBALL[: -len(".tar.gz")]


def _add(archive: tarfile.TarFile, name: str, data: bytes = b"", mode: int = 0o644, **extra) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = mode
    for key, value in extra.items():
        setattr(info, key, value)
    archive.addfile(info, io.BytesIO(data) if data else None)


def _tarball(path: Path, build) -> Path:
    with tarfile.open(path, "w:gz") as archive:
        build(archive)
    return path


def _good_tarball(archive: tarfile.TarFile) -> None:
    _add(archive, ROOT, type=tarfile.DIRTYPE, mode=0o755)
    _add(archive, f"{ROOT}/ATBCmder", b"#!/bin/sh\necho new\n", mode=0o755)
    # "data" rather than "atbcmder": macOS test runners use a case-insensitive file system,
    # where an "atbcmder" folder would collide with the "ATBCmder" executable.
    _add(archive, f"{ROOT}/data", type=tarfile.DIRTYPE, mode=0o755)
    _add(archive, f"{ROOT}/data/data.txt", b"new data")
    _add(archive, f"{ROOT}/link", type=tarfile.SYMTYPE, linkname="data/data.txt")


@pytest.fixture
def tarball_install(tmp_path):
    private_key, public = _keypair()
    install_dir = tmp_path / "opt" / "atbcmder"
    install_dir.mkdir(parents=True)
    (install_dir / "ATBCmder").write_text("old")
    (install_dir / "install_source").write_text("tarball\n")
    downloads = tmp_path / "dl"
    downloads.mkdir()
    return private_key, public, install_dir, downloads


def test_install_tarball_swaps_in_new_tree(tarball_install):
    private_key, public, install_dir, downloads = tarball_install
    archive = _tarball(downloads / TARBALL, _good_tarball)
    sig = _sign(private_key, archive, TARBALL)
    assert um.install_linux_tarball(str(archive), str(install_dir), sig, TARBALL, public_key_hex=public)
    assert (install_dir / "data" / "data.txt").read_text() == "new data"
    assert os.access(install_dir / "ATBCmder", os.X_OK)
    assert (install_dir / "install_source").read_text() == "tarball\n"
    assert sorted(p.name for p in install_dir.parent.iterdir()) == ["atbcmder"]


def test_install_arm64_tarball_with_launcher(tarball_install):
    private_key, public, install_dir, downloads = tarball_install
    root = ARM64_TARBALL[: -len(".tar.gz")]

    def build(archive: tarfile.TarFile) -> None:
        _add(archive, root, type=tarfile.DIRTYPE, mode=0o755)
        _add(archive, f"{root}/ATBCmder", b"#!/bin/sh\necho arm64\n", mode=0o755)
        _add(archive, f"{root}/bin", type=tarfile.DIRTYPE, mode=0o755)
        _add(archive, f"{root}/bin/atbcmder", b"#!/bin/sh\nexec ../ATBCmder\n", mode=0o755)
        _add(archive, f"{root}/install_source", b"tarball\n")
        _add(archive, f"{root}/README.txt", b"glibc >= 2.31\n")

    archive = _tarball(downloads / ARM64_TARBALL, build)
    sig = _sign(private_key, archive, ARM64_TARBALL)
    assert um.install_linux_tarball(str(archive), str(install_dir), sig, ARM64_TARBALL, public_key_hex=public)
    assert (install_dir / "ATBCmder").read_text() == "#!/bin/sh\necho arm64\n"
    assert os.access(install_dir / "bin" / "atbcmder", os.X_OK)
    assert (install_dir / "install_source").read_text() == "tarball\n"


@pytest.mark.parametrize(
    "build",
    [
        lambda a: (_good_tarball(a), _add(a, "/etc/evil", b"x")),
        lambda a: (_good_tarball(a), _add(a, f"{ROOT}/../evil", b"x")),
        lambda a: (_good_tarball(a), _add(a, "other/file", b"x")),
        lambda a: (_good_tarball(a), _add(a, f"{ROOT}/esc", type=tarfile.SYMTYPE, linkname="../../etc/passwd")),
        lambda a: (_good_tarball(a), _add(a, f"{ROOT}/abs", type=tarfile.SYMTYPE, linkname="/etc/passwd")),
        lambda a: (_good_tarball(a), _add(a, f"{ROOT}/hard", type=tarfile.LNKTYPE, linkname="etc/passwd")),
        lambda a: (_good_tarball(a), _add(a, f"{ROOT}/dev", type=tarfile.CHRTYPE)),
        lambda a: _add(a, f"{ROOT}/data/data.txt", b"no executable"),
    ],
    ids=["absolute", "dotdot", "second-root", "symlink-escape", "symlink-absolute", "hardlink-escape",
         "device", "no-executable"],
)
def test_install_tarball_rejects_unsafe_archives(tarball_install, build):
    private_key, public, install_dir, downloads = tarball_install
    archive = _tarball(downloads / TARBALL, build)
    sig = _sign(private_key, archive, TARBALL)
    with pytest.raises(um.UpgradeError):
        um.install_linux_tarball(str(archive), str(install_dir), sig, TARBALL, public_key_hex=public)
    assert (install_dir / "ATBCmder").read_text() == "old"
    assert sorted(p.name for p in install_dir.parent.iterdir()) == ["atbcmder"]


def test_install_tarball_rejects_bad_signature(tarball_install):
    _private_key, public, install_dir, downloads = tarball_install
    archive = _tarball(downloads / TARBALL, _good_tarball)
    other_key, _ = _keypair()
    with pytest.raises(um.UpgradeError):
        um.install_linux_tarball(str(archive), str(install_dir), _sign(other_key, archive, TARBALL), TARBALL,
                                 public_key_hex=public)
    assert (install_dir / "ATBCmder").read_text() == "old"


def test_install_tarball_restores_old_install_when_swap_fails(tarball_install, monkeypatch):
    private_key, public, install_dir, downloads = tarball_install
    archive = _tarball(downloads / TARBALL, _good_tarball)
    sig = _sign(private_key, archive, TARBALL)
    real_rename = os.rename

    def flaky_rename(src, dst):
        if str(dst) == str(install_dir):
            if str(src).endswith(".update-backup"):
                return real_rename(src, dst)
            raise OSError("disk full")
        return real_rename(src, dst)

    monkeypatch.setattr(um.os, "rename", flaky_rename)
    with pytest.raises(um.UpgradeError):
        um.install_linux_tarball(str(archive), str(install_dir), sig, TARBALL, public_key_hex=public)
    assert (install_dir / "ATBCmder").read_text() == "old"
    assert sorted(p.name for p in install_dir.parent.iterdir()) == ["atbcmder"]


# ── Install dispatch ──────────────────────────────────────────────────────────


def test_install_worker_dispatches_by_platform_and_source(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(um, "install_dmg", lambda path: calls.append(("dmg", path)) or True)
    monkeypatch.setattr(
        um,
        "install_linux_appimage",
        lambda *a, **k: calls.append(("appimage", *a, k.get("expected_sha256"))) or True,
    )
    monkeypatch.setattr(
        um,
        "install_linux_tarball",
        lambda *a, **k: calls.append(("tarball", *a, k.get("expected_sha256"))) or True,
    )
    downloaded = tmp_path / APPIMAGE
    downloaded.write_bytes(b"x")
    sha = "a" * 64
    (tmp_path / (APPIMAGE + ".sig")).write_bytes(b"sig")
    (tmp_path / (APPIMAGE + ".sha256")).write_text(sha + "\n", encoding="utf-8")

    # Scheme A (no public key): reads .sha256 sidecar or explicit expected_sha256.
    monkeypatch.setattr(um.update_signing, "LINUX_UPDATE_PUBLIC_KEY_HEX", "")
    for kwargs in (
        {"platform_name": "darwin"},
        {"platform_name": "linux", "install_source": "appimage", "target": "/apps/a.AppImage"},
        {
            "platform_name": "linux",
            "install_source": "tarball",
            "target": "/opt/atbcmder",
            "sig_data": b"s2",
            "expected_sha256": "b" * 64,
        },
    ):
        worker = um.InstallWorker(str(downloaded), **kwargs)
        ok, errors = [], []
        worker.installed.connect(ok.append)
        worker.error.connect(errors.append)
        worker.run()
        assert ok == [True] and not errors

    assert calls == [
        ("dmg", str(downloaded)),
        ("appimage", str(downloaded), "/apps/a.AppImage", b"sig", APPIMAGE, sha),
        ("tarball", str(downloaded), "/opt/atbcmder", b"s2", APPIMAGE, "b" * 64),
    ]

    # When a signing key is configured, InstallWorker requires .sig instead of .sha256.
    calls.clear()
    _priv, pub = _keypair()
    monkeypatch.setattr(um.update_signing, "LINUX_UPDATE_PUBLIC_KEY_HEX", pub)
    worker = um.InstallWorker(str(downloaded), platform_name="linux", install_source="appimage", target="/apps/a.AppImage")
    ok, errors = [], []
    worker.installed.connect(ok.append)
    worker.error.connect(errors.append)
    worker.run()
    assert ok == [True] and not errors
    assert calls == [("appimage", str(downloaded), "/apps/a.AppImage", b"sig", APPIMAGE, None)]


@pytest.mark.parametrize("source", ["deb", "rpm", "aur", "unknown"])
def test_install_worker_refuses_package_manager_installs(tmp_path, source):
    worker = um.InstallWorker(str(tmp_path / "x"), platform_name="linux", install_source=source,
                              target=str(tmp_path))
    errors = []
    worker.error.connect(errors.append)
    worker.run()
    assert len(errors) == 1
