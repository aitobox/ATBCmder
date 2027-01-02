"""MediaPanel — Feature-rich audio and video player panel for Universal Viewer and Quick View."""
from __future__ import annotations

import datetime
import logging
import os
import stat
import weakref
from typing import Optional

from PySide6.QtCore import QEvent, QPoint, QRectF, QSizeF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QDesktopServices, QFont, QGuiApplication, QImage, QKeyEvent, QMouseEvent, QPainter, QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QBoxLayout, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)
from PySide6.QtMultimedia import (
    QAudioOutput, QMediaMetaData, QMediaPlayer, QVideoFrame, QVideoFrameFormat, QVideoSink,
)

from .audio_waveform import WaveformBar, Waveform, cached_waveform, read_waveform
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .media_info_dialog import MediaInfoDialog, collect_media_info, format_track_label, playback_facts
from .media_poster import MediaPosterWidget, read_poster
from .panel_job import JobContext, PanelJobSlot
from .seek_preview import SeekPreview, SeekThumbnails
from .subtitle_overlay import SubtitleOverlayWidget
from .video_osd_overlay import VideoOsdControls, VideoHudFeedback, format_time_ms
from .playlist_popup import PlaylistPopup
from .theme_subscription import ThemeSubscription
from .video_frames import VideoFrameConverter, hardware_decoding, retire_converter
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.media_chapters import Chapter, chapter_index_at, read_chapters
from atbcmder.core.media_helpers import (
    SubtitleTrack, find_subtitles_for_video, find_sibling_videos,
    PlaybackHistoryManager
)
from atbcmder.core.media_tags import file_format_name, read_media_tags
from atbcmder.ui.audio_lyrics import LyricsDocument, LyricsPanelWidget, load_lyrics_for_track
from atbcmder.ui.utils import _is_dark_mode
from atbcmder.core.theme_metrics import font_px, space

logger = logging.getLogger(__name__)

def _media_is_dark() -> bool:
    """Return True if either the Qt palette or ThemeManager indicates dark mode."""
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # Theme lookup is cosmetic; fall back to the light palette.
        return False


