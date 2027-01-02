"""Loudness curve of an audio file, calculated in the background, and the bar that shows it."""
from __future__ import annotations

import math
import os
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QEventLoop, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtMultimedia import QAudioBuffer, QAudioDecoder, QAudioFormat
from PySide6.QtWidgets import QSizePolicy, QWidget

from .panel_job import JobContext
from .viewer_palette import viewer_palette

#: One peak is taken for every stretch of this many seconds, then they are reduced to BARS.
_STRETCH = 0.05
BARS = 600
#: About this many samples per second are looked at; enough for the shape of the curve.
_LOOKED_AT = 8000
#: The decoder is given up if nothing comes for this long.
_PATIENCE = 8.0
_PARTIAL_INTERVAL = 0.4
#: Longer recordings get no curve: decoding would take too long for an ornament.
MAX_DURATION = 6 * 3600

_FORMATS = {
    QAudioFormat.SampleFormat.UInt8: ("B", 128, 128),
    QAudioFormat.SampleFormat.Int16: ("h", 0, 1 << 15),
    QAudioFormat.SampleFormat.Int32: ("i", 0, 1 << 31),
    QAudioFormat.SampleFormat.Float: ("f", 0, 1),
}


@dataclass(frozen=True)
class Waveform:
    """Peaks from 0 to 1, for the first *done* part of the file."""

    peaks: tuple[float, ...]
    done: float = 1.0


_cache: OrderedDict[tuple[str, int, int], Waveform] = OrderedDict()
_CACHED = 32


def _cache_key(path: str) -> tuple[str, int, int]:
    status = os.stat(path)
    return path, status.st_mtime_ns, status.st_size


def cached_waveform(path: str) -> Optional[Waveform]:
    try:
        return _cache.get(_cache_key(path))
    except OSError:  # the file is gone, so nothing is cached for it
        return None


def _reduce(peaks: list[float], bars: int) -> tuple[float, ...]:
    """At most *bars* values that fill the height."""
    if not peaks:
        return ()
    bars = max(1, min(bars, len(peaks)))
    loudest = max(peaks) or 1.0
    return tuple(
        max(peaks[index * len(peaks) // bars:max(index * len(peaks) // bars + 1, (index + 1) * len(peaks) // bars)])
        / loudest for index in range(bars))


class _PeakMeter:
    """Collects one peak for each stretch of time."""

    def __init__(self) -> None:
        self.peaks: list[float] = []
        self._current = 0.0
        self._seen = 0  # samples of the current stretch so far

    def add(self, buffer: QAudioBuffer) -> None:
        form = buffer.format()
        code, middle, scale = _FORMATS.get(form.sampleFormat(), ("", 0, 1))
        rate, channels = form.sampleRate(), form.channelCount()
        if not code or rate <= 0 or channels <= 0:
            return
        samples = memoryview(buffer.constData()).cast("B").cast(code)
        step = max(1, rate * channels // _LOOKED_AT)
        if channels > 1 and step % channels == 0:
            step += 1  # Look at all channels in turn.
        stretch = max(1, int(rate * channels * _STRETCH))
        start = 0
        while start < len(samples):
            part = samples[start:start + max(1, stretch - self._seen)]
            start += len(part)
            seen = part[::step].tolist()
            peak = max(max(seen) - middle, middle - min(seen)) / scale
            if math.isfinite(peak):
                self._current = max(self._current, peak)
            self._seen += len(part)
            if self._seen >= stretch:
                self.peaks.append(self._current)
                self._current, self._seen = 0.0, 0


def read_waveform(path: str, ctx: JobContext) -> Waveform:
    """Decode *path* on a worker thread. Parts are published while the rest is being read."""
    key = _cache_key(path)
    known = _cache.get(key)
    if known is not None:
        return known
    meter = _PeakMeter()
    decoder, loop = QAudioDecoder(), QEventLoop()
    complete: list[bool] = []
    try:
        decoder.setSource(QUrl.fromLocalFile(path))
        decoder.finished.connect(lambda: complete.append(True), Qt.ConnectionType.DirectConnection)
        decoder.start()
        heard = told = time.monotonic()
        while True:
            ctx.check()
            loop.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 10)
            now = time.monotonic()
            received = 0
            while received < 64 and decoder.bufferAvailable():
                meter.add(decoder.read())
                received += 1
            if received:
                heard = now
            elif complete or decoder.error() != QAudioDecoder.Error.NoError or now - heard > _PATIENCE:
                break
            else:
                time.sleep(0.002)
            length = decoder.duration() / 1000
            if length > MAX_DURATION:
                return Waveform(())
            if now - told > _PARTIAL_INTERVAL and length > 0 and meter.peaks:
                told = now
                done = min(1.0, len(meter.peaks) * _STRETCH / length)
                ctx.publish(Waveform(_reduce(meter.peaks, max(1, int(BARS * done))), done))
    finally:
        decoder.stop()
    result = Waveform(_reduce(meter.peaks, BARS))
    if complete:
        _cache[key] = result
        while len(_cache) > _CACHED:
            _cache.popitem(last=False)
    return result


class WaveformBar(QWidget):
    """Draws a :class:`Waveform` with the played part in the accent colour. A click seeks."""

    seek_requested = Signal(float)  # 0 to 1

    _BAR = 3  # pixels, including a gap of one

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._waveform = Waveform(())
        self._position = 0.0
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide()

    def sizeHint(self) -> QSize:
        return QSize(300, 64)

    @property
    def waveform(self) -> Waveform:
        return self._waveform

    def set_waveform(self, waveform: Waveform) -> None:
        self._waveform = waveform
        self.setVisible(bool(waveform.peaks))
        self.update()

    def set_position(self, position: float) -> None:
        position = max(0.0, min(1.0, position))
        if int(position * self.width()) != int(self._position * self.width()):
            self.update()
        self._position = position

    def paintEvent(self, event: QPaintEvent) -> None:
        peaks, done = self._waveform.peaks, self._waveform.done
        if not peaks or self.width() < self._BAR:
            return
        palette = viewer_palette()
        played, ahead = QColor(palette.accent), QColor(palette.secondary_fg)
        ahead.setAlphaF(0.55)
        painter = QPainter(self)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bars = self.width() // self._BAR
        drawn = max(1, round(bars * done))
        for bar in range(drawn):
            first = bar * len(peaks) // drawn
            peak = max(peaks[first:max(first + 1, (bar + 1) * len(peaks) // drawn)])
            height = max(2.0, peak * (self.height() - 4))
            painter.setBrush(played if (bar + 0.5) / bars <= self._position else ahead)
            painter.drawRoundedRect(
                QRectF(bar * self._BAR, (self.height() - height) / 2, self._BAR - 1, height), 1, 1)
        painter.end()

    def _seek(self, event: QMouseEvent) -> None:
        self.seek_requested.emit(max(0.0, min(1.0, event.position().x() / max(1, self.width()))))
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._seek(event)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._seek(event)
        else:
            super().mouseMoveEvent(event)
