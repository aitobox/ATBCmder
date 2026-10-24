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
