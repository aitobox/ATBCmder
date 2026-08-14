from __future__ import annotations

from PySide6.QtCore import Qt, QEvent, QModelIndex
from PySide6.QtWidgets import QWidget, QStyledItemDelegate, QStyleOptionViewItem, QLineEdit

from PySide6.QtGui import QPainter, QColor, QPalette, QFont, QBrush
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
                    is_cut = cfg.clipboard_service.is_path_cut(path)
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


class MacFileItemDelegate(RenameDelegate):
    """
    Delegate providing macOS native UI style rounded inset row selection
    and typography polish for file table views.
    """
    CORNER_RADIUS = 5
    INSET_MARGIN_X = 4

    def initStyleOption(
        self, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        super().initStyleOption(option, index)
        col = index.column()
        # Size (column 2) and Modified date (column 3)
        if col in (2, 3):
            font = option.font
            font.setStyleHint(QFont.StyleHint.Monospace)
            font.setFamilies(["Menlo", "Monaco", "SF Mono", "Courier New", "monospace"])
            option.font = font
            if col == 2:  # Size column alignment
                option.displayAlignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        from PySide6.QtWidgets import QStyle
        from PySide6.QtCore import QRect

        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        model = index.model()
        row = index.row()
        is_active_row = False
        is_marked = False

        if hasattr(model, "mapToSource"):
            src_idx = model.mapToSource(index)
            src_model = model.sourceModel()
            if hasattr(src_model, "_active_row"):
                is_active_row = (src_idx.row() == src_model._active_row)
            if hasattr(src_model, "_selected"):
                is_marked = (src_idx.row() in src_model._selected)
        else:
            if hasattr(model, "_active_row"):
                is_active_row = (row == model._active_row)
            if hasattr(model, "_selected"):
                is_marked = (row in model._selected)

        is_selected_state = bool(option.state & QStyle.StateFlag.State_Selected)
        is_highlighted = is_active_row or is_selected_state

        if is_highlighted:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

            is_focused = False
            if option.widget:
                is_focused = option.widget.hasFocus()
            if not is_focused:
                is_focused = bool(option.state & (QStyle.StateFlag.State_HasFocus | QStyle.StateFlag.State_Active))

            if is_focused:
                if is_marked:
                    bg_color = QColor("#005FB8")
                else:
                    bg_color = QColor("#007AFF")
                text_color = QColor("#FFFFFF")
            else:
                if is_marked:
                    bg_color = QColor("#D1D1D6")
                else:
                    bg_color = QColor("#E5E5EA")
                text_color = QColor("#1A1A1A")

            inset_rect = QRect(
                option.rect.x() + self.INSET_MARGIN_X,
                option.rect.y() + 1,
                max(0, option.rect.width() - (2 * self.INSET_MARGIN_X)),
                max(0, option.rect.height() - 2)
            )

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg_color)
            painter.drawRoundedRect(inset_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)
            painter.restore()

            opt.state &= ~QStyle.StateFlag.State_Selected
            opt.state &= ~QStyle.StateFlag.State_HasFocus
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.Text, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.WindowText, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.HighlightedText, text_color)
            # Clear background so base paint does not overwrite rounded rect
            opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)

            super().paint(painter, opt, index)
        elif is_marked:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            bg_color = QColor("#FFF4E5")
            text_color = QColor("#D35400")

            inset_rect = QRect(
                option.rect.x() + self.INSET_MARGIN_X,
                option.rect.y() + 1,
                max(0, option.rect.width() - (2 * self.INSET_MARGIN_X)),
                max(0, option.rect.height() - 2)
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg_color)
            painter.drawRoundedRect(inset_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)
            painter.restore()

            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.Text, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.WindowText, text_color)
            opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)
            super().paint(painter, opt, index)
        else:
            super().paint(painter, opt, index)



