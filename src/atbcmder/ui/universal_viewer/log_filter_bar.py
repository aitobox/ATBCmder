"""LogFilterBar — shows how many lines each severity has and hides the unwanted ones."""
from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QTextBlock
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import font_px, insets, space

from .code_viewer import CodeViewerWidget
from .log_levels import LEVELS, line_level
from .viewer_palette import ViewerPalette, viewer_palette

#: Longest time one pass over the lines may keep the window busy.
SLICE_SECONDS = 0.008


def level_colors(pal: ViewerPalette) -> dict[str, tuple[str, str]]:
    """Text and background colour of each severity; an empty background is none."""
    return {"ERROR": (pal.err_fg, pal.err_bg), "WARN": (pal.warn_fg, pal.warn_bg),
            "INFO": (pal.link_fg, ""), "DEBUG": (pal.secondary_fg, "")}


class LogFilterBar(QWidget):
    """Works through the document in short slices, also while it is still growing.

    Lines without a severity, such as stack traces, belong to the line above them.
    """

    #: Every line of the document has been looked at.
    finished = Signal()

    def __init__(self, viewer: CodeViewerWidget, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._viewer = viewer
        self._filtering = False
        self._reset()
        row = QHBoxLayout(self)
        row.setContentsMargins(*insets("md", "xxs"))
        row.setSpacing(space("sm"))
        self.chips: dict[str, QPushButton] = {}
        for level in LEVELS:
            chip = QPushButton(self)
            chip.setCheckable(True)
            chip.setChecked(True)
            chip.setAutoDefault(False)
            chip.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            chip.toggled.connect(self._restart)
            self.chips[level] = chip
            row.addWidget(chip)
        row.addStretch(1)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._work)
        self.apply_theme()
        self.retranslate_ui()
        self.hide()

    def _reset(self) -> None:
        self._next_line = 0
        self._level = ""  # severity that the next line inherits
        self._last_own = ""
        self._level_before_last = ""
        self._counts = dict.fromkeys(LEVELS, 0)

    @property
    def counts(self) -> dict[str, int]:
        return dict(self._counts)

    @property
    def is_working(self) -> bool:
        return self._timer.isActive()

    def start(self) -> None:
        """Show the bar and classify the document from its first line."""
        self.show()
        self._restart()

    def stop(self) -> None:
        """Hide the bar and forget the document, which shows every line again."""
        self._timer.stop()
        self.hide()
        for chip in self.chips.values():
            chip.blockSignals(True)
            chip.setChecked(True)
            chip.blockSignals(False)
        self._filtering = False
        self._reset()

    def document_grew(self) -> None:
        """Classify the lines added since the last pass."""
        if not self.isHidden():
            if self._next_line:  # the last line may have been incomplete
                self._next_line -= 1
                if self._last_own:
                    self._counts[self._last_own] -= 1
                self._level, self._last_own = self._level_before_last, ""
            self._timer.start(0)

    def _restart(self) -> None:
        self._reset()
        self._filtering = not all(chip.isChecked() for chip in self.chips.values())
        self._timer.start(0)

    def _work(self) -> None:
        shown = {level for level, chip in self.chips.items() if chip.isChecked()}
        block = self._viewer.document().findBlockByNumber(self._next_line)
        end = time.perf_counter() + SLICE_SECONDS
        changed = False
        while block.isValid():
            self._level_before_last = self._level
            self._last_own = line_level(block.text()) or ""
            if self._last_own:
                self._level = self._last_own
                self._counts[self._last_own] += 1
            visible = not self._filtering or self._level in shown or not self._level
            if block.isVisible() != visible:
                block.setVisible(visible)
                block.setLineCount(1 if visible else 0)
                changed = True
            self._next_line = block.blockNumber() + 1
            block = block.next()
            if time.perf_counter() > end:
                break
        if changed:
            self._viewer.lines_changed()
        if not block.isValid():
            self._timer.stop()
            self.finished.emit()
        self._show_counts()

    def reveal(self, block: QTextBlock) -> None:
        """Show a hidden line, for example because a search found it."""
        if block.isValid() and not block.isVisible():
            block.setVisible(True)
            block.setLineCount(1)
            self._viewer.lines_changed()

    def _show_counts(self) -> None:
        names = {"ERROR": tr("Error"), "WARN": tr("Warning"), "INFO": tr("Info"), "DEBUG": tr("Debug")}
        for level, chip in self.chips.items():
            chip.setText(f"{names[level]} {self._counts[level]:,}")

    def apply_theme(self) -> None:
        pal = viewer_palette()
        for level, (foreground, background) in level_colors(pal).items():
            self.chips[level].setStyleSheet(
                f"QPushButton {{ color: {pal.secondary_fg}; background: {pal.btn_bg}; border: 1px solid"
                f" {pal.btn_border}; border-radius: 9px; padding: 1px 9px; font-size: {font_px('caption')}px; }}"
                f"QPushButton:checked {{ color: {foreground}; background: {background or pal.btn_bg};"
                f" border-color: {foreground}; }}")

    def retranslate_ui(self) -> None:
        self.setToolTip(tr("Show or hide lines by severity"))
        self._show_counts()
