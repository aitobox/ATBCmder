"""Tests for scripts/ci/package_store_pkg.sh syntax and validation."""
import subprocess
import os
import pytest

SCRIPT_PATH = os.path.abspath("scripts/ci/package_store_pkg.sh")

def test_package_store_pkg_syntax():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", "-n", SCRIPT_PATH], capture_output=True, text=True)
    assert result.returncode == 0, f"Bash syntax check failed: {result.stderr}"

def test_package_store_pkg_missing_app():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", SCRIPT_PATH, "/nonexistent/path/ATBCmder.app"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "not found" in result.stderr or "not found" in result.stdout

def test_package_store_pkg_custom_suffix():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", SCRIPT_PATH, "/nonexistent/path/ATBCmder.app", "arm64"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "not found" in result.stderr or "not found" in result.stdout
