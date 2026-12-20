"""Unit tests for menu shortcut synchronization and display."""
from __future__ import annotations

import sys
import pytest
from PySide6.QtGui import QKeySequence

from atbcmder.ui.main_window import MainWindow
from atbcmder.core.hotkeys import HotkeyManager, HotkeySignals
from atbcmder.ui.options.page_hotkeys import HotkeysPage


@pytest.fixture(autouse=True)
def reset_hotkeys():
    HotkeyManager._reset_instance()
    yield
    HotkeyManager._reset_instance()


def test_menu_shortcuts_sync(qtbot):
    # Reset singleton instance to ensure clean state
    HotkeyManager._reset_instance()
    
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
        if hasattr(window, "_i18n_unsub") and callable(window._i18n_unsub):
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
        if hasattr(window, "_i18n_unsub") and callable(window._i18n_unsub):
            window._i18n_unsub()
        HotkeyManager._reset_instance()
        for p in [window.left_panel, window.right_panel]:
            for tab in p.tabs:
                if tab.model._loader:
                    tab.model._loader.wait()


def test_menu_shortcuts_filepanel_context(qapp, monkeypatch):
    """Actions declared in FilePanel context must have shortcuts displayed on menu actions."""
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    window = MainWindow()
    try:
        # Check cm_Wipe (FilePanel context, default: Alt+Delete)
        assert "cm_Wipe" in window._cmd_actions
        wipe_act = window._cmd_actions["cm_Wipe"][0]
        assert wipe_act.shortcut().toString() == QKeySequence("Alt+Delete").toString()

        # Check cm_CountDirContent (FilePanel context, primary: Alt+Shift+Return, alt: keypad Enter)
        assert "cm_CountDirContent" in window._cmd_actions
        count_act = window._cmd_actions["cm_CountDirContent"][0]
        assert count_act.shortcut().toString() == QKeySequence("Alt+Shift+Return").toString()
        count_keys = [k.toString() for k in count_act.shortcuts()]
        assert QKeySequence("Alt+Shift+Enter").toString() in count_keys

        # Check cm_MarkInvert (FilePanel context, default: Num*)
        assert "cm_MarkInvert" in window._cmd_actions
        invert_act = window._cmd_actions["cm_MarkInvert"][0]
        assert invert_act.shortcut().toString() == "*"

        # Check cm_MarkMinus (FilePanel context, default: Num-)
        assert "cm_MarkMinus" in window._cmd_actions
        minus_act = window._cmd_actions["cm_MarkMinus"][0]
        assert minus_act.shortcut().toString() == "-"

        # Check cm_MarkPlus (FilePanel context, default: Num+)
        assert "cm_MarkPlus" in window._cmd_actions
        plus_act = window._cmd_actions["cm_MarkPlus"][0]
        assert plus_act.shortcut().toString() == "+"
    finally:
        if hasattr(window, "_i18n_unsub") and callable(window._i18n_unsub):
            window._i18n_unsub()


def test_canonical_command_menu_shortcuts(qapp, monkeypatch):
    """Canonical command IDs must be present in menu with correct default shortcuts."""
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    window = MainWindow()
    try:
        # cm_MkDir should display F7
        assert "cm_MkDir" in window._cmd_actions
        mkdir_act = window._cmd_actions["cm_MkDir"][0]
        assert mkdir_act.shortcut().toString() == QKeySequence("F7").toString()

        # Backward compatibility alias cm_MakeDir should also be present
        assert "cm_MakeDir" in window._cmd_actions
        assert window._cmd_actions["cm_MakeDir"][0] is mkdir_act

        # cm_ShowHiddenFiles should display Ctrl+H
        assert "cm_ShowHiddenFiles" in window._cmd_actions
        show_hidden_act = window._cmd_actions["cm_ShowHiddenFiles"][0]
        assert show_hidden_act.shortcut().toString() == QKeySequence("Ctrl+H").toString()

        # Backward compatibility alias cm_ShowSysFiles
        assert "cm_ShowSysFiles" in window._cmd_actions
        assert window._cmd_actions["cm_ShowSysFiles"][0] is show_hidden_act

        # cm_CalculateChecksum and cm_CheckSumVerify actions
        assert "cm_CalculateChecksum" in window._cmd_actions
        chk_act = window._cmd_actions["cm_CalculateChecksum"][0]
        assert "cm_CheckSumCalc" in window._cmd_actions
        assert window._cmd_actions["cm_CheckSumCalc"][0] is chk_act

        # When a shortcut is bound to cm_CalculateChecksum, it updates
        mgr = HotkeyManager()
        mgr.bind("Main", "Ctrl+Alt+K", "cm_CalculateChecksum")
        HotkeySignals().hotkeys_changed.emit()
        assert chk_act.shortcut().toString() == QKeySequence("Ctrl+Alt+K").toString()

        # cm_VerifyChecksum and cm_CheckSumVerify
        assert "cm_VerifyChecksum" in window._cmd_actions
        assert "cm_CheckSumVerify" in window._cmd_actions
    finally:
        if hasattr(window, "_i18n_unsub") and callable(window._i18n_unsub):
            window._i18n_unsub()


