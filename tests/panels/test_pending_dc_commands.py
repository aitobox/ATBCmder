"""Double Commander commands implemented after the stub triage (Epic #318 follow-ups #347-#352)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt

from atbcmder.core.cmd_registry import reset_registry
from atbcmder.core.command_params import bool_value, param_value
from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.session_manager import SessionManager
from atbcmder.ui.main_window import MainWindow
from tests._platform import pretend_platform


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


def _assert_implemented(win: MainWindow, *cmd_ids: str) -> None:
    for cmd_id in cmd_ids:
        info = win.command_registry.get_info(cmd_id)
        assert info is not None and info.status == "implemented", cmd_id
        assert info.description, cmd_id


def _wait_loaded(qtbot, model: FileSystemModel) -> None:
    qtbot.waitUntil(lambda: not model.is_loading, timeout=10000)
    qtbot.wait(50)


def _focus_path(win: MainWindow, path: str) -> None:
    model = win.active_panel.current_model()
    row = next(i for i, e in enumerate(model.entries) if e.path == path)
    view = win.active_panel.current_view()
    view.setCurrentIndex(model.index(row, 0))


# --- #347 Mark and Sort -------------------------------------------------------------------


def test_command_params_follow_dc_syntax() -> None:
    params = ("panel=left", "column=size", "flag=")
    assert param_value(params, "panel") == "left"
    assert param_value(params, "flag") == ""
    assert param_value(params, "order") is None
    assert [bool_value(v) for v in ("On", "yes", "1", "FALSE", "off", "0", "maybe", None)] == [
        True, True, True, False, False, False, None, None,
    ]


def test_mark_and_unmark_current_path_select_files_of_one_folder(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    root = tmp_path / "left"
    for sub in ("a", "b"):
        (root / sub).mkdir()
        (root / sub / "one.txt").write_text("1")
        (root / sub / "two.txt").write_text("2")
    (root / "a" / "nested").mkdir()
    model = main_win.active_panel.current_model()
    model.set_flat_view(True)
    _wait_loaded(qtbot, model)
    _focus_path(main_win, str(root / "a" / "one.txt"))

    main_win.command_registry.execute("cm_MarkCurrentPath")
    selected = {e.path for e in model.selected_entries()}
    assert selected == {str(root / "a" / "one.txt"), str(root / "a" / "two.txt")}

    main_win.command_registry.execute("cm_UnmarkCurrentPath")
    assert model.selected_entries() == []
    _assert_implemented(main_win, "cm_MarkCurrentPath", "cm_UnmarkCurrentPath")


def test_mark_current_path_ignores_parent_entry(main_win: MainWindow) -> None:
    model = main_win.active_panel.current_model()
    main_win.active_panel.current_view().setCurrentIndex(model.index(0, 0))
    with patch.object(FileSystemModel, "select_files_in_dir") as select:
        main_win.command_registry.execute("cm_MarkCurrentPath")
    assert model.entry_at(0).name == ".."
    select.assert_not_called()


def test_universal_single_direct_sort_defaults_to_active_panel_by_name(main_win: MainWindow) -> None:
    with patch.object(MainWindow, "_apply_panel_sort") as apply_sort:
        main_win.command_registry.execute("cm_UniversalSingleDirectSort")
    apply_sort.assert_called_once_with(main_win.left_panel, 0, Qt.SortOrder.AscendingOrder)
    _assert_implemented(main_win, "cm_UniversalSingleDirectSort", "cm_SetSortMode")


@pytest.mark.parametrize(
    ("params", "panel_name", "column", "order"),
    [
        (("panel=inactive", "column=ext"), "right_panel", 1, Qt.SortOrder.AscendingOrder),
        (("panel=right", "column=size", "order=descending"), "right_panel", 2, Qt.SortOrder.DescendingOrder),
        (("panel=left", "column=datetime"), "left_panel", 3, Qt.SortOrder.AscendingOrder),
        (("panel=bogus", "column=bogus", "order=bogus"), "left_panel", 0, Qt.SortOrder.AscendingOrder),
    ],
)
def test_universal_single_direct_sort_parameters(
    main_win: MainWindow, params: tuple[str, ...], panel_name: str, column: int, order: Qt.SortOrder
) -> None:
    with patch.object(MainWindow, "_apply_panel_sort") as apply_sort:
        main_win.command_registry.execute("cm_UniversalSingleDirectSort", *params)
    apply_sort.assert_called_once_with(getattr(main_win, panel_name), column, order)


def test_set_sort_mode_maps_dc_values_to_settings(main_win: MainWindow) -> None:
    cfg = main_win._cfg
    cfg.set("view", "sort_case_sensitive", False)
    cfg.set("view", "new_files_position", "sorted")
    with patch.object(MainWindow, "_resort_all_tabs") as resort:
        main_win.command_registry.execute(
            "cm_SetSortMode",
            "casesensitivity=charvalue", "foldermode=likefile", "natural=on", "special=1",
            "newfiles=bottom", "updatedfiles=sameasnewfiles",
        )
    assert cfg.get("view", "sort_case_sensitive") is True
    assert cfg.get("view", "sort_folder_mode") == "mixed"
    assert cfg.get("view", "sort_natural") is True
    assert cfg.get("view", "sort_special") is True
    assert cfg.get("view", "new_files_position") == "bottom"
    assert cfg.get("view", "updated_files_position") == "bottom"
    resort.assert_called_once()

    with patch.object(MainWindow, "_resort_all_tabs"):
        main_win.command_registry.execute(
            "cm_SetSortMode", "casesensitivity=locale", "foldermode=nameshowfirst", "natural=no",
            "newfiles=topafterdirectories", "updatedfiles=nochange", "special=perhaps",
        )
    assert cfg.get("view", "sort_case_sensitive") is False
    assert cfg.get("view", "sort_folder_mode") == "folders_first"
    assert cfg.get("view", "sort_natural") is False
    assert cfg.get("view", "sort_special") is True
    assert cfg.get("view", "new_files_position") == "top"
    assert cfg.get("view", "updated_files_position") == "no_change"


# --- #348 File and Panel ------------------------------------------------------------------


def test_file_and_panel_commands_are_implemented(main_win: MainWindow) -> None:
    _assert_implemented(
        main_win,
        "cm_SaveFileDetailsToFile", "cm_CopyNetNamesToClip", "cm_OpenArchive", "cm_RenameNoAsk",
        "cm_TransferLeft", "cm_TransferRight", "cm_SyncChangeDir", "cm_FocusTreeView",
        "cm_SwitchIgnoreList", "cm_OptionsIgnoreList",
    )


def test_rename_no_ask_moves_without_dialog(main_win: MainWindow) -> None:
    with patch.object(MainWindow, "cmd_MoveNoConfirm") as move:
        main_win.command_registry.execute("cm_RenameNoAsk")
    move.assert_called_once()


def test_options_ignore_list_opens_its_page(main_win: MainWindow) -> None:
    with patch.object(MainWindow, "cmd_Options") as options:
        main_win.command_registry.execute("cm_OptionsIgnoreList")
    options.assert_called_once_with("Ignore List")


def test_save_file_details_writes_the_clipboard_lines(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    (tmp_path / "left" / "a.txt").write_text("abc")
    model = main_win.active_panel.current_model()
    model.refresh()
    _wait_loaded(qtbot, model)
    _focus_path(main_win, str(tmp_path / "left" / "a.txt"))
    out = tmp_path / "details.txt"
    main_win.command_registry.execute("cm_SaveFileDetailsToFile", str(out))
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines == main_win._file_details_lines()
    assert lines[0].startswith("a.txt\t")


def test_save_file_details_reports_write_errors(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    (tmp_path / "left" / "a.txt").write_text("abc")
    model = main_win.active_panel.current_model()
    model.refresh()
    _wait_loaded(qtbot, model)
    _focus_path(main_win, str(tmp_path / "left" / "a.txt"))
    with patch("atbcmder.ui.main_window_app_commands.QMessageBox.critical") as critical:
        main_win.command_registry.execute("cm_SaveFileDetailsToFile", str(tmp_path / "missing" / "x.txt"))
    critical.assert_called_once()


def test_network_names_for_mounted_shares() -> None:
    from atbcmder.core.net_names import network_name

    mounts = {
        "/Volumes/Projects/a b.txt": ("smbfs", "/Volumes/Projects", "//alice;WG@nas.local/Projects"),
        "/Volumes/export/x": ("nfs", "/Volumes/export", "nas:/srv/export"),
        "/Volumes/dav/f.txt": ("webdav", "/Volumes/dav", "https://dav.example.com/files/"),
        "/Users/me/local.txt": ("apfs", "/System/Volumes/Data", "/dev/disk3s5"),
    }
    lookup = mounts.get
    assert network_name("/Volumes/Projects/a b.txt", lookup) == "smb://nas.local/Projects/a%20b.txt"
    assert network_name("/Volumes/export/x", lookup) == "nfs://nas/srv/export/x"
    assert network_name("/Volumes/dav/f.txt", lookup) == "https://dav.example.com/files/f.txt"
    assert network_name("/Users/me/local.txt", lookup) is None
    assert network_name("vfs://sftp://host/home/a.txt", lookup) == "sftp://host/home/a.txt"
    assert network_name("vfs:///Users/me/a.zip/inner.txt", lookup) is None


def test_network_names_look_each_folder_up_once() -> None:
    from atbcmder.core.net_names import network_names

    calls: list[str] = []

    def lookup(path: str):
        calls.append(path)
        return ("smbfs", "/Volumes/S", "//nas/S")

    names = network_names(["/Volumes/S/a.txt", "/Volumes/S/b.txt", "/Volumes/S/sub/c.txt"], lookup)
    assert names == ["smb://nas/S/a.txt", "smb://nas/S/b.txt", "smb://nas/S/sub/c.txt"]
    assert len(calls) == 2


def test_copy_net_names_copies_only_network_files(main_win: MainWindow) -> None:
    from PySide6.QtWidgets import QApplication

    QApplication.clipboard().setText("before")
    with (
        patch.object(MainWindow, "_get_selected_or_current_paths", return_value=["/tmp/local.txt"]),
        patch.object(MainWindow, "_show_panel_message") as message,
    ):
        main_win.command_registry.execute("cm_CopyNetNamesToClip")
    assert QApplication.clipboard().text() == "before"
    message.assert_called_once()

    with patch.object(
        MainWindow, "_get_selected_or_current_paths", return_value=["vfs://sftp://host/a.txt", "/tmp/local.txt"]
    ):
        main_win.command_registry.execute("cm_CopyNetNamesToClip")
    assert QApplication.clipboard().text() == "sftp://host/a.txt"


def test_open_archive_enters_folders_and_opens_archives(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    import zipfile

    left = tmp_path / "left"
    (left / "sub").mkdir()
    with zipfile.ZipFile(left / "pack.dat.zip", "w") as zf:
        zf.writestr("inner.txt", "x")
    (left / "plain.txt").write_text("x")
    model = main_win.active_panel.current_model()
    model.refresh()
    _wait_loaded(qtbot, model)

    with patch.object(FileSystemModel, "navigate_to") as navigate:
        _focus_path(main_win, str(left / "sub"))
        main_win.command_registry.execute("cm_OpenArchive")
        _focus_path(main_win, str(left / "pack.dat.zip"))
        main_win.command_registry.execute("cm_OpenArchive")
        with patch.object(MainWindow, "_show_panel_message") as message:
            _focus_path(main_win, str(left / "plain.txt"))
            main_win.command_registry.execute("cm_OpenArchive")
    assert [c.args[0] for c in navigate.call_args_list] == [str(left / "sub"), f"vfs://{left / 'pack.dat.zip'}/"]
    message.assert_called_once()


def test_transfer_left_and_right(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    left, right = tmp_path / "left", tmp_path / "right"
    (left / "sub").mkdir()
    model = main_win.left_panel.current_model()
    model.refresh()
    _wait_loaded(qtbot, model)
    _focus_path(main_win, str(left / "sub"))

    # Active left panel: the folder under the cursor opens on the right.
    main_win.command_registry.execute("cm_TransferRight")
    qtbot.waitUntil(lambda: main_win.right_panel.current_model().current_path == str(left / "sub"), timeout=5000)

    # The inactive right panel is the source: the left panel opens its folder.
    main_win.right_panel.current_model().navigate_to(str(right))
    qtbot.waitUntil(lambda: main_win.right_panel.current_model().current_path == str(right), timeout=5000)
    main_win.command_registry.execute("cm_TransferLeft")
    qtbot.waitUntil(lambda: main_win.left_panel.current_model().current_path == str(right), timeout=5000)


def test_sync_change_dir_mirrors_subfolders_and_parent(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    left, right = tmp_path / "left", tmp_path / "right"
    for root in (left, right):
        (root / "src" / "core").mkdir(parents=True)
    lm, rm = main_win.left_panel.current_model(), main_win.right_panel.current_model()

    main_win.command_registry.execute("cm_SyncChangeDir")
    assert main_win._sync_change_dir_path == str(left)

    lm.navigate_to(str(left / "src"))
    qtbot.waitUntil(lambda: rm.current_path == str(right / "src"), timeout=5000)
    lm.navigate_to(str(left / "src" / "core"))
    qtbot.waitUntil(lambda: rm.current_path == str(right / "src" / "core"), timeout=5000)
    lm.navigate_to(str(left / "src"))
    qtbot.waitUntil(lambda: rm.current_path == str(right / "src"), timeout=5000)

    # A jump elsewhere breaks the link, as in DC.
    lm.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: main_win._sync_change_dir_path == "", timeout=5000)
    assert rm.current_path == str(right / "src")


def test_sync_change_dir_stops_when_the_other_side_has_no_such_folder(
    main_win: MainWindow, qtbot, tmp_path: Path
) -> None:
    (tmp_path / "left" / "only_left").mkdir()
    lm, rm = main_win.left_panel.current_model(), main_win.right_panel.current_model()
    main_win.command_registry.execute("cm_SyncChangeDir")
    lm.navigate_to(str(tmp_path / "left" / "only_left"))
    qtbot.waitUntil(lambda: main_win._sync_change_dir_path == "", timeout=5000)
    assert rm.current_path == str(tmp_path / "right")
    main_win.command_registry.execute("cm_SyncChangeDir")
    main_win.command_registry.execute("cm_SyncChangeDir")
    assert main_win._sync_change_dir_path == ""


def test_focus_tree_view_toggles_between_tree_and_files(main_win: MainWindow, qtbot) -> None:
    main_win.show()
    qtbot.waitExposed(main_win)
    tab = main_win.active_panel.current_tab()
    with patch.object(MainWindow, "_show_panel_message") as message:
        main_win.command_registry.execute("cm_FocusTreeView")
    message.assert_called_once()

    tab.set_tree_mode("split")
    tab.view.setFocus()
    main_win.command_registry.execute("cm_FocusTreeView")
    qtbot.waitUntil(lambda: tab.tree_view.hasFocus(), timeout=2000)
    main_win.command_registry.execute("cm_FocusTreeView")
    qtbot.waitUntil(lambda: tab.view.hasFocus(), timeout=2000)


def test_ignore_list_masks_follow_dc_rules(tmp_path: Path) -> None:
    from atbcmder.core import ignore_list

    masks = ignore_list._compile(["*.TMP", "build/", "/secret/plan.txt", ".DS_Store;Thumbs.db"])
    assert ignore_list.is_ignored("a.tmp", "/x/a.tmp", False, masks)
    assert ignore_list.is_ignored("build", "/x/build", True, masks)
    assert not ignore_list.is_ignored("build", "/x/build", False, masks)
    assert ignore_list.is_ignored("plan.txt", "/secret/plan.txt", False, masks)
    assert not ignore_list.is_ignored("plan.txt", "/other/plan.txt", False, masks)
    assert ignore_list.is_ignored("Thumbs.db", "/x/Thumbs.db", False, masks)
    assert not ignore_list.is_ignored("..", "/x", True, masks)


def test_switch_ignore_list_hides_matching_files(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    from atbcmder.core import ignore_list

    left = tmp_path / "left"
    (left / "keep.txt").write_text("k")
    (left / "drop.tmp").write_text("d")
    list_path = tmp_path / "ignore.txt"
    ignore_list.write_masks(list_path, ["*.tmp"])
    cfg = main_win._cfg
    cfg.set(ignore_list.SECTION, "file", str(list_path))
    cfg.set(ignore_list.SECTION, "enabled", False)
    model = main_win.left_panel.current_model()
    model.refresh()
    _wait_loaded(qtbot, model)

    def names() -> set[str]:
        return {e.name for e in model.entries}

    assert "drop.tmp" in names()
    main_win.command_registry.execute("cm_SwitchIgnoreList")
    qtbot.waitUntil(lambda: "drop.tmp" not in names() and "keep.txt" in names(), timeout=5000)
    assert cfg.get(ignore_list.SECTION, "enabled") is True
    main_win.command_registry.execute("cm_SwitchIgnoreList", "ignorelist=on")
    assert cfg.get(ignore_list.SECTION, "enabled") is True
    main_win.command_registry.execute("cm_SwitchIgnoreList", "ignorelist=off")
    qtbot.waitUntil(lambda: "drop.tmp" in names(), timeout=5000)


def test_ignore_list_page_round_trips_masks(qtbot, tmp_path: Path) -> None:
    from atbcmder.core import ignore_list
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_ignore_list import IgnoreListPage

    list_path = tmp_path / "lists" / "ignore.txt"
    Config().set(ignore_list.SECTION, "file", str(list_path))
    page = IgnoreListPage()
    qtbot.addWidget(page)
    assert not page.masks_edit.isEnabled()
    page.enable_check.setChecked(True)
    assert page.masks_edit.isEnabled()
    page.masks_edit.setPlainText("*.bak\n\n  node_modules/  \n")
    page.save_settings()
    assert list_path.read_text(encoding="utf-8") == "*.bak\nnode_modules/\n"
    assert ignore_list.is_enabled() is True

    again = IgnoreListPage()
    qtbot.addWidget(again)
    assert again.masks_edit.toPlainText() == "*.bak\nnode_modules/"
    again.retranslate_ui()


# --- #349 Window and Tools ----------------------------------------------------------------


def test_window_and_tool_commands_are_implemented(main_win: MainWindow) -> None:
    _assert_implemented(
        main_win, "cm_ContextMenu", "cm_ShowContextMenu", "cm_ShowButtonMenu",
        "cm_ToggleFullscreenConsole", "cm_Benchmark",
    )
    assert not main_win.command_registry.is_registered("cm_ExecuteToolbarItem")


def test_context_menu_opens_at_the_cursor_entry(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    (tmp_path / "left" / "a.txt").write_text("a")
    model = main_win.active_panel.current_model()
    model.refresh()
    _wait_loaded(qtbot, model)
    _focus_path(main_win, str(tmp_path / "left" / "a.txt"))
    with patch.object(MainWindow, "show_context_menu") as show:
        main_win.command_registry.execute("cm_ContextMenu")
        main_win.command_registry.execute("cm_ShowContextMenu")
    assert show.call_count == 2
    assert show.call_args.args[1] is main_win.active_panel
    assert show.call_args.kwargs["background"] is False

    main_win.active_panel.current_view().setCurrentIndex(model.index(0, 0))  # ".."
    with patch.object(MainWindow, "show_context_menu") as show:
        main_win.command_registry.execute("cm_ContextMenu")
    assert show.call_args.kwargs["background"] is True


def test_show_button_menu_toggles_the_toolbar(main_win: MainWindow) -> None:
    with patch.object(MainWindow, "cmd_VisButtonbar") as vis:
        main_win.command_registry.execute("cm_ShowButtonMenu")
        main_win.command_registry.execute("cm_ShowButtonMenu", "toolbar=off")
        main_win.command_registry.execute("cm_ShowButtonMenu", "toolbar=on")
    assert vis.call_args_list[0].args == (main_win.main_toolbar.isHidden(),)
    assert [c.args for c in vis.call_args_list[1:]] == [(False,), (True,)]


def test_show_button_menu_lists_toolbar_buttons(main_win: MainWindow) -> None:
    from PySide6.QtWidgets import QMenu

    shown: list[list[str]] = []

    class RecordingMenu(QMenu):
        def exec(self, *args) -> None:
            shown.append([a.text() for a in self.actions() if not a.isSeparator()])

    with patch("PySide6.QtWidgets.QMenu", RecordingMenu):
        main_win.command_registry.execute("cm_ShowButtonMenu", "treeview=on")
    assert shown and shown[0]
    expected = [a.text() for a in main_win._toolbar_button_actions() if not a.isSeparator() and a.isVisible() and (a.text() or a.menu())]
    assert shown[0] == expected


def test_fullscreen_console_swaps_panels_and_shell(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    from atbcmder.ui.terminal_widget import TerminalWidget

    main_win.show()
    qtbot.waitExposed(main_win)
    panels = main_win.splitter if main_win.use_classic_splitter else main_win.panels_container
    with patch.object(TerminalWidget, "start") as start:
        main_win.command_registry.execute("cm_ToggleFullscreenConsole")
        console = main_win._fullscreen_console
        assert console.isVisible() and not panels.isVisible()
        start.assert_called_once_with(str(tmp_path / "left"))
        main_win.command_registry.execute("cm_ToggleFullscreenConsole")
        assert not console.isVisible() and panels.isVisible()
        with patch.object(TerminalWidget, "sync_directory") as sync:
            main_win.command_registry.execute("cm_ToggleFullscreenConsole")
        sync.assert_called_once_with(str(tmp_path / "left"))
        assert start.call_count == 1


def test_hash_benchmark_times_every_algorithm() -> None:
    from atbcmder.core import hash_benchmark

    progress: list[int] = []
    results = hash_benchmark.run_benchmark(
        data_size=64 * 1024, block_size=1024, on_progress=lambda _n, p: progress.append(p)
    )
    assert sorted(r.name for r in results) == sorted(hash_benchmark.ALGORITHMS)
    assert [r.time_ms for r in results] == sorted(r.time_ms for r in results)
    assert all(r.speed_mbps > 0 for r in results)
    assert progress[-1] == 100
    assert hash_benchmark.run_benchmark(data_size=4096, block_size=1024, is_cancelled=lambda: True) == []


def test_hash_benchmark_dialog_shows_results(qtbot) -> None:
    from atbcmder.ui.hash_benchmark_dialog import HashBenchmarkDialog

    dlg = HashBenchmarkDialog(data_size=1024 * 1024)
    qtbot.addWidget(dlg)
    dlg.show()
    qtbot.waitUntil(lambda: not dlg.is_running and dlg.table.rowCount() > 0, timeout=10000)
    assert dlg.table.rowCount() == len(dlg.results)
    dlg.retranslate_ui()
    dlg.reject()


def test_hash_benchmark_dialog_stops_when_closed(qtbot) -> None:
    from atbcmder.ui.hash_benchmark_dialog import HashBenchmarkDialog

    dlg = HashBenchmarkDialog(data_size=512 * 1024 * 1024)
    qtbot.addWidget(dlg)
    dlg.show()
    thread = dlg._thread
    dlg.reject()
    assert dlg._thread is None and thread.cancelled
    qtbot.waitUntil(lambda: thread.isFinished(), timeout=10000)


# --- #350 Eject ---------------------------------------------------------------------------


def test_ejectable_volume_refuses_boot_and_system_volumes(monkeypatch: pytest.MonkeyPatch) -> None:
    from atbcmder.core import volume_eject

    monkeypatch.setattr("sys.platform", "darwin")  # the /Volumes rules; Linux has its own tests

    mounts = {
        "/Users/me": ("apfs", "/System/Volumes/Data", "/dev/disk3s5"),
        "/": ("apfs", "/", "/dev/disk3s1s1"),
        "/Volumes/USB/docs": ("msdos", "/Volumes/USB", "/dev/disk4s1"),
        "/Volumes/Share/x": ("smbfs", "/Volumes/Share", "//nas/Share"),
    }
    assert volume_eject.ejectable_volume("/Users/me", mounts.get) is None
    assert volume_eject.ejectable_volume("/", mounts.get) is None
    assert volume_eject.ejectable_volume("vfs://sftp://host/", mounts.get) is None
    usb = volume_eject.ejectable_volume("/Volumes/USB/docs", mounts.get)
    assert usb == volume_eject.Volume("/Volumes/USB", "msdos") and usb.name == "USB"
    share = volume_eject.ejectable_volume("/Volumes/Share/x", mounts.get)
    assert volume_eject.eject_command(usb) == ["/usr/sbin/diskutil", "eject", "/Volumes/USB"]
    assert volume_eject.eject_command(share, force=True) == ["/usr/sbin/diskutil", "unmount", "force", "/Volumes/Share"]
    assert volume_eject.is_on_volume("/Volumes/USB/docs", usb)
    assert not volume_eject.is_on_volume("/Volumes/USB2", usb)


def test_eject_reports_diskutil_failures() -> None:
    import subprocess

    from atbcmder.core import volume_eject

    usb = volume_eject.Volume("/Volumes/USB", "msdos")
    busy = subprocess.CompletedProcess([], 1, stdout="", stderr="Volume USB failed to eject: dissented by PID 42")
    with patch("atbcmder.core.volume_eject.subprocess.run", return_value=busy):
        assert volume_eject.eject(usb) == (False, "Volume USB failed to eject: dissented by PID 42")
    with patch("atbcmder.core.volume_eject.subprocess.run", side_effect=subprocess.TimeoutExpired("diskutil", 60)):
        assert volume_eject.eject(usb)[0] is False


def test_eject_command_refuses_local_folders(main_win: MainWindow) -> None:
    _assert_implemented(main_win, "cm_Eject", "cm_EjectDisk")
    with (
        patch("atbcmder.core.volume_eject.mount_info", return_value=("apfs", "/System/Volumes/Data", "/dev/x")),
        patch.object(MainWindow, "_show_panel_message") as message,
        patch.object(MainWindow, "_start_eject") as start,
    ):
        main_win.command_registry.execute("cm_EjectDisk")
    start.assert_not_called()
    message.assert_called_once()


def test_eject_leaves_the_volume_and_offers_force_when_busy(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    from PySide6.QtWidgets import QMessageBox

    from atbcmder.core import volume_eject

    volume = volume_eject.Volume(str(tmp_path / "left"), "msdos")
    calls: list[bool] = []

    def fake_eject(vol, force=False):
        calls.append(force)
        return (force, "busy")

    with (
        patch("atbcmder.core.volume_eject.ejectable_volume", return_value=volume),
        patch("atbcmder.core.volume_eject.eject", side_effect=fake_eject),
        patch("atbcmder.ui.main_window_network.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes) as ask,
        patch("atbcmder.ui.main_window_network.real_home", return_value=str(tmp_path / "right")),
        patch.object(MainWindow, "_show_panel_message") as message,
    ):
        main_win.command_registry.execute("cm_Eject")
        qtbot.waitUntil(lambda: main_win.left_panel.current_model().current_path == str(tmp_path / "right"), timeout=5000)
        qtbot.waitUntil(lambda: calls == [False, True] and not main_win._eject_threads, timeout=5000)
    ask.assert_called_once()
    assert "ejected" in message.call_args.args[0]


# --- #351 Commands missing from the registry ----------------------------------------------

_DC_ONLY_IDS = (
    "cm_AddToStash", "cm_RemoveFromStash", "cm_EmptyStash", "cm_AirDrop", "cm_Share", "cm_OpeniCloud",
    "cm_RevealInSystemFileManager", "cm_SetTabOptionDirsInNewTab", "cm_SetTabOptionPathLocked",
    "cm_SetTabOptionPathResets", "cm_SetAllTabsOptionNormal", "cm_SetAllTabsOptionDirsInNewTab",
    "cm_SetAllTabsOptionPathLocked", "cm_SetAllTabsOptionPathResets",
)


def test_dc_commands_are_registered(main_win: MainWindow) -> None:
    _assert_implemented(main_win, *_DC_ONLY_IDS)
    for cmd_id in _DC_ONLY_IDS:
        assert main_win.command_registry.get_info(cmd_id).category != "Misc", cmd_id


def test_dc_ids_in_umaincommands_are_all_registered(main_win: MainWindow) -> None:
    import re

    from atbcmder.core.commands.command_aliases import WONT_PORT
    from tests._paths import REPO_ROOT

    source = (REPO_ROOT / ".doublecmd" / "src" / "umaincommands.pas")
    if not source.exists():
        pytest.skip("Double Commander sources are not checked out")
    dc_ids = set(re.findall(r"^procedure TMainCommands\.(cm_\w+)\(", source.read_text(errors="replace"), re.M))
    reg = main_win.command_registry
    missing = sorted(i for i in dc_ids if not reg.is_registered(i) and i not in WONT_PORT)
    stubs = sorted(i for i in dc_ids if reg.is_registered(i) and reg.get_info(i).status != "implemented")
    assert missing == []
    assert stubs == []


def test_stash_links_files_and_never_deletes_them(tmp_path: Path) -> None:
    from atbcmder.core import stash

    stash_dir = tmp_path / "stash"
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first, second = tmp_path / "a" / "doc.txt", tmp_path / "b" / "doc.txt"
    first.write_text("1")
    second.write_text("2")

    added = stash.add(str(stash_dir), [str(first), str(second), str(first), "vfs://sftp://h/x", str(tmp_path / "gone")])
    assert added.done == [str(first), str(second)]
    assert sorted(p.name for p in stash_dir.iterdir()) == ["doc (2).txt", "doc.txt"]
    assert (stash_dir / "doc.txt").resolve() == first

    (stash_dir / "real.txt").write_text("someone put a real file here")
    removed = stash.remove(str(stash_dir), [str(stash_dir / "doc.txt"), str(stash_dir / "real.txt"), str(first)])
    assert removed.done == [str(stash_dir / "doc.txt")]
    assert first.exists()

    cleared = stash.clear(str(stash_dir))
    assert cleared.done == [str(stash_dir / "doc (2).txt")]
    assert sorted(p.name for p in stash_dir.iterdir()) == ["real.txt"]
    assert first.exists() and second.exists()


def test_stash_commands(main_win: MainWindow, qtbot, tmp_path: Path) -> None:
    stash_dir = tmp_path / "cfg" / "stash"
    target = tmp_path / "left" / "keep.txt"
    target.write_text("k")
    with (
        patch.object(MainWindow, "_stash_dir", return_value=stash_dir),
        patch.object(MainWindow, "_get_selected_or_current_paths", return_value=[str(target)]),
        patch.object(MainWindow, "_show_panel_message") as message,
    ):
        main_win.command_registry.execute("cm_AddToStash")
        assert (stash_dir / "keep.txt").is_symlink()
        main_win.command_registry.execute("cm_AddToStash")
        assert "already" in message.call_args.args[0]
        main_win.command_registry.execute("cm_RemoveFromStash")  # not in the stash: refused
        assert (stash_dir / "keep.txt").is_symlink()
        main_win.command_registry.execute("cm_EmptyStash")
        assert list(stash_dir.iterdir()) == []
        main_win.command_registry.execute("cm_EmptyStash")
        assert "empty" in message.call_args.args[0]
    assert target.exists()


def test_share_and_airdrop_report_unavailable_services(
    main_win: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pretend_platform(monkeypatch, "darwin")  # Share and AirDrop are macOS-only
    target = tmp_path / "left" / "a.txt"
    target.write_text("a")
    with (
        patch.object(MainWindow, "_get_selected_or_current_paths", return_value=[str(target)]),
        patch("atbcmder.platform.macos_share.show_share_picker", return_value=False) as picker,
        patch("atbcmder.platform.macos_share.send_via_airdrop", return_value=False) as airdrop,
        patch.object(MainWindow, "_show_panel_message") as message,
    ):
        main_win.command_registry.execute("cm_Share")
        main_win.command_registry.execute("cm_AirDrop")
    assert picker.call_args.args[0] == [str(target)]
    assert airdrop.call_args.args[0] == [str(target)]
    assert message.call_count == 2

    with (
        patch.object(MainWindow, "_get_selected_or_current_paths", return_value=["vfs://sftp://h/a"]),
        patch("atbcmder.platform.macos_share.send_via_airdrop") as airdrop,
        patch.object(MainWindow, "_show_panel_message"),
    ):
        main_win.command_registry.execute("cm_AirDrop")
    airdrop.assert_not_called()


def test_open_icloud_and_reveal(main_win: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    icloud = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    with (
        patch.object(MainWindow, "_get_selected_or_current_paths", return_value=[]),
        patch.object(MainWindow, "_reveal_in_finder") as reveal,
    ):
        main_win.command_registry.execute("cm_RevealInSystemFileManager")
    reveal.assert_called_once_with([str(tmp_path / "left")])

    monkeypatch.setattr("atbcmder.ui.main_window_navigation.expand_user", lambda p: p.replace("~", str(home), 1))
    with patch.object(MainWindow, "_show_panel_message") as message:
        main_win.command_registry.execute("cm_OpeniCloud")
    message.assert_called_once()
    icloud.mkdir(parents=True)
    tabs = len(main_win.active_panel.tabs)
    main_win.command_registry.execute("cm_OpeniCloud")
    assert len(main_win.active_panel.tabs) == tabs + 1


def test_tab_option_aliases_and_all_tabs_options(main_win: MainWindow) -> None:
    with patch.object(MainWindow, "cmd_SetTabOptionLockNoNavigation") as locked:
        main_win.command_registry.execute("cm_SetTabOptionPathLocked")
    locked.assert_called_once()

    main_win.left_panel.add_tab(main_win.left_panel.current_model().current_path)
    main_win.command_registry.execute("cm_SetAllTabsOptionPathLocked")
    assert {t.lock_mode for t in main_win.left_panel.tabs} == {"locked_no_nav"}
    assert {t.lock_mode for t in main_win.right_panel.tabs} == {"normal"}
    main_win.command_registry.execute("cm_SetAllTabsOptionDirsInNewTab", "side=both")
    assert {t.lock_mode for p in (main_win.left_panel, main_win.right_panel) for t in p.tabs} == {"locked"}
    main_win.command_registry.execute("cm_SetAllTabsOptionPathResets", "RightTabs")
    assert {t.lock_mode for t in main_win.right_panel.tabs} == {"locked_with_subdirs"}
    main_win.command_registry.execute("cm_SetAllTabsOptionNormal", "side=inactive")
    assert {t.lock_mode for t in main_win.right_panel.tabs} == {"normal"}
    assert {t.lock_mode for t in main_win.left_panel.tabs} == {"locked"}


# --- #352 Plugin decision -----------------------------------------------------------------


def test_plugin_commands_are_wont_port(main_win: MainWindow) -> None:
    from atbcmder.core.commands.command_aliases import WONT_PORT

    for cmd_id in ("cm_ConfigPlugins", "cm_AddPlugin"):
        assert "no plugin host" in WONT_PORT[cmd_id]
        assert not main_win.command_registry.is_registered(cmd_id)
        assert not hasattr(main_win, "cmd_" + cmd_id[3:])


def test_no_command_is_a_stub(main_win: MainWindow) -> None:
    infos = main_win.command_registry._commands.values()
    assert sorted(i.id for i in infos if i.status != "implemented") == []


def test_closing_the_window_stops_the_console_shell(main_win: MainWindow) -> None:
    from atbcmder.ui.terminal_widget import TerminalWidget

    with patch.object(TerminalWidget, "start"):
        main_win.command_registry.execute("cm_ToggleFullscreenConsole")
    with patch.object(TerminalWidget, "_stop_process") as stop:
        main_win.close()
    stop.assert_called()
