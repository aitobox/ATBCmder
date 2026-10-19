"""
Directory Synchronizer Dialog (cm_SyncDirs / fsyncdirsdlg.pas).
Compares left and right paths, highlights differences, and synchronizes them.
"""
from __future__ import annotations

import csv
import datetime
import fnmatch
import os
import shutil
import filecmp
import stat
import subprocess
import sys
import threading
from typing import NamedTuple

from PySide6.QtCore import Qt, QThread, Signal, QItemSelection, QItemSelectionModel
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QCheckBox, QTableWidget, QTableWidgetItem, QProgressBar, QGroupBox,
    QMessageBox, QHeaderView, QDialogButtonBox, QFileDialog, QMenu, QComboBox,
    QPlainTextEdit
)
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence

from ..core.config import Config
from ..core.i18n import ntr, tr, safe_tr
from ..core.operation_log import LogCategory, LogStatus, log_operation
from .diff_viewer import DiffViewerDialog
from .universal_viewer import UniversalViewerDialog

# Time tolerance for file modification time comparison (seconds).
# Accounts for FAT/NTFS timestamp rounding differences.
_MTIME_TOLERANCE_SECS = 2.0

# Operation direction constants
OP_EQUAL = "="           # Files are identical
OP_COPY_RIGHT = "->"     # Copy left to right
OP_COPY_LEFT = "<-"      # Copy right to left
OP_DELETE_RIGHT = "X-"   # Delete on right (asymmetric mirror mode)
OP_DELETE_LEFT = "-X"    # Delete on left
OP_DELETE_BOTH = "X-X"   # Delete on both left and right
OP_CONFLICT = "!="       # Dir/file conflict or differing with date ignored
OP_DO_NOTHING = "--"     # Skip / user chose to do nothing


class SyncDiffItem(NamedTuple):
    """One comparison result row representing differences between left and right."""
    rel_path: str
    operation: str           # One of OP_* constants
    description: str
    left_path: str           # Always absolute path under left directory
    right_path: str          # Always absolute path under right directory
    left_size: int = -1      # -1 if file does not exist on left
    left_mtime: float = 0.0
    right_size: int = -1     # -1 if file does not exist on right
    right_mtime: float = 0.0
    is_directory: bool = False
    left_is_dir: bool = False
    right_is_dir: bool = False
    original_operation: str = ""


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
            subprocess.run(["open", "-R", path], check=False)
        elif sys.platform == "win32":
            subprocess.run(["explorer", f"/select,{os.path.normpath(path)}"], check=False)
        else:
            target = path if os.path.isdir(path) else os.path.dirname(path)
            subprocess.run(["xdg-open", target], check=False)
    except Exception as e:
        log_operation(f"Failed to reveal {path}: {e}", [LogCategory.FILE_SYSTEM], LogStatus.ERROR)


class SyncCompareWorker(QThread):
    """Background worker that compares two directory trees."""
    progress = Signal(str)
    finished_compare = Signal(list)  # list[SyncDiffItem]

    def __init__(
        self,
        left_dir: str,
        right_dir: str,
        recursive: bool,
        by_content: bool,
        ignore_date: bool,
        asymmetric: bool = False,
        file_filter: str = "",
        selected_items: list[str] | None = None,
    ) -> None:
        super().__init__()
        self.left_dir = os.path.abspath(left_dir)
        self.right_dir = os.path.abspath(right_dir)
        self.recursive = recursive
        self.by_content = by_content
        self.ignore_date = ignore_date
        self.asymmetric = asymmetric
        self.file_filter = file_filter.strip() if file_filter else ""
        self.selected_items = list(selected_items) if selected_items else []
        self._cancelled = False
        self.permission_errors: list[str] = []
        self._scanned_count: int = 0

    def cancel(self) -> None:
        self._cancelled = True

    def _matches_filter(self, name: str) -> bool:
        """Return True if *name* passes the file-name filter, supporting '|' exclusion patterns."""
        if not self.file_filter or self.file_filter in ("*", "*.*"):
            return True

        if "|" in self.file_filter:
            inc_part, _, exc_part = self.file_filter.partition("|")
            inc_patterns = [p.strip() for p in inc_part.split(";") if p.strip()]
            exc_patterns = [p.strip() for p in exc_part.split(";") if p.strip()]
        else:
            inc_patterns = [p.strip() for p in self.file_filter.split(";") if p.strip()]
            exc_patterns = []

        if inc_patterns:
            if not any(fnmatch.fnmatch(name, pat) for pat in inc_patterns):
                return False

        if exc_patterns:
            if any(fnmatch.fnmatch(name, pat) for pat in exc_patterns):
                return False

        return True

    def run(self) -> None:
        results: list[SyncDiffItem] = []
        self._compare_recursive(self.left_dir, self.right_dir, "", results)
        if self._cancelled:
            self.finished_compare.emit([])
        else:
            self.finished_compare.emit(results)

    def _compare_recursive(
        self, left_base: str, right_base: str, rel_path: str, results: list[SyncDiffItem]
    ) -> None:
        if self._cancelled:
            return

        l_dir = os.path.join(left_base, rel_path) if rel_path else left_base
        r_dir = os.path.join(right_base, rel_path) if rel_path else right_base

        self.progress.emit(
            safe_tr("Comparing: %s (%d items)", rel_path or "/", self._scanned_count)
        )

        # Gather directory entries safely, handling permission errors explicitly
        try:
            l_items = set(os.listdir(l_dir)) if os.path.lexists(l_dir) and os.path.isdir(l_dir) else set()
        except PermissionError:
            self.permission_errors.append(l_dir)
            l_items = set()
        except OSError:
            l_items = set()

        try:
            r_items = set(os.listdir(r_dir)) if os.path.lexists(r_dir) and os.path.isdir(r_dir) else set()
        except PermissionError:
            self.permission_errors.append(r_dir)
            r_items = set()
        except OSError:
            r_items = set()

        all_items = l_items.union(r_items)

        # Restrict to selected items at root level if specified
        if not rel_path and self.selected_items:
            sel_set = set(self.selected_items)
            all_items = {item for item in all_items if item in sel_set}

        for item in sorted(all_items):
            if self._cancelled:
                return

            item_rel = os.path.join(rel_path, item) if rel_path else item
            l_path = os.path.join(left_base, item_rel)
            r_path = os.path.join(right_base, item_rel)

            l_exists = os.path.lexists(l_path)
            r_exists = os.path.lexists(r_path)

            l_is_dir = os.path.isdir(l_path) and not os.path.islink(l_path) if l_exists else False
            r_is_dir = os.path.isdir(r_path) and not os.path.islink(r_path) if r_exists else False

            l_size, l_mtime = -1, 0.0
            if l_exists:
                try:
                    st = os.lstat(l_path)
                    l_size, l_mtime = st.st_size, st.st_mtime
                except OSError:
                    pass

            r_size, r_mtime = -1, 0.0
            if r_exists:
                try:
                    st = os.lstat(r_path)
                    r_size, r_mtime = st.st_size, st.st_mtime
                except OSError:
                    pass

            if l_exists and r_exists:
                if l_is_dir and r_is_dir:
                    if self.recursive:
                        self._compare_recursive(left_base, right_base, item_rel, results)
                elif not l_is_dir and not r_is_dir:
                    if not self._matches_filter(item):
                        continue
                    self._scanned_count += 1
                    self._compare_files(item_rel, l_path, r_path, results)
                else:
                    # One side is directory, other side is regular file/symlink
                    results.append(
                        SyncDiffItem(
                            rel_path=item_rel,
                            operation=OP_CONFLICT,
                            description=tr("Dir/File Conflict"),
                            left_path=l_path,
                            right_path=r_path,
                            left_size=l_size,
                            left_mtime=l_mtime,
                            right_size=r_size,
                            right_mtime=r_mtime,
                            is_directory=True,
                            left_is_dir=l_is_dir,
                            right_is_dir=r_is_dir,
                            original_operation=OP_CONFLICT,
                        )
                    )
            elif l_exists:
                if l_is_dir:
                    if self.recursive:
                        try:
                            children = os.listdir(l_path)
                        except OSError:
                            children = []
                        if not children:
                            results.append(
                                SyncDiffItem(
                                    rel_path=item_rel,
                                    operation=OP_COPY_RIGHT,
                                    description=tr("Empty Directory"),
                                    left_path=l_path,
                                    right_path=r_path,
                                    left_size=l_size,
                                    left_mtime=l_mtime,
                                    is_directory=True,
                                    left_is_dir=True,
                                    right_is_dir=False,
                                    original_operation=OP_COPY_RIGHT,
                                )
                            )
                        else:
                            self._compare_recursive(left_base, right_base, item_rel, results)
                    else:
                        results.append(
                            SyncDiffItem(
                                rel_path=item_rel,
                                operation=OP_COPY_RIGHT,
                                description=tr("New Directory"),
                                left_path=l_path,
                                right_path=r_path,
                                left_size=l_size,
                                left_mtime=l_mtime,
                                is_directory=True,
                                left_is_dir=True,
                                right_is_dir=False,
                                original_operation=OP_COPY_RIGHT,
                            )
                        )
                else:
                    if not self._matches_filter(item):
                        continue
                    self._scanned_count += 1
                    results.append(
                        SyncDiffItem(
                            rel_path=item_rel,
                            operation=OP_COPY_RIGHT,
                            description=tr("Right missing"),
                            left_path=l_path,
                            right_path=r_path,
                            left_size=l_size,
                            left_mtime=l_mtime,
                            is_directory=False,
                            left_is_dir=False,
                            right_is_dir=False,
                            original_operation=OP_COPY_RIGHT,
                        )
                    )
            else:
                # Exists only on right side
                if r_is_dir:
                    op = OP_DELETE_RIGHT if self.asymmetric else OP_COPY_LEFT
                    if self.recursive:
                        try:
                            children = os.listdir(r_path)
                        except OSError:
                            children = []
                        if not children:
                            desc = tr("Delete Empty Directory") if self.asymmetric else tr("Empty Directory")
                            results.append(
                                SyncDiffItem(
                                    rel_path=item_rel,
                                    operation=op,
                                    description=desc,
                                    left_path=l_path,
                                    right_path=r_path,
                                    right_size=r_size,
                                    right_mtime=r_mtime,
                                    is_directory=True,
                                    left_is_dir=False,
                                    right_is_dir=True,
                                    original_operation=op,
                                )
                            )
                        else:
                            self._compare_recursive(left_base, right_base, item_rel, results)
                    else:
                        desc = tr("Delete Directory") if self.asymmetric else tr("New Directory")
                        results.append(
                            SyncDiffItem(
                                rel_path=item_rel,
                                operation=op,
                                description=desc,
                                left_path=l_path,
                                right_path=r_path,
                                right_size=r_size,
                                right_mtime=r_mtime,
                                is_directory=True,
                                left_is_dir=False,
                                right_is_dir=True,
                                original_operation=op,
                            )
                        )
                else:
                    if not self._matches_filter(item):
                        continue
                    self._scanned_count += 1
                    op = OP_DELETE_RIGHT if self.asymmetric else OP_COPY_LEFT
                    results.append(
                        SyncDiffItem(
                            rel_path=item_rel,
                            operation=op,
                            description=tr("Left missing"),
                            left_path=l_path,
                            right_path=r_path,
                            right_size=r_size,
                            right_mtime=r_mtime,
                            is_directory=False,
                            left_is_dir=False,
                            right_is_dir=False,
                            original_operation=op,
                        )
                    )

    def _compare_files(
        self, item_rel: str, l_path: str, r_path: str, results: list[SyncDiffItem]
    ) -> None:
        """Compare two existing files and record their differences."""
        l_size, l_mtime = -1, 0.0
        r_size, r_mtime = -1, 0.0
        try:
            l_stat = os.lstat(l_path)
            l_size, l_mtime = l_stat.st_size, l_stat.st_mtime
        except OSError:
            pass

        try:
            r_stat = os.lstat(r_path)
            r_size, r_mtime = r_stat.st_size, r_stat.st_mtime
        except OSError:
            pass

        equal = False
        if self.by_content:
            try:
                equal = filecmp.cmp(l_path, r_path, shallow=False)
            except OSError:
                equal = False
        else:
            size_eq = l_size == r_size
            date_eq = abs(l_mtime - r_mtime) < _MTIME_TOLERANCE_SECS
            equal = size_eq and (self.ignore_date or date_eq)

        if equal:
            results.append(
                SyncDiffItem(
                    rel_path=item_rel,
                    operation=OP_EQUAL,
                    description=tr("Equal"),
                    left_path=l_path,
                    right_path=r_path,
                    left_size=l_size,
                    left_mtime=l_mtime,
                    right_size=r_size,
                    right_mtime=r_mtime,
                    is_directory=False,
                    left_is_dir=False,
                    right_is_dir=False,
                    original_operation=OP_EQUAL,
                )
            )
        else:
            if self.ignore_date:
                # If date is ignored, differing files cannot deduce direction from timestamp
                results.append(
                    SyncDiffItem(
                        rel_path=item_rel,
                        operation=OP_CONFLICT,
                        description=tr("Different (date ignored)"),
                        left_path=l_path,
                        right_path=r_path,
                        left_size=l_size,
                        left_mtime=l_mtime,
                        right_size=r_size,
                        right_mtime=r_mtime,
                        is_directory=False,
                        left_is_dir=False,
                        right_is_dir=False,
                        original_operation=OP_CONFLICT,
                    )
                )
            elif abs(l_mtime - r_mtime) < _MTIME_TOLERANCE_SECS:
                # Same time but content or size differs
                results.append(
                    SyncDiffItem(
                        rel_path=item_rel,
                        operation=OP_CONFLICT,
                        description=tr("Conflict (same time, different content)"),
                        left_path=l_path,
                        right_path=r_path,
                        left_size=l_size,
                        left_mtime=l_mtime,
                        right_size=r_size,
                        right_mtime=r_mtime,
                        is_directory=False,
                        left_is_dir=False,
                        right_is_dir=False,
                        original_operation=OP_CONFLICT,
                    )
                )
            elif l_mtime > r_mtime:
                results.append(
                    SyncDiffItem(
                        rel_path=item_rel,
                        operation=OP_COPY_RIGHT,
                        description=tr("Left is newer"),
                        left_path=l_path,
                        right_path=r_path,
                        left_size=l_size,
                        left_mtime=l_mtime,
                        right_size=r_size,
                        right_mtime=r_mtime,
                        is_directory=False,
                        left_is_dir=False,
                        right_is_dir=False,
                        original_operation=OP_COPY_RIGHT,
                    )
                )
            else:
                # Right is newer
                # In asymmetric mode, do NOT copy right to left and do NOT delete right!
                if self.asymmetric:
                    results.append(
                        SyncDiffItem(
                            rel_path=item_rel,
                            operation=OP_DO_NOTHING,
                            description=tr("Right is newer (skipped in asymmetric)"),
                            left_path=l_path,
                            right_path=r_path,
                            left_size=l_size,
                            left_mtime=l_mtime,
                            right_size=r_size,
                            right_mtime=r_mtime,
                            is_directory=False,
                            left_is_dir=False,
                            right_is_dir=False,
                            original_operation=OP_DO_NOTHING,
                        )
                    )
                else:
                    results.append(
                        SyncDiffItem(
                            rel_path=item_rel,
                            operation=OP_COPY_LEFT,
                            description=tr("Right is newer"),
                            left_path=l_path,
                            right_path=r_path,
                            left_size=l_size,
                            left_mtime=l_mtime,
                            right_size=r_size,
                            right_mtime=r_mtime,
                            is_directory=False,
                            left_is_dir=False,
                            right_is_dir=False,
                            original_operation=OP_COPY_LEFT,
                        )
                    )


