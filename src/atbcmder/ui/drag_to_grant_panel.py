"""Floating drag-to-grant permission panel.

Visual design: matches the screenshot pattern (UU Remote style).

Layout
------
┌─────────────────────────────────── 300px ──┐
│  ⬆️  将"ATBCmder"拖到上面的列表中以完成授权    [✕] │  ← header bar (blue arrow + text + close)
├──────────────────────────────────────────────┤
│                                              │
│          ┌──────────────────────┐            │  ← draggable card (shadow, rounded)
│          │  [  App Icon 48×48 ] │            │
│          │     ATBCmder         │            │
│          └──────────────────────┘            │
│                                              │
└──────────────────────────────────────────────┘

States
------
- IDLE       : Card shows app icon, user can drag.
- DRAGGED    : Drag session started; a polling timer checks has_full_disk_access()
               every 1 s for up to 60 s.
- GRANTED    : Poll succeeded; card turns green, shows "已授权 ✓", fades out after 1.5 s.
- DISMISSED  : User clicked ✕; panel closes immediately.

Signal contract
---------------
drag_completed — emitted when a Cocoa drag session is successfully initiated.
granted        — emitted when FDA is detected as active (after polling).
dismissed      — emitted when the panel is closed by the user (without grant).
"""
from __future__ import annotations

import sys

from PySide6.QtCore import (
    QPropertyAnimation,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.i18n import tr
from ..platform.macos_drag_grant import (
    begin_drag_to_grant,
    get_app_bundle_path,
    is_drag_grant_available,
)


# ---------------------------------------------------------------------------
# Rounded card widget (the draggable app card)
# ---------------------------------------------------------------------------

class _AppCard(QWidget):
    """White rounded card containing the draggable app icon."""

    drag_started = Signal()

    def __init__(self, icon_px: QPixmap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_px = icon_px
        self._drag_threshold = 6
        self._press_pos = None
        self.setFixedSize(220, 72)
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

        # Drop shadow
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setOffset(0, 2)
        shadow.setColor(QColor(0, 0, 0, 45))
        self.setGraphicsEffect(shadow)

        # Layout
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(12)

        self._icon_lbl = QLabel()
        self._icon_lbl.setPixmap(
            icon_px.scaled(48, 48, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        )
        self._icon_lbl.setFixedSize(48, 48)
        layout.addWidget(self._icon_lbl, 0)

        self._name_lbl = QLabel("ATBCmder")
        self._name_lbl.setStyleSheet("font-size: 14px; font-weight: 500; color: #1d1d1f;")
        layout.addWidget(self._name_lbl, 1)

    # --- Paint rounded white background ---
    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(1, 1, -1, -1), 12, 12)
        painter.fillPath(path, QColor("#ffffff"))

    # --- Drag handling ---
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._press_pos = None
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._press_pos is not None
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            delta = (event.position().toPoint() - self._press_pos).manhattanLength()
            if delta >= self._drag_threshold:
                self._press_pos = None
                self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
                success = begin_drag_to_grant(self, event)
                if success:
                    self.drag_started.emit()
        super().mouseMoveEvent(event)

    def set_granted(self) -> None:
        """Switch the card to green "granted" state."""
        self._name_lbl.setText(tr("Authorized ✓"))
        self._name_lbl.setStyleSheet(
            "font-size: 14px; font-weight: 600; color: #1a7f37;"
        )
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))


# ---------------------------------------------------------------------------
# Main floating panel
# ---------------------------------------------------------------------------

