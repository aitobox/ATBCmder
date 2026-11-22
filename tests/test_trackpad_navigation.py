"""Tests for trackpad horizontal swipe history navigation (issue #185)."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QNativeGestureEvent, QPointingDevice, QWheelEvent
from PySide6.QtWidgets import QApplication

from atbcmder.core.config import Config, _DEFAULTS
from atbcmder.ui.trackpad_navigation import BACK, FORWARD, TrackpadNavigationFilter


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _wheel(phase: Qt.ScrollPhase, dx: int = 0, dy: int = 0, t: int = 0,
           inverted: bool = True) -> QWheelEvent:
    """Build a wheel event; with inverted=True deltas follow finger direction."""
    ev = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(dx, dy), QPoint(dx * 8, dy * 8),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, phase, inverted)
    ev.setTimestamp(t)
    return ev


class Recorder:
    def __init__(self, enabled: bool = True) -> None:
        self.calls: list[str] = []
        self.enabled = enabled

    def make(self) -> TrackpadNavigationFilter:
        return TrackpadNavigationFilter(self.calls.append, lambda: self.enabled)


def _swipe(f: TrackpadNavigationFilter, step_dx: int, steps: int, step_dy: int = 0,
           dt: int = 50, inverted: bool = True) -> list[bool]:
    P = Qt.ScrollPhase
    out = [f.handle_wheel(_wheel(P.ScrollBegin, 0, 0, 0, inverted))]
    for i in range(1, steps + 1):
        out.append(f.handle_wheel(_wheel(P.ScrollUpdate, step_dx, step_dy, i * dt, inverted)))
    out.append(f.handle_wheel(_wheel(P.ScrollEnd, 0, 0, (steps + 1) * dt, inverted)))
    return out


def test_config_default_disabled():
    assert _DEFAULTS["view"]["trackpad_swipe_navigation"] is False


def test_swipe_left_goes_back(app):
    r = Recorder()
    _swipe(r.make(), -20, 10)
    assert r.calls == [BACK]


def test_swipe_right_goes_forward(app):
    r = Recorder()
    _swipe(r.make(), 20, 10)
    assert r.calls == [FORWARD]


def test_non_natural_scrolling_keeps_finger_direction(app):
    # Without natural scrolling, deltas are reported opposite to finger motion.
    r = Recorder()
    _swipe(r.make(), 20, 10, inverted=False)  # fingers actually move left
    assert r.calls == [BACK]


def test_below_distance_threshold_does_not_trigger(app):
    r = Recorder()
    _swipe(r.make(), 10, 5, dt=100)  # 50 px, slow
    assert r.calls == []


def test_fast_flick_triggers_by_velocity(app):
    r = Recorder()
    _swipe(r.make(), 25, 2, dt=10)  # 50 px in 20 ms = 2.5 px/ms
    assert r.calls == [FORWARD]


def test_vertical_scroll_with_drift_ignored(app):
    r = Recorder()
    results = _swipe(r.make(), 15, 10, step_dy=30)  # dx 150 but dy 300
    assert r.calls == []
    assert not any(results)  # nothing swallowed: normal scrolling preserved


def test_single_trigger_per_gesture_and_swallows_rest(app):
    r = Recorder()
    results = _swipe(r.make(), -40, 10)
    assert r.calls == [BACK]
    trigger_idx = results.index(True)
    assert all(results[trigger_idx:])  # subsequent updates + end swallowed


def test_momentum_never_triggers(app):
    r = Recorder()
    f = r.make()
    P = Qt.ScrollPhase
    for i in range(10):
        assert f.handle_wheel(_wheel(P.ScrollMomentum, -50, 0, i * 10)) is False
    assert r.calls == []


def test_momentum_after_trigger_swallowed_then_next_gesture_works(app):
    r = Recorder()
    f = r.make()
    _swipe(f, -40, 5)
    assert f.handle_wheel(_wheel(Qt.ScrollPhase.ScrollMomentum, -30, 0, 500)) is True
    _swipe(f, 40, 5)
    assert r.calls == [BACK, FORWARD]


def test_mouse_wheel_without_phase_ignored(app):
    r = Recorder()
    f = r.make()
    for i in range(10):
        assert f.handle_wheel(_wheel(Qt.ScrollPhase.NoScrollPhase, -50, 0, i)) is False
    assert r.calls == []


def test_disabled_does_nothing(app):
    r = Recorder(enabled=False)
    results = _swipe(r.make(), -40, 10)
    assert r.calls == []
    assert not any(results)


def test_file_table_view_dispatches_history_commands(app, monkeypatch):
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.file_table_view import FileTableView

    cfg = Config()
    old = cfg.get("view", "trackpad_swipe_navigation", default=False)
    cfg.set("view", "trackpad_swipe_navigation", True)
    try:
        view = FileTableView(FileSystemModel())
        executed: list[str] = []

        class Win:
            def execute_command(self, cmd, event=None):
                executed.append(cmd)

        monkeypatch.setattr(view, "window", lambda: Win())
        focused: list[bool] = []
        monkeypatch.setattr(view, "setFocus", lambda *a: focused.append(True))
        _swipe(view._trackpad_filter, -40, 5)
        _swipe(view._trackpad_filter, 40, 5)
        assert executed == ["cm_ViewHistoryPrev", "cm_ViewHistoryNext"]
        assert focused  # swiped panel becomes the active one before the command runs

        cfg.set("view", "trackpad_swipe_navigation", False)
        _swipe(view._trackpad_filter, -40, 5)
        assert executed == ["cm_ViewHistoryPrev", "cm_ViewHistoryNext"]
    finally:
        cfg.set("view", "trackpad_swipe_navigation", old)


def _native_swipe(dx: float, dy: float = 0.0, timestamp: int = 0) -> QNativeGestureEvent:
    dev = QPointingDevice.primaryPointingDevice()
    ev = QNativeGestureEvent(
        Qt.NativeGestureType.SwipeNativeGesture,
        dev,
        2,
        QPointF(10, 10),
        QPointF(10, 10),
        QPointF(10, 10),
        0.0,
        QPointF(dx, dy),
    )
    if timestamp:
        ev.setTimestamp(timestamp)
    return ev


def test_native_gesture_swipe_left_goes_back(app):
    r = Recorder()
    f = r.make()
    ev = _native_swipe(1.0, 0.0)
    assert f.handle_native_gesture(ev) is True
    assert r.calls == [BACK]


def test_native_gesture_swipe_right_goes_forward(app):
    r = Recorder()
    f = r.make()
    ev = _native_swipe(-1.0, 0.0)
    assert f.handle_native_gesture(ev) is True
    assert r.calls == [FORWARD]


def test_native_gesture_disabled_does_nothing(app):
    r = Recorder(enabled=False)
    f = r.make()
    ev = _native_swipe(1.0, 0.0)
    assert f.handle_native_gesture(ev) is False
    assert r.calls == []


def test_native_gesture_debounce(app):
    r = Recorder()
    f = r.make()
    assert f.handle_native_gesture(_native_swipe(1.0, 0.0, timestamp=1000)) is True
    # Immediate subsequent event within 300ms is consumed without second trigger
    assert f.handle_native_gesture(_native_swipe(1.0, 0.0, timestamp=1100)) is True
    assert r.calls == [BACK]
    # After 300ms, next gesture triggers
    assert f.handle_native_gesture(_native_swipe(-1.0, 0.0, timestamp=1500)) is True
    assert r.calls == [BACK, FORWARD]


def test_tuned_sensitivity_and_wrist_angle(app):
    # 80px triggers
    r = Recorder()
    _swipe(r.make(), -20, 4)  # 80 px
    assert r.calls == [BACK]

    # 50px slow does not trigger
    r = Recorder()
    _swipe(r.make(), 10, 5, dt=100)  # 50 px
    assert r.calls == []

    # Wrist angle swipe (dx=80, dy=60, ratio ~1.33 >= DOMINANCE_RATIO 1.2) triggers
    r = Recorder()
    _swipe(r.make(), 20, 4, step_dy=15)  # dx 80, dy 60
    assert r.calls == [FORWARD]


def test_thumbnail_view_dispatches_history_commands(app, monkeypatch):
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.thumbnail_view import ThumbnailView

    cfg = Config()
    old = cfg.get("view", "trackpad_swipe_navigation", default=False)
    cfg.set("view", "trackpad_swipe_navigation", True)
    try:
        view = ThumbnailView(FileSystemModel())
        executed: list[str] = []

        class Win:
            def execute_command(self, cmd, event=None):
                executed.append(cmd)

        monkeypatch.setattr(view, "window", lambda: Win())
        focused: list[bool] = []
        monkeypatch.setattr(view, "setFocus", lambda *a: focused.append(True))
        _swipe(view._trackpad_filter, -40, 5)
        _swipe(view._trackpad_filter, 40, 5)
        assert executed == ["cm_ViewHistoryPrev", "cm_ViewHistoryNext"]
        assert focused
    finally:
        cfg.set("view", "trackpad_swipe_navigation", old)


def test_options_page_load_save(app):
    from atbcmder.ui.options.page_fileview import FileViewPage

    cfg = Config()
    old = cfg.get("view", "trackpad_swipe_navigation", default=False)
    try:
        cfg.set("view", "trackpad_swipe_navigation", False)
        page = FileViewPage()
        assert page._trackpad_swipe_check.isChecked() is False
        assert page._trackpad_swipe_check.text()
        page._trackpad_swipe_check.setChecked(True)
        page.save_settings()
        assert cfg.get("view", "trackpad_swipe_navigation") is True
        page2 = FileViewPage()
        assert page2._trackpad_swipe_check.isChecked() is True
    finally:
        cfg.set("view", "trackpad_swipe_navigation", old)
