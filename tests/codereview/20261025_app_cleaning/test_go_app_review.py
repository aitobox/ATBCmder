"""Run injected process-evidence and traversal-limit regressions in the Go module."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess


def test_app_rule_process_and_plan_regressions(tmp_path: Path) -> None:
    audit = Path(__file__).resolve().parent
    root = audit.parents[2]
    source = root / 'src/atbsys-bridge'
    overlay = tmp_path / 'app-review.json'
    overlay.write_text(json.dumps({'Replace': {str(source / 'cmd/clean/app_review_test.go'): str(audit / 'app_review_test.go')}}), encoding='utf-8')
    result = subprocess.run(['go', 'test', '-race', '-overlay', str(overlay), './cmd/clean', '-run', '^TestPerApp', '-count=1', '-timeout=60s'], cwd=source, env={**os.environ, 'GOTOOLCHAIN': 'go1.26.10'}, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
