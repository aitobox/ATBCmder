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


def test_four_modifier_key_resolution():
    """4-modifier combos (e.g. Meta+Ctrl+Alt+H / ⌃⌥⌘H) must bind and resolve correctly."""
    HotkeyManager._reset_instance()
    try:
        mgr = HotkeyManager()
        # On macOS Qt portable text: Ctrl=⌘ Command, Meta=⌃ Control, Alt=⌥ Option
        # A 3-modifier combo (Control+Option+Command+H) = 'Meta+Ctrl+Alt+H' portable
        combo = "Meta+Ctrl+Alt+H"
        mgr.bind("Main", combo, "cm_Help")

        # String resolution must match exactly
        assert mgr.command_for_key(combo, "Main") == "cm_Help"
        assert mgr.resolve_key("Main", combo) == "cm_Help"

        # QKeyEvent resolution: simulate the key event
        from PySide6.QtCore import Qt, QEvent
        event = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_H,
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier,
        )
        result = mgr.resolve_key("Main", event)
        assert result == "cm_Help", f"Expected cm_Help, got {result!r}"
    finally:
        HotkeyManager._reset_instance()


def test_normalize_key_handles_cmd_in_middle():
    """_normalize_key must replace 'Cmd+' anywhere in the string, not just at the start."""
    assert HotkeyManager._normalize_key("Meta+Cmd+Alt+H") == "Meta+Ctrl+Alt+H"
    assert HotkeyManager._normalize_key("Cmd+F") == "Ctrl+F"
    assert HotkeyManager._normalize_key("Shift+Cmd+.") == "Shift+Ctrl+."


def test_hotkey_edit_dialog_max_sequence_length(qtbot):
    """HotkeyEditDialog must cap QKeySequenceEdit to 1 chord to prevent
    multi-chord sequences from confusing the binding storage."""
    from atbcmder.ui.options.page_hotkeys import HotkeyEditDialog

    dlg = HotkeyEditDialog("Main", "cm_Help")
    qtbot.addWidget(dlg)

    # Both edits must enforce single-chord capture
    assert dlg.primary_edit.maximumSequenceLength() == 1, (
        "primary_edit must have maximumSequenceLength=1 to prevent multi-chord sequences"
    )
    assert dlg.secondary_edit.maximumSequenceLength() == 1, (
        "secondary_edit must have maximumSequenceLength=1 to prevent multi-chord sequences"
    )


def test_qt_key_to_pynput_conversion():
    """_qt_key_to_pynput must correctly convert Qt portable keys to pynput format."""
    import sys
    from atbcmder.ui.main_window import _qt_key_to_pynput

    if sys.platform == "darwin":
        # On macOS: Qt Ctrl→<cmd>, Meta→<ctrl>, Alt→<alt>
        assert _qt_key_to_pynput("Ctrl+Alt+H") == "<cmd>+<alt>+h"
        assert _qt_key_to_pynput("Meta+Ctrl+Alt+H") == "<ctrl>+<cmd>+<alt>+h"
        assert _qt_key_to_pynput("Ctrl+H") == "<cmd>+h"
        assert _qt_key_to_pynput("Ctrl+Shift+F3") == "<cmd>+<shift>+<f3>"

    # Invalid inputs
    assert _qt_key_to_pynput("") == ""
    assert _qt_key_to_pynput("Ctrl+H, Alt+J") == ""   # multi-chord


def test_cm_mark_unmark_all_default_hotkey():
    """cm_MarkUnmarkAll must have Ctrl+Shift+A as its primary default hotkey."""
    import atbcmder.core.commands
    from atbcmder.core.cmd_registry import get_registry

    reg = get_registry()
    info = reg.get_info("cm_MarkUnmarkAll")
    assert info is not None
    assert info.default_shortcuts[0] == "Ctrl+Shift+A"

    HotkeyManager._reset_instance()
    try:
        mgr = HotkeyManager()
        assert mgr.resolve_key("Main", "Ctrl+Shift+A") == "cm_MarkUnmarkAll"
        keys = mgr.keys_for_command("cm_MarkUnmarkAll", "Main")
        assert len(keys) >= 1
        assert keys[0] == "Ctrl+Shift+A"
    finally:
        HotkeyManager._reset_instance()


