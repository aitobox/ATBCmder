"""
Background Operations Queue Viewer (cm_OperationsViewer).

Shows the three transfer queues with their running, waiting and finished tasks,
live progress (percent, current file, speed, ETA) and per-task actions: cancel,
pause/resume, reorder and clear finished. The dialog is modeless and redraws only
when the queue manager reports a change, so it never fights the user's selection.
"""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QStyle, QStyledItemDelegate, QStyleOptionProgressBar,
    QStyleOptionViewItem, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.transfer_queue import (
    ACTIVE_STATUSES, STATUS_CANCELLED, STATUS_COMPLETED, STATUS_FAILED,
    STATUS_PAUSED, STATUS_QUEUED, STATUS_RUNNING, TransferQueue, TransferTask,
    get_queue_manager,
)
from .dialog_chrome import DialogHeaderBar, make_hairline_divider
from .empty_state import EmptyStateWidget
from .queue_viewer_format import queue_tab_title, status_label, task_details
from .theme_binding import bind_style, bind_theme
from atbcmder.core.theme_metrics import insets, space

logger = logging.getLogger(__name__)

COL_STATUS, COL_OPERATION, COL_PROGRESS, COL_DETAILS = range(4)
TASK_ID_ROLE = Qt.ItemDataRole.UserRole
PROGRESS_ROLE = Qt.ItemDataRole.UserRole + 1

# Coalesces bursts of queue/progress signals into one redraw.
REFRESH_DELAY_MS = 150

def _status_colors() -> dict[str, str]:
    from atbcmder.core.theme_manager import ThemeManager
    t = ThemeManager.instance().tokens()
    return {
        STATUS_QUEUED: t.secondary,
        STATUS_RUNNING: t.accent,
        STATUS_PAUSED: t.warning,
        STATUS_COMPLETED: t.success,
        STATUS_FAILED: t.danger,
        STATUS_CANCELLED: t.secondary,
    }


class _ProgressDelegate(QStyledItemDelegate):
    """Paints a native progress bar for rows that carry a percent value."""

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QSize:
        base = super().sizeHint(option, index)
        min_h = max(base.height(), option.fontMetrics.height() + 10, 28)
        return QSize(base.width(), min_h)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        percent = index.data(PROGRESS_ROLE)
        if percent is None:
            super().paint(painter, option, index)
            return
        view_opt = QStyleOptionViewItem(option)
        self.initStyleOption(view_opt, index)
        view_opt.text = ""
        widget = option.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, view_opt, painter, widget)

        bar = QStyleOptionProgressBar()
        bar.rect = option.rect.adjusted(4, 3, -4, -3)
        bar.minimum = 0
        bar.maximum = 100
        bar.progress = int(percent)
        bar.text = f"{int(percent)}%"
        bar.textVisible = True
        bar.textAlignment = Qt.AlignmentFlag.AlignCenter
        bar.state = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_Horizontal
        style.drawControl(QStyle.ControlElement.CE_ProgressBar, bar, painter, widget)


