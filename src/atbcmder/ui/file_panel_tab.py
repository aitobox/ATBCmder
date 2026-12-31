"""
A single file panel tab: list/thumbnail/tree views around one file system model.

Split out of ``file_panel.py`` (issue #130).
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer, Signal, QItemSelectionModel
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLineEdit, QAbstractItemView, QStackedWidget, QSplitter, QApplication
)

from ..core.config import Config
from ..core.fs_loaders import archive_vfs_uri
from ..core.fs_model import FileSystemModel, FileEntry, COL_IDX
from ..core.i18n import tr
from ..core.session_manager import TabState
from ..core.tab_lock import LOCK_DIRS_IN_NEW_TAB, LOCK_NO_NAVIGATION, LOCK_NORMAL, LOCK_PATH_RESETS, same_path
from ..utils.path_utils import real_home
from .empty_state import EmptyStateWidget
from .file_table_view import FileTableView
from .theme_binding import bind_theme
from ..core.theme_manager import ThemeManager

if TYPE_CHECKING:
    from ..core.vfs_table_model import VfsTableModel
    from .sidebar_widget import FinderSidebarWidget
    from .thumbnail_view import ThumbnailView
    from .tree_view import DirTreeView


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
    # A strict-locked tab refused to change directory; the panel opens the target elsewhere.
    locked_navigation_requested = Signal(str)
    # A "no navigation" locked tab refused a directory change.
    locked_navigation_refused = Signal(str)
    open_in_new_tab_requested = Signal(str)
    eject_volume_requested = Signal(str)

    def __init__(self, initial_path: str, parent: QWidget | None = None, side: str = "left", tab_state: TabState | None = None) -> None:
        super().__init__(parent)
        self.initial_path = initial_path
        self._lock_mode = LOCK_NORMAL
        self.base_path = ""  # canonical path captured when the tab was locked (DC ``LockPath``)
        self.tree_mode = "none"
        self.model = FileSystemModel(self)
        self.model.navigation_guard = self._navigation_guard
        self._vfs_model = None
        self._tree_view = None
        self._sidebar_panel: FinderSidebarWidget | None = None
        self._sidebar_sized = False
        self._thumb_view = None
        self._restoring_state = False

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

        # Overlay empty state inside self.stacked without altering stacked.currentIndex().
        self.empty_state = EmptyStateWidget("", "", icon_name="empty_box", parent=self.stacked)
        self.empty_state.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.empty_state.action_btn.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.empty_state.setAutoFillBackground(False)
        self.empty_state.hide()
        self.empty_state.action_clicked.connect(self._on_empty_state_action)
        self.stacked.installEventFilter(self)

        # ``self.view`` always points to whichever view is currently active.
        # Initially that's the table view.
        self.view = self.table_view

        # Replace QVBoxLayout's stacked widget with a QSplitter
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.addWidget(self.stacked)
        self._sidebar_width_save_timer = QTimer(self)
        self._sidebar_width_save_timer.setSingleShot(True)
        self._sidebar_width_save_timer.setInterval(250)
        self._sidebar_width_save_timer.timeout.connect(lambda: Config().save())
        self.splitter.splitterMoved.connect(self._on_sidebar_splitter_moved)
        bind_theme(self.splitter, self._apply_splitter_theme)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter)

        self.setFocusProxy(self.table_view)

        # Wire signals for table view initially
        self._wire_view_signals(self.table_view)

        self.model.path_changed.connect(self.path_changed.emit)
        self.model.cursor_restored.connect(self._on_cursor_restored)
        self.model.flat_view_changed.connect(self._on_flat_view_changed)
        self.model.modelReset.connect(self._update_empty_state)
        self.model.rowsInserted.connect(self._update_empty_state)
        self.model.rowsRemoved.connect(self._update_empty_state)
        self.model.layoutChanged.connect(self._update_empty_state)
        if hasattr(self.model, "loading_changed"):
            self.model.loading_changed.connect(self._update_empty_state)

        if initial_path.startswith("search://"):
            self.model._path = initial_path
        elif tab_state:
            self.restore_tab_state(tab_state, load_path=False)
            fv = getattr(tab_state, "flat_view", False) or tab_state.view_mode == "flat"
            self.model.navigate_to(initial_path, push_history=False, flat_view=fv)
        else:
            self.model.navigate_to(initial_path, push_history=False)
        self._update_empty_state()

    @property
    def lock_mode(self) -> str:
        return self._lock_mode

    @lock_mode.setter
    def lock_mode(self, mode: str) -> None:
        """Apply a lock state; locking captures the current path as ``base_path``."""
        self._lock_mode = mode or LOCK_NORMAL
        if self._lock_mode == LOCK_NORMAL:
            self.base_path = ""
        else:
            model = getattr(self, "model", None)
            self.base_path = (model.current_path if model is not None else "") or self.initial_path

    @property
    def is_locked(self) -> bool:
        return self._lock_mode != LOCK_NORMAL

    def _navigation_guard(self, target: str) -> bool:
        """Veto directory changes according to the lock state (DC ``FileViewBeforeChangePath``)."""
        mode = self._lock_mode
        if mode in (LOCK_NORMAL, LOCK_PATH_RESETS):
            return True
        if not self.model.current_path or not self.base_path or same_path(target, self.base_path):
            return True  # initial load / session restore / revert to the lock path
        if mode == LOCK_DIRS_IN_NEW_TAB:
            self.locked_navigation_requested.emit(target)
            return False
        if mode == LOCK_NO_NAVIGATION:
            self.locked_navigation_refused.emit(target)
            return False
        return True

    def reset_to_base(self) -> bool:
        """Jump back to ``base_path`` for "Locked, but directory changes allowed" tabs."""
        if self._lock_mode != LOCK_PATH_RESETS or not self.base_path:
            return False
        if same_path(self.model.current_path, self.base_path):
            return False
        self.model.navigate_to(self.base_path)
        return True

    def _wire_view_signals(self, v: FileTableView | ThumbnailView) -> None:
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
    def vfs_model(self) -> VfsTableModel:
        if self._vfs_model is None:
            from atbcmder.core.vfs_table_model import VfsTableModel
            self._vfs_model = VfsTableModel(parent=self)
            self._vfs_model.loading_changed.connect(self.loading_changed.emit)
            self._vfs_model.model_error.connect(self.model_error.emit)
        return self._vfs_model

    @vfs_model.setter
    def vfs_model(self, model: VfsTableModel | None) -> None:
        self._vfs_model = model

    def _ensure_sidebar(self) -> FinderSidebarWidget:
        if self._sidebar_panel is None:
            from .sidebar_widget import FinderSidebarWidget
            fs_root = os.path.abspath(os.sep)
            self._sidebar_panel = FinderSidebarWidget(fs_root, self)
            self._tree_view = self._sidebar_panel.tree_view
            self._sidebar_panel.path_selected.connect(self._on_sidebar_item_selected)
            self._sidebar_panel.open_in_new_tab_requested.connect(self.open_in_new_tab_requested.emit)
            self._sidebar_panel.eject_requested.connect(self.eject_volume_requested.emit)
            self._sidebar_panel.drop_requested.connect(self.drop_requested.emit)
            self.model.path_changed.connect(self._sidebar_panel.sync_to_path)
            self.splitter.insertWidget(0, self._sidebar_panel)
            if self.tree_mode == "none":
                self._sidebar_panel.hide()
                self._sidebar_panel.tree_view.hide()
            else:
                self._sidebar_panel.sync_to_path(self.model.current_path)
        return self._sidebar_panel

    @property
    def tree_view(self) -> DirTreeView:
        return self._ensure_sidebar().tree_view

    def refresh_sidebar(self) -> None:
        """Refresh the Finder sidebar places pane if it has been created."""
        if self._sidebar_panel is not None:
            self._sidebar_panel.refresh_places()

    @property
    def thumb_idx(self) -> int:
        if self._thumb_idx == -1:
            _ = self.thumb_view
        return self._thumb_idx

    @thumb_idx.setter
    def thumb_idx(self, val: int) -> None:
        self._thumb_idx = val

    @property
    def thumb_view(self) -> ThumbnailView:
        if self._thumb_view is None:
            from .thumbnail_view import ThumbnailView
            self._thumb_view = ThumbnailView(self.model, self)
            self._wire_view_signals(self._thumb_view)
            self._thumb_idx = self.stacked.addWidget(self._thumb_view)
        return self._thumb_view

    def _on_sidebar_splitter_moved(self, _pos: int, _index: int) -> None:
        if (
            self.tree_mode != "split"
            or self._sidebar_panel is None
            or not self._sidebar_panel.isVisible()
        ):
            return
        sizes = self.splitter.sizes()
        if sizes and sizes[0] >= 80:
            width = max(120, min(600, int(sizes[0])))
            Config().set("ui", "sidebar_width", width)
            self._sidebar_width_save_timer.start()

    def _apply_splitter_theme(self, _theme: str = "") -> None:
        is_stylish = ThemeManager.instance().get_theme() == "stylish"
        self.splitter.setHandleWidth(4 if is_stylish else 8)

    def _on_tree_path_selected(self, path: str) -> None:
        if path != self.model.current_path:
            self.model.navigate_to(path)

    def _find_owning_panel(self):
        cur = self.parentWidget()
        while cur is not None:
            if hasattr(cur, "_ensure_drive_access"):
                return cur
            cur = cur.parentWidget()
        return None

    def _on_sidebar_item_selected(self, item_or_path: object) -> None:
        from .sidebar_data import SidebarItem
        if isinstance(item_or_path, SidebarItem):
            target = item_or_path.path
            if item_or_path.is_network or str(target).startswith("vfs://"):
                from .network_credentials_helper import resolve_or_prompt_network_credentials
                if item_or_path.section == "network":  # a saved connection
                    from ..vfs.session_cache import VFSSessionCache
                    VFSSessionCache.open_saved(str(target), item_or_path.connection_label)
                proceed, target_uri = resolve_or_prompt_network_credentials(self, str(target))
                if not proceed:
                    return
                target = target_uri or target
            elif item_or_path.is_cloud:
                panel = self._find_owning_panel()
                if panel is not None and not panel._ensure_drive_access(str(target)):
                    return
            if target and target != self.model.current_path:
                self.model.navigate_to(target)
            return
        if isinstance(item_or_path, str):
            self._on_tree_path_selected(item_or_path)

    def set_tree_mode(self, mode: str) -> None:
        self.tree_mode = mode
        active_panel = getattr(self.window(), "active_panel", None)
        is_active = (active_panel is not None and active_panel.current_tab() is self)

        if mode == "none":
            self.stacked.show()
            if is_active and getattr(self, "view", None):
                self.view.setFocus()
            if self._sidebar_panel is not None:
                self._sidebar_panel.hide()
                self._sidebar_panel.tree_view.hide()
            elif self._tree_view is not None:
                self._tree_view.hide()
        elif mode == "tree_only":
            sidebar = self._ensure_sidebar()
            sidebar.show()
            sidebar.tree_view.setVisible(
                sidebar._folders_header.is_expanded() or ThemeManager.instance().get_theme() != "stylish"
            )
            if is_active:
                sidebar.tree_view.setFocus()
            self.stacked.hide()
        elif mode == "split":
            sidebar = self._ensure_sidebar()
            sidebar.show()
            sidebar.tree_view.setVisible(
                sidebar._folders_header.is_expanded() or ThemeManager.instance().get_theme() != "stylish"
            )
            self.stacked.show()
            if not self._sidebar_sized:
                self._sidebar_sized = True
                try:
                    sidebar_w = int(Config().get("ui", "sidebar_width", default=220) or 220)
                except (TypeError, ValueError):
                    sidebar_w = 220
                sidebar_w = max(120, min(600, sidebar_w))
                self.splitter.setSizes([sidebar_w, max(280, self.width() - sidebar_w)])
        self._update_empty_state()

    def _is_active_panel_tab(self) -> bool:
        if self._restoring_state or self.tree_mode == "tree_only":
            return False
        active_panel = getattr(self.window(), "active_panel", None)
        return active_panel is not None and active_panel.current_tab() is self

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.stacked and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.empty_state.setGeometry(self._empty_state_geometry())
        return super().eventFilter(watched, event)

    def _empty_state_geometry(self) -> QRect:
        rect = self.stacked.rect()
        if self.view is self.table_view and self.model.rowCount() == 1:
            first = self.model.entry_at(0)
            if first is not None and first.name == "..":
                header = self.table_view.horizontalHeader()
                header_h = header.height() if not header.isHidden() else 0
                row_h = self.table_view.rowHeight(0)
                top_offset = header_h + row_h
                if rect.height() - top_offset >= 120:
                    rect = rect.adjusted(0, top_offset, 0, 0)
        return rect

    def _has_visible_entries(self) -> bool:
        rows = self.model.rowCount()
        if rows <= 0:
            return False
        if rows == 1:
            first = self.model.entry_at(0)
            if first is not None and first.name == "..":
                return False
        return True

    def _update_empty_state(self, *_args: object) -> None:
        if (
            self.tree_mode == "tree_only"
            or getattr(self.model, "_loading", False)
            or self._has_visible_entries()
        ):
            self.empty_state.hide()
            return

        has_filter = bool(getattr(self.model, "_filter_text", "") or getattr(self.model, "file_mask", ""))
        self.empty_state.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not has_filter)
        if has_filter:
            self.empty_state.set_icon("search", 40)
            self.empty_state.set_text(
                tr("No Matches"),
                tr("Clear the file mask and quick filter so every file is listed again"),
            )
            self.empty_state.action_btn.setText(tr("Clear filter"))
            self.empty_state.action_btn.show()
        else:
            self.empty_state.set_icon("empty_box", 40)
            self.empty_state.set_text(tr("Empty Directory"), "")
            self.empty_state.action_btn.hide()
        self.empty_state.setGeometry(self._empty_state_geometry())
        self.empty_state.show()
        self.empty_state.raise_()

    def _on_empty_state_action(self) -> None:
        parent = self.parentWidget()
        while parent is not None:
            if hasattr(parent, "show_all_files"):
                parent.show_all_files()
                break
            parent = parent.parentWidget()
        else:
            self.model.set_file_mask("")
            self.model.set_filter("")
        if getattr(self, "view", None) is not None and self.tree_mode != "tree_only":
            self.view.setFocus()

    def retranslate_ui(self) -> None:
        self._update_empty_state()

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
                if self._is_active_panel_tab():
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
        if self._is_active_panel_tab():
            self.view.setFocus()

    def set_brief_view(self, enabled: bool) -> None:
        if enabled and self.model._thumbnail_mode:
            self.set_thumbnail_view(False)
        self.table_view.set_brief_view(enabled)

    def set_flat_view(self, enabled: bool, roots: list[str] | None = None) -> None:
        self.model.set_flat_view(enabled, roots=roots)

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
            lock_mode=self._lock_mode,
            base_path=self.base_path,
            column_widths=self.table_view.tab_column_widths(),
        )

    def restore_tab_state(self, state: TabState, load_path: bool = True) -> None:
        self._restoring_state = True
        try:
            self.table_view.set_tab_column_widths(getattr(state, "column_widths", None))
            lock_mode = getattr(state, "lock_mode", LOCK_NORMAL) or LOCK_NORMAL
            self._lock_mode = lock_mode
            self.base_path = (getattr(state, "base_path", "") or state.path) if lock_mode != LOCK_NORMAL else ""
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
        finally:
            self._restoring_state = False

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
            archive_uri = archive_vfs_uri(entry.path)
            if archive_uri:
                self.model.navigate_to(archive_uri)
                return
            self.activated_entry.emit(entry)
