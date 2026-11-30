"""Tests for stub filtering in UI editors, unified stub feedback, and command aliases (#265)."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt

from atbcmder.core.cmd_registry import CommandRegistry, get_registry, reset_registry, stub_command
from atbcmder.core.config import Config
from atbcmder.core.hotkeys import HotkeyManager
from atbcmder.core.hotlist_config import HotlistConfig
from atbcmder.core.toolbar_manager import ToolbarItem, ToolbarManager
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.options.page_hotkeys import HotkeysPage
from atbcmder.ui.options.page_toolbar import ToolbarOptionsPage


TARGET_COMMANDS = [
    "cm_CopyFileNameToClip",
    "cm_CopyNames",
    "cm_CopyFullFilePathToClip",
    "cm_CopyFullPath",
    "cm_OpenAssoc",
    "cm_ShowCopyDialog",
    "cm_CopyDialog",
    "cm_ShowRenameDialog",
    "cm_ExtractFilesFromArchive",
    "cm_DirectoryHotlist",
    "cm_DirectoryHotlistConfigure",
    "cm_OptionsDirectoryHotlist",
    "cm_AddDirToHotlist",
    "cm_DirectoryHotlistAdd",
    "cm_GoToUp",
    "cm_GoToPrev",
    "cm_GoToNext",
    "cm_LeftOpen",
    "cm_RightOpen",
    "cm_ToggleHidden",
    "cm_ToggleShowHide",
    "cm_ShowCommandLine",
    "cm_ShowButtons",
    "cm_ToolBar",
    "cm_ShowStatusBar",
    "cm_ShowTabs",
    "cm_ShowTabBar",
    "cm_ShowDirTree",
    "cm_ShowTreePanel",
    "cm_ShowLog",
    "cm_SelectAll",
    "cm_MarkEverything",
    "cm_UnmarkAll",
    "cm_UnmarkEverything",
    "cm_MarkGroup",
    "cm_UnmarkGroup",
    "cm_UnmarkCurrentExt",
    "cm_ShowOptions",
    "cm_QuickOptions",
    "cm_OptionsHotKeys",
    "cm_OptionsLanguage",
    "cm_OptionsColumns",
    "cm_OptionsView",
    "cm_OptionsFonts",
    "cm_OptionsColors",
    "cm_OptionsEditor",
    "cm_OptionsViewer",
    "cm_OptionsPreview",
    "cm_OptionsFavorites",
    "cm_OptionsTabs",
    "cm_ShowTabOptions",
    "cm_OptionsToolbar",
    "cm_OptionsButtons",
    "cm_OptionsFileOperations",
    "cm_OperationsConfig",
    "cm_HelpAbout",
    "cm_HelpKeyboard",
    "cm_Changelog",
    "cm_VisitHomepage",
    "cm_CloseWindow",
    "cm_ExitGracefully",
    "cm_Duplicatetab",
    "cm_SearchInFiles",
    "cm_ShowSysInfo",
    "cm_CloseOtherTabs",
    "cm_CopyTabToOtherPanel",
    "cm_MoveTabToOtherPanel",
    "cm_NewTabLeft",
    "cm_NewTabRight",
    "cm_MaximizeWindow",
    "cm_MinimizeWindow",
    "cm_RestoreWindow",
    "cm_SortReverse",
    "cm_TabsList",
    "cm_TabsPopup",
]


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch):
    import atbcmder.core.config as cfg_mod
    import atbcmder.core.hotkeys as hk_mod

    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    monkeypatch.setenv("ATMCMDER_CONFIG_PATH", str(tmp_path))
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    monkeypatch.setattr(hk_mod, "hotkey_config_path", lambda: tmp_path / "atbcmder_hotkeys.xml")
    monkeypatch.setattr(HotlistConfig, "_get_file_path", lambda self: tmp_path / "atbhotlist.xml")
    Config._instance = None
    HotlistConfig._instance = None
    HotkeyManager._reset_instance()
    ToolbarManager._instance = None
    reset_registry()
    yield tmp_path
    Config._instance = None
    HotlistConfig._instance = None
    HotkeyManager._reset_instance()
    ToolbarManager._instance = None
    reset_registry()


def test_registry_stub_executed_signal_and_no_double_fire(qapp):
    reg = CommandRegistry()
    emitted: list[str] = []
    reg.stub_executed.connect(emitted.append)

    reg.register_stub("cm_UnboundStub")
    reg.execute("cm_UnboundStub")
    assert emitted == ["cm_UnboundStub"]

    reg.register("cm_NoneHandler", None, status="stub")  # type: ignore[arg-type]
    reg.execute("cm_NoneHandler")
    assert emitted == ["cm_UnboundStub", "cm_NoneHandler"]

    class DummyWin:
        def __init__(self):
            self.messages: list[str] = []

        def statusBar(self):
            win = self

            class _SB:
                def showMessage(self_sb, msg: str, timeout: int = 0):
                    win.messages.append(msg)

            return _SB()

        @stub_command
        def cmd_Decorated(self):
            pass

    dummy = DummyWin()
    reg.register("cm_Decorated", dummy.cmd_Decorated, status="stub")
    reg.execute("cm_Decorated")
    assert emitted == ["cm_UnboundStub", "cm_NoneHandler"]
    assert len(dummy.messages) == 1
    assert "Decorated" in dummy.messages[0] and "cm_" not in dummy.messages[0]


def test_main_window_stub_feedback_without_duplicate_messages(qtbot, isolated_env, monkeypatch):
    @stub_command
    def cmd_FakeDecoratedTestStub(self) -> None:
        pass

    monkeypatch.setattr(MainWindow, "cmd_FakeDecoratedTestStub", cmd_FakeDecoratedTestStub, raising=False)
    win = MainWindow()
    qtbot.addWidget(win)
    reg = get_registry()
    reg.register_stub("cm_FakeUnwiredTestStub")

    shown: list[str] = []
    with patch.object(win.statusBar(), "showMessage", side_effect=lambda msg, *_: shown.append(msg)):
        win.execute_command("cm_FakeUnwiredTestStub")
        reg.execute("cm_FakeUnwiredTestStub")
        win.execute_command("cm_FakeDecoratedTestStub")

    assert len(shown) == 3
    assert "Fake Unwired Test Stub" in shown[0] and "cm_" not in shown[0]
    assert shown[1] == shown[0]
    from atbcmder.core.cmd_registry import command_display_name
    assert command_display_name("cm_FakeDecoratedTestStub") in shown[2] and "cm_" not in shown[2]
    win.close()


def test_ui_editors_filter_unimplemented_stubs_and_preserve_legacy_items(qtbot, isolated_env):
    win = MainWindow()
    qtbot.addWidget(win)
    reg = get_registry()
    # Every real command is implemented now (Epic #318): exercise the filter with a synthetic stub.
    reg.register_stub("cm_FakeEditorTestStub", description="Fake Editor Test Stub")
    stubs = set(reg.list_stubs())
    assert stubs == {"cm_FakeEditorTestStub"}

    # HotkeysPage exposes 0 stubs by default, but keeps existing bound stubs
    hk_page = HotkeysPage()
    qtbot.addWidget(hk_page)
    table_cmds = {hk_page.table.item(r, 0).text() for r in range(hk_page.table.rowCount())}
    assert not (table_cmds & stubs)
    assert "cm_Copy" in table_cmds

    sample_stub = next(iter(stubs))
    hk_page._bindings["Main"]["Ctrl+Alt+Shift+F11"] = sample_stub
    hk_page._on_context_changed(hk_page.context_combo.currentIndex())
    table_cmds_with_legacy = {hk_page.table.item(r, 0).text() for r in range(hk_page.table.rowCount())}
    assert sample_stub in table_cmds_with_legacy

    # ToolbarOptionsPage exposes 0 stubs in picker/completer, keeps legacy items intact
    tb_page = ToolbarOptionsPage()
    qtbot.addWidget(tb_page)
    combo_cmds = {tb_page.command_id_int.itemText(i) for i in range(tb_page.command_id_int.count())}
    assert not (combo_cmds & stubs)
    assert "cm_Copy" in combo_cmds
    completer_model = tb_page.command_id_int.completer().model()
    completer_cmds = {completer_model.index(i, 0).data() for i in range(completer_model.rowCount())}
    assert not (completer_cmds & stubs)

    tb = tb_page.toolbar_mgr.get_toolbar("main")
    tb.items.append(ToolbarItem(item_type="button", command_id=sample_stub))
    tb_page.tree.clear()
    tb_page._load_tree()
    loaded_ids = [tb_page.tree.topLevelItem(i).text(1) for i in range(tb_page.tree.topLevelItemCount())]
    assert sample_stub in loaded_ids
    win.close()


def test_all_target_aliases_are_implemented_in_registry(qtbot, isolated_env):
    win = MainWindow()
    qtbot.addWidget(win)
    reg = get_registry()
    not_impl = [cmd for cmd in TARGET_COMMANDS if reg.get_info(cmd) is None or reg.get_info(cmd).status != "implemented"]
    assert not_impl == [], f"Expected all target commands to be implemented, missing/stub: {not_impl}"
    win.close()


def test_alias_dispatch_and_options_subpages(qtbot, isolated_env):
    win = MainWindow()
    qtbot.addWidget(win)

    with patch.object(win, "cmd_Options") as mock_opts:
        win.execute_command("cm_OpenAssoc")
        win.execute_command("cm_DirectoryHotlistConfigure")
        win.execute_command("cm_OptionsDirectoryHotlist")
        win.execute_command("cm_ShowOptions")
        win.execute_command("cm_OptionsHotKeys")
        win.execute_command("cm_OptionsLanguage")
        win.execute_command("cm_OptionsColumns")
        win.execute_command("cm_OptionsEditor")
        win.execute_command("cm_OptionsViewer")
        win.execute_command("cm_OptionsFavorites")
        win.execute_command("cm_OptionsTabs")
        win.execute_command("cm_OptionsToolbar")
        win.execute_command("cm_OptionsFileOperations")

    expected = [
        ("File Associations",),
        ("Directory Hotlist",),
        ("Directory Hotlist",),
        (),
        ("Hotkeys",),
        ("Language",),
        ("File Views",),
        ("Editor",),
        ("Viewer",),
        ("Favorite Tabs",),
        ("Folder Tabs",),
        ("Toolbar",),
        ("Operations",),
    ]
    actual = [c.args for c in mock_opts.call_args_list]
    assert actual == expected

    with patch.object(win, "cmd_CopyNamesToClip") as m_names, \
         patch.object(win, "cmd_CopyFullNamesToClip") as m_full, \
         patch.object(win, "cmd_ChangeDirToParent") as m_up, \
         patch.object(win, "cmd_ViewHistoryPrev") as m_prev, \
         patch.object(win, "cmd_ViewHistoryNext") as m_next, \
         patch.object(win, "cmd_ShowTabsList") as m_tabs:
        win.execute_command("cm_CopyFileNameToClip")
        win.execute_command("cm_CopyNames")
        win.execute_command("cm_CopyFullFilePathToClip")
        win.execute_command("cm_CopyFullPath")
        win.execute_command("cm_GoToUp")
        win.execute_command("cm_GoToPrev")
        win.execute_command("cm_GoToNext")
        win.execute_command("cm_TabsList")
        win.execute_command("cm_TabsPopup")
        assert m_names.call_count == 2
        assert m_full.call_count == 2
        m_up.assert_called_once()
        m_prev.assert_called_once()
        m_next.assert_called_once()
        assert m_tabs.call_count == 2

    win.close()


def test_new_tab_window_sort_and_hotlist_commands(qtbot, isolated_env, tmp_path: Path):
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_a.mkdir()
    dir_b.mkdir()

    win = MainWindow()
    qtbot.addWidget(win)
    left = win.left_panel
    right = win.right_panel
    win._set_active_panel(left)

    # New tab left/right + duplicate
    left_count_before = len(left.tabs)
    right_count_before = len(right.tabs)
    win.execute_command("cm_NewTabLeft")
    win.execute_command("cm_NewTabRight")
    win.execute_command("cm_Duplicatetab")
    assert len(left.tabs) == left_count_before + 2
    assert len(right.tabs) == right_count_before + 1

    # Close other tabs respects lock mode
    left.tabs[0].lock_mode = "locked"
    left.add_tab(str(dir_a))
    cur_tab = left.current_tab()
    win.execute_command("cm_CloseOtherTabs")
    assert left.tabs[0].lock_mode == "locked"
    assert cur_tab in left.tabs
    assert len(left.tabs) == 2

    # Copy tab to other panel
    right_before = len(right.tabs)
    left.current_model().navigate_to(str(dir_b))
    win.execute_command("cm_CopyTabToOtherPanel")
    assert len(right.tabs) == right_before + 1

    # Move tab to other panel: refuses locked tab, moves unlocked tab when >1 tab
    left.tabs[-1].lock_mode = "locked"
    left_len = len(left.tabs)
    right_len = len(right.tabs)
    win.execute_command("cm_MoveTabToOtherPanel")
    assert len(left.tabs) == left_len
    assert len(right.tabs) == right_len

    left.tabs[-1].lock_mode = "normal"
    win.execute_command("cm_MoveTabToOtherPanel")
    assert len(left.tabs) == left_len - 1
    assert len(right.tabs) == right_len + 1

    # Single tab safeguard on MoveTabToOtherPanel
    while len(left.tabs) > 1:
        left.close_tab(len(left.tabs) - 1, skip_confirm=True)
    left.tabs[0].lock_mode = "normal"
    win.execute_command("cm_MoveTabToOtherPanel")
    assert len(left.tabs) == 1

    # Window state commands
    with patch.object(win, "showMaximized") as m_max, \
         patch.object(win, "showMinimized") as m_min, \
         patch.object(win, "showNormal") as m_norm:
        win.execute_command("cm_MaximizeWindow")
        win.execute_command("cm_MinimizeWindow")
        win.execute_command("cm_RestoreWindow")
        m_max.assert_called_once()
        m_min.assert_called_once()
        m_norm.assert_called_once()

    # SortReverse toggles sort order
    model = left.current_model()
    initial_order = model._sort_order
    win.execute_command("cm_SortReverse")
    expected_order = (
        Qt.SortOrder.DescendingOrder
        if initial_order == Qt.SortOrder.AscendingOrder
        else Qt.SortOrder.AscendingOrder
    )
    assert model._sort_order == expected_order

    # AddDirToHotlist adds current path without duplicates
    left.current_model().navigate_to(str(dir_a))
    qtbot.waitUntil(lambda: left.current_model().current_path == str(dir_a), timeout=3000)
    win.execute_command("cm_AddDirToHotlist")
    win.execute_command("cm_DirectoryHotlistAdd")
    items = HotlistConfig().get("hotlist", "items", default=[])
    assert sum(1 for item in items if item.get("path") == str(dir_a)) == 1

    # Visibility toggles
    sb = win.statusBar()
    win.execute_command("cm_ShowStatusBar")
    assert not sb.isHidden()
    win.execute_command("cm_ShowStatusBar")
    assert sb.isHidden()

    always_before = win._cfg.get("tabs", "always_visible", default=True)
    win.execute_command("cm_ShowTabBar")
    assert win._cfg.get("tabs", "always_visible", default=True) is (not always_before)

    win.close()
