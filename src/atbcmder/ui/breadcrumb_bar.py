"""
MacBreadcrumbBar: Interactive Finder-style breadcrumb path bar for macOS Theme.
Subclasses QWidget, renders path segments separated by chevrons, supports segment clicks
and toggling to text editing mode.
"""
from __future__ import annotations

import os
from PySide6.QtCore import Qt, Signal, QFileInfo, QSize
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QStackedWidget, QLineEdit,
    QToolButton, QLabel, QFrame, QSizePolicy, QMenu,
    QWidgetAction, QListWidget, QListWidgetItem, QFileIconProvider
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


class BreadcrumbFolderMenu(QMenu):
    """Single-column scrollable popup menu for subdirectories with system folder icons."""
    path_selected = Signal(str)

    def __init__(self, full_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.full_path = full_path
        self._icon_provider = QFileIconProvider()
        
        self.setStyleSheet("""
            QMenu {
                background-color: #FFFFFF;
                border: 1px solid #D0D0D4;
                border-radius: 8px;
                padding: 4px;
            }
        """)
        
        self._list_widget = QListWidget(self)
        self._list_widget.setIconSize(QSize(16, 16))
        self._list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._list_widget.setStyleSheet("""
            QListWidget {
                border: none;
                background-color: transparent;
                outline: 0;
                font-size: 13px;
            }
            QListWidget::item {
                height: 24px;
                padding: 2px 6px;
                border-radius: 4px;
                color: #1A1A1A;
            }
            QListWidget::item:hover, QListWidget::item:selected {
                background-color: #007AFF;
                color: #FFFFFF;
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
        self._list_widget.itemClicked.connect(self._on_item_clicked)
        
        action = QWidgetAction(self)
        action.setDefaultWidget(self._list_widget)
        self.addAction(action)
        self.aboutToShow.connect(self._populate)

    def _populate(self) -> None:
        from atbcmder.core.i18n import tr

        self._list_widget.clear()
        subdirs: list[str] = []
        try:
            if os.path.exists(self.full_path) and os.path.isdir(self.full_path):
                with os.scandir(self.full_path) as it:
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=True):
                                if not entry.name.startswith("."):
                                    subdirs.append(entry.name)
                        except (PermissionError, OSError):
                            continue
            subdirs.sort(key=lambda s: s.lower())
        except (PermissionError, OSError):
            subdirs = []

        if subdirs:
            max_text_len = 0
            for name in subdirs:
                target_path = os.path.join(self.full_path, name)
                icon = self._icon_provider.icon(QFileInfo(target_path))
                item = QListWidgetItem(icon, f"  {name}")
                item.setData(Qt.ItemDataRole.UserRole, target_path)
                self._list_widget.addItem(item)
                if len(name) > max_text_len:
                    max_text_len = len(name)
            
            calc_w = max(200, min(max_text_len * 9 + 60, 420))
            calc_h = min(len(subdirs) * 26 + 8, 380)
            self._list_widget.setFixedSize(calc_w, calc_h)
        else:
            item = QListWidgetItem(tr("(No subfolders)"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._list_widget.addItem(item)
            self._list_widget.setFixedSize(160, 32)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        target = item.data(Qt.ItemDataRole.UserRole)
        if target:
            self.path_selected.emit(target)
            self.close()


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
            QToolButton::menu-indicator {
                image: none;
                width: 0px;
            }
        """)

        self._menu = BreadcrumbFolderMenu(self.full_path, self)
        self._menu.path_selected.connect(self.path_selected)
        self.setMenu(self._menu)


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
