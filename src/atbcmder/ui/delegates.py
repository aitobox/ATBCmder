from __future__ import annotations

from PySide6.QtCore import Qt, QEvent, QModelIndex, QRect
from PySide6.QtWidgets import (
    QWidget,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QLineEdit,
    QToolTip,
    QAbstractItemView,
    QApplication,
)

from PySide6.QtGui import QPainter, QColor, QPalette, QFont, QBrush, QFontDatabase
from atbcmder.core.config import Config


def safe_hide_tooltip() -> None:
    """Robustly hide QToolTip across macOS and other platforms."""
    QToolTip.hideText()
    app = QApplication.instance()
    if app:
        for w in app.topLevelWidgets():
            if w.inherits("QLabel") and w.objectName() == "qtooltip_label":
                w.hide()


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

    def createEditor(
        self, parent: QWidget, option: QStyleOptionViewItem, index: QModelIndex
    ) -> QWidget:
        safe_hide_tooltip()
        return super().createEditor(parent, option, index)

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

    def helpEvent(
        self,
        event: QEvent,
        view: QAbstractItemView,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> bool:
        if not event or not view or not index.isValid():
            return False

        if event.type() == QEvent.Type.ToolTip:
            model = index.model()
            row = index.row()
            from atbcmder.core.fs_model import COL_IDX
            name_col = COL_IDX.get("name", 0)
            name_idx = index.siblingAtColumn(name_col) if hasattr(index, "siblingAtColumn") else model.index(row, name_col)

            entry = None
            if hasattr(model, "mapToSource"):
                src_idx = model.mapToSource(name_idx)
                src_model = model.sourceModel()
                if hasattr(src_model, "entry_at"):
                    entry = src_model.entry_at(src_idx.row())
                elif hasattr(src_model, "data"):
                    entry = src_model.data(src_idx, Qt.ItemDataRole.UserRole)
            elif hasattr(model, "entry_at"):
                entry = model.entry_at(row)
            elif hasattr(model, "data"):
                entry = model.data(name_idx, Qt.ItemDataRole.UserRole)

            if entry and getattr(entry, "name", "") == "..":
                safe_hide_tooltip()
                return False

            full_name = str(name_idx.data(Qt.ItemDataRole.DisplayRole) or (entry.name if entry else "") or "")
            if not full_name:
                safe_hide_tooltip()
                return False

            # Use a clean option without rect to avoid CJK wrapping bug:
            # when opt.rect is set to a narrow width, Qt macOS style computes
            # word-wrapped dimensions for CJK text instead of the full text width,
            # causing truncation detection to silently fail for Chinese/Japanese/Korean names.
            opt_for_hint = QStyleOptionViewItem()
            view.initViewItemOption(opt_for_hint)
            name_delegate = (
                view.itemDelegateForIndex(name_idx)
                if hasattr(view, "itemDelegateForIndex")
                else self
            )
            needed_w = name_delegate.sizeHint(opt_for_hint, name_idx).width()

            # Name column's visible width
            name_rect = view.visualRect(name_idx) if hasattr(view, "visualRect") else option.rect
            name_w = name_rect.width() if (name_rect.isValid() and name_rect.width() > 0) else option.rect.width()
            is_name_truncated = (needed_w > name_w)

            target_view = view.viewport() if hasattr(view, "viewport") else view
            global_pos = getattr(event, "globalPos", None)
            if callable(global_pos):
                pos = global_pos()
            elif global_pos is not None:
                pos = global_pos
            else:
                pos = target_view.mapToGlobal(option.rect.bottomLeft())

            if is_name_truncated:
                row_rect = QRect(0, option.rect.y(), max(target_view.width(), name_w), option.rect.height())
                QToolTip.showText(pos, full_name, target_view, row_rect)
                return True

            # If name is not truncated, check if current hovered cell itself is truncated (e.g. wide Path column)
            if index.column() != name_col:
                cur_w = self.sizeHint(opt_for_hint, index).width()
                if cur_w > option.rect.width():
                    cur_text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
                    if cur_text:
                        QToolTip.showText(pos, cur_text, target_view, option.rect)
                        return True

            safe_hide_tooltip()
            return False

        return super().helpEvent(event, view, option, index)



_MONO_FAMILIES: list[str] | None = None


def _get_monospace_families() -> list[str]:
    """Return available monospace font families on the current system, avoiding font alias warnings."""
    global _MONO_FAMILIES
    if _MONO_FAMILIES is None:
        try:
            available = set(QFontDatabase.families())
            candidates = ["Menlo", "Monaco", "Consolas", "Courier New"]
            valid = [f for f in candidates if f in available]
            if not valid:
                valid = list(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).families())
            _MONO_FAMILIES = valid
        except Exception:
            _MONO_FAMILIES = ["Menlo", "Monaco", "Courier New"]
    return _MONO_FAMILIES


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
            font.setFamilies(_get_monospace_families())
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

        hovered_row = getattr(option.widget, "_hovered_row", -1) if option.widget else -1
        is_hovered = (row == hovered_row) if hovered_row >= 0 else False

        is_focused = False
        if option.widget:
            is_focused = option.widget.hasFocus()
            if not is_focused:
                from PySide6.QtWidgets import QApplication
                parent_w = option.widget.parent()
                while parent_w and not hasattr(parent_w, "quick_search_overlay"):
                    parent_w = parent_w.parent()
                if parent_w and hasattr(parent_w, "quick_search_overlay"):
                    overlay = parent_w.quick_search_overlay
                    focus_w = QApplication.focusWidget()
                    if overlay.isVisible() and (focus_w is overlay.edit or overlay.isAncestorOf(focus_w)):
                        is_focused = True
        else:
            is_focused = bool(option.state & QStyle.StateFlag.State_HasFocus)

        def _is_dark() -> bool:
            try:
                from ..core.theme_manager import ThemeManager
                if ThemeManager.instance().is_dark():
                    return True
            except Exception:
                pass
            if option.widget:
                return option.widget.palette().color(QPalette.ColorRole.Base).lightness() < 128
            return option.palette.color(QPalette.ColorRole.Base).lightness() < 128

        dark_mode = _is_dark()

        if is_highlighted and is_focused:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

            if is_marked:
                if dark_mode:
                    bg_color = QColor("#0A60CC" if is_hovered else "#0050B3")
                else:
                    bg_color = QColor("#0A6DE0" if is_hovered else "#005FCE")
                border_color = QColor("#003C8A" if dark_mode else "#004DB8")
            else:
                if dark_mode:
                    bg_color = QColor("#2491FF" if is_hovered else "#0A84FF")
                else:
                    bg_color = QColor("#1A87FF" if is_hovered else "#007AFF")
                border_color = QColor("#0071E3" if dark_mode else "#0062D2")
            text_color = QColor("#FFFFFF")

            rect = option.rect
            cell_rect = QRect(rect.x(), rect.y() + 1, rect.width(), max(0, rect.height() - 2))

            # Continuous fill across all cells without gaps
            painter.fillRect(cell_rect, bg_color)

            # Top and bottom continuous border
            painter.setPen(border_color)
            painter.drawLine(cell_rect.left(), cell_rect.top(), cell_rect.right(), cell_rect.top())
            painter.drawLine(cell_rect.left(), cell_rect.bottom(), cell_rect.right(), cell_rect.bottom())

            # Left border on first column
            if index.column() == 0:
                painter.drawLine(cell_rect.left(), cell_rect.top(), cell_rect.left(), cell_rect.bottom())

            # Right border on last visible column
            total_cols = model.columnCount() if model else 1
            if index.column() == total_cols - 1:
                painter.drawLine(cell_rect.right(), cell_rect.top(), cell_rect.right(), cell_rect.bottom())

            painter.restore()

            opt.state |= QStyle.StateFlag.State_Selected
            opt.state &= ~QStyle.StateFlag.State_HasFocus
            opt.state &= ~QStyle.StateFlag.State_MouseOver
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.Text, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.WindowText, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.HighlightedText, text_color)
            # Clear background brush so base paint does not overwrite custom background
            opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)

            super().paint(painter, opt, index)
        elif is_highlighted and not is_focused:
            # macOS Finder-style inactive panel selection
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

            if is_marked:
                if dark_mode:
                    bg_color = QColor("#253D5C" if is_hovered else "#1E334D")
                else:
                    bg_color = QColor("#C4D8EE" if is_hovered else "#D0E0F2")
                border_color = QColor("#2D4B70" if dark_mode else "#B0C8E4")
                text_color = QColor("#99CCFF" if dark_mode else "#003875")
            else:
                if dark_mode:
                    bg_color = QColor("#353E4C" if is_hovered else "#2C3440")
                else:
                    bg_color = QColor("#D9DFE8" if is_hovered else "#E4E9F0")
                border_color = QColor("#3D4958" if dark_mode else "#D0D8E2")
                text_color = QColor("#F5F7FA" if dark_mode else "#1D1D1F")

            rect = option.rect
            cell_rect = QRect(rect.x(), rect.y() + 1, rect.width(), max(0, rect.height() - 2))
            painter.fillRect(cell_rect, bg_color)
            painter.setPen(border_color)
            painter.drawLine(cell_rect.left(), cell_rect.top(), cell_rect.right(), cell_rect.top())
            painter.drawLine(cell_rect.left(), cell_rect.bottom(), cell_rect.right(), cell_rect.bottom())

            if index.column() == 0:
                painter.drawLine(cell_rect.left(), cell_rect.top(), cell_rect.left(), cell_rect.bottom())
            total_cols = model.columnCount() if model else 1
            if index.column() == total_cols - 1:
                painter.drawLine(cell_rect.right(), cell_rect.top(), cell_rect.right(), cell_rect.bottom())

            painter.restore()

            opt.state &= ~QStyle.StateFlag.State_Selected
            opt.state &= ~QStyle.StateFlag.State_HasFocus
            opt.state &= ~QStyle.StateFlag.State_MouseOver
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.Text, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.WindowText, text_color)
            opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)
            super().paint(painter, opt, index)
        elif is_marked:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            if dark_mode:
                bg_color = QColor("#223B5A" if is_hovered else "#1A2F47")
            else:
                bg_color = QColor("#D0E2F4" if is_hovered else "#DCEAF8")
            border_color = QColor("#2A4B73" if dark_mode else "#99C2EC")
            text_color = QColor("#99CCFF" if dark_mode else "#003875")

            rect = option.rect
            cell_rect = QRect(rect.x(), rect.y() + 1, rect.width(), max(0, rect.height() - 2))
            painter.fillRect(cell_rect, bg_color)
            painter.setPen(border_color)
            painter.drawLine(cell_rect.left(), cell_rect.top(), cell_rect.right(), cell_rect.top())
            painter.drawLine(cell_rect.left(), cell_rect.bottom(), cell_rect.right(), cell_rect.bottom())

            if index.column() == 0:
                painter.drawLine(cell_rect.left(), cell_rect.top(), cell_rect.left(), cell_rect.bottom())
            total_cols = model.columnCount() if model else 1
            if index.column() == total_cols - 1:
                painter.drawLine(cell_rect.right(), cell_rect.top(), cell_rect.right(), cell_rect.bottom())

            painter.restore()

            opt.state &= ~QStyle.StateFlag.State_Selected
            opt.state &= ~QStyle.StateFlag.State_MouseOver
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.Text, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.WindowText, text_color)
            opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)
            super().paint(painter, opt, index)
        elif is_hovered:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            bg_color = QColor(255, 255, 255, 12) if dark_mode else QColor(0, 0, 0, 9)
            border_color = QColor(255, 255, 255, 25) if dark_mode else QColor(0, 0, 0, 20)

            rect = option.rect
            cell_rect = QRect(rect.x(), rect.y() + 1, rect.width(), max(0, rect.height() - 2))
            painter.fillRect(cell_rect, bg_color)
            painter.setPen(border_color)
            painter.drawLine(cell_rect.left(), cell_rect.top(), cell_rect.right(), cell_rect.top())
            painter.drawLine(cell_rect.left(), cell_rect.bottom(), cell_rect.right(), cell_rect.bottom())

            if index.column() == 0:
                painter.drawLine(cell_rect.left(), cell_rect.top(), cell_rect.left(), cell_rect.bottom())
            total_cols = model.columnCount() if model else 1
            if index.column() == total_cols - 1:
                painter.drawLine(cell_rect.right(), cell_rect.top(), cell_rect.right(), cell_rect.bottom())

            painter.restore()

            opt.state &= ~QStyle.StateFlag.State_Selected
            opt.state &= ~QStyle.StateFlag.State_HasFocus
            opt.state &= ~QStyle.StateFlag.State_MouseOver
            opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)
            super().paint(painter, opt, index)
        else:
            opt.state &= ~QStyle.StateFlag.State_Selected
            opt.state &= ~QStyle.StateFlag.State_HasFocus
            opt.state &= ~QStyle.StateFlag.State_MouseOver
            opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)
            super().paint(painter, opt, index)


