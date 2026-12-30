"""
File list table view used by file panel tabs (selection, keyboard, drag & drop, column sizing).

Split out of ``file_panel.py`` (issue #130).
"""
from __future__ import annotations

import datetime
import logging
import weakref

from PySide6.QtCore import Qt, Signal, QModelIndex, QEvent, QObject, QTimer, QPoint, QSize, QRect, QSortFilterProxyModel
from PySide6.QtGui import (
    QKeyEvent, QMouseEvent, QDragEnterEvent, QDragMoveEvent, QDropEvent, QFontMetrics
)
from PySide6.QtWidgets import (
    QWidget, QTableView, QHeaderView, QAbstractItemView, QApplication,
    QRubberBand, QToolTip, QStyleOptionViewItem, QMenu,
)

from ..core.config import Config
from ..core.fs_model import FileSystemModel, FileEntry, COL_IDX
from ..core.hotkeys import HotkeyManager
from ..core.i18n import tr
from ..core.panel_columns import CONFIGURABLE_COLUMNS, load_column_config
from .delegates import (
    RenameDelegate,
    MacFileItemDelegate,
    ColorTagDelegate,
    safe_hide_tooltip,
    strip_seconds_format,
)
from .main_window_support import _safe_delete_later
from .resize_interaction import DividerHeaderView, HeaderResizeCursorController
from .swipe_gesture_indicator import show_swipe_indicator
from .trackpad_navigation import BACK, TrackpadNavigationFilter
from .utils import get_app_icon_by_name
from ..core.theme_manager import ThemeManager

logger = logging.getLogger(__name__)


def _source_model(model):
    """Unwrap QSortFilterProxyModel chain to the underlying source model."""
    while isinstance(model, QSortFilterProxyModel):
        model = model.sourceModel()
    return model


def _map_row_to_source(model, view_row: int) -> int:
    """Map a view row index through any QSortFilterProxyModel chain."""
    cur = model
    row = view_row
    while isinstance(cur, QSortFilterProxyModel) and row >= 0:
        idx = cur.index(row, 0)
        if not idx.isValid():
            return -1
        row = cur.mapToSource(idx).row()
        cur = cur.sourceModel()
    return row


def _source_entry_at(model, view_row: int) -> FileEntry | None:
    """Return the source FileEntry for *view_row*, unwrapping proxy models."""
    if model is None or view_row < 0:
        return None
    src = _source_model(model)
    src_row = _map_row_to_source(model, view_row)
    if src_row >= 0 and hasattr(src, "entry_at"):
        return src.entry_at(src_row)
    return None


def _apply_range_selection(
    view: QAbstractItemView,
    anchor: int,
    row: int,
    *,
    selected: bool | None = None,
    toggle: bool = False,
) -> None:
    """Select, deselect, or toggle a visual row range, mapping through proxy models."""
    m = view.model()
    if m is None:
        return
    is_proxy = isinstance(m, QSortFilterProxyModel)
    src = _source_model(m)
    src_anchor = _map_row_to_source(m, anchor) if is_proxy else anchor
    src_row = _map_row_to_source(m, row) if is_proxy else row
    if src_anchor < 0 or src_row < 0:
        return

    if toggle:
        if is_proxy and hasattr(src, "select_indices"):
            lo, hi = min(anchor, row), max(anchor, row)
            mapped_rows = {
                _map_row_to_source(m, r)
                for r in range(lo, hi + 1)
            }
            mapped_rows.discard(-1)
            current_sel = set(getattr(src, "_selected", set()))
            src.select_indices(current_sel ^ mapped_rows, add=False)
        elif hasattr(src, "toggle_range_selection"):
            src.toggle_range_selection(src_anchor, src_row)
        return

    if hasattr(src, "select_range"):
        if selected is None:
            is_anchor_selected = (
                src.is_selected(src_anchor)
                if hasattr(src, "is_selected")
                else (src_anchor in getattr(src, "_selected", set()))
            )
            target_state = not is_anchor_selected
        else:
            target_state = selected

        if is_proxy and hasattr(src, "select_indices"):
            lo, hi = min(anchor, row), max(anchor, row)
            mapped_rows = {
                _map_row_to_source(m, r)
                for r in range(lo, hi + 1)
            }
            mapped_rows.discard(-1)
            if target_state:
                src.select_indices(mapped_rows, add=True)
            else:
                current_sel = set(getattr(src, "_selected", set()))
                src.select_indices(current_sel - mapped_rows, add=False)
        else:
            src.select_range(src_anchor, src_row, target_state)
    elif hasattr(src, "toggle_range_selection"):
        src.toggle_range_selection(src_anchor, src_row)


def _create_trackpad_filter(view: QAbstractItemView, cfg: Config) -> TrackpadNavigationFilter:
    """Create a TrackpadNavigationFilter without forming a reference cycle on *view*."""
    view_ref = weakref.ref(view)

    def _on_swipe(direction: str) -> None:
        v = view_ref()
        if v is not None and hasattr(v, "_on_trackpad_navigate"):
            v._on_trackpad_navigate(direction)

    return TrackpadNavigationFilter(
        _on_swipe,
        lambda: bool(cfg.get("view", "trackpad_swipe_navigation", default=False)),
        view,
    )


