"""macOS menu bar roles and the Edit menu.

Regression for #288: Preferences, About and Quit carry explicit menu roles so they land in
the app menu in every UI language, every other action opts out of Qt's text heuristic (which
had turned "Configuration of Favorite Tabs" into the app-menu Preferences item), and a real
Edit menu replaces the hidden dummy one.
"""
from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QLineEdit, QMenu, QPlainTextEdit

from atbcmder.core.favorite_tabs import FavoriteTabSet
from atbcmder.ui import main_window_menus
from tests._platform import macos_only

Role = QAction.MenuRole


@pytest.fixture
def main_win(qapp):
    from atbcmder.ui.main_window import MainWindow

    with patch("atbcmder.core.config.Config.save"), \
            patch("atbcmder.core.favorite_tabs.FavoriteTabsManager.list_sets", return_value=[]):
        win = MainWindow()
        yield win
        win.close()


def _all_menu_actions(menu: QMenu) -> list[QAction]:
    actions: list[QAction] = []
    for act in menu.actions():
        actions.append(act)
        if act.menu() is not None:
            actions += _all_menu_actions(act.menu())
    return actions


def _menubar_actions(win) -> list[QAction]:
    actions: list[QAction] = []
    for top in win.menuBar().actions():
        if top.menu() is not None:
            actions += _all_menu_actions(top.menu())
    return actions


def _only(win, cmd_id: str) -> QAction:
    (action,) = [a for a in win._cmd_actions[cmd_id] if not a.property("is_toolbar_action")]
    return action


def _edit_menu(win) -> QMenu:
    return win.menuBar().actions()[1].menu()


@macos_only("native macOS menu bar roles")
def test_app_menu_actions_have_explicit_roles(main_win) -> None:
    assert _only(main_win, "cm_Options").menuRole() == Role.PreferencesRole
    assert _only(main_win, "cm_About").menuRole() == Role.AboutRole
    assert _only(main_win, "cm_Exit").menuRole() == Role.QuitRole


@macos_only("native macOS menu bar roles")
def test_no_menu_action_relies_on_the_text_heuristic(main_win) -> None:
    heuristic = [a.text() for a in _menubar_actions(main_win) if a.menuRole() == Role.TextHeuristicRole]
    assert heuristic == []
    roles = {a.menuRole() for a in _menubar_actions(main_win)} - {Role.NoRole}
    assert roles == {Role.PreferencesRole, Role.AboutRole, Role.QuitRole}


def test_favorite_set_names_cannot_hijack_the_app_menu(main_win) -> None:
    """A set named "Settings" or "Quit" would otherwise be moved into the app menu."""
    sets = [FavoriteTabSet("Settings", [], []), FavoriteTabSet("Quit", [], [])]
    with patch("atbcmder.core.favorite_tabs.FavoriteTabsManager.list_sets", return_value=sets):
        main_win._build_favorites_menu()
    dynamic = [a for a in main_win._fav_menu.actions() if a.text() in ("Settings", "Quit")]
    assert len(dynamic) == 2
    assert all(a.menuRole() == Role.NoRole for a in dynamic)


@macos_only("native macOS menu bar roles")
def test_roles_survive_retranslation(main_win) -> None:
    from atbcmder.core import i18n

    try:
        i18n.change_language("zh_CN")
        assert _only(main_win, "cm_Options").menuRole() == Role.PreferencesRole
        assert main_win._act_config_options.menuRole() == Role.NoRole
        # macOS names the visible Tools entry "Settings..." like the app menu (#452).
        assert main_win._act_config_options.text() == i18n.tr("Settings...") != "Settings..."
        assert _only(main_win, "cm_Exit").menuRole() == Role.QuitRole
        # Read through the action: right after a live switch, menuBar().actions()[i].menu()
        # can return a stale PySide wrapper for the rebuilt menu.
        assert main_win._act_edit_undo.text() == i18n.tr("&Undo") != "&Undo"
    finally:
        i18n.change_language("en")


def test_quit_and_preferences_default_shortcuts(main_win) -> None:
    exit_keys = _only(main_win, "cm_Exit").shortcuts()
    # Cmd+Q on macOS; Linux moves Quit to Ctrl+Shift+Q (core.hotkeys Linux defaults).
    quit_key = "Ctrl+Shift+Q" if sys.platform.startswith("linux") else "Ctrl+Q"
    assert QKeySequence(quit_key) in exit_keys
    assert {QKeySequence(k) for k in ("F10", "Alt+F4", "Alt+X")} <= set(exit_keys)
    assert QKeySequence("Ctrl+,") in _only(main_win, "cm_Options").shortcuts()


@macos_only("native macOS menu bar roles")
def test_tools_menu_keeps_visible_settings_entry(main_win, monkeypatch) -> None:
    """Tools keeps a NoRole Settings entry alongside the macOS app-menu item (#452)."""
    tools_menu = next(
        a.menu() for a in main_win.menuBar().actions()
        if a.menu() is not None and a.text() == "Tools"
    )
    app_prefs = _only(main_win, "cm_Options")
    in_menu_prefs = [
        a for a in tools_menu.actions()
        if a.text() == "Settings..." and a.menuRole() == Role.NoRole
    ]
    assert in_menu_prefs == [main_win._act_config_options]
    entry = in_menu_prefs[0]
    assert entry.isVisible()
    assert entry.shortcuts() == []
    assert entry.toolTip() == app_prefs.toolTip()
    assert entry.statusTip() == app_prefs.statusTip()

    called = MagicMock()
    monkeypatch.setattr(main_win, "cmd_Options", called)
    main_win.menuBar().clear()
    main_win._init_menu()
    main_win._act_config_options.trigger()
    called.assert_called_once_with()