def test_cmd_up_keypad_modifier_parent_directory():
    """Verify that Cmd+Up with macOS KeypadModifier resolves to cm_ChangeDirToParent."""
    HotkeyManager._reset_instance()
    try:
        mgr = HotkeyManager()

        # Simulate macOS Cocoa arrow key event with KeypadModifier and ControlModifier (Cmd)
        event_cmd_up = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Up,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.KeypadModifier,
        )
        assert mgr.resolve_key("Main", event_cmd_up) == "cm_ChangeDirToParent"
        assert mgr.resolve_key("FilePanel", event_cmd_up) == "cm_ChangeDirToParent"

        # Simulate Alt+Down with KeypadModifier
        event_alt_down = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Down,
            Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.KeypadModifier,
        )
        assert mgr.resolve_key("Main", event_alt_down) == "cm_DirHistory"

        # Verify normalization
        assert mgr._normalize_key("Option+Down") == "Alt+Down"
        assert mgr._normalize_key("Cmd+Up") == "Ctrl+Up"
        assert mgr._normalize_key("Ctrl+Num+Up") == "Ctrl+Up"
    finally:
        HotkeyManager._reset_instance()


def test_search_and_semantic_filter_shortcuts():
    """Verify that cm_Search has Ctrl+F/Cmd+F and cm_SemanticFilter has Alt+F7/Option+F7."""
    import sys
    import atbcmder.core.commands
    from atbcmder.core.cmd_registry import get_registry

    reg = get_registry()
    search_info = reg.get_info("cm_Search")
    assert search_info is not None
    assert "Ctrl+F" in search_info.default_shortcuts

    semantic_info = reg.get_info("cm_SemanticFilter")
    assert semantic_info is not None
    assert "Alt+F7" in semantic_info.default_shortcuts

    HotkeyManager._reset_instance()
    try:
        mgr = HotkeyManager()
        assert mgr.resolve_key("Main", "Ctrl+F") == "cm_Search"
        assert mgr.resolve_key("Main", "Cmd+F") == "cm_Search"
        assert mgr.resolve_key("Main", "Alt+F7") == "cm_SemanticFilter"
        assert mgr.resolve_key("Main", "Option+F7") == "cm_SemanticFilter"

        # Fallback to Main from FilePanel
        assert mgr.resolve_key("FilePanel", "Ctrl+F") == "cm_Search"
        assert mgr.resolve_key("FilePanel", "Cmd+F") == "cm_Search"
        assert mgr.resolve_key("FilePanel", "Alt+F7") == "cm_SemanticFilter"
        assert mgr.resolve_key("FilePanel", "Option+F7") == "cm_SemanticFilter"

        # Key event resolution
        ev_cmd_f = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        assert mgr.resolve_key("Main", ev_cmd_f) == "cm_Search"
        assert mgr.resolve_key("FilePanel", ev_cmd_f) == "cm_Search"

        ev_opt_f7 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F7, Qt.KeyboardModifier.AltModifier)
        assert mgr.resolve_key("Main", ev_opt_f7) == "cm_SemanticFilter"
        assert mgr.resolve_key("FilePanel", ev_opt_f7) == "cm_SemanticFilter"

        if sys.platform == "darwin":
            # On macOS, Qt MetaModifier corresponds to the physical Control key
            ev_ctrl_f = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F, Qt.KeyboardModifier.MetaModifier)
            assert mgr.resolve_key("Main", ev_ctrl_f) == "cm_Search"
            assert mgr.resolve_key("FilePanel", ev_ctrl_f) == "cm_Search"
    finally:
        HotkeyManager._reset_instance()



def test_count_dir_content_return_and_keypad_enter():
    """Option+Shift+Return (main keyboard) and keypad Enter both trigger cm_CountDirContent (#179)."""
    HotkeyManager._reset_instance()
    try:
        mgr = HotkeyManager()
        mods = Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier

        event_return = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, mods)
        assert mgr.resolve_key("FilePanel", event_return) == "cm_CountDirContent"

        event_enter = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Enter,
            mods | Qt.KeyboardModifier.KeypadModifier,
        )
        assert mgr.resolve_key("FilePanel", event_enter) == "cm_CountDirContent"

        # Return must be listed first so menus display ⌥⇧↩ rather than ⌥⇧⌅
        defaults = HotkeyManager.get_default_bindings()["FilePanel"]
        keys = [k for k, v in defaults.items() if v == "cm_CountDirContent"]
        assert keys[0] == "Alt+Shift+Return"
    finally:
        HotkeyManager._reset_instance()
