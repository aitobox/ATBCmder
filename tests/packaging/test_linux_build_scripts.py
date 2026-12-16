"""Linux build scripts: atbsys bridge, Nuitka bundle, pruning and the multi-format packager."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile

import pytest

from tests._paths import REPO_ROOT

LINUX_SCRIPTS = REPO_ROOT / "scripts" / "linux"
SHELL_SCRIPTS = (
    "build_atbsys_linux.sh",
    "build_nuitka_linux.sh",
    "prune_linux_bundle.sh",
    "package_all_linux.sh",
)
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux-only: GNU tools")


@pytest.mark.parametrize("name", SHELL_SCRIPTS)
def test_linux_shell_scripts_are_executable_and_parse(name):
    script = LINUX_SCRIPTS / name
    assert os.access(script, os.X_OK)
    subprocess.run(["bash", "-n", str(script)], check=True)


def test_atbsys_build_is_static_trimmed_linux_amd64():
    text = (LINUX_SCRIPTS / "build_atbsys_linux.sh").read_text(encoding="utf-8")
    assert "CGO_ENABLED=0 GOOS=linux" in text
    assert 'GOARCH="$TARGET_ARCH"' in text and "${GOARCH:-amd64}" in text
    assert 'go build -trimpath -ldflags="-s -w"' in text
    assert "statically" in text
    assert '"$OUTPUT" --version' in text


def test_nuitka_build_pins_version_and_bundles_linux_qt_plugins_and_data():
    text = (LINUX_SCRIPTS / "build_nuitka_linux.sh").read_text(encoding="utf-8")
    assert 'NUITKA_VERSION="4.2.2"' in text
    assert "--standalone" in text and "--enable-plugin=pyside6" in text
    assert "--output-filename=ATBCmder" in text
    for family in ("platforms", "platforminputcontexts", "wayland-shell-integration", "xcbglintegrations",
                   "imageformats", "iconengines", "tls"):
        assert family in text, family
    for data in ("src/atbcmder/resources=atbcmder/resources", "src/atbcmder/locale=atbcmder/locale",
                 "resource=resource", "LICENSE=LICENSE", "docs/LICENSE-COMMERCIAL.md=LICENSE-COMMERCIAL.md"):
        assert data in text, data
    for module in ("objc", "AppKit", "Foundation", "Cocoa", "CoreServices", "FSEvents", "Quartz", "xattr",
                   "pytest", "hypothesis"):
        assert f"--nofollow-import-to={module}" in text, module
    assert "--include-package=AppKit" not in text
    assert 'install -m 0755 "$ATBSYS_BIN" "$DIST_DIR/atbsys"' in text


def _fake_dist(build_dir):
    dist = build_dir / "atbcmder.dist"
    dist.mkdir(parents=True)
    for name in ("ATBCmder", "atbsys"):
        (dist / name).write_text("#!/bin/sh\necho fake\n", encoding="utf-8")
        (dist / name).chmod(0o755)
    return dist


def _write_tool(path, body):
    path.write_text("#!/bin/bash\nset -e\n" + body, encoding="utf-8")
    path.chmod(0o755)


@linux_only
def test_package_all_produces_every_format_with_its_install_source(tmp_path):
    build_dir = tmp_path / "build"
    _fake_dist(build_dir)
    tools = tmp_path / "tools"
    tools.mkdir()
    # nfpm: record the staged marker and config, then write the target package.
    _write_tool(tools / "nfpm", """
