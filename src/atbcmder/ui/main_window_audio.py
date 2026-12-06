"""
Background audio player integration.

Split out of ``main_window.py`` (issue #130).
"""
from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING
import weakref

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget, QLabel, QToolButton
import shiboken6

from ..core.i18n import on_language_changed, tr
from ..core.fs_model import FileSystemModel
from ..core.memory_reclaim import ReclaimReason, get_memory_reclaim_coordinator
from .main_window_support import AUDIO_EXTS, _safe_delete_later
from atbcmder.core.theme_metrics import insets, space

logger = logging.getLogger(__name__)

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

    def _connect_audio_playback_state(self) -> None:
        """Connect playbackStateChanged cleanly without duplicate slots."""
        player = getattr(self, "_active_audio_player", None)
        if not player or not getattr(player, "player", None):
            return
        if getattr(self, "_audio_state_connected_to", None) is player.player:
            return
        self._disconnect_audio_playback_state()
        player.player.playbackStateChanged.connect(self._update_audio_play_btn_state)
        self._audio_state_connected_to = player.player

    def _disconnect_audio_playback_state(self) -> None:
        """Disconnect playbackStateChanged from the player it was connected to, if any."""
        connected = getattr(self, "_audio_state_connected_to", None)
        self._audio_state_connected_to = None
        if connected is not None and shiboken6.isValid(connected):
            try:
                connected.playbackStateChanged.disconnect(self._update_audio_play_btn_state)
            except (RuntimeError, TypeError) as exc:
                logger.debug("Failed to disconnect audio playbackStateChanged: %s", exc)

    def _update_audio_marquee_from_player(self) -> None:
        """Refresh marquee text and tooltip safely from the active audio player."""
        player = getattr(self, "_active_audio_player", None)
        filepaths = getattr(player, "filepaths", None) if player else None
        idx = getattr(player, "current_index", -1) if player else -1
        if player and filepaths and 0 <= idx < len(filepaths):
            self._audio_marquee_text = self._audio_display_title(filepaths[idx])
        else:
            self._audio_marquee_text = tr("Audio Playing")
        self._audio_marquee_pos = 0
        if hasattr(self, "_audio_marquee_label") and shiboken6.isValid(self._audio_marquee_label):
            self._audio_marquee_label.setToolTip(self._audio_marquee_text)
        self._update_audio_marquee()

    def _retranslate_audio_ui(self, *_args: object) -> None:
        """Update background audio mini-bar tooltips and marquee text after language changes."""
        if not hasattr(self, "_audio_bg_widget") or not shiboken6.isValid(self._audio_bg_widget):
            return
        self._audio_prev_btn.setToolTip(tr("Previous Track"))
        self._audio_play_btn.setToolTip(tr("Play / Pause"))
        self._audio_next_btn.setToolTip(tr("Next Track"))
        self._audio_restore_btn.setToolTip(tr("Restore Audio Player"))
        self._update_audio_marquee_from_player()

    def retranslate_ui(self) -> None:
        """Retranslate audio mini-bar strings (for standalone mixin or explicit calls)."""
        self._retranslate_audio_ui()

    def _on_audio_background_requested(self) -> None:
        # Create a background indicator in the right panel
        if not hasattr(self, '_audio_bg_widget'):
            self._audio_bg_widget = QWidget(self.right_panel.bg_ops_container)
            bg_layout = QHBoxLayout(self._audio_bg_widget)
            bg_layout.setContentsMargins(*insets("xxs"))
            bg_layout.setSpacing(space("xs"))

            self._audio_prev_btn = QToolButton()
            self._audio_prev_btn.setText("⏮")
            self._audio_prev_btn.clicked.connect(lambda: self._active_audio_player.play_previous() if self._active_audio_player else None)

            from PySide6.QtMultimedia import QMediaPlayer
            self._audio_play_btn = QToolButton()
            self._audio_play_btn.setText("⏸" if self._active_audio_player and self._active_audio_player.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState else "▶")
            self._audio_play_btn.clicked.connect(lambda: self._active_audio_player._toggle_play() if self._active_audio_player else None)

            self._audio_next_btn = QToolButton()
            self._audio_next_btn.setText("⏭")
            self._audio_next_btn.clicked.connect(lambda: self._active_audio_player.play_next() if self._active_audio_player else None)

            self._audio_marquee_label = QLabel(tr("🎵 Audio Playing"))
            self._audio_marquee_label.setFixedWidth(120)

            self._audio_restore_btn = QToolButton()
            self._audio_restore_btn.setText("↗")
            self._audio_restore_btn.clicked.connect(self._restore_audio_dialog)

            bg_layout.addWidget(self._audio_prev_btn)
            bg_layout.addWidget(self._audio_play_btn)
            bg_layout.addWidget(self._audio_next_btn)
            bg_layout.addWidget(self._audio_marquee_label)
            bg_layout.addWidget(self._audio_restore_btn)

            self.right_panel.bg_ops_container.layout().addWidget(self._audio_bg_widget)

            self._audio_marquee_timer = QTimer(self)
            self._audio_marquee_timer.timeout.connect(self._update_audio_marquee)

            self._connect_audio_playback_state()
            self._retranslate_audio_ui()
            if not getattr(self, "_audio_i18n_unsub", None):
                self._audio_i18n_unsub = on_language_changed(self._retranslate_audio_ui)
                self_ref = weakref.ref(self)

                def _cleanup_i18n(*_args: object, ref=self_ref) -> None:
                    owner = ref()
                    if owner is not None:
                        unsub = getattr(owner, "_audio_i18n_unsub", None)
                        if callable(unsub):
                            owner._audio_i18n_unsub = None
                            try:
                                unsub()
                            except (RuntimeError, TypeError):
                                pass

                self._audio_bg_widget.destroyed.connect(_cleanup_i18n)

            self._audio_marquee_timer.start(250)

        else:
            self._connect_audio_playback_state()
            if self._active_audio_player:
                self._update_audio_play_btn_state(self._active_audio_player.player.playbackState())
            self._retranslate_audio_ui()
            self._audio_marquee_timer.start(250)

        self._audio_bg_widget.show()
        self._sync_background_indicators_visibility()

    def _update_audio_play_btn_state(self, state: QMediaPlayer.PlaybackState) -> None:
        btn = getattr(self, '_audio_play_btn', None)
        if btn is not None and shiboken6.isValid(btn):
            from PySide6.QtMultimedia import QMediaPlayer
            btn.setText("⏸" if state == QMediaPlayer.PlaybackState.PlayingState else "▶")

    def _update_audio_marquee(self) -> None:
        label = getattr(self, '_audio_marquee_label', None)
        if label is not None and shiboken6.isValid(label) and hasattr(self, '_audio_marquee_text'):
            text = self._audio_marquee_text
            if len(text) <= 15:
                label.setText(f"🎵 {text}")
            else:
                display_text = (text + " *** " + text)[self._audio_marquee_pos : self._audio_marquee_pos + 15]
                label.setText(f"🎵 {display_text}")
                self._audio_marquee_pos = (self._audio_marquee_pos + 1) % (len(text) + 5)

    def _audio_display_title(self, filepath: str) -> str:
        """Title for the mini-bar without parsing tags on the GUI thread.

        Uses the player's background-extracted metadata when it is ready and
        the file name until then (``metadata_updated`` refreshes it later).
        """
        player = getattr(self, "_active_audio_player", None)
        display_title = getattr(player, "display_title", None)
        title = display_title(filepath) if callable(display_title) else None
        return title or os.path.basename(filepath)

    def _on_audio_track_changed(self, filepath: str) -> None:
        label = getattr(self, '_audio_marquee_label', None)
        if label is not None and shiboken6.isValid(label):
            self._audio_marquee_text = self._audio_display_title(filepath)
            self._audio_marquee_pos = 0
            label.setToolTip(self._audio_marquee_text)
            self._update_audio_marquee()

    def _on_audio_metadata_updated(self, filepath: str) -> None:
        player = getattr(self, "_active_audio_player", None)
        current = getattr(player, "_current_filepath", None)
        if filepath == current:
            self._on_audio_track_changed(filepath)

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
                self._disconnect_audio_playback_state()

    def _on_audio_player_finished(self) -> None:
        self._disconnect_audio_playback_state()
        self._active_audio_player = None
        unsub = getattr(self, "_audio_i18n_unsub", None)
        if callable(unsub):
            try:
                unsub()
            except (RuntimeError, TypeError):
                pass
            self._audio_i18n_unsub = None
        if hasattr(self, '_audio_bg_widget'):
            self._audio_marquee_timer.stop()
            _safe_delete_later(self._audio_marquee_timer)
            delattr(self, '_audio_marquee_timer')
            self.right_panel.bg_ops_container.layout().removeWidget(self._audio_bg_widget)
            self._audio_bg_widget.hide()
            _safe_delete_later(self._audio_bg_widget)
            delattr(self, '_audio_bg_widget')
        for attr in (
            '_audio_prev_btn',
            '_audio_play_btn',
            '_audio_next_btn',
            '_audio_marquee_label',
            '_audio_restore_btn',
        ):
            if hasattr(self, attr):
                delattr(self, attr)
        self._sync_background_indicators_visibility()
        app = QApplication.instance()
        if isinstance(app, QApplication):
            get_memory_reclaim_coordinator(app).request_reclaim(ReclaimReason.VIEWER_CLOSED)
