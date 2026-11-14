"""Issue #205: the CI ruff gate (F, E9, B023 on src/) must stay clean."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]


def _ruff_cmd() -> list[str] | None:
    exe = shutil.which("ruff")
    if exe:
        return [exe]
    try:
        import ruff  # noqa: F401
    except ImportError:
        return None
    return [sys.executable, "-m", "ruff"]


def test_pyproject_declares_ruff_gate() -> None:
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "[tool.ruff.lint]" in text
    assert 'select = ["F", "E9", "B023"]' in text


def test_ci_workflow_runs_ruff() -> None:
    text = (REPO_ROOT / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert "ruff check src" in text


def test_ruff_check_src_is_clean() -> None:
    cmd = _ruff_cmd()
    if cmd is None:
        pytest.skip("ruff is not installed")
    proc = subprocess.run(
        [*cmd, "check", "src", "--output-format", "concise", "--no-cache"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