while [ $# -gt 0 ]; do case "$1" in --config) cfg=$2; shift;; --packager) kind=$2; shift;; --target) out=$2; shift;; esac; shift; done
stage=$(awk '$2 == "src:" && $3 ~ /stage[/]atbcmder$/ {print $3; exit}' "$cfg")
printf '%s %s %s\\n' "$kind" "$(cat "$stage/install_source")" "$APP_VERSION" > "$out"
""")
    _write_tool(tools / "appimagetool", """
appdir=$2; out=$3
test "$1" = --no-appstream; test "$ARCH" = x86_64; test -x "$appdir/AppRun"; test -f "$appdir/atbcmder.desktop"
cat "$appdir/install_source" > "$out"
""")
    env = dict(os.environ, LINUX_BUILD_DIR=str(build_dir), APP_VERSION="9.8.7", PYTHON_BIN=sys.executable,
               NFPM=str(tools / "nfpm"), APPIMAGETOOL=str(tools / "appimagetool"))
    subprocess.run(["bash", str(LINUX_SCRIPTS / "package_all_linux.sh")], check=True, env=env,
                   cwd=REPO_ROOT, capture_output=True)

    out = build_dir / "out"
    tarball = out / "ATBCmder-9.8.7-linux-x86_64.tar.gz"
    with tarfile.open(tarball) as archive:
        top = "ATBCmder-9.8.7-linux-x86_64"
        names = set(archive.getnames())
        for member in ("ATBCmder", "atbsys", "LICENSE", "LICENSE-COMMERCIAL.md", "atbcmder.desktop",
                       "atbcmder.svg", "atbcmder.png"):
            assert f"{top}/{member}" in names, member
        marker = archive.extractfile(f"{top}/install_source")
        assert marker is not None and marker.read() == b"tarball\n"
    assert (out / "ATBCmder-9.8.7-x86_64.AppImage").read_text() == "appimage\n"
    assert (out / "atbcmder_9.8.7_amd64.deb").read_text() == "deb deb 9.8.7\n"
    assert (out / "atbcmder-9.8.7-1.x86_64.rpm").read_text() == "rpm rpm 9.8.7\n"
    pkgbuild = (out / "PKGBUILD").read_text(encoding="utf-8")
    assert "pkgver=9.8.7" in pkgbuild
    assert hashlib.sha256(tarball.read_bytes()).hexdigest() in pkgbuild


@linux_only
def test_package_all_refuses_a_bundle_without_the_bridge(tmp_path):
    build_dir = tmp_path / "build"
    (_fake_dist(build_dir) / "atbsys").unlink()
    env = dict(os.environ, LINUX_BUILD_DIR=str(build_dir), APP_VERSION="1.2.3", PYTHON_BIN=sys.executable)
    result = subprocess.run(["bash", str(LINUX_SCRIPTS / "package_all_linux.sh")], env=env, cwd=REPO_ROOT,
                            capture_output=True, text=True)
    assert result.returncode != 0
    assert "atbsys is missing" in result.stderr


@linux_only
@pytest.mark.skipif(shutil.which("readelf") is None, reason="needs readelf")
def test_prune_drops_unused_qt_modules_and_compiled_po_sources(tmp_path):
    dist = _fake_dist(tmp_path)
    locale = dist / "atbcmder" / "locale" / "de" / "LC_MESSAGES"
    locale.mkdir(parents=True)
    (locale / "atbcmder.po").write_text("po", encoding="utf-8")
    (locale / "atbcmder.mo").write_bytes(b"mo")
    orphan = dist / "atbcmder" / "locale" / "xx.po"
    orphan.write_text("po", encoding="utf-8")
    for lib in ("libQt6Quick.so.6", "libQt6Qml.so.6", "libQt63DCore.so.6", "libQt6Widgets.so.6"):
        (dist / lib).write_bytes(b"not elf")
    documents = dist / "googleapiclient" / "discovery_cache" / "documents"
    documents.mkdir(parents=True)
    (documents / "drive.v3.json").write_text("{}", encoding="utf-8")
    (documents / "gmail.v1.json").write_text("{}", encoding="utf-8")

    subprocess.run(["bash", str(LINUX_SCRIPTS / "prune_linux_bundle.sh"), str(dist)], check=True,
                   capture_output=True, env=dict(os.environ, BUILD_WEBENGINE="0"))

    assert not (locale / "atbcmder.po").exists() and (locale / "atbcmder.mo").exists()
    assert orphan.exists()
    assert not (dist / "libQt6Quick.so.6").exists()
    assert not (dist / "libQt6Qml.so.6").exists()
    assert not (dist / "libQt63DCore.so.6").exists()
    assert (dist / "libQt6Widgets.so.6").exists()
    assert (documents / "drive.v3.json").exists() and not (documents / "gmail.v1.json").exists()