class MacComboBoxDelegate(QStyledItemDelegate):
    """
    Custom delegate for QComboBox popup items ensuring identical macOS
    focus styling matching the file panel selection in both light and dark themes.
    Also supports custom detailed subtitle/text (DETAIL_ROLE) for popup items.
    """
    DETAIL_ROLE = Qt.ItemDataRole.UserRole + 2

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().initStyleOption(option, index)
        detail = index.data(self.DETAIL_ROLE)
        if detail:
            option.text = str(detail)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        from PySide6.QtWidgets import QStyle

        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            if ThemeManager.instance().is_dark():
                is_dark = True
        except Exception:
            pass
        if not is_dark and option.widget:
            is_dark = option.widget.palette().color(QPalette.ColorRole.Base).lightness() < 128

        is_selected = bool(opt.state & (QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver))
        if is_selected:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = opt.rect.adjusted(2, 1, -2, -1)
            if is_dark:
                painter.setBrush(QColor("#0A84FF"))
                painter.setPen(QColor("#0071E3"))
                text_color = QColor("#FFFFFF")
            else:
                painter.setBrush(QColor("#DCEBFC"))
                painter.setPen(QColor("#B5D6FD"))
                text_color = QColor("#1D1D1F")
            painter.drawRoundedRect(r, 4, 4)
            painter.restore()

            opt.state &= ~QStyle.StateFlag.State_Selected
            opt.state &= ~QStyle.StateFlag.State_MouseOver
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.Text, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.WindowText, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.HighlightedText, text_color)
            opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)

        super().paint(painter, opt, index)


