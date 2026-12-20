"""Menu bar restructure to the standard macOS order (issue #452).

``menu_bar_snapshot_before_452.json`` is a copy of the macOS snapshot taken
before the change, and ``menu_bar_snapshot_before_452_linux.json`` the same on
Linux. Every command those menus offered must still be reachable.
"""
from __future__ import annotations

import json
import sys
from unittest.mock import patch

import pytest
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMainWindow

from tests._paths import TESTS_ROOT

DATA = TESTS_ROOT / "panels" / "data"
BEFORE = DATA / ("menu_bar_snapshot_before_452.json" if sys.platform == "darwin"
                 else "menu_bar_snapshot_before_452_linux.json")
NEW_ORDER = ["File", "Edit", "View", "Go", "Mark", "Tools", "Network", "Tabs", "Window", "Help"]
# Their pages are in Settings; the commands stay bound to window-level actions.
MOVED_TO_SETTINGS = {"cm_ConfigDirHotList", "cm_FileAssoc", "cm_ConfigFolderTabs", "cm_ConfigArchivers"}


@pytest.fixture
def main_win(qapp):
    from atbcmder.ui.main_window import MainWindow

    with patch("atbcmder.core.config.Config.save"), \
            patch("atbcmder.core.favorite_tabs.FavoriteTabsManager.list_sets", return_value=[]), \
            patch("atbcmder.vfs.connection_manager.ConnectionManager.list_connections", return_value=[]):
        win = MainWindow()
        yield win
        win.close()


def _menu_actions(win) -> set[QAction]:
    seen: set[QAction] = set()

    def walk(menu):
        for act in menu.actions():
            seen.add(act)
            if act.menu() is not None:
                walk(act.menu())

    for top in win.menuBar().actions():
        if top.menu() is not None:
            walk(top.menu())
    return seen


def test_menus_follow_standard_macos_order(main_win) -> None:
    titles = [a.text() for a in main_win.menuBar().actions() if a.menu() is not None]
    assert titles == NEW_ORDER


def test_every_command_from_the_old_menu_bar_is_still_reachable(main_win) -> None:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))["commands"]
    in_menus = _menu_actions(main_win)
    window_actions = set(main_win.actions())
    missing = []
    for cmd_id in before:
        actions = [a for a in main_win._cmd_actions.get(cmd_id, []) if not a.property("is_toolbar_action")]
        if not actions:
            missing.append(f"{cmd_id}: no action")
            continue
        if cmd_id in MOVED_TO_SETTINGS:
            if not any(a in window_actions for a in actions):
                missing.append(f"{cmd_id}: not bound to the window")
        elif not any(a in in_menus for a in actions):
            missing.append(f"{cmd_id}: not in any menu")
    assert missing == []


def test_shortcuts_are_unambiguous(main_win) -> None:
    owners: dict[str, set[int]] = {}
    for act in _menu_actions(main_win) | set(main_win.actions()):
        if not act.isVisible() or act.menu() is not None:
            continue
        for seq in act.shortcuts():
            owners.setdefault(seq.toString(), set()).add(id(act))
    assert {k: v for k, v in owners.items() if len(v) > 1} == {}


def test_moved_settings_commands_still_run(main_win, monkeypatch) -> None:
    called = []
    monkeypatch.setattr(main_win, "cmd_FileAssoc", lambda: called.append("assoc"))
    main_win.menuBar().clear()
    main_win._init_menu()
    main_win._cmd_actions["cm_FileAssoc"][0].trigger()
    assert called == ["assoc"]


def test_show_hide_items_name_the_action(main_win) -> None:
    act = main_win._cmd_actions["cm_VisButtonbar"][0]
    assert not act.isCheckable()
    main_win._sync_cmd_actions_checked("cm_VisButtonbar", True)
    assert act.text().replace("&", "") == "Hide Toolbar"
    main_win._sync_cmd_actions_checked("cm_VisButtonbar", False)
    assert act.text().replace("&", "") == "Show Toolbar"
    hidden = main_win._cmd_actions["cm_ShowHiddenFiles"][0]
    main_win._sync_cmd_actions_checked("cm_ShowHiddenFiles", True)
    assert hidden.text().replace("&", "") == "Hide Hidden Files"


def test_show_hide_item_toggles_through_its_handler(main_win, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(main_win, "cmd_VisKeyButtons", lambda checked=None: calls.append(checked))
    main_win.menuBar().clear()
    main_win._init_menu()
    main_win._cmd_actions["cm_VisKeyButtons"][0].trigger()
    assert calls == [None]


def test_favorites_is_a_submenu_of_tabs(main_win) -> None:
    tabs = next(a.menu() for a in main_win.menuBar().actions() if a.text() == "Tabs")
    assert main_win._fav_menu in [a.menu() for a in tabs.actions()]


def test_window_menu_lists_open_viewers_and_editors(main_win, qtbot) -> None:
    viewer = QMainWindow()
    viewer.setWindowTitle("notes.txt - Viewer")
    viewer.setProperty("atbToolWindow", True)
    qtbot.addWidget(viewer)
    viewer.show()
    main_win._rebuild_window_menu()
    texts = [a.text() for a in main_win.window_menu.actions()]
    assert texts[:2] == ["Minimize", "Zoom"]
    assert "notes.txt - Viewer" in texts
    viewer.close()
    main_win._rebuild_window_menu()
    texts = [a.text() for a in main_win.window_menu.actions()]
    assert "(No open viewers or editors)" in texts


def test_tutorial_still_finds_the_view_menu(main_win) -> None:
    from atbcmder.ui.tutorial.tutorial_engine import TutorialEngine
    engine = TutorialEngine.__new__(TutorialEngine)
    engine._main_window = main_win
    target = engine._resolve_target_widget("menu_view") if hasattr(engine, "_resolve_target_widget") else None
    view_menu = next(a.menu() for a in main_win.menuBar().actions() if a.text() == "View")
    assert main_win.show_menu is view_menu
    if target is not None:
        assert target is view_menu
