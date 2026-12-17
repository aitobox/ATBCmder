"""Inspect real release slices and sandbox helper signatures in temporary apps."""
from __future__ import annotations

import json
from pathlib import Path
import plistlib
import re
import shutil
import struct
import subprocess
import sys

import pytest
from tests._paths import REPO_ROOT

ROOT = REPO_ROOT
BUILDER = ROOT / "scripts/build_atbsys_bridge.py"
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Apple release artifact validation")


@pytest.fixture(scope="module")
def universal_bridge(tmp_path_factory: pytest.TempPathFactory) -> Path:
    binary = tmp_path_factory.mktemp("release-artifacts") / "atbsys"
    result = subprocess.run([sys.executable, str(BUILDER), "--arch", "universal", "--output", str(binary)],
                            capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    return binary


@pytest.mark.parametrize("arch", ["arm64", "x86_64"])
def test_release_slice_has_native_probe_and_monterey_target(universal_bridge: Path, tmp_path: Path, arch: str) -> None:
    thin = tmp_path / "atbsys"
    subprocess.run(["/usr/bin/lipo", str(universal_bridge), "-thin", arch, "-output", str(thin)], check=True, capture_output=True)
    info = subprocess.check_output(["go", "version", "-m", str(thin)], text=True)
    assert "go1.26." in info.splitlines()[0]
    assert "CGO_ENABLED=1" in info
    commands = subprocess.check_output(["/usr/bin/otool", "-l", str(thin)], text=True)
    assert re.findall(r"\bminos\s+([0-9.]+)", commands) == ["12.0"]


def test_packaged_bridge_supports_new_review_plan_contract(universal_bridge: Path, tmp_path: Path) -> None:
    result = subprocess.run([str(universal_bridge), "clean", "--dry-run", "--home", str(tmp_path), "--json"],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    scan = json.loads(result.stdout)
    assert re.fullmatch(r"[a-f0-9]{48}", scan["plan_id"])


def test_universal_package_rejects_a_single_arch_bridge(universal_bridge: Path, tmp_path: Path) -> None:
    thin = tmp_path / "atbsys"
    subprocess.run(["/usr/bin/lipo", str(universal_bridge), "-thin", "arm64", "-output", str(thin)], check=True, capture_output=True)
    result = subprocess.run([sys.executable, str(BUILDER), "--verify", str(thin), "--arch", "universal"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "architecture mismatch" in result.stderr


def test_bundle_cannot_declare_12_when_helper_requires_13(universal_bridge: Path, tmp_path: Path) -> None:
    thin = tmp_path / "atbsys"
    subprocess.run(["/usr/bin/lipo", str(universal_bridge), "-thin", "arm64", "-output", str(thin)], check=True, capture_output=True)
    content = bytearray(thin.read_bytes())
    count = struct.unpack_from("<I", content, 16)[0]
    offset = 32
    for _ in range(count):
        command, size = struct.unpack_from("<II", content, offset)
        if command == 0x32:  # LC_BUILD_VERSION: platform, minos, sdk, tools
            struct.pack_into("<I", content, offset + 12, 13 << 16)
            break
        offset += size
    else:
        pytest.fail("release helper has no deployment target load command")
    thin.write_bytes(content)
    result = subprocess.run([sys.executable, str(BUILDER), "--verify", str(thin), "--arch", "arm64"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "minimum OS" in result.stderr


def test_bridge_accepts_inherited_sandbox_signature(universal_bridge: Path, tmp_path: Path) -> None:
    helper = tmp_path / "Temporary.app/Contents/MacOS/atbsys"
    helper.parent.mkdir(parents=True)
    shutil.copy2(universal_bridge, helper)
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", "--options", "runtime", "--entitlements", str(ROOT / "scripts/entitlements.helper.plist"), str(helper)], check=True, capture_output=True)
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(helper)], check=True, capture_output=True)
    result = subprocess.run(["/usr/bin/codesign", "-d", "--entitlements", ":-", str(helper)], check=True, capture_output=True)
    raw = result.stdout
    if b"</plist>" in raw:
        start = raw.find(b"<?xml")
        if start == -1:
            start = raw.find(b"<plist")
        raw = raw[start : raw.find(b"</plist>") + len(b"</plist>")]
    entitlements = plistlib.loads(raw)
    assert entitlements["com.apple.security.app-sandbox"] is True
    assert entitlements["com.apple.security.inherit"] is True


def test_store_signing_failure_stops_before_productbuild(universal_bridge: Path, tmp_path: Path) -> None:
    import os

    project = tmp_path / "checkout with spaces"
    ci = project / "scripts/ci"
    ci.mkdir(parents=True)
    for relative in ("ci/package_store_pkg.sh", "build_atbsys_bridge.py", "package_metadata.py", "patch_itms_services.py"):
        shutil.copy2(ROOT / "scripts" / relative, project / "scripts" / relative)
    (project / "pyproject.toml").write_text('[project]\nversion = "9.8.7"\n', encoding="utf-8")
    app = project / "build/Temporary.app"
    macos = app / "Contents/MacOS"
    macos.mkdir(parents=True)
    shutil.copy2(universal_bridge, macos / "atbsys")
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": "9.8.7"}))
    fake_tools = project / "tools"
    fake_tools.mkdir()
    marker = project / "productbuild-was-called"
    commands = {
        "security": "#!/bin/sh\nexit 0\n",
        "codesign": "#!/bin/sh\necho intentional-signature-failure >&2\nexit 1\n",
        "productbuild": '#!/bin/sh\ntouch "$PRODUCTBUILD_MARKER"\n',
    }
    for name, content in commands.items():
        command = fake_tools / name
        command.write_text(content, encoding="utf-8")
        command.chmod(0o755)
    result = subprocess.run(["/bin/bash", str(ci / "package_store_pkg.sh"), str(app), "universal"],
                            env={**os.environ, "PATH": str(fake_tools) + os.pathsep + os.environ["PATH"],
                                 "PYTHON_BIN": sys.executable, "RELEASE_TAG": "", "BUILD_NUMBER": "1",
                                 "MACOSX_DEPLOYMENT_TARGET": "12.0", "MAC_PROVISION_PROFILE_BASE64": "",
                                 "PRODUCTBUILD_MARKER": str(marker)}, capture_output=True, text=True, timeout=120)
    assert result.returncode != 0, result.stdout
    assert "intentional-signature-failure" in result.stderr
    assert not marker.exists(), "signature errors must not produce a distributable package"


@pytest.mark.parametrize(("pkg_suffix", "expected_minos"), [("arm64", "13.0"), ("universal", "12.0")])
def test_store_pkg_honors_per_target_minimum_system_version(
    universal_bridge: Path,
    tmp_path: Path,
    pkg_suffix: str,
    expected_minos: str,
) -> None:
    import os

    project = tmp_path / f"checkout-{pkg_suffix}"
    ci = project / "scripts/ci"
    ci.mkdir(parents=True)
    for relative in ("ci/package_store_pkg.sh", "build_atbsys_bridge.py", "package_metadata.py", "patch_itms_services.py"):
        shutil.copy2(ROOT / "scripts" / relative, project / "scripts" / relative)
    (project / "pyproject.toml").write_text('[project]\nversion = "9.8.7"\n', encoding="utf-8")

    app = project / "build/ATBCmder.app"
    macos = app / "Contents/MacOS"
    macos.mkdir(parents=True)
    bridge_dest = macos / "atbsys"
    if pkg_suffix == "universal":
        shutil.copy2(universal_bridge, bridge_dest)
    else:
        subprocess.run(
            ["/usr/bin/lipo", str(universal_bridge), "-thin", pkg_suffix, "-output", str(bridge_dest)],
            check=True,
            capture_output=True,
        )
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": "9.8.7"}))

    fake_tools = project / "tools"
    fake_tools.mkdir()
    commands = {
        "security": "#!/bin/sh\nexit 0\n",
        "codesign": "#!/bin/sh\nexit 0\n",
        "productbuild": '#!/bin/sh\nfor last do :; done\nmkdir -p "$(dirname "$last")"\ntouch "$last"\n',
        "pkgutil": "#!/bin/sh\nexit 0\n",
    }
    for name, content in commands.items():
        command = fake_tools / name
        command.write_text(content, encoding="utf-8")
        command.chmod(0o755)

    result = subprocess.run(
        ["/bin/bash", str(ci / "package_store_pkg.sh"), str(app), pkg_suffix],
        cwd=project,
        env={
            **os.environ,
            "PATH": str(fake_tools) + os.pathsep + os.environ["PATH"],
            "PYTHON_BIN": sys.executable,
            "RELEASE_TAG": "",
            "BUILD_NUMBER": "1",
            "MACOSX_DEPLOYMENT_TARGET": expected_minos,
            "MAC_PROVISION_PROFILE_BASE64": "",
        },
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"MinOS:          {expected_minos}" in result.stdout
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert info["LSMinimumSystemVersion"] == expected_minos
    assert (project / f"build/dist/ATBCmder-9.8.7-macos-{pkg_suffix}.pkg").is_file()
