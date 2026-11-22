"""
Thumbnail view — icon-mode QListView for displaying file thumbnails.

Uses the same FileSystemModel as FileTableView.  Image files show their
actual content as thumbnails; non-image files show the system file icon.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QEvent, QModelIndex, QSize, QPoint, QRect, QTimer
from PySide6.QtGui import (
    QKeyEvent, QMouseEvent, QWheelEvent, QDragEnterEvent, QDragMoveEvent, QDropEvent,
)
from PySide6.QtWidgets import (
    QListView,
    QAbstractItemView,
    QApplication,
    QRubberBand,
    QToolTip,
    QStyleOptionViewItem,
)

from ..core.fs_model import FileSystemModel, FileEntry
from ..core.hotkeys import HotkeyManager
from ..core.config import Config
from .delegates import ThumbnailItemDelegate, safe_hide_tooltip
from .trackpad_navigation import BACK, TrackpadNavigationFilter


class ThumbnailView(QListView):
    """
    QListView in IconMode for grid thumbnail display.

    Emits the same signals as FileTableView (activated_entry, space_pressed,
    files_dropped) so FilePanelTab can treat both views interchangeably.
    """

    activated_entry = Signal(FileEntry)
    space_pressed = Signal(int)
    files_dropped = Signal(list, str, bool)
    active_item_changed = Signal(str)

    MIN_THUMB_SIZE = 48
    MAX_THUMB_SIZE = 256
    DEFAULT_THUMB_SIZE = 96

    def _on_trackpad_navigate(self, direction: str) -> None:
        """Run the history command matching a detected trackpad swipe."""
        window = self.window()
        if hasattr(window, "execute_command"):
            if not self.hasFocus():
                self.setFocus(Qt.FocusReason.MouseFocusReason)
            window.execute_command("cm_ViewHistoryPrev" if direction == BACK else "cm_ViewHistoryNext")

    def focusNextPrevChild(self, next: bool) -> bool:
        """Prevent Qt from swallowing Tab for widget focus navigation."""
        return False

    def __init__(self, model: FileSystemModel, parent=None) -> None:
        super().__init__(parent)
        self.setModel(model)
        # QListView reads column 0 from a table model — make this explicit
        self.setModelColumn(0)
        self._current_thumb_size = self.DEFAULT_THUMB_SIZE

        # Selection state
        self._anchor_row: int = -1
        self._drag_start_pos: QPoint | None = None
        self._rubber_band: QRubberBand | None = None
        self._rubberband_active: bool = False
        self._rubberband_origin: QPoint = QPoint()
        self._rubberband_initial_selected: set[int] = set()

        self._is_background_click: bool = False

        # Icon-mode grid layout
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self._apply_sizes(self._current_thumb_size)
        self.setWrapping(True)
        self.setWordWrap(True)
        self.setSpacing(6)

        # Batched layout helps ensure items render even with async model data
        self.setLayoutMode(QListView.LayoutMode.Batched)
        self.setBatchSize(100)

        # Selection policy — matches FileTableView
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)

        # Mouse tracking for card hover highlights
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

        # Custom delegate for thumbnails (card highlight, checkmark, rename)
        self.setItemDelegate(ThumbnailItemDelegate(self))

        # Drag and drop
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)

        # Signal wiring
        self.doubleClicked.connect(self._on_double_clicked)
        self.selectionModel().currentChanged.connect(self._on_current_changed)
        self.verticalScrollBar().valueChanged.connect(lambda *_: safe_hide_tooltip())
        self.horizontalScrollBar().valueChanged.connect(lambda *_: safe_hide_tooltip())

        # Two-finger horizontal trackpad swipe -> directory history (issue #185).
        self._cfg = Config()
        self._trackpad_filter = TrackpadNavigationFilter(
            self._on_trackpad_navigate,
            lambda: bool(self._cfg.get("view", "trackpad_swipe_navigation", default=False)),
            self,
        )
        self.viewport().installEventFilter(self._trackpad_filter)
        self.installEventFilter(self._trackpad_filter)

    def _apply_sizes(self, thumb_size: int) -> None:
        self._current_thumb_size = max(self.MIN_THUMB_SIZE, min(self.MAX_THUMB_SIZE, thumb_size))
        grid_w = self._current_thumb_size + 44
        grid_h = self._current_thumb_size + 44
        self.setGridSize(QSize(grid_w, grid_h))
        self.setIconSize(QSize(self._current_thumb_size, self._current_thumb_size))

    def set_thumbnail_size(self, size: int) -> None:
        """Dynamically set thumbnail size and adjust grid spacing."""
        self._apply_sizes(size)
        self.doItemsLayout()

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Support Ctrl+Wheel / Cmd+Wheel dynamic zooming
        modifiers = event.modifiers()
        if bool(modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)):
            angle = event.angleDelta().y()
            step = 16 if angle > 0 else -16
            new_size = self._current_thumb_size + step
            self.set_thumbnail_size(new_size)
            event.accept()
            return
        super().wheelEvent(event)

    # -- signal handlers (mirror FileTableView) ------------------------------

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

        m = self.model()
        entry = None
        if hasattr(m, "entry_at"):
            entry = m.entry_at(index.row())
        elif hasattr(m, "data"):
            entry = m.data(index, Qt.ItemDataRole.UserRole)

        if not entry or getattr(entry, "name", "") == "..":
            safe_hide_tooltip()
            return False

        rect = self.visualRect(index)
        if not rect.isValid() or rect.width() <= 0:
            safe_hide_tooltip()
            return False

        opt = QStyleOptionViewItem()
        self.initViewItemOption(opt)
        # NOTE: do NOT set opt.rect here — Qt macOS style wraps CJK text to
        # the cell width when rect is set, returning a wrapped (small) width
        # instead of the full text width, so truncation detection silently
        # fails for Chinese/Japanese/Korean filenames.
        delegate = self.itemDelegateForIndex(index) if hasattr(self, "itemDelegateForIndex") else self.itemDelegate()
        if delegate:
            needed_w = delegate.sizeHint(opt, index).width()
            if needed_w > rect.width():
                full_text = str(index.data(Qt.ItemDataRole.DisplayRole) or entry.name or "")
                if full_text:
                    global_pos = self.viewport().mapToGlobal(rect.bottomLeft() + QPoint(8, 2))
                    QToolTip.showText(global_pos, full_text, self.viewport(), rect, 3000)
                    return True
        safe_hide_tooltip()
        return False

    def edit(self, index: QModelIndex, trigger: QAbstractItemView.EditTrigger = QAbstractItemView.EditTrigger.AllEditTriggers, event: QEvent = None) -> bool:
        safe_hide_tooltip()
        return super().edit(index, trigger, event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        index = self.indexAt(event.position().toPoint())
        if index.isValid():
            self._on_double_clicked(index)
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    # -- keyboard handling (mirror FileTableView) -----------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        cmd = HotkeyManager().resolve_key("FilePanel", event)
        if cmd:
            window = self.window()
            if hasattr(window, "execute_command"):
                window.execute_command(cmd, event)
                event.accept()
                return

        row = self.currentIndex().row()

        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Insert):
            if row >= 0:
                self.space_pressed.emit(row)
                if event.key() == Qt.Key.Key_Space:
                    entry = self.model().entry_at(row)
                    if entry and entry.is_dir and entry.name != "..":
                        self.model().calculate_dir_size(row)
                next_row = (row + 1) % self.model().rowCount()
                self.setCurrentIndex(self.model().index(next_row, 0))
            event.accept()
            return

        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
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
            elif hasattr(self.model(), "navigate_parent"):
                self.model().navigate_parent()
            event.accept()
            return

        if (
            event.key() == Qt.Key.Key_Up
            and bool(event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
            and not bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        ):
            window = self.window()
            if hasattr(window, "execute_command"):
                window.execute_command("cm_ChangeDirToParent", event)
                event.accept()
                return

        if event.key() == Qt.Key.Key_Left and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            if hasattr(self.model(), "history_back"):
                self.model().history_back()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Right and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            if hasattr(self.model(), "history_forward"):
                self.model().history_forward()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Left and event.modifiers() & Qt.KeyboardModifier.MetaModifier:
            if hasattr(self.model(), "history_back"):
                self.model().history_back()
            event.accept()
            return

        if event.key() == Qt.Key.Key_Right and event.modifiers() & Qt.KeyboardModifier.MetaModifier:
            if hasattr(self.model(), "history_forward"):
                self.model().history_forward()
            event.accept()
            return

        # Shift+PageDown / Shift+PageUp: batch toggle selection across page range
        if event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown) and (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            if row < 0 and self.model().rowCount() > 0:
                row = 0
            if row >= 0:
                action = (
                    QAbstractItemView.CursorAction.MovePageUp
                    if event.key() == Qt.Key.Key_PageUp
                    else QAbstractItemView.CursorAction.MovePageDown
                )
                target_index = self.moveCursor(action, event.modifiers())
                if target_index.isValid():
                    target_row = target_index.row()
                else:
                    page_step = max(1, self.verticalScrollBar().pageStep())
                    if event.key() == Qt.Key.Key_PageUp:
                        target_row = max(0, row - page_step)
                    else:
                        target_row = min(self.model().rowCount() - 1, row + page_step)

                anchor = getattr(self, "_anchor_row", -1)
                if anchor < 0:
                    anchor = row
                    self._anchor_row = anchor

                m = self.model()
                from PySide6.QtCore import QSortFilterProxyModel
                src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                if hasattr(src, "select_range"):
                    src.select_range(anchor, target_row, True)
                elif hasattr(src, "toggle_range_selection"):
                    src.toggle_range_selection(row, target_row)

                self.setCurrentIndex(self.model().index(target_row, 0))
            event.accept()
            return


        mods = event.modifiers()
        only_alt = (mods & ~Qt.KeyboardModifier.KeypadModifier) == Qt.KeyboardModifier.AltModifier
        if event.key() == Qt.Key.Key_Down and only_alt:
            window = self.window()
            if hasattr(window, "execute_command"):
                window.execute_command("cm_DirHistory", event)
            event.accept()
            return

        meta_or_ctrl = bool(mods & (Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ControlModifier))
        is_top_key = (event.key() == Qt.Key.Key_Home) or (meta_or_ctrl and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Home))
        is_bottom_key = (event.key() == Qt.Key.Key_End) or (meta_or_ctrl and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_End))

        if (is_top_key or is_bottom_key) and not bool(mods & Qt.KeyboardModifier.AltModifier):
            if self.model().rowCount() > 0:
                target_row = 0 if is_top_key else self.model().rowCount() - 1
                if mods & Qt.KeyboardModifier.ShiftModifier:
                    anchor = getattr(self, "_anchor_row", -1)
                    if anchor < 0:
                        anchor = max(0, row)
                        self._anchor_row = anchor
                    m = self.model()
                    from PySide6.QtCore import QSortFilterProxyModel
                    src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                    if hasattr(src, "select_range"):
                        src.select_range(anchor, target_row, True)
                else:
                    self._anchor_row = target_row
                self.setCurrentIndex(self.model().index(target_row, 0))
            event.accept()
            return

        nav_actions = {
            Qt.Key.Key_Down: QAbstractItemView.CursorAction.MoveDown,
            Qt.Key.Key_Up: QAbstractItemView.CursorAction.MoveUp,
            Qt.Key.Key_Left: QAbstractItemView.CursorAction.MoveLeft,
            Qt.Key.Key_Right: QAbstractItemView.CursorAction.MoveRight,
            Qt.Key.Key_PageUp: QAbstractItemView.CursorAction.MovePageUp,
            Qt.Key.Key_PageDown: QAbstractItemView.CursorAction.MovePageDown,
        }

        if event.key() in nav_actions:
            if self.model().rowCount() > 0:
                if row < 0:
                    self.setCurrentIndex(self.model().index(0, 0))
                    self._anchor_row = 0
                else:
                    target_index = self.moveCursor(nav_actions[event.key()], event.modifiers())
                    if target_index.isValid():
                        target_row = target_index.row()
                        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                            anchor = getattr(self, "_anchor_row", -1)
                            if anchor < 0:
                                anchor = row
                                self._anchor_row = row
                            m = self.model()
                            from PySide6.QtCore import QSortFilterProxyModel
                            src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                            if hasattr(src, "select_range"):
                                src.select_range(anchor, target_row, True)
                            elif hasattr(src, "toggle_range_selection"):
                                src.toggle_range_selection(row, target_row)
                        else:
                            self._anchor_row = target_row
                        self.setCurrentIndex(target_index)
            event.accept()
            return

        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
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
                        curr = self.currentIndex().row()
                        anchor = curr if curr >= 0 else 0
                    self.setCurrentIndex(index)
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
                    elif hasattr(src, "toggle_range_selection"):
                        src.toggle_range_selection(anchor, row)
                    self._drag_start_pos = pos
                    event.accept()
                    return
                else:
                    self.setCurrentIndex(index)
                    self._anchor_row = row
                    self._drag_start_pos = pos

            elif event.button() == Qt.MouseButton.RightButton:
                self.setCurrentIndex(index)
                self._anchor_row = row
                pos = event.globalPosition().toPoint()
                window = self.window()
                panel = self.parent()
                while panel and type(panel).__name__ != "FilePanel":
                    panel = panel.parent()
                if hasattr(window, "show_context_menu"):
                    window.show_context_menu(pos, panel, background=False)
                elif panel and hasattr(panel, "_show_context_menu"):
                    panel._show_context_menu(pos, background=False)
                event.accept()
                return
        else:
            self._drag_start_pos = None
            if event.button() == Qt.MouseButton.LeftButton:
                m = self.model()
                from PySide6.QtCore import QSortFilterProxyModel
                src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                if not (has_cmd_or_ctrl or has_shift):
                    if hasattr(src, "deselect_all"):
                        src.deselect_all()
                    self._rubberband_initial_selected = set()
                else:
                    self._rubberband_initial_selected = set(getattr(src, "selected_indices", set()))

                self._rubberband_origin = pos
                if self._rubber_band is None:
                    self._rubber_band = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
                self._rubber_band.setGeometry(QRect(self._rubberband_origin, QSize()))
                self._rubber_band.show()
                self._rubberband_active = True
                event.accept()
                return

            elif event.button() == Qt.MouseButton.RightButton:
                pos = event.globalPosition().toPoint()
                window = self.window()
                panel = self.parent()
                while panel and type(panel).__name__ != "FilePanel":
                    panel = panel.parent()
                if hasattr(window, "show_context_menu"):
                    window.show_context_menu(pos, panel, background=True)
                elif panel and hasattr(panel, "_show_context_menu"):
                    panel._show_context_menu(pos, background=True)
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if getattr(self, "_rubberband_active", False) and self._rubber_band:
            pos = event.position().toPoint()
            rect = QRect(self._rubberband_origin, pos).normalized()
            self._rubber_band.setGeometry(rect)

            m = self.model()
            from PySide6.QtCore import QSortFilterProxyModel
            src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m

            intersected: set[int] = set()
            count = m.rowCount()
            for r in range(count):
                idx = m.index(r, 0)
                if self.visualRect(idx).intersects(rect):
                    src_row = r if src is m else m.mapToSource(idx).row()
                    intersected.add(src_row)

            combined = set(self._rubberband_initial_selected) | intersected
            if hasattr(src, "select_indices"):
                src.select_indices(combined, add=False)

            self.viewport().update()
            event.accept()
            return

        if bool(event.buttons() & Qt.MouseButton.LeftButton) and getattr(self, "_drag_start_pos", None) is not None:
            dist = (event.position().toPoint() - self._drag_start_pos).manhattanLength()
            if dist >= QApplication.startDragDistance():
                self._drag_start_pos = None
                self.startDrag(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction)
                return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_start_pos = None
        if getattr(self, "_rubberband_active", False):
            if self._rubber_band:
                self._rubber_band.hide()
            self._rubberband_active = False
            self._rubberband_initial_selected = set()
            self.viewport().update()
            event.accept()
            return

        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and not getattr(self, "_is_background_click", False):
            QTimer.singleShot(0, self._check_and_show_selection_tooltip)

    def leaveEvent(self, event) -> None:
        self.viewport().update()
        super().leaveEvent(event)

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
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasFormat("text/uri-list"):
            urls = event.mimeData().urls()
            paths = [url.toLocalFile() for url in urls if url.isLocalFile()]
            if paths:
                modifiers = event.modifiers()
                move = bool(modifiers & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
                dest_dir = self.model().current_path
                self.files_dropped.emit(paths, dest_dir, move)
                event.acceptProposedAction()
                return
        super().dropEvent(event)
