from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QBoxLayout, QHBoxLayout, QToolButton, QFrame, QSizePolicy, QApplication
)
from PySide6.QtCore import QEvent, QPointF, Qt, Signal, QSize
from PySide6.QtGui import QColor, QIcon, QMouseEvent, QPainter, QPixmap, QPolygonF
from shiboken6 import isValid as shiboken_is_valid

from atbcmder.core.i18n import tr, on_language_changed
from atbcmder.core.toolbar_manager import ToolbarDef
from atbcmder.ui.utils import get_action_icon
from atbcmder.ui.segmented_control import MacSegmentedControl
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.rich_tooltip import attach_rich_tooltip, update_rich_tooltip
from atbcmder.ui.tooltip_registry import get_tooltip_data
from atbcmder.core.theme_metrics import insets, space

# Minimum hit target for toolbar buttons (Apple HIG: at least 24pt on macOS).
MIN_HIT_TARGET = 24
_BUTTON_BORDER = 1
_BUTTON_PADDING = 1

# Copy and Move point from the active panel to the target panel (#451). Only the
# default icons get the arrow; a user-chosen icon is left exactly as configured.
_DIRECTIONAL_DEFAULT_ICONS = {"cm_Copy": "edit-copy", "cm_Move": "edit-cut"}
DIRECTIONS = ("left", "right", "up", "down")


def directional_accessible_name(command_id: str, direction: str) -> str:
    """Accessible name that names the target panel, e.g. 'Copy to right panel'."""
    names = {
        ("cm_Copy", "right"): tr("Copy to right panel"),
        ("cm_Copy", "left"): tr("Copy to left panel"),
        ("cm_Copy", "down"): tr("Copy to bottom panel"),
        ("cm_Copy", "up"): tr("Copy to top panel"),
        ("cm_Move", "right"): tr("Move to right panel"),
        ("cm_Move", "left"): tr("Move to left panel"),
        ("cm_Move", "down"): tr("Move to bottom panel"),
        ("cm_Move", "up"): tr("Move to top panel"),
    }
    return names.get((command_id, direction), "")


def _paint_direction_badge(painter: QPainter, size: int, direction: str, color: QColor, outline: QColor) -> None:
    """Draw a small arrow badge on the edge of a *size* x *size* icon facing *direction*."""
    badge = max(8, round(size * 0.46))
    margin = 0
    if direction == "right":
        x, y = size - badge - margin, size - badge - margin
    elif direction == "left":
        x, y = margin, size - badge - margin
    elif direction == "down":
        x, y = (size - badge) / 2, size - badge - margin
    else:
        x, y = (size - badge) / 2, margin
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(outline)
    painter.drawEllipse(QPointF(x + badge / 2, y + badge / 2), badge / 2, badge / 2)
    painter.setBrush(color)
    inner = badge * 0.82
    painter.drawEllipse(QPointF(x + badge / 2, y + badge / 2), inner / 2, inner / 2)
    cx, cy, r = x + badge / 2, y + badge / 2, badge * 0.24
    points = {
        "right": [(cx + r, cy), (cx - r * 0.7, cy - r), (cx - r * 0.7, cy + r)],
        "left": [(cx - r, cy), (cx + r * 0.7, cy - r), (cx + r * 0.7, cy + r)],
        "down": [(cx, cy + r), (cx - r, cy - r * 0.7), (cx + r, cy - r * 0.7)],
        "up": [(cx, cy - r), (cx - r, cy + r * 0.7), (cx + r, cy + r * 0.7)],
    }[direction]
    painter.setBrush(outline)
    painter.drawPolygon(QPolygonF([QPointF(px, py) for px, py in points]))


def directional_icon(base: QIcon, size: int, direction: str, color: QColor, outline: QColor) -> QIcon:
    """Return *base* with an arrow badge facing *direction*, at 1x and 2x."""
    icon = QIcon()
    for scale in (1, 2):
        px = size * scale
        pixmap = QPixmap(px, px)
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        base.paint(painter, 0, 0, size, size)
        _paint_direction_badge(painter, size, direction, color, outline)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


