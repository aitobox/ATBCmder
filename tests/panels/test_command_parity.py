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


def test_show_drive_buttons_toggles_the_drive_bar(main_win: MainWindow) -> None:
    main_win._cfg.set("ui", "drive_bar_visible", True)
    main_win.command_registry.execute("cm_ShowDriveButtons")
    assert main_win._cfg.get("ui", "drive_bar_visible") is False
    for panel in (main_win.left_panel, main_win.right_panel):
        if panel._header_theme != "stylish":
            assert panel.drive_container.isHidden()
    main_win.command_registry.execute("cm_ShowDriveButtons")
    assert main_win._cfg.get("ui", "drive_bar_visible") is True


def test_remove_irrelevant_hotlist_entries_after_confirmation(main_win: MainWindow, tmp_path: Path) -> None:
    from PySide6.QtWidgets import QMessageBox

    from atbcmder.core.hotlist_config import HotlistConfig

    kept = {"name": "kept", "path": str(tmp_path)}
    gone = {"name": "gone", "path": str(tmp_path / "missing")}
    cfg = HotlistConfig()
    cfg.set("hotlist", "items", [kept, gone])
    target = "atbcmder.ui.main_window_navigation.QMessageBox.question"
    with patch(target, return_value=QMessageBox.StandardButton.No):
        main_win.command_registry.execute("cm_OptionsDirectoryHotlist_RemoveIrrelevant")
    assert len(cfg.get("hotlist", "items")) == 2
    with patch(target, return_value=QMessageBox.StandardButton.Yes) as question:
        main_win.command_registry.execute("cm_OptionsDirectoryHotlist_RemoveIrrelevant")
    assert "gone" in question.call_args.args[2]
    assert [i["name"] for i in cfg.get("hotlist", "items")] == ["kept"]


def test_remove_irrelevant_reports_a_clean_hotlist(main_win: MainWindow, tmp_path: Path) -> None:
    from atbcmder.core.hotlist_config import HotlistConfig

    HotlistConfig().set("hotlist", "items", [{"name": "here", "path": str(tmp_path)}])
    with (
        patch("atbcmder.ui.main_window_navigation.QMessageBox.information") as info,
        patch("atbcmder.ui.main_window_navigation.QMessageBox.question") as question,
    ):
        main_win.command_registry.execute("cm_OptionsDirectoryHotlist_RemoveIrrelevant")
    info.assert_called_once()
    question.assert_not_called()


def test_go_to_next_and_previous_drive_cycle_local_drives(main_win: MainWindow) -> None:
    combo = main_win.active_panel.drive_combo
    combo.blockSignals(True)
    combo.clear()
    combo.addItem("Macintosh HD", "/")
    combo.addItem("server", "vfs://sftp://host/")
    combo.addItem("Home", "/Users")
    combo.addItem("USB", "/Volumes/USB")
    combo.setCurrentIndex(0)
    combo.blockSignals(False)
    opened: list[int] = []
    with patch.object(MainWindow, "cmd_OpenDriveByIndex", lambda self, i: (opened.append(i), combo.setCurrentIndex(i))):
        main_win.command_registry.execute("cm_GoToNextDrive")
        main_win.command_registry.execute("cm_GoToNextDrive")
        main_win.command_registry.execute("cm_GoToNextDrive")
        main_win.command_registry.execute("cm_GoToPrevDrive")
    assert opened == [2, 3, 0, 3]


def test_maximize_panel_toggles_and_restores_the_split(main_win: MainWindow) -> None:
    calls: list[int] = []
    with (
        patch.object(MainWindow, "cmd_PanelsSplitterPerPos", lambda self, pct=50: calls.append(pct)),
        patch.object(MainWindow, "_current_panel_ratio", lambda self: 0.4),
    ):
        main_win._set_active_panel(main_win.right_panel)
        main_win.command_registry.execute("cm_MaximizePanel")
        main_win.command_registry.execute("cm_MaximizePanel")
        main_win._set_active_panel(main_win.left_panel)
        main_win.command_registry.execute("cm_MaximizePanel")
    assert calls == [5, 40, 95]


def test_move_no_confirm_starts_a_move_to_the_opposite_panel(main_win: MainWindow, tmp_path: Path) -> None:
    src = tmp_path / "left" / "a.txt"
    src.write_text("a")
    with (
        patch.object(MainWindow, "_get_selected_or_current_paths", return_value=[str(src)]),
        patch.object(MainWindow, "_start_copy_move_worker") as start,
        patch("atbcmder.core.transfer_dispatcher.TransferDispatcher.create_worker") as create,
    ):
        main_win.command_registry.execute("cm_MoveNoConfirm")
    assert create.call_args.args[:2] == ([str(src)], str(tmp_path / "right"))
    assert create.call_args.kwargs["move"] is True
    start.assert_called_once()


def test_move_no_confirm_refuses_the_same_folder(main_win: MainWindow, tmp_path: Path) -> None:
    src = tmp_path / "right" / "a.txt"
    src.write_text("a")
    with (
        patch.object(MainWindow, "_get_selected_or_current_paths", return_value=[str(src)]),
        patch.object(MainWindow, "_start_copy_move_worker") as start,
        patch("atbcmder.ui.main_window.QMessageBox.warning") as warning,
    ):
        main_win.command_registry.execute("cm_MoveNoConfirm")
    start.assert_not_called()
    warning.assert_called_once()


def test_sort_descending_sorts_the_current_column_descending(main_win: MainWindow) -> None:
    from PySide6.QtCore import Qt

    model = main_win.active_panel.current_model()
    with patch.object(MainWindow, "_apply_panel_sort") as apply_sort:
        main_win.command_registry.execute("cm_SortDescending")
    apply_sort.assert_called_once_with(main_win.active_panel, model._sort_col, Qt.SortOrder.DescendingOrder)


def test_sort_toggles_flip_their_settings(main_win: MainWindow) -> None:
    cfg = main_win._cfg
    cfg.set("view", "sort_case_sensitive", False)
    cfg.set("view", "sort_folder_mode", "folders_first")
    with patch.object(MainWindow, "_resort_all_tabs") as resort:
        main_win.command_registry.execute("cm_SortCaseSensitive")
        main_win.command_registry.execute("cm_SortFolderFirst")
        assert cfg.get("view", "sort_case_sensitive") is True
        assert cfg.get("view", "sort_folder_mode") == "mixed"
        main_win.command_registry.execute("cm_SortCaseSensitive")
        main_win.command_registry.execute("cm_SortFolderFirst")
    assert cfg.get("view", "sort_case_sensitive") is False
    assert cfg.get("view", "sort_folder_mode") == "folders_first"
    assert resort.call_count == 4
