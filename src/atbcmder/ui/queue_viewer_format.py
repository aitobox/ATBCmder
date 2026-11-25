"""
Text formatting for the Background Operations queue viewer.

Pure functions (no widgets) that turn a ``TransferTask`` into the labels shown in
``QueueViewerDialog``: status names, speed, ETA, per-task details and tab titles.
"""
from __future__ import annotations

from collections.abc import Iterable

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.transfer_queue import (
    ACTIVE_STATUSES,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_PAUSED,
    STATUS_QUEUED,
    STATUS_RUNNING,
    TransferTask,
)

_UNITS = ("B", "KB", "MB", "GB", "TB")


def format_bytes(count: float) -> str:
    """Human-readable size, e.g. ``1.5 MB``."""
    value = max(0.0, float(count))
    if value < 1024.0:
        return f"{int(value)} B"
    for unit in _UNITS[1:-1]:
        value /= 1024.0
        if value < 1024.0:
            return f"{value:.1f} {unit}"
    return f"{value / 1024.0:.1f} {_UNITS[-1]}"


def format_speed(bytes_per_second: float) -> str:
    """Transfer rate such as ``12.3 MB/s``; empty when unknown."""
    if bytes_per_second <= 0:
        return ""
    return f"{format_bytes(bytes_per_second)}/s"


def format_eta(seconds: float) -> str:
    """Remaining time as ``m:ss`` or ``h:mm:ss``; empty when unknown."""
    if seconds <= 0:
        return ""
    total = int(round(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def status_label(status: str) -> str:
    """Localized status name for the Status column."""
    labels = {
        STATUS_QUEUED: tr("Queued"),
        STATUS_RUNNING: tr("Running"),
        STATUS_PAUSED: tr("Paused"),
        STATUS_COMPLETED: tr("Completed"),
        STATUS_FAILED: tr("Failed"),
        STATUS_CANCELLED: tr("Cancelled"),
    }
    return labels.get(status, status.capitalize())


def task_details(task: TransferTask) -> str:
    """Details column text: live progress for active work, the error for failures."""
    if task.status == STATUS_FAILED:
        return task.error_msg or tr("The operation failed.")
    if task.status == STATUS_CANCELLED:
        return tr("Cancelled by user")
    if task.status == STATUS_COMPLETED:
        return tr("Done")
    if task.status == STATUS_QUEUED:
        return tr("Waiting to start")

    parts: list[str] = []
    if task.status == STATUS_PAUSED:
        parts.append(tr("Paused"))
    if task.current_file:
        parts.append(task.current_file)
    if task.files_total > 0:
        parts.append(safe_tr("%d of %d files", task.files_done, task.files_total))
    if task.status == STATUS_RUNNING:
        speed = format_speed(task.speed_bps)
        if speed:
            parts.append(speed)
        eta = format_eta(task.eta_seconds)
        if eta:
            parts.append(safe_tr("%s left", eta))
    if not parts:
        return tr("Preparing...")
    return " · ".join(parts)


def active_count(tasks: Iterable[TransferTask]) -> int:
    """Number of queued, running or paused tasks."""
    return sum(1 for task in tasks if task.status in ACTIVE_STATUSES)


def queue_tab_title(index: int, tasks: Iterable[TransferTask]) -> str:
    """Tab caption ``Queue #N`` with the active task count when non-zero."""
    count = active_count(tasks)
    if count:
        return safe_tr("Queue #%d (%d)", index + 1, count)
    return safe_tr("Queue #%d", index + 1)