class MiddleToolBar(QWidget):
    """
    Middle toolbar component containing synchronization and panel swap buttons.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(space("xxs"))

        self.btn_equal_left = QToolButton(self)
        self.btn_equal_left.setText("=")
        self.btn_equal_left.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_equal_left.setAutoRaise(True)

        self.btn_equal_right = QToolButton(self)
        self.btn_equal_right.setText("=")
        self.btn_equal_right.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_equal_right.setAutoRaise(True)

        self.btn_swap = QToolButton(self)
        self.btn_swap.setText("<>")
        self.btn_swap.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_swap.setAutoRaise(True)

        attach_rich_tooltip(self.btn_equal_left, "mid_equal")
        attach_rich_tooltip(self.btn_equal_right, "mid_equal")
        attach_rich_tooltip(self.btn_swap, "mid_swap")

        layout.addWidget(self.btn_equal_left)
        layout.addWidget(self.btn_swap)
        layout.addWidget(self.btn_equal_right)

    def retranslate_ui(self, _lang: str = "") -> None:
        update_rich_tooltip(self.btn_equal_left, "mid_equal")
        update_rich_tooltip(self.btn_equal_right, "mid_equal")
        update_rich_tooltip(self.btn_swap, "mid_swap")


class MiddleToolBarWidget(QWidget):
    """
    Middle column/row divider widget between the two file panels.
    """

    panel_ratio_changed = Signal(float)

    # The cursor we always want while the mouse is inside this widget
    _SPLIT_CURSOR_H = Qt.CursorShape.SplitHCursor
    _SPLIT_CURSOR_V = Qt.CursorShape.SplitVCursor
    _DOT_COLOR_DARK = QColor("#636366")
    _DOT_COLOR_LIGHT = QColor("#8AABCC")
    _GRIP_START_OFFSETS = (8, 14, 20)
    _GRIP_END_OFFSETS = (22, 16, 10)

    def __init__(self, left_panel: QWidget | None = None, right_panel: QWidget | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._left_panel = left_panel
        self._right_panel = right_panel
        self._is_horizontal_panels = False
        self._last_cfg = None
        self._last_toolbar_def = None
        self._last_command_executor = None
        self._last_main_window = None
        self._direction = ""
        self.setMouseTracking(True)
        self.setCursor(self._SPLIT_CURSOR_H)
        self.setFixedWidth(32)
        self.setMinimumHeight(100)

        self.layout = QBoxLayout(QBoxLayout.Direction.TopToBottom, self)
        self.layout.setContentsMargins(*insets("xxs", "xs"))
        self.layout.setSpacing(space("xxs"))

        self._dragging = False
        self._drag_ratio_changed = False
        self._drag_start_ratio = 0.5
        self._drag_start_pos = 0
        self._start_left_size = 0
        self._start_right_size = 0
        self._ratio = 0.5
        self._update_tooltip()
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        if parent is None:
            self._unsub_i18n = on_language_changed(self.retranslate_ui)
        else:
            self._unsub_i18n = lambda: None
        self.destroyed.connect(self._on_destroyed)

    def _on_destroyed(self, *_: object) -> None:
        self._stop_drag()
        self._unsub_i18n()
        try:
            ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
        except (RuntimeError, TypeError):
            pass

    def _update_tooltip(self) -> None:
        if self._is_horizontal_panels:
            self.setToolTip(tr("Double-click to equalize panel heights (5:5)"))
        else:
            self.setToolTip(tr("Double-click to equalize panel widths (5:5)"))

    def retranslate_ui(self, _lang: str = "") -> None:
        try:
            self._update_tooltip()
            if hasattr(self, "btn_equal_left"):
                update_rich_tooltip(self.btn_equal_left, "mid_equal")
            if hasattr(self, "btn_equal_right"):
                update_rich_tooltip(self.btn_equal_right, "mid_equal")
            if hasattr(self, "btn_swap"):
                update_rich_tooltip(self.btn_swap, "mid_swap")
            if (getattr(self, "_last_toolbar_def", None) is not None
                    and getattr(self, "_last_command_executor", None) is not None):
                self.populate(self._last_toolbar_def, self._last_command_executor, self._last_main_window)
                if self._last_cfg is not None:
                    self.apply_appearance(self._last_cfg)
        except RuntimeError:
            pass

    _on_language_changed = retranslate_ui

    def _on_theme_changed(self, _theme: str) -> None:
        if not shiboken_is_valid(self):
            return
        self.set_horizontal_panels_mode(self._is_horizontal_panels)
        if self._last_cfg is not None and getattr(self, "_last_toolbar_def", None) is None:
            self.apply_appearance(self._last_cfg)
        self.update_direction(force=True)
        self.update()

    # ------------------------------------------------------------------
    # Visual appearance
    # ------------------------------------------------------------------

    def set_horizontal_panels_mode(self, is_horizontal: bool) -> None:
        self._is_horizontal_panels = is_horizontal
        self._direction = ""
        self._update_tooltip()
        self.setCursor(
            self._SPLIT_CURSOR_V if is_horizontal else self._SPLIT_CURSOR_H
        )
        dir_mode = (QBoxLayout.Direction.LeftToRight if is_horizontal
                    else QBoxLayout.Direction.TopToBottom)
        self.layout.setDirection(dir_mode)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        is_dark = ThemeManager.instance().is_dark()
        tokens = ThemeManager.instance().tokens()
        border_color = tokens.separator if ThemeManager.instance().get_theme() == "stylish" else ("#38383A" if is_dark else "#D8DFE8")

        if is_horizontal:
            self.setFixedHeight(32)
            self.setMinimumWidth(100)
            self.setMaximumWidth(16777215)
            self.setMinimumHeight(0)
            self.setMaximumHeight(32)
            bg_grad = (
                "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2C2C2E, stop:1 #242426)"
                if is_dark else
                "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FAFBFD, stop:1 #EEF2F7)"
            )
            self.setStyleSheet(f"""
                MiddleToolBarWidget {{
                    border-top: 1px solid {border_color};
                    border-bottom: 1px solid {border_color};
                    background: {bg_grad};
                }}
            """)
        else:
            w = 32
            if (ThemeManager.instance().get_theme() == "stylish"
                    and hasattr(self, "segmented_control")
                    and self.segmented_control.isVisible()):
                w = 110
            self.setFixedWidth(w)
            self.setMinimumHeight(100)
            self.setMaximumHeight(16777215)
            self.setMinimumWidth(0)
            self.setMaximumWidth(w)
            bg_grad = (
                "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2C2C2E, stop:1 #242426)"
                if is_dark else
                "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FAFBFD, stop:1 #EEF2F7)"
            )
            self.setStyleSheet(f"""
                MiddleToolBarWidget {{
                    border-left: 1px solid {border_color};
                    border-right: 1px solid {border_color};
                    background: {bg_grad};
                }}
            """)

        if ThemeManager.instance().get_theme() == "stylish":
            self.setStyleSheet(f"MiddleToolBarWidget {{ background: {tokens.window}; border: none; }}")

        # If toolbar was previously populated, re-populate to properly adjust layout and stretches for orientation
        if getattr(self, "_last_toolbar_def", None) is not None and getattr(self, "_last_command_executor", None) is not None:
            self.populate(self._last_toolbar_def, self._last_command_executor, self._last_main_window)
            if self._last_cfg is not None:
                self.apply_appearance(self._last_cfg)
        else:
            for i in range(self.layout.count()):
                item = self.layout.itemAt(i)
                if item and item.widget():
                    w = item.widget()
                    if isinstance(w, QToolButton):
                        w.setCursor(Qt.CursorShape.PointingHandCursor)
                    elif isinstance(w, QFrame):
                        w.setFrameShape(
                            QFrame.Shape.VLine if is_horizontal else QFrame.Shape.HLine)
                        w.unsetCursor()

        for btn in self.findChildren(QToolButton):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        w = self.width()
        h = self.height()
        dirty = event.rect() if event is not None else self.rect()

        if not self._is_horizontal_panels:
            draw_first = dirty.top() <= 24 and dirty.bottom() >= 7
            draw_last = dirty.top() <= h - 6 and dirty.bottom() >= h - 23
            if not (draw_first or draw_last):
                return
        else:
            draw_first = dirty.left() <= 24 and dirty.right() >= 7
            draw_last = dirty.left() <= w - 6 and dirty.right() >= w - 23
            if not (draw_first or draw_last):
                return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(
            self._DOT_COLOR_DARK if ThemeManager.instance().is_dark() else self._DOT_COLOR_LIGHT
        )
        painter.setPen(Qt.PenStyle.NoPen)

        if not self._is_horizontal_panels:
            cx = w // 2 - 1
            if draw_first:
                for dy in self._GRIP_START_OFFSETS:
                    painter.drawEllipse(cx, dy, 3, 3)
            if draw_last:
                for offset in self._GRIP_END_OFFSETS:
                    painter.drawEllipse(cx, h - offset, 3, 3)
        else:
            cy = h // 2 - 1
            if draw_first:
                for dx in self._GRIP_START_OFFSETS:
                    painter.drawEllipse(dx, cy, 3, 3)
            if draw_last:
                for offset in self._GRIP_END_OFFSETS:
                    painter.drawEllipse(w - offset, cy, 3, 3)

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

    def equalize_panels(self) -> None:
        """Reset both panels to an equal 5:5 (50:50) split ratio."""
        self._stop_drag()
        self.set_ratio(0.5)
        parent_layout = self.parentWidget().layout() if self.parentWidget() else None
        if parent_layout:
            parent_layout.setStretch(0, 500)
            parent_layout.setStretch(2, 500)
        self.panel_ratio_changed.emit(self._ratio)

    def _is_interactive_child_at(self, pos) -> bool:
        child = self.childAt(pos)
        while child is not None and child is not self:
            if isinstance(child, (QToolButton, MacSegmentedControl)):
                return True
            child = child.parentWidget()
        return False

    # ------------------------------------------------------------------
    # Mouse drag & double-click
    # ------------------------------------------------------------------

    def _start_drag(self, event: QMouseEvent) -> None:
        if not self._dragging:
            self._dragging = True
            self._drag_ratio_changed = False
            self._drag_start_ratio = self._ratio
            if self._is_horizontal_panels:
                self._drag_start_pos = event.globalPosition().y()
                self._start_left_size = self._left_panel.height() if self._left_panel is not None else 0
                self._start_right_size = self._right_panel.height() if self._right_panel is not None else 0
            else:
                self._drag_start_pos = event.globalPosition().x()
                self._start_left_size = self._left_panel.width() if self._left_panel is not None else 0
                self._start_right_size = self._right_panel.width() if self._right_panel is not None else 0
            QApplication.setOverrideCursor(
                self._SPLIT_CURSOR_V if self._is_horizontal_panels else self._SPLIT_CURSOR_H
            )

    def _stop_drag(self) -> None:
        if self._dragging:
            self._dragging = False
            self._drag_ratio_changed = False
            QApplication.restoreOverrideCursor()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._start_drag(event)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._stop_drag()
            if not self._is_interactive_child_at(event.position().toPoint()):
                self.equalize_panels()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            curr_pos = (event.globalPosition().y() if self._is_horizontal_panels
                        else event.globalPosition().x())
            delta = curr_pos - self._drag_start_pos
            total_size = self._start_left_size + self._start_right_size
            if total_size <= 0:
                return

            new_left = max(50, min(self._start_left_size + delta, total_size - 50))
            new_ratio = new_left / total_size
            if new_ratio != self._ratio:
                self._ratio = new_ratio
                self._drag_ratio_changed = True

            parent_layout = self.parentWidget().layout() if self.parentWidget() else None
            if parent_layout is not None:
                left_stretch = int(self._ratio * 1000)
                right_stretch = int((1 - self._ratio) * 1000)
                if (
                    not hasattr(parent_layout, "stretch")
                    or parent_layout.stretch(0) != left_stretch
                    or parent_layout.stretch(2) != right_stretch
                ):
                    parent_layout.setStretch(0, left_stretch)
                    parent_layout.setStretch(2, right_stretch)

            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            should_emit = self._drag_ratio_changed and self._ratio != self._drag_start_ratio
            self._stop_drag()
            if should_emit:
                self.panel_ratio_changed.emit(self._ratio)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def hideEvent(self, event) -> None:
        self._stop_drag()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self._stop_drag()
        self._unsub_i18n()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Populate buttons
    # ------------------------------------------------------------------

    def populate(self, toolbar_def: ToolbarDef, command_executor, main_window) -> None:
        self._last_toolbar_def = toolbar_def
        self._last_command_executor = command_executor
        self._last_main_window = main_window

        while self.layout.count():
            item = self.layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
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
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                cfg = getattr(main_window, "_cfg", None) or self._last_cfg
                icon_sz = 24
                if cfg:
                    icon_sz = int(cfg.get("middle_toolbar", "icon_size", default=24))
                icon = get_action_icon(tb_item.command_id, tb_item.icon_name, size=icon_sz)
                btn.setIcon(icon)
                default_icon = _DIRECTIONAL_DEFAULT_ICONS.get(tb_item.command_id or "")
                if default_icon and tb_item.icon_name == default_icon and not tb_item.icon_path:
                    btn.setProperty("directionalCommand", tb_item.command_id)
                    btn._directional_base_icon = icon  # type: ignore[attr-defined]

                cmd_id = tb_item.command_id
                cmd_info = (main_window.command_registry.get_info(cmd_id)
                            if cmd_id and hasattr(main_window, "command_registry")
                            else None)

                if cmd_id:
                    btn.clicked.connect(lambda _, c=cmd_id: command_executor(c))
                    data = get_tooltip_data(cmd_id)
                    if data:
                        attach_rich_tooltip(btn, data)

                tooltip = tb_item.tooltip or tb_item.label_override
                if not tooltip and cmd_info:
                    tooltip = cmd_info.description
                if not tooltip:
                    tooltip = cmd_id

                if not getattr(btn, "_rich_tooltip_data", None) and tooltip:
                    from atbcmder.ui.tooltip_registry import TooltipData
                    attach_rich_tooltip(
                        btn,
                        TooltipData(
                            title=tr(tooltip),  # i18n: dynamic
                            description="",
                            shortcut="",
                            doc_url="https://cmder.aitobox.com/docs",
                        ),
                    )

                btn.setToolTip("")

                btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                self.layout.addWidget(btn)

        if not self._is_horizontal_panels:
            self.layout.addStretch(4)
        else:
            self.layout.addStretch()
        self._direction = ""
        self.update_direction()

    # ------------------------------------------------------------------
    # Copy / Move direction (#451)
    # ------------------------------------------------------------------

    def _active_and_target(self) -> tuple[QWidget | None, QWidget | None]:
        left, right = self._left_panel, self._right_panel
        if right is not None and getattr(right, "is_active", False) and not getattr(left, "is_active", False):
            return right, left
        return left, right

    def transfer_direction(self) -> str:
        """Screen direction from the active panel to the target panel."""
        active, target = self._active_and_target()
        if (active is not None and target is not None and active.isVisible() and target.isVisible()
                and active.width() > 0 and target.width() > 0):
            a = active.mapToGlobal(active.rect().center())
            t = target.mapToGlobal(target.rect().center())
            dx, dy = t.x() - a.x(), t.y() - a.y()
            if dx or dy:
                if abs(dx) >= abs(dy):
                    return "right" if dx > 0 else "left"
                return "down" if dy > 0 else "up"
        left_is_active = active is self._left_panel
        if self._is_horizontal_panels:
            return "down" if left_is_active else "up"
        forward = "left" if self.isRightToLeft() else "right"
        backward = "right" if forward == "left" else "left"
        return forward if left_is_active else backward

    def directional_buttons(self) -> list[QToolButton]:
        return [b for b in self.findChildren(QToolButton) if b.property("directionalCommand")]

    def update_direction(self, *, force: bool = False) -> None:
        """Point the Copy and Move icons at the target panel. Instant, no animation."""
        if not shiboken_is_valid(self):
            return
        direction = self.transfer_direction()
        if direction == self._direction and not force:
            return
        self._direction = direction
        tokens = ThemeManager.instance().tokens()
        color = QColor(tokens.accent)
        outline = QColor(tokens.surface)
        for btn in self.directional_buttons():
            base = getattr(btn, "_directional_base_icon", None)
            if base is None:
                continue
            size = max(16, btn.iconSize().width())
            btn.setIcon(directional_icon(base, size, direction, color, outline))
            btn.setProperty("transferDirection", direction)
            btn.setAccessibleName(directional_accessible_name(btn.property("directionalCommand"), direction))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.LayoutDirectionChange:
            self.update_direction()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.update_direction()

    # ------------------------------------------------------------------
    # Apply appearance
    # ------------------------------------------------------------------

    def apply_appearance(self, cfg) -> None:
        self._last_cfg = cfg
        # Prefer bar_size (set by the Toolbar settings page); fall back to the legacy
        # button_size key that was used before the settings page was unified.
        bar_size = cfg.get("middle_toolbar", "bar_size", default=None)
        if bar_size is None:
            bar_size = cfg.get("middle_toolbar", "button_size", default=24)
        bar_size = int(bar_size)
        icon_size = cfg.get("middle_toolbar", "icon_size", default=24)
        icon_size = int(icon_size)

        flat_buttons = cfg.get("middle_toolbar", "flat_buttons", default=True)
        show_captions = cfg.get("middle_toolbar", "show_captions", default=False)

        # The button must hold the icon at full size: icon + 2 * (border + padding).
        # The global QToolButton style adds 3px padding; these buttons use 1px (see
        # _BUTTON_PADDING) so a 24px icon is never scaled down inside a small button.
        btn_size = max(MIN_HIT_TARGET, bar_size, icon_size + 2 * (_BUTTON_BORDER + _BUTTON_PADDING))

        if self._is_horizontal_panels:
            h = max(28, btn_size + 4)
            self.setFixedHeight(h)
            self.setMinimumWidth(100)
            self.setMaximumWidth(16777215)
            self.setMinimumHeight(0)
            self.setMaximumHeight(h)
        else:
            w = max(28, btn_size + 4)
            if (ThemeManager.instance().get_theme() == "stylish"
                    and hasattr(self, "segmented_control")
                    and self.segmented_control.isVisible()):
                w = max(w, 110)
            self.setFixedWidth(w)
            self.setMinimumHeight(100)
            self.setMaximumHeight(16777215)
            self.setMinimumWidth(0)
            self.setMaximumWidth(w)

        for i in range(self.layout.count()):
            item = self.layout.itemAt(i)
            if not item:
                continue
            w_btn = item.widget()
            if isinstance(w_btn, QToolButton):
                w_btn.setIconSize(QSize(icon_size, icon_size))
                w_btn.setFixedSize(QSize(btn_size, btn_size))
                w_btn.setToolButtonStyle(
                    Qt.ToolButtonStyle.ToolButtonTextUnderIcon if show_captions
                    else Qt.ToolButtonStyle.ToolButtonIconOnly)
                if ThemeManager.instance().get_theme() == "stylish":
                    t = ThemeManager.instance().tokens()
                    w_btn.setStyleSheet(f"QToolButton {{ border: 1px solid transparent; background: transparent; border-radius: 5px; padding: {_BUTTON_PADDING}px; }} QToolButton:hover {{ background: {t.hover}; }} QToolButton:focus {{ border-color: {t.focus}; }}")
                elif flat_buttons:
                    t = ThemeManager.instance().tokens()
                    w_btn.setStyleSheet(
                        f"QToolButton {{ border: 1px solid transparent; background: transparent; color: {t.text};"
                        f" border-radius: 4px; padding: {_BUTTON_PADDING}px; }}"
                        f" QToolButton:hover {{ background: {t.hover};"
                        f" border-color: {t.border}; }}")
                else:
                    t = ThemeManager.instance().tokens()
                    w_btn.setStyleSheet(
                        f"QToolButton {{ border: 1px solid {t.border}; border-radius: 4px;"
                        f" background: {t.surface}; color: {t.text}; padding: {_BUTTON_PADDING}px; }}"
                        f" QToolButton:hover {{ background: {t.hover}; border-color: {t.focus}; }}"
                        f" QToolButton:pressed {{ background: {t.inactive}; }}")
                w_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        for btn in self.findChildren(QToolButton):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_direction(force=True)
