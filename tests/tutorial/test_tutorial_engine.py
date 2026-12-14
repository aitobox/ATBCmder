"""
Unit tests for TutorialEngine state machine, target resolution, and overlay management.
"""

from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton, QToolBar, QWidget
import pytest

from atbcmder.core.config import Config
from atbcmder.ui.tutorial.tutorial_engine import TutorialEngine
from atbcmder.ui.tutorial.tutorial_steps import TutorialStep
from tests._platform import pretend_platform


def test_tutorial_engine_transitions(qtbot):
    """Verify basic forward progression and interactive command matching."""
    win = QMainWindow()
    qtbot.addWidget(win)

    mock_steps = [
        TutorialStep("s1", "ch1", "Title 1", "Desc 1", "target1", "observe"),
        TutorialStep(
            "s2",
            "ch1",
            "Title 2",
            "Desc 2",
            "target2",
            "interactive",
            expected_command="cm_NewTab",
        ),
    ]

    engine = TutorialEngine(win)
    engine._steps = mock_steps
    engine.start()
    assert engine.current_index == 0
    assert engine.is_running
    assert not engine.is_finished

    engine.next_step()
    assert engine.current_index == 1

    # Trigger matching command — now uses 400ms QTimer delay before advancing
    engine.handle_command_executed("cm_NewTab")
    qtbot.wait(500)  # wait for 400ms QTimer.singleShot to fire
    assert engine.is_finished or engine.current_index > 1


def test_tutorial_engine_prev_step(qtbot):
    """Verify navigating backwards and boundary clamping at index 0."""
    win = QMainWindow()
    qtbot.addWidget(win)

    mock_steps = [
        TutorialStep("s1", "ch1", "Step 1", "Desc 1", "target1", "observe"),
        TutorialStep("s2", "ch1", "Step 2", "Desc 2", "target2", "observe"),
        TutorialStep("s3", "ch1", "Step 3", "Desc 3", "target3", "observe"),
    ]

    engine = TutorialEngine(win)
    engine._steps = mock_steps
    engine.start()

    # Step forward twice
    engine.next_step()
    assert engine.current_index == 1
    engine.next_step()
    assert engine.current_index == 2

    # Step back
    engine.prev_step()
    assert engine.current_index == 1

    engine.prev_step()
    assert engine.current_index == 0

    # Cannot step back below 0
    engine.prev_step()
    assert engine.current_index == 0


def test_tutorial_engine_skip_and_stop(qtbot):
    """Verify skip advances to next step and stop terminates tour without finishing."""
    win = QMainWindow()
    qtbot.addWidget(win)

    mock_steps = [
        TutorialStep("s1", "ch1", "Step 1", "Desc 1", "target1", "interactive"),
        TutorialStep("s2", "ch1", "Step 2", "Desc 2", "target2", "observe"),
    ]

    engine = TutorialEngine(win)
    engine._steps = mock_steps
    engine.start()

    assert engine.current_index == 0
    engine.skip_step()
    assert engine.current_index == 1

    # Stopping mid-way
    engine.stop()
    assert not engine.is_running
    assert not engine.is_finished
    assert not engine.overlay.isVisible()


def test_tutorial_engine_finish_and_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qtbot):
    """Verify finish updates config persistence and hides overlay."""
    cfg_file = tmp_path / "atbcmder.xml"
    monkeypatch.setattr("atbcmder.core.config._CONFIG_DIR", tmp_path)
    monkeypatch.setattr("atbcmder.core.config._CONFIG_FILE", cfg_file)
    monkeypatch.setattr("atbcmder.core.config.resolve_config_directory", lambda: tmp_path)
    Config._instance = None

    win = QMainWindow()
    qtbot.addWidget(win)

    mock_steps = [
        TutorialStep("s1", "ch1", "Step 1", "Desc 1", "window_center", "observe"),
    ]

    engine = TutorialEngine(win)
    engine._steps = mock_steps
    engine.start()

    # Next step on final step finishes tutorial
    engine.next_step()
    assert engine.is_finished
    assert not engine.is_running
    assert not engine.overlay.isVisible()

    cfg = Config()
    assert cfg.get("tutorial", "completed") is True


