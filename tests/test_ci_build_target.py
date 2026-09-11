"""Tests for scripts/ci/build_target.sh argument validation and syntax."""
import subprocess
import os
import pytest

SCRIPT_PATH = os.path.abspath("scripts/ci/build_target.sh")

def test_build_target_syntax():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", "-n", SCRIPT_PATH], capture_output=True, text=True)
    assert result.returncode == 0, f"Bash syntax check failed: {result.stderr}"

def test_build_target_missing_args():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", SCRIPT_PATH], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Usage:" in result.stderr or "Usage:" in result.stdout

def test_build_target_invalid_type():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", SCRIPT_PATH, "invalid_type", "arm64"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Invalid build type" in result.stderr or "Invalid build type" in result.stdout

def test_build_target_invalid_arch():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", SCRIPT_PATH, "dmg", "invalid_arch"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Invalid architecture" in result.stderr or "Invalid architecture" in result.stdout
