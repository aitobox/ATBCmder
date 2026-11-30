"""Regression tests for Batch 6 FS/Command fixes (P1-13, P1-14, P1-79, stub demotion, P2-12)."""
from __future__ import annotations

from pathlib import Path

import pytest

from atbcmder.core import fs_model as fs_model_mod
from atbcmder.core.cmd_registry import get_registry, reset_registry
from atbcmder.core.fs_model import DirectoryLoader, FileEntry, FileSystemModel, _format_plural_status
from atbcmder.core.session_manager import SessionManager
from atbcmder.ui.main_window import MainWindow


DEMOTED_STUB_COMMANDS: list[tuple[str, str]] = [
    ("cm_SaveFileDetailsToFile", "cmd_SaveFileDetailsToFile"),
    ("cm_SwitchIgnoreList", "cmd_SwitchIgnoreList"),
    ("cm_OpenArchive", "cmd_OpenArchive"),
    ("cm_CopyNetNamesToClip", "cmd_CopyNetNamesToClip"),
    ("cm_SyncChangeDir", "cmd_SyncChangeDir"),
    ("cm_TransferLeft", "cmd_TransferLeft"),
    ("cm_TransferRight", "cmd_TransferRight"),
    ("cm_ContextMenu", "cmd_ContextMenu"),
    ("cm_ShowButtonMenu", "cmd_ShowButtonMenu"),
    ("cm_RenameNoAsk", "cmd_RenameNoAsk"),
    ("cm_ToggleFullscreenConsole", "cmd_ToggleFullscreenConsole"),
    ("cm_Benchmark", "cmd_Benchmark"),
    ("cm_ExecuteScript", "cmd_ExecuteScript"),
    ("cm_ExecuteToolbarItem", "cmd_ExecuteToolbarItem"),
    ("cm_FocusTreeView", "cmd_FocusTreeView"),
    ("cm_SetSortMode", "cmd_SetSortMode"),
    ("cm_UniversalSingleDirectSort", "cmd_UniversalSingleDirectSort"),
    ("cm_MarkCurrentPath", "cmd_MarkCurrentPath"),
    ("cm_UnmarkCurrentPath", "cmd_UnmarkCurrentPath"),
]


