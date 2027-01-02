"""Still image and facts of a media file, shown by Quick View until Play is pressed.

Moving the cursor through a folder of videos must not start a player for each file,
so :func:`read_poster` gathers everything from headers, tags and a single extracted
frame on a worker thread.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QKeyEvent, QPixmap, QResizeEvent
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from atbcmder.core.i18n import tr
from atbcmder.core.media_tags import file_format_name, read_media_tags
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.core.video_header import read_video_info
from .iwork_quicklook import cleanup_temp_dir, is_qlmanage_available, run_qlmanage_preview
from .video_osd_overlay import format_time_ms

_log = logging.getLogger(__name__)

#: Longest side of an extracted video frame.
FRAME_SIZE = 960
FRAME_TIMEOUT = 6.0  # seconds


@dataclass(frozen=True)
class MediaPoster:
    """What the poster page shows; *image* may arrive later than the rest."""

    title: str
    subtitle: str = ""
    details: str = ""
    image: Optional[QImage] = None


def _format_bitrate(bits_per_second: float) -> str:
    if bits_per_second >= 1_000_000:
        return f"{bits_per_second / 1_000_000:.1f} Mbps"
    return f"{int(bits_per_second) // 1000} kbps" if bits_per_second >= 1000 else ""


def _video_frame(filepath: str, duration: float) -> Optional[QImage]:
    """An early frame of the video, through ffmpeg or macOS QuickLook."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        command = [
            ffmpeg, "-v", "error", "-nostdin",
            # A playlist disguised as a video must not make ffmpeg open URLs.
            "-protocol_whitelist", "file",
            "-ss", f"{min(1.0, duration / 10):.2f}", "-i", filepath,
            "-frames:v", "1", "-an", "-sn",
            "-vf", f"scale='min({FRAME_SIZE},iw)':-2",
            "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "-",
        ]
        try:
            result = subprocess.run(
                command, stdin=subprocess.DEVNULL, capture_output=True, timeout=FRAME_TIMEOUT, check=False)
            image = QImage.fromData(result.stdout)
            if not image.isNull():
                return image
        except (OSError, subprocess.SubprocessError) as exc:  # Quick Look is tried next
            _log.debug("ffmpeg could not read a frame of %s: %s", filepath, exc)
    if is_qlmanage_available():
        path, temp_dir, error = run_qlmanage_preview(filepath, size=FRAME_SIZE, timeout=FRAME_TIMEOUT)
        try:
            image = QImage(path) if path else QImage()
            if not image.isNull():
                return image
            _log.debug("QuickLook has no still of %s: %s", filepath, error)
        finally:
            cleanup_temp_dir(temp_dir)
    return None


def read_poster(filepath: str, *, is_video: bool, publish: Callable[[MediaPoster], None]) -> MediaPoster:
    """Collect the poster of *filepath*; *publish* gets the text before a frame is extracted."""
    tags = read_media_tags(filepath)
    duration = tags.duration
    parts: list[str] = []
    if is_video:
        info = read_video_info(filepath)
        duration = info.duration or duration
        codec = info.codec or file_format_name(filepath)
        size = f"{info.width} × {info.height}" if info.width and info.height else ""
        try:
            bitrate = os.path.getsize(filepath) * 8 / duration if duration > 0 else 0
        except OSError:  # Removed meanwhile; the rest is still worth showing.
            bitrate = 0
        parts += [codec or "", size, _format_bitrate(bitrate)]
    else:
        parts += [file_format_name(filepath) or "", *tags.technical_parts()]
    if duration > 0:
        parts.insert(0, format_time_ms(int(duration * 1000)))
    subtitle = " — ".join(part for part in (tags.artist, tags.album_line()) if part)
    cover = QImage.fromData(tags.cover) if tags.cover else QImage()
    poster = MediaPoster(
        title=tags.title or os.path.basename(filepath),
        subtitle=subtitle,
        details="  •  ".join(part for part in parts if part),
        image=None if cover.isNull() else cover,
    )
    if poster.image is not None or not is_video:
        return poster
    publish(poster)
    frame = _video_frame(filepath, duration)
    return MediaPoster(poster.title, poster.subtitle, poster.details, frame)


class MediaPosterWidget(QWidget):
    """Poster page with a Play button; Space plays as well."""

    play_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("MediaPoster")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._pixmap = QPixmap()
        self._is_video = True

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("sm"))
        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumSize(1, 1)
        self.title_label = self._text_label(f"font-size: {font_px('title3')}px; font-weight: 600;")
        self.subtitle_label = self._text_label()
        self.details_label = self._text_label()
        self.play_button = QPushButton(self)
        self.play_button.clicked.connect(self.play_requested)
        layout.addWidget(self.image_label, 1)
        for label in (self.title_label, self.subtitle_label, self.details_label):
            layout.addWidget(label)
        layout.addWidget(self.play_button, 0, Qt.AlignmentFlag.AlignCenter)
        self.retranslate_ui()

    def _text_label(self, style: str = "") -> QLabel:
        label = QLabel(self)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setStyleSheet(style)
        return label

    def show_placeholder(self, filepath: str, *, is_video: bool) -> None:
        """Name the file at once, before anything has been read from it."""
        self._is_video = is_video
        self.show_poster(MediaPoster(os.path.basename(filepath)))

    def show_poster(self, poster: MediaPoster) -> None:
        self.title_label.setText(poster.title)
        self.subtitle_label.setText(poster.subtitle)
        self.subtitle_label.setVisible(bool(poster.subtitle))
        self.details_label.setText(poster.details)
        self._pixmap = QPixmap.fromImage(poster.image) if poster.image is not None else QPixmap()
        self._show_image()

    def clear(self) -> None:
        self.show_poster(MediaPoster(""))

    def _show_image(self) -> None:
        if self._pixmap.isNull():
            self.image_label.setText("🎬" if self._is_video else "🎵")
            return
        ratio = self.devicePixelRatioF()
        bounds = self.image_label.size() * ratio
        scaled = self._pixmap.scaled(
            bounds.boundedTo(self._pixmap.size()), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        self.image_label.setPixmap(scaled)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if not self._pixmap.isNull():
            self._show_image()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_K):
            self.play_requested.emit()
            return
        super().keyPressEvent(event)

    def retranslate_ui(self) -> None:
        self.play_button.setText(tr("Play"))