def test_tutorial_engine_command_matching(qtbot):
    """Verify command execution auto-advances only when expected command matches in interactive mode."""
    win = QMainWindow()
    qtbot.addWidget(win)

    mock_steps = [
        TutorialStep("s1", "ch1", "Step 1", "Desc 1", "target1", "observe", expected_command="cm_Copy"),
        TutorialStep("s2", "ch1", "Step 2", "Desc 2", "target2", "interactive", expected_command="cm_NewTab"),
        TutorialStep("s3", "ch1", "Step 3", "Desc 3", "target3", "interactive", expected_command="cm_CloseTab"),
    ]

    engine = TutorialEngine(win)
    engine._steps = mock_steps
    engine.start()

    # s1 is observe mode: matching command should NOT advance
    engine.handle_command_executed("cm_Copy")
    assert engine.current_index == 0

    engine.next_step()
    assert engine.current_index == 1

    # s2 is interactive with expected_command="cm_NewTab": wrong command does not advance
    engine.handle_command_executed("cm_WrongCommand")
    assert engine.current_index == 1

    # Correct command advances — now via 400ms timer
    engine.handle_command_executed("cm_NewTab")
    qtbot.wait(500)  # wait for 400ms QTimer.singleShot to fire
    assert engine.current_index == 2

    # Not running should ignore commands
    engine.stop()
    engine.handle_command_executed("cm_CloseTab")
    assert engine.current_index == 2


