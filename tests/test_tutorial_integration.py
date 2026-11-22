"""
Integration tests for Interactive Tutorial in MainWindow, Help Menu, and main entrypoint.
"""

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QDialog

from atbcmder.core.config import Config
from atbcmder.ui.main_window import MainWindow


@pytest.fixture
def main_win(qapp, qtbot):
    with patch("atbcmder.core.config.Config.save"):
        win = MainWindow()
        qtbot.addWidget(win)
        yield win
        win.close()


def test_tutorial_action_in_help_menu(main_win):
    """Verify MainWindow has cmd_Tutorial and Help menu contains tutorial action."""
    win = main_win
    assert hasattr(win, "cmd_Tutorial")
    assert callable(win.cmd_Tutorial)

    # Verify action in menu
    actions = win.findChildren(QAction)
    tutorial_actions = [
        a for a in actions if "Tutorial" in a.text() or "教程" in a.text()
    ]
    assert len(tutorial_actions) > 0, "Tutorial action should be present in Help menu"

    action = tutorial_actions[0]
    assert action.isEnabled()

    action.trigger()
    assert win._tutorial_engine is not None
    assert win._tutorial_engine.is_running
    win._tutorial_engine.stop()


def test_execute_command_emits_command_executed(main_win, qtbot):
    """Verify that execute_command emits command_executed signal."""
    assert hasattr(main_win, "command_executed")

    received = []
    main_win.command_executed.connect(received.append)

    # Execute a standard command
    main_win.execute_command("cm_SwitchPanel")

    assert "cm_SwitchPanel" in received


def test_cmd_tutorial_starts_engine_and_overlay(main_win, qtbot):
    """Verify calling cmd_Tutorial initializes the engine, connects signals, and starts overlay."""
    main_win.show()

    main_win.cmd_Tutorial()

    assert hasattr(main_win, "_tutorial_engine")
    engine = main_win._tutorial_engine
    assert engine is not None
    assert engine.is_running is True
    assert engine.overlay is not None
    assert engine.overlay.isVisible()

    # Calling cmd_Tutorial again restarts or maintains the running engine without creating duplicate
    main_win.cmd_Tutorial()
    assert main_win._tutorial_engine is engine
    assert engine.is_running is True

    # Stop engine cleanly
    engine.stop()
    assert engine.is_running is False


def test_main_window_close_event_stops_tutorial(main_win):
    """Verify closing MainWindow stops a running tutorial engine cleanly."""
    main_win.cmd_Tutorial()
    assert main_win._tutorial_engine.is_running is True

    main_win.close()
    assert main_win._tutorial_engine.is_running is False


def test_main_first_run_tutorial_logic_accepted():
    """Verify first-run tutorial check when user accepts."""
    from atbcmder.main import _check_first_run_tutorial

    cfg = Config()
    cfg.set("tutorial", "welcome_shown", False)

    mock_dialog_instance = MagicMock()
    mock_dialog_instance.exec.return_value = QDialog.DialogCode.Accepted
    mock_dialog_cls = MagicMock(return_value=mock_dialog_instance)

    mock_win = MagicMock()

    with patch(
        "atbcmder.ui.tutorial.tutorial_welcome_dialog.TutorialWelcomeDialog",
        mock_dialog_cls,
    ), patch("PySide6.QtCore.QTimer.singleShot") as mock_timer, patch(
        "atbcmder.core.config.Config.save"
    ):
        _check_first_run_tutorial(cfg, mock_win)

    assert cfg.get("tutorial", "welcome_shown") is True
    mock_dialog_cls.assert_called_once_with(mock_win)
    mock_dialog_instance.exec.assert_called_once()
    mock_timer.assert_called_once_with(200, mock_win.cmd_Tutorial)


def test_main_first_run_tutorial_logic_already_shown():
    """Verify first-run tutorial check is skipped when already shown."""
    from atbcmder.main import _check_first_run_tutorial

    cfg = Config()
    cfg.set("tutorial", "welcome_shown", True)

    mock_dialog_cls = MagicMock()
    mock_win = MagicMock()

    with patch(
        "atbcmder.ui.tutorial.tutorial_welcome_dialog.TutorialWelcomeDialog",
        mock_dialog_cls,
    ):
        _check_first_run_tutorial(cfg, mock_win)

    mock_dialog_cls.assert_not_called()


