"""Linux portable tarball: the ELF ABI gate and the XCB glue library bundler."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest

from scripts.linux.verify_linux_abi import (
    HOST_ALLOWED_LIBS,
    OPTIONAL_PLUGIN_HOST_LIBS,
    ElfFacts,
    check_bundle_elf_facts,
    main,
    parse_readelf_machine,
    parse_readelf_needed,
    parse_readelf_symbol_versions,
    version_tuple,
)
from tests._paths import REPO_ROOT

LINUX_SCRIPTS = REPO_ROOT / "scripts" / "linux"
BUNDLER = LINUX_SCRIPTS / "bundle_portable_libs.sh"
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux-only: GNU tools")

HEADER_X86_64 = """ELF Header:
  Magic:   7f 45 4c 46 02 01 01 00 00 00 00 00 00 00 00 00
  Class:                             ELF64
  Type:                              DYN (Shared object file)
  Machine:                           Advanced Micro Devices X86-64
  Version:                           0x1
"""
HEADER_ARM64 = HEADER_X86_64.replace("Advanced Micro Devices X86-64", "AArch64")

DYNAMIC = """Dynamic section at offset 0x2d0e8 contains 30 entries:
  Tag        Type                         Name/Value
 0x0000000000000001 (NEEDED)             Shared library: [libQt6Gui.so.6]
 0x0000000000000001 (NEEDED)             Shared library: [libxcb-cursor.so.0]
 0x0000000000000001 (NEEDED)             Shared library: [libstdc++.so.6]
 0x0000000000000001 (NEEDED)             Shared library: [libc.so.6]
 0x000000000000000e (SONAME)             Library soname: [libqxcb.so]
 0x000000000000000f (RPATH)              Library rpath: [$ORIGIN/../../lib]
"""

VERSIONS = """Version symbols section '.gnu.version' contains 4 entries:
 Addr: 0x0000000000001614  Offset: 0x00001614  Link: 6 (.dynsym)
  000:   0 (*local*)       2 (GLIBC_2.99)    3 (GLIBCXX_3.4.99)  1 (*global*)

Version definition section '.gnu.version_d' contains 2 entries:
  Addr: 0x0000000000001700  Offset: 0x001700  Link: 7 (.dynstr)
  000000: Rev: 1  Flags: BASE  Index: 1  Cnt: 1  Name: libQt6XcbQpa.so.6
  0x001c: Rev: 1  Flags: none  Index: 2  Cnt: 1  Name: GLIBCXX_3.4.30

Version needs section '.gnu.version_r' contains 2 entries:
 Addr: 0x0000000000001680  Offset: 0x00001680  Link: 7 (.dynstr)
  000000: Version: 1  File: libstdc++.so.6  Cnt: 2
  0x0010:   Name: GLIBCXX_3.4.25  Flags: none  Version: 5
  0x0020:   Name: CXXABI_1.3  Flags: none  Version: 4
  0x0030: Version: 1  File: libc.so.6  Cnt: 2
  0x0040:   Name: GLIBC_2.28  Flags: none  Version: 3
  0x0050:   Name: GLIBC_2.2.5  Flags: none  Version: 2
