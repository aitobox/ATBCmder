"""Icon and thumbnail lookup for file-panel rows, with bounded LRU caches.

Split out of :mod:`atbcmder.core.fs_model` (issue #130); ``fs_model`` re-exports
these names (the cache dicts are the same objects, so clearing works either way).
"""
from __future__ import annotations

from collections import OrderedDict
from typing import TYPE_CHECKING

from PySide6.QtGui import QIcon

from .fs_entry import FileEntry

if TYPE_CHECKING:
    from PySide6.QtWidgets import QFileIconProvider

    from .thumbnail_manager import ThumbnailManager


_shared_icon_provider: QFileIconProvider | None = None
# Two separate LRUs so per-path lookups (extension-less files) can never evict
# the small, hot set of type icons (folder / extension / default file).
_ICON_CACHE_MAX = 512        # type icons; also kept as the historical name
_PATH_ICON_CACHE_MAX = 256   # per-path icons
_type_icon_cache: "OrderedDict[str, QIcon]" = OrderedDict()
_path_icon_cache: "OrderedDict[str, QIcon]" = OrderedDict()


def _lru_get(cache: "OrderedDict[str, QIcon]", key: str) -> "QIcon | None":
    val = cache.get(key)
    if val is not None:
        cache.move_to_end(key)
    return val


def _lru_set(cache: "OrderedDict[str, QIcon]", key: str, icon: "QIcon", cap: int) -> None:
    cache[key] = icon
    cache.move_to_end(key)
    while len(cache) > cap:
        cache.popitem(last=False)


def _icon_cache_clear() -> None:
    """Clear both icon caches (e.g. after a theme switch)."""
    _type_icon_cache.clear()
    _path_icon_cache.clear()


def _get_icon_provider() -> QFileIconProvider:
    global _shared_icon_provider
    if _shared_icon_provider is None:
        from PySide6.QtWidgets import QFileIconProvider
        _shared_icon_provider = QFileIconProvider()
    return _shared_icon_provider


def _icon_for_entry(entry: FileEntry) -> QIcon:
    """Return a system icon for the entry; type icons and path icons are cached separately."""
    provider = _get_icon_provider()
    from PySide6.QtCore import QFileInfo
    from PySide6.QtWidgets import QFileIconProvider

    if entry.is_dir:
        cached = _lru_get(_type_icon_cache, "__folder__")
        if cached is None:
            cached = provider.icon(QFileIconProvider.IconType.Folder)
            _lru_set(_type_icon_cache, "__folder__", cached, _ICON_CACHE_MAX)
        return cached

    ext = entry.ext
    if ext:
        # Cached by extension to avoid LaunchServices syscalls.  A null result
        # is cached too, so unknown extensions don't re-query on every paint.
        cached = _lru_get(_type_icon_cache, ext)
        if cached is None:
            cached = provider.icon(QFileInfo(f"dummy.{ext}"))
            _lru_set(_type_icon_cache, ext, cached, _ICON_CACHE_MAX)
        if not cached.isNull():
            return cached

    if not entry.path.startswith("vfs://"):
        cached = _lru_get(_path_icon_cache, entry.path)
        if cached is not None:
            return cached
        ic = provider.icon(QFileInfo(entry.path))
        if not ic.isNull():
            _lru_set(_path_icon_cache, entry.path, ic, _PATH_ICON_CACHE_MAX)
            return ic

    cached = _lru_get(_type_icon_cache, "__default_file__")
    if cached is None:
        cached = provider.icon(QFileIconProvider.IconType.File)
        _lru_set(_type_icon_cache, "__default_file__", cached, _ICON_CACHE_MAX)
    return cached


# Module-level thumbnail manager singleton (lazy)
_thumb_mgr_singleton: ThumbnailManager | None = None

_THUMBNAIL_ICON_SIZE = 96


def _get_thumb_mgr() -> ThumbnailManager:
    """Return the shared ThumbnailManager (memory cache shared by all panels)."""
    global _thumb_mgr_singleton
    if _thumb_mgr_singleton is None:
        from .thumbnail_manager import ThumbnailManager
        _thumb_mgr_singleton = ThumbnailManager()
    return _thumb_mgr_singleton


def _thumbnail_for_entry(entry: FileEntry) -> QIcon | None:
    """Return a cached thumbnail QIcon, or ``None`` (caller shows the type icon).

    Never stats or decodes on the calling (GUI) thread: a cache miss queues a
    background request keyed by the entry's known mtime; ``thumbnail_ready``
    then triggers a repaint.  Failed decodes are not re-queued.
    """
    if entry.is_dir:
        return None
    from .thumbnail_manager import ThumbnailManager
    if not ThumbnailManager.is_supported(entry.path):
        return None
    mgr = _get_thumb_mgr()
    icon = mgr.cached_icon(entry.path, _THUMBNAIL_ICON_SIZE, entry.mtime)
    if icon is not None:
        return icon
    if not mgr.is_failed(entry.path, _THUMBNAIL_ICON_SIZE, entry.mtime):
        mgr.request_async(entry.path, _THUMBNAIL_ICON_SIZE, entry.mtime)
    return None
