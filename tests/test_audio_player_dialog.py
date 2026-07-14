import pytest
from PySide6.QtWidgets import QApplication
from atbcmder.ui.audio_player_dialog import AudioPlayerDialog

def test_audio_player_dialog_initialization(qtbot):
    dlg = AudioPlayerDialog(["/dummy/path.mp3"], 0)
    qtbot.addWidget(dlg)
    assert dlg.windowTitle() == "Audio Player"
    # Basic components should exist
    assert hasattr(dlg, "playlist_widget")
    assert hasattr(dlg, "play_btn")
    assert hasattr(dlg, "background_btn")
