"""macOS menu titles carry no mnemonics, and F-key tooltips show the fn hint (#304)."""
from __future__ import annotations

import sys

import pytest

from atbcmder.core.i18n import change_language


def _titles(menubar) -> list[str]:
    return [action.text() for action in menubar.actions() if action.menu() is not None]


def test_main_menu_titles_have_no_mnemonics(qtbot):
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    titles = _titles(win.menuBar())
    assert titles, "no menu titles found"
    assert [t for t in titles if "&" in t] == []


def test_editor_menu_titles_have_no_mnemonics(qtbot, tmp_path):
    from atbcmder.ui.editor.window import EditorWindow

    f = tmp_path / "a.txt"
    f.write_text("x", encoding="utf-8")
    win = EditorWindow(str(f))
    qtbot.addWidget(win)
    assert [t for t in _titles(win.menuBar()) if "&" in t] == []


@pytest.mark.parametrize("language", ["zh_CN", "de", "ja", "fr", "ru"])
def test_translated_menu_titles_have_no_mnemonics(qtbot, language):
    from atbcmder.ui.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    try:
        change_language(language)
        titles = _titles(win.menuBar())
        assert [t for t in titles if "&" in t] == []
    finally:
        change_language("en")


def test_function_key_tooltips_show_fn_hint_on_macos(monkeypatch):
    from atbcmder.ui import tooltip_registry

    monkeypatch.setattr(sys, "platform", "darwin")
    for key in ("F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10"):
        shortcut = tooltip_registry.get_tooltip_data(f"fkey_{key}").shortcut
        assert f"Fn+{key}" in shortcut, shortcut
