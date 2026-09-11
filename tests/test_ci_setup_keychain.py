"""Tests for scripts/ci/setup_keychain.sh syntax and help/cleanup flags."""
import subprocess
import os
import pytest

SCRIPT_PATH = os.path.abspath("scripts/ci/setup_keychain.sh")

def test_setup_keychain_syntax():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", "-n", SCRIPT_PATH], capture_output=True, text=True)
    assert result.returncode == 0, f"Bash syntax check failed: {result.stderr}"

def test_setup_keychain_missing_vars():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    env = os.environ.copy()
    env.pop("MAC_CERTS_P12_BASE64", None)
    env.pop("MAC_CERTS_PASSWORD", None)
    result = subprocess.run(["bash", SCRIPT_PATH, "--check"], env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "MAC_CERTS_P12_BASE64 is not set" in result.stderr

def test_setup_keychain_cleanup_noop():
    assert os.path.exists(SCRIPT_PATH), f"Script not found at {SCRIPT_PATH}"
    result = subprocess.run(["bash", SCRIPT_PATH, "--cleanup"], capture_output=True, text=True)
    assert result.returncode == 0