class ThumbnailItemDelegate(RenameDelegate):
    """
    Delegate providing card-style selection and focus rendering for ThumbnailView.
    Renders rounded card background, selection accent, checkmark badge, and focus ring.
    """
    CORNER_RADIUS = 6

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        from PySide6.QtWidgets import QStyle
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QPen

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

        is_selected_state = bool(opt.state & QStyle.StateFlag.State_Selected)
        is_selected = is_marked or is_selected_state

        is_focused = False
        if option.widget:
            is_focused = option.widget.hasFocus()
        else:
            is_focused = bool(opt.state & QStyle.StateFlag.State_HasFocus)

        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            if ThemeManager.instance().is_dark():
                is_dark = True
        except Exception:
            pass
        if not is_dark and option.widget:
            is_dark = option.widget.palette().color(QPalette.ColorRole.Base).lightness() < 128

        card_rect = opt.rect.adjusted(2, 2, -2, -2)
        is_hovered = bool(opt.state & QStyle.StateFlag.State_MouseOver)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if is_selected:
            # Card background and border for selected thumbnail
            if is_dark:
                bg_color = QColor(10, 132, 255, 85 if is_hovered else 60)
                border_color = QColor(10, 132, 255, 230 if is_hovered else 200)
                badge_bg = QColor("#0A84FF")
                badge_fg = QColor("#FFFFFF")
                text_color = QColor("#99CCFF")
            else:
                bg_color = QColor(0, 122, 255, 55 if is_hovered else 38)
                border_color = QColor(0, 122, 255, 210 if is_hovered else 180)
                badge_bg = QColor("#007AFF")
                badge_fg = QColor("#FFFFFF")
                text_color = QColor("#004085")

            if is_active_row and is_focused:
                border_pen = QPen(border_color, 2.0)
            else:
                border_pen = QPen(border_color, 1.5)

            painter.setPen(border_pen)
            painter.setBrush(bg_color)
            painter.drawRoundedRect(card_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)

            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.Text, text_color)
            opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.WindowText, text_color)

        elif is_active_row and is_focused:
            # Focus outline for active cursor
            focus_border = QColor("#0A84FF" if is_dark else "#007AFF")
            if is_hovered:
                hover_bg = QColor(255, 255, 255, 12) if is_dark else QColor(0, 0, 0, 9)
                painter.setBrush(hover_bg)
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(focus_border, 1.5, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(card_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)

        elif is_hovered:
            # Subtle neutral hover card with 1px soft border
            if is_dark:
                hover_bg = QColor(255, 255, 255, 12)
                hover_border = QColor(255, 255, 255, 36)
            else:
                hover_bg = QColor(0, 0, 0, 9)
                hover_border = QColor(0, 0, 0, 31)
            painter.setPen(QPen(hover_border, 1.0))
            painter.setBrush(hover_bg)
            painter.drawRoundedRect(card_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)

        painter.restore()

        opt.state &= ~QStyle.StateFlag.State_Selected
        opt.state &= ~QStyle.StateFlag.State_HasFocus
        opt.state &= ~QStyle.StateFlag.State_MouseOver
        opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)

        # Paint icon and text
        super().paint(painter, opt, index)

        # Draw checkmark badge AFTER icon/text so it appears on top
        if is_selected:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

            badge_size = 18
            badge_rect = QRect(card_rect.right() - badge_size - 3, card_rect.top() + 3, badge_size, badge_size)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(badge_bg)
            painter.drawEllipse(badge_rect)

            check_pen = QPen(badge_fg, 1.8)
            check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(check_pen)
            cx, cy = badge_rect.center().x(), badge_rect.center().y()
            painter.drawLine(cx - 4, cy, cx - 1, cy + 3)
            painter.drawLine(cx - 1, cy + 3, cx + 4, cy - 3)

            painter.restore()


