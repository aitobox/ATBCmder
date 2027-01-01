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
    "bundle_portable_libs.sh",
    "build_linux_repos.sh",
    "publish_aur.sh",
)
LAUNCHER = REPO_ROOT / "packaging" / "linux" / "bin-atbcmder"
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
    assert "-buildvcs=false" in text
    assert "statically" in text
    assert '"$OUTPUT" --version' in text


def test_nuitka_build_pins_version_and_bundles_linux_qt_plugins_and_data():
    text = (LINUX_SCRIPTS / "build_nuitka_linux.sh").read_text(encoding="utf-8")
    assert 'NUITKA_VERSION="4.2.2"' in text
    assert "--standalone" in text and "--lto=no" in text and "--enable-plugin=pyside6" in text
    assert "--low-memory" in text
    assert "--output-filename=ATBCmder" in text
    for family in ("platforms", "platforminputcontexts", "wayland-shell-integration", "xcbglintegrations",
                   "imageformats", "iconengines", "tls"):
        assert family in text, family
    for data in ("src/atbcmder/resources=atbcmder/resources", "src/atbcmder/locale=atbcmder/locale",
                 "resource=resource", "LICENSE=LICENSE", "docs/LICENSE-COMMERCIAL.md=LICENSE-COMMERCIAL.md"):
        assert data in text, data
    for module in ("objc", "AppKit", "Foundation", "Cocoa", "CoreServices", "FSEvents", "Quartz", "xattr",
                   "pytest", "hypothesis", "dropbox",
                   "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets",
                   "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtCharts",
                   "PySide6.QtDesigner", "PySide6.QtSql", "PySide6.QtTest",
                   "tkinter", "_tkinter", "PIL.ImageTk", "PIL._tkinter_finder",
                   "ruff", "pyright"):
        assert f"--nofollow-import-to={module}" in text, module
    assert "--nofollow-import-to=unittest" not in text
    assert "--include-package=dropbox" not in text
    assert "--no-deployment-flag=excluded-module-usage" in text
    for pkg in ("requests", "urllib3", "stone"):
        assert f"--include-package={pkg}" in text, pkg
    assert "$DIST_DIR/dropbox" in text
    assert "--include-package=AppKit" not in text
    assert 'install -m 0755 "$ATBSYS_BIN" "$DIST_DIR/atbsys"' in text
    assert 'scripts/linux/bundle_portable_libs.sh" "$DIST_DIR"' in text
    assert "static-libs-for-embedding-only.tar.xz" in text
    assert "SKIP_BUNDLE_PORTABLE_LIBS" in text


def test_tarball_launcher_resolves_symlinks_and_defaults_the_qt_platform():
    assert os.access(LAUNCHER, os.X_OK)
    subprocess.run(["sh", "-n", str(LAUNCHER)], check=True)
    text = LAUNCHER.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh\n")
    assert 'readlink -f "$0"' in text
    assert 'export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-wayland;xcb}"' in text
    assert 'exec "$APP_DIR/ATBCmder" "$@"' in text


@linux_only
def test_tarball_launcher_runs_the_app_through_a_symlink(tmp_path):
    app = tmp_path / "ATBCmder-1.0.0-linux-x86_64"
    (app / "bin").mkdir(parents=True)
    shutil.copy2(LAUNCHER, app / "bin" / "atbcmder")
    (app / "ATBCmder").write_text('#!/bin/sh\necho "$QT_QPA_PLATFORM|$*"\n', encoding="utf-8")
    (app / "ATBCmder").chmod(0o755)
    link = tmp_path / "atbcmder"
    link.symlink_to(app / "bin" / "atbcmder")
    env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}
    result = subprocess.run([str(link), "--version"], check=True, env=env, capture_output=True, text=True)
    assert result.stdout == "wayland;xcb|--version\n"


