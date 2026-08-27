"""
Generic macOS-style EmptyStateWidget for empty lists, search results, and queues.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon, QPalette, QColor
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QSizePolicy
from .icons import get_symbol_icon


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

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)

        # Icon
        self.icon_label = QLabel(self)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_icon(icon_name)
        layout.addWidget(self.icon_label)

        # Title
        self.title_label = QLabel(title, self)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet("font-weight: 600; font-size: 13.5px;")
        layout.addWidget(self.title_label)

        # Description
        self.desc_label = QLabel(description, self)
        self.desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc_label.setWordWrap(True)
        self.desc_label.setStyleSheet("color: #6E6E73; font-size: 12px;")
        if not description:
            self.desc_label.hide()
        layout.addWidget(self.desc_label)

        # Action button
        self.action_btn = QPushButton(action_text, self)
        self.action_btn.clicked.connect(self.action_clicked.emit)
        if not action_text:
            self.action_btn.hide()
        layout.addWidget(self.action_btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def set_icon(self, icon_name: str, size: int = 40) -> None:
        icon = get_symbol_icon(icon_name, size=size)
        pix = icon.pixmap(size, size)
        self.icon_label.setPixmap(pix)

    def set_text(self, title: str, description: str = "") -> None:
        self.title_label.setText(title)
        self.desc_label.setText(description)
        self.desc_label.setVisible(bool(description))
