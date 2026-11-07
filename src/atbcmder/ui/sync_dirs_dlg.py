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
import stat
import subprocess
import sys
import tempfile
import threading
import uuid
from contextlib import ExitStack
from typing import Callable, NamedTuple

from PySide6.QtCore import Qt, QThread, Signal, QItemSelection, QItemSelectionModel, QTimer
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QCheckBox, QTableWidget, QTableWidgetItem, QProgressBar, QGroupBox,
    QMessageBox, QHeaderView, QDialogButtonBox, QFileDialog, QMenu, QComboBox,
    QPlainTextEdit, QSizePolicy
)
from PySide6.QtGui import QAction, QColor, QFont, QGuiApplication, QKeySequence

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
    # Snapshots distinguish a deliberately missing side (None) from results
    # constructed by older callers that have no comparison snapshot.
    left_snapshot: tuple[tuple[object, ...], ...] | None = None
    right_snapshot: tuple[tuple[object, ...], ...] | None = None
    snapshot_captured: bool = False
    user_overridden: bool = False
    left_root_identity: tuple[object, ...] | None = None
    right_root_identity: tuple[object, ...] | None = None


def _stat_fingerprint(path: str) -> tuple[object, ...] | None:
    """Return a no-follow identity/metadata fingerprint for one directory entry."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    return ("", *_stat_metadata(st))


def _stat_metadata(st: os.stat_result) -> tuple[object, ...]:
    """Return the metadata fields shared by comparison snapshots and dirfd checks."""
    return (
        st.st_dev,
        st.st_ino,
        stat.S_IFMT(st.st_mode),
        st.st_mode,
        st.st_size,
        st.st_mtime_ns,
        st.st_ctime_ns,
    )


def _directory_identity(path: str) -> tuple[object, ...]:
    """Capture a root directory's canonical location and stable inode identity."""
    st = os.stat(path)
    if not stat.S_ISDIR(st.st_mode):
        raise NotADirectoryError(path)
    return (os.path.realpath(path), st.st_dev, st.st_ino, stat.S_IFMT(st.st_mode))


class _SnapshotCancelledError(RuntimeError):
    """Raised when a cancellable subtree snapshot is interrupted."""


def _path_snapshot(
    path: str, cancel_check: Callable[[], bool] | None = None
) -> tuple[tuple[object, ...], ...] | None:
    """Capture a no-follow metadata snapshot for a path and any affected subtree."""
    if cancel_check and cancel_check():
        raise _SnapshotCancelledError(path)
    if not os.path.lexists(path):
        return None

    root = os.path.abspath(path)
    pending = [(root, "")]
    entries: list[tuple[object, ...]] = []
    while pending:
        if cancel_check and cancel_check():
            raise _SnapshotCancelledError(path)
        current, relative = pending.pop()
        st = os.lstat(current)
        entries.append((
            relative,
            st.st_dev,
            st.st_ino,
            stat.S_IFMT(st.st_mode),
            st.st_mode,
            st.st_size,
            st.st_mtime_ns,
            st.st_ctime_ns,
        ))
        if stat.S_ISDIR(st.st_mode):
            with os.scandir(current) as iterator:
                names = sorted(entry.name for entry in iterator)
            pending.extend(
                (os.path.join(current, name), os.path.join(relative, name) if relative else name)
                for name in reversed(names)
            )
    return tuple(entries)


def _directories_overlap(left: str, right: str) -> bool:
    """Return True when either directory is the same as or inside the other."""
    left_real = os.path.realpath(left)
    right_real = os.path.realpath(right)
    try:
        if os.path.samefile(left_real, right_real):
            return True
    except OSError:
        pass

    # samefile on each ancestor also handles case-insensitive volumes and
    # symlink aliases without relying on platform-specific path casing rules.
    for descendant, ancestor in ((left_real, right_real), (right_real, left_real)):
        current = descendant
        while True:
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
            try:
                if os.path.samefile(current, ancestor):
                    return True
            except OSError:
                if os.path.normcase(current) == os.path.normcase(ancestor):
                    return True
    return False


def _path_parent_within_root(path: str, root: str) -> bool:
    """Check that resolving a target's parent keeps it inside the sync root."""
    parent = os.path.realpath(os.path.dirname(path) or ".")
    canonical_root = os.path.realpath(root)
    try:
        common = os.path.commonpath((parent, canonical_root))
    except ValueError:
        return False
    return os.path.normcase(common) == os.path.normcase(canonical_root)


class _StaleSyncActionError(RuntimeError):
    """Raised when a path no longer matches the state reviewed by the user."""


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
        log_operation(f"Failed to reveal {path}: {e}", [LogCategory.COPY_MOVE_LINK], LogStatus.ERROR)


