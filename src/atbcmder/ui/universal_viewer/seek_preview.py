"""Small picture of the video above the progress bar, for the place the mouse points at.

A second, silent player delivers the frames, so this works wherever videos play. It is
created when it is first needed and closed again after a while.
"""
from __future__ import annotations

from collections import OrderedDict
from typing import Optional

from PySide6.QtCore import QObject, QPoint, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtMultimedia import QMediaPlayer, QVideoFrame, QVideoSink
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from atbcmder.core.theme_metrics import font_px, insets, space
from .video_frames import VideoFrameConverter
from .video_osd_overlay import OSD_BACKGROUND, OSD_ICON_COLOR

PICTURE_WIDTH = 200
#: The film is divided into this many places with a picture of their own.
_PLACES = 150
_MIN_STEP_MS = 1000
_CACHED = 200
#: A frame further away than this belongs to an earlier request.
_TOLERANCE_MS = 1500
_TIMEOUT_MS = 2000
_IDLE_MS = 15_000


class SeekThumbnails(QObject):
    """Delivers pictures of a video, one after the other; only the latest request counts."""

    ready = Signal(int, QImage)  # position as rounded by :meth:`place`, picture

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._path = ""
        self._duration = 0
        self._pictures: OrderedDict[int, QImage] = OrderedDict()
        self._wanted = -1
        self._loading = -1
        self._player: Optional[QMediaPlayer] = None
        self._sink: Optional[QVideoSink] = None
        self._converter: Optional[VideoFrameConverter] = None
        self._timeout = QTimer(self, singleShot=True, interval=_TIMEOUT_MS)
        self._timeout.timeout.connect(self._give_up)
        self._idle = QTimer(self, singleShot=True, interval=_IDLE_MS)
        self._idle.timeout.connect(self._close_player)

    @property
    def has_player(self) -> bool:
        return self._player is not None

    def open(self, path: str) -> None:
        """Forget everything about the previous file. Nothing is read yet."""
        self.close()
        self._path = path

    def close(self) -> None:
        self._close_player()
        self._path, self._duration = "", 0
        self._pictures.clear()

    def place(self, position_ms: int, duration_ms: int) -> int:
        step = max(_MIN_STEP_MS, duration_ms // _PLACES)
        return position_ms // step * step

    def request(self, position_ms: int, duration_ms: int) -> Optional[QImage]:
        """The picture if it is known, else ``None``, and :attr:`ready` follows."""
        place = self.place(position_ms, duration_ms)
        known = self._pictures.get(place)
        self._wanted = -1 if known is not None else place
        if known is None and self._path and self._loading < 0:
            self._load(place)
        return known

    def _load(self, place: int) -> None:
        self._loading = place
        self._timeout.start()
        self._idle.start()
        if self._player is None:
            self._converter = VideoFrameConverter()
            self._converter.frame_ready.connect(self._store)
            self._converter.start()
            self._sink = QVideoSink(self)
            self._sink.videoFrameChanged.connect(self._on_frame)
            player = self._player = QMediaPlayer(self)
            player.setVideoSink(self._sink)
            player.mediaStatusChanged.connect(self._on_status)
            player.setSource(QUrl.fromLocalFile(self._path))
            player.pause()
        elif self._player.mediaStatus() not in (
                QMediaPlayer.MediaStatus.NoMedia, QMediaPlayer.MediaStatus.LoadingMedia):
            self._player.setPosition(place)

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.LoadedMedia and self._loading >= 0 and self._player is not None:
            self._player.setPosition(self._loading)

    def _on_frame(self, frame: QVideoFrame) -> None:
        if self._loading < 0 or self._converter is None or not frame.isValid():
            return
        start = frame.startTime()  # microseconds, negative if unknown
        if start < 0 or abs(start // 1000 - self._loading) <= _TOLERANCE_MS:
            self._converter.submit(frame)

    def _give_up(self) -> None:
        self._store(QImage())

    def _store(self, picture: QImage) -> None:
        """Keep the picture of the place being loaded; an empty one means there is none."""
        place, self._loading = self._loading, -1
        self._timeout.stop()
        if place < 0:
            return
        if picture.width() > 4 * PICTURE_WIDTH:
            picture = picture.scaledToWidth(2 * PICTURE_WIDTH, Qt.TransformationMode.FastTransformation)
        if picture.height() > picture.width():
            picture = picture.scaledToHeight(PICTURE_WIDTH, Qt.TransformationMode.SmoothTransformation)
        elif not picture.isNull():
            picture = picture.scaledToWidth(PICTURE_WIDTH, Qt.TransformationMode.SmoothTransformation)
        self._pictures[place] = picture
        while len(self._pictures) > _CACHED:
            self._pictures.popitem(last=False)
        self.ready.emit(place, picture)
        if self._wanted >= 0 and self._wanted not in self._pictures:
            self._load(self._wanted)

    def _close_player(self) -> None:
        self._timeout.stop()
        self._idle.stop()
        self._wanted = self._loading = -1
        player, sink, converter = self._player, self._sink, self._converter
        self._player = self._sink = self._converter = None
        if player is not None:
            player.stop()
            player.setSource(QUrl())
            player.setVideoSink(None)
            player.deleteLater()
        if sink is not None:
            sink.deleteLater()
        if converter is not None:
            converter.stop_worker()
            converter.deleteLater()


class SeekPreview(QFrame):
    """Picture, time and chapter, floating above the progress bar."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("SeekPreview")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            f"QFrame#SeekPreview {{ background-color: {OSD_BACKGROUND}; border-radius: 8px; }}"
            f"QLabel {{ color: {OSD_ICON_COLOR}; font-size: {font_px('footnote')}px; background: transparent; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("xs", "xs"))
        layout.setSpacing(space("xs"))
        self.picture = QLabel(self)
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text = QLabel(self)
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.picture)
        layout.addWidget(self.text)
        self.hide()

    def show_picture(self, picture: Optional[QImage]) -> None:
        """Show *picture*; with ``None`` the last one stays until the new one is there."""
        if picture is None:
            return
        self.picture.setPixmap(QPixmap.fromImage(picture))
        self.picture.setVisible(not picture.isNull())

    def show_at(self, tip: QPoint, text: str) -> None:
        """Place the frame so that the middle of its lower edge is at *tip* in the parent."""
        metrics = self.text.fontMetrics()
        self.text.setText(metrics.elidedText(text, Qt.TextElideMode.ElideRight, PICTURE_WIDTH))
        self.adjustSize()
        left = max(0, min(tip.x() - self.width() // 2, self.parentWidget().width() - self.width()))
        self.move(left, max(0, tip.y() - self.height()))
        self.show()
        self.raise_()

    def clear(self) -> None:
        self.hide()
        self.picture.setPixmap(QPixmap())
        self.picture.hide()
