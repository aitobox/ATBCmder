"""Exercise release inputs and bridge build failures in isolated directories."""
from __future__ import annotations

import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tomllib

from packaging.requirements import Requirement
import pytest
import yaml

from scripts.ci.generate_release_workflow import generate_workflow_yaml
from scripts.manage_version import VersionManager
from tests._paths import REPO_ROOT

ROOT = REPO_ROOT
BUILDER = ROOT / "scripts/build_atbsys_bridge.py"
METADATA = ROOT / "scripts/package_metadata.py"


def test_version_bump_keeps_nuitka_runtime_metadata_reference(tmp_path: Path) -> None:
    script = tmp_path / "scripts/build_app_nuitka.sh"
    script.parent.mkdir()
    script.write_text('APP_VERSION="9.8.7"\npython -m nuitka --macos-app-version="$APP_VERSION"\n', encoding="utf-8")
    manager = VersionManager(tmp_path)
    target = next(t for t in manager.targets if t.description == "build_app_nuitka.sh")
    manager.targets = [target]
    assert manager.get_status()[0]["version"] == "9.8.7"
    manager.set_version("9.8.8")
    assert 'APP_VERSION="9.8.8"' in script.read_text()
    assert '--macos-app-version="$APP_VERSION"' in script.read_text()


def test_failed_native_build_preserves_last_working_binary(tmp_path: Path) -> None:
    home = tmp_path / "isolated-home"
    old = home / ".local/share/atbcmder/bin/atbsys"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"last working bridge")
    tools = tmp_path / "tools"
    tools.mkdir()
    go = tools / "go"
    go.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    go.chmod(0o755)
    result = subprocess.run(["/bin/bash", str(ROOT / "scripts/build_atbsys.sh")],
                            env={**os.environ, "HOME": str(home), "PATH": str(tools) + os.pathsep + os.environ["PATH"]},
                            text=True, capture_output=True, timeout=60)
    assert result.returncode != 0
    assert old.exists(), "failed compilation must preserve the last working bridge"
    assert old.read_bytes() == b"last working bridge"


