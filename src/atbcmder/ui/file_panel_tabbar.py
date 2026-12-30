"""
Tab bar and drive selector widgets used in the file panel header.

Split out of ``file_panel.py`` (issue #130).
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor, QHideEvent, QMouseEvent, QMoveEvent,
    QPainter, QPaintEvent, QPen, QResizeEvent, QShowEvent
)
from PySide6.QtWidgets import (
    QWidget, QTabWidget, QTabBar,
    QComboBox, QStyleOptionComboBox, QStylePainter,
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
        self._hovered_tab: int = -1
        self.setMouseTracking(True)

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

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        idx = self.tabAt(pos)
        if idx != self._hovered_tab:
            self._hovered_tab = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        if self._hovered_tab != -1:
            self._hovered_tab = -1
            self.update()
        super().leaveEvent(event)

    def _notify_panel_geometry(self) -> None:
        panel = self._get_panel()
        if panel is not None and hasattr(panel, "_on_tab_bar_geometry_changed"):
            panel._on_tab_bar_geometry_changed()

    def tabLayoutChange(self) -> None:
        super().tabLayoutChange()
        self._adjust_close_buttons()
        self._notify_panel_geometry()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._notify_panel_geometry()

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        self._notify_panel_geometry()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._notify_panel_geometry()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._notify_panel_geometry()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self._adjust_close_buttons(force=True)
        super().changeEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        tm = ThemeManager.instance()
        if tm.get_theme() == "stylish":
            self._paint_stylish_inactive_chrome(tm)
            super().paintEvent(event)
            return

        super().paintEvent(event)

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            tokens = tm.tokens()

            # Dual-panel active / inactive tab indicator
            is_panel_active = self._is_panel_active()

            cur_idx = self.currentIndex()
            if cur_idx >= 0:
                rect = self.tabRect(cur_idx)
                if rect.isValid() and not rect.isEmpty():
                    painter.setPen(Qt.PenStyle.NoPen)
                    if is_panel_active:
                        accent_color = QColor(tokens.accent)
                        bar_height = 3
                        bar_rect = QRect(rect.left() + 4, rect.bottom() - bar_height + 1, rect.width() - 8, bar_height)
                        painter.setBrush(accent_color)
                        painter.drawRoundedRect(bar_rect, 1.5, 1.5)
                    else:
                        neutral_color = QColor(tokens.secondary)
                        bar_height = 2
                        bar_rect = QRect(rect.left() + 6, rect.bottom() - bar_height + 1, rect.width() - 12, bar_height)
                        painter.setBrush(neutral_color)
                        painter.drawRoundedRect(bar_rect, 1.0, 1.0)
        finally:
            painter.end()

    def _is_panel_active(self) -> bool:
        panel = self._get_panel()
        if panel is None:
            return False
        return bool(getattr(panel, "_is_active_panel", False) or (panel.property("activePanel") is True))

    def _paint_stylish_inactive_chrome(self, tm: ThemeManager) -> None:
        """Paint subtle inactive tab hover pill and 1px dividers between inactive tabs."""
        tokens = tm.tokens()
        cur_idx = self.currentIndex()
        count = self.count()
        if count <= 0:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            if 0 <= self._hovered_tab < count and self._hovered_tab != cur_idx:
                h_rect = self.tabRect(self._hovered_tab)
                if h_rect.isValid() and not h_rect.isEmpty():
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(tokens.chrome_hover))
                    painter.drawRoundedRect(QRectF(h_rect).adjusted(3.0, 2.0, -3.0, -2.0), 6.0, 6.0)

            if count >= 2:
                div_pen = QPen(QColor(tokens.tab_divider), 1.0)
                painter.setPen(div_pen)
                cy = self.height() / 2.0
                half_h = min(7.0, max(4.0, (self.height() - 12.0) / 2.0))
                for i in range(count - 1):
                    if i == cur_idx or (i + 1) == cur_idx:
                        continue
                    if i == self._hovered_tab or (i + 1) == self._hovered_tab:
                        continue
                    r_a = self.tabRect(i)
                    r_b = self.tabRect(i + 1)
                    if r_a.isEmpty() or r_b.isEmpty():
                        continue
                    div_x = r_b.left() if r_a.left() <= r_b.left() else r_a.left()
                    if 0 < div_x < self.width():
                        painter.drawLine(QPointF(div_x + 0.5, cy - half_h), QPointF(div_x + 0.5, cy + half_h))
        finally:
            painter.end()

    def _adjust_close_buttons(self, *, force: bool = False) -> None:
        close_label = tr("Close Tab")
        for i in range(self.count()):
            btn = self.tabButton(i, QTabBar.ButtonPosition.RightSide)
            if not btn:
                continue
            if not force and btn.property("_atb_close_btn_configured") and btn.toolTip() == close_label:
                continue
            if btn.minimumWidth() != 20 or btn.minimumHeight() != 20:
                btn.setMinimumSize(20, 20)
            if btn.accessibleName() != close_label:
                btn.setAccessibleName(close_label)
            if btn.toolTip() != close_label:
                btn.setToolTip(close_label)
            if btn.focusPolicy() != Qt.FocusPolicy.StrongFocus:
                btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            btn.setProperty("_atb_close_btn_configured", True)



class DriveComboBox(QComboBox):
    """
    QComboBox for the drive/mount point selector that automatically expands
    its popup dropdown list width to accommodate long device names, mount paths,
    and network URIs without truncating, and ensures bottom baseline alignment
    with QTabBar when placed as a corner widget.
    """

    # Stylesheet padding (10 + 24), border (2), margin-right (8) and icon gap (4).
    _CHROME_W = 48
    #: Gap reserved between the corner drive selector and the first tab.
    _CORNER_GAP = 7
    #: Widest the selector grows for a long name before eliding it in the middle.
    MAX_WIDTH = 260

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.currentIndexChanged.connect(self._on_current_changed)

    def _current_full_text(self) -> str:
        idx = self.currentIndex()
        if idx < 0:
            return ""
        return self.itemData(idx, Qt.ItemDataRole.UserRole + 2) or self.itemText(idx)

    def _content_width(self) -> int:
        """Width that shows the current item's name in full (clamped by the caller)."""
        icon_w = self.iconSize().width() if self.currentIndex() >= 0 and not self.itemIcon(self.currentIndex()).isNull() else 0
        parent = self.parentWidget()
        in_nav_row = parent is not None and parent.objectName() == "PanelNavigationRow"
        # Compact chip: left pad (7) + right pad (2) + drop-down (18) + border (2) + icon gap (4) + slack (3).
        chrome_w = 36 if in_nav_row else self._CHROME_W
        return self.fontMetrics().horizontalAdvance(self.currentText()) + icon_w + chrome_w

    def _sync_label_metadata(self) -> None:
        """Tooltip and accessible name carry the full name, since the label may be elided."""
        full = self._current_full_text()
        if self.toolTip() != full:
            self.setToolTip(full)
            self.setAccessibleName(full)

    def _on_current_changed(self, _index: int) -> None:
        self._sync_label_metadata()
        self.updateGeometry()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Draw the current label elided in the middle so both ends of a name stay readable."""
        # The drive list is often rebuilt with signals blocked; catch up here.
        self._sync_label_metadata()
        painter = QStylePainter(self)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
        text_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt, QStyle.SubControl.SC_ComboBoxEditField, self
        )
        if not opt.currentIcon.isNull():
            text_rect.setLeft(text_rect.left() + opt.iconSize.width() + 4)
        opt.currentText = self.fontMetrics().elidedText(
            opt.currentText, Qt.TextElideMode.ElideMiddle, max(0, text_rect.width())
        )
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, opt)

    def _base_width(self) -> int:
        sh = super().sizeHint()
        base_w = min(max(sh.width(), self._content_width()), self.maximumWidth())
        if self.minimumWidth() > base_w:
            base_w = self.minimumWidth()
        return base_w

    def sizeHint(self) -> QSize:
        sh = super().sizeHint()
        base_w = self._base_width()
        if isinstance(self.parentWidget(), QTabWidget):
            return QSize(base_w + self._CORNER_GAP, sh.height())
        return QSize(base_w, sh.height())

    def minimumSizeHint(self) -> QSize:
        msh = super().minimumSizeHint()
        base_w = min(msh.width(), self.maximumWidth())
        if self.minimumWidth() > base_w:
            base_w = self.minimumWidth()
        if isinstance(self.parentWidget(), QTabWidget):
            return QSize(base_w + self._CORNER_GAP, msh.height())
        return QSize(base_w, msh.height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if isinstance(self.parentWidget(), QTabWidget):
            target_w = self._base_width()
            if self.width() > target_w:
                self.resize(target_w, self.height())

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