def _fake_dist(build_dir):
    dist = build_dir / "atbcmder.dist"
    dist.mkdir(parents=True)
    for name in ("ATBCmder", "atbsys"):
        (dist / name).write_text("#!/bin/sh\necho fake\n", encoding="utf-8")
        (dist / name).chmod(0o755)
    fonts = dist / "atboffice" / "resources" / "fonts"
    fonts.mkdir(parents=True)
    (fonts / "Carlito-Regular.ttf").write_bytes(b"font")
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
               NFPM=str(tools / "nfpm"), APPIMAGETOOL=str(tools / "appimagetool"), TARGET_ARCH="x86_64")
    env.pop("PACKAGE_FORMATS", None)
    subprocess.run(["bash", str(LINUX_SCRIPTS / "package_all_linux.sh")], check=True, env=env,
                   cwd=REPO_ROOT, capture_output=True)

    out = build_dir / "out"
    tarball = out / "ATBCmder-9.8.7-linux-x86_64.tar.gz"
    with tarfile.open(tarball) as archive:
        top = "ATBCmder-9.8.7-linux-x86_64"
        names = set(archive.getnames())
        for member in ("ATBCmder", "atbsys", "LICENSE", "LICENSE-COMMERCIAL.md", "atbcmder.desktop",
                       "atbcmder.svg", "atbcmder.png", "bin/atbcmder", "README.txt"):
            assert f"{top}/{member}" in names, member
        marker = archive.extractfile(f"{top}/install_source")
        assert marker is not None and marker.read() == b"tarball\n"
        assert archive.getmember(f"{top}/bin/atbcmder").mode & 0o777 == 0o755
        readme_file = archive.extractfile(f"{top}/README.txt")
        assert readme_file is not None
        readme = readme_file.read().decode("utf-8")
    assert "ATBCmder 9.8.7 for Linux (x86_64)" in readme
    assert "glibc >= 2.28" in readme and "GLIBCXX >= 3.4.25" in readme
    assert "@" not in readme
    assert (out / "ATBCmder-9.8.7-linux-x86_64.AppImage").read_text() == "appimage\n"
    assert (out / "ATBCmder-9.8.7-linux-x86_64.deb").read_text() == "deb deb 9.8.7\n"
    assert (out / "ATBCmder-9.8.7-linux-x86_64.rpm").read_text() == "rpm rpm 9.8.7\n"
    pkgbuild = (out / "PKGBUILD").read_text(encoding="utf-8")
    assert "pkgver=9.8.7" in pkgbuild
    assert hashlib.sha256(tarball.read_bytes()).hexdigest() in pkgbuild
    srcinfo = (out / ".SRCINFO").read_text(encoding="utf-8")
    assert "pkgbase = atbcmder-bin" in srcinfo
    assert "\tpkgver = 9.8.7" in srcinfo


@linux_only
def test_package_all_arm64_produces_tarball_deb_and_rpm(tmp_path):
    build_dir = tmp_path / "build"
    _fake_dist(build_dir)
    tools = tmp_path / "tools"
    tools.mkdir()
    _write_tool(tools / "nfpm", """
while [ $# -gt 0 ]; do case "$1" in --config) cfg=$2; shift;; --packager) kind=$2; shift;; --target) out=$2; shift;; esac; shift; done
stage=$(awk '$2 == "src:" && $3 ~ /stage[/]atbcmder$/ {print $3; exit}' "$cfg")
printf '%s %s %s %s\\n' "$kind" "$(cat "$stage/install_source")" "$NFPM_ARCH" "$APP_VERSION" > "$out"
""")
    env = dict(os.environ, LINUX_BUILD_DIR=str(build_dir), APP_VERSION="9.8.7", PYTHON_BIN=sys.executable,
               NFPM=str(tools / "nfpm"), APPIMAGETOOL="/nonexistent/appimagetool", TARGET_ARCH="arm64")
    env.pop("PACKAGE_FORMATS", None)
    subprocess.run(["bash", str(LINUX_SCRIPTS / "package_all_linux.sh")], check=True, env=env,
                   cwd=REPO_ROOT, capture_output=True)

    out = build_dir / "out"
    assert sorted(path.name for path in out.iterdir()) == [
        "ATBCmder-9.8.7-linux-arm64.deb",
        "ATBCmder-9.8.7-linux-arm64.rpm",
        "ATBCmder-9.8.7-linux-arm64.tar.gz",
    ]
    assert (out / "ATBCmder-9.8.7-linux-arm64.deb").read_text() == "deb deb arm64 9.8.7\n"
    assert (out / "ATBCmder-9.8.7-linux-arm64.rpm").read_text() == "rpm rpm arm64 9.8.7\n"


