"""MediaPanel — Feature-rich audio and video player panel for Universal Viewer and Quick View."""
from __future__ import annotations

import datetime
import logging
import os
import stat
from typing import Any, Optional

from PySide6.QtCore import QEvent, QPoint, QSizeF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QFont, QGuiApplication, QKeyEvent, QMouseEvent, QPainter, QPixmap, QWheelEvent,
)
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QGraphicsScene, QGraphicsView, QLabel, QMainWindow,
    QStackedWidget, QVBoxLayout, QWidget,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem

from .base_panel import BaseViewerPanel
from .subtitle_overlay import SubtitleOverlayWidget
from .video_osd_overlay import VideoOsdControls, VideoHudFeedback, format_time_ms
from .playlist_popup import PlaylistPopup
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.media_helpers import (
    SubtitleTrack, find_subtitles_for_video, find_sibling_videos,
    PlaybackHistoryManager
)
from atbcmder.ui.utils import _is_dark_mode
from atbcmder.core.theme_metrics import font_px, space

logger = logging.getLogger(__name__)

try:
    import mutagen
    MUTAGEN_AVAILABLE = True
except ImportError:
    MUTAGEN_AVAILABLE = False


def _media_is_dark() -> bool:
    """Return True if either the Qt palette or ThemeManager indicates dark mode."""
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # Theme lookup is cosmetic; fall back to the light palette.
        return False


