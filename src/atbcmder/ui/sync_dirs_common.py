"""
Display helpers for the Directory Synchronizer (cm_SyncDirs) dialog:
sortable table items, size/date formatting and reveal-in-file-manager.
"""
from __future__ import annotations

import datetime
import os
import sys

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import QTableWidgetItem

from ..core.operation_log import LogCategory, LogStatus, log_operation


class SyncTableWidgetItem(QTableWidgetItem):
    """Table widget item that sorts numerically by UserRole if set, else DisplayRole."""
    def __lt__(self, other: QTableWidgetItem) -> bool:
        v1 = self.data(Qt.ItemDataRole.UserRole)
        v2 = other.data(Qt.ItemDataRole.UserRole) if other else None
        if v1 is not None and v2 is not None:
            try:
                return v1 < v2
            except TypeError:
                pass
        return super().__lt__(other)


def _format_file_size(size: int) -> str:
    """Format file size in human-readable bytes/KB/MB/GB."""
    if size < 0:
        return ""
    if size < 1024:
        return f"{size} B"
    elif size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    elif size < 1024 * 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    else:
        return f"{size / (1024 * 1024 * 1024):.2f} GB"


def _format_mtime(mtime: float) -> str:
    """Format Unix timestamp using the user-configured sync-dirs datetime format."""
    if mtime <= 0:
        return ""
    from atbcmder.core.config import Config
    fmt = Config().get("view", "datetime_format_sync", default="%Y.%m.%d %H:%M:%S")
    dt = datetime.datetime.fromtimestamp(mtime)
    return dt.strftime(fmt)


def _reveal_in_finder(path: str) -> None:
    """Reveal the specified path in system file manager."""
    if not os.path.lexists(path):
        return
    try:
        if sys.platform == "darwin":
            started, _pid = QProcess.startDetached("open", ["-R", path])
        elif sys.platform == "win32":
            started, _pid = QProcess.startDetached("explorer", [f"/select,{os.path.normpath(path)}"])
        else:
            target = path if os.path.isdir(path) else os.path.dirname(path)
            started, _pid = QProcess.startDetached("xdg-open", [target])
        if not started:
            raise OSError("file manager could not be started")
    except Exception as e:
        log_operation(f"Failed to reveal {path}: {e}", [LogCategory.COPY_MOVE_LINK], LogStatus.ERROR)


