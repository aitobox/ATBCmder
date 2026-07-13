"""
Tests for CopyOptions data model, conflict modes, and auto-rename.
"""
from __future__ import annotations

import os
import tempfile

import pytest

from atbcmder.core.copy_options import (
    CopyOptions, ConflictMode, auto_rename_target, from_config, to_config,
)


class TestConflictMode:
    def test_constants(self) -> None:
        assert ConflictMode.ASK == "ask"
        assert ConflictMode.OVERWRITE == "overwrite"
        assert ConflictMode.SKIP == "skip"
        assert ConflictMode.OVERWRITE_OLDER == "overwrite_older"
        assert ConflictMode.RENAME_COPIED == "rename_copied"
        assert ConflictMode.AUTO_RENAME_TARGET == "auto_rename"
        assert ConflictMode.MERGE == "merge"


class TestCopyOptions:
    def test_defaults(self) -> None:
        opts = CopyOptions()
        assert opts.conflict_file == ConflictMode.ASK
        assert opts.conflict_dir == ConflictMode.ASK
        assert opts.check_free_space is True
        assert opts.reserve_space is True
        assert opts.follow_links is True
        assert opts.correct_links is False
        assert opts.copy_attributes is True
        assert opts.drop_readonly is False
        assert opts.copy_date_time is True
        assert opts.copy_ownership is False
        assert opts.exclude_empty_dirs is True
        assert opts.verify is False
        assert opts.verify_algorithm == "sha256"

    def test_to_dict_follow_links_none(self) -> None:
        opts = CopyOptions(follow_links=None)
        d = opts.to_dict()
        assert d["follow_links"] == "default"

    def test_to_dict_follow_links_true(self) -> None:
        opts = CopyOptions(follow_links=True)
        d = opts.to_dict()
        assert d["follow_links"] is True


class TestAutoRenameTarget:
    def test_simple_no_conflict(self, tmp_path) -> None:
        dest = str(tmp_path / "file.txt")
        result = auto_rename_target(dest)
        assert result == str(tmp_path / "file (1).txt")

    def test_skip_existing(self, tmp_path) -> None:
        (tmp_path / "file.txt").write_text("original")
        (tmp_path / "file (1).txt").write_text("first")
        dest = str(tmp_path / "file.txt")
        result = auto_rename_target(dest)
        assert result == str(tmp_path / "file (2).txt")

    def test_multiple_extensions(self, tmp_path) -> None:
        dest = str(tmp_path / "archive.tar.gz")
        result = auto_rename_target(dest)
        # Should split on last extension only
        assert "archive.tar (1).gz" in result or "archive (1).tar.gz" in result

    def test_no_extension(self, tmp_path) -> None:
        dest = str(tmp_path / "Makefile")
        result = auto_rename_target(dest)
        assert "Makefile (1)" in result


class TestConfigRoundTrip:
    def test_from_config_returns_defaults(self) -> None:
        opts = from_config()
        assert isinstance(opts, CopyOptions)
        # Default conflict mode should be "ask"
        assert opts.conflict_file == ConflictMode.ASK

    def test_to_config_persists_and_reads_back(self) -> None:
        opts = CopyOptions(
            conflict_file=ConflictMode.OVERWRITE_OLDER,
            verify=True,
            verify_algorithm="md5",
            copy_attributes=False,
            exclude_empty_dirs=False,
        )
        to_config(opts)
        read_back = from_config()
        assert read_back.conflict_file == ConflictMode.OVERWRITE_OLDER
        assert read_back.verify is True
        assert read_back.verify_algorithm == "md5"
        assert read_back.copy_attributes is False
        assert read_back.exclude_empty_dirs is False

        # Reset to defaults to avoid polluting other tests
        to_config(CopyOptions())
