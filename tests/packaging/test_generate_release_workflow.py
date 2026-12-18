"""Tests for scripts/ci/generate_release_workflow.py."""
import os
import subprocess
import tempfile
import yaml
import pytest
from scripts.ci.generate_release_workflow import generate_workflow_yaml, parse_args

def test_generate_workflow_both_both_yes():
    yaml_str = generate_workflow_yaml(arch="both", package_type="both", create_release=True)
    assert 'LDFLAGS: "-Wl,-needed_framework,AppKit"' in yaml_str
    assert "PySide6>=6.8.0" not in yaml_str
    assert "nuitka==4.2.2" in yaml_str
    assert "macos-latest" in yaml_str
    assert "macos-14" not in yaml_str
    assert "macos-15" not in yaml_str
    data = yaml.safe_load(yaml_str)
    jobs = data.get("jobs", {})
    assert "build-matrix" in jobs
    assert "build-universal-pkg" in jobs
    assert "linux-release" in jobs
    assert jobs["linux-release"]["uses"] == "./.github/workflows/release-linux.yml"
    assert "publish-release" in jobs
    assert "linux-release" in jobs["publish-release"]["needs"]
    assert "publish-linux-channels" in jobs
    assert jobs["publish-linux-channels"]["uses"] == "./.github/workflows/publish-linux-channels.yml"
    assert jobs["publish-linux-channels"]["needs"] == ["publish-release"]
    assert data["permissions"]["pages"] == "write"
    assert data["permissions"]["id-token"] == "write"
    assert "ubuntu" not in yaml_str
    matrix = jobs["build-matrix"]["strategy"]["matrix"]["include"]
    assert len(matrix) == 4
    targets = [m["target"] for m in matrix]
    assert "dmg-arm64" in targets
    assert "dmg-x86_64" in targets
    assert "store-arm64" in targets
    assert "store-x86_64" in targets

def test_generate_workflow_arm64_dmg_only_no_release():
    yaml_str = generate_workflow_yaml(arch="arm64", package_type="dmg", create_release=False, include_linux=False)
    data = yaml.safe_load(yaml_str)
    jobs = data.get("jobs", {})
    assert "build-matrix" in jobs
    assert "build-universal-pkg" not in jobs
    assert "linux-release" not in jobs
    assert "publish-release" not in jobs
    matrix = jobs["build-matrix"]["strategy"]["matrix"]["include"]
    assert len(matrix) == 1
    assert matrix[0]["target"] == "dmg-arm64"
    assert matrix[0]["arch"] == "arm64"
    assert matrix[0]["os"] == "macos-latest"

def test_generate_workflow_x86_pkg_only():
    yaml_str = generate_workflow_yaml(arch="x86_64", package_type="pkg", create_release=True, include_linux=False)
    data = yaml.safe_load(yaml_str)
    jobs = data.get("jobs", {})
    assert "build-matrix" in jobs
    assert "build-universal-pkg" not in jobs
    assert "linux-release" not in jobs
    assert "publish-release" in jobs
    matrix = jobs["build-matrix"]["strategy"]["matrix"]["include"]
    assert len(matrix) == 1
    assert matrix[0]["target"] == "store-x86_64"

def test_generate_workflow_x86_runner_customization():
    yaml_str_hosted = generate_workflow_yaml(arch="x86_64", package_type="dmg", create_release=False, x86_runner="macos-13")
    data = yaml.safe_load(yaml_str_hosted)
    matrix = data["jobs"]["build-matrix"]["strategy"]["matrix"]["include"]
    assert matrix[0]["os"] == "macos-13"

def test_generate_workflow_arm_runner_customization():
    yaml_str_local = generate_workflow_yaml(arch="arm64", package_type="dmg", create_release=False, arm_runner="self-hosted")
    data = yaml.safe_load(yaml_str_local)
    matrix = data["jobs"]["build-matrix"]["strategy"]["matrix"]["include"]
    assert matrix[0]["os"] == ["self-hosted", "macOS", "ARM64"]
    assert data["on"]["workflow_dispatch"]["inputs"]["arm_runner"]["default"] == "self-hosted"

def test_generated_workflow_sets_per_target_pkg_deployment_targets():
    yaml_str = generate_workflow_yaml(arch="both", package_type="both", create_release=True)
    data = yaml.safe_load(yaml_str)
    pkg_steps = data["jobs"]["build-universal-pkg"]["steps"]
    arm_step = next(s for s in pkg_steps if s.get("name") == "Package and Sign ARM64 Mac App Store PKG")
    uni_step = next(s for s in pkg_steps if s.get("name") == "Package and Sign Universal Mac App Store PKG")
    assert arm_step["env"]["MACOSX_DEPLOYMENT_TARGET"] == "13.0"
    assert uni_step["env"]["MACOSX_DEPLOYMENT_TARGET"] == "12.0"
    pub_steps = data["jobs"]["publish-release"]["steps"]
    gen_step = next(s for s in pub_steps if "generate_latest_json.py" in str(s.get("run", "")))
    gen_run = str(gen_step["run"])
    for needle in (
        "darwin-aarch64=*-macos-arm64.dmg",
        "darwin-x86_64=*-macos-x86_64.dmg",
        "linux-x86_64=*-linux-x86_64.AppImage",
        "linux-x86_64-deb=*-linux-x86_64.deb",
        "linux-x86_64-rpm=*-linux-x86_64.rpm",
        "linux-aarch64-deb=*-linux-arm64.deb",
        "linux-aarch64-rpm=*-linux-arm64.rpm",
    ):
        assert needle in gen_run
    with open(".github/workflows/release.yml", "r", encoding="utf-8") as f:
        assert yaml_str == f.read()


def test_cli_invocation():
    with tempfile.NamedTemporaryFile(suffix=".yml", delete=False) as tf:
        out_path = tf.name
    try:
        cmd = [
            "python", "scripts/ci/generate_release_workflow.py",
            "--arch", "both",
            "--package-type", "both",
            "--create-release", "yes",
            "--output", out_path
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        assert res.returncode == 0, f"CLI failed: {res.stderr}"
        with open(out_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        assert "jobs" in data
        assert "build-matrix" in data["jobs"]
    finally:
        if os.path.exists(out_path):
            os.remove(out_path)