@linux_only
def test_package_all_tarball_only_arm64(tmp_path):
    build_dir = tmp_path / "build"
    _fake_dist(build_dir)
    # No nfpm or appimagetool: the tarball-only path must not need them.
    env = dict(os.environ, LINUX_BUILD_DIR=str(build_dir), APP_VERSION="9.8.7", PYTHON_BIN=sys.executable,
               TARGET_ARCH="arm64", PACKAGE_FORMATS="tarball", NFPM="/nonexistent/nfpm",
               APPIMAGETOOL="/nonexistent/appimagetool")
    subprocess.run(["bash", str(LINUX_SCRIPTS / "package_all_linux.sh")], check=True, env=env,
                   cwd=REPO_ROOT, capture_output=True)

    out = build_dir / "out"
    assert sorted(path.name for path in out.iterdir()) == ["ATBCmder-9.8.7-linux-arm64.tar.gz"]
    top = "ATBCmder-9.8.7-linux-arm64"
    with tarfile.open(out / f"{top}.tar.gz") as archive:
        names = set(archive.getnames())
        for member in ("ATBCmder", "atbsys", "LICENSE", "LICENSE-COMMERCIAL.md", "bin/atbcmder", "README.txt"):
            assert f"{top}/{member}" in names, member
        marker = archive.extractfile(f"{top}/install_source")
        assert marker is not None and marker.read() == b"tarball\n"
        readme_file = archive.extractfile(f"{top}/README.txt")
        assert readme_file is not None
        readme = readme_file.read().decode("utf-8")
    assert "ATBCmder 9.8.7 for Linux (arm64)" in readme
    assert "glibc >= 2.31" in readme and "GLIBCXX >= 3.4.28" in readme
    assert "Raspberry Pi OS" in readme


@linux_only
@pytest.mark.parametrize(("arch", "formats", "message"), [
    ("riscv64", "tarball", "TARGET_ARCH must be x86_64 or arm64"),
    ("x86_64", "zip", "PACKAGE_FORMATS must be all or tarball"),
])
def test_package_all_rejects_unsupported_arch_and_format_combinations(tmp_path, arch, formats, message):
    build_dir = tmp_path / "build"
    _fake_dist(build_dir)
    env = dict(os.environ, LINUX_BUILD_DIR=str(build_dir), APP_VERSION="1.2.3", PYTHON_BIN=sys.executable,
               TARGET_ARCH=arch, PACKAGE_FORMATS=formats)
    result = subprocess.run(["bash", str(LINUX_SCRIPTS / "package_all_linux.sh")], env=env, cwd=REPO_ROOT,
                            capture_output=True, text=True)
    assert result.returncode != 0
    assert message in result.stderr


@linux_only
def test_package_all_refuses_a_bundle_without_the_bridge(tmp_path):
    build_dir = tmp_path / "build"
    (_fake_dist(build_dir) / "atbsys").unlink()
    env = dict(os.environ, LINUX_BUILD_DIR=str(build_dir), APP_VERSION="1.2.3", PYTHON_BIN=sys.executable)
    result = subprocess.run(["bash", str(LINUX_SCRIPTS / "package_all_linux.sh")], env=env, cwd=REPO_ROOT,
                            capture_output=True, text=True)
    assert result.returncode != 0
    assert "atbsys is missing" in result.stderr


