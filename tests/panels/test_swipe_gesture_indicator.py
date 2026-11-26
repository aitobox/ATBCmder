"""Tests for floating trackpad swipe gesture indicator overlay (#267)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.file_table_view import FileTableView
from atbcmder.ui.swipe_gesture_indicator import (
    EDGE_MARGIN,
    SwipeGestureIndicatorOverlay,
    show_swipe_indicator,
)
from atbcmder.ui.thumbnail_view import ThumbnailView
from atbcmder.ui.trackpad_navigation import BACK, FORWARD


def test_overlay_attributes_and_reuse(qtbot):
    host = QWidget()
    host.resize(500, 320)
    qtbot.addWidget(host)
    host.show()

    overlay = show_swipe_indicator(host, BACK)
    assert isinstance(overlay, SwipeGestureIndicatorOverlay)
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert overlay.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert overlay.isVisible()
    assert overlay.direction == BACK

    overlay2 = show_swipe_indicator(host, FORWARD)
    assert overlay2 is overlay
    assert overlay2.direction == FORWARD
    assert len(host.findChildren(SwipeGestureIndicatorOverlay)) == 1


def test_overlay_direction_positioning_and_resize(qtbot):
    host = QWidget()
    host.resize(600, 400)
    qtbot.addWidget(host)
    host.show()

    overlay = show_swipe_indicator(host, BACK)
    assert overlay.x() == EDGE_MARGIN
    assert overlay.y() == (400 - overlay.height()) // 2

    show_swipe_indicator(host, FORWARD)
    assert overlay.x() == 600 - overlay.width() - EDGE_MARGIN
    assert overlay.y() == (400 - overlay.height()) // 2

    host.resize(800, 500)
    qtbot.waitUntil(lambda: overlay.x() == 800 - overlay.width() - EDGE_MARGIN, timeout=1000)
    assert overlay.y() == (500 - overlay.height()) // 2


def test_overlay_invalid_direction_raises(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    overlay = SwipeGestureIndicatorOverlay(host)
    with pytest.raises(ValueError):
        overlay.show_direction("up")


def test_overlay_hides_after_lifecycle_and_survives_rapid_retrigger(qtbot):
    host = QWidget()
    host.resize(400, 300)
    qtbot.addWidget(host)
    host.show()

    overlay = SwipeGestureIndicatorOverlay(host, hold_ms=40, fade_in_ms=20, fade_out_ms=30)
    overlay.show_direction(BACK)
    assert overlay.isVisible()

    # Rapidly re-trigger with opposite direction before hold expires
    overlay.show_direction(FORWARD)
    assert overlay.direction == FORWARD
    assert overlay.isVisible()

    qtbot.waitUntil(lambda: not overlay.isVisible(), timeout=1500)


def test_overlay_renders_in_light_and_dark_themes(qtbot):
    mgr = ThemeManager.instance()
    original_theme = mgr.get_theme()
    host = QWidget()
    host.resize(400, 300)
    qtbot.addWidget(host)
    host.show()

    try:
        for theme_name, expected_dark in (("light", False), ("dark", True)):
            mgr.apply(theme_name)
            overlay = show_swipe_indicator(host, BACK if not expected_dark else FORWARD)
            _, _, _, is_dark = overlay._resolve_colors()
            assert is_dark is expected_dark
            overlay.repaint()
            qtbot.wait(10)
    finally:
        mgr.apply(original_theme)


def test_file_table_view_and_thumbnail_view_trigger_overlay(qtbot, tmp_path):
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))

    for view_cls in (FileTableView, ThumbnailView):
        container = QWidget()
        container.resize(500, 350)
        qtbot.addWidget(container)
        view = view_cls(model, parent=container)
        view.resize(500, 350)
        container.show()

        fake_win = SimpleNamespace(execute_command=MagicMock())
        view.window = lambda w=fake_win: w  # type: ignore[method-assign]

        view._on_trackpad_navigate(BACK)
        fake_win.execute_command.assert_called_with("cm_ViewHistoryPrev")
        overlays = view.viewport().findChildren(SwipeGestureIndicatorOverlay)
        assert len(overlays) == 1
        assert overlays[0].direction == BACK
        assert overlays[0].isVisible()

        view._on_trackpad_navigate(FORWARD)
        fake_win.execute_command.assert_called_with("cm_ViewHistoryNext")
        assert overlays[0].direction == FORWARD
