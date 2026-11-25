"""Unit tests for MediaPanel audio metadata and tag extraction."""
from __future__ import annotations

import os
from unittest.mock import MagicMock, patch
import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.media_panel import AudioWidget, MediaPanel


def test_audio_widget_load_metadata_mock(qapp: QApplication):
    widget = AudioWidget()
    
    # Mock mutagen file object
    mock_file = MagicMock()
    mock_file.get.side_effect = lambda k: {
        "TIT2": ["Symphony No. 5"],
        "TPE1": ["Beethoven"],
        "TALB": ["Classical Masterpieces"],
        "TDRC": ["1808"],
        "TCON": ["Classical"],
    }.get(k, None)

    mock_info = MagicMock()
    mock_info.bitrate = 320000
    mock_info.sample_rate = 44100
    mock_info.channels = 2
    mock_file.info = mock_info
    mock_file.tags = {}

    with patch("mutagen.File", return_value=mock_file):
        widget.loadMetadata("symphony.mp3")

    assert widget.title_label.text() == "Symphony No. 5"
    assert widget.artist_label.text() == "Beethoven"
    assert "Classical Masterpieces" in widget.album_label.text()
    assert "1808" in widget.album_label.text()
    assert "Classical" in widget.album_label.text()

    tech_text = widget.tech_info_label.text()
    assert "MP3" in tech_text
    assert "320 kbps" in tech_text
    assert "44.1 kHz" in tech_text
    assert "Stereo" in tech_text

    widget.deleteLater()


def test_media_panel_extensions():
    panel = MediaPanel()
    assert ".opus" in panel.SUPPORTED_EXTENSIONS
    assert ".ape" in panel.SUPPORTED_EXTENSIONS
    assert ".flac" in panel.SUPPORTED_EXTENSIONS
    assert ".mp3" in panel.SUPPORTED_EXTENSIONS
    panel.deleteLater()
