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
