"""Tests for issue #251: stub filtering in pickers, unified stub feedback,
legacy alias binding and the new tab/window helper commands."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from atbcmder.core.cmd_registry import CommandRegistry, get_registry
from atbcmder.core.session_manager import SessionManager
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.command_aliases import METHOD_ALIASES, OPTIONS_PAGE_ALIASES


# ---------------------------------------------------------------------------
# Registry level
# ---------------------------------------------------------------------------

def _registry_with_stub() -> CommandRegistry:
    reg = CommandRegistry()
    reg.register("cm_Real", lambda: "ran")
    reg.register_stub("cm_Fake")
    reg.register("cm_Half", lambda: None, status="partial")
    return reg


def test_stub_executed_emitted_for_stub(qapp) -> None:
    reg = _registry_with_stub()
    seen: list[str] = []
    reg.stub_executed.connect(seen.append)
    reg.execute("cm_Fake")
    assert seen == ["cm_Fake"]


def test_stub_executed_not_emitted_for_implemented(qapp) -> None:
    reg = _registry_with_stub()
    seen: list[str] = []
    reg.stub_executed.connect(seen.append)
    assert reg.execute("cm_Real") == "ran"
    assert seen == []


def test_stub_executed_emitted_when_handler_missing(qapp) -> None:
    reg = _registry_with_stub()
    reg.get_info("cm_Real").handler = None
    seen: list[str] = []
    reg.stub_executed.connect(seen.append)
    assert reg.execute("cm_Real") is None
    assert seen == ["cm_Real"]


def test_unknown_command_does_not_emit_stub(qapp) -> None:
    reg = _registry_with_stub()
    seen: list[str] = []
    reg.stub_executed.connect(seen.append)
    assert reg.execute("cm_DoesNotExist") is None
    assert seen == []


def test_list_pickable_hides_stubs_but_keeps_referenced(qapp) -> None:
    reg = _registry_with_stub()
    assert reg.list_pickable() == ["cm_Half", "cm_Real"]
    # Bound/imported IDs stay visible; unknown IDs are ignored.
    assert reg.list_pickable(keep=["cm_Fake", "cm_Unknown"]) == ["cm_Fake", "cm_Half", "cm_Real"]
    assert reg.is_stub("cm_Fake") and not reg.is_stub("cm_Real") and not reg.is_stub("cm_Nope")


# ---------------------------------------------------------------------------
# MainWindow fixture
# ---------------------------------------------------------------------------

@pytest.fixture
def win(qtbot, tmp_path, monkeypatch):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    left_dir = tmp_path / "left"
    right_dir = tmp_path / "right"
    left_dir.mkdir()
    right_dir.mkdir()
    (left_dir / "sub").mkdir()
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(cfg_dir))
    monkeypatch.setenv("ATB_LICENSE_MOCK", "LICENSED")
    monkeypatch.setattr(SessionManager, "load", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_show_release_notes", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_check_for_updates_on_startup", lambda *a, **kw: None)
    monkeypatch.setattr(MainWindow, "_update_global_hotkey_status", lambda *a, **kw: None)

    w = MainWindow()
    qtbot.addWidget(w)
    w._skip_app_quit = True
    w.left_panel.current_model().navigate_to(str(left_dir))
    w.right_panel.current_model().navigate_to(str(right_dir))
    qtbot.waitUntil(lambda: not w.left_panel.current_model().is_loading, timeout=5000)
    qtbot.waitUntil(lambda: not w.right_panel.current_model().is_loading, timeout=5000)
    w._set_active_panel(w.left_panel)
    w._test_dirs = (str(left_dir), str(right_dir))
    yield w
    w.close()


# ---------------------------------------------------------------------------
# Unified runtime feedback
# ---------------------------------------------------------------------------

def _a_stub_without_method(win: MainWindow) -> str:
    reg = get_registry()
    for name in reg.list_stubs():
        if not callable(getattr(win, "cmd_" + name[3:], None)):
            return name
    pytest.skip("every stub has a @stub_command method")


def test_stub_shows_status_message(win) -> None:
    name = _a_stub_without_method(win)
    win.statusBar().clearMessage()
    win.execute_command(name)
    assert win.statusBar().currentMessage() == f"{name} is not yet implemented."


def test_stub_command_method_does_not_double_fire(win) -> None:
    reg = get_registry()
    seen: list[str] = []

    def _record(name: str) -> None:
        seen.append(name)

    reg.stub_executed.connect(_record)
    try:
        # cm_ContextMenu is a @stub_command method on MainWindow: it shows its
        # own notice, so the registry-level signal must not fire as well.
        assert reg.is_stub("cm_ContextMenu")
        win.statusBar().clearMessage()
        win.execute_command("cm_ContextMenu")
        assert seen == []
        assert win.statusBar().currentMessage() == "cm_ContextMenu is not yet implemented."
    finally:
        reg.stub_executed.disconnect(_record)


# ---------------------------------------------------------------------------
# Alias binding
# ---------------------------------------------------------------------------

def test_all_aliases_are_implemented(win) -> None:
    reg = get_registry()
    for alias, method in METHOD_ALIASES.items():
        assert callable(getattr(win, method, None)), method
        assert reg.get_info(alias).status == "implemented", alias
    for alias in OPTIONS_PAGE_ALIASES:
        assert reg.get_info(alias).status == "implemented", alias


def test_options_page_aliases_match_dialog_pages(win) -> None:
    from atbcmder.ui.options.options_dialog import OptionsDialog
    dlg = OptionsDialog(win)
    try:
        titles = dlg._get_page_titles()
    finally:
        dlg.deleteLater()
    for alias, title in OPTIONS_PAGE_ALIASES.items():
        assert title in titles, (alias, title)


@pytest.mark.parametrize("alias", ["cm_SelectAll", "cm_GoToUp", "cm_CopyNames", "cm_TabsPopup"])
def test_method_alias_dispatches_to_target(win, monkeypatch, alias) -> None:
    target = METHOD_ALIASES[alias]
    mock = MagicMock()
    monkeypatch.setattr(win, target, mock)
    win.execute_command(alias)
    mock.assert_called_once_with()


def test_options_alias_opens_requested_page(win, monkeypatch) -> None:
    mock = MagicMock()
    monkeypatch.setattr(win, "cmd_Options", mock)
    win.execute_command("cm_OptionsHotKeys")
    mock.assert_called_once_with("Hotkeys")


def test_alias_ids_remain_registered(win) -> None:
    reg = get_registry()
    for alias in [*METHOD_ALIASES, *OPTIONS_PAGE_ALIASES]:
        assert reg.is_registered(alias)


# ---------------------------------------------------------------------------
# Tab helpers
# ---------------------------------------------------------------------------

def test_close_other_tabs_keeps_current_and_locked(win) -> None:
    panel = win.left_panel
    left, _ = win._test_dirs
    for _ in range(3):
        panel.add_tab(left)
    assert len(panel.tabs) == 4
    locked = panel.tabs[0]
    panel.set_tab_lock_mode(0, "locked", emit_command=False)
    panel.tab_widget.setCurrentIndex(2)
    current = panel.current_tab()
    win.cmd_CloseOtherTabs()
    assert panel.tabs == [locked, current] or set(panel.tabs) == {locked, current}
    assert panel.current_tab() is current
    assert "locked" in win.statusBar().currentMessage()


def test_close_other_tabs_single_tab_noop(win) -> None:
    panel = win.left_panel
    while len(panel.tabs) > 1:
        panel.close_tab(1, skip_confirm=True)
    win.cmd_CloseOtherTabs()
    assert len(panel.tabs) == 1


def _wait_path(qtbot, tab, expected: str) -> None:
    qtbot.waitUntil(lambda: tab.model.current_path == expected, timeout=5000)


def test_copy_tab_to_other_panel(win, qtbot) -> None:
    left, _ = win._test_dirs
    before = len(win.right_panel.tabs)
    win.cmd_CopyTabToOtherPanel()
    assert len(win.right_panel.tabs) == before + 1
    assert len(win.left_panel.tabs) == 1
    _wait_path(qtbot, win.right_panel.current_tab(), left)


def test_move_tab_refuses_last_tab(win) -> None:
    before = len(win.right_panel.tabs)
    win.cmd_MoveTabToOtherPanel()
    assert len(win.left_panel.tabs) == 1
    assert len(win.right_panel.tabs) == before
    assert win.statusBar().currentMessage() == "The last tab of a panel cannot be moved."


def test_move_tab_preserves_lock_and_switches_panel(win) -> None:
    left, _ = win._test_dirs
    panel = win.left_panel
    panel.add_tab(left)
    idx = panel.tab_widget.currentIndex()
    panel.set_tab_lock_mode(idx, "locked", emit_command=False)
    before = len(win.right_panel.tabs)
    win.cmd_MoveTabToOtherPanel()
    assert len(panel.tabs) == 1
    assert len(win.right_panel.tabs) == before + 1
    moved = win.right_panel.current_tab()
    assert moved.collect_tab_state().lock_mode == "locked"
    assert win.active_panel is win.right_panel


def test_search_result_tab_is_not_transferred(win, monkeypatch) -> None:
    tab = win.left_panel.current_tab()
    monkeypatch.setattr(type(tab.model), "current_path", property(lambda self: "search://query"))
    before = len(win.right_panel.tabs)
    win.cmd_CopyTabToOtherPanel()
    assert len(win.right_panel.tabs) == before


def test_new_tab_left_and_right(win) -> None:
    left_before = len(win.left_panel.tabs)
    right_before = len(win.right_panel.tabs)
    win.cmd_NewTabRight()
    win.cmd_NewTabLeft()
    assert len(win.left_panel.tabs) == left_before + 1
    assert len(win.right_panel.tabs) == right_before + 1


def test_duplicate_tab_inserts_next_to_current(win, qtbot) -> None:
    panel = win.left_panel
    left, _ = win._test_dirs
    win.execute_command("cm_Duplicatetab")
    assert len(panel.tabs) == 2
    assert panel.tab_widget.currentIndex() == 1
    _wait_path(qtbot, panel.current_tab(), left)


# ---------------------------------------------------------------------------
# Window / sort / hotlist
# ---------------------------------------------------------------------------

def test_window_state_commands(win, monkeypatch) -> None:
    calls: list[str] = []
    for name in ("showMaximized", "showMinimized", "showNormal"):
        monkeypatch.setattr(win, name, lambda n=name: calls.append(n))
    monkeypatch.setattr(win, "isVisible", lambda: True)
    monkeypatch.setattr(win, "isMinimized", lambda: False)
    monkeypatch.setattr(win, "isMaximized", lambda: True)
    win.cmd_MaximizeWindow()
    win.cmd_MinimizeWindow()
    win.cmd_RestoreWindow()
    assert calls == ["showMaximized", "showMinimized", "showNormal"]
    reg = get_registry()
    for cm in ("cm_MaximizeWindow", "cm_MinimizeWindow", "cm_RestoreWindow"):
        assert reg.get_info(cm).status == "implemented"


def test_sort_reverse_toggles_order(win) -> None:
    from PySide6.QtCore import Qt
    model = win.left_panel.current_model()
    start = model._sort_order
    win.execute_command("cm_SortReverse")
    assert model._sort_order != start
    win.execute_command("cm_SortReverse")
    assert model._sort_order == start
    assert start in (Qt.SortOrder.AscendingOrder, Qt.SortOrder.DescendingOrder)


class _FakeHotlist:
    def __init__(self) -> None:
        self.items: list[dict] = []
        self.saved = 0

    def get(self, *keys, default=None):
        return list(self.items)

    def set(self, *keys_and_value):
        self.items = list(keys_and_value[-1])

    def save(self) -> None:
        self.saved += 1


def test_add_dir_to_hotlist_dedupes(win, monkeypatch) -> None:
    import atbcmder.core.hotlist_config as hc
    import atbcmder.ui.hotlist_popup  # noqa: F401 - import before patching the class
    fake = _FakeHotlist()
    monkeypatch.setattr(hc, "HotlistConfig", lambda: fake)
    left, _ = win._test_dirs
    win.execute_command("cm_AddDirToHotlist")
    assert fake.items == [{"name": "left", "path": left}]
    assert "Added" in win.statusBar().currentMessage()
    win.execute_command("cm_DirectoryHotlistAdd")
    assert len(fake.items) == 1
    assert "already" in win.statusBar().currentMessage()
    assert fake.saved == 1


# ---------------------------------------------------------------------------
# Options pages
# ---------------------------------------------------------------------------

def test_hotkeys_page_hides_stubs_but_keeps_bound_stub(win) -> None:
    from atbcmder.ui.options.page_hotkeys import HotkeysPage
    reg = get_registry()
    page = HotkeysPage()
    try:
        page.load_settings()
        ctx = page.context_combo.currentData()
        stub = next(s for s in reg.list_stubs() if s != "cm_ContextMenu")
        page._bindings.setdefault(ctx, {})["Ctrl+Alt+Shift+F12"] = stub
        page._on_context_changed(page.context_combo.currentIndex())
        listed = {page.table.item(r, 0).text() for r in range(page.table.rowCount())}
        stubs_listed = {c for c in listed if reg.is_stub(c)}
        assert stubs_listed == {stub}
        assert set(reg.list_implemented()) <= listed
    finally:
        page.deleteLater()


def test_toolbar_picker_hides_stubs_and_keeps_legacy_text(win) -> None:
    from atbcmder.ui.options.page_toolbar import ToolbarOptionsPage
    reg = get_registry()
    page = ToolbarOptionsPage()
    try:
        combo = page.command_id_int
        items = [combo.itemText(i) for i in range(combo.count())]
        assert items
        assert not [c for c in items if reg.is_stub(c)]
        completer_items = combo.completer().model().stringList() if hasattr(combo.completer().model(), "stringList") else items
        assert not [c for c in completer_items if reg.is_stub(c)]
        stub = reg.list_stubs()[0]
        combo.setCurrentText(stub)
        assert combo.currentText() == stub
    finally:
        page.deleteLater()
