"""
File operations: copy, move, delete, rename, mkdir, wipe.
Uses background threads and reports progress.
"""
from __future__ import annotations

import errno
import logging
import os
import posixpath
import re
import shutil
import stat
import time
import uuid
from dataclasses import replace
from typing import Any, Callable

logger = logging.getLogger(__name__)

from PySide6.QtCore import Signal, QThread, QMutex, QWaitCondition

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.config import Config
from atbcmder.core.copy_options import CopyOptions, ConflictMode, auto_rename_target, from_config, rename_answer_target
from atbcmder.core.operation_log import LogCategory, LogStatus, log_operation
from atbcmder.core.base_transfer_worker import BaseTransferWorker
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.base_network import parse_vfs_url


class FileOpResult:
    """Result of a file operation."""
    def __init__(self, success: bool, message: str = "", skipped: int = 0):
        self.success = success
        self.message = message
        self.skipped = skipped


def validate_rename_to(rename_to: str) -> None:
    """Validate that *rename_to* is empty or a single relative filename."""
    if rename_to and (
        not isinstance(rename_to, str)
        or rename_to in (".", "..")
        or "/" in rename_to
        or "\\" in rename_to
        or "\0" in rename_to
    ):
        raise ValueError("rename_to must be a single filename")


class CopyMoveWorker(BaseTransferWorker):
    """Background worker for copy/move operations."""

    progress = Signal(str, object, object)   # current_file, done, total (for compatibility, object avoids int32 overflow)
    progress_detailed = Signal(str, float, float, int, int, float, float)  # name, bytes_done, bytes_total, files_done, files_total, speed_bps, eta_seconds
    finished = Signal(bool, str)       # success, message
    conflict_detected = Signal(str, str)
    dir_conflict_detected = Signal(str, str)  # src_dir, dest_dir

    def __init__(
        self,
        sources: list[str],
        dest_dir: str,
        move: bool = False,
        overwrite: bool = False,
        options: CopyOptions | None = None,
        destinations: dict[str, str] | None = None,
        rename_to: str = "",
    ) -> None:
        super().__init__()
        validate_rename_to(rename_to)
        self._sources = sources
        self._dest_dir = dest_dir
        self._move = move
        self._overwrite = overwrite
        self._rename_to = rename_to
        self._destinations = dict(destinations) if destinations is not None else None
        self._link_stack: set[tuple[int, int]] = set()
        if self._destinations is not None:
            if move or set(sources) != set(self._destinations):
                raise ValueError("Explicit destinations require a complete copy plan")
            if any(os.path.dirname(os.path.abspath(p)) != os.path.abspath(dest_dir)
                   for p in self._destinations.values()):
                raise ValueError("Copy destinations must be children of the target directory")

        # Read buffer size from config (default 1MB for optimized NVMe throughput)
        self._buffer_size = Config().get("operations", "copy_buffer_size", default=1048576)

        # Advanced copy options from CopyDialog. When None, load from config defaults.
        # If legacy `overwrite=True` is passed without options, map it to
        # conflict_file=OVERWRITE for backward compatibility.
        # Also honor legacy `confirm_overwrite=False` config when no options given.
        self._options = options if options is not None else from_config()
        if self._destinations is not None:
            self._options = replace(self._options, conflict_file=ConflictMode.SKIP,
                                    conflict_dir=ConflictMode.SKIP, follow_links=False,
                                    exclude_empty_dirs=False)
        if overwrite and options is None:
            self._options.conflict_file = ConflictMode.OVERWRITE
        elif options is None:
            if not Config().get("operations", "confirm_overwrite", default=True):
                self._options.conflict_file = ConflictMode.OVERWRITE

        self._cancelled = False
        self._errors: list[str] = []
        self._files_copied = 0
        self._files_total = 0
        self._total_files = 0
        self._bytes_copied = 0
        self._bytes_total = 0
        self._total_bytes = 0
        self._start_time = time.time()
        self._total_paused_time = 0.0
        self._progress_interval: float = 0.1

        self._paused = False
        self._pause_mutex = QMutex()
        self._pause_cond = QWaitCondition()

        self._mutex = QMutex()
        self._wait_cond = QWaitCondition()
        self._resolution = None
        self._always_overwrite = self._options.conflict_file == ConflictMode.OVERWRITE
        self._always_skip = self._options.conflict_file == ConflictMode.SKIP

        # Directory conflict batch-resolution state
        self._dir_resolution: str | None = None
        self._dir_mutex = QMutex()
        self._dir_wait_cond = QWaitCondition()
        self._always_merge_dir = self._options.conflict_dir in (ConflictMode.MERGE, ConflictMode.OVERWRITE)
        self._always_skip_dir = self._options.conflict_dir == ConflictMode.SKIP
        self._copied_pairs: list[tuple[str, str]] = []
        # Items left untouched by a skip decision (file or directory conflict).
        self._skipped_count = 0


    @property
    def sources(self) -> list[str]:
        return self._sources

    @property
    def move(self) -> bool:
        return self._move

    @property
    def is_move(self) -> bool:
        return self._move

    def resolve_conflict(self, resolution: str) -> None:
        self._mutex.lock()
        try:
            self._resolution = resolution
            self._wait_cond.wakeAll()
        finally:
            self._mutex.unlock()

    def resolve_dir_conflict(self, resolution: str) -> None:
        """Called from the UI thread to resolve a directory conflict.

        Valid resolutions: 'merge', 'skip', 'merge_all', 'skip_all', 'cancel'.
        """
        self._dir_mutex.lock()
        try:
            self._dir_resolution = resolution
            self._dir_wait_cond.wakeAll()
        finally:
            self._dir_mutex.unlock()

    @staticmethod
    def _is_same_or_descendant(parent: str, candidate: str) -> bool:
        """True if *candidate* is the same entry as *parent* or nested inside it.

        Combines an ancestor ``os.path.samefile`` walk (case-insensitive-FS safe on
        macOS APFS when ancestor components differ in casing) with a ``normcase``
        ``realpath`` prefix check.
        """
        try:
            parent_exists = os.path.exists(parent)
            cand_exists = os.path.exists(candidate)
            if parent_exists and cand_exists:
                try:
                    if os.path.samefile(parent, candidate):
                        return True
                except OSError:  # identity check is unanswerable; fall through to the normal path
                    pass
            if parent_exists:
                cur = os.path.realpath(candidate)
                while True:
                    try:
                        if os.path.exists(cur) and os.path.samefile(parent, cur):
                            return True
                    except OSError:  # identity check is unanswerable; fall through to the normal path
                        pass
                    nxt = os.path.dirname(cur)
                    if nxt == cur:
                        break
                    cur = nxt
        except OSError:  # identity check is unanswerable; fall through to the normal path
            pass
        p_norm = os.path.normcase(os.path.realpath(parent))
        c_norm = os.path.normcase(os.path.realpath(candidate))
        return c_norm == p_norm or c_norm.startswith(p_norm + os.sep)

    @staticmethod
    def _paths_overlap(src: str, dest: str) -> bool:
        """True if src and dest are the same entry, or either contains the other."""
        return (
            CopyMoveWorker._is_same_or_descendant(src, dest)
            or CopyMoveWorker._is_same_or_descendant(dest, src)
        )

    def _handle_dir_conflict(self, src: str, dest: str) -> tuple[bool, bool]:
        """Handle a directory-already-exists conflict.

        Returns:
            (should_proceed, should_overwrite_dest)
            should_proceed=False means skip the entire directory tree.
            should_overwrite_dest=True means delete dest before recreating
            (dangerous — only for ConflictMode.OVERWRITE).
        """
        if not os.path.exists(dest):
            return True, False

        if self._always_merge_dir:
            return True, False
        if self._always_skip_dir:
            return False, False

        conflict_dir = self._options.conflict_dir
        if conflict_dir == ConflictMode.MERGE:
            return True, False
        elif conflict_dir == ConflictMode.SKIP:
            return False, False
        elif conflict_dir == ConflictMode.OVERWRITE:
            # Never delete a destination that is, contains, or lies inside the source.
            if self._paths_overlap(src, dest):
                self._errors.append(
                    safe_tr("Cannot overwrite directory '%s': it overlaps the source '%s'", dest, src)
                )
                return False, False
            # Delete the entire destination directory before copying.
            try:
                shutil.rmtree(dest)
            except OSError as exc:
                self._errors.append(safe_tr("Cannot remove directory '%s': %s", dest, exc))
                return False, False
            return True, False

        # ConflictMode.ASK → emit dir_conflict_detected and wait
        self._dir_mutex.lock()
        self._dir_resolution = None
        self._dir_mutex.unlock()

        self.dir_conflict_detected.emit(src, dest)

        self._dir_mutex.lock()
        try:
            while self._dir_resolution is None and not self._cancelled:
                self._dir_wait_cond.wait(self._dir_mutex, 30000)
        finally:
            self._dir_mutex.unlock()

        if self._cancelled or self._dir_resolution == "cancel":
            self._cancelled = True
            return False, False

        res = self._dir_resolution
        if res == "merge_all":
            self._always_merge_dir = True
            return True, False
        elif res == "merge":
            return True, False
        elif res == "skip_all":
            self._always_skip_dir = True
            return False, False
        elif res == "skip":
            return False, False

        # Fallback: merge
        return True, False

    def _handle_conflict(self, src: str, dest: str) -> tuple[bool, str]:
        """Check for conflict at destination and resolve according to options and UI.

        Returns:
            (should_proceed, resolved_dest)
        """
        if not (os.path.exists(dest) or os.path.islink(dest)):
            return True, dest

        # Check if source and destination are the exact same file
        try:
            if os.path.exists(src) and os.path.exists(dest) and os.path.samefile(src, dest):
                if not self._move:
                    if self._options.conflict_file == ConflictMode.RENAME_COPIED:
                        dest = auto_rename_target(dest)
                        return True, dest
                    else:
                        self._errors.append(safe_tr("Cannot copy file '%s' onto itself", src))
                        return False, dest
                else:
                    return False, dest
        except OSError:  # identity check is unanswerable; fall through to the normal path
            pass

        if self._always_overwrite:
            return True, dest
        if self._always_skip:
            return False, dest

        conflict_file = self._options.conflict_file
        if conflict_file == ConflictMode.OVERWRITE:
            return True, dest
        elif conflict_file == ConflictMode.SKIP:
            return False, dest
        elif conflict_file == ConflictMode.OVERWRITE_OLDER:
            try:
                src_mtime = os.path.getmtime(src)
                dest_mtime = os.path.getmtime(dest)
                if src_mtime > dest_mtime:
                    return True, dest
                return False, dest
            except OSError:  # an unreadable timestamp counts as unknown
                return True, dest
        elif conflict_file == ConflictMode.RENAME_COPIED:
            dest = auto_rename_target(dest)
            return True, dest
        elif conflict_file == ConflictMode.AUTO_RENAME_TARGET:
            try:
                os.rename(dest, auto_rename_target(dest))
            except OSError as exc:
                self._errors.append(safe_tr("Cannot rename existing target '%s': %s", dest, exc))
                return False, dest
            return True, dest

        # ConflictMode.ASK -> Emit conflict_detected and wait for UI resolution
        self._mutex.lock()
        self._resolution = None
        self._mutex.unlock()

        self.conflict_detected.emit(src, dest)

        self._mutex.lock()
        try:
            while self._resolution is None and not self._cancelled:
                self._wait_cond.wait(self._mutex, 30000)
        finally:
            self._mutex.unlock()

        if self._cancelled or self._resolution == "cancel":
            self._cancelled = True
            return False, dest

        res = self._resolution
        if res == "overwrite_all":
            self._always_overwrite = True
            return True, dest
        elif res == "overwrite":
            return True, dest
        elif res == "skip_all":
            self._always_skip = True
            return False, dest
        elif res == "skip":
            return False, dest
        elif res == "rename_copied":
            dest = auto_rename_target(dest)
            return True, dest
        elif res == "auto_rename":
            # Double Commander's "Auto-rename target": move the existing file aside.
            try:
                os.rename(dest, auto_rename_target(dest))
            except OSError as exc:
                self._errors.append(safe_tr("Cannot rename existing target '%s': %s", dest, exc))
                return False, dest
            return True, dest
        elif isinstance(res, str) and res.startswith("rename:"):
            # The dialog sends a bare file name; it belongs in the target's folder.
            return True, rename_answer_target(dest, res)

        return False, dest

    def cancel(self) -> None:
        self._cancelled = True
        self._mutex.lock()
        try:
            self._wait_cond.wakeAll()
        finally:
            self._mutex.unlock()
        # Also wake a worker blocked on a directory-conflict prompt.
        self._dir_mutex.lock()
        try:
            self._dir_wait_cond.wakeAll()
        finally:
            self._dir_mutex.unlock()
        self.resume()

    def pause(self) -> None:
        self._pause_mutex.lock()
        try:
            self._paused = True
        finally:
            self._pause_mutex.unlock()

    def resume(self) -> None:
        self._pause_mutex.lock()
        try:
            self._paused = False
            self._pause_cond.wakeAll()
        finally:
            self._pause_mutex.unlock()

    def _check_pause_and_cancel(self) -> bool:
        """Returns True if cancelled, otherwise handles pause and returns False."""
        if self._cancelled:
            return True
        self._pause_mutex.lock()
        try:
            if self._paused and not self._cancelled:
                pause_start = time.time()
                while self._paused and not self._cancelled:
                    self._pause_cond.wait(self._pause_mutex)
                pause_end = time.time()
                self._total_paused_time += (pause_end - pause_start)
        finally:
            self._pause_mutex.unlock()
        return self._cancelled

    def _scan_sources(self, sources: list[str]) -> tuple[int, int]:
        total_files = 0
        total_bytes = 0
        for src in sources:
            if os.path.islink(src):
                total_files += 1
                try:
                    total_bytes += os.lstat(src).st_size
                except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                    pass
            elif os.path.isdir(src):
                for root, _dirs, files in os.walk(src):
                    for file in files:
                        filepath = os.path.join(root, file)
                        if os.path.islink(filepath):
                            total_files += 1
                            try:
                                total_bytes += os.lstat(filepath).st_size
                            except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                                pass
                        else:
                            total_files += 1
                            try:
                                total_bytes += os.path.getsize(filepath)
                            except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                                pass
            else:
                total_files += 1
                try:
                    total_bytes += os.path.getsize(src)
                except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                    pass
        return total_files, total_bytes

    def _emit_detailed_progress(self, current_file: str) -> None:
        if self._cancelled:
            return
        current_time = time.time()
        elapsed = current_time - self._start_time - self._total_paused_time
        if elapsed > 0.001:
            speed = self._bytes_copied / elapsed
            remaining_bytes = max(0, self._total_bytes - self._bytes_copied)
            eta = remaining_bytes / speed if speed > 0 else 0
        else:
            speed = 0.0
            eta = 0.0

        name = os.path.basename(current_file)
        self.progress_detailed.emit(
            name,
            self._bytes_copied,
            self._total_bytes,
            self._files_copied,
            self._total_files,
            speed,
            eta
        )
        if self._total_files > 0:
            self.progress.emit(name, self._files_copied, self._total_files)

    def _report_attr_error(self, message: str) -> None:
        """Report attribute/property failure unless conflict_attr is set to SKIP_ATTR."""
        if self._options.conflict_attr == ConflictMode.ASK:
            self._errors.append(message)

    def _copy_file_chunked(self, src: str, dest: str, verify: bool = False) -> bool:
        """Copy *src* to *dest*; return True only if *dest* now holds the copy.

        With *verify*, the written data is checksummed before it replaces an
        existing destination, so a failed verification leaves *dest* untouched.
        """
        # Prevent truncating if src and dest are the same file
        try:
            if os.path.exists(dest) and os.path.samefile(src, dest):
                self._errors.append(safe_tr("Cannot copy file '%s' onto itself", src))
                return False
        except OSError:  # identity check is unanswerable; fall through to the normal path
            pass

        # Opening a FIFO blocks until a writer appears and device nodes may never
        # end: only regular files are copied, special files are reported and skipped.
        try:
            if not stat.S_ISREG(os.stat(src).st_mode):
                self._errors.append(safe_tr("Skipped special file '%s': not a regular file", src))
                return False
        except OSError as exc:
            self._errors.append(safe_tr("Failed to copy '%s': %s", src, exc))
            return False

        os.makedirs(os.path.dirname(dest), exist_ok=True)
        bytes_this_file = 0

        # Pre-allocate space if requested (reduces fragmentation on modern FS).
        reserve_space = self._options.reserve_space
        # Overwrites go to a sibling temp file and replace the destination only
        # after the whole copy succeeded, so a failure never destroys the original.
        exclusive = self._destinations is not None
        write_path = dest
        if not exclusive and os.path.lexists(dest):
            write_path = os.path.join(
                os.path.dirname(dest) or ".",
                f".{os.path.basename(dest)}.{uuid.uuid4().hex[:8]}.atbtmp",
            )
        replacing = write_path != dest
        try:
            with open(src, "rb") as fsrc:
                with open(write_path, "xb" if (exclusive or replacing) else "wb") as fdst:
                    # Reserve space via ftruncate before writing (best-effort).
                    if reserve_space:
                        try:
                            src_size = os.fstat(fsrc.fileno()).st_size
                            if src_size > 0:
                                fdst.truncate(src_size)
                        except OSError:  # preallocation is best-effort; the copy itself still runs
                            pass
                    last_emit = 0.0
                    emitted_last = False
                    while True:
                        if self._check_pause_and_cancel():
                            fdst.close()
                            try:
                                os.unlink(write_path)
                            except OSError:  # best-effort cleanup; the operation's own result is already reported
                                pass
                            self._bytes_copied -= bytes_this_file
                            return False

                        chunk = fsrc.read(self._buffer_size)
                        if not chunk:
                            break
                        fdst.write(chunk)

                        self._bytes_copied += len(chunk)
                        bytes_this_file += len(chunk)
                        now = time.monotonic()
                        if self._progress_interval <= 0 or now - last_emit >= self._progress_interval:
                            self._emit_detailed_progress(src)
                            last_emit = now
                            emitted_last = True
                        else:
                            emitted_last = False
                    if bytes_this_file > 0 and not emitted_last and not self._cancelled:
                        self._emit_detailed_progress(src)
            if verify:
                ok, msg = self._verify_pairs([(src, write_path)])
                if not ok:
                    self._bytes_copied -= bytes_this_file
                    try:
                        os.unlink(write_path)
                    except OSError:  # best-effort cleanup; the operation's own result is already reported
                        pass
                    if msg != "Cancelled":
                        self._errors.append(msg)
                    return False
            if replacing:
                try:
                    shutil.copystat(dest, write_path)  # keep existing mode where possible
                except OSError:  # metadata/preallocation is best-effort; the data itself was written
                    pass
                os.replace(write_path, dest)
        except BaseException:
            self._bytes_copied -= bytes_this_file
            if not exclusive or replacing:
                try:
                    os.unlink(write_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass
            raise

        # Preserve POSIX metadata (mode, times, flags) via copystat — but only
        # when copy_date_time is True. If False, we still copy mode but reset times.
        try:
            shutil.copystat(src, dest)
        except OSError as exc:
            self._report_attr_error(safe_tr("Failed to set properties for '%s': %s", dest, exc))
        if not self._options.copy_date_time:
            try:
                now = time.time()
                os.utime(dest, (now, now))
            except OSError as exc:
                self._report_attr_error(safe_tr("Failed to set time for '%s': %s", dest, exc))

        # Copy macOS extended attributes (Finder tags, comments, quarantine, etc.)
        if self._options.copy_attributes:
            try:
                from atbcmder.platform.macos_xattr import copy_xattrs
                copy_xattrs(src, dest)
            except Exception as exc:
                self._report_attr_error(safe_tr("Failed to copy attributes for '%s': %s", dest, exc))

        # Copy ownership (UID/GID) — usually requires root; silently skip on failure if skip mode.
        if self._options.copy_ownership:
            try:
                st = os.stat(src)
                os.chown(dest, st.st_uid, st.st_gid)
            except (OSError, PermissionError) as exc:
                self._report_attr_error(safe_tr("Failed to copy ownership for '%s': %s", dest, exc))

        # Drop readonly flag on the destination if requested.
        if self._options.drop_readonly:
            try:
                mode = os.stat(dest).st_mode
                os.chmod(dest, mode | stat.S_IWUSR)
            except OSError as exc:
                self._report_attr_error(safe_tr("Failed to drop readonly flag for '%s': %s", dest, exc))
        return True

    def _remove_moved_source_dir(self, src: str) -> None:
        """Remove a source directory whose children were all moved.

        A directory that is still non-empty keeps children that were skipped or
        failed (each already reported), so it is left in place silently. Any other
        failure means the move left the source behind and is reported.
        """
        try:
            os.rmdir(src)
        except OSError as exc:
            if exc.errno in (errno.ENOTEMPTY, errno.EEXIST):
                return
            self._errors.append(safe_tr("Cannot remove directory '%s': %s", src, exc))

    def _copy_or_move_recursive(self, src: str, dest: str, is_move: bool) -> None:
        if self._check_pause_and_cancel():
            return

        if self._destinations is not None and os.path.lexists(dest):
            self._errors.append(tr("That name is already in use. Choose another name.") + " " + dest)
            return

        # follow_links: True = copy the real target file/dir; False/None = preserve link.
        follow = self._options.follow_links is True

        if os.path.islink(src) and not follow:
            # Preserve the symlink itself.
            try:
                link_target = os.readlink(src)
                if self._options.correct_links and not os.path.isabs(link_target):
                    abs_target = os.path.normpath(os.path.join(os.path.dirname(src), link_target))
                    link_target = os.path.relpath(abs_target, os.path.dirname(dest))
                if self._destinations is None and (os.path.exists(dest) or os.path.islink(dest)):
                    should_copy, dest = self._handle_conflict(src, dest)
                    if not should_copy:
                        self._skipped_count += 1
                        return
                    # Overwrite never deletes a real directory to make room for a link;
                    # rename/auto-rename resolutions free the name instead.
                    if os.path.isdir(dest) and not os.path.islink(dest):
                        self._errors.append(
                            safe_tr("Cannot replace directory '%s' with a symbolic link", dest)
                        )
                        return
                    if os.path.lexists(dest):
                        os.unlink(dest)
                os.symlink(link_target, dest)
                if not self._cancelled:
                    self._files_copied += 1
                    try:
                        self._bytes_copied += os.lstat(src).st_size
                    except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                        pass
                    self._emit_detailed_progress(src)
                    if is_move:
                        os.unlink(src)
            except Exception as exc:
                self._errors.append(safe_tr("Failed to process symlink '%s': %s", src, exc))

        elif os.path.islink(src) and follow:
            # Follow the link: copy the real target file/dir content.
            real_src = os.path.realpath(src)
            if os.path.isdir(real_src):
                try:
                    st = os.stat(real_src)
                    key = (st.st_dev, st.st_ino)
                except OSError as exc:
                    self._errors.append(safe_tr("Cannot read directory '%s': %s", src, exc))
                    return
                if key in self._link_stack:
                    self._errors.append(safe_tr("Symbolic link cycle detected, skipping '%s'", src))
                    return
                self._link_stack.add(key)
                try:
                    # Copy only: moving a link must never move/delete its target.
                    errs = len(self._errors)
                    skipped = self._skipped_count
                    self._copy_or_move_recursive(real_src, dest, False)
                finally:
                    self._link_stack.discard(key)
                # Keep the link unless every item behind it was really copied.
                if (is_move and not self._cancelled and len(self._errors) == errs
                        and self._skipped_count == skipped):
                    try:
                        os.unlink(src)
                    except OSError as exc:
                        self._errors.append(safe_tr("Failed to remove source file '%s': %s", src, exc))
            else:
                if os.path.isdir(dest) and not os.path.islink(dest):
                    self._errors.append(
                        safe_tr("Cannot overwrite directory '%s' with non-directory '%s'", dest, src)
                    )
                    return
                try:
                    if self._destinations is None:
                        should_copy, dest = self._handle_conflict(src, dest)
                        if not should_copy:
                            self._skipped_count += 1
                            return
                    written = self._copy_file_chunked(
                        real_src, dest, verify=is_move and self._options.verify
                    )
                    if written and not self._cancelled:
                        if not is_move and self._options.verify:
                            self._copied_pairs.append((real_src, dest))
                        self._files_copied += 1
                        self._emit_detailed_progress(real_src)
                        if is_move:
                            try:
                                os.unlink(src)
                            except OSError as exc:
                                self._errors.append(
                                    safe_tr("Failed to remove source file '%s': %s", src, exc)
                                )
                except Exception as exc:
                    self._errors.append(safe_tr("Failed to copy '%s': %s", src, exc))

        elif os.path.isdir(src):
            if os.path.lexists(dest) and not os.path.isdir(dest):
                self._errors.append(
                    safe_tr("Cannot overwrite non-directory '%s' with directory '%s'", dest, src)
                )
                return

            # Guard against copying a directory into itself or a subdirectory of itself
            if self._is_same_or_descendant(src, dest):
                self._errors.append(safe_tr("Cannot copy directory '%s' into itself or a subdirectory of itself", src))
                return

            # Resolve directory conflict if dest already exists
            if self._destinations is None and os.path.exists(dest) and os.path.isdir(dest):
                should_proceed, _ = self._handle_dir_conflict(src, dest)
                if not should_proceed:
                    self._skipped_count += 1
                    return

            try:
                entries = list(os.scandir(src))
                st = os.stat(src)
            except OSError as exc:
                self._errors.append(safe_tr("Cannot read directory '%s': %s", src, exc))
                return

            if self._options.exclude_empty_dirs:
                # Lazy creation: only create dest dir if the source directory
                # contains at least one file (directly or recursively).  We
                # check the immediate entries here; the recursive call will
                # handle subdirectories the same way.
                # More precisely: skip iff there are NO entries at all
                if not entries:
                    # Truly empty directory — skip it
                    if is_move and not self._cancelled:
                        self._remove_moved_source_dir(src)
                    return
                # Has entries: create dest now so children can be placed inside
                try:
                    os.makedirs(dest, exist_ok=self._destinations is None)
                except OSError as exc:
                    self._errors.append(safe_tr("Cannot create directory '%s': %s", dest, exc))
                    return
            else:
                # Always create the destination directory
                try:
                    os.makedirs(dest, exist_ok=self._destinations is None)
                except OSError as exc:
                    self._errors.append(safe_tr("Cannot create directory '%s': %s", dest, exc))
                    return

            # Register this directory so a followed link back to it is seen as a cycle.
            dir_key = (st.st_dev, st.st_ino)
            added_key = dir_key not in self._link_stack
            self._link_stack.add(dir_key)
            try:
                for entry in entries:
                    if self._check_pause_and_cancel():
                        return
                    child_dest = os.path.join(dest, entry.name)
                    try:
                        self._copy_or_move_recursive(entry.path, child_dest, is_move)
                    except Exception as exc:
                        self._errors.append(safe_tr("Failed to process '%s': %s", entry.path, exc))
            finally:
                if added_key:
                    self._link_stack.discard(dir_key)

            if is_move and not self._cancelled:
                self._remove_moved_source_dir(src)

        else:
            if os.path.isdir(dest) and not os.path.islink(dest):
                self._errors.append(
                    safe_tr("Cannot overwrite directory '%s' with non-directory '%s'", dest, src)
                )
                return
            if self._destinations is None:
                should_copy, resolved_dest = self._handle_conflict(src, dest)
                if not should_copy:
                    self._skipped_count += 1
                    return
            else:
                # Explicit copy plans never skip or overwrite a raced target;
                # exclusive creation below reports the collision as an error.
                resolved_dest = dest
            if is_move:
                try:
                    os.makedirs(os.path.dirname(resolved_dest), exist_ok=True)
                    os.rename(src, resolved_dest)
                    if not self._cancelled:
                        self._files_copied += 1
                        try:
                            self._bytes_copied += os.path.getsize(resolved_dest)
                        except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                            pass
                        self._emit_detailed_progress(src)
                    return
                except OSError:
                    pass  # Cross-device move or Windows existing file, fall back to chunked copy + unlink
            try:
                written = self._copy_file_chunked(
                    src, resolved_dest, verify=is_move and self._options.verify
                )
                if written and not self._cancelled:
                    if not is_move and self._options.verify:
                        self._copied_pairs.append((src, resolved_dest))
                    self._files_copied += 1
                    self._emit_detailed_progress(src)
                    if is_move:
                        try:
                            os.unlink(src)
                        except PermissionError:
                            try:
                                os.chmod(src, stat.S_IWUSR | stat.S_IRUSR)
                                os.unlink(src)
                            except OSError as exc:
                                self._errors.append(safe_tr("Failed to remove source file '%s': %s", src, exc))
                        except OSError as exc:
                            self._errors.append(safe_tr("Failed to remove source file '%s': %s", src, exc))
            except Exception as exc:
                self._errors.append(safe_tr("Failed to copy '%s': %s", src, exc))

    def _collect_verify_pairs(self, sources: list[str], dest_dir: str) -> list[tuple[str, str]]:
        """Collect (src, dest) pairs for regular files that were copied.

        Pairs whose source no longer exists (i.e. it was moved/removed after the
        transfer) are skipped: they cannot be re-hashed, and reporting them as
        "unreadable source" would turn every successful verified Move into a failure.
        """
        pairs: list[tuple[str, str]] = []
        for src in sources:
            name = os.path.basename(src)
            dest = os.path.join(dest_dir, name)
            if os.path.isdir(src) and not os.path.islink(src):
                for root, _dirs, files in os.walk(src):
                    rel = os.path.relpath(root, src)
                    dest_root = os.path.join(dest, rel) if rel != "." else dest
                    for f in files:
                        src_f = os.path.join(root, f)
                        dest_f = os.path.join(dest_root, f)
                        if not os.path.islink(src_f) and os.path.exists(dest_f) and not os.path.islink(dest_f):
                            pairs.append((src_f, dest_f))
            elif not os.path.islink(src) and os.path.exists(src) and os.path.exists(dest) and not os.path.islink(dest):
                pairs.append((src, dest))
        return pairs

    def _verify_pairs(self, pairs: list[tuple[str, str]]) -> tuple[bool, str]:
        """Verify copied files by checksum. Returns (success, message)."""
        from atbcmder.core.verify_worker import ALLOWED_VERIFY_ALGORITHMS, hash_file

        algo = (
            self._options.verify_algorithm.strip().lower()
            if isinstance(self._options.verify_algorithm, str)
            else ""
        )
        if algo not in ALLOWED_VERIFY_ALGORITHMS:
            return False, f"Unsupported verification algorithm: {self._options.verify_algorithm}"

        chunk_size = 1048576  # 1 MB I/O buffer for high verification throughput
        mismatches: list[str] = []

        for _i, (src, dest) in enumerate(pairs):
            if self._cancelled:
                return False, "Cancelled"
            label = os.path.basename(src)

            src_hash = hash_file(src, algo, is_cancelled=lambda: self._cancelled, chunk_size=chunk_size)
            if self._cancelled:
                return False, "Cancelled"
            dest_hash = hash_file(dest, algo, is_cancelled=lambda: self._cancelled, chunk_size=chunk_size)
            if self._cancelled:
                return False, "Cancelled"
            if src_hash is None:
                mismatches.append(f"{label} ({tr('unreadable source')})")
            elif dest_hash is None:
                mismatches.append(f"{label} ({tr('unreadable destination')})")
            elif src_hash != dest_hash:
                mismatches.append(label)

        if mismatches:
            msg = tr("Verify failed: ") + ", ".join(mismatches[:20])
            if len(mismatches) > 20:
                msg += " " + (safe_tr("... and %d more", len(mismatches) - 20))
            return False, msg
        return True, safe_tr("Verified %d file pair(s)", len(pairs))

    def run(self) -> None:
        finished_emitted = False
        try:
            # _paused is not reset: a pause requested before start must hold.
            self._bytes_copied = 0
            self._files_copied = 0
            self._total_paused_time = 0.0
            self._start_time = time.time()

            self._total_files, self._total_bytes = self._scan_sources(self._sources)
            errors: list[str] = []

            # Check free space before starting (if enabled).
            if self._options.check_free_space and self._total_bytes > 0:
                is_same_fs_move = False
                if self._move and self._sources:
                    try:
                        src_stat = os.stat(self._sources[0])
                        dest_stat = os.stat(self._dest_dir)
                        if src_stat.st_dev == dest_stat.st_dev:
                            is_same_fs_move = True
                    except OSError:  # unknown device: treat as a cross-filesystem move (copy then delete)
                        pass

                if not is_same_fs_move:
                    try:
                        disk = shutil.disk_usage(self._dest_dir)
                        if disk.free < self._total_bytes:
                            finished_emitted = True
                            self.finished.emit(
                                False,
                                safe_tr("Insufficient space: need %d bytes, have %d bytes", self._total_bytes, disk.free),
                            )
                            return
                    except OSError:
                        pass  # Can't check (e.g. VFS path) — proceed without check.

            # Conflict mode from options.
            self._always_overwrite = self._options.conflict_file == ConflictMode.OVERWRITE
            self._always_skip = self._options.conflict_file == ConflictMode.SKIP

            for src in self._sources:
                if self._check_pause_and_cancel():
                    finished_emitted = True
                    self.finished.emit(False, "Cancelled")
                    return

                clean_src = src.rstrip(os.sep)
                if self._destinations is not None:
                    dest = self._destinations[src]
                    name = os.path.basename(dest.rstrip(os.sep)) or dest
                else:
                    name = (
                        self._rename_to
                        if (self._rename_to and len(self._sources) == 1)
                        else (os.path.basename(clean_src) or clean_src)
                    )
                    dest = os.path.join(self._dest_dir, name)

                errs_before = len(self._errors)
                try:
                    # A symlink is handled by _copy_or_move_recursive (kept or followed
                    # there); its target must not feed the self-copy check or fast rename.
                    if os.path.isdir(src) and not os.path.islink(src):
                        if self._is_same_or_descendant(src, dest):
                            self._errors.append(safe_tr("Cannot copy directory '%s' into itself or a subdirectory of itself", src))
                            continue

                        # Fast path for directory move when destination does not exist
                        if self._move and not os.path.lexists(dest):
                            try:
                                os.makedirs(os.path.dirname(dest), exist_ok=True)
                                moved_files, moved_bytes = self._scan_sources([src])
                                os.rename(src, dest)
                                if not self._cancelled:
                                    self._files_copied += moved_files
                                    self._bytes_copied += moved_bytes
                                    self._emit_detailed_progress(src)
                                continue
                            except OSError:
                                pass  # Cross-device move, fall back to recursive copy + delete

                        self._copy_or_move_recursive(src, dest, is_move=self._move)
                    else:
                        self._copy_or_move_recursive(src, dest, is_move=self._move)

                    if not self._cancelled:
                        action = "Move file" if self._move else "Copy file"
                        if len(self._errors) == errs_before:
                            log_operation(
                                f"{action} {src} -> {dest}",
                                [LogCategory.COPY_MOVE_LINK],
                                LogStatus.SUCCESS,
                            )
                        else:
                            log_operation(
                                f"{action} {src} -> {dest}: {self._errors[-1]}",
                                [LogCategory.COPY_MOVE_LINK],
                                LogStatus.ERROR,
                            )

                except Exception as e:
                    errors.append(f"{name}: {e}")
                    action = "Move file" if self._move else "Copy file"
                    log_operation(
                        f"{action} {src} -> {dest}: {e}",
                        [LogCategory.COPY_MOVE_LINK],
                        LogStatus.ERROR,
                    )

            if self._errors:
                errors.extend(self._errors)

            if self._cancelled:
                finished_emitted = True
                self.finished.emit(False, "Cancelled")
                return

            # Post-copy verification phase (only verifies files actually written in this run).
            if self._options.verify and not errors:
                pairs = list(self._copied_pairs)
                if pairs:
                    ok, msg = self._verify_pairs(pairs)
                    if not ok:
                        finished_emitted = True
                        self.finished.emit(
                            False,
                            "Cancelled" if (self._cancelled or msg == "Cancelled") else msg,
                        )
                        return

            finished_emitted = True
            if errors:
                msg = "\n".join(errors[:10])
                if len(errors) > 10:
                    msg += "\n" + safe_tr("... and %d more errors", len(errors) - 10)
                self.finished.emit(False, msg)
            else:
                op = tr("Moved") if self._move else tr("Copied")
                self.finished.emit(True, safe_tr("%s %d item(s)", op, self._files_copied))
        except Exception as exc:
            logger.error("CopyMoveWorker outer exception: %s", exc, exc_info=True)
            if not finished_emitted:
                self.finished.emit(False, str(exc))


class TrashUnavailableError(OSError):
    """Raised when no trash backend is available for a delete-to-trash request."""


# errno values meaning "this volume cannot hold a trash" (e.g. SMB shares,
# or a ~/.Trash rename that would cross volumes).
_NO_TRASH_ERRNOS = frozenset(
    code
    for code in (
        getattr(errno, "ENOTSUP", None),
        getattr(errno, "EOPNOTSUPP", None),
        getattr(errno, "EXDEV", None),
        getattr(errno, "ENOSYS", None),
    )
    if code is not None
)

# Narrow phrases from macOS failure reasons ("The volume doesn't have a Trash.",
# "该宗卷没有废纸篓。").  Matched only after path-derived text is removed.
_NO_TRASH_PHRASES = (
    "no trash",
    "doesn't have a trash",
    "does not have a trash",
    "doesn't support",
    "does not support",
    "not supported",
    "isn't supported",
    "没有废纸篓",
    "没有回收站",
    "不支持",
)

# Quoted names inside messages.  A straight or curly single quote only opens a
# quote when it is not inside a word, so "doesn't" is left intact.
_QUOTED_RE = re.compile(r"""“[^”]*”|"[^"]*"|「[^」]*」|(?<!\w)‘[^’]*’|(?<!\w)'[^']*'(?!\w)""")


def _message_says_no_trash(message: str, path: str = "") -> bool:
    """Return True if an errno-less error *message* says the volume has no trash."""
    text = message
    basename = os.path.basename(path.rstrip(os.sep)) if path else ""
    for fragment in (path, basename):
        if fragment:
            text = text.replace(fragment, " ")
    text = _QUOTED_RE.sub(" ", text).replace("’", "'")
    return any(phrase in text.lower() for phrase in _NO_TRASH_PHRASES)


def _remove_junction(path: str) -> None:
    """Remove a Windows NTFS junction itself without traversing its target."""
    try:
        os.rmdir(path)
    except PermissionError:
        os.chmod(path, stat.S_IWRITE)
        os.rmdir(path)
    except NotADirectoryError:
        os.unlink(path)


def remove_tree_cancellable(path: str, cancelled: Callable[[], bool]) -> None:
    """Permanently remove the directory tree at *path*, checking *cancelled* per entry.

    Never follows symlinks or Windows junctions: files, symlinks (including
    symlinks to directories) and junctions are removed as entries, real
    directories are removed once empty, and *path* itself goes last.
    ``cancelled()`` is checked before every removal; when it returns True an
    ``InterruptedError`` is raised and every entry not yet removed is left
    intact.  The first OS error propagates, as with ``shutil.rmtree``.
    Iterative, so arbitrarily deep trees cannot exhaust the recursion limit.
    """
    def _check() -> None:
        if cancelled():
            raise InterruptedError("Cancelled")

    if os.path.islink(path):
        _check()
        os.unlink(path)
        return
    if os.path.isjunction(path):
        _check()
        _remove_junction(path)
        return

    stack: list[tuple[str, bool]] = [(path, False)]
    while stack:
        current, emptied = stack.pop()
        if emptied:
            _check()
            os.rmdir(current)
            continue
        if os.path.islink(current):
            _check()
            os.unlink(current)
            continue
        if os.path.isjunction(current):
            _check()
            _remove_junction(current)
            continue
        stack.append((current, True))
        with os.scandir(current) as it:
            entries = list(it)
        for entry in entries:
            if os.path.isjunction(entry.path):
                _check()
                _remove_junction(entry.path)  # removes the junction only, not its target
            elif entry.is_dir(follow_symlinks=False):
                stack.append((entry.path, False))
            else:
                _check()
                os.unlink(entry.path)


class DeleteWorker(QThread):
    """Background worker for delete operations."""

    progress = Signal(str, int, int)
    finished = Signal(bool, str)
    # Emitted when trash is unavailable for a path (e.g. Samba/network volumes).
    # Args: path (str), error_message (str)
    trash_unavailable = Signal(str, str)

    def __init__(self, paths: list[str], use_trash: bool = True) -> None:
        super().__init__()
        self._paths = paths
        self._use_trash = use_trash
        self._cancelled = False

        # Mutex / wait-condition for cross-thread "no trash" resolution.
        self._no_trash_mutex = QMutex()
        self._no_trash_cond = QWaitCondition()
        self._no_trash_resolution: str | None = None  # "delete" or "skip"
        self._no_trash_apply_all = False
        self._no_trash_all_resolution: str | None = None

    def cancel(self) -> None:
        self._cancelled = True
        # Wake the worker in case it's waiting for a no-trash resolution.
        self._no_trash_mutex.lock()
        try:
            self._no_trash_resolution = "skip"
            self._no_trash_cond.wakeAll()
        finally:
            self._no_trash_mutex.unlock()

    def resolve_no_trash(self, resolution: str, apply_to_all: bool = False) -> None:
        """Called from the UI thread to resolve a trash-unavailable prompt.

        Args:
            resolution: ``"delete"`` to permanently delete, ``"skip"`` to skip.
            apply_to_all: If True, apply resolution to all remaining items without prompting.
        """
        self._no_trash_mutex.lock()
        try:
            self._no_trash_resolution = resolution
            if apply_to_all:
                self._no_trash_apply_all = True
                self._no_trash_all_resolution = resolution
            self._no_trash_cond.wakeAll()
        finally:
            self._no_trash_mutex.unlock()

    def _wait_for_no_trash_resolution(self) -> str:
        """Block until the UI provides a resolution (delete / skip)."""
        self._no_trash_mutex.lock()
        try:
            while self._no_trash_resolution is None and not self._cancelled:
                self._no_trash_cond.wait(self._no_trash_mutex)
            result = self._no_trash_resolution or "skip"
            self._no_trash_resolution = None  # reset for next item
            return result
        finally:
            self._no_trash_mutex.unlock()

    @staticmethod
    def _is_trash_unavailable_error(exc: Exception, path: str = "") -> bool:
        """Return True if *exc* means the volume holding *path* has no usable trash.

        Classification relies on the exception type and errno.  Only errors
        without an errno (the macOS NSFileManager backend of ``send2trash``
        raises ``OSError(failure_reason)``) fall back to the message, and then
        only after the path, its basename and every quoted name have been
        removed, so text that comes from the file path can never match.
        """
        if isinstance(exc, TrashUnavailableError):
            return True
        try:
            from send2trash.exceptions import TrashPermissionError
        except ImportError:
            TrashPermissionError = None  # type: ignore[assignment,misc]
        if TrashPermissionError is not None and isinstance(exc, TrashPermissionError):
            return True
        if isinstance(exc, PermissionError):
            return False
        if isinstance(exc, OSError) and exc.errno is not None:
            return exc.errno in _NO_TRASH_ERRNOS
        return _message_says_no_trash(str(exc), path)

    def run(self) -> None:
        total = len(self._paths)
        errors: list[str] = []
        deleted = 0
        skipped = 0

        # Use the centralized macOS trash helper when available; otherwise fall
        # back to inline send2trash import or direct unlink/rmtree.
        try:
            from atbcmder.platform.macos import send_to_trash as _macos_send_to_trash
            _trash_fn = _macos_send_to_trash
        except ImportError:
            _trash_fn = None

        for i, path in enumerate(self._paths):
            if self._cancelled:
                self.finished.emit(False, "Cancelled")
                return

            name = os.path.basename(path)
            self.progress.emit(name, i, total)

            try:
                is_directory = os.path.isdir(path) and not os.path.islink(path) and not os.path.isjunction(path)
                if self._use_trash:
                    trash_ok = False
                    trash_error: Exception | None = None

                    # --- attempt trash ---
                    if _trash_fn is not None:
                        try:
                            _trash_fn(path)
                            trash_ok = True
                        except Exception as te:
                            trash_error = te

                    if not trash_ok and trash_error is None:
                        # Fallback: try send2trash directly
                        try:
                            import send2trash
                            send2trash.send2trash(path)
                            trash_ok = True
                        except ImportError:
                            # No trash backend at all: treat as "trash unavailable"
                            # so the user is asked before any permanent delete.
                            trash_error = TrashUnavailableError("Trash backend unavailable")
                        except Exception as te:
                            trash_error = te

                    if trash_ok:
                        deleted += 1
                        self._log_result(path, is_directory, LogStatus.SUCCESS)
                        continue

                    # Trash failed — check if it is a "no trash on volume" error.
                    if trash_error is not None and self._is_trash_unavailable_error(trash_error, path):
                        if self._no_trash_apply_all and self._no_trash_all_resolution:
                            resolution = self._no_trash_all_resolution
                        else:
                            # Ask the UI for confirmation to permanently delete.
                            self.trash_unavailable.emit(path, str(trash_error))
                            resolution = self._wait_for_no_trash_resolution()
                        if self._cancelled or resolution != "delete":
                            skipped += 1
                            self._log_result(path, is_directory, LogStatus.INFORMATION
                                             if not self._cancelled else LogStatus.ERROR,
                                             "Skipped — no trash on volume")
                            continue
                        # Fall through to permanent delete below.
                    elif trash_error is not None:
                        # Some other trash error — report it normally.
                        raise trash_error

                # --- permanent delete ---
                if os.path.isjunction(path):
                    _remove_junction(path)
                elif os.path.isdir(path) and not os.path.islink(path):
                    remove_tree_cancellable(path, lambda: self._cancelled)
                else:
                    os.unlink(path)
                deleted += 1
                self._log_result(path, is_directory, LogStatus.SUCCESS)
            except InterruptedError:
                self._log_result(path, is_directory, LogStatus.ERROR, "Cancelled")
                self.finished.emit(False, "Cancelled")
                return
            except Exception as e:
                errors.append(f"{name}: {e}")
                self._log_result(path, is_directory, LogStatus.ERROR, str(e))

        if self._cancelled:
            self.finished.emit(False, "Cancelled")
            return

        if errors:
            self.finished.emit(False, "\n".join(errors[:10]))
        elif skipped:
            self.finished.emit(True, safe_tr("Deleted %d item(s), skipped %d", deleted, skipped))
        else:
            self.finished.emit(True, safe_tr("Deleted %d item(s)", deleted))


    @staticmethod
    def _log_result(
        path: str,
        is_directory: bool,
        status: LogStatus,
        detail: str = "",
    ) -> None:
        action = "Remove directory" if is_directory else "Delete file"
        categories = [LogCategory.DELETE]
        if is_directory:
            categories.append(LogCategory.DIRECTORY_OPERATIONS)
        suffix = f": {detail}" if detail else ""
        log_operation(f"{action} {path}{suffix}", categories, status)



class WipeWorker(QThread):
    """Background worker for secure delete (wipe) operations."""

    progress = Signal(str, int, int)
    finished = Signal(bool, str)

    def __init__(self, paths: list[str], passes: int = 3) -> None:
        super().__init__()
        self._paths = paths
        self._passes = passes
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        total = len(self._paths)
        errors: list[str] = []

        for i, path in enumerate(self._paths):
            if self._cancelled:
                self.finished.emit(False, "Cancelled")
                return

            name = os.path.basename(path)
            self.progress.emit(name, i, total)

            try:
                is_directory = os.path.isdir(path) and not os.path.islink(path)
                wipe_path(path, self._passes, lambda: self._cancelled)
                action = "Wipe directory" if is_directory else "Wipe file"
                categories = [LogCategory.DELETE]
                if is_directory:
                    categories.append(LogCategory.DIRECTORY_OPERATIONS)
                log_operation(f"{action} {path}", categories, LogStatus.SUCCESS)
            except InterruptedError:
                self.finished.emit(False, "Cancelled")
                return
            except Exception as e:
                errors.append(f"{name}: {e}")
                action = "Wipe directory" if is_directory else "Wipe file"
                categories = [LogCategory.DELETE]
                if is_directory:
                    categories.append(LogCategory.DIRECTORY_OPERATIONS)
                log_operation(f"{action} {path}: {e}", categories, LogStatus.ERROR)

        if self._cancelled:
            self.finished.emit(False, "Cancelled")
            return

        if errors:
            self.finished.emit(False, "\n".join(errors[:10]))
        else:
            self.finished.emit(True, safe_tr("Wiped %d item(s)", total))


def wipe_path(path: str, passes: int = 3, cancelled: Callable[[], bool] | None = None) -> None:
    """Overwrite file(s) with random/zero bytes several times, then delete them.

    Raises on any failure (never silently falls back to a plain delete) and raises
    ``InterruptedError`` if ``cancelled()`` returns True (checked per chunk).
    """
    def _check() -> None:
        if cancelled is not None and cancelled():
            raise InterruptedError("Cancelled")

    if not os.path.exists(path) and not os.path.islink(path):
        return

    if os.path.isdir(path) and not os.path.islink(path):
        for entry in os.scandir(path):
            _check()
            wipe_path(entry.path, passes, cancelled)
        os.rmdir(path)
        return

    # FIFOs, sockets and device nodes have no data of their own to overwrite, and
    # opening a FIFO blocks until a writer appears: unlink them without opening.
    if stat.S_ISREG(os.lstat(path).st_mode):
        size = os.path.getsize(path)
        if size > 0:
            with open(path, "r+b") as f:
                for p in range(passes):
                    f.seek(0)
                    bytes_written = 0
                    while bytes_written < size:
                        _check()
                        chunk_size = min(65536, size - bytes_written)
                        chunk = os.urandom(chunk_size) if p % 2 == 0 else b"\x00" * chunk_size
                        f.write(chunk)
                        bytes_written += chunk_size
                    f.flush()
                    os.fsync(f.fileno())
        with open(path, "wb") as f:
            f.truncate(0)
    os.unlink(path)


def make_directory(path: str) -> FileOpResult:
    is_vfs = path.startswith("vfs://") or "://" in path
    if is_vfs:
        try:
            url_obj = parse_vfs_url(path)
            if url_obj:
                driver = VFSSessionCache.get_or_connect(path)
                if driver:
                    ok = driver.makedirs(url_obj.path) if hasattr(driver, "makedirs") else driver.mkdir(url_obj.path)
                    if ok:
                        log_operation(
                            f"Create VFS directory {path}",
                            [LogCategory.DIRECTORY_OPERATIONS],
                            LogStatus.SUCCESS,
                        )
                        return FileOpResult(True, f"Created: {path}")
        except Exception as ex:  # fallback below retries through VFSManager and reports its result
            logger.debug("VFSSessionCache make_directory failed, trying VFSManager fallback: %s", ex)

        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            vm = VFSManager.get_instance()
            fs, clean_path = vm.get_fs(path)
            fs.makedirs(clean_path, exist_ok=True)
            log_operation(
                f"Create VFS directory {path}",
                [LogCategory.DIRECTORY_OPERATIONS],
                LogStatus.SUCCESS,
            )
            return FileOpResult(True, f"Created: {path}")
        except Exception as e:
            log_operation(
                f"Create VFS directory {path}: {e}",
                [LogCategory.DIRECTORY_OPERATIONS],
                LogStatus.ERROR,
            )
            return FileOpResult(False, str(e))

    try:
        os.makedirs(path, exist_ok=False)
        log_operation(
            f"Create directory {path}",
            [LogCategory.DIRECTORY_OPERATIONS],
            LogStatus.SUCCESS,
        )
        return FileOpResult(True, f"Created: {path}")
    except FileExistsError:
        log_operation(
            f"Create directory {path}: Already exists",
            [LogCategory.DIRECTORY_OPERATIONS],
            LogStatus.ERROR,
        )
        return FileOpResult(False, safe_tr("Already exists: %s", path))
    except OSError as e:
        log_operation(
            f"Create directory {path}: {e}",
            [LogCategory.DIRECTORY_OPERATIONS],
            LogStatus.ERROR,
        )
        return FileOpResult(False, str(e))


def _is_vfs_case_only_rename(fs: Any, clean_old: str, clean_new: str) -> bool:
    """True if *clean_new* differs from *clean_old* only in case and is not a distinct entry.

    On case-insensitive mounts (e.g. SMB) ``exists(new)`` reports the old entry itself.
    """
    if clean_old == clean_new or clean_old.lower() != clean_new.lower():
        return False
    parent, new_name = posixpath.split(clean_new.rstrip("/"))
    try:
        listing = fs.ls(parent or "/", detail=False)
    except Exception as ex:
        logger.debug("VFS listing for case-only rename check failed: %s", ex)
        return False  # cannot prove it is the same entry: keep blocking the overwrite
    names = {posixpath.basename(str(p).rstrip("/")) for p in listing}
    return new_name not in names


def rename_file(old: str, new: str) -> FileOpResult:
    is_vfs = old.startswith("vfs://") or new.startswith("vfs://") or "://" in old or "://" in new
    if is_vfs:
        # Never silently overwrite an existing remote target.
        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            _vm = VFSManager.get_instance()
            _fs, _clean_new = _vm.get_fs(new)
            _, _clean_old = _vm.get_fs(old)
            target_exists = (bool(_fs.exists(_clean_new))
                             and not _is_vfs_case_only_rename(_fs, _clean_old, _clean_new))
        except Exception as ex:
            logger.debug("VFS rename target existence check failed: %s", ex)
            target_exists = False
        if target_exists:
            log_operation(
                f"Rename VFS path {old} -> {new}: already exists",
                [LogCategory.COPY_MOVE_LINK],
                LogStatus.ERROR,
            )
            return FileOpResult(False, safe_tr("File already exists: %s", new))
        try:
            old_url = parse_vfs_url(old)
            new_url = parse_vfs_url(new)
            if old_url and new_url:
                driver = VFSSessionCache.get_or_connect(old)
                if driver:
                    ok = driver.rename(old_url.path, new_url.path)
                    if ok:
                        log_operation(
                            f"Rename VFS path {old} -> {new}",
                            [LogCategory.COPY_MOVE_LINK],
                            LogStatus.SUCCESS,
                        )
                        return FileOpResult(True)
        except Exception as ex:  # fallback below retries through VFSManager and reports its result
            logger.debug("VFSSessionCache rename_file failed, trying VFSManager fallback: %s", ex)

        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            vm = VFSManager.get_instance()
            fs, clean_old = vm.get_fs(old)
            _, clean_new = vm.get_fs(new)
            if hasattr(fs, "mv"):
                fs.mv(clean_old, clean_new)
            elif hasattr(fs, "rename"):
                fs.rename(clean_old, clean_new)
            else:
                fs.rename(clean_old, clean_new)
            log_operation(
                f"Rename VFS path {old} -> {new}",
                [LogCategory.COPY_MOVE_LINK],
                LogStatus.SUCCESS,
            )
            return FileOpResult(True)
        except Exception as e:
            log_operation(
                f"Rename VFS path {old} -> {new}: {e}",
                [LogCategory.COPY_MOVE_LINK],
                LogStatus.ERROR,
            )
            return FileOpResult(False, str(e))

    # Guard against silently overwriting an existing file or symlink (POSIX rename
    # semantics would overwrite without error, which is unexpected for rename).
    if os.path.lexists(new):
        try:
            if not os.path.samestat(os.lstat(old), os.lstat(new)):
                log_operation(
                    f"Move file {old} -> {new}: already exists",
                    [LogCategory.COPY_MOVE_LINK],
                    LogStatus.ERROR,
                )
                return FileOpResult(False, safe_tr("File already exists: %s", new))
        except OSError:  # identity check is unanswerable; fall through to the normal path
            pass

    try:
        os.rename(old, new)
        log_operation(
            f"Move file {old} -> {new}",
            [LogCategory.COPY_MOVE_LINK],
            LogStatus.SUCCESS,
        )
        return FileOpResult(True)
    except OSError as e:
        log_operation(
            f"Move file {old} -> {new}: {e}",
            [LogCategory.COPY_MOVE_LINK],
            LogStatus.ERROR,
        )
        return FileOpResult(False, str(e))



def get_disk_usage(path: str) -> tuple[int, int, int]:
    """Returns (total, used, free) in bytes with 64-bit filesystem, network mount, and VFS support.

    On macOS the values are sourced from ``NSFileManager``'s NSURL volume resource
    keys so they match what the system "Storage" panel shows:
    * ``NSURLVolumeTotalCapacityKey``                 — APFS shared-container total
    * ``NSURLVolumeAvailableCapacityKey``             — available including purgeable

    Falls back to ``statfs64`` (ctypes) then ``shutil.disk_usage`` on error or on
    non-macOS platforms. For VFS paths, queries active VFS session drivers.
    """
    if not path:
        return 0, 0, 0

    if path.startswith("smb://"):
        path = "vfs://" + path

    if path.startswith("vfs://"):
        try:
            from atbcmder.vfs.session_cache import VFSSessionCache
            driver = VFSSessionCache.get_session(path)
            if driver and getattr(driver, "is_connected", False):
                if hasattr(driver, "get_disk_usage"):
                    res = driver.get_disk_usage(path)
                    if res and (res[0] > 0 or res[1] > 0 or res[2] > 0):
                        return res
                if hasattr(driver, "local_mount_path") and getattr(driver, "local_mount_path", None):
                    return get_disk_usage(driver.local_mount_path)
        except Exception:  # size is informational (progress/usage); an unreadable entry is skipped
            logger.debug("VFS driver disk usage unavailable for %s", path, exc_info=True)
        return 0, 0, 0

    import platform

    if platform.system() == "Darwin":
        # --- Primary: NSFileManager NSURL volume resource keys (purgeable-aware) ---
        try:
            import Foundation  # pyright: ignore[reportMissingImports]  # PyObjC, macOS only

            url = Foundation.NSURL.fileURLWithPath_(path)
            keys = [
                Foundation.NSURLVolumeTotalCapacityKey,
                Foundation.NSURLVolumeAvailableCapacityKey,
            ]
            vals, _err = url.resourceValuesForKeys_error_(keys, None)
            if vals:
                total = int(vals.get(Foundation.NSURLVolumeTotalCapacityKey) or 0)
                free = int(vals.get(Foundation.NSURLVolumeAvailableCapacityKey) or 0)
                if total > 0:
                    used = max(0, total - free)
                    return total, used, free
        except Exception:  # Foundation is optional; statvfs fallbacks follow
            logger.debug("Foundation volume capacity lookup failed for %s", path, exc_info=True)

        # --- Fallback: statfs64 via ctypes ---
        try:
            import ctypes
            import ctypes.util

            class _StatFS64(ctypes.Structure):
                _fields_ = [
                    ("f_bsize", ctypes.c_uint32),
                    ("f_iosize", ctypes.c_int32),
                    ("f_blocks", ctypes.c_uint64),
                    ("f_bfree", ctypes.c_uint64),
                    ("f_bavail", ctypes.c_uint64),
                    ("f_files", ctypes.c_uint64),
                    ("f_ffree", ctypes.c_uint64),
                    ("f_fsid", ctypes.c_uint32 * 2),
                    ("f_owner", ctypes.c_uint32),
                    ("f_type", ctypes.c_uint32),
                    ("f_flags", ctypes.c_uint32),
                    ("f_fssubtype", ctypes.c_uint32),
                    ("f_fstypename", ctypes.c_char * 16),
                    ("f_mntonname", ctypes.c_char * 1024),
                    ("f_mntfromname", ctypes.c_char * 1024),
                    ("f_reserved", ctypes.c_uint32 * 8),
                ]

            libc = ctypes.CDLL(ctypes.util.find_library("c"))
            s = _StatFS64()
            path_bytes = os.fsencode(path)
            res = libc.statfs64(path_bytes, ctypes.byref(s))
            if res == 0 and s.f_blocks > 0:
                bsize = s.f_bsize
                total = s.f_blocks * bsize
                free = s.f_bavail * bsize
                if free > total:
                    total = free
                used = max(0, total - (s.f_bfree * bsize))
                return total, used, free
        except Exception as exc:  # size is informational (progress/usage); an unreadable entry is skipped
            logger.debug("statfs64 fallback unavailable for %s: %s", path, exc)

    import shutil
    try:
        du = shutil.disk_usage(path)
        return du.total, du.used, du.free
    except Exception:  # size is informational (progress/usage); an unreadable entry is skipped
        logger.debug("shutil.disk_usage failed for %s", path, exc_info=True)

    try:
        st = os.statvfs(path)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = max(0, total - (st.f_bfree * st.f_frsize))
        return total, used, free
    except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
        return 0, 0, 0


def calc_dir_size(path: str) -> int:
    """Iteratively calculates directory size."""
    total = 0
    dirs = [path]
    while dirs:
        current_dir = dirs.pop()
        try:
            with os.scandir(current_dir) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            dirs.append(entry.path)
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                        pass
        except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
            pass
    return total


def calc_dir_stats(
    path: str, cancel_check: Callable[[], bool] | None = None
) -> tuple[int, int, int]:
    """Calculate detailed statistics for a directory tree.

    Returns (file_count, dir_count, total_size) for *path* and all
    its subdirectories.  Symlinks are not followed.  When *cancel_check*
    returns True the walk stops early and the partial totals are returned.
    """
    file_count = 0
    dir_count = 0
    total_size = 0
    dirs = [path]
    while dirs:
        if cancel_check is not None and cancel_check():
            break
        current_dir = dirs.pop()
        try:
            with os.scandir(current_dir) as it:
                for n, entry in enumerate(it):
                    if cancel_check is not None and n % 256 == 255 and cancel_check():
                        return file_count, dir_count, total_size
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            dir_count += 1
                            dirs.append(entry.path)
                        else:
                            file_count += 1
                            total_size += entry.stat(follow_symlinks=False).st_size
                    except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                        pass
        except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
            pass
    return file_count, dir_count, total_size


def _format_size(size: int) -> str:
    """Human-readable file size string."""
    if size < 1024:
        return f"{size} B"
    for unit in ("KB", "MB", "GB", "TB", "PB"):
        size /= 1024.0
        if size < 1024:
            return f"{size:.1f} {unit}"
    return f"{size:.1f} EB"


class VFSDeleteWorker(QThread):
    """Background worker for VFS (network share) delete operations."""

    progress = Signal(str, int, int)
    finished = Signal(bool, str)

    def __init__(self, paths: list[str]) -> None:
        super().__init__()
        self._paths = paths
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            total = len(self._paths)
            errors: list[str] = []

            from atbcmder.vfs.vfs_manager import VFSManager

            for i, path in enumerate(self._paths):
                if self._cancelled:
                    self.finished.emit(False, "Cancelled")
                    return

                name = os.path.basename(path.rstrip('/'))
                self.progress.emit(name, i, total)

                deleted = False
                last_detail = ""
                # Attempt deletion via VFSManager fsspec
                try:
                    vm = VFSManager.get_instance()
                    fs, clean_path = vm.get_fs(path)
                    
                    # Try to get info to determine if directory (for logging)
                    is_dir = False
                    try:
                        info = fs.info(clean_path)
                        is_dir = info.get("type") == "directory"
                    except Exception:
                        # Attempt to retry connection if dropped
                        vm.remove_from_cache(path)
                        fs, clean_path = vm.get_fs(path)
                        info = fs.info(clean_path)
                        is_dir = info.get("type") == "directory"
                        
                    try:
                        fs.rm(clean_path, recursive=True)
                    except Exception:
                        # Attempt to retry connection if dropped during rm
                        vm.remove_from_cache(path)
                        fs, clean_path = vm.get_fs(path)
                        fs.rm(clean_path, recursive=True)
                    
                    deleted = True
                    if is_dir:
                        log_operation(
                            f"Remove remote directory {path}",
                            [LogCategory.DELETE, LogCategory.DIRECTORY_OPERATIONS],
                            LogStatus.SUCCESS,
                        )
                    else:
                        log_operation(
                            f"Delete remote file {path}",
                            [LogCategory.DELETE],
                            LogStatus.SUCCESS,
                        )
                except Exception as ex:  # fallback below retries through VFSSessionCache and reports its result
                    logger.debug("VFSManager delete failed, trying VFSSessionCache fallback: %s", ex)

                # Fallback to VFSSessionCache driver if VFSManager failed
                if not deleted:
                    try:
                        url_obj = parse_vfs_url(path)
                        if url_obj:
                            driver = VFSSessionCache.get_or_connect(path)
                            if driver:
                                stat_info = driver.stat(url_obj.path)
                                is_dir = stat_info.is_dir if stat_info else False
                                ok = False
                                if is_dir:
                                    if hasattr(driver, "rmtree"):
                                        ok = driver.rmtree(url_obj.path)
                                    else:
                                        ok = driver.rmdir(url_obj.path)
                                else:
                                    ok = driver.remove(url_obj.path)
                                if ok:
                                    deleted = True
                                    if is_dir:
                                        log_operation(
                                            f"Remove remote directory {path}",
                                            [LogCategory.DELETE, LogCategory.DIRECTORY_OPERATIONS],
                                            LogStatus.SUCCESS,
                                        )
                                    else:
                                        log_operation(
                                            f"Delete remote file {path}",
                                            [LogCategory.DELETE],
                                            LogStatus.SUCCESS,
                                        )
                                else:
                                    drv_err = getattr(driver, "last_error", "")
                                    if isinstance(drv_err, str) and drv_err:
                                        last_detail = drv_err
                    except Exception as fb_ex:
                        logger.debug("VFSSessionCache delete fallback failed: %s", fb_ex)
                        last_detail = str(fb_ex)

                if not deleted:
                    msg = safe_tr("Failed to delete %s", path)
                    if last_detail:
                        msg = f"{msg}: {last_detail}"
                    errors.append(msg)

            if self._cancelled:
                self.finished.emit(False, "Cancelled")
                return

            if errors:
                self.finished.emit(False, "\n".join(errors))
            else:
                self.finished.emit(True, safe_tr("Deleted %d item(s)", total))
        except Exception as outer_err:
            logger.error("VFSDeleteWorker outer exception: %s", outer_err, exc_info=True)
            self.finished.emit(False, str(outer_err))

