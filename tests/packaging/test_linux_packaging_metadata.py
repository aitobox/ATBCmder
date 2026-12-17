"""Linux packaging templates: dual-license files, desktop entry, AppRun, nfpm recipe and the AUR PKGBUILD."""

from __future__ import annotations

import configparser
import hashlib
import os

import pytest
import yaml

from scripts.linux import render_aur_pkgbuild
from tests._paths import REPO_ROOT

LINUX_PACKAGING = REPO_ROOT / "packaging" / "linux"
NFPM_LICENSE_ID = "AGPL-3.0-only OR LicenseRef-ATBCmder-Commercial"
AUR_LICENSE_EXPR = "license=('AGPL-3.0-only' 'LicenseRef-ATBCmder-Commercial')"
TARBALL_URL = "https://github.com/aitobox/ATBCmder/releases/download/${pkgver}/ATBCmder-${pkgver}-linux-x86_64.tar.gz"


def test_dual_license_files_exist_and_identify_agplv3_and_commercial():
    assert not (LINUX_PACKAGING / "EULA.txt").exists()
    agpl_text = (REPO_ROOT / "LICENSE").read_bytes().decode("utf-8")
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in agpl_text
    assert "Version 3, 19 November 2007" in agpl_text

    commercial_text = (REPO_ROOT / "docs" / "LICENSE-COMMERCIAL.md").read_bytes().decode("utf-8")
    assert "ATBCmder" in commercial_text
    assert "AiToBox" in commercial_text
    assert "LicenseRef-ATBCmder-Commercial" in commercial_text


def test_desktop_entry_has_required_freedesktop_keys():
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # keep key case
    parser.read(LINUX_PACKAGING / "atbcmder.desktop", encoding="utf-8")
    entry = parser["Desktop Entry"]
    assert entry["Type"] == "Application"
    assert entry["Name"] == "ATBCmder"
    assert entry["Exec"] == "atbcmder %U"
    assert entry["Icon"] == "atbcmder"
    assert entry["Categories"] == "System;FileTools;FileManager;"
    assert entry["MimeType"] == "inode/directory;"
    assert entry["StartupWMClass"] == "ATBCmder"
    assert entry["Terminal"] == "false"


def test_apprun_is_executable_and_prefers_wayland_then_x11():
    apprun = LINUX_PACKAGING / "AppRun"
    text = apprun.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh")
    assert os.access(apprun, os.X_OK)
    assert 'QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-wayland;xcb}"' in text
    assert 'exec "$HERE/ATBCmder" "$@"' in text


def test_nfpm_recipe_declares_license_and_install_layout():
    recipe = yaml.safe_load((LINUX_PACKAGING / "nfpm.yaml").read_text(encoding="utf-8"))
    assert recipe["name"] == "atbcmder"
    assert recipe["arch"] == "${NFPM_ARCH}"
    assert recipe["license"] == NFPM_LICENSE_ID
    assert recipe["version"] == "${APP_VERSION}"
    destinations = {item["dst"]: item for item in recipe["contents"]}
    assert "/opt/atbcmder" in destinations
    symlink = destinations["/usr/bin/atbcmder"]
    assert symlink["type"] == "symlink"
    assert symlink["src"] == "/opt/atbcmder/ATBCmder"
    assert "/usr/share/applications/atbcmder.desktop" in destinations
    assert "/usr/share/icons/hicolor/scalable/apps/atbcmder.svg" in destinations
    assert "/usr/share/icons/hicolor/256x256/apps/atbcmder.png" in destinations
    assert "/usr/share/licenses/atbcmder/LICENSE" in destinations
    assert "/usr/share/licenses/atbcmder/LICENSE-COMMERCIAL.md" in destinations
    for item in recipe["contents"]:
        if item.get("type") != "symlink" and item["src"].startswith("./") and "build/" not in item["src"]:
            assert (REPO_ROOT / item["src"]).is_file(), item["src"]
    assert set(recipe["overrides"]) == {"deb", "rpm"}
    for pkg in ("libglib2.0-0", "libgssapi-krb5-2", "libpulse0"):
        assert pkg in recipe["overrides"]["deb"]["depends"]
    for pkg in ("libglib-2.0.so.0()(64bit)", "libgthread-2.0.so.0()(64bit)",
                "libgssapi_krb5.so.2()(64bit)", "libpulse.so.0()(64bit)"):
        assert pkg in recipe["overrides"]["rpm"]["depends"]


def test_aur_pkgbuild_renders_version_checksum_license_and_install_source(tmp_path):
    checksum = hashlib.sha256(b"tarball").hexdigest()
    text = render_aur_pkgbuild.render("3.4.0", checksum)
    assert "@PKGVER@" not in text and "@SHA256@" not in text
    assert "pkgver=3.4.0" in text
    assert f"sha256sums=('{checksum}')" in text
    assert AUR_LICENSE_EXPR in text
    assert f'source=("{TARBALL_URL}")' in text
    assert "printf 'aur\\n' > \"${pkgdir}/opt/atbcmder/install_source\"" in text
    assert '"${pkgdir}/usr/share/licenses/${pkgname}/LICENSE"' in text
    assert '"${pkgdir}/usr/share/licenses/${pkgname}/LICENSE-COMMERCIAL.md"' in text


def test_aur_renderer_cli_checksums_tarball_and_writes_output(tmp_path):
    tarball = tmp_path / "ATBCmder-3.4.0-linux-x86_64.tar.gz"
    tarball.write_bytes(b"not really a tarball")
    output = tmp_path / "out" / "PKGBUILD"
    srcinfo = tmp_path / "out" / ".SRCINFO"
    assert render_aur_pkgbuild.main([
        "--version", "3.4.0",
        "--tarball", str(tarball),
        "--output", str(output),
        "--srcinfo-output", str(srcinfo),
    ]) == 0
    expected = hashlib.sha256(tarball.read_bytes()).hexdigest()
    assert f"sha256sums=('{expected}')" in output.read_text(encoding="utf-8")
    srcinfo_text = srcinfo.read_text(encoding="utf-8")
    assert "pkgbase = atbcmder-bin" in srcinfo_text
    assert "\tpkgver = 3.4.0" in srcinfo_text
    assert f"\tsource = https://github.com/aitobox/ATBCmder/releases/download/3.4.0/ATBCmder-3.4.0-linux-x86_64.tar.gz" in srcinfo_text
    assert f"\tsha256sums = {expected}" in srcinfo_text
    assert "\npkgname = atbcmder-bin\n" in srcinfo_text


@pytest.mark.parametrize(("version", "checksum"), [("3.4", "a" * 64), ("3.4.0", "xyz"), ("v3.4.0", "a" * 64)])
def test_aur_renderer_rejects_bad_version_or_checksum(version, checksum):
    with pytest.raises(ValueError):
        render_aur_pkgbuild.render(version, checksum)
