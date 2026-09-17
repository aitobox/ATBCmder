"""Unit tests for merge_universal_app.py Mach-O detection, lipo merging, and tree replication."""
import os
import shutil
import tempfile
import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest

from scripts.ci.merge_universal_app import (
    is_macho_binary,
    get_macho_archs,
    merge_bundles,
    MACHO_MAGICS,
)

def test_is_macho_binary_text(tmp_path):
    txt = tmp_path / "test.txt"
    txt.write_text("Hello world")
    assert not is_macho_binary(str(txt))

def test_is_macho_binary_empty(tmp_path):
    empty = tmp_path / "empty.bin"
    empty.write_bytes(b"")
    assert not is_macho_binary(str(empty))

def test_is_macho_binary_magics(tmp_path):
    for magic in MACHO_MAGICS:
        f = tmp_path / f"magic_{magic.hex()}.bin"
        f.write_bytes(magic + b"\x00" * 32)
        assert is_macho_binary(str(f))

def test_merge_bundles_copies_resources(tmp_path):
    arm_dir = tmp_path / "arm" / "ATBCmder.app" / "Contents" / "Resources"
    x86_dir = tmp_path / "x86" / "ATBCmder.app" / "Contents" / "Resources"
    out_dir = tmp_path / "out" / "ATBCmder.app"
    arm_dir.mkdir(parents=True)
    x86_dir.mkdir(parents=True)

    (arm_dir / "icon.png").write_bytes(b"PNGDATA")
    (x86_dir / "icon.png").write_bytes(b"PNGDATA")

    merge_bundles(
        str(tmp_path / "arm" / "ATBCmder.app"),
        str(tmp_path / "x86" / "ATBCmder.app"),
        str(out_dir)
    )

    out_icon = out_dir / "Contents" / "Resources" / "icon.png"
    assert out_icon.exists()
    assert out_icon.read_bytes() == b"PNGDATA"

def test_merge_bundles_preserves_symlinks(tmp_path):
    arm_dir = tmp_path / "arm" / "ATBCmder.app" / "Contents" / "Frameworks"
    x86_dir = tmp_path / "x86" / "ATBCmder.app" / "Contents" / "Frameworks"
    out_dir = tmp_path / "out" / "ATBCmder.app"
    arm_dir.mkdir(parents=True)
    x86_dir.mkdir(parents=True)

    target_file = arm_dir / "libtest.1.0.dylib"
    target_file.write_bytes(b"DYLIBDATA")
    (x86_dir / "libtest.1.0.dylib").write_bytes(b"DYLIBDATA")

    symlink_file = arm_dir / "libtest.dylib"
    os.symlink("libtest.1.0.dylib", str(symlink_file))

    merge_bundles(
        str(tmp_path / "arm" / "ATBCmder.app"),
        str(tmp_path / "x86" / "ATBCmder.app"),
        str(out_dir)
    )

    out_symlink = out_dir / "Contents" / "Frameworks" / "libtest.dylib"
    assert out_symlink.is_symlink()
    assert os.readlink(str(out_symlink)) == "libtest.1.0.dylib"

def test_merge_bundles_calls_lipo(tmp_path):
    arm_dir = tmp_path / "arm" / "ATBCmder.app" / "Contents" / "MacOS"
    x86_dir = tmp_path / "x86" / "ATBCmder.app" / "Contents" / "MacOS"
    out_dir = tmp_path / "out" / "ATBCmder.app"
    arm_dir.mkdir(parents=True)
    x86_dir.mkdir(parents=True)

    # Write Mach-O magic
    arm_bin = arm_dir / "ATBCmder"
    x86_bin = x86_dir / "ATBCmder"
    arm_bin.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 64)
    x86_bin.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 64)

    with patch("scripts.ci.merge_universal_app.run_lipo") as mock_lipo:
        merge_bundles(
            str(tmp_path / "arm" / "ATBCmder.app"),
            str(tmp_path / "x86" / "ATBCmder.app"),
            str(out_dir)
        )
        assert mock_lipo.called
        call_args = mock_lipo.call_args[0]
        assert call_args[0] == str(arm_bin)
        assert call_args[1] == str(x86_bin)

def test_real_lipo_merging_if_supported(tmp_path):
    target_bin = None
    try:
        import PySide6
        qt_so = os.path.join(os.path.dirname(PySide6.__file__), "QtCore.abi3.so")
        if os.path.exists(qt_so):
            archs = get_macho_archs(qt_so)
            if "arm64" in archs and "x86_64" in archs:
                target_bin = qt_so
    except Exception:
        pass

    if not target_bin:
        for candidate in ["/bin/zsh", "/usr/bin/python3"]:
            if os.path.exists(candidate):
                archs = get_macho_archs(candidate)
                if "arm64" in archs and "x86_64" in archs:
                    target_bin = candidate
                    break

    if not target_bin:
        pytest.skip("No universal binary found on host to test lipo")

    arm_dir = tmp_path / "arm" / "ATBCmder.app" / "Contents" / "MacOS"
    x86_dir = tmp_path / "x86" / "ATBCmder.app" / "Contents" / "MacOS"
    out_dir = tmp_path / "out" / "ATBCmder.app"
    arm_dir.mkdir(parents=True)
    x86_dir.mkdir(parents=True)

    arm_slice = arm_dir / "test_bin"
    x86_slice = x86_dir / "test_bin"

    # Extract arm64 and x86_64 slices from target_bin
    subprocess.run(["lipo", target_bin, "-thin", "arm64", "-output", str(arm_slice)], check=True)
    subprocess.run(["lipo", target_bin, "-thin", "x86_64", "-output", str(x86_slice)], check=True)

    merge_bundles(
        str(tmp_path / "arm" / "ATBCmder.app"),
        str(tmp_path / "x86" / "ATBCmder.app"),
        str(out_dir)
    )

    out_bin = out_dir / "Contents" / "MacOS" / "test_bin"
    assert out_bin.exists()
    merged_archs = get_macho_archs(str(out_bin))
    assert "arm64" in merged_archs
    assert "x86_64" in merged_archs


def test_real_lipo_already_universal_binaries(tmp_path):
    dylib = Path("swift/build/libATBLicenseKit.dylib").resolve()
    if not dylib.exists():
        pytest.skip("libATBLicenseKit.dylib not built yet")

    archs = get_macho_archs(str(dylib))
    if not ("arm64" in archs and "x86_64" in archs):
        pytest.skip("libATBLicenseKit.dylib is not universal")

    arm_dir = tmp_path / "arm" / "ATBCmder.app" / "Contents" / "Frameworks"
    x86_dir = tmp_path / "x86" / "ATBCmder.app" / "Contents" / "Frameworks"
    out_dir = tmp_path / "out" / "ATBCmder.app"
    arm_dir.mkdir(parents=True)
    x86_dir.mkdir(parents=True)

    shutil.copy2(dylib, arm_dir / "libATBLicenseKit.dylib")
    shutil.copy2(dylib, x86_dir / "libATBLicenseKit.dylib")

    merge_bundles(
        str(tmp_path / "arm" / "ATBCmder.app"),
        str(tmp_path / "x86" / "ATBCmder.app"),
        str(out_dir)
    )

    out_dylib = out_dir / "Contents" / "Frameworks" / "libATBLicenseKit.dylib"
    assert out_dylib.exists()
    out_archs = get_macho_archs(str(out_dylib))
    assert "arm64" in out_archs
    assert "x86_64" in out_archs


