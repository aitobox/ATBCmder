from __future__ import annotations
import os
from PySide6.QtCore import QUrl, Qt
from PySide6.QtWidgets import QVBoxLayout, QLabel, QPushButton, QHBoxLayout, QSlider, QStyle, QWidget
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from .base_panel import BaseViewerPanel

try:
    import mutagen
    MUTAGEN_AVAILABLE = True
except ImportError:
    MUTAGEN_AVAILABLE = False

def _format_time(ms: int) -> str:
    s = max(0, ms // 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"

class FullScreenVideoWidget(QVideoWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.panel = None

    def mouseDoubleClickEvent(self, event):
        if self.panel:
            self.panel.toggle_fullscreen()
        event.accept()
        
    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.window().isFullScreen():
            if self.panel:
                self.panel.toggle_fullscreen()
            event.accept()
        else:
            super().keyPressEvent(event)


class MediaPanel(BaseViewerPanel):
    SUPPORTED_EXTENSIONS = frozenset({
        ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac",
        ".mp4", ".mkv", ".avi", ".mov", ".webm"
    })
    REQUIRED_PACKAGES = []

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        
        self.video_widget = FullScreenVideoWidget(self)
        self.video_widget.panel = self
        self.layout.addWidget(self.video_widget, stretch=1)
        self.player.setVideoOutput(self.video_widget)
        
        # Container for all controls so we can hide them in fullscreen
        self.controls_widget = QWidget(self)
        self.controls_layout = QVBoxLayout(self.controls_widget)
        self.controls_layout.setContentsMargins(5, 5, 5, 5)
        
        # Progress Bar Layout
        progress_layout = QHBoxLayout()
        self.time_label = QLabel("00:00")
        self.duration_label = QLabel("00:00")
        
        self.progress_slider = QSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setRange(0, 0)
        self.progress_slider.sliderMoved.connect(self._seek)
        
        progress_layout.addWidget(self.time_label)
        progress_layout.addWidget(self.progress_slider)
        progress_layout.addWidget(self.duration_label)
        self.controls_layout.addLayout(progress_layout)

        # Controls Layout
        ctrl_layout = QHBoxLayout()
        
        self.play_btn = QPushButton("Play")
        self.play_btn.clicked.connect(self._toggle_play)
        
        self.rewind_btn = QPushButton("⏪ 10s")
        self.rewind_btn.clicked.connect(lambda: self._skip(-10000))
        
        self.forward_btn = QPushButton("10s ⏩")
        self.forward_btn.clicked.connect(lambda: self._skip(10000))
        
        self.fullscreen_btn = QPushButton("Fullscreen")
        self.fullscreen_btn.clicked.connect(self.toggle_fullscreen)
        
        self.volume_label = QLabel("🔊")
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)
        self.volume_slider.setMaximumWidth(100)
        self.volume_slider.valueChanged.connect(self._set_volume)
        
        ctrl_layout.addStretch()
        ctrl_layout.addWidget(self.rewind_btn)
        ctrl_layout.addWidget(self.play_btn)
        ctrl_layout.addWidget(self.forward_btn)
        ctrl_layout.addWidget(self.fullscreen_btn)
        ctrl_layout.addStretch()
        ctrl_layout.addWidget(self.volume_label)
        ctrl_layout.addWidget(self.volume_slider)
        
        self.controls_layout.addLayout(ctrl_layout)
        self.layout.addWidget(self.controls_widget)
        
        # Signal Connections
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.playbackStateChanged.connect(self._state_changed)

    def load(self, filepath: str) -> None:
        self.player.setSource(QUrl.fromLocalFile(filepath))
        self.player.play()

    def _toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _skip(self, offset_ms: int):
        new_pos = max(0, min(self.player.position() + offset_ms, self.player.duration()))
        self.player.setPosition(new_pos)

    def _seek(self, position: int):
        self.player.setPosition(position)
        
    def _set_volume(self, value: int):
        self.audio_output.setVolume(value / 100.0)

    def _position_changed(self, position: int):
        if not self.progress_slider.isSliderDown():
            self.progress_slider.setValue(position)
        self.time_label.setText(_format_time(position))

    def _duration_changed(self, duration: int):
        self.progress_slider.setRange(0, duration)
        self.duration_label.setText(_format_time(duration))
        
    def _state_changed(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.play_btn.setText("Pause")
        else:
            self.play_btn.setText("Play")

    def toggle_fullscreen(self):
        window = self.window()
        if window.isFullScreen():
            window.showNormal()
            self.controls_widget.show()
            if hasattr(window, 'layout'):
                window.layout.setContentsMargins(11, 11, 11, 11)
            window.raise_()
            window.activateWindow()
        else:
            window.showFullScreen()
            self.controls_widget.hide()
            if hasattr(window, 'layout'):
                window.layout.setContentsMargins(0, 0, 0, 0)
            self.video_widget.setFocus()

    def cleanup(self) -> None:
        self.player.stop()
        self.player.setVideoOutput(None)
        self.player.setAudioOutput(None)