def test_hotkeys_changed_single_connection(qapp, monkeypatch):
    """Switching language via retranslate_ui must not duplicate hotkeys_changed slot calls."""
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    window = MainWindow()
    try:
        call_count = 0
        original_sync = window._sync_menu_shortcuts

        def spy_sync():
            nonlocal call_count
            call_count += 1
            original_sync()

        window._sync_menu_shortcuts = spy_sync

        # Call retranslate_ui multiple times
        window.retranslate_ui()
        window.retranslate_ui()
        window.retranslate_ui()

        # Reset call count before signal emission
        call_count = 0

        # Emit hotkeys_changed
        HotkeySignals().hotkeys_changed.emit()

        # Should be called exactly once
        assert call_count == 1
    finally:
        if hasattr(window, "_i18n_unsub") and callable(window._i18n_unsub):
            window._i18n_unsub()


def test_hotkeys_changed_live_update(qapp, monkeypatch):
    """Updating hotkey dynamically updates menu action shortcut text."""
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    window = MainWindow()
    try:
        mgr = HotkeyManager()
        # Change cm_Wipe shortcut in FilePanel context
        mgr.set_keys_for_command("FilePanel", "cm_Wipe", ["Ctrl+Shift+W"])
        HotkeySignals().hotkeys_changed.emit()

        wipe_act = window._cmd_actions["cm_Wipe"][0]
        assert wipe_act.shortcut().toString() == QKeySequence("Ctrl+Shift+W").toString()
    finally:
        if hasattr(window, "_i18n_unsub") and callable(window._i18n_unsub):
            window._i18n_unsub()


def _menu_actions(win, cmd_id):
    return [a for a in win._cmd_actions.get(cmd_id, []) if not a.property("is_toolbar_action")]


def _menus_containing(win, action):
    """Titles of every menu and submenu that holds *action*."""
    found = []

    def walk(menu):
        if action in menu.actions():
            found.append(menu.title())
        for act in menu.actions():
            if act.menu() is not None:
                walk(act.menu())

    for top in win.menuBar().actions():
        if top.menu() is not None:
            walk(top.menu())
    return found


def test_menu_shortcuts_dual_locations(qapp, monkeypatch):
    """A command shown in two menus uses one shared QAction, so its shortcut is not ambiguous (#287)."""
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    win = MainWindow()
    try:
        # 1. Flat View (cm_FlatView) lives in the View menu only since #452
        flat = _menu_actions(win, "cm_FlatView")
        assert len(flat) == 1, "cm_FlatView must be a single QAction"
        assert sorted(_menus_containing(win, flat[0])) == ["View"]
        assert flat[0].shortcut().toString() in ("Ctrl+B", "⌘B", "Cmd+B")

        # 2. Save Favorite Tabs (cm_SaveFavoriteTabs) appears in Tabs and its Favorites submenu
        fav = _menu_actions(win, "cm_SaveFavoriteTabs")
        assert len(fav) == 1, "cm_SaveFavoriteTabs must be a single QAction shared by two menus"
        assert sorted(_menus_containing(win, fav[0])) == ["Favorites", "Tabs"]
        sc = fav[0].shortcut().toString()
        assert "Shift+D" in sc or "⇧⌘D" in sc, f"Save fav tabs action missing shortcut, got '{sc}'"

        # 3. Horizontal File Panels (cm_HorizontalFilePanels / cm_HorizontalPanels)
        menu_horiz = _menu_actions(win, "cm_HorizontalFilePanels")
        assert len(menu_horiz) >= 1
        assert "Shift+H" in menu_horiz[0].shortcut().toString() or "⇧⌘H" in menu_horiz[0].shortcut().toString()

        # 4. Toolbar action for cm_FlatView has empty shortcut to prevent collisions
        tb_flat_actions = [a for a in win._cmd_actions.get("cm_FlatView", []) if a.property("is_toolbar_action")]
        for a in tb_flat_actions:
            assert a.shortcut().isEmpty(), "Toolbar action should have empty shortcut"
    finally:
        if hasattr(win, "_i18n_unsub") and callable(win._i18n_unsub):
            win._i18n_unsub()
        win.close()


