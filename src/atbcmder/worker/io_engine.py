"""Subprocess IO Engine with adaptive buffers and yielding delays."""
from __future__ import annotations

import os
import shutil
import time
from typing import Callable, Optional
from atbcmder.core.copy_options import CopyOptions

class ProcessIOEngine:
    def __init__(
        self,
        on_progress: Optional[Callable[[str, int, int], None]] = None,
        low_impact: bool = False,
        is_remote: bool = False,
    ) -> None:
        self.on_progress = on_progress
        self.low_impact = low_impact
        self.is_remote = is_remote
        self.cancelled = False
        self.paused = False
        self.bytes_copied = 0
        self.total_bytes = 0

        if is_remote:
            self.buffer_size = 65536  # 64KB for remote/network shares
        else:
            self.buffer_size = 262144  # 256KB for local disk

        if low_impact:
            self.yield_delay = 0.015  # 15ms sleep between chunks
        else:
            self.yield_delay = 0.001  # 1ms active GIL yield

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

    def copy_path(self, src: str, dest: str, options: CopyOptions, is_move: bool = False) -> tuple[bool, str]:
        """Copy or move a file, symlink, or directory tree recursively."""
        if self.cancelled:
            return False, "Cancelled"

        follow = options.follow_links is True

        # Fast path for local move on same filesystem
        if is_move and not os.path.islink(src):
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
                pass  # Fall back to recursive copy + delete across filesystems or for non-empty dir targets

        if os.path.islink(src) and not follow:
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                link_target = os.readlink(src)
                if os.path.exists(dest) or os.path.islink(dest):
                    if os.path.isdir(dest) and not os.path.islink(dest):
                        shutil.rmtree(dest)
                    else:
                        os.unlink(dest)
                os.symlink(link_target, dest)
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
            if not options.exclude_empty_dirs:
                try:
                    os.makedirs(dest, exist_ok=True)
                except OSError as e:
                    return False, f"Failed to create directory {dest}: {e}"

            try:
                entries = list(os.scandir(src))
            except OSError as e:
                return False, f"Failed to read directory {src}: {e}"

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
            return self.copy_file(src, dest, options, is_move=is_move)

    def copy_file(self, src: str, dest: str, options: CopyOptions, is_move: bool = False) -> tuple[bool, str]:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            file_size = os.path.getsize(src)
        except OSError as e:
            return False, f"Failed to stat source file: {e}"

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

                while not self.cancelled:
                    while self.paused and not self.cancelled:
                        time.sleep(0.1)

                    chunk = fsrc.read(self.buffer_size)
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

            if is_move and not self.cancelled:
                self._remove_file(src)

            return True, "Success"
        except Exception as e:
            return False, str(e)