class DragToGrantPanel(QWidget):
    """Always-on-top floating drag-to-grant panel.

    Visual design matches the macOS UU Remote pattern: a header bar with
    a blue upward arrow and instruction text, followed by a draggable card
    showing the app icon.
    """

    #: Emitted when a Cocoa drag session is successfully initiated.
    drag_completed = Signal()
    #: Emitted when Full Disk Access is detected as granted (after polling).
    granted = Signal()
    #: Emitted when the user closes the panel without granting.
    dismissed = Signal()

    # Polling parameters
    _POLL_INTERVAL_MS = 1000
    _POLL_MAX_COUNT = 60   # Give up after 60 s

    def __init__(
        self,
        permission_name: str = "Full Disk Access",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._permission_name = permission_name
        self._poll_count = 0
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(self._POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll_fda)

        self._setup_ui()
        self._position_on_screen()

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    @staticmethod
    def is_supported() -> bool:
        """Return True if the drag-to-grant flow is available on this machine."""
        return is_drag_grant_available()

    # ------------------------------------------------------------------
    # Private: UI construction
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        self.setObjectName("DragToGrantPanel")
        self.setFixedWidth(300)

        # Outer layout — no margins (the inner container supplies them)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Inner container (painted with rounded corners + drop shadow)
        self._container = _RoundedContainer(self)
        outer.addWidget(self._container)
        shadow = QGraphicsDropShadowEffect(self._container)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(0, 0, 0, 55))
        self._container.setGraphicsEffect(shadow)

        inner = QVBoxLayout(self._container)
        inner.setContentsMargins(0, 0, 0, 14)
        inner.setSpacing(0)

        # ── Header bar ──────────────────────────────────────────────────
        self._header = QWidget()
        self._header.setObjectName("header")
        self._header.setStyleSheet(
            "#header { background: transparent; }"
        )
        hdr_layout = QHBoxLayout(self._header)
        hdr_layout.setContentsMargins(12, 10, 8, 10)
        hdr_layout.setSpacing(6)

        arrow = QLabel("⬆")
        arrow.setStyleSheet("font-size: 16px; color: #1a73e8;")
        arrow.setFixedWidth(20)
        hdr_layout.addWidget(arrow, 0)

        perm_display = tr(self._permission_name)
        self._lbl_instruction = QLabel(
            tr('Drag "ATBCmder" into the list above\nto complete authorization')
        )
        self._lbl_instruction.setStyleSheet(
            "font-size: 12px; color: #1d1d1f; line-height: 1.4;"
        )
        self._lbl_instruction.setWordWrap(True)
        hdr_layout.addWidget(self._lbl_instruction, 1)

        btn_close = QPushButton("✕")
        btn_close.setFixedSize(22, 22)
        btn_close.setStyleSheet(
            "QPushButton { background: transparent; border: none; "
            "color: #8e8e93; font-size: 13px; border-radius: 11px; }"
            "QPushButton:hover { background: #e5e5ea; color: #1d1d1f; }"
        )
        btn_close.clicked.connect(self._on_dismiss)
        hdr_layout.addWidget(btn_close, 0, Qt.AlignmentFlag.AlignTop)

        inner.addWidget(self._header)

        # ── Divider ─────────────────────────────────────────────────────
        divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #e5e5ea;")
        inner.addWidget(divider)
        inner.addSpacing(12)

        # ── Draggable app card ───────────────────────────────────────────
        icon_px = self._load_app_icon()
        self._card = _AppCard(icon_px, self._container)
        self._card.drag_started.connect(self._on_drag_started)

        card_row = QHBoxLayout()
        card_row.setContentsMargins(0, 0, 0, 0)
        card_row.addStretch()
        card_row.addWidget(self._card)
        card_row.addStretch()
        inner.addLayout(card_row)

        self.adjustSize()

    def _load_app_icon(self) -> QPixmap:
        """Return a 64×64 pixmap for the ATBCmder app icon."""
        # 1. Qt window icon (set by the app itself)
        app_icon = QApplication.windowIcon()
        if not app_icon.isNull():
            px = app_icon.pixmap(64, 64)
            if not px.isNull():
                return px

        # 2. NSWorkspace icon for the .app bundle (PyObjC)
        try:
            import AppKit
            bundle_path = get_app_bundle_path()
            if bundle_path:
                ns_icon = AppKit.NSWorkspace.sharedWorkspace().iconForFile_(
                    str(bundle_path)
                )
                tiff = ns_icon.TIFFRepresentation()
                if tiff:
                    from PySide6.QtCore import QByteArray
                    px = QPixmap()
                    px.loadFromData(QByteArray(bytes(tiff)), "TIFF")
                    if not px.isNull():
                        return px
        except Exception:
            pass

        # 3. Blank fallback
        px = QPixmap(64, 64)
        px.fill(QColor("#e5e5ea"))
        return px

    def _position_on_screen(self) -> None:
        """Place the panel in the lower-centre of the primary screen."""
        screen = QApplication.primaryScreen()
        if screen:
            geom = screen.availableGeometry()
            # Position in the lower third of the screen so it's near the
            # System Settings window without covering the full list area
            self.move(
                geom.center().x() - self.width() // 2,
                geom.bottom() - self.height() - 80,
            )

    # ------------------------------------------------------------------
    # Private: state transitions
    # ------------------------------------------------------------------

    def _on_drag_started(self) -> None:
        """Called when the user successfully initiates a drag session."""
        self.drag_completed.emit()
        # Start polling for FDA grant
        self._poll_count = 0
        self._poll_timer.start()

    def _poll_fda(self) -> None:
        """Periodic check for Full Disk Access having been granted."""
        from ..platform.macos_sandbox import has_full_disk_access

        self._poll_count += 1
        if has_full_disk_access():
            self._poll_timer.stop()
            self._show_granted()
        elif self._poll_count >= self._POLL_MAX_COUNT:
            # Give up silently — user can still close manually
            self._poll_timer.stop()

    def _show_granted(self) -> None:
        """Switch to granted state and fade out."""
        self._card.set_granted()
        self._lbl_instruction.setText(tr("Full Disk Access granted. Please restart ATBCmder."))
        self._lbl_instruction.setStyleSheet(
            "font-size: 12px; color: #1a7f37; font-weight: 500;"
        )
        self.granted.emit()
        # Fade out after 1.5 s
        QTimer.singleShot(1500, self._fade_out)

    def _fade_out(self) -> None:
        anim = QPropertyAnimation(self, b"windowOpacity", self)
        anim.setDuration(400)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.finished.connect(self.close)
        anim.start()

    def _on_dismiss(self) -> None:
        self._poll_timer.stop()
        self.dismissed.emit()
        self.close()

    # ------------------------------------------------------------------
    # Panel dragging (move the panel on background drag)
    # ------------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._panel_drag_pos = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            event.buttons() & Qt.MouseButton.LeftButton
            and hasattr(self, "_panel_drag_pos")
        ):
            self.move(event.globalPosition().toPoint() - self._panel_drag_pos)
        super().mouseMoveEvent(event)


# ---------------------------------------------------------------------------
# Internal: rounded container for the panel background
# ---------------------------------------------------------------------------

class _RoundedContainer(QWidget):
    """Semi-opaque rounded-rectangle background for the floating panel."""

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect(), 14, 14)
        painter.fillPath(path, QColor("#f5f5f7"))
        painter.setPen(QColor("#d1d1d6"))
        painter.drawPath(path)
