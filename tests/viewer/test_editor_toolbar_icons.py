"""
Unit tests for Issue #105: Editor toolbar Icon+Tooltip layout and actions.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.i18n import change_language
from atbcmder.ui.editor.window import EditorWindow


@pytest.fixture(autouse=True)
def auto_discard_editor_changes():
    """Auto-answer 'Unsaved Changes' QMessageBox with Discard."""
    with patch(
        "atbcmder.ui.editor.window.QMessageBox.warning",
        return_value=QMessageBox.StandardButton.Discard,
    ):
        yield


def test_editor_toolbar_icon_size_and_actions(tmp_path: Path, qtbot) -> None:
    """Verify that editor toolbar has 20x20 icon size, 13 non-empty icon actions, and no ampersands."""
    f = tmp_path / "test.txt"
    f.write_text("hello toolbar", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    assert win.toolbar.iconSize() == QSize(20, 20)

    # Expected actions on toolbar (including Diff Unsaved Changes added in #378)
    tb_actions = [a for a in win.toolbar.actions()
                  if not a.isSeparator() and a is not win._toolbar_overflow.chevron_action]
    assert len(tb_actions) == 13
    assert hasattr(win, "_tb_action_diff_unsaved")
    assert win._tb_action_diff_unsaved in tb_actions
    assert not win._tb_action_diff_unsaved.icon().isNull()
    assert win._tb_action_diff_unsaved.toolTip()

    for action in tb_actions:
        assert not action.icon().isNull(), f"Action {action.text()} should have a non-null icon"
        # Toolbar buttons show iconText(), which drops the menu's & mnemonic.
        assert "&" not in action.iconText(), f"Action {action.text()} should not contain raw ampersand"
        assert action.toolTip(), f"Action {action.text()} should have a tooltip"

    win.close()


def test_editor_toolbar_tooltips_enhanced(tmp_path: Path, qtbot) -> None:
    """Verify tooltips include shortcut hints."""
    f = tmp_path / "test.txt"
    f.write_text("hello toolbar", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    # Check save action tooltip
    assert hasattr(win, "_tb_action_save")
    save_tip = win._tb_action_save.toolTip()
    assert ("⌘S" in save_tip) or ("Ctrl+S" in save_tip)

    # Check find action tooltip
    assert hasattr(win, "_tb_action_find")
    find_tip = win._tb_action_find.toolTip()
    assert ("⌘F" in find_tip) or ("Ctrl+F" in find_tip)

    # Check replace action tooltip
    assert hasattr(win, "_tb_action_replace")
    replace_tip = win._tb_action_replace.toolTip()
    assert ("⌘" in replace_tip) or ("Ctrl+H" in replace_tip)

    win.close()


def test_editor_toolbar_checkable_actions_sync(tmp_path: Path, qtbot) -> None:
    """Verify Word Wrap and Line Numbers actions sync checked state between menu and toolbar."""
    f = tmp_path / "test.txt"
    f.write_text("hello sync", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    assert hasattr(win, "_tb_action_wrap")
    assert hasattr(win, "_tb_action_line_nums")

    initial_wrap = win._action_wrap.isChecked()
    assert win._tb_action_wrap.isChecked() == initial_wrap

    # Trigger wrap via toolbar
    win._tb_action_wrap.trigger()
    assert win.code_editor.is_word_wrap_enabled != initial_wrap
    assert win._action_wrap.isChecked() == win.code_editor.is_word_wrap_enabled
    assert win._tb_action_wrap.isChecked() == win.code_editor.is_word_wrap_enabled

    # Trigger line numbers via menu
    initial_lines = win._action_line_nums.isChecked()
    win._action_line_nums.trigger()
    assert win._action_line_nums.isChecked() != initial_lines
    assert win._tb_action_line_nums.isChecked() == win._action_line_nums.isChecked()

    win.close()


def test_editor_toolbar_retranslate_ui(tmp_path: Path, qtbot) -> None:
    """Verify dynamic translation retranslates all toolbar buttons."""
    f = tmp_path / "test.txt"
    f.write_text("hello i18n", encoding="utf-8")

    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    try:
        change_language("zh_CN")
        win.retranslate_ui()

        assert "保存" in win._tb_action_save.text()
        assert "撤销" in win._tb_action_undo.text()
        assert "重做" in win._tb_action_redo.text()
        assert "查找" in win._tb_action_find.text()
        assert "替换" in win._tb_action_replace.text()
        assert "换行" in win._tb_action_wrap.text()
        assert "行号" in win._tb_action_line_nums.text()
        assert "放大" in win._tb_action_zoom_in.text() or "放大" in win._tb_action_zoom_in.toolTip()

        change_language("en")
        win.retranslate_ui()
        assert "Save" in win._tb_action_save.text()
        assert "Undo" in win._tb_action_undo.text()
    finally:
        change_language("en")
        win.close()


def test_replace_button_sits_next_to_find_with_shortcut_tooltip(tmp_path: Path, qtbot, monkeypatch) -> None:
    monkeypatch.setattr("atbcmder.ui.editor.window.sys.platform", "darwin")
    f = tmp_path / "test.txt"
    f.write_text("hello toolbar", encoding="utf-8")
    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    win.show()

    actions = win.toolbar.actions()
    replace = win._tb_action_replace
    assert actions.index(replace) == actions.index(win._tb_action_find) + 1
    assert not replace.icon().isNull()
    button = win.toolbar.widgetForAction(replace)
    assert button is not None and button.isVisible()
    tip = replace.toolTip()
    assert "⇧⌘H" in tip and "⌥⌘F" not in tip
    win.close()


def test_replace_icon_is_distinct_from_diff_exchange() -> None:
    from atbcmder.ui.utils import _LUCIDE_DIR
    replace_svg = (_LUCIDE_DIR / "editor-replace.svg").read_text(encoding="utf-8")
    exchange_svg = (_LUCIDE_DIR / "view-exchange.svg").read_text(encoding="utf-8")
    find_svg = (_LUCIDE_DIR / "edit-find.svg").read_text(encoding="utf-8")
    for colour in ("#6366F1", "#4F46E5"):  # Diff/Exchange indigo
        assert colour in exchange_svg and colour not in replace_svg
    assert "#00C7BE" in find_svg and "#00C7BE" not in replace_svg


def test_replace_icon_falls_back_to_legacy_artwork(qtbot, monkeypatch) -> None:
    from atbcmder.ui import utils
    monkeypatch.setattr(utils, "lucide_icon", lambda *a, **k: None)
    assert not utils.get_app_icon_by_name("editor-replace", 20).isNull()
