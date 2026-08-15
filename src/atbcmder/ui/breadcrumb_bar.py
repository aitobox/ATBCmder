"""Finder-style interactive breadcrumb path bar for ATBCmder."""
from __future__ import annotations

import os
from PySide6.QtCore import Qt, Signal, QFileInfo, QSize, QPoint, QTimer, QRect
from PySide6.QtGui import QKeyEvent, QMouseEvent, QPainter, QColor, QFontMetrics
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QStackedWidget, QLineEdit,
    QToolButton, QLabel, QFrame, QSizePolicy, QMenu,
    QFileIconProvider, QWidgetAction, QListWidget, QListWidgetItem,
    QStyledItemDelegate, QStyleOptionViewItem, QStyle
)


def _parse_path_segments(path: str) -> list[tuple[str, str]]:
    """
    Parse a directory path into (full_subpath, display_name) segments.
    For example: '/Users/test/Documents' -> [('/', '/'), ('/Users', 'Users'), ('/Users/test', 'test'), ('/Users/test/Documents', 'Documents')]
    """
    if not path:
        return [("/", "/")]
    
    clean_path = os.path.normpath(path)
    if clean_path == "/":
        return [("/", "/")]
    
    if clean_path.startswith("vfs://"):
        return [(clean_path, clean_path)]

    curr = clean_path
    subpaths = []
    while curr and curr != "/":
        name = os.path.basename(curr) or curr
        subpaths.append((curr, name))
        parent = os.path.dirname(curr)
        if parent == curr:
            break
        curr = parent

    subpaths.append(("/", "/"))
    subpaths.reverse()
    return subpaths


class BreadcrumbLineEdit(QLineEdit):
    """Line edit for direct path input inside MacBreadcrumbBar."""
    editing_cancelled = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.editing_cancelled.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.editing_cancelled.emit()


class SegmentButton(QToolButton):
    """Button representing a single segment in the path bar."""

    def __init__(self, text: str, full_path: str, is_last: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.full_path = full_path
        self.is_last = is_last
        self.setText(text)
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._update_style()

    def _update_style(self) -> None:
        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().get_theme() == "dark"
        except Exception:
            pass

        weight = "600" if self.is_last else "normal"
        text_color = "#F2F2F7" if is_dark else "#1A1A1A"
        hover_bg = "rgba(255, 255, 255, 0.12)" if is_dark else "rgba(0, 0, 0, 0.08)"
        pressed_bg = "rgba(255, 255, 255, 0.2)" if is_dark else "rgba(0, 0, 0, 0.16)"

        self.setStyleSheet(f"""
            QToolButton {{
                border: none;
                background: transparent;
                padding: 3px 6px;
                border-radius: 4px;
                font-size: 12px;
                font-weight: {weight};
                color: {text_color};
            }}
            QToolButton:hover {{
                background: {hover_bg};
            }}
            QToolButton:pressed {{
                background: {pressed_bg};
            }}
        """)


def _has_subdirectories(path: str) -> bool:
    """Fast check if a path contains visible subdirectories."""
    try:
        if os.path.exists(path) and os.path.isdir(path):
            with os.scandir(path) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=True) and not entry.name.startswith("."):
                            return True
                    except (PermissionError, OSError):
                        continue
    except (PermissionError, OSError):
        pass
    return False


