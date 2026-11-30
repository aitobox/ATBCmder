from __future__ import annotations

import logging
import os
import stat
import warnings

from PySide6.QtCore import QEvent, QModelIndex, QThread, QUrl, Qt, Signal
from PySide6.QtGui import QCloseEvent, QFont, QKeySequence, QPixmap, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import on_language_changed, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import insets, space
from atbcmder.utils.qt_utils import retire_cancelled_thread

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


class JumpSlider(QSlider):
    def mousePressEvent(self, ev) -> None:
        super().mousePressEvent(ev)
        if ev.button() == Qt.MouseButton.LeftButton and self.width() > 0:
            val = self.minimum() + ((self.maximum() - self.minimum()) * ev.position().x()) / self.width()
            self.setValue(int(val))
            self.sliderMoved.emit(self.value())


class AudioPlayerDialog(QDialog):
    background_requested = Signal()
    track_changed = Signal(str)

    def __init__(self, filepaths: list[str], current_index: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.filepaths: list[str] = list(filepaths)
        self.current_index: int = current_index
        self._metadata_cache: dict[str, RawAudioMetadata] = {}
        self._metadata_worker: _AudioMetadataWorker | None = None
        self._current_filepath: str | None = None
        self._has_cover_art: bool = False
        self._cleaning_up: bool = False
        self._theme_connected: bool = False

        self.setWindowTitle(tr("Audio Player"))
        self.resize(800, 500)
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

        self.setObjectName("AudioPlayerDialog")

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(*insets("window"))
        main_layout.setSpacing(space("window"))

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
        self._populate_playlist_items()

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

        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True
        self._apply_theme()

        self.play_track(self.current_index)
        if not (0 <= self.current_index < len(self.filepaths)) and self.filepaths:
            self._schedule_metadata_extraction()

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
                pixmap = pixmap.scaled(
                    250,
                    250,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._has_cover_art = True
                self.cover_label.setText("")
                self.cover_label.setPixmap(pixmap)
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

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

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

        self._populate_playlist_items()
        self.play_track(0)

    def play_track(self, index: int) -> None:
        if 0 <= index < len(self.filepaths):
            self.current_index = index
            self.playlist_widget.setCurrentRow(index)

            filepath = self.filepaths[index]
            self._current_filepath = filepath

            cached = self._metadata_cache.get(filepath)
            if cached is not None:
                self._apply_current_track_metadata(cached)
            else:
                self._render_current_track_labels((os.path.basename(filepath), None, None, None))
                self._set_default_cover()
                self._schedule_metadata_extraction(priority_path=filepath)

            self.player.stop()
            if _is_regular_file(filepath):
                self.player.setSource(QUrl.fromLocalFile(filepath))
                self.player.play()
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

    def retranslate_ui(self, lang: str | None = None) -> None:
        """Update translated text when application language changes."""
        self.setWindowTitle(tr("Audio Player"))
        self.background_btn.setText(tr("Background"))
        self.background_btn.setToolTip(tr("Play in background"))
        self.prev_btn.setToolTip(tr("Previous Track"))
        self.play_btn.setToolTip(tr("Play / Pause"))
        self.next_btn.setToolTip(tr("Next Track"))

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
        if player is not None and (shiboken6 is None or shiboken6.isValid(player)):
            try:
                player.stop()
                player.setAudioOutput(None)
            except RuntimeError:
                pass

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DeferredDelete:
            self.cleanup()
        return super().event(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.cleanup()
        super().closeEvent(event)

    def reject(self) -> None:
        self.cleanup()
        super().reject()
