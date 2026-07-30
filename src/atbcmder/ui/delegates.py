from __future__ import annotations

from PySide6.QtCore import Qt, QEvent, QModelIndex
from PySide6.QtWidgets import QWidget, QStyledItemDelegate, QStyleOptionViewItem, QLineEdit

from PySide6.QtGui import QPainter
from atbcmder.core.config import Config

class RenameDelegate(QStyledItemDelegate):
    """Custom delegate to handle visual cut feedback (opacity) and prevent QAbstractItemView from intercepting Home/End keys while renaming."""
    
    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        path = None
        model = index.model()
        if hasattr(model, "mapToSource"):
            source_index = model.mapToSource(index)
            source_model = model.sourceModel()
            if hasattr(source_model, "entry_at"):
                entry = source_model.entry_at(source_index.row())
                if entry:
                    path = entry.path
        elif hasattr(model, "entry_at"):
            entry = model.entry_at(index.row())
            if entry:
                path = entry.path

        is_cut = False
        if path:
            try:
                cfg = Config()
                if hasattr(cfg, "clipboard_service") and cfg.clipboard_service:
                    is_cut = path in cfg.clipboard_service.get_cut_paths()
            except Exception:
                is_cut = False

        if is_cut:
            painter.save()
            painter.setOpacity(0.5)
            super().paint(painter, option, index)
            painter.restore()
        else:
            super().paint(painter, option, index)

    def updateEditorGeometry(
        self, editor: QWidget, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        """
        Force our event filter to be installed LAST, so it executes FIRST.
        QAbstractItemView installs its own event filter after createEditor.
        """
        super().updateEditorGeometry(editor, option, index)
        # Remove and re-install to ensure it's at the front of the filter list
        editor.removeEventFilter(self)
        editor.installEventFilter(self)

    def eventFilter(self, editor: QWidget, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress:
            key = getattr(event, "key", lambda: 0)()
            if key in (Qt.Key.Key_Home, Qt.Key.Key_End):
                if isinstance(editor, QLineEdit):
                    mark = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                    if key == Qt.Key.Key_Home:
                        editor.home(mark)
                    else:
                        editor.end(mark)
                return True
        return super().eventFilter(editor, event)