def test_edit_menu_is_real_and_follows_file(main_win) -> None:
    tops = [a for a in main_win.menuBar().actions() if a.menu() is not None]
    assert [a.text() for a in tops[:3]] == ["File", "Edit", "View"]
    assert all(a.isVisible() for a in tops)

    items = [a.text() for a in _edit_menu(main_win).actions() if not a.isSeparator()]
    assert items == ["&Undo", "Cu&t", "&Copy", "&Paste", "Select All"]
    assert _only(main_win, "cm_CutToClipboard").text() == "Cu&t"
    assert _only(main_win, "cm_CopyToClipboard").text() == "&Copy"
    assert _only(main_win, "cm_PasteFromClipboard").text() == "&Paste"
    assert QKeySequence("Ctrl+Z") in main_win._act_edit_undo.shortcuts()


def test_select_all_is_one_action_in_edit_and_mark(main_win) -> None:
    select_all = _only(main_win, "cm_MarkMarkAll")
    mark_menu = next(
        a.menu() for a in main_win.menuBar().actions() if a.menu() is not None and a.text() == "Mark"
    )
    assert select_all in _edit_menu(main_win).actions()
    assert select_all in mark_menu.actions()


def _focus(main_win, monkeypatch, widget) -> None:
    """Pretend ``widget`` has keyboard focus (offscreen windows never become active)."""
    monkeypatch.setattr(main_window_menus.QApplication, "focusWidget", staticmethod(lambda: widget))
    main_win._update_edit_menu_state()


def _edit_states(main_win) -> dict[str, bool]:
    return {
        "undo": main_win._act_edit_undo.isEnabled(),
        "cut": main_win._act_edit_cut.isEnabled(),
        "copy": main_win._act_edit_copy.isEnabled(),
        "paste": main_win._act_edit_paste.isEnabled(),
        "select_all": main_win._act_select_all.isEnabled(),
    }


@pytest.mark.parametrize(
    ("cmd_id", "handler"),
    [
        ("cm_CutToClipboard", "cmd_CutToClipboard"),
        ("cm_CopyToClipboard", "cmd_CopyToClipboard"),
        ("cm_PasteFromClipboard", "cmd_PasteFromClipboard"),
    ],
)
def test_edit_items_run_file_commands_from_the_file_list(main_win, monkeypatch, cmd_id, handler) -> None:
    called = MagicMock()
    monkeypatch.setattr(main_win, handler, called)
    # Rebuild so the menu lambdas resolve the patched handler.
    main_win.menuBar().clear()
    main_win._init_menu()
    _focus(main_win, monkeypatch, main_win.left_panel.current_view())
    assert _edit_states(main_win) == {"undo": False, "cut": True, "copy": True, "paste": True, "select_all": True}
    _only(main_win, cmd_id).trigger()
    called.assert_called_once_with()


def test_edit_items_stay_out_of_widgets_with_their_own_keys(main_win, monkeypatch) -> None:
    """Quick View tables and other windows keep Cmd+C/X/V/Z: the items are disabled there.

    On macOS an enabled menu item fires on its key equivalent before such a widget
    sees the key, which would copy files instead of the table selection.
    """
    from PySide6.QtWidgets import QTableView

    table = QTableView()
    _focus(main_win, monkeypatch, table)
    assert _edit_states(main_win) == {"undo": False, "cut": False, "copy": False, "paste": False, "select_all": True}
    _focus(main_win, monkeypatch, None)
    assert _edit_states(main_win)["copy"] is False


def test_edit_items_act_on_the_focused_text_field(main_win, monkeypatch, qapp) -> None:
    field = QLineEdit("hello world")
    field.selectAll()
    _focus(main_win, monkeypatch, field)
    assert all(_edit_states(main_win).values())
    file_copy = MagicMock()
    monkeypatch.setattr(main_win, "cmd_CopyToClipboard", file_copy)
    qapp.clipboard().setText("")

    _only(main_win, "cm_CopyToClipboard").trigger()
    assert qapp.clipboard().text() == "hello world"
    file_copy.assert_not_called()

    _only(main_win, "cm_CutToClipboard").trigger()
    assert field.text() == ""
    main_win._act_edit_undo.trigger()
    assert field.text() == "hello world"

    field.deselect()
    _only(main_win, "cm_MarkMarkAll").trigger()
    assert field.selectedText() == "hello world"


def test_read_only_text_only_takes_copy_and_select_all(main_win, monkeypatch) -> None:
    viewer = QPlainTextEdit("log line")
    viewer.setReadOnly(True)
    _focus(main_win, monkeypatch, viewer)
    assert _edit_states(main_win) == {"undo": False, "cut": False, "copy": True, "paste": False, "select_all": True}


def test_edit_state_follows_focus_changes(main_win, monkeypatch, qapp) -> None:
    field = QLineEdit("x")
    monkeypatch.setattr(main_window_menus.QApplication, "focusWidget", staticmethod(lambda: field))
    qapp.focusChanged.emit(None, field)
    assert main_win._act_edit_paste.isEnabled()
    monkeypatch.setattr(main_window_menus.QApplication, "focusWidget", staticmethod(lambda: None))
    qapp.focusChanged.emit(field, None)
    assert not main_win._act_edit_paste.isEnabled()


def test_menu_bar_shortcuts_survive_startup(main_win) -> None:
    """Startup clears stray QAction shortcuts; menu bar actions keep theirs, as after a rebuild."""
    assert main_win._act_edit_undo.shortcuts() == [QKeySequence("Ctrl+Z")]
    spotlight = [a for a in _menubar_actions(main_win) if a.text() == "Spotlight Search..."]
    for act in spotlight:  # only built on macOS with the native APIs available
        assert act.shortcuts() == [QKeySequence("Ctrl+Shift+F")]
