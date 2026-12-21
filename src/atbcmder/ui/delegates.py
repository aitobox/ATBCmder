"""File item delegates, inline rename handling and content tooltips."""
from __future__ import annotations

import logging
import re
import sys
import weakref

from PySide6.QtCore import QAbstractProxyModel, QEvent, QModelIndex, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QToolTip,
    QWidget,
)

from atbcmder.core.config import Config
from atbcmder.core.fs_model import COL_IDX, FileSystemModel
from atbcmder.core.theme_manager import ThemeManager
from .file_row_style import RowState, resolve_row_style

try:
    from atbcmder.platform.macos_color_tags import resolve_tag_color as _resolve_tag_color
except ImportError:
    _resolve_tag_color = None

logger = logging.getLogger(__name__)

_COL_NAME: int = COL_IDX["name"]
_COL_SIZE: int = COL_IDX["size"]
_COL_MODIFIED: int = COL_IDX["modified"]
_COL_COLOR_TAG: int = COL_IDX["color_tag"]

_TNUM_TAG = (
    QFont.Tag.fromString("tnum")
    if hasattr(QFont, "Tag") and hasattr(QFont.Tag, "fromString")
    else None
)
_HAS_FONT_SET_FEATURE: bool = hasattr(QFont, "setFeature")
_TNUM_FONT_CACHE: dict[tuple[str, float, int, int, bool], QFont] = {}
_ELIDE_CACHE: dict[tuple[str, bool, Qt.TextElideMode, int, str], str] = {}
_ELIDE_CACHE_MAX = 2048

_QCOLOR_CACHE: dict[str, QColor] = {}
_OVERLAY_CACHE: weakref.WeakKeyDictionary[
    QWidget,
    tuple[weakref.ref[QWidget] | None, weakref.ref[QWidget] | None],
] = weakref.WeakKeyDictionary()

_ALIGN_DEFAULT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_ALIGN_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
_TEXT_SINGLE_LINE = int(Qt.TextFlag.TextSingleLine)

# Horizontal metrics matching Fusion + STYLISH_QSS (padding: 2px 4px)
_ITEM_PAD_X = 4
_SECONDS_FORMAT_RE = re.compile(r"[:.]?%S")
_SECONDS_TEXT_RE = re.compile(r"(?<!\d)(\d{1,2}:\d{2})[:.]\d{2}(?!\d)")


def strip_seconds_format(fmt: str) -> str:
    """Return *fmt* without its seconds field, e.g. ``%H:%M:%S`` -> ``%H:%M``."""
    return _SECONDS_FORMAT_RE.sub("", fmt)


def strip_seconds_text(text: str) -> str:
    """Drop the seconds from a formatted time, e.g. ``12:25:48`` -> ``12:25``."""
    return _SECONDS_TEXT_RE.sub(r"\1", text, count=1)
_ICON_PAD_LEFT = 3
_ICON_TEXT_GAP = 6


def _qcolor(hex_str: str) -> QColor:
    """Return a cached immutable-by-convention QColor for *hex_str*."""
    color = _QCOLOR_CACHE.get(hex_str)
    if color is None:
        color = QColor(hex_str)
        if len(_QCOLOR_CACHE) > 128:
            _QCOLOR_CACHE.clear()
        _QCOLOR_CACHE[hex_str] = color
    return color


def _with_tnum_font(base: QFont) -> QFont:
    """Return a cached QFont copy with OpenType tabular numerals enabled."""
    if _TNUM_TAG is None or not _HAS_FONT_SET_FEATURE:
        return base
    key = (base.family(), base.pointSizeF(), base.pixelSize(), int(base.weight()), base.italic())
    cached = _TNUM_FONT_CACHE.get(key)
    if cached is not None:
        return cached
    font = QFont(base)
    font.setFeature(_TNUM_TAG, 1)
    if len(_TNUM_FONT_CACHE) > 32:
        _TNUM_FONT_CACHE.clear()
    _TNUM_FONT_CACHE[key] = font
    return font


