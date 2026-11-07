"""
File panel containing path navigator, tab widget, and list of files.
"""
from __future__ import annotations

import os
from typing import Any
from pathlib import Path
from PySide6.QtCore import Qt, Signal, QModelIndex, QEvent, QObject, QMimeData, QUrl, QItemSelectionModel, QTimer, QPoint, QSize, QRect
from PySide6.QtGui import (
    QKeyEvent, QKeySequence, QAction, QMouseEvent, QMoveEvent,
    QDrag, QDragEnterEvent, QDragMoveEvent, QDropEvent, QFontMetrics,
    QPainter, QPaintEvent, QColor, QPen, QBrush, QIcon
)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QTabWidget, QTabBar,
    QTableView, QHeaderView, QLabel, QMenu, QMessageBox,
    QInputDialog, QAbstractItemView, QToolButton, QComboBox,
    QStackedWidget, QSplitter, QApplication, QSizePolicy, QProgressBar,
    QStyle, QRubberBand, QFrame, QToolTip, QStyleOptionViewItem
)

from ..core.config import Config
from ..core.fs_model import FileSystemModel, FileEntry, COL_IDX
from ..core.vfs_table_model import VfsTableModel
from ..core.file_ops import rename_file
from ..core.hotkeys import HotkeyManager
from ..core.i18n import safe_tr, tr
from ..core.quick_search import QuickSearchOptions, item_type_matches, matches_name
from ..core.session_manager import TabState, PanelState
from .thumbnail_view import ThumbnailView
from .tree_view import DirTreeView
from .delegates import (
    RenameDelegate,
    MacFileItemDelegate,
    MacComboBoxDelegate,
    ColorTagDelegate,
    safe_hide_tooltip,
)
from .quick_search_overlay import QuickSearchOverlay
from .breadcrumb_bar import MacBreadcrumbBar
from .storage_meter import MacStorageMeter
from .macos_tabbar import MacNativeTabBar
from .resize_interaction import DividerHeaderView, HeaderResizeCursorController
from .icons import get_symbol_icon
from ..core.theme_manager import ThemeManager
from ..utils.path_utils import real_home
from ..utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from ..utils.drive_utils import get_volume_info, get_drive_icon, get_cloud_drives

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

    def focusNextPrevChild(self, next: bool) -> bool:
        """Prevent Qt from swallowing Tab for widget focus navigation."""
        return False

    def __init__(self, model: FileSystemModel, parent: QWidget | None = None, side: str = "left") -> None:
        super().__init__(parent)
        self.setModel(model)
        self._side = side
        self._cfg = Config()
        self._auto_fitting = False
        self._width_dirty = False
        self._brief_view = False
        self._init_done = False
        self._header_mouse_pressed = False
        self._simulating_user_drag = False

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
        except Exception:
            pass

        # Detect manual user drags to auto-disable auto-fit and persist widths.
        header.installEventFilter(self)
        header.sectionResized.connect(self._on_section_resized)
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
        entry = self.model().entry_at(index.row())
        if entry:
            self.activated_entry.emit(entry)

    def focusInEvent(self, event: QEvent) -> None:
        super().focusInEvent(event)
        model = self.model()
        if model and hasattr(model, "set_active_panel"):
            model.set_active_panel(True)
        self.viewport().update()
        if self.currentIndex().isValid():
            self._check_and_show_selection_tooltip()

    def focusOutEvent(self, event: QEvent) -> None:
        self._header_mouse_pressed = False
        super().focusOutEvent(event)
        safe_hide_tooltip()
        model = self.model()
        if model and hasattr(model, "set_active_panel"):
            model.set_active_panel(False)
        self.viewport().update()

    def _on_current_changed(self, current: QModelIndex, previous: QModelIndex) -> None:
        if current.isValid():
            self.model().set_active_row(current.row())
            if not (QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier):
                self._anchor_row = current.row()
            entry = self.model().entry_at(current.row())
            if entry:
                self.active_item_changed.emit(str(entry.path))
            self._check_and_show_selection_tooltip(current)
        else:
            self.model().set_active_row(-1)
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
        # Hide/show columns 1..5 (ext, size, modified, permissions, owner).
        # Column 6 (path) is managed exclusively by flat-view toggling.
        # Column 7 (color_tag) is managed exclusively by color tag visibility.
        path_col = COL_IDX.get("path")
        color_tag_col = COL_IDX.get("color_tag")
        for col in range(1, self.model().columnCount()):
            if col in (path_col, color_tag_col):
                continue
            self.setColumnHidden(col, enabled)
        self._apply_column_widths()

    # ------------------------------------------------------------------
    # Column width: auto-fit vs fixed
    # ------------------------------------------------------------------

    _FALLBACK_WIDTHS = {0: 500, 1: 60, 2: 90, 3: 140, 4: 100, 5: 100, 6: 200, 7: 40}
    _MIN_WIDTH = 24
    _MAX_SAMPLE = 500  # cap rows sampled for average-text-width computation

    def _on_model_about_to_reset(self) -> None:
        safe_hide_tooltip()
        self._saved_vscroll = self.verticalScrollBar().value()
        self._saved_hscroll = self.horizontalScrollBar().value()

    def _on_color_tag_column_visibility(self, visible: bool) -> None:
        """Show or hide col 7 based on whether the current directory has tagged files."""
        if "color_tag" not in COL_IDX:
            return
        col = COL_IDX["color_tag"]
        # If the feature is disabled in config, column must ALWAYS stay hidden
        if not self._cfg.get("view", "show_color_tags", default=False):
            visible = False
        self.setColumnHidden(col, not visible)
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
        # A quick-filter keystroke only hides rows: keep the widths fitted to
        # the full listing instead of re-measuring every cell per keystroke.
        if not getattr(self.model(), "filter_reset_in_progress", False):
            self._apply_column_widths()
        if hasattr(self, "_saved_vscroll"):
            self.verticalScrollBar().setValue(self._saved_vscroll)
        if hasattr(self, "_saved_hscroll"):
            self.horizontalScrollBar().setValue(self._saved_hscroll)
        self._check_and_show_selection_tooltip()

    def _apply_column_widths(self) -> None:
        """Apply either auto-fit or restored fixed widths to all visible columns."""
        mode = self._cfg.get("view", "auto_fit_mode", default="average")
        if mode in ("max", "average"):
            self._auto_fit_columns(mode)
        else:
            self._restore_fixed_widths()

    def _auto_fit_columns(self, mode: str) -> None:
        """Size each visible column based on the chosen mode (max or average)."""
        model = self.model()
        if model is None or model.rowCount() == 0:
            return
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
        self._auto_fitting = True
        try:
            for col in range(model.columnCount()):
                if self.isColumnHidden(col):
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

                self.setColumnWidth(col, w)
        finally:
            self._auto_fitting = False

    def _restore_fixed_widths(self):
        """Restore manually-set column widths from config, falling back to defaults."""
        key = "column_widths_left" if self._side == "left" else "column_widths_right"
        saved = self._cfg.get("view", key, default={}) or {}
        self._auto_fitting = True
        try:
            for col in range(self.model().columnCount()):
                if self.isColumnHidden(col):
                    continue
                col_name = self._col_name_for(col)
                if col_name and col_name in saved and saved[col_name] > 0:
                    self.setColumnWidth(col, int(saved[col_name]))
                elif col in self._FALLBACK_WIDTHS:
                    self.setColumnWidth(col, self._FALLBACK_WIDTHS[col])
        finally:
            self._auto_fitting = False

    def _on_section_resized(self, logical: int, old: int, new: int) -> None:
        if self._init_done and new != old and not self._header_mouse_pressed:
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
            last_logical = -1
            for c in range(self.model().columnCount()):
                if not self.isColumnHidden(c):
                    last_logical = c
            if logical == last_logical:
                return
        # Only treat as a user drag if the mouse was actually pressed on the header
        # or if explicitly flagged during testing.
        is_user_drag = getattr(self, "_header_mouse_pressed", False) or getattr(self, "_simulating_user_drag", False)
        if not is_user_drag:
            return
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
        widths = self._cfg.get("view", key, default={}) or {}
        for col in range(self.model().columnCount()):
            if self.isColumnHidden(col):
                continue
            col_name = self._col_name_for(col)
            if col_name:
                widths[col_name] = self.columnWidth(col)
        self._cfg.set("view", key, widths)
        self._cfg.save()

    def closeEvent(self, event) -> None:
        self._header_mouse_pressed = False
        if hasattr(self, "_persist_timer") and self._persist_timer.isActive():
            self._persist_timer.stop()
        if hasattr(self, "_quick_view_container") and self._quick_view_container:
            if hasattr(self._quick_view_container, "cleanup"):
                self._quick_view_container.cleanup()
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


    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_viewport_rows()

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
                    self.space_pressed.emit(row)
                    self._drag_start_pos = pos
                    event.accept()
                    return
                elif has_shift:
                    anchor = getattr(self, "_anchor_row", -1)
                    if anchor < 0:
                        anchor = row
                        self._anchor_row = anchor
                    m = self.model()
                    from PySide6.QtCore import QSortFilterProxyModel
                    src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                    if hasattr(src, "select_range"):
                        src_anchor = (
                            m.mapToSource(m.index(anchor, 0)).row()
                            if isinstance(m, QSortFilterProxyModel)
                            else anchor
                        )
                        is_anchor_selected = (
                            src.is_selected(src_anchor)
                            if hasattr(src, "is_selected")
                            else (src_anchor in getattr(src, "_selected", set()))
                        )
                        target_state = not is_anchor_selected
                        src.select_range(anchor, row, target_state)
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
            self.space_pressed.emit(row)
            if calculate_size:
                entry = self.model().entry_at(row)
                if entry and entry.is_dir and entry.name != "..":
                    self.model().calculate_dir_size(row)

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
                self.space_pressed.emit(row)
                if event.key() == Qt.Key.Key_Space:
                    entry = self.model().entry_at(row)
                    if entry and entry.is_dir and entry.name != "..":
                        self.model().calculate_dir_size(row)
                # Move to next row
                next_row = (row + 1) % self.model().rowCount()
                self.setCurrentIndex(self.model().index(next_row, 0))
            event.accept()
            return
            
        if event.key() == Qt.Key.Key_Return or event.key() == Qt.Key.Key_Enter:
            if row >= 0:
                entry = self.model().entry_at(row)
                if entry:
                    self.activated_entry.emit(entry)
            event.accept()
            return

        if event.key() == Qt.Key.Key_Backspace:
            window = self.window()
            if hasattr(window, "execute_command"):
                window.execute_command("cm_ChangeDirToParent", event)
            elif hasattr(self.model(), 'navigate_parent'):
                self.model().navigate_parent()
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
            if hasattr(self.model(), 'history_back'):
                self.model().history_back()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Right and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            if hasattr(self.model(), 'history_forward'):
                self.model().history_forward()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Left and event.modifiers() & Qt.KeyboardModifier.MetaModifier:
            if hasattr(self.model(), 'history_back'):
                self.model().history_back()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Right and event.modifiers() & Qt.KeyboardModifier.MetaModifier:
            if hasattr(self.model(), 'history_forward'):
                self.model().history_forward()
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
                    m = self.model()
                    from PySide6.QtCore import QSortFilterProxyModel
                    src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                    if hasattr(src, "toggle_range_selection"):
                        src.toggle_range_selection(row, target_row)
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
                self.space_pressed.emit(row)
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

                m = self.model()
                from PySide6.QtCore import QSortFilterProxyModel
                src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                if hasattr(src, "toggle_range_selection"):
                    src.toggle_range_selection(row, target_row)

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
            self.model().navigate_to(path)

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
                    entry = self.model().entry_at(index.row())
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

                dest_dir = self.model().current_path
                try:
                    pos = event.position().toPoint()
                    index = self.indexAt(pos)
                    if index.isValid():
                        entry = self.model().entry_at(index.row())
                        if entry and entry.is_dir and entry.name != "..":
                            dest_dir = entry.path
                except (AttributeError, TypeError):
                    pass

                move = (action == Qt.DropAction.MoveAction)
                self.drop_requested.emit(paths, dest_dir, action)
                event.acceptProposedAction()
                return
        super().dropEvent(event)


