from __future__ import annotations

import logging
import os
import random
import stat
import warnings
from collections import OrderedDict

from PySide6.QtCore import QEvent, QModelIndex, QRectF, QThread, QUrl, Qt, Signal
from PySide6.QtGui import (
    QCloseEvent, QDragEnterEvent, QDragMoveEvent, QDropEvent, QFont, QKeyEvent, QKeySequence,
    QPainter, QPainterPath, QPixmap, QShortcut,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import on_language_changed, safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import insets, space
from atbcmder.ui.audio_lyrics import LyricsPanelWidget, load_lyrics_for_track
from atbcmder.ui.audio_playlist_io import (
    PlaylistEntry,
    collect_audio_files_from_paths,
    parse_m3u,
    write_m3u8,
)
from atbcmder.ui.audio_visualizer import AudioVisualizerWidget
from atbcmder.utils.qt_utils import retire_cancelled_thread
from atbcmder.ui.universal_viewer.video_osd_overlay import JumpSlider, format_speed, format_time_ms

try:
    import shiboken6
except ImportError:
    shiboken6 = None  # type: ignore[assignment]

try:
    import mutagen
    MUTAGEN_AVAILABLE = True
except ImportError:
    MUTAGEN_AVAILABLE = False

_log = logging.getLogger(__name__)

RawAudioMetadata = tuple[str, str | None, str | None, bytes | None]


def _is_regular_file(filepath: str) -> bool:
    """Return True if *filepath* resolves to an existing regular file."""
    if not filepath:
        return False
    try:
        return stat.S_ISREG(os.stat(filepath).st_mode)
    except OSError:  # Unreadable path counts as not a regular file.
        return False


def _extract_raw_audio_metadata(filepath: str) -> RawAudioMetadata:
    """Return ``(title, raw_artist, raw_album, cover_art_bytes)`` without translated fallbacks."""
    title = os.path.basename(filepath) if filepath else ""
    artist: str | None = None
    album: str | None = None
    art_data: bytes | None = None

    if not MUTAGEN_AVAILABLE or not _is_regular_file(filepath):
        return title, artist, album, art_data

    try:
        f = mutagen.File(filepath)
        if not f:
            return title, artist, album, art_data

        t = f.get("TIT2") or f.get("title") or f.get("©nam")
        if t:
            raw_t = str(t[0] if isinstance(t, list) else t).strip()
            if raw_t:
                title = raw_t

        a = f.get("TPE1") or f.get("artist") or f.get("©ART")
        if a:
            raw_a = str(a[0] if isinstance(a, list) else a).strip()
            if raw_a:
                artist = raw_a

        al = f.get("TALB") or f.get("album") or f.get("©alb")
        if al:
            raw_al = str(al[0] if isinstance(al, list) else al).strip()
            if raw_al:
                album = raw_al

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
        _log.warning("Error parsing metadata for %s: %s", filepath, e)

    return title, artist, album, art_data


def extract_audio_metadata(filepath: str) -> tuple[str, str, str, bytes | None]:
    """Return ``(title, artist, album, cover_art_bytes)`` with localized fallbacks."""
    title, artist, album, art_data = _extract_raw_audio_metadata(filepath)
    return (
        title,
        artist if artist is not None else tr("Unknown Artist"),
        album if album is not None else tr("Unknown Album"),
        art_data,
    )


_ORIG_EXTRACT_AUDIO_METADATA = extract_audio_metadata


def _resolve_raw_metadata(filepath: str) -> RawAudioMetadata:
    """Resolve raw metadata, honoring any test monkeypatch of ``extract_audio_metadata``."""
    if extract_audio_metadata is _ORIG_EXTRACT_AUDIO_METADATA:
        return _extract_raw_audio_metadata(filepath)
    title, artist, album, art_data = extract_audio_metadata(filepath)
    unknown_artists = {"", "Unknown Artist", tr("Unknown Artist")}
    unknown_albums = {"", "Unknown Album", tr("Unknown Album")}
    return (
        title,
        None if artist in unknown_artists else artist,
        None if album in unknown_albums else album,
        art_data,
    )


class _AudioMetadataWorker(QThread):
    """Background worker extracting audio tags and cover art without blocking the GUI thread."""

    metadata_ready = Signal(str, object)

    def __init__(self, paths: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._paths: list[str] = list(paths)
        self._cancelled: bool = False

    def cancel(self) -> None:
        """Cooperatively request cancellation of metadata extraction."""
        self._cancelled = True
        self.requestInterruption()

    def run(self) -> None:
        for path in self._paths:
            if self._cancelled or self.isInterruptionRequested():
                return
            meta = _resolve_raw_metadata(path)
            if self._cancelled or self.isInterruptionRequested():
                return
            self.metadata_ready.emit(path, meta)


class _MetadataCache(OrderedDict):
    """LRU cache of track metadata bounded by entry count and cover-art bytes.

    Evicted tracks are simply re-read by the background worker when they are
    shown again, so the playlist never grows the process without limit.
    """

    MAX_ENTRIES = 500
    MAX_ART_BYTES = 48 * 1024 * 1024

    def __init__(self) -> None:
        super().__init__()
        self.art_bytes = 0

    def get(self, key, default=None):
        if key in self:
            self.move_to_end(key)
            return super().__getitem__(key)
        return default

    def __setitem__(self, key, value) -> None:
        if key in self:
            self.art_bytes -= len(super().__getitem__(key)[3] or b"")
        super().__setitem__(key, value)
        self.move_to_end(key)
        self.art_bytes += len(value[3] or b"")
        while len(self) > 1 and (len(self) > self.MAX_ENTRIES or self.art_bytes > self.MAX_ART_BYTES):
            _old_key, old = self.popitem(last=False)
            self.art_bytes -= len(old[3] or b"")

    def clear(self) -> None:
        super().clear()
        self.art_bytes = 0


REPEAT_OFF = "off"
REPEAT_ALL = "all"
REPEAT_ONE = "one"
PLAYBACK_RATES: tuple[float, ...] = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
SEEK_STEP_MS = 5000
COVER_SIZE = 250


def _rounded_cover(source: QPixmap, size: int, dpr: float) -> QPixmap:
    """Cover art cropped to a square, rendered at device pixels, with rounded corners."""
    dpr = max(1.0, dpr)
    px = int(size * dpr)
    scaled = source.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                           Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(px, px)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, px, px), 15 * dpr, 15 * dpr)
    painter.setClipPath(path)
    painter.drawPixmap(int((px - scaled.width()) / 2), int((px - scaled.height()) / 2), scaled)
    painter.end()
    out.setDevicePixelRatio(dpr)
    return out