def _find_quick_search_overlay(widget: QWidget) -> QWidget | None:
    """Find the enclosing FilePanel's quick_search_overlay with a weak per-widget cache."""
    parent = widget.parentWidget()
    cached = _OVERLAY_CACHE.get(widget)
    if cached is not None:
        cached_parent_ref, cached_overlay_ref = cached
        cached_parent = cached_parent_ref() if cached_parent_ref is not None else None
        if cached_parent is parent:
            return cached_overlay_ref() if cached_overlay_ref is not None else None
    cur = parent
    overlay: QWidget | None = None
    while cur is not None:
        ov = getattr(cur, "quick_search_overlay", None)
        if ov is not None:
            overlay = ov
            break
        cur = cur.parentWidget()
    try:
        _OVERLAY_CACHE[widget] = (
            weakref.ref(parent) if parent is not None else None,
            weakref.ref(overlay) if overlay is not None else None,
        )
    except TypeError:
        pass
    return overlay


def _visible_edge_columns(widget: QWidget | None, model: object) -> tuple[int, int]:
    """Return ``(first_visible_logical_col, last_visible_logical_col)`` without allocating a list."""
    if widget is not None:
        header = widget.horizontalHeader() if isinstance(widget, QTableView) else (
            widget.horizontalHeader() if hasattr(widget, "horizontalHeader") else None
        )
        if header is not None:
            count = header.count()
            first = -1
            for i in range(count):
                logical = header.logicalIndex(i)
                if not header.isSectionHidden(logical):
                    first = logical
                    break
            if first < 0:
                return -1, -1
            last = first
            for i in range(count - 1, -1, -1):
                logical = header.logicalIndex(i)
                if not header.isSectionHidden(logical):
                    last = logical
                    break
            return first, last
    if model is not None:
        col_count = model.columnCount()
        if col_count > 0:
            return 0, col_count - 1
    return -1, -1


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
    while index.isValid():
        model = index.model()
        if isinstance(model, QAbstractProxyModel):
            index = model.mapToSource(index)
        else:
            break
    return index


def _row_state(
    option: QStyleOptionViewItem,
    index: QModelIndex,
    source: QModelIndex | None = None,
) -> RowState:
    if source is None:
        source = source_index(index)
    model = source.model()
    src_row = source.row()
    idx_row = index.row()
    widget = option.widget
    focused = widget.hasFocus() if widget else bool(option.state & QStyle.StateFlag.State_HasFocus)
    if widget and not focused:
        overlay = _find_quick_search_overlay(widget)
        if overlay is not None and overlay.isVisible():
            focus = QApplication.focusWidget()
            focused = bool(focus and (focus is overlay.edit or overlay.isAncestorOf(focus)))
    # State_Active reflects native window activation; headless delegate callers have no widget.
    if widget is not None:
        window = widget.window()
        active = bool(window.isActiveWindow()) if window.isVisible() else True
        hovered_row = getattr(widget, "_hovered_row", -1)
        drop_target_row = getattr(widget, "_drop_target_row", -1)
    else:
        active = True
        hovered_row = -1
        drop_target_row = -1
    if isinstance(model, FileSystemModel):
        active_row = model._active_row
        selected = model._selected
    else:
        active_row = getattr(model, "_active_row", -1)
        selected = getattr(model, "_selected", None)
    return RowState(
        current=(src_row == active_row) or bool(option.state & QStyle.StateFlag.State_Selected),
        marked=(src_row in selected) if selected else False,
        hovered=(idx_row == hovered_row) or bool(option.state & QStyle.StateFlag.State_MouseOver),
        focused=focused,
        active_window=active,
        drop_target=(idx_row == drop_target_row),
    )


def _is_entry_cut(index: QModelIndex, source: QModelIndex | None = None) -> bool:
    """Return True if *index* refers to a path currently marked as cut on the clipboard."""
    cfg = Config()
    clipboard = getattr(cfg, "_clipboard_service", None)
    if clipboard is None:
        return False
    cut_paths = getattr(clipboard, "_cut_paths", None)
    if cut_paths is not None and not cut_paths:
        return False
    if source is None:
        source = source_index(index)
    model = source.model()
    if isinstance(model, FileSystemModel):
        entry = model.entry_at(source.row())
    else:
        entry_at = getattr(model, "entry_at", None)
        entry = entry_at(source.row()) if entry_at is not None else None
    if not entry:
        return False
    return bool(clipboard.is_path_cut(entry.path))


