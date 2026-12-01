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

from atbcmder.ui.utils import _is_dark_mode
from atbcmder.core.theme_metrics import font_px, insets, space


class CenteredFooterBar(QWidget):
    """A footer bar with three distinct sections: left, center, and right.

    The center container (containing page/slide navigation and jump controls)
    is guaranteed to be placed at the exact mathematical horizontal center
    of the footer bar, regardless of asymmetric widths of left or right content.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Without this a QWidget subclass ignores its stylesheet background.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(32)
        self._updating_theme = False

        # 1. Left container
        self.left_box = QWidget(self)
        self.left_box.setObjectName("FooterLeftBox")
        self.left_layout = QHBoxLayout(self.left_box)
        self.left_layout.setContentsMargins(*insets("md", "none", "xs", "none"))
        self.left_layout.setSpacing(space("sm"))

        # 2. Center container (page/slide jump controls)
        self.center_box = QWidget(self)
        self.center_box.setObjectName("FooterCenterBox")
        self.center_layout = QHBoxLayout(self.center_box)
        self.center_layout.setContentsMargins(0, 0, 0, 0)
        self.center_layout.setSpacing(space("sm"))

        # 3. Right container (metrics, word count, slider, etc.)
        self.right_box = QWidget(self)
        self.right_box.setObjectName("FooterRightBox")
        self.right_layout = QHBoxLayout(self.right_box)
        self.right_layout.setContentsMargins(*insets("xs", "none", "md", "none"))
        self.right_layout.setSpacing(space("sm"))
        self.right_layout.addStretch(1)
        self.apply_theme()

    def apply_theme(self) -> None:
        """Apply native macOS styling to footer bar and status labels."""
        if getattr(self, "_updating_theme", False):
            return
        self._updating_theme = True
        try:
            dark = _is_dark_mode()
            if dark:
                bg = "#1e1e20"
                border = "rgba(255, 255, 255, 0.08)"
                text_col = "#98989d"
            else:
                bg = "#fbfbfd"
                border = "rgba(0, 0, 0, 0.08)"
                text_col = "#57606a"

            style = (
                f"CenteredFooterBar, QWidget#DocumentFooter, QWidget#PresentationFooter, QWidget#EpubFooter {{"
                f"  background-color: {bg};"
                f"  border-top: 1px solid {border};"
                f"  min-height: 32px;"
                f"}}"
                f"QWidget#FooterLeftBox, QWidget#FooterCenterBox, QWidget#FooterRightBox {{"
                f"  background: transparent;"
                f"}}"
                f"QLabel {{"
                f"  font-size: {font_px('footnote')}px;"
                f"  color: {text_col};"
                f"}}"
            )
            if self.styleSheet() != style:
                self.setStyleSheet(style)
        finally:
            self._updating_theme = False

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
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self.apply_theme()
        self.do_layout()
