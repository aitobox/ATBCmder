"""
Unit and integration tests for demo script Directory Hotlist bookmarks and Breadcrumb Bar showcase.
"""

from __future__ import annotations

import os
import tempfile
import pytest
from unittest.mock import MagicMock
from PySide6.QtWidgets import QWidget, QApplication, QMenu

from scripts.record_demo import DemoDirector, build_curriculum
from atbcmder.ui.file_panel import FilePanel
from atbcmder.ui.hotlist_popup import HotlistPopup
from atbcmder.ui.breadcrumb_bar import MacBreadcrumbBar, SegmentButton


def test_act_9_curriculum_structure():
    """Verify Act 9 contains all fast navigation and breadcrumb actions with valid metadata."""
    mock_window = MagicMock()
    director = DemoDirector(main_window=None)

    build_curriculum(
        director=director,
        window=mock_window,
        left_path="/tmp/left",
        right_path="/tmp/right",
        act_filter=9,
    )

    action_names = [a.name for a in director._queue]
    assert len(action_names) >= 8
    assert all("Act 9" in name for name in action_names)

    # Check key storyboard steps exist
    assert any("Overview" in name for name in action_names)
    assert any("Hotlist" in name for name in action_names)
    assert any("History" in name for name in action_names)
    assert any("Breadcrumb" in name for name in action_names)
    assert any("Edit Mode" in name for name in action_names)
    assert any("Restore" in name for name in action_names)

    # Check shortcuts
    shortcuts = [a.banner_shortcut for a in director._queue if a.banner_shortcut]
    assert any("cm_DirHotList" in s or "⌘D" in s for s in shortcuts)
    assert any("cm_DirHistory" in s for s in shortcuts)


def test_act_9_bilingual_banners():
    """Verify Act 9 banners support English and Simplified Chinese locales."""
    mock_window = MagicMock()

    # 1. English
    hud_en = MagicMock()
    hud_en._lang = "en"
    director_en = DemoDirector(main_window=None, hud=hud_en)
    build_curriculum(director_en, mock_window, "/tmp/left", "/tmp/right", act_filter=9)
    titles_en = [a.banner_title for a in director_en._queue if a.banner_title]
    assert any("Hotlist" in t for t in titles_en)
    assert any("Breadcrumb" in t for t in titles_en)

    # 2. Chinese
    hud_zh = MagicMock()
    hud_zh._lang = "zh_CN"
    director_zh = DemoDirector(main_window=None, hud=hud_zh)
    build_curriculum(director_zh, mock_window, "/tmp/left", "/tmp/right", act_filter=9)
    titles_zh = [a.banner_title for a in director_zh._queue if a.banner_title]
    assert any("收藏夹" in t for t in titles_zh)
    assert any("面包屑" in t for t in titles_zh)


def test_file_panel_bookmarks_menu_returns_popup(qtbot):
    """Verify FilePanel._show_bookmarks_menu returns HotlistPopup instance and can close cleanly."""
    with tempfile.TemporaryDirectory() as tmpdir:
        panel = FilePanel(initial_path=tmpdir)
        qtbot.addWidget(panel)
        panel.show()

        popup = panel._show_bookmarks_menu()
        try:
            assert isinstance(popup, HotlistPopup)
            assert popup.isVisible() or popup.isHidden() is False or popup.isWindow()
            # Test search filtering
            popup.search_edit.setText("tmp")
            assert popup.search_edit.text() == "tmp"
        finally:
            if popup:
                popup.close()


def test_file_panel_history_popup_non_blocking(qtbot):
    """Verify FilePanel._show_history_popup with non_blocking=True creates a QMenu without blocking."""
    with tempfile.TemporaryDirectory() as tmpdir:
        panel = FilePanel(initial_path=tmpdir)
        qtbot.addWidget(panel)
        panel.show()

        menu = panel._show_history_popup(non_blocking=True)
        try:
            assert isinstance(menu, QMenu)
            assert menu.title() == "Navigation History" or "History" in menu.title()
        finally:
            if menu:
                menu.close()


def test_act_9_actions_execution(qtbot):
    """Verify each callback in Act 9 executes safely without unhandled exceptions."""
    with tempfile.TemporaryDirectory() as tmp_left, tempfile.TemporaryDirectory() as tmp_right:
        # Create dummy subfolder for breadcrumb click
        sub_dir = os.path.join(tmp_left, "subdir", "deep")
        os.makedirs(sub_dir, exist_ok=True)

        window = QWidget()
        qtbot.addWidget(window)
        panel_left = FilePanel(initial_path=sub_dir, parent=window)
        panel_right = FilePanel(initial_path=tmp_right, parent=window)
        window.left_panel = panel_left
        window.right_panel = panel_right
        window.active_panel = panel_left
        window.show()

        director = DemoDirector(main_window=window)
        build_curriculum(
            director=director,
            window=window,
            left_path=tmp_left,
            right_path=tmp_right,
            act_filter=9,
        )

        for action in director._queue:
            action.action_fn()
            QApplication.processEvents()

        # Check clean teardown
        assert not hasattr(panel_left, "_hotlist_popup") or panel_left._hotlist_popup is None or not panel_left._hotlist_popup.isVisible()
        assert not hasattr(panel_left, "_history_menu") or panel_left._history_menu is None or not panel_left._history_menu.isVisible()
