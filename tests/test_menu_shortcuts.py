"""
Tests for dynamic menu shortcut syncing.
"""
from __future__ import annotations

import pytest
from PySide6.QtGui import QKeySequence

from atbcmder.ui.main_window import MainWindow
from atbcmder.core.hotkeys import HotkeyManager
from atbcmder.ui.options.page_hotkeys import HotkeysPage


def test_menu_shortcuts_sync(qtbot):
    # Reset singleton instance to ensure clean state
    HotkeyManager._reset_instance()
    
    # Pre-populate hotkey manager with a clean known binding
    mgr = HotkeyManager()
    mgr._bindings["Main"] = {"F3": "cm_View"}
    
    window = MainWindow()
    qtbot.addWidget(window)
    
    try:
        # Check that self._cmd_actions is populated
        assert hasattr(window, "_cmd_actions")
        assert "cm_View" in window._cmd_actions
        
        # Verify that F3 is the shortcut set on the view action
        view_action = window._cmd_actions["cm_View"][0]
        assert view_action.shortcut().toString() == "F3"
        
        # Unbind F3 first and bind cm_View to a new shortcut
        mgr.unbind("F3", "Main")
        mgr.bind("Main", "F12", "cm_View")
        
        # Invoke sync manually
        window._sync_menu_shortcuts()
        
        # Verify shortcut has updated
        assert view_action.shortcut().toString() == "F12"
        
        # Unbind shortcut
        mgr.unbind("F12", "Main")
        window._sync_menu_shortcuts()
        assert view_action.shortcut().isEmpty()
        
    finally:
        window._i18n_unsub()
        HotkeyManager._reset_instance()
        for p in [window.left_panel, window.right_panel]:
            for tab in p.tabs:
                if tab.model._loader:
                    tab.model._loader.wait()


def test_page_hotkeys_save_syncs_shortcuts(qtbot):
    # Reset singleton instance to ensure clean state
    HotkeyManager._reset_instance()
    
    mgr = HotkeyManager()
    mgr._bindings["Main"] = {"F3": "cm_View"}
    
    window = MainWindow()
    qtbot.addWidget(window)
    
    try:
        # Verify initial F3 shortcut
        view_action = window._cmd_actions["cm_View"][0]
        assert view_action.shortcut().toString() == "F3"
        
        # Create Options page
        page = HotkeysPage(window)
        
        # Modify bindings in HotkeysPage - override completely to avoid F3 precedence
        page._bindings["Main"] = {"Ctrl+Alt+V": "cm_View"}
        
        # Save settings on the page, which should trigger sync on parent MainWindow
        page.save_settings()
        
        # Verify menu action has updated shortcut
        assert view_action.shortcut().toString() == "Ctrl+Alt+V"
        
    finally:
        window._i18n_unsub()
        HotkeyManager._reset_instance()
        for p in [window.left_panel, window.right_panel]:
            for tab in p.tabs:
                if tab.model._loader:
                    tab.model._loader.wait()
