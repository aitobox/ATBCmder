"""
MacBreadcrumbBar: Interactive Finder-style breadcrumb path bar for macOS Theme.
Subclasses QWidget, renders path segments separated by chevrons, supports segment clicks
and toggling to text editing mode.
"""
from __future__ import annotations

import os
from PySide6.QtCore import Qt, Signal, QFileInfo, QSize, QPoint, QEvent, QObject
from PySide6.QtGui import QKeyEvent, QMouseEvent, QIcon
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QStackedWidget, QLineEdit,
    QToolButton, QLabel, QFrame, QSizePolicy,
    QListWidget, QListWidgetItem, QFileIconProvider, QApplication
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
        self.setText(text)
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        
        weight = "600" if is_last else "normal"
        self.setStyleSheet(f"""
            QToolButton {{
                border: none;
                background: transparent;
                padding: 3px 6px;
                border-radius: 4px;
                font-size: 12px;
                font-weight: {weight};
                color: #1A1A1A;
            }}
            QToolButton:hover {{
                background: rgba(0, 0, 0, 0.08);
            }}
            QToolButton:pressed {{
                background: rgba(0, 0, 0, 0.16);
            }}
        """)


def _has_subdirectories(path: str) -> bool:
    """Check if a directory contains any accessible child subdirectories."""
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


class FolderPopupManager(QObject):
    """Global manager for cascading breadcrumb dropdown popups."""
    _instance: FolderPopupManager | None = None

    def __init__(self) -> None:
        super().__init__()
        self.active_popups: list[FolderDropdownPopup] = []
        app = QApplication.instance()
        if app:
            app.installEventFilter(self)

    @classmethod
    def instance(cls) -> FolderPopupManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def register_popup(self, popup: FolderDropdownPopup) -> None:
        if popup not in self.active_popups:
            self.active_popups.append(popup)

    def unregister_popup(self, popup: FolderDropdownPopup) -> None:
        if popup in self.active_popups:
            self.active_popups.remove(popup)

    def close_all(self) -> None:
        for p in list(self.active_popups):
            p.close()
        self.active_popups.clear()

    def close_children_of(self, popup: FolderDropdownPopup) -> None:
        if popup in self.active_popups:
            idx = self.active_popups.index(popup)
            for p in list(self.active_popups[idx + 1:]):
                p.close()
                if p in self.active_popups:
                    self.active_popups.remove(p)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress:
            pos = event.globalPosition().toPoint() if hasattr(event, "globalPosition") else event.globalPos()
            inside = any(p.isVisible() and p.geometry().contains(pos) for p in self.active_popups)
            if not inside and self.active_popups:
                self.close_all()
        return super().eventFilter(obj, event)


