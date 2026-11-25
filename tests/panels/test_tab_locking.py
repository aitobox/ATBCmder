"""Tests for folder tab locking (issue #180)."""
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.session_manager import PanelState, SessionManager, SessionState, TabState
from atbcmder.core.tab_lock import same_path
from atbcmder.ui.main_window import MainWindow

_REAL_SESSION_LOAD = SessionManager.load  # the autouse fixture stubs it out for MainWindow


@pytest.fixture(autouse=True)
def mock_config_paths(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)

    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return str(tmp_path)
        if keys and keys[-1] == "confirm_close_locked":
            return False
        return default

    with patch("atbcmder.core.config.Config.get", side_effect=mock_get):
        yield


@pytest.fixture
def window(qtbot, tmp_path):
    (tmp_path / "base").mkdir()
    (tmp_path / "base" / "sub").mkdir()
    (tmp_path / "other").mkdir()
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    panel = win.left_panel
    qtbot.waitUntil(lambda: same_path(panel.current_model().current_path, str(tmp_path)), timeout=5000)
    yield win
    for p in (win.left_panel, win.right_panel):
        for t in p.tabs:
            if t.model._loader:
                t.model._loader.wait()


def _goto(qtbot, panel, path):
    panel.current_model().navigate_to(str(path))
    qtbot.waitUntil(lambda: same_path(panel.current_model().current_path, str(path)), timeout=5000)


# ---------------------------------------------------------------- model guard

def test_model_guard_vetoes_navigation_and_restores_history(qtbot, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    model = FileSystemModel()
    model.navigate_to(str(a))
    qtbot.waitUntil(lambda: model.current_path == str(a), timeout=5000)
    model.navigate_to(str(b))
    qtbot.waitUntil(lambda: model.current_path == str(b), timeout=5000)

    seen = []
    model.navigation_guard = lambda target: (seen.append(target), False)[1]
    before = model._nav_history.snapshot()
    assert model.history_back() is True  # request was made...
    assert model.current_path == str(b)  # ...but vetoed
    assert model._nav_history.snapshot() == before
    assert seen == [str(a)]

    model.navigate_to(str(a), bypass_guard=True)
    qtbot.waitUntil(lambda: model.current_path == str(a), timeout=5000)
    assert seen == [str(a)]  # guard not consulted when bypassed
    model.shutdown()


# ---------------------------------------------------------------- lock state

def test_locking_captures_base_path_and_unlock_clears_it(window, qtbot, tmp_path):
    panel = window.left_panel
    _goto(qtbot, panel, tmp_path / "base")
    window.cmd_SetTabOptionLock()
    tab = panel.current_tab()
    assert tab.lock_mode == "locked"
    assert same_path(tab.base_path, str(tmp_path / "base"))
    assert panel.tab_widget.tabText(0).startswith("*")
    window.cmd_SetTabOptionNormal()
    assert tab.lock_mode == "normal" and tab.base_path == ""
    assert not panel.tab_widget.tabText(0).startswith("*")


def test_strict_lock_opens_target_in_adjacent_tab(window, qtbot, tmp_path):
    panel = window.left_panel
    _goto(qtbot, panel, tmp_path / "base")
    panel.add_tab(str(tmp_path / "other"))  # tab at the end, to check adjacency
    panel.tab_widget.setCurrentIndex(0)
    window.cmd_SetTabOptionLock()
    locked = panel.tabs[0]

    locked.model.navigate_to(str(tmp_path / "base" / "sub"))

    assert same_path(locked.model.current_path, str(tmp_path / "base"))
    assert len(panel.tabs) == 3
    new_tab = panel.tabs[1]
    assert panel.current_tab() is new_tab
    qtbot.waitUntil(lambda: same_path(new_tab.model.current_path, str(tmp_path / "base" / "sub")), timeout=5000)


def test_strict_lock_parent_navigation_and_reuse(window, qtbot, tmp_path):
    panel = window.left_panel
    _goto(qtbot, panel, tmp_path / "base")
    window.cmd_SetTabOptionLock()
    locked = panel.current_tab()

    locked.model.navigate_parent()
    assert len(panel.tabs) == 2
    assert same_path(locked.model.current_path, str(tmp_path / "base"))

    # Navigating to the same target again reuses the unlocked tab already showing it.
    panel.tab_widget.setCurrentIndex(0)
    qtbot.waitUntil(lambda: same_path(panel.tabs[1].model.current_path, str(tmp_path)), timeout=5000)
    locked.model.navigate_parent()
    assert len(panel.tabs) == 2
    assert panel.current_tab() is panel.tabs[1]


def test_no_navigation_lock_refuses_changes(window, qtbot, tmp_path):
    panel = window.left_panel
    _goto(qtbot, panel, tmp_path / "base")
    window.cmd_SetTabOptionLockNoNavigation()
    panel.current_model().navigate_to(str(tmp_path / "other"))
    assert len(panel.tabs) == 1
    assert same_path(panel.current_model().current_path, str(tmp_path / "base"))


def test_dynamic_lock_allows_browsing_and_resets_on_reactivation(window, qtbot, tmp_path):
    panel = window.left_panel
    _goto(qtbot, panel, tmp_path / "base")
    window.cmd_SetTabOptionLockWithSubdirs()
    tab = panel.current_tab()

    _goto(qtbot, panel, tmp_path / "base" / "sub")
    assert len(panel.tabs) == 1  # in-place browsing, no new tab

    panel.add_tab(str(tmp_path / "other"))
    panel.tab_widget.setCurrentIndex(0)
    qtbot.waitUntil(lambda: same_path(tab.model.current_path, str(tmp_path / "base")), timeout=5000)


def test_dynamic_lock_resets_on_active_tab_reclick(window, qtbot, tmp_path):
    panel = window.left_panel
    panel.add_tab(str(tmp_path))  # make the tab bar visible
    panel.tab_widget.setCurrentIndex(0)
    _goto(qtbot, panel, tmp_path / "base")
    window.cmd_SetTabOptionLockWithSubdirs()
    _goto(qtbot, panel, tmp_path / "base" / "sub")

    bar = panel.tab_widget.tabBar()
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=bar.tabRect(0).center())
    qtbot.waitUntil(lambda: same_path(panel.current_model().current_path, str(tmp_path / "base")), timeout=5000)


