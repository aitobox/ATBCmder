"""
Full-window spotlight overlay for interactive tutorial.

Renders a translucent mask over the entire window, hollows out the target
control with a rounded cutout, paints a glowing accent border, positions
the TutorialCard adjacent to the target, and controls event passing/absorption
between observe and interactive modes.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPainterPath,
    QPen,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import QApplication, QWidget
import shiboken6

from atbcmder.ui.theme_binding import bind_style
from atbcmder.ui.tutorial.tutorial_card import TutorialCard
from atbcmder.core.theme_metrics import font_px

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


class NativeMenuHighlight(QWidget):
    """
    Floating highlight badge rendered directly over the macOS native menu bar item.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.ToolTip,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._enable_cocoa_mouse_transparency()

    def _enable_cocoa_mouse_transparency(self) -> None:
        """Ensure the Cocoa NSWindow ignores all mouse events so clicks pass to the menu bar."""
        import sys
        if sys.platform != "darwin":
            return
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app is None or app.platformName() != "cocoa":
            return
        try:
            win_id = int(self.winId())
            if win_id <= 4096:
                return
            import objc
            ns_view = objc.objc_object(c_void_p=win_id)
            ns_win = ns_view.window()
            if ns_win is not None:
                ns_win.setIgnoresMouseEvents_(True)
                return
        except Exception as exc:  # Fall back to the AppKit window scan below.
            logger.debug("Direct NSView mouse-transparency setup failed: %s", exc)
        try:
            from AppKit import NSApplication
            ns_app = NSApplication.sharedApplication()
            for win in ns_app.windows():
                content_view = win.contentView()
                if content_view is not None:
                    try:
                        import objc
                        if int(objc.pyobjc_id(content_view)) == win_id:
                            win.setIgnoresMouseEvents_(True)
                            return
                    except Exception as exc:  # Try the next window.
                        logger.debug("AppKit window match failed during overlay setup: %s", exc)
        except Exception as exc:
            logger.warning("AppKit mouse-transparency fallback failed: %s", exc)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.ignore()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.ignore()

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        # Soft outer glow
        p.setPen(QPen(QColor(59, 130, 246, 120), 4.0))
        p.drawRoundedRect(rect, 6.0, 6.0)
        # Sharp accent border
        p.setPen(QPen(QColor(59, 130, 246, 240), 2.0))
        p.setBrush(QColor(59, 130, 246, 40))
        p.drawRoundedRect(rect, 6.0, 6.0)


