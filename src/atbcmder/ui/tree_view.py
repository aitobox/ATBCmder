"""Finder sidebar-style directory tree view."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import (
    QAbstractItemModel,
    QEvent,
    QModelIndex,
    QObject,
    QRect,
    QRectF,
    QSize,
    Qt,
    QPoint,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QMenu,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
    QWidget,
)

from ..core.i18n import tr
from ..core.theme_manager import ThemeManager
from ..core.tree_model import DirTreeModel
from .theme_binding import bind_theme


class SidebarTreeDelegate(QStyledItemDelegate):
    """Draw Finder-inspired rounded capsule rows for the stylish directory sidebar."""

    CORNER_RADIUS = 6.0
    INSET_X = 6
    ICON_GAP = 6

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        if ThemeManager.instance().get_theme() == "stylish":
            size.setHeight(max(26, option.fontMetrics.height() + 8))
        return size

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
    ) -> None:
        tm = ThemeManager.instance()
        if tm.get_theme() != "stylish":
            super().paint(painter, option, index)
            return

        tokens = tm.tokens()
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        is_selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        view = opt.widget
        is_hovered = False
        if isinstance(view, DirTreeView):
            is_hovered = view._hovered_index.isValid() and view._hovered_index == index
        else:
            is_hovered = bool(opt.state & QStyle.StateFlag.State_MouseOver)

        focused = bool(view.hasFocus()) if view is not None else bool(opt.state & QStyle.StateFlag.State_HasFocus)
        window = view.window() if view is not None else None
        active_window = bool(window.isActiveWindow()) if (window is not None and window.isVisible()) else True

        fill_color: QColor | None = None
        text_color = QColor(tokens.text)
        weight = opt.font.weight()

        if is_selected:
            if focused and active_window:
                fill_color = QColor(tokens.file_current)
                text_color = QColor(tokens.file_current_text)
            else:
                fill_color = QColor(tokens.file_inactive)
                text_color = QColor(tokens.file_inactive_text)
            weight = QFont.Weight.DemiBold
        elif is_hovered:
            fill_color = QColor(tokens.chrome_hover)

        painter.save()
        if fill_color is not None and not isinstance(view, DirTreeView):
            pill_rect = QRectF(
                opt.rect.left() + self.INSET_X,
                opt.rect.top() + 1,
                max(0, opt.rect.width() - self.INSET_X * 2),
                max(0, opt.rect.height() - 2),
            )
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill_color)
            painter.drawRoundedRect(pill_rect, self.CORNER_RADIUS, self.CORNER_RADIUS)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        x = opt.rect.left() + 2
        if not opt.icon.isNull():
            icon_size = opt.decorationSize if opt.decorationSize.isValid() else QSize(16, 16)
            iw, ih = min(16, icon_size.width()), min(16, icon_size.height())
            iy = opt.rect.top() + (opt.rect.height() - ih) // 2
            opt.icon.paint(painter, QRect(x, iy, iw, ih), Qt.AlignmentFlag.AlignCenter)
            x += iw + self.ICON_GAP

        text_right = opt.rect.right() - self.INSET_X - 4
        text_w = text_right - x + 1
        if opt.text and text_w > 0:
            font = QFont(opt.font)
            font.setWeight(weight)
            painter.setFont(font)
            painter.setPen(text_color)
            display = painter.fontMetrics().elidedText(opt.text, Qt.TextElideMode.ElideMiddle, text_w)
            painter.drawText(
                QRect(x, opt.rect.top(), text_w, opt.rect.height()),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine),
                display,
            )
        painter.restore()


class DirTreeView(QTreeView):
    path_selected = Signal(str)

    def __init__(self, root_path: str = "/", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DirTreeSidebar")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        # UI & Header Configuration
        self.setSortingEnabled(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setUniformRowHeights(True)
        self.setIndentation(16)
        self.setIconSize(QSize(16, 16))
        self.setMouseTracking(True)
        self._hovered_index = QModelIndex()
        self.setItemDelegate(SidebarTreeDelegate(self))
        self.viewport().installEventFilter(self)

        header = self.header()
        header.setSectionsClickable(True)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

        self.tree_model = DirTreeModel(root_path=root_path, show_files=False, parent=self)
        self.tree_model.path_ready.connect(self.sync_to_path)
        self.setModel(self.tree_model)
        self.clicked.connect(self._on_clicked)

        bind_theme(self, self._apply_theme_style)

    def _apply_theme_style(self, _theme: str = "") -> None:
        tm = ThemeManager.instance()
        is_stylish = tm.get_theme() == "stylish"
        self.setHeaderHidden(is_stylish)
        self.setAnimated(is_stylish and not tm.appearance().reduce_motion)
        self.viewport().update()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.viewport():
            etype = event.type()
            if etype == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
                idx = self.indexAt(event.position().toPoint())
                if idx != self._hovered_index:
                    old_idx = self._hovered_index
                    self._hovered_index = idx
                    if old_idx.isValid():
                        self._update_row_band(old_idx)
                    if idx.isValid():
                        self._update_row_band(idx)
            elif etype == QEvent.Type.Leave and self._hovered_index.isValid():
                old_idx = self._hovered_index
                self._hovered_index = QModelIndex()
                self._update_row_band(old_idx)
        return super().eventFilter(watched, event)

    def _update_row_band(self, index: QModelIndex) -> None:
        rect = self.visualRect(index)
        if rect.isValid():
            self.viewport().update(QRect(0, rect.top(), self.viewport().width(), rect.height()))

    def drawRow(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        tm = ThemeManager.instance()
        if tm.get_theme() != "stylish":
            super().drawRow(painter, option, index)
            return

        # Paint the continuous sidebar pill first so the disclosure chevron sits inside it.
        tokens = tm.tokens()
        is_selected = self.selectionModel().isSelected(index) if self.selectionModel() else False
        is_hovered = self._hovered_index.isValid() and self._hovered_index == index
        focused = self.hasFocus()
        window = self.window()
        active_window = bool(window.isActiveWindow()) if (window is not None and window.isVisible()) else True

        fill_color: QColor | None = None
        if is_selected:
            fill_color = QColor(tokens.file_current if (focused and active_window) else tokens.file_inactive)
        elif is_hovered:
            fill_color = QColor(tokens.chrome_hover)

        painter.save()
        painter.fillRect(option.rect, QColor(tokens.sidebar))
        if fill_color is not None:
            pill = QRectF(
                option.rect.left() + SidebarTreeDelegate.INSET_X,
                option.rect.top() + 1,
                max(0, option.rect.width() - SidebarTreeDelegate.INSET_X * 2),
                max(0, option.rect.height() - 2),
            )
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill_color)
            painter.drawRoundedRect(pill, SidebarTreeDelegate.CORNER_RADIUS, SidebarTreeDelegate.CORNER_RADIUS)
        painter.restore()

        super().drawRow(painter, option, index)

    def drawBranches(self, painter: QPainter, rect: QRect, index: QModelIndex) -> None:
        tm = ThemeManager.instance()
        if tm.get_theme() != "stylish":
            super().drawBranches(painter, rect, index)
            return

        model = self.model()
        if model is None or not model.hasChildren(index):
            return

        tokens = tm.tokens()
        is_selected = self.selectionModel().isSelected(index) if self.selectionModel() else False
        focused = self.hasFocus()
        window = self.window()
        active_window = bool(window.isActiveWindow()) if (window is not None and window.isVisible()) else True

        if is_selected and focused and active_window:
            chevron_color = QColor(tokens.file_current_text)
        elif is_selected:
            chevron_color = QColor(tokens.file_inactive_text)
        else:
            chevron_color = QColor(tokens.secondary)

        cx = rect.right() - 9.0
        cy = rect.center().y() + 0.5
        arm = 3.2

        path = QPainterPath()
        if self.isExpanded(index):
            path.moveTo(cx - arm, cy - arm * 0.55)
            path.lineTo(cx, cy + arm * 0.6)
            path.lineTo(cx + arm, cy - arm * 0.55)
        else:
            path.moveTo(cx - arm * 0.55, cy - arm)
            path.lineTo(cx + arm * 0.6, cy)
            path.lineTo(cx - arm * 0.55, cy + arm)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(chevron_color, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.restore()

    def setModel(self, model: QAbstractItemModel | None) -> None:
        super().setModel(model)
        if model:
            self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            self.setColumnWidth(0, 250)  # Name (will stretch)
            self.setColumnWidth(1, 150)  # Date
            self.setColumnWidth(2, 100)  # Size
            self.setColumnWidth(3, 100)  # Type

            # Hide columns other than Name as requested
            self.setColumnHidden(1, True)
            self.setColumnHidden(2, True)
            self.setColumnHidden(3, True)

    def _create_context_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        act = QAction(tr("Show Files"), menu, checkable=True)
        act.setChecked(self.tree_model.show_files)
        act.triggered.connect(self._toggle_show_files)
        menu.addAction(act)
        return menu

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = self._create_context_menu()
        menu.exec(self.viewport().mapToGlobal(pos))

    def _toggle_show_files(self, checked: bool) -> None:
        root = self.tree_model.root_entry.path
        old_model = self.tree_model
        self.tree_model = DirTreeModel(root_path=root, show_files=checked, parent=self)
        self.tree_model.path_ready.connect(self.sync_to_path)
        self.setModel(self.tree_model)
        if old_model is not None:
            old_model.deleteLater()

    def _on_clicked(self, index: QModelIndex) -> None:
        if not index.isValid():
            return
        node = index.internalPointer()
        if node is not None and getattr(node, "entry", None) is not None:
            self.path_selected.emit(node.entry.path)

    def sync_to_path(self, path: str) -> None:
        idx = self.tree_model.index_from_path(path)
        if idx.isValid():
            self.setCurrentIndex(idx)
            self.scrollTo(idx)
