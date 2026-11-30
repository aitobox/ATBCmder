"""Floating Cocoa drag-to-grant panel lifecycle (platform/macos_native_drag_panel.py, #317).

Most tests replace the NSWindow with a fake so they run without a window server; the
``macos`` test builds the real panel through PyObjC and never shows it.
"""
from __future__ import annotations

import sys
from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest

from atbcmder.platform import macos_native_drag_panel as panel_mod

_HAS_APPKIT = sys.platform == "darwin"
if _HAS_APPKIT:
    try:
        import AppKit  # noqa: F401
        import objc  # noqa: F401
    except ImportError:
        _HAS_APPKIT = False


@pytest.fixture(autouse=True)
def _reset_panel_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(panel_mod, "_panel", None)
    monkeypatch.setattr(panel_mod, "_on_dismissed_cb", None)
    monkeypatch.setattr(panel_mod, "_on_drag_started_cb", None)
    yield


@pytest.fixture
def fake_cocoa(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Pretend PyObjC is importable and make ``_create_panel`` return a fake window."""
    monkeypatch.setattr(panel_mod.sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "objc", MagicMock())
    monkeypatch.setitem(sys.modules, "AppKit", MagicMock())
    window = MagicMock(name="ATBGrantPanel")
    create = MagicMock(return_value=window)
    monkeypatch.setattr(panel_mod, "_create_panel", create)
    window.create = create
    return window


def test_show_returns_false_off_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(panel_mod.sys, "platform", "linux")
    assert panel_mod.show_native_panel("/Applications/ATBCmder.app") is False
    assert panel_mod.is_native_panel_showing() is False


def test_show_returns_false_without_pyobjc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(panel_mod.sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "objc", None)  # makes ``import objc`` raise ImportError
    assert panel_mod.show_native_panel("/Applications/ATBCmder.app") is False
    assert panel_mod.is_native_panel_showing() is False


def test_show_creates_and_fronts_panel(fake_cocoa: MagicMock) -> None:
    started, dismissed = MagicMock(), MagicMock()
    assert panel_mod.show_native_panel("/Apps/ATB.app", started, dismissed) is True
    fake_cocoa.create.assert_called_once_with("/Apps/ATB.app")
    fake_cocoa.orderFrontRegardless.assert_called_once_with()
    assert panel_mod.is_native_panel_showing() is True
    assert panel_mod._on_drag_started_cb is started
    assert panel_mod._on_dismissed_cb is dismissed


def test_show_again_reuses_panel_and_replaces_callbacks(fake_cocoa: MagicMock) -> None:
    assert panel_mod.show_native_panel("/Apps/ATB.app", MagicMock(), MagicMock()) is True
    new_dismissed = MagicMock()
    assert panel_mod.show_native_panel("/Apps/ATB.app", None, new_dismissed) is True
    fake_cocoa.create.assert_called_once()
    assert fake_cocoa.orderFrontRegardless.call_count == 2
    assert panel_mod._on_dismissed_cb is new_dismissed
    assert panel_mod._on_drag_started_cb is None


def test_show_recreates_panel_whose_window_died(fake_cocoa: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    dead = MagicMock()
    dead.orderFrontRegardless.side_effect = RuntimeError("window released")
    monkeypatch.setattr(panel_mod, "_panel", dead)
    assert panel_mod.show_native_panel("/Apps/ATB.app") is True
    fake_cocoa.create.assert_called_once()
    assert panel_mod._panel is fake_cocoa


def test_show_returns_false_when_creation_fails(
    fake_cocoa: MagicMock, caplog: pytest.LogCaptureFixture
) -> None:
    fake_cocoa.create.side_effect = RuntimeError("no screen")
    with caplog.at_level("WARNING", logger=panel_mod.__name__):
        assert panel_mod.show_native_panel("/Apps/ATB.app") is False
    assert "native drag panel failed" in caplog.text
    assert panel_mod.is_native_panel_showing() is False


def test_hide_orders_out_and_forgets_panel(fake_cocoa: MagicMock) -> None:
    panel_mod.show_native_panel("/Apps/ATB.app")
    panel_mod.hide_native_panel()
    fake_cocoa.orderOut_.assert_called_once_with(None)
    assert panel_mod.is_native_panel_showing() is False
    panel_mod.hide_native_panel()  # idempotent
    fake_cocoa.orderOut_.assert_called_once()


def test_hide_forgets_panel_even_if_order_out_fails(fake_cocoa: MagicMock) -> None:
    panel_mod.show_native_panel("/Apps/ATB.app")
    fake_cocoa.orderOut_.side_effect = RuntimeError("already closed")
    panel_mod.hide_native_panel()
    assert panel_mod.is_native_panel_showing() is False


def test_dismiss_hides_panel_and_notifies(fake_cocoa: MagicMock) -> None:
    dismissed = MagicMock()
    panel_mod.show_native_panel("/Apps/ATB.app", on_dismissed=dismissed)
    panel_mod._dismiss()
    fake_cocoa.orderOut_.assert_called_once_with(None)
    dismissed.assert_called_once_with()
    assert panel_mod.is_native_panel_showing() is False


def test_dismiss_without_panel_still_notifies(monkeypatch: pytest.MonkeyPatch) -> None:
    dismissed = MagicMock()
    monkeypatch.setattr(panel_mod, "_on_dismissed_cb", dismissed)
    panel_mod._dismiss()
    dismissed.assert_called_once_with()


@pytest.mark.macos
@pytest.mark.skipif(not _HAS_APPKIT, reason="needs macOS with PyObjC/AppKit")
def test_real_panel_floats_above_settings_without_showing() -> None:
    win = panel_mod._create_panel("/System/Applications/Utilities/Terminal.app")
    try:
        assert win.level() == 3  # NSWindowLevelFloating
        assert win.hidesOnDeactivate() is False
        assert win.canBecomeKeyWindow() is True
        assert win.canBecomeMainWindow() is False
        assert win.isVisible() is False
        view = win.contentView()
        assert type(view).__name__ == "ATBGrantDragView"
        assert view.isFlipped() is True
        assert view.acceptsFirstMouse_(None) is True
        assert view.draggingSession_sourceOperationMaskForDraggingContext_(None, 0) == 1  # Copy
        # The ObjC classes are built once per process.
        assert panel_mod._drag_view_class() is type(view)
        assert panel_mod._panel_window_class() is type(win)
    finally:
        win.orderOut_(None)
        win.close()
