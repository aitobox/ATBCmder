# Spec: Issue #259 — Redesign Background Operations dialog

## Problem
`QueueViewerDialog` polls every 500 ms and re-runs `setCurrentRow()` on every tick, which
fights the user's mouse selection; matching uses `id()` of task objects; Cancel gives no
feedback; there is no pause/resume/reorder, no live progress, and the dialog is modal.

## Design (decided autonomously, confidence >= 90%)
- **Signal-driven, coalesced refresh.** The dialog listens to
  `TransferQueueManager.queues_changed` and `task_progress` (bound methods, so cross-thread
  emissions are queued onto the GUI thread) and starts a single-shot 150 ms timer. Many
  signals in a burst produce one repaint. Nothing refreshes while the dialog is hidden;
  `showEvent` refreshes once.
- **Stable identity.** Each tab is a `QTreeWidget` (columns: Status, Operation, Progress,
  Details). Rows are keyed by `TransferTask.task_id`. Existing rows are updated in place;
  rows are only moved when the task order really changes, and selection is restored only
  if it was lost by that move (never re-set when the selected task is already current).
  Scroll position is kept.
- **Progress column** is painted by a small `QStyledItemDelegate` that draws a native
  progress bar from the row's percent (running/paused tasks only).
- **Details column**: running tasks show current file, speed and ETA; failed tasks show the
  error message; paused tasks say so.
- **Actions per tab**: Cancel Task, Pause/Resume (one toggle button), Move Up, Move Down,
  Clear Completed. Enablement is recomputed on selection change and after each refresh
  from the selected task's state. If an engine call returns False (race), a status line
  explains why instead of failing silently.
- **Tab titles** show the active count: `Queue #1 (2)`; no suffix when idle.
- **Modeless single instance.** `MainWindow.cmd_OperationsViewer` keeps one dialog and
  calls `show()/raise_()/activateWindow()`. Closing hides it.
- Pure formatting helpers (`format_speed`, `format_eta`, details text, tab title) live in
  `ui/queue_viewer_format.py` so they are unit-testable without widgets.

## Out of scope (belongs to #260)
F2 shortcut, main-window queue indicator, error alerts, shutdown safety.

## Task list
- [x] Task 1: Formatting helpers module + unit tests
- [x] Task 2: Signal-driven, task_id-keyed QueueViewerDialog with progress delegate
- [x] Task 3: Action buttons (cancel, pause/resume, move up/down, clear) with enablement and feedback
- [x] Task 4: Modeless single-instance opening from MainWindow
- [x] Task 5: i18n: tr()/safe_tr(), retranslate_ui, sync catalogs, Chinese translations
- [x] Task 6: UI tests (selection stability, cancel running/queued, enablement, clear, reopen) and update legacy test
- [x] Task 7: Full test suite + ruff, grill audit
