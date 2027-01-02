"""JobBar — one line with the progress of a background job and a button to stop it."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from atbcmder.core.i18n import tr
from atbcmder.core.theme_metrics import insets, space


class JobBar(QWidget):
    """Hidden until :meth:`show_progress`; shows the outcome until the next job or a click."""

    cancelled = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("sm", "xxs"))
        layout.setSpacing(space("sm"))
        self.label = QLabel(self)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.button = QPushButton(self)
        self.button.clicked.connect(self._on_clicked)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.button)
        self._running = False
        self.retranslate_ui()
        self.hide()

    def show_progress(self, text: str) -> None:
        self._running = True
        self._show(text)

    def show_outcome(self, text: str) -> None:
        self._running = False
        self._show(text)

    def _show(self, text: str) -> None:
        self.label.setText(text)
        self.retranslate_ui()
        self.show()

    def _on_clicked(self) -> None:
        running, self._running = self._running, False
        self.hide()
        if running:
            self.cancelled.emit()

    def reset(self) -> None:
        self._running = False
        self.hide()

    def retranslate_ui(self) -> None:
        self.button.setText(tr("Cancel") if self._running else tr("Close"))
