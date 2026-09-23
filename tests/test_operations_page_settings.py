"""
Tests for Operations settings page and runtime application in CopyMoveWorker.

Verifies:
1. OperationsPage load and save of all 15 configuration keys.
2. CopyMoveWorker default options loaded from config via from_config().
3. Runtime behavior of correct_links (relative symlink re-pointing).
4. Runtime behavior of conflict_attr (SKIP_ATTR vs ASK error reporting).
5. Runtime behavior of verify, exclude_empty_dirs, and copy_buffer_size.
"""
from __future__ import annotations

import os
import shutil
import stat
import tempfile
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.core.config import Config
from atbcmder.core.copy_options import CopyOptions, ConflictMode, to_config, from_config
from atbcmder.core.file_ops import CopyMoveWorker
from atbcmder.ui.options.page_operations import OperationsPage


@pytest.fixture(autouse=True)
def clean_config():
    """Ensure operations config is restored to default values after every test."""
    to_config(CopyOptions())
    cfg = Config()
    cfg.set("operations", "copy_buffer_size", 1048576)
    cfg.save()
    yield
    to_config(CopyOptions())
    cfg.set("operations", "copy_buffer_size", 1048576)
    cfg.save()


@pytest.fixture
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class TestOperationsPageUI:
    def test_load_and_save_settings(self, qapp) -> None:
        cfg = Config()
        page = OperationsPage()

        # Modify values in the UI
        # 1. file conflict -> Overwrite (index 1)
        page._file_exists_combo.setCurrentIndex(1)
        # 2. dir conflict -> Merge (index 3)
        page._dir_exists_combo.setCurrentIndex(3)
        # 3. attr conflict -> Skip (index 1)
        page._attr_combo.setCurrentIndex(1)
        # 4. check free space -> False
        page._check_free_space_check.setChecked(False)
        # 5. reserve space -> False
        page._reserve_space_check.setChecked(False)
        # 6. follow links -> False (Unchecked)
        page._follow_links_check.setCheckState(Qt.CheckState.Unchecked)
        # 7. correct links -> True
        page._correct_links_check.setChecked(True)
        # 8. copy attributes -> False
        page._copy_attributes_check.setChecked(False)
        # 9. drop readonly -> True
        page._drop_readonly_check.setChecked(True)
        # 10. copy date time -> False
        page._copy_datetime_check.setChecked(False)
        # 11. copy ownership -> True
        page._copy_ownership_check.setChecked(True)
        # 12. exclude empty dirs -> False
        page._exclude_empty_check.setChecked(False)
        # 13. verify -> True
        page._verify_check.setChecked(True)
        # 14. verify algo -> MD5
        page._verify_algo_combo.setCurrentText("MD5")
        # 15. buffer size -> 2097152 (2MB)
        page._buffer_spin.setValue(2097152)

        page.save_settings()

        # Check values persisted to config
        assert cfg.get("operations", "conflict_file") == ConflictMode.OVERWRITE
        assert cfg.get("operations", "conflict_dir") == ConflictMode.MERGE
        assert cfg.get("operations", "conflict_attr") == ConflictMode.SKIP_ATTR
        assert cfg.get("operations", "check_free_space") is False
        assert cfg.get("operations", "reserve_space") is False
        assert cfg.get("operations", "follow_links") is False
        assert cfg.get("operations", "correct_links") is True
        assert cfg.get("operations", "copy_attributes") is False
        assert cfg.get("operations", "drop_readonly") is True
        assert cfg.get("operations", "copy_date_time") is False
        assert cfg.get("operations", "copy_ownership") is True
        assert cfg.get("operations", "exclude_empty_dirs") is False
        assert cfg.get("operations", "verify") is True
        assert cfg.get("operations", "verify_algorithm") == "md5"
        assert cfg.get("operations", "copy_buffer_size") == 2097152

        # Check that loading in a new page instance reflects saved config
        page2 = OperationsPage()
        assert page2._file_exists_combo.currentIndex() == 1
        assert page2._dir_exists_combo.currentIndex() == 3
        assert page2._attr_combo.currentIndex() == 1
        assert page2._check_free_space_check.isChecked() is False
        assert page2._reserve_space_check.isChecked() is False
        assert page2._follow_links_check.checkState() == Qt.CheckState.Unchecked
        assert page2._correct_links_check.isChecked() is True
        assert page2._copy_attributes_check.isChecked() is False
        assert page2._drop_readonly_check.isChecked() is True
        assert page2._copy_datetime_check.isChecked() is False
        assert page2._copy_ownership_check.isChecked() is True
        assert page2._exclude_empty_check.isChecked() is False
        assert page2._verify_check.isChecked() is True
        assert page2._verify_algo_combo.currentText() == "MD5"
        assert page2._buffer_spin.value() == 2097152