def test_cm_change_dir_to_parent_emits_command_and_advances_tutorial(main_win, qtbot):
    """Verify that Cmd+Up / Backspace / Up button routes through cm_ChangeDirToParent and emits signal."""
    win = main_win
    win.show()

    executed_cmds = []
    win.command_executed.connect(executed_cmds.append)

    active_panel = win.active_panel
    assert active_panel is not None
    assert hasattr(active_panel, "btn_up")

    # 1. Test clicking btn_up
    active_panel.btn_up.click()
    assert "cm_ChangeDirToParent" in executed_cmds

    # 2. Test sending Cmd+Up key event to FileView
    executed_cmds.clear()
    view = active_panel.current_view()
    assert view is not None
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent

    # macOS cocoa key event for Cmd+Up has ControlModifier | KeypadModifier
    event_cmd_up = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Up,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.KeypadModifier,
    )
    view.keyPressEvent(event_cmd_up)
    assert "cm_ChangeDirToParent" in executed_cmds

    # 3. Test sending Backspace key event to FileView
    executed_cmds.clear()
    event_backspace = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Backspace,
        Qt.KeyboardModifier.NoModifier,
    )
    view.keyPressEvent(event_backspace)
    assert "cm_ChangeDirToParent" in executed_cmds

    # 4. Test Tutorial Engine auto-advance on cm_ChangeDirToParent
    win.cmd_Tutorial()
    engine = win._tutorial_engine
    assert engine.is_running
    parent_idx = next(i for i, s in enumerate(engine._steps) if s.id == "nav_parent")
    engine.start(parent_idx)
    assert engine.current_step.id == "nav_parent"

    # Simulate command execution
    win.execute_command("cm_ChangeDirToParent")
    qtbot.waitUntil(lambda: engine.current_index == parent_idx + 1, timeout=6000)
    assert engine.current_index == parent_idx + 1
    engine.stop()


def test_nav_hotlist_emits_command_and_advances_tutorial(main_win, qtbot):
    """Verify that clicking btn_hotlist or calling cmd_DirHotList emits cm_DirHotList and advances tutorial."""
    win = main_win
    win.show()

    executed_cmds = []
    win.command_executed.connect(executed_cmds.append)

    active_panel = win.active_panel
    assert active_panel is not None
    assert hasattr(active_panel, "btn_hotlist")

    # 1. Test clicking btn_hotlist
    active_panel.btn_hotlist.click()
    assert "cm_DirHotList" in executed_cmds

    # Close popup if opened
    if hasattr(active_panel, "_hotlist_popup") and active_panel._hotlist_popup:
        try:
            active_panel._hotlist_popup.close()
        except Exception:
            pass
        active_panel._hotlist_popup = None

    # 2. Test Tutorial Engine auto-advance on cm_DirHotList
    win.cmd_Tutorial()
    engine = win._tutorial_engine
    assert engine.is_running

    hotlist_idx = next(i for i, s in enumerate(engine._steps) if s.id == "nav_hotlist")
    engine.start(hotlist_idx)
    assert engine.current_step.id == "nav_hotlist"
    assert engine.resolve_target_rect(engine.current_step) is not None

    # Simulate command execution
    win.execute_command("cm_DirHotList")
    qtbot.waitUntil(lambda: engine.current_index == hotlist_idx + 1, timeout=6000)
    assert engine.current_index == hotlist_idx + 1
    assert engine.current_step.id == "tab_favorite"

    engine.stop()
    if hasattr(active_panel, "_hotlist_popup") and active_panel._hotlist_popup:
        try:
            active_panel._hotlist_popup.close()
        except Exception:
            pass
        active_panel._hotlist_popup = None


def test_nav_quick_search_emits_command_and_advances_tutorial(main_win, qtbot):
    """Verify that cmd_QuickSearch emits cm_QuickSearch and advances tutorial."""
    win = main_win
    win.show()

    executed_cmds = []
    win.command_executed.connect(executed_cmds.append)

    active_panel = win.active_panel
    assert active_panel is not None
    assert hasattr(active_panel, "quick_search_overlay")

    # 1. Test cmd_QuickSearch
    win.cmd_QuickSearch()
    assert "cm_QuickSearch" in executed_cmds
    assert active_panel.quick_search_overlay.isVisible()

    # 2. Test Tutorial Engine auto-advance on cm_QuickSearch
    win.cmd_Tutorial()
    engine = win._tutorial_engine
    assert engine.is_running

    quick_idx = next(i for i, s in enumerate(engine._steps) if s.id == "nav_quick_search")
    engine.start(quick_idx)
    assert engine.current_step.id == "nav_quick_search"
    assert engine.resolve_target_rect(engine.current_step) is not None

    # Simulate command execution
    win.execute_command("cm_QuickSearch")
    qtbot.waitUntil(lambda: engine.current_index == quick_idx + 1, timeout=6000)
    assert engine.current_index == quick_idx + 1
    assert engine.current_step.id == "view_thumbnails"

    # Verify overlay closed on transition
    assert not active_panel.quick_search_overlay.isVisible()

    engine.stop()