class SyncExecuteWorker(QThread):
    """Background worker that executes directory synchronizations safely."""
    progress = Signal(str, int, int)
    finished_sync = Signal(bool, str, int)  # success, message, error_count
    # Signal to request overwrite confirmation from GUI thread:
    # (src, dst, src_size, src_mtime, dst_size, dst_mtime, sync_event, response_holder)
    request_overwrite_confirm = Signal(str, str, object, float, object, float, object, object)

    def __init__(
        self,
        diffs: list[SyncDiffItem],
        left_dir: str = "",
        right_dir: str = "",
        confirm_overwrites: bool = False,
    ) -> None:
        super().__init__()
        self.diffs = diffs
        self.left_dir = os.path.abspath(left_dir) if left_dir else ""
        self.right_dir = os.path.abspath(right_dir) if right_dir else ""
        self.confirm_overwrites = confirm_overwrites
        self._cancelled = False
        self._overwrite_all = False
        self._skip_all = False
        self.errors: list[str] = []
        self.success_count = 0

    def cancel(self) -> None:
        self._cancelled = True

    def _copy_item(self, src: str, dst: str, src_is_dir: bool, dst_is_dir: bool = False) -> None:
        """Copy a file or create a directory, safely handling heterogeneous conflicts and symlinks."""
        if os.path.lexists(dst):
            cur_dst_is_dir = os.path.isdir(dst) and not os.path.islink(dst)
            if cur_dst_is_dir != src_is_dir:
                if cur_dst_is_dir:
                    shutil.rmtree(dst)
                else:
                    os.unlink(dst)

        if src_is_dir:
            os.makedirs(dst, exist_ok=True)
            return

        dst_dir = os.path.dirname(dst)
        if dst_dir:
            os.makedirs(dst_dir, exist_ok=True)

        # Unlock destination if it exists and is read-only
        if os.path.lexists(dst) and not os.access(dst, os.W_OK):
            try:
                os.chmod(dst, stat.S_IWUSR | stat.S_IRUSR)
            except OSError:
                pass

        shutil.copy2(src, dst, follow_symlinks=False)

    def _delete_item(self, target: str, is_dir: bool) -> None:
        """Safely delete a file or directory tree."""
        if not os.path.lexists(target):
            return

        if is_dir:
            shutil.rmtree(target, ignore_errors=False)
        else:
            if not os.access(target, os.W_OK):
                try:
                    os.chmod(target, stat.S_IWUSR | stat.S_IRUSR)
                except OSError:
                    pass
            os.unlink(target)

    def _prune_empty_directories(self, candidate_dirs: set[str], root_dir: str) -> None:
        """Delete empty parent directories bottom-up, up to root_dir (exclusive)."""
        if not root_dir or not os.path.isdir(root_dir):
            return
        norm_root = os.path.abspath(root_dir)
        sorted_dirs = sorted(candidate_dirs, key=lambda p: len(p), reverse=True)
        for d in sorted_dirs:
            cur = os.path.abspath(d)
            while cur and cur != norm_root and cur.startswith(norm_root + os.sep):
                if os.path.lexists(cur) and os.path.isdir(cur) and not os.path.islink(cur):
                    try:
                        if not os.listdir(cur):
                            os.rmdir(cur)
                            log_operation(
                                f"Remove empty directory {cur}",
                                [LogCategory.DELETE, LogCategory.DIRECTORY_OPERATIONS],
                                LogStatus.SUCCESS,
                            )
                            cur = os.path.dirname(cur)
                        else:
                            break
                    except OSError:
                        break
                else:
                    break

    def run(self) -> None:
        total = len(self.diffs)
        self.success_count = 0
        candidate_right_dirs: set[str] = set()
        candidate_left_dirs: set[str] = set()

        for idx, diff in enumerate(self.diffs):
            if self._cancelled:
                break

            self.progress.emit(diff.rel_path, idx, total)

            try:
                if diff.operation == OP_COPY_RIGHT:
                    if os.path.lexists(diff.left_path):
                        if (
                            self.confirm_overwrites
                            and not diff.is_directory
                            and os.path.lexists(diff.right_path)
                            and not self._overwrite_all
                        ):
                            if self._skip_all:
                                continue
                            event = threading.Event()
                            resp = ["overwrite"]
                            dst_st = os.lstat(diff.right_path)
                            self.request_overwrite_confirm.emit(
                                diff.left_path,
                                diff.right_path,
                                diff.left_size,
                                diff.left_mtime,
                                dst_st.st_size,
                                dst_st.st_mtime,
                                event,
                                resp,
                            )
                            event.wait()
                            decision = resp[0]
                            if decision == "cancel":
                                self._cancelled = True
                                break
                            elif decision == "skip":
                                continue
                            elif decision == "skip_all":
                                self._skip_all = True
                                continue
                            elif decision == "overwrite_all":
                                self._overwrite_all = True

                        self._copy_item(
                            diff.left_path,
                            diff.right_path,
                            diff.left_is_dir if hasattr(diff, "left_is_dir") else diff.is_directory,
                            diff.right_is_dir if hasattr(diff, "right_is_dir") else diff.is_directory,
                        )
                        log_operation(
                            f"Copy {diff.left_path} -> {diff.right_path}",
                            [LogCategory.COPY_MOVE_LINK],
                            LogStatus.SUCCESS,
                        )
                        self.success_count += 1
                elif diff.operation == OP_COPY_LEFT:
                    if os.path.lexists(diff.right_path):
                        if (
                            self.confirm_overwrites
                            and not diff.is_directory
                            and os.path.lexists(diff.left_path)
                            and not self._overwrite_all
                        ):
                            if self._skip_all:
                                continue
                            event = threading.Event()
                            resp = ["overwrite"]
                            dst_st = os.lstat(diff.left_path)
                            self.request_overwrite_confirm.emit(
                                diff.right_path,
                                diff.left_path,
                                diff.right_size,
                                diff.right_mtime,
                                dst_st.st_size,
                                dst_st.st_mtime,
                                event,
                                resp,
                            )
                            event.wait()
                            decision = resp[0]
                            if decision == "cancel":
                                self._cancelled = True
                                break
                            elif decision == "skip":
                                continue
                            elif decision == "skip_all":
                                self._skip_all = True
                                continue
                            elif decision == "overwrite_all":
                                self._overwrite_all = True

                        self._copy_item(
                            diff.right_path,
                            diff.left_path,
                            diff.right_is_dir if hasattr(diff, "right_is_dir") else diff.is_directory,
                            diff.left_is_dir if hasattr(diff, "left_is_dir") else diff.is_directory,
                        )
                        log_operation(
                            f"Copy {diff.right_path} -> {diff.left_path}",
                            [LogCategory.COPY_MOVE_LINK],
                            LogStatus.SUCCESS,
                        )
                        self.success_count += 1
                elif diff.operation == OP_DELETE_RIGHT:
                    if os.path.lexists(diff.right_path):
                        candidate_right_dirs.add(os.path.dirname(diff.right_path))
                        self._delete_item(diff.right_path, diff.is_directory)
                        action = "Remove directory" if diff.is_directory else "Delete file"
                        categories = [LogCategory.DELETE]
                        if diff.is_directory:
                            categories.append(LogCategory.DIRECTORY_OPERATIONS)
                        log_operation(
                            f"{action} {diff.right_path}",
                            categories,
                            LogStatus.SUCCESS,
                        )
                        self.success_count += 1
                elif diff.operation == OP_DELETE_LEFT:
                    if os.path.lexists(diff.left_path):
                        candidate_left_dirs.add(os.path.dirname(diff.left_path))
                        self._delete_item(diff.left_path, diff.is_directory)
                        action = "Remove directory" if diff.is_directory else "Delete file"
                        categories = [LogCategory.DELETE]
                        if diff.is_directory:
                            categories.append(LogCategory.DIRECTORY_OPERATIONS)
                        log_operation(
                            f"{action} {diff.left_path}",
                            categories,
                            LogStatus.SUCCESS,
                        )
                        self.success_count += 1
                elif diff.operation == OP_DELETE_BOTH:
                    if os.path.lexists(diff.left_path):
                        candidate_left_dirs.add(os.path.dirname(diff.left_path))
                        self._delete_item(diff.left_path, diff.is_directory)
                    if os.path.lexists(diff.right_path):
                        candidate_right_dirs.add(os.path.dirname(diff.right_path))
                        self._delete_item(diff.right_path, diff.is_directory)
                    categories = [LogCategory.DELETE]
                    if diff.is_directory:
                        categories.append(LogCategory.DIRECTORY_OPERATIONS)
                    log_operation(
                        f"Delete both {diff.left_path} & {diff.right_path}",
                        categories,
                        LogStatus.SUCCESS,
                    )
                    self.success_count += 1
                elif diff.operation in (OP_DO_NOTHING, OP_EQUAL, OP_CONFLICT):
                    pass
            except Exception as e:
                err_msg = f"{diff.rel_path}: {e}"
                self.errors.append(err_msg)
                log_operation(f"Sync error on {diff.rel_path}: {e}", [LogCategory.COPY_MOVE_LINK], LogStatus.ERROR)

        # Bottom-up pruning of empty directories
        if candidate_right_dirs and self.right_dir:
            self._prune_empty_directories(candidate_right_dirs, self.right_dir)
        if candidate_left_dirs and self.left_dir:
            self._prune_empty_directories(candidate_left_dirs, self.left_dir)

        error_count = len(self.errors)
        if self._cancelled:
            self.finished_sync.emit(False, tr("Cancelled."), error_count)
        else:
            noun = ntr("item", "items", self.success_count)
            msg = safe_tr("Synchronized %d %s successfully.", self.success_count, noun)
            if error_count > 0:
                err_noun = ntr("error", "errors", error_count)
                msg += " " + safe_tr("%d %s occurred.", error_count, err_noun)
            self.finished_sync.emit(error_count == 0, msg, error_count)