def test_dynamic_lock_root_command_returns_to_base(window, qtbot, tmp_path):
    panel = window.left_panel
    _goto(qtbot, panel, tmp_path / "base")
    window.cmd_SetTabOptionLockWithSubdirs()
    _goto(qtbot, panel, tmp_path / "base" / "sub")
    window.cmd_ChangeDirToRoot()
    qtbot.waitUntil(lambda: same_path(panel.current_model().current_path, str(tmp_path / "base")), timeout=5000)


def test_context_menu_lock_actions(window, qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMenu
    from atbcmder.core.i18n import tr

    panel = window.left_panel
    captured = {}

    orig_init = QMenu.__init__

    def mock_init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        if "menu" in captured:
            return  # only the top-level tab menu is captured

        def mock_exec(*a, **kw):
            captured["actions"] = {act.text(): act for act in self.actions()}
            return None

        captured["menu"] = self
        self.exec = mock_exec

    monkeypatch.setattr(QMenu, "__init__", mock_init)
    panel._show_tab_bar_context_menu(panel.tab_widget.tabBar().tabRect(0).center())
    actions = captured["actions"]
    for label in (tr("Unlock tab"), tr("Lock this tab"), tr("Locked, but directory changes allowed")):
        assert label in actions and actions[label].isCheckable()
    assert actions[tr("Unlock tab")].isChecked()
    actions[tr("Locked, but directory changes allowed")].trigger()
    assert panel.tabs[0].lock_mode == "locked_with_subdirs"


def test_tab_state_carries_lock(window, qtbot, tmp_path):
    panel = window.left_panel
    _goto(qtbot, panel, tmp_path / "base")
    window.cmd_SetTabOptionLockWithSubdirs()
    _goto(qtbot, panel, tmp_path / "base" / "sub")
    state = panel.collect_state()
    assert state.tabs[0].lock_mode == "locked_with_subdirs"
    assert same_path(state.tabs[0].base_path, str(tmp_path / "base"))

    panel.restore_state(PanelState(tabs=[TabState(str(tmp_path / "base"), "normal", 0, "asc",
                                                  lock_mode="locked", base_path=str(tmp_path / "base"))],
                                   active_tab=0))
    qtbot.waitUntil(lambda: same_path(panel.current_model().current_path, str(tmp_path / "base")), timeout=5000)
    assert panel.current_tab().lock_mode == "locked"
    assert len(panel.tabs) == 1


# ---------------------------------------------------------------- session XML

def _session(tabs):
    return SessionState(None, None, 800, 600, False, 0.5,
                        left=PanelState(tabs=tabs, active_tab=0),
                        right=PanelState(tabs=[TabState("/tmp", "normal", 0, "asc")], active_tab=0))


def test_session_round_trip_restores_lock_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "s.xml")
    monkeypatch.setattr(SessionManager, "load", _REAL_SESSION_LOAD)
    base = tmp_path / "base"
    sub = base / "sub"
    sub.mkdir(parents=True)
    SessionManager.save(_session([
        TabState(str(sub), "normal", 0, "asc", lock_mode="locked_with_subdirs", base_path=str(base)),
        TabState(str(tmp_path), "normal", 0, "asc"),
    ]))
    loaded = SessionManager.load()
    first, second = loaded.left.tabs
    assert first.lock_mode == "locked_with_subdirs"
    assert first.path == str(base)  # restarts on the lock path
    assert first.base_path == str(base)
    assert second.lock_mode == "normal" and second.base_path == ""


def test_session_missing_base_path_relocks_on_restored_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "s.xml")
    monkeypatch.setattr(SessionManager, "load", _REAL_SESSION_LOAD)
    SessionManager.save(_session([
        TabState(str(tmp_path), "normal", 0, "asc", lock_mode="locked", base_path=str(tmp_path / "gone")),
    ]))
    tab = SessionManager.load().left.tabs[0]
    assert tab.lock_mode == "locked"
    assert tab.path == str(tmp_path) and tab.base_path == str(tmp_path)


def test_session_invalid_lock_mode_falls_back_to_normal(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(SessionManager, "SESSION_FILE", tmp_path / "s.xml")
    monkeypatch.setattr(SessionManager, "load", _REAL_SESSION_LOAD)
    SessionManager.save(_session([TabState(str(tmp_path), "normal", 0, "asc", lock_mode="bogus", base_path="x")]))
    tab = SessionManager.load().left.tabs[0]
    assert tab.lock_mode == "normal" and tab.base_path == ""


def test_same_path_helper() -> None:
    assert same_path("/a/b/", "/a/b")
    assert same_path("vfs:///x.zip/", "vfs:///x.zip")
    assert not same_path("", "/a")
    assert not same_path(os.sep + "a", os.sep + "b")
