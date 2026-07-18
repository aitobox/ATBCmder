"""
Tests for the CopyDialog UI — widget initialization, option loading,
collection, and dialog result structure.
"""
from __future__ import annotations

import os
import tempfile

import pytest
from PySide6.QtCore import Qt

from atbcmder.ui.copy_dialog import CopyDialog, CopyDialogResult
from atbcmder.core.copy_options import CopyOptions, ConflictMode


@pytest.fixture
def dialog(qtbot):
    """Create a CopyDialog for testing."""
    dlg = CopyDialog(
        sources=["/tmp/test.txt"],
        dest_dir="/tmp/dest",
        move=False,
    )
    qtbot.addWidget(dlg)
    return dlg


class TestCopyDialogInit:
    def test_title_copy(self, dialog) -> None:
        from atbcmder.core.i18n import tr
        assert "Copy" in dialog.windowTitle() or tr("Copy") in dialog.windowTitle()

    def test_title_move(self, qtbot) -> None:
        from atbcmder.core.i18n import tr
        dlg = CopyDialog(sources=["/tmp/a"], dest_dir="/tmp/b", move=True)
        qtbot.addWidget(dlg)
        assert "Move" in dlg.windowTitle() or tr("Move") in dlg.windowTitle()

    def test_single_file_prompt(self, dialog) -> None:
        assert "test.txt" in dialog.prompt_label.text()

    def test_multi_file_prompt(self, qtbot) -> None:
        dlg = CopyDialog(
            sources=["/tmp/a.txt", "/tmp/b.txt", "/tmp/c.txt"],
            dest_dir="/tmp/dest",
        )
        qtbot.addWidget(dlg)
        assert "3" in dlg.prompt_label.text()

    def test_dest_edit_pre_filled(self, dialog) -> None:
        assert dialog.dest_edit.text() == "/tmp/dest"

    def test_start_button_is_default(self, dialog) -> None:
        assert dialog.start_btn.isDefault()

    def test_file_exists_combo_has_six_options(self, dialog) -> None:
        assert dialog.file_exists_combo.count() == 6

    def test_dir_exists_combo_has_four_options(self, dialog) -> None:
        assert dialog.dir_exists_combo.count() == 4

    def test_follow_links_is_tristate(self, dialog) -> None:
        assert dialog.follow_links_check.isTristate()

    def test_queue_button_exists(self, dialog) -> None:
        assert dialog.queue_tool is not None


class TestCopyDialogOptions:
    def test_collect_options_defaults(self, dialog) -> None:
        opts = dialog._collect_options()
        assert opts.conflict_file == ConflictMode.ASK
        assert opts.follow_links is True or opts.follow_links is None
        assert opts.verify is False
        assert opts.verify_algorithm == "sha256"

    def test_tristate_none(self, dialog) -> None:
        dialog.follow_links_check.setCheckState(Qt.CheckState.PartiallyChecked)
        opts = dialog._collect_options()
        assert opts.follow_links is None

    def test_tristate_true(self, dialog) -> None:
        dialog.follow_links_check.setCheckState(Qt.CheckState.Checked)
        opts = dialog._collect_options()
        assert opts.follow_links is True

    def test_tristate_false(self, dialog) -> None:
        dialog.follow_links_check.setCheckState(Qt.CheckState.Unchecked)
        opts = dialog._collect_options()
        assert opts.follow_links is False

    def test_copy_attributes_toggles_drop_readonly(self, dialog) -> None:
        dialog.copy_attributes_check.setChecked(False)
        assert not dialog.drop_readonly_check.isEnabled()
        dialog.copy_attributes_check.setChecked(True)
        assert dialog.drop_readonly_check.isEnabled()

    def test_conflict_mode_selection(self, dialog) -> None:
        dialog.file_exists_combo.setCurrentIndex(2)  # Skip
        opts = dialog._collect_options()
        assert opts.conflict_file == ConflictMode.SKIP

    def test_verify_algorithm_selection(self, dialog) -> None:
        dialog.verify_algo_combo.setCurrentText("MD5")
        opts = dialog._collect_options()
        assert opts.verify_algorithm == "md5"


class TestCopyDialogResult:
    def test_start_sets_result(self, dialog) -> None:
        dialog._on_start()
        assert dialog.result.accepted is True
        assert dialog.result.queue_index is None
        assert dialog.result.dest_path == "/tmp/dest"

    def test_queue_sets_result(self, dialog) -> None:
        dialog._on_queue(1)
        assert dialog.result.accepted is True
        assert dialog.result.queue_index == 1

    def test_default_result_not_accepted(self, qtbot) -> None:
        dlg = CopyDialog(sources=["/tmp/a"], dest_dir="/tmp/b")
        qtbot.addWidget(dlg)
        assert dlg.result.accepted is False
