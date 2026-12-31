"""
File system model - represents files and directories.
Provides a QAbstractTableModel backed by os.scandir for speed.
"""
from __future__ import annotations

import sys
import functools
import logging
import os
import unicodedata
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import (
    Qt, QAbstractTableModel, QModelIndex,
    Signal, QObject, QTimer
)
from PySide6.QtGui import QColor

from .config import Config
from .dir_watcher import DirWatcher
from .quick_search import QuickSearchOptions, item_type_matches, matches_file_masks, parse_file_masks, prepare_filter_patterns, matches_prepared_patterns
from .navigation_history import NavigationHistory
from .i18n import current_language as i18n_current_language, ntr, safe_tr, tr
from .theme_manager import ThemeManager
from atbcmder.utils.path_utils import expand_path
from atbcmder.utils.qt_utils import delete_thread_when_finished, is_thread_running, safe_qthread_cleanup

logger = logging.getLogger(__name__)
_INVALID_INDEX = QModelIndex()

# Re-exported so ``from atbcmder.core.fs_model import X`` keeps working after
# the issue #130 split.
from .fs_entry import (  # noqa: F401
    COLUMNS, COL_IDX, NUM_COLS, FileEntry, _COL_KEYS, _MACOS_DATA_PREFIX,
    _col_names, _fold_accents, _format_size, _get_owner, _owner_cache,
    _path_match_key,
)
from .fs_icons import (  # noqa: F401
    _ICON_CACHE_MAX, _PATH_ICON_CACHE_MAX, _THUMBNAIL_ICON_SIZE,
    _get_icon_provider, _get_thumb_mgr, _icon_cache_clear, _icon_for_entry,
    _category_icon_cache, _lru_get, _lru_set, _path_icon_cache,
    _thumbnail_for_entry, _type_icon_cache,
)
from .fs_loaders import (  # noqa: F401
    AttrPollWorker, ColorTagLoader, DirectoryLoader, IsDirChecker,
    _attr_key, scan_attr_snapshot, split_archive_vfs_path,
)

# Pre-resolved column indices, flags, alignments, and colors for paint hot paths.
_COL_NAME: int = COL_IDX["name"]
_COL_EXT: int = COL_IDX["ext"]
_COL_SIZE: int = COL_IDX["size"]
_COL_MODIFIED: int = COL_IDX["modified"]
_COL_PERMISSIONS: int = COL_IDX["permissions"]
_COL_OWNER: int = COL_IDX["owner"]
_COL_PATH: int = COL_IDX["path"]
_COL_COLOR_TAG: int = COL_IDX["color_tag"]

_ALIGN_LEFT: int = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
_ALIGN_RIGHT: int = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

_BASE_FLAGS: Qt.ItemFlag = (
    Qt.ItemFlag.ItemIsEnabled
    | Qt.ItemFlag.ItemIsSelectable
    | Qt.ItemFlag.ItemNeverHasChildren
)
_DRAG_FLAGS: Qt.ItemFlag = _BASE_FLAGS | Qt.ItemFlag.ItemIsDragEnabled
_DRAG_EDIT_FLAGS: Qt.ItemFlag = _DRAG_FLAGS | Qt.ItemFlag.ItemIsEditable

_COLOR_WHITE = QColor("#FFFFFF")
_FG_SELECTED_STYLISH_DARK = QColor("#99CCFF")
_FG_SELECTED_STYLISH_LIGHT = QColor("#004085")
_FG_LINK_DIR_LIGHT = QColor("#E74C3C")
_FG_LINK_DIR_DARK = QColor("#F1948A")
_FG_LINK_FILE_LIGHT = QColor("#2980B9")
_FG_LINK_FILE_DARK = QColor("#5DADE2")
_FG_DIR_LIGHT = QColor("#2C3E50")
_FG_DIR_DARK = QColor("#85C1E9")
_FG_FILE_LIGHT = QColor("#555555")
_FG_FILE_DARK = QColor("#D0D3D4")

_BG_ACT_SEL_LIGHT = QColor("#E67E22")
_BG_ACT_SEL_DARK = QColor("#CA6F1E")
_BG_SEL_LIGHT = QColor("#D35400")
_BG_SEL_DARK = QColor("#BA4A00")
_BG_ACT_LIGHT = QColor("#EAEDED")
_BG_ACT_DARK = QColor("#2C3E50")

_REAL_CONFIG_CLS = Config
_REAL_CONFIG_GET = Config.get

# A watcher refresh stats at most this many changed entries on the GUI thread;
# a bigger burst re-reads the whole folder on the loader thread instead.
_CHANGED_CHILDREN_LIMIT = 256


def _show_icons_enabled(cfg: Config) -> bool:
    """Read view/show_icons without per-cell Config.get lock overhead."""
    if (
        type(cfg) is _REAL_CONFIG_CLS
        and _REAL_CONFIG_CLS.get is _REAL_CONFIG_GET
        and "get" not in cfg.__dict__
    ):
        view = cfg._data.get("view")
        if isinstance(view, dict):
            return bool(view.get("show_icons", True))
        return True
    return bool(cfg.get("view", "show_icons", default=True))

def _safe_isdir_result(model_ref, path: str, is_dir: bool, push_history: bool, token: int, flat_view: bool | None = None) -> None:
    try:
        model_ref._on_isdir_result(path, is_dir, push_history, token, flat_view)
    except RuntimeError:
        pass


def _format_plural_status(template: str, fallback: str, *args: object) -> str:
    """Format a pluralized status template, falling back on malformed translations."""
    try:
        return template % args
    except (TypeError, ValueError):
        return fallback % args



def _color_tags_enabled(cfg: Config) -> bool:
    """Finder color tags are on: the setting is set and the OS has them (macOS)."""
    from atbcmder.platform.capabilities import feature_available
    return bool(cfg.get("view", "show_color_tags", default=False)) and feature_available("finder_color_tags")

@dataclass(frozen=True, slots=True)
class PanelSummaryStats:
    """Cached visible directory/file/size/selection statistics for a panel."""

    dir_count: int
    file_count: int
    total_size: int
    selected_count: int
    selected_size: int
    max_item_size: int


