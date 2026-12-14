"""Finder-style interactive breadcrumb path bar for ATBCmder."""
from __future__ import annotations

import os
import sys
import logging
import subprocess
from PySide6.QtCore import Qt, Signal, QEvent, QFileInfo, QSize, QPoint, QTimer, QRect, QProcess
from PySide6.QtGui import (
    QKeyEvent, QMouseEvent, QContextMenuEvent, QAction, QPainter, QColor,
    QFontMetrics, QFont, QResizeEvent, QIcon
)
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QStackedWidget, QLineEdit,
    QToolButton, QAbstractButton, QFrame, QSizePolicy, QMenu,
    QFileIconProvider, QListWidget, QListWidgetItem,
    QStyledItemDelegate, QStyleOptionViewItem, QStyle, QApplication, QVBoxLayout,
    QScrollArea
)

from shiboken6 import isValid as shiboken_is_valid

from atbcmder.core.background_call import BackgroundCall
from atbcmder.ui.rich_tooltip import attach_rich_tooltip, update_rich_tooltip
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.theme_binding import accent_fill, accent_text

logger = logging.getLogger(__name__)


def _style_path_button(button: QToolButton, *, current: bool = False) -> bool:
    from ..core.theme_manager import ThemeManager
    from ..core.config import Config
    from .typography import font_for
    manager = ThemeManager.instance()
    if manager.get_theme() != "stylish":
        return False
    t = manager.tokens()
    font = font_for("control", Config().get("ui", "font_size", default=14))
    button.setFont(font)
    button.setMinimumHeight(max(28, QFontMetrics(font).height() + 8))
    button.setStyleSheet(f"""
        QToolButton {{ background: transparent; color: {t.text if current else t.secondary}; border: 1px solid transparent;
                       border-radius: 4px; padding: 2px 5px; font-weight: {600 if current else 400}; }}
        QToolButton:hover {{ background: {t.hover}; }}
        QToolButton:pressed {{ background: {t.inactive}; }}
        QToolButton:focus {{ border-color: {t.focus}; }}
    """)
    return True


