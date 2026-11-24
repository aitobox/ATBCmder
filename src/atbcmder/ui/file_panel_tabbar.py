"""
Tab bar and drive selector widgets used in the file panel header.

Split out of ``file_panel.py`` (issue #130).
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QSize, QRect
from PySide6.QtGui import (
    QMouseEvent, QMoveEvent,
    QPainter, QPaintEvent, QColor
)
from PySide6.QtWidgets import (
    QWidget, QTabWidget, QTabBar,
    QComboBox,
    QApplication, QStyle
)

from ..core.config import Config
from ..core.i18n import tr
from ..core.theme_manager import ThemeManager

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from .file_panel import FilePanel


class ATBTabBar(QTabBar):
    """Custom QTabBar ensuring comfortable right margin for tab close buttons."""

    def __init__(self, parent: QWidget | None = None, panel: FilePanel | None = None) -> None:
        super().__init__(parent)
        self._panel = panel

    def _get_panel(self) -> FilePanel | None:
        if self._panel is not None:
            return self._panel
        from .file_panel import FilePanel  # lazy: file_panel imports this module
        p = self.parentWidget()
        while p:
            if isinstance(p, FilePanel):
                return p
            p = p.parentWidget()
        return None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        panel = self._get_panel()
        if panel and Config().get("tabs", "activate_panel_on_click", default=True):
            panel.activate()
        if event.button() == Qt.MouseButton.MiddleButton and panel:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            tab_idx = self.tabAt(pos)
            if tab_idx >= 0:
                panel.activate()
                panel.close_tab(tab_idx)
                event.accept()
                return
        reclick = (
            panel is not None
            and event.button() == Qt.MouseButton.LeftButton
            and self.tabAt(event.position().toPoint() if hasattr(event, "position") else event.pos()) == self.currentIndex()
        )
        super().mousePressEvent(event)
        if reclick:
            # Re-clicking the active "Locked, but directory changes allowed" tab returns to its lock path.
            panel.revert_tab_to_base()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        panel = self._get_panel()
        if event.button() == Qt.MouseButton.LeftButton and panel:
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            tab_idx = self.tabAt(pos)
            cfg = Config()
            if tab_idx < 0:
                # Double-click on empty tab bar area always opens a new tab
                panel.activate()
                path = panel.current_model().current_path if panel.current_model() else ""
                panel.add_tab(path)
                event.accept()
                return
            else:
                # Double-click on a tab
                close_on_dbl = cfg.get("tabs", "close_on_doubleclick", default=True)
                action = cfg.get("tabs", "action_on_double_click", default="favorite_tabs")
                if close_on_dbl or action == "close_tab":
                    panel.activate()
                    panel.close_tab(tab_idx)
                    event.accept()
                    return
                elif action == "favorite_tabs":
                    win = panel.window()
                    if hasattr(win, "cmd_LoadFavoriteTabs"):
                        panel.activate()
                        win.cmd_LoadFavoriteTabs()
                        event.accept()
                        return
                elif action == "do_nothing":
                    event.accept()
                    return
        super().mouseDoubleClickEvent(event)

    def tabLayoutChange(self) -> None:
        super().tabLayoutChange()
        self._adjust_close_buttons()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._adjust_close_buttons()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            is_dark = False
            try:
                is_dark = ThemeManager.instance().is_dark()
            except Exception as exc:
                logger.debug("ThemeManager dark check failed: %s", exc)

            theme = ThemeManager.instance().get_theme()
            tokens = ThemeManager.instance().tokens()

            # Dual-panel active / inactive tab indicator
            panel = self._get_panel()
            is_panel_active = False
            if panel is not None:
                is_panel_active = getattr(panel, "_is_active_panel", False) or (panel.property("activePanel") is True)

            cur_idx = self.currentIndex()
            if cur_idx >= 0:
                rect = self.tabRect(cur_idx)
                if rect.isValid() and not rect.isEmpty():
                    painter.setPen(Qt.PenStyle.NoPen)
                    if is_panel_active:
                        accent_color = QColor(tokens.accent if theme == "stylish" else ("#0A84FF" if is_dark else "#007AFF"))
                        bar_height = 3
                        bar_rect = QRect(rect.left() + 4, rect.bottom() - bar_height + 1, rect.width() - 8, bar_height)
                        painter.setBrush(accent_color)
                        painter.drawRoundedRect(bar_rect, 1.5, 1.5)
                    else:
                        neutral_color = QColor("#636366" if is_dark else "#8E8E93")
                        bar_height = 2
                        bar_rect = QRect(rect.left() + 6, rect.bottom() - bar_height + 1, rect.width() - 12, bar_height)
                        painter.setBrush(neutral_color)
                        painter.drawRoundedRect(bar_rect, 1.0, 1.0)
        finally:
            painter.end()

    def _adjust_close_buttons(self) -> None:
        for i in range(self.count()):
            btn = self.tabButton(i, QTabBar.ButtonPosition.RightSide)
            if btn:
                btn.setMinimumSize(20, 20)
                btn.setAccessibleName(tr("Close Tab"))
                btn.setToolTip(tr("Close Tab"))
                btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)



class DriveComboBox(QComboBox):
    """
    QComboBox for the drive/mount point selector that automatically expands
    its popup dropdown list width to accommodate long device names, mount paths,
    and network URIs without truncating, and ensures bottom baseline alignment
    with QTabBar when placed as a corner widget.
    """

    def sizeHint(self) -> QSize:
        sh = super().sizeHint()
        base_w = min(sh.width(), self.maximumWidth())
        if self.minimumWidth() > base_w:
            base_w = self.minimumWidth()
        if isinstance(self.parentWidget(), QTabWidget):
            return QSize(base_w + 7, sh.height())
        return QSize(base_w, sh.height())

    def minimumSizeHint(self) -> QSize:
        msh = super().minimumSizeHint()
        base_w = min(msh.width(), self.maximumWidth())
        if self.minimumWidth() > base_w:
            base_w = self.minimumWidth()
        if isinstance(self.parentWidget(), QTabWidget):
            return QSize(base_w + 7, msh.height())
        return QSize(base_w, msh.height())

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        parent = self.parentWidget()
        if isinstance(parent, QTabWidget):
            tb = parent.tabBar()
            if tb and self.y() != tb.y():
                self.move(self.x(), tb.y())

    def showPopup(self) -> None:
        view = self.view()
        fm = view.fontMetrics() if view else self.fontMetrics()

        max_item_width = self.width()
        for i in range(self.count()):
            text = self.itemData(i, Qt.ItemDataRole.UserRole + 2) or self.itemText(i)
            text_w = fm.horizontalAdvance(text)
            icon = self.itemIcon(i)
            icon_w = (self.iconSize().width() + 8) if not icon.isNull() else 0
            item_w = text_w + icon_w + 32  # Margin for text padding, delegate frame, selection rect
            if item_w > max_item_width:
                max_item_width = item_w

        # Account for vertical scrollbar if item count exceeds maxVisibleItems
        if self.count() > self.maxVisibleItems():
            style = QApplication.style()
            scrollbar_w = style.pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent) if style else 16
            max_item_width += scrollbar_w

        # Ensure popup width does not overflow available screen width
        screen = self.screen()
        if screen:
            screen_w = screen.availableGeometry().width()
            max_item_width = min(max_item_width, screen_w - 40)

        if view:
            view.setMinimumWidth(max_item_width)

        super().showPopup()


DriveCornerContainer = DriveComboBox