class VideoSurfaceWidget(QWidget):
    """QVideoSink-backed video surface supporting rotation, aspect ratio, and off-thread frame conversion."""

    pixel_format_changed = Signal()

    def __init__(self, panel: MediaPanel, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._panel_ref: weakref.ReferenceType[MediaPanel] = weakref.ref(panel)
        self._video_sink = QVideoSink(self)
        self._sink_connected: bool = False
        self._converter: Optional[VideoFrameConverter] = None
        self._current_image = QImage()
        self.pixel_format: Optional[QVideoFrameFormat.PixelFormat] = None

        self._rotation_degrees: int = 0
        self._aspect_ratio_mode: Qt.AspectRatioMode = Qt.AspectRatioMode.KeepAspectRatio

        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    @property
    def panel(self) -> Optional[MediaPanel]:
        return self._panel_ref()

    def videoSink(self) -> QVideoSink:
        return self._video_sink

    def current_image(self) -> QImage:
        return self._current_image

    def clear_frame(self) -> None:
        self._current_image = QImage()
        self.pixel_format = None
        self.update()

    def start_converter(self) -> None:
        if self._converter is None or not self._converter.isRunning():
            converter = VideoFrameConverter()
            converter.frame_ready.connect(self._on_frame_image)
            conv_ref = weakref.ref(converter)
            self.destroyed.connect(lambda *_, ref=conv_ref: retire_converter(ref))
            self._converter = converter
            converter.start()
        if not self._sink_connected:
            self._video_sink.videoFrameChanged.connect(self._on_video_frame)
            self._sink_connected = True

    def stop_converter(self) -> None:
        if self._sink_connected:
            try:
                self._video_sink.videoFrameChanged.disconnect(self._on_video_frame)
            except (RuntimeError, TypeError):
                pass
            self._sink_connected = False
        try:
            self._video_sink.setVideoFrame(QVideoFrame())
        except RuntimeError:
            pass
        converter = self._converter
        self._converter = None
        if converter is not None:
            try:
                converter.frame_ready.disconnect(self._on_frame_image)
            except (RuntimeError, TypeError):
                pass
            converter.stop_worker()
            converter.deleteLater()
        self._current_image = QImage()
        self.update()

    def _on_video_frame(self, frame: QVideoFrame) -> None:
        if frame.isValid() and frame.pixelFormat() != self.pixel_format:
            self.pixel_format = frame.pixelFormat()
            self.pixel_format_changed.emit()
        if self._converter is not None:
            self._converter.submit(frame)

    def _on_frame_image(self, image: QImage) -> None:
        if not image.isNull():
            self._current_image = image
            self.update()

    def aspectRatioMode(self) -> Qt.AspectRatioMode:
        return self._aspect_ratio_mode

    def setAspectRatioMode(self, mode: Qt.AspectRatioMode) -> None:
        self._aspect_ratio_mode = mode
        self.update()

    def rotation(self) -> int:
        return self._rotation_degrees

    def setRotation(self, degrees: int) -> None:
        self._rotation_degrees = degrees % 360
        self.update()

    def rotated_content_size(self) -> QSizeF:
        w = float(max(1, self.width()))
        h = float(max(1, self.height()))
        if self._rotation_degrees in (90, 270):
            return QSizeF(h, w)
        return QSizeF(w, h)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        img = self._current_image
        if img.isNull() or img.width() <= 0 or img.height() <= 0:
            return
        w = float(self.width())
        h = float(self.height())
        if w <= 0.0 or h <= 0.0:
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.translate(w / 2.0, h / 2.0)
        if self._rotation_degrees:
            painter.rotate(float(self._rotation_degrees))
        aw, ah = (h, w) if self._rotation_degrees in (90, 270) else (w, h)
        if self._aspect_ratio_mode == Qt.AspectRatioMode.IgnoreAspectRatio:
            tw, th = aw, ah
        else:
            scale = min(aw / float(img.width()), ah / float(img.height()))
            tw = float(img.width()) * scale
            th = float(img.height()) * scale
        painter.drawImage(QRectF(-tw / 2.0, -th / 2.0, tw, th), img)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        panel = self.panel
        if event.button() == Qt.MouseButton.LeftButton and panel is not None:
            panel.toggle_fullscreen()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        panel = self.panel
        if event.button() == Qt.MouseButton.LeftButton and panel is not None:
            # Single click toggles play/pause
            panel.toggle_play()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        panel = self.panel
        if panel is not None:
            panel.on_user_active()
        super().mouseMoveEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        panel = self.panel
        if panel is not None:
            delta = event.angleDelta().y()
            if delta > 0:
                panel.adjust_volume(5)
            elif delta < 0:
                panel.adjust_volume(-5)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        panel = self.panel
        if panel is not None and panel.handle_key_event(event):
            event.accept()
        else:
            super().keyPressEvent(event)


class VideoContainer(QWidget):
    """Container holding the VideoSurfaceWidget, SubtitleOverlay, HUD, and floating OSD controls."""

    def __init__(self, panel: MediaPanel, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._panel_ref: weakref.ReferenceType[MediaPanel] = weakref.ref(panel)
        self.setMouseTracking(True)

        self.video_widget = VideoSurfaceWidget(panel, self)
        self.subtitle_overlay = SubtitleOverlayWidget(self)
        self.hud_feedback = VideoHudFeedback(self)

        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.layout.addWidget(self.video_widget)

    @property
    def panel(self) -> Optional[MediaPanel]:
        return self._panel_ref()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Match overlay geometry with container geometry
        r = self.rect()
        self.subtitle_overlay.setGeometry(r)
        self.hud_feedback.setGeometry(r)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        panel = self.panel
        if panel is not None:
            panel.on_user_active()
        super().mouseMoveEvent(event)


class AudioWidget(QWidget):
    """Cover, tags, lyrics and loudness curve of an audio file."""

    COVER_SIZE = 280
    SMALL_COVER_SIZE = 96
    #: Lyrics go below the cover if there is less room than this.
    TWO_COLUMNS_WIDTH = 620

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("AudioWidget")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._using_unknown_title: bool = True
        self._using_unknown_artist: bool = True
        self._using_unknown_album: bool = True
        self._has_cover_art: bool = False
        # HUD feedback (volume, speed, seek) also works in audio mode.
        self.hud_feedback = VideoHudFeedback(self)

        self.layout = QVBoxLayout(self)
        self.layout.setSpacing(space("sm"))
        info_layout = QVBoxLayout()
        info_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_layout.setSpacing(space("xl"))
        self._info_layout = info_layout

        self._cover = QPixmap()
        self.cover_label = QLabel(self)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setFixedSize(self.COVER_SIZE, self.COVER_SIZE)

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

        info_layout.addStretch()
        info_layout.addWidget(self.cover_label, 0, Qt.AlignmentFlag.AlignHCenter)
        info_layout.addWidget(self.title_label)
        info_layout.addWidget(self.artist_label)
        info_layout.addWidget(self.album_label)
        info_layout.addWidget(self.tech_info_label)
        info_layout.addStretch()

        self.lyrics = LyricsPanelWidget(self)
        self.lyrics.hide()
        self.waveform = WaveformBar(self)
        self._columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._columns.setSpacing(space("md"))
        self._columns.addLayout(info_layout, 1)
        self._columns.addWidget(self.lyrics, 1)
        self.layout.addLayout(self._columns, 1)
        self.layout.addWidget(self.waveform)

        self.setDefaultCover()
        self.apply_theme()
        self._theme_subscription = ThemeSubscription(self)
        self._theme_subscription.bind(self._on_theme_changed)

    def _on_theme_changed(self, _theme: str = "") -> None:
        self.apply_theme()
        self.lyrics.apply_theme()

    def release_theme(self) -> None:
        self._theme_subscription.release()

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

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.hud_feedback.setGeometry(self.rect())
        self.hud_feedback.raise_()
        self._arrange()

    def set_lyrics(self, lyrics: Optional[LyricsDocument]) -> None:
        self.lyrics.set_lyrics(lyrics)
        self.lyrics.setVisible(lyrics is not None and bool(lyrics.lines))
        self._arrange()

    def _arrange(self) -> None:
        """Lyrics beside the cover, or below a small one in a narrow window."""
        stacked = not self.lyrics.isHidden() and self.width() < self.TWO_COLUMNS_WIDTH
        self._columns.setDirection(
            QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        self._columns.setStretch(0, 0 if stacked else 1)
        self._info_layout.setSpacing(space("xs") if stacked else space("xl"))
        size = self.SMALL_COVER_SIZE if stacked else self.COVER_SIZE
        if size != self.cover_label.width():
            self.cover_label.setFixedSize(size, size)
            self._show_cover()

    def _show_cover(self) -> None:
        size = self.cover_label.width()
        if self._cover.isNull():
            font = QFont()
            font.setPointSize(size // 3)
            self.cover_label.setFont(font)
            return
        self.cover_label.setPixmap(self._cover.scaled(
            size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))

    def setDefaultCover(self) -> None:
        self._has_cover_art = False
        self._cover = QPixmap()
        self.cover_label.setPixmap(QPixmap())
        self.cover_label.setText("🎵")
        self._show_cover()
        self.apply_theme()

    def retranslate_ui(self) -> None:
        """Retranslate fallback metadata labels regardless of active language."""
        if self._using_unknown_title:
            self.title_label.setText(tr("Unknown Title"))
        if self._using_unknown_artist:
            self.artist_label.setText(tr("Unknown Artist"))
        if self._using_unknown_album:
            self.album_label.setText(tr("Unknown Album"))
        self.lyrics.retranslate_ui()

    def loadMetadata(self, filepath: str) -> None:
        self.title_label.setText(os.path.basename(filepath))
        self._using_unknown_title = False
        self.artist_label.setText(tr("Unknown Artist"))
        self._using_unknown_artist = True
        self.album_label.setText(tr("Unknown Album"))
        self._using_unknown_album = True
        self.tech_info_label.setText("")
        self.setDefaultCover()

        tags = read_media_tags(filepath)
        if tags.title:
            self.title_label.setText(tags.title)
        if tags.artist:
            self.artist_label.setText(tags.artist)
            self._using_unknown_artist = False
        album_line = tags.album_line()
        if album_line:
            self.album_label.setText(album_line)
            self._using_unknown_album = False
        technical = tags.technical_parts()
        if technical or tags.duration:
            self.tech_info_label.setText(" • ".join([file_format_name(filepath) or "", *technical]).strip(" •"))

        pixmap = QPixmap()
        if tags.cover and pixmap.loadFromData(tags.cover):
            self._has_cover_art = True
            self._cover = pixmap
            self.cover_label.setText("")
            self._show_cover()
            self.apply_theme()


def _writable_snapshot_dir(preferred: str) -> str:
    """*preferred* if writable, else ~/Pictures, ~/Desktop or the temp folder."""
    import tempfile
    from atbcmder.utils.path_utils import real_home
    home = real_home()
    for candidate in (preferred, os.path.join(home, "Pictures"), os.path.join(home, "Desktop")):
        if candidate and os.path.isdir(candidate) and os.access(candidate, os.W_OK):
            return candidate
    return tempfile.gettempdir()


class MediaPanel(BaseViewerPanel):
    """Universal Viewer media playback panel supporting video, audio, subtitles, playlists, and OSD."""

    AUDIO_EXTENSIONS = frozenset({
        ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".wma", ".aiff", ".opus", ".ape", ".mp2"
    })
    VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v", ".ts"})
    SUPPORTED_EXTENSIONS = frozenset(AUDIO_EXTENSIONS | VIDEO_EXTENSIONS)
    REQUIRED_PACKAGES = []

    file_changed = Signal(str)

    CAPABILITIES = ViewerCapabilities.FULLSCREEN_AUTO_HIDE
    WAVEFORM_DELAY_MS = 400

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self.is_video_mode: bool = True
        self.sibling_videos: list[str] = []
        self.sibling_index: int = -1

        # Subtitle & embedded track state
        self.subtitle_paths: list[str] = []
        self.current_subtitle_track: Optional[SubtitleTrack] = None
        self.active_subtitle_index: int = -1
        self.active_embedded_subtitle_index: int = -1
        self.embedded_audio_labels: list[str] = []
        self.embedded_subtitle_labels: list[str] = []
        self.subtitle_delay_ms: int = 0

        # A-B Loop marker state
        self.ab_loop_a_ms: Optional[int] = None
        self.ab_loop_b_ms: Optional[int] = None
        self.ab_loop_active: bool = False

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

        # The player is created by the first use of ``player`` or ``audio_output``.
        self._player: Optional[QMediaPlayer] = None
        self._audio_output: Optional[QAudioOutput] = None
        self._poster_first: bool = False
        self._poster_job = PanelJobSlot(self)

        self.chapters: list[Chapter] = []
        self._active_chapter = -1
        self._sidecar_job = PanelJobSlot(self)
        self._waveform_job = PanelJobSlot(self, priority=-5)
        # Decoding the whole file must not compete with the start of the playback.
        self._waveform_timer = QTimer(self, singleShot=True, interval=self.WAVEFORM_DELAY_MS)
        self._waveform_timer.timeout.connect(self._read_waveform)

        # Inline error banner (corrupt / unsupported media)
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("MediaErrorBanner")
        self.error_banner.setStyleSheet(
            "QFrame#MediaErrorBanner { background: rgba(255, 59, 48, 0.14); "
            "border-bottom: 1px solid rgba(255, 59, 48, 0.45); }"
        )
        banner_row = QHBoxLayout(self.error_banner)
        banner_row.setContentsMargins(space("md"), space("xs"), space("md"), space("xs"))
        self.error_label = QLabel(self.error_banner)
        self.error_label.setWordWrap(True)
        self.btn_open_system = QPushButton(self.error_banner)
        self.btn_open_system.clicked.connect(self.open_in_system_player)
        banner_row.addWidget(self.error_label, 1)
        banner_row.addWidget(self.btn_open_system)
        self.error_banner.hide()
        self.main_layout.addWidget(self.error_banner)

        # Stacks (Video / Audio)
        self.display_stack = QStackedWidget(self)
        self.main_layout.addWidget(self.display_stack, stretch=1)

        self.video_container = VideoContainer(self, self)
        self.audio_widget = AudioWidget(self)
        self.poster = MediaPosterWidget(self)
        self.poster.play_requested.connect(self.toggle_play)
        self.display_stack.addWidget(self.video_container)
        self.display_stack.addWidget(self.audio_widget)
        self.display_stack.addWidget(self.poster)

        # OSD Controls: a floating overlay (not in the layout), so hiding it in
        # fullscreen never makes the video jump.
        self.osd_controls = VideoOsdControls(self)
        self.thumbnails = SeekThumbnails(self)
        self.seek_preview = SeekPreview(self)
        self._last_error: str = ""

        # Inactivity timer for auto-hiding OSD and mouse cursor in fullscreen
        self._inactivity_timer = QTimer(self)
        self._inactivity_timer.setInterval(2500)
        self._inactivity_timer.timeout.connect(self._on_inactivity_timeout)

        # Resume position waiting for LoadedMedia (guarded by target filepath)
        self._pending_resume_filepath: str = ""
        self._pending_resume_pos_ms: int = 0

        self._is_active: bool = True
        self._installed_window: Optional[QWidget] = None

        # Signals
        self._connect_signals()

    @property
    def player(self) -> QMediaPlayer:
        """The media player, created on first use because it loads a multimedia backend."""
        if self._player is None:
            player = self._player = QMediaPlayer(self)
            player.setAudioOutput(self.audio_output)
            player.setVideoOutput(self.video_container.video_widget.videoSink())
            player.positionChanged.connect(self._on_position_changed)
            player.durationChanged.connect(self._on_duration_changed)
            player.playbackStateChanged.connect(self._on_playback_state_changed)
            player.mediaStatusChanged.connect(self._on_media_status_changed)
            player.errorOccurred.connect(self._on_player_error)
            player.tracksChanged.connect(self._refresh_embedded_tracks)
        return self._player

    @player.setter
    def player(self, player: QMediaPlayer) -> None:
        self._player = player

    @property
    def audio_output(self) -> QAudioOutput:
        if self._audio_output is None:
            self._audio_output = QAudioOutput(self)
            self._audio_output.setVolume(1.0)
            self._audio_output.setMuted(self._poster_first)
        return self._audio_output

    @audio_output.setter
    def audio_output(self, output: QAudioOutput) -> None:
        self._audio_output = output

    @property
    def has_player(self) -> bool:
        """True once a multimedia backend has been started for this panel."""
        return self._player is not None

    @property
    def is_loading(self) -> bool:
        return self._poster_job.is_running

    def set_compact_mode(self, compact: bool) -> None:
        """Quick View: show a still and the file's facts, and play (muted) only on request."""
        self._poster_first = compact
        if self._audio_output is not None:
            self._audio_output.setMuted(compact)
        self.osd_controls.set_volume_display(100, muted=compact)

    def _connect_signals(self) -> None:
        # OSD Controls signals
        self.osd_controls.play_pause_clicked.connect(self.toggle_play)
        self.osd_controls.seek_requested.connect(self.seek)
        self.osd_controls.skip_relative_requested.connect(self.skip_relative)
        self.osd_controls.prev_video_clicked.connect(self.prev_video)
        self.osd_controls.next_video_clicked.connect(self.next_video)
        self.osd_controls.speed_changed.connect(self.set_playback_rate)
        self.osd_controls.volume_changed.connect(self.set_volume)
        self.osd_controls.mute_toggled.connect(self.toggle_mute)
        self.osd_controls.chapter_selected.connect(self.select_chapter)
        self.osd_controls.progress_slider.hover_position.connect(self._on_seek_hover)
        self.osd_controls.progress_slider.hover_ended.connect(self.seek_preview.clear)
        self.thumbnails.ready.connect(self._on_thumbnail)
        self.video_container.video_widget.pixel_format_changed.connect(self._update_facts)
        self.audio_widget.lyrics.seek_requested.connect(self.seek)
        self.audio_widget.waveform.seek_requested.connect(self._seek_to_part)
        self.osd_controls.subtitle_track_selected.connect(self.select_subtitle_track)
        self.osd_controls.embedded_subtitle_track_selected.connect(self.select_embedded_subtitle_track)
        self.osd_controls.audio_track_selected.connect(self.select_audio_track)
        self.osd_controls.subtitle_delay_delta_requested.connect(self.adjust_subtitle_delay)
        self.osd_controls.subtitle_delay_reset_requested.connect(self.reset_subtitle_delay)
        self.osd_controls.ab_loop_set_a_requested.connect(self.set_ab_loop_a)
        self.osd_controls.ab_loop_set_b_requested.connect(self.set_ab_loop_b)
        self.osd_controls.ab_loop_clear_requested.connect(self.clear_ab_loop)
        self.osd_controls.info_clicked.connect(self.show_media_info)
        self.osd_controls.loop_mode_toggled.connect(self.toggle_loop_mode)
        self.osd_controls.rotate_clicked.connect(self.rotate_video)
        self.osd_controls.aspect_ratio_clicked.connect(self.cycle_aspect_ratio)
        self.osd_controls.snapshot_clicked.connect(self.capture_snapshot)
        self.osd_controls.playlist_clicked.connect(self.show_playlist_popup)
        self.osd_controls.fullscreen_toggled.connect(self.toggle_fullscreen)

    def load(self, filepath: str) -> None:
        """Load media file and initialize subtitle detection, playlist and resume."""
        self._pending_resume_filepath = ""
        self._pending_resume_pos_ms = 0

        self._is_loaded = True
        self._is_active = True
        self.filepath = os.path.abspath(filepath)
        self.rotation_degrees = 0
        self.subtitle_delay_ms = 0
        self.active_embedded_subtitle_index = -1
        self.embedded_audio_labels = []
        self.embedded_subtitle_labels = []
        self._reset_ab_loop_state()
        self.osd_controls.update_audio_tracks_menu([], -1)
        self.error_banner.hide()
        self._last_error = ""
        if self._installed_window is None and self.isVisible():
            self._install_window_filter()
        self._poster_job.cancel()
        self._forget_sidecars()
        self.video_container.video_widget.setRotation(0)

        try:
            st = os.stat(self.filepath)
            if not stat.S_ISREG(st.st_mode):
                self._is_loaded = False
                self._unload_player()
                self.show_hud("⚠️", safe_tr("Skipped special file '%s': not a regular file", filepath))
                return
        except OSError:  # Let the player report its own load error.
            pass

        ext = os.path.splitext(self.filepath)[1].lower()

        self.is_video_mode = ext not in self.AUDIO_EXTENSIONS
        if self._poster_first:
            self._show_poster()
        else:
            self._start_playback()

    def _unload_player(self) -> None:
        """Stop playback and let go of the file without creating a player."""
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl())

    def _show_poster(self) -> None:
        """Show what the file is without starting the multimedia backend."""
        self._unload_player()
        self.video_container.video_widget.stop_converter()
        self.osd_controls.hide()
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.poster.show_placeholder(self.filepath, is_video=self.is_video_mode)
        self.display_stack.setCurrentWidget(self.poster)
        path, is_video = self.filepath, self.is_video_mode

        def read(ctx: JobContext) -> object:
            return read_poster(path, is_video=is_video, publish=ctx.publish)

        self._poster_job.start(read, on_done=self.poster.show_poster, on_partial=self.poster.show_poster)

    @property
    def is_showing_poster(self) -> bool:
        return self.display_stack.currentWidget() is self.poster

    def _start_playback(self) -> None:
        """Hand the current file to the player."""
        self._poster_job.cancel()
        self.osd_controls.show()
        # cleanup() detaches the outputs; re-attach them when the panel is reused.
        if self.player.audioOutput() is None:
            self.player.setAudioOutput(self.audio_output)
        if self.is_video_mode:
            self.video_container.video_widget.clear_frame()
            self.video_container.video_widget.start_converter()
            if self.player.videoSink() is not self.video_container.video_widget.videoSink():
                self.player.setVideoOutput(self.video_container.video_widget.videoSink())
            self.display_stack.setCurrentWidget(self.video_container)
            self.osd_controls.set_video_mode(True)
            self._load_subtitles()
            self._load_playlist()
        else:
            self.video_container.video_widget.stop_converter()
            if self.player.videoSink() is not None:
                self.player.setVideoOutput(None)
            self.display_stack.setCurrentWidget(self.audio_widget)
            self.audio_widget.loadMetadata(self.filepath)
            self.osd_controls.set_video_mode(False)
            self._load_playlist()
        self._update_osd_margins()

        # Playback history resume: applied once the media reports it is loaded
        # (mediaStatusChanged), never on a timer that races the backend.
        saved_pos = self.history_mgr.get_position(self.filepath)
        if saved_pos and saved_pos > 3000:
            self._pending_resume_filepath = self.filepath
            self._pending_resume_pos_ms = saved_pos

        self.player.setSource(QUrl.fromLocalFile(self.filepath))
        self.player.play()
        self._read_sidecars()

    # ------------------------------------------------------------------
    # Chapters, lyrics, loudness curve, pictures above the progress bar
    # ------------------------------------------------------------------

    def _forget_sidecars(self) -> None:
        """Stop reading, and remove what belongs to the previous file."""
        self._sidecar_job.cancel()
        self._waveform_timer.stop()
        self._waveform_job.cancel()
        self.thumbnails.close()
        self.seek_preview.clear()
        self.audio_widget.set_lyrics(None)
        self.audio_widget.waveform.set_waveform(Waveform(()))
        self._show_chapters([])
        self.osd_controls.set_facts("")

    def _read_sidecars(self) -> None:
        path, is_video = self.filepath, self.is_video_mode

        def read(_ctx: JobContext) -> object:
            return read_chapters(path), None if is_video else load_lyrics_for_track(path)

        def show(found: tuple[list[Chapter], Optional[LyricsDocument]]) -> None:
            self._show_chapters(found[0])
            self.audio_widget.set_lyrics(found[1])

        self._sidecar_job.start(read, on_done=show)
        if is_video:
            self.thumbnails.open(path)
            return
        known = cached_waveform(path)
        if known is not None:
            self.audio_widget.waveform.set_waveform(known)
        else:
            self._waveform_timer.start()

    def _read_waveform(self) -> None:
        path, show = self.filepath, self.audio_widget.waveform.set_waveform
        self._waveform_job.start(
            lambda ctx: read_waveform(path, ctx), on_done=show, on_partial=show,
            on_error=lambda error: logger.debug("No loudness curve for %s: %s", path, error))

    def _show_chapters(self, chapters: list[Chapter]) -> None:
        self.chapters = chapters
        self._active_chapter = -1
        self.osd_controls.set_chapters(chapters)
        if chapters and self._player is not None:
            self._mark_chapter(self._player.position())

    def _mark_chapter(self, position_ms: int) -> None:
        active = chapter_index_at(self.chapters, position_ms)
        if active != self._active_chapter:
            self._active_chapter = active
            self.osd_controls.set_active_chapter(active)

    def select_chapter(self, index: int) -> None:
        """Jump to the start of a chapter."""
        if 0 <= index < len(self.chapters):
            chapter = self.chapters[index]
            self.seek(chapter.start_ms)
            self._active_chapter = index
            self.osd_controls.set_active_chapter(index)
            self.show_hud("⏱", chapter.title or format_time_ms(chapter.start_ms))

    def _on_seek_hover(self, position_ms: int) -> None:
        slider = self.osd_controls.progress_slider
        slider.shows_tooltip = not self.is_video_mode
        if not self.is_video_mode or slider.maximum() <= 0:
            return
        self.seek_preview.show_picture(self.thumbnails.request(position_ms, slider.maximum()))
        x = position_ms * slider.width() // slider.maximum()
        self.seek_preview.show_at(
            slider.mapTo(self, QPoint(x, 0)) - QPoint(0, space("sm")), slider.text_at(position_ms))

    def _on_thumbnail(self, _place: int, picture: QImage) -> None:
        if self.seek_preview.isHidden():
            return
        foot = self.seek_preview.geometry()
        self.seek_preview.show_picture(picture)
        self.seek_preview.show_at(QPoint(foot.center().x(), foot.bottom() + 1), self.seek_preview.text.text())

    def _hardware_decoding(self) -> Optional[bool]:
        return hardware_decoding(self.video_container.video_widget.pixel_format) if self.is_video_mode else None

    def _update_facts(self) -> None:
        """Codecs, bit rate and tracks that are playing."""
        if self._player is None or self.is_showing_poster:
            return
        subtitle = ""
        if 0 <= self.active_subtitle_index < len(self.subtitle_paths):
            subtitle = os.path.basename(self.subtitle_paths[self.active_subtitle_index])
        elif 0 <= self.active_embedded_subtitle_index < len(self.embedded_subtitle_labels):
            subtitle = self.embedded_subtitle_labels[self.active_embedded_subtitle_index]
        self.osd_controls.set_facts(*playback_facts(
            self._player, is_video=self.is_video_mode, hardware=self._hardware_decoding(), subtitle=subtitle))

    def _apply_pending_resume(self) -> None:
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
            self._sync_subtitles_menu()

    def _load_playlist(self) -> None:
        extensions = self.VIDEO_EXTENSIONS if self.is_video_mode else self.AUDIO_EXTENSIONS
        self.sibling_videos, self.sibling_index = find_sibling_videos(self.filepath, extensions)
        has_siblings = len(self.sibling_videos) > 1
        self.osd_controls.btn_prev.setEnabled(has_siblings)
        self.osd_controls.btn_next.setEnabled(has_siblings)
        self.osd_controls.btn_playlist.setEnabled(has_siblings)

    # ------------------------------------------------------------------
    # Playback Actions
    # ------------------------------------------------------------------

    def toggle_play(self) -> None:
        if self.is_showing_poster:
            if self._is_loaded:
                self._start_playback()
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self.show_hud("⏸", tr("Paused"))
        else:
            self.player.play()
            self.show_hud("▶", tr("Playing"))

    def seek(self, position_ms: int) -> None:
        self.player.setPosition(position_ms)

    def _seek_to_part(self, part: float) -> None:
        self.seek(int(part * self.player.duration()))

    def skip_relative(self, offset_ms: int) -> None:
        dur = self.player.duration()
        new_pos = max(0, min(self.player.position() + offset_ms, dur))
        self.player.setPosition(new_pos)
        icon = "⏩" if offset_ms > 0 else "⏪"
        sign = "+" if offset_ms > 0 else ""
        text = f"{sign}{offset_ms // 1000}s ({format_time_ms(new_pos)} / {format_time_ms(dur)})"
        self.show_hud(icon, text)

    def frame_step_ms(self) -> int:
        """Return single-frame duration in milliseconds from video FPS (fallback 33 ms / ~30 fps)."""
        try:
            fps_val = self.player.metaData().value(QMediaMetaData.Key.VideoFrameRate)
            fps = float(fps_val) if fps_val is not None else 0.0
            if 1.0 <= fps <= 240.0:
                return max(1, int(round(1000.0 / fps)))
        except (TypeError, ValueError, RuntimeError):
            pass
        return 33

    def step_frame(self, forward: bool = True) -> None:
        """Step video frame-by-frame forward or backward using true video FPS."""
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        step = self.frame_step_ms()
        offset = step if forward else -step
        dur = self.player.duration()
        cur = self.player.position()
        new_pos = max(0, min(cur + offset, dur)) if dur > 0 else max(0, cur + offset)
        self.player.setPosition(new_pos)
        icon = "⏩" if forward else "⏪"
        sign = "+" if forward else "-"
        self.show_hud(icon, f"{sign}{step} ms ({format_time_ms(new_pos)})")

    # ------------------------------------------------------------------
    # A-B Loop Markers
    # ------------------------------------------------------------------

    def _reset_ab_loop_state(self) -> None:
        self.ab_loop_a_ms = None
        self.ab_loop_b_ms = None
        self.ab_loop_active = False
        self.osd_controls.set_ab_loop_display(None, None, False)

    def set_ab_loop_a(self, pos_ms: Optional[int] = None) -> None:
        """Set A-B loop start marker at *pos_ms* (or current playback position)."""
        pos = max(0, int(self.player.position() if pos_ms is None else pos_ms))
        self.ab_loop_a_ms = pos
        if self.ab_loop_b_ms is not None and self.ab_loop_b_ms > pos:
            self.ab_loop_active = True
            self.osd_controls.set_ab_loop_display(self.ab_loop_a_ms, self.ab_loop_b_ms, True)
            self.show_hud(
                "🔁",
                safe_tr("A-B Loop: %s → %s", format_time_ms(self.ab_loop_a_ms), format_time_ms(self.ab_loop_b_ms)),
            )
        else:
            self.ab_loop_b_ms = None
            self.ab_loop_active = False
            self.osd_controls.set_ab_loop_display(self.ab_loop_a_ms, None, False)
            self.show_hud("🅰️", safe_tr("Loop Point A: %s", format_time_ms(pos)))

    def set_ab_loop_b(self, pos_ms: Optional[int] = None) -> None:
        """Set A-B loop end marker at *pos_ms* (or current playback position) and activate loop."""
        pos = max(0, int(self.player.position() if pos_ms is None else pos_ms))
        if self.ab_loop_a_ms is None:
            self.ab_loop_a_ms = 0
        if pos <= self.ab_loop_a_ms:
            self.show_hud("⚠️", tr("Loop Point B must be after Point A"))
            return
        self.ab_loop_b_ms = pos
        self.ab_loop_active = True
        self.osd_controls.set_ab_loop_display(self.ab_loop_a_ms, self.ab_loop_b_ms, True)
        self.show_hud(
            "🔁",
            safe_tr("A-B Loop: %s → %s", format_time_ms(self.ab_loop_a_ms), format_time_ms(self.ab_loop_b_ms)),
        )

    def clear_ab_loop(self) -> None:
        """Clear both A and B loop markers."""
        self._reset_ab_loop_state()
        self.show_hud("🔁", tr("A-B Loop Cleared"))

    def toggle_or_clear_ab_loop(self) -> None:
        """Clear active A-B loop markers (or re-enable if paused)."""
        if self.ab_loop_a_ms is not None or self.ab_loop_b_ms is not None:
            self.clear_ab_loop()
        else:
            self.show_hud("🔁", tr("A-B Loop: Off"))

    # ------------------------------------------------------------------
    # Embedded Audio & Subtitle Tracks + Subtitle Timing Offset
    # ------------------------------------------------------------------

    def _sync_subtitles_menu(self) -> None:
        self.osd_controls.update_subtitles_menu(
            [os.path.basename(p) for p in self.subtitle_paths],
            self.active_subtitle_index,
            embedded_tracks=self.embedded_subtitle_labels,
            active_embedded_index=self.active_embedded_subtitle_index,
            delay_ms=self.subtitle_delay_ms,
        )
        self._update_facts()

    def _refresh_embedded_tracks(self) -> None:
        """Populate embedded audio and subtitle track menus from ``QMediaPlayer``."""
        try:
            audio_tracks = list(self.player.audioTracks())
            active_audio = int(self.player.activeAudioTrack())
        except Exception:
            audio_tracks = []
            active_audio = -1
        self.embedded_audio_labels = [
            format_track_label(meta, i, tr("Audio Track")) for i, meta in enumerate(audio_tracks)
        ]
        self.osd_controls.update_audio_tracks_menu(self.embedded_audio_labels, active_audio)

        try:
            sub_tracks = list(self.player.subtitleTracks())
            active_sub = int(self.player.activeSubtitleTrack())
        except Exception:
            sub_tracks = []
            active_sub = -1
        self.embedded_subtitle_labels = [
            format_track_label(meta, i, tr("Embedded Subtitle")) for i, meta in enumerate(sub_tracks)
        ]
        if self.active_subtitle_index == -1:
            self.active_embedded_subtitle_index = active_sub if 0 <= active_sub < len(sub_tracks) else -1
        self._sync_subtitles_menu()

    def select_audio_track(self, track_index: int) -> None:
        """Switch the active embedded audio track on ``QMediaPlayer``."""
        try:
            tracks = list(self.player.audioTracks())
        except Exception:
            tracks = []
        if 0 <= track_index < len(tracks):
            self.player.setActiveAudioTrack(track_index)
            label = format_track_label(tracks[track_index], track_index, tr("Audio Track"))
            self.osd_controls.update_audio_tracks_menu(self.embedded_audio_labels, track_index)
            self._update_facts()
            self.show_hud("🎧", label)

    def select_embedded_subtitle_track(self, track_index: int) -> None:
        """Select an embedded subtitle track from the media container (or -1 to disable)."""
        self.current_subtitle_track = None
        self.active_subtitle_index = -1
        self.video_container.subtitle_overlay.clear_text()
        if track_index < 0:
            self.active_embedded_subtitle_index = -1
            self.player.setActiveSubtitleTrack(-1)
            self._sync_subtitles_menu()
            self.show_hud("💬", tr("Subtitles Off"))
            return
        try:
            tracks = list(self.player.subtitleTracks())
        except Exception:
            tracks = []
        if 0 <= track_index < len(tracks):
            self.player.setActiveSubtitleTrack(track_index)
            self.active_embedded_subtitle_index = track_index
            label = format_track_label(tracks[track_index], track_index, tr("Embedded Subtitle"))
            self._sync_subtitles_menu()
            self.show_hud("💬", label)

    def adjust_subtitle_delay(self, delta_ms: int) -> None:
        """Shift external subtitle timing by *delta_ms* (typically -100 ms / +100 ms)."""
        self.subtitle_delay_ms += int(delta_ms)
        self._sync_subtitles_menu()
        self._update_subtitle_at(self.player.position())
        delay_str = f"{self.subtitle_delay_ms:+d}" if self.subtitle_delay_ms != 0 else "0"
        self.show_hud("⏱", safe_tr("Subtitle Delay: %s ms", delay_str))

    def reset_subtitle_delay(self) -> None:
        """Reset external subtitle timing offset back to 0 ms."""
        self.subtitle_delay_ms = 0
        self._sync_subtitles_menu()
        self._update_subtitle_at(self.player.position())
        self.show_hud("⏱", tr("Subtitle Delay: 0 ms"))

    def _update_subtitle_at(self, pos_ms: int) -> None:
        if self.current_subtitle_track:
            effective_ms = pos_ms - self.subtitle_delay_ms
            sub_text = self.current_subtitle_track.get_text_at(effective_ms)
            self.video_container.subtitle_overlay.set_text(sub_text)

    def show_media_info(self) -> None:
        """Open the Media Information dialog with metadata and track details."""
        sections = collect_media_info(
            self.filepath,
            self.player,
            external_subtitles=self.subtitle_paths,
            hardware=self._hardware_decoding(),
            chapters=self.chapters,
        )
        dialog = MediaInfoDialog(sections, self)
        dialog.exec()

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
            # Disable both external and embedded subtitles
            self.current_subtitle_track = None
            self.active_subtitle_index = -1
            self.active_embedded_subtitle_index = -1
            self.player.setActiveSubtitleTrack(-1)
            self.video_container.subtitle_overlay.clear_text()
            self._sync_subtitles_menu()
            self.show_hud("💬", tr("Subtitles Off"))
            return

        if track_index == -2:
            # Load external subtitle
            path, _ = QFileDialog.getOpenFileName(
                self, tr("Select Subtitle File"),
                os.path.dirname(self.filepath),
                tr("Subtitles (*.srt *.vtt *.ass *.ssa)")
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
                self.active_embedded_subtitle_index = -1
                self.player.setActiveSubtitleTrack(-1)
                self._sync_subtitles_menu()
                self._update_subtitle_at(self.player.position())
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
            sync = getattr(self.window(), "sync_current_file", None)
            if callable(sync):
                sync(target_file)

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

    def _current_frame_image(self) -> QImage:
        """Return the latest worker-converted video frame; fall back to grabbing the widget."""
        img = self.video_container.video_widget.current_image()
        if not img.isNull():
            return img.copy()
        return self.video_container.video_widget.grab().toImage()

    def capture_snapshot(self) -> None:
        """Capture the current video frame, save it to file, and copy to clipboard."""
        try:
            if not self.filepath:
                self.show_hud("⚠️", tr("Failed to capture snapshot"))
                return

            img = self._current_frame_image()
            if img.isNull() or img.width() == 0:
                self.show_hud("⚠️", tr("Failed to capture snapshot"))
                return

            base_dir = _writable_snapshot_dir(os.path.dirname(self.filepath))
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
        # The host's top bar stays up with the OSD and hides with it on inactivity.
        if isinstance(win, QMainWindow) and win.statusBar():
            win.statusBar().hide()
        self.video_container.video_widget.setFocus()
        self._inactivity_timer.start()

    def _set_video_cursor(self, shape: Qt.CursorShape) -> None:
        self.setCursor(shape)
        self.video_container.video_widget.setCursor(shape)

    def _exit_fullscreen_mode(self, win: QWidget) -> None:
        self._inactivity_timer.stop()
        self._set_video_cursor(Qt.CursorShape.ArrowCursor)
        self.osd_controls.show()
        self.chrome_visibility_requested.emit(True)
        if isinstance(win, QMainWindow) and win.statusBar():
            win.statusBar().show()

    def on_user_active(self) -> None:
        """Wake up controls and restore cursor on mouse movement."""
        self._set_video_cursor(Qt.CursorShape.ArrowCursor)
        self.osd_controls.show()
        if self.window() and self.window().isFullScreen():
            self.chrome_visibility_requested.emit(True)
            self._inactivity_timer.start()

    def _on_inactivity_timeout(self) -> None:
        """Hide controls and cursor when mouse is idle in fullscreen."""
        win = self.window()
        if win and win.isFullScreen():
            self._set_video_cursor(Qt.CursorShape.BlankCursor)
            self.osd_controls.hide()
            self.chrome_visibility_requested.emit(False)

    @property
    def controls_widget(self) -> QWidget:
        """Compatibility property for legacy controls container."""
        return self.osd_controls

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._installed_window is None:
            self._install_window_filter()
        self._position_osd()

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
        hud = self.video_container.hud_feedback if self.is_video_mode else self.audio_widget.hud_feedback
        hud.show_feedback(icon, text, progress)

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
            if shift:
                self.cycle_playback_rate(increase=False)
            else:
                self.set_ab_loop_a()
            return True
        elif key == Qt.Key.Key_BracketRight:
            if shift:
                self.cycle_playback_rate(increase=True)
            else:
                self.set_ab_loop_b()
            return True
        elif key == Qt.Key.Key_Backslash:
            self.toggle_or_clear_ab_loop()
            return True
        elif key == Qt.Key.Key_Minus:
            self.cycle_playback_rate(increase=False)
            return True
        elif key in (Qt.Key.Key_Equal, Qt.Key.Key_Plus):
            self.cycle_playback_rate(increase=True)
            return True
        elif key in (Qt.Key.Key_0, Qt.Key.Key_Backspace):
            self.reset_playback_rate()
            return True
        elif key == Qt.Key.Key_G:
            if shift:
                self.reset_subtitle_delay()
            else:
                self.adjust_subtitle_delay(-100)
            return True
        elif key == Qt.Key.Key_H:
            if shift:
                self.reset_subtitle_delay()
            else:
                self.adjust_subtitle_delay(100)
            return True
        elif key == Qt.Key.Key_I:
            self.show_media_info()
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
        elif key == Qt.Key.Key_PageDown:
            # N / P belong to the viewer's file navigator; PageDown / PageUp
            # step through the sibling-video playlist.
            self.next_video()
            return True
        elif key == Qt.Key.Key_PageUp:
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
        # Enforce A-B loop wrap-around when active
        if (
            self.ab_loop_active
            and self.ab_loop_a_ms is not None
            and self.ab_loop_b_ms is not None
            and self.ab_loop_a_ms < self.ab_loop_b_ms
            and pos_ms >= self.ab_loop_b_ms
        ):
            self.player.setPosition(self.ab_loop_a_ms)
            pos_ms = self.ab_loop_a_ms

        dur = self.player.duration()
        self.osd_controls.update_time(pos_ms, dur)

        self._mark_chapter(pos_ms)
        if not self.is_video_mode:
            self.audio_widget.lyrics.update_position(pos_ms)
            if dur > 0:
                self.audio_widget.waveform.set_position(pos_ms / dur)

        # Update subtitle text (respecting subtitle_delay_ms offset)
        self._update_subtitle_at(pos_ms)

    def _on_duration_changed(self, duration_ms: int) -> None:
        pos = self.player.position()
        self.osd_controls.update_time(pos, duration_ms)

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        is_playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.osd_controls.set_play_state(is_playing)

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia):
            self._apply_pending_resume()
            self._refresh_embedded_tracks()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._pending_resume_filepath = ""
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.loop_mode == "single":
                self.player.setPosition(0)
                self.player.play()
            elif self.loop_mode in ("playlist", "none"):
                if self.sibling_videos and len(self.sibling_videos) > 1:
                    # Auto-advance to next video
                    if self.loop_mode == "playlist" or self.sibling_index < len(self.sibling_videos) - 1:
                        self.next_video()

    def _on_player_error(self, error: QMediaPlayer.Error, message: str = "") -> None:
        if error == QMediaPlayer.Error.NoError:
            return
        self._last_error = message or tr("Unknown error")
        self._pending_resume_filepath = ""
        self._show_error_banner()

    def _show_error_banner(self) -> None:
        self.error_label.setText(safe_tr("This file cannot be played: %s", self._last_error))
        self.btn_open_system.setText(tr("Open in System Player"))
        self.error_banner.show()

    def open_in_system_player(self) -> bool:
        """Hand the current file to the default macOS application."""
        if not self.filepath:
            return False
        return QDesktopServices.openUrl(QUrl.fromLocalFile(self.filepath))

    def _update_osd_margins(self) -> None:
        """Video plays under the floating OSD; audio reserves room for it."""
        reserve = 0 if self.is_video_mode else self.osd_controls.sizeHint().height() + 2 * space("sm")
        self.main_layout.setContentsMargins(0, 0, 0, reserve)
        self._position_osd()

    def _position_osd(self) -> None:
        margin = space("sm")
        height = self.osd_controls.sizeHint().height()
        width = max(0, self.width() - 2 * margin)
        self.osd_controls.setGeometry(margin, max(0, self.height() - height - margin), width, height)
        self.osd_controls.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_osd()

    def _install_window_filter(self) -> None:
        win = self.window()
        if win is not None and win is not self:
            win.installEventFilter(self)
            self._installed_window = win

    def _remove_window_filter(self) -> None:
        win = self._installed_window
        self._installed_window = None
        if win is not None:
            try:
                win.removeEventFilter(self)
            except RuntimeError:  # Window already deleted.
                pass

    def _save_current_position(self) -> None:
        if self._player is not None and self.filepath and self._player.duration() > 0:
            pos = self.player.position()
            dur = self.player.duration()
            self.history_mgr.save_position(self.filepath, pos, dur)

    def cleanup(self) -> None:
        """Save history and release media resources cleanly."""
        super().cleanup()
        if hasattr(self, "audio_widget"):
            self.audio_widget.release_theme()
            self.audio_widget.setDefaultCover()
        self._is_active = False
        self._inactivity_timer.stop()
        self._pending_resume_filepath = ""
        self._pending_resume_pos_ms = 0
        self._reset_ab_loop_state()
        self.subtitle_delay_ms = 0
        self._save_current_position()
        self._remove_window_filter()
        self._poster_job.cancel()
        self._forget_sidecars()
        self.poster.clear()
        # Release the decoder / file handle, detach outputs, then stop the frame converter thread.
        self._unload_player()
        if self._player is not None:
            self._player.setVideoOutput(None)
            self._player.setAudioOutput(None)
        self.video_container.video_widget.stop_converter()
        self.video_container.subtitle_overlay.clear_text()
        self.sibling_videos.clear()
        self.sibling_index = -1
        self.subtitle_paths.clear()
        self.current_subtitle_track = None
        self.active_subtitle_index = -1
        self.active_embedded_subtitle_index = -1
        self.embedded_audio_labels.clear()
        self.embedded_subtitle_labels.clear()

    def closeEvent(self, event) -> None:
        self.cleanup()
        super().closeEvent(event)

    def summary_lines(self) -> list[str]:
        if self._player is None:
            return []
        _short, lines = playback_facts(
            self._player, is_video=self.is_video_mode, hardware=self._hardware_decoding(), subtitle="")
        length = self._player.duration()
        return [*([f"{tr('Duration')}: {format_time_ms(length)}"] if length > 0 else []), lines]

    def retranslate_ui(self) -> None:
        """Re-apply translations."""
        self.osd_controls.retranslate_ui()
        self.poster.retranslate_ui()
        self._update_facts()
        if hasattr(self, 'audio_widget'):
            self.audio_widget.retranslate_ui()
