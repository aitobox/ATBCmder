"""Decoded neighbours of the image on screen, so N/P shows the next photo at once."""
from __future__ import annotations

import os
import stat
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QObject, QSize

from .image_decoder import SVG_EXTENSIONS, ImageDecodeResult, decode_image_page, inspect_image_frames
from .panel_job import JobContext, PanelJobSlot

#: Runs after the decode of the image the user is waiting for.
_PREFETCH_PRIORITY = -10


@dataclass(frozen=True)
class DecodeRequest:
    """What a decoded image depends on besides the file itself."""

    filepath: str
    exif_rotate: bool = True
    preview_bounds: Optional[QSize] = None

    @property
    def key(self) -> tuple[str, bool, int, int]:
        bounds = self.preview_bounds or QSize(0, 0)
        return self.filepath, self.exif_rotate, bounds.width(), bounds.height()


_Stamp = tuple[int, int]


def _stamp(filepath: str) -> Optional[_Stamp]:
    """Modification time and size of a regular file, else None."""
    try:
        st = os.stat(filepath)
    except OSError:  # Gone or unreadable: nothing to reuse.
        return None
    return (st.st_mtime_ns, st.st_size) if stat.S_ISREG(st.st_mode) else None


class NeighborImageCache(QObject):
    """LRU cache of decoded first pages, bounded by the bytes of their pixels."""

    def __init__(self, parent: Optional[QObject] = None, *, byte_budget: int, max_file_size: int) -> None:
        super().__init__(parent)
        self._budget = byte_budget
        self._max_file_size = max_file_size
        self._entries: OrderedDict[tuple, tuple[_Stamp, ImageDecodeResult]] = OrderedDict()
        self._bytes = 0
        self._queue: deque[DecodeRequest] = deque()
        self._job = PanelJobSlot(self, priority=_PREFETCH_PRIORITY)

    @property
    def byte_size(self) -> int:
        return self._bytes

    @property
    def is_running(self) -> bool:
        return self._job.is_running

    def get(self, request: DecodeRequest) -> Optional[ImageDecodeResult]:
        """Return the decoded image if the file has not changed since."""
        entry = self._entries.get(request.key)
        if entry is None:
            return None
        if entry[0] != _stamp(request.filepath):
            self._drop(request.key)
            return None
        self._entries.move_to_end(request.key)
        return entry[1]

    def put(self, request: DecodeRequest, result: ImageDecodeResult, stamp: Optional[_Stamp] = None) -> None:
        """Keep *result*, evicting the least recently used images over the budget."""
        stamp = stamp or _stamp(request.filepath)
        if stamp is None or result.image is None or result.image.isNull():
            return
        self._drop(request.key)
        size = result.image.sizeInBytes()
        if size > self._budget:
            return
        self._entries[request.key] = (stamp, result)
        self._bytes += size
        while self._bytes > self._budget:
            self._drop(next(iter(self._entries)))

    def prefetch(self, request: DecodeRequest) -> None:
        """Decode *request* in the background, after the ones queued before it."""
        if request in self._queue or self.get(request) is not None:
            return
        self._queue.append(request)
        if not self._job.is_running:
            self._start_next()

    def cancel(self) -> None:
        """Stop decoding neighbours; finished ones stay cached."""
        self._queue.clear()
        self._job.cancel()

    def clear(self) -> None:
        self.cancel()
        self._entries.clear()
        self._bytes = 0

    def _drop(self, key: tuple) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None and entry[1].image is not None:
            self._bytes -= entry[1].image.sizeInBytes()

    def _start_next(self) -> None:
        if not self._queue:
            return
        request = self._queue.popleft()
        max_size = self._max_file_size

        def decode(ctx: JobContext) -> Optional[tuple[_Stamp, ImageDecodeResult]]:
            stamp = _stamp(request.filepath)
            if stamp is None or stamp[1] > max_size:
                return None
            if os.path.splitext(request.filepath)[1].lower() in SVG_EXTENSIONS:
                return None
            animated, frames = inspect_image_frames(request.filepath)
            ctx.check()
            if animated:
                return None
            result = decode_image_page(
                request.filepath, 0, exif_rotate=request.exif_rotate, cancel_check=ctx.cancelled,
                preview_bounds=request.preview_bounds if frames <= 1 else None)
            return stamp, result

        def done(decoded: Optional[tuple[_Stamp, ImageDecodeResult]]) -> None:
            if decoded is not None:
                self.put(request, decoded[1], decoded[0])
            self._start_next()

        self._job.start(decode, on_done=done, on_error=lambda _error: self._start_next())
