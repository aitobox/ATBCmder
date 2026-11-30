"""cm_Refresh default shortcuts: F9 primary, Ctrl+R (⌘R on macOS) secondary (#338)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent

from atbcmder.core.cmd_registry import get_registry
from atbcmder.core.hotkeys import HotkeyManager


def test_registry_lists_f9_before_ctrl_r() -> None:
    cmd = get_registry().get_info("cm_Refresh")
    assert cmd is not None
    assert list(cmd.default_shortcuts) == ["F9", "Ctrl+R"]


def test_keys_for_command_keeps_primary_then_secondary_order() -> None:
    assert HotkeyManager().keys_for_command("cm_Refresh", "Main") == ["F9", "Ctrl+R"]


def test_both_keys_resolve_in_main_and_file_panel_contexts() -> None:
    hk = HotkeyManager()
    for context in ("Main", "FilePanel"):
        assert hk.resolve_key(context, "F9") == "cm_Refresh"
        assert hk.resolve_key(context, "Ctrl+R") == "cm_Refresh"


def test_f9_key_event_resolves_to_refresh() -> None:
    event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F9, Qt.KeyboardModifier.NoModifier)
    assert HotkeyManager().resolve_event_to_command(event, "FilePanel") == "cm_Refresh"


def test_f9_is_not_bound_to_any_other_default_command() -> None:
    for context, bindings in HotkeyManager.get_default_bindings().items():
        if "F9" in bindings:
            assert bindings["F9"] == "cm_Refresh", context


def test_user_can_rebind_and_reset_refresh_keys() -> None:
    hk = HotkeyManager()
    hk.set_keys_for_command("Main", "cm_Refresh", ["Ctrl+R"])
    assert hk.keys_for_command("cm_Refresh", "Main") == ["Ctrl+R"]
    assert hk.resolve_key("Main", "F9") is None

    hk.set_keys_for_command("Main", "cm_Refresh", ["F9", "Ctrl+R"])
    assert hk.keys_for_command("cm_Refresh", "Main") == ["F9", "Ctrl+R"]
