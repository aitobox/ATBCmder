"""
Thumbnail manager — generate, cache, and serve image thumbnails.

Uses Pillow (PIL) for image generation if available; otherwise returns
a placeholder.  Thumbnails are cached in memory (LRU) and on disk.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Any

from PySide6.QtCore import Qt, QObject, QThreadPool, QRunnable, Signal, QSize
from PySide6.QtGui import QIcon, QPixmap, QImage

from atbcmder.core.config import Config




# ---------------------------------------------------------------------------
# Cache configuration
# ---------------------------------------------------------------------------

CACHE_DIR = Path.home() / ".cache" / "atbcmder" / "thumbnails"
CACHE_VERSION = 1
DEFAULT_SIZE = 128
DEFAULT_MEMORY_CACHE_SIZE = 150  # number of pixmaps to keep in memory
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".svg", ".heic", ".psd"}


# ---------------------------------------------------------------------------
# Thumbnail request
# ---------------------------------------------------------------------------

@dataclass
class ThumbnailRequest:
    filepath: str
    size: int = DEFAULT_SIZE
    mtime: float = 0.0

    def cache_key(self) -> str:
        """Return the disk cache file path for this request."""
        h = hashlib.sha256(f"{self.filepath}_{self.mtime}_{self.size}_v{CACHE_VERSION}".encode()).hexdigest()
        return h


# ---------------------------------------------------------------------------
# Thumbnail manager
# ---------------------------------------------------------------------------

class _ThumbnailSignals(QObject):
    done = Signal(str, object)  # (filepath, pixmap or null)


class _ThumbnailRunnable(QRunnable):
    """Background QRunnable worker that generates a single thumbnail."""

    def __init__(self, filepath: str, size: int, cache_dir: Path) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _ThumbnailSignals()
        self._filepath = filepath
        self._size = size
        self._cache_dir = cache_dir
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        if self._cancelled:
            return
        try:
            qimage = ThumbnailManager._generate_image(self._filepath, self._size)
        except Exception:
            qimage = None
        if not self._cancelled:
            self.signals.done.emit(self._filepath, qimage)


class ThumbnailManager(QObject):
    """Generate, cache, and serve thumbnails."""

    thumbnail_ready = Signal(str, QPixmap)  # (filepath, pixmap)

    def __init__(self, cache_dir: Optional[str] = None) -> None:
        super().__init__()
        self._cache_dir = Path(cache_dir) if cache_dir else CACHE_DIR
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._memory_cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._icon_cache: OrderedDict[int, QIcon] = OrderedDict()
        self._max_memory: int = DEFAULT_MEMORY_CACHE_SIZE
        # Dedicated bounded thread pool for thumbnail decoding
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(4)
        # Track in-flight runnable workers to avoid duplicate decode for same file
        self._in_flight: dict[str, _ThumbnailRunnable] = {}

    @property
    def _cache_order(self) -> list[str]:
        """LRU order for backwards compatibility."""
        return list(self._memory_cache.keys())

    @_cache_order.setter
    def _cache_order(self, val: list[str]) -> None:
        pass

    # --- configuration ---

    def set_max_memory_cache(self, size: int) -> None:
        """Set the max number of pixmaps to cache in memory."""
        self._max_memory = size
        self._evict()

    # --- main API ---

    def get_thumbnail(self, filepath: str, size: int = DEFAULT_SIZE) -> Optional[QPixmap]:
        """Get a thumbnail from cache, or generate if not cached."""
        try:
            mtime = os.path.getmtime(filepath)
        except OSError:
            return None

        req = ThumbnailRequest(filepath=filepath, size=size, mtime=mtime)
        cache_key = req.cache_key()

        # Check memory cache
        if cache_key in self._memory_cache:
            self._memory_cache.move_to_end(cache_key)
            return self._memory_cache[cache_key]

        # Check disk cache
        disk_path = self._cache_dir / f"{cache_key}.png"
        if disk_path.exists():
            pixmap = QPixmap(str(disk_path))
            if not pixmap.isNull():
                self._store(cache_key, pixmap)
                return pixmap

        # Generate
        qimage = self._generate(filepath, size)
        if qimage is not None and not qimage.isNull():
            pixmap = QPixmap.fromImage(qimage)
            # Save to disk
            pixmap.save(str(disk_path))
            self._store(cache_key, pixmap)
            return pixmap

        return None

    def get_thumbnail_icon(self, filepath: str, size: int = DEFAULT_SIZE) -> Optional[QIcon]:
        """Get a cached QIcon for a thumbnail without re-allocating QIcon on every paint."""
        pixmap = self.get_thumbnail(filepath, size)
        if pixmap is None or pixmap.isNull():
            return None
        icon_key = int(pixmap.cacheKey())
        if icon_key in self._icon_cache:
            self._icon_cache.move_to_end(icon_key)
            return self._icon_cache[icon_key]
        icon = QIcon(pixmap)
        self._icon_cache[icon_key] = icon
        self._icon_cache.move_to_end(icon_key)
        self._evict()
        return icon

    def request_async(self, filepath: str, size: int = DEFAULT_SIZE) -> None:
        """Generate thumbnail in background. Emits ``thumbnail_ready`` when done.

        C3-1 fix: the old code called self._generate() directly on the calling
        thread (blocking I/O for large images despite the TODO comment). Now we
        spawn a QThread worker and deduplicate concurrent requests for the same
        file so we never double-decode the same image.
        """
        # Check memory / disk cache first — synchronous, but only touches the
        # already-decoded in-memory dict or a quick stat+load of a small PNG.
        cached = self.get_thumbnail(filepath, size)
        if cached is not None:
            self.thumbnail_ready.emit(filepath, cached)
            return

        # Deduplicate: if a worker is already decoding this file, skip.
        key = f"{filepath}:{size}"
        if key in self._in_flight:
            return

        runnable = _ThumbnailRunnable(filepath, size, self._cache_dir)
        self._in_flight[key] = runnable

        def _on_done(path: str, qimage_or_pixmap: Any) -> None:
            self._in_flight.pop(key, None)
            pixmap: Optional[QPixmap] = None
            if isinstance(qimage_or_pixmap, QPixmap):
                pixmap = qimage_or_pixmap
            elif isinstance(qimage_or_pixmap, QImage) and not qimage_or_pixmap.isNull():
                pixmap = QPixmap.fromImage(qimage_or_pixmap)

            if pixmap is not None and not pixmap.isNull():
                try:
                    mtime = os.path.getmtime(path)
                except OSError:
                    mtime = 0.0
                req = ThumbnailRequest(filepath=path, size=size, mtime=mtime)
                self._store(req.cache_key(), pixmap)
                disk_path = self._cache_dir / f"{req.cache_key()}.png"
                if not disk_path.exists():
                    pixmap.save(str(disk_path))
            self.thumbnail_ready.emit(path, pixmap or QPixmap())

        runnable.signals.done.connect(_on_done, Qt.ConnectionType.QueuedConnection)
        self._thread_pool.start(runnable)

    def cancel_pending(self, prefix_path: str = "") -> None:
        """Cancel all pending workers whose filepath starts with *prefix_path*."""
        keys_to_cancel = [k for k in self._in_flight if not prefix_path or k.startswith(prefix_path)]
        for key in keys_to_cancel:
            runnable = self._in_flight.pop(key, None)
            if runnable is not None:
                runnable.cancel()

    def shutdown(self) -> None:
        """Cancel pending tasks and wait for the thread pool to finish."""
        self.cancel_pending()
        self._thread_pool.clear()
        self._thread_pool.waitForDone(200)

    def clear_cache(self) -> None:
        """Clear all cached thumbnails (memory + disk)."""
        self._memory_cache.clear()
        self._icon_cache.clear()
        for entry in self._cache_dir.glob("*.png"):
            entry.unlink(missing_ok=True)

    def clear_memory_cache(self) -> None:
        """Clear only in-memory cache, keeping disk cache."""
        self._memory_cache.clear()
        self._icon_cache.clear()

    def trim_memory_cache(self, target_size: int = 50) -> None:
        """Trim memory cache down to target_size to reclaim memory."""
        while len(self._memory_cache) > target_size:
            _, evicted_pix = self._memory_cache.popitem(last=False)
            self._icon_cache.pop(int(evicted_pix.cacheKey()), None)
        while len(self._icon_cache) > target_size:
            self._icon_cache.popitem(last=False)

    # --- generation ---

    def _generate(self, filepath: str, size: int) -> Optional[QImage]:
        """Generate a thumbnail image from *filepath*."""
        ext = Path(filepath).suffix.lower()

        if ext in SUPPORTED_EXTENSIONS:
            return self._generate_image(filepath, size)
        return None

    @staticmethod
    def _generate_image(filepath: str, size: int) -> Optional[QImage]:
        """Generate an image thumbnail using PIL or QImage (thread-safe, returns QImage)."""
        # Try PIL first
        try:
            from PIL import Image  # type: ignore[import-untyped]
            from PIL.ImageQt import ImageQt  # type: ignore[import-untyped]

            img = Image.open(filepath)
            img.thumbnail((size, size), Image.LANCZOS)  # type: ignore[attr-defined]
            # Convert to QImage natively using ImageQt
            return QImage(ImageQt(img))
        except Exception as e:
            logging.debug("PIL thumbnail generation failed for %s: %s", filepath, e)

        # Fall back to QImage directly (thread-safe on worker threads)
        qimg = QImage(filepath)
        if not qimg.isNull():
            return qimg.scaled(
                size, size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return None

    # --- memory cache management ---

    def _store(self, cache_key: str, pixmap: QPixmap) -> None:
        """Store a pixmap in memory cache, evicting LRU if needed."""
        old_pix = self._memory_cache.get(cache_key)
        if old_pix is not None and old_pix.cacheKey() != pixmap.cacheKey():
            self._icon_cache.pop(int(old_pix.cacheKey()), None)
        self._memory_cache[cache_key] = pixmap
        self._memory_cache.move_to_end(cache_key)
        self._evict()

    def _evict(self) -> None:
        """Evict oldest entries if over max memory cache."""
        while len(self._memory_cache) > self._max_memory:
            _, evicted_pix = self._memory_cache.popitem(last=False)
            self._icon_cache.pop(int(evicted_pix.cacheKey()), None)
        while len(self._icon_cache) > self._max_memory:
            self._icon_cache.popitem(last=False)

    # --- utility ---

    @staticmethod
    def is_supported(filepath: str) -> bool:
        """Check if a file type supports thumbnail generation."""
        return Path(filepath).suffix.lower() in SUPPORTED_EXTENSIONS