class TutorialOverlay(QWidget):
    """
    Spotlight overlay widget masking the main interface and highlighting target elements.
    """

    outside_clicked = Signal(QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TutorialOverlay")

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        # StrongFocus so keyPressEvent reaches us when in observe mode
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        self.target_rect: Optional[QRect] = None
        self.mode: str = "observe"
        self.placement: str = "auto"
        self._padding: int = 6
        self._corner_radius: float = 8.0
        self._reminder_active: bool = False
        self._pressed_in_target: bool = False
        self._pressed_target_widget: Optional[QWidget] = None
        self._native_highlight: Optional[NativeMenuHighlight] = None
        self._is_native_menu_target: bool = False
        # Optional separate rect for card positioning; when set, reposition_card
        # uses this instead of target_rect for calculating callout placement,
        # while target_rect still controls the spotlight cutout highlight.
        self._card_anchor_rect: Optional[QRect] = None

        # Floating callout card
        self.card = TutorialCard(self)

        # Toast label for observe-mode hotkey intercept warnings
        from PySide6.QtWidgets import QLabel
        self._toast_label: Optional[QLabel] = None

        if parent is not None:
            parent.installEventFilter(self)
            self.setGeometry(parent.rect())

        self.reposition_card()

    def showEvent(self, event: QEvent) -> None:
        """Grab keyboard focus in observe mode so we can intercept danger keys."""
        super().showEvent(event)
        if self.mode == "observe":
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def hideEvent(self, event: QEvent) -> None:
        super().hideEvent(event)
        if self._native_highlight is not None:
            self._native_highlight.hide()

    def closeEvent(self, event: QEvent) -> None:
        super().closeEvent(event)
        if self._native_highlight is not None:
            self._native_highlight.close()
            self._native_highlight = None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Keep overlay geometry synchronized with parent widget."""
        if watched is self.parentWidget() and event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            parent = self.parentWidget()
            if parent:
                self.setGeometry(parent.rect())
                self.reposition_card()
                if self._is_native_menu_target and self._native_highlight and self.target_rect:
                    parent_win = self.parentWidget() or self
                    global_x = parent_win.mapToGlobal(QPoint(self.target_rect.x(), 0)).x()
                    self._native_highlight.move(global_x - 4, 0)
        return super().eventFilter(watched, event)

    def set_target_rect(
        self,
        rect: QRect | None,
        mode: str = "observe",
        placement: str = "auto",
        card_anchor_rect: QRect | None = None,
    ) -> None:
        """
        Set target rectangle to highlight, interaction mode, and card placement hint.

        :param rect: Target widget rectangle in overlay coordinates, or None for center.
        :param mode: 'observe' (clicks absorbed) or 'interactive' (clicks forwarded).
        :param placement: 'auto', 'top', 'bottom', 'left', 'right', or 'center'.
        :param card_anchor_rect: Optional separate rect for card positioning. When
            provided, reposition_card uses this rect for calculating callout position
            while *rect* still controls the spotlight cutout. Useful when the highlight
            target is a small button but card positioning should reference the parent
            widget row to maintain consistent vertical placement across sibling targets.
        """
        self.target_rect = rect
        self.mode = mode
        self.placement = placement
        self._card_anchor_rect = card_anchor_rect
        self._pressed_in_target = False
        self._pressed_target_widget = None

        is_native_menu = (
            rect is not None
            and rect.bottom() <= 0
            and rect.top() >= -300
            and rect.right() > 0
        )
        self._is_native_menu_target = is_native_menu

        if is_native_menu:
            import sys
            if sys.platform == "darwin":
                if self._native_highlight is None:
                    self._native_highlight = NativeMenuHighlight()
                parent_win = self.parentWidget() or self
                global_x = parent_win.mapToGlobal(QPoint(rect.x(), 0)).x()
                pad_x = 4
                self._native_highlight.setGeometry(
                    global_x - pad_x,
                    0,
                    rect.width() + pad_x * 2,
                    max(rect.height(), 26),
                )
                self._native_highlight.show()
                self._native_highlight.raise_()
                self._native_highlight._enable_cocoa_mouse_transparency()
        else:
            if self._native_highlight is not None:
                self._native_highlight.hide()

        self.reposition_card()
        self.update()
        # Grab keyboard focus in observe mode so keyPressEvent can intercept
        # destructive shortcuts (F5/F6/F7/F8/Delete) before MainWindow acts on them.
        if mode == "observe" and self.isVisible():
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def clear_target(self) -> None:
        """
        Reset target rectangle, center the card, and return to default observe mode.
        """
        self.target_rect = None
        self.mode = "observe"
        self.placement = "center"
        self._is_native_menu_target = False
        self._card_anchor_rect = None
        self._pressed_in_target = False
        self._pressed_target_widget = None
        if self._native_highlight is not None:
            self._native_highlight.hide()
        self.reposition_card()
        self.update()

    def reposition_card(self) -> None:
        """
        Calculate the optimal position for the callout card and clamp within overlay boundaries.

        Uses _card_anchor_rect (if set) for positioning calculations instead of
        target_rect, so the highlight can point at a specific small widget while
        the card stays vertically stable relative to a larger parent widget row.
        """
        self.card.adjustSize()
        cw = self.card.width()
        ch = self.card.height()

        ow = self.width()
        oh = self.height()
        margin = 16
        gap = 12

        # Use anchor rect for card placement if available, otherwise fall back
        # to target_rect. The anchor rect is typically the parent widget row
        # (e.g. the entire fkeys bar) while target_rect is the individual button.
        positioning_rect = self._card_anchor_rect or self.target_rect

        if positioning_rect is None or self.placement == "center":
            x = (ow - cw) // 2
            y = (oh - ch) // 2
        else:
            pad = self._padding
            padded_rect = positioning_rect.adjusted(-pad, -pad, pad, pad)

            chosen = self.placement
            if chosen == "auto":
                space_bottom = oh - padded_rect.bottom() - gap - margin
                space_top = padded_rect.top() - gap - margin
                space_right = ow - padded_rect.right() - gap - margin
                space_left = padded_rect.left() - gap - margin

                if space_bottom >= ch:
                    chosen = "bottom"
                elif space_top >= ch:
                    chosen = "top"
                elif space_right >= cw:
                    chosen = "right"
                elif space_left >= cw:
                    chosen = "left"
                else:
                    spaces = {
                        "bottom": space_bottom,
                        "top": space_top,
                        "right": space_right,
                        "left": space_left,
                    }
                    chosen = max(spaces, key=spaces.get)

            if chosen == "bottom":
                x = padded_rect.center().x() - cw // 2
                y = padded_rect.bottom() + gap
            elif chosen == "top":
                x = padded_rect.center().x() - cw // 2
                if self._card_anchor_rect is not None:
                    # When using an anchor rect (e.g. the full fkeys bar for
                    # individual button highlights), fix the card's vertical
                    # center to the midpoint of the space above the anchor.
                    # This keeps the card position perfectly stable regardless
                    # of varying card heights across sibling steps.
                    available_top = margin
                    available_bottom = padded_rect.top() - gap
                    center_y = (available_top + available_bottom) // 2
                    y = center_y - ch // 2
                else:
                    y = padded_rect.top() - gap - ch
            elif chosen == "right":
                x = padded_rect.right() + gap
                y = padded_rect.center().y() - ch // 2
            elif chosen == "left":
                x = padded_rect.left() - gap - cw
                y = padded_rect.center().y() - ch // 2
            else:  # center
                x = (ow - cw) // 2
                y = (oh - ch) // 2

        # Clamp within overlay boundaries
        min_x = margin
        max_x = max(margin, ow - cw - margin)
        min_y = margin
        max_y = max(margin, oh - ch - margin)

        clamped_x = max(min_x, min(x, max_x))
        clamped_y = max(min_y, min(y, max_y))

        self.card.move(int(clamped_x), int(clamped_y))
        self.card.show()
        self.card.raise_()

    def resize(self, *args) -> None:
        """Override resize to ensure card is repositioned even if unshown."""
        super().resize(*args)
        self.reposition_card()

    def setGeometry(self, *args) -> None:
        """Override setGeometry to ensure card is repositioned even if unshown."""
        super().setGeometry(*args)
        self.reposition_card()

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Handle resize to re-clamp and reposition the callout card."""
        super().resizeEvent(event)
        self.reposition_card()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Draw full-screen dark mask, target rounded cutout, and glowing accent border."""
        if self.rect().isEmpty():
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Translucent dark mask
        mask_color = QColor(15, 23, 42, 175)

        if self.target_rect is None or not self.target_rect.isValid():
            painter.fillRect(self.rect(), mask_color)
            return

        # Target is outside / above the window (native macOS menu bar item)
        if self._is_native_menu_target:
            painter.fillRect(self.rect(), mask_color)

            center_x = float(self.target_rect.center().x())
            beacon_w = 40.0
            arrow_w = 14.0
            arrow_h = 7.0

            # Glowing accent line at the top border directly under the native menu item
            painter.fillRect(QRectF(center_x - beacon_w / 2.0, 0, beacon_w, 3.0), QColor(59, 130, 246, 220))

            # Small arrow pointing upward to the native menu item
            arrow = QPainterPath()
            arrow.moveTo(center_x - arrow_w / 2.0, arrow_h + 3.0)
            arrow.lineTo(center_x, 3.0)
            arrow.lineTo(center_x + arrow_w / 2.0, arrow_h + 3.0)
            arrow.closeSubpath()
            painter.fillPath(arrow, QColor(59, 130, 246, 240))
            return

        pad = self._padding
        radius = self._corner_radius
        padded_rect = QRectF(self.target_rect).adjusted(-pad, -pad, pad, pad)

        # Full screen path
        full_path = QPainterPath()
        full_path.addRect(QRectF(self.rect()))

        # Target cutout hole
        hole_path = QPainterPath()
        hole_path.addRoundedRect(padded_rect, radius, radius)

        mask_path = full_path.subtracted(hole_path)
        painter.fillPath(mask_path, mask_color)

        # Draw glowing accent border around the cutout
        if self._reminder_active:
            glow_color = QColor(96, 165, 250, 160)
            border_color = QColor(255, 255, 255, 250)
            border_width = 3.5
        else:
            glow_color = QColor(59, 130, 246, 80)
            border_color = QColor(59, 130, 246, 240)
            border_width = 2.5

        # Soft outer glow
        glow_pen = QPen(glow_color, border_width + 4.0)
        painter.setPen(glow_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(
            padded_rect.adjusted(-2.0, -2.0, 2.0, 2.0),
            radius + 2.0,
            radius + 2.0,
        )

        # Sharp inner accent border
        accent_pen = QPen(border_color, border_width)
        painter.setPen(accent_pen)
        painter.drawRoundedRect(padded_rect, radius, radius)

    def _is_inside_target(self, pos: QPoint) -> bool:
        """Check if local position falls within the padded target rectangle."""
        if self.target_rect is None:
            return False
        pad = self._padding
        padded_rect = self.target_rect.adjusted(-pad, -pad, pad, pad)
        return padded_rect.contains(pos)

    def close_native_highlight(self) -> None:
        """Close and discard the unparented NativeMenuHighlight overlay if open."""
        if self._native_highlight is not None:
            try:
                self._native_highlight.close()
                self._native_highlight.deleteLater()
            except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                logger.debug("Failed to close native menu highlight: %s", exc)
            self._native_highlight = None

    def _forward_mouse_event(self, event: QMouseEvent) -> None:
        """Forward mouse event to underlying widget beneath the spotlight cutout."""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        try:
            pt_global = event.globalPosition().toPoint()
            target = None
            if (
                event.type() == QEvent.Type.MouseButtonRelease
                and self._pressed_target_widget is not None
            ):
                if shiboken6.isValid(self._pressed_target_widget):
                    target = self._pressed_target_widget
                else:
                    self._pressed_target_widget = None

            if target is None:
                target = QApplication.widgetAt(pt_global)

            if target and target is not self and not self.isAncestorOf(target):
                if event.type() == QEvent.Type.MouseButtonPress:
                    self._pressed_target_widget = target
                local_pt = target.mapFromGlobal(pt_global)
                forwarded = QMouseEvent(
                    event.type(),
                    QPointF(local_pt),
                    QPointF(local_pt),
                    event.globalPosition(),
                    event.button(),
                    event.buttons(),
                    event.modifiers(),
                    event.source(),
                    event.pointingDevice(),
                )
                QApplication.sendEvent(target, forwarded)
            else:
                parent = self.parentWidget()
                if parent and parent is not self:
                    pt_in_parent = self.mapTo(parent, event.position().toPoint())
                    child = parent.childAt(pt_in_parent) or parent
                    if child and child is not self and not self.isAncestorOf(child):
                        if event.type() == QEvent.Type.MouseButtonPress:
                            self._pressed_target_widget = child
                        local_pt = child.mapFrom(parent, pt_in_parent)
                        forwarded = QMouseEvent(
                            event.type(),
                            QPointF(local_pt),
                            QPointF(local_pt),
                            event.globalPosition(),
                            event.button(),
                            event.buttons(),
                            event.modifiers(),
                            event.source(),
                            event.pointingDevice(),
                        )
                        QApplication.sendEvent(child, forwarded)
        finally:
            if event.type() == QEvent.Type.MouseButtonRelease:
                self._pressed_target_widget = None
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Handle mouse press: card clicks always have priority; forward if in target during interactive mode; absorb otherwise."""
        pos = event.position().toPoint()
        # Card interactions always have top priority to prevent target-forwarding
        # when card overlaps target geometry.
        if self.card.geometry().contains(pos):
            event.accept()
            return

        if self.mode == "interactive" and self._is_inside_target(pos):
            self._pressed_in_target = True
            self._forward_mouse_event(event)
            return

        # When target is a native menu bar item (macOS), the target_rect has
        # negative y and _is_inside_target can never match any in-window click.
        # Forward ALL non-card clicks so the user can interact with menu bar
        # dropdowns and toolbar buttons freely.
        if self.mode == "interactive" and self._is_native_menu_target:
            self._pressed_in_target = True
            self._forward_mouse_event(event)
            return

        event.accept()
        self.outside_clicked.emit(pos)
        self._trigger_reminder()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Handle mouse release: forward if in target during interactive mode; absorb otherwise."""
        pos = event.position().toPoint()
        if self._pressed_in_target:
            self._pressed_in_target = False
            self._forward_mouse_event(event)
            return

        if self.card.geometry().contains(pos):
            event.accept()
            return

        if self.mode == "interactive" and self._is_inside_target(pos):
            self._forward_mouse_event(event)
            return

        # Forward release for native menu bar targets (mirrors press handler)
        if self.mode == "interactive" and self._is_native_menu_target:
            self._forward_mouse_event(event)
            return

        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Handle mouse double-click: card clicks have priority; forward if in target during interactive mode; absorb otherwise."""
        pos = event.position().toPoint()
        if self.card.geometry().contains(pos):
            event.accept()
            return

        if self.mode == "interactive" and self._is_inside_target(pos):
            self._forward_mouse_event(event)
            return

        # Forward double-click for native menu bar targets
        if self.mode == "interactive" and self._is_native_menu_target:
            self._forward_mouse_event(event)
            return

        event.accept()
        self.outside_clicked.emit(pos)
        self._trigger_reminder()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Handle mouse move: forward if in target during interactive mode; absorb otherwise."""
        pos = event.position().toPoint()
        if self.mode == "interactive" and (self._is_inside_target(pos) or self._is_native_menu_target):
            self._forward_mouse_event(event)
            return
        event.accept()

    # Keys that trigger destructive file operations in MainWindow
    _OBSERVE_BLOCKED_KEYS = frozenset({
        Qt.Key.Key_F5,   # Copy
        Qt.Key.Key_F6,   # Move / Rename
        Qt.Key.Key_F7,   # New Folder
        Qt.Key.Key_F8,   # Delete
        Qt.Key.Key_Delete,
    })

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """
        Keyboard navigation & shortcut handling:
        - Escape exits tutorial in any mode.
        - In observe mode: Enter/Space/Right advances to next step, Left navigates back.
        - In observe mode: dangerous shortcut keys are consumed with a warning Toast.
        - Other keys are passed through to the parent window.
        """
        key = event.key()

        # Escape exits the tutorial from any step
        if key == Qt.Key.Key_Escape:
            event.accept()
            self.card.exit_requested.emit()
            return

        if self.mode == "observe":
            # Keyboard navigation in observe mode
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space, Qt.Key.Key_Right):
                event.accept()
                self.card.next_requested.emit()
                return
            if key == Qt.Key.Key_Left:
                event.accept()
                self.card.back_requested.emit()
                return

            # Intercept destructive keys
            if key in self._OBSERVE_BLOCKED_KEYS:
                event.accept()
                self._show_observe_toast()
                return

        # In interactive mode (or other keys), let the key reach MainWindow
        event.ignore()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        """Mirror keyPressEvent: consume matching releases in observe mode."""
        key = event.key()
        if key == Qt.Key.Key_Escape:
            event.accept()
            return
        if self.mode == "observe":
            if key in (
                Qt.Key.Key_Return,
                Qt.Key.Key_Enter,
                Qt.Key.Key_Space,
                Qt.Key.Key_Right,
                Qt.Key.Key_Left,
            ) or key in self._OBSERVE_BLOCKED_KEYS:
                event.accept()
                return
        event.ignore()

    def _show_observe_toast(self) -> None:
        """
        Display a brief macOS-style warning toast:
        'Please follow the tutorial step before using this shortcut.'
        Auto-hides after 1.5 s.
        """
        from atbcmder.core.i18n import tr
        from PySide6.QtWidgets import QLabel

        msg = tr("Please follow the tutorial step before using this shortcut.")

        if self._toast_label is None:
            self._toast_label = QLabel(self)
            self._toast_label.setObjectName("TutorialToast")
            self._toast_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._toast_label.setWordWrap(True)
            # A HUD-style toast: light material in Light, dark in Dark.
            bind_style(
                self._toast_label,
                "QLabel#TutorialToast {{"
                "  background: {surface};"
                "  color: {text};"
                "  border: 1px solid {separator};"
                "  border-radius: 10px;"
                "  padding: 10px 18px;"
                f"  font-size: {font_px('body')}px;"
                "}}",
            )

        self._toast_label.setText(msg)
        # Position toast at 30% from the top, centred horizontally
        w, h = self.width(), self.height()
        lw, lh = 300, 52
        self._toast_label.setGeometry((w - lw) // 2, int(h * 0.30), lw, lh)
        self._toast_label.raise_()
        self._toast_label.show()

        QTimer.singleShot(1500, self._hide_toast)

    def _hide_toast(self) -> None:
        """Hide the observe-mode warning toast."""
        if self._toast_label is not None:
            self._toast_label.hide()

    def _trigger_reminder(self) -> None:
        """Flash target border briefly to remind user when clicking outside."""
        self._reminder_active = True
        self.update()
        QTimer.singleShot(250, self._clear_reminder)

    def _clear_reminder(self) -> None:
        """Clear the reminder flash and repaint."""
        self._reminder_active = False
        self.update()