def test_prune_script_drops_embedded_eglfs_plugins():
    text = (LINUX_SCRIPTS / "prune_linux_bundle.sh").read_text(encoding="utf-8")
    assert "PySide6/qt-plugins/egldeviceintegrations" in text


@linux_only
@pytest.mark.skipif(shutil.which("readelf") is None, reason="needs readelf")
def test_prune_drops_unused_qt_modules_and_compiled_po_sources(tmp_path):
    dist = _fake_dist(tmp_path)
    egl_plugins = dist / "PySide6" / "qt-plugins" / "egldeviceintegrations"
    egl_plugins.mkdir(parents=True)
    (egl_plugins / "libqeglfs-kms-integration.so").write_bytes(b"not elf")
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

    assert not egl_plugins.exists()
    assert not (locale / "atbcmder.po").exists() and (locale / "atbcmder.mo").exists()
    assert orphan.exists()
    assert not (dist / "libQt6Quick.so.6").exists()
    assert not (dist / "libQt6Qml.so.6").exists()
    assert not (dist / "libQt63DCore.so.6").exists()
    assert (dist / "libQt6Widgets.so.6").exists()
    assert (documents / "drive.v3.json").exists() and not (documents / "gmail.v1.json").exists()


@linux_only
@pytest.mark.skipif(shutil.which("gcc") is None or shutil.which("readelf") is None, reason="needs gcc and readelf")
def test_prune_drops_unbundled_ffmpeg_plugin_and_preserves_transitive_qt_deps(tmp_path):
    src = tmp_path / "stub.c"
    src.write_text("void stub_sym(void) {}\n", encoding="utf-8")

    def build_so(path, soname, link_dirs=(), needed=()):
        cmd = ["gcc", "-shared", "-fPIC", "-Wl,--no-as-needed", f"-Wl,-soname,{soname}", str(src)]
        for d in link_dirs:
            cmd.append(f"-L{d}")
        for dep in needed:
            cmd.append(f"-l:{dep}")
        cmd.extend(["-o", str(path)])
        subprocess.run(cmd, check=True)

    # Case 1: unbundled FFmpeg plugin -> plugin is pruned, so libQt6Quick and libQt6QmlMeta are pruned too.
    dist_unbundled = _fake_dist(tmp_path / "unbundled")
    ext_lib = tmp_path / "ext"
    ext_lib.mkdir()
    build_so(ext_lib / "libavformat.so.58", "libavformat.so.58")
    build_so(dist_unbundled / "libQt6QmlMeta.so.6", "libQt6QmlMeta.so.6")
    build_so(dist_unbundled / "libQt6Quick.so.6", "libQt6Quick.so.6",
             link_dirs=(dist_unbundled,), needed=("libQt6QmlMeta.so.6",))
    mm_dir = dist_unbundled / "PySide6" / "qt-plugins" / "multimedia"
    mm_dir.mkdir(parents=True)
    build_so(mm_dir / "libffmpegmediaplugin.so", "libffmpegmediaplugin.so",
             link_dirs=(dist_unbundled, ext_lib), needed=("libQt6Quick.so.6", "libavformat.so.58"))
    build_so(mm_dir / "libgstreamermediaplugin.so", "libgstreamermediaplugin.so")

    subprocess.run(["bash", str(LINUX_SCRIPTS / "prune_linux_bundle.sh"), str(dist_unbundled)],
                   check=True, capture_output=True, env=dict(os.environ, BUILD_WEBENGINE="0"))

    assert not (mm_dir / "libffmpegmediaplugin.so").exists()
    assert (mm_dir / "libgstreamermediaplugin.so").exists()
    assert not (dist_unbundled / "libQt6Quick.so.6").exists()
    assert not (dist_unbundled / "libQt6QmlMeta.so.6").exists()

    # Case 2: bundled FFmpeg plugin -> plugin is kept AND transitively keeps Quick + QmlMeta + QmlModels,
    # while unreachable 3D libs are still pruned.
    dist_bundled = _fake_dist(tmp_path / "bundled")
    build_so(dist_bundled / "libavformat.so.61", "libavformat.so.61")
    build_so(dist_bundled / "libQt6QmlMeta.so.6", "libQt6QmlMeta.so.6")
    build_so(dist_bundled / "libQt6QmlModels.so.6", "libQt6QmlModels.so.6")
    build_so(dist_bundled / "libQt6Quick.so.6", "libQt6Quick.so.6",
             link_dirs=(dist_bundled,), needed=("libQt6QmlMeta.so.6", "libQt6QmlModels.so.6"))
    build_so(dist_bundled / "libQt63DCore.so.6", "libQt63DCore.so.6")
    build_so(dist_bundled / "libQt63DRender.so.6", "libQt63DRender.so.6",
             link_dirs=(dist_bundled,), needed=("libQt63DCore.so.6",))
    mm_bundled = dist_bundled / "PySide6" / "qt-plugins" / "multimedia"
    mm_bundled.mkdir(parents=True)
    build_so(mm_bundled / "libffmpegmediaplugin.so", "libffmpegmediaplugin.so",
             link_dirs=(dist_bundled,), needed=("libQt6Quick.so.6", "libavformat.so.61"))

    subprocess.run(["bash", str(LINUX_SCRIPTS / "prune_linux_bundle.sh"), str(dist_bundled)],
                   check=True, capture_output=True, env=dict(os.environ, BUILD_WEBENGINE="0"))

    assert (mm_bundled / "libffmpegmediaplugin.so").exists()
    assert (dist_bundled / "libQt6Quick.so.6").exists()
    assert (dist_bundled / "libQt6QmlMeta.so.6").exists()
    assert (dist_bundled / "libQt6QmlModels.so.6").exists()
    assert not (dist_bundled / "libQt63DCore.so.6").exists()
    assert not (dist_bundled / "libQt63DRender.so.6").exists()


