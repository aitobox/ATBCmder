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


# ---------------------------------------------------------------------------
# Semantic file-type categories (issue #166)
# ---------------------------------------------------------------------------
# Static extension -> category map.  Lookup is a pure in-memory dict hit: no
# disk I/O and no LaunchServices query (querying ``QFileIconProvider`` with a
# non-existent ``dummy.<ext>`` always yields the blank document icon on macOS).
_CATEGORY_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "archive": ("zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "tbz2", "xz", "txz",
                "zst", "iso", "dmg", "pkg", "deb", "rpm", "apk", "jar", "whl"),
    "audio": ("mp3", "wav", "flac", "aac", "ogg", "m4a", "wma", "opus", "ape",
              "aiff", "alac", "mid", "midi"),
    # ``ts`` is intentionally mapped to code (TypeScript) rather than video.
    "video": ("mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "m2ts",
              "mts", "rmvb", "3gp", "vob"),
    "image": ("png", "jpg", "jpeg", "gif", "webp", "bmp", "svg", "ico", "tiff",
              "tif", "heic", "raw", "psd", "ai"),
    "code": ("py", "c", "cpp", "h", "hpp", "pas", "rs", "go", "java", "js", "ts",
             "jsx", "tsx", "html", "css", "scss", "less", "json", "yaml", "yml",
             "toml", "xml", "sql", "sh", "bash", "zsh", "fish", "diff", "patch"),
    "document": ("txt", "md", "markdown", "rst", "log", "pdf", "doc", "docx",
                 "rtf", "tex"),
    "spreadsheet": ("xls", "xlsx", "csv", "tsv", "ods"),
    "presentation": ("ppt", "pptx", "key", "odp"),
    "executable": ("exe", "app", "bin", "dll", "so", "dylib", "bat", "cmd"),
}
_EXT_TO_CATEGORY: dict[str, str] = {
    ext: category for category, exts in _CATEGORY_EXTENSIONS.items() for ext in exts
}
# Category -> Lucide SVG asset name (``resources/icons/lucide/<name>.svg``).
_CATEGORY_TO_ICON_NAME: dict[str, str] = {
    "archive": "package-x-generic",
    "audio": "panel-audio",
    "video": "panel-video",
    "image": "panel-image",
    "code": "panel-code",
    "document": "document-edit",
    "spreadsheet": "panel-spreadsheet",
    "presentation": "panel-presentation",
    "executable": "utilities-terminal",
    "default": "document-preview",
}
_CATEGORY_ICON_SIZE = 16
_THUMBNAIL_CATEGORY_ICON_SIZE = 128
# One shared QIcon per category for the whole application (~10 instances).
_category_icon_cache: dict[str, QIcon] = {}
_thumbnail_category_icon_cache: dict[str, QIcon] = {}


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
    """Clear all icon caches (e.g. after a theme switch)."""
    _type_icon_cache.clear()
    _path_icon_cache.clear()
    _category_icon_cache.clear()
    _thumbnail_category_icon_cache.clear()


def clear_category_icon_cache() -> None:
    """Drop the tinted category icons so the next paint re-renders them for the current theme."""
    _category_icon_cache.clear()
    _thumbnail_category_icon_cache.clear()


def _category_for_ext(ext: str) -> str:
    """Return the semantic category for a file extension (``"default"`` if unknown)."""
    return _EXT_TO_CATEGORY.get(ext.lower(), "default")


def _category_icon(category: str) -> QIcon:
    """Return the shared Lucide icon for *category*, rendering it once per theme."""
    icon = _category_icon_cache.get(category)
    if icon is None:
        from ..ui.utils import lucide_icon
        icon = lucide_icon(_CATEGORY_TO_ICON_NAME.get(category, "document-preview"),
                           _CATEGORY_ICON_SIZE)
        if icon is None or icon.isNull():
            icon = system_icon(False)
        _category_icon_cache[category] = icon
    return icon