class FolderDropdownPopup(QFrame):
    """Custom single-column scrollable folder dropdown with direct item clicking and cascading chevron drill-down."""
    path_selected = Signal(str)

    def __init__(self, full_path: str, parent: QWidget | None = None, level: int = 0) -> None:
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.full_path = full_path
        self.level = level
        self._icon_provider = QFileIconProvider()
        FolderPopupManager.instance().register_popup(self)

        self.setStyleSheet("""
            FolderDropdownPopup {
                background-color: #FFFFFF;
                border: 1px solid #D0D0D4;
                border-radius: 8px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(0)

        self.list_widget = QListWidget(self)
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list_widget.setStyleSheet("""
            QListWidget {
                border: none;
                background: transparent;
                outline: 0;
            }
            QListWidget::item {
                border-radius: 4px;
                padding: 0;
            }
            QListWidget::item:hover {
                background-color: #F0F0F4;
            }
            QScrollBar:vertical {
                width: 6px;
                background: transparent;
                margin: 0;
            }
            QScrollBar::handle:vertical {
                background: rgba(0, 0, 0, 0.25);
                border-radius: 3px;
                min-height: 24px;
            }
            QScrollBar::handle:vertical:hover {
                background: rgba(0, 0, 0, 0.4);
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0;
            }
        """)
        layout.addWidget(self.list_widget)
        self._populate()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            FolderPopupManager.instance().close_all()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        FolderPopupManager.instance().unregister_popup(self)
        super().closeEvent(event)

    def _populate(self) -> None:
        from atbcmder.core.i18n import tr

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
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_widget.addItem(item)
            self.list_widget.setFixedSize(160, 32)
            self.adjustSize()
            return

        max_len = 0
        for name in subdirs:
            target = os.path.join(self.full_path, name)
            has_sub = _has_subdirectories(target)
            icon = self._icon_provider.icon(QFileInfo(target))

            row_w = QWidget(self.list_widget)
            row_w.setCursor(Qt.CursorShape.PointingHandCursor)
            r_lay = QHBoxLayout(row_w)
            r_lay.setContentsMargins(6, 2, 4, 2)
            r_lay.setSpacing(6)

            ico_lbl = QLabel(row_w)
            ico_lbl.setPixmap(icon.pixmap(16, 16))
            r_lay.addWidget(ico_lbl)

            name_lbl = QLabel(name, row_w)
            name_lbl.setStyleSheet("color: #1A1A1A; font-size: 13px;")
            r_lay.addWidget(name_lbl, 1)

            # Left click on row -> directly select path and navigate
            def make_click_handler(p: str):
                def handler(e: QMouseEvent) -> None:
                    if e.button() == Qt.MouseButton.LeftButton:
                        self.path_selected.emit(p)
                        FolderPopupManager.instance().close_all()
                        e.accept()
                return handler

            row_w.mousePressEvent = make_click_handler(target)

            if has_sub:
                chev = QToolButton(row_w)
                chev.setText("›")
                chev.setAutoRaise(True)
                chev.setCursor(Qt.CursorShape.PointingHandCursor)
                chev.setFixedSize(18, 20)
                chev.setStyleSheet("""
                    QToolButton {
                        border: none;
                        background: transparent;
                        color: #777777;
                        font-size: 13px;
                        font-weight: bold;
                        border-radius: 3px;
                    }
                    QToolButton:hover {
                        background: rgba(0, 122, 255, 0.15);
                        color: #007AFF;
                    }
                """)

                def make_expand_handler(p: str, rw: QWidget):
                    def on_exp() -> None:
                        FolderPopupManager.instance().close_children_of(self)
                        child_popup = FolderDropdownPopup(p, parent=self, level=self.level + 1)
                        child_popup.path_selected.connect(self.path_selected.emit)
                        g_pos = rw.mapToGlobal(QPoint(rw.width() + 4, 0))
                        child_popup.move(g_pos)
                        child_popup.show()
                    return on_exp

                chev.clicked.connect(make_expand_handler(target, row_w))
                r_lay.addWidget(chev)

            l_item = QListWidgetItem()
            l_item.setSizeHint(QSize(200, 26))
            self.list_widget.addItem(l_item)
            self.list_widget.setItemWidget(l_item, row_w)
            if len(name) > max_len:
                max_len = len(name)

        calc_w = max(220, min(max_len * 9 + 70, 440))
        calc_h = min(len(subdirs) * 26 + 10, 380)
        self.list_widget.setFixedSize(calc_w, calc_h)
        for i in range(self.list_widget.count()):
            self.list_widget.item(i).setSizeHint(QSize(calc_w - 8, 26))
        self.adjustSize()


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
        self.setFixedSize(16, 22)
        self.setStyleSheet("""
            QToolButton {
                border: none;
                background: transparent;
                color: rgba(100, 100, 100, 0.7);
                font-size: 13px;
                font-weight: bold;
                padding: 0px;
                margin: 0px 1px;
                border-radius: 3px;
            }
            QToolButton:hover {
                background: rgba(0, 0, 0, 0.1);
                color: #007AFF;
            }
            QToolButton:pressed {
                background: rgba(0, 0, 0, 0.2);
            }
        """)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        FolderPopupManager.instance().close_all()
        popup = FolderDropdownPopup(self.full_path, parent=self)
        popup.path_selected.connect(self.path_selected.emit)
        g_pos = self.mapToGlobal(QPoint(0, self.height() + 2))
        popup.move(g_pos)
        popup.show()


class BreadcrumbContainerWidget(QWidget):
    """Container widget for breadcrumbs."""
    double_clicked = Signal()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()
        super().mouseDoubleClickEvent(event)


class MacBreadcrumbBar(QWidget):
    """
    Finder-style interactive breadcrumb path bar for macOS design theme.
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

        self.setStyleSheet("""
            MacBreadcrumbBar {
                background: #F8F8FA;
                border: 1px solid #D0D0D4;
                border-radius: 5px;
                min-height: 26px;
                max-height: 28px;
            }
        """)

        self.set_path(initial_path)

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