def _ambiguous_window_shortcuts(win) -> dict[str, list[str]]:
    from collections import defaultdict
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtGui import QAction

    # Actions replaced by a menu rebuild are only deleteLater()'d; flush them first.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    owners: dict[str, list[QAction]] = defaultdict(list)
    for act in win.findChildren(QAction):
        if not act.isEnabled() or act.shortcutContext() != Qt.ShortcutContext.WindowShortcut:
            continue
        for seq in act.shortcuts():
            if not seq.isEmpty() and act not in owners[seq.toString()]:
                owners[seq.toString()].append(act)
    return {k: [a.text() for a in v] for k, v in owners.items() if len(v) > 1}


def test_no_key_sequence_has_two_window_actions(qapp, monkeypatch):
    """Regression for #287: Qt fires neither action when two share a window shortcut."""
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    win = MainWindow()
    try:
        assert _ambiguous_window_shortcuts(win) == {}
        win.retranslate_ui()
        assert _ambiguous_window_shortcuts(win) == {}
    finally:
        if hasattr(win, "_i18n_unsub") and callable(win._i18n_unsub):
            win._i18n_unsub()
        win.close()


def test_alt_enter_opens_file_properties(qapp, monkeypatch):
    """Alt+Enter belongs to Show File Properties (DC default); Change Attributes has no default (#287)."""
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    win = MainWindow()
    try:
        alt_enter = QKeySequence("Alt+Enter")
        (props,) = _menu_actions(win, "cm_FileProperties")
        (attrs,) = _menu_actions(win, "cm_SetFileProperties")
        assert alt_enter in props.shortcuts()
        assert attrs.shortcuts() == []

        # A user override from the hotkey file still wins and moves the key.
        HotkeyManager().set_keys_for_command("Main", "cm_SetFileProperties", ["Alt+Enter"])
        HotkeySignals().hotkeys_changed.emit()
        assert attrs.shortcuts() == [alt_enter]
        assert alt_enter not in props.shortcuts()
        assert _ambiguous_window_shortcuts(win) == {}
    finally:
        if hasattr(win, "_i18n_unsub") and callable(win._i18n_unsub):
            win._i18n_unsub()
        win.close()


def test_mark_menu_numpad_shortcuts(qapp, monkeypatch):
    """Verify numpad-based shortcuts in Mark menu are properly normalized and displayed."""
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "check_first_run_tutorial", lambda self: None)
    win = MainWindow()
    try:
        mark_invert_actions = win._cmd_actions.get("cm_MarkInvert", [])
        assert len(mark_invert_actions) >= 1
        assert mark_invert_actions[0].shortcut().toString() == "*"

        mark_plus_actions = win._cmd_actions.get("cm_MarkPlus", [])
        assert len(mark_plus_actions) >= 1
        assert mark_plus_actions[0].shortcut().toString() == "+"

        mark_minus_actions = win._cmd_actions.get("cm_MarkMinus", [])
        assert len(mark_minus_actions) >= 1
        assert mark_minus_actions[0].shortcut().toString() == "-"

        mark_ext_actions = win._cmd_actions.get("cm_MarkCurrentExtension", [])
        assert len(mark_ext_actions) >= 1
        assert mark_ext_actions[0].shortcut().toString() in ("Shift++", "⇧+")
    finally:
        if hasattr(win, "_i18n_unsub") and callable(win._i18n_unsub):
            win._i18n_unsub()
        win.close()


def test_normalize_key_numpad_keys():
    """Verify _normalize_key correctly converts all numpad keys."""
    assert HotkeyManager._normalize_key("Num*") == "*"
    assert HotkeyManager._normalize_key("Num+") == "+"
    assert HotkeyManager._normalize_key("Num-") == "-"
    assert HotkeyManager._normalize_key("Num/") == "/"
    assert HotkeyManager._normalize_key("Shift+Num+") == "Shift++"
    assert HotkeyManager._normalize_key("Ctrl+Num-") == "Ctrl+-"
