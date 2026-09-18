"""Tests for ATBSys system operations audit logging."""

import os
from pathlib import Path
import pytest

from atbcmder.core.atbsys.audit import (
    get_operations_log_path,
    log_clean_operation,
    log_uninstall_operation,
)
from atbcmder.core.atbsys.schemas import CleanCategory


def test_get_operations_log_path(tmp_path, monkeypatch):
    """Verify operations log is placed in ATBCmder's log directory as operations.log."""
    monkeypatch.setattr("atbcmder.core.operation_log.actual_log_path", lambda: tmp_path / "atbcmder.log")
    log_file = get_operations_log_path()
    assert log_file == tmp_path / "operations.log"


def test_log_clean_operation(tmp_path, monkeypatch):
    """Verify clean operation creates structured log entry with freed bytes and categories."""
    target_log = tmp_path / "operations.log"
    monkeypatch.setattr("atbcmder.core.atbsys.audit.get_operations_log_path", lambda: target_log)

    cats = [
        CleanCategory(id="caches", name="System Caches", risk="safe", items=12, size_bytes=1048576, paths=["/tmp/c1"]),
        CleanCategory(id="trash", name="Trash", risk="safe", items=5, size_bytes=2097152, paths=["/tmp/t1"]),
    ]

    log_clean_operation(categories=cats, freed_bytes=3145728, success=True, dry_run=False)

    assert target_log.exists()
    content = target_log.read_text(encoding="utf-8")
    assert "CLEAN" in content
    assert "SUCCESS" in content
    assert "3.00 MB" in content or "3.0 MB" in content or "3145728" in content
    assert "System Caches" in content
    assert "Trash" in content


def test_log_uninstall_operation(tmp_path, monkeypatch):
    """Verify uninstall operation records app metadata, remnant count, and whether remnants_only."""
    target_log = tmp_path / "operations.log"
    monkeypatch.setattr("atbcmder.core.atbsys.audit.get_operations_log_path", lambda: target_log)

    # Full uninstall
    log_uninstall_operation(
        app_name="SampleApp",
        bundle_id="com.example.sample",
        app_path="/Applications/SampleApp.app",
        remnants_count=4,
        freed_bytes=104857600,
        remnants_only=False,
        success=True,
    )

    content = target_log.read_text(encoding="utf-8")
    assert "UNINSTALL" in content
    assert "SampleApp" in content
    assert "com.example.sample" in content
    assert "FULL" in content

    # Remnants only uninstall
    log_uninstall_operation(
        app_name="KeepApp",
        bundle_id="com.keep.app",
        app_path="/Applications/KeepApp.app",
        remnants_count=2,
        freed_bytes=2048,
        remnants_only=True,
        success=True,
    )

    content2 = target_log.read_text(encoding="utf-8")
    assert "REMNANTS_ONLY" in content2
    assert "KeepApp" in content2