def test_publish_aur_pushes_to_bare_repo_and_is_idempotent(tmp_path):
    remote = tmp_path / "aur-remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)

    pkgbuild = tmp_path / "PKGBUILD"
    srcinfo = tmp_path / ".SRCINFO"
    pkgbuild.write_text("pkgname=atbcmder-bin\npkgver=3.6.0\npkgrel=1\n", encoding="utf-8")
    srcinfo.write_text("pkgbase = atbcmder-bin\n\tpkgver = 3.6.0\n\npkgname = atbcmder-bin\n", encoding="utf-8")

    env = dict(
        os.environ,
        AUR_SSH_PRIVATE_KEY="test-key-not-used-for-file-url",
        AUR_REPO_URL=remote.as_uri(),
        AUR_GIT_USER_NAME="AItoBox",
        AUR_GIT_USER_EMAIL="cmder@aitobox.com",
    )
    res1 = subprocess.run(
        ["bash", str(LINUX_SCRIPTS / "publish_aur.sh"), str(pkgbuild), str(srcinfo), "3.6.0"],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )
    assert "Pushed atbcmder-bin 3.6.0 to AUR" in res1.stdout

    log = subprocess.run(
        ["git", "--git-dir", str(remote), "log", "-1", "--format=%an|%ae|%s%n%b", "master"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "AItoBox|cmder@aitobox.com|Update atbcmder-bin to 3.6.0" in log
    assert "Co-Authored-By" not in log

    res2 = subprocess.run(
        ["bash", str(LINUX_SCRIPTS / "publish_aur.sh"), str(pkgbuild), str(srcinfo), "3.6.0"],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )
    assert "already up to date" in res2.stdout


def test_build_linux_repos_generates_apt_rpm_and_pages_configs(tmp_path):
    assets = tmp_path / "assets"
    pages = tmp_path / "pages"
    assets.mkdir()
    (assets / "ATBCmder-3.6.0-linux-x86_64.deb").write_bytes(b"deb-amd64")
    (assets / "ATBCmder-3.6.0-linux-arm64.deb").write_bytes(b"deb-arm64")
    (assets / "ATBCmder-3.6.0-linux-x86_64.rpm").write_bytes(b"rpm-x86")
    (assets / "ATBCmder-3.6.0-linux-arm64.rpm").write_bytes(b"rpm-arm")

    tools = tmp_path / "tools"
    tools.mkdir()
    _write_tool(tools / "gpg", """
cmd=""
out=""
args=("$@")
for ((i=0; i<${#args[@]}; i++)); do
    case "${args[$i]}" in
        --import) cmd="import" ;;
        --list-secret-keys) cmd="list" ;;
        --export) cmd="export" ;;
        --detach-sign) cmd="detach" ;;
        --clearsign) cmd="clear" ;;
        --verify) cmd="verify" ;;
        -o) out="${args[$((i+1))]}" ;;
    esac
done
case "$cmd" in
    list) echo "fpr:::::::::ABCDEF1234567890ABCDEF1234567890ABCDEF12:" ;;
    export) printf "PUBKEY" ;;
    detach|clear) printf "SIG" > "$out" ;;
    import|verify) ;;
esac
""")
    _write_tool(tools / "dpkg-scanpackages", 'echo "Package: atbcmder"\necho "Filename: ./ATBCmder-3.6.0-linux-x86_64.deb"\n')
    _write_tool(tools / "apt-ftparchive", 'for arg in "$@"; do echo "$arg"; done > "' + str(tmp_path / "apt-args.txt") + '"\necho "Origin: ATBCmder"\n')
    _write_tool(tools / "rpm", 'exit 0')
    _write_tool(tools / "rpmsign", 'exit 0')
    _write_tool(tools / "createrepo_c", 'mkdir -p "$1/repodata"\necho "<repomd/>" > "$1/repodata/repomd.xml"\n')

    env = dict(
        os.environ,
        PATH=f"{tools}:{os.environ['PATH']}",
        LINUX_REPO_GPG_PRIVATE_KEY="-----BEGIN PGP PRIVATE KEY BLOCK-----\nfake\n-----END PGP PRIVATE KEY BLOCK-----",
        GITHUB_REPOSITORY="aitobox/ATBCmder",
        PAGES_BASE_URL="https://aitobox.github.io/ATBCmder",
        APP_VERSION="3.6.0",
    )
    subprocess.run(
        ["bash", str(LINUX_SCRIPTS / "build_linux_repos.sh"), str(assets), str(pages)],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )

    for fname in ("Packages", "Packages.gz", "Release", "Release.gpg", "InRelease", "atbcmder.gpg", "atbcmder.asc"):
        assert (assets / fname).is_file(), fname
    assert "Filename: ATBCmder-3.6.0-linux-x86_64.deb" in (assets / "Packages").read_text(encoding="utf-8")
    assert "APT::FTPArchive::Release::Architectures=amd64 arm64" in (tmp_path / "apt-args.txt").read_text(encoding="utf-8")

    for rel in (
        ".nojekyll",
        "atbcmder.gpg",
        "atbcmder.asc",
        "atbcmder.sources",
        "atbcmder.repo",
        "index.html",
        "rpm/ATBCmder-3.6.0-linux-x86_64.rpm",
        "rpm/ATBCmder-3.6.0-linux-arm64.rpm",
        "rpm/repodata/repomd.xml",
        "rpm/repodata/repomd.xml.asc",
    ):
        assert (pages / rel).is_file(), rel

    sources = (pages / "atbcmder.sources").read_text(encoding="utf-8")
    assert "URIs: https://github.com/aitobox/ATBCmder/releases/latest/download/" in sources
    assert "Suites: ./" in sources
    repo = (pages / "atbcmder.repo").read_text(encoding="utf-8")
    assert "baseurl=https://aitobox.github.io/ATBCmder/rpm" in repo
    assert "gpgkey=https://aitobox.github.io/ATBCmder/atbcmder.asc" in repo