def _dim_cut_icon(
    option: QStyleOptionViewItem,
    index: QModelIndex,
    source: QModelIndex | None = None,
) -> None:
    if index.column() != _COL_NAME or option.icon.isNull():
        return
    if not _is_entry_cut(index, source):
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
            name_col = _COL_NAME
            name_idx = index.siblingAtColumn(name_col) if hasattr(index, "siblingAtColumn") else model.index(row, name_col)

            entry = None
            if isinstance(model, QAbstractProxyModel):
                src_idx = model.mapToSource(name_idx)
                src_model = model.sourceModel()
                if isinstance(src_model, FileSystemModel):
                    entry = src_model.entry_at(src_idx.row())
                elif hasattr(src_model, "entry_at"):
                    entry = src_model.entry_at(src_idx.row())
                elif hasattr(src_model, "data"):
                    entry = src_model.data(src_idx, Qt.ItemDataRole.UserRole)
            elif isinstance(model, FileSystemModel):
                entry = model.entry_at(row)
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
            if sys.platform.startswith("linux"):
                from atbcmder.platform.linux_defaults import LINUX_MONOSPACE_FAMILIES

                candidates = [*LINUX_MONOSPACE_FAMILIES, *candidates]
            valid = [f for f in candidates if f in available]
            if not valid:
                # fontconfig answers with the "monospace" alias, not a real family.
                fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).families()
                valid = [f for f in fixed if f in available] or list(fixed)
            _MONO_FAMILIES = valid
        except Exception:
            _MONO_FAMILIES = ["Menlo", "Monaco", "Courier New"]
    return _MONO_FAMILIES


def _capsule_path(
    rect: QRectF,
    radius: float,
    round_left: bool,
    round_right: bool,
    *,
    close: bool,
) -> QPainterPath:
    """Build a horizontal capsule segment path rounding only the outer row edges."""
    path = QPainterPath()
    x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
    r = max(0.0, min(radius, (y1 - y0) / 2.0, (x1 - x0) / 2.0))
    d = r * 2.0
    if round_left and round_right:
        path.addRoundedRect(rect, r, r)
    elif round_left:
        path.moveTo(x1, y0)
        path.lineTo(x0 + r, y0)
        path.arcTo(QRectF(x0, y0, d, d), 90.0, 90.0)
        path.lineTo(x0, y1 - r)
        path.arcTo(QRectF(x0, y1 - d, d, d), 180.0, 90.0)
        path.lineTo(x1, y1)
        if close:
            path.closeSubpath()
    elif round_right:
        path.moveTo(x0, y0)
        path.lineTo(x1 - r, y0)
        path.arcTo(QRectF(x1 - d, y0, d, d), 90.0, -90.0)
        path.lineTo(x1, y1 - r)
        path.arcTo(QRectF(x1 - d, y1 - d, d, d), 0.0, -90.0)
        path.lineTo(x0, y1)
        if close:
            path.closeSubpath()
    elif close:
        path.addRect(rect)
    else:
        path.moveTo(x0, y0)
        path.lineTo(x1, y0)
        path.moveTo(x0, y1)
        path.lineTo(x1, y1)
    return path


