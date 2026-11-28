"""Snapshot of the main window menu bar.

Regression for #286: splitting ``MenusMixin._init_menu`` into one builder per menu must not
change any action, its order, shortcuts, menu role, object name or command registration.

The snapshot lives in ``tests/panels/data/menu_bar_snapshot.json``. When a menu change is
intentional, regenerate it with::

    ATB_UPDATE_MENU_SNAPSHOT=1 QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. \\
        conda run -n ATBCmder python -m pytest tests/panels/test_menu_bar_structure.py
"""
from __future__ import annotations

import json
import os
import sys
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QMenu

from tests._paths import TESTS_ROOT

SNAPSHOT_PATH = TESTS_ROOT / "panels" / "data" / "menu_bar_snapshot.json"

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin", reason="snapshot is recorded with the macOS-only menu entries"
)


def _describe_menu(menu: QMenu) -> list[dict]:
    items: list[dict] = []
    for act in menu.actions():
        if act.isSeparator():
            items.append({"separator": True})
            continue
        entry: dict = {
            "text": act.text(),
            "shortcuts": [s.toString() for s in act.shortcuts()],
            "role": act.menuRole().name,
            "object_name": act.objectName(),
            "checkable": act.isCheckable(),
            "visible": act.isVisible(),
        }
        sub = act.menu()
        if sub is not None:
            entry["submenu"] = _describe_menu(sub)
        items.append(entry)
    return items


def _snapshot(win) -> dict:
    menus = []
    for act in win.menuBar().actions():
        menu = act.menu()
        if menu is None:
            continue
        menus.append({
            "title": act.text(),
            "visible": act.isVisible(),
            "items": _describe_menu(menu),
        })

    commands: dict[str, list[str]] = {}
    for cmd_id, actions in win._cmd_actions.items():
        names = [a.text() for a in actions if not a.property("is_toolbar_action")]
        if names:
            commands[cmd_id] = names
    return {"menus": menus, "commands": dict(sorted(commands.items()))}


def _flatten(snapshot: dict) -> list[str]:
    """One line per action so a failing comparison names the exact entry that changed."""
    lines: list[str] = []

    def walk(prefix: str, items: list[dict]) -> None:
        for pos, item in enumerate(items):
            sub = item.get("submenu")
            fields = {k: v for k, v in item.items() if k != "submenu"}
            lines.append(f"{prefix}[{pos}] {json.dumps(fields, ensure_ascii=False)}")
            if sub is not None:
                walk(f"{prefix}[{pos}] > ", sub)

    for menu in snapshot["menus"]:
        lines.append(f"menu {menu['title']!r} visible={menu['visible']}")
        walk(f"{menu['title']} ", menu["items"])
    for cmd_id, texts in snapshot["commands"].items():
        lines.append(f"command {cmd_id} -> {texts}")
    return lines


@pytest.fixture
def main_win(qapp):
    from atbcmder.ui.main_window import MainWindow

    # Favorite tab sets and saved connections add per-user entries; keep only the static menus.
    with patch("atbcmder.core.config.Config.save"), \
            patch("atbcmder.core.favorite_tabs.FavoriteTabsManager.list_sets", return_value=[]), \
            patch("atbcmder.vfs.connection_manager.ConnectionManager.list_connections", return_value=[]):
        win = MainWindow()
        yield win
        win.close()


def test_menu_bar_matches_snapshot(main_win) -> None:
    current = _snapshot(main_win)
    if os.environ.get("ATB_UPDATE_MENU_SNAPSHOT"):
        SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT_PATH.write_text(json.dumps(current, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    assert _flatten(current) == _flatten(expected)

