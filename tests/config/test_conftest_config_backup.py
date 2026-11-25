"""Tests for user config backup and restore mechanism in conftest.py."""
import tempfile
from pathlib import Path

from tests.conftest import (
    _CONFIG_BACKUP_DATA,
    _CONFIG_INITIAL_FILES,
    _backup_user_configs,
    _restore_user_configs,
)


def test_restore_user_configs_restores_modified_file(tmp_path, monkeypatch):
    test_file = tmp_path / "dummy_cfg.xml"
    original_content = b"<CONFIG>original</CONFIG>"
    test_file.write_bytes(original_content)

    monkeypatch.setitem(_CONFIG_BACKUP_DATA, test_file.resolve(), original_content)
    monkeypatch.setitem(_CONFIG_INITIAL_FILES, tmp_path.resolve(), {test_file.resolve()})

    # Simulate modification during test
    test_file.write_bytes(b"<CONFIG>tampered</CONFIG>")
    assert test_file.read_bytes() == b"<CONFIG>tampered</CONFIG>"

    # Run restore
    _restore_user_configs()
    assert test_file.read_bytes() == original_content


def test_restore_user_configs_removes_untracked_new_files(tmp_path, monkeypatch):
    test_file = tmp_path / "dummy_cfg.xml"
    original_content = b"<CONFIG>original</CONFIG>"
    test_file.write_bytes(original_content)

    monkeypatch.setitem(_CONFIG_BACKUP_DATA, test_file.resolve(), original_content)
    monkeypatch.setitem(_CONFIG_INITIAL_FILES, tmp_path.resolve(), {test_file.resolve()})

    # Simulate a stray new file created during tests
    stray_file = tmp_path / "stray.xml"
    stray_file.write_bytes(b"<STRAY/>")
    assert stray_file.exists()

    _restore_user_configs()
    assert not stray_file.exists()
    assert test_file.read_bytes() == original_content


def test_restore_user_configs_recreates_deleted_file(tmp_path, monkeypatch):
    test_file = tmp_path / "dummy_cfg.xml"
    original_content = b"<CONFIG>original</CONFIG>"
    test_file.write_bytes(original_content)

    monkeypatch.setitem(_CONFIG_BACKUP_DATA, test_file.resolve(), original_content)
    monkeypatch.setitem(_CONFIG_INITIAL_FILES, tmp_path.resolve(), {test_file.resolve()})

    test_file.unlink()
    assert not test_file.exists()

    _restore_user_configs()
    assert test_file.exists()
    assert test_file.read_bytes() == original_content
