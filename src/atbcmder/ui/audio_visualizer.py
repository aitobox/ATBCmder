"""AudioVisualizerWidget — Lightweight waveform envelope & spectrum bar visualizer."""
from __future__ import annotations

import logging
import math
import os
import struct
import threading
import wave
from typing import Optional

from PySide6.QtCore import QObject, QRectF, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from atbcmder.core.theme_manager import ThemeManager

logger = logging.getLogger(__name__)

DEFAULT_BAR_COUNT: int = 44
_MAX_WAV_PROBE_BYTES: int = 128 * 1024 * 1024  # 128 MiB cap


def extract_wav_envelope(
    filepath: str,
    num_bars: int = DEFAULT_BAR_COUNT,
    *,
    cancel_check=None,
) -> Optional[list[float]]:
    """Decode a normalized ``[0.0..1.0]`` waveform peak envelope from a PCM WAV file.

    Returns ``None`` for non-WAV, compressed WAV, unreadable, or oversized files.
    """
    if not filepath or os.path.splitext(filepath)[1].lower() != ".wav":
        return None
    try:
        if not os.path.isfile(filepath) or os.path.getsize(filepath) > _MAX_WAV_PROBE_BYTES:
            return None
        with wave.open(filepath, "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            n_frames = wf.getnframes()
            if n_channels <= 0 or n_frames <= 0 or sampwidth not in (1, 2, 3, 4):
                return None

            bars = max(8, int(num_bars))
            frames_per_bar = max(1, n_frames // bars)
            peaks: list[float] = []
            max_amp = float(128 if sampwidth == 1 else (1 << (8 * sampwidth - 1)))

            for _ in range(bars):
                if cancel_check and cancel_check():
                    return None
                raw = wf.readframes(frames_per_bar)
                if not raw:
                    peaks.append(0.0)
                    continue

                frame_size = sampwidth * n_channels
                total_frames = len(raw) // frame_size
                if total_frames <= 0:
                    peaks.append(0.0)
                    continue
                # Stride-sample up to ~256 frames per bucket so large WAVs stay fast
                step = max(1, total_frames // 256)
                peak = 0
                for idx in range(0, total_frames, step):
                    offset = idx * frame_size
                    if sampwidth == 1:
                        sample = abs(raw[offset] - 128)
                    elif sampwidth == 2:
                        sample = abs(struct.unpack_from("<h", raw, offset)[0])
                    elif sampwidth == 3:
                        b0, b1, b2 = raw[offset], raw[offset + 1], raw[offset + 2]
                        val = b0 | (b1 << 8) | (b2 << 16)
                        if val & 0x800000:
                            val -= 0x1000000
                        sample = abs(val)
                    else:
                        sample = abs(struct.unpack_from("<i", raw, offset)[0])
                    if sample > peak:
                        peak = sample
                peaks.append(min(1.0, peak / max_amp))

            hi = max(peaks, default=0.0)
            if hi > 0.0:
                peaks = [min(1.0, p / hi) for p in peaks]
            return peaks
    except Exception as exc:
        logger.debug("WAV envelope probe skipped for %s: %s", filepath, exc)
        return None


class _EnvelopeSignals(QObject):
    ready = Signal(int, str, object)  # (generation, filepath, list[float] | None)


class _EnvelopeRunnable(QRunnable):
    def __init__(self, filepath: str, generation: int, cancel: threading.Event, num_bars: int) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _EnvelopeSignals()
        self._filepath = filepath
        self._generation = generation
        self._cancel = cancel
        self._num_bars = num_bars

    def run(self) -> None:
        if self._cancel.is_set():
            return
        env = extract_wav_envelope(self._filepath, self._num_bars, cancel_check=self._cancel.is_set)
        if self._cancel.is_set():
            return
        try:
            self.signals.ready.emit(self._generation, self._filepath, env)
        except RuntimeError:
            pass


class AudioVisualizerWidget(QWidget):
    """Compact waveform envelope / animated spectrum bar visualizer for AudioPlayerDialog."""

    def __init__(self, parent: Optional[QWidget] = None, *, bar_count: int = DEFAULT_BAR_COUNT) -> None:
        super().__init__(parent)
        self._bar_count: int = max(12, int(bar_count))
        self._waveform: Optional[list[float]] = None
        self._levels: list[float] = [0.12] * self._bar_count
        self._playing: bool = False
        self._position_ms: int = 0
        self._duration_ms: int = 0
        self._phase: float = 0.0
        self._track_seed: float = 0.0
        self._filepath: str = ""

        self._probe_gen: int = 0
        self._probe_cancel: Optional[threading.Event] = None

        self.setFixedHeight(62)
        self.setMinimumWidth(220)

        self._timer = QTimer(self)
        self._timer.setInterval(45)  # ~22 fps gentle animation when playing
        self._timer.timeout.connect(self._tick)

        self._accent_color = QColor("#0A84FF")
        self._muted_color = QColor("#8E8E93")
        self._bg_color = QColor(128, 128, 128, 22)
        self.apply_theme()

    @property
    def has_waveform(self) -> bool:
        return self._waveform is not None and len(self._waveform) > 0

    @property
    def bar_levels(self) -> list[float]:
        return list(self._levels)

    def _cancel_probe(self) -> None:
        self._probe_gen += 1
        if self._probe_cancel is not None:
            self._probe_cancel.set()
            self._probe_cancel = None

    def set_track(self, filepath: str) -> None:
        """Reset visualizer state for *filepath* and kick off async WAV waveform extraction if applicable."""
        self._cancel_probe()
        self._filepath = filepath or ""
        self._waveform = None
        self._position_ms = 0
        self._duration_ms = 0
        self._phase = 0.0
        self._track_seed = float(sum(ord(ch) for ch in os.path.basename(self._filepath)) % 97) * 0.13
        self._levels = [0.12] * self._bar_count
        self.update()

        if self._filepath and os.path.splitext(self._filepath)[1].lower() == ".wav":
            gen = self._probe_gen
            cancel = threading.Event()
            self._probe_cancel = cancel
            task = _EnvelopeRunnable(self._filepath, gen, cancel, self._bar_count)
            task.signals.ready.connect(self._on_envelope_ready)
            QThreadPool.globalInstance().start(task)

    def _on_envelope_ready(self, generation: int, filepath: str, envelope: object) -> None:
        if generation != self._probe_gen or filepath != self._filepath:
            return
        self._probe_cancel = None
        if isinstance(envelope, list) and envelope:
            self._waveform = [max(0.08, min(1.0, float(v))) for v in envelope]
            self._levels = list(self._waveform)
            self.update()

    def set_playing(self, playing: bool) -> None:
        self._playing = bool(playing)
        if self._playing:
            if not self._timer.isActive():
                self._timer.start()
        else:
            if self._timer.isActive():
                self._timer.stop()
            if not self.has_waveform:
                self._levels = [0.12] * self._bar_count
        self.update()

    def set_progress(self, position_ms: int, duration_ms: int) -> None:
        self._position_ms = max(0, int(position_ms))
        self._duration_ms = max(0, int(duration_ms))
        if self._playing and not self.has_waveform:
            self._update_spectrum_bars(advance_phase=False)
        self.update()

    def _update_spectrum_bars(self, *, advance_phase: bool = True) -> None:
        if advance_phase:
            self._phase += 0.22
        t = self._phase + (self._position_ms / 240.0) + self._track_seed
        n = self._bar_count
        for i in range(n):
            norm = i / max(1, n - 1)
            # Gentle bell taper so center frequencies look fuller than edges
            envelope = 0.45 + 0.55 * math.sin(norm * math.pi)
            wave_val = (
                0.50 * (0.5 + 0.5 * math.sin(t * 1.3 + i * 0.48))
                + 0.30 * (0.5 + 0.5 * math.sin(t * 2.1 - i * 0.85))
                + 0.20 * (0.5 + 0.5 * math.cos(t * 0.7 + i * 1.15))
            )
            target = max(0.10, min(1.0, envelope * (0.18 + 0.82 * wave_val)))
            self._levels[i] = self._levels[i] * 0.45 + target * 0.55

    def _tick(self) -> None:
        if not self._playing:
            self._timer.stop()
            return
        if not self.has_waveform:
            self._update_spectrum_bars(advance_phase=True)
        self.update()

    def apply_theme(self) -> None:
        tokens = ThemeManager.instance().tokens()
        self._accent_color = QColor(tokens.selection)
        self._muted_color = QColor(tokens.secondary)
        self._muted_color.setAlpha(110)
        bg = QColor(tokens.inactive)
        bg.setAlpha(130)
        self._bg_color = bg
        self.update()

    def paintEvent(self, event) -> None:
        if self.width() <= 0 or self.height() <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._bg_color)
        painter.drawRoundedRect(outer, 10.0, 10.0)

        bars = self._waveform if self.has_waveform else self._levels
        count = len(bars)
        if count <= 0:
            painter.end()
            return

        pad_x = 10.0
        pad_y = 8.0
        avail_w = max(1.0, self.width() - 2.0 * pad_x)
        avail_h = max(4.0, self.height() - 2.0 * pad_y)
        gap = 2.0
        bar_w = max(2.0, (avail_w - gap * (count - 1)) / count)
        progress = (
            min(1.0, self._position_ms / float(self._duration_ms))
            if self._duration_ms > 0
            else (1.0 if self._playing else 0.0)
        )
        mid_y = self.height() / 2.0

        for idx, amp in enumerate(bars):
            x = pad_x + idx * (bar_w + gap)
            bar_h = max(4.0, min(avail_h, amp * avail_h))
            y = mid_y - bar_h / 2.0
            ratio = (idx + 0.5) / count
            if self.has_waveform:
                color = self._accent_color if ratio <= progress else self._muted_color
            else:
                color = self._accent_color if self._playing else self._muted_color
            path = QPainterPath()
            radius = min(bar_w / 2.0, 3.0)
            path.addRoundedRect(QRectF(x, y, bar_w, bar_h), radius, radius)
            painter.fillPath(path, color)

        painter.end()

    def cleanup(self) -> None:
        self._cancel_probe()
        self._playing = False
        if self._timer.isActive():
            self._timer.stop()
