"""
Tests for cross-platform shortcut formatting (Windows / macOS dual representation).
"""

import pytest

from atbcmder.utils.shortcut_formatter import (
    format_dual_shortcut,
    enhance_tooltip_with_dual_shortcuts,
)


class TestShortcutFormatter:
    """Unit tests for format_dual_shortcut."""

    def test_single_modifier_ctrl(self) -> None:
        result = format_dual_shortcut("Ctrl+D")
        assert "Ctrl+D" in result
        assert "⌘D" in result
        assert "Command+D" in result

    def test_single_modifier_alt(self) -> None:
        result = format_dual_shortcut("Alt+Down")
        assert "Alt+Down" in result
        assert "⌥↓" in result
        assert "Option+Down" in result

    def test_special_key_backslash(self) -> None:
        result = format_dual_shortcut(r"Ctrl+\\")
        assert r"Ctrl+\\" in result
        assert r"⌘\\" in result
        assert r"Command+\\" in result

    def test_special_key_equal(self) -> None:
        result = format_dual_shortcut("Ctrl+=")
        assert "Ctrl+=" in result
        assert "⌘=" in result
        assert "Command+=" in result

    def test_multi_modifiers(self) -> None:
        result = format_dual_shortcut("Ctrl+Shift+V")
        assert "Ctrl+Shift+V" in result
        assert "⇧⌘V" in result
        assert "Cmd" in result or "Command" in result

    def test_ctrl_alt_combination(self) -> None:
        result = format_dual_shortcut("Ctrl+Alt+Right")
        assert "Ctrl+Alt+Right" in result
        assert "⌥⌘→" in result or "⌘⌥→" in result
        assert "Option+Cmd+Right" in result or "Option+Command+Right" in result

    def test_alt_enter(self) -> None:
        result = format_dual_shortcut("Alt+Enter")
        assert "Alt+Enter" in result
        assert "⌥↩" in result
        assert "Option+Enter" in result

    def test_idempotent_already_formatted(self) -> None:
        original = "Ctrl+D / ⌘D (Command+D)"
        assert format_dual_shortcut(original) == original

    def test_non_shortcut_untouched(self) -> None:
        assert format_dual_shortcut("") == ""
        assert format_dual_shortcut("F5") == "F5"
        assert format_dual_shortcut("Backspace") == "Backspace"


