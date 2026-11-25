"""
Unit tests for the automated demo recording and showcase script.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import pytest

from scripts.record_demo import clean_demo_artifacts, create_demo_config


def test_clean_demo_artifacts():
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create a mock user file that should NOT be deleted
        user_file = os.path.join(tmpdir, "HELLO.csv")
        with open(user_file, "w") as f:
            f.write("user data")

        # Create demo files that SHOULD be deleted
        demo_dir = os.path.join(tmpdir, "demo_project")
        os.makedirs(demo_dir)
        demo_file = os.path.join(tmpdir, "ATBCmderScreenshot.zip")
        with open(demo_file, "w") as f:
            f.write("zip content")

        removed = clean_demo_artifacts(tmpdir)
        removed_basenames = [os.path.basename(p) for p in removed]
        assert "demo_project" in removed_basenames
        assert "ATBCmderScreenshot.zip" in removed_basenames
        assert os.path.exists(user_file)
        assert not os.path.exists(demo_dir)
        assert not os.path.exists(demo_file)


def test_create_demo_config():
    with tempfile.TemporaryDirectory() as tmpdir:
        config_file = create_demo_config(
            config_dir=tmpdir,
            left_path="/Volumes/NASPool/work/ATBCmderShow",
            right_path="/Volumes/NASPool/temp",
            width=1920,
            height=1080,
        )
        assert os.path.isfile(config_file)
        with open(config_file, "r", encoding="utf-8") as f:
            content = f.read()
        assert "/Volumes/NASPool/work/ATBCmderShow" in content
        assert "/Volumes/NASPool/temp" in content
        assert "1920" in content
        assert "1080" in content
        assert '<language Value="en"/>' in content


def test_demo_hud_overlay_init(qtbot):
    from PySide6.QtWidgets import QWidget
    from scripts.record_demo import DemoHUDOverlay

    parent = QWidget()
    parent.resize(1920, 1080)
    parent.show()
    qtbot.addWidget(parent)

    hud = DemoHUDOverlay(parent)
    assert hud.isVisible() is False
    hud.set_paused(True)
    assert hud._is_paused is True
    assert hud.isVisible() is True
    hud.set_paused(False)
    assert hud._is_paused is False


def test_demo_hud_countdown(qtbot):
    from PySide6.QtWidgets import QWidget
    from scripts.record_demo import DemoHUDOverlay

    parent = QWidget()
    parent.resize(1920, 1080)
    parent.show()
    qtbot.addWidget(parent)

    finished = []
    hud = DemoHUDOverlay(parent)
    hud.start_countdown(seconds=1, on_finished=lambda: finished.append(True), tick_ms=10)
    assert hud.isVisible() is True
    assert hud._countdown_remaining == 1

    qtbot.waitUntil(lambda: len(finished) == 1, timeout=1000)
    assert hud._countdown_remaining == 0


def test_demo_director_timeline(qtbot):
    from scripts.record_demo import DemoDirector

    executed = []
    director = DemoDirector(main_window=None, speed=1.0)
    director.add_action("step1", 30, lambda: executed.append(1))
    director.add_action("step2", 30, lambda: executed.append(2))

    director.start()
    qtbot.waitUntil(lambda: len(executed) == 2, timeout=1000)
    assert executed == [1, 2]
    qtbot.waitUntil(lambda: director.is_finished is True, timeout=1000)
    assert director.is_finished is True


def test_demo_director_pause_resume(qtbot):
    from scripts.record_demo import DemoDirector

    executed = []
    director = DemoDirector(main_window=None, speed=1.0)
    director.add_action("step1", 50, lambda: executed.append(1))
    director.add_action("step2", 50, lambda: executed.append(2))

    director.start()
    qtbot.waitUntil(lambda: len(executed) == 1, timeout=500)

    director.toggle_pause()
    assert director.is_paused is True

    # While paused, step2 should not run
    qtbot.wait(100)
    assert len(executed) == 1

    director.toggle_pause()
    assert director.is_paused is False
    qtbot.waitUntil(lambda: len(executed) == 2, timeout=500)
    assert executed == [1, 2]


def test_build_curriculum_queue():
    from scripts.record_demo import DemoDirector, build_curriculum
    from unittest.mock import MagicMock

    mock_window = MagicMock()
    director = DemoDirector(main_window=None)

    build_curriculum(
        director=director,
        window=mock_window,
        left_path="/tmp/left",
        right_path="/tmp/right",
        act_filter=None,
    )
    assert len(director._queue) > 20
    action_names = [a.name for a in director._queue]
    assert any("Act 1" in name for name in action_names)
    assert any("Act 2" in name for name in action_names)
    assert any("Act 5" in name for name in action_names)
    assert any("Act 7" in name for name in action_names)


def test_build_curriculum_act_filter():
    from scripts.record_demo import DemoDirector, build_curriculum
    from unittest.mock import MagicMock

    mock_window = MagicMock()
    director = DemoDirector(main_window=None)

    build_curriculum(
        director=director,
        window=mock_window,
        left_path="/tmp/left",
        right_path="/tmp/right",
        act_filter=5,
    )
    assert len(director._queue) > 0
    action_names = [a.name for a in director._queue]
    # Only Act 5 actions should be present
    assert all("Act 5" in name for name in action_names)


def test_demo_hud_current_action(qtbot):
    from PySide6.QtWidgets import QWidget
    from scripts.record_demo import DemoHUDOverlay

    parent = QWidget()
    parent.resize(1920, 1080)
    parent.show()
    qtbot.addWidget(parent)

    hud = DemoHUDOverlay(parent)
    hud.set_current_action("Switch to Thumbnails View", shortcut="⌘⇧F1")
    assert hud._current_action_title == "Switch to Thumbnails View"
    assert hud._current_action_shortcut == "⌘⇧F1"
    assert hud.isVisible() is True

    hud.set_current_action("")
    assert hud._current_action_title == ""
    assert hud.isVisible() is False


def test_build_curriculum_banner_fields():
    from scripts.record_demo import DemoDirector, build_curriculum
    from unittest.mock import MagicMock

    mock_window = MagicMock()
    director = DemoDirector(main_window=None)

    build_curriculum(
        director=director,
        window=mock_window,
        left_path="/tmp/left",
        right_path="/tmp/right",
        act_filter=None,
    )
    # Check that at least some actions have shortcuts and banner titles defined
    banners = [a.banner_title for a in director._queue if a.banner_title]
    shortcuts = [a.banner_shortcut for a in director._queue if a.banner_shortcut]
    assert len(banners) > 15
    assert "Tab" in shortcuts
    assert "F5" in shortcuts
    assert "⌘T" in shortcuts
    assert "F3" in shortcuts


def test_get_tutorial_engine_and_actions(qtbot):
    from scripts.record_demo import DemoDirector, build_curriculum, get_tutorial_engine
    from PySide6.QtWidgets import QWidget
    from unittest.mock import MagicMock

    class MockWindow(QWidget):
        def __init__(self):
            super().__init__()
            self.left_panel = MagicMock()
            self.right_panel = MagicMock()
            self._last_active_panel = None

        def _set_active_panel(self, panel):
            self._last_active_panel = panel

    win = MockWindow()
    qtbot.addWidget(win)

    # Test get_tutorial_engine initializes engine
    engine = get_tutorial_engine(win)
    assert engine is not None
    assert getattr(win, "tutorial_engine", None) is engine

    # Test curriculum actions execute without AttributeError
    director = DemoDirector(main_window=win)
    build_curriculum(director, win, "/tmp/left", "/tmp/right")

    # Find Act 2.3 and Act 7.5 actions
    act_2_3 = next(a for a in director._queue if "Act 2.3" in a.name)
    act_7_5 = next(a for a in director._queue if "Act 7.5" in a.name)

    # Calling their callbacks should not throw
    act_2_3.action_fn()
    assert win._last_active_panel == win.left_panel

    act_7_5.action_fn()
    assert engine.is_running is False


def test_demo_director_auto_exit(qtbot):
    from scripts.record_demo import DemoDirector
    from PySide6.QtWidgets import QWidget

    win = QWidget()
    qtbot.addWidget(win)
    win.show()

    director = DemoDirector(main_window=win, speed=100.0, auto_exit=True)
    director.add_action("quick_step", 10, lambda: None)
    director.start()

    qtbot.waitUntil(lambda: not win.isVisible(), timeout=2000)
    assert director.is_finished is True