def test_tutorial_engine_target_resolution(qtbot):
    """Test resolution of various target names on MainWindow."""
    win = QMainWindow()
    win.resize(1000, 700)
    qtbot.addWidget(win)

    # Setup mock UI attributes on win
    left_panel = QWidget(win)
    left_panel.setObjectName("left_panel")
    left_panel.setGeometry(10, 50, 480, 500)
    win.left_panel = left_panel

    right_panel = QWidget(win)
    right_panel.setObjectName("right_panel")
    right_panel.setGeometry(510, 50, 480, 500)
    win.right_panel = right_panel

    # Active panel child widgets
    tab_widget = QWidget(left_panel)
    tab_widget.setGeometry(0, 0, 480, 30)
    left_panel.tab_widget = tab_widget

    tab_bar = QWidget(left_panel)
    tab_bar.setGeometry(0, 0, 120, 25)
    left_panel.tab_bar = tab_bar

    drive_combo = QWidget(left_panel)
    drive_combo.setGeometry(0, 35, 120, 25)
    left_panel.drive_combo = drive_combo

    breadcrumb_bar = QWidget(left_panel)
    breadcrumb_bar.setGeometry(130, 35, 350, 25)
    left_panel.breadcrumb_bar = breadcrumb_bar

    btn_history = QWidget(left_panel)
    btn_history.setGeometry(80, 35, 24, 24)
    left_panel.btn_history = btn_history

    win.active_panel = left_panel

    # FKeys: list of tuples (msgid, btn)
    f5_btn = QPushButton("F5 Copy", win)
    f5_btn.setGeometry(10, 650, 60, 25)
    f7_btn = QPushButton("F7 Mkdir", win)
    f7_btn.setGeometry(80, 650, 60, 25)
    win._fkey_buttons = [("F5 Copy", f5_btn), ("F7 Mkdir", f7_btn)]

    # Main toolbar & middle toolbar
    main_toolbar = QToolBar("Main Toolbar", win)
    main_toolbar.setGeometry(0, 0, 1000, 35)
    win.main_toolbar = main_toolbar

    middle_toolbar = QWidget(win)
    middle_toolbar.setGeometry(490, 50, 20, 500)
    win.middle_toolbar_bar = middle_toolbar

    win.show()

    engine = TutorialEngine(win)

    # Test left_panel
    s_left = TutorialStep("1", "c", "t", "d", "left_panel", "observe")
    rect_left = engine.resolve_target_rect(s_left)
    assert rect_left is not None
    assert rect_left.width() == 480
    assert rect_left.height() == 500

    # Test right_panel
    s_right = TutorialStep("2", "c", "t", "d", "right_panel", "observe")
    rect_right = engine.resolve_target_rect(s_right)
    assert rect_right is not None
    assert rect_right.width() == 480

    # Test active_panel.tab_widget
    s_tab = TutorialStep("3", "c", "t", "d", "active_panel.tab_widget", "interactive")
    rect_tab = engine.resolve_target_rect(s_tab)
    assert rect_tab is not None
    assert rect_tab.width() == 480
    assert rect_tab.height() == 30

    # Test active_panel.tab_bar
    s_tab_bar = TutorialStep("3b", "c", "t", "d", "active_panel.tab_bar", "interactive")
    rect_tab_bar = engine.resolve_target_rect(s_tab_bar)
    assert rect_tab_bar is not None
    assert rect_tab_bar.width() == 120
    assert rect_tab_bar.height() == 25

    # Test active_panel.drive_combo
    s_drive = TutorialStep("4", "c", "t", "d", "active_panel.drive_combo", "interactive")
    rect_drive = engine.resolve_target_rect(s_drive)
    assert rect_drive is not None
    assert rect_drive.width() == 120

    # Test active_panel.breadcrumb_bar
    s_bread = TutorialStep("5", "c", "t", "d", "active_panel.breadcrumb_bar", "interactive")
    rect_bread = engine.resolve_target_rect(s_bread)
    assert rect_bread is not None
    assert rect_bread.width() == 350

    # Test active_panel.btn_history
    s_hist = TutorialStep("5b", "c", "t", "d", "active_panel.btn_history", "interactive")
    rect_hist = engine.resolve_target_rect(s_hist)
    assert rect_hist is not None
    assert rect_hist.width() == 24
    assert rect_hist.height() == 24

    # Test fkey_F5 and fkey_F7
    s_f5 = TutorialStep("6", "c", "t", "d", "fkey_F5", "observe")
    rect_f5 = engine.resolve_target_rect(s_f5)
    assert rect_f5 is not None
    assert rect_f5.width() == 60

    s_f7 = TutorialStep("7", "c", "t", "d", "fkey_F7", "observe")
    rect_f7 = engine.resolve_target_rect(s_f7)
    assert rect_f7 is not None
    assert rect_f7.width() == 60

    # Test main_toolbar and middle_toolbar
    s_mtb = TutorialStep("8", "c", "t", "d", "main_toolbar", "observe")
    rect_mtb = engine.resolve_target_rect(s_mtb)
    assert rect_mtb is not None

    s_mid = TutorialStep("9", "c", "t", "d", "middle_toolbar", "interactive")
    rect_mid = engine.resolve_target_rect(s_mid)
    assert rect_mid is not None
    assert rect_mid.width() == 20

    # Test menu_tools and menu_view attached to menuBar
    tools_menu = win.menuBar().addMenu("&Tools")
    win.tools_menu = tools_menu
    show_menu = win.menuBar().addMenu("&Show")
    win.show_menu = show_menu
    win.menuBar().setNativeMenuBar(False)
    win.show()

    s_tools = TutorialStep("tools_step", "ch_tools", "Tools", "Desc", "menu_tools", "observe")
    rect_tools = engine.resolve_target_rect(s_tools)
    assert rect_tools is not None
    assert rect_tools.isValid()
    assert not rect_tools.isEmpty()

    s_show = TutorialStep("show_step", "ch_views", "Show", "Desc", "menu_view", "interactive")
    rect_show = engine.resolve_target_rect(s_show)
    assert rect_show is not None
    assert rect_show.isValid()
    assert not rect_show.isEmpty()
    assert rect_tools.x() != rect_show.x()

    # Test window_center / center -> None
    s_center = TutorialStep("10", "c", "t", "d", "window_center", "observe")
    assert engine.resolve_target_rect(s_center) is None

    # Test unknown target -> None
    s_unk = TutorialStep("11", "c", "t", "d", "non_existent_target_xyz", "observe")
    assert engine.resolve_target_rect(s_unk) is None

    # Test mapTo exception cleanly falls back to None (center-screen placement)
    s_err = TutorialStep("12", "c", "t", "d", "left_panel", "observe")
    with patch.object(win.left_panel, "mapTo", side_effect=RuntimeError("Coordinate mapping failed")):
        assert engine.resolve_target_rect(s_err) is None


