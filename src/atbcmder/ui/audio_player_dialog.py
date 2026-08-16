from __future__ import annotations
import os
from PySide6.QtCore import QUrl, Signal, Qt, QModelIndex
from PySide6.QtGui import QFont, QIcon, QCloseEvent, QPixmap, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QPushButton, 
    QWidget, QListWidgetItem, QLabel, QSlider, QAbstractItemView
)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from atbcmder.core.i18n import tr, on_language_changed

try:
    import mutagen
    MUTAGEN_AVAILABLE = True
except ImportError:
    MUTAGEN_AVAILABLE = False


def extract_audio_metadata(filepath: str) -> tuple[str, str, str, bytes | None]:
    """Returns (title, artist, album, cover_art_bytes)"""
    title = os.path.basename(filepath)
    artist = tr("Unknown Artist")
    album = tr("Unknown Album")
    art_data = None
    
    if not MUTAGEN_AVAILABLE:
        return title, artist, album, art_data
        
    try:
        f = mutagen.File(filepath)
        if not f:
            return title, artist, album, art_data
            
        t = f.get("TIT2") or f.get("title") or f.get("©nam")
        if t: title = str(t[0] if isinstance(t, list) else t)
        
        a = f.get("TPE1") or f.get("artist") or f.get("©ART")
        if a: artist = str(a[0] if isinstance(a, list) else a)
        
        al = f.get("TALB") or f.get("album") or f.get("©alb")
        if al: album = str(al[0] if isinstance(al, list) else al)
        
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
            
    except Exception as e:
        print(f"Error parsing metadata for {filepath}: {e}")
        
    return title, artist, album, art_data

class JumpSlider(QSlider):
    def mousePressEvent(self, ev) -> None:
        super().mousePressEvent(ev)
        if ev.button() == Qt.MouseButton.LeftButton:
            val = self.minimum() + ((self.maximum() - self.minimum()) * ev.position().x()) / self.width()
            self.setValue(int(val))
            self.sliderMoved.emit(self.value())

