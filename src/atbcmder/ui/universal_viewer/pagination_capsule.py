"""
Apple-style Pagination Capsule for Universal Viewer panels.

Implements a unified, segmented navigation pill capsule adhering to macOS HIG:
- Frameless vector chevron navigation buttons with subtle hover/pressed states
- Clean numeric page input with hidden stepper buttons and Apple Accent Blue focus ring
- Dynamic light/dark mode adaptation with crisp typography and hairline borders
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.ui.utils import _is_dark_mode, lucide_icon
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.theme_binding import accent_fill


class PaginationSpinBox(QSpinBox):
    """Custom spinbox with automatic dynamic width based on maximum page count."""

    def setMaximum(self, max_val: int) -> None:
        super().setMaximum(max_val)
        digits = len(str(max(1, max_val)))
        target_w = max(44, 26 + digits * 8)
        self.setFixedWidth(target_w)


class PaginationCapsule(QFrame):
    """Segmented pill navigation control inspired by Apple macOS Preview / Keynote."""

    page_changed = Signal(int)
    prev_clicked = Signal()
    next_clicked = Signal()

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        item_unit_name: str = "Page",  # "Page" or "Slide"
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PaginationCapsule")
        self._item_unit_name = item_unit_name

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(*insets("xxs"))
        self._layout.setSpacing(space("xxs"))

        # 1. Previous button
        self.prev_btn = QPushButton(self)
        self.prev_btn.setObjectName("PaginationPrevBtn")
        self.prev_btn.setFixedSize(24, 22)
        self.prev_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.prev_btn.setAutoDefault(False)
        self.prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prev_btn.setEnabled(False)
        self.prev_btn.clicked.connect(self.prev_clicked)
        self._layout.addWidget(self.prev_btn)

        # 2. Page / Slide number spinbox
        self.page_spin = PaginationSpinBox(self)
        self.page_spin.setObjectName("PaginationSpin")
        self.page_spin.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(1)
        self.page_spin.setValue(1)
        self.page_spin.setFixedHeight(22)
        self.page_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_spin.setKeyboardTracking(False)
        self.page_spin.valueChanged.connect(self.page_changed)
        self._layout.addWidget(self.page_spin)

        # 3. Total pages / slides label
        self.total_lbl = QLabel("/ 1", self)
        self.total_lbl.setObjectName("PaginationTotalLabel")
        self.total_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self._layout.addWidget(self.total_lbl)

        # 4. Next button
        self.next_btn = QPushButton(self)
        self.next_btn.setObjectName("PaginationNextBtn")
        self.next_btn.setFixedSize(24, 22)
        self.next_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.next_btn.setAutoDefault(False)
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.setEnabled(False)
        self.next_btn.clicked.connect(self.next_clicked)
        self._layout.addWidget(self.next_btn)

        self.setFixedHeight(26)
        self.update_tooltips()
        self.apply_theme()

    def update_tooltips(self) -> None:
        """Update localized tooltips and keyboard shortcut hints."""
        if self._item_unit_name == "Slide":
            prev_tip = tr("Previous Slide") + " (PageUp)"
            next_tip = tr("Next Slide") + " (PageDown)"
            spin_tip = tr("Slide Number")
        else:
            prev_tip = tr("Previous Page") + " (PageUp)"
            next_tip = tr("Next Page") + " (PageDown)"
            spin_tip = tr("Page Number")

        self.prev_btn.setToolTip(prev_tip)
        self.next_btn.setToolTip(next_tip)
        self.page_spin.setToolTip(spin_tip)

    def set_current_page(self, page_num: int) -> None:
        """Set current page without emitting extra signals."""
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(page_num)
        self.page_spin.blockSignals(False)

    def set_total_pages(self, total_pages: int) -> None:
        """Update maximum range and dynamically adjust input box width."""
        total = max(1, total_pages)
        self.page_spin.blockSignals(True)
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(total)
        self.page_spin.blockSignals(False)
        self.total_lbl.setText("/ %d" % total)

        # Adapt width for 1-99, 100-999, 1000+
        digits = len(str(total))
        w = max(44, 26 + digits * 8)
        self.page_spin.setFixedWidth(w)

    def set_nav_enabled(self, can_prev: bool, can_next: bool) -> None:
        """Enable or disable previous/next navigation buttons."""
        self.prev_btn.setEnabled(can_prev)
        self.next_btn.setEnabled(can_next)

    def apply_theme(self) -> None:
        """Apply Apple HIG styling adapted to light / dark mode."""
        if getattr(self, "_updating_theme", False):
            return
        self._updating_theme = True
        try:
            dark = _is_dark_mode()

            # Update vector icons with appropriate tint
            icon_prev = lucide_icon("chevron-left", 14)
            if icon_prev:
                self.prev_btn.setIcon(icon_prev)
                self.prev_btn.setIconSize(QSize(14, 14))

            icon_next = lucide_icon("chevron-right", 14)
            if icon_next:
                self.next_btn.setIcon(icon_next)
                self.next_btn.setIconSize(QSize(14, 14))

            if dark:
                # Apple macOS Dark Mode palette
                style = (
                    "QFrame#PaginationCapsule {"
                    "  background-color: rgba(255, 255, 255, 0.08);"
                    "  border: 1px solid rgba(255, 255, 255, 0.12);"
                    "  border-radius: 6px;"
                    "}"
                    "QPushButton#PaginationPrevBtn, QPushButton#PaginationNextBtn {"
                    "  border: none;"
                    "  border-radius: 4px;"
                    "  background-color: transparent;"
                    "  padding: 0px;"
                    "  margin: 0px;"
                    "}"
                    "QPushButton#PaginationPrevBtn:hover, QPushButton#PaginationNextBtn:hover {"
                    "  background-color: rgba(255, 255, 255, 0.14);"
                    "}"
                    "QPushButton#PaginationPrevBtn:pressed, QPushButton#PaginationNextBtn:pressed {"
                    "  background-color: rgba(255, 255, 255, 0.24);"
                    "}"
                    "QPushButton#PaginationPrevBtn:disabled, QPushButton#PaginationNextBtn:disabled {"
                    "  background-color: transparent;"
                    "}"
                    "QSpinBox#PaginationSpin {"
                    "  background-color: #2c2c2e;"
                    "  border: 1px solid rgba(255, 255, 255, 0.16);"
                    "  border-radius: 4px;"
                    "  padding: 0px 2px;"
                    f"  font-size: {font_px('footnote')}px;"
                    "  font-weight: 500;"
                    "  color: #f5f5f7;"
                    f"  selection-background-color: {accent_fill()};"
                    "  selection-color: #ffffff;"
                    "}"
                    "QSpinBox#PaginationSpin:focus {"
                    f"  border: 1.5px solid {accent_fill()};"
                    "  background-color: #363638;"
                    "}"
                    "QSpinBox#PaginationSpin::up-button, QSpinBox#PaginationSpin::down-button {"
                    "  width: 0px;"
                    "  height: 0px;"
                    "  border: none;"
                    "}"
                    "QLabel#PaginationTotalLabel {"
                    "  color: #98989d;"
                    f"  font-size: {font_px('footnote')}px;"
                    "  font-weight: 500;"
                    "  padding-left: 2px;"
                    "  padding-right: 4px;"
                    "  background: transparent;"
                    "}"
                )
            else:
                # Apple macOS Light Mode palette
                style = (
                    "QFrame#PaginationCapsule {"
                    "  background-color: rgba(0, 0, 0, 0.04);"
                    "  border: 1px solid rgba(0, 0, 0, 0.08);"
                    "  border-radius: 6px;"
                    "}"
                    "QPushButton#PaginationPrevBtn, QPushButton#PaginationNextBtn {"
                    "  border: none;"
                    "  border-radius: 4px;"
                    "  background-color: transparent;"
                    "  padding: 0px;"
                    "  margin: 0px;"
                    "}"
                    "QPushButton#PaginationPrevBtn:hover, QPushButton#PaginationNextBtn:hover {"
                    "  background-color: rgba(0, 0, 0, 0.07);"
                    "}"
                    "QPushButton#PaginationPrevBtn:pressed, QPushButton#PaginationNextBtn:pressed {"
                    "  background-color: rgba(0, 0, 0, 0.15);"
                    "}"
                    "QPushButton#PaginationPrevBtn:disabled, QPushButton#PaginationNextBtn:disabled {"
                    "  background-color: transparent;"
                    "}"
                    "QSpinBox#PaginationSpin {"
                    "  background-color: #ffffff;"
                    "  border: 1px solid rgba(0, 0, 0, 0.14);"
                    "  border-radius: 4px;"
                    "  padding: 0px 2px;"
                    f"  font-size: {font_px('footnote')}px;"
                    "  font-weight: 500;"
                    "  color: #1d1d1f;"
                    f"  selection-background-color: {accent_fill()};"
                    "  selection-color: #ffffff;"
                    "}"
                    "QSpinBox#PaginationSpin:focus {"
                    f"  border: 1.5px solid {accent_fill()};"
                    "  background-color: #ffffff;"
                    "}"
                    "QSpinBox#PaginationSpin::up-button, QSpinBox#PaginationSpin::down-button {"
                    "  width: 0px;"
                    "  height: 0px;"
                    "  border: none;"
                    "}"
                    "QLabel#PaginationTotalLabel {"
                    "  color: #6e6e73;"
                    f"  font-size: {font_px('footnote')}px;"
                    "  font-weight: 500;"
                    "  padding-left: 2px;"
                    "  padding-right: 4px;"
                    "  background: transparent;"
                    "}"
                )
            if self.styleSheet() != style:
                self.setStyleSheet(style)
        finally:
            self._updating_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self.apply_theme()
