"""
Middle ToolBar Widget acting as a vertical toolbar and a draggable splitter.
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QToolButton, QFrame, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QMouseEvent

from atbcmder.core.toolbar_manager import ToolbarDef
from atbcmder.ui.utils import get_action_icon

class MiddleToolBarWidget(QWidget):
    panel_ratio_changed = Signal(float)

    def __init__(self, left_panel: QWidget, right_panel: QWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self._left_panel = left_panel
        self._right_panel = right_panel
        
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setFixedWidth(40)
        self.setMinimumHeight(100)
        
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(2, 2, 2, 2)
        self.layout.setSpacing(2)
        
        self._dragging = False
        self._drag_start_x = 0
        self._start_left_width = 0
        self._start_right_width = 0
        self._ratio = 0.5

    def get_ratio(self) -> float:
        return self._ratio
        
    def set_ratio(self, ratio: float) -> None:
        self._ratio = ratio

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_start_x = event.globalPosition().x()
            self._start_left_width = self._left_panel.width()
            self._start_right_width = self._right_panel.width()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            delta = event.globalPosition().x() - self._drag_start_x
            total_width = self._start_left_width + self._start_right_width
            if total_width == 0:
                return
                
            new_left_width = self._start_left_width + delta
            new_left_width = max(50, min(new_left_width, total_width - 50))
            
            self._ratio = new_left_width / total_width
            
            parent_layout = self.parentWidget().layout() if self.parentWidget() else None
            if parent_layout:
                parent_layout.setStretch(0, int(self._ratio * 1000))
                parent_layout.setStretch(2, int((1 - self._ratio) * 1000))
                
            self.panel_ratio_changed.emit(self._ratio)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def populate(self, toolbar_def: ToolbarDef, command_executor, main_window) -> None:
        while self.layout.count():
            item = self.layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
                
        for tb_item in toolbar_def.items:
            if tb_item.item_type == "separator":
                line = QFrame()
                line.setFrameShape(QFrame.Shape.HLine)
                line.setFrameShadow(QFrame.Shadow.Sunken)
                self.layout.addWidget(line)
            elif tb_item.item_type == "button":
                btn = QToolButton()
                btn.setCursor(Qt.CursorShape.ArrowCursor)
                icon = get_action_icon(tb_item.command_id, tb_item.icon_name)
                btn.setIcon(icon)
                
                cmd_id = tb_item.command_id
                cmd_info = main_window.command_registry.get_info(cmd_id) if cmd_id and hasattr(main_window, 'command_registry') else None
                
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
                
        self.layout.addStretch()

    def apply_appearance(self, cfg) -> None:
        button_size = cfg.get("middle_toolbar", "button_size", default=24)
        icon_size = cfg.get("middle_toolbar", "icon_size", default=16)
        flat_buttons = cfg.get("middle_toolbar", "flat_buttons", default=True)
        show_captions = cfg.get("middle_toolbar", "show_captions", default=False)
        
        self.setFixedWidth(button_size + 6)
        
        for i in range(self.layout.count()):
            item = self.layout.itemAt(i)
            w = item.widget()
            if isinstance(w, QToolButton):
                w.setIconSize(QSize(icon_size, icon_size))
                w.setFixedSize(QSize(button_size, button_size))
                w.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon if show_captions else Qt.ToolButtonStyle.ToolButtonIconOnly)
                if flat_buttons:
                    w.setStyleSheet("QToolButton { border: none; background: transparent; } QToolButton:hover { background: rgba(128,128,128,0.2); }")
                else:
                    w.setStyleSheet("QToolButton { border: 1px solid gray; border-radius: 2px; background: #e0e0e0; }")