def test_nav_history_list_emits_command_and_advances_tutorial(main_win, qtbot):
    """Verify that nav_history_list targets active_panel.btn_history and advances on cm_DirHistory."""
    win = main_win
    win.show()

    executed_cmds = []
    win.command_executed.connect(executed_cmds.append)

    active_panel = win.active_panel
    assert active_panel is not None
    assert hasattr(active_panel, "btn_history")

    win.cmd_Tutorial()
    engine = win._tutorial_engine
    assert engine.is_running

    history_idx = next(i for i, s in enumerate(engine._steps) if s.id == "nav_history_list")
    engine.start(history_idx)
    assert engine.current_step.id == "nav_history_list"
    assert engine.current_step.target_name == "active_panel.btn_history"

    rect = engine.resolve_target_rect(engine.current_step)
    assert rect is not None
    assert rect.isValid() and not rect.isEmpty()

    # Simulate command execution
    win.execute_command("cm_DirHistory")
    qtbot.waitUntil(lambda: engine.current_index == history_idx + 1, timeout=6000)
    assert engine.current_index == history_idx + 1

    engine.stop()


def test_tab_lock_emits_command_and_advances_tutorial(main_win, qtbot):
    """Verify tab_lock step advances on cm_ToggleLockTab and restores normal tab lock afterwards."""
    from atbcmder.core.tab_lock import LOCK_DIRS_IN_NEW_TAB, LOCK_NORMAL

    win = main_win
    win.show()
    active_panel = win.active_panel
    assert active_panel.current_tab().lock_mode == LOCK_NORMAL

    win.cmd_Tutorial()
    engine = win._tutorial_engine
    lock_idx = next(i for i, s in enumerate(engine._steps) if s.id == "tab_lock")
    engine.start(lock_idx)
    assert engine.current_step.id == "tab_lock"

    win.cmd_ToggleLockTab()
    assert active_panel.current_tab().lock_mode == LOCK_DIRS_IN_NEW_TAB
    qtbot.waitUntil(lambda: engine.current_index == lock_idx + 1, timeout=6000)
    assert engine.current_step.id == "nav_hotlist"
    assert active_panel.current_tab().lock_mode == LOCK_NORMAL
    engine.stop()


def test_nav_edit_path_emits_command_and_advances_tutorial(main_win, qtbot):
    """Verify clicking btn_edit_path advances nav_edit_path and dismisses inline edit on transition."""
    win = main_win
    win.show()
    active_panel = win.active_panel
    assert hasattr(active_panel, "btn_edit_path")

    win.cmd_Tutorial()
    engine = win._tutorial_engine
    edit_idx = next(i for i, s in enumerate(engine._steps) if s.id == "nav_edit_path")
    engine.start(edit_idx)
    assert engine.current_step.id == "nav_edit_path"

    rect = engine.resolve_target_rect(engine.current_step)
    assert rect is not None and rect.isValid() and not rect.isEmpty()

    active_panel.btn_edit_path.click()
    assert active_panel.breadcrumb_bar.is_editing is True
    qtbot.waitUntil(lambda: engine.current_index == edit_idx + 1, timeout=6000)
    assert engine.current_step.id == "nav_history_prev"
    assert active_panel.breadcrumb_bar.is_editing is False
    engine.stop()


def test_tab_favorite_suppresses_modal_and_disk_analyze_shortcut_free(main_win, qtbot, monkeypatch):
    """Verify tab_favorite does not block on QInputDialog and act_disk_analyze has no Ctrl+Shift+D."""
    from PySide6.QtWidgets import QInputDialog

    win = main_win
    win.show()

    for act in win.tools_menu.actions():
        if "Disk Usage" in act.text() or "磁盘空间" in act.text():
            assert act.shortcut().isEmpty()

    called = []
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: (called.append(True), ("", False))[1])

    win.cmd_Tutorial()
    engine = win._tutorial_engine
    fav_idx = next(i for i, s in enumerate(engine._steps) if s.id == "tab_favorite")
    engine.start(fav_idx)
    assert engine.current_step.id == "tab_favorite"

    win.cmd_SaveFavoriteTabs()
    assert called == []
    qtbot.waitUntil(lambda: engine.current_index == fav_idx + 1, timeout=6000)
    assert engine.current_step.id == "nav_drive"
    engine.stop()

