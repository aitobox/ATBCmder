"""
Unit and integration tests for demo script drive switching and volume navigation.
"""

from __future__ import annotations

import os
import pytest
from unittest.mock import MagicMock

from scripts.record_demo import DemoDirector, build_curriculum, DemoHUDOverlay


def test_act_4_curriculum_structure():
    """Verify Act 4 contains all drive switching, capacity highlighting, and button actions."""
    mock_window = MagicMock()
    director = DemoDirector(main_window=None)

    build_curriculum(
        director=director,
        window=mock_window,
        left_path="/tmp/demo_left",
        right_path="/tmp/demo_right",
        act_filter=4,
    )

    action_names = [a.name for a in director._queue]
    assert len(action_names) >= 10
    assert all("Act 4" in name for name in action_names)

    # Check key storyboard actions exist
    assert any("Drive Selector Step" in name for name in action_names)
    assert any("Drive Combo" in name or "Drive Selector Dropdown" in name for name in action_names)
    assert any("Root" in name for name in action_names)
    assert any("Home" in name for name in action_names)
    assert any("btn_home" in name or "Jump to Home" in name for name in action_names)
    assert any("btn_root" in name or "Jump to Root" in name for name in action_names)
    assert any("btn_up" in name or "Navigate to Parent" in name for name in action_names)
    assert any("Restore" in name or "Return" in name for name in action_names)

    # Check shortcuts
    shortcuts = [a.banner_shortcut for a in director._queue if a.banner_shortcut]
    assert "⌥F1" in shortcuts
    assert "⌘↑" in shortcuts
    assert "⌘[" in shortcuts


def test_act_4_bilingual_banners():
    """Verify Act 4 banners support both English and Chinese locales."""
    mock_window = MagicMock()

    # English HUD
    hud_en = MagicMock()
    hud_en._lang = "en"
    dir_en = DemoDirector(main_window=None, hud=hud_en)
    build_curriculum(dir_en, mock_window, "/tmp/left", "/tmp/right", act_filter=4)
    banners_en = [a.banner_title for a in dir_en._queue]
    assert any("Drive" in b for b in banners_en)
    assert any("Root" in b for b in banners_en)
    assert any("Home" in b for b in banners_en)

    # Chinese HUD
    hud_zh = MagicMock()
    hud_zh._lang = "zh_CN"
    dir_zh = DemoDirector(main_window=None, hud=hud_zh)
    build_curriculum(dir_zh, mock_window, "/tmp/left", "/tmp/right", act_filter=4)
    banners_zh = [a.banner_title for a in dir_zh._queue]
    assert any("驱动器" in b for b in banners_zh)
    assert any("根" in b for b in banners_zh)
    assert any("家目录" in b for b in banners_zh)


def test_act_4_actions_execution(qtbot):
    """Verify executing all Act 4 actions on a mocked window runs cleanly without errors."""
    from PySide6.QtWidgets import QWidget, QToolButton, QComboBox, QLabel
    from atbcmder.ui.storage_meter import MacStorageMeter

    class DummyWindow(QWidget):
        def __init__(self):
            super().__init__()
            self.left_panel = QWidget(self)
            self.right_panel = QWidget(self)

            # Left panel mock drive components
            self.left_panel.drive_combo = QComboBox(self.left_panel)
            self.left_panel.drive_combo.addItem("Root (/)", "/")
            self.left_panel.drive_combo.addItem("Home (~)", os.path.expanduser("~"))

            self.left_panel.btn_root = QToolButton(self.left_panel)
            self.left_panel.btn_home = QToolButton(self.left_panel)
            self.left_panel.btn_up = QToolButton(self.left_panel)
            self.left_panel.drive_info_label = QLabel(self.left_panel)
            self.left_panel.storage_meter = MacStorageMeter(self.left_panel)

            # Mock model
            self.left_panel.current_model = MagicMock()
            self.left_model = MagicMock()
            self.left_model.current_path = "/tmp"
            self.left_panel.current_model.return_value = self.left_model

            # Wire buttons to dummy model calls
            self.left_panel.btn_root.clicked.connect(lambda: self.left_model.navigate_to("/"))
            self.left_panel.btn_home.clicked.connect(lambda: self.left_model.navigate_to(os.path.expanduser("~")))
            self.left_panel.btn_up.clicked.connect(lambda: self.left_model.navigate_parent())

        def execute_command(self, cmd_name: str) -> None:
            if cmd_name == "cm_ChangeDirToParent":
                self.left_model.navigate_parent()
            elif cmd_name == "cm_ViewHistoryPrev":
                self.left_model.navigate_to("/tmp/demo_left/document")

    win = DummyWindow()
    qtbot.addWidget(win)

    director = DemoDirector(main_window=win)
    build_curriculum(director, win, "/tmp/demo_left", "/tmp/demo_right", act_filter=4)

    # Execute every action in the Act 4 queue
    for action in director._queue:
        action.action_fn()

    assert win.left_model.navigate_to.called


def test_file_panel_sync_drive_combo_to_path(qtbot):
    """Verify FilePanel correctly synchronizes drive_combo selection to matching path."""
    from atbcmder.ui.file_panel import FilePanel

    panel = FilePanel("/tmp")
    qtbot.addWidget(panel)

    panel.drive_combo.clear()
    panel.drive_combo.addItem("Root (/)", "/")
    panel.drive_combo.addItem("Home (~)", "/Users/testuser")
    panel.drive_combo.addItem("Vol: Backup", "/Volumes/Backup")

    # Match exact root
    panel._sync_drive_combo_to_path("/var/log")
    assert panel.drive_combo.currentIndex() == 0

    # Match deepest prefix (Home)
    panel._sync_drive_combo_to_path("/Users/testuser/Documents/notes")
    assert panel.drive_combo.currentIndex() == 1

    # Match volume mount point
    panel._sync_drive_combo_to_path("/Volumes/Backup/Photos/2026")
    assert panel.drive_combo.currentIndex() == 2
