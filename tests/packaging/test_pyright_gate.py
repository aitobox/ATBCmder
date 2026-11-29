"""Issue #312: pyright baseline gate for core/ and vfs/."""

from __future__ import annotations

import json
import tomllib
from collections import Counter

from scripts.ci import pyright_gate
from tests._paths import REPO_ROOT


def _diag(file: str, rule: str, message: str, severity: str = "error", line: int = 1) -> dict:
    return {
        "file": file,
        "rule": rule,
        "message": message,
        "severity": severity,
        "range": {"start": {"line": line, "character": 0}},
    }


def test_pyproject_scopes_pyright_to_core_and_vfs() -> None:
    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pyright = config["tool"]["pyright"]
    assert pyright["typeCheckingMode"] == "basic"
    assert pyright["include"] == ["src/atbcmder/core", "src/atbcmder/vfs"]
    assert any(dep.startswith("pyright==") for dep in config["project"]["optional-dependencies"]["test"])


def test_ci_workflow_runs_pyright_gate() -> None:
    text = (REPO_ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert "python -m scripts.ci.pyright_gate" in text


def test_baseline_file_is_valid_and_relative() -> None:
    data = json.loads(pyright_gate.BASELINE_PATH.read_text(encoding="utf-8"))
    assert data["errors"], "baseline should record the existing errors"
    for entry in data["errors"]:
        assert entry["file"].startswith("src/atbcmder/"), entry
        assert "\n" not in entry["message"]
        assert entry["count"] >= 1


def test_collect_errors_ignores_lines_warnings_and_detail(tmp_path) -> None:
    root = tmp_path
    report = {
        "generalDiagnostics": [
            _diag(f"{root}/src/a.py", "reportArgumentType", "Bad arg\n  detail one", line=3),
            _diag(f"{root}/src/a.py", "reportArgumentType", "Bad arg\n  detail two", line=40),
            _diag(f"{root}/src/a.py", "reportMissingModuleSource", "Stub only", severity="warning"),
        ]
    }
    counts = pyright_gate.collect_errors(report, root=root)
    assert counts == Counter({("src/a.py", "reportArgumentType", "Bad arg"): 2})


def test_new_errors_only_reports_excess_over_baseline() -> None:
    key = ("src/a.py", "reportCallIssue", "Expected 1 argument")
    other = ("src/b.py", "reportIndexIssue", "Not subscriptable")
    baseline = Counter({key: 2, other: 1})
    assert not pyright_gate.new_errors(Counter({key: 1}), baseline)
    assert pyright_gate.new_errors(Counter({key: 3, other: 1}), baseline) == Counter({key: 1})


def test_gate_fails_when_no_files_are_analyzed(monkeypatch) -> None:
    monkeypatch.setattr(pyright_gate, "run_pyright", lambda: {"summary": {"filesAnalyzed": 0}})
    assert pyright_gate.main([]) == 2


def test_gate_fails_on_new_error_and_passes_once_baselined(monkeypatch, tmp_path) -> None:
    root = pyright_gate.REPO_ROOT
    report = {
        "summary": {"filesAnalyzed": 1},
        "generalDiagnostics": [_diag(f"{root}/src/atbcmder/core/x.py", "reportCallIssue", "Boom")],
    }
    monkeypatch.setattr(pyright_gate, "run_pyright", lambda: report)
    monkeypatch.setattr(pyright_gate, "BASELINE_PATH", tmp_path / "baseline.json")
    assert pyright_gate.main([]) == 1
    assert pyright_gate.main(["--update"]) == 0
    assert pyright_gate.main([]) == 0


def test_dump_and_load_baseline_round_trip(tmp_path) -> None:
    path = tmp_path / "baseline.json"
    counts = Counter({("src/a.py", "reportCallIssue", "msg"): 2})
    pyright_gate.dump_baseline(counts, path)
    assert pyright_gate.load_baseline(path) == counts
    assert pyright_gate.load_baseline(tmp_path / "missing.json") == Counter()