class FilePanelTab(QWidget):
    """
    A single panel tab representing a path view.
    """
    path_changed = Signal(str)
    activated_entry = Signal(FileEntry)
    active_item_changed = Signal(str)
    files_dropped = Signal(list, str, bool)
    drop_requested = Signal(list, str, Qt.DropAction)
    quick_search_triggered = Signal(str)
    loading_changed = Signal(bool)
    model_error = Signal(str)

    def __init__(self, initial_path: str, parent: QWidget | None = None, side: str = "left", tab_state: TabState | None = None) -> None:
        super().__init__(parent)
        self.initial_path = initial_path
        self.lock_mode = "normal"
        self.tree_mode = "none"
        self.model = FileSystemModel(self)
        self._vfs_model = None
        self._tree_view = None
        self._thumb_view = None

        # Connect model signals
        if hasattr(self.model, "loading_changed"):
            self.model.loading_changed.connect(self.loading_changed.emit)
        if hasattr(self.model, "model_error"):
            self.model.model_error.connect(self.model_error.emit)

        # Table view (default)
        self.table_view = FileTableView(self.model, self, side=side)

        # Stacked widget to switch between views
        self.stacked = QStackedWidget(self)
        self.table_idx = self.stacked.addWidget(self.table_view)
        self._thumb_idx = -1
        self.stacked.setCurrentIndex(self.table_idx)

        # ``self.view`` always points to whichever view is currently active.
        # Initially that's the table view.
        self.view = self.table_view

        # Replace QVBoxLayout's stacked widget with a QSplitter
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.addWidget(self.stacked)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter)

        self.setFocusProxy(self.table_view)

        # Wire signals for table view initially
        self._wire_view_signals(self.table_view)

        self.model.path_changed.connect(self.path_changed.emit)
        self.model.cursor_restored.connect(self._on_cursor_restored)
        self.model.flat_view_changed.connect(self._on_flat_view_changed)

        if initial_path.startswith("search://"):
            self.model._path = initial_path
        elif tab_state:
            self.restore_tab_state(tab_state, load_path=False)
            fv = getattr(tab_state, "flat_view", False) or tab_state.view_mode == "flat"
            self.model.navigate_to(initial_path, push_history=False, flat_view=fv)
        else:
            self.model.navigate_to(initial_path, push_history=False)

    def _wire_view_signals(self, v) -> None:
        v.activated_entry.connect(self._on_activated_entry)
        v.space_pressed.connect(self.model.toggle_selection)
        v.files_dropped.connect(self.files_dropped.emit)
        if hasattr(v, "active_item_changed"):
            v.active_item_changed.connect(self.active_item_changed.emit)
        if hasattr(v, "drop_requested"):
            v.drop_requested.connect(self.drop_requested.emit)
        if hasattr(v, "quick_search_triggered"):
            v.quick_search_triggered.connect(self.quick_search_triggered.emit)

    @property
    def vfs_model(self):
        if self._vfs_model is None:
            from atbcmder.core.vfs_table_model import VfsTableModel
            self._vfs_model = VfsTableModel(parent=self)
            self._vfs_model.loading_changed.connect(self.loading_changed.emit)
            self._vfs_model.model_error.connect(self.model_error.emit)
        return self._vfs_model

    @vfs_model.setter
    def vfs_model(self, model) -> None:
        self._vfs_model = model

    @property
    def tree_view(self):
        if self._tree_view is None:
            from .tree_view import DirTreeView
            fs_root = os.path.abspath(os.sep)
            self._tree_view = DirTreeView(fs_root, self)
            self._tree_view.path_selected.connect(self._on_tree_path_selected)
            self.model.path_changed.connect(self._tree_view.sync_to_path)
            self.splitter.insertWidget(0, self._tree_view)
            if self.tree_mode == "none":
                self._tree_view.hide()
            else:
                self._tree_view.sync_to_path(self.model.current_path)
        return self._tree_view

    @property
    def thumb_idx(self) -> int:
        if self._thumb_idx == -1:
            _ = self.thumb_view
        return self._thumb_idx

    @thumb_idx.setter
    def thumb_idx(self, val: int) -> None:
        self._thumb_idx = val

    @property
    def thumb_view(self):
        if self._thumb_view is None:
            from .thumbnail_view import ThumbnailView
            self._thumb_view = ThumbnailView(self.model, self)
            self._wire_view_signals(self._thumb_view)
            self._thumb_idx = self.stacked.addWidget(self._thumb_view)
        return self._thumb_view

    def _on_tree_path_selected(self, path: str) -> None:
        if path != self.model.current_path:
            self.model.navigate_to(path)

    def set_tree_mode(self, mode: str) -> None:
        self.tree_mode = mode
        active_panel = getattr(self.window(), "active_panel", None)
        is_active = (active_panel is not None and active_panel.current_tab() is self)

        if mode == "none":
            self.stacked.show()
            if is_active and getattr(self, "view", None):
                self.view.setFocus()
            if self._tree_view is not None:
                self._tree_view.hide()
        elif mode == "tree_only":
            self.tree_view.show()
            if is_active:
                self.tree_view.setFocus()
            self.stacked.hide()
        elif mode == "split":
            self.tree_view.show()
            self.stacked.show()

    def _on_cursor_restored(self, row: int) -> None:
        if 0 <= row < self.model.rowCount():
            index = self.model.index(row, 0)
            views = [self.table_view]
            if self._thumb_view is not None:
                views.append(self._thumb_view)
            for view in views:
                view.setCurrentIndex(index)
                selection_model = view.selectionModel()
                if selection_model:
                    selection_model.setCurrentIndex(
                        index,
                        QItemSelectionModel.SelectionFlag.NoUpdate,
                    )
                view.scrollTo(index, QAbstractItemView.ScrollHint.EnsureVisible)
            focus = QApplication.focusWidget()
            if focus is None or not isinstance(focus, QLineEdit):
                active_panel = getattr(self.window(), "active_panel", None)
                if active_panel is not None and active_panel.current_tab() is self:
                    self.view.setFocus()

    def set_view_mode(self, mode: str) -> None:
        """Set base view mode: 'columns' (or 'normal'), 'brief', or 'thumbnail'."""
        if mode == "thumbnail":
            self.set_thumbnail_view(True)
            self.table_view.set_brief_view(False)
        elif mode == "brief":
            self.set_thumbnail_view(False)
            self.set_brief_view(True)
        else:  # "columns" / "normal"
            self.set_thumbnail_view(False)
            self.set_brief_view(False)

    def is_brief_view(self) -> bool:
        return bool(getattr(self.table_view, "_brief_view", False)) and not self.is_thumbnail_view()

    def is_thumbnail_view(self) -> bool:
        return bool(getattr(self.model, "_thumbnail_mode", False))

    def is_columns_view(self) -> bool:
        return not self.is_brief_view() and not self.is_thumbnail_view()

    def is_flat_view(self) -> bool:
        return bool(getattr(self.model, "_flat_view", False))

    def get_tree_mode(self) -> str:
        return getattr(self, "tree_mode", "none")

    def set_thumbnail_view(self, enabled: bool) -> None:
        """Switch between table view and thumbnail (icon) view."""
        if enabled:
            th = self.thumb_view
            self.stacked.setCurrentWidget(th)
            self.view = th
            self.model.set_thumbnail_mode(True)
        else:
            self.stacked.setCurrentIndex(self.table_idx)
            self.view = self.table_view
            self.model.set_thumbnail_mode(False)
        self.setFocusProxy(self.view)
        self.view.setFocus()

    def set_brief_view(self, enabled: bool) -> None:
        if enabled and self.model._thumbnail_mode:
            self.set_thumbnail_view(False)
        self.table_view.set_brief_view(enabled)

    def set_flat_view(self, enabled: bool) -> None:
        self.model.set_flat_view(enabled)

    def collect_tab_state(self) -> TabState:
        model = getattr(self, "model", None)
        view_mode = "normal"
        if getattr(model, "_thumbnail_mode", False):
            view_mode = "thumbnail"
        elif getattr(self.table_view, "_brief_view", False):
            view_mode = "brief"

        flat_view = bool(getattr(model, "_flat_view", False))
        tree_mode = getattr(self, "tree_mode", "none")

        sort_col = model._sort_col if model else 0
        sort_order = "desc" if (model and model._sort_order == Qt.SortOrder.DescendingOrder) else "asc"

        return TabState(
            path=model.current_path if model else real_home(),
            view_mode=view_mode,
            sort_col=sort_col,
            sort_order=sort_order,
            flat_view=flat_view,
            tree_mode=tree_mode,
        )

    def restore_tab_state(self, state: TabState, load_path: bool = True) -> None:
        if state.view_mode == "brief":
            self.set_view_mode("brief")
        elif state.view_mode == "thumbnail":
            self.set_view_mode("thumbnail")
        else:
            self.set_view_mode("columns")

        is_flat = getattr(state, "flat_view", False) or state.view_mode == "flat"
        if load_path:
            self.set_flat_view(is_flat)
        else:
            self.model._flat_view = is_flat

        tree_mode = getattr(state, "tree_mode", "none")
        self.set_tree_mode(tree_mode)

        order = Qt.SortOrder.DescendingOrder if state.sort_order == "desc" else Qt.SortOrder.AscendingOrder
        if getattr(self, "table_view", None):
            self.table_view.sortByColumn(state.sort_col, order)
        elif getattr(self, "model", None):
            self.model.sort(state.sort_col, order)

    def _on_flat_view_changed(self, enabled: bool) -> None:
        """React to flat view toggling — update Path column visibility."""
        path_col = COL_IDX.get("path")
        if path_col is not None:
            self.table_view.setColumnHidden(path_col, not enabled)
        self.table_view._apply_column_widths()
        # Keep the MainWindow's menu/toolbar action in sync.
        window = self.window()
        if hasattr(window, "_update_view_actions_state"):
            window._update_view_actions_state()

    def _on_activated_entry(self, entry: FileEntry) -> None:
        if entry.is_dir:
            if entry.name == "..":
                window = self.window()
                if hasattr(window, "execute_command"):
                    window.execute_command("cm_ChangeDirToParent")
                else:
                    self.model.navigate_parent()
            else:
                self.model.navigate_to(entry.path)
        else:
            ext = os.path.splitext(entry.name)[1].lower()
            archive_exts = {'.zip': 'zip', '.tar': 'tar', '.gz': 'tar', '.tgz': 'tar', '.bz2': 'tar', '.xz': 'tar', '.7z': '7zip'}
            if ext in archive_exts:
                if entry.path.startswith("vfs://"):
                    scheme = archive_exts[ext]
                    target_vfs = entry.path[6:]
                    self.model.navigate_to(f"vfs://{scheme}://::{target_vfs}/")
                    return
                else:
                    from atbcmder.core.archive_drivers import get_driver
                    try:
                        get_driver(entry.path)
                        self.model.navigate_to(f"vfs://{entry.path}/")
                        return
                    except ValueError:
                        pass
            self.activated_entry.emit(entry)

class ATBTabBar(QTabBar):
    """Custom QTabBar ensuring comfortable right margin for tab close buttons."""

    def __init__(self, parent: QWidget | None = None, panel: FilePanel | None = None) -> None:
        super().__init__(parent)
        self._panel = panel

    def _get_panel(self) -> FilePanel | None:
        if self._panel is not None:
            return self._panel
        p = self.parentWidget()
        while p:
            if isinstance(p, FilePanel):
                return p
            p = p.parentWidget()
        return None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        panel = self._get_panel()
        if panel and Config().get("tabs", "activate_panel_on_click", default=True):
            panel.activate()
        if event.button() == Qt.MouseButton.MiddleButton and panel:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            tab_idx = self.tabAt(pos)
            if tab_idx >= 0:
                panel.activate()
                panel.close_tab(tab_idx)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        panel = self._get_panel()
        if event.button() == Qt.MouseButton.LeftButton and panel:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            tab_idx = self.tabAt(pos)
            cfg = Config()
            if tab_idx < 0:
                # Double-click on empty tab bar area always opens a new tab
                panel.activate()
                path = panel.current_model().current_path if panel.current_model() else ""
                panel.add_tab(path)
                event.accept()
                return
            else:
                # Double-click on a tab
                close_on_dbl = cfg.get("tabs", "close_on_doubleclick", default=True)
                action = cfg.get("tabs", "action_on_double_click", default="favorite_tabs")
                if close_on_dbl or action == "close_tab":
                    panel.activate()
                    panel.close_tab(tab_idx)
                    event.accept()
                    return
                elif action == "favorite_tabs":
                    win = panel.window()
                    if hasattr(win, "cmd_LoadFavoriteTabs"):
                        panel.activate()
                        win.cmd_LoadFavoriteTabs()
                        event.accept()
                        return
                elif action == "do_nothing":
                    event.accept()
                    return
        super().mouseDoubleClickEvent(event)

    def tabLayoutChange(self) -> None:
        super().tabLayoutChange()
        self._adjust_close_buttons()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._adjust_close_buttons()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            is_dark = False
            try:
                is_dark = ThemeManager.instance().is_dark()
            except Exception:
                pass

            theme = ThemeManager.instance().get_theme()
            tokens = ThemeManager.instance().tokens()

            # Dual-panel active / inactive tab indicator
            panel = self._get_panel()
            is_panel_active = False
            if panel is not None:
                is_panel_active = getattr(panel, "_is_active_panel", False) or (panel.property("activePanel") is True)

            cur_idx = self.currentIndex()
            if cur_idx >= 0:
                rect = self.tabRect(cur_idx)
                if rect.isValid() and not rect.isEmpty():
                    painter.setPen(Qt.PenStyle.NoPen)
                    if is_panel_active:
                        accent_color = QColor(tokens.accent if theme == "stylish" else ("#0A84FF" if is_dark else "#007AFF"))
                        bar_height = 3
                        bar_rect = QRect(rect.left() + 4, rect.bottom() - bar_height + 1, rect.width() - 8, bar_height)
                        painter.setBrush(accent_color)
                        painter.drawRoundedRect(bar_rect, 1.5, 1.5)
                    else:
                        neutral_color = QColor("#636366" if is_dark else "#8E8E93")
                        bar_height = 2
                        bar_rect = QRect(rect.left() + 6, rect.bottom() - bar_height + 1, rect.width() - 12, bar_height)
                        painter.setBrush(neutral_color)
                        painter.drawRoundedRect(bar_rect, 1.0, 1.0)
        finally:
            painter.end()

    def _adjust_close_buttons(self) -> None:
        for i in range(self.count()):
            btn = self.tabButton(i, QTabBar.ButtonPosition.RightSide)
            if btn:
                btn.setMinimumSize(20, 20)
                btn.setAccessibleName(tr("Close Tab"))
                btn.setToolTip(tr("Close Tab"))
                btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)



