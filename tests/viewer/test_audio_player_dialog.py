from typing import Any
import pytest
from PySide6.QtMultimedia import QMediaPlayer

from atbcmder.ui.audio_player_dialog import AudioPlayerDialog
from atbcmder.core.i18n import tr


@pytest.fixture(autouse=True)
def _mock_audio_playback(monkeypatch):
    """Prevent QMediaPlayer from attempting actual hardware audio playback in test environment."""
    monkeypatch.setattr(QMediaPlayer, "play", lambda self: None)


@pytest.fixture
def make_player(qtbot):
    dialogs = []

    def _factory(filepaths, index=0):
        dlg = AudioPlayerDialog(filepaths, index)
        qtbot.addWidget(dlg)
        dialogs.append(dlg)
        return dlg

    yield _factory
    for dlg in dialogs:
        dlg.cleanup()
        dlg.close()


def test_audio_player_dialog_initialization(make_player: Any) -> None:
    dlg = make_player(["/dummy/path.mp3"], 0)
    assert dlg.windowTitle() in ("Audio Player", tr("Audio Player"))
    # Basic components should exist
    assert hasattr(dlg, "playlist_widget")
    assert hasattr(dlg, "play_btn")
    assert hasattr(dlg, "background_btn")


def test_audio_player_append_tracks_inserts_front_and_plays_immediately(qtbot: Any, make_player: Any) -> None:
    dlg = make_player(["/dummy/1.mp3"], 0)

    assert dlg.playlist_widget.count() == 1
    assert dlg.current_index == 0

    with qtbot.waitSignal(dlg.track_changed, timeout=1000) as blocker:
        dlg.append_tracks(["/dummy/2.mp3", "/dummy/3.mp3"])

    assert blocker.args == ["/dummy/2.mp3"]
    assert dlg.playlist_widget.count() == 3
    assert dlg.filepaths == ["/dummy/2.mp3", "/dummy/3.mp3", "/dummy/1.mp3"]
    assert dlg.current_index == 0
    assert dlg.playlist_widget.currentRow() == 0
    assert dlg.playlist_widget.item(0).text() == "2.mp3"
    assert dlg.playlist_widget.item(1).text() == "3.mp3"
    assert dlg.playlist_widget.item(2).text() == "1.mp3"
    assert dlg.track_name_label.text() == "2.mp3"


def test_audio_player_append_tracks_with_duplicates(make_player: Any) -> None:
    dlg = make_player(["/dummy/1.mp3", "/dummy/2.mp3"], 0)

    dlg.append_tracks(["/dummy/2.mp3", "/dummy/3.mp3", "/dummy/2.mp3"])
    assert dlg.filepaths == ["/dummy/2.mp3", "/dummy/3.mp3", "/dummy/1.mp3"]
    assert dlg.current_index == 0
    assert dlg.playlist_widget.currentRow() == 0
    assert dlg.track_name_label.text() == "2.mp3"


def test_audio_player_append_empty(make_player: Any) -> None:
    dlg = make_player(["/dummy/1.mp3"], 0)

    dlg.append_tracks([])
    assert dlg.filepaths == ["/dummy/1.mp3"]
    assert dlg.playlist_widget.count() == 1
    assert dlg.current_index == 0