def test_tutorial_engine_overlay_card_wiring(qtbot):
    """Verify card signals directly invoke engine transitions."""
    win = QMainWindow()
    qtbot.addWidget(win)

    mock_steps = [
        TutorialStep("s1", "ch1", "Step 1", "Desc 1", "window_center", "interactive"),
        TutorialStep("s2", "ch1", "Step 2", "Desc 2", "window_center", "observe"),
        TutorialStep("s3", "ch1", "Step 3", "Desc 3", "window_center", "observe"),
    ]

    engine = TutorialEngine(win)
    engine._steps = mock_steps
    engine.start()

    assert engine.current_index == 0

    # Next via card signal
    engine.overlay.card.next_requested.emit()
    assert engine.current_index == 1

    # Back via card signal
    engine.overlay.card.back_requested.emit()
    assert engine.current_index == 0

    # Skip via card signal
    engine.overlay.card.skip_requested.emit()
    assert engine.current_index == 1

    # Exit via card signal
    engine.overlay.card.exit_requested.emit()
    assert not engine.is_running


def test_tutorial_engine_empty_steps(qtbot):
    """Verify handling of empty steps list."""
    win = QMainWindow()
    qtbot.addWidget(win)

    engine = TutorialEngine(win)
    engine._steps = []
    engine.start()

    assert not engine.is_running
    assert engine.is_finished
    assert engine.current_step is None
    assert engine.total_steps == 0


def test_tutorial_engine_default_steps_and_properties(qtbot):
    """Verify default steps initialization and properties."""
    win = QMainWindow()
    qtbot.addWidget(win)

    engine = TutorialEngine(win)
    assert engine.total_steps >= 20
    assert engine.current_index == 0
    assert not engine.is_running
    assert not engine.is_finished

    engine.start()
    assert engine.is_running
    assert engine.current_step is not None
    assert engine.current_step.id == "dual_panel_intro"


def test_tutorial_engine_signals(qtbot):
    """Verify engine signals: step_changed, command_matched, finished, stopped."""
    win = QMainWindow()
    qtbot.addWidget(win)

    mock_steps = [
        TutorialStep("s1", "ch1", "Step 1", "Desc 1", "window_center", "interactive", expected_command="cm_NewTab"),
        TutorialStep("s2", "ch1", "Step 2", "Desc 2", "window_center", "observe"),
    ]

    engine = TutorialEngine(win)
    engine._steps = mock_steps

    step_changed_spy = []
    engine.step_changed.connect(lambda idx, step: step_changed_spy.append((idx, step.id)))

    cmd_matched_spy = []
    engine.command_matched.connect(lambda cmd: cmd_matched_spy.append(cmd))

    finished_spy = []
    engine.finished.connect(lambda: finished_spy.append(True))

    stopped_spy = []
    engine.stopped.connect(lambda: stopped_spy.append(True))

    engine.start()
    assert len(step_changed_spy) == 1
    assert step_changed_spy[-1] == (0, "s1")

    # Command matched — advances after 400ms timer
    engine.handle_command_executed("cm_NewTab")
    assert cmd_matched_spy == ["cm_NewTab"]
    qtbot.wait(500)  # wait for 400ms QTimer.singleShot to fire
    assert len(step_changed_spy) == 2
    assert step_changed_spy[-1] == (1, "s2")

    # Stop signal
    engine.stop()
    assert len(stopped_spy) == 1

    # Restart and finish
    engine.start(1)
    engine.finish()
    assert len(finished_spy) == 1


