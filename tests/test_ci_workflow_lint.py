"""Validate .github/workflows/release.yml YAML syntax and job structure."""
import os
import yaml
import pytest

WORKFLOW_PATH = os.path.abspath(".github/workflows/release.yml")

def test_release_workflow_syntax():
    assert os.path.exists(WORKFLOW_PATH), f"Workflow not found at {WORKFLOW_PATH}"
    with open(WORKFLOW_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    jobs = data.get("jobs", {})
    assert "build-matrix" in jobs
    assert "build-universal-pkg" in jobs
    assert "publish-release" in jobs

    # Verify triggers
    triggers = data.get("on") or data.get(True) or {}
    assert "push" in triggers
    assert "tags" in triggers["push"]
    assert "workflow_dispatch" in triggers

    # Verify matrix
    matrix_job = jobs["build-matrix"]
    matrix = matrix_job.get("strategy", {}).get("matrix", {}).get("include", [])
    assert len(matrix) == 4
    targets = [item.get("target") for item in matrix]
    assert "dmg-arm64" in targets
    assert "dmg-x86_64" in targets
    assert "store-arm64" in targets
    assert "store-x86_64" in targets
