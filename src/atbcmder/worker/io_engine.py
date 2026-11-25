"""Subprocess IO Engine with adaptive buffers and yielding delays."""
from __future__ import annotations

import logging
import os
import shutil
import stat
import time
import uuid

logger = logging.getLogger(__name__)
from gettext import gettext as _
from typing import Callable, Optional
from atbcmder.core.copy_options import CopyOptions, ConflictMode
from atbcmder.core.i18n import safe_tr

class ProcessIOEngine:
    def __init__(
        self,
        on_progress: Optional[Callable[[str, int, int], None]] = None,
        on_conflict: Optional[Callable[[str, str], None]] = None,
        on_dir_conflict: Optional[Callable[[str, str], None]] = None,
        low_impact: bool = False,
        is_remote: bool = False,
    ) -> None:
        self.on_progress = on_progress
        self.on_conflict = on_conflict
        self.on_dir_conflict = on_dir_conflict
        self.low_impact = low_impact
        self.is_remote = is_remote
        self.cancelled = False
        self.paused = False
        self.resolution: Optional[str] = None
        self.dir_resolution: Optional[str] = None
        self.always_overwrite = False
        self.always_skip = False
        self.always_merge_dir = False
        self.always_skip_dir = False
        self.bytes_copied = 0
        self.total_bytes = 0
        self.files_copied = 0
        self.total_files = 0
        # Per-item problems that were skipped without aborting the whole transfer.
        self.errors: list[str] = []
        # (st_dev, st_ino) of directories on the current recursion path; a followed
        # link that resolves to one of them is a cycle.
        self._link_stack: set[tuple[int, int]] = set()

        if is_remote:
            self.buffer_size = 262144  # 256KB default for remote/network shares
        else:
            self.buffer_size = 524288  # 512KB default for local disk

        if low_impact:
            self.yield_delay = 0.015  # 15ms sleep between chunks
        else:
            self.yield_delay = 0.0  # Dedicated worker process does not need artificial sleep

    @staticmethod
    def _paths_overlap(src: str, dest: str) -> bool:
        """True if src and dest are the same entry, or either contains the other."""
        try:
            if os.path.exists(src) and os.path.exists(dest) and os.path.samefile(src, dest):
                return True
        except OSError:
            pass
        a = os.path.normcase(os.path.realpath(src))
        b = os.path.normcase(os.path.realpath(dest))
        return a == b or a.startswith(b + os.sep) or b.startswith(a + os.sep)

    def _handle_dir_conflict(self, src: str, dest: str, options: "CopyOptions") -> tuple[bool, str | None]:
        """Handle a directory-already-exists conflict.

        Returns ``(proceed, error)``: ``proceed`` is False to skip the tree, and
        ``error`` is set when the conflict could not be resolved safely.
        """
        if not os.path.exists(dest):
            return True, None

        if self.always_merge_dir:
            return True, None
        if self.always_skip_dir:
            return False, None

        mode = options.conflict_dir
        if mode == ConflictMode.MERGE:
            return True, None
        elif mode == ConflictMode.SKIP:
            return False, None
        elif mode == ConflictMode.OVERWRITE:
            # Never delete a destination that is, contains, or lies inside the source.
            if self._paths_overlap(src, dest):
                return False, safe_tr("Cannot overwrite directory '%s': it overlaps the source '%s'", dest, src)
            try:
                shutil.rmtree(dest)
            except OSError as exc:
                return False, safe_tr("Cannot remove directory '%s': %s", dest, exc)
            return True, None

        # ASK mode: delegate to on_dir_conflict callback (IPC)
        if self.on_dir_conflict:
            self.dir_resolution = None
            self.on_dir_conflict(src, dest)
            while self.dir_resolution is None and not self.cancelled:
                time.sleep(0.1)

            res = self.dir_resolution
            if self.cancelled or res == "cancel":
                self.cancelled = True
                return False, None
            elif res == "merge_all":
                self.always_merge_dir = True
                return True, None
            elif res == "skip_all":
                self.always_skip_dir = True
                return False, None
            elif res == "skip":
                return False, None
            else:  # "merge" or anything else
                return True, None

        # No callback available — default to merge
        return True, None

    def _skip_progress(self, src: str) -> None:
        """Count a skipped item as done so overall progress still reaches 100%."""
        files, size = self.scan_stats(src)
        self.files_copied += files
        self.bytes_copied += size
        if self.on_progress:
            self.on_progress(src, self.bytes_copied, max(self.total_bytes, self.bytes_copied))

    def scan_stats(self, path: str) -> tuple[int, int]:
        """Calculate ``(file_count, total_bytes)`` for a file, symlink, or directory tree."""
        if os.path.islink(path):
            try:
                return 1, os.lstat(path).st_size
            except OSError:
                return 1, 0
        elif os.path.isdir(path):
            files_cnt = 0
            total = 0
            try:
                for root, _, files in os.walk(path):
                    for f in files:
                        fp = os.path.join(root, f)
                        files_cnt += 1
                        try:
                            if os.path.islink(fp):
                                total += os.lstat(fp).st_size
                            else:
                                total += os.path.getsize(fp)
                        except OSError:
                            pass
            except OSError:
                pass
            return files_cnt, total
        else:
            try:
                return 1, os.path.getsize(path)
            except OSError:
                return 1, 0

    def scan_size(self, path: str) -> int:
        """Calculate total size of a file or directory tree."""
        return self.scan_stats(path)[1]

    @staticmethod
    def _remove_file(path: str) -> None:
        try:
            os.unlink(path)
        except PermissionError:
            if os.path.islink(path):
                raise
            os.chmod(path, stat.S_IWUSR | stat.S_IRUSR)
            os.unlink(path)

    def _unlink_moved_source(self, path: str) -> str | None:
        """Remove a moved source entry and record any unlink failure in ``self.errors``."""
        try:
            self._remove_file(path)
        except OSError as exc:
            msg = safe_tr("Failed to remove source file '%s': %s", path, exc)
            self.errors.append(msg)
            return msg
        return None

    def _rename_existing_target(self, dest: str) -> tuple[bool, str]:
        """Move the existing target aside so the copy can take its name.

        If the target cannot be renamed it is left untouched and the file is skipped.
        """
        from atbcmder.core.copy_options import auto_rename_target
        try:
            os.rename(dest, auto_rename_target(dest))
        except OSError as exc:
            self.errors.append(safe_tr("Cannot rename existing target '%s': %s", dest, exc))
            return False, dest
        return True, dest

    def _should_copy_file(self, src: str, dest: str, options: CopyOptions) -> tuple[bool, str]:
        if self.cancelled:
            return False, dest

        if not os.path.exists(dest) and not os.path.islink(dest):
            return True, dest

        # Guard against copying file onto itself
        try:
            if os.path.exists(src) and os.path.exists(dest) and os.path.samefile(src, dest):
                if options.conflict_file == ConflictMode.RENAME_COPIED:
                    from atbcmder.core.copy_options import auto_rename_target
                    return True, auto_rename_target(dest)
                return False, dest
        except OSError:
            pass

        if self.always_overwrite:
            return True, dest
        if self.always_skip:
            return False, dest

        c_file = options.conflict_file
        if c_file == ConflictMode.OVERWRITE:
            return True, dest
        elif c_file == ConflictMode.SKIP:
            return False, dest
        elif c_file == ConflictMode.OVERWRITE_OLDER:
            try:
                src_mtime = os.path.getmtime(src)
                dest_mtime = os.path.getmtime(dest)
                return (src_mtime > dest_mtime), dest
            except OSError:
                return True, dest
        elif c_file == ConflictMode.RENAME_COPIED:
            from atbcmder.core.copy_options import auto_rename_target
            return True, auto_rename_target(dest)
        elif c_file == ConflictMode.AUTO_RENAME_TARGET:
            return self._rename_existing_target(dest)

        if self.on_conflict:
            self.resolution = None
            self.on_conflict(src, dest)
            while self.resolution is None and not self.cancelled:
                time.sleep(0.1)

            res = self.resolution
            if self.cancelled or res == "cancel":
                self.cancelled = True
                return False, dest
            elif res == "overwrite_all":
                self.always_overwrite = True
                return True, dest
            elif res == "skip_all":
                self.always_skip = True
                return False, dest
            elif res in ("skip", "ignore"):
                return False, dest
            elif res == "rename_copied":
                from atbcmder.core.copy_options import auto_rename_target
                return True, auto_rename_target(dest)
            elif res == "auto_rename":
                return self._rename_existing_target(dest)
            elif isinstance(res, str) and res.startswith("rename:"):
                from atbcmder.core.copy_options import rename_answer_target
                return True, rename_answer_target(dest, res)
            elif res == "overwrite":
                return True, dest
            # Unknown answer: never overwrite by default.
            return False, dest

        return True, dest

    def copy_path(self, src: str, dest: str, options: CopyOptions, is_move: bool = False) -> tuple[bool, str]:
        """Copy or move a file, symlink, or directory tree recursively."""
        if self.cancelled:
            return False, "Cancelled"

        follow = options.follow_links is True

        if os.path.islink(src) and not follow:
            should_copy, final_dest = self._should_copy_file(src, dest, options)
            if self.cancelled:
                return False, "Cancelled"
            if not should_copy:
                try:
                    files, size = self.scan_stats(src)
                    self.files_copied += files
                    self.bytes_copied += size
                    if self.on_progress:
                        tot = max(self.total_bytes, self.bytes_copied)
                        self.on_progress(src, self.bytes_copied, tot)
                except OSError:
                    pass
                return True, "Skipped"

            try:
                os.makedirs(os.path.dirname(final_dest), exist_ok=True)
                link_target = os.readlink(src)
                if options.correct_links and not os.path.isabs(link_target):
                    abs_target = os.path.normpath(os.path.join(os.path.dirname(src), link_target))
                    link_target = os.path.relpath(abs_target, os.path.dirname(final_dest))
                if os.path.isdir(final_dest) and not os.path.islink(final_dest):
                    return False, safe_tr("Cannot replace directory '%s' with a symbolic link", final_dest)
                if os.path.lexists(final_dest):
                    os.unlink(final_dest)
                os.symlink(link_target, final_dest)
                try:
                    self.bytes_copied += os.lstat(src).st_size
                except OSError:
                    pass
                self.files_copied += 1
                if is_move:
                    err = self._unlink_moved_source(src)
                    if err is not None:
                        return False, err
                if self.on_progress:
                    tot = max(self.total_bytes, self.bytes_copied)
                    self.on_progress(src, self.bytes_copied, tot)
                return True, "Success"
            except Exception as e:
                return False, str(e)

        elif os.path.islink(src) and follow:
            # Copy what the link points to; a move removes only the link itself,
            # never its target.
            real_src = os.path.realpath(src)
            if os.path.isdir(real_src):
                try:
                    st = os.stat(real_src)
                except OSError as exc:
                    return False, safe_tr("Cannot read directory '%s': %s", src, exc)
                key = (st.st_dev, st.st_ino)
                if key in self._link_stack:
                    return False, safe_tr("Symbolic link cycle detected, skipping '%s'", src)
                ok, msg = self.copy_path(real_src, dest, options, is_move=False)
            else:
                if os.path.isdir(dest) and not os.path.islink(dest):
                    return False, safe_tr("Cannot overwrite directory '%s' with non-directory '%s'", dest, src)
                should_copy, final_dest = self._should_copy_file(src, dest, options)
                if self.cancelled:
                    return False, "Cancelled"
                if not should_copy:
                    self._skip_progress(src)
                    return True, "Skipped"
                ok, msg = self.copy_file(real_src, final_dest, options, is_move=False)
            # Keep the link unless everything behind it was really copied.
            if ok and is_move and msg == "Success" and not self.cancelled:
                err = self._unlink_moved_source(src)
                if err is not None:
                    return False, err
            return ok, msg

        elif os.path.isdir(src):
            if os.path.exists(dest) and not os.path.isdir(dest):
                return False, _("Cannot overwrite non-directory %s with directory %s") % (dest, src)

            src_real = os.path.normcase(os.path.realpath(src))
            dest_real = os.path.normcase(os.path.realpath(dest))
            if dest_real == src_real or dest_real.startswith(src_real + os.sep):
                return False, safe_tr("Cannot copy directory '%s' into itself or a subdirectory of itself", src)

            # Resolve directory conflict before proceeding
            if os.path.exists(dest) and os.path.isdir(dest):
                proceed, error = self._handle_dir_conflict(src, dest, options)
                if error:
                    return False, error
                if self.cancelled:
                    return False, "Cancelled"
                if not proceed:
                    self._skip_progress(src)
                    return True, "Skipped"

            # Fast path for directory move when destination does not exist
            if is_move and not os.path.exists(dest):
                try:
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    os.rename(src, dest)
                    files, size = self.scan_stats(dest)
                    self.files_copied += files
                    self.bytes_copied += size
                    if self.on_progress:
                        tot = max(self.total_bytes, self.bytes_copied)
                        self.on_progress(src, self.bytes_copied, tot)
                    return True, "Success"
                except OSError:
                    pass  # Cross-device move, fall back to recursive copy + delete

            try:
                entries = list(os.scandir(src))
            except OSError as e:
                return False, _("Failed to read directory %s: %s") % (src, e)

            # exclude_empty_dirs: skip truly empty directories
            if options.exclude_empty_dirs and not entries:
                if is_move and not self.cancelled:
                    try:
                        os.rmdir(src)
                    except OSError:
                        pass
                return True, "Skipped (empty)"

            try:
                os.makedirs(dest, exist_ok=True)
            except OSError as e:
                return False, _("Failed to create directory %s: %s") % (dest, e)

            try:
                st = os.stat(src)
                dir_key: tuple[int, int] | None = (st.st_dev, st.st_ino)
            except OSError:
                dir_key = None
            added_key = dir_key is not None and dir_key not in self._link_stack
            if added_key:
                self._link_stack.add(dir_key)
            fully_copied = True
            try:
                for entry in entries:
                    if self.cancelled:
                        return False, "Cancelled"
                    child_dest = os.path.join(dest, entry.name)
                    ok, msg = self.copy_path(entry.path, child_dest, options, is_move=is_move)
                    if not ok:
                        return False, msg
                    if msg != "Success":
                        fully_copied = False
            finally:
                if added_key:
                    self._link_stack.discard(dir_key)

            if options.copy_date_time:
                try:
                    shutil.copystat(src, dest)
                except OSError:
                    pass

            if is_move and not self.cancelled:
                try:
                    os.rmdir(src)
                except OSError:
                    pass

            return True, "Success" if fully_copied else "Partial"

        else:
            if os.path.exists(dest) and os.path.isdir(dest):
                return False, _("Cannot overwrite directory %s with non-directory %s") % (dest, src)

            should_copy, final_dest = self._should_copy_file(src, dest, options)
            if self.cancelled:
                return False, "Cancelled"
            if not should_copy:
                try:
                    files, size = self.scan_stats(src)
                    self.files_copied += files
                    self.bytes_copied += size
                    if self.on_progress:
                        tot = max(self.total_bytes, self.bytes_copied)
                        self.on_progress(src, self.bytes_copied, tot)
                except OSError:
                    pass
                return True, "Skipped"

            if is_move:
                try:
                    os.makedirs(os.path.dirname(final_dest), exist_ok=True)
                    os.rename(src, final_dest)
                    files, size = self.scan_stats(final_dest)
                    self.files_copied += files
                    self.bytes_copied += size
                    if self.on_progress:
                        tot = max(self.total_bytes, self.bytes_copied)
                        self.on_progress(src, self.bytes_copied, tot)
                    return True, "Success"
                except OSError:
                    pass  # Cross-device move or locked file, fall back to copy_file + remove

            return self.copy_file(src, final_dest, options, is_move=is_move)

    def copy_file(self, src: str, dest: str, options: CopyOptions, is_move: bool = False) -> tuple[bool, str]:
        try:
            src_st = os.stat(src)
        except OSError as e:
            return False, f"Failed to stat source file: {e}"
        # Opening a FIFO blocks until a writer appears and device nodes may never
        # end: special files are recorded and skipped, the transfer carries on.
        if not stat.S_ISREG(src_st.st_mode):
            self.errors.append(safe_tr("Skipped special file '%s': not a regular file", src))
            return True, "Skipped"
        dest_dir = os.path.dirname(dest)
        if dest_dir:
            os.makedirs(dest_dir, exist_ok=True)
        file_size = src_st.st_size

        # Guard against truncating if src and dest are the exact same file
        try:
            if os.path.exists(dest) and os.path.samefile(src, dest):
                return False, _("Cannot copy file '%s' onto itself") % src
        except OSError:
            pass

        bytes_this_file = 0
        last_progress_time = 0.0

        # An existing destination is replaced only after the new data is complete:
        # write to a sibling temp file and os.replace() it at the end, so a cancel
        # or error never destroys the original.
        write_path = dest
        if os.path.lexists(dest):
            write_path = os.path.join(
                os.path.dirname(dest) or ".",
                f".{os.path.basename(dest)}.{uuid.uuid4().hex[:8]}.atbtmp",
            )
        replacing = write_path != dest
        committed = False

        def _abort_write(message: str) -> tuple[bool, str]:
            self.bytes_copied -= bytes_this_file
            try:
                os.unlink(write_path)
            except OSError:
                pass
            return False, message

        try:
            with open(src, "rb") as fsrc, open(write_path, "xb" if replacing else "wb") as fdst:
                # Bypass OS page cache for huge files to avoid system IO stalls (macOS/Linux)
                if file_size > 50 * 1024 * 1024:
                    try:
                        import fcntl
                        # macOS F_NOCACHE is 48
                        fcntl.fcntl(fsrc.fileno(), 48, 1)
                        fcntl.fcntl(fdst.fileno(), 48, 1)
                    except Exception:
                        try:
                            # Linux posix_fadvise
                            os.posix_fadvise(fsrc.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                            os.posix_fadvise(fdst.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                        except Exception as exc:
                            logger.debug("posix_fadvise skipped: %s", exc)

                if options.reserve_space and file_size > 0:
                    try:
                        fdst.truncate(file_size)
                    except OSError:
                        pass

                active_buffer_size = max(self.buffer_size, 1024 * 1024) if file_size > 50 * 1024 * 1024 else self.buffer_size

                while not self.cancelled:
                    while self.paused and not self.cancelled:
                        time.sleep(0.1)

                    chunk = fsrc.read(active_buffer_size)
                    if not chunk:
                        break
                    fdst.write(chunk)
                    len_chunk = len(chunk)
                    bytes_this_file += len_chunk
                    self.bytes_copied += len_chunk

                    now = time.time()
                    if self.on_progress and (now - last_progress_time >= 0.1):
                        tot = max(self.total_bytes, file_size, self.bytes_copied)
                        self.on_progress(src, self.bytes_copied, tot)
                        last_progress_time = now

                    if self.yield_delay > 0:
                        time.sleep(self.yield_delay)

                # Ensure final progress is emitted
                if self.on_progress and not self.cancelled:
                    tot = max(self.total_bytes, file_size, self.bytes_copied)
                    self.on_progress(src, self.bytes_copied, tot)

            if self.cancelled:
                return _abort_write("Cancelled")

            if options.verify:
                from atbcmder.core import verify_worker

                verified = verify_worker.verify_file_pair(
                    src,
                    write_path,
                    algorithm=options.verify_algorithm,
                    is_cancelled=lambda: self.cancelled,
                )
                if self.cancelled:
                    return _abort_write("Cancelled")
                if not verified:
                    err = safe_tr("Verify failed: ") + os.path.basename(src)
                    self.errors.append(err)
                    return _abort_write(err)

            if replacing:
                try:
                    shutil.copystat(dest, write_path)  # keep the existing mode where possible
                except OSError:
                    pass
                os.replace(write_path, dest)
            committed = True

            if options.copy_date_time:
                try:
                    shutil.copystat(src, dest)
                except OSError:
                    pass

            if options.copy_attributes and not self.is_remote:
                try:
                    from atbcmder.platform.macos_xattr import copy_xattrs
                    copy_xattrs(src, dest)
                except Exception as exc:
                    logger.debug("copy_xattrs failed for %s -> %s: %s", src, dest, exc)

            if options.copy_ownership:
                try:
                    st = os.stat(src)
                    os.chown(dest, st.st_uid, st.st_gid)
                except (OSError, PermissionError):
                    pass

            if options.drop_readonly:
                try:
                    mode = os.stat(dest).st_mode
                    os.chmod(dest, mode | stat.S_IWUSR)
                except OSError:
                    pass

            if is_move and not self.cancelled:
                err = self._unlink_moved_source(src)
                if err is not None:
                    return False, err

            self.files_copied += 1
            return True, "Success"
        except Exception as e:
            if not committed:
                self.bytes_copied -= bytes_this_file
                try:
                    os.unlink(write_path)  # the temp file, or a partial fresh copy
                except OSError:
                    pass
            return False, str(e)


