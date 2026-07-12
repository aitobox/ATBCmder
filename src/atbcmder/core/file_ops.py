"""
File operations: copy, move, delete, rename, mkdir, wipe.
Uses background threads and reports progress.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QObject, Signal, QThread, QMutex, QWaitCondition
from atbcmder.core.config import Config


class FileOpResult:
    """Result of a file operation."""
    def __init__(self, success: bool, message: str = "", skipped: int = 0):
        self.success = success
        self.message = message
        self.skipped = skipped


class CopyMoveWorker(QThread):
    """Background worker for copy/move operations."""

    progress = Signal(str, int, int)   # current_file, done, total (for compatibility)
    progress_detailed = Signal(str, int, int, int, int, float, float)  # name, bytes_done, bytes_total, files_done, files_total, speed_bps, eta_seconds
    finished = Signal(bool, str)       # success, message
    conflict_detected = Signal(str, str)

    def __init__(
        self,
        sources: list[str],
        dest_dir: str,
        move: bool = False,
        overwrite: bool = False,
    ) -> None:
        super().__init__()
        self._sources = sources
        self._dest_dir = dest_dir
        self._move = move
        self._overwrite = overwrite
        self._cancelled = False
        
        self._paused = False
        self._pause_mutex = QMutex()
        self._pause_cond = QWaitCondition()

        self._mutex = QMutex()
        self._wait_cond = QWaitCondition()
        self._resolution = None
        
        # Read buffer size from config
        self._buffer_size = Config().get("operations", "copy_buffer_size", default=524288)

    def resolve_conflict(self, resolution: str) -> None:
        self._mutex.lock()
        self._resolution = resolution
        self._wait_cond.wakeAll()
        self._mutex.unlock()

    def cancel(self) -> None:
        self._cancelled = True
        self._mutex.lock()
        self._wait_cond.wakeAll()
        self._mutex.unlock()
        self.resume()

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False
        self._pause_cond.wakeAll()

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
                except OSError:
                    pass
            elif os.path.isdir(src):
                for root, dirs, files in os.walk(src):
                    for file in files:
                        filepath = os.path.join(root, file)
                        if os.path.islink(filepath):
                            total_files += 1
                            try:
                                total_bytes += os.lstat(filepath).st_size
                            except OSError:
                                pass
                        else:
                            total_files += 1
                            try:
                                total_bytes += os.path.getsize(filepath)
                            except OSError:
                                pass
            else:
                total_files += 1
                try:
                    total_bytes += os.path.getsize(src)
                except OSError:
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

    def _copy_file_chunked(self, src: str, dest: str) -> None:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        bytes_this_file = 0
        with open(src, "rb") as fsrc:
            with open(dest, "wb") as fdst:
                while True:
                    if self._check_pause_and_cancel():
                        fdst.close()
                        try:
                            os.unlink(dest)
                        except OSError:
                            pass
                        self._bytes_copied -= bytes_this_file
                        return

                    chunk = fsrc.read(self._buffer_size)
                    if not chunk:
                        break
                    fdst.write(chunk)

                    self._bytes_copied += len(chunk)
                    bytes_this_file += len(chunk)
                    self._emit_detailed_progress(src)

        try:
            shutil.copystat(src, dest)
        except OSError:
            pass

    def _copy_or_move_recursive(self, src: str, dest: str, is_move: bool) -> None:
        if self._check_pause_and_cancel():
            return

        if os.path.islink(src):
            link_target = os.readlink(src)
            if os.path.exists(dest) or os.path.islink(dest):
                os.unlink(dest)
            os.symlink(link_target, dest)
            if not self._cancelled:
                self._files_copied += 1
                try:
                    self._bytes_copied += os.lstat(src).st_size
                except OSError:
                    pass
                self._emit_detailed_progress(src)
                if is_move:
                    os.unlink(src)

        elif os.path.isdir(src):
            os.makedirs(dest, exist_ok=True)
            for entry in os.scandir(src):
                if self._check_pause_and_cancel():
                    return
                child_dest = os.path.join(dest, entry.name)
                self._copy_or_move_recursive(entry.path, child_dest, is_move)

            if is_move and not self._cancelled:
                try:
                    os.rmdir(src)
                except OSError:
                    pass
        else:
            self._copy_file_chunked(src, dest)
            if not self._cancelled:
                self._files_copied += 1
                self._emit_detailed_progress(src)
                if is_move:
                    try:
                        os.unlink(src)
                    except OSError:
                        pass

    def run(self) -> None:
        self._paused = False
        self._bytes_copied = 0
        self._files_copied = 0
        self._total_paused_time = 0.0
        self._start_time = time.time()

        self._total_files, self._total_bytes = self._scan_sources(self._sources)
        errors: list[str] = []

        always_overwrite = self._overwrite or not Config().get("operations", "confirm_overwrite", default=True)
        always_skip = False

        for src in self._sources:
            if self._check_pause_and_cancel():
                self.finished.emit(False, "Cancelled")
                return

            name = os.path.basename(src)
            dest = os.path.join(self._dest_dir, name)

            try:
                resolution = None
                if os.path.exists(dest):
                    if always_overwrite:
                        resolution = "overwrite"
                    elif always_skip:
                        resolution = "skip"
                    else:
                        self._mutex.lock()
                        self._resolution = None
                        self._mutex.unlock()

                        self.conflict_detected.emit(src, dest)

                        self._mutex.lock()
                        try:
                            while self._resolution is None and not self._cancelled:
                                self._wait_cond.wait(self._mutex)
                        finally:
                            self._mutex.unlock()

                        if self._cancelled or self._resolution == "cancel":
                            self.finished.emit(False, "Cancelled")
                            return

                        resolution = self._resolution
                        if resolution == "overwrite_all":
                            always_overwrite = True
                            resolution = "overwrite"
                        elif resolution == "skip_all":
                            always_skip = True
                            resolution = "skip"

                if resolution == "skip":
                    skipped_files, skipped_bytes = self._scan_sources([src])
                    self._files_copied += skipped_files
                    self._bytes_copied += skipped_bytes
                    continue
                elif resolution == "overwrite":
                    if os.path.isdir(dest):
                        shutil.rmtree(dest)
                    else:
                        os.unlink(dest)

                if self._move:
                    try:
                        moved_files, moved_bytes = self._scan_sources([src])
                        os.rename(src, dest)
                        if not self._cancelled:
                            self._files_copied += moved_files
                            self._bytes_copied += moved_bytes
                            self._emit_detailed_progress(src)
                    except OSError:
                        self._copy_or_move_recursive(src, dest, is_move=True)
                else:
                    self._copy_or_move_recursive(src, dest, is_move=False)

            except Exception as e:
                errors.append(f"{name}: {e}")

        if self._cancelled:
            self.finished.emit(False, "Cancelled")
            return

        if errors:
            msg = "\n".join(errors[:10])
            if len(errors) > 10:
                msg += f"\n... and {len(errors) - 10} more errors"
            self.finished.emit(False, msg)
        else:
            op = "Moved" if self._move else "Copied"
            self.finished.emit(True, f"{op} {self._files_copied} item(s)")


class DeleteWorker(QThread):
    """Background worker for delete operations."""

    progress = Signal(str, int, int)
    finished = Signal(bool, str)

    def __init__(self, paths: list[str], use_trash: bool = True) -> None:
        super().__init__()
        self._paths = paths
        self._use_trash = use_trash
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        total = len(self._paths)
        errors: list[str] = []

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
                if self._use_trash:
                    if _trash_fn is not None:
                        _trash_fn(path)
                        continue
                    # Fallback: try send2trash directly
                    try:
                        import send2trash
                        send2trash.send2trash(path)
                        continue
                    except ImportError:
                        pass

                if os.path.isdir(path) and not os.path.islink(path):
                    shutil.rmtree(path)
                else:
                    os.unlink(path)
            except Exception as e:
                errors.append(f"{name}: {e}")

        if errors:
            self.finished.emit(False, "\n".join(errors[:10]))
        else:
            self.finished.emit(True, f"Deleted {total} item(s)")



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
                self._wipe_recursive(path)
            except Exception as e:
                errors.append(f"{name}: {e}")

        if self._cancelled:
            self.finished.emit(False, "Cancelled")
            return

        if errors:
            self.finished.emit(False, "\n".join(errors[:10]))
        else:
            self.finished.emit(True, f"Wiped {total} item(s)")

    def _wipe_recursive(self, path: str) -> None:
        if self._cancelled:
            return
        if os.path.isdir(path) and not os.path.islink(path):
            for entry in os.scandir(path):
                if self._cancelled:
                    return
                self._wipe_recursive(entry.path)
            if not self._cancelled:
                try:
                    os.rmdir(path)
                except OSError:
                    pass
        else:
            wipe_path(path, self._passes)


def wipe_path(path: str, passes: int = 3) -> None:
    """Overwrites file with random bytes or zeros multiple times before deleting it."""
    if not os.path.exists(path) and not os.path.islink(path):
        return

    if os.path.isdir(path) and not os.path.islink(path):
        for root, dirs, files in os.walk(path, topdown=False):
            for file in files:
                filepath = os.path.join(root, file)
                try:
                    wipe_path(filepath, passes)
                except Exception:
                    pass
            for dir_name in dirs:
                dirpath = os.path.join(root, dir_name)
                try:
                    os.rmdir(dirpath)
                except Exception:
                    pass
        try:
            os.rmdir(path)
        except Exception:
            pass
    else:
        try:
            if not os.path.islink(path):
                size = os.path.getsize(path)
                if size > 0:
                    with open(path, "r+b") as f:
                        for p in range(passes):
                            f.seek(0)
                            bytes_written = 0
                            while bytes_written < size:
                                chunk_size = min(65536, size - bytes_written)
                                if p % 2 == 0:
                                    chunk = os.urandom(chunk_size)
                                else:
                                    chunk = b'\x00' * chunk_size
                                f.write(chunk)
                                bytes_written += chunk_size
                            f.flush()
                            os.fsync(f.fileno())
                # Truncate to 0
                with open(path, "wb") as f:
                    f.truncate(0)
            os.unlink(path)
        except Exception:
            # Fallback to standard delete if wipe fails
            try:
                if os.path.islink(path) or os.path.isfile(path):
                    os.unlink(path)
                elif os.path.isdir(path):
                    shutil.rmtree(path)
            except Exception:
                pass


def make_directory(path: str) -> FileOpResult:
    try:
        os.makedirs(path, exist_ok=False)
        return FileOpResult(True, f"Created: {path}")
    except FileExistsError:
        return FileOpResult(False, f"Already exists: {path}")
    except OSError as e:
        return FileOpResult(False, str(e))


def rename_file(old: str, new: str) -> FileOpResult:
    try:
        os.rename(old, new)
        return FileOpResult(True)
    except OSError as e:
        return FileOpResult(False, str(e))


def get_disk_usage(path: str) -> tuple[int, int, int]:
    """Returns (total, used, free) in bytes."""
    try:
        st = os.statvfs(path)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = total - st.f_bfree * st.f_frsize
        return total, used, free
    except OSError:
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
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def calc_dir_stats(path: str) -> tuple[int, int, int]:
    """Calculate detailed statistics for a directory tree.

    Returns (file_count, dir_count, total_size) for *path* and all
    its subdirectories.  Symlinks are not followed.
    """
    file_count = 0
    dir_count = 0
    total_size = 0
    dirs = [path]
    while dirs:
        current_dir = dirs.pop()
        try:
            with os.scandir(current_dir) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            dir_count += 1
                            dirs.append(entry.path)
                        else:
                            file_count += 1
                            total_size += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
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