def test_tutorial_engine_fkey_dict_and_children(qtbot):
    """Verify FKey resolution with dictionary and child button search."""
    win = QMainWindow()
    qtbot.addWidget(win)

    # Dict format for _fkey_buttons
    f3_btn = QPushButton("3 View", win)
    f3_btn.setObjectName("fkey_F3")
    f3_btn.setGeometry(0, 0, 80, 30)

    f4_btn = QPushButton("F4 Edit", win)
    f4_btn.setGeometry(100, 0, 80, 30)

    win._fkey_buttons = {"F3": f3_btn, "fkey_F4": f4_btn}

    # Free button with text "F8 Delete"
    f8_btn = QPushButton("F8 Delete", win)
    f8_btn.setGeometry(200, 0, 80, 30)

    win.show()

    engine = TutorialEngine(win)

    # Dict match by key "F3"
    s_f3 = TutorialStep("1", "c", "t", "d", "fkey_F3", "observe")
    rect_f3 = engine.resolve_target_rect(s_f3)
    assert rect_f3 is not None
    assert rect_f3.width() == 80

    # Dict match by full "fkey_F4"
    s_f4 = TutorialStep("2", "c", "t", "d", "fkey_F4", "observe")
    rect_f4 = engine.resolve_target_rect(s_f4)
    assert rect_f4 is not None

    # Child button fallback for "fkey_F8"
    s_f8 = TutorialStep("3", "c", "t", "d", "fkey_F8", "observe")
    rect_f8 = engine.resolve_target_rect(s_f8)
    assert rect_f8 is not None
    assert rect_f8.width() == 80


def test_tutorial_engine_resize_event_filter(qtbot):
    """Verify resizing main window updates overlay geometry and target rect."""
    win = QMainWindow()
    win.resize(600, 400)
    qtbot.addWidget(win)

    panel = QWidget(win)
    panel.setGeometry(0, 0, 200, 200)
    win.left_panel = panel

    win.show()

    mock_steps = [
        TutorialStep("s1", "ch1", "Step 1", "Desc 1", "left_panel", "observe"),
    ]

    engine = TutorialEngine(win)
    engine._steps = mock_steps
    engine.start()

    assert engine.overlay.width() == 600
    assert engine.overlay.height() == 400

    # Resize main window
    win.resize(800, 500)
    # Give event loop a moment to process resize
    QApplication.processEvents()

    assert engine.overlay.width() == 800
    assert engine.overlay.height() == 500


def test_tutorial_engine_nav_drive_completion(qtbot):
    """Verify that nav_drive step auto-advances on drive_combo change and drive commands."""
    from PySide6.QtWidgets import QComboBox

    win = QMainWindow()
    qtbot.addWidget(win)

    panel = QWidget(win)
    combo = QComboBox(panel)
    combo.addItems(["Drive C:", "Drive D:", "Network"])
    panel.drive_combo = combo
    win.active_panel = panel

    win.show()

    mock_steps = [
        TutorialStep("nav_drive", "ch_navigation", "Drives", "Desc", "active_panel.drive_combo", "interactive", expected_command="cm_LeftOpenDrives"),
        TutorialStep("s2", "ch_navigation", "Step 2", "Desc 2", "window_center", "observe"),
    ]

    engine = TutorialEngine(win)
    engine._steps = mock_steps
    engine.start()

    assert engine.current_index == 0

    # Changing drive combo selection should trigger step advance after 400ms delay
    combo.setCurrentIndex(1)
    qtbot.wait(500)
    assert engine.current_index == 1

    # Restart and test that alias cm_RightOpenDrives also advances nav_drive
    engine.start(0)
    assert engine.current_index == 0
    engine.handle_command_executed("cm_RightOpenDrives")
    qtbot.wait(500)
    assert engine.current_index == 1