class DriveButton(QToolButton):
    """Button representing a mounted volume or drive shortcut."""

    def __init__(self, drive_name: str = "", path: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.drive_name = drive_name
        self.drive_path = path
        if drive_name:
            self.setText(drive_name)
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        attach_rich_tooltip(self, "drive_button")

    def retranslate_ui(self) -> None:
        update_rich_tooltip(self, "drive_button")


def _parse_path_segments(path: str) -> list[tuple[str, str]]:
    """
    Parse a directory path into (full_subpath, display_name) segments.
    For example: '/Users/test/Documents' -> [('/', '/'), ('/Users', 'Users'), ('/Users/test', 'test'), ('/Users/test/Documents', 'Documents')]
    """
    if not path:
        return [("/", "/")]

    if path.startswith("vfs://") or path.startswith("search://"):
        return [(path, path)]

    import ntpath
    path_module = ntpath if (len(path) >= 2 and path[1] == ":" and path[0].isalpha()) else os.path

    clean_path = path_module.normpath(path)
    if clean_path in ("/", "\\", ""):
        return [(clean_path or "/", clean_path or "/")]

    curr = clean_path
    subpaths = []
    while curr:
        parent = path_module.dirname(curr)
        if parent == curr or not parent:
            name = curr
            subpaths.append((curr, name))
            break
        name = path_module.basename(curr) or curr
        subpaths.append((curr, name))
        curr = parent

    subpaths.reverse()
    return subpaths


def _start_detached(program: str, args: list[str]) -> None:
    """Launch a helper without blocking the UI thread; raise if it could not start."""
    started, _pid = QProcess.startDetached(program, args)
    if not started:
        raise OSError(f"could not start {program}")


def _open_terminal(path: str) -> None:
    """Launch system terminal at specified directory."""
    if not os.path.exists(path):
        return
    try:
        if sys.platform == "darwin":
            _start_detached("open", ["-a", "Terminal", path])
        elif sys.platform == "win32":
            subprocess.Popen(["cmd.exe"], cwd=path, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        else:
            term = os.environ.get("TERMINAL") or "x-terminal-emulator"
            subprocess.Popen([term], cwd=path)
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to open terminal at {path}: {e}")


def _reveal_in_finder(path: str) -> None:
    """Reveal the specified path in system file manager."""
    if not os.path.exists(path):
        return
    try:
        if sys.platform == "darwin":
            _start_detached("open", ["-R", path])
        elif sys.platform == "win32":
            _start_detached("explorer", [f"/select,{os.path.normpath(path)}"])
        else:
            from atbcmder.platform.file_manager import reveal_path_in_file_manager
            reveal_path_in_file_manager(path)
    except Exception as e:
        logging.getLogger(__name__).error(f"Failed to reveal {path} in file manager: {e}")


class BreadcrumbLineEdit(QLineEdit):
    """Line edit for direct path input inside MacBreadcrumbBar."""
    editing_cancelled = Signal()
    escape_pressed = Signal()
    buddy_focus_out = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._toggle_buddy: QWidget | None = None

    def set_toggle_buddy(self, widget: QWidget | None) -> None:
        """Associate the header toggle button so clicking it doesn't cancel-and-reopen."""
        self._toggle_buddy = widget

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.escape_pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if event.reason() in (
            Qt.FocusReason.PopupFocusReason,
            Qt.FocusReason.ActiveWindowFocusReason,
        ):
            return
        buddy = self._toggle_buddy
        if buddy is not None and (
            QApplication.focusWidget() is buddy
            or (hasattr(buddy, "isDown") and buddy.isDown())
        ):
            self.buddy_focus_out.emit()
        self.editing_cancelled.emit()


class SegmentButton(QToolButton):
    """Button representing a single segment in the path bar."""
    open_in_new_tab_requested = Signal(str)

    def __init__(self, text: str, full_path: str, is_last: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.full_path = full_path
        self.is_last = is_last
        self.raw_text = text
        self.setText(text)
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(full_path)
        self._update_style()
        attach_rich_tooltip(self, "breadcrumb_seg")
        self.setAccessibleName(full_path)
        self.setAccessibleDescription(full_path)

    def retranslate_ui(self) -> None:
        update_rich_tooltip(self, "breadcrumb_seg")

    def set_display_text(self, display_text: str) -> None:
        self.setText(display_text)
        if display_text != self.raw_text:
            self.setToolTip(f"{self.raw_text}\n{self.full_path}")
        else:
            self.setToolTip(self.full_path)

    def create_context_menu(self) -> QMenu:
        """Create the right-click context menu for this path segment."""
        from atbcmder.core.i18n import tr
        menu = QMenu(self)
        menu.setObjectName("SegmentContextMenu")

        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().is_dark()
        except Exception as exc:  # cosmetic: fall back to the light palette
            logger.debug("ThemeManager dark check failed: %s", exc)

        if is_dark:
            menu.setStyleSheet(f"""
                QMenu#SegmentContextMenu {{
                    background-color: #2C2C2E;
                    border: 1px solid #3A3A3C;
                    border-radius: 8px;
                    padding: 4px;
                }}
                QMenu#SegmentContextMenu::item {{
                    padding: 5px 24px 5px 8px;
                    border-radius: 4px;
                    color: #FFFFFF;
                    font-size: {font_px('body')}px;
                }}
                QMenu#SegmentContextMenu::item:selected {{
                    background-color: {accent_fill()};
                    color: #FFFFFF;
                }}
                QMenu#SegmentContextMenu::separator {{
                    height: 1px;
                    background: #3A3A3C;
                    margin: 4px 6px;
                }}
            """)
        else:
            menu.setStyleSheet(f"""
                QMenu#SegmentContextMenu {{
                    background-color: #FFFFFF;
                    border: 1px solid #D0D0D4;
                    border-radius: 8px;
                    padding: 4px;
                }}
                QMenu#SegmentContextMenu::item {{
                    padding: 5px 24px 5px 8px;
                    border-radius: 4px;
                    color: #1A1A1A;
                    font-size: {font_px('body')}px;
                }}
                QMenu#SegmentContextMenu::item:selected {{
                    background-color: {accent_fill()};
                    color: #FFFFFF;
                }}
                QMenu#SegmentContextMenu::separator {{
                    height: 1px;
                    background: #E5E5EA;
                    margin: 4px 6px;
                }}
            """)

        # 1. Copy Path
        act_copy = QAction(tr("Copy Path"), menu)
        act_copy.triggered.connect(lambda checked=False: QApplication.clipboard().setText(self.full_path))
        menu.addAction(act_copy)

        # 2. Open in New Tab
        act_new_tab = QAction(tr("Open in New Tab"), menu)
        act_new_tab.triggered.connect(lambda checked=False: self.open_in_new_tab_requested.emit(self.full_path))
        menu.addAction(act_new_tab)

        menu.addSeparator()

        # 3. Open in Terminal
        act_terminal = QAction(tr("Open in Terminal"), menu)
        act_terminal.triggered.connect(lambda checked=False: _open_terminal(self.full_path))
        menu.addAction(act_terminal)

        # 4. Reveal in Finder ("Show in File Manager" on Linux)
        from atbcmder.platform.file_manager import reveal_in_file_manager_label
        act_reveal = QAction(reveal_in_file_manager_label(), menu)
        act_reveal.triggered.connect(lambda checked=False: _reveal_in_finder(self.full_path))
        menu.addAction(act_reveal)

        return menu

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.create_context_menu()
        menu.exec(event.globalPos())
        event.accept()

    def _update_style(self) -> None:
        if _style_path_button(self, current=getattr(self, "is_last", False)):
            return
        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().is_dark()
        except Exception as exc:  # cosmetic: fall back to the light palette
            logger.debug("ThemeManager dark check failed: %s", exc)

        weight = "600" if self.is_last else "normal"
        if is_dark:
            text_color = "#F5F7FA" if self.is_last else "#98989D"
            hover_bg = "rgba(255, 255, 255, 0.10)"
            pressed_bg = "rgba(255, 255, 255, 0.18)"
        else:
            text_color = "#1D1D1F" if self.is_last else "#6E6E73"
            hover_bg = "rgba(0, 0, 0, 0.05)"
            pressed_bg = "rgba(0, 0, 0, 0.10)"

        self.setStyleSheet(f"""
            QToolButton {{
                border: none;
                background: transparent;
                padding: 3px 6px;
                border-radius: 4px;
                font-size: 12.5px;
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
                    except (PermissionError, OSError):  # unreadable entry is left out of the subfolder menu
                        continue
    except (PermissionError, OSError):  # unreadable directory: the subfolder menu is empty
        pass
    return False


# Max time the popup waits synchronously for a folder scan before showing a
# "Loading…" placeholder and finishing the scan in the background.
_SCAN_GRACE_MS = 150


def _scan_subfolders(path: str) -> list[tuple[str, bool]]:
    """Return sorted ``(name, has_subfolders)`` pairs for visible subfolders of *path*.

    Runs on a background thread (see :class:`BackgroundCall`): it performs one
    ``scandir`` per child, which can block for seconds on network mounts.
    """
    names: list[str] = []
    try:
        if os.path.isdir(path):
            with os.scandir(path) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=True) and not entry.name.startswith("."):
                            names.append(entry.name)
                    except OSError:  # unreadable entry is left out of the subfolder menu
                        continue
    except OSError:  # unreadable directory: the subfolder menu is empty
        return []
    names.sort(key=lambda s: s.lower())
    return [(name, _has_subdirectories(os.path.join(path, name))) for name in names]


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
            is_dark = ThemeManager.instance().is_dark()
        except Exception as exc:  # cosmetic: fall back to the light palette
            logger.debug("ThemeManager dark check failed: %s", exc)

        is_hover = bool(opt.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected))
        if is_hover:
            accent = QColor(accent_text())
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


class BreadcrumbFolderMenu(QFrame):
    """
    Finder-style hierarchical vertical popup menu for subdirectories.
    Renders clean single-column lists with unified multi-column cascade container.
    Features screen-boundary collision detection with shift-left and auto-scroll viewport.
    """
    path_selected = Signal(str)

    def __init__(self, root_path: str, title: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.root_path = root_path
        self.full_path = root_path
        self._icon_provider = QFileIconProvider()
        self._cached_folder_icon: QIcon | None = None
        # In-flight background scans (kept alive until they report back).
        self._pending_scans: set[BackgroundCall] = set()
        # Each column entry: (list_widget, path, wrapper_widget, top_offset)
        self._columns: list[tuple[QListWidget, str, QWidget, int]] = []
        self._origin_pos: QPoint | None = None
        self._origin_x: int = 0
        self._origin_y: int = 0

        # Outer layout for the drop shadow / translucent padding
        self._outer_layout = QHBoxLayout(self)
        self._outer_layout.setContentsMargins(0, 0, 0, 0)
        self._outer_layout.setSpacing(0)

        # Scroll area for multi-column horizontal scrolling
        self._scroll_area = QScrollArea(self)
        self._scroll_area.setObjectName("CascadeScrollArea")
        self._scroll_area.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        # Inner container for the actual background and border
        self._container = QFrame(self._scroll_area)
        self._container.setObjectName("CascadeContainer")

        self._layout = QHBoxLayout(self._container)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(space("xxs"))
        self._layout.setSizeConstraint(QHBoxLayout.SizeConstraint.SetFixedSize)

        self._scroll_area.setWidget(self._container)
        self._outer_layout.addWidget(self._scroll_area)

        self._update_style()

    def set_origin_pos(self, pos: QPoint) -> None:
        """Record the initial popup anchor position."""
        self._origin_pos = pos
        self._origin_x = pos.x()
        self._origin_y = pos.y()

    def showEvent(self, event) -> None:
        if self._origin_pos is None:
            self._origin_pos = self.pos()
            self._origin_x = self.x()
            self._origin_y = self.y()
        self._populate()
        super().showEvent(event)

    def _update_style(self) -> None:
        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().is_dark()
        except Exception as exc:  # cosmetic: fall back to the light palette
            logger.debug("ThemeManager dark check failed: %s", exc)

        if is_dark:
            self._scroll_area.setStyleSheet("""
                QScrollArea#CascadeScrollArea {
                    background: transparent;
                    border: none;
                }
                QScrollArea#CascadeScrollArea > QWidget > QWidget {
                    background: transparent;
                }
                QScrollBar:horizontal {
                    background: transparent;
                    height: 7px;
                    margin: 0 2px 2px 2px;
                }
                QScrollBar::handle:horizontal {
                    background: rgba(255, 255, 255, 0.25);
                    border-radius: 3px;
                    min-width: 20px;
                }
            """)
            self._container.setStyleSheet(f"""
                QFrame#CascadeContainer {{
                    background: transparent;
                }}
                QListWidget {{
                    background-color: #2C2C2E;
                    border: 1px solid #3A3A3C;
                    border-radius: 8px;
                    outline: none;
                    font-size: {font_px('body')}px;
                    color: #FFFFFF;
                }}
                QScrollBar:vertical {{
                    background: transparent;
                    width: 7px;
                    margin: 2px 0;
                }}
                QScrollBar::handle:vertical {{
                    background: rgba(255, 255, 255, 0.25);
                    border-radius: 3px;
                    min-height: 20px;
                }}
            """)
        else:
            self._scroll_area.setStyleSheet("""
                QScrollArea#CascadeScrollArea {
                    background: transparent;
                    border: none;
                }
                QScrollArea#CascadeScrollArea > QWidget > QWidget {
                    background: transparent;
                }
                QScrollBar:horizontal {
                    background: transparent;
                    height: 7px;
                    margin: 0 2px 2px 2px;
                }
                QScrollBar::handle:horizontal {
                    background: rgba(0, 0, 0, 0.25);
                    border-radius: 3px;
                    min-width: 20px;
                }
            """)
            self._container.setStyleSheet(f"""
                QFrame#CascadeContainer {{
                    background: transparent;
                }}
                QListWidget {{
                    background-color: #FFFFFF;
                    border: 1px solid #D0D0D4;
                    border-radius: 8px;
                    outline: none;
                    font-size: {font_px('body')}px;
                    color: #1A1A1A;
                }}
                QScrollBar:vertical {{
                    background: transparent;
                    width: 7px;
                    margin: 2px 0;
                }}
                QScrollBar::handle:vertical {{
                    background: rgba(0, 0, 0, 0.25);
                    border-radius: 3px;
                    min-height: 20px;
                }}
            """)

    def _populate(self) -> None:
        while self._columns:
            _, _, wrapper, _ = self._columns.pop()
            self._layout.removeWidget(wrapper)
            wrapper.setParent(None)
            wrapper.deleteLater()
        self._add_column(self.root_path, top_offset=0)

    def _scroll_to_end(self) -> None:
        hbar = self._scroll_area.horizontalScrollBar()
        if hbar:
            hbar.setValue(hbar.maximum())

    def _adjust_geometry_and_scroll(self) -> None:
        if not self._columns:
            return

        screen = self.screen() or QApplication.primaryScreen()
        if screen:
            avail_geom = screen.availableGeometry()
        else:
            avail_geom = QRect(0, 0, 1920, 1080)

        total_columns_width = sum(col[0].width() for col in self._columns) + 2 * max(0, len(self._columns) - 1)
        max_col_h = max((col[0].height() + col[3]) for col in self._columns) if self._columns else 100

        screen_padding = 12
        avail_w = max(200, avail_geom.width() - 2 * screen_padding)
        avail_left = avail_geom.left() + screen_padding
        avail_right = avail_geom.right() - screen_padding

        origin_x = self._origin_x if self._origin_x != 0 else self.x()
        if origin_x < avail_left:
            origin_x = avail_left
        elif origin_x > avail_right - 100:
            origin_x = max(avail_left, avail_right - 100)

        right_edge = origin_x + total_columns_width
        is_scrolling = False

        if right_edge <= avail_right:
            new_x = origin_x
            actual_w = total_columns_width
        elif total_columns_width <= avail_w:
            overflow = right_edge - avail_right
            new_x = max(avail_left, origin_x - overflow)
            actual_w = total_columns_width
        else:
            new_x = avail_left
            actual_w = avail_w
            is_scrolling = True

        extra_h = 10 if is_scrolling else 0
        target_h = min(max_col_h + extra_h, avail_geom.height() - 20)

        origin_y = self._origin_y if hasattr(self, "_origin_y") and self._origin_y != 0 else self.y()
        if origin_y + target_h > avail_geom.bottom() - 10:
            new_y = max(avail_geom.top() + 10, avail_geom.bottom() - 10 - target_h)
        else:
            new_y = max(avail_geom.top() + 10, origin_y)

        self._container.setFixedSize(total_columns_width, max_col_h)
        self.setFixedSize(actual_w, target_h)
        self.move(new_x, new_y)

        if is_scrolling:
            QTimer.singleShot(0, self._scroll_to_end)

    def _add_column(self, path: str, top_offset: int = 0) -> QListWidget:
        wrapper = QWidget(self._container)
        wrapper_layout = QVBoxLayout(wrapper)
        wrapper_layout.setContentsMargins(0, top_offset, 0, 0)
        wrapper_layout.setSpacing(0)

        list_widget = QListWidget(wrapper)
        list_widget.setItemDelegate(BreadcrumbFolderDelegate(list_widget))
        list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        list_widget.setUniformItemSizes(True)
        list_widget.setFrameShape(QListWidget.Shape.NoFrame)
        list_widget.setMouseTracking(True)

        col_idx = len(self._columns)
        list_widget.itemClicked.connect(self._on_item_clicked)
        list_widget.itemEntered.connect(lambda item, idx=col_idx: self._on_item_entered(item, idx))
        wrapper_layout.addWidget(list_widget)
        self._layout.addWidget(wrapper, 0, Qt.AlignmentFlag.AlignTop)
        self._columns.append((list_widget, path, wrapper, top_offset))

        # Scan off the GUI thread: a stalled network mount must not freeze the
        # popup.  Fast local scans still complete within the grace period and
        # are filled synchronously (no placeholder flicker).
        call = BackgroundCall(lambda p=path: _scan_subfolders(p))
        call.finished.connect(lambda entries, lw=list_widget, c=call: self._on_scan_finished(c, lw, entries))
        done, entries = call.start(_SCAN_GRACE_MS)
        if done:
            self._fill_column(list_widget, entries or [])
        else:
            self._pending_scans.add(call)
            self._fill_column(list_widget, None)
        return list_widget

    def _on_scan_finished(self, call: BackgroundCall, list_widget: QListWidget, entries: object) -> None:
        self._pending_scans.discard(call)
        if not shiboken_is_valid(self):
            return  # popup destroyed while the scan was blocked
        # The column may have been closed (hover moved on) while scanning.
        if not any(col[0] is list_widget for col in self._columns):
            return
        self._fill_column(list_widget, entries if isinstance(entries, list) else [])

    def _folder_icon(self) -> QIcon:
        if self._cached_folder_icon is None:
            from ..core.fs_icons import system_icon
            self._cached_folder_icon = system_icon(True)
        return self._cached_folder_icon

    def _fill_column(self, list_widget: QListWidget, entries: list[tuple[str, bool]] | None) -> None:
        """Populate *list_widget*; ``entries is None`` shows the loading placeholder."""
        from atbcmder.core.i18n import tr

        col_pos = next((i for i, col in enumerate(self._columns) if col[0] is list_widget), -1)
        if col_pos < 0:
            return
        _, path, wrapper, top_offset = self._columns[col_pos]
        list_widget.clear()

        if entries is None or not entries:
            item = QListWidgetItem(tr("Loading…") if entries is None else tr("(No subfolders)"))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            list_widget.addItem(item)
            calc_width = 180
            calc_height = 36
        else:
            font_metrics = list_widget.fontMetrics()
            max_text_width = 180
            icon = self._folder_icon()
            for name, has_children in entries:
                item = QListWidgetItem(icon, name)
                item.setData(Qt.ItemDataRole.UserRole, os.path.join(path, name))
                item.setData(Qt.ItemDataRole.UserRole + 1, has_children)
                list_widget.addItem(item)
                text_w = font_metrics.horizontalAdvance(name) + (50 if has_children else 36)
                if text_w > max_text_width:
                    max_text_width = text_w

            calc_width = min(360, max(220, max_text_width + 24))
            calc_height = min(380, max(60, len(entries) * 26 + 10))

        # Check screen boundary to prevent bottom overflow
        screen = self.screen() or QApplication.primaryScreen()
        if screen:
            avail_geom = screen.availableGeometry()
            menu_global_y = self.mapToGlobal(QPoint(0, 0)).y()
            target_bottom = menu_global_y + top_offset + calc_height
            if target_bottom > avail_geom.bottom() - 10:
                overflow = target_bottom - (avail_geom.bottom() - 10)
                adjusted_offset = max(0, top_offset - overflow)
                if adjusted_offset != top_offset:
                    top_offset = adjusted_offset
                    wrapper.layout().setContentsMargins(0, top_offset, 0, 0)

            max_allowed_h = max(60, avail_geom.height() - 60)
            if calc_height > max_allowed_h:
                calc_height = max_allowed_h

        list_widget.setFixedSize(calc_width, calc_height)
        self._columns[col_pos] = (list_widget, path, wrapper, top_offset)
        self._adjust_geometry_and_scroll()

    def _on_item_entered(self, item: QListWidgetItem, col_idx: int) -> None:
        while len(self._columns) > col_idx + 1:
            _, _, wrapper, _ = self._columns.pop()
            self._layout.removeWidget(wrapper)
            wrapper.setParent(None)
            wrapper.deleteLater()

        if col_idx < len(self._columns):
            curr_list = self._columns[col_idx][0]
            curr_list.setCurrentItem(item)

        has_children = item.data(Qt.ItemDataRole.UserRole + 1)
        target_path = item.data(Qt.ItemDataRole.UserRole)
        if has_children and target_path and col_idx < len(self._columns):
            curr_list, _, _, curr_top_offset = self._columns[col_idx]
            item_rect = curr_list.visualItemRect(item)
            if item_rect.isValid():
                item_top_in_list = curr_list.viewport().mapTo(curr_list, item_rect.topLeft()).y()
            else:
                item_top_in_list = 0

            # Align top with the highlighted item
            desired_top_offset = max(0, curr_top_offset + item_top_in_list - 2)
            self._add_column(target_path, top_offset=desired_top_offset)
        else:
            self._adjust_geometry_and_scroll()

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
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(28, 28)
        self._update_style()

        self._menu = BreadcrumbFolderMenu(self.full_path, parent=self)
        self._menu.path_selected.connect(self.path_selected)
        self.clicked.connect(self._on_clicked)

    def _on_clicked(self) -> None:
        pos = self.mapToGlobal(QPoint(0, self.height() + 2))
        self._menu.set_origin_pos(pos)
        self._menu.move(pos)
        self._menu.show()

    def _update_style(self) -> None:
        if _style_path_button(self):
            self.setMinimumHeight(28)
            self.setMaximumHeight(28)
            font = self.font()
            font.setPointSize(13)
            self.setFont(font)
            self.setAccessibleName(self.full_path)
            return
        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().is_dark()
        except Exception as exc:  # cosmetic: fall back to the light palette
            logger.debug("ThemeManager dark check failed: %s", exc)

        text_color = "rgba(235, 235, 245, 0.45)" if is_dark else "rgba(60, 60, 67, 0.45)"
        hover_color = accent_text()
        hover_bg = "rgba(255, 255, 255, 0.10)" if is_dark else "rgba(0, 0, 0, 0.05)"
        pressed_bg = "rgba(255, 255, 255, 0.18)" if is_dark else "rgba(0, 0, 0, 0.10)"

        self.setStyleSheet(f"""
            QToolButton {{
                border: none;
                background: transparent;
                color: {text_color};
                font-size: 13.5px;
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


class EllipsisButton(QToolButton):
    """Button representing collapsed intermediate ancestor path segments."""
    path_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.collapsed_segments: list[tuple[str, str]] = []
        self.setText("…")
        self.setAutoRaise(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.retranslate_ui()
        self._update_style()
        self.clicked.connect(self._show_menu)

    def retranslate_ui(self) -> None:
        from atbcmder.core.i18n import tr
        text = tr("Show hidden path segments")
        self.setToolTip(text)
        self.setAccessibleName(text)

    def _update_style(self) -> None:
        if _style_path_button(self):
            return
        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().is_dark()
        except Exception as exc:  # cosmetic: fall back to the light palette
            logger.debug("ThemeManager dark check failed: %s", exc)

        text_color = "rgba(235, 235, 245, 0.6)" if is_dark else "rgba(60, 60, 67, 0.6)"
        hover_bg = "rgba(255, 255, 255, 0.10)" if is_dark else "rgba(0, 0, 0, 0.05)"
        pressed_bg = "rgba(255, 255, 255, 0.18)" if is_dark else "rgba(0, 0, 0, 0.10)"

        self.setStyleSheet(f"""
            QToolButton {{
                border: none;
                background: transparent;
                padding: 3px 6px;
                border-radius: 4px;
                font-size: {font_px('body')}px;
                font-weight: bold;
                color: {text_color};
            }}
            QToolButton:hover {{
                background: {hover_bg};
                color: {accent_text()};
            }}
            QToolButton:pressed {{
                background: {pressed_bg};
            }}
        """)

    def create_menu(self) -> QMenu:
        """Create and populate the collapsed segments popup menu."""
        menu = QMenu(self)
        menu.setObjectName("BreadcrumbEllipsisMenu")
        menu.setToolTipsVisible(True)

        is_dark = False
        try:
            from ..core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().is_dark()
        except Exception as exc:  # cosmetic: fall back to the light palette
            logger.debug("ThemeManager dark check failed: %s", exc)

        if is_dark:
            menu.setStyleSheet(f"""
                QMenu#BreadcrumbEllipsisMenu {{
                    background-color: #2C2C2E;
                    border: 1px solid #3A3A3C;
                    border-radius: 8px;
                    padding: 4px;
                }}
                QMenu#BreadcrumbEllipsisMenu::item {{
                    padding: 5px 24px 5px 8px;
                    border-radius: 4px;
                    color: #FFFFFF;
                    font-size: {font_px('body')}px;
                }}
                QMenu#BreadcrumbEllipsisMenu::item:selected {{
                    background-color: {accent_fill()};
                    color: #FFFFFF;
                }}
            """)
        else:
            menu.setStyleSheet(f"""
                QMenu#BreadcrumbEllipsisMenu {{
                    background-color: #FFFFFF;
                    border: 1px solid #D0D0D4;
                    border-radius: 8px;
                    padding: 4px;
                }}
                QMenu#BreadcrumbEllipsisMenu::item {{
                    padding: 5px 24px 5px 8px;
                    border-radius: 4px;
                    color: #1A1A1A;
                    font-size: {font_px('body')}px;
                }}
                QMenu#BreadcrumbEllipsisMenu::item:selected {{
                    background-color: {accent_fill()};
                    color: #FFFFFF;
                }}
            """)

        icon_provider = QFileIconProvider()
        for full_path, name in self.collapsed_segments:
            icon = icon_provider.icon(QFileInfo(full_path))
            if icon.isNull():
                icon = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon)
            action = menu.addAction(icon, name)
            action.setToolTip(full_path)
            action.triggered.connect(lambda checked=False, p=full_path: self.path_selected.emit(p))

        return menu

    def _show_menu(self) -> None:
        if not self.collapsed_segments:
            return

        menu = self.create_menu()
        pos = self.mapToGlobal(QPoint(0, self.height() + 2))
        menu.exec(pos)


class BreadcrumbContainerWidget(QWidget):
    """Container widget for breadcrumbs."""
    double_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

    def minimumSizeHint(self) -> QSize:
        return QSize(50, max(28, self.fontMetrics().height() + 12))

    def sizeHint(self) -> QSize:
        return QSize(100, max(28, self.fontMetrics().height() + 12))

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()
        super().mouseDoubleClickEvent(event)


class MacBreadcrumbBar(QWidget):
    """
    Finder-style interactive breadcrumb path bar for ATBCmder.
    Emits `path_selected` when a segment is clicked or a subdirectory is selected from chevron menu,
    `path_submitted` when a path is submitted in edit mode, and `edit_cancelled_by_escape` on Escape.
    """
    path_selected = Signal(str)
    path_submitted = Signal(str)
    edit_cancelled_by_escape = Signal()
    edit_cancelled_by_focus_out = Signal()
    open_in_new_tab_requested = Signal(str)

    def __init__(self, initial_path: str = "/", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._current_path = initial_path
        self._segments: list[tuple[str, str]] = []
        self._last_rendered_config: tuple | None = None
        self._last_structural_config: tuple | None = None
        self._root_btn: SegmentButton | None = None
        self._tail_btn: SegmentButton | None = None
        self._cached_font: QFont | None = None
        self._cached_fm: QFontMetrics | None = None
        self._cached_bold_font: QFont | None = None
        self._cached_bold_fm: QFontMetrics | None = None
        self._cached_font_key: tuple[int, str] | None = None
        self._cached_raw_seg_widths: list[int] | None = None
        self._cached_root_text_w: int = 0
        self._cached_seg_widths_key: tuple[str, tuple[int, str]] | None = None
        self._has_input_error: bool = False
        self._toggle_buddy: QWidget | None = None
        self._buddy_cancelled: bool = False

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        # Outer layout
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("xs", "xxs"))
        layout.setSpacing(0)

        self._stack = QStackedWidget(self)
        self._stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout.addWidget(self._stack)

        # 1. Segment view container
        self._container = BreadcrumbContainerWidget(self)
        self._container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._segment_layout = QHBoxLayout(self._container)
        self._segment_layout.setContentsMargins(*insets("xxs", "none"))
        self._segment_layout.setSpacing(1)
        self._container.double_clicked.connect(self.enable_edit_mode)

        # 2. Line edit for text mode
        self._line_edit = BreadcrumbLineEdit(self)
        self._line_edit.returnPressed.connect(self._on_line_edit_return)
        self._line_edit.editing_cancelled.connect(self._on_line_edit_focus_cancelled)
        self._line_edit.escape_pressed.connect(self._on_line_edit_escape)
        self._line_edit.buddy_focus_out.connect(self._on_buddy_focus_out)
        self._line_edit.textEdited.connect(self._on_line_edit_text_edited)

        self._stack.addWidget(self._container)
        self._stack.addWidget(self._line_edit)

        try:
            from ..core.theme_manager import ThemeManager
            ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        except Exception as exc:  # theme switches will not restyle the bar until restart
            logger.debug("Failed to connect ThemeManager.theme_changed: %s", exc)

        self.drive_btn = DriveButton("Root", "/", parent=self)
        self.drive_btn.hide()
        self.drive_buttons: list[DriveButton] = [self.drive_btn]

        self._update_style()
        self._apply_line_edit_style()
        self.set_path(initial_path)

    def _invalidate_metrics_cache(self) -> None:
        self._cached_font = None
        self._cached_fm = None
        self._cached_bold_font = None
        self._cached_bold_fm = None
        self._cached_font_key = None
        self._cached_raw_seg_widths = None
        self._cached_root_text_w = 0
        self._cached_seg_widths_key = None

    def _reset_rendered_layout(self) -> None:
        self._last_rendered_config = None
        self._last_structural_config = None
        self._root_btn = None
        self._tail_btn = None

    def _get_font_metrics(self) -> tuple[QFontMetrics, QFontMetrics, tuple[int, str]]:
        from ..core.config import Config
        from .typography import font_for
        font_size = Config().get("ui", "font_size", default=14)
        key = (font_size, self.font().key())
        if self._cached_font_key != key or self._cached_fm is None or self._cached_bold_fm is None:
            font = font_for("control", font_size)
            fm = QFontMetrics(font)
            bold_font = QFont(font)
            bold_font.setWeight(QFont.Weight.DemiBold)
            bold_fm = QFontMetrics(bold_font)
            self._cached_font = font
            self._cached_fm = fm
            self._cached_bold_font = bold_font
            self._cached_bold_fm = bold_fm
            self._cached_font_key = key
            self._cached_raw_seg_widths = None
            self._cached_seg_widths_key = None
        return self._cached_fm, self._cached_bold_fm, key

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        elif event.type() == QEvent.Type.FontChange:
            self._invalidate_metrics_cache()
        super().changeEvent(event)

    def minimumSizeHint(self) -> QSize:
        return QSize(80, max(32, self.fontMetrics().height() + 16))

    def sizeHint(self) -> QSize:
        return QSize(200, max(32, self.fontMetrics().height() + 16))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._relayout_for_width(event.size().width())

    def _on_theme_changed(self, theme: str) -> None:
        self._invalidate_metrics_cache()
        self._update_style()
        self._apply_line_edit_style()
        self._reset_rendered_layout()
        w = self._container.width() or self.width() or 800
        self._relayout_for_width(w)

    def set_active_appearance(self, active: bool) -> None:
        """Update active panel visual state."""
        self.setProperty("activePanel", active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def _update_style(self) -> None:
        from ..core.config import Config
        from .typography import font_for
        self.setFont(font_for("control", Config().get("ui", "font_size", default=14)))
        self.setMinimumHeight(self.fontMetrics().height() + 16)
        self.setStyleSheet("""
            MacBreadcrumbBar {
                background: transparent;
                border: none;
                border-radius: 6px;


            }
        """)


    @property
    def current_path(self) -> str:
        return self._current_path

    @property
    def is_editing(self) -> bool:
        return self._stack.currentWidget() == self._line_edit

    @property
    def has_input_error(self) -> bool:
        return self._has_input_error

    def segment_count(self) -> int:
        return len(self._segments)

    def set_path(self, path: str, *, preserve_edit_mode: bool = False) -> None:
        self._current_path = path or "/"
        self.setAccessibleName(self._current_path)
        self.setAccessibleDescription(self._current_path)
        self._segments = _parse_path_segments(self._current_path)
        self._cached_raw_seg_widths = None
        self._cached_seg_widths_key = None
        self._reset_rendered_layout()
        w = self._container.width()
        if w <= 10:
            w = self.width()
        if w <= 10:
            w = 800
        self._relayout_for_width(w)
        if not preserve_edit_mode and self._stack.currentWidget() == self._line_edit:
            self.disable_edit_mode()

    def _rebuild_segments(self) -> None:
        """Rebuild segments (delegates to width-aware relayout)."""
        self._reset_rendered_layout()
        w = self._container.width() or self.width() or 800
        self._relayout_for_width(w)

    def _relayout_for_width(self, available_width: int) -> None:
        if self._stack.currentWidget() == self._line_edit:
            return
        if not self._segments:
            return
        self._update_layout_for_width(available_width)

    def _update_layout_for_width(self, available_width: int) -> None:
        if not self._segments:
            return

        total_segments = len(self._segments)
        content_w = max(40, available_width - 20)

        fm, bold_fm, font_key = self._get_font_metrics()

        # Measure each segment once per (path, font) and reuse across resizes.
        seg_key = (self._current_path, font_key)
        if self._cached_seg_widths_key != seg_key or self._cached_raw_seg_widths is None:
            raw_widths: list[int] = []
            for idx, (_path, name) in enumerate(self._segments):
                is_last = (idx == total_segments - 1)
                metric = bold_fm if is_last else fm
                txt_w = metric.horizontalAdvance(name)
                btn_w = txt_w + 14
                seg_w = btn_w + 28 + 2
                raw_widths.append(seg_w)
            self._cached_raw_seg_widths = raw_widths
            self._cached_root_text_w = fm.horizontalAdvance(self._segments[0][1])
            self._cached_seg_widths_key = seg_key

        seg_widths = list(self._cached_raw_seg_widths)

        if seg_widths:
            seg_widths[0] = min(seg_widths[0], max(56, content_w // 4 + 30)) if total_segments > 1 else min(seg_widths[0], content_w)

        ellipsis_w = 64
        total_req_w = sum(seg_widths)

        collapsed_indices: list[int] = []
        kept_intermediate: list[int] = []
        tail_elided_text: str | None = None

        if total_segments <= 2 or total_req_w <= content_w:
            if total_segments > 2:
                kept_intermediate = list(range(1, total_segments - 1))
            elif total_segments == 2 and total_req_w > content_w:
                root_w = seg_widths[0]
                tail_max_w = max(24, content_w - root_w - 40)
                tail_name = self._segments[1][1]
                tail_elided_text = bold_fm.elidedText(tail_name, Qt.TextElideMode.ElideRight, tail_max_w)
        else:
            root_w = seg_widths[0]
            tail_w = seg_widths[-1]
            base_w = root_w + ellipsis_w + tail_w

            rem_w = content_w - base_w
            if rem_w >= 0:
                for idx in range(total_segments - 2, 0, -1):
                    if seg_widths[idx] <= rem_w:
                        kept_intermediate.append(idx)
                        rem_w -= seg_widths[idx]
                    else:
                        break
                kept_intermediate.reverse()
                collapsed_indices = [i for i in range(1, total_segments - 1) if i not in kept_intermediate]
            else:
                collapsed_indices = list(range(1, total_segments - 1))
                tail_max_w = max(24, content_w - root_w - ellipsis_w - 40)
                tail_name = self._segments[-1][1]
                tail_elided_text = bold_fm.elidedText(tail_name, Qt.TextElideMode.ElideRight, tail_max_w)

        root_path, root_name = self._segments[0]
        root_limit = (
            max(28, content_w - 40)
            if total_segments == 1
            else min(max(28, content_w // 4), self._cached_root_text_w + 14)
        )
        root_avail = max(14, root_limit - 14)
        if self._cached_root_text_w <= root_avail:
            root_display = root_name
        else:
            root_display = fm.elidedText(root_name, Qt.TextElideMode.ElideMiddle, root_avail)

        if total_segments >= 2:
            tail_path, tail_name = self._segments[-1]
            tail_display: str | None = (
                tail_elided_text if (tail_elided_text and tail_elided_text != tail_name) else tail_name
            )
        else:
            tail_path = ""
            tail_name = ""
            tail_display = None

        structural_config = (
            self._current_path,
            tuple(collapsed_indices),
            tuple(kept_intermediate),
        )
        render_config = (
            structural_config,
            root_display,
            tail_display,
        )
        if render_config == self._last_rendered_config:
            return

        # Fast path: structural layout is unchanged; update elided text/tooltip in-place.
        if (
            structural_config == self._last_structural_config
            and self._root_btn is not None
            and shiboken_is_valid(self._root_btn)
            and (total_segments < 2 or (self._tail_btn is not None and shiboken_is_valid(self._tail_btn)))
        ):
            self._last_rendered_config = render_config
            if self._root_btn.text() != root_display:
                self._root_btn.set_display_text(root_display)
            if total_segments >= 2 and self._tail_btn is not None and tail_display is not None:
                if self._tail_btn.text() != tail_display:
                    self._tail_btn.set_display_text(tail_display)
            return

        self._last_structural_config = structural_config
        self._last_rendered_config = render_config
        self._root_btn = None
        self._tail_btn = None

        # Clear layout
        while self._segment_layout.count() > 0:
            item = self._segment_layout.takeAt(0)
            if item.widget():
                w = item.widget()
                w.setParent(None)
                w.deleteLater()

        # 1. Root segment
        root_btn = SegmentButton(root_name, root_path, is_last=(total_segments == 1), parent=self._container)
        if root_display != root_name:
            root_btn.set_display_text(root_display)
        root_btn.clicked.connect(lambda checked=False, p=root_path: self.path_selected.emit(p))
        root_btn.open_in_new_tab_requested.connect(self.open_in_new_tab_requested)
        self._segment_layout.addWidget(root_btn)
        self._root_btn = root_btn

        if total_segments > 1:
            root_chev = ChevronButton(root_path, self._container)
            root_chev.path_selected.connect(self.path_selected)
            self._segment_layout.addWidget(root_chev)

        # 2. Ellipsis button if segments collapsed
        if collapsed_indices:
            ell_btn = EllipsisButton(self._container)
            ell_btn.collapsed_segments = [self._segments[i] for i in collapsed_indices]
            ell_btn.path_selected.connect(self.path_selected)
            self._segment_layout.addWidget(ell_btn)

            last_collapsed_path = self._segments[collapsed_indices[-1]][0]
            ell_chev = ChevronButton(last_collapsed_path, self._container)
            ell_chev.path_selected.connect(self.path_selected)
            self._segment_layout.addWidget(ell_chev)

        # 3. Kept intermediate segments
        for idx in kept_intermediate:
            seg_path, seg_name = self._segments[idx]
            btn = SegmentButton(seg_name, seg_path, is_last=False, parent=self._container)
            btn.clicked.connect(lambda checked=False, p=seg_path: self.path_selected.emit(p))
            btn.open_in_new_tab_requested.connect(self.open_in_new_tab_requested)
            self._segment_layout.addWidget(btn)

            chev = ChevronButton(seg_path, self._container)
            chev.path_selected.connect(self.path_selected)
            self._segment_layout.addWidget(chev)

        # 4. Tail segment
        if total_segments >= 2:
            tail_btn = SegmentButton(tail_name, tail_path, is_last=True, parent=self._container)
            if tail_display is not None and tail_display != tail_name:
                tail_btn.set_display_text(tail_display)
            tail_btn.clicked.connect(lambda checked=False, p=tail_path: self.path_selected.emit(p))
            tail_btn.open_in_new_tab_requested.connect(self.open_in_new_tab_requested)
            self._segment_layout.addWidget(tail_btn)
            self._tail_btn = tail_btn

        self._segment_layout.addStretch()

    def set_toggle_buddy(self, widget: QWidget | None) -> None:
        """Bind an external button that toggles edit mode so focus-out doesn't reopen it."""
        if isinstance(self._toggle_buddy, QAbstractButton):
            try:
                self._toggle_buddy.released.disconnect(self._schedule_clear_buddy_cancel)
            except (RuntimeError, TypeError):
                pass
        self._toggle_buddy = widget
        self._line_edit.set_toggle_buddy(widget)
        if isinstance(widget, QAbstractButton):
            widget.released.connect(self._schedule_clear_buddy_cancel)

    def _on_buddy_focus_out(self) -> None:
        self._buddy_cancelled = True

    def _schedule_clear_buddy_cancel(self) -> None:
        QTimer.singleShot(0, self._clear_buddy_cancel)

    def _clear_buddy_cancel(self) -> None:
        self._buddy_cancelled = False

    def consume_buddy_cancel(self) -> bool:
        """Return True if edit mode was just cancelled by clicking the toggle buddy."""
        cancelled = self._buddy_cancelled
        self._buddy_cancelled = False
        return cancelled

    def _apply_line_edit_style(self) -> None:
        from ..core.theme_manager import ThemeManager

        manager = ThemeManager.instance()
        theme = manager.get_theme()
        if self._has_input_error:
            error_color = "#FF453A" if manager.is_dark() else "#FF3B30"
            if theme == "stylish":
                t = manager.tokens()
                self._line_edit.setStyleSheet(f"""
                    QLineEdit, QLineEdit:focus {{
                        background: {t.surface};
                        color: {t.text};
                        border: 2px solid {error_color};
                        border-radius: 6px;
                        padding: 3px 7px;
                    }}
                """)
            else:
                self._line_edit.setStyleSheet(f"""
                    QLineEdit, QLineEdit:focus {{
                        border: 2px solid {error_color};
                        border-radius: 4px;
                        padding: 2px 6px;
                        font-size: {font_px('footnote')}px;
                        background: palette(base);
                    }}
                """)
            return

        if theme == "stylish":
            self._line_edit.setStyleSheet("")
        else:
            self._line_edit.setStyleSheet(f"""
                QLineEdit {{
                    border: 1px solid #3498DB;
                    border-radius: 4px;
                    padding: 2px 6px;
                    font-size: {font_px('footnote')}px;
                    background: palette(base);
                }}
            """)

    def set_input_error(self, has_error: bool, message: str = "") -> None:
        """Show or clear Option A inline error styling while preserving input text."""
        self._has_input_error = bool(has_error)
        self._line_edit.setProperty("pathError", self._has_input_error)
        self._apply_line_edit_style()
        self._line_edit.setToolTip(message if self._has_input_error else "")
        if self._has_input_error:
            self._stack.setCurrentWidget(self._line_edit)
            self._line_edit.setFocus()

    def enable_edit_mode(self) -> None:
        self.set_input_error(False)
        self._line_edit.setText(self._current_path)
        self._stack.setCurrentWidget(self._line_edit)
        self._line_edit.selectAll()
        self._line_edit.setFocus()

    def disable_edit_mode(self) -> None:
        self.set_input_error(False)
        self._stack.setCurrentWidget(self._container)
        w = self._container.width() or self.width() or 800
        self._relayout_for_width(w)

    def _on_line_edit_text_edited(self, _text: str) -> None:
        if self._has_input_error:
            self.set_input_error(False)

    def _on_line_edit_escape(self) -> None:
        self.disable_edit_mode()
        self.edit_cancelled_by_escape.emit()

    def _on_line_edit_focus_cancelled(self) -> None:
        self.disable_edit_mode()
        self.edit_cancelled_by_focus_out.emit()

    def _on_line_edit_return(self) -> None:
        self.path_submitted.emit(self._line_edit.text())

    def create_drive_button(self, drive_name: str = "", path: str = "") -> DriveButton:
        btn = DriveButton(drive_name, path, parent=self)
        self.drive_buttons.append(btn)
        return btn

    def retranslate_ui(self, _lang: str = "") -> None:
        for seg in self.findChildren(SegmentButton):
            seg.retranslate_ui()
        for ellipsis in self.findChildren(EllipsisButton):
            ellipsis.retranslate_ui()
        for d_btn in getattr(self, "drive_buttons", []):
            d_btn.retranslate_ui()


BreadcrumbBar = MacBreadcrumbBar
