"""
Background QThread workers for the Directory Synchronizer (cm_SyncDirs):
tree comparison and sync execution.
"""
from __future__ import annotations

import fnmatch
import os
import shutil
import stat
import tempfile
import threading
import time
import uuid
from contextlib import ExitStack
from dataclasses import dataclass
from typing import BinaryIO, Iterator, cast

from PySide6.QtCore import QThread, Signal

from .i18n import ntr, tr, safe_tr
from .operation_log import LogCategory, LogStatus, log_operation

from .sync_dirs_common import (
    _MTIME_TOLERANCE_SECS,
    OP_EQUAL,
    OP_COPY_RIGHT,
    OP_COPY_LEFT,
    OP_DELETE_RIGHT,
    OP_DELETE_LEFT,
    OP_DELETE_BOTH,
    OP_CONFLICT,
    OP_DO_NOTHING,
    SyncDiffItem,
    _stat_fingerprint,
    _stat_metadata,
    _directory_identity,
    _SnapshotCancelledError,
    _path_snapshot,
    _path_parent_within_root,
    _StaleSyncActionError,
)


@dataclass(frozen=True)
class _CopyScope:
    """Sync roots and snapshot policy that every file of one copy, children included, must respect."""
    validate_snapshots: bool = False
    source_root: str = ""
    destination_root: str = ""
    expected_source_root: str = ""
    expected_destination_root: str = ""
    expected_source_identity: tuple[object, ...] | None = None
    expected_destination_identity: tuple[object, ...] | None = None


@dataclass
class _CopySource:
    """An opened copy source; ``fd`` is None for a symlink, whose target is in ``link_target``."""
    stat: os.stat_result
    is_symlink: bool
    link_target: str
    fd: int | None


@dataclass
class _StagingArea:
    """Private directory a payload is written into before it replaces the destination."""
    path: str = ""
    root_fd: int | None = None
    fd: int | None = None
    name: str = ""
    created: bool = False

    @property
    def payload_path(self) -> str:
        return os.path.join(self.path, "payload")


def _int_field(entry: tuple[object, ...], index: int) -> int:
    """Read an integer stat field from a snapshot/fingerprint tuple (typed ``object``)."""
    return int(cast(int, entry[index]))


def _content_identity(st: os.stat_result) -> tuple[int, int, int, int, int]:
    """Fields that change when a file is replaced or written to."""
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _direct_children(
    tree_snapshot: tuple[tuple[object, ...], ...],
) -> Iterator[tuple[str, bool, tuple[tuple[object, ...], ...]]]:
    """Yield ``(name, is_directory, subtree_snapshot)`` for each direct child, sorted by name.

    ``subtree_snapshot`` is rebased so the child itself has the empty relative path, the
    shape ``_path_snapshot`` returns for that child.
    """
    direct = sorted(
        (entry for entry in tree_snapshot if entry[0] and os.path.dirname(str(entry[0])) == ""),
        key=lambda entry: str(entry[0]),
    )
    for child_entry in direct:
        child_relative = str(child_entry[0])
        child_prefix = child_relative + os.sep
        child_snapshot = tuple(
            (
                str(entry[0])[len(child_prefix):] if str(entry[0]) != child_relative else "",
                *entry[1:],
            )
            for entry in tree_snapshot
            if str(entry[0]) == child_relative or str(entry[0]).startswith(child_prefix)
        )
        yield child_relative, stat.S_ISDIR(_int_field(child_entry, 3)), child_snapshot