class SyncCompareWorker(QThread):
    """Background worker that compares two directory trees."""
    progress = Signal(str)
    progress_bytes = Signal(str, object, object)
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
        self.cancelled = False
        self.permission_errors: list[str] = []
        self.scan_errors: list[str] = []
        self._scanned_count: int = 0
        self._observed_entries: dict[str, tuple[object, ...] | None] = {}
        self.left_root_identity: tuple[object, ...] | None = None
        self.right_root_identity: tuple[object, ...] | None = None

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

    def _record_scan_error(self, path: str, error: OSError) -> None:
        message = f"{path}: {error}"
        if message not in self.scan_errors:
            self.scan_errors.append(message)
        if isinstance(error, PermissionError) and path not in self.permission_errors:
            self.permission_errors.append(path)

    def _record_scan_change(self, path: str) -> None:
        message = safe_tr("%s: entry changed while it was being compared", path)
        if message not in self.scan_errors:
            self.scan_errors.append(message)

    def _observe_entry(self, path: str) -> tuple[object, ...] | None:
        try:
            return _stat_fingerprint(path)
        except OSError as exc:
            self._record_scan_error(path, exc)
            return None

    def _list_directory(self, path: str, expected_to_exist: bool = True) -> set[str] | None:
        """Return entries, None when an expected directory is missing or unreadable."""
        if not os.path.lexists(path):
            if expected_to_exist:
                self._record_scan_change(path)
                return None
            return set()
        try:
            before = _stat_fingerprint(path)
            names = set(os.listdir(path))
            after = _stat_fingerprint(path)
        except OSError as exc:
            self._record_scan_error(path, exc)
            return None
        if before != after:
            self._record_scan_change(path)
            return None
        return names

    def _make_diff(self, **values: object) -> SyncDiffItem:
        """Build a comparison result with execution-time validation snapshots."""
        left_path = str(values["left_path"])
        right_path = str(values["right_path"])
        try:
            left_snapshot = _path_snapshot(left_path, lambda: self._cancelled)
            right_snapshot = _path_snapshot(right_path, lambda: self._cancelled)
        except _SnapshotCancelledError:
            self.cancelled = True
            raise
        except OSError as exc:
            self._record_scan_error(left_path if os.path.lexists(left_path) else right_path, exc)
            left_snapshot = None
            right_snapshot = None
        for path, snapshot in ((left_path, left_snapshot), (right_path, right_snapshot)):
            if path not in self._observed_entries:
                continue
            current_entry = snapshot[0] if snapshot else None
            if current_entry != self._observed_entries[path]:
                self._record_scan_change(path)
        values["left_snapshot"] = left_snapshot
        values["right_snapshot"] = right_snapshot
        values["snapshot_captured"] = not self.scan_errors
        values["left_root_identity"] = self.left_root_identity
        values["right_root_identity"] = self.right_root_identity
        return SyncDiffItem(**values)  # type: ignore[arg-type]

    def run(self) -> None:
        results: list[SyncDiffItem] = []
        try:
            self.left_root_identity = _directory_identity(self.left_dir)
            self.right_root_identity = _directory_identity(self.right_dir)
        except OSError as exc:
            self._record_scan_error(self.left_dir if self.left_root_identity is None else self.right_dir, exc)
            self.finished_compare.emit([])
            return
        try:
            self._compare_recursive(self.left_dir, self.right_dir, "", results)
        except _SnapshotCancelledError:
            self.cancelled = True
        for path, expected in (
            (self.left_dir, self.left_root_identity),
            (self.right_dir, self.right_root_identity),
        ):
            try:
                current = _directory_identity(path)
            except OSError as exc:
                self._record_scan_error(path, exc)
                continue
            if current != expected:
                self._record_scan_change(path)
        if self._cancelled or self.cancelled:
            self.cancelled = True
            self.finished_compare.emit([])
        else:
            self.finished_compare.emit(results)

    def _compare_recursive(
        self,
        left_base: str,
        right_base: str,
        rel_path: str,
        results: list[SyncDiffItem],
        *,
        left_expected: bool = True,
        right_expected: bool = True,
    ) -> None:
        if self._cancelled:
            return

        l_dir = os.path.join(left_base, rel_path) if rel_path else left_base
        r_dir = os.path.join(right_base, rel_path) if rel_path else right_base

        self.progress.emit(
            safe_tr("Comparing: %s (%d items)", rel_path or "/", self._scanned_count)
        )

        # A failed listing is unknown data, never an empty directory.
        l_items = self._list_directory(l_dir, expected_to_exist=left_expected)
        r_items = self._list_directory(r_dir, expected_to_exist=right_expected)
        if l_items is None or r_items is None:
            return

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

            l_observed = self._observe_entry(l_path)
            r_observed = self._observe_entry(r_path)
            self._observed_entries[l_path] = l_observed
            self._observed_entries[r_path] = r_observed
            if (item in l_items and l_observed is None) or (item in r_items and r_observed is None):
                self._record_scan_change(l_path if item in l_items and l_observed is None else r_path)
                continue
            l_exists = l_observed is not None
            r_exists = r_observed is not None

            l_is_dir = bool(l_observed and stat.S_ISDIR(int(l_observed[4])))
            r_is_dir = bool(r_observed and stat.S_ISDIR(int(r_observed[4])))
            l_size = int(l_observed[5]) if l_observed else -1
            l_mtime = int(l_observed[6]) / 1_000_000_000 if l_observed else 0.0
            r_size = int(r_observed[5]) if r_observed else -1
            r_mtime = int(r_observed[6]) / 1_000_000_000 if r_observed else 0.0

            if l_exists and r_exists:
                if l_is_dir and r_is_dir:
                    if self.recursive:
                        self._compare_recursive(
                            left_base,
                            right_base,
                            item_rel,
                            results,
                            left_expected=True,
                            right_expected=True,
                        )
                elif not l_is_dir and not r_is_dir:
                    if not self._matches_filter(item):
                        continue
                    self._scanned_count += 1
                    self._compare_files(item_rel, l_path, r_path, results)
                else:
                    # One side is directory, other side is regular file/symlink
                    results.append(
                        self._make_diff(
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
                        children = self._list_directory(l_path)
                        if children is None:
                            continue
                        if not children:
                            results.append(
                                self._make_diff(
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
                            self._compare_recursive(
                                left_base,
                                right_base,
                                item_rel,
                                results,
                                left_expected=True,
                                right_expected=False,
                            )
                    else:
                        results.append(
                            self._make_diff(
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
                        self._make_diff(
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
                        children = self._list_directory(r_path)
                        if children is None:
                            continue
                        if not children:
                            desc = tr("Delete Empty Directory") if self.asymmetric else tr("Empty Directory")
                            results.append(
                                self._make_diff(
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
                            self._compare_recursive(
                                left_base,
                                right_base,
                                item_rel,
                                results,
                                left_expected=False,
                                right_expected=True,
                            )
                    else:
                        desc = tr("Delete Directory") if self.asymmetric else tr("New Directory")
                        results.append(
                            self._make_diff(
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
                        self._make_diff(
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

    def _files_equal_by_content(self, left_path: str, right_path: str) -> bool:
        """Compare bytes in cancellable chunks without filecmp's stat cache."""
        left_is_link = os.path.islink(left_path)
        right_is_link = os.path.islink(right_path)
        if left_is_link or right_is_link:
            return left_is_link and right_is_link and os.readlink(left_path) == os.readlink(right_path)

        chunk_size = 1024 * 1024
        with open(left_path, "rb") as left_file, open(right_path, "rb") as right_file:
            total_bytes = os.fstat(left_file.fileno()).st_size
            compared_bytes = 0
            self.progress.emit(safe_tr("Comparing file content: %s", os.path.basename(left_path)))
            self.progress_bytes.emit(left_path, 0, total_bytes)
            while not self._cancelled:
                left_chunk = left_file.read(chunk_size)
                right_chunk = right_file.read(chunk_size)
                if left_chunk != right_chunk:
                    return False
                if not left_chunk:
                    return True
                compared_bytes += len(left_chunk)
                self.progress_bytes.emit(left_path, compared_bytes, total_bytes)
        return False

    def _compare_files(
        self, item_rel: str, l_path: str, r_path: str, results: list[SyncDiffItem]
    ) -> None:
        """Compare two existing files and record their differences."""
        l_observed = self._observed_entries.get(l_path)
        r_observed = self._observed_entries.get(r_path)
        l_size = int(l_observed[5]) if l_observed else -1
        l_mtime = int(l_observed[6]) / 1_000_000_000 if l_observed else 0.0
        r_size = int(r_observed[5]) if r_observed else -1
        r_mtime = int(r_observed[6]) / 1_000_000_000 if r_observed else 0.0

        if l_size < 0 or r_size < 0:
            return

        equal = False
        left_is_link = os.path.islink(l_path)
        right_is_link = os.path.islink(r_path)
        if left_is_link or right_is_link:
            try:
                equal = left_is_link and right_is_link and os.readlink(l_path) == os.readlink(r_path)
            except OSError as exc:
                self._record_scan_error(l_path, exc)
        elif self.by_content:
            try:
                equal = self._files_equal_by_content(l_path, r_path)
            except OSError as exc:
                self._record_scan_error(l_path, exc)
        else:
            size_eq = l_size == r_size
            date_eq = abs(l_mtime - r_mtime) < _MTIME_TOLERANCE_SECS
            equal = size_eq and (self.ignore_date or date_eq)

        if self._cancelled:
            return

        if equal:
            results.append(
                self._make_diff(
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
                    self._make_diff(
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
                    self._make_diff(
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
                    self._make_diff(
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
                        self._make_diff(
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
                        self._make_diff(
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
    progress_bytes = Signal(str, object, object)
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
        allow_type_replacement: bool = False,
    ) -> None:
        super().__init__()
        self.diffs = diffs
        self.left_dir = os.path.abspath(left_dir) if left_dir else ""
        self.right_dir = os.path.abspath(right_dir) if right_dir else ""
        self._left_root_realpath = os.path.realpath(self.left_dir) if self.left_dir else ""
        self._right_root_realpath = os.path.realpath(self.right_dir) if self.right_dir else ""
        try:
            self._left_root_identity = _directory_identity(self.left_dir) if self.left_dir else None
        except OSError:
            self._left_root_identity = None
        try:
            self._right_root_identity = _directory_identity(self.right_dir) if self.right_dir else None
        except OSError:
            self._right_root_identity = None
        self.confirm_overwrites = confirm_overwrites
        self.allow_type_replacement = allow_type_replacement
        self._cancelled = False
        self._overwrite_all = False
        self._skip_all = False
        self.errors: list[str] = []
        self.success_count = 0
        self.stale_detected = False
        self._pending_type_replacements: list[
            tuple[str, str, str, str, tuple[object, ...] | None]
        ] = []

    def cancel(self) -> None:
        self._cancelled = True

    @staticmethod
    def _supports_dir_fd() -> bool:
        required = (os.open, os.stat, os.unlink, os.rmdir, os.rename, os.mkdir, os.link)
        return all(function in os.supports_dir_fd for function in required)

    def _open_parent_directory_fd(
        self,
        path: str,
        root: str,
        expected_root: str,
        expected_identity: tuple[object, ...] | None,
    ) -> tuple[int | None, str]:
        """Open a target parent through no-follow directory handles when supported."""
        self._assert_path_within_root(path, root, expected_root, expected_identity)
        name = os.path.basename(path)
        if not root or not self._supports_dir_fd():
            return None, name

        canonical_root = expected_root or os.path.realpath(root)
        parent = os.path.realpath(os.path.dirname(os.path.abspath(path)))
        relative_parent = os.path.relpath(parent, canonical_root)
        if relative_parent == os.pardir or relative_parent.startswith(os.pardir + os.sep):
            raise _StaleSyncActionError(safe_tr("%s is outside its synchronization root", path))

        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        try:
            current_fd = os.open(canonical_root, flags)
        except OSError as exc:
            raise _StaleSyncActionError(f"{canonical_root}: {exc}") from exc
        try:
            root_stat = os.fstat(current_fd)
            if expected_identity is not None and (
                canonical_root,
                root_stat.st_dev,
                root_stat.st_ino,
                stat.S_IFMT(root_stat.st_mode),
            ) != expected_identity:
                raise _StaleSyncActionError(safe_tr("%s was replaced after comparison", canonical_root))

            components = [] if relative_parent == "." else relative_parent.split(os.sep)
            for component in components:
                if component in ("", ".", os.pardir):
                    raise _StaleSyncActionError(safe_tr("Invalid path component in %s", path))
                next_fd = os.open(component, flags, dir_fd=current_fd)
                os.close(current_fd)
                current_fd = next_fd
            result_fd = current_fd
            current_fd = -1
            return result_fd, name
        finally:
            if current_fd >= 0:
                os.close(current_fd)

    def _ensure_parent_directories(
        self,
        path: str,
        root: str,
        expected_root: str,
        expected_identity: tuple[object, ...] | None,
    ) -> None:
        """Create missing destination parents by walking from the verified root fd."""
        self._assert_path_within_root(path, root, expected_root, expected_identity)
        parent_path = os.path.abspath(os.path.dirname(path) or ".")
        if not root or not self._supports_dir_fd():
            os.makedirs(parent_path, exist_ok=True)
            self._assert_path_within_root(path, root, expected_root, expected_identity)
            return

        canonical_root = expected_root or os.path.realpath(root)
        relative_parent = os.path.relpath(parent_path, canonical_root)
        if relative_parent == os.pardir or relative_parent.startswith(os.pardir + os.sep):
            raise _StaleSyncActionError(safe_tr("%s is outside its synchronization root", path))

        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        current_fd = os.open(canonical_root, flags)
        try:
            root_stat = os.fstat(current_fd)
            if expected_identity is not None and (
                canonical_root,
                root_stat.st_dev,
                root_stat.st_ino,
                stat.S_IFMT(root_stat.st_mode),
            ) != expected_identity:
                raise _StaleSyncActionError(safe_tr("%s was replaced after comparison", canonical_root))

            components = [] if relative_parent == "." else relative_parent.split(os.sep)
            for component in components:
                if component in ("", ".", os.pardir):
                    raise _StaleSyncActionError(safe_tr("Invalid path component in %s", path))
                try:
                    next_fd = os.open(component, flags, dir_fd=current_fd)
                except FileNotFoundError:
                    try:
                        os.mkdir(component, dir_fd=current_fd)
                    except FileExistsError:
                        pass
                    next_fd = os.open(component, flags, dir_fd=current_fd)
                os.close(current_fd)
                current_fd = next_fd
        finally:
            os.close(current_fd)
        self._assert_path_within_root(path, root, expected_root, expected_identity)

    def _open_staging_anchor_fd(
        self,
        destination: str,
        root: str,
        expected_root: str,
        expected_identity: tuple[object, ...] | None,
    ) -> tuple[int, str]:
        """Open the highest in-root ancestor on the destination filesystem for staging."""
        canonical_root = expected_root or os.path.realpath(root)
        destination_parent_fd, _ = self._open_parent_directory_fd(
            destination, root, expected_root, expected_identity
        )
        if destination_parent_fd is None:
            raise _StaleSyncActionError(
                safe_tr("A path changed since comparison. Compare again before synchronizing.")
            )
        try:
            destination_device = os.fstat(destination_parent_fd).st_dev
        finally:
            os.close(destination_parent_fd)

        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        current_fd = os.open(canonical_root, flags)
        root_stat = os.fstat(current_fd)
        if expected_identity is not None and (
            canonical_root,
            root_stat.st_dev,
            root_stat.st_ino,
            stat.S_IFMT(root_stat.st_mode),
        ) != expected_identity:
            os.close(current_fd)
            raise _StaleSyncActionError(safe_tr("%s was replaced before staging", canonical_root))

        anchor_fd: int | None = None
        anchor_path = ""
        if root_stat.st_dev == destination_device:
            anchor_fd = os.dup(current_fd)
            anchor_path = canonical_root
        relative_parent = os.path.relpath(
            os.path.abspath(os.path.dirname(destination) or "."), canonical_root
        )
        components = [] if relative_parent == "." else relative_parent.split(os.sep)
        try:
            for component in components:
                if component in ("", ".", os.pardir):
                    raise _StaleSyncActionError(
                        safe_tr("%s is outside its synchronization root", destination)
                    )
                next_fd = os.open(component, flags, dir_fd=current_fd)
                os.close(current_fd)
                current_fd = next_fd
                component_stat = os.fstat(current_fd)
                if anchor_fd is None and component_stat.st_dev == destination_device:
                    anchor_fd = os.dup(current_fd)
                    anchor_path = os.path.join(anchor_path or canonical_root, component)
            if anchor_fd is None:
                raise _StaleSyncActionError(
                    safe_tr("A path changed since comparison. Compare again before synchronizing.")
                )
            return anchor_fd, anchor_path
        except Exception:
            if anchor_fd is not None:
                os.close(anchor_fd)
            raise
        finally:
            os.close(current_fd)

    def _remove_entry_at(
        self, parent_fd: int, name: str, *, ignore_cancellation: bool = False
    ) -> bool:
        """Remove one entry relative to a verified directory, without following links."""
        if self._cancelled and not ignore_cancellation:
            return False
        try:
            entry_stat = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return True
        if stat.S_ISDIR(entry_stat.st_mode):
            child_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
            child_fd = os.open(name, child_flags, dir_fd=parent_fd)
            try:
                opened_stat = os.fstat(child_fd)
                if (opened_stat.st_dev, opened_stat.st_ino) != (
                    entry_stat.st_dev,
                    entry_stat.st_ino,
                ):
                    raise _StaleSyncActionError(safe_tr("%s changed during cleanup", name))
                for child_name in os.listdir(child_fd):
                    if not self._remove_entry_at(
                        child_fd, child_name, ignore_cancellation=ignore_cancellation
                    ):
                        return False
            finally:
                os.close(child_fd)
            os.rmdir(name, dir_fd=parent_fd)
        else:
            os.unlink(name, dir_fd=parent_fd)
        return True

    def _remove_path_safely(
        self,
        path: str,
        root: str,
        expected_root: str,
        expected_identity: tuple[object, ...] | None,
        *,
        expected_directory: bool | None = None,
        recursive_directory: bool = True,
        expected_fingerprint: tuple[object, ...] | None = None,
    ) -> None:
        parent_fd, name = self._open_parent_directory_fd(
            path, root, expected_root, expected_identity
        )
        if parent_fd is None:
            if root:
                raise OSError(
                    safe_tr(
                        "Safe synchronization deletion is unavailable because this platform does not support secure directory-relative operations. The item was left at: %s",
                        path,
                    )
                )
            self._assert_path_within_root(path, root, expected_root, expected_identity)
            try:
                original_stat = os.lstat(path)
            except FileNotFoundError:
                return
            is_directory = stat.S_ISDIR(original_stat.st_mode)
            if expected_directory is not None and is_directory != expected_directory:
                raise _StaleSyncActionError(safe_tr("%s changed type during synchronization", path))
            if expected_fingerprint is not None and not self._matches_expected_before_rename(
                original_stat, expected_fingerprint
            ):
                raise _StaleSyncActionError(safe_tr("%s changed after comparison", path))
            quarantine_path = os.path.join(
                os.path.dirname(path), f".atbcmder-sync-delete-{uuid.uuid4().hex}"
            )
            os.rename(path, quarantine_path)
            moved_stat = os.lstat(quarantine_path)
            if (
                moved_stat.st_dev,
                moved_stat.st_ino,
                stat.S_IFMT(moved_stat.st_mode),
            ) != (
                original_stat.st_dev,
                original_stat.st_ino,
                stat.S_IFMT(original_stat.st_mode),
            ) or not self._matches_expected_after_rename(
                moved_stat, expected_fingerprint
            ):
                preserved_path = quarantine_path
                if not os.path.lexists(path):
                    try:
                        os.rename(quarantine_path, path)
                        preserved_path = ""
                    except OSError:
                        pass
                if preserved_path:
                    stale_msg = safe_tr(
                        "%s changed during synchronization; item preserved at %s",
                        path, preserved_path,
                    )
                else:
                    stale_msg = safe_tr("%s changed during synchronization", path)
                raise _StaleSyncActionError(stale_msg)
            try:
                self._assert_path_within_root(
                    path, root, expected_root, expected_identity
                )
            except _StaleSyncActionError as exc:
                raise _StaleSyncActionError(
                    safe_tr("%s; item preserved at %s", exc, quarantine_path)
                ) from exc
            try:
                if is_directory and not recursive_directory:
                    os.rmdir(quarantine_path)
                elif is_directory:
                    shutil.rmtree(quarantine_path)
                else:
                    os.unlink(quarantine_path)
            except OSError as exc:
                if os.path.lexists(quarantine_path):
                    raise OSError(
                        safe_tr("Previous item preserved at: %s", quarantine_path)
                    ) from exc
                raise
            return
        try:
            try:
                entry_stat = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                return
            is_directory = stat.S_ISDIR(entry_stat.st_mode)
            if expected_directory is not None and is_directory != expected_directory:
                raise _StaleSyncActionError(safe_tr("%s changed type during synchronization", path))
            if expected_fingerprint is not None and not self._matches_expected_before_rename(
                entry_stat, expected_fingerprint
            ):
                raise _StaleSyncActionError(safe_tr("%s changed after comparison", path))
            quarantine_name = f".atbcmder-sync-delete-{uuid.uuid4().hex}"
            os.rename(name, quarantine_name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
            try:
                moved_stat = os.stat(
                    quarantine_name, dir_fd=parent_fd, follow_symlinks=False
                )
                if (
                    moved_stat.st_dev,
                    moved_stat.st_ino,
                    stat.S_IFMT(moved_stat.st_mode),
                ) != (
                    entry_stat.st_dev,
                    entry_stat.st_ino,
                    stat.S_IFMT(entry_stat.st_mode),
                ) or not self._matches_expected_after_rename(
                    moved_stat, expected_fingerprint
                ):
                    preserved_path = self._restore_quarantined_entry(
                        parent_fd, quarantine_name, name, path
                    )
                    if preserved_path:
                        stale_msg = safe_tr(
                            "%s changed during synchronization; item preserved at %s",
                            path, preserved_path,
                        )
                    else:
                        stale_msg = safe_tr("%s changed during synchronization", path)
                    raise _StaleSyncActionError(stale_msg)
                if is_directory and not recursive_directory:
                    os.rmdir(quarantine_name, dir_fd=parent_fd)
                elif not self._remove_entry_at(parent_fd, quarantine_name):
                    raise OSError(
                        safe_tr(
                            "Previous item preserved at: %s",
                            os.path.join(os.path.dirname(path), quarantine_name),
                        )
                    )
            except OSError as exc:
                try:
                    os.stat(quarantine_name, dir_fd=parent_fd, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    if not isinstance(exc, _StaleSyncActionError):
                        raise OSError(
                            safe_tr(
                                "Previous item preserved at: %s",
                                os.path.join(os.path.dirname(path), quarantine_name),
                            )
                        ) from exc
                raise
        finally:
            os.close(parent_fd)

    def _assert_entry_matches_snapshot(
        self,
        parent_fd: int | None,
        name: str,
        path: str,
        expected_snapshot: tuple[tuple[object, ...], ...] | None,
        validate_snapshot: bool,
    ) -> os.stat_result | None:
        """Validate an entry at the verified parent immediately before mutation."""
        if parent_fd is None:
            try:
                current = os.lstat(path)
            except FileNotFoundError:
                current = None
        else:
            try:
                current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                current = None
        if not validate_snapshot:
            return current
        expected = expected_snapshot[0] if expected_snapshot else None
        if current is None:
            if expected is not None:
                raise _StaleSyncActionError(safe_tr("%s disappeared after comparison", path))
            return None
        if expected is None or _stat_metadata(current) != expected[1:]:
            raise _StaleSyncActionError(safe_tr("%s changed after comparison", path))
        return current

    def _assert_moved_entry_identity(
        self,
        parent_fd: int,
        backup_name: str,
        path: str,
        expected_stat: os.stat_result,
    ) -> None:
        """Ensure the entry moved aside is the same inode checked before the rename."""
        moved_stat = os.stat(backup_name, dir_fd=parent_fd, follow_symlinks=False)
        if (
            moved_stat.st_dev,
            moved_stat.st_ino,
            stat.S_IFMT(moved_stat.st_mode),
        ) != (
            expected_stat.st_dev,
            expected_stat.st_ino,
            stat.S_IFMT(expected_stat.st_mode),
        ):
            raise _StaleSyncActionError(safe_tr("%s changed during synchronization", path))

    @staticmethod
    def _matches_expected_after_rename(
        moved_stat: os.stat_result,
        expected_fingerprint: tuple[object, ...] | None,
    ) -> bool:
        """Compare a moved entry with its snapshot, ignoring rename-sensitive ctime."""
        if expected_fingerprint is None:
            return True
        expected_metadata = expected_fingerprint[1:]
        moved_metadata = _stat_metadata(moved_stat)
        if stat.S_ISDIR(moved_stat.st_mode):
            return moved_metadata[:4] == expected_metadata[:4]
        return moved_metadata[:-1] == expected_metadata[:-1]

    @staticmethod
    def _matches_expected_before_rename(
        current_stat: os.stat_result,
        expected_fingerprint: tuple[object, ...] | None,
    ) -> bool:
        """Validate file metadata and directory mode before mutation.

        Pruning changes directory timestamps, so directory size and times are omitted;
        its identity, type, and permission/special mode bits must still match.
        """
        if expected_fingerprint is None:
            return True
        current_metadata = _stat_metadata(current_stat)
        expected_metadata = expected_fingerprint[1:]
        if stat.S_ISDIR(current_stat.st_mode):
            return current_metadata[:4] == expected_metadata[:4]
        return current_metadata == expected_metadata

    @staticmethod
    def _restore_quarantined_entry(
        parent_fd: int,
        quarantine_name: str,
        original_name: str,
        path: str,
    ) -> str | None:
        """Restore a quarantined entry when its original name is still free."""
        try:
            os.stat(original_name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            try:
                os.rename(
                    quarantine_name,
                    original_name,
                    src_dir_fd=parent_fd,
                    dst_dir_fd=parent_fd,
                )
                return None
            except OSError:
                pass
        return os.path.join(os.path.dirname(path), quarantine_name)

    def _finalize_type_replacements(self) -> None:
        """Remove old targets only after all related copy actions finish successfully."""
        if not self._pending_type_replacements:
            return
        if self._cancelled or self.errors or self.stale_detected:
            for _, backup, _, _, _ in self._pending_type_replacements:
                message = safe_tr("Previous item preserved at: %s", backup)
                if message not in self.errors:
                    self.errors.append(message)
            return

        for _, backup, root, expected_root, expected_identity in self._pending_type_replacements:
            try:
                self._remove_path_safely(
                    backup, root, expected_root, expected_identity
                )
            except OSError as exc:
                self.errors.append(f"{backup}: {exc}")
        self._pending_type_replacements.clear()

    def _make_directory_safely(
        self,
        path: str,
        root: str,
        expected_root: str,
        expected_identity: tuple[object, ...] | None,
        expected_snapshot: tuple[tuple[object, ...], ...] | None,
        validate_snapshot: bool,
    ) -> None:
        parent_fd, name = self._open_parent_directory_fd(
            path, root, expected_root, expected_identity
        )
        if parent_fd is None:
            current_stat = self._assert_entry_matches_snapshot(
                None, name, path, expected_snapshot, validate_snapshot
            )
            if os.path.lexists(path) and (os.path.islink(path) or not os.path.isdir(path)):
                if not self.allow_type_replacement:
                    raise _StaleSyncActionError(f"{path}: {tr('Dir/File Conflict')}")
                backup = os.path.join(
                    os.path.dirname(path), f".atbcmder-sync-backup-{uuid.uuid4().hex}"
                )
                os.rename(path, backup)
                moved_stat = os.lstat(backup)
                if current_stat is not None and (
                    moved_stat.st_dev,
                    moved_stat.st_ino,
                ) != (current_stat.st_dev, current_stat.st_ino):
                    if not os.path.lexists(path):
                        os.rename(backup, path)
                    else:
                        self._pending_type_replacements.append(
                            (path, backup, root, expected_root, expected_identity)
                        )
                    raise _StaleSyncActionError(safe_tr("%s changed during synchronization", path))
                try:
                    os.mkdir(path)
                except OSError:
                    if not os.path.lexists(path):
                        os.rename(backup, path)
                    else:
                        self._pending_type_replacements.append(
                            (path, backup, root, expected_root, expected_identity)
                        )
                    raise
                self._pending_type_replacements.append(
                    (path, backup, root, expected_root, expected_identity)
                )
            else:
                os.makedirs(path, exist_ok=True)
            return

        backup_name: str | None = None
        try:
            target_stat = self._assert_entry_matches_snapshot(
                parent_fd, name, path, expected_snapshot, validate_snapshot
            )
            if target_stat is not None and not stat.S_ISDIR(target_stat.st_mode):
                if not self.allow_type_replacement:
                    raise _StaleSyncActionError(f"{path}: {tr('Dir/File Conflict')}")
                backup_name = f".atbcmder-sync-backup-{uuid.uuid4().hex}"
                os.rename(name, backup_name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
                try:
                    self._assert_moved_entry_identity(parent_fd, backup_name, path, target_stat)
                except _StaleSyncActionError:
                    restored = False
                    try:
                        os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
                    except FileNotFoundError:
                        os.rename(backup_name, name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
                        restored = True
                    if not restored:
                        self._pending_type_replacements.append(
                            (
                                path,
                                os.path.join(os.path.dirname(path), backup_name),
                                root,
                                expected_root,
                                expected_identity,
                            )
                        )
                    backup_name = None
                    raise
            if target_stat is None or backup_name is not None:
                try:
                    os.mkdir(name, dir_fd=parent_fd)
                except OSError:
                    if backup_name is not None:
                        restored = False
                        try:
                            os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
                        except FileNotFoundError:
                            os.rename(backup_name, name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
                            restored = True
                        if not restored:
                            self._pending_type_replacements.append(
                                (
                                    path,
                                    os.path.join(os.path.dirname(path), backup_name),
                                    root,
                                    expected_root,
                                    expected_identity,
                                )
                            )
                    raise
            if backup_name is not None:
                backup_path = os.path.join(os.path.dirname(path), backup_name)
                self._pending_type_replacements.append(
                    (path, backup_path, root, expected_root, expected_identity)
                )
        finally:
            os.close(parent_fd)

    def _commit_staged_file(
        self,
        temp_dir: str,
        stage_fd: int | None,
        destination: str,
        root: str,
        expected_root: str,
        expected_identity: tuple[object, ...] | None,
        expected_snapshot: tuple[tuple[object, ...], ...] | None,
        validate_snapshot: bool,
    ) -> None:
        parent_fd, destination_name = self._open_parent_directory_fd(
            destination, root, expected_root, expected_identity
        )
        if parent_fd is None:
            self._assert_path_within_root(destination, root, expected_root, expected_identity)
            destination_stat = self._assert_entry_matches_snapshot(
                None, destination_name, destination, expected_snapshot, validate_snapshot
            )
            if destination_stat is not None and stat.S_ISDIR(destination_stat.st_mode):
                if not self.allow_type_replacement:
                    raise _StaleSyncActionError(f"{destination}: {tr('Dir/File Conflict')}")
            backup = ""
            if destination_stat is not None:
                backup = os.path.join(
                    os.path.dirname(destination), f".atbcmder-sync-backup-{uuid.uuid4().hex}"
                )
                os.rename(destination, backup)
                try:
                    moved_stat = os.lstat(backup)
                    if (moved_stat.st_dev, moved_stat.st_ino) != (
                        destination_stat.st_dev,
                        destination_stat.st_ino,
                    ):
                        raise _StaleSyncActionError(safe_tr("%s changed during synchronization", destination))
                    os.link(
                        os.path.join(temp_dir, "payload"),
                        destination,
                        follow_symlinks=False,
                    )
                    os.unlink(os.path.join(temp_dir, "payload"))
                except OSError:
                    if not os.path.lexists(destination):
                        os.rename(backup, destination)
                    raise
                self._remove_path_safely(backup, root, expected_root, expected_identity)
            else:
                os.link(
                    os.path.join(temp_dir, "payload"),
                    destination,
                    follow_symlinks=False,
                )
                os.unlink(os.path.join(temp_dir, "payload"))
            return

        backup_name: str | None = None
        try:
            if stage_fd is None:
                raise _StaleSyncActionError(
                    safe_tr("A path changed since comparison. Compare again before synchronizing.")
                )
            destination_stat = self._assert_entry_matches_snapshot(
                parent_fd,
                destination_name,
                destination,
                expected_snapshot,
                validate_snapshot,
            )
            if destination_stat is not None and stat.S_ISDIR(destination_stat.st_mode):
                if not self.allow_type_replacement:
                    raise _StaleSyncActionError(f"{destination}: {tr('Dir/File Conflict')}")
            if destination_stat is not None:
                backup_name = f".atbcmder-sync-backup-{uuid.uuid4().hex}"
                os.rename(
                    destination_name,
                    backup_name,
                    src_dir_fd=parent_fd,
                    dst_dir_fd=parent_fd,
                )
                try:
                    self._assert_moved_entry_identity(
                        parent_fd, backup_name, destination, destination_stat
                    )
                except _StaleSyncActionError:
                    try:
                        os.stat(destination_name, dir_fd=parent_fd, follow_symlinks=False)
                    except FileNotFoundError:
                        os.rename(
                            backup_name,
                            destination_name,
                            src_dir_fd=parent_fd,
                            dst_dir_fd=parent_fd,
                        )
                    backup_name = None
                    raise
            committed = False
            try:
                os.link(
                    "payload",
                    destination_name,
                    src_dir_fd=stage_fd,
                    dst_dir_fd=parent_fd,
                    follow_symlinks=False,
                )
                committed = True
                os.unlink("payload", dir_fd=stage_fd)
            except OSError:
                if backup_name is not None and not committed:
                    try:
                        os.stat(destination_name, dir_fd=parent_fd, follow_symlinks=False)
                    except FileNotFoundError:
                        os.rename(
                            backup_name,
                            destination_name,
                            src_dir_fd=parent_fd,
                            dst_dir_fd=parent_fd,
                        )
                        backup_name = None
                raise
            if backup_name is not None:
                if not self._remove_entry_at(parent_fd, backup_name):
                    raise OSError(
                        safe_tr(
                            "Previous item preserved at: %s",
                            os.path.join(os.path.dirname(destination), backup_name),
                        )
                    )
        finally:
            os.close(parent_fd)

    def _assert_snapshot(
        self, path: str, expected: tuple[tuple[object, ...], ...] | None
    ) -> None:
        try:
            current = _path_snapshot(path, lambda: self._cancelled)
        except _SnapshotCancelledError:
            return
        except OSError as exc:
            raise _StaleSyncActionError(f"{path}: {exc}") from exc
        if current != expected:
            raise _StaleSyncActionError(path)

    def _assert_path_within_root(
        self,
        path: str,
        root: str,
        expected_realpath: str,
        expected_identity: tuple[object, ...] | None = None,
    ) -> None:
        """Reject a path whose parent was redirected outside its synchronization root."""
        if root and (
            os.path.realpath(root) != expected_realpath
            or not _path_parent_within_root(path, expected_realpath)
        ):
            raise _StaleSyncActionError(safe_tr("%s is outside its synchronization root", path))
        if root and expected_identity is not None:
            try:
                current_identity = _directory_identity(root)
            except OSError as exc:
                raise _StaleSyncActionError(f"{root}: {exc}") from exc
            if current_identity != expected_identity:
                raise _StaleSyncActionError(safe_tr("%s was replaced after comparison", root))

    def _expected_root(self, diff: SyncDiffItem, side: str) -> tuple[str, tuple[object, ...] | None]:
        identity = diff.left_root_identity if side == "left" else diff.right_root_identity
        if side == "left":
            identity = identity or self._left_root_identity
            root = self.left_dir
        else:
            identity = identity or self._right_root_identity
            root = self.right_dir
        realpath = str(identity[0]) if identity else os.path.realpath(root) if root else ""
        return realpath, identity

    def _copy_item(
        self,
        src: str,
        dst: str,
        src_is_dir: bool,
        dst_is_dir: bool = False,
        *,
        validate_snapshots: bool = False,
        expected_source_snapshot: tuple[tuple[object, ...], ...] | None = None,
        expected_destination_snapshot: tuple[tuple[object, ...], ...] | None = None,
        source_root: str = "",
        destination_root: str = "",
        expected_source_root: str = "",
        expected_destination_root: str = "",
        expected_source_identity: tuple[object, ...] | None = None,
        expected_destination_identity: tuple[object, ...] | None = None,
    ) -> bool:
        """Copy in cancellable chunks and replace a file only after a complete copy."""
        if self._cancelled:
            return False

        self._assert_path_within_root(src, source_root, expected_source_root, expected_source_identity)
        self._assert_path_within_root(dst, destination_root, expected_destination_root, expected_destination_identity)
        if validate_snapshots:
            self._assert_snapshot(src, expected_source_snapshot)
            self._assert_snapshot(dst, expected_destination_snapshot)
        if self._cancelled:
            return False

        if src_is_dir:
            self._assert_path_within_root(src, source_root, expected_source_root, expected_source_identity)
            self._assert_path_within_root(dst, destination_root, expected_destination_root, expected_destination_identity)
            if validate_snapshots:
                if expected_source_snapshot is None:
                    raise _StaleSyncActionError(safe_tr("%s has no captured source snapshot", src))
                self._assert_snapshot(src, expected_source_snapshot)
            self._make_directory_safely(
                dst,
                destination_root,
                expected_destination_root,
                expected_destination_identity,
                expected_destination_snapshot,
                validate_snapshots,
            )
            source_tree_snapshot = expected_source_snapshot
            if source_tree_snapshot is None:
                source_tree_snapshot = _path_snapshot(src, lambda: self._cancelled)
            if source_tree_snapshot is None:
                raise _StaleSyncActionError(safe_tr("%s disappeared during synchronization", src))
            direct_children = sorted(
                (entry for entry in source_tree_snapshot if entry[0] and os.path.dirname(str(entry[0])) == ""),
                key=lambda entry: str(entry[0]),
            )
            for child_entry in direct_children:
                if self._cancelled:
                    return False
                child_relative = str(child_entry[0])
                child_prefix = child_relative + os.sep
                child_snapshot = tuple(
                    (
                        str(entry[0])[len(child_prefix):] if str(entry[0]) != child_relative else "",
                        *entry[1:],
                    )
                    for entry in source_tree_snapshot
                    if str(entry[0]) == child_relative
                    or str(entry[0]).startswith(child_prefix)
                )
                child_source = os.path.join(src, child_relative)
                child_destination = os.path.join(dst, child_relative)
                child_is_directory = stat.S_ISDIR(int(child_entry[3]))
                if not self._copy_item(
                    child_source,
                    child_destination,
                    child_is_directory,
                    False,
                    validate_snapshots=validate_snapshots,
                    expected_source_snapshot=child_snapshot,
                    expected_destination_snapshot=None,
                    source_root=source_root,
                    destination_root=destination_root,
                    expected_source_root=expected_source_root,
                    expected_destination_root=expected_destination_root,
                    expected_source_identity=expected_source_identity,
                    expected_destination_identity=expected_destination_identity,
                ):
                    return False
            if validate_snapshots:
                self._assert_snapshot(src, expected_source_snapshot)
            self._assert_path_within_root(dst, destination_root, expected_destination_root, expected_destination_identity)
            return not self._cancelled

        dst_dir = os.path.dirname(dst) or "."
        self._ensure_parent_directories(
            dst,
            destination_root,
            expected_destination_root,
            expected_destination_identity,
        )
        self._assert_path_within_root(src, source_root, expected_source_root, expected_source_identity)
        self._assert_path_within_root(dst, destination_root, expected_destination_root, expected_destination_identity)
        source_parent_fd, source_name = self._open_parent_directory_fd(
            src, source_root, expected_source_root, expected_source_identity
        )
        source_file_fd: int | None = None
        try:
            if source_parent_fd is None:
                source_stat = os.lstat(src)
            else:
                source_stat = os.stat(
                    source_name, dir_fd=source_parent_fd, follow_symlinks=False
                )
            source_is_symlink = stat.S_ISLNK(source_stat.st_mode)
            source_link_target = ""
            if source_is_symlink:
                source_link_target = (
                    os.readlink(source_name, dir_fd=source_parent_fd)
                    if source_parent_fd is not None
                    else os.readlink(src)
                )
                link_after = (
                    os.stat(source_name, dir_fd=source_parent_fd, follow_symlinks=False)
                    if source_parent_fd is not None
                    else os.lstat(src)
                )
                if _stat_metadata(link_after) != _stat_metadata(source_stat):
                    raise _StaleSyncActionError(src)
            else:
                if not stat.S_ISREG(source_stat.st_mode):
                    raise OSError(tr("Only regular files and symbolic links can be synchronized."))
                source_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
                if source_parent_fd is None:
                    source_file_fd = os.open(src, source_flags)
                else:
                    source_file_fd = os.open(source_name, source_flags, dir_fd=source_parent_fd)
                opened_stat = os.fstat(source_file_fd)
                if (opened_stat.st_dev, opened_stat.st_ino) != (source_stat.st_dev, source_stat.st_ino):
                    raise _StaleSyncActionError(src)
                source_stat = opened_stat
            expected_source = expected_source_snapshot[0] if expected_source_snapshot else None
            captured_source = (
                "",
                source_stat.st_dev,
                source_stat.st_ino,
                stat.S_IFMT(source_stat.st_mode),
                source_stat.st_mode,
                source_stat.st_size,
                source_stat.st_mtime_ns,
                source_stat.st_ctime_ns,
            )
            if validate_snapshots and expected_source is not None and captured_source != expected_source:
                raise _StaleSyncActionError(src)
        except Exception:
            if source_file_fd is not None:
                os.close(source_file_fd)
                source_file_fd = None
            raise
        finally:
            if source_parent_fd is not None:
                os.close(source_parent_fd)

        temp_dir = ""
        stage_root_fd: int | None = None
        stage_fd: int | None = None
        stage_name = ""
        stage_created = False
        try:
            with ExitStack() as resources:
                source_file = (
                    resources.enter_context(os.fdopen(source_file_fd, "rb"))
                    if source_file_fd is not None
                    else None
                )
                source_file_fd = None
                use_dirfd_stage = bool(destination_root) and self._supports_dir_fd()
                if use_dirfd_stage:
                    stage_root_fd, stage_root = self._open_staging_anchor_fd(
                        dst,
                        destination_root,
                        expected_destination_root,
                        expected_destination_identity,
                    )
                    stage_name = f".atbcmder-sync-{uuid.uuid4().hex}"
                    os.mkdir(stage_name, 0o700, dir_fd=stage_root_fd)
                    stage_created = True
                    stage_flags = (
                        os.O_RDONLY
                        | getattr(os, "O_DIRECTORY", 0)
                        | getattr(os, "O_NOFOLLOW", 0)
                    )
                    stage_fd = os.open(stage_name, stage_flags, dir_fd=stage_root_fd)
                    temp_dir = os.path.join(stage_root, stage_name)
                else:
                    stage_root = dst_dir
                    temp_dir = resources.enter_context(
                        tempfile.TemporaryDirectory(
                            prefix=".atbcmder-sync-", dir=stage_root
                        )
                    )

                temp_target = os.path.join(temp_dir, "payload")
                if source_is_symlink:
                    if stage_fd is not None:
                        os.symlink(source_link_target, "payload", dir_fd=stage_fd)
                        try:
                            os.utime(
                                "payload",
                                ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns),
                                dir_fd=stage_fd,
                                follow_symlinks=False,
                            )
                        except (NotImplementedError, OSError):
                            pass
                    else:
                        os.symlink(source_link_target, temp_target)
                        try:
                            os.utime(
                                temp_target,
                                ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns),
                                follow_symlinks=False,
                            )
                        except (NotImplementedError, OSError):
                            pass
                else:
                    if source_file is None:
                        raise OSError(tr("Could not open source file for synchronization."))
                    target_fd = (
                        os.open(
                            "payload",
                            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                            0o600,
                            dir_fd=stage_fd,
                        )
                        if stage_fd is not None
                        else os.open(
                            temp_target,
                            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                            0o600,
                        )
                    )
                    with os.fdopen(target_fd, "wb") as target_file:
                        initial_stat = os.fstat(source_file.fileno())
                        total_bytes = initial_stat.st_size
                        copied_bytes = 0
                        while not self._cancelled:
                            chunk = source_file.read(1024 * 1024)
                            if not chunk:
                                break
                            self._assert_path_within_root(
                                dst,
                                destination_root,
                                expected_destination_root,
                                expected_destination_identity,
                            )
                            target_file.write(chunk)
                            copied_bytes += len(chunk)
                            self.progress_bytes.emit(src, copied_bytes, total_bytes)
                        if self._cancelled:
                            return False
                        final_stat = os.fstat(source_file.fileno())
                        identity_before = (
                            initial_stat.st_dev,
                            initial_stat.st_ino,
                            initial_stat.st_size,
                            initial_stat.st_mtime_ns,
                            initial_stat.st_ctime_ns,
                        )
                        identity_after = (
                            final_stat.st_dev,
                            final_stat.st_ino,
                            final_stat.st_size,
                            final_stat.st_mtime_ns,
                            final_stat.st_ctime_ns,
                        )
                        if identity_before != identity_after:
                            raise OSError(tr("Source file changed while it was being copied."))
                        target_file.flush()
                        if stage_fd is not None:
                            os.fchmod(target_file.fileno(), stat.S_IMODE(source_stat.st_mode))
                        else:
                            os.chmod(temp_target, stat.S_IMODE(source_stat.st_mode))
                    try:
                        if stage_fd is not None:
                            os.utime(
                                "payload",
                                ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns),
                                dir_fd=stage_fd,
                                follow_symlinks=False,
                            )
                        else:
                            os.utime(
                                temp_target,
                                ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns),
                                follow_symlinks=False,
                            )
                    except (NotImplementedError, OSError):
                        pass

                if self._cancelled:
                    return False

                if validate_snapshots:
                    self._assert_snapshot(src, expected_source_snapshot)
                    self._assert_snapshot(dst, expected_destination_snapshot)
                if self._cancelled:
                    return False

                self._assert_path_within_root(src, source_root, expected_source_root, expected_source_identity)
                self._assert_path_within_root(dst, destination_root, expected_destination_root, expected_destination_identity)
                self._commit_staged_file(
                    temp_dir,
                    stage_fd,
                    dst,
                    destination_root,
                    expected_destination_root,
                    expected_destination_identity,
                    expected_destination_snapshot,
                    validate_snapshots,
                )
            return True
        finally:
            if stage_fd is not None:
                os.close(stage_fd)
            if stage_root_fd is not None:
                try:
                    if stage_created and not self._remove_entry_at(
                        stage_root_fd, stage_name, ignore_cancellation=True
                    ):
                        raise OSError(
                            safe_tr(
                                "Previous item preserved at: %s",
                                os.path.join(temp_dir),
                            )
                        )
                finally:
                    os.close(stage_root_fd)

    def _await_overwrite_decision(
        self, event: threading.Event, response: list[str]
    ) -> str | None:
        """Wait in short intervals so Stop can release a pending GUI confirmation."""
        while not self._cancelled:
            if event.wait(0.1):
                return response[0]
        return None

    def _verify_diff_snapshot(self, diff: SyncDiffItem) -> bool:
        if not diff.snapshot_captured:
            return True
        for path, root, fallback_root, identity in (
            (diff.left_path, self.left_dir, self._left_root_realpath, diff.left_root_identity or self._left_root_identity),
            (diff.right_path, self.right_dir, self._right_root_realpath, diff.right_root_identity or self._right_root_identity),
        ):
            expected_root = str(identity[0]) if identity else fallback_root
            if root and (
                os.path.realpath(root) != expected_root
                or not _path_parent_within_root(path, expected_root)
            ):
                error = tr("A path changed since comparison. Compare again before synchronizing.")
                self.errors.append(f"{diff.rel_path}: {error} ({safe_tr('%s is outside its synchronization root', path)})")
                self.stale_detected = True
                return False
            if root and identity is not None:
                try:
                    if _directory_identity(root) != identity:
                        raise _StaleSyncActionError(safe_tr("%s was replaced after comparison", root))
                except OSError as exc:
                    self.errors.append(f"{diff.rel_path}: {exc}")
                    self.stale_detected = True
                    return False
        try:
            matches = (
                _path_snapshot(diff.left_path, lambda: self._cancelled) == diff.left_snapshot
                and _path_snapshot(diff.right_path, lambda: self._cancelled) == diff.right_snapshot
            )
        except _SnapshotCancelledError:
            return False
        except OSError as exc:
            matches = False
            detail = str(exc)
        else:
            detail = ""
        if matches:
            return True

        error = tr("A path changed since comparison. Compare again before synchronizing.")
        self.errors.append(f"{diff.rel_path}: {error}" + (f" ({detail})" if detail else ""))
        self.stale_detected = True
        return False

    def _delete_item(
        self,
        target: str,
        is_dir: bool,
        root: str = "",
        expected_root: str = "",
        expected_identity: tuple[object, ...] | None = None,
        expected_snapshot: tuple[tuple[object, ...], ...] | None = None,
    ) -> bool:
        """Delete a path tree while checking cancellation between entries."""
        self._assert_path_within_root(target, root, expected_root, expected_identity)
        if not os.path.lexists(target):
            return True
        if expected_snapshot is not None:
            self._assert_snapshot(target, expected_snapshot)
            if self._cancelled:
                return False

        expected_entries = (
            {str(entry[0]): entry for entry in expected_snapshot}
            if expected_snapshot is not None
            else {}
        )

        def expected_entry(path: str) -> tuple[object, ...] | None:
            if expected_snapshot is None:
                return None
            relative = os.path.relpath(path, target)
            key = "" if relative == "." else relative
            if key not in expected_entries:
                raise _StaleSyncActionError(
                    safe_tr("%s appeared after comparison and was not reviewed", path)
                )
            return expected_entries[key]

        if is_dir and os.path.isdir(target) and not os.path.islink(target):
            def raise_walk_error(error: OSError) -> None:
                raise error

            for current, directories, files in os.walk(
                target, topdown=False, followlinks=False, onerror=raise_walk_error
            ):
                self._assert_path_within_root(current, root, expected_root, expected_identity)
                for name in files:
                    if self._cancelled:
                        return False
                    child = os.path.join(current, name)
                    self._remove_path_safely(
                        child,
                        root,
                        expected_root,
                        expected_identity,
                        expected_directory=False,
                        expected_fingerprint=expected_entry(child),
                    )
                for name in directories:
                    if self._cancelled:
                        return False
                    child = os.path.join(current, name)
                    self._remove_path_safely(
                        child,
                        root,
                        expected_root,
                        expected_identity,
                        expected_directory=not os.path.islink(child),
                        recursive_directory=False,
                        expected_fingerprint=expected_entry(child),
                    )
                if self._cancelled:
                    return False
                self._remove_path_safely(
                    current,
                    root,
                    expected_root,
                    expected_identity,
                    expected_directory=True,
                    recursive_directory=False,
                    expected_fingerprint=expected_entry(current),
                )
        else:
            if self._cancelled:
                return False
            self._remove_path_safely(
                target,
                root,
                expected_root,
                expected_identity,
                expected_directory=False,
                expected_fingerprint=expected_entry(target),
            )
        return True

    def _prune_empty_directories(
        self,
        candidate_dirs: set[str],
        root_dir: str,
        expected_root: str = "",
        expected_identity: tuple[object, ...] | None = None,
    ) -> None:
        """Delete empty parent directories bottom-up, up to root_dir (exclusive)."""
        if not root_dir or not os.path.isdir(root_dir):
            return
        norm_root = os.path.abspath(root_dir)
        sorted_dirs = sorted(candidate_dirs, key=lambda p: len(p), reverse=True)
        for d in sorted_dirs:
            cur = os.path.abspath(d)
            while cur and cur != norm_root and cur.startswith(norm_root + os.sep):
                try:
                    self._assert_path_within_root(
                        cur,
                        norm_root,
                        expected_root or os.path.realpath(norm_root),
                        expected_identity,
                    )
                except _StaleSyncActionError as exc:
                    self.errors.append(str(exc))
                    self.stale_detected = True
                    return
                if os.path.lexists(cur) and os.path.isdir(cur) and not os.path.islink(cur):
                    try:
                        if not os.listdir(cur):
                            self._remove_path_safely(
                                cur,
                                norm_root,
                                expected_root or os.path.realpath(norm_root),
                                expected_identity,
                                expected_directory=True,
                                recursive_directory=False,
                            )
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

        if not self.allow_type_replacement:
            for diff in self.diffs:
                if diff.operation not in (OP_COPY_RIGHT, OP_COPY_LEFT):
                    continue
                source = diff.left_path if diff.operation == OP_COPY_RIGHT else diff.right_path
                destination = diff.right_path if diff.operation == OP_COPY_RIGHT else diff.left_path
                if not os.path.lexists(source) or not os.path.lexists(destination):
                    continue
                source_is_dir = stat.S_ISDIR(os.lstat(source).st_mode)
                destination_is_dir = stat.S_ISDIR(os.lstat(destination).st_mode)
                if source_is_dir != destination_is_dir:
                    message = tr("Type conflicts require explicit confirmation before synchronization.")
                    self.errors.append(f"{diff.rel_path}: {message}")
                    self.finished_sync.emit(False, message, len(self.errors))
                    return

        for idx, diff in enumerate(self.diffs):
            if self._cancelled:
                break

            self.progress.emit(diff.rel_path, idx, total)

            try:
                if diff.operation in (
                    OP_COPY_RIGHT,
                    OP_COPY_LEFT,
                    OP_DELETE_RIGHT,
                    OP_DELETE_LEFT,
                    OP_DELETE_BOTH,
                ) and not self._verify_diff_snapshot(diff):
                    break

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
                            decision = self._await_overwrite_decision(event, resp)
                            if decision is None:
                                break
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

                        if not self._verify_diff_snapshot(diff):
                            break
                        copied = self._copy_item(
                            diff.left_path,
                            diff.right_path,
                            diff.left_is_dir if hasattr(diff, "left_is_dir") else diff.is_directory,
                            diff.right_is_dir if hasattr(diff, "right_is_dir") else diff.is_directory,
                            validate_snapshots=diff.snapshot_captured,
                            expected_source_snapshot=diff.left_snapshot,
                            expected_destination_snapshot=diff.right_snapshot,
                            source_root=self.left_dir,
                            destination_root=self.right_dir,
                            expected_source_root=self._expected_root(diff, "left")[0],
                            expected_destination_root=self._expected_root(diff, "right")[0],
                            expected_source_identity=self._expected_root(diff, "left")[1],
                            expected_destination_identity=self._expected_root(diff, "right")[1],
                        )
                        if not copied:
                            break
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
                            decision = self._await_overwrite_decision(event, resp)
                            if decision is None:
                                break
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

                        if not self._verify_diff_snapshot(diff):
                            break
                        copied = self._copy_item(
                            diff.right_path,
                            diff.left_path,
                            diff.right_is_dir if hasattr(diff, "right_is_dir") else diff.is_directory,
                            diff.left_is_dir if hasattr(diff, "left_is_dir") else diff.is_directory,
                            validate_snapshots=diff.snapshot_captured,
                            expected_source_snapshot=diff.right_snapshot,
                            expected_destination_snapshot=diff.left_snapshot,
                            source_root=self.right_dir,
                            destination_root=self.left_dir,
                            expected_source_root=self._expected_root(diff, "right")[0],
                            expected_destination_root=self._expected_root(diff, "left")[0],
                            expected_source_identity=self._expected_root(diff, "right")[1],
                            expected_destination_identity=self._expected_root(diff, "left")[1],
                        )
                        if not copied:
                            break
                        log_operation(
                            f"Copy {diff.right_path} -> {diff.left_path}",
                            [LogCategory.COPY_MOVE_LINK],
                            LogStatus.SUCCESS,
                        )
                        self.success_count += 1
                elif diff.operation == OP_DELETE_RIGHT:
                    if os.path.lexists(diff.right_path):
                        candidate_right_dirs.add(os.path.dirname(diff.right_path))
                        deleted = self._delete_item(
                            diff.right_path,
                            diff.is_directory,
                            self.right_dir,
                            self._expected_root(diff, "right")[0],
                            self._expected_root(diff, "right")[1],
                            diff.right_snapshot if diff.snapshot_captured else None,
                        )
                        if not deleted:
                            break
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
                        deleted = self._delete_item(
                            diff.left_path,
                            diff.is_directory,
                            self.left_dir,
                            self._expected_root(diff, "left")[0],
                            self._expected_root(diff, "left")[1],
                            diff.left_snapshot if diff.snapshot_captured else None,
                        )
                        if not deleted:
                            break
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
                        if not self._delete_item(
                            diff.left_path,
                            diff.is_directory,
                            self.left_dir,
                            self._expected_root(diff, "left")[0],
                            self._expected_root(diff, "left")[1],
                            diff.left_snapshot if diff.snapshot_captured else None,
                        ):
                            break
                    if os.path.lexists(diff.right_path):
                        candidate_right_dirs.add(os.path.dirname(diff.right_path))
                        if not self._delete_item(
                            diff.right_path,
                            diff.is_directory,
                            self.right_dir,
                            self._expected_root(diff, "right")[0],
                            self._expected_root(diff, "right")[1],
                            diff.right_snapshot if diff.snapshot_captured else None,
                        ):
                            break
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
            except _StaleSyncActionError as e:
                self.errors.append(
                    f"{diff.rel_path}: {tr('A path changed since comparison. Compare again before synchronizing.')} ({e})"
                )
                self.stale_detected = True
                break
            except Exception as e:
                err_msg = f"{diff.rel_path}: {e}"
                self.errors.append(err_msg)
                log_operation(f"Sync error on {diff.rel_path}: {e}", [LogCategory.COPY_MOVE_LINK], LogStatus.ERROR)

        # Bottom-up pruning of empty directories
        if not self._cancelled and candidate_right_dirs and self.right_dir:
            self._prune_empty_directories(
                candidate_right_dirs,
                self.right_dir,
                self._right_root_realpath,
                self._right_root_identity,
            )
        if not self._cancelled and candidate_left_dirs and self.left_dir:
            self._prune_empty_directories(
                candidate_left_dirs,
                self.left_dir,
                self._left_root_realpath,
                self._left_root_identity,
            )

        self._finalize_type_replacements()

        error_count = len(self.errors)
        if self._cancelled:
            self.finished_sync.emit(False, tr("Cancelled."), error_count)
        elif self.stale_detected:
            self.finished_sync.emit(
                False,
                tr("A path changed since comparison. Synchronization stopped; compare again before retrying."),
                error_count,
            )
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
        self.resize(520, 240)
        self.decision = "cancel"
        self._src, self._dst = src, dst
        self._src_size, self._src_mtime = src_size, src_mtime
        self._dst_size, self._dst_mtime = dst_size, dst_mtime

        layout = QVBoxLayout(self)
        self._msg_lbl = QLabel(self)
        self._msg_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
        layout.addWidget(self._msg_lbl)

        self._info_gb = QGroupBox(self)
        info_layout = QVBoxLayout(self._info_gb)
        self._lbl_target = QLabel(self)
        self._lbl_existing = QLabel(self)
        self._lbl_source = QLabel(self)
        self._lbl_new = QLabel(self)
        for lbl in (self._lbl_target, self._lbl_existing, self._lbl_source, self._lbl_new):
            info_layout.addWidget(lbl)
        layout.addWidget(self._info_gb)

        btn_layout = QHBoxLayout()
        self._btn_overwrite = QPushButton(self)
        self._btn_overwrite_all = QPushButton(self)
        self._btn_skip = QPushButton(self)
        self._btn_skip_all = QPushButton(self)
        self._btn_cancel = QPushButton(self)

        def make_handler(dec: str):
            def handler():
                self.decision = dec
                self.accept()
            return handler

        self._btn_overwrite.clicked.connect(make_handler("overwrite"))
        self._btn_overwrite_all.clicked.connect(make_handler("overwrite_all"))
        self._btn_skip.clicked.connect(make_handler("skip"))
        self._btn_skip_all.clicked.connect(make_handler("skip_all"))
        self._btn_cancel.clicked.connect(make_handler("cancel"))

        for btn in (
            self._btn_overwrite, self._btn_overwrite_all, self._btn_skip,
            self._btn_skip_all, self._btn_cancel,
        ):
            btn_layout.addWidget(btn)
        layout.addLayout(btn_layout)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        self.setWindowTitle(tr("Confirm File Overwrite"))
        self._msg_lbl.setText(tr("Target file already exists. Overwrite?"))
        self._info_gb.setTitle(tr("File Details"))
        self._lbl_target.setText(f"<b>{tr('Target:')}</b> {self._dst}")
        self._lbl_existing.setText(
            f"   {tr('Existing:')} {_format_file_size(self._dst_size)}, {_format_mtime(self._dst_mtime)}"
        )
        self._lbl_source.setText(f"<b>{tr('Source:')}</b> {self._src}")
        self._lbl_new.setText(
            f"   {tr('New:')} {_format_file_size(self._src_size)}, {_format_mtime(self._src_mtime)}"
        )
        self._btn_overwrite.setText(tr("Overwrite"))
        self._btn_overwrite_all.setText(tr("Overwrite All"))
        self._btn_skip.setText(tr("Skip"))
        self._btn_skip_all.setText(tr("Skip All"))
        self._btn_cancel.setText(tr("Cancel"))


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
        self.resize(540, 360)
        self.skipped_count = skipped_count
        self._left_dir, self._right_dir = left_dir, right_dir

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
        self._paths_gb = QGroupBox(self)
        paths_layout = QVBoxLayout(self._paths_gb)
        self._lbl_l = QLabel(self)
        self._lbl_l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._lbl_r = QLabel(self)
        self._lbl_r.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        paths_layout.addWidget(self._lbl_l)
        paths_layout.addWidget(self._lbl_r)
        layout.addWidget(self._paths_gb)

        # Operations group
        self._ops_gb = QGroupBox(self)
        ops_layout = QVBoxLayout(self._ops_gb)

        self.chk_copy_right = QCheckBox(self)
        self.chk_copy_right.setChecked(self.copy_r > 0)
        self.chk_copy_right.setEnabled(self.copy_r > 0)
        ops_layout.addWidget(self.chk_copy_right)

        self.chk_copy_left = QCheckBox(self)
        self.chk_copy_left.setChecked(self.copy_l > 0)
        self.chk_copy_left.setEnabled(self.copy_l > 0)
        ops_layout.addWidget(self.chk_copy_left)

        self.chk_delete_right = QCheckBox(self)
        self.chk_delete_right.setChecked(self.del_r > 0)
        self.chk_delete_right.setEnabled(self.del_r > 0)
        ops_layout.addWidget(self.chk_delete_right)

        self.chk_delete_left = QCheckBox(self)
        self.chk_delete_left.setChecked(self.del_l > 0)
        self.chk_delete_left.setEnabled(self.del_l > 0)
        ops_layout.addWidget(self.chk_delete_left)

        self.chk_delete_both = QCheckBox(self)
        self.chk_delete_both.setChecked(self.del_b > 0)
        self.chk_delete_both.setEnabled(self.del_b > 0)
        ops_layout.addWidget(self.chk_delete_both)

        # Overwrite confirm
        self.chk_confirm_overwrites = QCheckBox(self)
        self.chk_confirm_overwrites.setChecked(self.overwrites > 0)
        self.chk_confirm_overwrites.setEnabled(self.overwrites > 0)
        ops_layout.addWidget(self.chk_confirm_overwrites)

        self.lbl_skipped: QLabel | None = None
        if self.skipped_count > 0:
            self.lbl_skipped = QLabel(self)
            self.lbl_skipped.setStyleSheet("color: #888888; font-style: italic;")
            ops_layout.addWidget(self.lbl_skipped)

        layout.addWidget(self._ops_gb)

        # Buttons
        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        self.setWindowTitle(tr("Synchronize"))
        self._paths_gb.setTitle(tr("Paths"))
        self._lbl_l.setText(f"<b>{tr('Left:')}</b> {self._left_dir}")
        self._lbl_r.setText(f"<b>{tr('Right:')}</b> {self._right_dir}")
        self._ops_gb.setTitle(tr("Operations"))
        self.chk_copy_right.setText(
            safe_tr("Copy Left -> Right (%d %s)", self.copy_r, ntr("item", "items", self.copy_r))
        )
        self.chk_copy_left.setText(
            safe_tr("Copy Right -> Left (%d %s)", self.copy_l, ntr("item", "items", self.copy_l))
        )
        self.chk_delete_right.setText(
            safe_tr("Delete from Right (%d %s)", self.del_r, ntr("item", "items", self.del_r))
        )
        self.chk_delete_left.setText(
            safe_tr("Delete from Left (%d %s)", self.del_l, ntr("item", "items", self.del_l))
        )
        self.chk_delete_both.setText(
            safe_tr("Delete on Both (%d %s)", self.del_b, ntr("item", "items", self.del_b))
        )
        if self.overwrites > 0:
            self.chk_confirm_overwrites.setText(
                safe_tr("Confirm overwrite of existing files (%d will be overwritten)", self.overwrites)
            )
        else:
            self.chk_confirm_overwrites.setText(tr("Confirm overwrite of existing files"))
        if self.lbl_skipped is not None:
            self.lbl_skipped.setText(
                safe_tr("Skipped / Conflicts: %d items (will not be synchronized)", self.skipped_count)
            )
        ok_btn = self.button_box.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn:
            ok_btn.setText(tr("Start Synchronization"))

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
        self._copy_btn = QPushButton(self)
        self._copy_btn.clicked.connect(self._copy_all)
        self._close_btn = QPushButton(self)
        self._close_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self._copy_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self._close_btn)
        layout.addLayout(btn_layout)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change).

        The summary and error lines are produced (already translated) by the
        caller at sync time and are left as-is.
        """
        self.setWindowTitle(tr("Sync Errors Summary"))
        self._copy_btn.setText(tr("Copy All"))
        self._close_btn.setText(tr("Close"))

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
        self.left_dir = left_dir if "://" in left_dir else os.path.abspath(left_dir)
        self.right_dir = right_dir if "://" in right_dir else os.path.abspath(right_dir)
        self.selected_items = list(selected_items) if selected_items else []
        self.has_synced = False  # Track whether sync succeeded for parent refresh
        self._comparison_complete = False
        self._active_compare_signature: tuple[object, ...] | None = None
        self._compared_signature: tuple[object, ...] | None = None
        self._stopping = False
        self._pending_close_result: int | None = None
        self._needs_recompare_after_sync = False
        self.setWindowTitle(tr("Synchronize Directories"))
        self.resize(1020, 600)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.diffs: list[SyncDiffItem] = []
        self._diff_index: dict[str, int] = {}

        self.comp_worker: SyncCompareWorker | None = None
        self.exec_worker: SyncExecuteWorker | None = None
        self._worker_finalize_timer = QTimer(self)
        self._worker_finalize_timer.setSingleShot(True)
        self._worker_finalize_timer.timeout.connect(self._finalize_worker_state)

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
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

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

        # Constrain maximum width to avoid horizontal ballooning beyond screen geometry
        screen = self.screen() or QGuiApplication.primaryScreen()
        screen_w = screen.availableGeometry().width() if screen else 1920
        base_min_w = max(1200, self.minimumSizeHint().width())
        max_w = min(1600, max(base_min_w, int(screen_w * 0.9)))
        self.setMaximumWidth(max_w)

        self._load_settings()
        for control in (self.recursive_cb, self.content_cb, self.ignore_date_cb):
            control.toggled.connect(self._on_comparison_setting_changed)
        self.filter_edit.currentTextChanged.connect(self._on_comparison_setting_changed)
        self.left_dir_edit.textChanged.connect(self._on_comparison_setting_changed)
        self.right_dir_edit.textChanged.connect(self._on_comparison_setting_changed)

    def _set_diffs(self, diffs: list[SyncDiffItem]) -> None:
        self.diffs = diffs
        self._diff_index = {item.rel_path: index for index, item in enumerate(diffs)}

    def _find_diff(self, rel_path: str) -> SyncDiffItem | None:
        index = self._diff_index.get(rel_path)
        return self.diffs[index] if index is not None else None

    def _replace_diff(self, rel_path: str, item: SyncDiffItem) -> None:
        index = self._diff_index.get(rel_path)
        if index is not None:
            self.diffs[index] = item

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
            win_w = min(win_w, self.maximumWidth())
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

        cfg.set("sync_dirs", "window_width", min(self.width(), self.maximumWidth()))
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

    def _current_compare_signature(self) -> tuple[object, ...]:
        left_text = self.left_dir_edit.text().strip()
        right_text = self.right_dir_edit.text().strip()
        left = left_text if "://" in left_text else os.path.abspath(left_text)
        right = right_text if "://" in right_text else os.path.abspath(right_text)
        selected = tuple(self.selected_items) if self.only_selected_cb.isChecked() else ()
        return (
            left,
            right,
            self.recursive_cb.isChecked(),
            self.content_cb.isChecked(),
            self.ignore_date_cb.isChecked(),
            self.asymmetric_cb.isChecked(),
            self.filter_edit.currentText().strip(),
            selected,
        )

    def _on_comparison_setting_changed(self, *_args: object) -> None:
        self._update_status_bar()

    def _on_compare(self) -> None:
        left_text = self.left_dir_edit.text().strip()
        right_text = self.right_dir_edit.text().strip()
        for path in (left_text, right_text):
            if "://" in path:
                QMessageBox.warning(
                    self,
                    tr("Unsupported Path Type"),
                    safe_tr("Directory synchronization currently supports local filesystem paths only:\n%s", path),
                )
                return

        self.left_dir = os.path.abspath(left_text)
        self.right_dir = os.path.abspath(right_text)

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
        if _directories_overlap(self.left_dir, self.right_dir):
            QMessageBox.warning(
                self,
                tr("Overlapping Directories"),
                tr("The left and right directories must be separate trees. Neither directory may contain the other."),
            )
            return

        self._comparison_complete = False
        self._compared_signature = None
        self._active_compare_signature = self._current_compare_signature()

        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        self._set_diffs([])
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
        self.comp_worker.progress_bytes.connect(self._on_compare_byte_progress)
        self.comp_worker.finished_compare.connect(self._on_compare_finished)
        self.comp_worker.finished.connect(self._on_worker_thread_finished)
        self.comp_worker.start()

    def _on_compare_finished(self, diffs: list[SyncDiffItem]) -> None:
        self._set_diffs(diffs)
        self._comparison_complete = not bool(
            self.comp_worker
            and (self.comp_worker.scan_errors or self.comp_worker.cancelled)
        )
        self._compared_signature = self._active_compare_signature
        self._active_compare_signature = None
        if self.comp_worker and self.comp_worker.scan_errors:
            log_operation(
                "Sync comparison could not read these paths:\n" + "\n".join(self.comp_worker.scan_errors),
                [LogCategory.COPY_MOVE_LINK],
                LogStatus.ERROR,
            )
        if self.comp_worker and self.comp_worker.scan_errors:
            QMessageBox.warning(
                self,
                tr("Comparison Incomplete"),
                safe_tr(
                    "Could not read %d path(s). Synchronization is disabled until a complete comparison succeeds.",
                    len(self.comp_worker.scan_errors),
                ),
            )
        elif self.comp_worker and self.comp_worker.cancelled:
            self.status_lbl.setText(tr("Cancelled."))

        self._apply_display_filter()
        self._update_status_bar()
        if not self.comp_worker or not self.comp_worker.isRunning():
            self._finalize_worker_state()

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
        if self.comp_worker and self.comp_worker.scan_errors:
            status_text += " " + safe_tr("[Comparison incomplete: %d paths could not be read]", len(self.comp_worker.scan_errors))

        # Selected items live statistics
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if selected_rows:
            sel_l_bytes = 0
            sel_r_bytes = 0
            for r in selected_rows:
                item_0 = self.table.item(r, 0)
                if item_0:
                    rel_p = item_0.data(Qt.ItemDataRole.UserRole) or item_0.text()
                    diff_match = self._find_diff(rel_p)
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
        comparison_is_current = self._compared_signature == self._current_compare_signature()
        is_worker_running = (
            (self.comp_worker is not None and self.comp_worker.isRunning())
            or (self.exec_worker is not None and self.exec_worker.isRunning())
        )
        if not is_worker_running:
            self.sync_btn.setEnabled(
                self._comparison_complete and comparison_is_current and len(actionable) > 0
            )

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
                current_is_default = not d.user_overridden
                updated.append(d._replace(
                    operation=new_op if current_is_default else d.operation,
                    description=new_desc if current_is_default else d.description,
                    original_operation=new_op,
                ))
            elif (
                d.left_size >= 0
                and d.right_size >= 0
                and d.right_mtime > d.left_mtime
            ):
                new_op = OP_DO_NOTHING if asymmetric else OP_COPY_LEFT
                new_desc = (
                    tr("Right is newer (skipped in asymmetric)") if asymmetric
                    else tr("Right is newer")
                )
                current_is_default = not d.user_overridden
                updated.append(d._replace(
                    operation=new_op if current_is_default else d.operation,
                    description=new_desc if current_is_default else d.description,
                    original_operation=new_op,
                ))
            else:
                updated.append(d)
        self._set_diffs(updated)
        if self._compared_signature is not None:
            signature = list(self._compared_signature)
            signature[5] = asymmetric
            self._compared_signature = tuple(signature)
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

        diff_item = self._find_diff(rel_path)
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
        new_item = item._replace(operation=next_op, user_overridden=True)
        self._replace_diff(item.rel_path, new_item)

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
        return self._find_diff(rel_path)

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
            diff = self._find_diff(rel_path)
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
                item = self._find_diff(rp)
                if item and item.operation in reverse_map:
                    new_op = reverse_map[item.operation]
                    new_item = item._replace(operation=new_op, user_overridden=True)
                    self._replace_diff(rp, new_item)
        self._apply_display_filter()
        self._update_status_bar()

    def _restore_default_directions(self, selected_rows: list[int]) -> None:
        for r in selected_rows:
            ri = self.table.item(r, 0)
            if ri:
                rp = ri.data(Qt.ItemDataRole.UserRole) or ri.text()
                item = self._find_diff(rp)
                if item and getattr(item, "original_operation", ""):
                    new_item = item._replace(
                        operation=item.original_operation,
                        user_overridden=False,
                    )
                    self._replace_diff(rp, new_item)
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
                    item = self._find_diff(rel_path)
                    if item:
                        self._cycle_operation(item, row)
            return
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
            if selected_rows:
                rel_item = self.table.item(selected_rows[0], 0)
                if rel_item:
                    rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()
                    item = self._find_diff(rel_path)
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
                        item = self._find_diff(rel_path)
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
                            new_item = item._replace(operation=target_op, user_overridden=True)
                            self._replace_diff(rel_path, new_item)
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
        first_diff = self._find_diff(rel_path)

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
                    item = self._find_diff(rp)
                    if item and item.operation != OP_EQUAL:
                        new_item = item._replace(operation=op_code, user_overridden=True)
                        self._replace_diff(rp, new_item)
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
        if not self._comparison_complete or (self.comp_worker and self.comp_worker.scan_errors):
            QMessageBox.warning(
                self,
                tr("Comparison Incomplete"),
                tr("Run a complete comparison before synchronizing."),
            )
            return
        if self._compared_signature != self._current_compare_signature():
            QMessageBox.warning(
                self,
                tr("Comparison Needs Refresh"),
                tr("The paths or comparison settings changed. Compare again before synchronizing."),
            )
            return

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
            allow_type_replacement=has_het_conflict,
        )
        self.exec_worker.progress.connect(self._on_sync_progress)
        self.exec_worker.progress_bytes.connect(self._on_sync_byte_progress)
        self.exec_worker.finished_sync.connect(self._on_sync_finished)
        self.exec_worker.request_overwrite_confirm.connect(self._handle_overwrite_confirm)
        self.exec_worker.finished.connect(self._on_worker_thread_finished)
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

    def _on_compare_byte_progress(self, filename: str, completed: int, total: int) -> None:
        self.status_lbl.setText(safe_tr(
            "Comparing: %s (%s / %s)",
            os.path.basename(filename),
            _format_file_size(completed),
            _format_file_size(total),
        ))
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100 if total <= 0 else min(100, int(completed * 100 / total)))

    def _on_sync_byte_progress(self, filename: str, completed: int, total: int) -> None:
        self.status_lbl.setText(safe_tr(
            "Synchronizing: %s (%s / %s)",
            os.path.basename(filename),
            _format_file_size(completed),
            _format_file_size(total),
        ))
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100 if total <= 0 else min(100, int(completed * 100 / total)))

    def _on_sync_finished(self, success: bool, message: str, error_count: int) -> None:
        if success:
            self.has_synced = True
            if error_count == 0:
                QMessageBox.information(self, tr("Synchronization Completed"), message)
            self._needs_recompare_after_sync = True
        else:
            if error_count > 0 and self.exec_worker and self.exec_worker.errors:
                SyncErrorsDialog(self.exec_worker.errors, message, self).exec()
            else:
                QMessageBox.warning(self, tr("Synchronization Results"), message)
            self.status_lbl.setText(tr("Ready."))
            if self.exec_worker and getattr(self.exec_worker, "success_count", 0) > 0:
                self.has_synced = True
                self._needs_recompare_after_sync = True
            if self.exec_worker and self.exec_worker.stale_detected:
                self._needs_recompare_after_sync = True

        if not self.exec_worker or not self.exec_worker.isRunning():
            self._finalize_worker_state()

    def _workers_running(self) -> bool:
        return bool(
            (self.comp_worker is not None and self.comp_worker.isRunning())
            or (self.exec_worker is not None and self.exec_worker.isRunning())
        )

    def _on_worker_thread_finished(self) -> None:
        # Keep deferred UI cleanup owned by this dialog. A static singleShot
        # can outlive a WA_DeleteOnClose dialog when multiple worker signals
        # queue duplicate callbacks.
        self._worker_finalize_timer.start(0)

    def _finalize_worker_state(self) -> None:
        if self._workers_running():
            return
        self._stopping = False
        self.compare_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.settings_group.setEnabled(True)
        self.progress_bar.setVisible(False)

        if self._pending_close_result is not None:
            result = self._pending_close_result
            self._pending_close_result = None
            self._save_settings()
            super().done(result)
            return

        self._update_status_bar()
        if self._needs_recompare_after_sync:
            self._needs_recompare_after_sync = False
            self._on_compare()

    def _on_stop(self) -> None:
        if self.comp_worker and self.comp_worker.isRunning():
            self.comp_worker.cancel()
        if self.exec_worker and self.exec_worker.isRunning():
            self.exec_worker.cancel()
        if self._workers_running():
            self._stopping = True
            self.compare_btn.setEnabled(False)
            self.sync_btn.setEnabled(False)
            self.stop_btn.setEnabled(False)
            self.settings_group.setEnabled(False)
            self.status_lbl.setText(tr("Stopping operation…"))
            return
        self._finalize_worker_state()
        self.status_lbl.setText(tr("Operation stopped."))

    def closeEvent(self, event) -> None:
        if self._workers_running():
            self._pending_close_result = int(
                QDialog.DialogCode.Accepted if self.has_synced else QDialog.DialogCode.Rejected
            )
            event.ignore()
            self._on_stop()
            return
        self._save_settings()
        self.setResult(int(QDialog.DialogCode.Accepted if self.has_synced else QDialog.DialogCode.Rejected))
        super().closeEvent(event)

    def reject(self) -> None:
        if self._workers_running():
            self._pending_close_result = int(QDialog.DialogCode.Rejected)
            self._on_stop()
            return
        self._save_settings()
        super().reject()

    def accept(self) -> None:
        if self._workers_running():
            self._pending_close_result = int(QDialog.DialogCode.Accepted)
            self._on_stop()
            return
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
                diff_match = self._find_diff(rel_p)
                if diff_match:
                    st_item = self.table.item(row, 6)
                    if st_item:
                        st_item.setText(self._detail_for_item(diff_match))

        self._update_status_bar()