class MacFileItemDelegate(RenameDelegate):
    """Draw each semantic state and cell content directly with QPainter."""

    CORNER_RADIUS = 5
    INSET_MARGIN_X = 4
    MARK_SLOT_WIDTH = 22

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        if index.column() == _COL_NAME:
            size.setWidth(size.width() + self.MARK_SLOT_WIDTH)
        return size

    def initStyleOption(self, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().initStyleOption(option, index)
        col = index.column()
        if col == _COL_SIZE:
            option.displayAlignment = _ALIGN_RIGHT
        # OpenType tabular numerals are available only in newer Qt releases.
        if col in (_COL_SIZE, _COL_MODIFIED) and _TNUM_TAG is not None and _HAS_FONT_SET_FEATURE:
            option.font.setFeature(_TNUM_TAG, 1)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        source = source_index(index)
        state = _row_state(option, index, source)
        tm = ThemeManager._instance
        if tm is None:
            tm = ThemeManager.instance()
        tokens = tm.tokens()
        row = resolve_row_style(tokens, state)

        cell_rect = option.rect
        col = index.column()
        bg_color = _qcolor(row.background)
        fg_color = _qcolor(row.foreground)
        surface_color = _qcolor(tokens.surface)
        has_tint = row.background != tokens.surface

        painter.save()
        if has_tint or row.outline:
            painter.fillRect(cell_rect, surface_color)
            first_col, last_col = _visible_edge_columns(option.widget, index.model())
            round_left = col == first_col
            round_right = col == last_col
            left = float(cell_rect.left() + (MacFileItemDelegate.INSET_MARGIN_X if round_left else 0))
            right = float(cell_rect.right() + 1 - (MacFileItemDelegate.INSET_MARGIN_X if round_right else 0))
            top = float(cell_rect.top() + 1)
            bottom = float(cell_rect.bottom())
            capsule_rect = QRectF(left, top, max(0.0, right - left), max(0.0, bottom - top))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, round_left or round_right)
            if has_tint:
                fill_path = _capsule_path(
                    capsule_rect, float(MacFileItemDelegate.CORNER_RADIUS), round_left, round_right, close=True
                )
                painter.fillPath(fill_path, bg_color)
            if row.outline:
                pen_w = float(row.outline_width)
                half = pen_w / 2.0
                stroke_rect = capsule_rect.adjusted(
                    half if round_left else 0.0,
                    half,
                    -half if round_right else 0.0,
                    -half,
                )
                stroke_path = _capsule_path(
                    stroke_rect,
                    max(0.0, float(MacFileItemDelegate.CORNER_RADIUS) - half),
                    round_left,
                    round_right,
                    close=(round_left and round_right),
                )
                pen = QPen(_qcolor(row.outline), pen_w)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(stroke_path)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        else:
            painter.fillRect(cell_rect, bg_color)

        # ColorTagDelegate calls MacFileItemDelegate.paint with empty text to share row chrome.
        if isinstance(self, ColorTagDelegate):
            painter.restore()
            return

        content_rect = QRect(cell_rect)
        if col == _COL_NAME:
            # Reserve the same space on every name so batch marks never shift text.
            badge_x = content_rect.left() + 5
            badge_y = content_rect.center().y() - 6
            content_rect.adjust(MacFileItemDelegate.MARK_SLOT_WIDTH, 0, 0, 0)
            if row.show_mark:
                badge_fill = _qcolor(tokens.accent)
                badge_check = _qcolor(tokens.selection_text)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setBrush(badge_fill)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(QRectF(badge_x, badge_y, 12, 12), 3.5, 3.5)
                check_pen = QPen(badge_check, 1.5)
                check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(check_pen)
                check_path = QPainterPath()
                check_path.moveTo(badge_x + 3.0, badge_y + 6.2)
                check_path.lineTo(badge_x + 5.2, badge_y + 8.5)
                check_path.lineTo(badge_x + 9.2, badge_y + 3.8)
                painter.drawPath(check_path)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        src_model = source.model()
        icon: QIcon | None = None
        text = ""
        font = option.font
        alignment = _ALIGN_RIGHT if col == _COL_SIZE else _ALIGN_DEFAULT
        deco_size = option.decorationSize
        elide_mode = option.textElideMode

        if type(self) is MacFileItemDelegate and isinstance(src_model, FileSystemModel):
            entry = src_model.entry_at(source.row())
            if entry is not None:
                if col == _COL_NAME:
                    raw_icon = src_model._icon_for_row(entry)
                    if isinstance(raw_icon, QIcon):
                        icon = raw_icon
                if col != _COL_COLOR_TAG:
                    text = src_model._cell_text(entry, col)
            if col in (_COL_SIZE, _COL_MODIFIED):
                font = _with_tnum_font(font)
        else:
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            if not opt.icon.isNull():
                icon = opt.icon
            text = opt.text
            font = opt.font
            alignment = opt.displayAlignment
            if not (alignment & Qt.AlignmentFlag.AlignVertical_Mask):
                alignment |= Qt.AlignmentFlag.AlignVCenter
            if not (alignment & Qt.AlignmentFlag.AlignHorizontal_Mask):
                alignment |= Qt.AlignmentFlag.AlignLeft
            deco_size = opt.decorationSize
            elide_mode = opt.textElideMode

        if (
            icon is not None
            and not icon.isNull()
            and deco_size.isValid()
            and deco_size.width() > 0
            and deco_size.height() > 0
        ):
            icon_w = deco_size.width()
            icon_h = deco_size.height()
            icon_x = content_rect.left() + _ICON_PAD_LEFT
            icon_y = content_rect.top() + (content_rect.height() - icon_h) // 2
            icon_rect = QRect(icon_x, icon_y, icon_w, icon_h)
            if col == _COL_NAME and _is_entry_cut(index, source):
                prev_opacity = painter.opacity()
                painter.setOpacity(0.5)
                icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter)
                painter.setOpacity(prev_opacity)
            else:
                icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter)
            text_left = icon_x + icon_w + _ICON_TEXT_GAP
        else:
            text_left = content_rect.left() + _ITEM_PAD_X

        if text:
            text_right = content_rect.right() - _ITEM_PAD_X
            text_w = text_right - text_left + 1
            if text_w > 0:
                text_color = fg_color
                if col != _COL_NAME and not state.current and not state.marked:
                    text_color = _qcolor(tokens.secondary)
                painter.setFont(font)
                painter.setPen(text_color)
                if col == _COL_NAME and elide_mode == Qt.TextElideMode.ElideRight:
                    # Keep the extension and the end of long names visible (#450).
                    elide_mode = Qt.TextElideMode.ElideMiddle
                elif col == _COL_MODIFIED and painter.fontMetrics().horizontalAdvance(text) > text_w:
                    # Drop the seconds before the timestamp itself is cut (#450).
                    text = strip_seconds_text(text)
                if elide_mode != Qt.TextElideMode.ElideNone:
                    elide_key = (font.key(), col in (_COL_SIZE, _COL_MODIFIED), elide_mode, text_w, text)
                    display_text = _ELIDE_CACHE.get(elide_key)
                    if display_text is None:
                        display_text = painter.fontMetrics().elidedText(text, elide_mode, text_w)
                        if len(_ELIDE_CACHE) >= _ELIDE_CACHE_MAX:
                            _ELIDE_CACHE.clear()
                        _ELIDE_CACHE[elide_key] = display_text
                else:
                    display_text = text
                text_rect = QRect(text_left, content_rect.top(), text_w, content_rect.height())
                painter.drawText(text_rect, int(alignment) | _TEXT_SINGLE_LINE, display_text)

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
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        is_dark = False
        try:
            tm = ThemeManager._instance or ThemeManager.instance()
            if tm.is_dark():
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
                painter.setBrush(_qcolor("#0A84FF"))
                painter.setPen(_qcolor("#0071E3"))
                text_color = _qcolor("#FFFFFF")
            else:
                painter.setBrush(_qcolor("#DCEBFC"))
                painter.setPen(_qcolor("#B5D6FD"))
                text_color = _qcolor("#1D1D1F")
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
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        source = source_index(index)
        state = _row_state(option, index, source)
        tm = ThemeManager._instance
        if tm is None:
            tm = ThemeManager.instance()
        row = resolve_row_style(tm.tokens(), state)
        bg_color = _qcolor(row.background)
        fg_color = _qcolor(row.foreground)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = opt.rect.adjusted(2, 2, -2, -2)
        painter.setBrush(bg_color)
        painter.setPen(QPen(_qcolor(row.outline), 2) if row.outline else Qt.PenStyle.NoPen)
        painter.drawRoundedRect(card, 6, 6)
        opt.state &= ~(QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus | QStyle.StateFlag.State_MouseOver)
        opt.palette.setColor(QPalette.ColorGroup.All, QPalette.ColorRole.Text, fg_color)
        opt.backgroundBrush = QBrush(Qt.BrushStyle.NoBrush)
        _dim_cut_icon(opt, index, source)
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        if row.show_mark:
            badge = QRect(card.right() - 21, card.top() + 3, 18, 18)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fg_color)
            painter.drawEllipse(badge)
            painter.setPen(QPen(bg_color, 2))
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

        tm = ThemeManager._instance
        if tm is None:
            tm = ThemeManager.instance()
        if tm.get_theme() == "stylish":
            MacFileItemDelegate.paint(self, painter, option, index)
        else:
            super().paint(painter, option, index)

        tags = index.data(Qt.ItemDataRole.DisplayRole)
        if not tags or not isinstance(tags, list) or _resolve_tag_color is None:
            return

        # Filter to only color tags we know how to paint (resolves localized names e.g. 红色)
        color_dots: list[tuple[int, int, int]] = []
        for t in tags:
            rgb = _resolve_tag_color(t)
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
            painter.setBrush(QColor(rgb[0], rgb[1], rgb[2]))
            cx = start_x + i * self._DOT_SPACING + r
            painter.drawEllipse(cx - r, cy - r, d, d)

        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(self._COL_WIDTH, option.rect.height() if option.rect.height() > 0 else 22)
