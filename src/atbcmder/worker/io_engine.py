"""Subprocess IO Engine with adaptive buffers and yielding delays."""
from __future__ import annotations

import os
import shutil
import stat
import time
from gettext import gettext as _
from typing import Callable, Optional
from atbcmder.core.copy_options import CopyOptions, ConflictMode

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

        if is_remote:
            self.buffer_size = 262144  # 256KB default for remote/network shares
        else:
            self.buffer_size = 524288  # 512KB default for local disk

        if low_impact:
            self.yield_delay = 0.015  # 15ms sleep between chunks
        else:
            self.yield_delay = 0.0  # Dedicated worker process does not need artificial sleep

    def _handle_dir_conflict(self, src: str, dest: str, options: "CopyOptions") -> bool:
        """Handle directory-already-exists conflict. Returns True if copy should proceed."""
        from atbcmder.core.copy_options import ConflictMode
        if not os.path.exists(dest):
            return True

        if self.always_merge_dir:
            return True
        if self.always_skip_dir:
            return False

        mode = options.conflict_dir
        if mode == ConflictMode.MERGE:
            return True
        elif mode == ConflictMode.SKIP:
            return False
        elif mode == ConflictMode.OVERWRITE:
            try:
                shutil.rmtree(dest)
            except OSError:
                pass
            return True

        # ASK mode: delegate to on_dir_conflict callback (IPC)
        if self.on_dir_conflict:
            self.dir_resolution = None
            self.on_dir_conflict(src, dest)
            while self.dir_resolution is None and not self.cancelled:
                time.sleep(0.1)

            res = self.dir_resolution
            if self.cancelled or res == "cancel":
                return False
            elif res == "merge_all":
                self.always_merge_dir = True
                return True
            elif res == "skip_all":
                self.always_skip_dir = True
                return False
            elif res == "skip":
                return False
            else:  # "merge" or anything else
                return True

        # No callback available — default to merge
        return True

    def scan_size(self, path: str) -> int:
        """Calculate total size of a file or directory tree."""
        if os.path.islink(path):
            try:
                return os.lstat(path).st_size
            except OSError:
                return 0
        elif os.path.isdir(path):
            total = 0
            try:
                for root, _, files in os.walk(path):
                    for f in files:
                        fp = os.path.join(root, f)
                        try:
                            if os.path.islink(fp):
                                total += os.lstat(fp).st_size
                            else:
                                total += os.path.getsize(fp)
                        except OSError:
                            pass
            except OSError:
                pass
            return total
        else:
            try:
                return os.path.getsize(path)
            except OSError:
                return 0

    @staticmethod
    def _remove_file(path: str) -> None:
        try:
            os.unlink(path)
        except PermissionError:
            try:
                os.chmod(path, stat.S_IWUSR | stat.S_IRUSR)
                os.unlink(path)
            except OSError:
                pass
        except OSError:
            pass

    def _should_copy_file(self, src: str, dest: str, options: CopyOptions) -> tuple[bool, str]:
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
            from atbcmder.core.copy_options import auto_rename_target
            try:
                os.rename(dest, auto_rename_target(dest))
            except OSError:
                pass
            return True, dest

        if self.on_conflict:
            self.resolution = None
            self.on_conflict(src, dest)
            while self.resolution is None and not self.cancelled:
                time.sleep(0.1)

            res = self.resolution
            if self.cancelled or res == "cancel":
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
                from atbcmder.core.copy_options import auto_rename_target
                try:
                    os.rename(dest, auto_rename_target(dest))
                except OSError:
                    pass
                return True, dest
            elif res == "overwrite":
                return True, dest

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
                    size = self.scan_size(src)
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
                if os.path.exists(final_dest) or os.path.islink(final_dest):
                    if os.path.isdir(final_dest) and not os.path.islink(final_dest):
                        shutil.rmtree(final_dest)
                    else:
                        os.unlink(final_dest)
                os.symlink(link_target, final_dest)
                try:
                    self.bytes_copied += os.lstat(src).st_size
                except OSError:
                    pass
                if is_move:
                    self._remove_file(src)
                if self.on_progress:
                    tot = max(self.total_bytes, self.bytes_copied)
                    self.on_progress(src, self.bytes_copied, tot)
                return True, "Success"
            except Exception as e:
                return False, str(e)

        elif os.path.islink(src) and follow:
            real_src = os.path.realpath(src)
            if os.path.isdir(real_src):
                ok, msg = self.copy_path(real_src, dest, options, is_move=is_move)
            else:
                ok, msg = self.copy_file(real_src, dest, options, is_move=is_move)
            if ok and is_move:
                self._remove_file(src)
            return ok, msg

        elif os.path.isdir(src):
            if os.path.exists(dest) and not os.path.isdir(dest):
                return False, _("Cannot overwrite non-directory %s with directory %s") % (dest, src)

            # Resolve directory conflict before proceeding
            if os.path.exists(dest) and os.path.isdir(dest):
                if not self._handle_dir_conflict(src, dest, options):
                    return True, "Skipped"
                if self.cancelled:
                    return False, "Cancelled"

            # Fast path for directory move when destination does not exist
            if is_move and not os.path.exists(dest):
                try:
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    os.rename(src, dest)
                    size = self.scan_size(dest)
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

            for entry in entries:
                if self.cancelled:
                    return False, "Cancelled"
                child_dest = os.path.join(dest, entry.name)
                ok, msg = self.copy_path(entry.path, child_dest, options, is_move=is_move)
                if not ok:
                    return False, msg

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

            return True, "Success"

        else:
            if os.path.exists(dest) and os.path.isdir(dest):
                return False, _("Cannot overwrite directory %s with non-directory %s") % (dest, src)

            should_copy, final_dest = self._should_copy_file(src, dest, options)
            if self.cancelled:
                return False, "Cancelled"
            if not should_copy:
                try:
                    size = self.scan_size(src)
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
                    size = self.scan_size(final_dest)
                    self.bytes_copied += size
                    if self.on_progress:
                        tot = max(self.total_bytes, self.bytes_copied)
                        self.on_progress(src, self.bytes_copied, tot)
                    return True, "Success"
                except OSError:
                    pass  # Cross-device move or locked file, fall back to copy_file + remove

            return self.copy_file(src, final_dest, options, is_move=is_move)

    def copy_file(self, src: str, dest: str, options: CopyOptions, is_move: bool = False) -> tuple[bool, str]:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            file_size = os.path.getsize(src)
        except OSError as e:
            return False, f"Failed to stat source file: {e}"

        # Guard against truncating if src and dest are the exact same file
        try:
            if os.path.exists(dest) and os.path.samefile(src, dest):
                return False, _("Cannot copy file '%s' onto itself") % src
        except OSError:
            pass

        bytes_this_file = 0
        last_progress_time = 0.0
        
        try:
            with open(src, "rb") as fsrc, open(dest, "wb") as fdst:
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
                        except Exception:
                            pass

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
                self.bytes_copied -= bytes_this_file
                try:
                    os.unlink(dest)
                except OSError:
                    pass
                return False, "Cancelled"

            if options.copy_date_time:
                try:
                    shutil.copystat(src, dest)
                except OSError:
                    pass

            if options.copy_attributes and not self.is_remote:
                try:
                    from atbcmder.platform.macos_xattr import copy_xattrs
                    copy_xattrs(src, dest)
                except Exception:
                    pass

            if options.copy_ownership:
                try:
                    st = os.stat(src)
                    os.chown(dest, st.st_uid, st.st_gid)
                except (OSError, PermissionError):
                    pass

            if options.drop_readonly:
                try:
                    import stat
                    mode = os.stat(dest).st_mode
                    os.chmod(dest, mode | stat.S_IWUSR)
                except OSError:
                    pass

            if is_move and not self.cancelled:
                self._remove_file(src)

            return True, "Success"
        except Exception as e:
            return False, str(e)


