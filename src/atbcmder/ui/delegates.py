"""File item delegates, inline rename handling and content tooltips."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QEvent, QModelIndex, QRect, QSize
from PySide6.QtWidgets import (
    QWidget,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QLineEdit,
    QToolTip,
    QAbstractItemView,
    QApplication,
)

from PySide6.QtGui import QPainter, QColor, QPalette, QFont, QBrush, QFontDatabase, QIcon, QPixmap, QPen
from atbcmder.core.config import Config
from .file_row_style import RowState

logger = logging.getLogger(__name__)


def safe_hide_tooltip() -> None:
    """Robustly hide QToolTip across macOS and other platforms."""
    QToolTip.hideText()
    app = QApplication.instance()
    if app:
        for w in app.topLevelWidgets():
            if w.inherits("QLabel") and w.objectName() == "qtooltip_label":
                w.hide()


def source_index(index: QModelIndex) -> QModelIndex:
    """Unwrap any proxy chain without guessing source row numbers."""
    while index.isValid() and hasattr(index.model(), "mapToSource"):
        index = index.model().mapToSource(index)
    return index


def _row_state(option: QStyleOptionViewItem, index: QModelIndex) -> RowState:
    from PySide6.QtWidgets import QStyle
    from .file_row_style import RowState
    source = source_index(index)
    model = source.model()
    widget = option.widget
    focused = widget.hasFocus() if widget else bool(option.state & QStyle.StateFlag.State_HasFocus)
    if widget and not focused:
        parent = widget.parentWidget()
        while parent and not hasattr(parent, "quick_search_overlay"):
            parent = parent.parentWidget()
        if parent:
            overlay = parent.quick_search_overlay
            focus = QApplication.focusWidget()
            focused = bool(focus and overlay.isVisible() and (focus is overlay.edit or overlay.isAncestorOf(focus)))
    # State_Active reflects native window activation; headless delegate callers have no widget.
    active = bool(widget.window().isActiveWindow()) if widget and widget.window().isVisible() else True
    return RowState(
        current=source.row() == getattr(model, "_active_row", -1) or bool(option.state & QStyle.StateFlag.State_Selected),
        marked=source.row() in getattr(model, "_selected", set()),
        hovered=index.row() == getattr(widget, "_hovered_row", -1) or bool(option.state & QStyle.StateFlag.State_MouseOver),
        focused=focused, active_window=active,
        drop_target=index.row() == getattr(widget, "_drop_target_row", -1),
    )


def _dim_cut_icon(option: QStyleOptionViewItem, index: QModelIndex) -> None:
    source = source_index(index)
    model = source.model()
    entry = model.entry_at(source.row()) if hasattr(model, "entry_at") else None
    clipboard = getattr(Config(), "clipboard_service", None)
    if not entry or not clipboard or option.icon.isNull() or not clipboard.is_path_cut(entry.path):
        return
    size = option.decorationSize
    if not size.isValid():
        return
    original = option.icon.pixmap(size)
    faded = QPixmap(original.size())
    faded.setDevicePixelRatio(original.devicePixelRatio())
    faded.fill(Qt.GlobalColor.transparent)
    painter = QPainter(faded)
    painter.setOpacity(.5)
    painter.drawPixmap(0, 0, original)
    painter.end()
    option.icon = QIcon(faded)


class RenameDelegate(QStyledItemDelegate):
    """Custom delegate to handle visual cut feedback (opacity) and prevent QAbstractItemView from intercepting Home/End keys while renaming."""
    
    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        from PySide6.QtWidgets import QStyle
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        _dim_cut_icon(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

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
    """Draw each semantic state once, then let Qt render icon and text."""
    CORNER_RADIUS = 5
    INSET_MARGIN_X = 4
    MARK_SLOT_WIDTH = 22

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        from ..core.fs_model import COL_IDX
        if index.column() == COL_IDX.get("name", 0):
            size.setWidth(size.width() + self.MARK_SLOT_WIDTH)
        return size

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().initStyleOption(option, index)
        from ..core.fs_model import COL_IDX
        if index.column() == COL_IDX.get("size", 2):
            option.displayAlignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        # OpenType tabular numerals are available only in newer Qt releases.
        if index.column() in (COL_IDX.get("size", 2), COL_IDX.get("modified", 3)) and hasattr(option.font, "setFeature") and hasattr(QFont, "Tag") and hasattr(QFont.Tag, "fromString"):
            option.font.setFeature(QFont.Tag.fromString("tnum"), 1)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        from PySide6.QtWidgets import QStyle
        from ..core.theme_manager import ThemeManager
        from ..core.fs_model import COL_IDX
        from .file_row_style import resolve_row_style
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        state = _row_state(option, index)
        tokens = ThemeManager.instance().tokens()
        row = resolve_row_style(tokens, state)
        painter.save()
        painter.fillRect(opt.rect, QColor(row.background))
        if row.outline:
            painter.setPen(QPen(QColor(row.outline), 2 if state.drop_target else 1))
            rect = opt.rect.adjusted(0, 1, 0, -1)
            painter.drawLine(rect.topLeft(), rect.topRight())
            painter.drawLine(rect.bottomLeft(), rect.bottomRight())
            widget = opt.widget
            if widget and hasattr(widget, "horizontalHeader"):
                header = widget.horizontalHeader()
                columns = [header.logicalIndex(i) for i in range(header.count()) if not header.isSectionHidden(header.logicalIndex(i))]
            else:
                columns = list(range(index.model().columnCount()))
            if columns and index.column() == columns[0]:
                painter.drawLine(rect.topLeft(), rect.bottomLeft())
            if columns and index.column() == columns[-1]:
                painter.drawLine(rect.topRight(), rect.bottomRight())
        opt.state &= ~(QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus | QStyle.StateFlag.State_MouseOver)
        for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.HighlightedText):
            opt.palette.setColor(QPalette.ColorGroup.All, role, QColor(row.foreground))
        opt.backgroundBrush = QBrush(QColor(row.background))
        if index.column() == COL_IDX.get("name", 0):
            # Reserve the same space on every name so batch marks never shift text.
            badge = QRect(opt.rect.left() + 5, opt.rect.center().y() - 6, 12, 12)
            opt.rect.adjust(self.MARK_SLOT_WIDTH, 0, 0, 0)
            if row.show_mark:
                painter.setBrush(QColor(row.foreground))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(badge, 2, 2)
                painter.setPen(QPen(QColor(row.background), 1.6))
                painter.drawLine(badge.left() + 2, badge.top() + 6, badge.left() + 5, badge.top() + 9)
                painter.drawLine(badge.left() + 5, badge.top() + 9, badge.left() + 10, badge.top() + 3)
        _dim_cut_icon(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        painter.restore()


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
        except Exception as exc:  # Theme lookup is cosmetic; fall back to the light palette.
            logger.debug("ThemeManager dark check failed: %s", exc)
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
    """Thumbnails consume the same current, marked and hover state as tables."""
    CORNER_RADIUS = 6

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        from PySide6.QtWidgets import QStyle
        from ..core.theme_manager import ThemeManager
        from .file_row_style import resolve_row_style
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        state = _row_state(option, index)
        row = resolve_row_style(ThemeManager.instance().tokens(), state)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = opt.rect.adjusted(2, 2, -2, -2)
        painter.setBrush(QColor(row.background))
        painter.setPen(QPen(QColor(row.outline), 2) if row.outline else Qt.PenStyle.NoPen)
        painter.drawRoundedRect(card, 6, 6)
        opt.state &= ~(QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus | QStyle.StateFlag.State_MouseOver)
        opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.Text, QColor(row.foreground))
        opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)
        _dim_cut_icon(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        if row.show_mark:
            badge = QRect(card.right() - 21, card.top() + 3, 18, 18)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(row.foreground))
            painter.drawEllipse(badge)
            painter.setPen(QPen(QColor(row.background), 2))
            cx, cy = badge.center().x(), badge.center().y()
            painter.drawLine(cx - 4, cy, cx - 1, cy + 3)
            painter.drawLine(cx - 1, cy + 3, cx + 5, cy - 3)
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

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().initStyleOption(option, index)
        option.text = ""

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        if not index.isValid():
            return

        from ..core.theme_manager import ThemeManager
        if ThemeManager.instance().get_theme() == "stylish":
            MacFileItemDelegate.paint(self, painter, option, index)
        else:
            super().paint(painter, option, index)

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
