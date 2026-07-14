from __future__ import annotations
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QPushButton, QWidget
from atbcmder.core.i18n import tr


class AudioPlayerDialog(QDialog):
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
