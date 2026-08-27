"""
Thumbnail view — icon-mode QListView for displaying file thumbnails.

Uses the same FileSystemModel as FileTableView.  Image files show their
actual content as thumbnails; non-image files show the system file icon.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QModelIndex, QSize, QMimeData, QUrl
from PySide6.QtGui import (
    QKeyEvent, QMouseEvent, QWheelEvent, QDrag, QDragEnterEvent, QDragMoveEvent, QDropEvent,
)
from PySide6.QtWidgets import QListView, QAbstractItemView, QApplication

from ..core.fs_model import FileSystemModel, FileEntry
from ..core.hotkeys import HotkeyManager
from ..core.i18n import tr
from .delegates import RenameDelegate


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

    def focusNextPrevChild(self, next: bool) -> bool:
        """Prevent Qt from swallowing Tab for widget focus navigation."""
        return False

    def __init__(self, model: FileSystemModel, parent=None) -> None:
        super().__init__(parent)
        self.setModel(model)
        # QListView reads column 0 from a table model — make this explicit
        self.setModelColumn(0)
        self._current_thumb_size = self.DEFAULT_THUMB_SIZE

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

        # Custom delegate for renaming
        self.setItemDelegate(RenameDelegate(self))

        # Drag and drop
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)

        # Signal wiring
        self.doubleClicked.connect(self._on_double_clicked)
        self.selectionModel().currentChanged.connect(self._on_current_changed)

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

    def focusOutEvent(self, event: QEvent) -> None:
        super().focusOutEvent(event)
        model = self.model()
        if model and hasattr(model, "set_active_panel"):
            model.set_active_panel(False)
        self.viewport().update()

    def _on_current_changed(self, current: QModelIndex, previous: QModelIndex) -> None:
        if current.isValid():
            self.model().set_active_row(current.row())
            entry = self.model().entry_at(current.row())
            if entry:
                self.active_item_changed.emit(str(entry.path))
        else:
            self.model().set_active_row(-1)

    # -- mouse handling -------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        index = self.indexAt(event.position().toPoint())
        if index.isValid():
            row = index.row()
            self.setCurrentIndex(index)

            if event.button() == Qt.MouseButton.LeftButton and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.space_pressed.emit(row)
                event.accept()
                return

            if event.button() == Qt.MouseButton.RightButton:
                window = self.window()
                if hasattr(window, "show_context_menu"):
                    window.show_context_menu(event.globalPosition().toPoint(), self.parent().parent().parent())
                event.accept()
                return
        super().mousePressEvent(event)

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
            if hasattr(self.model(), "navigate_parent"):
                self.model().navigate_parent()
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

                m = self.model()
                from PySide6.QtCore import QSortFilterProxyModel
                src = m.sourceModel() if isinstance(m, QSortFilterProxyModel) else m
                if hasattr(src, "toggle_range_selection"):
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
        if meta_or_ctrl and not bool(mods & Qt.KeyboardModifier.AltModifier):
            if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Home):
                if self.model().rowCount() > 0:
                    self.setCurrentIndex(self.model().index(0, 0))
                event.accept()
                return
            elif event.key() in (Qt.Key.Key_Down, Qt.Key.Key_End):
                if self.model().rowCount() > 0:
                    self.setCurrentIndex(self.model().index(self.model().rowCount() - 1, 0))
                event.accept()
                return

        nav_actions = {
            Qt.Key.Key_Down: QAbstractItemView.CursorAction.MoveDown,
            Qt.Key.Key_Up: QAbstractItemView.CursorAction.MoveUp,
            Qt.Key.Key_Left: QAbstractItemView.CursorAction.MoveLeft,
            Qt.Key.Key_Right: QAbstractItemView.CursorAction.MoveRight,
            Qt.Key.Key_PageUp: QAbstractItemView.CursorAction.MovePageUp,
            Qt.Key.Key_PageDown: QAbstractItemView.CursorAction.MovePageDown,
            Qt.Key.Key_Home: QAbstractItemView.CursorAction.MoveHome,
            Qt.Key.Key_End: QAbstractItemView.CursorAction.MoveEnd,
        }

        if event.key() in nav_actions:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier and event.key() in (
                Qt.Key.Key_Down,
                Qt.Key.Key_Up,
                Qt.Key.Key_Left,
                Qt.Key.Key_Right,
            ):
                if row >= 0:
                    self.space_pressed.emit(row)

            if self.model().rowCount() > 0:
                if row < 0:
                    self.setCurrentIndex(self.model().index(0, 0))
                else:
                    target_index = self.moveCursor(nav_actions[event.key()], event.modifiers())
                    if target_index.isValid():
                        self.setCurrentIndex(target_index)
            event.accept()
            return

        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            index = self.indexAt(event.position().toPoint())
            if index.isValid():
                self._drag_start_pos = event.position().toPoint()
            else:
                self._drag_start_pos = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if bool(event.buttons() & Qt.MouseButton.LeftButton) and getattr(self, "_drag_start_pos", None) is not None:
            dist = (event.position().toPoint() - self._drag_start_pos).manhattanLength()
            if dist >= QApplication.startDragDistance():
                self._drag_start_pos = None
                self.startDrag(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_start_pos = None
        super().mouseReleaseEvent(event)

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
