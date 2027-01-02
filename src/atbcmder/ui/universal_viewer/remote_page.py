"""Page shown in Quick View instead of a remote file: its download, or why there is none."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets, space

from .structured_panel import format_size


class RemotePage(QWidget):
    """Offers, shows or explains one download."""

    download_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._describe: Callable[[], str] = str
        self._failed = False
        self._total = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("lg"))
        self.message_label = QLabel(self)
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setWordWrap(True)
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setMaximumWidth(360)
        self.start_button = QPushButton(self)
        self.start_button.clicked.connect(self.download_requested)
        self.cancel_button = QPushButton(self)
        self.cancel_button.clicked.connect(self.cancel_requested)
        layout.addStretch(1)
        layout.addWidget(self.message_label)
        bar_row = QHBoxLayout()
        bar_row.addWidget(self.progress_bar)
        layout.addLayout(bar_row)
        for button in (self.start_button, self.cancel_button):
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)
        self._show(str, running=False)

    def _show(self, describe: Callable[[], str], *, running: bool, failed: bool = False) -> None:
        self._describe, self._failed = describe, failed
        self.progress_bar.setVisible(running)
        self.cancel_button.setVisible(running)
        self.start_button.setVisible(not running)
        self.retranslate_ui()

    def offer(self, name: str, size: int) -> None:
        """A large file waits for the user's decision."""
        self._show(lambda: safe_tr("%s is on a server and %s large.", name, format_size(size)), running=False)

    def show_download(self, name: str, size: int) -> None:
        self._total = size
        # Without a known size the bar only moves.
        self.progress_bar.setRange(0, 100 if size else 0)
        self.progress_bar.setValue(0)
        self._show(lambda: f"{tr('Downloading:')} {name}", running=True)

    def set_progress(self, done: int) -> None:
        if self._total:
            self.progress_bar.setValue(min(100, done * 100 // self._total))

    def show_failure(self, details: str) -> None:
        self._show(lambda: f"{tr('Failed to download remote file.')}\n{details}".rstrip(), running=False, failed=True)

    def show_cancelled(self, name: str) -> None:
        self._show(lambda: f"{name}\n{tr('Cancelled')}", running=False)

    def retranslate_ui(self) -> None:
        self.message_label.setText(self._describe())
        self.start_button.setText(tr("Retry") if self._failed else tr("Download File"))
        self.cancel_button.setText(tr("Cancel"))