"""


def _facts(machine="EM_X86_64", needed=("libc.so.6",), versions=("GLIBC_2.28", "GLIBCXX_3.4.25")):
    return ElfFacts(path="ATBCmder", machine=machine, needed=list(needed), versions=set(versions))


def test_parse_readelf_machine_maps_shipped_architectures():
    assert parse_readelf_machine(HEADER_X86_64) == "EM_X86_64"
    assert parse_readelf_machine(HEADER_ARM64) == "EM_AARCH64"
    assert parse_readelf_machine("no header here") is None


def test_parse_readelf_needed_lists_dt_needed_in_order():
    assert parse_readelf_needed(DYNAMIC) == ["libQt6Gui.so.6", "libxcb-cursor.so.0", "libstdc++.so.6", "libc.so.6"]


def test_parse_readelf_symbol_versions_reads_only_version_needs():
    versions = parse_readelf_symbol_versions(VERSIONS)
    assert versions == {"GLIBCXX_3.4.25", "CXXABI_1.3", "GLIBC_2.28", "GLIBC_2.2.5"}
    # Definitions and the per-symbol table never count as requirements.
    assert "GLIBCXX_3.4.30" not in versions and "GLIBC_2.99" not in versions


def test_version_tuple_compares_numerically():
    assert version_tuple("GLIBC_2.28") == (2, 28)
    assert version_tuple("GLIBCXX_3.4.25") == (3, 4, 25)
    assert version_tuple("2.31") == (2, 31)
    assert version_tuple("GLIBC_2.9") < version_tuple("GLIBC_2.28")


def test_x86_64_bundle_at_the_floor_passes():
    facts = [_facts(needed=("libc.so.6", "libstdc++.so.6", "libQt6Gui.so.6", "libxcb-cursor.so.0"))]
    assert check_bundle_elf_facts(facts, "x86_64", {"libQt6Gui.so.6", "libxcb-cursor.so.0"}) == []


@pytest.mark.parametrize(("facts", "expected"), [
    (_facts(versions=("GLIBC_2.29",)), "GLIBC_2.29, above the x86_64 floor GLIBC_2.28"),
    (_facts(versions=("GLIBCXX_3.4.26",)), "GLIBCXX_3.4.26, above the x86_64 floor GLIBCXX_3.4.25"),
    (_facts(machine="EM_AARCH64"), "ELF machine EM_AARCH64, expected EM_X86_64"),
    (_facts(needed=("libxcb-cursor.so.0",)), "needs libxcb-cursor.so.0, which is neither bundled"),
])
def test_x86_64_bundle_violations_are_reported(facts, expected):
    violations = check_bundle_elf_facts([facts], "x86_64", set())
    assert len(violations) == 1
    assert expected in violations[0]


def test_arm64_bundle_at_the_floor_passes():
    facts = [_facts(machine="EM_AARCH64", versions=("GLIBC_2.31", "GLIBCXX_3.4.28"))]
    assert check_bundle_elf_facts(facts, "arm64", set()) == []


@pytest.mark.parametrize(("facts", "expected"), [
    (_facts(machine="EM_AARCH64", versions=("GLIBC_2.32",)), "GLIBC_2.32, above the arm64 floor GLIBC_2.31"),
    (_facts(machine="EM_AARCH64", versions=("GLIBCXX_3.4.29",)),
     "GLIBCXX_3.4.29, above the arm64 floor GLIBCXX_3.4.28"),
    (_facts(machine="EM_X86_64"), "ELF machine EM_X86_64, expected EM_AARCH64"),
])
def test_arm64_bundle_violations_are_reported(facts, expected):
    violations = check_bundle_elf_facts([facts], "arm64", set())
    assert len(violations) == 1
    assert expected in violations[0]


def test_ceilings_can_be_overridden():
    facts = [_facts(versions=("GLIBC_2.31",))]
    assert check_bundle_elf_facts(facts, "x86_64", set(), max_glibc=(2, 31)) == []


def test_host_allowlist_keeps_core_libs_and_omits_glue_libs():
    for core in ("libc.so.6", "libstdc++.so.6", "libGL.so.1", "libEGL.so.1", "libxcb.so.1", "libX11.so.6",
                 "libXrandr.so.2", "libxkbcommon.so.0", "libfontconfig.so.1", "libdbus-1.so.3",
                 "libpulse.so.0", "libgssapi_krb5.so.2", "libuuid.so.1", "liblzma.so.5"):
        assert core in HOST_ALLOWED_LIBS, core
    for bundled_or_optional in (
        "libxcb-cursor.so.0", "libxcb-icccm.so.4", "libxcb-image.so.0", "libxcb-keysyms.so.1",
        "libxcb-render-util.so.0", "libxcb-util.so.1", "libxcb-shape.so.0", "libxcb-xinerama.so.0",
        "libzstd.so.1", "libatomic.so.1", "libbrotlidec.so.1", "libSM.so.6", "libICE.so.6",
        "libtiff.so.5", "libwebp.so.6", "libgtk-3.so.0", "libcups.so.2", "libgstreamer-1.0.so.0",
    ):
        assert bundled_or_optional not in HOST_ALLOWED_LIBS, bundled_or_optional
    assert "libgtk-3.so.0" in OPTIONAL_PLUGIN_HOST_LIBS["libqgtk3.so"]
    assert "libcups.so.2" in OPTIONAL_PLUGIN_HOST_LIBS["libcupsprintersupport.so"]
    assert "libgstreamer-1.0.so.0" in OPTIONAL_PLUGIN_HOST_LIBS["libgstreamermediaplugin.so"]


def test_optional_desktop_plugins_allow_gtk3_and_cups_only_for_those_plugins():
    facts = [
        ElfFacts(
            path="PySide6/qt-plugins/platformthemes/libqgtk3.so",
            machine="EM_X86_64",
            needed=["libgtk-3.so.0", "libgdk-3.so.0", "libpangocairo-1.0.so.0", "libpango-1.0.so.0",
                    "libatk-1.0.so.0", "libcairo-gobject.so.2", "libcairo.so.2", "libgdk_pixbuf-2.0.so.0"],
            versions={"GLIBC_2.28"},
        ),
        ElfFacts(
            path="PySide6/qt-plugins/printsupport/libcupsprintersupport.so",
            machine="EM_X86_64",
            needed=["libcups.so.2", "libQt6Core.so.6"],
            versions={"GLIBC_2.28"},
        ),
        ElfFacts(
            path="libQt6Core.so.6",
            machine="EM_X86_64",
            needed=["libzstd.so.1", "libc.so.6"],
            versions={"GLIBC_2.28"},
        ),
        ElfFacts(
            path="libQt6Pdf.so.6",
            machine="EM_X86_64",
            needed=["libatomic.so.1", "libc.so.6"],
            versions={"GLIBC_2.28"},
        ),
        ElfFacts(
            path="PySide6/qt-plugins/multimedia/libgstreamermediaplugin.so",
            machine="EM_X86_64",
            needed=[
                "libgstreamer-1.0.so.0", "libgstbase-1.0.so.0", "libgstvideo-1.0.so.0",
                "libgstgl-1.0.so.0", "libgstphotography-1.0.so.0", "libgstapp-1.0.so.0",
                "libgstallocators-1.0.so.0", "libgstpbutils-1.0.so.0", "libQt6Core.so.6",
            ],
            versions={"GLIBC_2.28"},
        ),
    ]
    bundled = {"libQt6Core.so.6", "libzstd.so.1", "libatomic.so.1"}
    assert check_bundle_elf_facts(facts, "x86_64", bundled) == []

    # Core binaries must still fail if they link GTK3, CUPS, GStreamer, or unbundled zstd/atomic.
    bad_facts = [
        _facts(needed=("libgtk-3.so.0", "libcups.so.2", "libgstreamer-1.0.so.0", "libzstd.so.1", "libatomic.so.1")),
    ]
    violations = check_bundle_elf_facts(bad_facts, "x86_64", set())
    assert len(violations) == 5


def test_main_rejects_a_bundle_without_elf_files(tmp_path, capsys):
    (tmp_path / "README.txt").write_text("text", encoding="utf-8")
    assert main(["--arch", "x86_64", str(tmp_path)]) != 0
    assert "no ELF files" in capsys.readouterr().err


def test_bundler_is_executable_and_parses():
    assert os.access(BUNDLER, os.X_OK)
    subprocess.run(["bash", "-n", str(BUNDLER)], check=True)


def test_bundler_names_glue_libs_and_excludes_host_core_libs():
    text = BUNDLER.read_text(encoding="utf-8")
    for glue in ("libxcb-cursor.so.0", "libxcb-util.so.1", "libxcb-image.so.0", "libxcb-render-util.so.0",
                 "libxcb-keysyms.so.1", "libxcb-icccm.so.4", "libxcb-shape.so.0", "libxcb-xinerama.so.0",
                 "libzstd.so.1", "libatomic.so.1"):
        assert f'"{glue}"' in text, glue
    for pattern in ("libc.so*", "libstdc++.so*", "libgcc_s.so*", "libGL.so*", "libEGL*", "libdrm*",
                    "libfontconfig*", "libdbus-1*", "libX11.so*", "libXrandr*", "libxcb.so*",
                    "libxkbcommon*", "libpulse*", "libgssapi_krb5*", "libuuid.so*", "liblzma.so*"):
        assert pattern in text, pattern
    for scanned in ("libQt6Network.so*", "libqtiff.so", "libqwebp.so"):
        assert scanned in text, scanned


@linux_only
def test_bundler_copies_glue_libs_but_never_host_libs(tmp_path):
    host = tmp_path / "host"
    host.mkdir()
    for name in ("libxcb-cursor.so.0.0.0", "libxcb-icccm.so.4", "libzstd.so.1", "libatomic.so.1",
                 "libc.so.6", "libGL.so.1"):
        (host / name).write_text(name, encoding="utf-8")
    (host / "libxcb-cursor.so.0").symlink_to("libxcb-cursor.so.0.0.0")
    dist = tmp_path / "atbcmder.dist"
    dist.mkdir()
    env = dict(os.environ, PORTABLE_LIB_SEARCH_DIRS=str(host), PATCHELF="no-such-patchelf")
    subprocess.run(["bash", str(BUNDLER), str(dist)], check=True, env=env, capture_output=True)

    cursor = dist / "libxcb-cursor.so.0"
    assert cursor.is_file() and not cursor.is_symlink()
    assert cursor.read_text(encoding="utf-8") == "libxcb-cursor.so.0.0.0"
    assert (dist / "libxcb-icccm.so.4").is_file()
    assert (dist / "libzstd.so.1").is_file()
    assert (dist / "libatomic.so.1").is_file()
    assert not (dist / "libc.so.6").exists() and not (dist / "libGL.so.1").exists()


@linux_only
def test_bundler_fails_without_libxcb_cursor(tmp_path):
    host = tmp_path / "host"
    host.mkdir()
    dist = tmp_path / "atbcmder.dist"
    dist.mkdir()
    env = dict(os.environ, PORTABLE_LIB_SEARCH_DIRS=str(host))
    result = subprocess.run(["bash", str(BUNDLER), str(dist)], env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "libxcb-cursor.so.0" in result.stderr


@linux_only
@pytest.mark.skipif(shutil.which("gcc") is None or shutil.which("readelf") is None, reason="needs gcc and readelf")
def test_bundler_copies_qt_network_and_imageformat_transitive_deps(tmp_path):
    host = tmp_path / "host"
    host.mkdir()
    src = tmp_path / "stub.c"
    src.write_text("void stub_sym(void) {}\n", encoding="utf-8")

    def build_so(path, soname, needed=()):
        cmd = ["gcc", "-shared", "-fPIC", "-Wl,--no-as-needed", f"-Wl,-soname,{soname}", str(src)]
        if needed:
            cmd.append(f"-L{host}")
            for dep in needed:
                cmd.append(f"-l:{dep}")
        cmd.extend(["-o", str(path)])
        subprocess.run(cmd, check=True)

    build_so(host / "libxcb-cursor.so.0", "libxcb-cursor.so.0")
    build_so(host / "libbrotlicommon.so.1", "libbrotlicommon.so.1")
    build_so(host / "libbrotlidec.so.1", "libbrotlidec.so.1", needed=("libbrotlicommon.so.1",))
    build_so(host / "libuuid.so.1", "libuuid.so.1")
    build_so(host / "liblzma.so.5", "liblzma.so.5")
    build_so(host / "libwebp.so.6", "libwebp.so.6")
    build_so(host / "libtiff.so.5", "libtiff.so.5", needed=("libwebp.so.6", "liblzma.so.5"))

    dist = tmp_path / "atbcmder.dist"
    img_dir = dist / "PySide6" / "qt-plugins" / "imageformats"
    img_dir.mkdir(parents=True)
    build_so(dist / "libQt6Network.so.6", "libQt6Network.so.6", needed=("libbrotlidec.so.1",))
    build_so(img_dir / "libqtiff.so", "libqtiff.so", needed=("libtiff.so.5",))

    env = dict(os.environ, PORTABLE_LIB_SEARCH_DIRS=str(host), PATCHELF="no-such-patchelf")
    subprocess.run(["bash", str(BUNDLER), str(dist)], check=True, env=env, capture_output=True)

    for bundled in ("libxcb-cursor.so.0", "libbrotlidec.so.1", "libbrotlicommon.so.1",
                    "libtiff.so.5", "libwebp.so.6"):
        assert (dist / bundled).is_file(), bundled
    assert not (dist / "libuuid.so.1").exists()
    assert not (dist / "liblzma.so.5").exists()
