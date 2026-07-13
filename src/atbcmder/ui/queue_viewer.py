"""
Background Operations Queue Viewer (cm_OperationsPanel).

Shows the status of all 3 transfer queues with their pending, running,
completed, and failed tasks. Allows canceling tasks and clearing completed.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QListWidget,
    QListWidgetItem, QPushButton, QLabel, QWidget,
)

from atbcmder.core.transfer_queue import (
    TransferQueueManager, get_queue_manager,
    STATUS_QUEUED, STATUS_RUNNING, STATUS_COMPLETED, STATUS_FAILED,
    STATUS_CANCELLED, TransferTask,
)
from atbcmder.core.i18n import tr


_STATUS_COLORS = {
    STATUS_QUEUED: "#888888",
    STATUS_RUNNING: "#0066CC",
    STATUS_COMPLETED: "#008800",
    STATUS_FAILED: "#CC0000",
    STATUS_CANCELLED: "#888888",
}


class QueueViewerDialog(QDialog):
    """Dialog showing all 3 transfer queues and their tasks."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Background Operations"))
        self.setMinimumSize(600, 400)
        self._mgr = get_queue_manager()

        self._build_ui()
        self._refresh()

        # Poll for updates every 500ms while the dialog is open.
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(500)

        self.retranslate_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self.tab_widget = QTabWidget(self)
        self._tab_lists: list[QListWidget] = []

        for i in range(3):
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)

            lst = QListWidget(tab)
            self._tab_lists.append(lst)
            tab_layout.addWidget(lst)

            btn_row = QHBoxLayout()
            cancel_btn = QPushButton(tr("Cancel Task"), tab)
            cancel_btn.clicked.connect(lambda checked, idx=i: self._on_cancel(idx))
            clear_btn = QPushButton(tr("Clear Completed"), tab)
            clear_btn.clicked.connect(lambda checked, idx=i: self._on_clear(idx))
            btn_row.addStretch()
            btn_row.addWidget(cancel_btn)
            btn_row.addWidget(clear_btn)
            tab_layout.addLayout(btn_row)

            self.tab_widget.addTab(tab, tr("Queue #%d") % (i + 1))

        layout.addWidget(self.tab_widget)

        close_btn = QPushButton(tr("Close"), self)
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

    def _refresh(self) -> None:
        """Refresh the task lists from the queue manager."""
        for i, q in enumerate(self._mgr.queues):
            lst = self._tab_lists[i]
            lst.clear()
            for task in q.tasks:
                text = f"[{task.status.upper()}] {task.description}"
                if task.status == STATUS_FAILED and task.error_msg:
                    text += f"\n  Error: {task.error_msg}"
                item = QListWidgetItem(text)
                color = _STATUS_COLORS.get(task.status, "#000000")
                item.setForeground(Qt.GlobalColor.black if color == "#000000" else Qt.GlobalColor.black)
                item.setData(Qt.ItemDataRole.UserRole, task)
                lst.addItem(item)

    def _on_cancel(self, queue_idx: int) -> None:
        """Cancel the selected task in the given queue."""
        lst = self._tab_lists[queue_idx]
        row = lst.currentRow()
        if row < 0:
            return
        item = lst.item(row)
        task = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(task, TransferTask):
            self._mgr.queues[queue_idx].cancel_task(task)
            self._refresh()

    def _on_clear(self, queue_idx: int) -> None:
        """Remove completed/failed/cancelled tasks from the given queue."""
        self._mgr.queues[queue_idx].remove_completed()
        self._refresh()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Background Operations"))
        for i in range(self.tab_widget.count()):
            self.tab_widget.setTabText(i, tr("Queue #%d") % (i + 1))
