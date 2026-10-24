"""Run independent Go deletion-boundary regressions from the audit directory."""

import json
from pathlib import Path
import subprocess


def test_independent_uninstall_and_snapshot_review(tmp_path: Path) -> None:
    """Reject manifest drift and keep shared data when inventory is bounded."""
    audit = Path(__file__).resolve().parent
    repository = audit.parents[2]
    bridge = repository / "src/atbsys-bridge"
    overlay = tmp_path / "review-overlay.json"
    overlay.write_text(json.dumps({"Replace": {
        str(bridge / "internal/safety/audit_review_test.go"): str(audit / "safety_review_regression_test.go"),
        str(bridge / "internal/safety/audit_boundary_test.go"): str(audit / "safety_boundary_review_test.go"),
        str(bridge / "cmd/uninstall/audit_review_test.go"): str(audit / "uninstall_review_regression_test.go"),
    }}), encoding="utf-8")
    result = subprocess.run(
        ["go", "test", "-overlay", str(overlay), "./internal/safety", "./cmd/uninstall", "-run", "TestReview|TestAuditReview", "-count=1", "-timeout=30s"],
        cwd=bridge, text=True, capture_output=True, timeout=45, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