class ColorTagDelegate(QStyledItemDelegate):
    """Delegate that paints macOS Finder color tag dots in the color_tag column (col 7).

    Draws up to 3 filled anti-aliased circles per cell, one per Finder color tag.
    Only tags present in ``MACOS_FINDER_TAGS`` are painted; custom user tags are skipped.
    On non-macOS platforms the column is hidden so this delegate is never called.
    """

    _DOT_DIAMETER = 10
    _DOT_SPACING = 13   # center-to-center distance
    _MAX_DOTS = 3
    _COL_WIDTH = 40

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        if not index.isValid():
            return

        tags = index.data(Qt.ItemDataRole.DisplayRole)
        if not tags or not isinstance(tags, list):
            return

        try:
            from atbcmder.platform.macos_color_tags import resolve_tag_color
        except ImportError:
            return

        # Filter to only color tags we know how to paint (resolves localized names e.g. 红色)
        color_dots: list[tuple[int, int, int]] = []
        for t in tags:
            rgb = resolve_tag_color(t)
            if rgb is not None:
                color_dots.append(rgb)
            if len(color_dots) >= self._MAX_DOTS:
                break
        if not color_dots:
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        rect = option.rect
        cy = rect.center().y()
        d = self._DOT_DIAMETER
        r = d // 2

        # Centre the group of dots horizontally in the cell
        total_w = len(color_dots) * self._DOT_SPACING - (self._DOT_SPACING - d)
        start_x = rect.left() + (rect.width() - total_w) // 2

        for i, rgb in enumerate(color_dots):
            color = QColor(rgb[0], rgb[1], rgb[2])
            painter.setBrush(QBrush(color))
            cx = start_x + i * self._DOT_SPACING + r
            painter.drawEllipse(cx - r, cy - r, d, d)

        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> "QSize":  # type: ignore[override]
        from PySide6.QtCore import QSize
        return QSize(self._COL_WIDTH, option.rect.height() if option.rect.height() > 0 else 22)