class BreadcrumbFolderDelegate(QStyledItemDelegate):
    """Delegate for folder list items with icon, text, and cascade chevron."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().get_theme() == "dark"
        except Exception:
            pass

        is_hover = bool(opt.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected))
        if is_hover:
            accent = QColor("#0A84FF" if is_dark else "#007AFF")
            r = opt.rect.adjusted(2, 1, -2, -1)
            painter.setBrush(accent)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(r, 4, 4)
            text_color = QColor("#FFFFFF")
            arrow_color = QColor("#FFFFFF")
        else:
            text_color = QColor("#FFFFFF" if is_dark else "#1A1A1A")
            arrow_color = QColor("#8E8E93")

        # Draw icon
        icon = opt.icon
        if not icon.isNull():
            icon_rect = QRect(opt.rect.left() + 6, opt.rect.top() + (opt.rect.height() - 16) // 2, 16, 16)
            icon.paint(painter, icon_rect)

        # Draw text
        text_rect = QRect(opt.rect.left() + 26, opt.rect.top(), opt.rect.width() - 46, opt.rect.height())
        painter.setPen(text_color)
        fm = opt.fontMetrics
        elided = fm.elidedText(opt.text, Qt.TextElideMode.ElideRight, text_rect.width())
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)

        # Draw chevron if folder has subdirectories
        has_sub = index.data(Qt.ItemDataRole.UserRole + 1)
        if has_sub:
            chevron_rect = QRect(opt.rect.right() - 16, opt.rect.top(), 12, opt.rect.height())
            painter.setPen(arrow_color)
            font = painter.font()
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(chevron_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, "›")

        painter.restore()


class BreadcrumbFolderMenu(QMenu):
    """
    Finder-style hierarchical vertical popup menu for subdirectories.
    Renders as a single scrollable column with automatic cascading submenus.
    """
    path_selected = Signal(str)

    def __init__(self, full_path: str, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self.full_path = full_path
        self._icon_provider = QFileIconProvider()
        self._active_child_menu: BreadcrumbFolderMenu | None = None
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._on_hover_timeout)
        self._pending_item: QListWidgetItem | None = None

        self._list = QListWidget(self)
        self._list.setItemDelegate(BreadcrumbFolderDelegate(self._list))
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setUniformItemSizes(True)
        self._list.setFrameShape(QListWidget.Shape.NoFrame)
        self._list.setMouseTracking(True)
        self._list.itemClicked.connect(self._on_item_clicked)
        self._list.itemActivated.connect(self._on_item_clicked)
        self._list.itemEntered.connect(self._on_item_entered)

        self._action = QWidgetAction(self)
        self._action.setDefaultWidget(self._list)
        self.addAction(self._action)

        self.aboutToShow.connect(self._populate)
        self.aboutToHide.connect(self._on_about_to_hide)
        self._update_style()

    def _update_style(self) -> None:
        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().get_theme() == "dark"
        except Exception:
            pass

        if is_dark:
            self.setStyleSheet("""
                QMenu {
                    background-color: #2C2C2E;
                    border: 1px solid #3A3A3C;
                    border-radius: 8px;
                    padding: 3px;
                }
                QListWidget {
                    background: transparent;
                    border: none;
                    outline: none;
                    font-size: 13px;
                    color: #FFFFFF;
                }
                QScrollBar:vertical {
                    background: transparent;
                    width: 7px;
                    margin: 2px 0;
                }
                QScrollBar::handle:vertical {
                    background: rgba(255, 255, 255, 0.25);
                    border-radius: 3px;
                    min-height: 20px;
                }
            """)
        else:
            self.setStyleSheet("""
                QMenu {
                    background-color: #FFFFFF;
                    border: 1px solid #D0D0D4;
                    border-radius: 8px;
                    padding: 3px;
                }
                QListWidget {
                    background: transparent;
                    border: none;
                    outline: none;
                    font-size: 13px;
                    color: #1A1A1A;
                }
                QScrollBar:vertical {
                    background: transparent;
                    width: 7px;
                    margin: 2px 0;
                }
                QScrollBar::handle:vertical {
                    background: rgba(0, 0, 0, 0.25);
                    border-radius: 3px;
                    min-height: 20px;
                }
            """)

    def _populate(self) -> None:
        from atbcmder.core.i18n import tr

        self._list.clear()
        subdirs: list[str] = []
        try:
            if os.path.exists(self.full_path) and os.path.isdir(self.full_path):
                with os.scandir(self.full_path) as it:
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=True) and not entry.name.startswith("."):
                                subdirs.append(entry.name)
                        except (PermissionError, OSError):
                            continue
            subdirs.sort(key=lambda s: s.lower())
        except (PermissionError, OSError):
            subdirs = []

        if not subdirs:
            item = QListWidgetItem(tr("(No subfolders)"))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self._list.addItem(item)
            self._list.setFixedSize(180, 36)
            return

        font_metrics = self._list.fontMetrics()
        max_text_width = 180
        for name in subdirs:
            target_path = os.path.join(self.full_path, name)
            icon = self._icon_provider.icon(QFileInfo(target_path))
            has_children = _has_subdirectories(target_path)
            item = QListWidgetItem(icon, name)
            item.setData(Qt.ItemDataRole.UserRole, target_path)
            item.setData(Qt.ItemDataRole.UserRole + 1, has_children)
            self._list.addItem(item)
            text_w = font_metrics.horizontalAdvance(name) + (50 if has_children else 36)
            if text_w > max_text_width:
                max_text_width = text_w

        calc_width = min(360, max(220, max_text_width + 24))
        calc_height = min(380, max(60, len(subdirs) * 26 + 10))
        self._list.setFixedSize(calc_width, calc_height)

    def _on_item_entered(self, item: QListWidgetItem) -> None:
        self._pending_item = item
        self._hover_timer.start(120)

    def _on_hover_timeout(self) -> None:
        if not self._pending_item:
            return
        has_children = self._pending_item.data(Qt.ItemDataRole.UserRole + 1)
        target_path = self._pending_item.data(Qt.ItemDataRole.UserRole)

        if self._active_child_menu:
            if self._active_child_menu.full_path == target_path:
                return
            self._active_child_menu.close()
            self._active_child_menu = None

        if has_children and target_path:
            child_menu = BreadcrumbFolderMenu(target_path, parent=self)
            child_menu.path_selected.connect(self._forward_path_selected)
            rect = self._list.visualItemRect(self._pending_item)
            global_pos = self._list.mapToGlobal(rect.topRight())
            child_menu.popup(QPoint(global_pos.x() + 2, global_pos.y() - 4))
            self._active_child_menu = child_menu

    def _on_about_to_hide(self) -> None:
        self._hover_timer.stop()
        if self._active_child_menu:
            self._active_child_menu.close()
            self._active_child_menu = None

    def _forward_path_selected(self, target: str) -> None:
        self.path_selected.emit(target)
        self.close()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        target = item.data(Qt.ItemDataRole.UserRole)
        if target:
            self._forward_path_selected(target)


class ChevronButton(QToolButton):
    """Interactive chevron button that pops up directory children menu."""
    path_selected = Signal(str)

    def __init__(self, full_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.full_path = full_path
        self.setText("›")
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setFixedSize(16, 22)
        self._update_style()

        self._menu = BreadcrumbFolderMenu(self.full_path, parent=self)
        self._menu.path_selected.connect(self.path_selected)
        self.setMenu(self._menu)

    def _update_style(self) -> None:
        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().get_theme() == "dark"
        except Exception:
            pass

        text_color = "rgba(255, 255, 255, 0.6)" if is_dark else "rgba(100, 100, 100, 0.7)"
        hover_color = "#0A84FF" if is_dark else "#007AFF"
        hover_bg = "rgba(255, 255, 255, 0.12)" if is_dark else "rgba(0, 0, 0, 0.1)"
        pressed_bg = "rgba(255, 255, 255, 0.2)" if is_dark else "rgba(0, 0, 0, 0.2)"

        self.setStyleSheet(f"""
            QToolButton {{
                border: none;
                background: transparent;
                color: {text_color};
                font-size: 13px;
                font-weight: bold;
                padding: 0px;
                margin: 0px 1px;
                border-radius: 3px;
            }}
            QToolButton:hover {{
                background: {hover_bg};
                color: {hover_color};
            }}
            QToolButton:pressed {{
                background: {pressed_bg};
            }}
            QToolButton::menu-indicator {{
                image: none;
                width: 0px;
            }}
        """)


class BreadcrumbContainerWidget(QWidget):
    """Container widget for breadcrumbs."""
    double_clicked = Signal()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()
        super().mouseDoubleClickEvent(event)


class MacBreadcrumbBar(QWidget):
    """
    Finder-style interactive breadcrumb path bar for ATBCmder.
    Emits `path_selected` when a segment is clicked, a subdirectory is selected from chevron menu,
    or a new path is entered in edit mode.
    """
    path_selected = Signal(str)

    def __init__(self, initial_path: str = "/", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_path = initial_path
        self._segments: list[tuple[str, str]] = []

        # Outer layout
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(0)

        self._stack = QStackedWidget(self)
        layout.addWidget(self._stack)

        # 1. Segment view container
        self._container = BreadcrumbContainerWidget(self)
        self._segment_layout = QHBoxLayout(self._container)
        self._segment_layout.setContentsMargins(2, 0, 2, 0)
        self._segment_layout.setSpacing(1)
        self._container.double_clicked.connect(self.enable_edit_mode)

        # 2. Line edit for text mode
        self._line_edit = BreadcrumbLineEdit(self)
        self._line_edit.setStyleSheet("""
            QLineEdit {
                border: 1px solid #3498DB;
                border-radius: 4px;
                padding: 2px 6px;
                font-size: 12px;
                background: palette(base);
            }
        """)
        self._line_edit.returnPressed.connect(self._on_line_edit_return)
        self._line_edit.editing_cancelled.connect(self.disable_edit_mode)

        self._stack.addWidget(self._container)
        self._stack.addWidget(self._line_edit)

        try:
            from ..core.theme_manager import ThemeManager
            ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        except Exception:
            pass

        self._update_style()
        self.set_path(initial_path)

    def _on_theme_changed(self, theme: str) -> None:
        self._update_style()
        self._rebuild_segments()

    def _update_style(self) -> None:
        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().get_theme() == "dark"
        except Exception:
            pass

        bg_color = "#2C2C2E" if is_dark else "#F8F8FA"
        border_color = "#3A3A3C" if is_dark else "#D0D0D4"

        self.setStyleSheet(f"""
            MacBreadcrumbBar {{
                background: {bg_color};
                border: 1px solid {border_color};
                border-radius: 5px;
                min-height: 26px;
                max-height: 28px;
            }}
        """)

    @property
    def current_path(self) -> str:
        return self._current_path

    def segment_count(self) -> int:
        return len(self._segments)

    def set_path(self, path: str) -> None:
        self._current_path = path or "/"
        self._segments = _parse_path_segments(self._current_path)
        self._rebuild_segments()
        if self._stack.currentWidget() == self._line_edit:
            self.disable_edit_mode()

    def _rebuild_segments(self) -> None:
        # Clear existing items in segment layout
        while self._segment_layout.count() > 0:
            item = self._segment_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        total = len(self._segments)
        for idx, (full_path, name) in enumerate(self._segments):
            is_last = (idx == total - 1)
            btn = SegmentButton(name, full_path, is_last, self._container)
            btn.clicked.connect(lambda checked=False, p=full_path: self.path_selected.emit(p))
            self._segment_layout.addWidget(btn)

            chevron_btn = ChevronButton(full_path, self._container)
            chevron_btn.path_selected.connect(self.path_selected)
            self._segment_layout.addWidget(chevron_btn)

        self._segment_layout.addStretch()

    def enable_edit_mode(self) -> None:
        self._line_edit.setText(self._current_path)
        self._stack.setCurrentWidget(self._line_edit)
        self._line_edit.selectAll()
        self._line_edit.setFocus()

    def disable_edit_mode(self) -> None:
        self._stack.setCurrentWidget(self._container)

    def _on_line_edit_return(self) -> None:
        new_path = self._line_edit.text().strip()
        self.disable_edit_mode()
        if new_path:
            self.path_selected.emit(new_path)
