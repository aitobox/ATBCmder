"""
Generic macOS-style EmptyStateWidget for empty lists, search results, and queues.
"""
from __future__ import annotations

import weakref

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QSizePolicy
from shiboken6 import isValid as shiboken_is_valid

from ..core.config import Config
from ..core.theme_manager import ThemeManager
from ..utils.qt_utils import safe_disconnect
from .icons import get_symbol_icon
from .typography import font_for
from atbcmder.core.theme_metrics import insets, space


class EmptyStateWidget(QWidget):
    """
    A lightweight, elegant placeholder widget shown when lists, trees, or searches are empty.
    """
    action_clicked = Signal()

    def __init__(
        self,
        title: str,
        description: str = "",
        icon_name: str = "empty_box",
        action_text: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setObjectName("EmptyStateWidget")
        self._icon_name = icon_name
        self._icon_size = 40

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(*insets("xxl"))
        layout.setSpacing(space("md"))

        # Icon
        self.icon_label = QLabel(self)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.icon_label)

        # Title
        self.title_label = QLabel(title, self)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)

        # Description
        self.desc_label = QLabel(description, self)
        self.desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc_label.setWordWrap(True)
        if not description:
            self.desc_label.hide()
        layout.addWidget(self.desc_label)

        # Action button
        self.action_btn = QPushButton(action_text, self)
        self.action_btn.clicked.connect(self.action_clicked.emit)
        if not action_text:
            self.action_btn.hide()
        layout.addWidget(self.action_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        self._apply_theme()

        widget_ref = weakref.ref(self)
        connected = {"active": True}

        def _on_theme(_theme: str) -> None:
            widget = widget_ref()
            if widget is not None and shiboken_is_valid(widget):
                widget._apply_theme()

        def _disconnect_theme(*_args: object) -> None:
            if not connected["active"]:
                return
            connected["active"] = False
            safe_disconnect(ThemeManager.instance().theme_changed, _on_theme)

        self._theme_slot = _on_theme
        self._disconnect_theme = _disconnect_theme
        ThemeManager.instance().theme_changed.connect(self._theme_slot)
        self.destroyed.connect(_disconnect_theme)

    def _apply_theme(self) -> None:
        """Apply current theme tokens and scalable typography to labels and icon."""
        if not shiboken_is_valid(self):
            return
        tokens = ThemeManager.instance().tokens()
        try:
            base_size = int(Config().get("ui", "font_size", default=14))
        except (TypeError, ValueError):
            base_size = 14
        self.title_label.setFont(font_for("heading", base_size))
        self.title_label.setStyleSheet(f"color: {tokens.text}; font-weight: 600;")
        self.desc_label.setFont(font_for("caption", base_size))
        self.desc_label.setStyleSheet(f"color: {tokens.secondary};")
        self.set_icon(self._icon_name, size=self._icon_size)

    def cleanup(self) -> None:
        """Disconnect theme listeners prior to teardown."""
        if hasattr(self, "_disconnect_theme"):
            self._disconnect_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange, QEvent.Type.FontChange):
            self._apply_theme()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.cleanup()
        super().closeEvent(event)

    def set_icon(self, icon_name: str, size: int = 40) -> None:
        self._icon_name = icon_name
        self._icon_size = size
        icon = get_symbol_icon(icon_name, size=size)
        pix = icon.pixmap(size, size)
        self.icon_label.setPixmap(pix)

    def set_text(self, title: str, description: str = "") -> None:
        self.title_label.setText(title)
        self.desc_label.setText(description)
        self.desc_label.setVisible(bool(description))
