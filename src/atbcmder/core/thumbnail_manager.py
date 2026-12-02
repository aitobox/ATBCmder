"""
Thumbnail manager — generate, cache, and serve image thumbnails.

Uses Pillow (PIL) for image generation if available; otherwise returns
a placeholder.  Thumbnails are cached in memory (LRU) and on disk.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Any

from PySide6.QtCore import Qt, QObject, QThreadPool, QRunnable, Signal
from PySide6.QtGui import QIcon, QPixmap, QImage, QImageReader





# ---------------------------------------------------------------------------
# Cache configuration
# ---------------------------------------------------------------------------

CACHE_DIR = Path.home() / ".cache" / "atbcmder" / "thumbnails"
CACHE_VERSION = 1
DEFAULT_SIZE = 128
DEFAULT_MEMORY_CACHE_SIZE = 512  # pixmaps kept in memory (~18 MB at 96 px); 150 thrashed on scroll
NEGATIVE_CACHE_SIZE = 4096  # failed decodes remembered (keyed with mtime)
DISK_CACHE_MAX_BYTES = 256 * 1024 * 1024  # LRU-pruned above this total size
DISK_CACHE_MAX_AGE_SECONDS = 60 * 24 * 3600  # unused for 60 days -> pruned
PRUNE_EVERY_WRITES = 500  # re-run pruning after this many newly generated thumbnails
# Refuse sources above Pillow's decompression-bomb error threshold (2 x its
# default MAX_IMAGE_PIXELS); a corrupt header must not trigger a giant decode.
_MAX_SOURCE_PIXELS = 178_956_970

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".svg", ".heic", ".psd"}


# ---------------------------------------------------------------------------
# Disk cache pruning
# ---------------------------------------------------------------------------


def _save_png_atomic(img_or_pix: Any, disk_path: Path) -> bool:
    """Write a QImage/QPixmap atomically to *disk_path* as PNG."""
    tmp_path = disk_path.parent / f".{disk_path.stem}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        disk_path.parent.mkdir(parents=True, exist_ok=True)
        if not img_or_pix.save(str(tmp_path), "PNG") or not tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
            return False
        os.replace(tmp_path, disk_path)
        return True
    except Exception as exc:
        logging.debug("Atomic thumbnail write failed for %s: %s", disk_path, exc)
        tmp_path.unlink(missing_ok=True)
        return False

_prune_lock = threading.Lock()


def prune_disk_cache(
    cache_dir: Path,
    max_bytes: int = DISK_CACHE_MAX_BYTES,
    max_age_seconds: float = DISK_CACHE_MAX_AGE_SECONDS,
    now: Optional[float] = None,
) -> int:
    """Bound the on-disk thumbnail cache; return the number of files removed.

    File mtime is the last-use time (cache hits refresh it), so files unused
    for longer than *max_age_seconds* go first, then the least recently used
    ones until the total size is within *max_bytes*.  Best effort: files that
    vanish or cannot be removed are skipped.  Overlapping calls are no-ops.
    """
    if not _prune_lock.acquire(blocking=False):
        return 0
    try:
        now = time.time() if now is None else now
        entries: list[tuple[float, int, Path]] = []
        try:
            with os.scandir(cache_dir) as it:
                for de in it:
                    if not de.name.endswith(".png") or not de.is_file(follow_symlinks=False):
                        continue
                    try:
                        st = de.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    entries.append((st.st_mtime, st.st_size, Path(de.path)))
        except OSError as exc:
            logging.debug("Thumbnail cache scan failed for %s: %s", cache_dir, exc)
            return 0

        entries.sort(key=lambda e: e[0])  # oldest use first
        total = sum(size for _, size, _ in entries)
        removed = 0
        for mtime, size, path in entries:
            if now - mtime <= max_age_seconds and total <= max_bytes:
                break
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                logging.debug("Thumbnail cache prune could not remove %s: %s", path, exc)
                continue
            total -= size
            removed += 1
        return removed
    finally:
        _prune_lock.release()


class _PruneRunnable(QRunnable):
    """Run :func:`prune_disk_cache` on a pool thread."""

    def __init__(self, cache_dir: Path, max_bytes: int, max_age_seconds: float) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._cache_dir = cache_dir
        self._max_bytes = max_bytes
        self._max_age_seconds = max_age_seconds

    def run(self) -> None:
        try:
            prune_disk_cache(self._cache_dir, self._max_bytes, self._max_age_seconds)
        except Exception as exc:  # pruning must never kill the pool
            logging.debug("Thumbnail cache prune failed: %s", exc)


def _touch(path: Path) -> None:
    """Mark a disk cache entry as recently used (best effort)."""
    try:
        os.utime(path)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Thumbnail request
# ---------------------------------------------------------------------------

# (filepath, size, mtime): identifies one thumbnail version in the memory caches.
MemoryKey = tuple[str, int, float]


@dataclass
class ThumbnailRequest:
    filepath: str
    size: int = DEFAULT_SIZE
    mtime: float = 0.0

    def memory_key(self) -> MemoryKey:
        """Cheap in-memory cache key; SHA-256 is only needed for the disk file name."""
        return (self.filepath, self.size, self.mtime)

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
    """Background worker: load the disk-cached thumbnail or decode and save it."""

    def __init__(self, filepath: str, size: int, disk_path: Path) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = _ThumbnailSignals()
        self._filepath = filepath
        self._size = size
        self._disk_path = disk_path
        self._cancelled = False
        self.wrote_disk_cache = False  # set when a new PNG was written

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        if self._cancelled:
            return
        qimage: Optional[QImage] = None
        try:
            if self._disk_path.exists():
                cached = QImage(str(self._disk_path))
                if not cached.isNull():
                    qimage = cached
                    _touch(self._disk_path)
            if qimage is None and not self._cancelled:
                qimage = ThumbnailManager._generate_image(self._filepath, self._size)
                if qimage is not None and not qimage.isNull():
                    try:
                        self.wrote_disk_cache = _save_png_atomic(qimage, self._disk_path)
                    except Exception as exc:  # disk cache is best effort
                        logging.debug("Thumbnail disk cache write failed for %s: %s", self._filepath, exc)
        except Exception as exc:  # a bad file must never kill the pool
            logging.debug("Thumbnail worker failed for %s: %s", self._filepath, exc)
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
        self._memory_cache: OrderedDict[MemoryKey, QPixmap] = OrderedDict()
        self._icon_cache: OrderedDict[int, QIcon] = OrderedDict()
        self._max_memory: int = DEFAULT_MEMORY_CACHE_SIZE
        # Dedicated bounded thread pool for thumbnail decoding
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(4)
        # Track in-flight runnable workers to avoid duplicate decode for same file
        self._in_flight: dict[str, _ThumbnailRunnable] = {}
        # Negative cache: cache keys (path+mtime+size) whose decode failed.
        self._failed: OrderedDict[MemoryKey, None] = OrderedDict()
        # Disk cache bounds; pruning always runs on the pool, never the caller.
        self._disk_max_bytes: int = DISK_CACHE_MAX_BYTES
        self._disk_max_age: float = DISK_CACHE_MAX_AGE_SECONDS
        self._writes_since_prune = 0
        self.schedule_disk_prune()

    @property
    def _cache_order(self) -> list[MemoryKey]:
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

    def set_disk_cache_limits(self, max_bytes: int, max_age_seconds: float) -> None:
        """Set the disk cache size/age caps used by later prunes."""
        self._disk_max_bytes = max_bytes
        self._disk_max_age = max_age_seconds

    def schedule_disk_prune(self) -> None:
        """Queue a disk cache prune on the thumbnail thread pool."""
        self._writes_since_prune = 0
        self._thread_pool.start(_PruneRunnable(self._cache_dir, self._disk_max_bytes, self._disk_max_age))

    def _note_disk_write(self) -> None:
        self._writes_since_prune += 1
        if self._writes_since_prune >= PRUNE_EVERY_WRITES:
            self.schedule_disk_prune()

    # --- main API ---

    def get_thumbnail(self, filepath: str, size: int = DEFAULT_SIZE) -> Optional[QPixmap]:
        """Get a thumbnail from cache, or generate if not cached."""
        try:
            mtime = os.path.getmtime(filepath)
        except OSError:
            return None

        req = ThumbnailRequest(filepath=filepath, size=size, mtime=mtime)
        mem_key = req.memory_key()
        if mem_key in self._failed:
            return None

        # Check memory cache
        if mem_key in self._memory_cache:
            self._memory_cache.move_to_end(mem_key)
            return self._memory_cache[mem_key]

        # Check disk cache
        disk_path = self._cache_dir / f"{req.cache_key()}.png"
        if disk_path.exists():
            pixmap = QPixmap(str(disk_path))
            if not pixmap.isNull():
                _touch(disk_path)
                self._store(mem_key, pixmap)
                return pixmap

        # Generate
        qimage = self._generate(filepath, size)
        if qimage is not None and not qimage.isNull():
            pixmap = QPixmap.fromImage(qimage)
            # Save to disk
            if _save_png_atomic(pixmap, disk_path):
                self._note_disk_write()
            self._store(mem_key, pixmap)
            return pixmap

        self._mark_failed(mem_key)
        return None

    def cached_icon(self, filepath: str, size: int, mtime: float) -> Optional[QIcon]:
        """Memory-only lookup (no stat, no disk, no decode) — safe inside ``data()``."""
        mem_key: MemoryKey = (filepath, size, mtime)
        pixmap = self._memory_cache.get(mem_key)
        if pixmap is None:
            return None
        self._memory_cache.move_to_end(mem_key)
        return self._icon_for_pixmap(pixmap)

    def is_failed(self, filepath: str, size: int, mtime: float) -> bool:
        """True when decoding this exact file version already failed."""
        return (filepath, size, mtime) in self._failed

    def _mark_failed(self, mem_key: MemoryKey) -> None:
        self._failed[mem_key] = None
        self._failed.move_to_end(mem_key)
        while len(self._failed) > NEGATIVE_CACHE_SIZE:
            self._failed.popitem(last=False)

    def get_thumbnail_icon(self, filepath: str, size: int = DEFAULT_SIZE) -> Optional[QIcon]:
        """Get a cached QIcon for a thumbnail without re-allocating QIcon on every paint."""
        pixmap = self.get_thumbnail(filepath, size)
        if pixmap is None or pixmap.isNull():
            return None
        return self._icon_for_pixmap(pixmap)

    def _icon_for_pixmap(self, pixmap: QPixmap) -> QIcon:
        icon_key = int(pixmap.cacheKey())
        if icon_key in self._icon_cache:
            self._icon_cache.move_to_end(icon_key)
            return self._icon_cache[icon_key]
        icon = QIcon(pixmap)
        self._icon_cache[icon_key] = icon
        self._icon_cache.move_to_end(icon_key)
        self._evict()
        return icon

    def request_async(self, filepath: str, size: int = DEFAULT_SIZE,
                      mtime: Optional[float] = None) -> None:
        """Load/generate a thumbnail in the background; emits ``thumbnail_ready``.

        Nothing but dictionary lookups happens on the calling thread when
        *mtime* is supplied (the model passes the entry's known mtime): disk
        cache loads, decoding and PNG writes all run on the pool.  Failed
        decodes are negatively cached and never retried for the same mtime.
        """
        if mtime is None:
            try:
                mtime = os.path.getmtime(filepath)
            except OSError:
                return
        req = ThumbnailRequest(filepath=filepath, size=size, mtime=mtime)
        mem_key = req.memory_key()
        if mem_key in self._failed:
            return
        cached = self._memory_cache.get(mem_key)
        if cached is not None:
            self._memory_cache.move_to_end(mem_key)
            self.thumbnail_ready.emit(filepath, cached)
            return

        # Deduplicate: if a worker is already decoding this file, skip.
        key = f"{filepath}:{size}"
        if key in self._in_flight:
            return

        runnable = _ThumbnailRunnable(filepath, size, self._cache_dir / f"{req.cache_key()}.png")
        self._in_flight[key] = runnable

        def _on_done(path: str, qimage: Any) -> None:
            if self._in_flight.get(key) is runnable:
                self._in_flight.pop(key, None)
            if runnable.wrote_disk_cache:
                self._note_disk_write()
            pixmap: Optional[QPixmap] = None
            if isinstance(qimage, QImage) and not qimage.isNull():
                pixmap = QPixmap.fromImage(qimage)
            if pixmap is not None and not pixmap.isNull():
                self._store(mem_key, pixmap)
            else:
                self._mark_failed(mem_key)
            self.thumbnail_ready.emit(path, pixmap or QPixmap())

        runnable.signals.done.connect(_on_done, Qt.ConnectionType.QueuedConnection)
        self._thread_pool.start(runnable)

    def cancel_pending(self, prefix_path: str = "") -> None:
        """Cancel all pending workers whose filepath belongs to *prefix_path*."""
        if not prefix_path:
            keys_to_cancel = list(self._in_flight.keys())
        else:
            norm = os.path.normpath(prefix_path)
            is_root = os.path.dirname(norm) == norm
            keys_to_cancel = []
            for k in self._in_flight:
                filepath = k.rsplit(":", 1)[0]
                if is_root:
                    if os.path.dirname(filepath) == norm:
                        keys_to_cancel.append(k)
                elif filepath == norm or filepath.startswith(norm + os.sep):
                    keys_to_cancel.append(k)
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
        self._failed.clear()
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
        """Generate an image thumbnail using PIL or QImage (thread-safe, returns QImage).

        Both paths decode at (or near) thumbnail size instead of full resolution so a
        batch of 24-50 MP photos on the worker pool does not spike RAM.
        """
        # SVG is not raster: PIL cannot open it, so go straight to Qt's renderer.
        if not filepath.lower().endswith((".svg", ".svgz")):
            try:
                from PIL import Image  # type: ignore[import-untyped]
                from PIL.ImageQt import ImageQt  # type: ignore[import-untyped]

                with Image.open(filepath) as img:
                    if img.format in ("JPEG", "MPO"):
                        # Let libjpeg decode at a 1/2..1/8 scale close to the target.
                        img.draft("RGB", (size * 2, size * 2))
                    width, height = img.size
                    if width * height > _MAX_SOURCE_PIXELS:
                        logging.debug("Skipping thumbnail for oversized image %s (%dx%d)",
                                      filepath, width, height)
                        return None
                    img.thumbnail((size, size), Image.LANCZOS)  # type: ignore[attr-defined]
                    # Convert to QImage cleanly and detach before file handle closes
                    return QImage(ImageQt(img)).copy()
            except Exception as e:
                logging.debug("PIL thumbnail generation failed for %s: %s", filepath, e)

        # Fall back to Qt (thread-safe on worker threads), asking the reader to
        # decode straight to thumbnail size when the source is larger.
        reader = QImageReader(filepath)
        source = reader.size()
        if source.isValid():
            if source.width() * source.height() > _MAX_SOURCE_PIXELS:
                return None
            if source.width() > size or source.height() > size:
                reader.setScaledSize(source.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio))
        qimg = reader.read()
        if qimg.isNull():
            return None
        if qimg.width() > size or qimg.height() > size:  # reader ignored setScaledSize
            qimg = qimg.scaled(
                size, size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return qimg

    # --- memory cache management ---

    def _store(self, cache_key: MemoryKey, pixmap: QPixmap) -> None:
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