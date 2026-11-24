"""
Background Operations Queue Viewer (cm_OperationsPanel).

Shows the status of all 3 transfer queues with their pending, running,
completed, and failed tasks. Allows canceling tasks and clearing completed.
"""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QListWidget,
    QListWidgetItem, QPushButton, QWidget,
)

from atbcmder.core.transfer_queue import (
    get_queue_manager,
    STATUS_QUEUED, STATUS_RUNNING, STATUS_COMPLETED, STATUS_FAILED,
    STATUS_CANCELLED, TransferTask,
)
from atbcmder.core.i18n import safe_tr, tr
from .empty_state import EmptyStateWidget
from PySide6.QtGui import QColor

logger = logging.getLogger(__name__)


_STATUS_COLORS_LIGHT = {
    STATUS_QUEUED: "#6E6E73",
    STATUS_RUNNING: "#007AFF",
    STATUS_COMPLETED: "#28A745",
    STATUS_FAILED: "#FF3B30",
    STATUS_CANCELLED: "#8E8E93",
}

_STATUS_COLORS_DARK = {
    STATUS_QUEUED: "#98989D",
    STATUS_RUNNING: "#0A84FF",
    STATUS_COMPLETED: "#30D158",
    STATUS_FAILED: "#FF453A",
    STATUS_CANCELLED: "#98989D",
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
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.tab_widget = QTabWidget(self)
        self._tab_lists: list[QListWidget] = []
        self._empty_states: list[EmptyStateWidget] = []
        self._cancel_btns: list[QPushButton] = []
        self._clear_btns: list[QPushButton] = []

        for i in range(3):
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.setContentsMargins(8, 8, 8, 8)
            tab_layout.setSpacing(8)

            lst = QListWidget(tab)
            self._tab_lists.append(lst)
            tab_layout.addWidget(lst)

            empty = EmptyStateWidget(
                safe_tr("No Tasks in Queue #%d", i + 1),
                tr("Background file copies and operations will appear here."),
                icon_name="empty_box",
                parent=tab
            )
            self._empty_states.append(empty)
            tab_layout.addWidget(empty)
            empty.hide()

            btn_row = QHBoxLayout()
            cancel_btn = QPushButton(tr("Cancel Task"), tab)
            cancel_btn.clicked.connect(lambda checked, idx=i: self._on_cancel(idx))
            self._cancel_btns.append(cancel_btn)
            clear_btn = QPushButton(tr("Clear Completed"), tab)
            clear_btn.clicked.connect(lambda checked, idx=i: self._on_clear(idx))
            self._clear_btns.append(clear_btn)
            btn_row.addStretch()
            btn_row.addWidget(cancel_btn)
            btn_row.addWidget(clear_btn)
            tab_layout.addLayout(btn_row)

            self.tab_widget.addTab(tab, safe_tr("Queue #%d", i + 1))

        layout.addWidget(self.tab_widget)

        # macOS standard button bar
        bottom_bar = QHBoxLayout()
        bottom_bar.setContentsMargins(0, 4, 0, 0)
        self.close_btn = QPushButton(tr("Close"), self)
        self.close_btn.clicked.connect(self.accept)
        bottom_bar.addStretch()
        bottom_bar.addWidget(self.close_btn)
        layout.addLayout(bottom_bar)

    def _refresh(self) -> None:
        """Refresh the task lists from the queue manager in-place, preserving selection and scroll."""
        is_dark = False
        try:
            from atbcmder.core.theme_manager import ThemeManager
            is_dark = ThemeManager.instance().is_dark()
        except Exception as exc:
            logger.debug("ThemeManager dark check failed: %s", exc)
        status_colors = _STATUS_COLORS_DARK if is_dark else _STATUS_COLORS_LIGHT
        status_map = {
            STATUS_QUEUED: tr("QUEUED"),
            STATUS_RUNNING: tr("RUNNING"),
            STATUS_COMPLETED: tr("COMPLETED"),
            STATUS_FAILED: tr("FAILED"),
            STATUS_CANCELLED: tr("CANCELLED"),
        }

        for i, q in enumerate(self._mgr.queues):
            lst = self._tab_lists[i]
            empty = self._empty_states[i]
            tasks = q.tasks

            curr_item = lst.currentItem()
            selected_task = curr_item.data(Qt.ItemDataRole.UserRole) if curr_item is not None else None
            selected_task_id = id(selected_task) if selected_task is not None else None
            vbar = lst.verticalScrollBar()
            scroll_val = vbar.value() if vbar is not None else 0

            for row, task in enumerate(tasks):
                status_str = status_map.get(task.status, task.status.upper())
                text = f"[{status_str}] {task.description}"
                if task.status == STATUS_FAILED and task.error_msg:
                    text += f"\n  {tr('Error:')} {task.error_msg}"
                hex_color = status_colors.get(task.status)

                if row < lst.count():
                    item = lst.item(row)
                    if item.text() != text:
                        item.setText(text)
                    if item.data(Qt.ItemDataRole.UserRole) is not task:
                        item.setData(Qt.ItemDataRole.UserRole, task)
                else:
                    item = QListWidgetItem(text)
                    item.setData(Qt.ItemDataRole.UserRole, task)
                    lst.addItem(item)

                if hex_color:
                    color = QColor(hex_color)
                    if item.foreground().color() != color:
                        item.setForeground(color)

            while lst.count() > len(tasks):
                lst.takeItem(lst.count() - 1)

            if selected_task_id is not None:
                for r in range(lst.count()):
                    if id(lst.item(r).data(Qt.ItemDataRole.UserRole)) == selected_task_id:
                        lst.setCurrentRow(r)
                        break

            if vbar is not None:
                vbar.setValue(min(scroll_val, vbar.maximum()))

            if len(tasks) == 0:
                lst.hide()
                empty.show()
            else:
                lst.show()
                empty.hide()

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

    def done(self, result: int) -> None:
        if hasattr(self, "_timer") and self._timer is not None:
            self._timer.stop()
        super().done(result)

    def closeEvent(self, event) -> None:
        if hasattr(self, "_timer") and self._timer is not None:
            self._timer.stop()
        super().closeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Background Operations"))
        for i in range(self.tab_widget.count()):
            self.tab_widget.setTabText(i, safe_tr("Queue #%d", i + 1))
            if i < len(self._cancel_btns):
                self._cancel_btns[i].setText(tr("Cancel Task"))
            if i < len(self._clear_btns):
                self._clear_btns[i].setText(tr("Clear Completed"))
            if i < len(self._empty_states):
                self._empty_states[i].set_text(
                    safe_tr("No Tasks in Queue #%d", i + 1),
                    tr("Background file copies and operations will appear here."),
                )
        self.close_btn.setText(tr("Close"))
        if hasattr(self, "_mgr"):
            self._refresh()
