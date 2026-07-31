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

        if is_remote:
            self.buffer_size = 65536  # 64KB for remote/network shares
        else:
            self.buffer_size = 262144  # 256KB for local disk

        if low_impact:
            self.yield_delay = 0.015  # 15ms sleep between chunks
        else:
            self.yield_delay = 0.001  # 1ms active GIL yield

    def copy_file(self, src: str, dest: str, options: CopyOptions) -> tuple[bool, str]:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            total_size = os.path.getsize(src)
        except OSError as e:
            return False, f"Failed to stat source file: {e}"

        copied_bytes = 0
        last_progress_time = 0.0
        
        try:
            with open(src, "rb") as fsrc, open(dest, "wb") as fdst:
                # Bypass OS page cache for huge files to avoid system IO stalls (macOS/Linux)
                if total_size > 50 * 1024 * 1024:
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

                if options.reserve_space and total_size > 0:
                    try:
                        fdst.truncate(total_size)
                    except OSError:
                        pass

                while not self.cancelled:
                    while self.paused and not self.cancelled:
                        time.sleep(0.1)

                    chunk = fsrc.read(self.buffer_size)
                    if not chunk:
                        break
                    fdst.write(chunk)
                    copied_bytes += len(chunk)

                    now = time.time()
                    if self.on_progress and (now - last_progress_time >= 0.1):
                        self.on_progress(src, copied_bytes, total_size)
                        last_progress_time = now

                    if self.yield_delay > 0:
                        time.sleep(self.yield_delay)

                # Ensure final progress is emitted
                if self.on_progress and not self.cancelled:
                    self.on_progress(src, copied_bytes, total_size)

            if self.cancelled:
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

            return True, "Success"
        except Exception as e:
            return False, str(e)