def test_tutorial_engine_menu_tools_steps_resolution(qtbot, monkeypatch: pytest.MonkeyPatch):
    pretend_platform(monkeypatch, "darwin")  # Clean System and Uninstall App are macOS-only
    """Verify that steps 25, 26, 27 (disk_analyzer, system_cleaner, app_uninstaller) resolve to Tools menu bar item."""
    win = QMainWindow()
    qtbot.addWidget(win)

    # Add mock status_bar_widget to ensure menu_tools does NOT fall back to status bar
    status_bar = QWidget(win)
    status_bar.setGeometry(800, 0, 150, 25)
    win.status_bar_widget = status_bar

    # Add Tools and Show menus to menuBar
    menubar = win.menuBar()
    menubar.setNativeMenuBar(False)
    tools_menu = menubar.addMenu("&Tools")
    win.tools_menu = tools_menu
    win.show()

    engine = TutorialEngine(win)
    all_steps = engine._steps
    step_dict = {s.id: s for s in all_steps}

    # Step 24: system_status targets status_bar_widget
    step_24 = step_dict["system_status"]
    rect_24 = engine.resolve_target_rect(step_24)
    assert rect_24 is not None
    assert rect_24 == status_bar.geometry()

    # Steps for Tools menu: disk_analyzer, recent_changes, system_cleaner, app_uninstaller
    step_25 = step_dict["disk_analyzer"]
    step_recent = step_dict["recent_changes"]
    step_26 = step_dict["system_cleaner"]
    step_27 = step_dict["app_uninstaller"]

    rect_25 = engine.resolve_target_rect(step_25)
    rect_recent = engine.resolve_target_rect(step_recent)
    rect_26 = engine.resolve_target_rect(step_26)
    rect_27 = engine.resolve_target_rect(step_27)

    # All four must resolve to valid, non-empty rectangles
    assert rect_25 is not None and rect_25.isValid() and not rect_25.isEmpty()
    assert rect_recent is not None and rect_recent.isValid() and not rect_recent.isEmpty()
    assert rect_26 is not None and rect_26.isValid() and not rect_26.isEmpty()
    assert rect_27 is not None and rect_27.isValid() and not rect_27.isEmpty()

    # All four must highlight the SAME Tools menu bar item
    assert rect_25 == rect_recent == rect_26 == rect_27

    # Must NOT point to status_bar_widget
    assert rect_25 != rect_24
    assert not rect_25.intersects(status_bar.geometry())


def test_tutorial_engine_file_ops_uniform_card_height(qtbot):
    """Verify that steps in ch_file_ops (steps 3-6) maintain identical card height and vertical position."""
    win = QMainWindow()
    win.resize(1000, 700)
    qtbot.addWidget(win)

    fkeys_widget = QWidget(win)
    fkeys_widget.setGeometry(0, 660, 1000, 35)
    f5_btn = QPushButton("F5 Copy", fkeys_widget)
    f6_btn = QPushButton("F6 Move", fkeys_widget)
    f7_btn = QPushButton("F7 Mkdir", fkeys_widget)
    f8_btn = QPushButton("F8 Delete", fkeys_widget)
    f5_btn.setGeometry(10, 5, 80, 25)
    f6_btn.setGeometry(100, 5, 80, 25)
    f7_btn.setGeometry(190, 5, 80, 25)
    f8_btn.setGeometry(280, 5, 80, 25)
    win.fkeys_widget = fkeys_widget
    win._fkey_buttons = {"F5": f5_btn, "F6": f6_btn, "F7": f7_btn, "F8": f8_btn}
    win.show()

    engine = TutorialEngine(win)
    file_ops_steps = [s for s in engine._steps if s.chapter == "ch_file_ops"]
    assert len(file_ops_steps) == 4

    card_heights = []
    card_ys = []
    for s in file_ops_steps:
        idx = engine._steps.index(s)
        engine.start(idx)
        card_heights.append(engine.overlay.card.height())
        card_ys.append(engine.overlay.card.y())

    # All 4 steps must have identical card height
    assert len(set(card_heights)) == 1
    assert card_heights[0] > 0

    # With card_anchor_rect pointing to fkeys_widget, all 4 steps should also have identical Y pos
    assert len(set(card_ys)) == 1


