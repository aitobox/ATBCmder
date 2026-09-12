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

def test_testx86_workflow_syntax():
    testx86_path = os.path.abspath(".github/workflows/testx86.yml")
    assert os.path.exists(testx86_path), f"Workflow not found at {testx86_path}"
    with open(testx86_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    jobs = data.get("jobs", {})
    assert "test" in jobs
    test_job = jobs["test"]
    assert test_job.get("runs-on") == ["self-hosted", "macOS", "X64"]

    # Verify triggers
    triggers = data.get("on") or data.get(True) or {}
    assert "workflow_dispatch" in triggers
    assert "push" in triggers
    assert "tags" in triggers["push"]

def test_testarm_workflow_syntax():
    test_path = os.path.abspath(".github/workflows/test.yml")
    assert os.path.exists(test_path), f"Workflow not found at {test_path}"
    with open(test_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    jobs = data.get("jobs", {})
    assert "test" in jobs
    test_job = jobs["test"]
    assert test_job.get("runs-on") == "macos-14"

    # Verify triggers
    triggers = data.get("on") or data.get(True) or {}
    assert "workflow_dispatch" in triggers
    assert "push" in triggers
    assert "tags" in triggers["push"]
