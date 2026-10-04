"""
Unit and integration tests for demo script Directory Synchronization showcase (cm_SyncDirs).
"""

from __future__ import annotations

import os
import tempfile
import pytest
from unittest.mock import MagicMock
from PySide6.QtWidgets import QWidget

from scripts.record_demo import DemoDirector, build_curriculum, open_sync_dialog, close_dialogs
from atbcmder.ui.sync_dirs_dlg import SyncDirsDialog


def test_act_8_curriculum_structure():
    """Verify Act 8 contains all directory synchronization actions with valid metadata."""
    mock_window = MagicMock()
    director = DemoDirector(main_window=None)

    build_curriculum(
        director=director,
        window=mock_window,
        left_path="/tmp/left",
        right_path="/tmp/right",
        act_filter=8,
    )

    action_names = [a.name for a in director._queue]
    assert len(action_names) >= 6
    assert all("Act 8" in name for name in action_names)

    # Check key storyboard steps exist
    assert any("Overview" in name for name in action_names)
    assert any("Open" in name or "SyncDirsDialog" in name for name in action_names)
    assert any("Comparison Scan" in name or "Compare" in name for name in action_names)
    assert any("Filter" in name for name in action_names)
    assert any("Close" in name for name in action_names)
    assert any("Return" in name or "Restore" in name for name in action_names)

    # Check shortcuts
    shortcuts = [a.banner_shortcut for a in director._queue if a.banner_shortcut]
    assert any(s in ("cm_SyncDirs", "⌥S", "Compare") for s in shortcuts)


def test_act_8_bilingual_banners():
    """Verify Act 8 banners support English and Simplified Chinese locales."""
    mock_window = MagicMock()

    # English
    hud_en = MagicMock()
    hud_en._lang = "en"
    dir_en = DemoDirector(main_window=None, hud=hud_en)
    build_curriculum(dir_en, mock_window, "/tmp/left", "/tmp/right", act_filter=8)
    banners_en = [a.banner_title for a in dir_en._queue]
    assert any("Directory Synchronization" in b for b in banners_en)
    assert any("Scan" in b or "Comparison" in b for b in banners_en)

    # Chinese
    hud_zh = MagicMock()
    hud_zh._lang = "zh_CN"
    dir_zh = DemoDirector(main_window=None, hud=hud_zh)
    build_curriculum(dir_zh, mock_window, "/tmp/left", "/tmp/right", act_filter=8)
    banners_zh = [a.banner_title for a in dir_zh._queue]
    assert any("同步" in b or "文件夹" in b for b in banners_zh)
    assert any("比对" in b or "扫描" in b for b in banners_zh)


def test_sync_dirs_dialog_btn_aliases(qtbot):
    """Verify SyncDirsDialog provides btn_compare, btn_sync, and btn_stop aliases."""
    with tempfile.TemporaryDirectory() as tmp_l, tempfile.TemporaryDirectory() as tmp_r:
        dlg = SyncDirsDialog(tmp_l, tmp_r)
        qtbot.addWidget(dlg)

        assert hasattr(dlg, "btn_compare")
        assert dlg.btn_compare is dlg.compare_btn
        assert hasattr(dlg, "btn_sync")
        assert dlg.btn_sync is dlg.sync_btn
        assert hasattr(dlg, "btn_stop")
        assert dlg.btn_stop is dlg.stop_btn


def test_open_sync_dialog_and_close(qtbot):
    """Verify open_sync_dialog opens non-modally and close_dialogs cleans it up."""
    win = QWidget()
    qtbot.addWidget(win)

    with tempfile.TemporaryDirectory() as tmp_l, tempfile.TemporaryDirectory() as tmp_r:
        dlg = open_sync_dialog(win, tmp_l, tmp_r)
        assert dlg is not None
        assert dlg.isVisible() is True

        close_dialogs(win)
        assert dlg.isVisible() is False


def test_act_8_actions_execution(qtbot):
    """Verify executing all Act 8 action callbacks runs smoothly without exceptions."""
    win = QWidget()
    qtbot.addWidget(win)

    win.left_panel = MagicMock()
    win.right_panel = MagicMock()
    left_model = MagicMock()
    win.left_panel.current_model.return_value = left_model
    right_model = MagicMock()
    win.right_panel.current_model.return_value = right_model

    with tempfile.TemporaryDirectory() as tmp_l, tempfile.TemporaryDirectory() as tmp_r:
        # Create a sample file in left and right to allow a scan
        with open(os.path.join(tmp_l, "doc.txt"), "w") as f:
            f.write("left version")
        with open(os.path.join(tmp_r, "doc.txt"), "w") as f:
            f.write("right version")

        director = DemoDirector(main_window=win)
        build_curriculum(director, win, tmp_l, tmp_r, act_filter=8)

        for action in director._queue:
            action.action_fn()

        close_dialogs(win)
