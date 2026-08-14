from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QBoxLayout, QToolButton, QFrame, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QMouseEvent

from atbcmder.core.toolbar_manager import ToolbarDef
from atbcmder.ui.utils import get_action_icon
from atbcmder.ui.segmented_control import MacSegmentedControl
from atbcmder.core.theme_manager import ThemeManager

class MiddleToolBarWidget(QWidget):
    panel_ratio_changed = Signal(float)

    def __init__(self, left_panel: QWidget, right_panel: QWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self._left_panel = left_panel
        self._right_panel = right_panel
        self._is_horizontal_panels = False
        self._last_cfg = None
        
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setFixedWidth(40)
        self.setMinimumHeight(100)
        
        self.layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self.layout.setContentsMargins(2, 2, 2, 2)
        self.layout.setSpacing(2)
        
        self._dragging = False
        self._drag_start_pos = 0
        self._start_left_size = 0
        self._start_right_size = 0
        self._ratio = 0.5

        # macOS Segmented Control integration for stylish theme
        self.segmented_control = MacSegmentedControl(items=["50:50", "70:30", "30:70"], parent=self)
        self.segmented_control.selection_changed.connect(self._on_segmented_selection_changed)
        self.layout.addWidget(self.segmented_control)

        try:
            ThemeManager.instance().theme_changed.connect(self._update_theme_style)
        except Exception:
            pass

        self._update_theme_style()

    def _on_segmented_selection_changed(self, index: int) -> None:
        ratios = [0.5, 0.7, 0.3]
        if 0 <= index < len(ratios):
            ratio = ratios[index]
            self.set_ratio(ratio)
            parent_layout = self.parentWidget().layout() if self.parentWidget() else None
            if parent_layout:
                parent_layout.setStretch(0, int(ratio * 1000))
                parent_layout.setStretch(2, int((1 - ratio) * 1000))
            self.panel_ratio_changed.emit(ratio)

    def _update_theme_style(self, theme: str | None = None) -> None:
        current_theme = theme or ThemeManager.instance().get_theme()
        if current_theme == "stylish":
            self.segmented_control.show()
        else:
            self.segmented_control.hide()
        if self._last_cfg:
            self.apply_appearance(self._last_cfg)

    def set_horizontal_panels_mode(self, is_horizontal: bool) -> None:
        self._is_horizontal_panels = is_horizontal
        dir_mode = QBoxLayout.Direction.LeftToRight if is_horizontal else QBoxLayout.Direction.TopToBottom
        self.layout.setDirection(dir_mode)
        
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        if is_horizontal:
            self.setCursor(Qt.CursorShape.SplitVCursor)
            self.setFixedHeight(36)
            self.setMinimumWidth(100)
            self.setMaximumWidth(16777215)
            self.setMinimumHeight(0)
            self.setMaximumHeight(36)
            self.setStyleSheet("""
                MiddleToolBarWidget {
                    border-top: 1px solid rgba(128, 128, 128, 0.2);
                    border-bottom: 1px solid rgba(128, 128, 128, 0.3);
                    background: transparent;
                }
            """)
        else:
            self.setCursor(Qt.CursorShape.SplitHCursor)
            w = 40
            if ThemeManager.instance().get_theme() == "stylish" and hasattr(self, "segmented_control") and self.segmented_control.isVisible():
                w = 110
            self.setFixedWidth(w)
            self.setMinimumHeight(100)
            self.setMaximumHeight(16777215)
            self.setMinimumWidth(0)
            self.setMaximumWidth(w)
            self.setStyleSheet("""
                MiddleToolBarWidget {
                    border-left: 1px solid rgba(128, 128, 128, 0.2);
                    border-right: 1px solid rgba(128, 128, 128, 0.3);
                    background: transparent;
                }
            """)

        for i in range(self.layout.count()):
            item = self.layout.itemAt(i)
            if item and item.widget() and isinstance(item.widget(), QFrame):
                item.widget().setFrameShape(QFrame.Shape.VLine if is_horizontal else QFrame.Shape.HLine)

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
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            curr_pos = event.globalPosition().y() if self._is_horizontal_panels else event.globalPosition().x()
            delta = curr_pos - self._drag_start_pos
            total_size = self._start_left_size + self._start_right_size
            if total_size == 0:
                return
                
            new_left_size = self._start_left_size + delta
            new_left_size = max(50, min(new_left_size, total_size - 50))
            
            self._ratio = new_left_size / total_size
            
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
            w = item.widget()
            if w and w is not self.segmented_control:
                w.deleteLater()
            elif w:
                w.setParent(None)
                
        if not self._is_horizontal_panels:
            self.layout.addStretch(1)
                
        for tb_item in toolbar_def.items:
            if tb_item.item_type == "separator":
                line = QFrame()
                line.setFrameShape(QFrame.Shape.VLine if self._is_horizontal_panels else QFrame.Shape.HLine)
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

        if hasattr(self, "segmented_control") and self.segmented_control:
            self.layout.addWidget(self.segmented_control)
                
        if not self._is_horizontal_panels:
            self.layout.addStretch(4)
        else:
            self.layout.addStretch()

    def apply_appearance(self, cfg) -> None:
        self._last_cfg = cfg
        button_size = cfg.get("middle_toolbar", "button_size", default=24)
        icon_size = cfg.get("middle_toolbar", "icon_size", default=16)
        flat_buttons = cfg.get("middle_toolbar", "flat_buttons", default=True)
        show_captions = cfg.get("middle_toolbar", "show_captions", default=False)
        
        is_stylish = ThemeManager.instance().get_theme() == "stylish"

        if self._is_horizontal_panels:
            self.setFixedHeight(button_size + 6)
            self.setMinimumWidth(100)
            self.setMaximumWidth(16777215)
            self.setMinimumHeight(0)
            self.setMaximumHeight(button_size + 6)
        else:
            w = button_size + 6
            if is_stylish and hasattr(self, "segmented_control") and self.segmented_control.isVisible():
                w = max(w, 110)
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
                w.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon if show_captions else Qt.ToolButtonStyle.ToolButtonIconOnly)
                if flat_buttons:
                    w.setStyleSheet("QToolButton { border: none; background: transparent; } QToolButton:hover { background: rgba(128,128,128,0.2); }")
                else:
                    w.setStyleSheet("QToolButton { border: 1px solid gray; border-radius: 2px; background: #e0e0e0; }")