def _thumbnail_category_icon(category: str) -> QIcon:
    """Return a high-resolution shared Lucide icon for *category* (for thumbnail view)."""
    icon = _thumbnail_category_icon_cache.get(category)
    if icon is None:
        from ..ui.utils import lucide_icon
        icon = lucide_icon(_CATEGORY_TO_ICON_NAME.get(category, "document-preview"),
                           _THUMBNAIL_CATEGORY_ICON_SIZE)
        if icon is None or icon.isNull():
            icon = system_icon(False)
        _thumbnail_category_icon_cache[category] = icon
    return icon


def system_icon(is_dir: bool) -> QIcon:
    """Return the system folder/file icon, never null.

    ``QFileIconProvider`` can return a null icon (e.g. some macOS 12 x86 Qt
    builds / platform themes); fall back to the current style's standard icon.
    """
    from PySide6.QtWidgets import QApplication, QFileIconProvider, QStyle
    kind = QFileIconProvider.IconType.Folder if is_dir else QFileIconProvider.IconType.File
    icon = _get_icon_provider().icon(kind)
    if icon.isNull():
        pixmap = QStyle.StandardPixmap.SP_DirIcon if is_dir else QStyle.StandardPixmap.SP_FileIcon
        icon = QApplication.style().standardIcon(pixmap)
    return icon


def _get_icon_provider() -> QFileIconProvider:
    global _shared_icon_provider
    if _shared_icon_provider is None:
        from PySide6.QtWidgets import QFileIconProvider
        _shared_icon_provider = QFileIconProvider()
    return _shared_icon_provider


def _icon_for_entry(entry: FileEntry, *, large: bool = False) -> QIcon:
    """Return the icon for a file-panel row.

    Directories keep the system folder icon; files with an extension get a
    shared semantic Lucide icon; extension-less local files use a cached
    per-path system lookup; anything else gets the shared default icon.

    When *large* is True, extension and fallback category icons are rendered at
    thumbnail resolution instead of the 16 px table-row size.
    """
    if entry.is_dir:
        cached = _lru_get(_type_icon_cache, "__folder__")
        if cached is None:
            cached = system_icon(True)
            _lru_set(_type_icon_cache, "__folder__", cached, _ICON_CACHE_MAX)
        return cached

    cat_fn = _thumbnail_category_icon if large else _category_icon
    ext = entry.ext
    if ext:
        return cat_fn(_category_for_ext(ext))

    if not entry.path.startswith("vfs://"):
        cached = _lru_get(_path_icon_cache, entry.path)
        if cached is not None:
            return cached
        from PySide6.QtCore import QFileInfo
        ic = _get_icon_provider().icon(QFileInfo(entry.path))
        if not ic.isNull():
            _lru_set(_path_icon_cache, entry.path, ic, _PATH_ICON_CACHE_MAX)
            return ic

    return cat_fn("default")


def thumbnail_icon_and_kind(entry: FileEntry, *, use_thumbnails: bool = True) -> tuple[QIcon, str]:
    """Return ``(icon, kind)`` for rendering *entry* in ThumbnailView.

    ``kind`` is one of ``"thumbnail"``, ``"system"``, or ``"category"`` so the
    delegate can apply optically balanced sizing for each visual style.
    """
    if use_thumbnails and not entry.is_dir:
        thumb = _thumbnail_for_entry(entry)
        if thumb is not None and not thumb.isNull():
            return thumb, "thumbnail"

    if entry.is_dir:
        return _icon_for_entry(entry), "system"

    ext = entry.ext
    if ext:
        return _thumbnail_category_icon(_category_for_ext(ext)), "category"

    if not entry.path.startswith("vfs://"):
        cached = _lru_get(_path_icon_cache, entry.path)
        if cached is not None:
            return cached, "system"
        from PySide6.QtCore import QFileInfo
        ic = _get_icon_provider().icon(QFileInfo(entry.path))
        if not ic.isNull():
            _lru_set(_path_icon_cache, entry.path, ic, _PATH_ICON_CACHE_MAX)
            return ic, "system"

    return _thumbnail_category_icon("default"), "category"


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


def shutdown_thumb_mgr() -> None:
    """Shut down the shared ThumbnailManager on exit if it was initialized."""
    global _thumb_mgr_singleton
    if _thumb_mgr_singleton is not None:
        _thumb_mgr_singleton.shutdown()
        _thumb_mgr_singleton = None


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
