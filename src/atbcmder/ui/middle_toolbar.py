from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QBoxLayout, QToolButton, QFrame, QSizePolicy, QApplication
)
from PySide6.QtCore import Qt, Signal, QSize, QRect
from PySide6.QtGui import QMouseEvent, QPainter, QColor

from atbcmder.core.toolbar_manager import ToolbarDef
from atbcmder.ui.utils import get_action_icon
from atbcmder.ui.segmented_control import MacSegmentedControl
from atbcmder.core.theme_manager import ThemeManager


class MiddleToolBarWidget(QWidget):
    """
    Middle column/row divider widget between the two file panels.

    The entire widget acts as a splitter handle.  We use
    QApplication.setOverrideCursor so the split cursor is guaranteed to
    be visible even when the mouse is directly over a child QToolButton.
    """

    panel_ratio_changed = Signal(float)

    # The cursor we always want while the mouse is inside this widget
    _SPLIT_CURSOR_H = Qt.CursorShape.SplitHCursor
    _SPLIT_CURSOR_V = Qt.CursorShape.SplitVCursor

    def __init__(self, left_panel: QWidget, right_panel: QWidget,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self._left_panel = left_panel
        self._right_panel = right_panel
        self._is_horizontal_panels = False
        self._last_cfg = None
        self._cursor_overridden = False

        self.setMouseTracking(True)
        self.setCursor(self._SPLIT_CURSOR_H)
        self.setFixedWidth(40)
        self.setMinimumHeight(100)

        self.layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self.layout.setContentsMargins(4, 6, 4, 6)
        self.layout.setSpacing(4)

        self._dragging = False
        self._drag_start_pos = 0
        self._start_left_size = 0
        self._start_right_size = 0
        self._ratio = 0.5

    # ------------------------------------------------------------------
    # Override-cursor helpers
    # ------------------------------------------------------------------

    def _push_split_cursor(self) -> None:
        if not self._cursor_overridden:
            split = self._SPLIT_CURSOR_V if self._is_horizontal_panels else self._SPLIT_CURSOR_H
            QApplication.setOverrideCursor(split)
            self._cursor_overridden = True

    def _pop_split_cursor(self) -> None:
        if self._cursor_overridden:
            QApplication.restoreOverrideCursor()
            self._cursor_overridden = False

    # ------------------------------------------------------------------
    # Enter / Leave
    # ------------------------------------------------------------------

    def enterEvent(self, event) -> None:
        self._push_split_cursor()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._dragging:
            self._pop_split_cursor()
        super().leaveEvent(event)

    # ------------------------------------------------------------------
    # Visual appearance
    # ------------------------------------------------------------------

    def set_horizontal_panels_mode(self, is_horizontal: bool) -> None:
        self._is_horizontal_panels = is_horizontal
        dir_mode = (QBoxLayout.Direction.LeftToRight if is_horizontal
                    else QBoxLayout.Direction.TopToBottom)
        self.layout.setDirection(dir_mode)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        if is_horizontal:
            self.setFixedHeight(38)
            self.setMinimumWidth(100)
            self.setMaximumWidth(16777215)
            self.setMinimumHeight(0)
            self.setMaximumHeight(38)
            self.setStyleSheet("""
                MiddleToolBarWidget {
                    border-top: 1px solid #D8E6F5;
                    border-bottom: 1px solid #D8E6F5;
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                        stop:0 #FAFCFF, stop:1 #F2F7FD);
                }
            """)
        else:
            w = 40
            if (ThemeManager.instance().get_theme() == "stylish"
                    and hasattr(self, "segmented_control")
                    and self.segmented_control.isVisible()):
                w = 110
            self.setFixedWidth(w)
            self.setMinimumHeight(100)
            self.setMaximumHeight(16777215)
            self.setMinimumWidth(0)
            self.setMaximumWidth(w)
            self.setStyleSheet("""
                MiddleToolBarWidget {
                    border-left: 1px solid #D8E6F5;
                    border-right: 1px solid #D8E6F5;
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 #FAFCFF, stop:1 #F2F7FD);
                }
            """)

        for i in range(self.layout.count()):
            item = self.layout.itemAt(i)
            if item and item.widget() and isinstance(item.widget(), QFrame):
                item.widget().setFrameShape(
                    QFrame.Shape.VLine if is_horizontal else QFrame.Shape.HLine)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dot_color = QColor("#A8C5E6")
        painter.setBrush(dot_color)
        painter.setPen(Qt.PenStyle.NoPen)

        w = self.width()
        h = self.height()

        if not self._is_horizontal_panels:
            cx = w // 2
            for dy in [8, 14, 20]:
                painter.drawEllipse(cx - 1, dy, 3, 3)
            for dy in [h - 22, h - 16, h - 10]:
                painter.drawEllipse(cx - 1, dy, 3, 3)
        else:
            cy = h // 2
            for dx in [8, 14, 20]:
                painter.drawEllipse(dx, cy - 1, 3, 3)
            for dx in [w - 22, w - 16, w - 10]:
                painter.drawEllipse(dx, cy - 1, 3, 3)

    # ------------------------------------------------------------------
    # Ratio helpers
    # ------------------------------------------------------------------

    def get_ratio(self) -> float:
        return self._ratio

    def set_ratio(self, ratio: float) -> None:
        self._ratio = ratio
        if hasattr(self, "segmented_control") and self.segmented_control:
            self.segmented_control.blockSignals(True)
            if abs(ratio - 0.5) < 0.08:
                self.segmented_control.set_current_index(0)
            elif abs(ratio - 0.7) < 0.08:
                self.segmented_control.set_current_index(1)
            elif abs(ratio - 0.3) < 0.08:
                self.segmented_control.set_current_index(2)
            self.segmented_control.blockSignals(False)

    # ------------------------------------------------------------------
    # Mouse drag
    # ------------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            if self._is_horizontal_panels:
                self._drag_start_pos = event.globalPosition().y()
                self._start_left_size = self._left_panel.height()
                self._start_right_size = self._right_panel.height()
            else:
                self._drag_start_pos = event.globalPosition().x()
                self._start_left_size = self._left_panel.width()
                self._start_right_size = self._right_panel.width()
            self._push_split_cursor()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            curr_pos = (event.globalPosition().y() if self._is_horizontal_panels
                        else event.globalPosition().x())
            delta = curr_pos - self._drag_start_pos
            total_size = self._start_left_size + self._start_right_size
            if total_size == 0:
                return

            new_left = max(50, min(self._start_left_size + delta, total_size - 50))
            self._ratio = new_left / total_size

            parent_layout = self.parentWidget().layout() if self.parentWidget() else None
            if parent_layout:
                parent_layout.setStretch(0, int(self._ratio * 1000))
                parent_layout.setStretch(2, int((1 - self._ratio) * 1000))

            self.panel_ratio_changed.emit(self._ratio)
            event.accept()
        else:
            self._push_split_cursor()
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            # Restore cursor only if mouse left the widget
            if not self.rect().contains(event.position().toPoint()):
                self._pop_split_cursor()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    # ------------------------------------------------------------------
    # Populate buttons
    # ------------------------------------------------------------------

    def populate(self, toolbar_def: ToolbarDef, command_executor, main_window) -> None:
        while self.layout.count():
            item = self.layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        if not self._is_horizontal_panels:
            self.layout.addStretch(1)

        for tb_item in toolbar_def.items:
            if tb_item.item_type == "separator":
                line = QFrame()
                line.setFrameShape(
                    QFrame.Shape.VLine if self._is_horizontal_panels else QFrame.Shape.HLine)
                line.setFrameShadow(QFrame.Shadow.Sunken)
                # Buttons inside the splitter must NOT override the cursor
                line.unsetCursor()
                self.layout.addWidget(line)
            elif tb_item.item_type == "button":
                btn = QToolButton()
                # Do NOT set a custom cursor - inherit SplitHCursor from parent
                btn.unsetCursor()
                icon = get_action_icon(tb_item.command_id, tb_item.icon_name)
                btn.setIcon(icon)

                cmd_id = tb_item.command_id
                cmd_info = (main_window.command_registry.get_info(cmd_id)
                            if cmd_id and hasattr(main_window, "command_registry")
                            else None)

                if cmd_id:
                    btn.clicked.connect(lambda _, c=cmd_id: command_executor(c))

                tooltip = tb_item.tooltip or tb_item.label_override
                if not tooltip and cmd_info:
                    tooltip = cmd_info.description
                if not tooltip:
                    tooltip = cmd_id

                if tooltip:
                    from atbcmder.core.i18n import tr
                    btn.setToolTip(tr(tooltip))

                btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                self.layout.addWidget(btn)

        if not self._is_horizontal_panels:
            self.layout.addStretch(4)
        else:
            self.layout.addStretch()

    # ------------------------------------------------------------------
    # Apply appearance
    # ------------------------------------------------------------------

    def apply_appearance(self, cfg) -> None:
        self._last_cfg = cfg
        button_size = cfg.get("middle_toolbar", "button_size", default=24)
        icon_size = cfg.get("middle_toolbar", "icon_size", default=16)
        flat_buttons = cfg.get("middle_toolbar", "flat_buttons", default=True)
        show_captions = cfg.get("middle_toolbar", "show_captions", default=False)

        if self._is_horizontal_panels:
            self.setFixedHeight(button_size + 10)
            self.setMinimumWidth(100)
            self.setMaximumWidth(16777215)
            self.setMinimumHeight(0)
            self.setMaximumHeight(button_size + 10)
        else:
            w = button_size + 10
            self.setFixedWidth(w)
            self.setMinimumHeight(100)
            self.setMaximumHeight(16777215)
            self.setMinimumWidth(0)
            self.setMaximumWidth(w)

        for i in range(self.layout.count()):
            item = self.layout.itemAt(i)
            w = item.widget()
            if isinstance(w, QToolButton):
                w.setIconSize(QSize(icon_size, icon_size))
                w.setFixedSize(QSize(button_size, button_size))
                # Must NOT set PointingHandCursor - keep inheriting SplitHCursor
                w.unsetCursor()
                w.setToolButtonStyle(
                    Qt.ToolButtonStyle.ToolButtonTextUnderIcon if show_captions
                    else Qt.ToolButtonStyle.ToolButtonIconOnly)
                if flat_buttons:
                    w.setStyleSheet(
                        "QToolButton { border: none; background: transparent;"
                        " border-radius: 4px; }"
                        " QToolButton:hover { background: rgba(0,122,255,0.12); }")
                else:
                    w.setStyleSheet(
                        "QToolButton { border: 1px solid #D2E3F4; border-radius: 4px;"
                        " background: #FFFFFF; }"
                        " QToolButton:hover { background: #EBF3FC; }")