class TestTooltipEnhancer:
    """Unit tests for enhance_tooltip_with_dual_shortcuts."""

    def test_shortcut_prefix_line(self) -> None:
        tip = "Directory Bookmarks / Hotlist.\n\nShortcut: Ctrl+D"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "Ctrl+D" in enhanced
        assert "⌘D" in enhanced
        assert "Command+D" in enhanced

    def test_shortcut_alt_down_line(self) -> None:
        tip = "Directory History.\n\nShortcut: Alt+Down"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "Alt+Down" in enhanced
        assert "⌥↓" in enhanced
        assert "Option+Down" in enhanced

    def test_shortcut_history_full_navigation_tooltip(self) -> None:
        tip = "Directory History.\n\nShortcut: Alt+Down\nBack: Alt+Left\nForward: Alt+Right"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "Shortcut: Alt+Down / ⌥↓ (Option+Down)" in enhanced
        assert "Back: Alt+Left / ⌥← (Option+Left)" in enhanced
        assert "Forward: Alt+Right / ⌥→ (Option+Right)" in enhanced

    def test_shortcut_history_chinese_tooltip(self) -> None:
        tip = "目录历史记录。\n\n快捷键: Alt+Down\n后退: Alt+Left\n前进: Alt+Right"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "快捷键: Alt+Down / ⌥↓ (Option+Down)" in enhanced
        assert "后退: Alt+Left / ⌥← (Option+Left)" in enhanced
        assert "前进: Alt+Right / ⌥→ (Option+Right)" in enhanced

    def test_shortcut_inline_pipe_sublabels(self) -> None:
        tip = "Back: Alt+Left | Forward: Alt+Right"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert enhanced == "Back: Alt+Left / ⌥← (Option+Left) | Forward: Alt+Right / ⌥→ (Option+Right)"

    def test_chinese_shortcut_prefix(self) -> None:
        tip = "书签收藏夹。\n\n快捷键: Ctrl+D"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "Ctrl+D" in enhanced
        assert "⌘D" in enhanced

    def test_parentheses_simple(self) -> None:
        tip = "Search (Ctrl+F)"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "Ctrl+F" in enhanced
        assert "⌘F" in enhanced
        assert "Command+F" in enhanced

    def test_parentheses_alt(self) -> None:
        tip = "Toggle Word Wrap (Alt+W)"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "Alt+W" in enhanced
        assert "⌥W" in enhanced
        assert "Option+W" in enhanced

    def test_parentheses_with_extra_text(self) -> None:
        tip = "Save changes to left file (Ctrl+S when left focused)"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "Ctrl+S" in enhanced
        assert "⌘S" in enhanced
        assert "when left focused" in enhanced

    def test_parentheses_multiple_alternatives(self) -> None:
        tip = "First difference (Ctrl+Home)"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "Ctrl+Home" in enhanced
        assert "⌘Home" in enhanced

        tip2 = "Previous difference (Ctrl+Up / Alt+Up)"
        enhanced2 = enhance_tooltip_with_dual_shortcuts(tip2)
        assert "Ctrl+Up" in enhanced2
        assert "⌘↑" in enhanced2
        assert "Alt+Up" in enhanced2
        assert "⌥↑" in enhanced2

    def test_ctrl_wheel(self) -> None:
        tip = "Zoom Preset (Ctrl + Wheel)"
        enhanced = enhance_tooltip_with_dual_shortcuts(tip)
        assert "Ctrl + Wheel" in enhanced
        assert "⌘" in enhanced
        assert "Command" in enhanced

    def test_idempotent_tooltip(self) -> None:
        tip = "Search (Ctrl+F)"
        first = enhance_tooltip_with_dual_shortcuts(tip)
        second = enhance_tooltip_with_dual_shortcuts(first)
        assert first == second

    def test_special_key_tooltips(self) -> None:
        tip1 = "Go to Root Directory.\n\nShortcut: Ctrl+\\"
        enhanced1 = enhance_tooltip_with_dual_shortcuts(tip1)
        assert "Ctrl+\\" in enhanced1
        assert "⌘\\" in enhanced1
        assert "Command+\\" in enhanced1

        tip2 = "Equal to Opposite Panel Path.\n\nShortcut: Ctrl+="
        enhanced2 = enhance_tooltip_with_dual_shortcuts(tip2)
        assert "Ctrl+=" in enhanced2
        assert "⌘=" in enhanced2
        assert "Command+=" in enhanced2

        tip3 = "Toggle Fullscreen (F11 / Alt+Enter)"
        enhanced3 = enhance_tooltip_with_dual_shortcuts(tip3)
        assert "Alt+Enter" in enhanced3
        assert "⌥↩" in enhanced3
        assert "Option+Enter" in enhanced3

    def test_plain_parentheses_not_corrupted(self) -> None:
        tip = "File format (LF / CRLF / CR)"
        assert enhance_tooltip_with_dual_shortcuts(tip) == tip
        tip_text = "Playback (Space)"
        assert enhance_tooltip_with_dual_shortcuts(tip_text) == tip_text


class TestThemeManagerIntegration:
    """Test that ThemeManager eventFilter intercepts and enhances tooltips."""

    def test_theme_manager_event_filter(self, qapp) -> None:
        from PySide6.QtWidgets import QPushButton
        from PySide6.QtCore import QEvent, QPoint
        from atbcmder.core.theme_manager import ThemeManager

        tm = ThemeManager.instance()
        btn = QPushButton("Test Button")
        btn.setToolTip("Directory Bookmarks / Hotlist.\n\nShortcut: Ctrl+D")

        # Simulate QEvent.Type.ToolTip
        ev = QEvent(QEvent.Type.ToolTip)
        # Filter should intercept and return True
        res = tm.eventFilter(btn, ev)
        assert res is True


class TestExtendedDualTooltips:
    """Test extended areas: F-keys and Hotkeys settings page."""

    def test_hotkeys_table_item_tooltips(self, qapp) -> None:
        from atbcmder.ui.options.page_hotkeys import HotkeysPage

        page = HotkeysPage()
        page.load_settings()

        # Find a row with a known shortcut, e.g., Ctrl+D or Ctrl+\
        found = False
        for row in range(page.table.rowCount()):
            pri_item = page.table.item(row, 2)
            if pri_item and pri_item.text() and "Ctrl" in pri_item.text():
                tip = pri_item.toolTip()
                assert "⌘" in tip
                assert "Command" in tip
                found = True
                break
        assert found, "Expected to find at least one shortcut with dual tooltip"


