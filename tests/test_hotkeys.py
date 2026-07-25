from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtCore import Qt, QEvent
from atbcmder.core.hotkeys import HotkeyManager

def test_hotkeys_resolution():
    # Reset singleton instance to ensure clean state
    HotkeyManager._reset_instance()
    try:
        mgr = HotkeyManager()
        mgr.bind("Main", "F3", "cm_View")
        mgr.bind("FilePanel", "Space", "cm_SelectOrDeselectFile")
        
        # String resolution tests
        assert mgr.resolve_key("Main", "F3") == "cm_View"
        assert mgr.resolve_key("FilePanel", "Space") == "cm_SelectOrDeselectFile"
        
        # Fallback resolution tests
        assert mgr.resolve_key("FilePanel", "F3") == "cm_View"
        
        # QKeyEvent resolution tests
        event_f3 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F3, Qt.KeyboardModifier.NoModifier)
        assert mgr.resolve_key("Main", event_f3) == "cm_View"
        assert mgr.resolve_key("FilePanel", event_f3) == "cm_View"
        
        event_space = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
        assert mgr.resolve_key("FilePanel", event_space) == "cm_SelectOrDeselectFile"
        # Space should not resolve to file panel command if we are in Main context, since Main is the global fallback, not FilePanel
        assert mgr.resolve_key("Main", event_space) is None
    finally:
        HotkeyManager._reset_instance()

def test_hotkey_manager_contexts():
    HotkeyManager._reset_instance()
    try:
        mgr = HotkeyManager()
        for ctx in ["Main", "FilePanel", "Viewer", "Editor", "Differ", "FindFiles", "MultiRename"]:
            assert ctx in mgr._bindings
    finally:
        HotkeyManager._reset_instance()

def test_key_normalization():
    assert HotkeyManager._normalize_key("Cmd+F") == "Ctrl+F"
    assert HotkeyManager._normalize_key("Shift+Cmd+.") == "Shift+Ctrl+."
    assert HotkeyManager._normalize_key("cmd+a") == "Ctrl+a"

def test_set_keys_for_command():
    HotkeyManager._reset_instance()
    try:
        mgr = HotkeyManager()
        mgr.bind("Main", "F3", "cm_View")
        
        # Replace keys for cm_View
        mgr.set_keys_for_command("Main", "cm_View", ["F4", "Ctrl+V"])
        
        # Verify old key is gone
        assert mgr.command_for_key("F3", "Main") is None
        
        # Verify new keys are mapped
        assert mgr.command_for_key("F4", "Main") == "cm_View"
        assert mgr.command_for_key("Ctrl+V", "Main") == "cm_View"
        
        # Verify order is preserved
        keys = mgr.keys_for_command("cm_View", "Main")
        assert keys == ["F4", "Ctrl+V"]
    finally:
        HotkeyManager._reset_instance()


def test_hotkey_signals_singleton():
    from atbcmder.core.hotkeys import HotkeySignals
    from PySide6.QtCore import QObject
    
    # Test singleton property
    sig1 = HotkeySignals()
    sig2 = HotkeySignals()
    assert sig1 is sig2
    
    # Test inheritance and signal existence
    assert isinstance(sig1, QObject)
    assert hasattr(sig1, "hotkeys_changed")


def test_standalone_hotkeys_xml(tmp_path, monkeypatch):
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    HotkeyManager._reset_instance()
    mgr = HotkeyManager()

    hotkey_file = tmp_path / "atbcmder_hotkeys.xml"
    assert not hotkey_file.exists()

    # Bind custom shortcut
    mgr.bind("Main", "Ctrl+Alt+K", "cm_NewTab")
    mgr.save_user_hotkeys()

    assert hotkey_file.exists()

    # Reset and reload
    HotkeyManager._reset_instance()
    new_mgr = HotkeyManager()
    assert new_mgr.command_for_key("Ctrl+Alt+K", "Main") == "cm_NewTab"

