"""
Compact main-window indicator for the background transfer queues (issue #260).

Lives in the right panel's ``bg_ops_container`` next to backgrounded operations.
It shows how many queued tasks are unfinished plus their combined progress, hides
itself when every queue is idle, and opens the Background Operations dialog when
clicked.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QProgressBar, QToolButton, QWidget

from ..core.i18n import safe_tr
from ..core.transfer_queue import ACTIVE_STATUSES, TransferQueueManager, TransferTask
from atbcmder.core.theme_metrics import insets, space


class QueueIndicator(QWidget):
    """Tool button + mini progress bar summarising all transfer queues."""

    clicked = Signal()
    active_changed = Signal(bool)  # True while any queue has unfinished work

    def __init__(self, manager: TransferQueueManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._mgr = manager
        self._active = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("xxs", "none"))
        layout.setSpacing(space("xs"))

        self.button = QToolButton(self)
        self.button.setAutoRaise(True)
        self.button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.button.clicked.connect(self.clicked)
        layout.addWidget(self.button)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setFixedWidth(50)
        self.progress_bar.setFixedHeight(12)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        layout.addWidget(self.progress_bar)

        # Queue threads emit these from worker threads; Qt delivers them queued
        # on the GUI thread because this widget lives there.
        manager.queues_changed.connect(self.refresh)
        manager.task_progress.connect(self._on_task_progress)

        self.setVisible(False)
        self.refresh()

    @property
    def is_active(self) -> bool:
        return self._active

    def _active_tasks(self) -> list[TransferTask]:
        return [t for q in self._mgr.queues for t in q.tasks if t.status in ACTIVE_STATUSES]

    def _on_task_progress(self, _task: object) -> None:
        self.refresh()

    def refresh(self) -> None:
        """Re-read every queue and update text, progress and visibility."""
        tasks = self._active_tasks()
        count = len(tasks)
        percent = int(sum(t.percent for t in tasks) / count) if count else 0
        current_file = next((t.current_file for t in tasks if t.current_file), "")

        self.button.setText(f"{safe_tr('Queue: %d', count)}  {percent}%")
        tip = safe_tr("%d queued operation(s) in progress. Click for details.", count)
        if current_file:
            tip += "\n" + current_file
        self.button.setToolTip(tip)
        self.progress_bar.setValue(percent)

        active = count > 0
        self.setVisible(active)
        if active != self._active:
            self._active = active
            self.active_changed.emit(active)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.refresh()
