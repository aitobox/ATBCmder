"""Connect/disconnect pairs must never emit 'Failed to disconnect' RuntimeWarnings."""
from __future__ import annotations

import warnings

import pytest
from PySide6.QtCore import QObject, Signal

from atbcmder.core.license_service import reset_license_service
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.main_window_audio import AudioMixin


@pytest.fixture
def strict_warnings():
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        yield


class _Player(QObject):
    playbackStateChanged = Signal(object)


class _Dialog:
    def __init__(self) -> None:
        self.player = _Player()


class _Host(QObject, AudioMixin):
    def __init__(self) -> None:
        super().__init__()
        self.states: list[object] = []

    def _update_audio_play_btn_state(self, state: object) -> None:
        self.states.append(state)


def test_audio_state_connects_once_and_disconnects_cleanly(strict_warnings) -> None:
    host = _Host()
    host._active_audio_player = _Dialog()

    host._connect_audio_playback_state()  # first connect: nothing to disconnect yet
    host._connect_audio_playback_state()  # repeat: no duplicate slot
    host._active_audio_player.player.playbackStateChanged.emit("playing")
    assert host.states == ["playing"]

    host._disconnect_audio_playback_state()
    host._disconnect_audio_playback_state()  # idempotent
    host._active_audio_player.player.playbackStateChanged.emit("paused")
    assert host.states == ["playing"]

    host._active_audio_player = _Dialog()  # a new player gets its own connection
    host._connect_audio_playback_state()
    host._active_audio_player.player.playbackStateChanged.emit("stopped")
    assert host.states == ["playing", "stopped"]


def test_paywall_done_then_close_disconnects_once(qtbot, monkeypatch, strict_warnings) -> None:
    from atbcmder.ui.paywall_dialog import PaywallDialog

    reset_license_service()
    monkeypatch.setenv("ATB_LICENSE_MOCK", "UNKNOWN")
    dlg = PaywallDialog()
    qtbot.addWidget(dlg)
    dlg.done(0)
    dlg.close()


def test_editor_disconnects_from_the_theme_manager_it_joined(qtbot, tmp_path, strict_warnings) -> None:
    from atbcmder.ui.editor.window import EditorWindow

    target = tmp_path / "note.txt"
    target.write_text("x", encoding="utf-8")
    ed = EditorWindow(str(target))
    qtbot.addWidget(ed)
    original = ThemeManager.instance()
    ThemeManager._instance = None  # singleton replaced, as test teardown and resets do
    try:
        ed._disconnect_listeners()
        ed._disconnect_listeners()
    finally:
        ThemeManager._instance = original