class AudioPlayerDialog(QDialog):
    background_requested = Signal()
    track_changed = Signal(str)

    def __init__(self, filepaths: list[str], current_index: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.filepaths = filepaths
        self.current_index = current_index
        self.setWindowTitle(tr("Audio Player"))
        self.resize(800, 500)
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)
        
        # Apply modern cool blue styling matching the main app
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #E0EAFC, stop:1 #CFDEF3);
                color: #2c3e50;
            }
            QListWidget {
                background-color: rgba(255, 255, 255, 0.4);
                color: #2c3e50;
                border: 1px solid rgba(128, 128, 128, 0.3);
                border-radius: 8px;
                padding: 8px;
                font-size: 14px;
            }
            QListWidget::item {
                padding: 5px;
                border-bottom: 1px solid rgba(128, 128, 128, 0.1);
            }
            QListWidget::item:selected {
                background-color: rgba(255, 255, 255, 0.8);
                color: #2c3e50;
                border-radius: 4px;
            }
            QListWidget::item:hover:!selected {
                background-color: rgba(255, 255, 255, 0.3);
                border-radius: 4px;
            }
            QPushButton {
                background-color: rgba(255, 255, 255, 0.5);
                color: #2c3e50;
                border: 1px solid rgba(128, 128, 128, 0.2);
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: bold;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: rgba(255, 255, 255, 0.8);
                border: 1px solid rgba(128, 128, 128, 0.3);
            }
            QPushButton:pressed {
                background-color: rgba(255, 255, 255, 0.3);
            }
            QLabel {
                color: #2c3e50;
            }
            QSlider::groove:horizontal {
                border: 1px solid rgba(128, 128, 128, 0.3);
                height: 6px;
                background: rgba(255, 255, 255, 0.5);
                margin: 2px 0;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #FFFFFF;
                border: 1px solid rgba(128, 128, 128, 0.5);
                width: 14px;
                margin: -4px 0;
                border-radius: 7px;
            }
        """)
        
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(20)
        
        # Left Panel (Cover / Info & Controls)
        left_layout = QVBoxLayout()
        left_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # Huge music icon placeholder or Cover Art
        self.cover_label = QLabel("🎵")
        font = QFont()
        font.setPointSize(100)
        self.cover_label.setFont(font)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setFixedSize(250, 250)
        self.cover_label.setStyleSheet("background-color: #2c2c2c; color: #555; border-radius: 15px;")
        
        # Track Name & Artist
        self.track_name_label = QLabel(tr("No track selected"))
        name_font = QFont()
        name_font.setPointSize(16)
        name_font.setBold(True)
        self.track_name_label.setFont(name_font)
        self.track_name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.track_name_label.setWordWrap(True)
        
        self.artist_album_label = QLabel("")
        aa_font = QFont()
        aa_font.setPointSize(12)
        self.artist_album_label.setFont(aa_font)
        self.artist_album_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.artist_album_label.setStyleSheet("color: #555;")
        
        # Progress Bar and Time Labels
        progress_layout = QHBoxLayout()
        self.time_current_label = QLabel("00:00")
        self.progress_slider = JumpSlider(Qt.Orientation.Horizontal)
        self.time_total_label = QLabel("00:00")
        progress_layout.addWidget(self.time_current_label)
        progress_layout.addWidget(self.progress_slider)
        progress_layout.addWidget(self.time_total_label)
        
        # Buttons
        controls_layout = QHBoxLayout()
        self.prev_btn = QPushButton("⏮")
        self.prev_btn.setToolTip(tr("Previous Track"))
        self.play_btn = QPushButton("⏸")
        self.play_btn.setToolTip(tr("Play / Pause"))
        self.next_btn = QPushButton("⏭")
        self.next_btn.setToolTip(tr("Next Track"))
        self.background_btn = QPushButton(tr("Background"))
        self.background_btn.setToolTip(tr("Play in background"))
        
        controls_layout.addWidget(self.prev_btn)
        controls_layout.addWidget(self.play_btn)
        controls_layout.addWidget(self.next_btn)
        controls_layout.addWidget(self.background_btn)
        
        left_layout.addStretch()
        left_layout.addWidget(self.cover_label)
        left_layout.addSpacing(20)
        left_layout.addWidget(self.track_name_label)
        left_layout.addWidget(self.artist_album_label)
        left_layout.addSpacing(20)
        left_layout.addLayout(progress_layout)
        left_layout.addSpacing(20)
        left_layout.addLayout(controls_layout)
        left_layout.addStretch()
        
        # Right Panel (Playlist)
        self.playlist_widget = QListWidget(self)
        self.playlist_widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        
        for path in filepaths:
            title, artist, _, _ = extract_audio_metadata(path)
            item_text = f"{title} - {artist}" if artist != tr("Unknown Artist") else title
            item = QListWidgetItem(item_text)
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.playlist_widget.addItem(item)
            
        # Delete shortcut
        self.delete_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.playlist_widget)
        self.delete_shortcut.activated.connect(self._delete_selected_track)
        self.backspace_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Backspace), self.playlist_widget)
        self.backspace_shortcut.activated.connect(self._delete_selected_track)
            
        main_layout.addLayout(left_layout, stretch=3)
        main_layout.addWidget(self.playlist_widget, stretch=2)

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        
        # Connect signals
        self.playlist_widget.itemActivated.connect(self._on_playlist_double_clicked)
        self.playlist_widget.itemDoubleClicked.connect(self._on_playlist_double_clicked)
        self.playlist_widget.model().rowsMoved.connect(self._on_playlist_reordered)
        self.play_btn.clicked.connect(self._toggle_play)
        self.prev_btn.clicked.connect(self.play_previous)
        self.next_btn.clicked.connect(self.play_next)
        self.background_btn.clicked.connect(self._on_background_clicked)
        self.progress_slider.sliderMoved.connect(self.player.setPosition)
        
        self.play_track(self.current_index)

    def append_tracks(self, paths: list[str]) -> None:
        if not paths:
            return

        new_tracks: list[str] = []
        for path in paths:
            if path and path not in new_tracks:
                new_tracks.append(path)

        if not new_tracks:
            return

        old_tracks = [p for p in self.filepaths if p not in new_tracks]
        self.filepaths = new_tracks + old_tracks

        self.playlist_widget.clear()
        for path in self.filepaths:
            title, artist, _, _ = extract_audio_metadata(path)
            item_text = f"{title} - {artist}" if artist != tr("Unknown Artist") else title
            item = QListWidgetItem(item_text)
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.playlist_widget.addItem(item)

        self.play_track(0)
                
    def play_track(self, index: int) -> None:
        if 0 <= index < len(self.filepaths):
            self.current_index = index
            self.playlist_widget.setCurrentRow(index)
            
            filepath = self.filepaths[index]
            title, artist, album, art_data = extract_audio_metadata(filepath)
            
            self.track_name_label.setText(title)
            self.artist_album_label.setText(f"{artist} • {album}")
            
            if art_data:
                pixmap = QPixmap()
                if pixmap.loadFromData(art_data):
                    pixmap = pixmap.scaled(250, 250, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                    self.cover_label.setPixmap(pixmap)
                    self.cover_label.setText("")
                else:
                    self._set_default_cover()
            else:
                self._set_default_cover()
                
            self.player.stop()
            self.player.setSource(QUrl.fromLocalFile(filepath))
            self.player.play()
            self.track_changed.emit(filepath)
            
    def _set_default_cover(self) -> None:
        self.cover_label.setText("🎵")
        font = QFont()
        font.setPointSize(100)
        self.cover_label.setFont(font)
        self.cover_label.setStyleSheet("background-color: #2c2c2c; color: #555; border-radius: 15px;")
            
    def play_next(self) -> None:
        if self.filepaths:
            next_idx = (self.current_index + 1) % len(self.filepaths)
            self.play_track(next_idx)
            
    def play_previous(self) -> None:
        if self.filepaths:
            prev_idx = (self.current_index - 1) % len(self.filepaths)
            self.play_track(prev_idx)
            
    def _on_playlist_double_clicked(self, item: QListWidgetItem) -> None:
        self.play_track(self.playlist_widget.row(item))
        
    def _on_playlist_reordered(self, parent: QModelIndex, start: int, end: int, destination: QModelIndex, row: int) -> None:
        # Re-sync filepaths from the list widget items
        new_filepaths = []
        for i in range(self.playlist_widget.count()):
            new_filepaths.append(self.playlist_widget.item(i).data(Qt.ItemDataRole.UserRole))
            
        # Update current index
        if self.filepaths and 0 <= self.current_index < len(self.filepaths):
            current_path = self.filepaths[self.current_index]
            try:
                self.current_index = new_filepaths.index(current_path)
            except ValueError:
                self.current_index = 0
                
        self.filepaths = new_filepaths

    def _delete_selected_track(self) -> None:
        selected = self.playlist_widget.selectedItems()
        if not selected:
            return
            
        row = self.playlist_widget.row(selected[0])
        
        # Prevent removing the last track
        if len(self.filepaths) <= 1:
            return
            
        self.playlist_widget.takeItem(row)
        del self.filepaths[row]
        
        if row == self.current_index:
            self.play_track(min(row, len(self.filepaths) - 1))
        elif row < self.current_index:
            self.current_index -= 1
        
    def _toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()
            
    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.play_btn.setText("⏸")
        else:
            self.play_btn.setText("▶")
            
    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.play_next()

    def _on_position_changed(self, position: int) -> None:
        self.progress_slider.setValue(position)
        self.time_current_label.setText(self._format_time(position))
        
    def _on_duration_changed(self, duration: int) -> None:
        self.progress_slider.setMaximum(duration)
        self.time_total_label.setText(self._format_time(duration))
        
    def _format_time(self, ms: int) -> str:
        s = ms // 1000
        m = s // 60
        s = s % 60
        return f"{m:02d}:{s:02d}"

    def _on_background_clicked(self) -> None:
        self.hide()
        self.background_requested.emit()

    def retranslate_ui(self) -> None:
        """Update translated text when application language changes."""
        self.setWindowTitle(tr("Audio Player"))
        self.background_btn.setText(tr("Background"))
        self.background_btn.setToolTip(tr("Play in background"))
        self.prev_btn.setToolTip(tr("Previous Track"))
        self.play_btn.setToolTip(tr("Play / Pause"))
        self.next_btn.setToolTip(tr("Next Track"))
        if self.track_name_label.text() in ("No track selected", tr("No track selected")):
            self.track_name_label.setText(tr("No track selected"))

    def closeEvent(self, event: QCloseEvent) -> None:
        if hasattr(self, "_unsubscribe_i18n") and callable(self._unsubscribe_i18n):
            self._unsubscribe_i18n()
        if self.player:
            self.player.stop()
        super().closeEvent(event)

    def reject(self) -> None:
        if hasattr(self, "_unsubscribe_i18n") and callable(self._unsubscribe_i18n):
            self._unsubscribe_i18n()
        if self.player:
            self.player.stop()
        super().reject()
