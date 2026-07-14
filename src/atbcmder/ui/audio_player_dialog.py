from __future__ import annotations
from PySide6.QtCore import QUrl, Signal
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QPushButton, QWidget, QListWidgetItem
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from atbcmder.core.i18n import tr


class AudioPlayerDialog(QDialog):
    background_requested = Signal()
    track_changed = Signal(str)

    def __init__(self, filepaths: list[str], current_index: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepaths = filepaths
        self.current_index = current_index
        self.setWindowTitle("Audio Player")
        self.resize(800, 600)
        
        main_layout = QHBoxLayout(self)
        
        # Left Panel (Cover / Info placeholder)
        left_layout = QVBoxLayout()
        self.play_btn = QPushButton(tr("Play"))
        self.background_btn = QPushButton(tr("Background"))
        
        controls_layout = QHBoxLayout()
        controls_layout.addWidget(self.play_btn)
        controls_layout.addWidget(self.background_btn)
        left_layout.addLayout(controls_layout)
        
        # Right Panel (Playlist)
        self.playlist_widget = QListWidget(self)
        for path in filepaths:
            self.playlist_widget.addItem(path)
            
        main_layout.addLayout(left_layout, stretch=2)
        main_layout.addWidget(self.playlist_widget, stretch=1)

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        
        # Connect signals
        self.playlist_widget.itemDoubleClicked.connect(self._on_playlist_double_clicked)
        self.play_btn.clicked.connect(self._toggle_play)
        self.background_btn.clicked.connect(self._on_background_clicked)
        
        self.play_track(self.current_index)

    def append_tracks(self, paths: list[str]) -> None:
        for path in paths:
            if path not in self.filepaths:
                self.filepaths.append(path)
                self.playlist_widget.addItem(path)
                
    def play_track(self, index: int) -> None:
        if 0 <= index < len(self.filepaths):
            self.current_index = index
            self.playlist_widget.setCurrentRow(index)
            self.player.setSource(QUrl.fromLocalFile(self.filepaths[index]))
            self.player.play()
            self.track_changed.emit(self.filepaths[index])
            
    def _on_playlist_double_clicked(self, item: QListWidgetItem) -> None:
        self.play_track(self.playlist_widget.row(item))
        
    def _toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()
            
    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.current_index + 1 < len(self.filepaths):
                self.play_track(self.current_index + 1)

    def _on_background_clicked(self) -> None:
        self.hide()
        self.background_requested.emit()
