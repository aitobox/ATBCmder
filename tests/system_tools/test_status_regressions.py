"""Status command regressions exercised against a freshly built bridge binary.

The Go-level status audit tests live in ``src/atbsys-bridge/cmd/status/`` and run with
``go test ./...``."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path


def test_status_ignores_desktop_path_and_locale(bridge_binary: Path, tmp_path: Path) -> None:
    import os

    marker = tmp_path / "path-probe-ran"
    shim = tmp_path / "sysctl"
    shim.write_text(f"#!/bin/sh\n/usr/bin/touch '{marker}'\nexit 1\n")
    shim.chmod(0o755)
    env = {**os.environ, "PATH": str(tmp_path), "LC_ALL": "ru_RU.UTF-8"}
    result = subprocess.run(
        [str(bridge_binary), "status", "--once"],
        env=env, capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == 0, result.stderr
    snapshot = json.loads(result.stdout)
    assert not marker.exists()
    assert snapshot["memory"]["total_gb"] > 0
    assert snapshot["memory"]["available"]
    assert snapshot["top_processes"]
    root = next((disk for disk in snapshot["disk"] if disk["mount"] == "/"), None)
    assert root is not None, f"root mount missing from snapshot disk={snapshot['disk']!r}"
    assert root["free_kind"] == "available"
    assert root["free_gb"] >= 0
