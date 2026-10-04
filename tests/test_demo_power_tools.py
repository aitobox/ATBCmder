"""
Unit and integration tests for demo script Power Tools showcase (Act 10: Quick Filter, Multi-Rename & Transparent Archive VFS).
"""

from __future__ import annotations

import os
import tempfile
import zipfile
import pytest
from unittest.mock import MagicMock
from PySide6.QtWidgets import QWidget, QApplication

from scripts.record_demo import (
    DemoDirector,
    build_curriculum,
    open_multi_rename_dialog,
    ensure_demo_zip_archive,
    close_dialogs,
)
from atbcmder.ui.multi_rename import MultiRenameDialog
from atbcmder.ui.main_window import MainWindow


def test_act_10_curriculum_structure():
    """Verify Act 10 contains all power tools actions with valid metadata."""
    mock_window = MagicMock()
    director = DemoDirector(main_window=None)

    build_curriculum(
        director=director,
        window=mock_window,
        left_path="/tmp/left",
        right_path="/tmp/right",
        act_filter=10,
    )

    action_names = [a.name for a in director._queue]
    assert len(action_names) == 11
    assert all("Act 10" in name for name in action_names)

    # Check key storyboard steps exist
    assert any("Overview" in name for name in action_names)
    assert any("Quick Filter" in name for name in action_names)
    assert any("Keyword Filtering" in name or "Filtering" in name for name in action_names)
    assert any("Dismiss Quick Filter" in name or "Restore Listing" in name for name in action_names)
    assert any("Multi-Select" in name or "Batch Rename" in name for name in action_names)
    assert any("Multi-Rename Tool" in name or "Launch" in name for name in action_names)
    assert any("Pattern Template" in name or "Preview" in name for name in action_names)
    assert any("Close Multi-Rename" in name for name in action_names)
    assert any("Archive VFS Navigation" in name for name in action_names)
    assert any("Browse Inside" in name for name in action_names)
    assert any("Exit Archive VFS" in name or "Parent Directory" in name for name in action_names)

    # Check shortcuts
    shortcuts = [a.banner_shortcut for a in director._queue if a.banner_shortcut]
    assert any("QuickFilter" in s or "⌥⇧S" in s for s in shortcuts)
    assert any("Esc" in s for s in shortcuts)
    assert any("MultiRename" in s for s in shortcuts)
    assert any("[C]_[N]" in s for s in shortcuts)
    assert any("Enter" in s or "Return" in s for s in shortcuts)
    assert any("Backspace" in s or "⌫" in s for s in shortcuts)


def test_act_10_bilingual_banners():
    """Verify Act 10 banners support English and Simplified Chinese locales."""
    mock_window = MagicMock()

    # English
    hud_en = MagicMock()
    hud_en._lang = "en"
    dir_en = DemoDirector(main_window=None, hud=hud_en)
    build_curriculum(dir_en, mock_window, "/tmp/left", "/tmp/right", act_filter=10)
    banners_en = [a.banner_title for a in dir_en._queue]
    assert any("Power Tools" in b for b in banners_en)
    assert any("Quick Filter" in b for b in banners_en)
    assert any("Multi-Rename" in b for b in banners_en)
    assert any("Archive VFS" in b for b in banners_en)

    # Chinese
    hud_zh = MagicMock()
    hud_zh._lang = "zh_CN"
    dir_zh = DemoDirector(main_window=None, hud=hud_zh)
    build_curriculum(dir_zh, mock_window, "/tmp/left", "/tmp/right", act_filter=10)
    banners_zh = [a.banner_title for a in dir_zh._queue]
    assert any("高级生产力工具" in b for b in banners_zh)
    assert any("快速过滤" in b for b in banners_zh)
    assert any("批量重命名" in b for b in banners_zh)
    assert any("压缩包" in b for b in banners_zh)


def test_helpers_multi_rename_and_zip(qapp):
    """Test helper functions open_multi_rename_dialog and ensure_demo_zip_archive."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Test ensure_demo_zip_archive
        zip_path = ensure_demo_zip_archive(tmpdir)
        assert os.path.isfile(zip_path)
        assert zip_path.endswith("ATBCmderScreenshot.zip")

        # Verify archive contains expected entries
        with zipfile.ZipFile(zip_path, "r") as zf:
            namelist = zf.namelist()
            assert "screenshot_01.png" in namelist
            assert "screenshot_02.png" in namelist
            assert "release_notes.txt" in namelist

        # Test calling again returns existing path
        assert ensure_demo_zip_archive(tmpdir) == zip_path

        # Test open_multi_rename_dialog
        dummy_parent = QWidget()
        dummy_parent._open_viewers = []
        sample_files = [os.path.join(tmpdir, "f1.txt"), os.path.join(tmpdir, "f2.txt")]
        for p in sample_files:
            with open(p, "w") as f:
                f.write("content")

        dlg = open_multi_rename_dialog(dummy_parent, sample_files)
        assert isinstance(dlg, MultiRenameDialog)
        assert dlg in dummy_parent._open_viewers
        assert dlg.table.rowCount() == 2

        # Test close_dialogs
        close_dialogs(dummy_parent)
        assert len(dummy_parent._open_viewers) == 0


def test_act_10_execution_simulation(qapp, monkeypatch):
    """Simulate execution of all Act 10 actions with a real MainWindow."""
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    with tempfile.TemporaryDirectory() as tmp_left, tempfile.TemporaryDirectory() as tmp_right:
        # Create some files in tmp_left
        for name in ("Surface_Pro_01.jpg", "Surface_Laptop.png", "notes.txt"):
            p = os.path.join(tmp_left, name)
            with open(p, "w") as f:
                f.write("test content")

        win = MainWindow()
        win.left_panel.current_model().navigate_to(tmp_left)
        win.right_panel.current_model().navigate_to(tmp_right)
        QApplication.processEvents()

        director = DemoDirector(win, speed=1000.0)
        build_curriculum(director, win, tmp_left, tmp_right, act_filter=10)

        assert len(director._queue) == 11

        # Execute each action directly to ensure no unhandled exceptions
        for action in director._queue:
            action.action_fn()
            QApplication.processEvents()

        win.close()
