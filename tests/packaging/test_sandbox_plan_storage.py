"""Keep sandbox plan writes separate from the real user's deletion boundary."""
from __future__ import annotations

import json
import os
from pathlib import Path
import plistlib
import subprocess

import pytest
from tests._paths import REPO_ROOT
from tests._platform import macos_only

ROOT = REPO_ROOT


@pytest.fixture(scope="module")
def bridge(tmp_path_factory: pytest.TempPathFactory) -> Path:
    binary = tmp_path_factory.mktemp("sandbox-plan-bridge") / "atbsys"
    version = (ROOT / "src/atbsys-bridge/.go-version").read_text().strip()
    subprocess.run(["go", "build", "-o", str(binary), "."], cwd=ROOT / "src/atbsys-bridge",
                   env={**os.environ, "GOTOOLCHAIN": "go" + version}, check=True, capture_output=True, timeout=180)
    return binary


def invoke(bridge: Path, home: Path, control: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(bridge), *args, "--home", str(home)],
                          env={
                              **os.environ,
                              "HOME": str(control),
                              "ATBSYS_PLAN_HOME": str(control),
                              "APP_SANDBOX_CONTAINER_ID": "com.aitobox.atbcmder",
                          },
                          capture_output=True, text=True, timeout=25)


def test_cleanup_preview_can_write_plans_when_real_home_is_read_only(bridge: Path, tmp_path: Path) -> None:
    home, control = tmp_path / "real-home", tmp_path / "container-home"
    home.mkdir()
    control.mkdir()
    home.chmod(0o500)
    try:
        result = invoke(bridge, home, control, "clean", "--dry-run", "--json")
        assert result.returncode == 0, result.stderr
        plan = json.loads(result.stdout)["plan_id"]
        assert (control / ".config/atbsys/clean-plans" / f"{plan}.json").is_file()
        assert not (home / ".config").exists()
    finally:
        home.chmod(0o700)


@macos_only("uninstalls a .app from /Applications")
def test_uninstall_preview_keeps_its_plan_in_the_container(bridge: Path, tmp_path: Path) -> None:
    home, control = tmp_path / "real-home", tmp_path / "container-home"
    app = home / "Applications/Audit.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleName": "Audit", "CFBundleIdentifier": "org.atb.packaging"}))
    control.mkdir()
    home.chmod(0o500)
    try:
        result = invoke(bridge, home, control, "uninstall", "--dry-run", str(app))
        assert result.returncode == 0, result.stderr
        plan = json.loads(result.stdout)["plan_id"]
        assert (control / ".cache/atbsys/uninstall-plans" / f"{plan}.json").is_file()
        assert not (home / ".cache").exists()
    finally:
        home.chmod(0o700)


def test_plan_storage_override_does_not_expand_cleanup_scope(bridge: Path, tmp_path: Path) -> None:
    home, control = tmp_path / "real-home", tmp_path / "container-home"
    home.mkdir()
    valuable = control / "Documents/kept"
    valuable.parent.mkdir(parents=True)
    valuable.write_text("keep", encoding="utf-8")
    result = invoke(bridge, home, control, "clean", "--execute", str(valuable))
    assert json.loads(result.stdout.splitlines()[-1])["errors"]
    assert valuable.exists()


def test_container_plans_still_honor_real_home_whitelist(bridge: Path, tmp_path: Path) -> None:
    home, control = tmp_path / "real-home", tmp_path / "container-home"
    control.mkdir()
    cache = home / "Library/Caches/Protected"
    cache.mkdir(parents=True)
    (cache / "valuable").write_text("keep", encoding="utf-8")
    whitelist = home / ".config/atbsys/whitelist"
    whitelist.parent.mkdir(parents=True)
    whitelist.write_text(str(cache), encoding="utf-8")
    result = invoke(bridge, home, control, "clean", "--dry-run", "--json")
    assert result.returncode == 0, result.stderr
    assert str(cache) not in [p for category in json.loads(result.stdout)["categories"] for p in category["paths"]]


def test_redirected_container_plan_directory_is_rejected(bridge: Path, tmp_path: Path) -> None:
    home, control, outside = tmp_path / "home", tmp_path / "container", tmp_path / "outside"
    for path in (home, control, outside):
        path.mkdir()
    (control / ".config").symlink_to(outside, target_is_directory=True)
    result = invoke(bridge, home, control, "clean", "--dry-run", "--json")
    assert result.returncode != 0
    assert list(outside.iterdir()) == []


def test_cleanup_executes_the_container_plan_against_its_original_home(bridge: Path, tmp_path: Path) -> None:
    home, control = tmp_path / "home", tmp_path / "container"
    cache = home / "Library/Caches/Disposable"
    cache.mkdir(parents=True)
    (cache / "temporary").write_text("cache", encoding="utf-8")
    control.mkdir()
    preview = invoke(bridge, home, control, "clean", "--dry-run", "--json")
    assert preview.returncode == 0, preview.stderr
    preview_data = json.loads(preview.stdout)
    ready_paths = {item["path"] for item in preview_data.get("items", []) if item.get("eligibility") == "ready"}
    assert str(cache.resolve()) in ready_paths, preview_data.get("items")
    plan = preview_data["plan_id"]
    result = invoke(bridge, home, control, "clean", "--execute", "--plan-id", plan, str(cache))
    assert result.returncode == 0, result.stderr
    assert not json.loads(result.stdout.splitlines()[-1])["errors"]
    assert not cache.exists()
    other = tmp_path / "different-home"
    other.mkdir()
    replay = invoke(bridge, other, control, "clean", "--execute", "--plan-id", plan, str(cache))
    assert replay.returncode != 0
    assert "another home" in replay.stderr


def test_qprocess_keeps_real_home_and_container_storage_separate(qapp, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    from atbcmder.platform import macos_sandbox

    container = tmp_path / "container"
    monkeypatch.setattr(macos_sandbox, "is_sandboxed", lambda: True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: container))
    bridge_controller = AtbSysBridge(binary_path="/usr/bin/true")
    assert bridge_controller.run_clean_scan(home_dir=str(tmp_path / "real-home"))
    proc = bridge_controller._clean_process
    assert proc.processEnvironment().value("ATBSYS_PLAN_HOME") == str(container)
    assert proc.arguments()[-2:] == ["--home", str(tmp_path / "real-home")]
    proc.waitForFinished(3000)


@macos_only("uninstalls a .app from /Applications")
def test_uninstall_consumes_the_original_plan_from_container_storage(bridge: Path, tmp_path: Path) -> None:
    home, control = tmp_path / "home", tmp_path / "container"
    app = home / "Applications/Temporary.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleName": "Temporary", "CFBundleIdentifier": "org.atb.packaging.temporary"}))
    control.mkdir()
    preview = invoke(bridge, home, control, "uninstall", "--dry-run", str(app))
    assert preview.returncode == 0, preview.stderr
    result = subprocess.run([str(bridge), "uninstall", "--execute", str(app), "--plan-stdin", "--home", str(home)],
                            input=preview.stdout,
                            env={
                                **os.environ,
                                "HOME": str(control),
                                "ATBSYS_PLAN_HOME": str(control),
                                "APP_SANDBOX_CONTAINER_ID": "com.aitobox.atbcmder",
                            },
                            capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.splitlines()[-1])["success"]
    assert not app.exists()