class FileTableView(QTableView):
    """
    QTableView customized for file listing with custom keyboard navigation
    and double-click handling.
    """
    activated_entry = Signal(FileEntry)
    space_pressed = Signal(int)
    files_dropped = Signal(list, str, bool)
    drop_requested = Signal(list, str, Qt.DropAction)
    quick_search_triggered = Signal(str)
    active_item_changed = Signal(str)
    configure_columns_requested = Signal()
    fixed_widths_about_to_persist = Signal(dict)
    fixed_widths_persisted = Signal(dict)

    def _open_column_configuration(self) -> None:
        """Open Preferences directly on the File Views column configuration page."""
        self.configure_columns_requested.emit()
        window = self.window()
        if hasattr(window, "cmd_Options"):
            window.cmd_Options("File Views")

    def _on_header_context_menu(self, pos: QPoint) -> None:
        """Show right-click context menu on the column header bar."""
        header = self.horizontalHeader()
        menu = QMenu(header)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        act_configure = menu.addAction(tr("Configure Columns..."))
        icon = get_app_icon_by_name("opt-fileview", 16)
        if not icon.isNull():
            act_configure.setIcon(icon)
        act_configure.triggered.connect(self._open_column_configuration)

        try:
            menu.exec(header.mapToGlobal(pos))
        finally:
            _safe_delete_later(menu)

    def _on_trackpad_navigate(self, direction: str) -> None:
        """Run the history command matching a detected trackpad swipe."""
        show_swipe_indicator(self.viewport(), direction)
        window = self.window()
        if hasattr(window, "execute_command"):
            # History commands act on the active panel; focusing this view first
            # makes the panel under the cursor active (same as clicking it).
            if not self.hasFocus():
                self.setFocus(Qt.FocusReason.MouseFocusReason)
            window.execute_command("cm_ViewHistoryPrev" if direction == BACK else "cm_ViewHistoryNext")

    def focusNextPrevChild(self, next: bool) -> bool:
        """Prevent Qt from swallowing Tab for widget focus navigation."""
        return False

    def __init__(self, model: FileSystemModel, parent: QWidget | None = None, side: str = "left") -> None:
        super().__init__(parent)
        self._connected_source_model: object | None = None
        self._last_max_visible_size: int = 0
        self.setModel(model)
        self._side = side
        self._cfg = Config()
        self._auto_fitting = False
        self._width_dirty = False
        self._user_resized_cols = False
        self._last_fitted_vp_width = -1
        self._natural_widths_cache: dict[int, int] | None = None
        self._natural_widths_cache_key: tuple | None = None
        self._date_width_cache: tuple[tuple[str, str], int] | None = None
        self._brief_view = False
        self._init_done = False
        self._header_mouse_pressed = False
        self._simulating_user_drag = False
        self._moving_sections = False
        self._tab_column_widths: dict[str, int] = {}
        # Columns hidden only because the panel is too narrow (#450). They are
        # never written to config and return as soon as there is room again.
        self._auto_hidden: set[int] = set()

        # Configure visual behavior
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setShowGrid(False)
        self.setCornerButtonEnabled(False)
        self.setAlternatingRowColors(False)
        self.verticalHeader().setVisible(False)
        from .typography import row_height
        self.verticalHeader().setDefaultSectionSize(row_height(self.font()))

        # Enable whole-row mouse hover tracking
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self._hovered_row: int = -1
        self._drop_target_row: int = -1

        # Adjust headers
        self.setHorizontalHeader(DividerHeaderView(Qt.Orientation.Horizontal, self))
        header = self.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSectionsMovable(True)
        header.setStretchLastSection(True)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setMouseTracking(True)
        self._header_resize_cursor = HeaderResizeCursorController(header)
        self._header_resize_cursor.drag_finished.connect(self._on_header_drag_finished)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._on_header_context_menu)
        
        if ThemeManager.instance().get_theme() == "stylish":
            self.setItemDelegate(MacFileItemDelegate(self))
        else:
            self.setItemDelegate(RenameDelegate(self))


        # Apply column widths (auto-fit or restored from config).
        # Guard with _auto_fitting so the initial programmatic resizes are not
        # mistaken for a user drag (which would flip auto_fit off).
        self._auto_fitting = True
        try:
            if "path" in COL_IDX:
                self.setColumnHidden(COL_IDX["path"], True)
            # Color tag column: register delegate; hidden by default,
            # auto-shown only when the current directory has tagged files and feature is enabled.
            if "color_tag" in COL_IDX:
                import sys as _sys
                self.setItemDelegateForColumn(COL_IDX["color_tag"], ColorTagDelegate(self))
                self.setColumnHidden(COL_IDX["color_tag"], True)
                if _sys.platform == "darwin":
                    model.color_tag_column_visibility_changed.connect(
                        self._on_color_tag_column_visibility
                    )
            self.apply_column_config()
            self._apply_column_widths()
        finally:
            self._auto_fitting = False

        # Recalc triggers: model reset (dir load/filter) re-fits when auto-fit on.
        model.modelAboutToBeReset.connect(self._on_model_about_to_reset)
        model.modelReset.connect(self._on_model_reset)
        # Debounced persistence of manually-dragged widths.
        self._persist_timer = QTimer(self)
        self._persist_timer.setSingleShot(True)
        self._persist_timer.setInterval(300)
        self._persist_timer.timeout.connect(self._persist_widths)
        # Viewport tracking: keep model informed of visible rows for targeted polling
        self.verticalScrollBar().valueChanged.connect(self._update_viewport_rows)
        self.verticalScrollBar().valueChanged.connect(self._on_scroll_update_hover)

        # Enable sorting
        self.setSortingEnabled(True)
        self.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        
        # Enable drag and drop
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        
        # Connect signals
        self.doubleClicked.connect(self._on_double_clicked)
        self.selectionModel().currentChanged.connect(self._on_current_changed)
        self.verticalScrollBar().valueChanged.connect(lambda *_: safe_hide_tooltip())
        self.horizontalScrollBar().valueChanged.connect(lambda *_: safe_hide_tooltip())

        self._is_background_click = False
        self._anchor_row = -1

        # Two-finger horizontal trackpad swipe -> directory history (issue #185).
        # The option is read per event so toggling it applies without a restart.
        self._trackpad_filter = _create_trackpad_filter(self, self._cfg)
        self.viewport().installEventFilter(self._trackpad_filter)
        self.installEventFilter(self._trackpad_filter)
        self._rubber_band: QRubberBand | None = None
        self._rubberband_active = False
        self._rubberband_origin = QPoint()
        self._rubberband_initial_selected: set[int] = set()

        # Spring-loaded folder timer
        self._spring_timer = QTimer(self)
        self._spring_timer.setSingleShot(True)
        self._spring_timer.timeout.connect(self._on_spring_timer_timeout)
        self._spring_target_dir: str | None = None

        try:
            cs = self._cfg.clipboard_service
            if cs:
                cs.clipboard_changed.connect(self.viewport().update)
        except Exception as exc:  # Cut-state repaint is cosmetic; items still paste correctly.
            logger.debug("Failed to connect clipboard_changed signal: %s", exc)

        # Detect manual user drags to auto-disable auto-fit and persist widths.
        header.installEventFilter(self)
        header.sectionResized.connect(self._on_section_resized)
        header.sectionMoved.connect(self._on_section_moved)
        self._init_done = True

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.horizontalHeader():
            etype = event.type()
            if etype == QEvent.Type.MouseButtonPress:
                if getattr(event, "button", None) and event.button() == Qt.MouseButton.LeftButton:
                    self._header_mouse_pressed = True
            elif etype == QEvent.Type.MouseButtonRelease:
                if getattr(event, "button", None) and event.button() == Qt.MouseButton.LeftButton:
                    self._header_mouse_pressed = False
                    QTimer.singleShot(0, self._check_and_show_selection_tooltip)
        return super().eventFilter(watched, event)

    def _on_double_clicked(self, index: QModelIndex) -> None:
        safe_hide_tooltip()
        if not index.isValid():
            return
        entry = _source_entry_at(self.model(), index.row())
        if entry:
            self.activated_entry.emit(entry)

    def focusInEvent(self, event: QEvent) -> None:
        super().focusInEvent(event)
        model = _source_model(self.model())
        if model and hasattr(model, "set_active_panel"):
            model.set_active_panel(True)
        self.viewport().update()
        if self.currentIndex().isValid():
            self._check_and_show_selection_tooltip()

    def focusOutEvent(self, event: QEvent) -> None:
        self._header_mouse_pressed = False
        super().focusOutEvent(event)
        safe_hide_tooltip()
        model = _source_model(self.model())
        if model and hasattr(model, "set_active_panel"):
            model.set_active_panel(False)
        self.viewport().update()

    def _on_current_changed(self, current: QModelIndex, previous: QModelIndex) -> None:
        src = _source_model(self.model())
        if current.isValid():
            src_row = _map_row_to_source(self.model(), current.row())
            if src and hasattr(src, "set_active_row"):
                src.set_active_row(src_row)
            if not (QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier):
                self._anchor_row = current.row()
            entry = _source_entry_at(self.model(), current.row())
            if entry:
                self.active_item_changed.emit(str(entry.path))
            self._check_and_show_selection_tooltip(current)
        else:
            if src and hasattr(src, "set_active_row"):
                src.set_active_row(-1)
            self._anchor_row = -1
            safe_hide_tooltip()

    def _check_and_show_selection_tooltip(self, index: QModelIndex | None = None) -> bool:
        if index is None:
            index = self.currentIndex()
        if not index.isValid():
            safe_hide_tooltip()
            return False

        name_col = COL_IDX.get("name", 0)
        name_idx = index.siblingAtColumn(name_col) if hasattr(index, "siblingAtColumn") else self.model().index(index.row(), name_col)
        m = self.model()
        entry = None
        if hasattr(m, "mapToSource"):
            src_idx = m.mapToSource(name_idx)
            src_model = m.sourceModel()
            if hasattr(src_model, "entry_at"):
                entry = src_model.entry_at(src_idx.row())
            elif hasattr(src_model, "data"):
                entry = src_model.data(src_idx, Qt.ItemDataRole.UserRole)
        elif hasattr(m, "entry_at"):
            entry = m.entry_at(name_idx.row())
        elif hasattr(m, "data"):
            entry = m.data(name_idx, Qt.ItemDataRole.UserRole)

        if not entry or getattr(entry, "name", "") == "..":
            safe_hide_tooltip()
            return False

        rect = self.visualRect(name_idx)
        if not rect.isValid() or rect.width() <= 0:
            safe_hide_tooltip()
            return False

        opt = QStyleOptionViewItem()
        self.initViewItemOption(opt)
        # NOTE: do NOT set opt.rect here — Qt macOS style wraps CJK text to
        # the cell width when rect is set, returning a wrapped (small) width
        # instead of the full text width, so truncation detection silently
        # fails for Chinese/Japanese/Korean filenames.
        delegate = self.itemDelegateForIndex(name_idx) if hasattr(self, "itemDelegateForIndex") else self.itemDelegate()
        if delegate:
            needed_w = delegate.sizeHint(opt, name_idx).width()
            if needed_w > rect.width():
                full_text = str(name_idx.data(Qt.ItemDataRole.DisplayRole) or entry.name or "")
                if full_text:
                    global_pos = self.viewport().mapToGlobal(rect.bottomLeft() + QPoint(8, 2))
                    row_rect = QRect(0, rect.y(), max(self.viewport().width(), rect.width()), rect.height())
                    QToolTip.showText(global_pos, full_text, self.viewport(), row_rect, 3000)
                    return True
        safe_hide_tooltip()
        return False

    def set_brief_view(self, enabled: bool) -> None:
        self._brief_view = enabled
        self._user_resized_cols = False
        self._auto_hidden.clear()
        self._invalidate_natural_widths_cache()
        # Brief view hides the secondary columns (ext, size, modified,
        # permissions, owner); leaving it restores the user's column layout.
        # Path is managed exclusively by flat-view toggling and color_tag by
        # color tag visibility.
        if enabled:
            for key in CONFIGURABLE_COLUMNS:
                self.setColumnHidden(COL_IDX[key], True)
        else:
            self.apply_column_config()
        self._apply_column_widths()

    def apply_column_config(self) -> None:
        """Apply the configured secondary column order and visibility (issue #237).

        Only the header's visual order changes; model column indices stay fixed.
        Name is pinned at visual index 0 and always visible.  Brief view takes
        precedence: the layout is applied when brief view is turned off.
        """
        if self._brief_view:
            return
        self._user_resized_cols = False
        self._auto_hidden.clear()
        self._invalidate_natural_widths_cache()
        order, visible = load_column_config(self._cfg)
        header = self.horizontalHeader()
        name_col = COL_IDX["name"]
        self._moving_sections = True
        try:
            for target, logical in enumerate([name_col] + [COL_IDX[k] for k in order]):
                current = header.visualIndex(logical)
                if current != target:
                    header.moveSection(current, target)
        finally:
            self._moving_sections = False
        self.setColumnHidden(name_col, False)
        for key in order:
            self.setColumnHidden(COL_IDX[key], not visible[key])

    def _on_section_moved(self, logical: int, old_visual: int, new_visual: int) -> None:
        """Keep the Name column pinned first when the user drags header sections."""
        if self._moving_sections:
            return
        header = self.horizontalHeader()
        name_visual = header.visualIndex(COL_IDX["name"])
        if name_visual != 0:
            self._moving_sections = True
            try:
                header.moveSection(name_visual, 0)
            finally:
                self._moving_sections = False

    # ------------------------------------------------------------------
    # Column width: auto-fit vs fixed
    # ------------------------------------------------------------------

    _FALLBACK_WIDTHS = {0: 500, 1: 60, 2: 90, 3: 140, 4: 100, 5: 100, 6: 200, 7: 40}
    _MIN_WIDTH = 24
    _MAX_SAMPLE = 500  # cap rows sampled for average-text-width computation

    def _invalidate_natural_widths_cache(self) -> None:
        """Drop cached unclamped column widths so the next fit re-measures rows."""
        self._natural_widths_cache = None
        self._natural_widths_cache_key = None
        self._date_width_cache = None

    def _disconnect_source_model_signals(self) -> None:
        src = self._connected_source_model
        if src is None:
            return
        self._connected_source_model = None
        for sig_name, slot in (
            ("selection_changed", self._on_source_selection_changed),
            ("summary_changed", self._on_source_summary_changed),
        ):
            sig = getattr(src, sig_name, None)
            if sig is not None:
                try:
                    sig.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass

    def _connect_source_model_signals(self, model: object) -> None:
        src = _source_model(model) if model is not None else None
        if src is None:
            self._last_max_visible_size = 0
            return
        self._connected_source_model = src
        self._last_max_visible_size = src.max_visible_size() if hasattr(src, "max_visible_size") else 0
        if hasattr(src, "selection_changed"):
            src.selection_changed.connect(self._on_source_selection_changed)
        if hasattr(src, "summary_changed"):
            src.summary_changed.connect(self._on_source_summary_changed)

    def _on_source_selection_changed(self, *_args: object) -> None:
        # Repaint visual neighbours so contiguous marked group borders update under any sort order.
        self.viewport().update()

    def _on_source_summary_changed(self) -> None:
        src = self._connected_source_model
        if src is None or not hasattr(src, "max_visible_size"):
            return
        new_max = src.max_visible_size()
        if new_max != self._last_max_visible_size:
            self._last_max_visible_size = new_max
            # Qt's update() natively coalesces multiple calls per tick without re-sorting proxies.
            self.viewport().update()

    def setModel(self, model) -> None:
        self._disconnect_source_model_signals()
        self._invalidate_natural_widths_cache()
        super().setModel(model)
        self._connect_source_model_signals(model)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.LanguageChange,
            QEvent.Type.StyleChange,
        ):
            self._invalidate_natural_widths_cache()
        super().changeEvent(event)

    def _on_model_about_to_reset(self) -> None:
        safe_hide_tooltip()
        self._saved_vscroll = self.verticalScrollBar().value()
        self._saved_hscroll = self.horizontalScrollBar().value()

    def _on_color_tag_column_visibility(self, visible: bool) -> None:
        """Show or hide col 7 based on whether the current directory has tagged files."""
        if "color_tag" not in COL_IDX:
            return
        col = COL_IDX["color_tag"]
        # If the feature is disabled in config (or the OS has no Finder tags),
        # the column must ALWAYS stay hidden
        from atbcmder.platform.capabilities import feature_available
        if not feature_available("finder_color_tags") or not self._cfg.get("view", "show_color_tags", default=False):
            visible = False
        was_hidden = self.isColumnHidden(col)
        self.setColumnHidden(col, not visible)
        if was_hidden != (not visible):
            self._invalidate_natural_widths_cache()
        if visible:
            fallback = self._FALLBACK_WIDTHS.get(col, 40)
            # Ensure the column stays compact (never blown up by text metrics)
            if self.columnWidth(col) < 20 or self.columnWidth(col) > 60:
                self.setColumnWidth(col, fallback)

    def _update_viewport_rows(self) -> None:
        """Notify the model of the currently visible row range for viewport-targeted polling."""
        model = self.model()
        if model is None or not hasattr(model, "set_viewport_rows"):
            return
        vp = self.viewport()
        top_idx = self.indexAt(vp.rect().topLeft())
        bottom_idx = self.indexAt(vp.rect().bottomLeft())
        first = top_idx.row() if top_idx.isValid() else 0
        last = bottom_idx.row() if bottom_idx.isValid() else model.rowCount() - 1
        if first >= 0 and last >= first:
            model.set_viewport_rows(first, last)

    def _update_row_viewport(self, row: int) -> None:
        """Repaint the specified visual row's viewport rectangle."""
        if row < 0:
            return
        m = self.model()
        if not m or row >= m.rowCount():
            return
        y = self.rowViewportPosition(row)
        h = self.rowHeight(row)
        if y + h >= 0 and y <= self.viewport().height():
            self.viewport().update(0, y, self.viewport().width(), h)

    def _on_scroll_update_hover(self, *_) -> None:
        """Update hovered row when scrolling while cursor is inside viewport."""
        from PySide6.QtGui import QCursor
        cursor_pos = self.viewport().mapFromGlobal(QCursor.pos())
        if self.viewport().rect().contains(cursor_pos):
            new_row = self.rowAt(cursor_pos.y())
            if new_row != self._hovered_row:
                old_row = self._hovered_row
                self._hovered_row = new_row
                self._update_row_viewport(old_row)
                self._update_row_viewport(new_row)
        elif self._hovered_row != -1:
            old_row = self._hovered_row
            self._hovered_row = -1
            self._update_row_viewport(old_row)

    def _on_model_reset(self) -> None:
        """Re-apply column widths and restore scroll position after a directory load/filter reset."""
        self._hovered_row = -1
        src = self._connected_source_model
        if src is not None and hasattr(src, "max_visible_size"):
            self._last_max_visible_size = src.max_visible_size()
        # A quick-filter keystroke only hides rows: keep the widths fitted to
        # the full listing instead of re-measuring every cell per keystroke.
        if not getattr(self.model(), "filter_reset_in_progress", False):
            self._user_resized_cols = False
            self._invalidate_natural_widths_cache()
            self._apply_column_widths()
        if hasattr(self, "_saved_vscroll"):
            self.verticalScrollBar().setValue(self._saved_vscroll)
        if hasattr(self, "_saved_hscroll"):
            self.horizontalScrollBar().setValue(self._saved_hscroll)
        self._check_and_show_selection_tooltip()

    def _apply_column_widths(self) -> None:
        """Apply either auto-fit or restored fixed widths to all visible columns."""
        self._invalidate_natural_widths_cache()
        mode = self._cfg.get("view", "auto_fit_mode", default="average")
        if mode in ("max", "average"):
            self._auto_fit_columns(mode)
        else:
            self._restore_fixed_widths()

    def _configured_date_format(self) -> str:
        return (
            self._cfg.get("view", "datetime_format_long", default="")
            or self._cfg.get("view", "date_format", default="%Y-%m-%d %H:%M")
        )

    def _date_column_width(self, fm: QFontMetrics | None = None, *, drop_seconds: bool = False) -> int:
        """Width that fits a timestamp in the configured date format at the current font."""
        fmt = self._configured_date_format()
        if drop_seconds:
            fmt = strip_seconds_format(fmt)
            fm = fm or QFontMetrics(self.font())
        if fm is None:
            cache_key = (self.font().key(), fmt)
            if self._date_width_cache is not None and self._date_width_cache[0] == cache_key:
                return self._date_width_cache[1]
            fm = QFontMetrics(self.font())
        else:
            cache_key = None
        # Wide sample: two-digit fields, a long month/weekday name, late hour.
        sample_dt = datetime.datetime(2026, 9, 28, 23, 58, 58)
        try:
            sample = sample_dt.strftime(fmt)
        except ValueError:
            sample = sample_dt.strftime("%Y-%m-%d %H:%M")
        width = fm.horizontalAdvance(sample) + 30  # cell padding plus sort-indicator room
        if cache_key is not None:
            self._date_width_cache = (cache_key, width)
        return width

    def _clamp_columns_to_viewport(self, widths: dict[int, int], vp_w: int) -> dict[int, int]:
        """Scale desired column widths proportionally when their sum exceeds *vp_w*."""
        total = sum(widths.values())
        if total <= vp_w or vp_w <= 0 or not widths:
            return widths

        color_tag_col = COL_IDX.get("color_tag", 7)
        date_col = COL_IDX.get("modified", 3)
        size_col = COL_IDX.get("size", 2)
        date_floor = self._date_column_width()
        fm = QFontMetrics(self.font())
        floors: dict[int, int] = {}
        for col, w in widths.items():
            if col == 0:
                floor = min(w, max(110, int(vp_w * 0.25)))
            elif col == color_tag_col:
                floor = min(w, 32)
            elif col == date_col:
                # A clipped timestamp is useless; let the Name column give way first.
                floor = min(w, date_floor)
            elif col == size_col:
                floor = min(w, max(48, self._size_floor(fm)))
            else:
                floor = min(w, 48)
            floors[col] = max(1, min(w, floor))
        if sum(floors.values()) > vp_w and date_col in floors:
            # Seconds go before the rest of the timestamp is cut (#450).
            floors[date_col] = max(1, min(widths[date_col], self._date_column_width(fm, drop_seconds=True)))

        floor_sum = sum(floors.values())
        if floor_sum > vp_w and date_col in widths:
            # Too narrow to keep the full timestamp: restore the pre-fit default so
            # the proportional squeeze below does not take the space from Name.
            capped = min(widths[date_col], self._FALLBACK_WIDTHS.get(date_col, 140))
            total -= widths[date_col] - capped
            widths = {**widths, date_col: capped}
            floor_sum -= floors[date_col] - min(capped, 48)
            floors[date_col] = max(1, min(capped, 48))
        if floor_sum <= vp_w:
            slack = total - floor_sum
            avail_slack = vp_w - floor_sum
            ratio = (avail_slack / slack) if slack > 0 else 0.0
            clamped = {
                col: floors[col] + int((w - floors[col]) * ratio)
                for col, w in widths.items()
            }
        else:
            min_floor = min(self._MIN_WIDTH, max(1, vp_w // len(widths)))
            scale = vp_w / total
            clamped = {
                col: max(min_floor, int(w * scale))
                for col, w in widths.items()
            }

        excess = sum(clamped.values()) - vp_w
        if excess > 0:
            for col in sorted(clamped, key=clamped.__getitem__, reverse=True):
                if excess <= 0:
                    break
                reducible = max(0, clamped[col] - 1)
                cut = min(reducible, excess)
                clamped[col] -= cut
                excess -= cut
        return clamped

    def _refit_if_viewport_changed(self) -> None:
        if (
            self._user_resized_cols
            or not self.isVisible()
            or self.viewport().width() <= 0
            or self._cfg.get("view", "auto_fit_mode", default="average") != "average"
        ):
            return
        vp_w = self.viewport().width()
        if vp_w != self._last_fitted_vp_width:
            self._auto_fit_columns("average")

    def _natural_widths_key(self, model, mode: str) -> tuple:
        padding = float(self._cfg.get("view", "auto_fit_padding", default=1.0))
        visible_cols = tuple(
            col for col in range(model.columnCount())
            if not self.isColumnHidden(col) or col in self._auto_hidden
        )
        return (
            id(model),
            model.rowCount(),
            self.font().key(),
            mode,
            padding,
            visible_cols,
            self._configured_date_format(),
        )

    def _compute_natural_widths(self, model, mode: str) -> dict[int, int]:
        """Measure unclamped desired widths for every visible column."""
        fm = QFontMetrics(self.font())
        padding = float(self._cfg.get("view", "auto_fit_padding", default=1.0))
        n_rows = model.rowCount()
        step = max(1, (n_rows + self._MAX_SAMPLE - 1) // self._MAX_SAMPLE) if n_rows > self._MAX_SAMPLE else 1
        # Skip parent directory entry ".." so it does not skew file width
        # metrics; resolved once per row instead of once per row and column.
        rows = [
            row for row in range(0, n_rows, step)
            if model.data(model.index(row, 0), Qt.ItemDataRole.DisplayRole) != ".."
        ]
        desired_widths: dict[int, int] = {}
        for col in range(model.columnCount()):
            if self.isColumnHidden(col) and col not in self._auto_hidden:
                continue
            widths = []
            for row in rows:
                idx = model.index(row, col)
                text = model.data(idx, Qt.ItemDataRole.DisplayRole)
                if text:
                    widths.append(fm.horizontalAdvance(str(text)))

            header_label = model.headerData(col, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
            header_w = fm.horizontalAdvance(str(header_label)) if header_label else 0
            min_header_w = header_w + 35 if header_w else self._MIN_WIDTH

            if not widths:
                avg = 0
                max_w = 0
            else:
                avg = int(sum(widths) / len(widths))
                max_w = max(widths)

            if col == 0:
                # Name column: accounts for icon (16px), cell padding and breathing room
                extra = 40
                if not widths:
                    w = max(min_header_w, 200)
                elif mode == "max":
                    w = max(min_header_w, max_w + 50, 200)
                else:
                    calc_w = int(avg * padding) + extra
                    w = max(min_header_w, max_w + extra, calc_w, 200)
            else:
                # Secondary columns (Ext, Size, Date, Permissions, Owner, Path)
                fallback = self._FALLBACK_WIDTHS.get(col, 100)
                if col == COL_IDX.get("color_tag", 7):
                    # Color tag indicator column: contains dots only (no text cells), keep compact
                    col_header_w = fm.horizontalAdvance(str(header_label)) if header_label else 0
                    w = max(col_header_w + 12, fallback)
                    w = min(w, 42)
                elif not widths:
                    w = max(min_header_w, fallback)
                elif col == 6 and mode == "average":  # Path column in flat view
                    calc_w = int(avg * padding) + 20
                    w = max(min_header_w, max_w + 20, calc_w)
                elif mode == "max":
                    w = max(min_header_w, max_w + 30)
                else:
                    w = max(min_header_w, max_w + 30)
                    w = min(w, fallback * 2)

            if col == COL_IDX.get("modified", 3):
                w = max(w, self._date_column_width(fm))
            desired_widths[col] = w
        return desired_widths

    def _auto_fit_columns(self, mode: str) -> None:
        """Size each visible column based on the chosen mode (max or average)."""
        model = self.model()
        if model is None or (model.rowCount() == 0 and not self.isVisible()):
            return
        cache_key = self._natural_widths_key(model, mode)
        if self._natural_widths_cache is not None and self._natural_widths_cache_key == cache_key:
            desired_widths = self._natural_widths_cache
        else:
            desired_widths = self._compute_natural_widths(model, mode)
            self._natural_widths_cache = desired_widths
            self._natural_widths_cache_key = cache_key

        vp_w = self.viewport().width()
        hide: set[int] = set()
        if mode == "average" and self.isVisible() and vp_w > 0:
            hide = self._columns_to_auto_hide(desired_widths, vp_w)
            shown = {col: w for col, w in desired_widths.items() if col not in hide}
            desired_widths = self._clamp_columns_to_viewport(shown, vp_w)
            self._last_fitted_vp_width = vp_w
        else:
            desired_widths = {col: w for col, w in desired_widths.items() if col not in self._auto_hidden}
            hide = set(self._auto_hidden)

        self._auto_fitting = True
        try:
            self._apply_auto_hidden(hide)
            for col, w in desired_widths.items():
                if self.columnWidth(col) != w:
                    self.setColumnWidth(col, w)
        finally:
            self._auto_fitting = False

    # Secondary columns give way in this order when a panel runs out of width (#450).
    _AUTO_HIDE_ORDER = ("owner", "permissions", "ext")
    #: Name keeps room for about this many characters before columns are hidden.
    _NAME_MIN_CHARS = 24

    def _name_floor(self, fm: QFontMetrics) -> int:
        # Mark slot, icon and cell padding come on top of the text itself.
        return fm.averageCharWidth() * self._NAME_MIN_CHARS + 50

    def _size_floor(self, fm: QFontMetrics) -> int:
        return fm.horizontalAdvance("999.9 MB") + 24

    def _readable_floor(self, col: int, width: int, fm: QFontMetrics) -> int:
        """Width a column needs to stay readable, never more than it asks for."""
        if col == COL_IDX.get("name", 0):
            return min(width, self._name_floor(fm))
        if col == COL_IDX.get("size", 2):
            return min(width, self._size_floor(fm))
        if col == COL_IDX.get("modified", 3):
            # Seconds are dropped before a timestamp is cut (see the delegate).
            return min(width, self._date_column_width(fm, drop_seconds=True))
        if col == COL_IDX.get("color_tag", 7):
            return min(width, 32)
        return min(width, 48)

    def _columns_to_auto_hide(self, widths: dict[int, int], vp_w: int) -> set[int]:
        """Pick the secondary columns to hide so Name, Size and Date stay readable."""
        fm = QFontMetrics(self.font())
        floors = {col: self._readable_floor(col, w, fm) for col, w in widths.items()}
        hide: set[int] = set()
        for key in self._AUTO_HIDE_ORDER:
            if sum(f for c, f in floors.items() if c not in hide) <= vp_w:
                break
            col = COL_IDX.get(key)
            if col is not None and col in widths:
                hide.add(col)
        return hide

    def _apply_auto_hidden(self, hide: set[int]) -> None:
        """Hide or restore auto-hidden columns without touching saved visibility."""
        for col in self._auto_hidden - hide:
            self.setColumnHidden(col, False)
        for col in hide - self._auto_hidden:
            if not self.isColumnHidden(col):
                self.setColumnHidden(col, True)
        self._auto_hidden = set(hide)

    def auto_hidden_columns(self) -> set[int]:
        """Columns currently hidden only because the panel is narrow."""
        return set(self._auto_hidden)

    def tab_column_widths(self) -> dict[str, int]:
        """Return a copy of this tab's custom fixed column widths."""
        return dict(self._tab_column_widths)

    def set_tab_column_widths(self, widths: dict[str, int] | None) -> None:
        """Store validated positive integer column widths for this tab."""
        cleaned: dict[str, int] = {}
        if isinstance(widths, dict):
            for col_name, width in widths.items():
                if (
                    isinstance(col_name, str)
                    and col_name
                    and isinstance(width, (int, float))
                    and not isinstance(width, bool)
                    and int(width) > 0
                ):
                    cleaned[col_name] = int(width)
        self._tab_column_widths = cleaned

    def freeze_fixed_widths(self, fallback_side_widths: dict[str, int] | None = None) -> None:
        """Snapshot the current fixed widths into this tab if it has none yet."""
        if self._tab_column_widths:
            return
        if fallback_side_widths is None:
            key = "column_widths_left" if self._side == "left" else "column_widths_right"
            base = self._cfg.get("view", key, default={}) or {}
        else:
            base = fallback_side_widths
        snapshot: dict[str, int] = {}
        if isinstance(base, dict):
            for col_name, width in base.items():
                if (
                    isinstance(col_name, str)
                    and col_name
                    and isinstance(width, (int, float))
                    and not isinstance(width, bool)
                    and int(width) > 0
                ):
                    snapshot[col_name] = int(width)
        model = self.model()
        col_count = model.columnCount() if model is not None else 0
        for col in range(col_count):
            if self.isColumnHidden(col):
                continue
            col_name = self._col_name_for(col)
            if not col_name or col_name in snapshot:
                continue
            if col == COL_IDX.get("modified", 3):
                snapshot[col_name] = max(self._FALLBACK_WIDTHS[col], self._date_column_width())
            elif col in self._FALLBACK_WIDTHS:
                snapshot[col_name] = self._FALLBACK_WIDTHS[col]
        self._tab_column_widths = snapshot

    def flush_pending_widths(self) -> None:
        """Persist any pending debounced column width changes immediately."""
        if hasattr(self, "_persist_timer") and self._persist_timer.isActive():
            self._persist_timer.stop()
        if getattr(self, "_width_dirty", False):
            self._persist_widths()

    def _on_header_drag_finished(self) -> None:
        QTimer.singleShot(0, self._check_and_show_selection_tooltip)
        if getattr(self, "_width_dirty", False):
            self.flush_pending_widths()

    def _restore_fixed_widths(self):
        """Restore per-tab fixed column widths, falling back to side defaults then built-ins."""
        key = "column_widths_left" if self._side == "left" else "column_widths_right"
        saved = self._cfg.get("view", key, default={}) or {}
        tab_saved = self._tab_column_widths
        self._auto_fitting = True
        try:
            if self._auto_hidden:
                self._apply_auto_hidden(set())
            for col in range(self.model().columnCount()):
                if self.isColumnHidden(col):
                    continue
                col_name = self._col_name_for(col)
                target_w: int | None = None
                if col_name and col_name in tab_saved and tab_saved[col_name] > 0:
                    target_w = int(tab_saved[col_name])
                elif (
                    col_name
                    and col_name in saved
                    and isinstance(saved[col_name], (int, float))
                    and not isinstance(saved[col_name], bool)
                    and int(saved[col_name]) > 0
                ):
                    target_w = int(saved[col_name])
                elif col == COL_IDX.get("modified", 3):
                    target_w = max(self._FALLBACK_WIDTHS[col], self._date_column_width())
                elif col in self._FALLBACK_WIDTHS:
                    target_w = self._FALLBACK_WIDTHS[col]
                if target_w is not None and self.columnWidth(col) != target_w:
                    self.setColumnWidth(col, target_w)
        finally:
            self._auto_fitting = False

    def _on_section_resized(self, logical: int, old: int, new: int) -> None:
        controller = getattr(self, "_header_resize_cursor", None)
        is_header_dragging = bool(controller is not None and controller.is_dragging)
        if (
            self._init_done
            and new != old
            and not self._header_mouse_pressed
            and not is_header_dragging
            and not self._auto_fitting
            and logical == COL_IDX.get("name", 0)
        ):
            self._check_and_show_selection_tooltip()
        # Ignore our own programmatic resizes (auto-fit / restore) and any
        # no-op emissions (Qt can fire with old == new).
        if self._auto_fitting or not self._init_done or new == old:
            return
        # Ignore programmatic hiding/collapsing of columns (e.g. setColumnHidden)
        if new <= 0 or self.isColumnHidden(logical):
            return
        # With StretchLastSection=True, Qt stretches the last visible column to
        # fill leftover space whenever other sections are resized or the view
        # width changes (e.g. async model reset).  Those auto-stretches are NOT
        # user drags and must not disable auto-fit, so ignore them.
        header = self.horizontalHeader()
        if header.stretchLastSection():
            # The stretched section is the last *visible* one in visual order
            # (columns can be reordered, so logical order is not enough).
            last_logical = -1
            for visual in range(header.count() - 1, -1, -1):
                c = header.logicalIndex(visual)
                if not self.isColumnHidden(c):
                    last_logical = c
                    break
            if logical == last_logical:
                return
        # Only treat as a user drag if the mouse was actually pressed on the header,
        # the resize cursor controller owns the active drag, or explicitly flagged in tests.
        is_user_drag = (
            getattr(self, "_header_mouse_pressed", False)
            or is_header_dragging
            or getattr(self, "_simulating_user_drag", False)
        )
        if not is_user_drag:
            return
        self._user_resized_cols = True
        # A user manually resized a column in this view.
        # Manual adjustments are local/temporary to this view and MUST NOT alter
        # the global configuration (such as auto_fit_mode).
        # Only persist fixed column widths if the global mode is already 'fixed'.
        if self._cfg.get("view", "auto_fit_mode", default="average") == "fixed":
            self._width_dirty = True
            self._persist_timer.start()

    def _persist_widths(self) -> None:
        if hasattr(self, "_persist_timer") and self._persist_timer.isActive():
            self._persist_timer.stop()
        if not self._width_dirty:
            return
        self._width_dirty = False
        key = "column_widths_left" if self._side == "left" else "column_widths_right"
        prev_side = dict(self._cfg.get("view", key, default={}) or {})
        self.fixed_widths_about_to_persist.emit(prev_side)
        tab_widths = dict(self._tab_column_widths)
        side_widths = dict(prev_side)
        for col in range(self.model().columnCount()):
            if self.isColumnHidden(col):
                continue
            col_name = self._col_name_for(col)
            if col_name:
                w = self.columnWidth(col)
                if w > 0:
                    tab_widths[col_name] = w
                    side_widths[col_name] = w
        self._tab_column_widths = tab_widths
        self._cfg.set("view", key, side_widths)
        self._cfg.save()
        self.fixed_widths_persisted.emit(dict(tab_widths))

    def closeEvent(self, event) -> None:
        self._header_mouse_pressed = False
        self.flush_pending_widths()
        super().closeEvent(event)

    @staticmethod
    def _col_name_for(col: int) -> str | None:
        for name, idx in COL_IDX.items():
            if idx == col:
                return name
        return None

    def edit(self, index: QModelIndex, trigger: QAbstractItemView.EditTrigger = QAbstractItemView.EditTrigger.AllEditTriggers, event: QEvent = None) -> bool:
        safe_hide_tooltip()
        if super().edit(index, trigger, event):
            model = self.model()
            from PySide6.QtCore import QSortFilterProxyModel
            if isinstance(model, QSortFilterProxyModel):
                model = model.sourceModel()
            if hasattr(model, '_is_editing'):
                model._is_editing = True
            return True
        return False
        
    def closeEditor(self, editor: QWidget, hint) -> None:
        super().closeEditor(editor, hint)
        model = self.model()
        from PySide6.QtCore import QSortFilterProxyModel
        if isinstance(model, QSortFilterProxyModel):
            model = model.sourceModel()
        if hasattr(model, '_is_editing'):
            model._is_editing = False

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        index = self.indexAt(event.position().toPoint())
        if index.isValid():
            self._on_double_clicked(index)
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()

        # Update hovered row when not rubberbanding
        if not self._rubberband_active:
            new_row = self.rowAt(pos.y())
            if new_row != self._hovered_row:
                old_row = self._hovered_row
                self._hovered_row = new_row
                self._update_row_viewport(old_row)
                self._update_row_viewport(new_row)
        else:
            if self._hovered_row != -1:
                old_row = self._hovered_row
                self._hovered_row = -1
                self._update_row_viewport(old_row)

        if self._rubberband_active and self._rubber_band:
            rect = QRect(self._rubberband_origin, pos).normalized()
            self._rubber_band.setGeometry(rect)

            # Auto-scroll when dragging near or outside viewport edge
            if pos.y() < 0:
                self.verticalScrollBar().setValue(self.verticalScrollBar().value() - 20)
            elif pos.y() > self.viewport().height():
                self.verticalScrollBar().setValue(self.verticalScrollBar().value() + 20)

            m = self.model()
            from PySide6.QtCore import QSortFilterProxyModel
            src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m

            intersecting = set()
            total_rows = m.rowCount()
            if total_rows > 0:
                r_start = self.rowAt(rect.top())
                if r_start < 0:
                    if rect.top() <= 0:
                        top_vis = self.rowAt(0)
                        r_start = top_vis if top_vis >= 0 else 0
                    else:
                        last_y = self.rowViewportPosition(total_rows - 1) + self.rowHeight(total_rows - 1)
                        if rect.top() >= last_y:
                            r_start = -1

                r_end = self.rowAt(rect.bottom())
                if r_end < 0:
                    last_y = self.rowViewportPosition(total_rows - 1)
                    if rect.bottom() >= last_y:
                        r_end = total_rows - 1
                    elif rect.bottom() < 0:
                        r_end = -1

                if r_start >= 0 and r_end >= 0 and r_start <= r_end:
                    for r in range(r_start, r_end + 1):
                        src_row = m.mapToSource(m.index(r, 0)).row() if isinstance(m, QSortFilterProxyModel) else r
                        entry = src.entry_at(src_row) if hasattr(src, "entry_at") else None
                        if entry and entry.name == "..":
                            continue
                        intersecting.add(src_row)

            combined = set(self._rubberband_initial_selected) | intersecting
            if hasattr(src, "select_indices"):
                src.select_indices(combined, add=False)
            self.viewport().update()
            event.accept()
            return

        if bool(event.buttons() & Qt.MouseButton.LeftButton) and getattr(self, "_drag_start_pos", None) is not None:
            dist = (pos - self._drag_start_pos).manhattanLength()
            if dist >= QApplication.startDragDistance():
                self._drag_start_pos = None
                self.startDrag(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction)
                return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_start_pos = None
        if self._rubberband_active:
            if self._rubber_band:
                self._rubber_band.hide()
            self._rubberband_active = False
            self.viewport().update()

        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and not self._is_background_click:
            QTimer.singleShot(0, self._check_and_show_selection_tooltip)

    def leaveEvent(self, event) -> None:
        if self._hovered_row != -1:
            old_row = self._hovered_row
            self._hovered_row = -1
            self._update_row_viewport(old_row)
        super().leaveEvent(event)


    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refit_if_viewport_changed()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_viewport_rows()
        self._refit_if_viewport_changed()

    def mousePressEvent(self, event) -> None:
        pos = event.position().toPoint()
        index = self.indexAt(pos)
        self._is_background_click = not index.isValid()
        mods = event.modifiers()
        has_cmd_or_ctrl = bool(mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
        has_shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)

        if not self._is_background_click:
            row = index.row()
            if event.button() == Qt.MouseButton.LeftButton:
                if has_cmd_or_ctrl:
                    self.setCurrentIndex(index)
                    self._anchor_row = row
                    src_row = _map_row_to_source(self.model(), row)
                    if src_row >= 0:
                        self.space_pressed.emit(src_row)
                    self._drag_start_pos = pos
                    event.accept()
                    return
                elif has_shift:
                    anchor = getattr(self, "_anchor_row", -1)
                    if anchor < 0:
                        anchor = row
                        self._anchor_row = anchor
                    _apply_range_selection(self, anchor, row)
                    self.setCurrentIndex(index)
                    event.accept()
                    return
                else:
                    self.setCurrentIndex(index)
                    self._anchor_row = row
                    self._drag_start_pos = pos
        else:
            self._drag_start_pos = None
            if event.button() == Qt.MouseButton.LeftButton:
                m = self.model()
                from PySide6.QtCore import QSortFilterProxyModel
                src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                if has_cmd_or_ctrl:
                    self._rubberband_initial_selected = set(getattr(src, "_selected", set()))
                else:
                    if hasattr(src, "deselect_all"):
                        src.deselect_all()
                    self._rubberband_initial_selected = set()

                self._rubberband_origin = pos
                if self._rubber_band is None:
                    self._rubber_band = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
                self._rubber_band.setGeometry(QRect(self._rubberband_origin, QSize()))
                self._rubber_band.show()
                self._rubberband_active = True
                event.accept()
                return

        # Right click shows context menu (foreground or background) immediately
        if event.button() == Qt.MouseButton.RightButton:
            if not self._is_background_click:
                self.setCurrentIndex(index)
                self._anchor_row = row

            pos = event.globalPosition().toPoint()
            window = self.window()
            panel = self.parent()
            while panel and type(panel).__name__ != "FilePanel":
                panel = panel.parent()

            if hasattr(window, "show_context_menu"):
                window.show_context_menu(pos, panel, background=self._is_background_click)
            elif panel and hasattr(panel, "_show_context_menu"):
                panel._show_context_menu(pos, background=self._is_background_click)

            event.accept()
            return

        super().mousePressEvent(event)

    def select_or_deselect_current(self, calculate_size: bool = True) -> None:
        row = self.currentIndex().row()
        if row < 0 and self.model().rowCount() > 0:
            row = 0
            self.setCurrentIndex(self.model().index(0, 0))
        if row >= 0:
            src_row = _map_row_to_source(self.model(), row)
            if src_row >= 0:
                self.space_pressed.emit(src_row)
                if calculate_size:
                    entry = _source_entry_at(self.model(), row)
                    src = _source_model(self.model())
                    if entry and entry.is_dir and entry.name != ".." and hasattr(src, "calculate_dir_size"):
                        src.calculate_dir_size(src_row)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.state() == QAbstractItemView.State.EditingState:
            super().keyPressEvent(event)
            return

        key = event.key()
        mods = event.modifiers()
        alt = Qt.KeyboardModifier.AltModifier
        shift = Qt.KeyboardModifier.ShiftModifier
        only_alt = (mods & ~Qt.KeyboardModifier.KeypadModifier) == alt

        window = self.window()
        no_modifiers = not bool(
            mods & (
                Qt.KeyboardModifier.AltModifier
                | Qt.KeyboardModifier.ControlModifier
                | Qt.KeyboardModifier.MetaModifier
                | Qt.KeyboardModifier.ShiftModifier
            )
        )
        if key == Qt.Key.Key_Slash and no_modifiers and hasattr(window, "show_semantic_filter"):
            window.show_semantic_filter("/")
            event.accept()
            return

        if key == Qt.Key.Key_Escape:
            model = self.model()
            from PySide6.QtCore import QSortFilterProxyModel
            source = model.sourceModel() if isinstance(model, QSortFilterProxyModel) else model
            if getattr(source, "is_semantic_results", False) and hasattr(window, "exit_semantic_filter"):
                window.exit_semantic_filter()
                event.accept()
                return

        # --- Handle Alt+Down explicitly before HotkeyManager (macOS sends different key codes
        #     for Option+arrow via the input method, so keyCombination() may be unreliable) ---
        if key == Qt.Key.Key_Down and only_alt:
            window = self.window()
            if hasattr(window, 'execute_command'):
                window.execute_command('cm_DirHistory', event)
            event.accept()
            return

        cmd = HotkeyManager().resolve_key("FilePanel", event)
        if cmd:
            window = self.window()
            if hasattr(window, "execute_command"):
                window.execute_command(cmd, event)
                event.accept()
                return

        # Intercept key press events for commander-style navigation
        row = self.currentIndex().row()

        # Exit Branch/Flat View via Esc or Backspace - must run before the
        # backspace -> navigate_parent block below.
        if key in (Qt.Key.Key_Escape, Qt.Key.Key_Backspace):
            m = self.model()
            from PySide6.QtCore import QSortFilterProxyModel
            src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
            if getattr(src, "_flat_view", False):
                src.set_flat_view(False)
                if "path" in COL_IDX:
                    self.setColumnHidden(COL_IDX["path"], True)
                window = self.window()
                if hasattr(window, "_update_view_actions_state"):
                    window._update_view_actions_state()
                event.accept()
                return

        if event.key() == Qt.Key.Key_Space or event.key() == Qt.Key.Key_Insert:
            if row >= 0:
                src_row = _map_row_to_source(self.model(), row)
                if src_row >= 0:
                    self.space_pressed.emit(src_row)
                    if event.key() == Qt.Key.Key_Space:
                        entry = _source_entry_at(self.model(), row)
                        src = _source_model(self.model())
                        if entry and entry.is_dir and entry.name != ".." and hasattr(src, "calculate_dir_size"):
                            src.calculate_dir_size(src_row)
                # Move to next row
                next_row = (row + 1) % self.model().rowCount()
                self.setCurrentIndex(self.model().index(next_row, 0))
            event.accept()
            return
            
        if event.key() == Qt.Key.Key_Return or event.key() == Qt.Key.Key_Enter:
            if row >= 0:
                entry = _source_entry_at(self.model(), row)
                if entry:
                    self.activated_entry.emit(entry)
            event.accept()
            return

        if event.key() == Qt.Key.Key_Backspace:
            window = self.window()
            src = _source_model(self.model())
            if hasattr(window, "execute_command"):
                window.execute_command("cm_ChangeDirToParent", event)
            elif hasattr(src, 'navigate_parent'):
                src.navigate_parent()
            event.accept()
            return

        if (
            event.key() == Qt.Key.Key_Up
            and bool(mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
            and not bool(mods & Qt.KeyboardModifier.AltModifier)
        ):
            window = self.window()
            if hasattr(window, "execute_command"):
                window.execute_command("cm_ChangeDirToParent", event)
                event.accept()
                return

        if event.key() == Qt.Key.Key_Left and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            src = _source_model(self.model())
            if hasattr(src, 'history_back'):
                src.history_back()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Right and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            src = _source_model(self.model())
            if hasattr(src, 'history_forward'):
                src.history_forward()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Left and event.modifiers() & Qt.KeyboardModifier.MetaModifier:
            src = _source_model(self.model())
            if hasattr(src, 'history_back'):
                src.history_back()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Right and event.modifiers() & Qt.KeyboardModifier.MetaModifier:
            src = _source_model(self.model())
            if hasattr(src, 'history_forward'):
                src.history_forward()
            event.accept()
            return

        # Home (Fn+Left) / End (Fn+Right) / Cmd+Up / Cmd+Down / Cmd+Home / Cmd+End navigation to top/bottom
        meta_or_ctrl = bool(mods & (Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ControlModifier))
        is_top_key = (key == Qt.Key.Key_Home) or (meta_or_ctrl and key in (Qt.Key.Key_Up, Qt.Key.Key_Home))
        is_bottom_key = (key == Qt.Key.Key_End) or (meta_or_ctrl and key in (Qt.Key.Key_Down, Qt.Key.Key_End))

        if (is_top_key or is_bottom_key) and not bool(mods & Qt.KeyboardModifier.AltModifier):
            if self.model().rowCount() > 0:
                target_row = 0 if is_top_key else self.model().rowCount() - 1
                if mods & shift:
                    if row < 0:
                        row = 0
                    _apply_range_selection(self, row, target_row, toggle=True)
                self.setCurrentIndex(self.model().index(target_row, 0))
            event.accept()
            return

        # Up / Down arrows: move focus manually because selectionMode is NoSelection
        # Explicitly exclude any modifier key (Alt, Ctrl, Shift, Meta) so hotkeys like
        # Alt+Down (DirHistory) are not swallowed here.
        no_significant_mods = not bool(
            mods & (Qt.KeyboardModifier.AltModifier
                    | Qt.KeyboardModifier.ControlModifier
                    | Qt.KeyboardModifier.MetaModifier)
        )
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and no_significant_mods and not (mods & shift):
            if self.model().rowCount() > 0:
                if row < 0:
                    next_row = 0
                elif event.key() == Qt.Key.Key_Down:
                    next_row = min(row + 1, self.model().rowCount() - 1)
                else:
                    next_row = max(row - 1, 0)
                self.setCurrentIndex(self.model().index(next_row, 0))
            event.accept()
            return

        # Shift+Down / Shift+Up: toggle selection on current row, then move
        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up) and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            if row >= 0:
                src_row = _map_row_to_source(self.model(), row)
                if src_row >= 0:
                    self.space_pressed.emit(src_row)
                # Move cursor to next/previous row
                if event.key() == Qt.Key.Key_Down:
                    next_row = min(row + 1, self.model().rowCount() - 1)
                else:
                    next_row = max(row - 1, 0)
                self.setCurrentIndex(self.model().index(next_row, 0))
            event.accept()
            return

        # Shift+PageDown / Shift+PageUp: batch toggle selection across page range
        if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown) and (mods & shift):
            if row < 0 and self.model().rowCount() > 0:
                row = 0
            if row >= 0:
                action = (
                    QAbstractItemView.CursorAction.MovePageUp
                    if key == Qt.Key.Key_PageUp
                    else QAbstractItemView.CursorAction.MovePageDown
                )
                target_index = self.moveCursor(action, mods)
                if target_index.isValid():
                    target_row = target_index.row()
                else:
                    page_step = max(1, self.verticalScrollBar().pageStep())
                    if key == Qt.Key.Key_PageUp:
                        target_row = max(0, row - page_step)
                    else:
                        target_row = min(self.model().rowCount() - 1, row + page_step)

                _apply_range_selection(self, row, target_row, toggle=True)

                self.setCurrentIndex(self.model().index(target_row, 0))
            event.accept()
            return

        # Handle quick search activation
        trigger_mode = self._cfg.get("quick_search", "trigger_mode", default="letter_explicit")
        if trigger_mode != "disabled":
            text = event.text()
            if text and text.isprintable():
                alt_pressed = bool(mods & Qt.KeyboardModifier.AltModifier)
                ctrl_pressed = bool(mods & Qt.KeyboardModifier.ControlModifier)
                meta_pressed = bool(mods & Qt.KeyboardModifier.MetaModifier)
                
                trigger = False
                if trigger_mode in ("letter", "letter_explicit", "letter_implicit") and not (alt_pressed or ctrl_pressed or meta_pressed):
                    trigger = True
                elif trigger_mode == "opt_letter" and alt_pressed and not (ctrl_pressed or meta_pressed):
                    trigger = True
                elif trigger_mode == "cmd_opt_letter" and alt_pressed and meta_pressed and not ctrl_pressed:
                    trigger = True
                    
                if trigger:
                    self.quick_search_triggered.emit(text)
                    event.accept()
                    return

        super().keyPressEvent(event)

    def _stop_spring_loaded_timer(self) -> None:
        if hasattr(self, "_spring_timer") and self._spring_timer.isActive():
            self._spring_timer.stop()
        self._spring_target_dir = None
        self._drop_target_row = -1
        self.viewport().update()

    def _on_spring_timer_timeout(self) -> None:
        if self._spring_target_dir:
            path = self._spring_target_dir
            self._stop_spring_loaded_timer()
            src = _source_model(self.model())
            if src and hasattr(src, "navigate_to"):
                src.navigate_to(path)

    def startDrag(self, supportedActions: Qt.DropAction) -> None:
        from atbcmder.ui.drag_helper import DragPayloadHelper
        DragPayloadHelper.start_drag(self, supportedActions)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat("text/uri-list"):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat("text/uri-list"):
            try:
                modifiers = event.modifiers()
                if modifiers & Qt.KeyboardModifier.ControlModifier:   # Cmd on macOS → Move
                    event.setDropAction(Qt.DropAction.MoveAction)
                elif modifiers & Qt.KeyboardModifier.AltModifier:     # Option on macOS → Copy
                    event.setDropAction(Qt.DropAction.CopyAction)
            except TypeError:
                pass

            try:
                pos = event.position().toPoint()
                index = self.indexAt(pos)
                if index.isValid():
                    entry = _source_entry_at(self.model(), index.row())
                    if entry and entry.is_dir and entry.name != "..":
                        self._drop_target_row = index.row()
                        self.viewport().update()
                        if self._spring_target_dir != entry.path:
                            self._spring_target_dir = entry.path
                            self._spring_timer.start(750)
                    else:
                        self._stop_spring_loaded_timer()
                else:
                    self._stop_spring_loaded_timer()
            except (AttributeError, TypeError):
                self._stop_spring_loaded_timer()

            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self._stop_spring_loaded_timer()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._stop_spring_loaded_timer()
        if event.mimeData().hasFormat("text/uri-list"):
            urls = event.mimeData().urls()
            paths = [url.toLocalFile() for url in urls if url.isLocalFile()]
            if paths:
                action = event.dropAction()
                try:
                    modifiers = event.modifiers()
                    if modifiers & Qt.KeyboardModifier.ControlModifier:   # Cmd on macOS → Move
                        action = Qt.DropAction.MoveAction
                    elif modifiers & Qt.KeyboardModifier.AltModifier:     # Option on macOS → Copy
                        action = Qt.DropAction.CopyAction
                    else:
                        action = Qt.DropAction.CopyAction  # default
                except TypeError:
                    pass

                src = _source_model(self.model())
                dest_dir = src.current_path
                try:
                    pos = event.position().toPoint()
                    index = self.indexAt(pos)
                    if index.isValid():
                        entry = _source_entry_at(self.model(), index.row())
                        if entry and entry.is_dir and entry.name != "..":
                            dest_dir = entry.path
                except (AttributeError, TypeError):
                    pass

                self.drop_requested.emit(paths, dest_dir, action)
                event.acceptProposedAction()
                return
        super().dropEvent(event)