def test_store_rebuild_clears_stale_output_in_a_path_with_spaces(tmp_path: Path) -> None:
    project = tmp_path / "checkout with spaces"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    stale = project / "build/ATBCmder.app/old-helper"
    stale.parent.mkdir(parents=True)
    stale.write_text("stale", encoding="utf-8")
    source = (ROOT / "scripts/build_app_nuitka_for_store.sh").read_text()
    # Exercise the real initialization and cleanup, stopping before the unrelated
    # Python patching, Nuitka compilation and signing stages.
    prefix = source[:source.index("# 1.5. Pre-build")]
    script = scripts / "build_app_nuitka_for_store.sh"
    script.write_text(prefix, encoding="utf-8")
    result = subprocess.run(["/bin/bash", str(script)], env={**os.environ, "BUILD_NUMBER": "1"}, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert not stale.exists(), "a rebuild must not accidentally reuse the old app bundle"


def test_generated_workflow_uses_supported_release_toolchain() -> None:
    data = yaml.safe_load(generate_workflow_yaml(arch="both", package_type="both", create_release=True))
    setup = next(s for s in data["jobs"]["build-matrix"]["steps"] if "setup-go@" in s.get("uses", ""))
    policy = setup["with"].get("go-version-file")
    assert policy, "regenerating release.yml must retain the bridge compiler policy"
    version = tuple(int(n) for n in (ROOT / policy).read_text().strip().split("."))
    assert (1, 25) <= version < (1, 27), "Go 1.27 cannot target the declared macOS 12 runtime"


@pytest.mark.parametrize("machine", ["arm64", "x86_64"])
def test_monterey_dependency_resolution_excludes_qt_610(machine: str) -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = [Requirement(value) for value in config["project"]["dependencies"]]
    qt = [r for r in requirements if r.name == "PySide6" and (r.marker is None or r.marker.evaluate({"platform_machine": machine, "sys_platform": "darwin"}))]
    assert qt
    assert all("6.10.0" not in requirement.specifier for requirement in qt)


def test_store_metadata_uses_project_version_without_a_release_tag(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "9.8.7"\n', encoding="utf-8")
    result = subprocess.run([sys.executable, str(METADATA), "--root", str(tmp_path)],
                            env={k: v for k, v in os.environ.items() if k not in {"RELEASE_TAG", "BUILD_NUMBER"}},
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["version"] == "9.8.7"


def test_release_tag_mismatch_stops_packaging(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "9.8.7"\n', encoding="utf-8")
    result = subprocess.run([sys.executable, str(METADATA), "--root", str(tmp_path)],
                            env={**os.environ, "RELEASE_TAG": "v9.8.8"}, capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "does not match" in result.stderr


def test_stale_application_cannot_be_relabelled_as_a_new_release(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "9.8.7"\n', encoding="utf-8")
    info = tmp_path / "Old.app/Contents/Info.plist"
    info.parent.mkdir(parents=True)
    info.write_bytes(plistlib.dumps({"CFBundleShortVersionString": "9.8.6"}))
    result = subprocess.run([sys.executable, str(METADATA), "--root", str(tmp_path), "--bundle", str(info.parents[1])],
                            env={**os.environ, "RELEASE_TAG": ""}, capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "bundle version" in result.stderr


def test_existing_developer_environment_cannot_silently_package_qt_610(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "9.8.7"\n', encoding="utf-8")
    qt = tmp_path / "PySide6"
    qt.mkdir()
    (qt / "__init__.py").write_text('__version__ = "6.10.0"\n', encoding="utf-8")
    result = subprocess.run([sys.executable, str(METADATA), "--root", str(tmp_path), "--check-runtime"],
                            env={**os.environ, "PYTHONPATH": str(tmp_path), "RELEASE_TAG": "", "MACOSX_DEPLOYMENT_TARGET": "12.0"},
                            capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "Qt 6.10" in result.stderr


@pytest.mark.parametrize("build", ["0", "-1", "not-a-number"])
def test_invalid_build_number_cannot_reach_store_metadata(tmp_path: Path, build: str) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "9.8.7"\n', encoding="utf-8")
    result = subprocess.run([sys.executable, str(METADATA), "--root", str(tmp_path)],
                            env={**os.environ, "RELEASE_TAG": "", "BUILD_NUMBER": build}, capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "BUILD_NUMBER" in result.stderr


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS release compiler")
def test_intel_build_plan_keeps_native_mach_probe_and_monterey() -> None:
    result = subprocess.run([sys.executable, str(BUILDER), "--arch", "x86_64", "--print-plan"],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    plan = json.loads(result.stdout)
    assert plan["GOARCH"] == "amd64"
    assert plan["CGO_ENABLED"] == "1"
    assert "-arch x86_64" in plan["CGO_CFLAGS"]
    assert "-mmacosx-version-min=12.0" in plan["CGO_CFLAGS"]
    assert "-mmacosx-version-min=12.0" in plan["CGO_LDFLAGS"]
    assert plan["GOTOOLCHAIN"].startswith("go1.26.")


@pytest.mark.skipif(sys.platform != "darwin", reason="Mach-O verification")
def test_universal_bridge_verification_requests_all_architectures(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[list[str]] = []
    import scripts.build_atbsys_bridge as builder

    def fake_run(command: list[str], *args, **kwargs) -> str:
        calls.append(list(command))
        if "lipo" in command[0]:
            return "arm64 x86_64"
        if "otool" in command[0]:
            assert "-arch" in command and "all" in command, "otool must request -arch all to inspect all slices on Intel hosts"
            return (
                "cmd LC_BUILD_VERSION\nminos 12.0\n"
                "cmd LC_BUILD_VERSION\nminos 12.0\n"
            )
        return ""

    monkeypatch.setattr(builder, "run", fake_run)
    dummy = tmp_path / "bridge"
    dummy.write_bytes(b"dummy")
    builder.verify_binary(dummy, "universal", "12.0")
    otool_calls = [c for c in calls if c and Path(c[0]).name == "otool"]
    assert any("-arch" in c and "all" in c for c in otool_calls)


@pytest.mark.skipif(sys.platform != "darwin", reason="Mach-O verification")
def test_universal_bridge_verification_rejects_missing_slice_metadata(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import scripts.build_atbsys_bridge as builder

    def fake_run(command: list[str], *args, **kwargs) -> str:
        if "lipo" in command[0]:
            return "arm64 x86_64"
        if "otool" in command[0]:
            return "cmd LC_BUILD_VERSION\nminos 12.0\n"
        return ""

    monkeypatch.setattr(builder, "run", fake_run)
    dummy = tmp_path / "bridge"
    dummy.write_bytes(b"dummy")
    with pytest.raises(ValueError, match=r"Mach-O minimum OS \['12.0'\] does not satisfy declared macOS 12.0"):
        builder.verify_binary(dummy, "universal", "12.0")


@pytest.mark.skipif(sys.platform != "darwin", reason="Mach-O verification")
def test_invalid_bridge_artifact_is_rejected(tmp_path: Path) -> None:
    binary = tmp_path / "atbsys"
    binary.write_text("not a compiled helper", encoding="utf-8")
    result = subprocess.run([sys.executable, str(BUILDER), "--verify", str(binary), "--arch", "arm64"],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode != 0
    assert "Mach-O" in result.stderr


@pytest.mark.skipif(sys.platform != "darwin", reason="Mach-O verification")
def test_run_retries_transient_timeout_and_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    import scripts.build_atbsys_bridge as builder

    popen_calls: list[dict[str, object]] = []
    killpg_calls: list[tuple[int, int]] = []

    class _FakeProcess:
        def __init__(self, command: list[str], **kwargs: object) -> None:
            self.attempt = len(popen_calls)
            popen_calls.append({"command": command, **kwargs})
            self.pid = 4200 + self.attempt
            self.returncode = 0
            self.waited = False

        def __enter__(self) -> _FakeProcess:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def communicate(self, timeout: int | None = None) -> tuple[str, str]:
            if self.attempt == 0:
                raise subprocess.TimeoutExpired(popen_calls[self.attempt]["command"], timeout or 1)
            return ("arm64\n", "")

        def poll(self) -> int | None:
            return None

        def wait(self) -> int:
            self.waited = True
            return 0

    monkeypatch.setattr(builder.subprocess, "Popen", _FakeProcess)
    monkeypatch.setattr(builder.os, "killpg", lambda pid, sig: killpg_calls.append((pid, sig)))

    output = builder.run(["/usr/bin/lipo", "-archs", "dummy"], timeout=1, retries=1)
    assert output == "arm64"
    assert len(popen_calls) == 2
    assert all(call.get("stdin") is subprocess.DEVNULL for call in popen_calls)
    assert len(killpg_calls) == 1


@pytest.mark.skipif(sys.platform != "darwin", reason="Mach-O verification")
def test_run_exhausted_timeout_ignores_process_lookup_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import scripts.build_atbsys_bridge as builder

    attempts = 0

    class _AlwaysTimeoutProcess:
        def __init__(self, command: list[str], **kwargs: object) -> None:
            nonlocal attempts
            attempts += 1
            self.command = command
            self.pid = 5100 + attempts
            self.returncode = None

        def __enter__(self) -> _AlwaysTimeoutProcess:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def communicate(self, timeout: int | None = None) -> tuple[str, str]:
            raise subprocess.TimeoutExpired(self.command, timeout or 1)

        def poll(self) -> int | None:
            return None

        def wait(self) -> int:
            return -9

    def _raise_lookup_error(pid: int, sig: int) -> None:
        raise ProcessLookupError("already exited")

    monkeypatch.setattr(builder.subprocess, "Popen", _AlwaysTimeoutProcess)
    monkeypatch.setattr(builder.os, "killpg", _raise_lookup_error)

    with pytest.raises(subprocess.TimeoutExpired):
        builder.run(["/usr/bin/lipo", "-archs", "dummy"], timeout=1, retries=1)
    assert attempts == 2


@pytest.mark.skipif(sys.platform != "darwin", reason="Mach-O verification")
def test_verify_binary_uses_resilient_timeout_and_retry(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import scripts.build_atbsys_bridge as builder

    recorded: list[tuple[list[str], dict[str, object]]] = []

    def _fake_run(command: list[str], *args: object, **kwargs: object) -> str:
        recorded.append((list(command), dict(kwargs)))
        if "lipo" in command[0]:
            return "arm64"
        if "otool" in command[0]:
            return "cmd LC_BUILD_VERSION\nminos 12.0\n"
        return ""

    monkeypatch.setattr(builder, "run", _fake_run)
    dummy = tmp_path / "atbsys"
    dummy.write_bytes(b"dummy")
    builder.verify_binary(dummy, "arm64", "12.0")

    lipo_calls = [(cmd, kw) for cmd, kw in recorded if cmd and Path(cmd[0]).name == "lipo"]
    otool_calls = [(cmd, kw) for cmd, kw in recorded if cmd and Path(cmd[0]).name == "otool"]
    assert len(lipo_calls) == 1
    assert len(otool_calls) == 1
    for _, kw in lipo_calls + otool_calls:
        assert int(kw.get("timeout", 0)) >= 60
        assert int(kw.get("retries", 0)) >= 1


@pytest.mark.parametrize("requested,expected", [("x86_64", "x86_64"), ("all", "all"), ("invalid", None)])
def test_local_dmg_honors_requested_architecture(tmp_path: Path, requested: str, expected: str | None) -> None:
    source = (ROOT / "scripts/build_app_dmg.sh").read_text()
    arch_line_idx = source.index("TARGET_ARCH_MODE=")
    prefix = source[: source.index("\n", arch_line_idx) + 1]
    script = tmp_path / "build.sh"
    script.write_text(prefix + '\nprintf "%s\\n" "$TARGET_ARCH_MODE"\n', encoding="utf-8")
    result = subprocess.run(["/bin/bash", str(script), requested],
                            env={k: v for k, v in os.environ.items() if k != "CLI_ARCH"},
                            capture_output=True, text=True, timeout=10)
    if expected is None:
        assert result.returncode != 0
        assert "Unknown architecture" in result.stderr
    else:
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == expected


def test_rejected_notarization_is_a_failed_dmg_build(tmp_path: Path) -> None:
    source = (ROOT / "scripts/build_app_dmg.sh").read_text()
    start = source.index('    local NOTARY_CMD=""')
    end = source.index('\n    echo "🎉 Successfully built DMG', start)
    script = tmp_path / "notarize.sh"
    script.write_text('''#!/bin/bash
set -e
xcrun() { echo 'status: Invalid'; return 1; }
NOTARY_PROFILE=audit
DMG_PATH=/tmp/nonexistent-audit.dmg
notarize() {
''' + source[start:end] + '\n}\nnotarize\n', encoding="utf-8")
    result = subprocess.run(["/bin/bash", str(script)], capture_output=True, text=True, timeout=10)
    assert result.returncode != 0, "Apple rejection must not be reported as a successful build"
    assert "Notarization failed" in result.stdout