class OverwriteConfirmDialog(QDialog):
    """Modal prompt to confirm overwriting an individual file during synchronization."""
    def __init__(
        self,
        src: str,
        dst: str,
        src_size: int,
        src_mtime: float,
        dst_size: int,
        dst_mtime: float,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Confirm File Overwrite"))
        self.resize(520, 240)
        self.decision = "cancel"

        layout = QVBoxLayout(self)
        msg_lbl = QLabel(tr("Target file already exists. Overwrite?"), self)
        msg_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
        layout.addWidget(msg_lbl)

        info_gb = QGroupBox(tr("File Details"), self)
        info_layout = QVBoxLayout(info_gb)
        info_layout.addWidget(QLabel(f"<b>{tr('Target:')}</b> {dst}", self))
        info_layout.addWidget(QLabel(
            f"   {tr('Existing:')} {_format_file_size(dst_size)}, {_format_mtime(dst_mtime)}", self
        ))
        info_layout.addWidget(QLabel(f"<b>{tr('Source:')}</b> {src}", self))
        info_layout.addWidget(QLabel(
            f"   {tr('New:')} {_format_file_size(src_size)}, {_format_mtime(src_mtime)}", self
        ))
        layout.addWidget(info_gb)

        btn_layout = QHBoxLayout()
        btn_overwrite = QPushButton(tr("Overwrite"), self)
        btn_overwrite_all = QPushButton(tr("Overwrite All"), self)
        btn_skip = QPushButton(tr("Skip"), self)
        btn_skip_all = QPushButton(tr("Skip All"), self)
        btn_cancel = QPushButton(tr("Cancel"), self)

        def make_handler(dec: str):
            def handler():
                self.decision = dec
                self.accept()
            return handler

        btn_overwrite.clicked.connect(make_handler("overwrite"))
        btn_overwrite_all.clicked.connect(make_handler("overwrite_all"))
        btn_skip.clicked.connect(make_handler("skip"))
        btn_skip_all.clicked.connect(make_handler("skip_all"))
        btn_cancel.clicked.connect(make_handler("cancel"))

        btn_layout.addWidget(btn_overwrite)
        btn_layout.addWidget(btn_overwrite_all)
        btn_layout.addWidget(btn_skip)
        btn_layout.addWidget(btn_skip_all)
        btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)


class SyncPerformDialog(QDialog):
    """
    Pre-flight execution modal for directory synchronization (fsyncdirsperformdlg.pas).
    Allows fine-grained selection of directional operations and overwrite confirmations.
    """
    def __init__(
        self,
        diffs: list[SyncDiffItem],
        left_dir: str,
        right_dir: str,
        parent=None,
        skipped_count: int = 0,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Synchronize"))
        self.resize(540, 360)
        self.skipped_count = skipped_count

        self.copy_r = sum(1 for d in diffs if d.operation == OP_COPY_RIGHT)
        self.copy_l = sum(1 for d in diffs if d.operation == OP_COPY_LEFT)
        self.del_r = sum(1 for d in diffs if d.operation == OP_DELETE_RIGHT)
        self.del_l = sum(1 for d in diffs if d.operation == OP_DELETE_LEFT)
        self.del_b = sum(1 for d in diffs if d.operation == OP_DELETE_BOTH)

        # Count how many files will be overwritten
        self.overwrites = sum(
            1 for d in diffs
            if (d.operation == OP_COPY_RIGHT and os.path.lexists(d.right_path) and not d.is_directory)
            or (d.operation == OP_COPY_LEFT and os.path.lexists(d.left_path) and not d.is_directory)
        )

        layout = QVBoxLayout(self)

        # Paths overview
        paths_gb = QGroupBox(tr("Paths"), self)
        paths_layout = QVBoxLayout(paths_gb)
        lbl_l = QLabel(f"<b>{tr('Left:')}</b> {left_dir}", self)
        lbl_l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl_r = QLabel(f"<b>{tr('Right:')}</b> {right_dir}", self)
        lbl_r.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        paths_layout.addWidget(lbl_l)
        paths_layout.addWidget(lbl_r)
        layout.addWidget(paths_gb)

        # Operations group
        ops_gb = QGroupBox(tr("Operations"), self)
        ops_layout = QVBoxLayout(ops_gb)

        self.chk_copy_right = QCheckBox(
            safe_tr("Copy Left -> Right (%d %s)", self.copy_r, ntr("item", "items", self.copy_r)), self
        )
        self.chk_copy_right.setChecked(self.copy_r > 0)
        self.chk_copy_right.setEnabled(self.copy_r > 0)
        ops_layout.addWidget(self.chk_copy_right)

        self.chk_copy_left = QCheckBox(
            safe_tr("Copy Right -> Left (%d %s)", self.copy_l, ntr("item", "items", self.copy_l)), self
        )
        self.chk_copy_left.setChecked(self.copy_l > 0)
        self.chk_copy_left.setEnabled(self.copy_l > 0)
        ops_layout.addWidget(self.chk_copy_left)

        self.chk_delete_right = QCheckBox(
            safe_tr("Delete from Right (%d %s)", self.del_r, ntr("item", "items", self.del_r)), self
        )
        self.chk_delete_right.setChecked(self.del_r > 0)
        self.chk_delete_right.setEnabled(self.del_r > 0)
        ops_layout.addWidget(self.chk_delete_right)

        self.chk_delete_left = QCheckBox(
            safe_tr("Delete from Left (%d %s)", self.del_l, ntr("item", "items", self.del_l)), self
        )
        self.chk_delete_left.setChecked(self.del_l > 0)
        self.chk_delete_left.setEnabled(self.del_l > 0)
        ops_layout.addWidget(self.chk_delete_left)

        self.chk_delete_both = QCheckBox(
            safe_tr("Delete on Both (%d %s)", self.del_b, ntr("item", "items", self.del_b)), self
        )
        self.chk_delete_both.setChecked(self.del_b > 0)
        self.chk_delete_both.setEnabled(self.del_b > 0)
        ops_layout.addWidget(self.chk_delete_both)

        # Overwrite confirm
        if self.overwrites > 0:
            ov_text = safe_tr("Confirm overwrite of existing files (%d will be overwritten)", self.overwrites)
        else:
            ov_text = tr("Confirm overwrite of existing files")
        self.chk_confirm_overwrites = QCheckBox(ov_text, self)
        self.chk_confirm_overwrites.setChecked(self.overwrites > 0)
        self.chk_confirm_overwrites.setEnabled(self.overwrites > 0)
        ops_layout.addWidget(self.chk_confirm_overwrites)

        if self.skipped_count > 0:
            self.lbl_skipped = QLabel(
                safe_tr("Skipped / Conflicts: %d items (will not be synchronized)", self.skipped_count),
                self,
            )
            self.lbl_skipped.setStyleSheet("color: #888888; font-style: italic;")
            ops_layout.addWidget(self.lbl_skipped)

        layout.addWidget(ops_gb)

        # Buttons
        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.button_box.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Start Synchronization"))
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)

    def enabled_operations(self) -> set[str]:
        ops: set[str] = set()
        if self.chk_copy_right.isChecked():
            ops.add(OP_COPY_RIGHT)
        if self.chk_copy_left.isChecked():
            ops.add(OP_COPY_LEFT)
        if self.chk_delete_right.isChecked():
            ops.add(OP_DELETE_RIGHT)
        if self.chk_delete_left.isChecked():
            ops.add(OP_DELETE_LEFT)
        if self.chk_delete_both.isChecked():
            ops.add(OP_DELETE_BOTH)
        return ops

    def confirm_overwrites(self) -> bool:
        return self.chk_confirm_overwrites.isChecked()