class DriveComboBox(QComboBox):
    """
    QComboBox for the drive/mount point selector that automatically expands
    its popup dropdown list width to accommodate long device names, mount paths,
    and network URIs without truncating, and ensures bottom baseline alignment
    with QTabBar when placed as a corner widget.
    """

    def sizeHint(self) -> QSize:
        sh = super().sizeHint()
        base_w = min(sh.width(), self.maximumWidth())
        if self.minimumWidth() > base_w:
            base_w = self.minimumWidth()
        if isinstance(self.parentWidget(), QTabWidget):
            return QSize(base_w + 7, sh.height())
        return QSize(base_w, sh.height())

    def minimumSizeHint(self) -> QSize:
        msh = super().minimumSizeHint()
        base_w = min(msh.width(), self.maximumWidth())
        if self.minimumWidth() > base_w:
            base_w = self.minimumWidth()
        if isinstance(self.parentWidget(), QTabWidget):
            return QSize(base_w + 7, msh.height())
        return QSize(base_w, msh.height())

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        parent = self.parentWidget()
        if isinstance(parent, QTabWidget):
            tb = parent.tabBar()
            if tb and self.y() != tb.y():
                self.move(self.x(), tb.y())

    def showPopup(self) -> None:
        view = self.view()
        fm = view.fontMetrics() if view else self.fontMetrics()

        max_item_width = self.width()
        for i in range(self.count()):
            text = self.itemData(i, Qt.ItemDataRole.UserRole + 2) or self.itemText(i)
            text_w = fm.horizontalAdvance(text)
            icon = self.itemIcon(i)
            icon_w = (self.iconSize().width() + 8) if not icon.isNull() else 0
            item_w = text_w + icon_w + 32  # Margin for text padding, delegate frame, selection rect
            if item_w > max_item_width:
                max_item_width = item_w

        # Account for vertical scrollbar if item count exceeds maxVisibleItems
        if self.count() > self.maxVisibleItems():
            style = QApplication.style()
            scrollbar_w = style.pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent) if style else 16
            max_item_width += scrollbar_w

        # Ensure popup width does not overflow available screen width
        screen = self.screen()
        if screen:
            screen_w = screen.availableGeometry().width()
            max_item_width = min(max_item_width, screen_w - 40)

        if view:
            view.setMinimumWidth(max_item_width)

        super().showPopup()


DriveCornerContainer = DriveComboBox





