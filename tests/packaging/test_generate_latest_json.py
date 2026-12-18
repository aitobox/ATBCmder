"""Tests for scripts/ci/generate_latest_json.py."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.ci import generate_latest_json as glj


def test_build_manifest_preserves_bare_tag_and_records_sig_urls(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()

    arm_dmg = assets / "ATBCmder-3.6.0-macos-arm64.dmg"
    x86_dmg = assets / "ATBCmder-3.6.0-macos-x86_64.dmg"
    appimage = assets / "ATBCmder-3.6.0-linux-x86_64.AppImage"
    tarball_x86 = assets / "ATBCmder-3.6.0-linux-x86_64.tar.gz"
    tarball_arm = assets / "ATBCmder-3.6.0-linux-arm64.tar.gz"
    deb_x86 = assets / "ATBCmder-3.6.0-linux-x86_64.deb"
    deb_arm = assets / "ATBCmder-3.6.0-linux-arm64.deb"
    rpm_x86 = assets / "ATBCmder-3.6.0-linux-x86_64.rpm"
    rpm_arm = assets / "ATBCmder-3.6.0-linux-arm64.rpm"

    for p, content in (
        (arm_dmg, b"arm-dmg"),
        (x86_dmg, b"x86-dmg"),
        (appimage, b"appimage"),
        (tarball_x86, b"tar-x86"),
        (tarball_arm, b"tar-arm"),
        (deb_x86, b"deb-x86"),
        (deb_arm, b"deb-arm"),
        (rpm_x86, b"rpm-x86"),
        (rpm_arm, b"rpm-arm"),
    ):
        p.write_bytes(content)

    # Signed AppImage and tarball, unsigned deb/rpm/dmg.
    (assets / f"{appimage.name}.sig").write_text("ab" * 64 + "\n", encoding="utf-8")
    (assets / f"{tarball_x86.name}.sig").write_text("cd" * 64 + "\n", encoding="utf-8")

    notes_src = tmp_path / "ReleaseNote_en.md"
    notes_src.write_text(
        "CurrentVersion: 3.6.0\n\n## 3.6.0 (2026-12-18)\n\n- Standardized package names\n\n## 3.5.0 (2026-12-16)\n\n- Old\n",
        encoding="utf-8",
    )

    out_json = assets / "latest.json"
    out_sums = assets / "checksums.txt"
    rc = glj.main([
        "--version", "3.6.0",
        "--tag", "3.6.0",
        "--repo", "aitobox/ATBCmder",
        "--artifacts-dir", str(assets),
        "--release-notes-source", str(notes_src),
        "--notes-output", str(tmp_path / "dist" / "release_notes.md"),
        "--write-sidecars",
        "--platform", "darwin-aarch64=*-macos-arm64.dmg",
        "--platform", "darwin-x86_64=*-macos-x86_64.dmg",
        "--platform", "linux-x86_64=*-linux-x86_64.AppImage",
        "--platform", "linux-x86_64-tarball=*-linux-x86_64.tar.gz",
        "--platform", "linux-x86_64-deb=*-linux-x86_64.deb",
        "--platform", "linux-x86_64-rpm=*-linux-x86_64.rpm",
        "--optional-platform", "linux-aarch64-tarball=*-linux-arm64.tar.gz",
        "--optional-platform", "linux-aarch64=*-linux-arm64.tar.gz",
        "--optional-platform", "linux-aarch64-deb=*-linux-arm64.deb",
        "--optional-platform", "linux-aarch64-rpm=*-linux-arm64.rpm",
        "--pub-date", "2026-12-18T08:00:00.000Z",
        "--output", str(out_json),
        "--checksums-output", str(out_sums),
    ])
    assert rc == 0

    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["version"] == "3.6.0"
    assert data["notes"] == "- Standardized package names"
    assert data["pub_date"] == "2026-12-18T08:00:00.000Z"
    assert data["release_url"] == "https://github.com/aitobox/ATBCmder/releases/tag/3.6.0"

    plats = data["platforms"]
    assert plats["darwin-aarch64"] == {
        "checksum": hashlib.sha256(b"arm-dmg").hexdigest(),
        "url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-macos-arm64.dmg",
        "format": "dmg",
    }
    assert plats["linux-x86_64"] == {
        "checksum": hashlib.sha256(b"appimage").hexdigest(),
        "url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-linux-x86_64.AppImage",
        "format": "appimage",
        "sig_url": "https://github.com/aitobox/ATBCmder/releases/download/3.6.0/ATBCmder-3.6.0-linux-x86_64.AppImage.sig",
    }
    assert plats["linux-aarch64-tarball"]["format"] == "tar.gz"
    assert plats["linux-aarch64-deb"]["url"].endswith("/ATBCmder-3.6.0-linux-arm64.deb")
    assert plats["linux-aarch64-rpm"]["url"].endswith("/ATBCmder-3.6.0-linux-arm64.rpm")
    assert "sig_url" not in plats["linux-x86_64-deb"]

    # Missing .sha256 sidecars were written
    arm_sidecar = assets / "ATBCmder-3.6.0-macos-arm64.dmg.sha256"
    assert arm_sidecar.is_file()
    assert arm_sidecar.read_text(encoding="utf-8").startswith(hashlib.sha256(b"arm-dmg").hexdigest())

    # checksums.txt covers all 9 artifacts
    sum_lines = [ln for ln in out_sums.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(sum_lines) == 9


def test_optional_platform_skips_missing_and_v_tag_is_preserved(tmp_path, monkeypatch):
    assets = tmp_path / "assets"
    assets.mkdir()
    dmg = assets / "ATBCmder-3.5.0-arm64.dmg"
    dmg.write_bytes(b"dmg")

    runner_temp = tmp_path / "runner_temp"
    runner_temp.mkdir()
    monkeypatch.setenv("RUNNER_TEMP", str(runner_temp))

    out_json = assets / "latest.json"
    rc = glj.main([
        "--version", "v3.5.0",
        "--tag", "v3.5.0",
        "--repo", "aitobox/ATBCmder",
        "--artifacts-dir", str(assets),
        "--release-notes-source", str(tmp_path / "missing_notes.md"),
        "--notes-output", str(tmp_path / "dist" / "release_notes.md"),
        "--platform", "darwin-aarch64=*arm64*.dmg",
        "--optional-platform", "linux-aarch64-tarball=*-linux-arm64.tar.gz",
        "--output", str(out_json),
    ])
    assert rc == 0
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["version"] == "3.5.0"
    assert data["platforms"]["darwin-aarch64"]["url"].endswith("/releases/download/v3.5.0/ATBCmder-3.5.0-arm64.dmg")
    assert "linux-aarch64-tarball" not in data["platforms"]
    assert "Release v3.5.0" in (runner_temp / "release_notes.md").read_text(encoding="utf-8")


def test_required_missing_artifact_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        glj.main([
            "--version", "3.4.0",
            "--repo", "aitobox/ATBCmder",
            "--artifacts-dir", str(tmp_path),
            "--platform", "darwin-aarch64=*arm64*.dmg",
        ])