class SyncErrorsDialog(QDialog):
    """Scrollable error report dialog shown after a sync with failures."""
    def __init__(self, errors: list[str], summary: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Sync Errors Summary"))
        self.resize(640, 400)
        layout = QVBoxLayout(self)
        lbl = QLabel(summary, self)
        lbl.setWordWrap(True)
        layout.addWidget(lbl)
        self._error_text = QPlainTextEdit(self)
        self._error_text.setReadOnly(True)
        self._error_text.setPlainText("\n".join(errors))
        layout.addWidget(self._error_text)
        btn_layout = QHBoxLayout()
        copy_btn = QPushButton(tr("Copy All"), self)
        copy_btn.clicked.connect(self._copy_all)
        close_btn = QPushButton(tr("Close"), self)
        close_btn.clicked.connect(self.accept)
        btn_layout.addWidget(copy_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)

    def _copy_all(self) -> None:
        QApplication.clipboard().setText(self._error_text.toPlainText())


class SyncDirsDialog(QDialog):
    """
    Directory synchronization tool window (cm_SyncDirs).
    Provides side-by-side directory diffing, inspection, and synchronization.
    """
    # Allowed operations cycling order for user overrides
    _OP_CYCLE = [OP_COPY_RIGHT, OP_COPY_LEFT, OP_DO_NOTHING, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH]

    def __init__(
        self,
        left_dir: str,
        right_dir: str,
        selected_items: list[str] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.left_dir = os.path.abspath(left_dir)
        self.right_dir = os.path.abspath(right_dir)
        self.selected_items = list(selected_items) if selected_items else []
        self.has_synced = False  # Track whether sync succeeded for parent refresh
        self.setWindowTitle(tr("Synchronize Directories"))
        self.resize(1020, 600)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.diffs: list[SyncDiffItem] = []

        self.comp_worker: SyncCompareWorker | None = None
        self.exec_worker: SyncExecuteWorker | None = None

        layout = QVBoxLayout(self)

        # -- Directories display and editing --
        dir_layout = QHBoxLayout()

        # Left directory box
        self.left_label = QLabel(tr("Left:"), self)
        dir_layout.addWidget(self.left_label)
        self.left_dir_edit = QLineEdit(self.left_dir, self)
        self.left_browse_btn = QPushButton("...", self)
        self.left_browse_btn.setToolTip(tr("Select the source directory on the left"))
        self.left_browse_btn.setFixedWidth(30)
        self.left_browse_btn.setStyleSheet("padding: 2px 4px;")
        self.left_browse_btn.clicked.connect(self._browse_left_dir)
        dir_layout.addWidget(self.left_dir_edit)
        dir_layout.addWidget(self.left_browse_btn)

        # Swap button
        self.swap_btn = QPushButton("⇄", self)
        self.swap_btn.setToolTip(tr("Swap Left and Right directories and re-compare"))
        self.swap_btn.setFixedWidth(32)
        self.swap_btn.setStyleSheet("padding: 2px 4px;")
        self.swap_btn.clicked.connect(self._on_swap_dirs)
        dir_layout.addWidget(self.swap_btn)

        # Right directory box
        self.right_label = QLabel(tr("Right:"), self)
        dir_layout.addWidget(self.right_label)
        self.right_dir_edit = QLineEdit(self.right_dir, self)
        self.right_browse_btn = QPushButton("...", self)
        self.right_browse_btn.setToolTip(tr("Select the target directory on the right"))
        self.right_browse_btn.setFixedWidth(30)
        self.right_browse_btn.setStyleSheet("padding: 2px 4px;")
        self.right_browse_btn.clicked.connect(self._browse_right_dir)
        dir_layout.addWidget(self.right_dir_edit)
        dir_layout.addWidget(self.right_browse_btn)

        layout.addLayout(dir_layout)

        # -- Settings group --
        self.settings_group = QGroupBox(tr("Synchronize Settings"), self)
        settings_layout = QHBoxLayout(self.settings_group)
        settings_layout.setSpacing(18)

        self.recursive_cb = QCheckBox(tr("Compare subdirectories"), self.settings_group)
        self.recursive_cb.setToolTip(tr("Recursively dive into all subdirectories to compare files across every nested level"))
        self.recursive_cb.setChecked(True)

        self.content_cb = QCheckBox(tr("Compare by content"), self.settings_group)
        self.content_cb.setToolTip(tr("Perform byte-by-byte content comparison; slower, but catches differing files even if dates match"))
        self.ignore_date_cb = QCheckBox(tr("Ignore date"), self.settings_group)
        self.ignore_date_cb.setToolTip(tr("Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones"))
        self.asymmetric_cb = QCheckBox(
            tr("Asymmetric (Left -> Right Mirror)"), self.settings_group
        )
        self.asymmetric_cb.setToolTip(tr("Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left"))
        self.asymmetric_cb.stateChanged.connect(self._on_asymmetric_changed)

        self.only_selected_cb = QCheckBox(tr("Only selected"), self.settings_group)
        if self.selected_items:
            self.only_selected_cb.setChecked(True)
            self.only_selected_cb.setEnabled(True)
            self.only_selected_cb.setText(safe_tr("Only selected (%d)", len(self.selected_items)))
            self.only_selected_cb.setToolTip(tr("Limit comparison only to the files and folders selected in the main panel"))
        else:
            self.only_selected_cb.setChecked(False)
            self.only_selected_cb.setEnabled(False)
            self.only_selected_cb.setToolTip(
                tr("Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)")
            )
        self.only_selected_cb.stateChanged.connect(self._on_only_selected_changed)

        self.filter_label = QLabel(tr("Filter:"), self.settings_group)
        self.filter_edit = QComboBox(self.settings_group)
        self.filter_edit.setEditable(True)
        self.filter_edit.setInsertPolicy(QComboBox.InsertPolicy.InsertAtTop)
        self.filter_edit.setFixedWidth(140)
        self.filter_edit.setToolTip(
            tr("Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.")
        )

        settings_layout.addWidget(self.recursive_cb)
        settings_layout.addWidget(self.content_cb)
        settings_layout.addWidget(self.ignore_date_cb)
        settings_layout.addWidget(self.asymmetric_cb)
        settings_layout.addWidget(self.only_selected_cb)
        settings_layout.addStretch()
        settings_layout.addWidget(self.filter_label)
        settings_layout.addWidget(self.filter_edit)

        layout.addWidget(self.settings_group)

        # -- Display filter check buttons --
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(16)
        self.show_label = QLabel(tr("Show:"), self)
        filter_bar.addWidget(self.show_label)

        self.show_copy_right_cb = QCheckBox(tr("→ Copy Right"), self)
        self.show_copy_right_cb.setToolTip(tr("Show files that need to be copied or updated from Left to Right"))
        self.show_copy_right_cb.setChecked(True)

        self.show_copy_left_cb = QCheckBox(tr("← Copy Left"), self)
        self.show_copy_left_cb.setToolTip(tr("Show files that need to be copied or updated from Right to Left"))
        self.show_copy_left_cb.setChecked(True)

        self.show_delete_cb = QCheckBox(tr("✕ Delete"), self)
        self.show_delete_cb.setToolTip(tr("Show files marked for deletion on either or both sides"))
        self.show_delete_cb.setChecked(True)

        self.show_equal_cb = QCheckBox(tr("= Equal"), self)
        self.show_equal_cb.setToolTip(tr("Show files that are completely identical on both sides"))
        self.show_equal_cb.setChecked(False)

        self.show_conflict_cb = QCheckBox(tr("≠ Conflict / Skip"), self)
        self.show_conflict_cb.setToolTip(tr("Show items with conflicts (like file vs directory) or manually skipped entries"))
        self.show_conflict_cb.setChecked(True)

        self.show_duplicates_cb = QCheckBox(tr("Duplicates"), self)
        self.show_duplicates_cb.setToolTip(tr("Show files that exist on both sides, whether identical or different"))
        self.show_duplicates_cb.setChecked(True)

        self.show_singles_cb = QCheckBox(tr("Singles"), self)
        self.show_singles_cb.setToolTip(tr("Show orphan files that exist on one side only"))
        self.show_singles_cb.setChecked(True)

        for cb in (
            self.show_copy_right_cb,
            self.show_copy_left_cb,
            self.show_delete_cb,
            self.show_equal_cb,
            self.show_conflict_cb,
            self.show_duplicates_cb,
            self.show_singles_cb,
        ):
            cb.stateChanged.connect(self._apply_display_filter)
            filter_bar.addWidget(cb)

        filter_bar.addStretch()
        layout.addLayout(filter_bar)

        # -- Comparison table (Classic 7-Column Layout) --
        self.table = QTableWidget(self)
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([
            tr("Relative Path"),
            tr("Left Size"),
            tr("Left Date"),
            tr("Direction"),
            tr("Right Date"),
            tr("Right Size"),
            tr("Status"),
        ])
        dir_header = self.table.horizontalHeaderItem(3)
        if dir_header:
            dir_header.setToolTip(tr("Double-click to change sync action"))
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        default_widths = [0, 90, 150, 60, 150, 90, 160]
        for col in range(1, 7):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(col, default_widths[col])

        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        self.table.itemSelectionChanged.connect(self._on_table_selection_changed)

        layout.addWidget(self.table)

        # -- Progress bar and status label --
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setVisible(False)
        self.status_lbl = QLabel(tr("Ready. Click 'Compare' to inspect directories."), self)

        layout.addWidget(self.progress_bar)
        layout.addWidget(self.status_lbl)

        # -- Action buttons --
        btn_layout = QHBoxLayout()
        self.compare_btn = QPushButton(tr("Compare"), self)
        self.compare_btn.setToolTip(tr("Scan both directories and list all differences between them"))
        self.compare_btn.clicked.connect(self._on_compare)

        self.sync_btn = QPushButton(tr("Synchronize"), self)
        self.sync_btn.setToolTip(tr("Open pre-flight dialog to preview and execute the file copy and delete operations"))
        self.sync_btn.setEnabled(False)
        self.sync_btn.clicked.connect(self._on_sync)

        self.stop_btn = QPushButton(tr("Stop"), self)
        self.stop_btn.setToolTip(tr("Immediately cancel the ongoing directory comparison or file synchronization"))
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop)

        # Convenience aliases for programmatic access & demo automation
        self.btn_compare = self.compare_btn
        self.btn_sync = self.sync_btn
        self.btn_stop = self.stop_btn

        from .rich_tooltip import attach_rich_tooltip
        attach_rich_tooltip(self.compare_btn, "dlg_sync_compare")
        attach_rich_tooltip(self.sync_btn, "dlg_sync_sync")


        self.btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_btn = self.btn_box.button(QDialogButtonBox.StandardButton.Close)
        if close_btn:
            close_btn.setToolTip(tr("Close the directory synchronization dialog"))
        self.btn_box.rejected.connect(self.close)

        btn_layout.addWidget(self.compare_btn)
        btn_layout.addWidget(self.sync_btn)
        btn_layout.addWidget(self.stop_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_box)

        layout.addLayout(btn_layout)

        self._load_settings()

    # ------------------------------------------------------------------
    # Settings Persistence
    # ------------------------------------------------------------------

    def _load_settings(self) -> None:
        """Load sync dialog settings and filter history from Config."""
        cfg = Config()

        def _get_bool(key: str, default: bool) -> bool:
            val = cfg.get("sync_dirs", key, default=default)
            if isinstance(val, bool):
                return val
            if isinstance(val, str):
                return val.lower() in ("true", "1", "yes")
            if isinstance(val, (int, float)):
                return bool(val)
            return default

        self.recursive_cb.setChecked(_get_bool("recursive", True))
        self.asymmetric_cb.setChecked(_get_bool("asymmetric", False))
        self.content_cb.setChecked(_get_bool("by_content", False))
        self.ignore_date_cb.setChecked(_get_bool("ignore_date", False))
        self.ignore_date_cb.setEnabled(True)

        self.show_copy_right_cb.setChecked(_get_bool("show_copy_right", True))
        self.show_copy_left_cb.setChecked(_get_bool("show_copy_left", True))
        self.show_delete_cb.setChecked(_get_bool("show_delete", True))
        self.show_equal_cb.setChecked(_get_bool("show_equal", False))
        self.show_conflict_cb.setChecked(_get_bool("show_conflict", True))
        self.show_duplicates_cb.setChecked(_get_bool("show_duplicates", True))
        self.show_singles_cb.setChecked(_get_bool("show_singles", True))

        raw_history = cfg.get("sync_dirs", "filter_history", default=["*.*"])
        if isinstance(raw_history, list):
            history = [str(x) for x in raw_history if str(x).strip()]
        elif isinstance(raw_history, str):
            history = [x.strip() for x in raw_history.split("|") if x.strip()]
        else:
            history = []
        if not history:
            history = ["*.*"]

        last_filter = str(cfg.get("sync_dirs", "last_filter", default="*.*")).strip() or "*.*"
        if last_filter not in history:
            history.insert(0, last_filter)

        self.filter_edit.clear()
        for item in history[:15]:
            self.filter_edit.addItem(item)
        self.filter_edit.setCurrentText(last_filter)

        win_w = cfg.get("sync_dirs", "window_width", default=1020)
        win_h = cfg.get("sync_dirs", "window_height", default=600)
        if isinstance(win_w, int) and isinstance(win_h, int) and win_w > 400 and win_h > 300:
            self.resize(win_w, win_h)

        col_widths = cfg.get("sync_dirs", "col_widths", default=[])
        if isinstance(col_widths, list) and len(col_widths) == 7:
            for col in range(1, 7):
                if isinstance(col_widths[col], int) and col_widths[col] > 10:
                    self.table.setColumnWidth(col, col_widths[col])

    def _save_settings(self) -> None:
        """Save sync dialog settings, window geometry, column widths, and filter history to Config."""
        cfg = Config()
        cfg.set("sync_dirs", "recursive", self.recursive_cb.isChecked())
        cfg.set("sync_dirs", "by_content", self.content_cb.isChecked())
        cfg.set("sync_dirs", "ignore_date", self.ignore_date_cb.isChecked())
        cfg.set("sync_dirs", "asymmetric", self.asymmetric_cb.isChecked())
        cfg.set("sync_dirs", "show_copy_right", self.show_copy_right_cb.isChecked())
        cfg.set("sync_dirs", "show_copy_left", self.show_copy_left_cb.isChecked())
        cfg.set("sync_dirs", "show_delete", self.show_delete_cb.isChecked())
        cfg.set("sync_dirs", "show_equal", self.show_equal_cb.isChecked())
        cfg.set("sync_dirs", "show_conflict", self.show_conflict_cb.isChecked())
        cfg.set("sync_dirs", "show_duplicates", self.show_duplicates_cb.isChecked())
        cfg.set("sync_dirs", "show_singles", self.show_singles_cb.isChecked())

        cfg.set("sync_dirs", "window_width", self.width())
        cfg.set("sync_dirs", "window_height", self.height())
        col_widths = [self.table.columnWidth(i) for i in range(7)]
        cfg.set("sync_dirs", "col_widths", col_widths)

        current_filter = self.filter_edit.currentText().strip() or "*.*"
        cfg.set("sync_dirs", "last_filter", current_filter)

        # Build history list: current_filter first, then combo items deduplicated, max 15
        history: list[str] = [current_filter]
        for i in range(self.filter_edit.count()):
            item = self.filter_edit.itemText(i).strip()
            if item and item not in history:
                history.append(item)
        if "*.*" not in history:
            history.append("*.*")
        history = history[:15]
        cfg.set("sync_dirs", "filter_history", history)
        cfg.save()

    # ------------------------------------------------------------------
    # Directory Browsing
    # ------------------------------------------------------------------

    def _browse_left_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Left Directory"), self.left_dir_edit.text())
        if path:
            self.left_dir_edit.setText(os.path.abspath(path))

    def _browse_right_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Right Directory"), self.right_dir_edit.text())
        if path:
            self.right_dir_edit.setText(os.path.abspath(path))

    def _on_swap_dirs(self) -> None:
        """Swap left and right directories and automatically re-compare."""
        left_val = self.left_dir_edit.text()
        right_val = self.right_dir_edit.text()
        self.left_dir_edit.setText(right_val)
        self.right_dir_edit.setText(left_val)
        self._on_compare()

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Comparison Workflow
    # ------------------------------------------------------------------

    def _on_only_selected_changed(self, _state: int) -> None:
        """Trigger re-compare when 'Only selected' checkbox state is changed."""
        self._on_compare()

    def _on_compare(self) -> None:
        self.left_dir = os.path.abspath(self.left_dir_edit.text().strip())
        self.right_dir = os.path.abspath(self.right_dir_edit.text().strip())

        cur_filter = self.filter_edit.currentText().strip()
        if cur_filter:
            idx = self.filter_edit.findText(cur_filter)
            if idx != -1:
                self.filter_edit.removeItem(idx)
            self.filter_edit.insertItem(0, cur_filter)
            self.filter_edit.setCurrentIndex(0)
            while self.filter_edit.count() > 15:
                self.filter_edit.removeItem(self.filter_edit.count() - 1)

        if not os.path.isdir(self.left_dir):
            QMessageBox.warning(self, tr("Invalid Directory"), safe_tr("Left directory does not exist:\n%s", self.left_dir))
            return
        if not os.path.isdir(self.right_dir):
            QMessageBox.warning(self, tr("Invalid Directory"), safe_tr("Right directory does not exist:\n%s", self.right_dir))
            return

        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        self.diffs = []
        self.compare_btn.setEnabled(False)
        self.sync_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.settings_group.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)

        sel_items = self.selected_items if self.only_selected_cb.isChecked() else None
        self.comp_worker = SyncCompareWorker(
            left_dir=self.left_dir,
            right_dir=self.right_dir,
            recursive=self.recursive_cb.isChecked(),
            by_content=self.content_cb.isChecked(),
            ignore_date=self.ignore_date_cb.isChecked(),
            asymmetric=self.asymmetric_cb.isChecked(),
            file_filter=self.filter_edit.currentText(),
            selected_items=sel_items,
        )
        self.comp_worker.progress.connect(self.status_lbl.setText)
        self.comp_worker.finished_compare.connect(self._on_compare_finished)
        self.comp_worker.start()

    def _on_compare_finished(self, diffs: list[SyncDiffItem]) -> None:
        self.diffs = diffs
        self.compare_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.settings_group.setEnabled(True)
        self.progress_bar.setVisible(False)

        if self.comp_worker and self.comp_worker.permission_errors:
            log_operation(
                f"Sync compare: permission denied on {len(self.comp_worker.permission_errors)} paths",
                [LogCategory.FILE_SYSTEM],
                LogStatus.WARNING,
            )

        self._apply_display_filter()
        self._update_status_bar()

    # ------------------------------------------------------------------
    # Display and Filtering
    # ------------------------------------------------------------------

    @staticmethod
    def _color_for_op(op: str) -> QColor:
        """Return theme color for operation type."""
        if op == OP_COPY_RIGHT:
            return QColor(0, 128, 0)
        elif op == OP_COPY_LEFT:
            return QColor(0, 102, 204)
        elif op in (OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH):
            return QColor(204, 0, 0)
        elif op == OP_CONFLICT:
            return QColor(255, 69, 0)
        elif op == OP_DO_NOTHING:
            return QColor(128, 128, 128)
        elif op == OP_EQUAL:
            return QColor(100, 100, 100)
        return QColor(0, 0, 0)

    def _update_status_bar(self) -> None:
        """Dynamically recalculate status bar statistics and sync button state."""
        diffs = self.diffs
        total = len(diffs)
        equal_cnt = sum(1 for d in diffs if d.operation == OP_EQUAL)
        copy_r_cnt = sum(1 for d in diffs if d.operation == OP_COPY_RIGHT)
        copy_l_cnt = sum(1 for d in diffs if d.operation == OP_COPY_LEFT)
        del_r_cnt = sum(1 for d in diffs if d.operation == OP_DELETE_RIGHT)
        del_l_cnt = sum(1 for d in diffs if d.operation == OP_DELETE_LEFT)
        del_b_cnt = sum(1 for d in diffs if d.operation == OP_DELETE_BOTH)
        conflict_cnt = sum(1 for d in diffs if d.operation in (OP_CONFLICT, OP_DO_NOTHING))

        status_text = safe_tr(
            "Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)",
            total,
            equal_cnt,
            copy_r_cnt,
            copy_l_cnt,
            del_r_cnt,
            del_l_cnt,
            del_b_cnt,
            conflict_cnt,
        )
        if self.comp_worker and self.comp_worker.permission_errors:
            status_text += " " + safe_tr("[Warning: %d paths permission denied]", len(self.comp_worker.permission_errors))

        # Selected items live statistics
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if selected_rows:
            sel_l_bytes = 0
            sel_r_bytes = 0
            for r in selected_rows:
                item_0 = self.table.item(r, 0)
                if item_0:
                    rel_p = item_0.data(Qt.ItemDataRole.UserRole) or item_0.text()
                    diff_match = next((d for d in self.diffs if d.rel_path == rel_p), None)
                    if diff_match:
                        if diff_match.left_size > 0:
                            sel_l_bytes += diff_match.left_size
                        if diff_match.right_size > 0:
                            sel_r_bytes += diff_match.right_size
            status_text += "  " + safe_tr(
                "[Selected: %d / %d items, Left: %s, Right: %s]",
                len(selected_rows),
                total,
                _format_file_size(sel_l_bytes),
                _format_file_size(sel_r_bytes),
            )

        self.status_lbl.setText(status_text)

        actionable = [
            d for d in diffs
            if d.operation in (OP_COPY_RIGHT, OP_COPY_LEFT, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH)
        ]
        is_worker_running = (
            (self.comp_worker is not None and self.comp_worker.isRunning())
            or (self.exec_worker is not None and self.exec_worker.isRunning())
        )
        if not is_worker_running:
            self.sync_btn.setEnabled(len(actionable) > 0)

    def _on_table_selection_changed(self) -> None:
        """Update status bar when table row selection changes."""
        self._update_status_bar()

    def _detail_for_item(self, item: SyncDiffItem) -> str:
        """Return human-readable description for table status column."""
        if item.operation == OP_COPY_RIGHT:
            return tr("Copy to Right")
        elif item.operation == OP_COPY_LEFT:
            return tr("Copy to Left")
        elif item.operation == OP_DELETE_RIGHT:
            return tr("Delete from Right")
        elif item.operation == OP_DELETE_LEFT:
            return tr("Delete from Left")
        elif item.operation == OP_DELETE_BOTH:
            return tr("Delete on Both")
        elif item.operation == OP_CONFLICT:
            return safe_tr("Conflict (%s)", item.description)
        elif item.operation == OP_DO_NOTHING:
            return safe_tr("Skip (%s)", item.description)
        elif item.operation == OP_EQUAL:
            return tr("Equal")
        return item.description

    def _apply_display_filter(self, _state: int = 0) -> None:
        """Rebuild table rows matching the display filter checkboxes, preserving selection and scroll position."""
        # Preserve selection and scroll position
        selected_paths: set[str] = set()
        for idx in self.table.selectedIndexes():
            if idx.column() == 0:
                item_0 = self.table.item(idx.row(), 0)
                if item_0:
                    val = item_0.data(Qt.ItemDataRole.UserRole) or item_0.text()
                    selected_paths.add(val)
        v_scroll = self.table.verticalScrollBar().value()

        show_ops: set[str] = set()
        if self.show_copy_right_cb.isChecked():
            show_ops.add(OP_COPY_RIGHT)
        if self.show_copy_left_cb.isChecked():
            show_ops.add(OP_COPY_LEFT)
        if self.show_delete_cb.isChecked():
            show_ops.update({OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH})
        if self.show_equal_cb.isChecked():
            show_ops.add(OP_EQUAL)
        if self.show_conflict_cb.isChecked():
            show_ops.update({OP_CONFLICT, OP_DO_NOTHING})

        visible: list[SyncDiffItem] = []
        for d in self.diffs:
            if d.operation not in show_ops:
                continue
            is_dup = (d.left_size >= 0 or d.left_is_dir) and (d.right_size >= 0 or d.right_is_dir)
            if is_dup and not self.show_duplicates_cb.isChecked():
                continue
            if not is_dup and not self.show_singles_cb.isChecked():
                continue
            visible.append(d)

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(visible))

        bold_font = QFont()
        bold_font.setBold(True)

        for idx, diff in enumerate(visible):
            row_color = self._color_for_op(diff.operation)

            # 0: Relative Path
            p_item = SyncTableWidgetItem(diff.rel_path)
            p_item.setData(Qt.ItemDataRole.UserRole, diff.rel_path)
            self.table.setItem(idx, 0, p_item)

            # 1: Left Size
            ls_item = SyncTableWidgetItem(_format_file_size(diff.left_size))
            ls_item.setData(Qt.ItemDataRole.UserRole, diff.left_size)
            ls_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(idx, 1, ls_item)

            # 2: Left Date
            ld_item = SyncTableWidgetItem(_format_mtime(diff.left_mtime))
            ld_item.setData(Qt.ItemDataRole.UserRole, diff.left_mtime)
            self.table.setItem(idx, 2, ld_item)

            # 3: Direction
            dir_item = SyncTableWidgetItem(diff.operation)
            dir_item.setData(Qt.ItemDataRole.UserRole, diff.operation)
            dir_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            dir_item.setFont(bold_font)
            dir_item.setToolTip(tr("Double-click to change sync action"))
            self.table.setItem(idx, 3, dir_item)

            # 4: Right Date
            rd_item = SyncTableWidgetItem(_format_mtime(diff.right_mtime))
            rd_item.setData(Qt.ItemDataRole.UserRole, diff.right_mtime)
            self.table.setItem(idx, 4, rd_item)

            # 5: Right Size
            rs_item = SyncTableWidgetItem(_format_file_size(diff.right_size))
            rs_item.setData(Qt.ItemDataRole.UserRole, diff.right_size)
            rs_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(idx, 5, rs_item)

            # 6: Status
            st_item = SyncTableWidgetItem(self._detail_for_item(diff))
            st_item.setData(Qt.ItemDataRole.UserRole, self._detail_for_item(diff))
            self.table.setItem(idx, 6, st_item)

            for col_item in (p_item, ls_item, ld_item, dir_item, rd_item, rs_item, st_item):
                col_item.setForeground(row_color)

        self.table.setSortingEnabled(True)

        # Restore selection and scroll position
        if selected_paths and self.table.model():
            selection = QItemSelection()
            for r in range(self.table.rowCount()):
                item_0 = self.table.item(r, 0)
                if item_0:
                    val = item_0.data(Qt.ItemDataRole.UserRole) or item_0.text()
                    if val in selected_paths:
                        selection.select(
                            self.table.model().index(r, 0),
                            self.table.model().index(r, self.table.columnCount() - 1),
                        )
            self.table.selectionModel().select(
                selection,
                QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
        self.table.verticalScrollBar().setValue(v_scroll)

    def _on_asymmetric_changed(self, _state: int) -> None:
        """Update items in self.diffs when asymmetric checkbox is toggled (no disk I/O)."""
        asymmetric = self.asymmetric_cb.isChecked()
        updated = []
        for d in self.diffs:
            # Right-only item: left_size < 0 and not a left-side directory
            if d.left_size < 0 and not getattr(d, "left_is_dir", False):
                new_op = OP_DELETE_RIGHT if asymmetric else OP_COPY_LEFT
                new_desc = tr("Left missing")
                updated.append(d._replace(operation=new_op, description=new_desc))
            elif (
                d.left_size >= 0
                and d.right_size >= 0
                and d.right_mtime > d.left_mtime
                and d.operation in (OP_COPY_LEFT, OP_DO_NOTHING)
            ):
                new_op = OP_DO_NOTHING if asymmetric else OP_COPY_LEFT
                new_desc = (
                    tr("Right is newer (skipped in asymmetric)") if asymmetric
                    else tr("Right is newer")
                )
                updated.append(d._replace(operation=new_op, description=new_desc))
            else:
                updated.append(d)
        self.diffs = updated
        self._apply_display_filter()
        self._update_status_bar()

    # ------------------------------------------------------------------
    # User Actions: Double Click, Space, Context Menu
    # ------------------------------------------------------------------

    def _on_cell_double_clicked(self, row: int, col: int) -> None:
        """
        Handle cell double click:
        - Direction column (col 3): Cycle operation direction.
        - Other columns: Open DiffViewerDialog or UniversalViewerDialog.
        """
        if row < 0 or row >= self.table.rowCount():
            return

        rel_item = self.table.item(row, 0)
        if not rel_item:
            return
        rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()

        diff_item = next((d for d in self.diffs if d.rel_path == rel_path), None)
        if not diff_item:
            return

        if col == 3:
            # Cycle direction
            self._cycle_operation(diff_item, row)
        else:
            # View / Diff
            self._open_diff_or_view(diff_item)

    def _cycle_operation(self, item: SyncDiffItem, row: int) -> None:
        """Cycle operation among allowed choices based on left/right side existence."""
        if item.operation == OP_EQUAL:
            return

        has_left = (item.left_size >= 0 or getattr(item, "left_is_dir", False))
        has_right = (item.right_size >= 0 or getattr(item, "right_is_dir", False))

        if has_left and not has_right:
            allowed_cycle = [OP_COPY_RIGHT, OP_DO_NOTHING, OP_DELETE_LEFT]
        elif has_right and not has_left:
            if self.asymmetric_cb.isChecked():
                allowed_cycle = [OP_DELETE_RIGHT, OP_DO_NOTHING]
            else:
                allowed_cycle = [OP_COPY_LEFT, OP_DO_NOTHING, OP_DELETE_RIGHT]
        else:
            allowed_cycle = [
                OP_COPY_RIGHT, OP_COPY_LEFT, OP_DO_NOTHING,
                OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH
            ]

        try:
            cur_idx = allowed_cycle.index(item.operation)
            next_op = allowed_cycle[(cur_idx + 1) % len(allowed_cycle)]
        except ValueError:
            next_op = allowed_cycle[0]

        # Update model
        new_item = item._replace(operation=next_op)
        for i, d in enumerate(self.diffs):
            if d.rel_path == item.rel_path:
                self.diffs[i] = new_item
                break

        # Update table row
        dir_item = self.table.item(row, 3)
        if dir_item:
            dir_item.setText(next_op)
            bold_font = dir_item.font()
            bold_font.setBold(True)
            dir_item.setFont(bold_font)

        st_item = self.table.item(row, 6)
        if st_item:
            st_item.setText(self._detail_for_item(new_item))

        row_color = self._color_for_op(next_op)
        for col_idx in range(self.table.columnCount()):
            item_col = self.table.item(row, col_idx)
            if item_col:
                item_col.setForeground(row_color)

        self._update_status_bar()

    def _open_diff_or_view(self, item: SyncDiffItem) -> None:
        """Launch DiffViewerDialog/UniversalViewerDialog for files, or reveal directory in file manager."""
        if item.is_directory or getattr(item, "left_is_dir", False) or getattr(item, "right_is_dir", False):
            if os.path.lexists(item.left_path):
                _reveal_in_finder(item.left_path)
            elif os.path.lexists(item.right_path):
                _reveal_in_finder(item.right_path)
            return

        l_exists = os.path.lexists(item.left_path) and not item.is_directory
        r_exists = os.path.lexists(item.right_path) and not item.is_directory

        if l_exists and r_exists:
            dlg = DiffViewerDialog(item.left_path, item.right_path, self)
            dlg.exec()
        elif l_exists:
            viewer = UniversalViewerDialog(item.left_path, self)
            viewer.show()
        elif r_exists:
            viewer = UniversalViewerDialog(item.right_path, self)
            viewer.show()

    def _get_active_diff(self) -> SyncDiffItem | None:
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not selected_rows:
            return None
        r = selected_rows[0]
        item = self.table.item(r, 0)
        if not item:
            return None
        rel_path = item.data(Qt.ItemDataRole.UserRole) or item.text()
        return next((d for d in self.diffs if d.rel_path == rel_path), None)

    def _view_left_file(self) -> None:
        diff = self._get_active_diff()
        if diff and os.path.lexists(diff.left_path) and not getattr(diff, "left_is_dir", diff.is_directory):
            UniversalViewerDialog(diff.left_path, self).show()

    def _view_right_file(self) -> None:
        diff = self._get_active_diff()
        if diff and os.path.lexists(diff.right_path) and not getattr(diff, "right_is_dir", diff.is_directory):
            UniversalViewerDialog(diff.right_path, self).show()

    def _compare_active_diff(self) -> None:
        diff = self._get_active_diff()
        if diff:
            self._open_diff_or_view(diff)

    def _copy_selection_to_clipboard(self) -> None:
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not selected_rows:
            return
        lines = []
        for r in selected_rows:
            item = self.table.item(r, 0)
            if not item:
                continue
            rel_path = item.data(Qt.ItemDataRole.UserRole) or item.text()
            diff = next((d for d in self.diffs if d.rel_path == rel_path), None)
            if diff:
                lines.append(
                    f"{diff.rel_path}\t{diff.operation}\t{_format_file_size(diff.left_size)}\t{_format_mtime(diff.left_mtime)}\t{_format_file_size(diff.right_size)}\t{_format_mtime(diff.right_mtime)}\t{diff.description}"
                )
        if lines:
            QApplication.clipboard().setText("\n".join(lines))

    def _copy_all_to_clipboard(self) -> None:
        """Copy all visible comparison table items to clipboard as TSV."""
        lines = []
        headers = [self.table.horizontalHeaderItem(col).text() for col in range(self.table.columnCount())]
        lines.append("\t".join(headers))
        for row in range(self.table.rowCount()):
            row_vals = []
            for col in range(self.table.columnCount()):
                item = self.table.item(row, col)
                row_vals.append(item.text() if item else "")
            lines.append("\t".join(row_vals))
        text = "\n".join(lines)
        QApplication.clipboard().setText(text)
        self.status_lbl.setText(safe_tr("All %d comparison items copied to clipboard.", self.table.rowCount()))

    def _export_to_csv(self) -> None:
        """Export comparison results to a CSV file."""
        if self.table.rowCount() == 0:
            QMessageBox.information(self, tr("Nothing to Export"), tr("The comparison list is currently empty."))
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export Comparison to CSV"),
            "",
            tr("CSV Files (*.csv);;All Files (*)"),
        )
        if not file_path:
            return

        try:
            with open(file_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                headers = [self.table.horizontalHeaderItem(col).text() for col in range(self.table.columnCount())]
                writer.writerow(headers)
                for row in range(self.table.rowCount()):
                    row_vals = []
                    for col in range(self.table.columnCount()):
                        item = self.table.item(row, col)
                        row_vals.append(item.text() if item else "")
                    writer.writerow(row_vals)
            QMessageBox.information(
                self,
                tr("Export Succeeded"),
                safe_tr("Exported %d items successfully to:\n%s", self.table.rowCount(), file_path),
            )
        except Exception as e:
            QMessageBox.critical(self, tr("Export Failed"), str(e))

    def _select_all(self) -> None:
        """Select all rows in the comparison table."""
        self.table.selectAll()

    def _invert_selection(self) -> None:
        """Invert selection across table rows."""
        sel_model = self.table.selectionModel()
        new_sel = QItemSelection()
        for r in range(self.table.rowCount()):
            if not sel_model.isRowSelected(r, self.table.rootIndex()):
                new_sel.select(
                    self.table.model().index(r, 0),
                    self.table.model().index(r, self.table.columnCount() - 1),
                )
        sel_model.select(new_sel, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def _reverse_directions(self, selected_rows: list[int]) -> None:
        reverse_map = {
            OP_COPY_RIGHT: OP_COPY_LEFT,
            OP_COPY_LEFT: OP_COPY_RIGHT,
            OP_DELETE_RIGHT: OP_DELETE_LEFT,
            OP_DELETE_LEFT: OP_DELETE_RIGHT,
        }
        for r in selected_rows:
            ri = self.table.item(r, 0)
            if ri:
                rp = ri.data(Qt.ItemDataRole.UserRole) or ri.text()
                item = next((d for d in self.diffs if d.rel_path == rp), None)
                if item and item.operation in reverse_map:
                    new_op = reverse_map[item.operation]
                    new_item = item._replace(operation=new_op)
                    for i, d in enumerate(self.diffs):
                        if d.rel_path == rp:
                            self.diffs[i] = new_item
                            break
        self._apply_display_filter()
        self._update_status_bar()

    def _restore_default_directions(self, selected_rows: list[int]) -> None:
        for r in selected_rows:
            ri = self.table.item(r, 0)
            if ri:
                rp = ri.data(Qt.ItemDataRole.UserRole) or ri.text()
                item = next((d for d in self.diffs if d.rel_path == rp), None)
                if item and getattr(item, "original_operation", ""):
                    new_item = item._replace(operation=item.original_operation)
                    for i, d in enumerate(self.diffs):
                        if d.rel_path == rp:
                            self.diffs[i] = new_item
                            break
        self._apply_display_filter()
        self._update_status_bar()

    def keyPressEvent(self, event) -> None:
        """Handle keyboard navigation: Space (cycle), Enter (diff), F3 (view), F2 (diff), Ctrl+C (clipboard), F5/Ctrl+R (compare), Del (delete), Esc (stop/close)."""
        if event.key() == Qt.Key.Key_Space:
            selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
            for row in selected_rows:
                rel_item = self.table.item(row, 0)
                if rel_item:
                    rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()
                    item = next((d for d in self.diffs if d.rel_path == rel_path), None)
                    if item:
                        self._cycle_operation(item, row)
            return
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
            if selected_rows:
                rel_item = self.table.item(selected_rows[0], 0)
                if rel_item:
                    rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()
                    item = next((d for d in self.diffs if d.rel_path == rel_path), None)
                    if item:
                        self._open_diff_or_view(item)
            return
        elif event.key() == Qt.Key.Key_F3:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._view_right_file()
            else:
                self._view_left_file()
            return
        elif event.key() == Qt.Key.Key_F2 or (
            event.key() == Qt.Key.Key_D
            and event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
        ):
            self._compare_active_diff()
            return
        elif event.matches(QKeySequence.StandardKey.Copy) or (
            event.key() == Qt.Key.Key_C
            and event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
        ):
            self._copy_selection_to_clipboard()
            return
        elif event.key() == Qt.Key.Key_F5 or (
            event.key() == Qt.Key.Key_R
            and event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
        ):
            if self.compare_btn.isEnabled():
                self._on_compare()
            return
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
            if selected_rows:
                asymmetric = self.asymmetric_cb.isChecked()
                for row in selected_rows:
                    rel_item = self.table.item(row, 0)
                    if rel_item:
                        rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()
                        item = next((d for d in self.diffs if d.rel_path == rel_path), None)
                        if item and item.operation != OP_EQUAL:
                            if asymmetric:
                                target_op = OP_DELETE_RIGHT
                            else:
                                if item.left_size >= 0 and item.right_size >= 0:
                                    target_op = OP_DELETE_BOTH
                                elif item.left_size >= 0:
                                    target_op = OP_DELETE_LEFT
                                else:
                                    target_op = OP_DELETE_RIGHT
                            new_item = item._replace(operation=target_op)
                            for i, d in enumerate(self.diffs):
                                if d.rel_path == rel_path:
                                    self.diffs[i] = new_item
                                    break
                self._apply_display_filter()
                self._update_status_bar()
            return
        elif event.key() == Qt.Key.Key_Asterisk:
            self._invert_selection()
            return
        elif event.key() == Qt.Key.Key_Escape:
            is_worker_running = (
                (self.comp_worker is not None and self.comp_worker.isRunning())
                or (self.exec_worker is not None and self.exec_worker.isRunning())
            )
            if is_worker_running:
                self._on_stop()
            else:
                self.reject()
            return

        super().keyPressEvent(event)

    def _show_context_menu(self, pos) -> None:
        """Show contextual menu on table items."""
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not selected_rows:
            return

        first_row = selected_rows[0]
        rel_item = self.table.item(first_row, 0)
        if not rel_item:
            return
        rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()
        first_diff = next((d for d in self.diffs if d.rel_path == rel_path), None)

        menu = QMenu(self)

        # Diff / View actions
        diff_action = menu.addAction(tr("Compare by Content (Diff Viewer)") + " (F2)")
        l_exists = first_diff and os.path.lexists(first_diff.left_path) and not first_diff.is_directory
        r_exists = first_diff and os.path.lexists(first_diff.right_path) and not first_diff.is_directory
        diff_action.setEnabled(bool(l_exists and r_exists))
        diff_action.triggered.connect(lambda: self._open_diff_or_view(first_diff))

        view_left = menu.addAction(tr("View Left File") + " (F3)")
        view_left.setEnabled(bool(l_exists))
        view_left.triggered.connect(lambda: UniversalViewerDialog(first_diff.left_path, self).show())

        view_right = menu.addAction(tr("View Right File") + " (Shift+F3)")
        view_right.setEnabled(bool(r_exists))
        view_right.triggered.connect(lambda: UniversalViewerDialog(first_diff.right_path, self).show())

        menu.addSeparator()

        # Bulk direction setting actions
        act_cr = menu.addAction(tr("Copy Left -> Right (->)"))
        act_cl = menu.addAction(tr("Copy Right -> Left (<-)"))
        act_dr = menu.addAction(tr("Delete on Right (X-)"))
        act_dl = menu.addAction(tr("Delete on Left (-X)"))
        act_db = menu.addAction(tr("Delete on Both (X-X)"))
        act_reverse = menu.addAction(tr("Reverse Directions"))
        act_default = menu.addAction(tr("Default Directions"))
        act_dn = menu.addAction(tr("Skip / Do Nothing (--)"))

        def apply_op(op_code: str):
            for r in selected_rows:
                ri = self.table.item(r, 0)
                if ri:
                    rp = ri.data(Qt.ItemDataRole.UserRole) or ri.text()
                    item = next((d for d in self.diffs if d.rel_path == rp), None)
                    if item and item.operation != OP_EQUAL:
                        new_item = item._replace(operation=op_code)
                        for i, d in enumerate(self.diffs):
                            if d.rel_path == rp:
                                self.diffs[i] = new_item
                                break
            self._apply_display_filter()
            self._update_status_bar()

        act_cr.triggered.connect(lambda: apply_op(OP_COPY_RIGHT))
        act_cl.triggered.connect(lambda: apply_op(OP_COPY_LEFT))
        act_dr.triggered.connect(lambda: apply_op(OP_DELETE_RIGHT))
        act_dl.triggered.connect(lambda: apply_op(OP_DELETE_LEFT))
        act_db.triggered.connect(lambda: apply_op(OP_DELETE_BOTH))
        act_reverse.triggered.connect(lambda: self._reverse_directions(selected_rows))
        act_default.triggered.connect(lambda: self._restore_default_directions(selected_rows))
        act_dn.triggered.connect(lambda: apply_op(OP_DO_NOTHING))

        menu.addSeparator()
        rev_left_label = tr("Reveal Left in Finder") if sys.platform == "darwin" else tr("Show Left in File Manager")
        act_rev_l = menu.addAction(rev_left_label)
        act_rev_l.setEnabled(bool(l_exists))
        act_rev_l.triggered.connect(lambda: _reveal_in_finder(first_diff.left_path))

        rev_right_label = tr("Reveal Right in Finder") if sys.platform == "darwin" else tr("Show Right in File Manager")
        act_rev_r = menu.addAction(rev_right_label)
        act_rev_r.setEnabled(bool(r_exists))
        act_rev_r.triggered.connect(lambda: _reveal_in_finder(first_diff.right_path))

        menu.addSeparator()

        # Selection helpers submenu
        ctrl_a = " (⌘A)" if sys.platform == "darwin" else " (Ctrl+A)"
        ctrl_c = " (⌘C)" if sys.platform == "darwin" else " (Ctrl+C)"
        sel_menu = menu.addMenu(tr("Selection"))
        sel_menu.addAction(tr("Select All") + ctrl_a).triggered.connect(self._select_all)
        sel_menu.addAction(tr("Invert Selection") + " (*)").triggered.connect(self._invert_selection)

        # Export & Copy submenu
        export_menu = menu.addMenu(tr("Export / Copy"))
        export_menu.addAction(tr("Copy Selected to Clipboard") + ctrl_c).triggered.connect(self._copy_selection_to_clipboard)
        export_menu.addAction(tr("Copy All to Clipboard")).triggered.connect(self._copy_all_to_clipboard)
        export_menu.addAction(tr("Export to CSV...")).triggered.connect(self._export_to_csv)

        act_copy = menu.addAction(tr("Copy to Clipboard") + ctrl_c)
        act_copy.triggered.connect(self._copy_selection_to_clipboard)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------
    # Synchronization Execution
    # ------------------------------------------------------------------

    def _on_sync(self) -> None:
        actionable = [
            d for d in self.diffs
            if d.operation in (OP_COPY_RIGHT, OP_COPY_LEFT, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH)
        ]

        if not actionable:
            QMessageBox.information(self, tr("Nothing to Synchronize"), tr("No files are marked for copying or deletion."))
            return

        skipped_count = sum(1 for d in self.diffs if d.operation in (OP_CONFLICT, OP_DO_NOTHING))
        perform_dlg = SyncPerformDialog(
            actionable, self.left_dir, self.right_dir, self, skipped_count=skipped_count
        )
        if perform_dlg.exec() != QDialog.DialogCode.Accepted:
            return

        enabled_ops = perform_dlg.enabled_operations()
        to_execute = [d for d in actionable if d.operation in enabled_ops]
        if not to_execute:
            QMessageBox.information(self, tr("Nothing to Synchronize"), tr("No operational directions were selected."))
            return

        # Check for heterogeneous collisions
        has_het_conflict = any(
            (getattr(d, "left_is_dir", False) != getattr(d, "right_is_dir", False))
            for d in to_execute
            if d.operation in (OP_COPY_RIGHT, OP_COPY_LEFT) and os.path.lexists(d.left_path) and os.path.lexists(d.right_path)
        )
        if has_het_conflict:
            res = QMessageBox.warning(
                self,
                tr("Dir/File Conflict Warning"),
                tr("One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return

        self.compare_btn.setEnabled(False)
        self.sync_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.settings_group.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)

        self.exec_worker = SyncExecuteWorker(
            to_execute,
            left_dir=self.left_dir,
            right_dir=self.right_dir,
            confirm_overwrites=perform_dlg.confirm_overwrites(),
        )
        self.exec_worker.progress.connect(self._on_sync_progress)
        self.exec_worker.finished_sync.connect(self._on_sync_finished)
        self.exec_worker.request_overwrite_confirm.connect(self._handle_overwrite_confirm)
        self.exec_worker.start()

    def _handle_overwrite_confirm(
        self,
        src: str,
        dst: str,
        src_size: int,
        src_mtime: float,
        dst_size: int,
        dst_mtime: float,
        event,
        resp_container,
    ) -> None:
        dlg = OverwriteConfirmDialog(src, dst, src_size, src_mtime, dst_size, dst_mtime, self)
        dlg.exec()
        resp_container[0] = dlg.decision
        event.set()

    def _on_sync_progress(self, filename: str, idx: int, total: int) -> None:
        self.status_lbl.setText(safe_tr("Synchronizing: %s", filename))
        if total > 0:
            self.progress_bar.setValue(int(((idx + 1) / total) * 100))

    def _on_sync_finished(self, success: bool, message: str, error_count: int) -> None:
        # Always restore UI state
        self.compare_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.settings_group.setEnabled(True)
        self.progress_bar.setVisible(False)
        # Re-evaluate actionable items to restore sync_btn state
        actionable = [
            d for d in self.diffs
            if d.operation in (OP_COPY_RIGHT, OP_COPY_LEFT, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH)
        ]
        self.sync_btn.setEnabled(len(actionable) > 0)
        if success:
            self.has_synced = True
            if error_count == 0:
                QMessageBox.information(self, tr("Synchronization Completed"), message)
            self._on_compare()  # Re-compare to show updated state
        else:
            if error_count > 0 and self.exec_worker and self.exec_worker.errors:
                SyncErrorsDialog(self.exec_worker.errors, message, self).exec()
            else:
                QMessageBox.warning(self, tr("Synchronization Results"), message)
            self.status_lbl.setText(tr("Ready."))
            if self.exec_worker and getattr(self.exec_worker, "success_count", 0) > 0:
                self.has_synced = True
                self._on_compare()

    def _on_stop(self) -> None:
        if self.comp_worker and self.comp_worker.isRunning():
            self.comp_worker.cancel()
            self.comp_worker.wait(3000)
        if self.exec_worker and self.exec_worker.isRunning():
            self.exec_worker.cancel()
            self.exec_worker.wait(3000)

        self.compare_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.settings_group.setEnabled(True)
        self.progress_bar.setVisible(False)
        self._update_status_bar()
        self.status_lbl.setText(self.status_lbl.text() + " — " + tr("Operation stopped."))

    def closeEvent(self, event) -> None:
        self._on_stop()
        self._save_settings()
        if self.has_synced:
            self.accept()
        else:
            self.reject()
        super().closeEvent(event)

    def reject(self) -> None:
        self._on_stop()
        self._save_settings()
        if self.has_synced:
            self.accept()
        else:
            super().reject()

    def accept(self) -> None:
        self._on_stop()
        self._save_settings()
        super().accept()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Synchronize Directories"))
        self.left_label.setText(tr("Left:"))
        self.right_label.setText(tr("Right:"))
        self.left_browse_btn.setToolTip(tr("Select the source directory on the left"))
        self.right_browse_btn.setToolTip(tr("Select the target directory on the right"))
        self.swap_btn.setToolTip(tr("Swap Left and Right directories and re-compare"))
        self.settings_group.setTitle(tr("Synchronize Settings"))
        self.recursive_cb.setText(tr("Compare subdirectories"))
        self.recursive_cb.setToolTip(tr("Recursively dive into all subdirectories to compare files across every nested level"))
        self.content_cb.setText(tr("Compare by content"))
        self.content_cb.setToolTip(tr("Perform byte-by-byte content comparison; slower, but catches differing files even if dates match"))
        self.ignore_date_cb.setText(tr("Ignore date"))
        self.ignore_date_cb.setToolTip(tr("Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones"))
        self.asymmetric_cb.setText(tr("Asymmetric (Left -> Right Mirror)"))
        self.asymmetric_cb.setToolTip(tr("Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left"))
        if self.selected_items:
            self.only_selected_cb.setText(safe_tr("Only selected (%d)", len(self.selected_items)))
            self.only_selected_cb.setToolTip(tr("Limit comparison only to the files and folders selected in the main panel"))
        else:
            self.only_selected_cb.setText(tr("Only selected"))
            self.only_selected_cb.setToolTip(
                tr("Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)")
            )
        self.filter_label.setText(tr("Filter:"))
        self.filter_edit.setToolTip(
            tr("Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.")
        )
        self.show_label.setText(tr("Show:"))
        self.show_copy_right_cb.setText(tr("→ Copy Right"))
        self.show_copy_right_cb.setToolTip(tr("Show files that need to be copied or updated from Left to Right"))
        self.show_copy_left_cb.setText(tr("← Copy Left"))
        self.show_copy_left_cb.setToolTip(tr("Show files that need to be copied or updated from Right to Left"))
        self.show_delete_cb.setText(tr("✕ Delete"))
        self.show_delete_cb.setToolTip(tr("Show files marked for deletion on either or both sides"))
        self.show_equal_cb.setText(tr("= Equal"))
        self.show_equal_cb.setToolTip(tr("Show files that are completely identical on both sides"))
        self.show_conflict_cb.setText(tr("≠ Conflict / Skip"))
        self.show_conflict_cb.setToolTip(tr("Show items with conflicts (like file vs directory) or manually skipped entries"))
        self.show_duplicates_cb.setText(tr("Duplicates"))
        self.show_duplicates_cb.setToolTip(tr("Show files that exist on both sides, whether identical or different"))
        self.show_singles_cb.setText(tr("Singles"))
        self.show_singles_cb.setToolTip(tr("Show orphan files that exist on one side only"))
        self.table.setHorizontalHeaderLabels([
            tr("Relative Path"),
            tr("Left Size"),
            tr("Left Date"),
            tr("Direction"),
            tr("Right Date"),
            tr("Right Size"),
            tr("Status"),
        ])
        dir_header = self.table.horizontalHeaderItem(3)
        if dir_header:
            dir_header.setToolTip(tr("Double-click to change sync action"))
        self.compare_btn.setText(tr("Compare"))
        from .rich_tooltip import update_rich_tooltip
        update_rich_tooltip(self.compare_btn, "dlg_sync_compare")
        self.sync_btn.setText(tr("Synchronize"))
        update_rich_tooltip(self.sync_btn, "dlg_sync_sync")
        self.stop_btn.setText(tr("Stop"))
        self.stop_btn.setToolTip(tr("Immediately cancel the ongoing directory comparison or file synchronization"))
        close_btn = self.btn_box.button(QDialogButtonBox.StandardButton.Close)
        if close_btn:
            close_btn.setText(tr("Close"))
            close_btn.setToolTip(tr("Close the directory synchronization dialog"))

        # Retranslate direction tooltip and status column in existing table rows
        for row in range(self.table.rowCount()):
            dir_item = self.table.item(row, 3)
            if dir_item:
                dir_item.setToolTip(tr("Double-click to change sync action"))
            item_0 = self.table.item(row, 0)
            if item_0:
                rel_p = item_0.data(Qt.ItemDataRole.UserRole) or item_0.text()
                diff_match = next((d for d in self.diffs if d.rel_path == rel_p), None)
                if diff_match:
                    st_item = self.table.item(row, 6)
                    if st_item:
                        st_item.setText(self._detail_for_item(diff_match))

        self._update_status_bar()