class _QueueTab(QWidget):
    """One queue page: the task tree, its empty state and its action buttons."""

    def __init__(self, index: int, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.index = index
        self.rows: dict[int, QTreeWidgetItem] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("md"))
        layout.setSpacing(space("md"))

        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(4)
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setItemDelegateForColumn(COL_PROGRESS, _ProgressDelegate(self.tree))
        header = self.tree.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(COL_STATUS, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_OPERATION, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COL_PROGRESS, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(COL_OPERATION, 260)
        header.resizeSection(COL_PROGRESS, 110)
        layout.addWidget(self.tree)

        self.empty = EmptyStateWidget("", "", icon_name="empty_box", parent=self)
        layout.addWidget(self.empty)
        self.empty.hide()

        row = QHBoxLayout()
        self.cancel_btn = QPushButton(self)
        self.pause_btn = QPushButton(self)
        self.up_btn = QPushButton(self)
        self.down_btn = QPushButton(self)
        self.clear_btn = QPushButton(self)
        for btn in (self.cancel_btn, self.pause_btn, self.up_btn, self.down_btn):
            row.addWidget(btn)
        row.addStretch()
        row.addWidget(self.clear_btn)
        layout.addLayout(row)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.tree.setHeaderLabels([tr("Status"), tr("Operation"), tr("Progress"), tr("Details")])
        self.empty.set_text(
            safe_tr("No Tasks in Queue #%d", self.index + 1),
            tr("Background file copies and operations will appear here."),
        )
        self.cancel_btn.setText(tr("Cancel Task"))
        self.cancel_btn.setToolTip(tr("Stop the selected task"))
        self.up_btn.setText(tr("Move Up"))
        self.up_btn.setToolTip(tr("Run the selected waiting task earlier"))
        self.down_btn.setText(tr("Move Down"))
        self.down_btn.setToolTip(tr("Run the selected waiting task later"))
        self.clear_btn.setText(tr("Clear Completed"))
        self.clear_btn.setToolTip(tr("Remove finished, failed and cancelled tasks from the list"))

    def selected_task_id(self) -> Optional[int]:
        """Task id of the selected row, or None when nothing is selected."""
        items = self.tree.selectedItems()
        if items:
            return items[0].data(COL_STATUS, TASK_ID_ROLE)
        current = self.tree.currentItem()
        if current is not None and current.isSelected():
            return current.data(COL_STATUS, TASK_ID_ROLE)
        return None

    def sync(self, tasks: list[TransferTask], colors: dict[str, str]) -> None:
        """Make the tree show *tasks* in order, reusing rows by task id."""
        tree = self.tree
        selected_id = self.selected_task_id()
        vbar = tree.verticalScrollBar()
        scroll = vbar.value()
        wanted = {task.task_id for task in tasks}

        for task_id in [tid for tid in self.rows if tid not in wanted]:
            item = self.rows.pop(task_id)
            tree.takeTopLevelItem(tree.indexOfTopLevelItem(item))

        for position, task in enumerate(tasks):
            item = self.rows.get(task.task_id)
            if item is None:
                item = QTreeWidgetItem()
                item.setData(COL_STATUS, TASK_ID_ROLE, task.task_id)
                self.rows[task.task_id] = item
                tree.insertTopLevelItem(position, item)
            elif tree.indexOfTopLevelItem(item) != position:
                # Move only rows whose position really changed.
                tree.takeTopLevelItem(tree.indexOfTopLevelItem(item))
                tree.insertTopLevelItem(position, item)
            self._update_item(item, task, colors)

        # Restore selection only if a move dropped it; never re-set a live selection.
        if selected_id is not None and self.selected_task_id() != selected_id:
            item = self.rows.get(selected_id)
            if item is not None:
                tree.setCurrentItem(item)
                item.setSelected(True)
        vbar.setValue(min(scroll, vbar.maximum()))

        has_tasks = bool(tasks)
        tree.setVisible(has_tasks)
        self.empty.setVisible(not has_tasks)

    @staticmethod
    def _set_text(item: QTreeWidgetItem, column: int, text: str) -> None:
        if item.text(column) != text:
            item.setText(column, text)

    def _update_item(self, item: QTreeWidgetItem, task: TransferTask, colors: dict[str, str]) -> None:
        self._set_text(item, COL_STATUS, status_label(task.status))
        self._set_text(item, COL_OPERATION, task.description)
        details = task_details(task)
        self._set_text(item, COL_DETAILS, details)
        if item.toolTip(COL_DETAILS) != details:
            item.setToolTip(COL_DETAILS, details)
        if item.toolTip(COL_OPERATION) != task.description:
            item.setToolTip(COL_OPERATION, task.description)
        percent = round(task.percent) if task.status in (STATUS_RUNNING, STATUS_PAUSED) else None
        if item.data(COL_PROGRESS, PROGRESS_ROLE) != percent:
            item.setData(COL_PROGRESS, PROGRESS_ROLE, percent)
        hex_color = colors.get(task.status)
        if hex_color:
            color = QColor(hex_color)
            if item.foreground(COL_STATUS).color() != color:
                item.setForeground(COL_STATUS, color)


class QueueViewerDialog(QDialog):
    """Modeless dialog showing all transfer queues and their tasks."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(720, 420)
        self.setModal(False)
        self._mgr = get_queue_manager()
        self._dirty = True

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(REFRESH_DELAY_MS)
        self._refresh_timer.timeout.connect(self._refresh)

        self._build_ui()
        # Bound methods of this QObject: emissions from worker threads are queued
        # onto the GUI thread, and the connections die with the dialog.
        self._mgr.queues_changed.connect(self._schedule_refresh)
        self._mgr.task_progress.connect(self._on_task_progress)

        self.retranslate_ui()  # also performs the first refresh
        bind_theme(self, self._refresh)

    # ── UI ────────────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Background Operations"),
            symbol_name="history",
            parent=self,
        )
        layout.addWidget(self._header_bar)

        self.tab_widget = QTabWidget(self)
        self._tabs: list[_QueueTab] = []
        for i in range(len(self._mgr.queues)):
            tab = _QueueTab(i, self.tab_widget)
            tab.tree.itemSelectionChanged.connect(lambda idx=i: self._update_buttons(idx))
            tab.cancel_btn.clicked.connect(lambda _checked=False, idx=i: self._on_cancel(idx))
            tab.pause_btn.clicked.connect(lambda _checked=False, idx=i: self._on_pause_resume(idx))
            tab.up_btn.clicked.connect(lambda _checked=False, idx=i: self._on_move(idx, -1))
            tab.down_btn.clicked.connect(lambda _checked=False, idx=i: self._on_move(idx, 1))
            tab.clear_btn.clicked.connect(lambda _checked=False, idx=i: self._on_clear(idx))
            self._tabs.append(tab)
            self.tab_widget.addTab(tab, "")
        layout.addWidget(self.tab_widget)

        layout.addWidget(make_hairline_divider(self))

        bottom_bar = QHBoxLayout()
        bottom_bar.setContentsMargins(*insets("none", "xs", "none", "none"))
        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)
        bind_style(self.status_label, "color: {secondary};")
        self.close_btn = QPushButton(self)
        self.close_btn.clicked.connect(self.close)
        bottom_bar.addWidget(self.status_label, 1)
        bottom_bar.addWidget(self.close_btn)
        layout.addLayout(bottom_bar)

    # ── Refresh ───────────────────────────────────────────────────────
    def _on_task_progress(self, _task: object) -> None:
        self._schedule_refresh()

    def _schedule_refresh(self) -> None:
        """Queue one redraw; bursts of signals collapse into a single refresh."""
        self._dirty = True
        if self.isVisible() and not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._dirty:
            self._refresh()

    def _refresh(self) -> None:
        """Sync every tab with its queue, keeping selection and scroll position."""
        self._dirty = False
        colors = _status_colors()
        for i, queue in enumerate(self._mgr.queues):
            tasks = queue.tasks
            self._tabs[i].sync(tasks, colors)
            title = queue_tab_title(i, tasks)
            if self.tab_widget.tabText(i) != title:
                self.tab_widget.setTabText(i, title)
            self._update_buttons(i)

    # ── Actions ───────────────────────────────────────────────────────
    def _selected(self, queue_idx: int) -> tuple[TransferQueue, Optional[TransferTask]]:
        queue = self._mgr.queues[queue_idx]
        task_id = self._tabs[queue_idx].selected_task_id()
        task = queue.find_task(task_id) if task_id is not None else None
        return queue, task

    def _update_buttons(self, queue_idx: int) -> None:
        """Enable only the actions that apply to the selected task."""
        tab = self._tabs[queue_idx]
        queue, task = self._selected(queue_idx)
        active = task is not None and task.status in ACTIVE_STATUSES and not task.cancel_requested
        pending = queue.pending_tasks
        position = pending.index(task) if task is not None and task in pending else -1

        tab.cancel_btn.setEnabled(active)
        tab.pause_btn.setEnabled(active)
        paused = task is not None and task.paused
        tab.pause_btn.setText(tr("Resume") if paused else tr("Pause"))
        tab.pause_btn.setToolTip(
            tr("Continue the selected task") if paused else tr("Hold the selected task")
        )
        tab.up_btn.setEnabled(position > 0)
        tab.down_btn.setEnabled(0 <= position < len(pending) - 1)
        tab.clear_btn.setEnabled(bool(queue.history))

    def _report(self, message: str) -> None:
        self.status_label.setText(message)

    def _after_action(self, queue_idx: int) -> None:
        self._refresh()
        self._update_buttons(queue_idx)

    def _on_cancel(self, queue_idx: int) -> None:
        """Cancel the selected running, waiting or paused task."""
        queue, task = self._selected(queue_idx)
        if task is None:
            self._report(tr("Select a task to cancel."))
            return
        if queue.cancel_task(task):
            self._report(safe_tr("Cancelled: %s", task.description))
        else:
            self._report(tr("This task has already finished and cannot be cancelled."))
        self._after_action(queue_idx)

    def _on_pause_resume(self, queue_idx: int) -> None:
        """Toggle pause on the selected task."""
        queue, task = self._selected(queue_idx)
        if task is None:
            self._report(tr("Select a task to pause or resume."))
            return
        if task.paused:
            ok = queue.resume_task(task)
            message = safe_tr("Resumed: %s", task.description) if ok else tr("This task cannot be resumed.")
        else:
            ok = queue.pause_task(task)
            message = safe_tr("Paused: %s", task.description) if ok else tr("This task cannot be paused.")
        self._report(message)
        self._after_action(queue_idx)

    def _on_move(self, queue_idx: int, delta: int) -> None:
        """Move the selected waiting task one slot earlier (-1) or later (+1)."""
        queue, task = self._selected(queue_idx)
        if task is None:
            self._report(tr("Select a waiting task to move."))
            return
        ok = queue.move_task_up(task) if delta < 0 else queue.move_task_down(task)
        if not ok:
            self._report(tr("Only waiting tasks can be reordered."))
        else:
            self._report("")
        self._after_action(queue_idx)

    def _on_clear(self, queue_idx: int) -> None:
        """Remove completed, failed and cancelled tasks from the given queue."""
        self._mgr.queues[queue_idx].remove_completed()
        self._report("")
        self._after_action(queue_idx)

    # ── i18n ──────────────────────────────────────────────────────────
    def retranslate_ui(self) -> None:
        title = tr("Background Operations")
        self.setWindowTitle(title)
        self._header_bar.set_title(title)
        for tab in self._tabs:
            tab.retranslate_ui()
        self.close_btn.setText(tr("Close"))
        self._refresh()
