"""Tests for MultiRenameDialog external collision detection and rename_file symlink guard."""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from atbcmder.core.file_ops import rename_file
from atbcmder.ui.multi_rename import MultiRenameDialog


def test_rename_file_refuses_to_overwrite_existing_symlink(tmp_path):
    src = tmp_path / "src.txt"
    src.write_text("source", encoding="utf-8")
    target_real = tmp_path / "real.txt"
    target_real.write_text("real", encoding="utf-8")
    dest_link = tmp_path / "dest_link.txt"
    os.symlink(target_real, dest_link)

    res = rename_file(str(src), str(dest_link))
    assert res.success is False
    assert os.path.islink(dest_link)
    assert src.exists()


def test_multi_rename_detects_external_disk_collision(qapp, tmp_path):
    selected = tmp_path / "a.txt"
    selected.write_text("a", encoding="utf-8")
    unselected = tmp_path / "b.txt"
    unselected.write_text("b", encoding="utf-8")

    dlg = MultiRenameDialog([str(selected)])
    dlg.name_mask.setText("b")
    dlg.ext_mask.setText("txt")
    dlg._preview_rename()

    assert not dlg.start_btn.isEnabled()


def test_multi_rename_two_phase_sequential_shift(qapp, tmp_path):
    f1 = tmp_path / "item_1.txt"
    f2 = tmp_path / "item_2.txt"
    f1.write_text("first", encoding="utf-8")
    f2.write_text("second", encoding="utf-8")

    dlg = MultiRenameDialog([str(f1), str(f2)])
    dlg.name_mask.setText("item_[C]")
    dlg.counter_digits.setValue(1)
    dlg.counter_start.setValue(2)
    dlg.counter_step.setValue(1)
    dlg._preview_rename()

    assert dlg.start_btn.isEnabled()
    with patch("atbcmder.ui.multi_rename.QMessageBox.information"), patch(
        "atbcmder.ui.multi_rename.QMessageBox.warning"
    ) as warn_mock:
        dlg._start_rename()
        assert not warn_mock.called, f"Unexpected warning: {warn_mock.call_args}"

    assert not (tmp_path / "item_1.txt").exists()
    assert (tmp_path / "item_2.txt").read_text(encoding="utf-8") == "first"
    assert (tmp_path / "item_3.txt").read_text(encoding="utf-8") == "second"
    assert dlg.table.item(0, 0).text() == "item_2.txt"
    assert dlg.table.item(1, 0).text() == "item_3.txt"

