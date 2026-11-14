"""
Background audio player integration.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QWidget, QLabel, QToolButton

from ..core.i18n import tr
from ..core.fs_model import FileSystemModel
from .main_window_support import AUDIO_EXTS, _safe_delete_later

if TYPE_CHECKING:
    # QtMultimedia is optional; it is imported lazily at runtime.
    from PySide6.QtMultimedia import QMediaPlayer


class AudioMixin:
    """Background audio player integration. Mixed into ``MainWindow``."""

    def _build_audio_list(self, current_path: str, model: FileSystemModel) -> tuple[list[str], int]:
        audio_list = []
        current_idx = 0
        for i in range(model.rowCount()):
            e = model.entry_at(i)
            if not e.is_dir and e.path.lower().endswith(AUDIO_EXTS):
                if e.path == current_path:
                    current_idx = len(audio_list)
                audio_list.append(e.path)
        return audio_list if audio_list else [current_path], current_idx

    def _on_audio_background_requested(self) -> None:
        # Create a background indicator in the right panel
        if not hasattr(self, '_audio_bg_widget'):
            self._audio_bg_widget = QWidget(self.right_panel.bg_ops_container)
            bg_layout = QHBoxLayout(self._audio_bg_widget)
            bg_layout.setContentsMargins(2, 2, 2, 2)
            bg_layout.setSpacing(4)

            self._audio_prev_btn = QToolButton()
            self._audio_prev_btn.setText("⏮")
            self._audio_prev_btn.setToolTip(tr("Previous Track"))
            self._audio_prev_btn.clicked.connect(lambda: self._active_audio_player.play_previous() if self._active_audio_player else None)

            from PySide6.QtMultimedia import QMediaPlayer
            self._audio_play_btn = QToolButton()
            self._audio_play_btn.setText("⏸" if self._active_audio_player and self._active_audio_player.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState else "▶")
            self._audio_play_btn.setToolTip(tr("Play / Pause"))
            self._audio_play_btn.clicked.connect(lambda: self._active_audio_player._toggle_play() if self._active_audio_player else None)

            self._audio_next_btn = QToolButton()
            self._audio_next_btn.setText("⏭")
            self._audio_next_btn.setToolTip(tr("Next Track"))
            self._audio_next_btn.clicked.connect(lambda: self._active_audio_player.play_next() if self._active_audio_player else None)

            self._audio_marquee_label = QLabel(tr("🎵 Audio Playing"))
            self._audio_marquee_label.setFixedWidth(120)

            self._audio_restore_btn = QToolButton()
            self._audio_restore_btn.setText("↗")
            self._audio_restore_btn.setToolTip(tr("Restore Audio Player"))
            self._audio_restore_btn.clicked.connect(self._restore_audio_dialog)

            bg_layout.addWidget(self._audio_prev_btn)
            bg_layout.addWidget(self._audio_play_btn)
            bg_layout.addWidget(self._audio_next_btn)
            bg_layout.addWidget(self._audio_marquee_label)
            bg_layout.addWidget(self._audio_restore_btn)

            self.right_panel.bg_ops_container.layout().addWidget(self._audio_bg_widget)

            self._audio_marquee_timer = QTimer(self)
            self._audio_marquee_timer.timeout.connect(self._update_audio_marquee)

            if self._active_audio_player:
                self._active_audio_player.player.playbackStateChanged.connect(self._update_audio_play_btn_state)

            if self._active_audio_player and self._active_audio_player.filepaths:
                current_file = self._active_audio_player.filepaths[self._active_audio_player.current_index]
                from atbcmder.ui.audio_player_dialog import extract_audio_metadata
                title, artist, _, _ = extract_audio_metadata(current_file)
                self._audio_marquee_text = f"{title} - {artist}" if artist != tr("Unknown Artist") else title
            else:
                self._audio_marquee_text = tr("Audio Playing")

            self._audio_marquee_pos = 0
            self._audio_marquee_timer.start(250)

        else:
            self._audio_marquee_timer.start(250)
            if self._active_audio_player:
                self._update_audio_play_btn_state(self._active_audio_player.player.playbackState())
                current_file = self._active_audio_player.filepaths[self._active_audio_player.current_index]
                from atbcmder.ui.audio_player_dialog import extract_audio_metadata
                title, artist, _, _ = extract_audio_metadata(current_file)
                self._audio_marquee_text = f"{title} - {artist}" if artist != tr("Unknown Artist") else title

        self._audio_bg_widget.show()
        self._sync_background_indicators_visibility()

    def _update_audio_play_btn_state(self, state: QMediaPlayer.PlaybackState) -> None:
        if hasattr(self, '_audio_play_btn'):
            from PySide6.QtMultimedia import QMediaPlayer
            self._audio_play_btn.setText("⏸" if state == QMediaPlayer.PlaybackState.PlayingState else "▶")

    def _update_audio_marquee(self) -> None:
        if hasattr(self, '_audio_marquee_label') and hasattr(self, '_audio_marquee_text'):
            text = self._audio_marquee_text
            if len(text) <= 15:
                self._audio_marquee_label.setText(f"🎵 {text}")
            else:
                display_text = (text + " *** " + text)[self._audio_marquee_pos : self._audio_marquee_pos + 15]
                self._audio_marquee_label.setText(f"🎵 {display_text}")
                self._audio_marquee_pos = (self._audio_marquee_pos + 1) % (len(text) + 5)

    def _on_audio_track_changed(self, filepath: str) -> None:
        if hasattr(self, '_audio_marquee_label'):
            from atbcmder.ui.audio_player_dialog import extract_audio_metadata
            title, artist, _, _ = extract_audio_metadata(filepath)
            self._audio_marquee_text = f"{title} - {artist}" if artist != tr("Unknown Artist") else title
            self._audio_marquee_pos = 0
            self._audio_marquee_label.setToolTip(self._audio_marquee_text)

    def _restore_audio_dialog(self) -> None:
        if self._active_audio_player:
            self._active_audio_player.showNormal()
            self._active_audio_player.raise_()
            self._active_audio_player.activateWindow()
            if hasattr(self, '_audio_bg_widget'):
                self._audio_marquee_timer.stop()
                self._audio_bg_widget.setVisible(False)
                self._sync_background_indicators_visibility()
                # Disconnect the state changed signal so it doesn't leak memory on multiple hides/shows
                try:
                    self._active_audio_player.player.playbackStateChanged.disconnect(self._update_audio_play_btn_state)
                except Exception:
                    pass

    def _on_audio_player_finished(self) -> None:
        self._active_audio_player = None
        if hasattr(self, '_audio_bg_widget'):
            self._audio_marquee_timer.stop()
            _safe_delete_later(self._audio_marquee_timer)
            delattr(self, '_audio_marquee_timer')
            self.right_panel.bg_ops_container.layout().removeWidget(self._audio_bg_widget)
            self._audio_bg_widget.hide()
            _safe_delete_later(self._audio_bg_widget)
            delattr(self, '_audio_bg_widget')
        self._sync_background_indicators_visibility()