class AudioPlaylistWidget(QListWidget):
    """Playlist QListWidget supporting both internal drag-reorder and external file/folder drops."""

    files_dropped = Signal(list)  # list[str] local file/folder paths

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.source() is not self and event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.source() is not self and event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.source() is not self and event.mimeData().hasUrls():
            local_paths = [
                url.toLocalFile()
                for url in event.mimeData().urls()
                if url.isLocalFile() and url.toLocalFile()
            ]
            if local_paths:
                self.files_dropped.emit(local_paths)
            event.acceptProposedAction()
            return
        super().dropEvent(event)


class AudioPlayerDialog(QDialog):
    background_requested = Signal()
    track_changed = Signal(str)
    #: Emitted with the path whose title/artist became known (cached).
    metadata_updated = Signal(str)

    def __init__(self, filepaths: list[str], current_index: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.filepaths: list[str] = list(filepaths)
        self.current_index: int = current_index
        self._metadata_cache: _MetadataCache = _MetadataCache()
        self.repeat_mode: str = REPEAT_ALL
        self.shuffle: bool = False
        self._rate_index: int = PLAYBACK_RATES.index(1.0)
        self._metadata_worker: _AudioMetadataWorker | None = None
        self._current_filepath: str | None = None
        self._has_cover_art: bool = False
        self._cleaning_up: bool = False
        self._player_released: bool = False
        self._theme_connected: bool = False

        self.setWindowTitle(tr("Audio Player"))
        self.resize(840, 560)
        self.setAcceptDrops(True)
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

        self.setObjectName("AudioPlayerDialog")

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(*insets("window"))
        main_layout.setSpacing(space("window"))

        # Left Panel (Cover / Visualizer / Info & Controls)
        left_layout = QVBoxLayout()
        left_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Huge music icon placeholder or Cover Art
        self.cover_label = QLabel("🎵")
        font = QFont()
        font.setPointSize(100)
        self.cover_label.setFont(font)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setFixedSize(250, 250)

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

        # Waveform / Spectrum Visualizer
        self.visualizer = AudioVisualizerWidget(self)

        # Progress Bar and Time Labels
        progress_layout = QHBoxLayout()
        self.time_current_label = QLabel("00:00")
        self.progress_slider = JumpSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setRange(0, 0)
        self.time_total_label = QLabel("00:00")
        progress_layout.addWidget(self.time_current_label)
        progress_layout.addWidget(self.progress_slider)
        progress_layout.addWidget(self.time_total_label)

        # Error line (unplayable / missing file)
        self.error_label = QLabel("")
        self.error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #FF3B30;")
        self.error_label.hide()

        # Buttons
        controls_layout = QHBoxLayout()
        self.shuffle_btn = self._icon_button("shuffle", checkable=True)
        self.prev_btn = self._icon_button("skip-back")
        self.play_btn = self._icon_button("pause")
        self.next_btn = self._icon_button("skip-forward")
        self.repeat_btn = self._icon_button("repeat")
        self.speed_btn = QPushButton(format_speed(1.0))
        speed_menu = QMenu(self.speed_btn)
        for rate in PLAYBACK_RATES:
            speed_menu.addAction(format_speed(rate), lambda r=rate: self.set_playback_rate(r))
        self.speed_btn.setMenu(speed_menu)
        self.lyrics_btn = QPushButton(tr("Lyrics"))
        self.lyrics_btn.setCheckable(True)
        self.background_btn = QPushButton(tr("Background"))

        for widget in (self.shuffle_btn, self.prev_btn, self.play_btn, self.next_btn,
                       self.repeat_btn, self.speed_btn, self.lyrics_btn, self.background_btn):
            controls_layout.addWidget(widget)

        # Volume row
        volume_layout = QHBoxLayout()
        self.mute_btn = self._icon_button("volume-2")
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)
        self.volume_slider.setFixedWidth(140)
        volume_layout.addStretch()
        volume_layout.addWidget(self.mute_btn)
        volume_layout.addWidget(self.volume_slider)
        volume_layout.addStretch()

        left_layout.addStretch()
        left_layout.addWidget(self.cover_label, alignment=Qt.AlignmentFlag.AlignCenter)
        left_layout.addSpacing(12)
        left_layout.addWidget(self.track_name_label)
        left_layout.addWidget(self.artist_album_label)
        left_layout.addSpacing(10)
        left_layout.addWidget(self.visualizer)
        left_layout.addSpacing(10)
        left_layout.addWidget(self.error_label)
        left_layout.addLayout(progress_layout)
        left_layout.addSpacing(12)
        left_layout.addLayout(controls_layout)
        left_layout.addLayout(volume_layout)
        left_layout.addStretch()

        # Right Panel (Playlist toolbar + Playlist + toggleable Lyrics panel)
        right_layout = QVBoxLayout()
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(space("xs"))

        playlist_bar = QHBoxLayout()
        playlist_bar.setContentsMargins(0, 0, 0, 0)
        playlist_bar.setSpacing(space("xs"))
        self.load_playlist_btn = QPushButton(tr("Load Playlist..."), self)
        self.save_playlist_btn = QPushButton(tr("Save Playlist..."), self)
        playlist_bar.addWidget(self.load_playlist_btn)
        playlist_bar.addWidget(self.save_playlist_btn)
        playlist_bar.addStretch()
        right_layout.addLayout(playlist_bar)

        self.playlist_widget = AudioPlaylistWidget(self)
        self.playlist_widget.files_dropped.connect(self._on_paths_dropped)
        self._populate_playlist_items()
        right_layout.addWidget(self.playlist_widget, stretch=1)

        # Toggleable synced lyrics panel
        self.lyrics_panel = LyricsPanelWidget(self)
        self.lyrics_panel.setMinimumWidth(220)
        self.lyrics_panel.hide()
        self.lyrics_panel.seek_requested.connect(self._on_lyric_seek_requested)

        # Delete shortcut
        self.delete_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.playlist_widget)
        self.delete_shortcut.activated.connect(self._delete_selected_track)
        self.backspace_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Backspace), self.playlist_widget)
        self.backspace_shortcut.activated.connect(self._delete_selected_track)

        main_layout.addLayout(left_layout, stretch=3)
        main_layout.addLayout(right_layout, stretch=2)
        main_layout.addWidget(self.lyrics_panel, stretch=2)

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)

        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.errorOccurred.connect(self._on_player_error)

        # Connect signals. itemActivated already fires for a double-click (and
        # Return); also listening to itemDoubleClicked started each track twice.
        self.playlist_widget.itemActivated.connect(self._on_playlist_double_clicked)
        self.playlist_widget.model().rowsMoved.connect(self._on_playlist_reordered)
        self.play_btn.clicked.connect(self._toggle_play)
        self.prev_btn.clicked.connect(self.play_previous)
        self.next_btn.clicked.connect(self.play_next)
        self.lyrics_btn.toggled.connect(self.set_lyrics_visible)
        self.load_playlist_btn.clicked.connect(self._on_load_playlist_clicked)
        self.save_playlist_btn.clicked.connect(self._on_save_playlist_clicked)
        self.background_btn.clicked.connect(self._on_background_clicked)
        # Dragging only previews the time; the seek happens on release so the
        # player's position updates never fight the user's drag.
        self.progress_slider.sliderMoved.connect(self._on_slider_moved)
        self.progress_slider.sliderReleased.connect(self._on_slider_released)
        self.shuffle_btn.toggled.connect(self._set_shuffle)
        self.repeat_btn.clicked.connect(self.cycle_repeat_mode)
        self.mute_btn.clicked.connect(self.toggle_mute)
        self.volume_slider.valueChanged.connect(self.set_volume)
        self.retranslate_ui()

        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True
        self._apply_theme()

        self.play_track(self.current_index)
        if not (0 <= self.current_index < len(self.filepaths)) and self.filepaths:
            self._schedule_metadata_extraction()

    def _icon_button(self, icon: str, *, checkable: bool = False) -> QPushButton:
        button = QPushButton()
        button.setCheckable(checkable)
        button.setProperty("lucide_icon", icon)
        self._apply_button_icon(button)
        return button

    def _apply_button_icon(self, button: QPushButton, icon: str | None = None) -> None:
        from atbcmder.ui.utils import lucide_icon
        if icon is not None:
            button.setProperty("lucide_icon", icon)
        name = button.property("lucide_icon")
        rendered = lucide_icon(name, 18) if isinstance(name, str) else None
        if rendered is not None:
            button.setIcon(rendered)

    def display_title(self, filepath: str) -> str | None:
        """'Title - Artist' from cached metadata, or None when not read yet."""
        meta = self._metadata_cache.get(filepath)
        if meta is None:
            return None
        title, artist, _album, _art = meta
        return f"{title} - {artist}" if artist else title

    # -- playback options -------------------------------------------------

    def set_volume(self, percent: int) -> None:
        percent = max(0, min(100, int(percent)))
        if self.volume_slider.value() != percent:
            self.volume_slider.setValue(percent)
            return
        self.audio_output.setVolume(percent / 100.0)
        if percent > 0 and self.audio_output.isMuted():
            self.audio_output.setMuted(False)
        self._sync_volume_icon()

    def toggle_mute(self) -> None:
        self.audio_output.setMuted(not self.audio_output.isMuted())
        self._sync_volume_icon()

    def _sync_volume_icon(self) -> None:
        muted = self.audio_output.isMuted() or self.volume_slider.value() == 0
        if muted:
            icon = "volume-x"
        elif self.volume_slider.value() < 40:
            icon = "volume-1"
        else:
            icon = "volume-2"
        self._apply_button_icon(self.mute_btn, icon)

    def set_playback_rate(self, rate: float) -> None:
        if rate in PLAYBACK_RATES:
            self._rate_index = PLAYBACK_RATES.index(rate)
        self.player.setPlaybackRate(rate)
        self.speed_btn.setText(format_speed(rate))

    def cycle_repeat_mode(self) -> None:
        order = (REPEAT_OFF, REPEAT_ALL, REPEAT_ONE)
        self.repeat_mode = order[(order.index(self.repeat_mode) + 1) % len(order)]
        self._sync_repeat_button()

    def _sync_repeat_button(self) -> None:
        icon = {REPEAT_OFF: "arrow-right", REPEAT_ALL: "repeat", REPEAT_ONE: "repeat-1"}[self.repeat_mode]
        self._apply_button_icon(self.repeat_btn, icon)
        tip = {
            REPEAT_OFF: tr("Repeat: Off"),
            REPEAT_ALL: tr("Repeat: All"),
            REPEAT_ONE: tr("Repeat: One"),
        }[self.repeat_mode]
        self.repeat_btn.setToolTip(tip)
        self.repeat_btn.setAccessibleName(tip)

    def _set_shuffle(self, enabled: bool) -> None:
        self.shuffle = bool(enabled)

    def _on_slider_moved(self, position: int) -> None:
        self.time_current_label.setText(format_time_ms(position))

    def _on_slider_released(self) -> None:
        self.player.setPosition(self.progress_slider.sliderPosition())

    def _on_player_error(self, error: QMediaPlayer.Error, message: str = "") -> None:
        if error == QMediaPlayer.Error.NoError:
            return
        name = os.path.basename(self._current_filepath or "")
        self.error_label.setText(safe_tr("Cannot play “%s”: %s", name, message or tr("Unknown error")))
        self.error_label.show()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        focus = self.focusWidget()
        if mods == Qt.KeyboardModifier.NoModifier and not isinstance(focus, QSlider):
            if key == Qt.Key.Key_Space:
                self._toggle_play()
                event.accept()
                return
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                step = SEEK_STEP_MS if key == Qt.Key.Key_Right else -SEEK_STEP_MS
                self.player.setPosition(max(0, self.player.position() + step))
                event.accept()
                return
            if key == Qt.Key.Key_M:
                self.toggle_mute()
                event.accept()
                return
        if mods == Qt.KeyboardModifier.NoModifier and key in (Qt.Key.Key_Up, Qt.Key.Key_Down) \
                and focus is not self.playlist_widget:
            self.set_volume(self.volume_slider.value() + (5 if key == Qt.Key.Key_Up else -5))
            event.accept()
            return
        super().keyPressEvent(event)

    def _format_playlist_item_text(self, filepath: str) -> str:
        meta = self._metadata_cache.get(filepath)
        if meta is None:
            return os.path.basename(filepath)
        title, artist, _, _ = meta
        return f"{title} - {artist}" if artist else title

    def _populate_playlist_items(self) -> None:
        self.playlist_widget.clear()
        for path in self.filepaths:
            item = QListWidgetItem(self._format_playlist_item_text(path))
            item.setData(Qt.ItemDataRole.UserRole, path)
            self.playlist_widget.addItem(item)

    def _retire_metadata_worker(self) -> None:
        worker = self._metadata_worker
        if worker is None:
            return
        self._metadata_worker = None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                worker.metadata_ready.disconnect(self._on_metadata_ready)
            except (RuntimeError, TypeError):
                pass
        if isinstance(worker, QThread) and worker.parent() is not None:
            worker.setParent(None)
        worker.cancel()
        retire_cancelled_thread(worker, 200)

    def _schedule_metadata_extraction(self, priority_path: str | None = None) -> None:
        if self._cleaning_up:
            return
        pending: list[str] = []
        seen: set[str] = set()
        ordered_candidates = ([priority_path] if priority_path else []) + self.filepaths
        for path in ordered_candidates:
            if path and path not in seen and path not in self._metadata_cache:
                seen.add(path)
                pending.append(path)
        if not pending:
            return
        self._retire_metadata_worker()
        worker = _AudioMetadataWorker(pending)
        worker.metadata_ready.connect(self._on_metadata_ready)
        self._metadata_worker = worker
        worker.start()

    def _on_metadata_ready(self, filepath: str, meta_obj: object) -> None:
        if self._cleaning_up or not isinstance(meta_obj, tuple) or len(meta_obj) != 4:
            return
        meta: RawAudioMetadata = meta_obj
        self._metadata_cache[filepath] = meta

        for i in range(self.playlist_widget.count()):
            item = self.playlist_widget.item(i)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == filepath:
                item.setText(self._format_playlist_item_text(filepath))

        if self._current_filepath == filepath:
            self._apply_current_track_metadata(meta)
        self.metadata_updated.emit(filepath)

    def _render_current_track_labels(self, meta: RawAudioMetadata) -> None:
        title, artist, album, _ = meta
        self.track_name_label.setText(title)
        artist_disp = artist if artist is not None else tr("Unknown Artist")
        album_disp = album if album is not None else tr("Unknown Album")
        self.artist_album_label.setText(f"{artist_disp} • {album_disp}")

    def _apply_current_track_metadata(self, meta: RawAudioMetadata) -> None:
        self._render_current_track_labels(meta)
        _, _, _, art_data = meta
        if art_data:
            pixmap = QPixmap()
            if pixmap.loadFromData(art_data):
                self._has_cover_art = True
                self.cover_label.setText("")
                self.cover_label.setPixmap(_rounded_cover(pixmap, COVER_SIZE, self.devicePixelRatioF()))
                return
        self._set_default_cover()

    def _on_theme_changed(self, _theme: str | None = None) -> None:
        self._apply_theme()

    def _apply_theme(self) -> None:
        tokens = ThemeManager.instance().tokens()
        self.cover_label.setStyleSheet(
            f"background-color: {tokens.inactive}; color: {tokens.inactive_text}; border-radius: 15px;"
        )
        self.artist_album_label.setStyleSheet(f"color: {tokens.secondary};")
        self.visualizer.apply_theme()
        self.lyrics_panel.apply_theme()

    # -- Drag & Drop, Lyrics, M3U Playlist I/O ----------------------------

    def set_lyrics_visible(self, visible: bool) -> None:
        visible = bool(visible)
        self.lyrics_panel.setVisible(visible)
        if self.lyrics_btn.isChecked() != visible:
            self.lyrics_btn.blockSignals(True)
            self.lyrics_btn.setChecked(visible)
            self.lyrics_btn.blockSignals(False)

    def _on_lyric_seek_requested(self, position_ms: int) -> None:
        self.player.setPosition(max(0, int(position_ms)))

    def _load_track_lyrics(self, filepath: str) -> None:
        doc = load_lyrics_for_track(filepath) if filepath else None
        self.lyrics_panel.set_lyrics(doc)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            local_paths = [
                url.toLocalFile()
                for url in event.mimeData().urls()
                if url.isLocalFile() and url.toLocalFile()
            ]
            if local_paths:
                self._on_paths_dropped(local_paths)
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def _on_paths_dropped(self, paths: list[str]) -> int:
        audio_files = collect_audio_files_from_paths(paths)
        if not audio_files:
            return 0
        self.append_tracks(audio_files)
        return len(audio_files)

    def _on_load_playlist_clicked(self) -> None:
        start_dir = os.path.dirname(self._current_filepath) if self._current_filepath else ""
        filepath, _ = QFileDialog.getOpenFileName(
            self,
            tr("Load Playlist"),
            start_dir,
            tr("Playlists (*.m3u *.m3u8)"),
        )
        if filepath:
            self.load_playlist_file(filepath)

    def _on_save_playlist_clicked(self) -> None:
        start_dir = os.path.dirname(self._current_filepath) if self._current_filepath else ""
        default_path = os.path.join(start_dir, "playlist.m3u8") if start_dir else "playlist.m3u8"
        filepath, _ = QFileDialog.getSaveFileName(
            self,
            tr("Save Playlist"),
            default_path,
            tr("M3U8 Playlist (*.m3u8);;M3U Playlist (*.m3u)"),
        )
        if filepath:
            if not filepath.lower().endswith((".m3u8", ".m3u")):
                filepath += ".m3u8"
            self.save_playlist_file(filepath)

    def load_playlist_file(self, filepath: str, *, replace: bool = False) -> int:
        """Import tracks from an ``.m3u`` or ``.m3u8`` playlist file. Returns count of tracks loaded."""
        entries = parse_m3u(filepath)
        if not entries:
            return 0
        paths = [entry.path for entry in entries if entry.path]
        if not paths:
            return 0
        if replace:
            self.filepaths = list(paths)
            self.current_index = 0
            self._populate_playlist_items()
            self.play_track(0)
            return len(paths)
        self.append_tracks(paths)
        return len(paths)

    def save_playlist_file(self, filepath: str) -> bool:
        """Export the current playlist to an ``.m3u8`` file."""
        if not filepath or not self.filepaths:
            return False
        entries: list[PlaylistEntry] = []
        for path in self.filepaths:
            title = self.display_title(path) or os.path.splitext(os.path.basename(path))[0]
            entries.append(PlaylistEntry(path=path, title=title, duration_sec=-1))
        try:
            write_m3u8(filepath, entries)
            return True
        except OSError as exc:
            _log.warning("Failed to save playlist to %s: %s", filepath, exc)
            return False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def append_tracks(self, paths: list[str]) -> None:
        """Queue *paths* after the current playlist without interrupting playback.

        Tracks already in the playlist are not duplicated. When nothing is
        playing, the first newly queued (or re-requested) track starts.
        """
        requested: list[str] = []
        for path in paths:
            if path and path not in requested:
                requested.append(path)
        if not requested:
            return

        new_tracks = [p for p in requested if p not in self.filepaths]
        if new_tracks:
            self.filepaths.extend(new_tracks)
            self._populate_playlist_items()
            self.playlist_widget.setCurrentRow(self.current_index)
            if any(_is_regular_file(p) for p in new_tracks):
                self._schedule_metadata_extraction()

        idle = self.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState
        if idle:
            self.play_track(self.filepaths.index(requested[0]))
        else:
            first = self.filepaths.index(requested[0])
            item = self.playlist_widget.item(first)
            if item is not None:
                self.playlist_widget.scrollToItem(item)

    def prepend_and_play(self, paths: list[str]) -> None:
        """Insert or move *paths* to the top of the playlist and play the first immediately.

        Duplicate entries in *paths* or already in the playlist are deduplicated
        while preserving the order of *paths*. Existing tracks shift down.
        """
        requested: list[str] = []
        requested_set: set[str] = set()
        for path in paths:
            if path and path not in requested_set:
                requested.append(path)
                requested_set.add(path)
        if not requested:
            return

        remaining = [p for p in self.filepaths if p not in requested_set]
        self.filepaths = requested + remaining
        self._populate_playlist_items()

        first_cached = requested[0] in self._metadata_cache
        self.play_track(0)
        self.playlist_widget.scrollToTop()
        if first_cached and any(
            p not in self._metadata_cache and _is_regular_file(p) for p in requested[1:]
        ):
            self._schedule_metadata_extraction()

    def play_track(self, index: int) -> None:
        if 0 <= index < len(self.filepaths):
            self.current_index = index
            self.playlist_widget.setCurrentRow(index)

            filepath = self.filepaths[index]
            self._current_filepath = filepath
            self.visualizer.set_track(filepath)
            self._load_track_lyrics(filepath)

            cached = self._metadata_cache.get(filepath)
            if cached is not None:
                self._apply_current_track_metadata(cached)
            else:
                self._render_current_track_labels((os.path.basename(filepath), None, None, None))
                self._set_default_cover()
                self._schedule_metadata_extraction(priority_path=filepath)

            self.error_label.hide()
            self.player.stop()
            if _is_regular_file(filepath):
                self.player.setSource(QUrl.fromLocalFile(filepath))
                self.player.setPlaybackRate(PLAYBACK_RATES[self._rate_index])
                self.player.play()
            else:
                self.error_label.setText(safe_tr("Cannot play “%s”: %s",
                                                 os.path.basename(filepath), tr("File not found")))
                self.error_label.show()
            self.track_changed.emit(filepath)

    def _set_default_cover(self) -> None:
        self._has_cover_art = False
        self.cover_label.clear()
        self.cover_label.setText("🎵")
        font = QFont()
        font.setPointSize(100)
        self.cover_label.setFont(font)
        self._apply_theme()

    def play_next(self) -> None:
        if not self.filepaths:
            return
        if self.shuffle and len(self.filepaths) > 1:
            choices = [i for i in range(len(self.filepaths)) if i != self.current_index]
            self.play_track(random.choice(choices))
            return
        self.play_track((self.current_index + 1) % len(self.filepaths))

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
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self._apply_button_icon(self.play_btn, "pause" if playing else "play")
        label = tr("Pause") if playing else tr("Play")
        self.play_btn.setAccessibleName(label)
        self.visualizer.set_playing(playing)

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status != QMediaPlayer.MediaStatus.EndOfMedia:
            return
        if self.repeat_mode == REPEAT_ONE:
            self.player.setPosition(0)
            self.player.play()
        elif self.repeat_mode == REPEAT_ALL or self.shuffle:
            self.play_next()
        elif self.current_index + 1 < len(self.filepaths):
            self.play_track(self.current_index + 1)

    def _on_position_changed(self, position: int) -> None:
        self.visualizer.set_progress(position, self.player.duration())
        self.lyrics_panel.update_position(position)
        if self.progress_slider.isSliderDown():
            return  # The user is dragging; don't yank the handle back.
        self.progress_slider.setValue(position)
        self.time_current_label.setText(self._format_time(position))

    def _on_duration_changed(self, duration: int) -> None:
        self.progress_slider.setMaximum(duration)
        self.time_total_label.setText(self._format_time(duration))
        self.visualizer.set_progress(self.player.position(), duration)

    def _format_time(self, ms: int) -> str:
        return format_time_ms(ms)

    def _on_background_clicked(self) -> None:
        self.hide()
        self.background_requested.emit()

    def retranslate_ui(self, lang: str | None = None) -> None:
        """Update translated text when application language changes."""
        self.setWindowTitle(tr("Audio Player"))
        self.background_btn.setText(tr("Background"))
        self.background_btn.setToolTip(tr("Play in background (Esc)"))
        self.lyrics_btn.setText(tr("Lyrics"))
        self.lyrics_btn.setToolTip(tr("Toggle Lyrics Panel"))
        self.load_playlist_btn.setText(tr("Load Playlist..."))
        self.load_playlist_btn.setToolTip(tr("Import tracks from M3U / M3U8 playlist"))
        self.save_playlist_btn.setText(tr("Save Playlist..."))
        self.save_playlist_btn.setToolTip(tr("Export current playlist to M3U8"))
        self.lyrics_panel.retranslate_ui()
        for button, tip in (
            (self.prev_btn, tr("Previous Track")),
            (self.play_btn, tr("Play / Pause (Space)")),
            (self.next_btn, tr("Next Track")),
            (self.shuffle_btn, tr("Shuffle")),
            (self.mute_btn, tr("Mute / Unmute (M)")),
            (self.speed_btn, tr("Playback Speed")),
        ):
            button.setToolTip(tip)
            button.setAccessibleName(tip)
        self.volume_slider.setToolTip(tr("Volume (↑ / ↓)"))
        self._sync_repeat_button()

        if self._current_filepath is None:
            self.track_name_label.setText(tr("No track selected"))
            self.artist_album_label.setText("")
        else:
            meta = self._metadata_cache.get(self._current_filepath) or (
                os.path.basename(self._current_filepath),
                None,
                None,
                None,
            )
            self._render_current_track_labels(meta)

        for i in range(self.playlist_widget.count()):
            item = self.playlist_widget.item(i)
            if item is not None:
                path = item.data(Qt.ItemDataRole.UserRole)
                if path:
                    item.setText(self._format_playlist_item_text(path))

    def cleanup(self) -> None:
        """Release audio, worker thread, theme, and i18n resources cleanly."""
        self._cleaning_up = True
        self._retire_metadata_worker()
        if hasattr(self, "visualizer") and (shiboken6 is None or shiboken6.isValid(self.visualizer)):
            self.visualizer.cleanup()
        if getattr(self, "_theme_connected", False):
            try:
                ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
            except (RuntimeError, TypeError):
                pass
            self._theme_connected = False
        if hasattr(self, "_unsubscribe_i18n") and callable(self._unsubscribe_i18n):
            try:
                self._unsubscribe_i18n()
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                _log.debug("Failed to unsubscribe i18n listener: %s", exc)
            self._unsubscribe_i18n = None
        player = getattr(self, "player", None)
        if not self._player_released and player is not None and (shiboken6 is None or shiboken6.isValid(player)):
            self._player_released = True
            try:
                player.stop()
                # Clear source before detaching output so FFmpeg audio thread shuts down cleanly.
                player.setSource(QUrl())
                player.setAudioOutput(None)
            except RuntimeError:
                pass
        self._metadata_cache.clear()
        cover_label = getattr(self, "cover_label", None)
        if cover_label is not None and (shiboken6 is None or shiboken6.isValid(cover_label)):
            cover_label.setPixmap(QPixmap())
        playlist_widget = getattr(self, "playlist_widget", None)
        if playlist_widget is not None and (shiboken6 is None or shiboken6.isValid(playlist_widget)):
            playlist_widget.clear()
        lyrics_panel = getattr(self, "lyrics_panel", None)
        if lyrics_panel is not None and (shiboken6 is None or shiboken6.isValid(lyrics_panel)):
            lyrics_panel.set_lyrics(None)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DeferredDelete:
            self.cleanup()
        return super().event(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.cleanup()
        super().closeEvent(event)

    def reject(self) -> None:
        """Esc keeps the music going: playing → hide to the background mini-bar."""
        if (not self._cleaning_up and self.isVisible()
                and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState):
            self._on_background_clicked()
            return
        self.cleanup()
        super().reject()