def test_tutorial_engine_btn_edit_path_target_and_fallback(qtbot):
    """Verify active_panel.btn_edit_path resolves directly and falls back to breadcrumb_bar."""
    win = QMainWindow()
    win.resize(800, 600)
    qtbot.addWidget(win)

    panel = QWidget(win)
    panel.setGeometry(0, 0, 400, 400)
    bread = QWidget(panel)
    bread.setGeometry(20, 10, 200, 28)
    panel.breadcrumb_bar = bread
    win.active_panel = panel
    win.show()

    engine = TutorialEngine(win)
    step = TutorialStep("nav_edit_path", "ch_navigation", "Edit", "Desc", "active_panel.btn_edit_path", "interactive")

    # Missing btn_edit_path -> falls back to breadcrumb_bar
    assert engine.resolve_target_rect(step) == QRect(20, 10, 200, 28)

    # With btn_edit_path present -> resolves to btn_edit_path
    btn = QPushButton(panel)
    btn.setGeometry(230, 10, 28, 28)
    panel.btn_edit_path = btn
    assert engine.resolve_target_rect(step) == QRect(230, 10, 28, 28)


def test_tutorial_engine_tab_lock_aliases(qtbot):
    """Verify cm_ToggleLockTab step accepts explicit lock/unlock commands too."""
    win = QMainWindow()
    qtbot.addWidget(win)
    engine = TutorialEngine(win)
    engine.advance_delay_ms = 0

    for cmd in (
        "cm_ToggleLockTab",
        "cm_SetTabOptionLock",
        "cm_SetTabOptionLockWithSubdirs",
        "cm_SetTabOptionLockNoNavigation",
        "cm_SetTabOptionNormal",
    ):
        engine._steps = [
            TutorialStep("tab_lock", "ch_tabs", "Lock", "Desc", "window_center", "interactive", expected_command="cm_ToggleLockTab"),
            TutorialStep("next", "ch_tabs", "Next", "Desc", "window_center", "observe"),
        ]
        engine.start(0)
        engine.handle_command_executed(cmd)
        assert engine.current_index == 1, f"Command {cmd} failed to advance tab_lock step"


def test_tutorial_engine_dismisses_edit_mode_and_restores_tab_lock(qtbot):
    """Verify step transition / stop closes inline path edit and restores temporary tab lock."""
    from types import SimpleNamespace

    win = QMainWindow()
    qtbot.addWidget(win)

    cancel_calls = []

    class MockBread(QWidget):
        def __init__(self, parent):
            super().__init__(parent)
            self.is_editing = False

        def disable_edit_mode(self):
            self.is_editing = False

    class MockPanel(QWidget):
        def __init__(self, parent):
            super().__init__(parent)
            self.breadcrumb_bar = MockBread(self)
            self.tabs = [SimpleNamespace(lock_mode="normal")]

        def current_tab(self):
            return self.tabs[0]

        def set_tab_lock_mode(self, idx, mode, *, emit_command=True):
            self.tabs[idx].lock_mode = mode
            self.last_emit_flag = emit_command

        def cancel_edit_path(self, *, restore_focus=False):
            cancel_calls.append(restore_focus)
            self.breadcrumb_bar.is_editing = False

    panel = MockPanel(win)
    win.active_panel = panel
    win.show()

    engine = TutorialEngine(win)
    engine._steps = [
        TutorialStep("tab_lock", "ch_tabs", "Lock", "Desc", "window_center", "interactive", expected_command="cm_ToggleLockTab"),
        TutorialStep("nav_edit_path", "ch_navigation", "Edit", "Desc", "window_center", "interactive", expected_command="cm_EditPath"),
        TutorialStep("after", "ch_navigation", "After", "Desc", "window_center", "observe"),
    ]

    # Case 1: tab was normal before tab_lock -> locking it restores to normal on next step
    engine.start(0)
    panel.set_tab_lock_mode(0, "locked")
    engine.next_step()
    assert panel.tabs[0].lock_mode == "normal"
    assert panel.last_emit_flag is False

    # Case 2: inline edit mode active during nav_edit_path -> dismissed on next step
    panel.breadcrumb_bar.is_editing = True
    engine.next_step()
    assert panel.breadcrumb_bar.is_editing is False
    assert cancel_calls == [True]

    # Case 3: tab already locked before tab_lock -> must NOT be unlocked on stop()
    panel.tabs[0].lock_mode = "locked_with_subdirs"
    engine.start(0)
    engine.stop()
    assert panel.tabs[0].lock_mode == "locked_with_subdirs"



