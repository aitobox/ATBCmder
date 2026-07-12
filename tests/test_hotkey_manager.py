"""
Tests for the hotkey/shortcut manager.
"""

import pytest

from atbcmder.core.hotkey_manager import HotkeyManager, ShortcutBinding, DEFAULT_SHORTCUTS
from atbcmder.core.cmd_registry import get_registry, reset_registry


class TestShortcutBinding:
    def test_creation(self):
        b = ShortcutBinding(command_id="cm_Copy", keys=["F5"])
        assert b.command_id == "cm_Copy"
        assert b.keys == ["F5"]
        assert b.context == "global"
        assert b.source == "default"


class TestHotkeyManager:
    def test_load_defaults(self):
        mgr = HotkeyManager()
        binding = mgr.get_binding("cm_Copy")
        assert binding is not None
        assert binding.command_id == "cm_Copy"
        assert "F5" in binding.keys

    def test_get_keys_string(self):
        mgr = HotkeyManager()
        assert "F5" in mgr.get_keys_string("cm_Copy")

    def test_get_keys_string_unbound(self):
        mgr = HotkeyManager()
        assert mgr.get_keys_string("cm_Unbound") == ""

    def test_detect_conflict(self):
        mgr = HotkeyManager()
        # F5 is assigned to cm_Copy by default
        result = mgr.detect_conflict(["F5"])
        assert result == "cm_Copy"

    def test_detect_conflict_none(self):
        mgr = HotkeyManager()
        assert mgr.detect_conflict(["Ctrl+Alt+Shift+F12"]) is None

    def test_assign_no_conflict(self):
        mgr = HotkeyManager()
        result = mgr.assign("cm_MyNew", ["Ctrl+Alt+N"])
        assert result is None  # no conflict
        assert mgr.get_binding("cm_MyNew") is not None

    def test_assign_conflict(self):
        mgr = HotkeyManager()
        # Try to assign F5 (already cm_Copy) to cm_NewTab
        conflict = mgr.assign("cm_NewTab", ["F5"])
        assert conflict is not None  # conflict detected

    def test_reset_single(self):
        mgr = HotkeyManager()
        # Modify cm_Copy, then reset
        mgr.assign("cm_Copy", ["Ctrl+C"])
        assert "Ctrl+C" in mgr.get_keys_string("cm_Copy")
        mgr.reset("cm_Copy")
        assert "F5" in mgr.get_keys_string("cm_Copy")

    def test_reset_all(self):
        mgr = HotkeyManager()
        mgr.assign("cm_Extra1", ["Ctrl+E"])
        mgr.reset()
        # cm_Copy should be back to F5
        assert "F5" in mgr.get_keys_string("cm_Copy")

    def test_list_bindings(self):
        mgr = HotkeyManager()
        bindings = mgr.list_bindings()
        assert len(bindings) > 0

    def test_normalize_key(self):
        assert HotkeyManager._normalize_key("Ctrl+C") == "ctrl+c"
        assert HotkeyManager._normalize_key("Cmd+C") == "ctrl+c"
        assert HotkeyManager._normalize_key(" F5 ") == "f5"