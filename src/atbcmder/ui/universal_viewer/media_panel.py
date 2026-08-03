from __future__ import annotations
import os
from PySide6.QtCore import QUrl, Qt, QEvent
from PySide6.QtGui import QPixmap, QImage, QFont
from PySide6.QtWidgets import QVBoxLayout, QLabel, QPushButton, QHBoxLayout, QSlider, QStyle, QWidget, QStackedWidget
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from .base_panel import BaseViewerPanel
from atbcmder.core.i18n import tr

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


class AudioWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout.setSpacing(20)
        
        self.cover_label = QLabel(self)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setFixedSize(300, 300)
        self.cover_label.setStyleSheet("background-color: #222; border-radius: 10px;")
        
        self.title_label = QLabel(tr("Unknown Title"))
        title_font = QFont()
        title_font.setPointSize(24)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.artist_label = QLabel(tr("Unknown Artist"))
        artist_font = QFont()
        artist_font.setPointSize(16)
        self.artist_label.setFont(artist_font)
        self.artist_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.artist_label.setStyleSheet("color: #888;")
        
        self.album_label = QLabel(tr("Unknown Album"))
        album_font = QFont()
        album_font.setPointSize(14)
        self.album_label.setFont(album_font)
        self.album_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.album_label.setStyleSheet("color: #666;")
        
        self.layout.addStretch()
        self.layout.addWidget(self.cover_label)
        self.layout.addWidget(self.title_label)
        self.layout.addWidget(self.artist_label)
        self.layout.addWidget(self.album_label)
        self.layout.addStretch()
        
        self.setDefaultCover()

    def setDefaultCover(self):
        self.cover_label.setText("🎵")
        font = QFont()
        font.setPointSize(100)
        self.cover_label.setFont(font)
        self.cover_label.setStyleSheet("background-color: #2c2c2c; color: #555; border-radius: 15px;")
        
    def loadMetadata(self, filepath: str):
        self.title_label.setText(os.path.basename(filepath))
        self.artist_label.setText(tr("Unknown Artist"))
        self.album_label.setText(tr("Unknown Album"))
        self.setDefaultCover()
        
        if not MUTAGEN_AVAILABLE:
            return
            
        try:
            f = mutagen.File(filepath)
            if f is None:
                return
                
            # Mutagen provides dictionary-like access to tags, but types can be lists.
            title = f.get("TIT2") or f.get("title") or f.get("©nam")
            if title:
                self.title_label.setText(str(title[0] if isinstance(title, list) else title))
                
            artist = f.get("TPE1") or f.get("artist") or f.get("©ART")
            if artist:
                self.artist_label.setText(str(artist[0] if isinstance(artist, list) else artist))
                
            album = f.get("TALB") or f.get("album") or f.get("©alb")
            if album:
                self.album_label.setText(str(album[0] if isinstance(album, list) else album))
                
            art_data = None
            if hasattr(f, "tags") and f.tags:
                for key, tag in f.tags.items():
                    if key.startswith("APIC:"):
                        art_data = tag.data
                        break
                    elif key == "covr":
                        art_data = tag[0] if isinstance(tag, list) else tag
                        break
            
            if not art_data and hasattr(f, "pictures") and f.pictures:
                art_data = f.pictures[0].data

            if art_data:
                pixmap = QPixmap()
                if pixmap.loadFromData(art_data):
                    pixmap = pixmap.scaled(300, 300, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                    self.cover_label.setPixmap(pixmap)
                    self.cover_label.setText("")
        except Exception as e:
            print(f"Error parsing metadata for {filepath}: {e}")

class MediaPanel(BaseViewerPanel):
    AUDIO_EXTENSIONS = frozenset({".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"})
    VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".avi", ".mov", ".webm"})
    SUPPORTED_EXTENSIONS = frozenset(AUDIO_EXTENSIONS | VIDEO_EXTENSIONS)
    REQUIRED_PACKAGES = []

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        
        self.display_stack = QStackedWidget(self)
        self.layout.addWidget(self.display_stack, stretch=1)
        
        self.video_widget = FullScreenVideoWidget(self)
        self.video_widget.panel = self
        self.player.setVideoOutput(self.video_widget)
        
        self.audio_widget = AudioWidget(self)
        
        self.display_stack.addWidget(self.video_widget)
        self.display_stack.addWidget(self.audio_widget)
        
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
        
        self.play_btn = QPushButton(tr("Play"))
        self.play_btn.clicked.connect(self._toggle_play)
        
        self.rewind_btn = QPushButton(tr("⏪ 10s"))
        self.rewind_btn.clicked.connect(lambda: self._skip(-10000))
        
        self.forward_btn = QPushButton(tr("10s ⏩"))
        self.forward_btn.clicked.connect(lambda: self._skip(10000))
        
        self.fullscreen_btn = QPushButton(tr("Fullscreen"))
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
        self._is_loaded = True
        ext = os.path.splitext(filepath)[1].lower()
        if ext in self.AUDIO_EXTENSIONS:
            self.display_stack.setCurrentWidget(self.audio_widget)
            self.audio_widget.loadMetadata(filepath)
            self.fullscreen_btn.hide()
        else:
            self.display_stack.setCurrentWidget(self.video_widget)
            self.fullscreen_btn.show()
            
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
            self.play_btn.setText(tr("Pause"))
        else:
            self.play_btn.setText(tr("Play"))

    def showEvent(self, event):
        super().showEvent(event)
        win = self.window()
        if win and not getattr(self, "_installed_event_filter", False):
            win.installEventFilter(self)
            self._installed_event_filter = True

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.WindowStateChange:
            win = self.window()
            if win:
                if win.isFullScreen():
                    self.controls_widget.hide()
                else:
                    self.controls_widget.show()
        return super().eventFilter(watched, event)

    def toggle_fullscreen(self):
        window = self.window()
        if not window:
            return
        if window.isFullScreen():
            window.showNormal()
            self.controls_widget.show()
            window.raise_()
            window.activateWindow()
        else:
            window.showFullScreen()
            self.controls_widget.hide()
            self.video_widget.setFocus()

    def cleanup(self) -> None:
        win = self.window()
        if win and getattr(self, "_installed_event_filter", False):
            try:
                win.removeEventFilter(self)
            except Exception:
                pass
            self._installed_event_filter = False
        self.player.stop()
        self.player.setVideoOutput(None)
        self.player.setAudioOutput(None)
        
    def retranslate_ui(self) -> None:
        """Re-apply translations."""
        if hasattr(self, 'audio_widget'):
            if self.audio_widget.artist_label.text() == "Unknown Artist" or self.audio_widget.artist_label.text() == tr("Unknown Artist"):
                self.audio_widget.artist_label.setText(tr("Unknown Artist"))
            if self.audio_widget.album_label.text() == "Unknown Album" or self.audio_widget.album_label.text() == tr("Unknown Album"):
                self.audio_widget.album_label.setText(tr("Unknown Album"))
        
        if hasattr(self, 'play_btn'):
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.play_btn.setText(tr("Pause"))
            else:
                self.play_btn.setText(tr("Play"))
                
        if hasattr(self, 'rewind_btn'):
            self.rewind_btn.setText(tr("⏪ 10s"))
        if hasattr(self, 'forward_btn'):
            self.forward_btn.setText(tr("10s ⏩"))
        if hasattr(self, 'fullscreen_btn'):
            self.fullscreen_btn.setText(tr("Fullscreen"))
