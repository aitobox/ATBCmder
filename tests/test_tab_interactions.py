import os
import pytest
from unittest.mock import patch
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.i18n import tr


@pytest.fixture(autouse=True)
def mock_config_paths(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)

    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return str(tmp_path)
        return default

    with patch("atbcmder.core.config.Config.get", side_effect=mock_get):
        yield


def test_tab_drag_moved_syncs_tabs_list(qtbot, tmp_path):
    """Moving tabs via QTabBar.tabMoved must update panel.tabs in Python."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    try:
        def check_loaded():
            assert len(window.left_panel.current_model().entries) > 0
        qtbot.waitUntil(check_loaded, timeout=5000)

        panel = window.left_panel
        # Add 2 more tabs with distinct paths
        dir1 = tmp_path / "dir1"
        dir2 = tmp_path / "dir2"
        dir1.mkdir()
        dir2.mkdir()
        panel.add_tab(str(dir1))
        panel.add_tab(str(dir2))

        assert len(panel.tabs) == 3
        tab0, tab1, tab2 = panel.tabs[0], panel.tabs[1], panel.tabs[2]

        # Simulate Qt tabMoved: move tab 2 to index 0
        panel.tab_widget.tabBar().tabMoved.emit(2, 0)

        # panel.tabs must be updated to [tab2, tab0, tab1]
        assert panel.tabs == [tab2, tab0, tab1]
    finally:
        for p in [window.left_panel, window.right_panel]:
            for t in p.tabs:
                if t.model._loader:
                    t.model._loader.wait()


def test_tab_close_boundary_defense(qtbot):
    """close_tab must safely ignore negative, out-of-range, and last-remaining indices."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    try:
        panel = window.left_panel
        # Should not crash on invalid indices
        panel.close_tab(-1)
        panel.close_tab(99)
        assert len(panel.tabs) == 1

        # Should keep at least one tab
        panel.close_tab(0)
        assert len(panel.tabs) == 1
    finally:
        for p in [window.left_panel, window.right_panel]:
            for t in p.tabs:
                if t.model._loader:
                    t.model._loader.wait()


def test_tab_middle_click_closes_tab(qtbot, tmp_path):
    """Middle-clicking a tab must close it."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    try:
        def check_loaded():
            assert len(window.left_panel.current_model().entries) > 0
        qtbot.waitUntil(check_loaded, timeout=5000)

        panel = window.left_panel
        dir1 = tmp_path / "tab_mid_click"
        dir1.mkdir()
        panel.add_tab(str(dir1))
        assert len(panel.tabs) == 2

        # Get rect of second tab
        tab_bar = panel.tab_bar
        rect = tab_bar.tabRect(1)
        center = rect.center()

        # Middle click tab 1
        QTest.mouseClick(tab_bar, Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier, center)

        # Tab 1 should be closed
        assert len(panel.tabs) == 1
    finally:
        for p in [window.left_panel, window.right_panel]:
            for t in p.tabs:
                if t.model._loader:
                    t.model._loader.wait()


def test_tab_double_click_empty_space_creates_tab(qtbot):
    """Double-clicking empty space on tab bar must create a new tab."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    try:
        def check_loaded():
            assert len(window.left_panel.current_model().entries) > 0
        qtbot.waitUntil(check_loaded, timeout=5000)

        panel = window.left_panel
        initial_count = len(panel.tabs)

        tab_widget = panel.tab_widget
        # Pick a point in the empty tab strip to the right of the tab bar
        empty_point = QPoint(tab_widget.width() - 20, panel.tab_bar.height() // 2)

        QTest.mouseDClick(tab_widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, empty_point)

        assert len(panel.tabs) == initial_count + 1
    finally:
        for p in [window.left_panel, window.right_panel]:
            for t in p.tabs:
                if t.model._loader:
                    t.model._loader.wait()


def test_tab_context_menu_enablement_and_close_other(qtbot, monkeypatch, tmp_path):
    """Test context menu action enablement and 'Close Other Tabs'."""
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    try:
        def check_loaded():
            assert len(window.left_panel.current_model().entries) > 0
        qtbot.waitUntil(check_loaded, timeout=5000)

        panel = window.left_panel
        dir1 = tmp_path / "d1"
        dir2 = tmp_path / "d2"
        dir1.mkdir()
        dir2.mkdir()
        panel.add_tab(str(dir1))
        panel.add_tab(str(dir2))
        assert len(panel.tabs) == 3

        qtbot.waitUntil(lambda: panel.tabs[1].model.current_path == str(dir1), timeout=5000)
        qtbot.waitUntil(lambda: panel.tabs[2].model.current_path == str(dir2), timeout=5000)

        orig_init = QMenu.__init__

        # Test 1: On a specific tab, Rename, Close, Close Other should all be enabled
        menu_actions_state = {}

        def mock_init(self, *args, **kwargs):
            orig_init(self, *args, **kwargs)

            def mock_exec(*a, **kw):
                for act in self.actions():
                    menu_actions_state[act.text()] = act.isEnabled()
                    if act.text() == tr("Close Other Tabs"):
                        act.trigger()
                        return act
                return None

            self.exec = mock_exec

        monkeypatch.setattr(QMenu, "__init__", mock_init)

        # Right click on tab index 1 (rect center)
        rect1 = panel.tab_bar.tabRect(1)
        panel._show_tab_bar_context_menu(rect1.center())

        assert menu_actions_state.get(tr("Rename Tab")) is True
        assert menu_actions_state.get(tr("Close Tab")) is True
        assert menu_actions_state.get(tr("Close Other Tabs")) is True

        # After Close Other Tabs, only 1 tab remains (the clicked one: dir1)
        assert len(panel.tabs) == 1
        assert panel.tabs[0].model.current_path == str(dir1)

        # Test 2: With only 1 tab and clicking on empty space:
        empty_actions_state = {}

        def mock_init_empty(self, *args, **kwargs):
            orig_init(self, *args, **kwargs)

            def mock_exec(*a, **kw):
                for act in self.actions():
                    empty_actions_state[act.text()] = act.isEnabled()
                return None

            self.exec = mock_exec

        monkeypatch.setattr(QMenu, "__init__", mock_init_empty)

        panel._show_tab_bar_context_menu(QPoint(panel.tab_bar.width() + 100, 10))
        assert empty_actions_state.get(tr("Rename Tab")) is False
        assert empty_actions_state.get(tr("Close Tab")) is False
        assert empty_actions_state.get(tr("Close All Tabs")) is False
        assert empty_actions_state.get(tr("Close Other Tabs")) is False
    finally:
        for p in [window.left_panel, window.right_panel]:
            for t in p.tabs:
                if t.model._loader:
                    t.model._loader.wait()
