"""Issue #313: per-test timeout and non-gating coverage summary in the macOS CI job."""

from __future__ import annotations

import tomllib

import yaml
from tests._paths import REPO_ROOT


def _pyproject() -> dict:
    return tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _test_job_steps() -> dict[str, dict]:
    data = yaml.safe_load((REPO_ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8"))
    return {s.get("name", ""): s for s in data["jobs"]["test"]["steps"]}


def test_test_extras_include_timeout_and_cov() -> None:
    extras = _pyproject()["project"]["optional-dependencies"]["test"]
    assert any(dep.startswith("pytest-timeout") for dep in extras)
    assert any(dep.startswith("pytest-cov") for dep in extras)
    assert any(dep.startswith("pytest-xdist") for dep in extras)


def test_ci_test_workflows_use_pytest_xdist_loadscope() -> None:
    for rel in (
        ".github/workflows/test.yml",
        ".github/workflows/test-linux.yml",
        ".github/workflows/testx86.yml",
    ):
        data = yaml.safe_load((REPO_ROOT / rel).read_text(encoding="utf-8"))
        run_step = next(s for s in data["jobs"]["test"]["steps"] if s.get("name") == "Run pytest")
        cmd = run_step["run"]
        assert "-n auto" in cmd, f"{rel} missing -n auto"
        assert "--dist loadscope" in cmd, f"{rel} missing --dist loadscope"


def test_pytest_has_per_test_timeout() -> None:
    options = _pyproject()["tool"]["pytest"]["ini_options"]
    assert 0 < options["timeout"] <= 300
    assert options["timeout_method"] == "thread"


def test_coverage_measures_the_package() -> None:
    assert _pyproject()["tool"]["coverage"]["run"]["source"] == ["atbcmder"]


def test_ci_collects_coverage_without_gating() -> None:
    steps = _test_job_steps()
    assert "--cov" in steps["Run pytest"]["run"]
    assert "--cov-fail-under" not in steps["Run pytest"]["run"]
    summary = steps["Coverage summary (non-gating)"]
    assert summary["continue-on-error"] is True
    assert "coverage report" in summary["run"]
    assert "GITHUB_STEP_SUMMARY" in summary["run"]
    names = list(steps)
    assert names.index("Run pytest") < names.index("Coverage summary (non-gating)")


def test_pytest_disables_qt_log_capture() -> None:
    """Keep pytest-qt's qInstallMessageHandler disabled to avoid PySide6 msgHandlerCallback SIGSEGV."""
    options = _pyproject()["tool"]["pytest"]["ini_options"]
    assert "--no-qt-log" in options["addopts"].split()