class VideoSurfaceWidget(QGraphicsView):
    """Graphics-backed video surface supporting real rotation, aspect ratio, and rich input."""

    def __init__(self, panel: MediaPanel, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.panel: MediaPanel = panel
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.video_item = QGraphicsVideoItem()
        self._scene.addItem(self.video_item)

        self._rotation_degrees: int = 0
        self._aspect_ratio_mode: Qt.AspectRatioMode = Qt.AspectRatioMode.KeepAspectRatio

        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setBackgroundBrush(Qt.GlobalColor.black)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setMouseTracking(True)

        self.video_item.nativeSizeChanged.connect(lambda _: self._sync_video_geometry())
        self._sync_video_geometry()

    def aspectRatioMode(self) -> Qt.AspectRatioMode:
        return self._aspect_ratio_mode

    def setAspectRatioMode(self, mode: Qt.AspectRatioMode) -> None:
        self._aspect_ratio_mode = mode
        self.video_item.setAspectRatioMode(mode)
        self._sync_video_geometry()

    def rotation(self) -> int:
        return self._rotation_degrees

    def setRotation(self, degrees: int) -> None:
        self._rotation_degrees = degrees % 360
        self.video_item.setRotation(float(self._rotation_degrees))
        self._sync_video_geometry()

    def _sync_video_geometry(self) -> None:
        vp = self.viewport()
        vw = float(max(1, vp.width() if vp else self.width()))
        vh = float(max(1, vp.height() if vp else self.height()))
        if self._rotation_degrees in (90, 270):
            w, h = vh, vw
        else:
            w, h = vw, vh
        self.video_item.setSize(QSizeF(w, h))
        self.video_item.setTransformOriginPoint(w / 2.0, h / 2.0)
        self.video_item.setPos(-w / 2.0, -h / 2.0)
        self._scene.setSceneRect(-vw / 2.0, -vh / 2.0, vw, vh)
        self.centerOn(0.0, 0.0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_video_geometry()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.panel.toggle_fullscreen()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            # Single click toggles play/pause
            self.panel.toggle_play()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self.panel.on_user_active()
        super().mouseMoveEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta > 0:
            self.panel.adjust_volume(5)
        elif delta < 0:
            self.panel.adjust_volume(-5)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.panel.handle_key_event(event):
            event.accept()
        else:
            super().keyPressEvent(event)


class VideoContainer(QWidget):
    """Container holding the QVideoWidget, SubtitleOverlay, HUD, and floating OSD controls."""

    def __init__(self, panel: MediaPanel, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.panel: MediaPanel = panel
        self.setMouseTracking(True)

        self.video_widget = VideoSurfaceWidget(panel, self)
        self.subtitle_overlay = SubtitleOverlayWidget(self)
        self.hud_feedback = VideoHudFeedback(self)

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.layout.addWidget(self.video_widget)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Match overlay geometry with container geometry
        r = self.rect()
        self.subtitle_overlay.setGeometry(r)
        self.hud_feedback.setGeometry(r)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self.panel.on_user_active()
        super().mouseMoveEvent(event)


class AudioWidget(QWidget):
    """Music cover art and metadata display for audio files."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("AudioWidget")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._using_unknown_title: bool = True
        self._using_unknown_artist: bool = True
        self._using_unknown_album: bool = True
        self._has_cover_art: bool = False

        self.layout = QVBoxLayout(self)
        self.layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout.setSpacing(space("xl"))

        self.cover_label = QLabel(self)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setFixedSize(280, 280)

        self.title_label = QLabel(tr("Unknown Title"), self)
        title_font = QFont()
        title_font.setPointSize(20)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.artist_label = QLabel(tr("Unknown Artist"), self)
        artist_font = QFont()
        artist_font.setPointSize(15)
        self.artist_label.setFont(artist_font)
        self.artist_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.album_label = QLabel(tr("Unknown Album"), self)
        album_font = QFont()
        album_font.setPointSize(13)
        self.album_label.setFont(album_font)
        self.album_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.tech_info_label = QLabel("", self)
        self.tech_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.layout.addStretch()
        self.layout.addWidget(self.cover_label)
        self.layout.addWidget(self.title_label)
        self.layout.addWidget(self.artist_label)
        self.layout.addWidget(self.album_label)
        self.layout.addWidget(self.tech_info_label)
        self.layout.addStretch()

        self.setDefaultCover()
        self.apply_theme()
        try:
            from atbcmder.core.theme_manager import ThemeManager
            ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        except Exception as exc:  # Theme signal optional; the panel keeps its current colours.
            logger.debug("Failed to connect ThemeManager.theme_changed: %s", exc)

    def _on_theme_changed(self, _theme: str = "") -> None:
        self.apply_theme()

    def apply_theme(self) -> None:
        """Apply cohesive light/dark palette colors to AudioWidget and labels."""
        if getattr(self, "_updating_theme", False):
            return
        self._updating_theme = True
        try:
            dark = _media_is_dark()
            if dark:
                root_style = "QWidget#AudioWidget { background-color: #0F172A; }"
                if self._has_cover_art:
                    cover_style = "background-color: #1E293B; border-radius: 14px; border: 1px solid #334155;"
                else:
                    cover_style = "background-color: #1E293B; color: #64748B; border-radius: 14px; border: 1px solid #334155;"
                title_style = "color: #F8FAFC; background: transparent;"
                artist_style = "color: #CBD5E1; background: transparent;"
                album_style = "color: #94A3B8; background: transparent;"
                tech_style = f"color: #38BDF8; font-size: {font_px('footnote')}px; font-weight: 500; margin-top: 4px; background: transparent;"
            else:
                root_style = "QWidget#AudioWidget { background-color: #F8FAFC; }"
                if self._has_cover_art:
                    cover_style = "background-color: #E2E8F0; border-radius: 14px; border: 1px solid #CBD5E1;"
                else:
                    cover_style = "background-color: #E2E8F0; color: #64748B; border-radius: 14px; border: 1px solid #CBD5E1;"
                title_style = "color: #0F172A; background: transparent;"
                artist_style = "color: #334155; background: transparent;"
                album_style = "color: #64748B; background: transparent;"
                tech_style = f"color: #0284C7; font-size: {font_px('footnote')}px; font-weight: 500; margin-top: 4px; background: transparent;"

            for widget, style in (
                (self, root_style),
                (self.cover_label, cover_style),
                (self.title_label, title_style),
                (self.artist_label, artist_style),
                (self.album_label, album_style),
                (self.tech_info_label, tech_style),
            ):
                if widget.styleSheet() != style:
                    widget.setStyleSheet(style)
        finally:
            self._updating_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self.apply_theme()

    def setDefaultCover(self) -> None:
        self._has_cover_art = False
        self.cover_label.setPixmap(QPixmap())
        self.cover_label.setText("🎵")
        font = QFont()
        font.setPointSize(90)
        self.cover_label.setFont(font)
        self.apply_theme()

    def retranslate_ui(self) -> None:
        """Retranslate fallback metadata labels regardless of active language."""
        if self._using_unknown_title:
            self.title_label.setText(tr("Unknown Title"))
        if self._using_unknown_artist:
            self.artist_label.setText(tr("Unknown Artist"))
        if self._using_unknown_album:
            self.album_label.setText(tr("Unknown Album"))

    def loadMetadata(self, filepath: str) -> None:
        self.title_label.setText(os.path.basename(filepath))
        self._using_unknown_title = False
        self.artist_label.setText(tr("Unknown Artist"))
        self._using_unknown_artist = True
        self.album_label.setText(tr("Unknown Album"))
        self._using_unknown_album = True
        self.tech_info_label.setText("")
        self.setDefaultCover()

        if not MUTAGEN_AVAILABLE:
            return

        try:
            f = mutagen.File(filepath)
            if f is None:
                return

            def _clean(val: Any) -> str:
                if isinstance(val, (list, tuple)) and val:
                    return str(val[0])
                return str(val) if val is not None else ""

            title = f.get("TIT2") or f.get("title") or f.get("©nam")
            clean_title = _clean(title).strip() if title else ""
            if clean_title:
                self.title_label.setText(clean_title)
                self._using_unknown_title = False

            artist = f.get("TPE1") or f.get("artist") or f.get("©ART")
            clean_artist = _clean(artist).strip() if artist else ""
            if clean_artist:
                self.artist_label.setText(clean_artist)
                self._using_unknown_artist = False

            album = f.get("TALB") or f.get("album") or f.get("©alb")
            year = f.get("TDRC") or f.get("TYER") or f.get("date") or f.get("©day")
            genre = f.get("TCON") or f.get("genre") or f.get("©gen")

            album_parts = []
            if album:
                album_parts.append(_clean(album))
            if year:
                album_parts.append(f"({_clean(year)[:4]})")
            if genre:
                album_parts.append(f"• {_clean(genre)}")
            if album_parts:
                self.album_label.setText(" ".join(album_parts))
                self._using_unknown_album = False

            # Technical details
            tech_parts = []
            ext = os.path.splitext(filepath)[1].upper().replace(".", "")
            if ext:
                tech_parts.append(ext)

            if hasattr(f, "info") and f.info:
                bitrate = getattr(f.info, "bitrate", 0)
                if bitrate and bitrate > 0:
                    tech_parts.append(f"{bitrate // 1000} kbps")
                sample_rate = getattr(f.info, "sample_rate", 0)
                if sample_rate and sample_rate > 0:
                    tech_parts.append(f"{sample_rate / 1000:.1f} kHz")
                channels = getattr(f.info, "channels", 0)
                if channels == 2:
                    tech_parts.append("Stereo")
                elif channels == 1:
                    tech_parts.append("Mono")
                elif channels > 2:
                    tech_parts.append(f"{channels} ch")

            if tech_parts:
                self.tech_info_label.setText(" • ".join(tech_parts))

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
                    pixmap = pixmap.scaled(
                        280, 280,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation
                    )
                    self._has_cover_art = True
                    self.cover_label.setPixmap(pixmap)
                    self.cover_label.setText("")
                    self.apply_theme()
        except Exception as exc:  # Cover art is optional; the default cover stays.
            logger.debug("Failed to extract media cover art: %s", exc)


class MediaPanel(BaseViewerPanel):
    """Universal Viewer media playback panel supporting video, audio, subtitles, playlists, and OSD."""

    AUDIO_EXTENSIONS = frozenset({
        ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".wma", ".aiff", ".opus", ".ape", ".mp2"
    })
    VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".ts"})
    SUPPORTED_EXTENSIONS = frozenset(AUDIO_EXTENSIONS | VIDEO_EXTENSIONS)
    REQUIRED_PACKAGES = []

    file_changed = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self.is_video_mode: bool = True
        self.sibling_videos: list[str] = []
        self.sibling_index: int = -1

        # Subtitle state
        self.subtitle_paths: list[str] = []
        self.current_subtitle_track: Optional[SubtitleTrack] = None
        self.active_subtitle_index: int = -1

        # Playback configuration
        self.playback_rates: list[float] = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
        self.current_rate_idx: int = 2  # 1.0x
        self.loop_mode: str = "none"  # "none", "single", "playlist"
        self.rotation_degrees: int = 0
        self.history_mgr = PlaybackHistoryManager()

        # Layout
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        # Player setup
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(1.0)

        # Stacks (Video / Audio)
        self.display_stack = QStackedWidget(self)
        self.main_layout.addWidget(self.display_stack, stretch=1)

        self.video_container = VideoContainer(self, self)
        self.player.setVideoOutput(self.video_container.video_widget.video_item)

        self.audio_widget = AudioWidget(self)
        self.display_stack.addWidget(self.video_container)
        self.display_stack.addWidget(self.audio_widget)

        # OSD Controls Bar
        self.osd_controls = VideoOsdControls(self)
        self.main_layout.addWidget(self.osd_controls)

        # Inactivity timer for auto-hiding OSD and mouse cursor in fullscreen
        self._inactivity_timer = QTimer(self)
        self._inactivity_timer.setInterval(2500)
        self._inactivity_timer.timeout.connect(self._on_inactivity_timeout)

        # Self-owned resume timer (stopped on load/cleanup and guarded by target filepath)
        self._resume_timer = QTimer(self)
        self._resume_timer.setSingleShot(True)
        self._resume_timer.timeout.connect(self._on_resume_timer_timeout)
        self._pending_resume_filepath: str = ""
        self._pending_resume_pos_ms: int = 0

        self._is_active: bool = True

        # Signals
        self._connect_signals()

    def _connect_signals(self) -> None:
        # Player signals
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)

        # OSD Controls signals
        self.osd_controls.play_pause_clicked.connect(self.toggle_play)
        self.osd_controls.seek_requested.connect(self.seek)
        self.osd_controls.skip_relative_requested.connect(self.skip_relative)
        self.osd_controls.prev_video_clicked.connect(self.prev_video)
        self.osd_controls.next_video_clicked.connect(self.next_video)
        self.osd_controls.speed_changed.connect(self.set_playback_rate)
        self.osd_controls.volume_changed.connect(self.set_volume)
        self.osd_controls.mute_toggled.connect(self.toggle_mute)
        self.osd_controls.subtitle_track_selected.connect(self.select_subtitle_track)
        self.osd_controls.loop_mode_toggled.connect(self.toggle_loop_mode)
        self.osd_controls.rotate_clicked.connect(self.rotate_video)
        self.osd_controls.aspect_ratio_clicked.connect(self.cycle_aspect_ratio)
        self.osd_controls.snapshot_clicked.connect(self.capture_snapshot)
        self.osd_controls.playlist_clicked.connect(self.show_playlist_popup)
        self.osd_controls.fullscreen_toggled.connect(self.toggle_fullscreen)

    def load(self, filepath: str) -> None:
        """Load media file and initialize subtitle detection, playlist and resume."""
        self._resume_timer.stop()
        self._pending_resume_filepath = ""
        self._pending_resume_pos_ms = 0

        self._is_loaded = True
        self.filepath = os.path.abspath(filepath)
        self.rotation_degrees = 0
        self.video_container.video_widget.setRotation(0)

        try:
            st = os.stat(self.filepath)
            if not stat.S_ISREG(st.st_mode):
                self._is_loaded = False
                self.player.stop()
                self.show_hud("⚠️", safe_tr("Skipped special file '%s': not a regular file", filepath))
                return
        except OSError:  # Let the player report its own load error.
            pass

        ext = os.path.splitext(self.filepath)[1].lower()

        self.is_video_mode = ext not in self.AUDIO_EXTENSIONS
        if self.is_video_mode:
            self.display_stack.setCurrentWidget(self.video_container)
            self.osd_controls.btn_rotate.show()
            self.osd_controls.btn_aspect.show()
            self.osd_controls.btn_snapshot.show()
            self.osd_controls.btn_subtitles.show()
            self.osd_controls.btn_fullscreen.show()
            self._load_subtitles()
            self._load_playlist()
        else:
            self.display_stack.setCurrentWidget(self.audio_widget)
            self.audio_widget.loadMetadata(self.filepath)
            self.osd_controls.btn_rotate.hide()
            self.osd_controls.btn_aspect.hide()
            self.osd_controls.btn_snapshot.hide()
            self.osd_controls.btn_subtitles.hide()
            self.osd_controls.btn_fullscreen.hide()

        self.player.setSource(QUrl.fromLocalFile(self.filepath))
        self.player.play()

        # Check playback history resume
        saved_pos = self.history_mgr.get_position(self.filepath)
        if saved_pos and saved_pos > 3000:
            self._pending_resume_filepath = self.filepath
            self._pending_resume_pos_ms = saved_pos
            self._resume_timer.start(150)

    def _on_resume_timer_timeout(self) -> None:
        target_path = self._pending_resume_filepath
        pos_ms = self._pending_resume_pos_ms
        self._pending_resume_filepath = ""
        self._pending_resume_pos_ms = 0
        if not target_path or pos_ms <= 0:
            return
        self._apply_resume_position(pos_ms, expected_filepath=target_path)

    def _apply_resume_position(self, pos_ms: int, expected_filepath: Optional[str] = None) -> None:
        if not getattr(self, "_is_active", True):
            return
        if expected_filepath is not None and self.filepath != expected_filepath:
            return
        self.player.setPosition(pos_ms)
        self.show_hud("⏱", safe_tr("Resumed from %s", format_time_ms(pos_ms)))

    def _load_subtitles(self) -> None:
        self.subtitle_paths = find_subtitles_for_video(self.filepath)

        if self.subtitle_paths:
            # Auto-select first matching subtitle
            self.select_subtitle_track(0)
        else:
            self.current_subtitle_track = None
            self.active_subtitle_index = -1
            self.video_container.subtitle_overlay.clear_text()
            self.osd_controls.update_subtitles_menu([], -1)

    def _load_playlist(self) -> None:
        self.sibling_videos, self.sibling_index = find_sibling_videos(
            self.filepath, self.VIDEO_EXTENSIONS
        )
        has_siblings = len(self.sibling_videos) > 1
        self.osd_controls.btn_prev.setEnabled(has_siblings)
        self.osd_controls.btn_next.setEnabled(has_siblings)
        self.osd_controls.btn_playlist.setEnabled(has_siblings)

    # ------------------------------------------------------------------
    # Playback Actions
    # ------------------------------------------------------------------

    def toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self.show_hud("⏸", tr("Paused"))
        else:
            self.player.play()
            self.show_hud("▶", tr("Playing"))

    def seek(self, position_ms: int) -> None:
        self.player.setPosition(position_ms)

    def skip_relative(self, offset_ms: int) -> None:
        dur = self.player.duration()
        new_pos = max(0, min(self.player.position() + offset_ms, dur))
        self.player.setPosition(new_pos)
        icon = "⏩" if offset_ms > 0 else "⏪"
        sign = "+" if offset_ms > 0 else ""
        text = f"{sign}{offset_ms // 1000}s ({format_time_ms(new_pos)} / {format_time_ms(dur)})"
        self.show_hud(icon, text)

    def step_frame(self, forward: bool = True) -> None:
        """Step video frame-by-frame forward or backward (approx 100ms per step)."""
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        offset = 100 if forward else -100
        self.skip_relative(offset)

    def set_playback_rate(self, rate: float) -> None:
        self.player.setPlaybackRate(rate)
        self.osd_controls.set_speed_display(rate)
        rate_str = f"{rate:.2f}".rstrip('0').rstrip('.')
        self.show_hud("⚡", safe_tr("%sx Speed", rate_str))

    def cycle_playback_rate(self, increase: bool = True) -> None:
        if increase:
            self.current_rate_idx = min(len(self.playback_rates) - 1, self.current_rate_idx + 1)
        else:
            self.current_rate_idx = max(0, self.current_rate_idx - 1)
        rate = self.playback_rates[self.current_rate_idx]
        self.set_playback_rate(rate)

    def reset_playback_rate(self) -> None:
        self.current_rate_idx = 2  # 1.0x
        self.set_playback_rate(1.0)

    def adjust_volume(self, delta_pct: int) -> None:
        curr_vol = int(round(self.audio_output.volume() * 100))
        new_vol = max(0, min(100, curr_vol + delta_pct))
        self.set_volume(new_vol)

    def set_volume(self, vol_pct: int) -> None:
        self.audio_output.setMuted(False)
        self.audio_output.setVolume(vol_pct / 100.0)
        self.osd_controls.set_volume_display(vol_pct, muted=False)
        icon = "🔊" if vol_pct > 30 else ("🔉" if vol_pct > 0 else "🔇")
        self.show_hud(icon, f"{vol_pct}%", progress=vol_pct)

    def toggle_mute(self) -> None:
        is_muted = not self.audio_output.isMuted()
        self.audio_output.setMuted(is_muted)
        vol_pct = int(round(self.audio_output.volume() * 100))
        self.osd_controls.set_volume_display(vol_pct, muted=is_muted)
        if is_muted:
            self.show_hud("🔇", tr("Muted"), progress=0)
        else:
            self.show_hud("🔊", f"{vol_pct}%", progress=vol_pct)

    def toggle_loop_mode(self) -> None:
        if self.loop_mode == "none":
            self.loop_mode = "single"
            self.osd_controls.set_loop_mode("single")
            self.show_hud("🔂", tr("Loop: Single Track"))
        elif self.loop_mode == "single":
            self.loop_mode = "playlist"
            self.osd_controls.set_loop_mode("playlist")
            self.show_hud("🔁", tr("Loop: Playlist"))
        else:
            self.loop_mode = "none"
            self.osd_controls.set_loop_mode("none")
            self.show_hud("➡️", tr("Loop: Off"))

    def rotate_video(self) -> None:
        self.rotation_degrees = (self.rotation_degrees + 90) % 360
        self.video_container.video_widget.setRotation(self.rotation_degrees)
        self.show_hud("🔄", safe_tr("Rotate: %d°", self.rotation_degrees))

    def cycle_aspect_ratio(self) -> None:
        curr = self.video_container.video_widget.aspectRatioMode()
        if curr == Qt.AspectRatioMode.KeepAspectRatio:
            self.video_container.video_widget.setAspectRatioMode(Qt.AspectRatioMode.IgnoreAspectRatio)
            self.show_hud("📐", tr("Aspect Ratio: Stretch Fill"))
        else:
            self.video_container.video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
            self.show_hud("📐", tr("Aspect Ratio: Keep Proportion"))

    # ------------------------------------------------------------------
    # Subtitle Management
    # ------------------------------------------------------------------

    def select_subtitle_track(self, track_index: int) -> None:
        if track_index == -1:
            # Disable subtitles
            self.current_subtitle_track = None
            self.active_subtitle_index = -1
            self.video_container.subtitle_overlay.clear_text()
            self.osd_controls.update_subtitles_menu(
                [os.path.basename(p) for p in self.subtitle_paths], -1
            )
            self.show_hud("💬", tr("Subtitles Off"))
            return

        if track_index == -2:
            # Load external subtitle
            path, _ = QFileDialog.getOpenFileName(
                self, tr("Select Subtitle File"),
                os.path.dirname(self.filepath),
                tr("Subtitles (*.srt *.vtt)")
            )
            if path and os.path.exists(path):
                if path not in self.subtitle_paths:
                    self.subtitle_paths.append(path)
                track_index = self.subtitle_paths.index(path)
            else:
                return

        if 0 <= track_index < len(self.subtitle_paths):
            sub_file = self.subtitle_paths[track_index]
            track = SubtitleTrack.from_file(sub_file)
            if track:
                self.current_subtitle_track = track
                self.active_subtitle_index = track_index
                self.osd_controls.update_subtitles_menu(
                    [os.path.basename(p) for p in self.subtitle_paths], track_index
                )
                self.show_hud("💬", os.path.basename(sub_file))
            else:
                self.show_hud("⚠️", tr("Failed to parse subtitle"))

    def cycle_subtitles(self) -> None:
        if not self.subtitle_paths:
            self.show_hud("💬", tr("No Subtitles Available"))
            return
        next_idx = self.active_subtitle_index + 1
        if next_idx >= len(self.subtitle_paths):
            self.select_subtitle_track(-1)
        else:
            self.select_subtitle_track(next_idx)

    # ------------------------------------------------------------------
    # Playlist & Navigation
    # ------------------------------------------------------------------

    def next_video(self) -> None:
        if not self.sibling_videos:
            return
        next_idx = (self.sibling_index + 1) % len(self.sibling_videos)
        self._switch_video_to(next_idx)

    def prev_video(self) -> None:
        if not self.sibling_videos:
            return
        prev_idx = (self.sibling_index - 1 + len(self.sibling_videos)) % len(self.sibling_videos)
        self._switch_video_to(prev_idx)

    def _switch_video_to(self, idx: int) -> None:
        if 0 <= idx < len(self.sibling_videos):
            self._save_current_position()
            target_file = self.sibling_videos[idx]
            self.sibling_index = idx
            self.load(target_file)
            self.file_changed.emit(target_file)
            win = self.window()
            if hasattr(win, "open_file"):
                win.filepath = target_file
                if hasattr(win, "_update_title"):
                    win._update_title()

    def _on_playlist_video_selected(self, path: str) -> None:
        target_abs = os.path.abspath(path)
        for idx, candidate in enumerate(self.sibling_videos):
            if os.path.abspath(candidate) == target_abs:
                self._switch_video_to(idx)
                return
        self._save_current_position()
        self.load(target_abs)
        self.file_changed.emit(target_abs)

    def show_playlist_popup(self) -> None:
        if not self.sibling_videos:
            return
        popup = PlaylistPopup(self.sibling_videos, self.filepath, self)
        popup.video_selected.connect(self._on_playlist_video_selected)
        popup.adjustSize()
        hint = popup.sizeHint()
        popup_w = max(popup.width(), hint.width())
        popup_h = max(popup.height(), hint.height())
        # Place near playlist button
        btn_pos = self.osd_controls.btn_playlist.mapToGlobal(QPoint(0, 0))
        target_x = btn_pos.x() - 150
        target_y = btn_pos.y() - popup_h - 10
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            target_x = max(avail.left() + 4, min(target_x, avail.right() - popup_w - 4))
            target_y = max(avail.top() + 4, min(target_y, avail.bottom() - popup_h - 4))
        popup.move(target_x, target_y)
        popup.exec()

    # ------------------------------------------------------------------
    # Snapshot / Frame Capture
    # ------------------------------------------------------------------

    def capture_snapshot(self) -> None:
        """Capture the current video frame, save it to file, and copy to clipboard."""
        try:
            if not self.filepath:
                self.show_hud("⚠️", tr("Failed to capture snapshot"))
                return

            pixmap = self.video_container.video_widget.grab()
            img = pixmap.toImage()
            if img.isNull() or img.width() == 0:
                self.show_hud("⚠️", tr("Failed to capture snapshot"))
                return

            # Save to same directory
            base_dir = os.path.dirname(self.filepath)
            stem = os.path.splitext(os.path.basename(self.filepath))[0]
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{stem}_snapshot_{timestamp}.png"
            target_path = os.path.join(base_dir, filename)

            if not img.save(target_path, "PNG"):
                self.show_hud("⚠️", tr("Snapshot error"))
                return

            # Copy to clipboard
            clipboard = QGuiApplication.clipboard()
            if clipboard:
                clipboard.setImage(img)

            self.show_hud("📸", tr("Snapshot saved & copied"))
        except Exception:
            self.show_hud("⚠️", tr("Snapshot error"))

    # ------------------------------------------------------------------
    # Fullscreen & Inactivity Handling
    # ------------------------------------------------------------------

    def toggle_fullscreen(self) -> None:
        win = self.window()
        if not win:
            return
        if win.isFullScreen():
            win.showNormal()
            self._exit_fullscreen_mode(win)
        else:
            win.showFullScreen()
            self._enter_fullscreen_mode(win)

    def _enter_fullscreen_mode(self, win: QWidget) -> None:
        if isinstance(win, QMainWindow):
            if hasattr(win, "toolbar") and win.toolbar:
                win.toolbar.hide()
            if hasattr(win, "statusBar") and win.statusBar():
                win.statusBar().hide()
        self.video_container.video_widget.setFocus()
        self._inactivity_timer.start()

    def _set_video_cursor(self, shape: Qt.CursorShape) -> None:
        self.setCursor(shape)
        self.video_container.video_widget.setCursor(shape)
        self.video_container.video_widget.viewport().setCursor(shape)

    def _exit_fullscreen_mode(self, win: QWidget) -> None:
        self._inactivity_timer.stop()
        self._set_video_cursor(Qt.CursorShape.ArrowCursor)
        self.osd_controls.show()
        if isinstance(win, QMainWindow):
            if hasattr(win, "_update_toolbar_for_panel"):
                win._update_toolbar_for_panel(self)
            elif hasattr(win, "toolbar") and win.toolbar:
                win.toolbar.show()
            if hasattr(win, "statusBar") and win.statusBar():
                win.statusBar().show()

    def on_user_active(self) -> None:
        """Wake up controls and restore cursor on mouse movement."""
        self._set_video_cursor(Qt.CursorShape.ArrowCursor)
        self.osd_controls.show()
        if self.window() and self.window().isFullScreen():
            self._inactivity_timer.start()

    def _on_inactivity_timeout(self) -> None:
        """Hide controls and cursor when mouse is idle in fullscreen."""
        win = self.window()
        if win and win.isFullScreen():
            self._set_video_cursor(Qt.CursorShape.BlankCursor)
            self.osd_controls.hide()

    @property
    def controls_widget(self) -> QWidget:
        """Compatibility property for legacy controls container."""
        return self.osd_controls

    def showEvent(self, event) -> None:
        super().showEvent(event)
        win = self.window()
        if win and not getattr(self, "_installed_event_filter", False):
            win.installEventFilter(self)
            self._installed_event_filter = True

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.WindowStateChange:
            win = self.window()
            if win:
                if win.isFullScreen():
                    self._enter_fullscreen_mode(win)
                else:
                    self._exit_fullscreen_mode(win)
        return super().eventFilter(watched, event)

    def show_hud(self, icon: str, text: str, progress: Optional[int] = None) -> None:
        self.video_container.hud_feedback.show_feedback(icon, text, progress)

    # ------------------------------------------------------------------
    # Keyboard Event Handler
    # ------------------------------------------------------------------

    def handle_key_event(self, event: QKeyEvent) -> bool:
        """Centralized key handler for player hotkeys."""
        key = event.key()
        modifiers = event.modifiers()
        ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)

        if key in (Qt.Key.Key_Space, Qt.Key.Key_K):
            self.toggle_play()
            return True
        elif key == Qt.Key.Key_Left:
            offset = -30000 if ctrl else (-10000 if shift else -5000)
            self.skip_relative(offset)
            return True
        elif key == Qt.Key.Key_Right:
            offset = 30000 if ctrl else (10000 if shift else 5000)
            self.skip_relative(offset)
            return True
        elif key == Qt.Key.Key_Up:
            self.adjust_volume(5)
            return True
        elif key == Qt.Key.Key_Down:
            self.adjust_volume(-5)
            return True
        elif key == Qt.Key.Key_M:
            self.toggle_mute()
            return True
        elif key == Qt.Key.Key_BracketLeft:
            self.cycle_playback_rate(increase=False)
            return True
        elif key == Qt.Key.Key_BracketRight:
            self.cycle_playback_rate(increase=True)
            return True
        elif key in (Qt.Key.Key_0, Qt.Key.Key_Backspace):
            self.reset_playback_rate()
            return True
        elif key == Qt.Key.Key_Comma:
            self.step_frame(forward=False)
            return True
        elif key == Qt.Key.Key_Period:
            self.step_frame(forward=True)
            return True
        elif key == Qt.Key.Key_S:
            self.capture_snapshot()
            return True
        elif key in (Qt.Key.Key_C, Qt.Key.Key_V):
            self.cycle_subtitles()
            return True
        elif key in (Qt.Key.Key_N, Qt.Key.Key_PageDown):
            self.next_video()
            return True
        elif key in (Qt.Key.Key_P, Qt.Key.Key_PageUp):
            self.prev_video()
            return True
        elif key == Qt.Key.Key_L:
            self.toggle_loop_mode()
            return True
        elif key == Qt.Key.Key_R:
            self.rotate_video()
            return True
        elif key == Qt.Key.Key_A:
            self.cycle_aspect_ratio()
            return True
        elif key == Qt.Key.Key_F or (alt and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            self.toggle_fullscreen()
            return True

        return False

    # ------------------------------------------------------------------
    # Internal Callbacks & Cleanup
    # ------------------------------------------------------------------

    def _on_position_changed(self, pos_ms: int) -> None:
        dur = self.player.duration()
        self.osd_controls.update_time(pos_ms, dur)

        # Update subtitle text
        if self.current_subtitle_track:
            sub_text = self.current_subtitle_track.get_text_at(pos_ms)
            self.video_container.subtitle_overlay.set_text(sub_text)

    def _on_duration_changed(self, duration_ms: int) -> None:
        pos = self.player.position()
        self.osd_controls.update_time(pos, duration_ms)

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        is_playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.osd_controls.set_play_state(is_playing)

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.loop_mode == "single":
                self.player.setPosition(0)
                self.player.play()
            elif self.loop_mode in ("playlist", "none"):
                if self.sibling_videos and len(self.sibling_videos) > 1:
                    # Auto-advance to next video
                    if self.loop_mode == "playlist" or self.sibling_index < len(self.sibling_videos) - 1:
                        self.next_video()

    def _save_current_position(self) -> None:
        if self.filepath and self.player.duration() > 0:
            pos = self.player.position()
            dur = self.player.duration()
            self.history_mgr.save_position(self.filepath, pos, dur)

    def cleanup(self) -> None:
        """Save history and release media resources cleanly."""
        self._is_active = False
        self._inactivity_timer.stop()
        self._resume_timer.stop()
        self._pending_resume_filepath = ""
        self._pending_resume_pos_ms = 0
        self._save_current_position()
        self.player.stop()
        self.player.setVideoOutput(None)
        self.player.setAudioOutput(None)

    def retranslate_ui(self) -> None:
        """Re-apply translations."""
        self.osd_controls.retranslate_ui()
        if hasattr(self, 'audio_widget'):
            self.audio_widget.retranslate_ui()