# Minimum spacing between SyncCompareWorker progress signals.
_PROGRESS_INTERVAL_SECS = 0.075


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
        # Parsed (include, exclude) patterns, keyed by the filter text they came from.
        self._parsed_filter: tuple[str, list[str], list[str]] | None = None
        self._last_progress_at = 0.0

    def cancel(self) -> None:
        self._cancelled = True

    def _progress_due(self) -> bool:
        """Rate-limit progress signals so huge trees do not flood the GUI thread."""
        now = time.monotonic()
        if now - self._last_progress_at < _PROGRESS_INTERVAL_SECS:
            return False
        self._last_progress_at = now
        return True

    def _filter_patterns(self) -> tuple[list[str], list[str]]:
        """Parse ``file_filter`` once per distinct value instead of once per file."""
        text = self.file_filter
        cached = self._parsed_filter
        if cached is not None and cached[0] == text:
            return cached[1], cached[2]
        if "|" in text:
            inc_part, _, exc_part = text.partition("|")
            inc_patterns = [p.strip() for p in inc_part.split(";") if p.strip()]
            exc_patterns = [p.strip() for p in exc_part.split(";") if p.strip()]
        else:
            inc_patterns = [p.strip() for p in text.split(";") if p.strip()]
            exc_patterns = []
        self._parsed_filter = (text, inc_patterns, exc_patterns)
        return inc_patterns, exc_patterns

    def _matches_filter(self, name: str) -> bool:
        """Return True if *name* passes the file-name filter, supporting '|' exclusion patterns."""
        if not self.file_filter or self.file_filter in ("*", "*.*"):
            return True

        inc_patterns, exc_patterns = self._filter_patterns()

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
        diff_snapshot_ok = True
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
            diff_snapshot_ok = False
        for path, snapshot in ((left_path, left_snapshot), (right_path, right_snapshot)):
            if path not in self._observed_entries:
                continue
            current_entry = snapshot[0] if snapshot else None
            if current_entry != self._observed_entries[path]:
                self._record_scan_change(path)
                diff_snapshot_ok = False
        values["left_snapshot"] = left_snapshot
        values["right_snapshot"] = right_snapshot
        values["snapshot_captured"] = diff_snapshot_ok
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

        if self._progress_due():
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

            l_is_dir = bool(l_observed and stat.S_ISDIR(_int_field(l_observed, 4)))
            r_is_dir = bool(r_observed and stat.S_ISDIR(_int_field(r_observed, 4)))
            l_size = _int_field(l_observed, 5) if l_observed else -1
            l_mtime = _int_field(l_observed, 6) / 1_000_000_000 if l_observed else 0.0
            r_size = _int_field(r_observed, 5) if r_observed else -1
            r_mtime = _int_field(r_observed, 6) / 1_000_000_000 if r_observed else 0.0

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

    @staticmethod
    def _is_regular_file(path: str) -> bool:
        """True only for a regular file (links followed); False for FIFOs, sockets, devices, errors."""
        try:
            return stat.S_ISREG(os.stat(path).st_mode)
        except OSError:  # unreadable means 'not a regular file'; the caller reports it
            return False

    def _files_equal_by_content(self, left_path: str, right_path: str) -> bool:
        """Compare bytes in cancellable chunks without filecmp's stat cache."""
        left_is_link = os.path.islink(left_path)
        right_is_link = os.path.islink(right_path)
        if left_is_link or right_is_link:
            return left_is_link and right_is_link and os.readlink(left_path) == os.readlink(right_path)

        if not (self._is_regular_file(left_path) and self._is_regular_file(right_path)):
            # FIFOs, sockets and devices have no comparable content, and open() on a FIFO
            # blocks the compare thread forever.
            return False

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
                if compared_bytes >= total_bytes or self._progress_due():
                    self.progress_bytes.emit(left_path, compared_bytes, total_bytes)
        return False

    def _compare_files(
        self, item_rel: str, l_path: str, r_path: str, results: list[SyncDiffItem]
    ) -> None:
        """Compare two existing files and record their differences."""
        l_observed = self._observed_entries.get(l_path)
        r_observed = self._observed_entries.get(r_path)
        l_size = _int_field(l_observed, 5) if l_observed else -1
        l_mtime = _int_field(l_observed, 6) / 1_000_000_000 if l_observed else 0.0
        r_size = _int_field(r_observed, 5) if r_observed else -1
        r_mtime = _int_field(r_observed, 6) / 1_000_000_000 if r_observed else 0.0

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
        elif self.by_content and self._is_regular_file(l_path) and self._is_regular_file(r_path):
            try:
                # Different sizes can never be equal: skip reading either file.
                equal = l_size == r_size and self._files_equal_by_content(l_path, r_path)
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
                    except OSError:  # restore failed: preserved_path is reported to the user below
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
            except OSError:  # restore failed: the preserved quarantine path is returned and reported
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
        scope = _CopyScope(
            validate_snapshots=validate_snapshots,
            source_root=source_root,
            destination_root=destination_root,
            expected_source_root=expected_source_root,
            expected_destination_root=expected_destination_root,
            expected_source_identity=expected_source_identity,
            expected_destination_identity=expected_destination_identity,
        )
        return self._copy_entry(
            src, dst, src_is_dir, scope, expected_source_snapshot, expected_destination_snapshot
        )

    def _assert_source_in_scope(self, path: str, scope: _CopyScope) -> None:
        self._assert_path_within_root(
            path, scope.source_root, scope.expected_source_root, scope.expected_source_identity
        )

    def _assert_destination_in_scope(self, path: str, scope: _CopyScope) -> None:
        self._assert_path_within_root(
            path,
            scope.destination_root,
            scope.expected_destination_root,
            scope.expected_destination_identity,
        )

    def _copy_entry(
        self,
        src: str,
        dst: str,
        src_is_dir: bool,
        scope: _CopyScope,
        source_snapshot: tuple[tuple[object, ...], ...] | None,
        destination_snapshot: tuple[tuple[object, ...], ...] | None,
    ) -> bool:
        """Copy one file, symlink or directory tree; False means the user cancelled."""
        if self._cancelled:
            return False

        self._assert_source_in_scope(src, scope)
        self._assert_destination_in_scope(dst, scope)
        if scope.validate_snapshots:
            self._assert_snapshot(src, source_snapshot)
            self._assert_snapshot(dst, destination_snapshot)
        if self._cancelled:
            return False

        if src_is_dir:
            return self._copy_directory_tree(src, dst, scope, source_snapshot, destination_snapshot)
        return self._copy_file_entry(src, dst, scope, source_snapshot, destination_snapshot)

    def _copy_directory_tree(
        self,
        src: str,
        dst: str,
        scope: _CopyScope,
        source_snapshot: tuple[tuple[object, ...], ...] | None,
        destination_snapshot: tuple[tuple[object, ...], ...] | None,
    ) -> bool:
        """Create ``dst`` and copy the reviewed children of ``src`` into it, depth first."""
        self._assert_source_in_scope(src, scope)
        self._assert_destination_in_scope(dst, scope)
        if scope.validate_snapshots:
            if source_snapshot is None:
                raise _StaleSyncActionError(safe_tr("%s has no captured source snapshot", src))
            self._assert_snapshot(src, source_snapshot)
        self._make_directory_safely(
            dst,
            scope.destination_root,
            scope.expected_destination_root,
            scope.expected_destination_identity,
            destination_snapshot,
            scope.validate_snapshots,
        )
        source_tree_snapshot = source_snapshot
        if source_tree_snapshot is None:
            source_tree_snapshot = _path_snapshot(src, lambda: self._cancelled)
        if source_tree_snapshot is None:
            raise _StaleSyncActionError(safe_tr("%s disappeared during synchronization", src))
        for child_relative, child_is_directory, child_snapshot in _direct_children(source_tree_snapshot):
            if self._cancelled:
                return False
            if not self._copy_entry(
                os.path.join(src, child_relative),
                os.path.join(dst, child_relative),
                child_is_directory,
                scope,
                child_snapshot,
                None,
            ):
                return False
        if scope.validate_snapshots:
            self._assert_snapshot(src, source_snapshot)
        self._assert_destination_in_scope(dst, scope)
        return not self._cancelled

    def _copy_file_entry(
        self,
        src: str,
        dst: str,
        scope: _CopyScope,
        source_snapshot: tuple[tuple[object, ...], ...] | None,
        destination_snapshot: tuple[tuple[object, ...], ...] | None,
    ) -> bool:
        """Copy a regular file or symlink through a private staging directory, then commit it."""
        dst_dir = os.path.dirname(dst) or "."
        self._ensure_parent_directories(
            dst,
            scope.destination_root,
            scope.expected_destination_root,
            scope.expected_destination_identity,
        )
        self._assert_source_in_scope(src, scope)
        self._assert_destination_in_scope(dst, scope)
        source = self._open_copy_source(src, scope, source_snapshot)

        stage = _StagingArea()
        try:
            with ExitStack() as resources:
                source_file = (
                    resources.enter_context(os.fdopen(source.fd, "rb"))
                    if source.fd is not None
                    else None
                )
                source.fd = None
                self._create_staging_area(stage, resources, dst, dst_dir, scope)

                if source.is_symlink:
                    self._write_symlink_payload(stage, source)
                elif not self._write_file_payload(stage, source_file, source, src, dst, scope):
                    return False

                if self._cancelled:
                    return False

                if scope.validate_snapshots:
                    self._assert_snapshot(src, source_snapshot)
                    self._assert_snapshot(dst, destination_snapshot)
                if self._cancelled:
                    return False

                self._assert_source_in_scope(src, scope)
                self._assert_destination_in_scope(dst, scope)
                self._commit_staged_file(
                    stage.path,
                    stage.fd,
                    dst,
                    scope.destination_root,
                    scope.expected_destination_root,
                    scope.expected_destination_identity,
                    destination_snapshot,
                    scope.validate_snapshots,
                )
            return True
        finally:
            self._release_staging_area(stage)

    def _open_copy_source(
        self,
        src: str,
        scope: _CopyScope,
        source_snapshot: tuple[tuple[object, ...], ...] | None,
    ) -> _CopySource:
        """Open ``src`` without following links and check it still matches the reviewed snapshot."""
        source_parent_fd, source_name = self._open_parent_directory_fd(
            src, scope.source_root, scope.expected_source_root, scope.expected_source_identity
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
            expected_source = source_snapshot[0] if source_snapshot else None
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
            if scope.validate_snapshots and expected_source is not None and captured_source != expected_source:
                raise _StaleSyncActionError(src)
        except Exception:
            if source_file_fd is not None:
                os.close(source_file_fd)
                source_file_fd = None
            raise
        finally:
            if source_parent_fd is not None:
                os.close(source_parent_fd)
        return _CopySource(source_stat, source_is_symlink, source_link_target, source_file_fd)

    def _create_staging_area(
        self,
        stage: _StagingArea,
        resources: ExitStack,
        dst: str,
        dst_dir: str,
        scope: _CopyScope,
    ) -> None:
        """Make a private directory beside ``dst`` that the payload is written into first.

        ``stage`` is filled in as each step succeeds so the caller can clean up after a
        partial failure.
        """
        if bool(scope.destination_root) and self._supports_dir_fd():
            stage.root_fd, stage_root = self._open_staging_anchor_fd(
                dst,
                scope.destination_root,
                scope.expected_destination_root,
                scope.expected_destination_identity,
            )
            stage.name = f".atbcmder-sync-{uuid.uuid4().hex}"
            os.mkdir(stage.name, 0o700, dir_fd=stage.root_fd)
            stage.created = True
            stage_flags = (
                os.O_RDONLY
                | getattr(os, "O_DIRECTORY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
            )
            stage.fd = os.open(stage.name, stage_flags, dir_fd=stage.root_fd)
            stage.path = os.path.join(stage_root, stage.name)
        else:
            stage.path = resources.enter_context(
                tempfile.TemporaryDirectory(prefix=".atbcmder-sync-", dir=dst_dir)
            )

    def _release_staging_area(self, stage: _StagingArea) -> None:
        if stage.fd is not None:
            os.close(stage.fd)
        if stage.root_fd is not None:
            try:
                if stage.created and not self._remove_entry_at(
                    stage.root_fd, stage.name, ignore_cancellation=True
                ):
                    raise OSError(safe_tr("Previous item preserved at: %s", stage.path))
            finally:
                os.close(stage.root_fd)

    @staticmethod
    def _apply_payload_times(stage: _StagingArea, source_stat: os.stat_result) -> None:
        """Copy access/modification times onto the staged payload (best effort)."""
        times = (source_stat.st_atime_ns, source_stat.st_mtime_ns)
        try:
            if stage.fd is not None:
                os.utime("payload", ns=times, dir_fd=stage.fd, follow_symlinks=False)
            else:
                os.utime(stage.payload_path, ns=times, follow_symlinks=False)
        except (NotImplementedError, OSError):  # metadata/preallocation is best-effort; the data itself was written
            pass

    def _write_symlink_payload(self, stage: _StagingArea, source: _CopySource) -> None:
        if stage.fd is not None:
            os.symlink(source.link_target, "payload", dir_fd=stage.fd)
        else:
            os.symlink(source.link_target, stage.payload_path)
        self._apply_payload_times(stage, source.stat)

    def _write_file_payload(
        self,
        stage: _StagingArea,
        source_file: BinaryIO | None,
        source: _CopySource,
        src: str,
        dst: str,
        scope: _CopyScope,
    ) -> bool:
        """Stream the source into the staged payload; False means the user cancelled."""
        if source_file is None:
            raise OSError(tr("Could not open source file for synchronization."))
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        target_fd = (
            os.open("payload", flags, 0o600, dir_fd=stage.fd)
            if stage.fd is not None
            else os.open(stage.payload_path, flags, 0o600)
        )
        with os.fdopen(target_fd, "wb") as target_file:
            if not self._stream_source(source_file, target_file, src, dst, scope):
                return False
            target_file.flush()
            if stage.fd is not None:
                os.fchmod(target_file.fileno(), stat.S_IMODE(source.stat.st_mode))
            else:
                os.chmod(stage.payload_path, stat.S_IMODE(source.stat.st_mode))
        self._apply_payload_times(stage, source.stat)
        return True

    def _stream_source(
        self,
        source_file: BinaryIO,
        target_file: BinaryIO,
        src: str,
        dst: str,
        scope: _CopyScope,
    ) -> bool:
        """Copy 1 MiB chunks, reporting progress; reject a source that changed mid-copy."""
        initial_stat = os.fstat(source_file.fileno())
        total_bytes = initial_stat.st_size
        copied_bytes = 0
        while not self._cancelled:
            chunk = source_file.read(1024 * 1024)
            if not chunk:
                break
            self._assert_destination_in_scope(dst, scope)
            target_file.write(chunk)
            copied_bytes += len(chunk)
            self.progress_bytes.emit(src, copied_bytes, total_bytes)
        if self._cancelled:
            return False
        final_stat = os.fstat(source_file.fileno())
        if _content_identity(initial_stat) != _content_identity(final_stat):
            raise OSError(tr("Source file changed while it was being copied."))
        return True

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

        if not self.allow_type_replacement and not self._precheck_type_conflicts():
            return

        for idx, diff in enumerate(self.diffs):
            if self._cancelled:
                break

            self.progress.emit(diff.rel_path, idx, total)

            try:
                if not self._execute_diff(diff, candidate_left_dirs, candidate_right_dirs):
                    break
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

        self._prune_after_sync(candidate_left_dirs, candidate_right_dirs)
        self._finalize_type_replacements()
        self._emit_finished()

    def _precheck_type_conflicts(self) -> bool:
        """Refuse to start when a copy would replace a file with a directory or vice versa.

        Returns False after emitting ``finished_sync`` with the reason.
        """
        for diff in self.diffs:
            if diff.operation not in (OP_COPY_RIGHT, OP_COPY_LEFT):
                continue
            source = diff.left_path if diff.operation == OP_COPY_RIGHT else diff.right_path
            destination = diff.right_path if diff.operation == OP_COPY_RIGHT else diff.left_path
            try:
                source_st = os.lstat(source)
                destination_st = os.lstat(destination)
            except (FileNotFoundError, NotADirectoryError):
                continue
            except OSError as exc:
                err_msg = f"{diff.rel_path}: {exc}"
                self.errors.append(err_msg)
                log_operation(
                    f"Sync pre-check error on {diff.rel_path}: {exc}",
                    [LogCategory.COPY_MOVE_LINK],
                    LogStatus.ERROR,
                )
                self.finished_sync.emit(False, err_msg, len(self.errors))
                return False
            source_is_dir = stat.S_ISDIR(source_st.st_mode)
            destination_is_dir = stat.S_ISDIR(destination_st.st_mode)
            if source_is_dir != destination_is_dir:
                message = tr("Type conflicts require explicit confirmation before synchronization.")
                self.errors.append(f"{diff.rel_path}: {message}")
                self.finished_sync.emit(False, message, len(self.errors))
                return False
        return True

    def _execute_diff(
        self, diff: SyncDiffItem, candidate_left_dirs: set[str], candidate_right_dirs: set[str]
    ) -> bool:
        """Apply one reviewed action. False stops the whole run (cancel or failed check)."""
        if diff.operation in (
            OP_COPY_RIGHT,
            OP_COPY_LEFT,
            OP_DELETE_RIGHT,
            OP_DELETE_LEFT,
            OP_DELETE_BOTH,
        ) and not self._verify_diff_snapshot(diff):
            return False

        if diff.operation == OP_COPY_RIGHT:
            return self._copy_diff(diff, "left", "right")
        if diff.operation == OP_COPY_LEFT:
            return self._copy_diff(diff, "right", "left")
        if diff.operation == OP_DELETE_RIGHT:
            return self._delete_diff_side(diff, "right", candidate_right_dirs)
        if diff.operation == OP_DELETE_LEFT:
            return self._delete_diff_side(diff, "left", candidate_left_dirs)
        if diff.operation == OP_DELETE_BOTH:
            return self._delete_diff_both(diff, candidate_left_dirs, candidate_right_dirs)
        return True

    def _confirm_overwrite(self, src: str, dst: str, src_size: int, src_mtime: float) -> str:
        """Ask the GUI about replacing ``dst``: returns ``"proceed"``, ``"skip"`` or ``"stop"``."""
        if self._skip_all:
            return "skip"
        event = threading.Event()
        resp = ["overwrite"]
        dst_st = os.lstat(dst)
        self.request_overwrite_confirm.emit(
            src, dst, src_size, src_mtime, dst_st.st_size, dst_st.st_mtime, event, resp
        )
        decision = self._await_overwrite_decision(event, resp)
        if decision is None:
            return "stop"
        if decision == "cancel":
            self._cancelled = True
            return "stop"
        if decision == "skip":
            return "skip"
        if decision == "skip_all":
            self._skip_all = True
            return "skip"
        if decision == "overwrite_all":
            self._overwrite_all = True
        return "proceed"

    def _copy_diff(self, diff: SyncDiffItem, source_side: str, destination_side: str) -> bool:
        """Copy ``diff`` from ``source_side`` (``"left"``/``"right"``) onto the other side."""
        src = getattr(diff, f"{source_side}_path")
        dst = getattr(diff, f"{destination_side}_path")
        if not os.path.lexists(src):
            return True
        if (
            self.confirm_overwrites
            and not diff.is_directory
            and os.path.lexists(dst)
            and not self._overwrite_all
        ):
            answer = self._confirm_overwrite(
                src,
                dst,
                getattr(diff, f"{source_side}_size"),
                getattr(diff, f"{source_side}_mtime"),
            )
            if answer == "stop":
                return False
            if answer == "skip":
                return True

        if not self._verify_diff_snapshot(diff):
            return False
        source_root, source_identity = self._expected_root(diff, source_side)
        destination_root, destination_identity = self._expected_root(diff, destination_side)
        copied = self._copy_item(
            src,
            dst,
            getattr(diff, f"{source_side}_is_dir", diff.is_directory),
            getattr(diff, f"{destination_side}_is_dir", diff.is_directory),
            validate_snapshots=diff.snapshot_captured,
            expected_source_snapshot=getattr(diff, f"{source_side}_snapshot"),
            expected_destination_snapshot=getattr(diff, f"{destination_side}_snapshot"),
            source_root=self.left_dir if source_side == "left" else self.right_dir,
            destination_root=self.left_dir if destination_side == "left" else self.right_dir,
            expected_source_root=source_root,
            expected_destination_root=destination_root,
            expected_source_identity=source_identity,
            expected_destination_identity=destination_identity,
        )
        if not copied:
            return False
        log_operation(f"Copy {src} -> {dst}", [LogCategory.COPY_MOVE_LINK], LogStatus.SUCCESS)
        self.success_count += 1
        return True

    def _delete_side_path(self, diff: SyncDiffItem, side: str, candidates: set[str]) -> bool:
        """Delete ``diff``'s path on ``side`` (the caller checked it exists); False stops the run."""
        path = getattr(diff, f"{side}_path")
        candidates.add(os.path.dirname(path))
        expected_root, expected_identity = self._expected_root(diff, side)
        return self._delete_item(
            path,
            diff.is_directory,
            self.left_dir if side == "left" else self.right_dir,
            expected_root,
            expected_identity,
            getattr(diff, f"{side}_snapshot") if diff.snapshot_captured else None,
        )

    @staticmethod
    def _delete_log_categories(diff: SyncDiffItem) -> list[LogCategory]:
        categories = [LogCategory.DELETE]
        if diff.is_directory:
            categories.append(LogCategory.DIRECTORY_OPERATIONS)
        return categories

    def _delete_diff_side(self, diff: SyncDiffItem, side: str, candidates: set[str]) -> bool:
        path = getattr(diff, f"{side}_path")
        if not os.path.lexists(path):
            return True
        if not self._delete_side_path(diff, side, candidates):
            return False
        action = "Remove directory" if diff.is_directory else "Delete file"
        log_operation(f"{action} {path}", self._delete_log_categories(diff), LogStatus.SUCCESS)
        self.success_count += 1
        return True

    def _delete_diff_both(
        self, diff: SyncDiffItem, candidate_left_dirs: set[str], candidate_right_dirs: set[str]
    ) -> bool:
        if os.path.lexists(diff.left_path) and not self._delete_side_path(diff, "left", candidate_left_dirs):
            return False
        if os.path.lexists(diff.right_path) and not self._delete_side_path(diff, "right", candidate_right_dirs):
            return False
        log_operation(
            f"Delete both {diff.left_path} & {diff.right_path}",
            self._delete_log_categories(diff),
            LogStatus.SUCCESS,
        )
        self.success_count += 1
        return True

    def _prune_after_sync(self, candidate_left_dirs: set[str], candidate_right_dirs: set[str]) -> None:
        """Bottom-up pruning of directories emptied by deletes (skipped after a cancel)."""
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

    def _emit_finished(self) -> None:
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
