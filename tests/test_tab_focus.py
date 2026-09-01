from PySide6.QtCore import Qt
import pytest
from unittest.mock import patch
from atbcmder.ui.main_window import MainWindow

@pytest.fixture(autouse=True)
def mock_config_paths(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return str(tmp_path)
        return default
    with patch('atbcmder.core.config.Config.get', side_effect=mock_get):
        yield

def test_tab_panel_focus_navigation(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()

    try:
        # Wait for directories to load so that views are populated
        # (wait for any active loaders to start/finish)
        def check_loaded():
            assert len(window.left_panel.current_model().entries) > 0
            assert len(window.right_panel.current_model().entries) > 0
        qtbot.waitUntil(check_loaded, timeout=5000)

        # Force initial focus to left panel explicitly to avoid OS/WM differences
        window._set_active_panel(window.left_panel)
        left_view = window.left_panel.current_view()
        left_view.setFocus()
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()
        
        # Initially, left panel is active
        assert window.active_panel == window.left_panel

        # Focus the left panel's current view first to establish initial focus
        window.activateWindow()
        window.raise_()
        left_view = window.left_panel.current_view()
        left_view.setFocus()
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()
        
        # Use waitUntil to avoid flakiness in CI/headless environments
        qtbot.waitUntil(lambda: left_view.hasFocus(), timeout=1000)
        assert window.active_panel == window.left_panel

        # Toggle panel focus to right panel
        window.toggle_panel_focus()

        # Assert active panel changed to right panel
        assert window.active_panel == window.right_panel
        qtbot.waitUntil(lambda: window.right_panel.current_view().hasFocus(), timeout=1000)

        # Toggle panel focus back to left panel
        window.toggle_panel_focus()

        # Assert active panel changed back to left panel
        assert window.active_panel == window.left_panel
        qtbot.waitUntil(lambda: window.left_panel.current_view().hasFocus(), timeout=1000)
    finally:
        # Clean up active QThreads on exit
        for panel in [window.left_panel, window.right_panel]:
            for tab in panel.tabs:
                if tab.model._loader:
                    tab.model._loader.wait()
