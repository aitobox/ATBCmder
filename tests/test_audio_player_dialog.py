from atbcmder.ui.audio_player_dialog import AudioPlayerDialog
from typing import Any

def test_audio_player_dialog_initialization(qtbot: Any) -> None:
    from atbcmder.core.i18n import tr
    dlg = AudioPlayerDialog(["/dummy/path.mp3"], 0)
    qtbot.addWidget(dlg)
    assert dlg.windowTitle() in ("Audio Player", tr("Audio Player"))
    # Basic components should exist
    assert hasattr(dlg, "playlist_widget")
    assert hasattr(dlg, "play_btn")
    assert hasattr(dlg, "background_btn")

def test_audio_player_append_tracks(qtbot: Any) -> None:
    dlg = AudioPlayerDialog(["/dummy/1.mp3"], 0)
    qtbot.addWidget(dlg)
    
    assert dlg.playlist_widget.count() == 1
    
    dlg.append_tracks(["/dummy/2.mp3", "/dummy/3.mp3"])
    assert dlg.playlist_widget.count() == 3
    assert dlg.filepaths == ["/dummy/1.mp3", "/dummy/2.mp3", "/dummy/3.mp3"]
