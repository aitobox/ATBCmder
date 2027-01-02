"""Frames of a playing video: conversion to images off the GUI thread, and where they were decoded."""
from __future__ import annotations

import threading
import weakref
from typing import Optional

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame, QVideoFrameFormat
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid as shiboken_is_valid

_FROM_GRAPHICS_CARD = frozenset({
    QVideoFrameFormat.PixelFormat.Format_NV12,
    QVideoFrameFormat.PixelFormat.Format_P010,
    QVideoFrameFormat.PixelFormat.Format_P016,
})
_FROM_PROCESSOR = frozenset({
    QVideoFrameFormat.PixelFormat.Format_YUV420P,
    QVideoFrameFormat.PixelFormat.Format_YUV422P,
    QVideoFrameFormat.PixelFormat.Format_YUV420P10,
})


def hardware_decoding(pixel_format: Optional[QVideoFrameFormat.PixelFormat]) -> Optional[bool]:
    """Whether the graphics hardware decodes the video; ``None`` if that cannot be told.

    Qt does not say. But hardware decoders deliver both colour channels interleaved,
    while the software decoders of FFmpeg keep them apart.
    """
    if pixel_format in _FROM_GRAPHICS_CARD:
        return True
    return False if pixel_format in _FROM_PROCESSOR else None


class VideoFrameConverter(QThread):
    """Converts QVideoFrame to QImage off the GUI thread so ThreadLocalRhiHolder stays isolated."""

    frame_ready = Signal(QImage)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._pending: Optional[QVideoFrame] = None
        self._stop: bool = False

    def submit(self, frame: QVideoFrame) -> None:
        if not frame.isValid():
            return
        with self._cond:
            if self._stop:
                return
            self._pending = frame
            self._cond.notify()

    def stop_worker(self, timeout_ms: int = 3000) -> None:
        with self._cond:
            self._stop = True
            self._pending = None
            self._cond.notify_all()
        if self.isRunning():
            self.wait(timeout_ms)

    def run(self) -> None:
        while True:
            with self._cond:
                while not self._stop and self._pending is None:
                    self._cond.wait()
                if self._stop:
                    self._pending = None
                    return
                frame = self._pending
                self._pending = None
            if frame is not None and frame.isValid():
                img = frame.toImage()
                frame = None
                if not img.isNull():
                    with self._cond:
                        stopped = self._stop
                    if not stopped:
                        self.frame_ready.emit(img)


def retire_converter(converter_ref: weakref.ReferenceType[VideoFrameConverter]) -> None:
    """Stop and schedule deletion of a detached frame converter thread."""
    converter = converter_ref()
    if converter is None or not shiboken_is_valid(converter):
        return
    converter.stop_worker()
    converter.deleteLater()
