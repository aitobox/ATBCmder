"""Tests for tab context menu shortcut visibility and Command+K tab lock toggle."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QMenu

from atbcmder.core.cmd_registry import get_registry, reset_registry
from atbcmder.core.hotkeys import HotkeyManager
from atbcmder.core.i18n import tr
from atbcmder.core.tab_lock import (
    LOCK_DIRS_IN_NEW_TAB,
    LOCK_NO_NAVIGATION,
    LOCK_NORMAL,
    LOCK_PATH_RESETS,
    same_path,
)
from atbcmder.ui.main_window import MainWindow


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path, monkeypatch):
    monkeypatch.setattr("atbcmder.core.session_manager.SessionManager.load", lambda: None)
    monkeypatch.setattr("atbcmder.ui.main_window.MainWindow._show_release_notes", lambda *a, **kw: None)
    HotkeyManager._reset_instance()

    def mock_get(*keys, default=None):
        if any("path" in k for k in keys):
            return str(tmp_path)
        if keys and keys[-1] == "confirm_close_locked":
            return False
        return default

    with patch("atbcmder.core.config.Config.get", side_effect=mock_get):
        yield

    HotkeyManager._reset_instance()


@pytest.fixture
def window(qtbot, tmp_path):
    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    panel = win.left_panel
    qtbot.waitUntil(lambda: same_path(panel.current_model().current_path, str(tmp_path)), timeout=5000)
    yield win
    if hasattr(win, "_i18n_unsub") and callable(win._i18n_unsub):
        win._i18n_unsub()
    for p in (win.left_panel, win.right_panel):
        for t in p.tabs:
            if t.model._loader:
                t.model._loader.wait()


def _capture_tab_menu_actions(monkeypatch, panel, pos: QPoint) -> dict[str, object]:
    captured: dict[str, object] = {}
    orig_init = QMenu.__init__

    def mock_init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        if "menu" in captured:
            return

        def mock_exec(*a, **kw):
            captured["actions"] = {act.text(): act for act in self.actions()}
            return None

        captured["menu"] = self
        self.exec = mock_exec

    monkeypatch.setattr(QMenu, "__init__", mock_init)
    panel._show_tab_bar_context_menu(pos)
    return captured["actions"]


def test_toggle_lock_tab_command_registered_with_ctrl_k() -> None:
    reset_registry()
    try:
        import atbcmder.core.commands  # noqa: F401

        reg = get_registry()
        info = reg.get_info("cm_ToggleLockTab")
        assert info is not None
        assert info.default_shortcuts == ["Ctrl+K"]
        assert info.hotkey_context == "Main"

        for cmd_id in (
            "cm_SetTabOptionNormal",
            "cm_SetTabOptionLock",
            "cm_SetTabOptionLockWithSubdirs",
            "cm_SetTabOptionLockNoNavigation",
        ):
            assert reg.is_registered(cmd_id)

        mgr = HotkeyManager()
        assert mgr.command_for_key("Ctrl+K", "Main") == "cm_ToggleLockTab"
        assert mgr.keys_for_command("cm_ToggleLockTab", "Main") == ["Ctrl+K"]
    finally:
        reset_registry()
        import atbcmder.core.commands  # noqa: F401


def test_cmd_toggle_lock_tab_switches_lock_states(window) -> None:
    panel = window.left_panel
    tab = panel.current_tab()
    assert tab.lock_mode == LOCK_NORMAL

    window.cmd_ToggleLockTab()
    assert tab.lock_mode == LOCK_DIRS_IN_NEW_TAB

    window.cmd_ToggleLockTab()
    assert tab.lock_mode == LOCK_NORMAL

    window.cmd_SetTabOptionLockWithSubdirs()
    assert tab.lock_mode == LOCK_PATH_RESETS
    window.cmd_ToggleLockTab()
    assert tab.lock_mode == LOCK_NORMAL

    window.cmd_SetTabOptionLockNoNavigation()
    assert tab.lock_mode == LOCK_NO_NAVIGATION
    window.cmd_ToggleLockTab()
    assert tab.lock_mode == LOCK_NORMAL


def test_tab_context_menu_shortcuts_visible_even_when_macos_hides_by_default(window, monkeypatch) -> None:
    app = QApplication.instance()
    assert app is not None
    prev_attr = app.testAttribute(Qt.ApplicationAttribute.AA_DontShowShortcutsInContextMenus)
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowShortcutsInContextMenus, True)
    try:
        panel = window.left_panel
        pos = panel.tab_widget.tabBar().tabRect(0).center()
        actions = _capture_tab_menu_actions(monkeypatch, panel, pos)

        expected = {
            tr("New Tab"): QKeySequence("Ctrl+T"),
            tr("Close Tab"): QKeySequence("Ctrl+W"),
            tr("Save current tabs to a New Favorite Tabs"): QKeySequence("Ctrl+Shift+D"),
            tr("Lock this tab"): QKeySequence("Ctrl+K"),
        }
        for label, seq in expected.items():
            act = actions[label]
            assert act.shortcut() == seq
            assert act.shortcutContext() == Qt.ShortcutContext.WidgetShortcut
            assert act.isShortcutVisibleInContextMenu() is True

        assert actions[tr("Unlock tab")].shortcut().isEmpty()
    finally:
        app.setAttribute(Qt.ApplicationAttribute.AA_DontShowShortcutsInContextMenus, prev_attr)


def test_tab_context_menu_dynamic_toggle_shortcut_follows_lock_state(window, monkeypatch) -> None:
    panel = window.left_panel
    pos = panel.tab_widget.tabBar().tabRect(0).center()

    # Locked ("locked") -> Unlock tab gets Ctrl+K
    window.cmd_SetTabOptionLock()
    actions = _capture_tab_menu_actions(monkeypatch, panel, pos)
    assert actions[tr("Unlock tab")].shortcut() == QKeySequence("Ctrl+K")
    assert actions[tr("Unlock tab")].isShortcutVisibleInContextMenu() is True
    assert actions[tr("Lock this tab")].shortcut().isEmpty()

    # Locked ("locked_with_subdirs") -> Unlock tab still gets Ctrl+K
    window.cmd_SetTabOptionLockWithSubdirs()
    actions = _capture_tab_menu_actions(monkeypatch, panel, pos)
    assert actions[tr("Unlock tab")].shortcut() == QKeySequence("Ctrl+K")
    assert actions[tr("Unlock tab")].isShortcutVisibleInContextMenu() is True
    assert actions[tr("Lock this tab")].shortcut().isEmpty()


def test_tab_context_menu_custom_bindings_and_explicit_lock_override(window, monkeypatch) -> None:
    mgr = HotkeyManager()
    mgr.bind("Main", "Ctrl+Shift+R", "cm_RenameTab")
    mgr.bind("Main", "Ctrl+Alt+L", "cm_SetTabOptionLock")

    panel = window.left_panel
    pos = panel.tab_widget.tabBar().tabRect(0).center()
    actions = _capture_tab_menu_actions(monkeypatch, panel, pos)

    assert actions[tr("Rename Tab")].shortcut() == QKeySequence("Ctrl+Shift+R")
    assert actions[tr("Rename Tab")].isShortcutVisibleInContextMenu() is True
    assert actions[tr("Lock this tab")].shortcut() == QKeySequence("Ctrl+Alt+L")
    assert actions[tr("Lock this tab")].isShortcutVisibleInContextMenu() is True


def test_tab_context_menu_empty_bar_disables_lock_without_dynamic_shortcut(window, monkeypatch) -> None:
    panel = window.left_panel
    actions = _capture_tab_menu_actions(monkeypatch, panel, QPoint(9999, 9999))

    for label in (tr("Unlock tab"), tr("Lock this tab"), tr("Locked, but directory changes allowed")):
        act = actions[label]
        assert not act.isEnabled()
        assert act.shortcut().isEmpty()


def test_top_tabs_menu_syncs_lock_action_and_ctrl_k_works_without_opening_menu(window) -> None:
    assert "cm_ToggleLockTab" in window._cmd_actions
    assert window.act_toggle_lock_tab in window._cmd_actions["cm_ToggleLockTab"]
    assert window.act_toggle_lock_tab.shortcut() == QKeySequence("Ctrl+K")

    tab = window.left_panel.current_tab()
    assert tab.lock_mode == LOCK_NORMAL

    # Trigger repeatedly without opening the menu
    window.act_toggle_lock_tab.trigger()
    assert tab.lock_mode == LOCK_DIRS_IN_NEW_TAB
    window.act_toggle_lock_tab.trigger()
    assert tab.lock_mode == LOCK_NORMAL

    # Menu state refresh matches current tab lock mode
    window._update_tabs_menu_state()
    assert window.act_toggle_lock_tab.text() == tr("Lock this tab")
    assert window.act_lock_tab_subdirs.isChecked() is False

    window.cmd_SetTabOptionLockWithSubdirs()
    window._update_tabs_menu_state()
    assert window.act_toggle_lock_tab.text() == tr("Unlock tab")
    assert window.act_lock_tab_subdirs.isChecked() is True