class FileSystemModel(QAbstractTableModel):
    path_changed = Signal(str)
    directory_entered = Signal(str)       # committed navigation to a different directory
    status_changed = Signal(str)
    summary_changed = Signal()
    load_error = Signal(str)
    model_error = Signal(str)
    loading_changed = Signal(bool)
    selection_changed = Signal(int, int)  # selected_count, total_count
    cursor_restored = Signal(int)         # new_row
    active_entry_changed = Signal()       # get_active_entry() may return a different or refreshed entry
    flat_view_changed = Signal(bool)      # emitted whenever _flat_view toggles
    color_tag_column_visibility_changed = Signal(bool)  # True = show, False = hide

    @property
    def _is_loading_flag(self) -> bool:
        return self._internal_is_loading_flag

    @_is_loading_flag.setter
    def _is_loading_flag(self, value: bool) -> None:
        old = self._internal_is_loading_flag
        self._internal_is_loading_flag = value
        if old != value:
            self.loading_changed.emit(value)

    """
    Table model that displays the contents of a single directory.
    Supports sorting, filtering, and background reloading.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.load_error.connect(self.model_error.emit)
        self._cfg = Config()
        self._path: str = ""
        self._all_entries: list[FileEntry] = []
        self._entries: list[FileEntry] = []
        self._summary_cache: PanelSummaryStats | None = None
        self.modelReset.connect(self._on_summary_invalidated)
        self.rowsInserted.connect(self._on_summary_invalidated)
        self.rowsRemoved.connect(self._on_summary_invalidated)
        self.layoutChanged.connect(self._on_summary_invalidated)
        self._filter_text: str = ""
        self._filter_options: QuickSearchOptions | None = None
        # Show > Show Custom Files mask (Issue #181), applied before the quick filter.
        self._file_mask: str = ""
        self._file_masks: list[str] = []
        self._selected: set[int] = set()   # row indices
        self._hidden_selected: list[FileEntry] = []  # selected but filtered out
        # Full paths to re-select after a reload that discards the listing
        # (flat-view toggle, rollback reload); row indices do not survive it.
        self._pending_selected_paths: set[str] | None = None
        self._loader: DirectoryLoader | None = None
        self._loader_token: int = 0
        self._internal_is_loading_flag = False        # incremented on every new load
        self._loading = False
        self._flat_view = False
        self._flat_roots: list[str] | None = None
        self._isdir_checkers: list[IsDirChecker] = []
        self._orphaned_loaders: list[DirectoryLoader] = []
        self._pending_entries: list[FileEntry] = []
        self._flat_capped = False
        self._flat_soft_cap: int = 0
        self._pending_focus_name: str = ""
        self._active_row = -1
        # Every internal cursor update ends in one of these signals, so chaining
        # them covers reloads, filters, sorting and resets for all view types.
        # set_active_row() and in-place metadata refreshes emit it themselves.
        self.cursor_restored.connect(self.active_entry_changed)
        self.modelReset.connect(self.active_entry_changed)
        self.layoutChanged.connect(self.active_entry_changed)
        self._sort_col = 0  # name
        self._sort_order = Qt.SortOrder.AscendingOrder
        self._history: list[str] = []
        self._history_pos: int = -1
        self._nav_history = NavigationHistory(max_size=20)
        # Consulted before every directory change (DC ``OnBeforeChangePath``);
        # returning False vetoes the change (used by locked tabs, issue #180).
        self.navigation_guard: Callable[[str], bool] | None = None
        # Last committed navigation state while a navigation is in flight (issue #114).
        self._nav_rollback: dict | None = None
        self.last_failed_path: str = ""
        self._watcher = DirWatcher(self)
        self._watcher.childrenChanged.connect(self._on_dir_changed)
        # Bumped whenever a watch on the current folder starts. A listing whose
        # scan began under the live watch (same epoch) has had every later
        # change reported, so a refresh may update just the changed entries.
        self._watch_epoch = 0
        self._loading_epoch: tuple[int, int | None] = (0, None)  # (loader token, epoch at scan start)
        self._listing_epoch: int | None = None  # epoch the displayed listing was scanned under
        # Children reported changed since the listing was read; None when only
        # a full re-read is safe.
        self._changed_children: set[str] | None = set()
        self._thumbnail_mode = False
        self._filter_reset_in_progress = False
        self._thumb_mgr = None  # shared ThumbnailManager, connected on first use
        # Coalesce thumbnail_ready bursts into a single column-0 repaint.
        self._thumb_repaint_timer = QTimer(self)
        # Paths whose thumbnails arrived since the last repaint tick.
        self._thumb_dirty_paths: set[str] = set()
        # (language, translated column headers) for headerData().
        self._header_names_cache: tuple[str, list[str]] | None = None
        self._thumb_repaint_timer.setSingleShot(True)
        self._thumb_repaint_timer.setInterval(50)
        self._thumb_repaint_timer.timeout.connect(self._emit_thumbnail_repaint)
        self._calc_in_progress = False  # suppress watcher refreshes during dir-size calc
        # Space-key folder sizing runs off the GUI thread (issue #231).
        self._dir_size_calc = None  # DirSizeCalculator, created on first use
        self._dir_size_pending: set[str] = set()
        # A results tab hidden behind another tab is not re-checked on every
        # refresh; it is marked stale and refreshed when shown (issue #231).
        # Any hidden tab also pauses its 30 s attribute/color-tag polling (#397).
        self._results_visible = True
        # An app-activation refresh that arrived while the tab was hidden.
        self._deferred_app_refresh = False
        self._results_refresh_pending = False
        self._file_op_in_progress = False  # suppress watcher refreshes during file ops
        self._muted_paths: set[str] = set()  # paths muted from dir_watcher events
        self._is_navigation = True        # True for navigate_to, False for watcher refresh
        self._is_path_navigation = True   # True when navigating to a new path (clears selection)
        self._is_editing = False
        self._semantic_snapshot: tuple[
            list[FileEntry], list[FileEntry], set[int], int, str,
            QuickSearchOptions | None,
        ] | None = None
        self._semantic_query = ""
        # Debounce timer: coalesce rapid watcher events (e.g. while scrolling)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(400)   # ms
        self._refresh_timer.timeout.connect(self._on_refresh_timer)
        
        self._app_is_active = True
        self._is_active_panel = True
        self._is_shut_down = False
        self._attr_poll_timer = QTimer(self)
        self._attr_poll_timer.timeout.connect(self._poll_attributes)
        self._last_attr_snapshot: dict[str, tuple[int, float]] = {}
        self._attr_poll_worker: AttrPollWorker | None = None
        # Bumped on every navigation/retire so stale poll results are dropped.
        self._attr_poll_generation: int = 0
        # We don't store them in self._isdir_checkers anymore to avoid parenting them to the model,
        # but we track them globally or rely on their finished signal.
        self._nav_token: int = 0
        # A checker may still be retiring after it has delivered its result.
        # Only a pending result for the latest navigation keeps loading active.
        self._pending_nav_token: int | None = None
        self.apply_auto_refresh_config()
        # Color tag feature flag — read from config (default OFF)
        self._color_tag_enabled: bool = bool(
            _color_tags_enabled(self._cfg)
        )
        # Color tag cache + background loader (Issues #21/#22)
        self._color_tag_cache: dict[str, list[str]] = {}
        self._tag_loader: ColorTagLoader | None = None
        # Bumped whenever a loader is retired so late results are discarded.
        self._tag_generation: int = 0
        self._poll_tag_loader: ColorTagLoader | None = None
        self._poll_tag_generation: int = 0
        # path -> row snapshot for the in-flight viewport color-tag poll.
        self._poll_tag_rows: dict[str, int] = {}
        # Live-sync polling timer (Issue #24); only starts if feature is enabled
        self._color_tag_poll_timer = QTimer(self)
        self._color_tag_poll_timer.setSingleShot(False)
        self._color_tag_poll_timer.timeout.connect(self._poll_color_tags)
        if self._color_tag_enabled:
            self._apply_color_tag_poll_config()

    # ------------------------------------------------------------------
    # Qt model interface
    # ------------------------------------------------------------------

    @property
    def filter_reset_in_progress(self) -> bool:
        """True while a quick-filter change is resetting the model."""
        return self._filter_reset_in_progress

    @property
    def file_op_in_progress(self) -> bool:
        return self._file_op_in_progress

    def set_file_op_in_progress(self, in_progress: bool) -> None:
        self._file_op_in_progress = in_progress
        if in_progress:
            self._refresh_timer.stop()
            self._attr_poll_timer.stop()
            watched = self._watcher.directories()
            if watched:
                self._watcher.removePaths(watched)
        else:
            self.apply_auto_refresh_config()

    # ------------------------------------------------------------------
    # Color tag background loading + live-sync polling (Issues #21/#22/#24)
    # ------------------------------------------------------------------

    def _start_tag_loader(self) -> None:
        """Cancel any running ColorTagLoader and start a new one for current entries.

        No-op when the color tag feature is disabled in config.
        """
        # Always re-sync enabled flag with config
        self._color_tag_enabled = bool(
            _color_tags_enabled(self._cfg)
        )
        if not self._color_tag_enabled or sys.platform != "darwin":
            self._retire_tag_loader()
            self._retire_poll_tag_loader()
            self._color_tag_cache.clear()
            self._color_tag_poll_timer.stop()
            self.color_tag_column_visibility_changed.emit(False)
            return
        self._retire_tag_loader()
        self._retire_poll_tag_loader()
        self._color_tag_cache.clear()
        entries = list(self._entries)
        loader = ColorTagLoader(entries, self)
        loader.tags_ready.connect(
            functools.partial(self._on_tags_ready_for_generation, self._tag_generation)
        )
        self._tag_loader = loader
        loader.start()

    def _retire_tag_loader(self) -> None:
        """Supersede the current tag loader without blocking the GUI thread.

        The old loader is silenced, asked to stop, detached from the model and
        kept alive (via ``delete_thread_when_finished``) until its native thread
        ends.  Bumping the generation discards any result already queued.
        """
        self._tag_generation += 1
        loader = self._tag_loader
        self._tag_loader = None
        if loader is None:
            return
        try:
            loader.blockSignals(True)
            loader.requestInterruption()
            loader.setParent(None)
        except RuntimeError:
            return
        delete_thread_when_finished(loader)

    def _retire_poll_tag_loader(self) -> None:
        """Supersede any running periodic viewport color-tag poll loader."""
        self._poll_tag_generation += 1
        loader = getattr(self, "_poll_tag_loader", None)
        self._poll_tag_loader = None
        if loader is None:
            return
        try:
            loader.blockSignals(True)
            loader.requestInterruption()
            loader.setParent(None)
        except RuntimeError:
            return
        delete_thread_when_finished(loader)

    def _on_tags_ready_for_generation(self, generation: int, tags: dict) -> None:
        """Accept *tags* only if they come from the loader of the current generation."""
        if generation != self._tag_generation:
            return
        self._on_tags_ready(tags)

    def _on_tags_ready(self, tags: dict) -> None:
        """Receive completed tag dict; update cache, auto-show/hide column, control polling.

        - If any file has a tag → show col 7 + start polling
        - If no files have tags  → hide col 7 + stop polling (saves CPU)
        """
        # Untagged files are the common case; keep only non-empty tag lists.
        self._color_tag_cache.update({path: value for path, value in tags.items() if value})
        col = COL_IDX.get("color_tag", 7)

        # Determine whether any file in the current view has a tag
        has_any_tag = any(
            v for v in self._color_tag_cache.values() if v
        )
        self.color_tag_column_visibility_changed.emit(has_any_tag)

        if self._color_tag_enabled:
            self._apply_color_tag_poll_config()
        else:
            self._color_tag_poll_timer.stop()

        if self._entries:
            top_left = self.index(0, col)
            bottom_right = self.index(len(self._entries) - 1, col)
            self.dataChanged.emit(top_left, bottom_right, [])

    def _apply_color_tag_poll_config(self) -> None:
        """Read config and start/stop the color tag polling timer accordingly."""
        if not self._color_tag_enabled or sys.platform != "darwin" or not self._results_visible:
            self._color_tag_poll_timer.stop()
            return
        cfg = Config()
        interval_ms: int = int(cfg.get("view", "color_tag_sync_interval_ms", default=30000))
        if interval_ms <= 0:
            self._color_tag_poll_timer.stop()
        else:
            self._color_tag_poll_timer.stop()
            self._color_tag_poll_timer.start(interval_ms)

    # Viewport range injected by FilePanel so polling is restricted to visible rows
    _viewport_rows: tuple[int, int] | None = None

    def set_viewport_rows(self, first: int, last: int) -> None:
        """Called by FilePanel after scroll/resize to inform the model of visible rows."""
        self._viewport_rows = (first, last)

    def _poll_color_tags(self) -> None:
        """Polling tick: re-read tags asynchronously for currently visible (viewport) rows.

        Skips when app is inactive, feature is disabled, or a poll worker is active.
        """
        if not self._app_is_active or not self._color_tag_enabled:
            return
        if sys.platform != "darwin":
            return
        if is_thread_running(getattr(self, "_poll_tag_loader", None)):
            return

        vp = self._viewport_rows
        if vp:
            start = max(0, vp[0])
            end = min(vp[1] + 1, len(self._entries))
            rows_to_check = range(start, end)
        else:
            rows_to_check = range(len(self._entries))

        slice_entries = []
        polled_rows: dict[str, int] = {}
        for row in rows_to_check:
            entry = self._entries[row]
            if entry.name == "..":
                continue
            path = getattr(entry, "path", None) or getattr(entry, "full_path", None)
            if not path or path.startswith("vfs://"):
                continue
            slice_entries.append(entry)
            polled_rows[path] = row

        if not slice_entries:
            return

        self._poll_tag_generation += 1
        generation = self._poll_tag_generation
        self._poll_tag_rows = polled_rows
        loader = ColorTagLoader(slice_entries, self)
        loader.tags_ready.connect(
            functools.partial(self._on_poll_tags_ready, generation)
        )
        loader.finished.connect(lambda l=loader: self._on_poll_loader_finished(l))
        self._poll_tag_loader = loader
        loader.start()

    def _on_poll_loader_finished(self, loader: ColorTagLoader) -> None:
        if self._poll_tag_loader is loader:
            self._poll_tag_loader = None
        delete_thread_when_finished(loader)

    def _on_poll_tags_ready(self, generation: int, tags: dict) -> None:
        if generation != self._poll_tag_generation:
            return
        col = COL_IDX.get("color_tag", 7)
        changed_paths: list[str] = []
        for path, new_tags in tags.items():
            if new_tags == self._color_tag_cache.get(path, []):
                continue
            if new_tags:
                self._color_tag_cache[path] = new_tags
            else:
                self._color_tag_cache.pop(path, None)
            changed_paths.append(path)

        changed_rows = [
            row for row in (self._row_for_polled_path(path) for path in changed_paths)
            if row is not None
        ]

        for row in changed_rows:
            idx = self.index(row, col)
            self.dataChanged.emit(idx, idx, [])

        if changed_rows:
            has_any_tag = any(v for v in self._color_tag_cache.values() if v)
            self.color_tag_column_visibility_changed.emit(has_any_tag)

    def _row_for_polled_path(self, path: str) -> int | None:
        """Resolve *path* to its row using the rows recorded by the last poll.

        Falls back to a scan only when the listing changed since the poll started.
        """
        row = self._poll_tag_rows.get(path)
        entries = self._entries
        if row is not None and row < len(entries):
            entry = entries[row]
            if (getattr(entry, "path", None) or getattr(entry, "full_path", None)) == path:
                return row
        for index, entry in enumerate(entries):
            if (getattr(entry, "path", None) or getattr(entry, "full_path", None)) == path:
                return index
        return None

    def apply_auto_refresh_config(self) -> None:
        cfg = Config()
        if cfg.get("auto_refresh", "watch_attributes_change"):
            interval = cfg.get("auto_refresh", "attr_poll_interval", default=30)
            self._attr_poll_timer.stop()
            if self._flat_view or not os.path.isdir(self._path) or self._is_path_excluded(self._path) or self._file_op_in_progress:
                pass
            else:
                self._update_attr_snapshot()
                self._attr_poll_timer.setInterval(interval * 1000)
                if self._results_visible:
                    self._attr_poll_timer.start()
        else:
            self._attr_poll_timer.stop()
        self._update_watcher_path()

    def apply_color_tag_config(self) -> None:
        """Re-read show_color_tags from config and apply immediately.

        Called by main_window._apply_options_changes() after the user saves
        preferences. Updates _color_tag_enabled, emits the column visibility
        signal so FilePanel shows/hides col 7 without a directory reload, and
        starts or stops the polling timer accordingly.
        """
        cfg = Config()
        enabled = bool(_color_tags_enabled(cfg))
        self._color_tag_enabled = enabled

        if not enabled:
            # Stop polling and tell the panel to hide the column immediately
            self._retire_tag_loader()
            self._color_tag_cache.clear()
            self._color_tag_poll_timer.stop()
            self.color_tag_column_visibility_changed.emit(False)
            return

        # Always re-apply polling interval immediately
        self._apply_color_tag_poll_config()

        # Feature enabled: re-scan or update visibility
        has_tags = any(v for v in self._color_tag_cache.values() if v)
        if has_tags:
            self.color_tag_column_visibility_changed.emit(True)
        else:
            self._start_tag_loader()

    def _update_watcher_path(self) -> None:
        watched = set(self._watcher.directories())
        if self._is_shut_down:
            self._refresh_timer.stop()
            if watched:
                self._watcher.removePaths(list(watched))
            return
        should_watch = (
            not self._flat_view
            and os.path.isdir(self._path)
            and not self._file_op_in_progress
            and not self._is_path_excluded(self._path)
        )
        cfg = Config()
        if not cfg.get("auto_refresh", "watch_file_name_change"):
            should_watch = False

        if cfg.get("auto_refresh", "watch_only_foreground") and not self._app_is_active:
            should_watch = False

        if should_watch:
            if watched != {self._path}:
                if watched:
                    self._watcher.removePaths(list(watched))
                    self._refresh_timer.stop()
                self._watcher.addPath(self._path)
                self._watch_epoch += 1
        else:
            self._refresh_timer.stop()
            if watched:
                self._watcher.removePaths(list(watched))

    def set_app_active(self, active: bool) -> None:
        if self._is_shut_down:
            return
        self._app_is_active = active
        cfg = Config()
        if cfg.get("auto_refresh", "watch_only_foreground"):
            if active and cfg.get("auto_refresh", "watch_attributes_change"):
                if not self._results_visible:
                    # Hidden tab: refresh once when it is shown instead of now.
                    self._deferred_app_refresh = True
                elif not self._flat_view and os.path.isdir(self._path) and not self._is_path_excluded(self._path) and not self._file_op_in_progress:
                    self._update_attr_snapshot()
                    self._attr_poll_timer.start()
                    self._do_refresh()
            else:
                self._attr_poll_timer.stop()
        self._update_watcher_path()

    def _update_attr_snapshot(self) -> None:
        self._last_attr_snapshot = {
            e.name: _attr_key(e.is_dir, e.size, e.mtime)
            for e in self._all_entries if e.name != ".."
        }

    def _poll_attributes(self) -> None:
        """Timer tick: start a background scan; the result is compared on the GUI thread."""
        if self._flat_view or self.is_loading or self._calc_in_progress or self._is_editing or self._file_op_in_progress:
            return

        cfg = Config()
        if cfg.get("auto_refresh", "watch_only_foreground") and not self._app_is_active:
            return

        if "://" in self._path or self._is_path_excluded(self._path):
            return
        if self._attr_poll_worker is not None:
            return  # previous scan still running (slow disk): skip this tick

        worker = AttrPollWorker(self._attr_poll_generation, self._path, self.show_hidden, self)
        worker.scanned.connect(self._on_attr_poll_result)
        worker.finished.connect(functools.partial(self._on_attr_poll_finished, worker))
        self._attr_poll_worker = worker
        worker.start()

    def _on_attr_poll_finished(self, worker: AttrPollWorker) -> None:
        if self._attr_poll_worker is worker:
            self._attr_poll_worker = None
        try:
            worker.deleteLater()
        except RuntimeError:
            pass

    def _retire_attr_poll_worker(self) -> None:
        """Supersede a running poll scan without blocking the GUI thread."""
        self._attr_poll_generation += 1
        worker = self._attr_poll_worker
        self._attr_poll_worker = None
        if worker is None:
            return
        try:
            worker.blockSignals(True)
            worker.requestInterruption()
            worker.setParent(None)
        except RuntimeError:
            return
        delete_thread_when_finished(worker)

    def _on_attr_poll_result(self, generation: int, path: str, snapshot: object) -> None:
        if generation != self._attr_poll_generation or path != self._path:
            return
        if snapshot is None:
            return  # unreadable/vanished dir: the watcher/load-error path handles it
        if self._flat_view or self.is_loading or self._calc_in_progress or self._is_editing or self._file_op_in_progress:
            return
        if snapshot != self._last_attr_snapshot:
            self._do_refresh()

    def _is_path_excluded(self, path: str) -> bool:
        cfg = Config()
        if not cfg.get("auto_refresh", "watch_exclude_dirs"):
            return False
        excludes_raw = cfg.get("auto_refresh", "exclude_dirs_list", default="").splitlines()
        excludes = [x.strip() for x in excludes_raw if x.strip()]
        if not excludes:
            return False

        norm_path = os.path.normpath(os.path.abspath(path))
        if sys.platform in ("darwin", "win32"):
            norm_path_cmp = norm_path.lower()
        else:
            norm_path_cmp = norm_path

        for excl in excludes:
            norm_excl = os.path.normpath(os.path.abspath(excl))
            if sys.platform in ("darwin", "win32"):
                norm_excl_cmp = norm_excl.lower()
            else:
                norm_excl_cmp = norm_excl

            if norm_path_cmp == norm_excl_cmp or norm_path_cmp.startswith(norm_excl_cmp + os.sep):
                return True
        return False

    def shutdown(self) -> None:
        """Cancel and wait for all background loaders to prevent QThread destroyed while running."""
        self._is_shut_down = True
        self._nav_token += 1
        self.cancel_dir_size_jobs()
        try:
            self._attr_poll_timer.stop()
            self._retire_attr_poll_worker()
            self._thumb_repaint_timer.stop()
            if self._thumb_mgr is not None:
                try:
                    self._thumb_mgr.thumbnail_ready.disconnect(self._on_thumbnail_ready)
                except (RuntimeError, TypeError):
                    pass
                self._thumb_mgr = None
            self._refresh_timer.stop()
            self._color_tag_poll_timer.stop()
        except (TypeError, RuntimeError, AttributeError):
            pass

        if getattr(self, "_tag_loader", None) is not None:
            tag_loader = self._tag_loader
            self._tag_loader = None
            try:
                tag_loader.blockSignals(True)
            except Exception as exc:
                logger.debug("Tag loader blockSignals failed during shutdown: %s", exc)
            safe_qthread_cleanup(tag_loader, wait_ms=200)

        if getattr(self, "_poll_tag_loader", None) is not None:
            poll_loader = self._poll_tag_loader
            self._poll_tag_loader = None
            try:
                poll_loader.blockSignals(True)
            except Exception as exc:
                logger.debug("Poll tag loader blockSignals failed during shutdown: %s", exc)
            safe_qthread_cleanup(poll_loader, wait_ms=200)
        self._color_tag_cache.clear()
        self._poll_tag_rows = {}

        try:
            self._watcher.blockSignals(True)
            dirs = self._watcher.directories()
            if dirs:
                self._watcher.removePaths(dirs)
        except Exception as exc:
            logger.debug("Watcher cleanup failed during shutdown: %s", exc)

        if self._loader is not None:
            loader = self._loader
            self._loader = None
            try:
                loader.blockSignals(True)
                loader.cancel()
            except Exception as exc:
                logger.debug("Loader cleanup failed during shutdown: %s", exc)
            safe_qthread_cleanup(loader, wait_ms=200)

        for loader in list(self._orphaned_loaders):
            try:
                loader.blockSignals(True)
                loader.cancel()
            except Exception as exc:
                logger.debug("Orphaned loader cleanup failed during shutdown: %s", exc)
            safe_qthread_cleanup(loader, wait_ms=200)
        self._orphaned_loaders.clear()

        for checker in list(self._isdir_checkers):
            try:
                checker.blockSignals(True)
            except Exception as exc:
                logger.debug("IsDirChecker cleanup failed during shutdown: %s", exc)
            safe_qthread_cleanup(checker, wait_ms=100)
        self._isdir_checkers.clear()

        # Clear large data structures and entry lists to free memory immediately
        self._all_entries.clear()
        self._entries.clear()
        self._summary_cache = None
        self._pending_entries.clear()
        self._last_attr_snapshot.clear()
        self._semantic_snapshot = None
        self._selected.clear()
        self._hidden_selected = []

    def cleanup(self) -> None:
        self.shutdown()

    def __del__(self) -> None:
        if sys.is_finalizing():
            return
        try:
            self.shutdown()
        except Exception as exc:
            logger.debug("FileSystemModel.__del__ shutdown skipped: %s", exc)  # never raise from a destructor

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid():
            return 0  # flat table: items have no children
        return len(self._entries)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.isValid():
            return 0
        return NUM_COLS

    def _header_names(self) -> list[str]:
        """Translated column headers, rebuilt only when the UI language changes."""
        lang = i18n_current_language()
        cached = self._header_names_cache
        if cached is None or cached[0] != lang:
            cached = (lang, _col_names())
            self._header_names_cache = cached
        return cached[1]

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                names = self._header_names()
                if 0 <= section < len(names):
                    return names[section]
            elif role == Qt.ItemDataRole.TextAlignmentRole:
                return _ALIGN_RIGHT if section == _COL_SIZE else _ALIGN_LEFT
        return None

    def match(self, start: QModelIndex, role: int, value: object, hits: int = 1, flags: Qt.MatchFlag = Qt.MatchFlag.MatchStartsWith | Qt.MatchFlag.MatchWrap) -> list[QModelIndex]:
        if role == Qt.ItemDataRole.DisplayRole and isinstance(value, str):
            text = value.lower()
            results = []
            start_row = start.row()
            total_rows = self.rowCount()
            if total_rows == 0:
                return []
                
            for i in range(total_rows):
                row = (start_row + i) % total_rows
                if not (flags & Qt.MatchFlag.MatchWrap) and start_row + i >= total_rows:
                    break
                    
                entry = self.entry_at(row)
                if not entry:
                    continue
                
                matched = False
                name_l = entry.name.lower()
                pinyin_l = entry.pinyin_initials
                
                if flags & Qt.MatchFlag.MatchStartsWith:
                    matched = name_l.startswith(text) or pinyin_l.startswith(text)
                elif flags & Qt.MatchFlag.MatchContains:
                    matched = (text in name_l) or (text in pinyin_l)
                elif flags & Qt.MatchFlag.MatchExactly:
                    matched = (name_l == text) or (pinyin_l == text)
                else:
                    # fallback to startsWith if nothing specified
                    matched = name_l.startswith(text) or pinyin_l.startswith(text)
                    
                if matched:
                    results.append(self.index(row, start.column()))
                    if len(results) >= hits and hits != -1:
                        break
                        
            if results:
                return results
                
        return super().match(start, role, value, hits, flags)

    def _icon_for_row(self, entry: FileEntry) -> object:
        """Return the icon or thumbnail for *entry* honoring view/show_icons."""
        if not _show_icons_enabled(self._cfg):
            return None
        if self._thumbnail_mode:
            thumb = _thumbnail_for_entry(entry)
            if thumb is not None:
                return thumb
            return _icon_for_entry(entry, large=True)
        return _icon_for_entry(entry)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        row = index.row()
        entries = self._entries
        if row >= len(entries):
            return None
        entry = entries[row]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole or role == Qt.ItemDataRole.EditRole:
            # Color tag column: return cached tag list (never blocks — loaded in background)
            if col == _COL_COLOR_TAG:
                path = entry.path or getattr(entry, "full_path", None)
                if path:
                    return self._color_tag_cache.get(path, [])
                return []
            return self._cell_text(entry, col)

        if role == Qt.ItemDataRole.DecorationRole:
            if col != _COL_NAME:
                return None
            return self._icon_for_row(entry)

        if role == Qt.ItemDataRole.TextAlignmentRole:
            return _ALIGN_RIGHT if col == _COL_SIZE else _ALIGN_LEFT

        if role == Qt.ItemDataRole.BackgroundRole:
            tm = ThemeManager._instance
            if tm is None:
                tm = ThemeManager.instance()
            if tm._current_theme == "stylish":
                return None
            is_dark = tm.is_dark()
            is_sel = row in self._selected
            is_act = (row == self._active_row) and self._is_active_panel
            if is_sel and is_act:
                return _BG_ACT_SEL_DARK if is_dark else _BG_ACT_SEL_LIGHT
            if is_sel:
                return _BG_SEL_DARK if is_dark else _BG_SEL_LIGHT
            if is_act:
                return _BG_ACT_DARK if is_dark else _BG_ACT_LIGHT
            return None

        if role == Qt.ItemDataRole.ForegroundRole:
            tm = ThemeManager._instance
            if tm is None:
                tm = ThemeManager.instance()
            theme = tm._current_theme
            is_dark = tm.is_dark()
            if row in self._selected:
                if theme == "stylish":
                    if row == self._active_row and self._is_active_panel:
                        return _COLOR_WHITE
                    return _FG_SELECTED_STYLISH_DARK if is_dark else _FG_SELECTED_STYLISH_LIGHT
                return _COLOR_WHITE
            if entry.is_link:
                if entry.is_dir:
                    return _FG_LINK_DIR_DARK if is_dark else _FG_LINK_DIR_LIGHT
                return _FG_LINK_FILE_DARK if is_dark else _FG_LINK_FILE_LIGHT
            if entry.is_dir:
                return _FG_DIR_DARK if is_dark else _FG_DIR_LIGHT
            return _FG_FILE_DARK if is_dark else _FG_FILE_LIGHT

        if role == Qt.ItemDataRole.UserRole:
            return entry

        if role == Qt.ItemDataRole.ToolTipRole and col == _COL_COLOR_TAG:
            path = entry.path or getattr(entry, "full_path", None)
            tags = self._color_tag_cache.get(path, []) if path else []
            if tags:
                from atbcmder.platform.macos_color_tags import localize_tag_name
                names = [loc for t in tags if t and (loc := localize_tag_name(t))]
                if names:
                    return ", ".join(names)
            return tr("No tag")

        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        row = index.row()
        entries = self._entries
        if row < len(entries) and entries[row].name != "..":
            return _DRAG_EDIT_FLAGS if index.column() == _COL_NAME else _DRAG_FLAGS
        return _BASE_FLAGS

    def setData(self, index: QModelIndex, value: object, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if role == Qt.ItemDataRole.EditRole and index.isValid():
            row, col = index.row(), index.column()
            if col == COL_IDX.get("name", 0) and 0 <= row < len(self._entries):
                entry = self._entries[row]
                if entry.name == ".." or value is None:
                    return False
                new_name = str(value).strip()
                if not new_name or new_name == entry.name:
                    return False
                if new_name in (".", "..") or "/" in new_name or "\\" in new_name or "\x00" in new_name:
                    self.model_error.emit(tr("Enter a valid file name without path separators."))
                    return False
                from .file_ops import rename_file
                from atbcmder.vfs.vfs_manager import sibling_path
                # The entry's own directory, not the panel path: in flat,
                # search and semantic views they differ (issue #230).
                old_path = entry.path
                old_name = entry.name
                new_path = sibling_path(old_path, new_name)
                res = rename_file(old_path, new_path)
                if res.success:
                    entry.name = new_name
                    entry.path = new_path
                    entry.is_hidden = new_name.startswith(".")
                    entry._pinyin = None
                    entry._pinyin_full = None
                    _path_icon_cache.pop(old_path, None)
                    if old_path in self._color_tag_cache:
                        self._color_tag_cache[new_path] = self._color_tag_cache.pop(old_path)
                    if old_path in self._dir_size_pending:
                        self._dir_size_pending.discard(old_path)
                        self._dir_size_pending.add(new_path)
                    if old_name in self._last_attr_snapshot:
                        self._last_attr_snapshot[new_name] = self._last_attr_snapshot.pop(old_name)
                    self._emit_row_changed(row)
                    return True
                else:
                    from PySide6.QtWidgets import QApplication, QMessageBox
                    parent = QApplication.activeModalWidget() or QApplication.activeWindow()
                    QMessageBox.critical(parent, tr("Error"), res.message)
                    return False
        return False

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_col = column
        self._sort_order = order
        self.layoutAboutToBeChanged.emit()
        old_entries = list(self._entries)
        selected_objs = [old_entries[r] for r in self._selected if 0 <= r < len(old_entries)]
        active_obj = old_entries[self._active_row] if 0 <= self._active_row < len(old_entries) else None
        persistent = self.persistentIndexList()
        persistent_objs = [old_entries[i.row()] if 0 <= i.row() < len(old_entries) else None for i in persistent]
        self._sort_entries()
        # Selection/cursor are row numbers: remap them by entry identity.
        new_row = {id(e): i for i, e in enumerate(self._entries)}
        self._selected = {new_row[id(e)] for e in selected_objs if id(e) in new_row}
        if active_obj is not None and id(active_obj) in new_row:
            self._active_row = new_row[id(active_obj)]
        if persistent:
            self.changePersistentIndexList(persistent, [
                self.index(new_row[id(o)], i.column()) if o is not None and id(o) in new_row else QModelIndex()
                for i, o in zip(persistent, persistent_objs, strict=True)
            ])
        self.layoutChanged.emit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def current_path(self) -> str:
        return self._path

    @property
    def is_semantic_results(self) -> bool:
        return self._semantic_snapshot is not None

    @property
    def is_search_results(self) -> bool:
        return self._path.startswith("search://")

    @property
    def entries(self) -> list[FileEntry]:
        return self._entries

    @property
    def selected_indices(self) -> set[int]:
        return self._selected

    def is_selected(self, row: int) -> bool:
        """Return True if row is currently selected."""
        return row in self._selected

    def selected_entries(self) -> list[FileEntry]:
        return [self._entries[i] for i in sorted(self._selected) if i < len(self._entries)]

    @property
    def active_row(self) -> int:
        return self._active_row

    def entry_at(self, row: int) -> FileEntry | None:
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def _invalidate_summary_cache(self, *, emit: bool = True) -> None:
        self._summary_cache = None
        if emit and not self._is_shut_down:
            self.summary_changed.emit()

    def _on_summary_invalidated(self, *_args: object) -> None:
        self._invalidate_summary_cache(emit=True)

    def summary_stats(self) -> PanelSummaryStats:
        """Return cached directory/file/size/selection statistics for visible entries."""
        cached = self._summary_cache
        if cached is not None:
            return cached
        entries = self._entries
        dir_count = 0
        file_count = 0
        total_size = 0
        max_item_size = 0
        for entry in entries:
            if entry.name == "..":
                continue
            if entry.is_dir:
                dir_count += 1
            else:
                file_count += 1
            size = entry.size
            if size > 0:
                total_size += size
                if size > max_item_size:
                    max_item_size = size
        selected_count = 0
        selected_size = 0
        n_entries = len(entries)
        for row in self._selected:
            if 0 <= row < n_entries:
                entry = entries[row]
                if entry.name == "..":
                    continue
                selected_count += 1
                if entry.size > 0:
                    selected_size += entry.size
        stats = PanelSummaryStats(
            dir_count=dir_count,
            file_count=file_count,
            total_size=total_size,
            selected_count=selected_count,
            selected_size=selected_size,
            max_item_size=max_item_size,
        )
        self._summary_cache = stats
        return stats

    def max_visible_size(self) -> int:
        """Return the maximum positive entry size among visible entries (excluding '..')."""
        return self.summary_stats().max_item_size

    def set_entry_size(
        self,
        row: int,
        size: int,
        *,
        only_if_eq: int | None = None,
        emit_signals: bool = True,
        full_row: bool = False,
    ) -> None:
        """Update *row*'s size, invalidate summary stats, and notify views."""
        if not (0 <= row < len(self._entries)):
            return
        entry = self._entries[row]
        if only_if_eq is not None and entry.size != only_if_eq:
            return
        entry.size = size
        self._invalidate_summary_cache(emit=False)
        if not emit_signals:
            return
        if full_row:
            self._emit_row_changed(row)
        else:
            idx = self.index(row, _COL_SIZE)
            self.dataChanged.emit(idx, idx)
        self.summary_changed.emit()
        if row in self._selected:
            self.update_status()

    def set_entry_size_by_path(
        self,
        path: str,
        size: int,
        *,
        hint_row: int = -1,
        only_if_eq: int | None = None,
        emit_signals: bool = True,
        full_row: bool = False,
    ) -> bool:
        """Update the size of the visible entry matching *path*; return True if updated."""
        row = hint_row
        if not (0 <= row < len(self._entries) and self._entries[row].path == path):
            row = next(
                (i for i, entry in enumerate(self._entries) if entry.path == path),
                -1,
            )
        if row < 0:
            return False
        if only_if_eq is not None and self._entries[row].size != only_if_eq:
            return False
        self.set_entry_size(
            row,
            size,
            emit_signals=emit_signals,
            full_row=full_row,
        )
        return True

    def index_of_name(self, name: str) -> int:
        for i, e in enumerate(self._entries):
            if e.name == name:
                return i
        return -1

    def request_focus(self, name: str) -> None:
        """Request that the given entry name be focused upon the next load or refresh."""
        self._pending_focus_name = name

    def navigate_to(self, path: str, push_history: bool = True, flat_view: bool | None = None,
                    _history_snapshot: tuple | None = None, bypass_guard: bool = False) -> None:
        """Change the directory. Does nothing if already there.

        The change is committed only once the listing loads; if the target turns
        out not to be a directory or cannot be read, the model rolls back to the
        last directory that was displayed successfully (issue #114).

        ``navigation_guard`` may veto the change (locked tabs, issue #180) unless
        *bypass_guard* is set (error fallbacks for vanished directories).
        """
        if self.is_semantic_results:
            self.exit_semantic_results()
        if path.startswith("search://"):
            self._pending_focus_name = ""
            return
        is_vfs = path.startswith("vfs://")
        if not is_vfs:
            path = os.path.normpath(expand_path(path))

        if self._path == path and flat_view is None:
            return

        guard = self.navigation_guard
        if guard is not None and not bypass_guard and self._path != path and not guard(path):
            # A focus request belongs to this navigation only; left set, it
            # would hijack the cursor of the next unrelated load (issue #230).
            self._pending_focus_name = ""
            if _history_snapshot is not None:
                # history_back/forward already moved the cursor: undo that.
                self._nav_history.restore(_history_snapshot)
            return

        self._begin_navigation(_history_snapshot)
        self._retire_attr_poll_worker()
        self.cancel_dir_size_jobs()
        if self._thumb_mgr is not None and self._path:
            self._thumb_mgr.cancel_pending(self._path)
        self._nav_token += 1
        token = self._nav_token
        self._pending_nav_token = token
        self._is_loading_flag = True

        if is_vfs:
            self._on_isdir_result(path, True, push_history, token, flat_view)
        else:
            checker = IsDirChecker(path)
            checker.result_ready.connect(
                lambda p, is_d, ph=push_history, t=token, fv=flat_view, m=self: _safe_isdir_result(m, p, is_d, ph, t, fv)
            )
            checker.finished.connect(
                lambda ch=checker: self._remove_isdir_checker(ch)
            )
            self._isdir_checkers.append(checker)
            checker.start()

    def _begin_navigation(self, history_snapshot: tuple | None = None) -> None:
        """Remember the last committed state unless a navigation is already pending."""
        if self._nav_rollback is not None:
            return  # keep the state that was actually displayed
        self._nav_rollback = {
            "path": self._path,
            "flat_view": self._flat_view,
            "flat_roots": list(self._flat_roots) if self._flat_roots is not None else None,
            "selected": set(self._selected),
            "hidden_selected": list(self._hidden_selected),
            "selected_paths": self._selection_paths(),
            "filter_text": self._filter_text,
            "history": history_snapshot if history_snapshot is not None else self._nav_history.snapshot(),
        }

    def _rollback_navigation(self, failed_path: str) -> None:
        """Undo an uncommitted navigation to *failed_path* after it could not be loaded."""
        rb = self._nav_rollback
        self._nav_rollback = None
        self.last_failed_path = failed_path
        if rb is None:
            return
        self._nav_history.restore(rb["history"])
        self._nav_history.discard(failed_path)
        flat_changed = rb["flat_view"] != self._flat_view
        rb_roots = rb.get("flat_roots")
        roots_changed = rb_roots != self._flat_roots
        self._flat_roots = list(rb_roots) if rb_roots is not None else None
        if flat_changed:
            self._flat_view = rb["flat_view"]
            if self._flat_view:
                self._attr_poll_timer.stop()  # attribute polling is off in flat view
            self.flat_view_changed.emit(self._flat_view)
        old_path = rb["path"]
        if not old_path:
            # First load failed: never show a listing that does not belong to the path.
            self.beginResetModel()
            self._all_entries = []
            self._entries = []
            self._selected.clear()
            self._hidden_selected = []
            self._active_row = -1
            self.endResetModel()
            self._emit_selection_changed()
            return
        if old_path == self._path:
            # Path unchanged (is-dir check failed, or a flat-view toggle failed):
            # only reload if the flat-view switch already discarded the listing.
            if flat_changed or roots_changed:
                if not self._flat_view:
                    self.apply_auto_refresh_config()
                self._selected.clear()
                self._hidden_selected = []
                self._pending_selected_paths = rb["selected_paths"]
                self._is_path_navigation = False
                self._is_navigation = True
                self._load_directory()
            return
        self._path = old_path
        self._is_path_navigation = False
        self.path_changed.emit(self._path)
        self._update_watcher_path()
        if self._flat_view or not self._all_entries:
            # Previous entries were discarded while loading (flat view): reload them.
            self._selected.clear()
            self._hidden_selected = []
            self._pending_selected_paths = rb["selected_paths"]
            self._is_navigation = True
            self._load_directory()
        else:
            # The old listing is still displayed: its row indices are valid.
            self._selected = rb["selected"]
            self._hidden_selected = rb["hidden_selected"]
            if rb.get("filter_text") and not self._filter_text:
                # The commit dropped the quick filter (issue #254): show the
                # old listing unfiltered, consistent with the reset UI.
                self._reapply_filters(jump_to_first_match=False)
            elif self._entries:
                self.dataChanged.emit(
                    self.index(0, 0),
                    self.index(len(self._entries) - 1, NUM_COLS - 1),
                )
            self._emit_selection_changed()

    def _remove_isdir_checker(self, checker) -> None:
        try:
            self._isdir_checkers.remove(checker)
        except ValueError:
            pass
        delete_thread_when_finished(checker)

    def _on_isdir_result(self, path: str, is_dir: bool, push_history: bool, token: int, explicit_flat_view: bool | None = None) -> None:
        if token != self._nav_token:
            return
        self._pending_nav_token = None
        if not is_dir:
            self._is_loading_flag = False
            self._rollback_navigation(path)
            self.load_error.emit(safe_tr("Not a directory: %s", path))
            return

        if explicit_flat_view is not None:
            if not explicit_flat_view or self._path != path:
                self._flat_roots = None
            self._flat_view = explicit_flat_view
            self.flat_view_changed.emit(explicit_flat_view)
        elif self._flat_view and self._path != path:
            # Auto-exit flat view when navigating to a different directory.
            self._flat_view = False
            self._flat_roots = None
            self.flat_view_changed.emit(False)

        if push_history:
            self._nav_history.push(
                path,
                cursor=self.active_entry_name(),
            )
        else:
            self._nav_history.set_current(path)
        entered = self._path != path
        if entered:
            # A quick filter belongs to the directory it was typed in
            # (DC AfterChangePath, issue #254); the file mask persists.
            self._filter_text = ""
        self._path = path
        self._selected.clear()
        self._hidden_selected = []
        self._is_navigation = True
        self._is_path_navigation = True
        self.path_changed.emit(self._path)
        if entered:
            self.directory_entered.emit(self._path)
        self._load_directory()
        self.apply_auto_refresh_config()

    def navigate_parent(self) -> None:
        if self.is_semantic_results:
            self.exit_semantic_results()
            return
        if self.is_search_results:
            active_fe = self.get_active_entry()
            if active_fe and active_fe.path:
                parent_dir = os.path.dirname(active_fe.path)
                if os.path.exists(parent_dir):
                    self._save_cursor_for_path(parent_dir, os.path.basename(active_fe.path))
                    self.navigate_to(parent_dir)
                    return
            if self.history_back():
                return
            return
        target = self.parent_target()
        if target is not None:
            parent, child_name = target
            self._save_cursor_for_path(parent, child_name)
            self.navigate_to(parent)

    def parent_target(self) -> tuple[str, str] | None:
        """Return ``(parent_path, child_name)`` for the current path without navigating.

        ``child_name`` is the entry to focus in the parent.  Returns ``None`` at a
        root, for an unresolvable archive URI, and for search/semantic results
        (their ".." depends on the focused hit, see :meth:`navigate_parent`).
        """
        if self.is_semantic_results or self.is_search_results:
            return None
        if self._path.startswith("vfs://"):
            # Check if this is a network VFS (vfs://scheme://...) or archive VFS (vfs:///path/to/file/...)
            path_without_vfs = self._path[6:]  # strip "vfs://"

            if "::" in path_without_vfs:
                # Chained VFS (e.g. zip://inner::sftp://host/file.zip)
                prefix, target_url = path_without_vfs.rsplit("::", 1)
                scheme, inner_path = prefix.split("://", 1) if "://" in prefix else (prefix, "")
                if inner_path.startswith("//"):
                    inner_path = inner_path[2:]
                inner_path = inner_path.rstrip("/")
                clean_target = target_url.rstrip("/")

                if not inner_path or inner_path == "/":
                    # Root of zip, return to the folder containing the archive
                    target_parent = clean_target.rsplit("/", 1)[0]
                    return f"vfs://{target_parent}/", clean_target.rsplit("/", 1)[-1]
                # Go up one level inside the archive
                parent_inner = inner_path.rsplit("/", 1)[0] if "/" in inner_path else ""
                return f"vfs://{scheme}://{parent_inner}::{clean_target}/", inner_path.rsplit("/", 1)[-1]

            if "://" in path_without_vfs:
                # Network VFS: e.g. vfs://sftp://user@host/path/to/dir/
                from atbcmder.vfs.base_network import parse_vfs_url
                import dataclasses
                url_obj = parse_vfs_url(self._path)
                if not url_obj:
                    return None
                remote_path = url_obj.path.rstrip("/")
                if not remote_path or remote_path == "/":
                    # Already at root — cannot go higher within this VFS
                    return None
                parent_dir, child_name = remote_path.rsplit("/", 1)
                target_path = "/" if not parent_dir or parent_dir == "/" else f"{parent_dir}/"
                new_url = dataclasses.replace(url_obj, path=target_path)
                # The decoded name: the URI escapes '%', '#' and '?' in a folder name.
                return new_url.uri, child_name

            # Archive VFS: vfs:///local/path/to/archive.zip/inner/path
            current_path = self._path.rstrip("/")
            archive_path, internal_path = split_archive_vfs_path(self._path)
            if not archive_path:
                # Archive vanished or URI is malformed: never fall back to dirname("") (= CWD).
                return None
            if not internal_path.strip("/"):
                return os.path.dirname(archive_path), os.path.basename(archive_path)
            parent_parts = internal_path.rstrip('/').rsplit('/', 1)
            if len(parent_parts) > 1:
                parent = f"vfs://{archive_path}/{parent_parts[0]}/"
            else:
                parent = f"vfs://{archive_path}/"
            return parent, current_path.rsplit("/", 1)[-1]
        if not self._path:
            return None
        parent = str(Path(self._path).parent)
        if parent == self._path:
            return None
        return parent, os.path.basename(self._path)

    def history_back(self) -> bool:
        if self._path:
            active_name = self.active_entry_name()
            if active_name:
                self._nav_history.save_cursor(self._path, active_name)
        snap = self._nav_history.snapshot()
        prev = self._nav_history.back()
        if prev is None:
            return False
        self.navigate_to(prev, push_history=False, _history_snapshot=snap)
        return True

    def history_forward(self) -> bool:
        if self._path:
            active_name = self.active_entry_name()
            if active_name:
                self._nav_history.save_cursor(self._path, active_name)
        snap = self._nav_history.snapshot()
        nxt = self._nav_history.forward()
        if nxt is None:
            return False
        self.navigate_to(nxt, push_history=False, _history_snapshot=snap)
        return True

    def set_results_visible(self, visible: bool) -> None:
        """Tell the model whether its tab is on screen.

        Hidden tabs defer results refreshes and pause background polling; the
        QFileSystemWatcher keeps running so renames/creations still reload.
        """
        was_visible = self._results_visible
        self._results_visible = visible
        if not visible:
            self._attr_poll_timer.stop()
            self._color_tag_poll_timer.stop()
            return
        if self._results_refresh_pending:
            self._results_refresh_pending = False
            self.refresh()
        if not was_visible:
            self._resume_polling()

    def _resume_polling(self) -> None:
        """Restart polling for a tab that was just shown and catch up asynchronously."""
        if self._deferred_app_refresh:
            self._deferred_app_refresh = False
            if self._app_is_active and not self._flat_view and os.path.isdir(self._path) \
                    and not self._is_path_excluded(self._path) and not self._file_op_in_progress:
                self._update_attr_snapshot()
                self._do_refresh()
        self.apply_auto_refresh_config()
        self._apply_color_tag_poll_config()
        # One catch-up tick each; both scan on worker threads, never here.
        if self._attr_poll_timer.isActive():
            self._poll_attributes()
        if self._color_tag_poll_timer.isActive():
            self._poll_color_tags()

    def refresh(self) -> None:
        if (self.is_semantic_results or self.is_search_results) and not self._results_visible:
            # Checking every result with os.path.exists would block the GUI
            # thread for a tab nobody is looking at.
            self._results_refresh_pending = True
            return
        if self.is_semantic_results:
            refreshed = [FileEntry(filepath=entry.path) for entry in self._all_entries
                         if os.path.exists(entry.path)]
            self.set_semantic_results(refreshed, self._semantic_query)
            return
        if self.is_search_results:
            refreshed = [fe.path for fe in self._all_entries if os.path.exists(fe.path) or os.path.islink(fe.path)]
            search_title = self._path[len("search://"):] if self._path.startswith("search://") else "Search Results"
            self.set_search_results(refreshed, search_name=search_title)
            return
        if self._defer_to_pending_navigation():
            return
        self._is_navigation = False
        self._load_directory()

    def _defer_to_pending_navigation(self) -> bool:
        """Let an in-flight navigation absorb a refresh request (issue #230).

        A refresh must never cancel a navigation load and replace it with a
        "watcher refresh" of the new directory: that skipped the navigation
        commit and carried the old directory's cursor over. Instead, while the
        is-dir check is pending the navigation will load anyway; while its
        listing loads, restart it so the result is still fresh.
        """
        if self._pending_nav_token is not None:
            return True
        if self._is_navigation and is_thread_running(self._loader):
            self._load_directory()
            return True
        return False

    def set_semantic_results(
        self,
        entries: list[FileEntry],
        query: str,
        group_by: str = "",
    ) -> None:
        if self._semantic_snapshot is None:
            self._semantic_snapshot = (
                list(self._all_entries),
                list(self._entries),
                set(self._selected),
                self._active_row,
                self._filter_text,
                self._filter_options,
            )
        self._loader_token += 1
        if is_thread_running(self._loader):
            try:
                self._loader.cancel()
            except (TypeError, RuntimeError):
                pass
        watched = self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        self._refresh_timer.stop()
        self._listing_epoch = None

        if group_by == "ext":
            entries.sort(key=lambda entry: (entry.ext or "[no extension]", entry.name.lower()))
        elif group_by == "date":
            entries.sort(key=lambda entry: (-int(entry.mtime // 86400), entry.name.lower()))
        elif group_by == "type":
            entries.sort(key=lambda entry: (not entry.is_dir, entry.ext, entry.name.lower()))
        elif group_by == "size":
            entries.sort(key=lambda entry: (entry.is_dir, entry.size, entry.name.lower()))
        elif group_by == "directory":
            entries.sort(key=lambda entry: (entry.rel_dir, entry.name.lower()))

        self.beginResetModel()
        self._all_entries = list(entries)
        self._entries = list(entries)
        self._selected.clear()
        self._hidden_selected = []
        self._active_row = 0 if entries else -1
        self._filter_text = ""
        self._semantic_query = query
        self._pending_entries = []
        self.endResetModel()
        self._is_loading_flag = False
        self._emit_selection_changed()
        if self._active_row >= 0:
            self.cursor_restored.emit(self._active_row)
        n = len(entries)
        tmpl = ntr("%d Semantic Filter result", "%d Semantic Filter results", n)
        fallback = "%d Semantic Filter result" if n == 1 else "%d Semantic Filter results"
        self.status_changed.emit(_format_plural_status(tmpl, fallback, n))

    def exit_semantic_results(self) -> bool:
        snapshot = self._semantic_snapshot
        if snapshot is None:
            return False
        all_entries, entries, selected, active_row, filter_text, filter_options = snapshot
        self.beginResetModel()
        self._all_entries = all_entries
        self._entries = entries
        self._selected = selected
        self._active_row = active_row
        self._filter_text = filter_text
        self._filter_options = filter_options
        self._semantic_snapshot = None
        self._semantic_query = ""
        self.endResetModel()
        self._emit_selection_changed()
        if self._active_row >= 0:
            self.cursor_restored.emit(self._active_row)
        self._update_watcher_path()
        self._emit_item_count_status()
        return True

    def set_search_results(
        self,
        filepaths: list[str],
        search_name: str = "Search Results",
    ) -> None:
        """Load a list of search result file paths into the model."""
        self._nav_token += 1
        for ch in list(self._isdir_checkers):
            try:
                ch.result_ready.disconnect()
            except (RuntimeError, TypeError, AttributeError):
                pass
            try:
                ch.blockSignals(True)
            except (RuntimeError, TypeError, AttributeError):
                pass
            try:
                ch.requestInterruption()
            except (RuntimeError, TypeError, AttributeError):
                pass
            self._remove_isdir_checker(ch)

        entries: list[FileEntry] = []
        for fp in filepaths:
            if not os.path.exists(fp) and not os.path.islink(fp):
                continue
            fe = FileEntry(filepath=fp)
            fe.rel_dir = os.path.dirname(fp)
            entries.append(fe)

        self._loader_token += 1
        if is_thread_running(self._loader):
            try:
                self._loader.cancel()
            except (TypeError, RuntimeError):
                pass
        watched = self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        self._refresh_timer.stop()
        self._listing_epoch = None

        self._nav_rollback = None
        self.beginResetModel()
        self._path = f"search://{search_name}"
        self._all_entries = list(entries)
        self._entries = list(entries)
        self._selected.clear()
        self._hidden_selected = []
        self._active_row = 0 if entries else -1
        self._filter_text = ""
        self._file_mask = ""  # search hits are listed unmasked, like the quick filter
        self._file_masks = []
        self._pending_entries = []
        self._pending_nav_token = None
        self.endResetModel()
        self._is_loading_flag = False
        self.path_changed.emit(self._path)
        self._emit_selection_changed()
        if self._active_row >= 0:
            self.cursor_restored.emit(self._active_row)
        self.status_changed.emit(safe_tr("%d search result(s)", len(entries)))

    def toggle_selection(self, row: int) -> None:
        if 0 <= row < len(self._entries):
            if self._entries[row].name == "..":
                return
            if row in self._selected:
                self._selected.discard(row)
            else:
                self._selected.add(row)
            self._emit_row_changed(row)
            self._emit_selection_changed()

    def toggle_range_selection(self, start_row: int, end_row: int) -> None:
        """Toggle selection for all entries between start_row and end_row inclusive."""
        if not self._entries:
            return
        min_row = max(0, min(start_row, end_row))
        max_row = min(len(self._entries) - 1, max(start_row, end_row))
        if min_row > max_row:
            return

        for row in range(min_row, max_row + 1):
            if self._entries[row].name == "..":
                continue
            if row in self._selected:
                self._selected.discard(row)
            else:
                self._selected.add(row)

        self.dataChanged.emit(
            self.index(min_row, 0),
            self.index(max_row, NUM_COLS - 1),
        )
        self._emit_selection_changed()

    def select_range(self, start_row: int, end_row: int, selected: bool = True) -> None:
        """Set selection state for all entries between start_row and end_row inclusive."""
        if not self._entries:
            return
        min_row = max(0, min(start_row, end_row))
        max_row = min(len(self._entries) - 1, max(start_row, end_row))
        if min_row > max_row:
            return

        for row in range(min_row, max_row + 1):
            if self._entries[row].name == "..":
                continue
            if selected:
                self._selected.add(row)
            else:
                self._selected.discard(row)

        self.dataChanged.emit(
            self.index(min_row, 0),
            self.index(max_row, NUM_COLS - 1),
        )
        self._emit_selection_changed()

    def select_indices(self, indices: set[int] | list[int], add: bool = False) -> None:
        """Set selected indices directly or add to existing selection."""
        valid_indices = {
            i for i in indices
            if 0 <= i < len(self._entries) and self._entries[i].name != ".."
        }
        if add:
            self._selected.update(valid_indices)
        else:
            self._selected = valid_indices
            self._hidden_selected = []

        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def select_all(self) -> None:
        self._selected = {
            i for i, entry in enumerate(self._entries)
            if entry.name != ".."
        }
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def set_paths_selected(
        self,
        paths: list[str] | tuple[str, ...],
        *,
        selected: bool = True,
        replace: bool = True,
        target_type: str = "all",
    ) -> int:
        normalized_paths = {
            _path_match_key(path)
            for path in paths
        }
        matched_rows: set[int] = set()
        for row, entry in enumerate(self._entries):
            if entry.name == "..":
                continue
            if target_type == "files" and entry.is_dir:
                continue
            if target_type == "directories" and not entry.is_dir:
                continue
            normalized_entry = _path_match_key(entry.path)
            if normalized_entry in normalized_paths:
                matched_rows.add(row)

        if selected:
            self._selected = matched_rows if replace else self._selected | matched_rows
        else:
            if replace:
                self._selected.clear()
                self._hidden_selected = []
            else:
                self._selected -= matched_rows

        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        if matched_rows:
            self._active_row = min(matched_rows)
            self.cursor_restored.emit(self._active_row)
        self._emit_selection_changed()
        return len(matched_rows)

    def invert_paths_selected(
        self,
        paths: list[str] | tuple[str, ...],
        *,
        target_type: str = "all",
    ) -> int:
        normalized_paths = {_path_match_key(path) for path in paths}
        matched_rows: set[int] = set()
        for row, entry in enumerate(self._entries):
            if entry.name == "..":
                continue
            if target_type == "files" and entry.is_dir:
                continue
            if target_type == "directories" and not entry.is_dir:
                continue
            if _path_match_key(entry.path) in normalized_paths:
                matched_rows.add(row)

        self._selected.symmetric_difference_update(matched_rows)
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        if matched_rows:
            self._active_row = min(matched_rows)
            self.cursor_restored.emit(self._active_row)
        self._emit_selection_changed()
        return len(matched_rows)

    def deselect_all(self) -> None:
        self._selected.clear()
        self._hidden_selected = []
        if hasattr(self, "_nav_history") and self._path:
            self._nav_history.save_selection(self._path, set())
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def invert_selection(self) -> None:
        all_selectable = {
            i for i, entry in enumerate(self._entries)
            if entry.name != ".."
        }
        self._selected = all_selectable - self._selected
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def select_by_pattern(self, pattern: str, select: bool = True) -> None:
        import fnmatch
        for i, entry in enumerate(self._entries):
            if entry.name == "..":
                continue
            if fnmatch.fnmatch(entry.name, pattern):
                if select:
                    self._selected.add(i)
                else:
                    self._selected.discard(i)
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def deselect_by_pattern(self, pattern: str) -> None:
        self.select_by_pattern(pattern, select=False)

    def select_files_in_dir(self, dir_path: str, select: bool = True) -> bool:
        """Select or deselect every file (not folder) whose parent folder is *dir_path*.

        Mirrors DC's ``TFileView.MarkCurrentPath``; it matters in flat view and search
        results, where one listing holds files from many folders. Returns whether any
        entry matched.
        """
        target = os.path.normcase(os.path.normpath(dir_path))
        matched = False
        for i, entry in enumerate(self._entries):
            if entry.is_dir or entry.name == "..":
                continue
            if os.path.normcase(os.path.dirname(os.path.normpath(entry.path))) == target:
                matched = True
                if select:
                    self._selected.add(i)
                else:
                    self._selected.discard(i)
        if matched:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._entries) - 1, NUM_COLS - 1))
            self._emit_selection_changed()
        return matched


    @property
    def show_hidden(self) -> bool:
        return self._cfg.get("view", "show_hidden", default=False)

    def set_show_hidden(self, val: bool) -> None:
        self._cfg.set("view", "show_hidden", val)
        self.refresh()

    @property
    def flat_view(self) -> bool:
        return self._flat_view

    @property
    def is_flat_view(self) -> bool:
        return self._flat_view

    @property
    def is_loading(self) -> bool:
        return self._is_loading_flag or bool(self._pending_entries)

    def set_flat_view(self, val: bool, roots: list[str] | None = None) -> None:
        norm_roots = list(roots) if (val and roots) else None
        if self._flat_view == val and self._flat_roots == norm_roots:
            return
        if self.is_semantic_results or self.is_search_results:
            self._flat_view = val
            self._flat_roots = norm_roots
            self.apply_auto_refresh_config()
            self.flat_view_changed.emit(val)
            self.refresh()
            return
        # A view switch is a navigation: remember the displayed state so a
        # failed load rolls back instead of leaving the panel empty.
        self._begin_navigation()
        self._pending_selected_paths = self._selection_paths()
        self._flat_view = val
        self._flat_roots = norm_roots
        self.apply_auto_refresh_config()
        self.flat_view_changed.emit(val)
        # refresh() would mark this as a watcher reload (_is_navigation=False)
        # and drop the streamed batches.
        self._is_navigation = True
        self._load_directory()

    def _on_thumbnail_ready(self, path: str, _pixmap: object) -> None:
        if not self._thumbnail_mode:
            return
        self._thumb_dirty_paths.add(path)
        if not self._thumb_repaint_timer.isActive():
            self._thumb_repaint_timer.start()

    def _emit_thumbnail_repaint(self) -> None:
        """Repaint only the rows whose thumbnails arrived since the last tick."""
        dirty = self._thumb_dirty_paths
        self._thumb_dirty_paths = set()
        if not (self._thumbnail_mode and self._entries and dirty):
            return
        # The thumbnail manager is shared, so most paths may belong to other panels.
        rows = [row for row, entry in enumerate(self._entries) if entry.path in dirty]
        if not rows:
            return
        self.dataChanged.emit(
            self.index(rows[0], 0), self.index(rows[-1], 0),
            [Qt.ItemDataRole.DecorationRole],
        )

    def set_thumbnail_mode(self, enabled: bool) -> None:
        """Toggle thumbnail mode — image files show actual content thumbnails."""
        if self._thumbnail_mode != enabled:
            self._thumbnail_mode = enabled
            if enabled and self._thumb_mgr is None:
                self._thumb_mgr = _get_thumb_mgr()
                self._thumb_mgr.thumbnail_ready.connect(self._on_thumbnail_ready)
            if not enabled and self._thumb_mgr is not None and self._path:
                # The manager is shared: only cancel this panel's directory.
                self._thumb_mgr.cancel_pending(self._path)
            if self._entries:
                top_left = self.index(0, 0)
                bottom_right = self.index(len(self._entries) - 1, 0)
                self.dataChanged.emit(top_left, bottom_right, [Qt.ItemDataRole.DecorationRole])

    @property
    def file_mask(self) -> str:
        """Active Show Custom Files mask text, or "" when all files are shown."""
        return self._file_mask

    def set_file_mask(self, mask: str) -> None:
        """Show only files matching *mask* (``*.exe, *.xls``); "" shows all files.

        Directories and ``..`` stay visible so navigation keeps working, and the
        mask survives directory changes because every load runs _apply_filter.
        """
        masks = parse_file_masks(mask)
        text = mask.strip() if masks else ""
        if text == self._file_mask:
            return
        self._file_mask = text
        self._file_masks = masks
        self._reapply_filters(jump_to_first_match=False)

    def set_filter(self, filter_text: str, options: QuickSearchOptions | None = None) -> None:
        new_options = options or QuickSearchOptions.from_config(self._cfg)
        if self._filter_text != filter_text or getattr(self, "_filter_options", None) != new_options:
            self._filter_text = filter_text
            self._filter_options = new_options
            self._reapply_filters(jump_to_first_match=bool(filter_text))

    def _reapply_filters(self, jump_to_first_match: bool) -> None:
        """Re-run the mask/quick filters, keeping selection and cursor by identity."""
        active_name = self.active_entry_name()
        # Selection survives filtering by identity: visible rows are
        # remapped, hidden ones are parked and restored when shown again.
        keep_ids = {id(e) for e in self._all_entries}
        selected_objs = [self._entries[r] for r in self._selected if 0 <= r < len(self._entries)]
        selected_objs += [e for e in self._hidden_selected if id(e) in keep_ids]

        # Views skip column auto-fit for filter resets (one per keystroke).
        self._filter_reset_in_progress = True
        self.beginResetModel()
        self._apply_filter(emit_reset=False)
        self._sort_entries()

        new_active_row = -1
        if jump_to_first_match:
            # When filter text is non-empty, automatically switch focus to the first matching file/directory
            first_match_row = 0
            if len(self._entries) > 1 and self._entries[0].name == "..":
                first_match_row = 1
            elif len(self._entries) == 0:
                first_match_row = -1
            new_active_row = first_match_row
        else:
            # When filter is cleared, restore focus to previous active entry if still present
            if active_name:
                for i, entry in enumerate(self._entries):
                    if entry.name == active_name:
                        new_active_row = i
                        break
            if new_active_row < 0:
                new_active_row = 0 if len(self._entries) > 0 else -1

        new_row = {id(e): i for i, e in enumerate(self._entries)}
        self._selected = {new_row[id(e)] for e in selected_objs if id(e) in new_row}
        self._hidden_selected = [e for e in selected_objs if id(e) not in new_row]

        try:
            self.endResetModel()
        finally:
            self._filter_reset_in_progress = False

        self._active_row = new_active_row
        if self._active_row >= 0:
            self.cursor_restored.emit(self._active_row)
        self._emit_selection_changed()

    def _apply_filter(self, emit_reset: bool = True) -> None:
        source = self._all_entries
        from atbcmder.core.ignore_list import active_masks, is_ignored
        ignored = active_masks(self._cfg)
        if ignored:
            source = [e for e in source if not is_ignored(e.name, e.path, e.is_dir, ignored)]
        masks = getattr(self, "_file_masks", None)
        if masks:
            source = [
                e for e in source
                if e.is_dir or e.name == ".." or matches_file_masks(e.name, masks)
            ]
        if not self._filter_text:
            self._entries = list(source)
        else:
            options = self._filter_options
            if options is None:
                options = QuickSearchOptions.from_config(self._cfg)
            patterns = prepare_filter_patterns(self._filter_text, options, filter_mode=True)
            self._entries = [
                e for e in source
                if e.name == ".." or (
                    item_type_matches(e.is_dir, options.items)
                    and matches_prepared_patterns(e.name, patterns, options)
                )
            ]
        
        # Deselect items that are no longer visible
        valid_indices = set(range(len(self._entries)))
        self._selected = self._selected.intersection(valid_indices)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _load_directory(self) -> None:
        if is_thread_running(self._loader):
            try:
                self._loader.loaded.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self._loader.batch.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self._loader.progress.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self._loader.error.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self._loader.cancel()
            except (TypeError, RuntimeError):
                pass
            old_loader = self._loader
            self._orphaned_loaders.append(old_loader)
            try:
                old_loader.finished.connect(lambda l=old_loader: self._cleanup_orphaned_loader(l))
            except (TypeError, RuntimeError):
                pass
        else:
            self._loader = None

        self._loader_token += 1
        token = self._loader_token
        # Watch before scanning, so every change the scan may miss is reported.
        # Changes reported so far happened before the scan starts: it lists them.
        self._update_watcher_path()
        self._refresh_timer.stop()
        self._loading_epoch = (token, self._watch_epoch if self._path in self._watcher.directories() else None)
        self._changed_children = set()

        excludes_cfg = self._cfg.get("flat_view", "exclude_dirs", default=[])
        excludes = set(DirectoryLoader._DEFAULT_EXCLUDES) | set(excludes_cfg or [])
        batch_size = self._cfg.get("flat_view", "batch_size", default=400)
        self._flat_soft_cap = self._cfg.get("flat_view", "soft_cap", default=50000)
        self._pending_entries = []
        self._flat_capped = False

        if self._flat_view and self._is_navigation:
            # A flat navigation streams a fresh listing; a refresh keeps the
            # current one so _apply_watcher_refresh can diff it (and keep the
            # selection). Row indices do not survive the clear: park by path.
            if self._pending_selected_paths is None and not getattr(self, "_is_path_navigation", False):
                self._pending_selected_paths = self._selection_paths()
            self.beginResetModel()
            self._all_entries = []
            self._entries = []
            self._selected.clear()
            self._hidden_selected = []
            self.endResetModel()

        loader = DirectoryLoader(
            self._path,
            self.show_hidden,
            self._flat_view,
            excludes=excludes,
            batch_size=batch_size,
            flat_roots=self._flat_roots,
        )
        weak_self = weakref.ref(self)
        def _on_loaded_weakref(entries, path, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_loaded(entries, path, t)
        def _on_batch_weakref(entries, path, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_batch(entries, path, t)
        def _on_progress_weakref(nd, nf, cur, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_progress(nd, nf, cur, t)
        def _on_error_weakref(msg, path, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_load_error(msg, path, t)
        def _on_loader_finished(l=loader):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    if obj._loader is l:
                        obj._loader = None
                    if l in obj._orphaned_loaders:
                        obj._orphaned_loaders.remove(l)

        loader.loaded.connect(_on_loaded_weakref)
        loader.batch.connect(_on_batch_weakref)
        loader.progress.connect(_on_progress_weakref)
        loader.error.connect(_on_error_weakref)
        loader.finished.connect(_on_loader_finished)
        loader.finished.connect(loader.deleteLater)
        self._loader = loader
        self._is_loading_flag = True
        loader.start()

    def _cleanup_orphaned_loader(self, loader: DirectoryLoader) -> None:
        if loader in self._orphaned_loaders:
            self._orphaned_loaders.remove(loader)
        import shiboken6
        if shiboken6.isValid(loader):
            try:
                loader.deleteLater()
            except (TypeError, RuntimeError):
                pass

    def _do_refresh(self) -> None:
        """Actually reload, called by the debounce timer (watcher-triggered)."""
        if self._defer_to_pending_navigation():
            return
        self._is_navigation = False
        self._load_directory()

    def _on_batch(self, entries: list[FileEntry], path: str, token: int) -> None:
        if token != self._loader_token or path != self._path:
            return
        if self._flat_capped:
            return
        cap = self._flat_soft_cap
        if cap and len(self._pending_entries) + len(entries) > cap:
            entries = entries[: max(0, cap - len(self._pending_entries))]
            self._pending_entries.extend(entries)
            self._flat_capped = True
            self.status_changed.emit(
                safe_tr("Flat view truncated at %d files - narrow scope or raise soft_cap in settings", cap)
            )
            if is_thread_running(self._loader):
                self._loader.cancel()
            # Finish the load here so the capped results are shown and
            # is_loading clears. Retire the token first: a ``loaded`` the
            # loader queued before the cancel took effect must be ignored.
            self._loader_token += 1
            self._on_loaded(list(self._pending_entries), path, self._loader_token)
            return
        self._pending_entries.extend(entries)
        if not self._is_navigation:
            return
        # Stream into the live view now
        if entries:
            start = len(self._entries)
            self.beginInsertRows(QModelIndex(), start, start + len(entries) - 1)
            self._all_entries.extend(entries)
            self._entries.extend(entries)  # append, no sort/filter during streaming
            self.endInsertRows()

    def _on_progress(self, ndirs: int, nfiles: int, current: str, token: int) -> None:
        # Progress is queued from the loader thread and may arrive after the
        # scan was finalised (soft cap hit, or superseded by a newer load).
        # The terminal status must stay sticky, so drop stale updates.
        if token != self._loader_token or self._flat_capped or not self._is_loading_flag:
            return
        self.status_changed.emit(
            safe_tr("Scanning... %d dirs, %d files", ndirs, nfiles)
        )

    def _on_loaded(self, entries: list[FileEntry], path: str, token: int = -1) -> None:
        if token != self._loader_token:
            return
        if path != self._path:
            return
        if entries is None:
            return
        if self._pending_nav_token is None:
            self._nav_rollback = None  # navigation committed
        if self._pending_nav_token != self._nav_token:
            self._is_loading_flag = False
        # pending batches were progressive preview; loaded is authoritative
        self._pending_entries = []
        scan_token, scan_epoch = self._loading_epoch
        self._listing_epoch = scan_epoch if scan_token == token else None
        if self._flat_capped:
            cap = self._flat_soft_cap
            if cap and len(entries) > cap:
                entries = entries[:cap]
        if not self._is_navigation:
            # A refresh superseded a flat navigation that had parked the
            # selection by path: hand it to the diff so it is not lost.
            pending_paths = self._pending_selected_paths
            self._pending_selected_paths = None
            self._apply_watcher_refresh(entries, pending_paths)
            return
        # --- rest unchanged (existing navigation reset path) ---
        active_name = None
        if self._pending_focus_name:
            active_name = self._pending_focus_name
            self._pending_focus_name = ""
        else:
            hist_cursor = self._nav_history.get_cursor(path)
            if hist_cursor:
                active_name = hist_cursor
            elif 0 <= self._active_row < len(self._entries):
                active_name = self._entries[self._active_row].name

        is_path_nav = getattr(self, "_is_path_navigation", False)
        pending_paths = self._pending_selected_paths
        self._pending_selected_paths = None
        if is_path_nav:
            selected_paths: set[str] = set()
            self._is_path_navigation = False
        elif pending_paths is not None:
            selected_paths = pending_paths
        else:
            selected_paths = self._selection_paths()

        old_active_row = self._active_row
        self.beginResetModel()
        self._all_entries = entries
        self._apply_filter(emit_reset=False)
        self._sort_entries()

        # Match by full path: basenames collide across flat-view subdirectories.
        self._restore_selection_by_keys(selected_paths, self._path_key)
        new_active_row = -1
        for i, entry in enumerate(self._entries):
            if entry.name == active_name:
                new_active_row = i
                break

        self.endResetModel()
        
        if new_active_row >= 0:
            self._active_row = new_active_row
            self.cursor_restored.emit(new_active_row)
        else:
            if not is_path_nav and 0 <= old_active_row < len(self._entries):
                self._active_row = old_active_row
            elif not is_path_nav and len(self._entries) > 0 and old_active_row >= len(self._entries):
                self._active_row = len(self._entries) - 1
            elif self._filter_text and len(self._entries) > 1 and self._entries[0].name == "..":
                self._active_row = 1
            else:
                self._active_row = 0 if len(self._entries) > 0 else -1
            if self._active_row >= 0:
                self.cursor_restored.emit(self._active_row)
        self.path_changed.emit(self._path)
        self._emit_selection_changed()
        self._update_attr_snapshot()
        self._update_watcher_path()
        self._emit_loaded_status()
        # Start background color tag scan for the newly loaded directory (macOS only)
        self._start_tag_loader()

    def _emit_item_count_status(self) -> None:
        n = len(self._entries)
        folder = os.path.basename(self._path) or self._path
        tmpl = ntr("%d item in %s", "%d items in %s", n)
        fallback = "%d item in %s" if n == 1 else "%d items in %s"
        self.status_changed.emit(_format_plural_status(tmpl, fallback, n, folder))

    def _emit_loaded_status(self) -> None:
        if self._flat_capped and self._flat_view:
            self.status_changed.emit(safe_tr(
                "Flat view truncated at %d files - narrow scope or raise soft_cap in settings",
                self._flat_soft_cap,
            ))
            return
        self._emit_item_count_status()

    @staticmethod
    def _path_key(entry: FileEntry) -> str:
        return entry.path or entry.name

    def _entry_key(self, entry: FileEntry) -> str:
        """Identity of an entry within the listing (full path in flat view)."""
        return self._path_key(entry) if self._flat_view else entry.name

    def _selection_paths(self) -> set[str]:
        """Full paths of all selected entries, visible and filtered-out."""
        paths = {
            self._path_key(self._entries[r])
            for r in self._selected
            if 0 <= r < len(self._entries)
        }
        paths.update(self._path_key(e) for e in self._hidden_selected)
        return paths

    def _restore_selection_by_keys(
        self, keys: set[str], key_fn: Callable[[FileEntry], str]
    ) -> None:
        """Re-select entries whose key is in *keys*; park filtered-out ones."""
        self._selected.clear()
        self._hidden_selected = []
        if not keys:
            return
        visible_ids: set[int] = set()
        for i, entry in enumerate(self._entries):
            visible_ids.add(id(entry))
            if entry.name != ".." and key_fn(entry) in keys:
                self._selected.add(i)
        self._hidden_selected = [
            e for e in self._all_entries
            if id(e) not in visible_ids and e.name != ".." and key_fn(e) in keys
        ]

    def _apply_watcher_refresh(
        self, entries: list[FileEntry], extra_selected_paths: set[str] | None = None
    ) -> None:
        """Apply a watcher-triggered refresh without touching scroll position.

        Strategy:
        - Same file set → pure dataChanged (fastest, zero scroll impact);
          respects updated_files_position to relocate changed entries
        - Files added / removed → clean model reset with preserved selection
          and cursor; respects new_files_position for newly appeared entries
        """
        from atbcmder.core.config import Config
        cfg = Config()
        new_pos: str = cfg.get("view", "new_files_position", default="sorted")
        upd_pos: str = cfg.get("view", "updated_files_position", default="no_change")

        # Flat view lists files from many subdirectories: key by full path
        # there, since basenames collide.
        k = self._entry_key
        new_by_name: dict[str, FileEntry] = {k(e): e for e in entries}

        # PRESERVE calculated directory sizes that would otherwise be overwritten
        # by the fresh uncalculated (-1) sizes from the DirectoryLoader.
        for old_entry in self._all_entries:
            if old_entry.is_dir and old_entry.size != -1:
                new_entry = new_by_name.get(k(old_entry))
                if new_entry:
                    new_entry.size = old_entry.size

        old_name_set: set[str] = {k(e) for e in self._all_entries}
        new_name_set: set[str] = set(new_by_name.keys())

        active_entry = self.get_active_entry()
        active_key = k(active_entry) if active_entry is not None else ""
        focus_name = self._pending_focus_name
        self._pending_focus_name = ""
        # Visible and filtered-out selections both survive the reload as long
        # as the entry still exists.
        selected_keys = {
            k(self._entries[r]) for r in self._selected if 0 <= r < len(self._entries)
        }
        selected_keys.update(k(e) for e in self._hidden_selected)
        if extra_selected_paths:
            selected_keys.update(
                k(e) for e in entries if self._path_key(e) in extra_selected_paths
            )

        def _is_active(entry: FileEntry) -> bool:
            if focus_name:
                return entry.name == focus_name
            return bool(active_key) and k(entry) == active_key

        if old_name_set == new_name_set:
            # Fast path: same files, only metadata may have changed.
            # Capture the old state before replacing entries: mtimes for
            # updated_files_position, row order for the change notification.
            old_mtimes: dict[str, float] = {k(e): e.mtime for e in self._all_entries}
            old_order: list[str] = [k(e) for e in self._entries]
            old_all, old_visible = self._all_entries, self._entries

            self._all_entries = [new_by_name[k(e)] for e in old_all]
            self._apply_filter(emit_reset=False)
            self._sort_entries()

            if upd_pos in ("top", "bottom"):
                changed_names: set[str] = {
                    key for key, mt in old_mtimes.items()
                    if new_by_name[key].name != ".." and new_by_name[key].mtime != mt
                }
                if changed_names:
                    parent = [e for e in self._entries if e.name == ".."]
                    changed = [e for e in self._entries if k(e) in changed_names]
                    rest = [e for e in self._entries if k(e) not in changed_names and e.name != ".."]
                    if upd_pos == "top":
                        self._entries = parent + changed + rest
                    else:
                        self._entries = parent + rest + changed

            new_all, new_visible = self._all_entries, self._entries
            new_order = [k(e) for e in new_visible]
            old_active_row = self._active_row
            if new_order == old_order:
                self._invalidate_summary_cache(emit=False)
                if self._entries:
                    self.dataChanged.emit(
                        self.index(0, 0),
                        self.index(len(self._entries) - 1, NUM_COLS - 1),
                    )
            elif len(new_order) == len(old_order):
                # Rows moved: views must remap persistent indexes (selection,
                # current index, editors), so dataChanged alone is not enough.
                self._all_entries, self._entries = old_all, old_visible
                self.layoutAboutToBeChanged.emit()
                persistent = self.persistentIndexList()
                persistent_names = [
                    old_order[i.row()] if 0 <= i.row() < len(old_order) else None
                    for i in persistent
                ]
                self._all_entries, self._entries = new_all, new_visible
                new_row = {name: i for i, name in enumerate(new_order)}
                if persistent:
                    self.changePersistentIndexList(persistent, [
                        self.index(new_row[n], i.column()) if n in new_row else QModelIndex()
                        for i, n in zip(persistent, persistent_names, strict=True)
                    ])
            else:
                # Visible row count changed (filter depends on metadata): reset.
                self._all_entries, self._entries = old_all, old_visible
                self.beginResetModel()
                self._all_entries, self._entries = new_all, new_visible

            self._restore_selection_by_keys(selected_keys, k)
            new_active_row = -1
            for i, entry in enumerate(self._entries):
                if _is_active(entry):
                    new_active_row = i
                    break
            if new_active_row >= 0:
                self._active_row = new_active_row
            elif self._active_row >= len(self._entries):
                self._active_row = len(self._entries) - 1

            if new_order != old_order:
                was_reset = len(new_order) != len(old_order)
                if was_reset:
                    self.endResetModel()
                else:
                    self.layoutChanged.emit()
                # A reset drops the view's current index; a move may shift it.
                if self._active_row >= 0 and (was_reset or self._active_row != old_active_row):
                    self.cursor_restored.emit(self._active_row)
            else:
                # Same rows, new entry objects: size or mtime may have changed.
                self.active_entry_changed.emit()
        else:
            # Files added or removed: cleanly reset model with new entries
            added_names: set[str] = new_name_set - old_name_set
            self.beginResetModel()
            self._all_entries = entries
            self._apply_filter(emit_reset=False)
            self._sort_entries()

            # Apply new_files_position: move newly appeared entries to top/bottom
            if new_pos in ("top", "bottom") and added_names:
                parent = [e for e in self._entries if e.name == ".."]
                new_entries = [e for e in self._entries if k(e) in added_names]
                rest = [e for e in self._entries if k(e) not in added_names and e.name != ".."]
                if new_pos == "top":
                    self._entries = parent + new_entries + rest
                else:
                    self._entries = parent + rest + new_entries

            old_active_row = self._active_row
            self._restore_selection_by_keys(selected_keys, k)
            new_active_row = -1
            for i, entry in enumerate(self._entries):
                if _is_active(entry):
                    new_active_row = i
                    break

            if new_active_row >= 0:
                self._active_row = new_active_row
            elif 0 <= old_active_row < len(self._entries):
                self._active_row = old_active_row
            elif len(self._entries) > 0 and old_active_row >= len(self._entries):
                self._active_row = len(self._entries) - 1
            elif self._active_row >= len(self._entries):
                self._active_row = len(self._entries) - 1

            self.endResetModel()

            if self._active_row >= 0:
                self.cursor_restored.emit(self._active_row)

        self._update_attr_snapshot()
        self._emit_selection_changed()
        self._emit_loaded_status()
        # Refresh color tag cache after directory content changes
        self._start_tag_loader()

    def _on_load_error(self, msg: str, path: str, token: int = -1) -> None:
        if token != -1 and token != self._loader_token:
            return
        self._is_loading_flag = False
        self._pending_selected_paths = None  # the reload it was parked for failed
        if self._nav_rollback is not None and self._pending_nav_token is None:
            self._rollback_navigation(path)
        else:
            self.last_failed_path = path
        self.load_error.emit(msg)

    def mute_path(self, path: str) -> None:
        """Mute watcher events for a path (e.g. during active Samba background transfers)."""
        self._muted_paths.add(path)

    def unmute_path(self, path: str) -> None:
        """Unmute watcher events for a path."""
        self._muted_paths.discard(path)

    def is_path_muted(self, path: str) -> bool:
        """Return True if watcher events are muted for path."""
        return path in self._muted_paths

    def _on_dir_changed(self, path: str, names: frozenset[str] | None = None) -> None:
        """Watcher report: *names* are the changed children of *path*, None if unknown."""
        if path != self._path:
            return
        # Flat view is a point-in-time snapshot — don't auto-refresh on
        # filesystem changes.  The user can manually refresh (Ctrl+R).
        if self._flat_view:
            return
        # Kept even when this report starts no refresh, so the next refresh
        # still covers it.
        self._note_changed_children(names)
        if self.is_path_muted(path):
            return
        # Ignore watcher events if we are manually loading, sorting, or if the user is editing inline.
        if self.is_loading or self._is_editing:
            return
            
        # Ignore watcher events if a DirSizeCalculator or File Operation is actively working here.
        if self._calc_in_progress or self._file_op_in_progress:
            return

        cfg = Config()
        if not cfg.get("auto_refresh", "watch_file_name_change"):
            return
            
        if cfg.get("auto_refresh", "watch_only_foreground") and not self._app_is_active:
            return
            
        if self._is_path_excluded(self._path):
            return

        # Restart the debounce timer — only fire after 400 ms of quiet
        self._refresh_timer.start()

    def _note_changed_children(self, names: frozenset[str] | None) -> None:
        pending = self._changed_children
        if names is None or pending is None:
            self._changed_children = None
            return
        pending.update(names)
        if len(pending) > _CHANGED_CHILDREN_LIMIT:
            self._changed_children = None

    def _on_refresh_timer(self) -> None:
        """Debounced watcher refresh: update the changed entries, or re-read the folder."""
        if (
            self._flat_view
            or self.is_semantic_results
            or self.is_search_results
            or self._file_op_in_progress
            or self._calc_in_progress
            or self._is_editing
            or self.is_path_muted(self._path)
        ):
            return
        if not self._refresh_changed_children():
            self._do_refresh()

    def _refresh_changed_children(self) -> bool:
        """Re-stat only the children the watcher reported and merge them in.

        Returns False, changing nothing, when the folder must be re-read
        instead: the change set is unknown or too big, a load is in flight,
        the listing was not scanned under the current watch (so changes may
        have gone unreported), or a reported name cannot be matched to the
        listing exactly (Unicode normalization or case-only differences).
        """
        names = self._changed_children
        if (
            names is None
            or self._flat_view
            or self.is_loading
            or self._pending_nav_token is not None
            or is_thread_running(self._loader)
            or self._pending_selected_paths is not None
            or self.is_semantic_results
            or self.is_search_results
            or self._listing_epoch is None
            or self._listing_epoch != self._watch_epoch
            or self._path not in self._watcher.directories()
        ):
            return False
        if not names:
            return True  # a re-read since the report already listed the change
        fresh: dict[str, FileEntry | None] = {}  # None: no longer listed
        for name in names:
            if not _is_exact_child_name(name):
                return False
            full = os.path.join(self._path, name)
            try:
                os.lstat(full)
            except (FileNotFoundError, NotADirectoryError):
                fresh[name] = None
                continue
            except OSError:
                return False
            # DirectoryLoader's hidden-file rule.
            listed = self.show_hidden or not name.startswith(".")
            fresh[name] = FileEntry(filepath=full) if listed else None
        if not self._names_match_listing_exactly(fresh):
            return False

        entries: list[FileEntry] = []
        for entry in self._all_entries:
            if entry.name == "..":
                # A re-read stats the parent again too.
                entries.append(FileEntry(filepath=entry.path, display_name=".."))
            elif entry.name in fresh:
                replacement = fresh.pop(entry.name)
                if replacement is not None:
                    entries.append(replacement)
            else:
                entries.append(entry)
        entries.extend(e for e in fresh.values() if e is not None)
        self._changed_children = set()
        self._apply_watcher_refresh(entries)
        return True

    def _names_match_listing_exactly(self, fresh: dict[str, FileEntry | None]) -> bool:
        """False if a present name may be another spelling of a listed entry.

        On a case-insensitive volume ``os.lstat`` finds ``A.txt`` by the name
        ``a.txt``, so a case-only rename or a stale reported name would list
        the same file twice. Only a re-read gets the on-disk spelling.
        """
        present = [name for name, entry in fresh.items() if entry is not None]
        folded = [name.casefold() for name in present]
        if len(set(folded)) != len(folded):
            return False
        listed = {entry.name for entry in self._all_entries}
        new_folds = {f for name, f in zip(present, folded, strict=True) if name not in listed}
        if not new_folds:
            return True
        return not any(
            entry.name.casefold() in new_folds
            for entry in self._all_entries
            if entry.name not in fresh
        )

    # ---------------------------------------------------------------------------
    # Helpers
    # ---------------------------------------------------------------------------

    @staticmethod
    def _natural_sort_key(s: str) -> list:
        """Split a string into alternating str/int chunks for natural sort.

        Example: "file10.txt" → ["file", 10, ".txt"]
        """
        import re
        # The capture group puts digit runs at the odd indices. Classify by
        # position: str.isdigit also accepts '²', which int() rejects.
        return [int(chunk) if i % 2 else chunk for i, chunk in enumerate(re.split(r"(\d+)", s))]

    def _sort_entries(self) -> None:
        reverse = self._sort_order == Qt.SortOrder.DescendingOrder
        col = self._sort_col

        # Read all sort-related config keys on each call so live changes take
        # effect without requiring a restart or panel reload.
        from atbcmder.core.config import Config
        cfg = Config()
        folder_mode: str = cfg.get("view", "sort_folder_mode", default="folders_first")
        sort_natural: bool = cfg.get("view", "sort_natural", default=False)
        sort_case: bool = cfg.get("view", "sort_case_sensitive", default=False)
        sort_special: bool = cfg.get("view", "sort_special", default=False)

        key = _make_sort_key(col, reverse, folder_mode, sort_natural, sort_case, sort_special,
                             self._color_tag_cache)

        if self._entries and self._entries[0].name == "..":
            parent_entry = self._entries[0]
            rest = self._entries[1:]
        else:
            parent_entry = None
            rest = []
            for e in self._entries:
                if e.name == "..":
                    parent_entry = e
                else:
                    rest.append(e)

        rest.sort(key=key, reverse=reverse)
        if parent_entry:
            self._entries = [parent_entry] + rest
        else:
            self._entries = rest

    def _cell_text(self, entry: FileEntry, col: int) -> str:
        if col == _COL_NAME:
            if self._semantic_snapshot is not None and entry.rel_dir and entry.rel_dir != ".":
                return entry.rel_dir + "/" + entry.name
            return entry.name
        if col == _COL_EXT:
            return entry.ext
        if col == _COL_SIZE:
            return entry.size_str
        if col == _COL_MODIFIED:
            return entry.mtime_str
        if col == _COL_PERMISSIONS:
            return entry.perm_str
        if col == _COL_OWNER:
            return entry.owner
        if col == _COL_PATH:
            if self._path.startswith("search://"):
                return entry.path
            if entry.rel_dir and entry.rel_dir != ".":
                return entry.rel_dir + "/" + entry.name
            return entry.name
        return ""

    def set_active_row(self, row: int) -> None:
        old = self._active_row
        if old != row:
            self._active_row = row
            if old >= 0 and old < len(self._entries):
                self._emit_row_changed(old)
            if row >= 0 and row < len(self._entries):
                self._emit_row_changed(row)
            self.active_entry_changed.emit()

    def set_active_panel(self, active: bool) -> None:
        if self._is_active_panel != active:
            self._is_active_panel = active
            if 0 <= self._active_row < len(self._entries):
                self._emit_row_changed(self._active_row)

    def active_entry_name(self) -> str:
        if 0 <= self._active_row < len(self._entries):
            return self._entries[self._active_row].name
        return ""

    def get_active_entry(self) -> FileEntry | None:
        if 0 <= self._active_row < len(self._entries):
            return self._entries[self._active_row]
        return None

    def _save_cursor_for_path(self, path: str, entry_name: str) -> None:
        if entry_name:
            self._nav_history.save_cursor(path, entry_name)

    def calculate_dir_size(self, row: int) -> None:
        """Size the folder at *row* in the background (Space key).

        The row shows the "calculating" placeholder until the cancellable
        ``DirSizeCalculator`` reports back; navigating away cancels it.
        """
        if not 0 <= row < len(self._entries):
            return
        entry = self._entries[row]
        if not entry.is_dir or entry.name == ".." or entry.path in self._dir_size_pending:
            return
        from ..deep.dir_size_calc import DirSizeCalculator, DirSizeJob

        if self._dir_size_calc is None:
            self._dir_size_calc = DirSizeCalculator(max_workers=2, parent=self)
            self._dir_size_calc.dir_completed.connect(self._on_dir_size_completed)
        self._dir_size_pending.add(entry.path)
        self.set_entry_size(row, -2, full_row=True)  # sentinel: "calculating"
        self._dir_size_calc.add_jobs([DirSizeJob(row=row, path=entry.path)])
        self._dir_size_calc.start()

    def cancel_dir_size_jobs(self) -> None:
        """Stop pending Space-key folder sizing; placeholders revert to <DIR>."""
        if not self._dir_size_pending:
            return
        if self._dir_size_calc is not None:
            self._dir_size_calc.cancel()
        changed = False
        for entry in self._entries:
            if entry.size == -2 and entry.path in self._dir_size_pending:
                entry.size = -1
                changed = True
        self._dir_size_pending.clear()
        if changed:
            self._invalidate_summary_cache(emit=True)

    def _on_dir_size_completed(self, row: int, path: str, files: int, dirs: int, size) -> None:
        self._dir_size_pending.discard(path)
        if not (0 <= row < len(self._entries) and self._entries[row].path == path):
            # The listing was reloaded or re-sorted while the job ran.
            row = next((i for i, e in enumerate(self._entries) if e.path == path), -1)
            if row < 0:
                return
        self.set_entry_size(row, size, full_row=True)
        if row in self._selected:
            self.selection_changed.emit(len(self._selected), len(self._entries))

    def save_selection(self) -> None:
        self._saved_selection = {self._entries[i].name for i in self._selected if i < len(self._entries)}

    def select_by_paths(self, paths: list[str]) -> None:
        """Select entries whose path is in the given list of paths."""
        path_set = set(paths)
        self._selected.clear()
        self._hidden_selected = []
        for i, entry in enumerate(self._entries):
            if entry.path in path_set:
                self._selected.add(i)
        if self._entries:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._entries) - 1, NUM_COLS - 1))
        self._emit_selection_changed()

    def restore_selection(self) -> None:
        self._selected.clear()
        self._hidden_selected = []
        for i, entry in enumerate(self._entries):
            if entry.name in getattr(self, "_saved_selection", set()):
                self._selected.add(i)
        if self._entries:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._entries) - 1, NUM_COLS - 1))
        self._emit_selection_changed()

    def _emit_row_changed(self, row: int) -> None:
        if 0 <= row < len(self._entries):
            self.dataChanged.emit(
                self.index(row, 0),
                self.index(row, NUM_COLS - 1),
            )

    def _emit_selection_changed(self) -> None:
        self._invalidate_summary_cache(emit=True)
        self.selection_changed.emit(len(self._selected), len(self._entries))
        self.update_status()

    def update_status(self) -> None:
        """Re-evaluates the status string based on selection and emits status_changed."""
        sel_count = len(self._selected)
        tot_count = len(self._entries)
        
        sel_size = 0
        for r in self._selected:
            if r < len(self._entries):
                s = self._entries[r].size
                if s > 0:
                    sel_size += s
                    
        if sel_count > 0:
            msg = (
                safe_tr("%d selected", sel_count)
                + (f" ({_format_size(sel_size)})" if sel_size > 0 else "")
                + safe_tr(" / %d items", tot_count)
            )
            self.status_changed.emit(msg)
        else:
            self._emit_item_count_status()


