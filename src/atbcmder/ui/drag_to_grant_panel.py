"""Floating drag-to-grant permission panel.

Shows a small always-on-top panel with the ATBCmder app icon.  The user
drags the icon into the System Settings Full Disk Access (or other privacy)
list to authorise the app without having to click the [+] button manually.

Usage
-----
    panel = DragToGrantPanel(permission_name="Full Disk Access", parent=None)
    panel.show()

The panel emits ``drag_completed`` when a drag session is started (we cannot
know if the drop was accepted by System Settings) and ``dismissed`` when the
user closes it.  Both signals cause the panel to hide itself.

If the Cocoa drag infrastructure is not available (non-macOS, no PyObjC,
development build without .app bundle), callers should not show this panel
and use the fallback ``open_full_disk_access_settings()`` instead.

Check ``DragToGrantPanel.is_supported()`` before constructing an instance.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, QPoint
from PySide6.QtGui import QCursor, QIcon, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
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
# Draggable icon widget
# ---------------------------------------------------------------------------

class _DraggableIconWidget(QLabel):
    """Label that starts a Cocoa NSDraggingSession on mouse-drag."""

    drag_started = Signal()

    def __init__(self, icon_pixmap: QPixmap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPixmap(icon_pixmap)
        self.setFixedSize(64, 64)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        self.setToolTip(tr("Drag this icon into the permission list above"))
        self._drag_threshold = 4
        self._press_pos: QPoint | None = None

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
                # Initiate the Cocoa drag session
                success = begin_drag_to_grant(self, event)
                if success:
                    self.drag_started.emit()
        super().mouseMoveEvent(event)


# ---------------------------------------------------------------------------
# Floating panel
# ---------------------------------------------------------------------------

class DragToGrantPanel(QWidget):
    """Always-on-top floating panel for drag-to-grant authorisation.

    The panel is frameless, always-on-top, and stays visible until the user
    drags the icon or dismisses it.
    """

    #: Emitted when a drag session is successfully initiated.
    drag_completed = Signal()
    #: Emitted when the user explicitly closes the panel.
    dismissed = Signal()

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
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._permission_name = permission_name
        self._setup_ui()
        self._center_on_screen()

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    @staticmethod
    def is_supported() -> bool:
        """Return True if the drag-to-grant flow is usable on this machine."""
        return is_drag_grant_available()

    # ------------------------------------------------------------------
    # Private: UI
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        self.setObjectName("DragToGrantPanel")
        self.setStyleSheet(
            """
            #DragToGrantPanel {
                background-color: #f5f5f7;
                border: 1px solid #c8c8c8;
                border-radius: 12px;
            }
            QLabel#title {
                font-size: 13px;
                font-weight: bold;
                color: #1d1d1f;
            }
            QLabel#subtitle {
                font-size: 11px;
                color: #6e6e73;
            }
            QPushButton#close_btn {
                background: transparent;
                border: none;
                color: #8e8e93;
                font-size: 16px;
            }
            QPushButton#close_btn:hover {
                color: #1d1d1f;
            }
            """
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 16)
        outer.setSpacing(10)

        # --- Header row (title + close button) ---
        header = QHBoxLayout()
        header.setSpacing(0)

        title_text = tr('Drag "%s" to grant access') % tr(self._permission_name)
        lbl_title = QLabel(title_text)
        lbl_title.setObjectName("title")
        lbl_title.setWordWrap(True)
        header.addWidget(lbl_title, 1)

        btn_close = QPushButton("✕")
        btn_close.setObjectName("close_btn")
        btn_close.setFixedSize(20, 20)
        btn_close.clicked.connect(self._on_dismiss)
        header.addWidget(btn_close, 0, Qt.AlignmentFlag.AlignTop)

        outer.addLayout(header)

        # --- App icon (draggable) ---
        icon_px = self._load_app_icon()
        icon_widget = _DraggableIconWidget(icon_px, self)
        icon_widget.drag_started.connect(self._on_drag_started)

        icon_row = QHBoxLayout()
        icon_row.setContentsMargins(0, 0, 0, 0)
        icon_row.addStretch()
        icon_row.addWidget(icon_widget)
        icon_row.addStretch()
        outer.addLayout(icon_row)

        # --- App name below icon ---
        lbl_app = QLabel("ATBCmder")
        lbl_app.setObjectName("subtitle")
        lbl_app.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(lbl_app)

        # --- Hint text ---
        lbl_hint = QLabel(
            tr("Drag the icon above into the permission list\nto complete authorisation.")
        )
        lbl_hint.setObjectName("subtitle")
        lbl_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_hint.setWordWrap(True)
        outer.addWidget(lbl_hint)

        # --- Separator ---
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #d2d2d7;")
        outer.addWidget(line)

        # --- Fallback link ---
        lbl_fallback = QLabel(
            '<a href="fallback" style="color:#0071e3; font-size:11px;">'
            + tr("Can't drag? Open System Settings manually…")
            + "</a>"
        )
        lbl_fallback.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_fallback.setOpenExternalLinks(False)
        lbl_fallback.linkActivated.connect(self._on_fallback)
        outer.addWidget(lbl_fallback)

        self.setFixedWidth(300)
        self.adjustSize()

    def _load_app_icon(self) -> QPixmap:
        """Return a 64×64 pixmap of the ATBCmder app icon."""
        # Try to get the icon from the running .app bundle via Qt
        app_icon = QApplication.windowIcon()
        if not app_icon.isNull():
            px = app_icon.pixmap(64, 64)
            if not px.isNull():
                return px

        # Fallback: use the bundle's icns via NSWorkspace (PyObjC)
        try:
            import AppKit
            bundle_path = get_app_bundle_path()
            if bundle_path:
                ns_icon = AppKit.NSWorkspace.sharedWorkspace().iconForFile_(
                    str(bundle_path)
                )
                ns_icon.setSize_(AppKit.NSMakeSize(64, 64))
                tiff_data = ns_icon.TIFFRepresentation()
                if tiff_data:
                    from PySide6.QtCore import QByteArray
                    ba = QByteArray(bytes(tiff_data))
                    px = QPixmap()
                    px.loadFromData(ba, "TIFF")
                    if not px.isNull():
                        return px
        except Exception:
            pass

        # Ultimate fallback: generic file icon
        return QPixmap(64, 64)

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen:
            geom = screen.availableGeometry()
            self.move(
                geom.center().x() - self.width() // 2,
                geom.center().y() - self.height() // 2,
            )

    # ------------------------------------------------------------------
    # Private: slots
    # ------------------------------------------------------------------

    def _on_drag_started(self) -> None:
        self.drag_completed.emit()
        # Brief delay so the user sees the drag start, then close
        QTimer.singleShot(800, self.close)

    def _on_dismiss(self) -> None:
        self.dismissed.emit()
        self.close()

    def _on_fallback(self) -> None:
        """Open System Settings manually as a fallback."""
        from ..platform.macos import open_full_disk_access_settings
        open_full_disk_access_settings()
        self.close()

    # Allow dragging the panel itself by its background
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and hasattr(self, "_drag_pos"):
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)