@pytest.fixture
def isolated_main_win(qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Construct an isolated MainWindow backed by temp directories and config."""
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(exist_ok=True)
    left_dir = tmp_path / "left"
    right_dir = tmp_path / "right"
    left_dir.mkdir(exist_ok=True)
    right_dir.mkdir(exist_ok=True)

    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(cfg_dir))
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


def _wait_loaded(qtbot, model: FileSystemModel) -> None:
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)


def _row_by_name(model: FileSystemModel, name: str) -> int:
    for idx, entry in enumerate(model.entries):
        if entry.name == name:
            return idx
    raise AssertionError(f"Entry {name!r} not found in {[e.name for e in model.entries]}")


# ---------------------------------------------------------------------------
# P1-13 & P1-14: Pluralized status formatting via ntr()
# ---------------------------------------------------------------------------


def test_p1_13_p1_14_item_count_singular_and_plural(qtbot, tmp_path: Path) -> None:
    folder = tmp_path / "box"
    folder.mkdir()
    (folder / "one.txt").write_text("1", encoding="utf-8")

    model = FileSystemModel()
    statuses: list[str] = []
    model.status_changed.connect(statuses.append)
    try:
        model.navigate_to(str(folder))
        _wait_loaded(qtbot, model)
        # Note: tmp_path/box includes '..' + 'one.txt' = 2 items unless at root;
        # verify exact count matches len(model.entries) and plural rule.
        assert statuses[-1] == f"{len(model.entries)} items in box"

        # Simulate a 1-entry listing (e.g. root or filtered to 1 entry)
        model.beginResetModel()
        model._entries = [FileEntry(filepath=str(folder / "one.txt"))]
        model._selected.clear()
        model.endResetModel()
        statuses.clear()
        model._emit_loaded_status()
        assert statuses[-1] == "1 item in box"

        statuses.clear()
        model.update_status()
        assert statuses[-1] == "1 item in box"

        # 2 entries -> plural
        (folder / "two.txt").write_text("2", encoding="utf-8")
        model.beginResetModel()
        model._entries = [
            FileEntry(filepath=str(folder / "one.txt")),
            FileEntry(filepath=str(folder / "two.txt")),
        ]
        model.endResetModel()
        statuses.clear()
        model._emit_loaded_status()
        assert statuses[-1] == "2 items in box"
    finally:
        model.shutdown()


def test_p1_13_p1_14_semantic_filter_singular_plural_and_exit(qtbot, tmp_path: Path) -> None:
    folder = tmp_path / "sem"
    folder.mkdir()
    f1 = folder / "a.txt"
    f2 = folder / "b.txt"
    f1.write_text("a", encoding="utf-8")
    f2.write_text("b", encoding="utf-8")

    model = FileSystemModel()
    statuses: list[str] = []
    model.status_changed.connect(statuses.append)
    try:
        model.navigate_to(str(folder))
        _wait_loaded(qtbot, model)

        model.set_semantic_results([FileEntry(filepath=str(f1))], "alpha")
        assert statuses[-1] == "1 Semantic Filter result"

        model.set_semantic_results(
            [FileEntry(filepath=str(f1)), FileEntry(filepath=str(f2))],
            "alpha",
        )
        assert statuses[-1] == "2 Semantic Filter results"

        model.set_semantic_results([], "empty")
        assert statuses[-1] == "0 Semantic Filter results"

        # Modify snapshot to 1 entry so exit_semantic_results verifies singular item count
        snap = model._semantic_snapshot
        assert snap is not None
        all_e, _e, sel, row, ftxt, fopt = snap
        model._semantic_snapshot = (all_e, [FileEntry(filepath=str(f1))], sel, row, ftxt, fopt)
        assert model.exit_semantic_results() is True
        assert statuses[-1] == "1 item in sem"
    finally:
        model.shutdown()


def test_p1_13_p1_14_ntr_mock_and_malformed_template_fallback(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "locale_dir"
    folder.mkdir()
    f1 = folder / "only.txt"
    f1.write_text("x", encoding="utf-8")

    calls: list[tuple[str, str, int]] = []

    def fake_ntr(singular: str, plural: str, n: int) -> str:
        calls.append((singular, plural, n))
        if singular == "%d Semantic Filter result":
            return "%d resultat semantique" if n == 1 else "%d resultats semantiques"
        if singular == "%d item in %s":
            return "%d element dans %s" if n == 1 else "%d elements dans %s"
        return singular if n == 1 else plural

    monkeypatch.setattr(fs_model_mod, "ntr", fake_ntr)
    model = FileSystemModel()
    statuses: list[str] = []
    model.status_changed.connect(statuses.append)
    try:
        model._path = str(folder)
        model.set_semantic_results([FileEntry(filepath=str(f1))], "q")
        assert statuses[-1] == "1 resultat semantique"
        model.set_semantic_results(
            [FileEntry(filepath=str(f1)), FileEntry(filepath=str(f1))], "q"
        )
        assert statuses[-1] == "2 resultats semantiques"

        model._entries = [FileEntry(filepath=str(f1))]
        model._emit_loaded_status()
        assert statuses[-1] == "1 element dans locale_dir"

        model._entries = [FileEntry(filepath=str(f1)), FileEntry(filepath=str(f1))]
        model._emit_loaded_status()
        assert statuses[-1] == "2 elements dans locale_dir"

        assert ("%d Semantic Filter result", "%d Semantic Filter results", 1) in calls
        assert ("%d item in %s", "%d items in %s", 1) in calls

        # Malformed translation missing placeholders falls back cleanly
        assert _format_plural_status("broken without placeholders", "%d item in %s", 1, "dir") == "1 item in dir"
        assert _format_plural_status("%d %s %s", "%d items in %s", 2, "dir") == "2 items in dir"
    finally:
        model.shutdown()


# ---------------------------------------------------------------------------
# P1-79: cm_FlatViewSel
# ---------------------------------------------------------------------------


def test_p1_79_cm_flat_view_sel_selected_dir_and_toggle_off(
    isolated_main_win: MainWindow, qtbot, tmp_path: Path
) -> None:
    workspace = tmp_path / "flat_case1"
    dir_a = workspace / "dir_a"
    dir_b = workspace / "dir_b"
    nested = dir_a / "nested"
    nested.mkdir(parents=True)
    dir_b.mkdir(parents=True)
    (dir_a / "a1.txt").write_text("a1", encoding="utf-8")
    (nested / "a2.txt").write_text("a2", encoding="utf-8")
    (dir_b / "b1.txt").write_text("b1", encoding="utf-8")
    (workspace / "top.txt").write_text("top", encoding="utf-8")

    model = isolated_main_win.left_panel.current_model()
    model.navigate_to(str(workspace))
    _wait_loaded(qtbot, model)

    row_a = _row_by_name(model, "dir_a")
    model.select_indices({row_a})

    isolated_main_win.command_registry.execute("cm_FlatViewSel")
    assert model.is_flat_view is True
    _wait_loaded(qtbot, model)

    listed_paths = {e.path for e in model.entries}
    assert listed_paths == {str(dir_a / "a1.txt"), str(nested / "a2.txt")}
    assert str(dir_b / "b1.txt") not in listed_paths
    assert str(workspace / "top.txt") not in listed_paths

    # Toggle off returns to normal view of workspace
    isolated_main_win.command_registry.execute("cm_FlatViewSel")
    assert model.is_flat_view is False
    _wait_loaded(qtbot, model)
    names = {e.name for e in model.entries}
    assert {"dir_a", "dir_b", "top.txt"} <= names


def test_p1_79_cm_flat_view_sel_dir_plus_file_excludes_unselected_sibling(
    isolated_main_win: MainWindow, qtbot, tmp_path: Path
) -> None:
    workspace = tmp_path / "flat_case2"
    sel_dir = workspace / "sel_dir"
    unselected_dir = workspace / "unselected_dir"
    sel_dir.mkdir(parents=True)
    unselected_dir.mkdir(parents=True)
    sel_file = workspace / "picked.txt"
    unselected_file = workspace / "ignored.txt"
    (sel_dir / "inside.txt").write_text("in", encoding="utf-8")
    (unselected_dir / "secret.txt").write_text("sec", encoding="utf-8")
    sel_file.write_text("p", encoding="utf-8")
    unselected_file.write_text("i", encoding="utf-8")

    model = isolated_main_win.left_panel.current_model()
    model.navigate_to(str(workspace))
    _wait_loaded(qtbot, model)

    model.select_indices({
        _row_by_name(model, "sel_dir"),
        _row_by_name(model, "picked.txt"),
    })
    isolated_main_win.cmd_FlatViewSel()
    assert model.is_flat_view is True
    _wait_loaded(qtbot, model)

    listed_paths = {e.path for e in model.entries}
    assert listed_paths == {str(sel_dir / "inside.txt"), str(sel_file)}
    assert str(unselected_dir / "secret.txt") not in listed_paths
    assert str(unselected_file) not in listed_paths


def test_p1_79_cm_flat_view_sel_cursor_fallback_and_parent_guard(
    isolated_main_win: MainWindow, qtbot, tmp_path: Path
) -> None:
    workspace = tmp_path / "flat_case3"
    sub = workspace / "focus_dir"
    other = workspace / "other_dir"
    sub.mkdir(parents=True)
    other.mkdir(parents=True)
    (sub / "f.txt").write_text("f", encoding="utf-8")
    (other / "o.txt").write_text("o", encoding="utf-8")

    model = isolated_main_win.left_panel.current_model()
    model.navigate_to(str(workspace))
    _wait_loaded(qtbot, model)

    # Active row on ".." does nothing
    row_parent = _row_by_name(model, "..")
    model.set_active_row(row_parent)
    isolated_main_win.cmd_FlatViewSel()
    assert model.is_flat_view is False

    # No selection, active row on focus_dir -> flattens only focus_dir
    model.set_active_row(_row_by_name(model, "focus_dir"))
    isolated_main_win.cmd_FlatViewSel()
    assert model.is_flat_view is True
    _wait_loaded(qtbot, model)
    assert {e.path for e in model.entries} == {str(sub / "f.txt")}

    # Turn off and check VFS/search guards
    isolated_main_win.cmd_FlatViewSel()
    assert model.is_flat_view is False
    _wait_loaded(qtbot, model)

    model._path = "vfs:///archive.zip/"
    isolated_main_win.cmd_FlatViewSel()
    assert model.is_flat_view is False

    model._path = "search://Results"
    isolated_main_win.cmd_FlatViewSel()
    assert model.is_flat_view is False


def test_p1_79_directory_loader_flat_roots_hidden_and_symlink_edges(tmp_path: Path) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    real_target = tmp_path / "real_target"
    real_target.mkdir()
    (real_target / "deep.txt").write_text("d", encoding="utf-8")
    dir_link = tmp_path / "dir_link"
    dir_link.symlink_to(real_target)
    hidden_file = tmp_path / ".hidden_file"
    hidden_file.write_text("h", encoding="utf-8")
    visible_file = sub / "vis.txt"
    visible_file.write_text("v", encoding="utf-8")
    missing = tmp_path / "does_not_exist"

    sink: list[FileEntry] = []
    loader = DirectoryLoader(
        str(tmp_path),
        show_hidden=False,
        flat_view=True,
        flat_roots=[str(sub), str(dir_link), str(hidden_file), str(missing)],
    )
    loader._scan_flat(str(tmp_path), sink)
    paths = {e.path for e in sink}
    # Symlink to dir is included as an entry itself rather than traversed into real_target
    assert paths == {str(visible_file), str(dir_link)}
    assert str(hidden_file) not in paths


def test_p1_79_flat_roots_rollback_on_load_error(qtbot, tmp_path: Path) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "top.txt").write_text("t", encoding="utf-8")

    model = FileSystemModel()
    try:
        model.navigate_to(str(tmp_path))
        _wait_loaded(qtbot, model)
        model.set_flat_view(True, roots=[str(sub)])
        assert model.is_flat_view is True
        assert model._flat_roots == [str(sub)]

        model._on_load_error("boom", model.current_path, model._loader_token)
        assert model.is_flat_view is False
        assert model._flat_roots is None
        _wait_loaded(qtbot, model)
    finally:
        model.shutdown()


# ---------------------------------------------------------------------------
# Demoted 19 stub commands + P2-12 malformed entry removal
# ---------------------------------------------------------------------------


def test_19_demoted_commands_keep_methods_and_have_stub_status(
    isolated_main_win: MainWindow,
) -> None:
    reg = isolated_main_win.command_registry
    for cm_name, method_name in DEMOTED_STUB_COMMANDS:
        assert hasattr(isolated_main_win, method_name), f"Missing {method_name}"
        assert callable(getattr(isolated_main_win, method_name))
        info = reg.get_info(cm_name)
        assert info is not None, f"{cm_name} missing from registry"
        assert info.status == "stub", f"{cm_name} expected stub, got {info.status}"


def test_p2_12_malformed_cm_focuson_safest_absent() -> None:
    reset_registry()
    reg = get_registry()
    assert not reg.is_registered("cm_FocusOn safest")
    assert reg.get_info("cm_FocusOn safest") is None