def _is_exact_child_name(name: str) -> bool:
    """True if *name* is a plain child name that a directory scan spells the same way.

    APFS finds a file by any Unicode normalization of its name, while a scan
    returns the stored one; a name that normalization changes may not match.
    """
    if not name or name in (".", "..") or "/" in name:
        return False
    return name.isascii() or (
        unicodedata.is_normalized("NFC", name) and unicodedata.is_normalized("NFD", name)
    )


def _make_sort_key(
    col: int,
    reverse: bool,
    folder_mode: str,
    sort_natural: bool,
    sort_case: bool,
    sort_special: bool,
    color_tag_cache: dict,
) -> Callable[[FileEntry], tuple | str]:
    """Build the per-entry sort key for one sort call.

    Every choice that depends only on the column and the sort settings is made
    here, once, instead of inside the key for each of tens of thousands of rows.

    * Type grouping: ``folders_first`` puts dirs first, ``files_first`` files
      first, ``mixed`` neither; descending order flips the group.
    * Name collation: case-insensitive sorts use the accent-folded pinyin text
      (CJK-friendly, ``école`` beside ``ecole``); case-sensitive sorts compare
      case-preserving text ordinally (DC's ``cstCharValue``). The raw name is
      the final tie-breaker.
    * ``sort_special`` (DC's SORT_STRINGSORT) sorts punctuation before letters
      and digits; ``sort_natural`` compares digit runs as numbers.
    """
    if folder_mode == "mixed":
        dir_group = file_group = 0
    elif folder_mode == "files_first":
        dir_group, file_group = 1, 0
    else:
        dir_group, file_group = 0, 1
    if reverse and folder_mode != "mixed":
        dir_group, file_group = 1 - dir_group, 1 - file_group

    def primary_text(e: FileEntry) -> str:
        if not sort_case:
            return _fold_accents(e.pinyin_full)
        if e.name.isascii():
            return e.name
        try:
            from pypinyin import lazy_pinyin
            return "".join(lazy_pinyin(e.name))
        except ImportError:
            return e.name

    natural_key = FileSystemModel._natural_sort_key

    def name_key(name: str) -> object:
        s = name if sort_case else name.lower()
        if sort_special:
            special_key = tuple((0, c) if not (c.isalnum() or c == " ") else (1, c) for c in s)
            return (special_key, natural_key(s)) if sort_natural else (special_key, s)
        return natural_key(s) if sort_natural else s

    if not sort_special and not sort_natural and not sort_case:
        def names(e: FileEntry) -> tuple:
            return (_fold_accents(e.pinyin_full).lower(), e.name.lower(), e.name)
    elif not sort_special and not sort_natural:
        def names(e: FileEntry) -> tuple:
            return (primary_text(e), e.name)
    else:
        def names(e: FileEntry) -> tuple:
            return (name_key(primary_text(e)), name_key(e.name), e.name)

    if col == COL_IDX["name"]:
        if not sort_special and not sort_natural and not sort_case:
            # The default sort, run on every listing: one string per entry, since
            # list.sort compares strings about twice as fast as tuples. NUL cannot
            # occur in a file name, so as a separator it orders the parts as the
            # tuple did; the one-character prefix is the type group.
            dir_prefix, file_prefix = chr(dir_group + 1), chr(file_group + 1)

            def name_string_key(e: FileEntry) -> str:
                name = e.name
                return ((dir_prefix if e.is_dir else file_prefix) + _fold_accents(e.pinyin_full).lower()
                        + "\0" + name.lower() + "\0" + name)
            return name_string_key
        return lambda e: (dir_group if e.is_dir else file_group, *names(e))
    if col == COL_IDX["ext"]:
        def ext_key(e: FileEntry) -> tuple:
            if folder_mode == "mixed" and e.is_dir:
                raw_ext = os.path.splitext(e.name)[1].lstrip(".")
            else:
                raw_ext = e.ext
            return (dir_group if e.is_dir else file_group,
                    raw_ext if sort_case else raw_ext.lower(), *names(e))
        return ext_key
    if col == COL_IDX["size"]:
        dir_size = 0 if folder_mode == "mixed" else -1
        return lambda e: (dir_group if e.is_dir else file_group,
                          e.size if e.size >= 0 else dir_size, *names(e))
    if col == COL_IDX["modified"]:
        return lambda e: (dir_group if e.is_dir else file_group, e.mtime, *names(e))
    if col == COL_IDX["permissions"]:
        def perm_key(e: FileEntry) -> tuple:
            perm = e.perm_str
            perm_val = perm[1:] if folder_mode == "mixed" and len(perm) > 1 else perm
            return (dir_group if e.is_dir else file_group, perm_val, *names(e))
        return perm_key
    if col == COL_IDX["owner"]:
        return lambda e: (dir_group if e.is_dir else file_group, e.owner, *names(e))
    if col == COL_IDX["path"]:
        return lambda e: (dir_group if e.is_dir else file_group, e.rel_dir, name_key(e.name), e.name)
    if col == COL_IDX["color_tag"]:
        from atbcmder.core.sorting import ColorTagSortKey

        def tag_key(e: FileEntry) -> tuple:
            path = getattr(e, "path", None) or getattr(e, "full_path", None)
            tags = color_tag_cache.get(path, []) if path else []
            return (dir_group if e.is_dir else file_group, ColorTagSortKey(tags), name_key(e.name), e.name)
        return tag_key
    return lambda e: (dir_group if e.is_dir else file_group, *names(e))