class FilePanel(QWidget):
    """
    FilePanel container containing the drive bar, current path line,
    a QTabWidget with multiple FilePanelTab instances, and a status label.
    """
    focused = Signal(QWidget)
    path_changed = Signal(str)
    activated_file = Signal(str)  # filepath
    files_dropped = Signal(list, str, bool)
    drop_requested = Signal(list, str, Qt.DropAction)
    switch_panel_requested = Signal()
    active_item_changed = Signal(str)

    def __init__(self, initial_path: str, parent: QWidget | None = None, side: str = "left") -> None:
        super().__init__(parent)
        self._cfg = Config()
        self._side = side
        self.tabs: list[FilePanelTab] = []
        self._background_filter: tuple[str, QuickSearchOptions] | None = None
        
        # Setup widgets
        self.path_edit = QLineEdit(self)
        self.path_edit.setObjectName("PanelPathEdit")
        
        self.breadcrumb_bar = MacBreadcrumbBar(initial_path, self)
        self.breadcrumb_bar.path_selected.connect(self._on_breadcrumb_path_selected)
        self.breadcrumb_bar.open_in_new_tab_requested.connect(self.add_tab)
        
        self.tab_widget = QTabWidget(self)
        self.tab_widget.setIconSize(QSize(15, 15))
        self.tab_bar = ATBTabBar(self.tab_widget, panel=self)
        self.tab_widget.setTabBar(self.tab_bar)
        self.tab_widget.setTabsClosable(True)
        self.tab_widget.setMovable(True)
        self.tab_widget.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tab_widget.tabBar().customContextMenuRequested.connect(self._show_tab_bar_context_menu)

        self.main_stack = QStackedWidget(self)
        self.main_stack.addWidget(self.tab_widget)
        self._quick_view_active = False
        self._quick_view_container = None
        
        self.status_label = QLabel(self)
        self.status_label.setObjectName("StatusLabel")
        self.status_label.setStyleSheet("QLabel { padding: 2px 5px; }")
        self.quick_status_label = QLabel(self)
        self.quick_status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.quick_status_label.setStyleSheet("QLabel { padding: 2px 5px; }")
        self.quick_status_label.hide()

        # Dedicated right-side label for temporary notification messages.
        # Lives independently of status_label so the left-side model info
        # is never overwritten by notifications.
        self.status_notify_label = QLabel(self)
        self.status_notify_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.status_notify_label.setStyleSheet(
            "QLabel { padding: 2px 8px; }"
        )
        self.status_notify_label.hide()

        self.status_container = QWidget(self)
        self.status_container.setObjectName("StatusContainer")
        status_layout = QHBoxLayout(self.status_container)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(0)
        status_layout.addWidget(self.status_label, 1)
        status_layout.addWidget(self.quick_status_label)
        status_layout.addWidget(self.status_notify_label)
        
        self.quick_search_overlay = QuickSearchOverlay(self)
        self.quick_search_overlay.hide()
        
        self.quick_search_overlay.navigate_match.connect(self._on_quick_search_navigate)
        self.quick_search_overlay.accept_match.connect(self._accept_quick_search)
        self.quick_search_overlay.cancel_search.connect(self._cancel_quick_search)
        self.quick_search_overlay.focus_lost.connect(self._on_quick_search_focus_lost)
        self.quick_search_overlay.leave_requested.connect(self._leave_quick_search)
        self.quick_search_overlay.search_text_changed.connect(self._on_quick_search_text_changed_overlay)
        self.quick_search_overlay.mode_changed.connect(self._on_quick_search_mode_changed)
        self.quick_search_overlay.options_changed.connect(self._on_quick_search_options_changed)
        self.quick_search_edit = self.quick_search_overlay.edit
        
        # Drives/shortcuts bar
        self.drive_layout = QHBoxLayout()
        self.drive_layout.setContentsMargins(0, 0, 0, 0)
        self.drive_layout.setSpacing(2)
        
        self.drive_combo = DriveComboBox(self)
        self.drive_combo.setObjectName("DriveComboBox")
        self.drive_combo.setMinimumWidth(150)
        self.drive_combo.setMaximumWidth(180)
        self.drive_combo.setItemDelegate(MacComboBoxDelegate(self.drive_combo))
        self.drive_combo.currentIndexChanged.connect(self._on_drive_combo_changed)
        self.drive_layout.addWidget(self.drive_combo)

        self.drive_corner_container = self.drive_combo


        
        # Shortcut action buttons
        self.btn_up = QToolButton(self)
        self.btn_up.setIcon(get_symbol_icon("up", size=32))
        self.btn_up.setIconSize(QSize(18, 18))
        self.btn_up.setFixedSize(28, 28)
        self.btn_up.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Parent Directory.\n\nShortcut: Backspace | ⌘↑ (Command+Up)\nOr double-click '..' at the top of the file list.")))
        self.btn_up.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_up.clicked.connect(self._on_btn_up_clicked)
        self.drive_layout.addWidget(self.btn_up)
        
        self.btn_home = QToolButton(self)
        self.btn_home.setIcon(get_symbol_icon("home", size=32))
        self.btn_home.setIconSize(QSize(18, 18))
        self.btn_home.setFixedSize(28, 28)
        self.btn_home.setToolTip(tr("Go to Home Directory."))
        self.btn_home.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_home.clicked.connect(self._on_btn_home_clicked)
        self.drive_layout.addWidget(self.btn_home)
        
        self.btn_root = QToolButton(self)
        self.btn_root.setIcon(get_symbol_icon("root", size=32))
        self.btn_root.setIconSize(QSize(18, 18))
        self.btn_root.setFixedSize(28, 28)
        self.btn_root.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Root Directory.\n\nShortcut: Ctrl+\\")))
        self.btn_root.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_root.clicked.connect(self._on_btn_root_clicked)
        self.drive_layout.addWidget(self.btn_root)
        
        self.btn_hotlist = QToolButton(self)
        self.btn_hotlist.setIcon(get_symbol_icon("star", size=32))
        self.btn_hotlist.setIconSize(QSize(18, 18))
        self.btn_hotlist.setFixedSize(28, 28)
        self.btn_hotlist.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Directory Bookmarks / Hotlist.\n\nShortcut: Ctrl+D")))
        self.btn_hotlist.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_hotlist.clicked.connect(self._show_bookmarks_menu)
        self.drive_layout.addWidget(self.btn_hotlist)

        self.btn_history = QToolButton(self)
        self.btn_history.setIcon(get_symbol_icon("history", size=32))
        self.btn_history.setIconSize(QSize(18, 18))
        self.btn_history.setFixedSize(28, 28)
        self.btn_history.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Directory History.\n\nShortcut: Alt+Down\nBack: Alt+Left\nForward: Alt+Right")))
        self.btn_history.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_history.clicked.connect(self._show_history_popup)
        self.drive_layout.addWidget(self.btn_history)
        
        self.btn_equal = QToolButton(self)
        self.btn_equal.setIcon(get_symbol_icon("equal", size=32))
        self.btn_equal.setIconSize(QSize(18, 18))
        self.btn_equal.setFixedSize(28, 28)
        self.btn_equal.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=")))
        self.btn_equal.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn_equal.clicked.connect(self._on_btn_equal_clicked)
        self.drive_layout.addWidget(self.btn_equal)

        for btn in (self.btn_up, self.btn_home, self.btn_root, self.btn_hotlist, self.btn_history, self.btn_equal):
            btn.setAutoRaise(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

        # Space info label
        self.drive_info_label = QLabel(self)
        self.drive_info_label.setStyleSheet("QLabel { font-size: 12px; margin-left: 5px; }")
        self.drive_layout.addWidget(self.drive_info_label)
        
        self.storage_meter = MacStorageMeter(self)
        self.storage_meter.description_changed.connect(self.drive_combo.setAccessibleDescription)
        self.drive_layout.addWidget(self.storage_meter)
        
        self.drive_layout.addStretch()

        # Loading indicator for background VFS / directory loading
        self.loading_bar = QProgressBar(self)
        self.loading_bar.setObjectName("LoadingBar")
        self.loading_bar.setFixedHeight(10)
        self.loading_bar.setFixedWidth(60)
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setToolTip(tr("Loading directory contents..."))
        self.loading_bar.hide()
        self.drive_layout.addWidget(self.loading_bar)

        # 250ms debounce timer to prevent loading bar flicker on fast directory loads
        self._loading_timer = QTimer(self)
        self._loading_timer.setSingleShot(True)
        self._loading_timer.setInterval(250)
        self._loading_timer.timeout.connect(self.loading_bar.show)

        # Container for background operation progress indicators (rightmost).
        self.bg_ops_container = QWidget(self)
        bg_ops_layout = QHBoxLayout(self.bg_ops_container)
        bg_ops_layout.setContentsMargins(4, 0, 4, 0)
        bg_ops_layout.setSpacing(2)
        self.bg_ops_container.setVisible(False)
        self.drive_layout.addWidget(self.bg_ops_container)

        self.drive_container = QWidget(self)
        self.drive_container.setObjectName("DriveContainer")
        self.drive_container.setLayout(self.drive_layout)
        
        # Initialize drives list
        self._refresh_drive_list()

        self._is_active_panel = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(3)
        layout.addWidget(self.drive_container)
        layout.addWidget(self.path_edit)
        layout.addWidget(self.breadcrumb_bar)
        layout.addWidget(self.main_stack)
        layout.addWidget(self.quick_search_overlay)
        layout.addWidget(self.status_container)
        
        # Connections
        self.tab_widget.tabCloseRequested.connect(self.close_tab)
        self.tab_widget.currentChanged.connect(self._on_tab_changed)
        self.tab_widget.tabBar().tabMoved.connect(self._on_tab_moved)
        self.tab_widget.installEventFilter(self)
        self.path_edit.returnPressed.connect(self._on_path_edit_return_pressed)
        ThemeManager.instance().theme_changed.connect(self._update_theme_style)
        self._update_theme_style()
        
        # Enable drag and drop on panel container
        self.setAcceptDrops(True)

        # Init first tab
        self.add_tab(initial_path)
        self.apply_tab_settings()
        
        # Set focus proxy
        self.setFocusProxy(self.tab_widget)
        self.setMinimumWidth(120)

    def _apply_header_layout(self, theme: str) -> None:
        """Move existing controls between hosts without touching file models."""
        from .utils import get_action_icon
        if not hasattr(self, "_navigation_row"):
            self._navigation_row = QWidget(self)
            self._navigation_row.setObjectName("PanelNavigationRow")
            self._navigation_row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            nav = QHBoxLayout(self._navigation_row)
            nav.setContentsMargins(0, 2, 0, 2)
            nav.setSpacing(2)
            self.btn_navigation = QToolButton(self._navigation_row)
            self.btn_navigation.setIcon(get_action_icon(None, "more", size=18))
            self.btn_navigation.setFixedSize(28, 28)
            self.btn_navigation.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            self._navigation_menu = QMenu(self.btn_navigation)
            self.btn_navigation.setMenu(self._navigation_menu)
            self._header_theme = None
        self.btn_navigation.setIcon(get_action_icon(None, "more", size=18))
        buttons = (self.btn_up, self.btn_home, self.btn_root, self.btn_hotlist, self.btn_history, self.btn_equal)
        if theme == "stylish":
            self.tab_bar.setElideMode(Qt.TextElideMode.ElideRight)
            self.drive_container.hide()
            self.layout().removeWidget(self.breadcrumb_bar)
            self._navigation_row.layout().insertWidget(0, self.breadcrumb_bar, 1)
            for button in buttons:
                self._navigation_row.layout().addWidget(button)
            self._navigation_row.layout().addWidget(self.btn_navigation)
            self.status_container.layout().addWidget(self.storage_meter)
            self.status_container.layout().addWidget(self.loading_bar)
            self.status_container.layout().addWidget(self.bg_ops_container)
            if self.current_tab():
                self._attach_navigation_row(self.current_tab())
            self._navigation_row.show()
        else:
            self.tab_bar.setElideMode(Qt.TextElideMode.ElideNone)
            self.tab_widget.setCornerWidget(None, Qt.Corner.TopLeftCorner)
            self._navigation_row.setParent(self)
            self._navigation_row.hide()
            self.layout().insertWidget(2, self.breadcrumb_bar)
            self.drive_layout.insertWidget(0, self.drive_combo)
            self.drive_combo.setMinimumWidth(150)
            self.drive_combo.setMaximumWidth(180)
            for i, button in enumerate(buttons, 1):
                self.drive_layout.insertWidget(i, button)
                button.show()
            for widget in (self.storage_meter, self.loading_bar, self.bg_ops_container):
                self.drive_layout.addWidget(widget)
            self.drive_combo.show()
            self.drive_container.setVisible(self._cfg.get("ui", "drive_bar_visible", default=True))
            self.breadcrumb_bar.show()
        self._header_theme = theme
        self._update_header_compactness()
        self.retranslate_ui()

    def _attach_navigation_row(self, tab: FilePanelTab) -> None:
        if ThemeManager.instance().get_theme() != "stylish" or not hasattr(self, "_navigation_row"):
            return
        if self._quick_view_active or self.tab_bar.isHidden():
            self._navigation_row.setParent(self)
            self.layout().insertWidget(0, self._navigation_row)
            self.tab_widget.setCornerWidget(None, Qt.Corner.TopLeftCorner)
            self._navigation_row.layout().insertWidget(0, self.drive_combo)
        else:
            self.tab_widget.setCornerWidget(self.drive_combo, Qt.Corner.TopLeftCorner)
            if self._navigation_row.parentWidget() is not tab:
                tab.layout().insertWidget(0, self._navigation_row, 0)
                tab.layout().setStretch(tab.layout().indexOf(tab.splitter), 1)
        self.drive_combo.show()
        self._navigation_row.show()
        self.breadcrumb_bar.show()

    def _update_header_compactness(self) -> None:
        if not hasattr(self, "btn_navigation") or ThemeManager.instance().get_theme() != "stylish":
            return
        compact = self.width() < 560
        self.drive_combo.setMinimumWidth(80 if compact else 100)
        self.drive_combo.setMaximumWidth(120 if compact else 180)
        for button in (self.btn_home, self.btn_root, self.btn_hotlist, self.btn_history, self.btn_equal):
            button.setVisible(not compact)
        self.btn_navigation.setVisible(compact)
        if hasattr(self.storage_meter, "set_compact"):
            self.storage_meter.set_compact(compact)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_header_compactness()

    def retranslate_ui(self) -> None:
        if not hasattr(self, "_navigation_menu"):
            return
        self.btn_navigation.setAccessibleName(tr("Navigation"))
        self.btn_navigation.setToolTip(tr("Navigation"))
        self._navigation_menu.clear()
        from .tooltip_registry import get_tooltip_data
        commands = ((self.btn_up, "cm_ChangeDirToParent"), (self.btn_home, "cm_ChangeDirToHome"),
                    (self.btn_root, "cm_ChangeDirToRoot"), (self.btn_hotlist, "cm_DirHotList"),
                    (self.btn_history, "cm_DirHistory"), (self.btn_equal, "cm_TargetEqualSource"))
        fallback = (tr("Go to Parent Directory"), tr("Go to Home Directory."), tr("Go to Root Directory"),
                    tr("Directory Hotlist"), tr("Directory History List"), tr("Target Equal Source"))
        for (button, command), label in zip(commands, fallback):
            data = get_tooltip_data(command)
            button.setAccessibleName(data.title if data else label)
            if data:
                button.setAccessibleDescription(data.description)
            action = self._navigation_menu.addAction(button.icon(), button.accessibleName())
            action.triggered.connect(button.click)
        self.btn_up.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Parent Directory.\n\nShortcut: Backspace | ⌘↑ (Command+Up)\nOr double-click '..' at the top of the file list.")))
        self.btn_home.setToolTip(tr("Go to Home Directory."))
        self.btn_root.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Root Directory.\n\nShortcut: Ctrl+\\")))
        self.btn_hotlist.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Directory Bookmarks / Hotlist.\n\nShortcut: Ctrl+D")))
        self.btn_history.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Directory History.\n\nShortcut: Alt+Down\nBack: Alt+Left\nForward: Alt+Right")))
        self.btn_equal.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Equal to Opposite Panel Path.\n\nShortcut: Ctrl+=")))
        self.drive_combo.setAccessibleDescription(self.storage_meter.description() if hasattr(self.storage_meter, "description") else self.storage_meter.text())
        self.tab_bar._adjust_close_buttons()

    @property
    def is_active(self) -> bool:
        return getattr(self, "_is_active_panel", False)

    def minimumSizeHint(self) -> QSize:
        """Allow panel to be resized gracefully by splitters down to compact widths."""
        return QSize(150, 150)

    def set_active_appearance(self, active: bool) -> None:
        """Update active panel visual indicator on container, tab widget, tab bar, and status bar."""
        self._is_active_panel = active
        self.setProperty("activePanel", active)
        self.style().unpolish(self)
        self.style().polish(self)
        if hasattr(self, "tab_widget") and self.tab_widget:
            self.tab_widget.setProperty("activePanel", active)
            self.tab_widget.style().unpolish(self.tab_widget)
            self.tab_widget.style().polish(self.tab_widget)
            self.tab_widget.update()
        if hasattr(self, "tab_bar") and self.tab_bar:
            self.tab_bar.setProperty("activePanel", active)
            self.tab_bar.style().unpolish(self.tab_bar)
            self.tab_bar.style().polish(self.tab_bar)
            self.tab_bar.update()
        if hasattr(self, "status_container") and self.status_container:
            self.status_container.setProperty("activePanel", active)
            self.status_container.style().unpolish(self.status_container)
            self.status_container.style().polish(self.status_container)
            self.status_container.update()

    def activate(self) -> None:
        """Activate this panel in the main window and focus its current view."""
        win = self.window()
        if hasattr(win, "_set_active_panel"):
            win._set_active_panel(self)
        view = self.current_view()
        if view:
            view.setFocus()

    equal_clicked = Signal()

    def set_quick_view_mode(self, enabled: bool) -> None:
        from .quick_view_panel import QuickViewContainer
        self._quick_view_active = enabled
        if enabled:
            if self._quick_view_container is None:
                self._quick_view_container = QuickViewContainer(self)
                self.main_stack.addWidget(self._quick_view_container)
            self.main_stack.setCurrentWidget(self._quick_view_container)
        else:
            self.main_stack.setCurrentWidget(self.tab_widget)
            if self._quick_view_container:
                if hasattr(self._quick_view_container, 'cleanup'):
                    self._quick_view_container.cleanup()
                self.main_stack.removeWidget(self._quick_view_container)
                self._quick_view_container.deleteLater()
                self._quick_view_container = None
        self._apply_header_layout(ThemeManager.instance().get_theme())

    def is_quick_view_active(self) -> bool:
        return self._quick_view_active

    def update_quick_view(self, filepath: str, entry: FileEntry | None = None) -> None:
        if self._quick_view_active and self._quick_view_container:
            self._quick_view_container.load_file(filepath, entry)

    def _refresh_drive_list(self) -> None:
        self.drive_combo.blockSignals(True)
        self.drive_combo.clear()

        try:
            import psutil

            # Filesystem types that are purely virtual / kernel bookkeeping
            ignore_fs = {"devfs", "autofs", "nullfs", "synthfs", "devicefs"}

            # Mount-point prefixes that are internal macOS implementation details
            # and are not useful to end users in a file manager:
            #   /System/Volumes/*  — APFS internal sub-volumes (VM, Preboot, Update,
            #                        xarts, iSCPreboot, Hardware, Data, …)
            #   /Library/Developer/CoreSimulator/  — Xcode simulator disk images
            ignore_prefixes = (
                "/System/Volumes/",
                "/Library/Developer/CoreSimulator/",
                "/private/var/folders/",    # macOS tmp overlays
            )

            seen_mounts: set[str] = set()
            for p in psutil.disk_partitions(all=True):
                if p.fstype in ignore_fs:
                    continue
                mp = p.mountpoint
                if any(mp.startswith(pfx) for pfx in ignore_prefixes):
                    continue
                if mp in seen_mounts:
                    continue
                seen_mounts.add(mp)

                vol_info = get_volume_info(mp, device=p.device, fstype=p.fstype)
                is_net = p.fstype.lower() in ("smbfs", "nfs", "cifs", "afp")
                icon = get_drive_icon(mp, is_network=is_net)
                self.drive_combo.addItem(icon, vol_info.short_name, mp)
                self.drive_combo.setItemData(
                    self.drive_combo.count() - 1,
                    vol_info.detail_name,
                    Qt.ItemDataRole.UserRole + 2,
                )

        except ImportError:
            # Fallback when psutil is unavailable
            root_info = get_volume_info("/")
            self.drive_combo.addItem(get_drive_icon("/"), root_info.short_name, "/")
            self.drive_combo.setItemData(
                self.drive_combo.count() - 1,
                root_info.detail_name,
                Qt.ItemDataRole.UserRole + 2,
            )

            home_path = real_home()
            home_info = get_volume_info(home_path)
            self.drive_combo.addItem(get_drive_icon(home_path), home_info.short_name, home_path)
            self.drive_combo.setItemData(
                self.drive_combo.count() - 1,
                home_info.detail_name,
                Qt.ItemDataRole.UserRole + 2,
            )
            try:
                for vol in os.listdir("/Volumes"):
                    vol_path = os.path.join("/Volumes", vol)
                    if os.path.isdir(vol_path) and not vol.startswith("."):
                        vol_info = get_volume_info(vol_path)
                        self.drive_combo.addItem(get_drive_icon(vol_path), vol_info.short_name, vol_path)
                        self.drive_combo.setItemData(
                            self.drive_combo.count() - 1,
                            vol_info.detail_name,
                            Qt.ItemDataRole.UserRole + 2,
                        )
            except OSError:
                pass

        try:
            for cloud in get_cloud_drives():
                c_icon = get_drive_icon(cloud.mountpoint)
                short_text = f"☁️ {cloud.short_name}"
                detail_text = f"☁️ {cloud.detail_name}"
                self.drive_combo.addItem(c_icon, short_text, cloud.mountpoint)
                self.drive_combo.setItemData(
                    self.drive_combo.count() - 1,
                    detail_text,
                    Qt.ItemDataRole.UserRole + 2,
                )
        except Exception:
            pass

        try:
            from ..vfs.connection_manager import ConnectionManager
            cm = ConnectionManager()
            for conn in cm.list_connections():
                label = conn.label or conn.host
                scheme_upper = conn.scheme.upper()
                short_text = f"[{scheme_upper}] {label}"
                detail_text = f"[{scheme_upper}] {label} ({conn.uri})"
                net_icon = get_drive_icon("", is_network=True)
                self.drive_combo.addItem(net_icon, short_text, conn.uri)
                self.drive_combo.setItemData(
                    self.drive_combo.count() - 1,
                    detail_text,
                    Qt.ItemDataRole.UserRole + 2,
                )
        except Exception:
            pass
            
        self.drive_combo.blockSignals(False)

    def _on_drive_combo_changed(self, index: int) -> None:
        path = self.drive_combo.itemData(index)
        if path and self.current_model():
            if str(path).startswith("vfs://"):
                from .network_credentials_helper import resolve_or_prompt_network_credentials
                proceed, target_uri = resolve_or_prompt_network_credentials(self, str(path))
                if not proceed:
                    current_path = getattr(self.current_model(), "current_path", "")
                    self._sync_drive_combo_to_path(current_path)
                    return
                path = target_uri or path
            self.current_model().navigate_to(path)
            # Restore focus to view so keyboard navigation works in panel
            view = self.current_view()
            if view:
                from PySide6.QtCore import QTimer
                QTimer.singleShot(50, view.setFocus)

    def _on_btn_up_clicked(self) -> None:
        window = self.window()
        if hasattr(window, "execute_command"):
            window.execute_command("cm_ChangeDirToParent")
        elif self.current_model():
            self.current_model().navigate_parent()

    def _on_btn_home_clicked(self) -> None:
        if self.current_model():
            self.current_model().navigate_to(real_home())

    def _on_btn_root_clicked(self) -> None:
        if self.current_model():
            self.current_model().navigate_to("/")

    def _on_btn_equal_clicked(self) -> None:
        self.equal_clicked.emit()

    def _show_bookmarks_menu(self) -> Any:
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_DirHotList")
        from atbcmder.ui.hotlist_popup import HotlistPopup
        from atbcmder.core.hotlist_config import HotlistConfig
        current_path = self.current_model().current_path if self.current_model() else ""
        self._hotlist_popup = HotlistPopup(HotlistConfig(), current_path, self)
        self._hotlist_popup.destroyed.connect(lambda: setattr(self, "_hotlist_popup", None))
        
        # Connections
        self._hotlist_popup.navigate_requested.connect(
            lambda p: self.current_model().navigate_to(p) if self.current_model() else None
        )
        self._hotlist_popup.configure_requested.connect(
            lambda: getattr(self.window(), "cmd_WorkWithDirectoryHotlist")() if hasattr(self.window(), "cmd_WorkWithDirectoryHotlist") else None
        )
        
        anchor = self.btn_hotlist if self.btn_hotlist.isVisible() else getattr(self, "btn_navigation", self.btn_hotlist)
        self._hotlist_popup.show_below(anchor, self)
        return self._hotlist_popup

    def _show_history_popup(self, non_blocking: bool = False) -> QMenu | None:
        """Popup a menu listing recent navigation history paths."""
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_DirHistory")
        model = self.current_model()
        if not model:
            return None
        recent_paths = model._nav_history.get_recent_list(limit=20)

        menu = QMenu(self)
        self._history_menu = menu
        if hasattr(menu, "destroyed"):
            menu.destroyed.connect(lambda: setattr(self, "_history_menu", None))
        menu.setTitle(tr("Navigation History"))

        if not recent_paths:
            empty_act = menu.addAction(tr("(No history yet)"))
            empty_act.setEnabled(False)
        else:
            current = model.current_path
            for path in recent_paths:
                # Show friendly label for VFS paths
                if path.startswith("vfs://"):
                    try:
                        from ..vfs.base_network import parse_vfs_url
                        url_obj = parse_vfs_url(path)
                        label = f"[{url_obj.scheme.upper()}] {url_obj.host}{url_obj.path}" if url_obj else path
                    except Exception:
                        label = path
                else:
                    label = path
                act = menu.addAction(label)
                act.setToolTip(path)
                if path == current:
                    act.setEnabled(False)
                    font = act.font()
                    font.setBold(True)
                    act.setFont(font)
                else:
                    act.triggered.connect(
                        lambda checked=False, p=path: self.current_model().navigate_to(p)
                    )

        # Pop up below the history button if available, otherwise below path_edit
        if hasattr(self, 'btn_history'):
            ref_widget = self.btn_history
        else:
            ref_widget = self.path_edit
        pos = ref_widget.mapToGlobal(ref_widget.rect().bottomLeft())
        if non_blocking:
            menu.popup(pos)
        else:
            menu.exec(pos)
        return menu

    def _sync_drive_combo_to_path(self, path: str) -> None:
        """Synchronize the drive_combo selection to match the active path without triggering navigation."""
        if not hasattr(self, "drive_combo") or self.drive_combo.count() == 0 or not path:
            return

        is_vfs = path.startswith("vfs://")
        clean_path = path.rstrip("/")

        best_idx = -1
        best_len = -1

        for i in range(self.drive_combo.count()):
            data = self.drive_combo.itemData(i)
            if not isinstance(data, str) or not data:
                continue

            if is_vfs:
                if data.startswith("vfs://"):
                    clean_data = data.rstrip("/")
                    if clean_path == clean_data or clean_path.startswith(clean_data + "/"):
                        if len(clean_data) > best_len:
                            best_len = len(clean_data)
                            best_idx = i
                continue

            if data.startswith("vfs://"):
                continue

            try:
                norm_path = os.path.abspath(path)
                norm_data = os.path.abspath(data)
            except Exception:
                continue

            # Check if norm_path is under norm_data (or exact match)
            if norm_path == norm_data or norm_path.startswith(norm_data.rstrip(os.sep) + os.sep):
                match_len = len(norm_data)
            else:
                # Also check realpath in case one is a symlink (e.g. ~/OneDrive -> ~/Library/CloudStorage/OneDrive-个人)
                try:
                    real_path = os.path.realpath(norm_path)
                    real_data = os.path.realpath(norm_data)
                    if real_path == real_data or real_path.startswith(real_data.rstrip(os.sep) + os.sep):
                        match_len = len(real_data)
                    else:
                        match_len = -1
                except Exception:
                    match_len = -1

            if match_len > best_len:
                best_len = match_len
                best_idx = i

        if best_idx >= 0 and self.drive_combo.currentIndex() != best_idx:
            self.drive_combo.blockSignals(True)
            self.drive_combo.setCurrentIndex(best_idx)
            self.drive_combo.blockSignals(False)

    def _update_drive_info(self, path: str) -> None:
        self._sync_drive_combo_to_path(path)
        from ..core.file_ops import get_disk_usage
        total, used, free = get_disk_usage(path)
        if total > 0:
            _GB = 1_000_000_000  # decimal GB to match macOS Storage panel
            free_gb = free / _GB
            total_gb = total / _GB
            self.drive_info_label.setText(safe_tr("%s / %s Free", f"{free_gb:.1f}GB", f"{total_gb:.1f}GB"))
            if hasattr(self, "storage_meter") and self.storage_meter:
                self.storage_meter.set_usage(used, total)
        elif used > 0:
            _GB = 1_000_000_000
            used_gb = used / _GB
            self.drive_info_label.setText(safe_tr("%s Used", f"{used_gb:.1f}GB"))
            if hasattr(self, "storage_meter") and self.storage_meter:
                self.storage_meter.set_usage(used, 0)
        else:
            self.drive_info_label.setText("")
            if hasattr(self, "storage_meter") and self.storage_meter:
                self.storage_meter.set_usage(0, 0)


    def show_status_message(self, msg: str, timeout_ms: int = 5000) -> None:
        """Show *msg* in the right-side notification label of this panel's status bar.

        The left-side *status_label* (which shows the model's file/selection
        counts) is never touched.  After *timeout_ms* milliseconds the
        notification label is cleared and hidden automatically.
        Repeated calls before the timer fires simply reset the countdown.
        """
        self.status_notify_label.setText(msg)
        self.status_notify_label.show()

        # Create the restore timer lazily so we don't add overhead at init time.
        if not hasattr(self, "_status_restore_timer"):
            self._status_restore_timer = QTimer(self)
            self._status_restore_timer.setSingleShot(True)
            self._status_restore_timer.timeout.connect(self._restore_model_status)

        self._status_restore_timer.start(timeout_ms)

    def _restore_model_status(self) -> None:
        """Clear and hide the notification label; *status_label* is not touched."""
        self.status_notify_label.setText("")
        self.status_notify_label.hide()

    def _show_tab_bar_context_menu(self, pos: QPoint) -> None:
        from PySide6.QtWidgets import QMenu
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        from atbcmder.core.hotkeys import HotkeyManager
        from atbcmder.core.cmd_registry import get_registry

        # Ensure this panel is activated when showing tab context menu
        self.activate()

        tab_idx = self.tab_widget.tabBar().tabAt(pos)
        has_tab = 0 <= tab_idx < len(self.tabs)
        can_close = len(self.tabs) > 1

        _hk_mgr = HotkeyManager()
        _reg = get_registry()

        def _apply_shortcut(action: "QAction", cmd_id: str) -> None:
            """Apply the current hotkey for cmd_id to action (display-only, WidgetShortcut)."""
            info = _reg.get_info(cmd_id)
            ctx = info.hotkey_context if info else "Main"
            keys = _hk_mgr.keys_for_command(cmd_id, ctx)
            if not keys:
                keys = _hk_mgr.keys_for_command(cmd_id, "Main")
            if keys:
                action.setShortcut(QKeySequence(keys[0]))
                action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)

        menu = QMenu(self)

        # Determine target path for new tab: right-clicked tab's path or current panel path
        target_path = ""
        if has_tab and self.tabs[tab_idx].model:
            target_path = self.tabs[tab_idx].model.current_path or getattr(self.tabs[tab_idx], "initial_path", "")
        elif self.current_model():
            target_path = self.current_model().current_path or getattr(self.current_tab(), "initial_path", "")

        # Standard tab actions
        act_new = menu.addAction(tr("New Tab"))
        act_new.triggered.connect(lambda: (self.activate(), self.add_tab(target_path)))
        _apply_shortcut(act_new, "cm_NewTab")

        if hasattr(self.window(), "cmd_OpenDirInNewTab"):
            act_open_dir = menu.addAction(tr("Open Current Directory in New Tab"))
            act_open_dir.triggered.connect(lambda: (self.activate(), self.window().cmd_OpenDirInNewTab()))

        act_rename = menu.addAction(tr("Rename Tab"))
        if has_tab and hasattr(self.window(), "cmd_RenameTab"):
            act_rename.triggered.connect(lambda: (self.activate(), self.tab_widget.setCurrentIndex(tab_idx), self.window().cmd_RenameTab()))
        else:
            act_rename.setEnabled(False)

        menu.addSeparator()

        act_close = menu.addAction(tr("Close Tab"))
        if has_tab and can_close:
            act_close.triggered.connect(lambda: (self.activate(), self.close_tab(tab_idx)))
        else:
            act_close.setEnabled(False)
        _apply_shortcut(act_close, "cm_CloseTab")

        act_close_other = menu.addAction(tr("Close Other Tabs"))
        if has_tab and can_close:
            target_tab = self.tabs[tab_idx]
            def _close_other_tabs(checked: bool = False, keep_tab: FilePanelTab = target_tab) -> None:
                self.activate()
                for i in range(len(self.tabs) - 1, -1, -1):
                    if self.tabs[i] is not keep_tab:
                        self.close_tab(i)
            act_close_other.triggered.connect(_close_other_tabs)
        else:
            act_close_other.setEnabled(False)
        _apply_shortcut(act_close_other, "cm_CloseOtherTabs")

        if hasattr(self.window(), "cmd_CloseAllTabs"):
            act_close_all = menu.addAction(tr("Close All Tabs"))
            if can_close:
                act_close_all.triggered.connect(lambda: (self.activate(), self.window().cmd_CloseAllTabs()))
            else:
                act_close_all.setEnabled(False)
            _apply_shortcut(act_close_all, "cm_CloseAllTabs")

        if hasattr(self.window(), "cmd_CloseDuplicateTabs"):
            act_close_dup = menu.addAction(tr("Close Duplicate Tabs"))
            act_close_dup.triggered.connect(lambda: (self.activate(), self.window().cmd_CloseDuplicateTabs()))

        menu.addSeparator()

        # Save / Load standard tabs
        if hasattr(self.window(), "cmd_SaveTabs"):
            act_save = menu.addAction(tr("Save Tabs to File"))
            act_save.triggered.connect(lambda: (self.activate(), self.window().cmd_SaveTabs()))

        if hasattr(self.window(), "cmd_LoadTabs"):
            act_load = menu.addAction(tr("Load Tabs from File"))
            act_load.triggered.connect(lambda: (self.activate(), self.window().cmd_LoadTabs()))

        menu.addSeparator()

        # Favorite Tabs
        if hasattr(self.window(), "cmd_SaveFavoriteTabs"):
            act_fav_save = menu.addAction(tr("Save current tabs to a New Favorite Tabs"))
            act_fav_save.triggered.connect(lambda: (self.activate(), self.window().cmd_SaveFavoriteTabs()))
            _apply_shortcut(act_fav_save, "cm_SaveFavoriteTabs")

        if hasattr(self.window(), "_load_favorite_set"):
            fav_menu = menu.addMenu(tr("Load tabs from Favorite Tabs"))
            manager = FavoriteTabsManager()
            for s in manager.list_sets():
                act = fav_menu.addAction(str(s.name))
                # Capture the name in lambda closure
                act.triggered.connect(lambda checked=False, name=s.name: (self.activate(), self.window()._load_favorite_set(name)))

        menu.addSeparator()

        # Configurations
        if hasattr(self.window(), "cmd_ConfigFolderTabs"):
            act_conf_tabs = menu.addAction(tr("Configuration of folder tabs"))
            act_conf_tabs.triggered.connect(self.window().cmd_ConfigFolderTabs)

        if hasattr(self.window(), "cmd_ConfigFavoriteTabs"):
            act_conf_fav = menu.addAction(tr("Configuration of Favorite Tabs"))
            act_conf_fav.triggered.connect(self.window().cmd_ConfigFavoriteTabs)

        menu.exec(self.tab_widget.tabBar().mapToGlobal(pos))

    def cmd_MakeDir(self) -> None:
        """Create a new directory in the current model's path."""
        window = self.window()
        if hasattr(window, "cmd_MakeDir") and window != self:
            window.cmd_MakeDir()
            return
        model = self.current_model()
        if not model:
            return
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        from atbcmder.core.file_ops import make_directory
        name, ok = QInputDialog.getText(self, tr("Create Directory"), tr("Enter folder name:"))
        if ok and name:
            if model.current_path.startswith("vfs://"):
                from atbcmder.vfs.vfs_manager import join_vfs_uri
                path = join_vfs_uri(model.current_path, name)
            else:
                path = os.path.join(model.current_path, name)
            res = make_directory(path)
            if not res.success:
                QMessageBox.critical(self, tr("Error"), res.message)
            else:
                model.request_focus(name)
            model.refresh()

    def cmd_EditNew(self) -> None:
        """Create a new file in the current model's path and open editor."""
        window = self.window()
        if hasattr(window, "cmd_EditNew") and window != self:
            if hasattr(window, "_set_active_panel"):
                window._set_active_panel(self)
            window.cmd_EditNew()
            return
        model = self.current_model()
        if not model:
            return
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        name, ok = QInputDialog.getText(self, tr("New File"), tr("Enter filename:"))
        if ok and name:
            filename = name.strip()
            if not filename:
                return
            if model.current_path.startswith("vfs://"):
                from atbcmder.vfs.vfs_manager import VFSManager, join_vfs_uri
                filepath = join_vfs_uri(model.current_path, filename)
                try:
                    vm = VFSManager.get_instance()
                    fs, clean_path = vm.get_fs(filepath)
                    if fs.isdir(clean_path):
                        QMessageBox.critical(self, tr("Error"), tr("A directory with that name already exists."))
                        return
                    if not fs.exists(clean_path):
                        with fs.open(clean_path, "wb") as f:
                            f.write(b"")
                except Exception as e:
                    QMessageBox.critical(self, tr("Error"), safe_tr("Could not create file: %s", str(e)))
                    return
                model.refresh()
                model.request_focus(filename)
                return
            else:
                filepath = os.path.join(model.current_path, filename)

            if os.path.isdir(filepath):
                QMessageBox.critical(self, tr("Error"), tr("A directory with that name already exists."))
                return

            if not os.path.exists(filepath):
                try:
                    with open(filepath, "w", encoding="utf-8") as f:
                        f.write("")
                except OSError as e:
                    QMessageBox.critical(self, tr("Error"), safe_tr("Could not create file: %s", str(e)))
                    return
                model.refresh()
                model.request_focus(filename)


    def _create_context_menu(
        self,
        background: bool = False,
        target_path: str | None = None,
    ) -> QMenu:
        """Create directory/file context menu for FilePanel without displaying it."""
        from PySide6.QtWidgets import QMenu
        from .utils import get_action_icon
        window = self.window()
        menu = QMenu(self)
        dir_to_analyze: str | None = target_path

        if not dir_to_analyze and not background:
            model = self.current_model()
            if model:
                entry = model.get_active_entry()
                if entry and entry.is_dir and entry.name != "..":
                    dir_to_analyze = entry.path

        if not background:
            act_open = menu.addAction(get_action_icon("cm_Execute", "document-open"), tr("Open"))
            if hasattr(window, "cmd_Execute"):
                act_open.triggered.connect(window.cmd_Execute)

            menu.addSeparator()
            act_mkdir = menu.addAction(get_action_icon("cm_MakeDir"), tr("New Folder"))
            act_mkdir.setShortcut(QKeySequence("F7"))
            act_mkdir.triggered.connect(self.cmd_MakeDir)

            act_newfile = menu.addAction(get_action_icon("cm_EditNew", "document-new"), tr("New File"))
            act_newfile.setShortcut(QKeySequence("Shift+F4"))
            act_newfile.triggered.connect(self.cmd_EditNew)

            if dir_to_analyze:
                menu.addSeparator()
                act_analyze = menu.addAction(get_action_icon("cm_CalculateSpace"), tr("Analyze Disk Usage..."))
                act_analyze.triggered.connect(lambda: self.analyze_disk_usage(dir_to_analyze))

            menu.addSeparator()
            act_props = menu.addAction(get_action_icon("cm_FileProperties"), tr("Properties"))
            if hasattr(window, "cmd_FileProperties"):
                act_props.triggered.connect(window.cmd_FileProperties)
        else:
            act_refresh = menu.addAction(get_action_icon("cm_Refresh"), tr("Refresh"))
            if hasattr(window, "cmd_Refresh"):
                act_refresh.triggered.connect(window.cmd_Refresh)

            menu.addSeparator()
            act_mkdir = menu.addAction(get_action_icon("cm_MakeDir"), tr("New Folder"))
            act_mkdir.setShortcut(QKeySequence("F7"))
            act_mkdir.triggered.connect(self.cmd_MakeDir)

            act_newfile = menu.addAction(get_action_icon("cm_EditNew", "document-new"), tr("New File"))
            act_newfile.setShortcut(QKeySequence("Shift+F4"))
            act_newfile.triggered.connect(self.cmd_EditNew)

            curr = self.current_model().current_path if self.current_model() else ""
            if curr:
                menu.addSeparator()
                act_analyze = menu.addAction(get_action_icon("cm_CalculateSpace"), tr("Analyze Disk Usage..."))
                act_analyze.triggered.connect(lambda: self.analyze_disk_usage(curr))

        menu.addSeparator()
        act_term = menu.addAction(get_action_icon("cm_RunTerm"), tr("Open System Terminal Here"))
        if hasattr(window, "cmd_RunTerm"):
            act_term.triggered.connect(lambda: window.cmd_RunTerm(panel=self))

        return menu

    def _show_context_menu(
        self,
        pos: QPoint | None = None,
        background: bool = False,
        target_path: str | None = None,
        exec_menu: bool = True,
    ) -> QMenu | None:
        """Create and display directory/file context menu for FilePanel."""
        window = self.window()
        if hasattr(window, "show_context_menu") and not target_path:
            return window.show_context_menu(pos, self, background=background, exec_menu=exec_menu)

        menu = self._create_context_menu(background=background, target_path=target_path)
        if exec_menu and pos is not None:
            menu.exec(pos)
        return menu

    def analyze_disk_usage(self, target_path: str | None = None) -> Any:
        """Open DiskAnalyzePanel dialog for given path or current active directory."""
        from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel
        path = target_path
        if not path:
            if self.current_model():
                entry = self.current_model().get_active_entry()
                if entry and entry.is_dir and entry.name != "..":
                    path = entry.path
                else:
                    path = self.current_model().current_path
            else:
                path = real_home()

        parent_win = self.window() if self.window() != self else self
        dlg = DiskAnalyzePanel(target_path=path, parent=parent_win)
        if hasattr(parent_win, "_navigate_to_file"):
            dlg.open_in_panel_requested.connect(parent_win._navigate_to_file)
        dlg.show()
        return dlg

    def current_tab(self) -> FilePanelTab | None:
        try:
            idx = self.tab_widget.currentIndex()
            if idx >= 0 and idx < len(self.tabs):
                return self.tabs[idx]
        except (RuntimeError, AttributeError):
            return None
        return None


    def current_model(self) -> FileSystemModel | None:
        tab = self.current_tab()
        return tab.model if tab else None

    def all_models(self) -> list[FileSystemModel]:
        return [tab.model for tab in self.tabs if getattr(tab, 'model', None) is not None]

    def current_view(self) -> FileTableView | None:
        tab = self.current_tab()
        return tab.view if tab else None

    def _update_tab_bar_visibility(self) -> None:
        """Update tab bar visibility according to 'always_visible' setting."""
        always = self._cfg.get("tabs", "always_visible", default=True)
        if not always:
            self.tab_widget.tabBar().setVisible(len(self.tabs) > 1)
        else:
            self.tab_widget.tabBar().setVisible(True)

    def apply_tab_settings(self) -> None:
        """Apply all tab-related settings from Config (position, visibility, titles)."""
        pos = self._cfg.get("tabs", "position", default="top")
        if pos == "bottom":
            self.tab_widget.setTabPosition(QTabWidget.TabPosition.South)
        else:
            self.tab_widget.setTabPosition(QTabWidget.TabPosition.North)
        self._update_tab_bar_visibility()
        self.update_tab_titles()
        self._apply_header_layout(ThemeManager.instance().get_theme())

    def update_tab_titles(self) -> None:
        """Refresh displayed titles and icons of all tabs respecting limit and asterisk."""
        for i, tab in enumerate(self.tabs):
            path = (tab.model.current_path if (tab.model and tab.model.current_path) else "") or getattr(tab, "initial_path", "")
            self.tab_widget.setTabText(i, self._get_tab_title(path, tab=tab))
            self.tab_widget.setTabIcon(i, self._get_tab_icon(path, tab=tab))

    def _get_tab_icon(self, path: str, tab: FilePanelTab | None = None) -> QIcon:
        """Return a crisp semantic icon for the given tab path and lock state."""
        if not path:
            return get_symbol_icon("folder", size=16)
        if path.startswith("search://"):
            return get_symbol_icon("search", size=16)
        if tab and getattr(tab, "lock_mode", "normal") != "normal":
            return get_symbol_icon("lock", size=16)
        if path.startswith("vfs://"):
            return get_symbol_icon("folder", size=16)
        try:
            norm = os.path.normpath(path)
            if norm == os.path.normpath(real_home()):
                return get_symbol_icon("home", size=16)
            if norm in ("/", os.path.abspath(os.sep)):
                return get_symbol_icon("root", size=16)
        except Exception:
            pass
        return get_symbol_icon("folder", size=16)

    def _get_tab_title(self, path: str, tab: FilePanelTab | None = None) -> str:
        if not path:
            return ""
        custom = getattr(tab, "custom_title", "") if tab is not None else ""
        if custom and getattr(tab, "custom_title_path", None) == path:
            title = custom
        elif path.startswith("search://"):
            sub = path[len("search://"):].strip()
            title = tr("Search Results") if not sub or sub == "Search Results" else sub
        else:
            clean_path = path.rstrip("/")
            if clean_path.startswith("vfs://"):
                name = os.path.basename(clean_path)
                if name and not name.endswith(":") and not name.startswith("vfs:"):
                    title = name
                else:
                    title = clean_path
            else:
                clean_path = path.rstrip(os.sep)
                title = os.path.basename(clean_path) or path

        limit = self._cfg.get("tabs", "limit", default=32)
        try:
            limit = int(limit)
        except (ValueError, TypeError):
            limit = 32
        if limit > 0 and len(title) > limit:
            title = title[:limit] + ".."

        if tab and getattr(tab, "lock_mode", "normal") != "normal":
            if self._cfg.get("tabs", "show_asterisk_for_locked", default=True):
                title = f"*{title}"

        return title

    def add_tab(self, path: str, tab_state: TabState | None = None, reuse_existing: bool = False) -> None:
        # Check if an existing unlocked tab can be reused
        if (
            reuse_existing
            and tab_state is None
            and self._cfg.get("tabs", "reuse_tab_when_possible", default=True)
            and path
            and not path.startswith("search://")
        ):
            norm_target = os.path.normpath(path)
            for existing_tab in self.tabs:
                if (
                    getattr(existing_tab, "lock_mode", "normal") == "normal"
                    and existing_tab.model
                ):
                    existing_path = (existing_tab.model.current_path if (existing_tab.model and existing_tab.model.current_path) else "") or getattr(existing_tab, "initial_path", "")
                    if existing_path and os.path.normpath(existing_path) == norm_target:
                        self.tab_widget.setCurrentWidget(existing_tab)
                        return

        tab = FilePanelTab(path, self, side=self._side, tab_state=tab_state)
            
        tab.path_changed.connect(self._on_tab_path_changed)
        tab.activated_entry.connect(self._on_entry_activated)
        tab.model.status_changed.connect(lambda msg, t=tab: self._on_tab_status_changed(t, msg))
        tab.files_dropped.connect(self.files_dropped.emit)
        if hasattr(tab, "active_item_changed"):
            tab.active_item_changed.connect(self.active_item_changed.emit)
        if hasattr(tab, "drop_requested"):
            tab.drop_requested.connect(self.drop_requested.emit)
        tab.quick_search_triggered.connect(self._on_quick_search_triggered)
        tab.model.load_error.connect(lambda msg, t=tab: self._on_tab_load_error(t, msg))
        tab.loading_changed.connect(lambda loading, t=tab: self._on_tab_loading_changed(t, loading))
        tab.model_error.connect(lambda msg, t=tab: self._on_tab_model_error(t, msg))
        
        self.tabs.append(tab)
        title = self._get_tab_title(path, tab=tab)
        icon = self._get_tab_icon(path, tab=tab)
        self.tab_widget.addTab(tab, icon, title)
        idx = self.tab_widget.indexOf(tab)
        if idx >= 0:
            self.tab_widget.setTabToolTip(idx, path)
        self.tab_widget.setCurrentWidget(tab)
        self._update_tab_bar_visibility()

    def add_search_results_tab(self, filepaths: list[str], title: str = "Search Results") -> None:
        """Create a new tab and populate it with search results."""
        tab = FilePanelTab(f"search://{title}", self, side=self._side)
        tab.path_changed.connect(self._on_tab_path_changed)
        tab.activated_entry.connect(self._on_entry_activated)
        tab.model.status_changed.connect(lambda msg, t=tab: self._on_tab_status_changed(t, msg))
        tab.files_dropped.connect(self.files_dropped.emit)
        if hasattr(tab, "active_item_changed"):
            tab.active_item_changed.connect(self.active_item_changed.emit)
        if hasattr(tab, "drop_requested"):
            tab.drop_requested.connect(self.drop_requested.emit)
        tab.quick_search_triggered.connect(self._on_quick_search_triggered)
        tab.model.load_error.connect(lambda msg, t=tab: self._on_tab_load_error(t, msg))
        tab.loading_changed.connect(lambda loading, t=tab: self._on_tab_loading_changed(t, loading))
        tab.model_error.connect(lambda msg, t=tab: self._on_tab_model_error(t, msg))

        # Ensure Path column is visible for search results
        from ..core.fs_model import COL_IDX
        path_col = COL_IDX.get("path")
        if path_col is not None and hasattr(tab.table_view, "setColumnHidden"):
            tab.table_view.setColumnHidden(path_col, False)

        self.tabs.append(tab)
        tab_title = tr("Search Results") if title == "Search Results" else title
        icon = self._get_tab_icon(f"search://{title}", tab=tab)
        self.tab_widget.addTab(tab, icon, tab_title)
        idx = self.tab_widget.indexOf(tab)
        if idx >= 0:
            self.tab_widget.setTabToolTip(idx, safe_tr("%d files", len(filepaths)))
        self.tab_widget.setCurrentWidget(tab)
        self._update_tab_bar_visibility()
        tab.model.set_search_results(filepaths, search_name=title)

    def _on_tab_status_changed(self, tab: FilePanelTab, msg: str) -> None:
        if tab == self.current_tab():
            self.status_label.setText(msg)

    def _on_tab_load_error(self, tab: FilePanelTab, msg: str) -> None:
        if tab == self.current_tab():
            self._on_load_error(msg)

    def _on_tab_model_error(self, tab: FilePanelTab, error_msg: str) -> None:
        if tab == self.current_tab():
            self._on_model_error(error_msg)

    def _on_tab_loading_changed(self, tab: FilePanelTab, loading: bool) -> None:
        if tab == self.current_tab():
            if loading:
                self._loading_timer.start()
            else:
                self._loading_timer.stop()
                self.loading_bar.hide()
                if hasattr(tab, "model") and hasattr(tab.model, "current_path"):
                    self._update_drive_info(tab.model.current_path)

    def _on_model_error(self, error_msg: str) -> None:
        import logging
        from atbcmder.core.operation_log import write_log, LogCategory, LogStatus
        logger = logging.getLogger(__name__)
        logger.error("FilePanel Model Error: %s", error_msg)
        write_log(
            f"Model Error: {error_msg}",
            categories=[LogCategory.DIRECTORY_OPERATIONS],
            status=LogStatus.ERROR,
        )
        self.show_status_message(safe_tr("Error: %s", error_msg), timeout_ms=5000)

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
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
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
                dest_dir = self.current_model().current_path if self.current_model() else ""
                self.drop_requested.emit(paths, dest_dir, action)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def close_tab(self, index: int, skip_confirm: bool = False) -> bool:
        if not (0 <= index < len(self.tabs)):
            return False
        if len(self.tabs) <= 1:
            return False  # Keep at least one tab
        tab = self.tabs[index]
        if not skip_confirm and getattr(tab, "lock_mode", "normal") != "normal":
            if self._cfg.get("tabs", "confirm_close_locked", default=True):
                title = self.tab_widget.tabText(index)
                res = QMessageBox.question(
                    self,
                    tr("Close Locked Tab"),
                    safe_tr("Tab '%s' is locked. Do you really want to close it?", title),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if res != QMessageBox.StandardButton.Yes:
                    return False
        tab = self.tabs.pop(index)
        navigation = getattr(self, "_navigation_row", None)
        if navigation and navigation.parentWidget() is tab:
            navigation.setParent(self)
        self.tab_widget.removeTab(index)
        if self.current_tab():
            self._attach_navigation_row(self.current_tab())
        if getattr(tab, "model", None):
            tab.model.shutdown()
        tab.deleteLater()
        self._update_tab_bar_visibility()
        return True

    def collect_state(self) -> PanelState:
        tabs_state = [tab.collect_tab_state() for tab in self.tabs]
        idx = self.tab_widget.currentIndex()
        if idx < 0:
            idx = 0
        return PanelState(tabs=tabs_state, active_tab=idx)

    def restore_state(self, state: PanelState) -> None:
        # Close extra tabs, keeping at least 1 to avoid destruction
        while len(self.tabs) > 1:
            self.close_tab(len(self.tabs) - 1, skip_confirm=True)

        if not state.tabs:
            return

        # First tab is already open, navigate it
        first_state = state.tabs[0]
        fv = getattr(first_state, "flat_view", False) or first_state.view_mode == "flat"
        if self.tabs:
            self.tabs[0].restore_tab_state(first_state, load_path=False)
            self.tabs[0].model.navigate_to(first_state.path, push_history=False, flat_view=fv)
        else:
            self.add_tab(first_state.path, tab_state=first_state)

        # Add remaining tabs
        for tab_state in state.tabs[1:]:
            self.add_tab(tab_state.path, tab_state=tab_state)

        # Set active tab
        if 0 <= state.active_tab < len(self.tabs):
            self.tab_widget.setCurrentIndex(state.active_tab)

    def _on_tab_changed(self, index: int) -> None:
        tab = self.current_tab()
        if tab:
            self._attach_navigation_row(tab)
            self.path_edit.setText(tab.model.current_path)
            self.breadcrumb_bar.set_path(tab.model.current_path)
            self.path_changed.emit(tab.model.current_path)
            self._update_drive_info(tab.model.current_path)
            tab.model._emit_selection_changed()
            if self.quick_search_overlay.mode == "filter":
                tab.model.set_filter(
                    self.quick_search_overlay.edit.text(),
                    self.quick_search_overlay.current_options(),
                )
            view = self.current_view()
            if view and hasattr(view, "_apply_column_widths"):
                view._apply_column_widths()
            window = self.window()
            if hasattr(window, "_update_view_actions_state"):
                window._update_view_actions_state()
            if hasattr(window, "active_panel") and window.active_panel == self:
                if view:
                    view.setFocus()

    def _on_tab_moved(self, from_idx: int, to_idx: int) -> None:
        """Keep self.tabs in sync when tabs are reordered in QTabBar."""
        if 0 <= from_idx < len(self.tabs) and 0 <= to_idx < len(self.tabs):
            tab = self.tabs.pop(from_idx)
            self.tabs.insert(to_idx, tab)
            
    def _on_tab_path_changed(self, path: str) -> None:
        sender = self.sender()
        if sender in self.tabs:
            idx = self.tabs.index(sender)
            self.tab_widget.setTabText(idx, self._get_tab_title(path, tab=sender))
            self.tab_widget.setTabIcon(idx, self._get_tab_icon(path, tab=sender))
            self.tab_widget.setTabToolTip(idx, path)
            if sender == self.current_tab():
                self.path_edit.setText(path)
                self.breadcrumb_bar.set_path(path)
                self.path_changed.emit(path)
                self._update_drive_info(path)

    def _on_path_edit_return_pressed(self) -> None:
        path = self.path_edit.text().strip()
        if path and self.current_model():
            self.current_model().navigate_to(path)
            view = self.current_view()
            if view:
                view.setFocus()

    def _on_breadcrumb_path_selected(self, path: str) -> None:
        if path and self.current_model():
            self.current_model().navigate_to(path)
            view = self.current_view()
            if view:
                view.setFocus()

    def _update_theme_style(self, theme: str | None = None) -> None:
        current_theme = theme or ThemeManager.instance().get_theme()
        # Always use MacBreadcrumbBar and MacStorageMeter across all themes
        self.path_edit.hide()
        self.breadcrumb_bar.show()
        self.drive_info_label.hide()
        if hasattr(self, "storage_meter") and self.storage_meter:
            self.storage_meter.show()

        # Refresh drive bar icons for theme color compatibility
        if hasattr(self, "btn_up"):
            self.btn_up.setIcon(get_symbol_icon("up", size=32))
            self.btn_home.setIcon(get_symbol_icon("home", size=32))
            self.btn_root.setIcon(get_symbol_icon("root", size=32))
            self.btn_hotlist.setIcon(get_symbol_icon("star", size=32))
            self.btn_history.setIcon(get_symbol_icon("history", size=32))
            self.btn_equal.setIcon(get_symbol_icon("equal", size=32))

        from .typography import row_height
        for tab in self.tabs:
            tab.table_view.verticalHeader().setDefaultSectionSize(row_height(tab.table_view.font()))
            tab.table_view.viewport().update()
        if current_theme == "stylish":
            for tab in self.tabs:
                tab.table_view.setItemDelegate(MacFileItemDelegate(tab.table_view))
        else:
            for tab in self.tabs:
                tab.table_view.setItemDelegate(RenameDelegate(tab.table_view))

        self._apply_header_layout(current_theme)
        if hasattr(self, "update_tab_titles"):
            self.update_tab_titles()
        if hasattr(self, "tab_bar") and self.tab_bar:
            self.tab_bar.update()

    def _on_entry_activated(self, entry: FileEntry) -> None:
        self.activated_file.emit(entry.path)

    def _on_load_error(self, msg: str) -> None:
        """Handle errors emitted when loading a directory (e.g., PermissionError).

        In the macOS App Sandbox, permission errors manifest as either
        ``[Errno 1] Operation not permitted`` or ``[Errno 13] Permission
        denied``.  When detected, we directly invoke the system
        ``NSOpenPanel`` so the user can grant access with a single click.
        The resulting security-scoped bookmark is persisted so subsequent
        launches do not require re-authorization.
        """
        from ..platform.macos_sandbox import is_sandboxed, get_bookmark_manager, is_dir_readable

        # Broad pattern match for sandbox permission errors.
        _PERMISSION_MARKERS = (
            "Errno 1",
            "Operation not permitted",
            "Permission denied",
            "Errno 13",
        )
        is_permission_error = any(m in msg for m in _PERMISSION_MARKERS)

        if is_sandboxed() and is_permission_error:
            model = self.current_model()
            if model:
                # The model rolls back to the previous directory on failure, so ask
                # for access to the directory that actually failed (issue #114).
                path = getattr(model, "last_failed_path", "") or model.current_path

                def _open_target(m) -> None:
                    if m.current_path == path:
                        m.refresh()
                    else:
                        m.navigate_to(path)

                # Fast-path: if the directory is already readable (e.g. stale
                # error or bookmark just activated), retry without showing a dialog.
                from ..platform.macos_sandbox import has_full_disk_access
                if is_dir_readable(path):
                    _open_target(model)
                    return

                # If both Full Disk Access and a Sandbox Bookmark already cover
                # this path yet reading still fails (e.g. root-owned POSIX 0700
                # directory like /var/root), the onboarding dialog has nothing
                # left to grant — fall through to status bar message and fallback.
                mgr = get_bookmark_manager()
                if not (has_full_disk_access() and mgr.has_access_to(path)):
                    from .permission_onboarding import PermissionOnboardingDialog
                    dlg = PermissionOnboardingDialog(self, target_path=path)

                    # Auto-refresh as soon as access is granted (the dialog auto-closes
                    # 400 ms later, but the refresh fires as soon as the signal is emitted).
                    def _on_access_granted(granted_path: str) -> None:
                        m = self.current_model()
                        if m and is_dir_readable(path):
                            _open_target(m)

                    dlg.access_granted.connect(_on_access_granted)
                    dlg.exec()

                    # Also refresh after dialog closes in case access became available
                    # via a path that did not emit access_granted (e.g. user granted FDA
                    # and restarted while the dialog was still open).
                    if is_dir_readable(path):
                        _open_target(model)
                        return

                    # User cancelled or did not grant access. If the model already
                    # rolled back to a readable directory, stay there.
                    if model.current_path != path:
                        return
                    from ..core.config import _default_panel_path
                    fallback = _default_panel_path()
                    if fallback != path:
                        model.navigate_to(fallback)
                    return

        # Non-sandbox error: show non-blocking status message on panel status bar
        self.show_status_message(safe_tr("Error loading directory: %s", msg), timeout_ms=5000)

        # Fallback panel path if the current path is a broken VFS URL and has no entries to display
        model = self.current_model()
        if model and not model.entries and not model.current_path.startswith("search://") and (model.current_path.startswith("vfs://") or not os.path.exists(model.current_path)):
            from ..core.config import _default_panel_path
            prev_history = getattr(model, "_nav_history", None)
            prev_path = prev_history.current if (prev_history and hasattr(prev_history, "current") and prev_history.current != model.current_path) else None
            fallback = prev_path or _default_panel_path()
            if model.current_path != fallback:
                model.navigate_to(fallback, push_history=False)

    def _on_quick_search_triggered(self, text: str) -> None:
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_QuickSearch")
        self._remember_background_filter()
        self.quick_search_overlay.show_for_mode("search", text)

    def _on_quick_search_text_changed_overlay(self, text: str) -> None:
        options = self.quick_search_overlay.current_options()
        if self.quick_search_overlay.mode == "filter":
            model = self.current_model()
            if model:
                model.set_filter(text, options)
            self._set_quick_status(tr("FILTER"), text)
        else:
            self._set_quick_status(tr("SEARCH"), text)
            self._find_first_quick_match(text)

    def _find_first_quick_match(self, text: str) -> None:
        if not text:
            return
        model = self.current_model()
        view = self.current_view()
        if not model or not view:
            return
        n_entries = model.rowCount()
        if n_entries == 0:
            return
        options = self.quick_search_overlay.current_options()
        rows_to_check = list(range(n_entries))
        self._execute_quick_match(model, view, text, options, rows_to_check)

    def _set_quick_status(self, mode: str, text: str) -> None:
        self.quick_status_label.setText(f"({mode}: {text})")
        self.quick_status_label.setVisible(bool(text))

    def _on_quick_search_mode_changed(self, mode: str) -> None:
        model = self.current_model()
        if mode == "search" and self.quick_search_overlay.isVisible() and model:
            model.set_filter("")
            self._background_filter = None
        text = self.quick_search_overlay.edit.text()
        self._on_quick_search_text_changed_overlay(text)

    def _on_quick_search_options_changed(self, _options: QuickSearchOptions) -> None:
        text = self.quick_search_overlay.edit.text()
        self._on_quick_search_text_changed_overlay(text)

    def _execute_quick_match(
        self,
        model: FileSystemModel,
        view: QAbstractItemView,
        text: str,
        options: QuickSearchOptions,
        rows_to_check: list[int],
    ) -> None:
        for row in rows_to_check:
            entry = model.entry_at(row)
            if not entry or not item_type_matches(entry.is_dir, options.items):
                continue
            if matches_name(
                entry.name,
                text,
                options,
                pinyin_initials=entry.pinyin_initials,
                pinyin_full=entry.pinyin_full,
            ):
                idx = model.index(row, 0)
                # Drive the selection model directly with Current|NoUpdate so
                # the visual cursor moves without emitting selectionChanged.
                # selectionChanged can trigger connected slots that call
                # setFocus() on the view, stealing focus from the overlay.
                # view.setCurrentIndex() is intentionally NOT called here because
                # it calls viewport().setFocus() internally.
                selection_model = view.selectionModel()
                if selection_model:
                    selection_model.setCurrentIndex(
                        idx,
                        QItemSelectionModel.SelectionFlag.Current
                        | QItemSelectionModel.SelectionFlag.NoUpdate,
                    )
                model.set_active_row(row)
                view.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)
                view.viewport().update()
                return

    def _find_next_quick_match(self, text: str, direction: int) -> None:
        if not text:
            return
            
        model = self.current_model()
        view = self.current_view()
        if not model or not view:
            return
            
        start_row = view.currentIndex().row()
        if start_row < 0:
            start_row = 0
            
        n_entries = model.rowCount()
        if n_entries == 0:
            return
            
        if direction == 1:
            rows_to_check = list(range(start_row, n_entries)) + list(range(0, start_row))
        else:
            rows_to_check = list(range(start_row - 1, -1, -1)) + list(range(n_entries - 1, start_row - 1, -1))

        options = self.quick_search_overlay.current_options()
        self._execute_quick_match(model, view, text, options, rows_to_check)

    def _on_quick_search_navigate(self, direction: int) -> None:
        text = self.quick_search_overlay.edit.text()
        if not text:
            return
        model = self.current_model()
        view = self.current_view()
        if not model or not view:
            return
            
        start_row = view.currentIndex().row()
        if start_row < 0:
            start_row = 0
        n_entries = model.rowCount()
        if n_entries == 0:
            return
            
        if direction == 2:
            rows_to_check = list(range(n_entries))
        elif direction == -2:
            rows_to_check = list(range(n_entries - 1, -1, -1))
        elif direction == 1:
            rows_to_check = list(range(start_row + 1, n_entries)) + list(range(0, start_row + 1))
        else:
            rows_to_check = list(range(start_row - 1, -1, -1)) + list(range(n_entries - 1, start_row - 1, -1))

        options = self.quick_search_overlay.current_options()
        self._execute_quick_match(model, view, text, options, rows_to_check)

    def _accept_quick_search(self) -> None:
        view = self.current_view()
        if view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = self.current_model().entry_at(row)
                if entry:
                    view.activated_entry.emit(entry)
        self._cancel_quick_search()

    def _cancel_quick_search(self, restore_focus: bool = True) -> None:
        model = self.current_model()
        background_filter = self._background_filter
        if model and background_filter and self.quick_search_overlay.mode == "search":
            model.set_filter(background_filter[0], background_filter[1])
        elif model:
            model.set_filter("")
        self.quick_search_overlay.edit.clear()
        self.quick_search_overlay.hide()
        if background_filter and self.quick_search_overlay.mode == "search":
            self._set_quick_status("FILTER", background_filter[0])
        else:
            self.quick_status_label.hide()
        self._background_filter = None
        view = self.current_view()
        if restore_focus and view:
            view.setFocus()

    def _leave_quick_search(self) -> None:
        self.quick_search_overlay.focus_timer.stop()
        text = self.quick_search_overlay.edit.text()
        if self.quick_search_overlay.mode == "filter" and text:
            if self._cfg.get("quick_filter", "auto_hide", default=True):
                self.quick_search_overlay.hide()
        else:
            self._cancel_quick_search(restore_focus=False)
        self.switch_panel_requested.emit()

    def _on_quick_search_focus_lost(self) -> None:
        if not self.quick_search_overlay.isVisible():
            return
        focus = QApplication.focusWidget()
        if focus is not None and (focus is self.quick_search_overlay or self.quick_search_overlay.isAncestorOf(focus)):
            return
        text = self.quick_search_overlay.edit.text()
        if self.quick_search_overlay.mode == "filter" and text:
            if self._cfg.get("quick_filter", "auto_hide", default=True):
                self.quick_search_overlay.hide()
            return
        self._cancel_quick_search()

    def show_quick_search(self) -> None:
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_QuickSearch")
        self._remember_background_filter()
        self.quick_search_overlay.show_for_mode("search")

    def show_quick_filter(self) -> None:
        win = self.window()
        if hasattr(win, "command_executed"):
            win.command_executed.emit("cm_QuickFilter")
        self.quick_search_overlay.show_for_mode("filter")

    def toggle_quick_filter(self) -> None:
        if self.quick_search_overlay.isVisible():
            self._cancel_quick_search()
        else:
            self.show_quick_filter()

    def _remember_background_filter(self) -> None:
        model = self.current_model()
        if model and model._filter_text and not self.quick_search_overlay.isVisible():
            options = model._filter_options or QuickSearchOptions.from_config(self._cfg)
            self._background_filter = (model._filter_text, options)
        else:
            self._background_filter = None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.tab_widget:
            etype = event.type()
            if etype == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                tb_geom = self.tab_bar.geometry()
                if tb_geom.top() <= pos.y() <= tb_geom.bottom() + 4:
                    self.activate()
                    path = (self.current_model().current_path if self.current_model() else "") or getattr(self.current_tab(), "initial_path", "")
                    self.add_tab(path)
                    return True
            elif etype == QEvent.Type.MouseButtonPress:
                pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
                tb_geom = self.tab_bar.geometry()
                if tb_geom.top() <= pos.y() <= tb_geom.bottom() + 4:
                    if Config().get("tabs", "activate_panel_on_click", default=True):
                        self.activate()
            elif etype == QEvent.Type.ContextMenu:
                pos = event.pos() if hasattr(event, "pos") else QPoint(0, 0)
                tb_geom = self.tab_bar.geometry()
                if pos.x() < 0 or (tb_geom.top() <= pos.y() <= tb_geom.bottom() + 4):
                    menu_pos = self.tab_bar.mapFromParent(pos) if pos.x() >= 0 else QPoint(0, 0)
                    self._show_tab_bar_context_menu(menu_pos)
                    return True
        return super().eventFilter(watched, event)

    def focusInEvent(self, event: QEvent) -> None:
        super().focusInEvent(event)
        self.focused.emit(self)
        # Highlight path edit slightly when panel is active
        self.path_edit.setStyleSheet("QLineEdit { border: 1px solid #2ECC71; padding: 2px; }")

    def focusOutEvent(self, event: QEvent) -> None:
        super().focusOutEvent(event)
        self.path_edit.setObjectName("PanelPathEdit")

    def set_brief_view(self, enabled: bool) -> None:
        tab = self.current_tab()
        if tab:
            tab.set_view_mode("brief" if enabled else "columns")

    def set_thumbnail_view(self, enabled: bool) -> None:
        """Toggle thumbnail (icon grid) view mode for active tab."""
        tab = self.current_tab()
        if tab:
            tab.set_view_mode("thumbnail" if enabled else "columns")

    def set_flat_view(self, enabled: bool) -> None:
        """Toggle flat view mode for active tab."""
        tab = self.current_tab()
        if tab:
            tab.set_flat_view(enabled)

    def toggle_quick_view(self) -> None:
        """Toggle quick file preview mode: show selected file info in status bar."""
        model = self.current_model()
        if not model:
            return
        entries = model.selected_entries()
        if entries:
            e = entries[0]
            info = f"📋 {e.name}  |  {e.size_str}  |  {e.mtime_str}  |  {e.perm_str}"
            if hasattr(self, 'quick_view_active') and self.quick_view_active:
                self.quick_view_active = False
                model.status_changed.emit("")
            else:
                self.quick_view_active = True
                model.status_changed.emit(info)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        cmd = HotkeyManager().resolve_key("FilePanel", event)
        if cmd:
            window = self.window()
            if hasattr(window, "execute_command"):
                window.execute_command(cmd, event)
                event.accept()
                return

        if event.key() == Qt.Key.Key_Tab and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            count = self.tab_widget.count()
            if count > 1:
                current = self.tab_widget.currentIndex()
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    new_idx = (current - 1 + count) % count
                else:
                    new_idx = (current + 1) % count
                self.tab_widget.setCurrentIndex(new_idx)
                event.accept()
                return
        super().keyPressEvent(event)
