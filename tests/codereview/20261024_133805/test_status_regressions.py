"""Run status package regression tests without putting audit tests in production."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path


def test_status_go_regressions(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[3]
    bridge = root / "src" / "atbsys-bridge"
    source = Path(__file__).with_name("status_regression_test.go")
    overlay = tmp_path / "status-overlay.json"
    overlay.write_text(json.dumps({"Replace": {str(bridge / "cmd/status/audit_regression_test.go"): str(source)}}))
    result = subprocess.run(
        ["go", "test", "-overlay", str(overlay), "./cmd/status", "-run", "TestAudit", "-count=1", "-v"],
        cwd=bridge, capture_output=True, text=True, timeout=40, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_status_ignores_desktop_path_and_locale(bridge_binary: Path, tmp_path: Path) -> None:
    import os

    marker = tmp_path / "path-probe-ran"
    shim = tmp_path / "sysctl"
    shim.write_text(f"#!/bin/sh\n/usr/bin/touch '{marker}'\nexit 1\n")
    shim.chmod(0o755)
    env = {**os.environ, "PATH": str(tmp_path), "LC_ALL": "ru_RU.UTF-8"}
    result = subprocess.run(
        [str(bridge_binary), "status", "--once"],
        env=env, capture_output=True, text=True, timeout=3, check=False,
    )
    assert result.returncode == 0, result.stderr
    snapshot = json.loads(result.stdout)
    assert not marker.exists()
    assert snapshot["memory"]["total_gb"] > 0
    assert snapshot["memory"]["available"]
    assert snapshot["top_processes"]
    root = next(disk for disk in snapshot["disk"] if disk["mount"] == "/")
    assert root["free_kind"] == "available"
    assert root["free_gb"] >= 0
