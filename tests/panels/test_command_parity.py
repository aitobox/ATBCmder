"""Former stub commands: aliases, won't-port removals and categories (Epic #318)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from atbcmder.core.cmd_registry import get_registry, reset_registry
from atbcmder.core.commands import register_all
from atbcmder.core.commands.command_aliases import COMMAND_ALIASES, OPTIONS_PAGE_ALIASES, WONT_PORT
from atbcmder.core.session_manager import SessionManager
from atbcmder.ui.main_window import MainWindow


@pytest.fixture
def main_win(qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A MainWindow with both panels on empty temp directories."""
    left_dir = tmp_path / "left"
    right_dir = tmp_path / "right"
    left_dir.mkdir()
    right_dir.mkdir()
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    monkeypatch.setattr(SessionManager, "load", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_check_for_updates_on_startup", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_update_global_hotkey_status", lambda *a, **kw: None)
    reset_registry()
    win = MainWindow()
    qtbot.addWidget(win)
    win._skip_app_quit = True
    win.left_panel.current_model().navigate_to(str(left_dir))
    win.right_panel.current_model().navigate_to(str(right_dir))
    qtbot.waitUntil(lambda: not win.left_panel.current_model().is_loading, timeout=5000)
    qtbot.waitUntil(lambda: not win.right_panel.current_model().is_loading, timeout=5000)
    win._set_active_panel(win.left_panel)
    try:
        yield win
    finally:
        for panel in (win.left_panel, win.right_panel):
            for tab in panel.tabs:
                tab.model.shutdown()
        if hasattr(win, "_atbsys_bridge"):
            win._atbsys_bridge.stop_status_watch()
        win.close()
        reset_registry()


def test_triage_tables_do_not_overlap() -> None:
    aliases = set(COMMAND_ALIASES) | set(OPTIONS_PAGE_ALIASES)
    assert aliases.isdisjoint(WONT_PORT)
    assert all(reason.strip() for reason in WONT_PORT.values())
    assert not set(COMMAND_ALIASES.values()) & set(WONT_PORT)


def test_wont_port_ids_are_not_registered() -> None:
    reset_registry()
    register_all()
    reg = get_registry()
    assert [cmd for cmd in WONT_PORT if reg.is_registered(cmd)] == []


def test_no_command_is_left_in_misc(main_win: MainWindow) -> None:
    infos = main_win.command_registry._commands.values()
    assert sorted(i.id for i in infos if i.status == "stub" and i.category == "Misc") == []


def test_every_alias_runs_its_target(main_win: MainWindow) -> None:
    reg = main_win.command_registry
    for alias, target in COMMAND_ALIASES.items():
        alias_info = reg.get_info(alias)
        target_info = reg.get_info(target)
        assert alias_info is not None and alias_info.status == "implemented", alias
        assert alias_info.handler is target_info.handler, alias
        if target_info.description:
            assert alias_info.description == target_info.description, alias


def test_alias_dispatches_to_target_method(main_win: MainWindow) -> None:
    with patch.object(MainWindow, "cmd_MultiRename") as multi_rename:
        main_win.command_registry.execute("cm_GroupRename")
    multi_rename.assert_called_once()


@pytest.mark.parametrize(("alias", "page"), sorted(OPTIONS_PAGE_ALIASES.items(), key=lambda kv: kv[0]))
def test_options_page_alias_opens_its_page(main_win: MainWindow, alias: str, page: str | None) -> None:
    assert main_win.command_registry.get_info(alias).status == "implemented"
    with patch.object(MainWindow, "cmd_Options") as options:
        main_win.command_registry.execute(alias)
    if page is None:
        options.assert_called_once_with()
    else:
        options.assert_called_once_with(page)


def test_options_page_aliases_name_real_pages(qtbot) -> None:
    from atbcmder.ui.options.options_dialog import OptionsDialog

    dlg = OptionsDialog()
    qtbot.addWidget(dlg)
    titles = {dlg.stacked_widget.widget(i).page_title for i in range(dlg.stacked_widget.count())}
    assert {page for page in OPTIONS_PAGE_ALIASES.values() if page} <= titles


def test_zoom_reset_restores_default_font_size(main_win: MainWindow) -> None:
    main_win._cfg.set("ui", "font_size", 20)
    main_win.command_registry.execute("cm_ZoomReset")
    assert main_win._cfg.get("ui", "font_size") == 14
    assert main_win.command_registry.get_info("cm_ZoomReset").status == "implemented"