class TestCopyMoveWorkerRuntimeSettings:
    def test_worker_loads_options_from_config_by_default(self, tmp_path) -> None:
        opts = CopyOptions(
            conflict_file=ConflictMode.OVERWRITE_OLDER,
            conflict_dir=ConflictMode.MERGE,
            conflict_attr=ConflictMode.SKIP_ATTR,
            check_free_space=False,
            reserve_space=False,
            follow_links=False,
            correct_links=True,
            copy_attributes=False,
            drop_readonly=True,
            copy_date_time=False,
            copy_ownership=True,
            exclude_empty_dirs=False,
            verify=True,
            verify_algorithm="crc32",
        )
        to_config(opts)
        Config().set("operations", "copy_buffer_size", 262144)

        worker = CopyMoveWorker(sources=[], dest_dir=str(tmp_path))
        w_opts = worker._options
        assert w_opts.conflict_file == ConflictMode.OVERWRITE_OLDER
        assert w_opts.conflict_dir == ConflictMode.MERGE
        assert w_opts.conflict_attr == ConflictMode.SKIP_ATTR
        assert w_opts.check_free_space is False
        assert w_opts.reserve_space is False
        assert w_opts.follow_links is False
        assert w_opts.correct_links is True
        assert w_opts.copy_attributes is False
        assert w_opts.drop_readonly is True
        assert w_opts.copy_date_time is False
        assert w_opts.copy_ownership is True
        assert w_opts.exclude_empty_dirs is False
        assert w_opts.verify is True
        assert w_opts.verify_algorithm == "crc32"
        assert worker._buffer_size == 262144

    def test_correct_links_runtime_behavior(self, tmp_path) -> None:
        # Create dir1 with target file and a relative symlink pointing to it
        dir1 = tmp_path / "dir1"
        dir1.mkdir()
        target_file = dir1 / "data.txt"
        target_file.write_text("important data")

        link_file = dir1 / "link_to_data.txt"
        os.symlink("data.txt", str(link_file))

        # Destination directory dir2
        dir2 = tmp_path / "dir2"
        dir2.mkdir()

        # 1. Copy with correct_links=False
        opts_uncorrected = CopyOptions(follow_links=False, correct_links=False)
        to_config(opts_uncorrected)
        dest1 = tmp_path / "dest_uncorrected"
        dest1.mkdir()
        worker1 = CopyMoveWorker([str(link_file)], str(dest1))
        worker1.run()

        copied_link1 = dest1 / "link_to_data.txt"
        assert copied_link1.is_symlink()
        # Without correct_links, link target is unchanged ("data.txt"), which doesn't exist in dest1
        assert os.readlink(str(copied_link1)) == "data.txt"
        assert not copied_link1.exists()

        # 2. Copy with correct_links=True
        opts_corrected = CopyOptions(follow_links=False, correct_links=True)
        to_config(opts_corrected)
        dest2 = tmp_path / "dest_corrected"
        dest2.mkdir()
        worker2 = CopyMoveWorker([str(link_file)], str(dest2))
        worker2.run()

        copied_link2 = dest2 / "link_to_data.txt"
        assert copied_link2.is_symlink()
        # With correct_links, the link is adjusted relative to dest2 and resolves to the original file
        assert copied_link2.exists()
        assert copied_link2.read_text() == "important data"
        assert os.path.realpath(str(copied_link2)) == str(target_file)

    def test_conflict_attr_skip_vs_ask(self, tmp_path) -> None:
        src_file = tmp_path / "src.txt"
        src_file.write_text("attribute test")
        dest_dir = tmp_path / "dest"
        dest_dir.mkdir()

        # 1. SKIP_ATTR mode: attribute errors are silently ignored
        opts_skip = CopyOptions(conflict_attr=ConflictMode.SKIP_ATTR)
        to_config(opts_skip)
        worker_skip = CopyMoveWorker([str(src_file)], str(dest_dir))

        with patch("shutil.copystat", side_effect=OSError("Permission denied for test")):
            worker_skip.run()

        assert len(worker_skip._errors) == 0

        # 2. ASK mode: attribute errors are recorded
        opts_ask = CopyOptions(conflict_attr=ConflictMode.ASK)
        to_config(opts_ask)
        dest_dir2 = tmp_path / "dest2"
        dest_dir2.mkdir()
        worker_ask = CopyMoveWorker([str(src_file)], str(dest_dir2))

        with patch("shutil.copystat", side_effect=OSError("Permission denied for test")):
            worker_ask.run()

        assert len(worker_ask._errors) > 0
        assert "Permission denied for test" in worker_ask._errors[0]

    def test_verify_after_copy_runtime(self, tmp_path) -> None:
        src_file = tmp_path / "verify_me.bin"
        src_file.write_bytes(b"hello verify 1234567890" * 100)
        dest_dir = tmp_path / "dest"
        dest_dir.mkdir()

        opts = CopyOptions(verify=True, verify_algorithm="sha256")
        to_config(opts)
        worker = CopyMoveWorker([str(src_file)], str(dest_dir))

        finished_results = []
        worker.finished.connect(lambda ok, msg: finished_results.append((ok, msg)))
        worker.run()

        assert len(finished_results) == 1
        ok, msg = finished_results[0]
        assert ok is True
        assert (dest_dir / "verify_me.bin").exists()
        assert (dest_dir / "verify_me.bin").read_bytes() == src_file.read_bytes()

    def test_exclude_empty_dirs_runtime(self, tmp_path) -> None:
        src_dir = tmp_path / "parent"
        src_dir.mkdir()
        empty_dir = src_dir / "empty_child"
        empty_dir.mkdir()
        non_empty_dir = src_dir / "child_with_file"
        non_empty_dir.mkdir()
        (non_empty_dir / "f.txt").write_text("content")

        # 1. exclude_empty_dirs = True
        opts_exclude = CopyOptions(exclude_empty_dirs=True)
        to_config(opts_exclude)
        dest1 = tmp_path / "dest1"
        dest1.mkdir()
        worker1 = CopyMoveWorker([str(src_dir)], str(dest1))
        worker1.run()

        assert (dest1 / "parent" / "child_with_file" / "f.txt").exists()
        assert not (dest1 / "parent" / "empty_child").exists()

        # 2. exclude_empty_dirs = False
        opts_include = CopyOptions(exclude_empty_dirs=False)
        to_config(opts_include)
        dest2 = tmp_path / "dest2"
        dest2.mkdir()
        worker2 = CopyMoveWorker([str(src_dir)], str(dest2))
        worker2.run()

        assert (dest2 / "parent" / "child_with_file" / "f.txt").exists()
        assert (dest2 / "parent" / "empty_child").exists()
