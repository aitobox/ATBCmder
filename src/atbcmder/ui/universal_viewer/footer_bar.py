"""
CenteredFooterBar — Three-section footer toolbar with exact horizontal centering.

Used across Universal Viewer panels (DocumentPanel, PresentationPanel, EpubPanel)
to host page/slide navigation controls in the exact center while cleanly
flanking left status indicators and right metadata metrics.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QResizeEvent, QShowEvent
from PySide6.QtWidgets import QHBoxLayout, QWidget


class CenteredFooterBar(QWidget):
    """A footer bar with three distinct sections: left, center, and right.

    The center container (containing page/slide navigation and jump controls)
    is guaranteed to be placed at the exact mathematical horizontal center
    of the footer bar, regardless of asymmetric widths of left or right content.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(32)

        # 1. Left container
        self.left_box = QWidget(self)
        self.left_box.setObjectName("FooterLeftBox")
        self.left_layout = QHBoxLayout(self.left_box)
        self.left_layout.setContentsMargins(8, 0, 4, 0)
        self.left_layout.setSpacing(6)

        # 2. Center container (page/slide jump controls)
        self.center_box = QWidget(self)
        self.center_box.setObjectName("FooterCenterBox")
        self.center_layout = QHBoxLayout(self.center_box)
        self.center_layout.setContentsMargins(0, 0, 0, 0)
        self.center_layout.setSpacing(6)

        # 3. Right container (metrics, word count, slider, etc.)
        self.right_box = QWidget(self)
        self.right_box.setObjectName("FooterRightBox")
        self.right_layout = QHBoxLayout(self.right_box)
        self.right_layout.setContentsMargins(4, 0, 8, 0)
        self.right_layout.setSpacing(6)
        self.right_layout.addStretch(1)

    def do_layout(self) -> None:
        """Position center_box at exact center, with left_box and right_box flanking it."""
        self.center_layout.activate()
        w = self.width()
        h = self.height()
        cw = self.center_box.sizeHint().width()
        ch = min(h, max(1, self.center_box.sizeHint().height()))
        cx = max(0, (w - cw) // 2)
        cy = max(0, (h - ch) // 2)

        self.center_box.setGeometry(cx, cy, cw, ch)
        self.left_box.setGeometry(0, 0, max(0, cx), h)
        rx = cx + cw
        self.right_box.setGeometry(rx, 0, max(0, w - rx), h)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.do_layout()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.do_layout()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        self.do_layout()
