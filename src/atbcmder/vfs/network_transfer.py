import logging
import os
import posixpath
import shutil
import stat
import tempfile
import time
import uuid
from PySide6.QtCore import Signal

from atbcmder.core.config import Config
from atbcmder.core.copy_options import (
    RENAME_ANSWER_PREFIX,
    ConflictMode,
    CopyOptions,
    auto_rename_target,
    from_config,
    rename_answer_name,
)
from atbcmder.core.operation_log import LogCategory, LogStatus, log_operation
from atbcmder.core.base_transfer_worker import BaseTransferWorker
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.base_network import parse_vfs_url, BaseNetworkVFS, RemoteEntry
from atbcmder.vfs.exceptions import VFSTransferCancelledError
from atbcmder.vfs.remote_names import is_safe_remote_name, safe_local_child

logger = logging.getLogger(__name__)


class NetworkTransferWorker(BaseTransferWorker):
    progress = Signal(str, object, object)

    def __init__(
        self,
        sources: list[str],
        dest_dir: str,
        move: bool = False,
        overwrite: bool = False,
        options: CopyOptions | None = None,
        rename_to: str = "",
        dest_may_be_file: bool = False,
    ) -> None:
        super().__init__()
        self._sources = sources
        self._dest_dir = dest_dir
        self._move = move
        self._overwrite = overwrite
        self._rename_to = rename_to
        self._dest_may_be_file = dest_may_be_file
        self._buffer_size = Config().get("operations", "copy_buffer_size", default=1048576)

        # Advanced copy options (same pattern as CopyMoveWorker).
        self._options = options if options is not None else from_config()
        if overwrite and options is None:
            self._options.conflict_file = ConflictMode.OVERWRITE
        elif options is None:
            if not Config().get("operations", "confirm_overwrite", default=True):
                self._options.conflict_file = ConflictMode.OVERWRITE

        self._skipped_count = 0
        self._source_scan_cache: dict[tuple[int, str], tuple[int, int]] = {}
        self._always_overwrite = (
            self._overwrite or self._options.conflict_file == ConflictMode.OVERWRITE
        )
        self._always_skip = self._options.conflict_file == ConflictMode.SKIP

    def cancel(self) -> None:
        self._cancelled = True
        self._mutex.lock()
        self._wait_cond.wakeAll()
        self._mutex.unlock()
        self.resume()


    def resolve_conflict(self, resolution: str) -> None:
        self._mutex.lock()
        self._resolution = resolution
        self._wait_cond.wakeAll()
        self._mutex.unlock()

    def _check_pause_and_cancel(self) -> bool:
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

        name = os.path.basename(current_file.rstrip('/'))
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

    def _is_vfs(self, path: str) -> bool:
        return path.startswith("vfs://")

    def _get_vfs_and_path(self, path: str):
        if not self._is_vfs(path):
            return None, path
        parsed = parse_vfs_url(path)
        if not parsed:
            return None, path
        vfs = VFSSessionCache.get_or_connect(path)
        return vfs, parsed.path

    def _scan_sources(self) -> tuple[int, int]:
        total_files = 0
        total_bytes = 0

        for src in self._sources:
            if self._is_vfs(src):
                vfs, vfs_path = self._get_vfs_and_path(src)
                if not vfs:
                    continue
                f, b = self._scan_vfs_recursive(vfs, vfs_path)
                self._source_scan_cache[(id(vfs), vfs_path)] = (f, b)
                total_files += f
                total_bytes += b
            else:
                f, b = self._scan_local_recursive(src)
                total_files += f
                total_bytes += b

        return total_files, total_bytes

    def _record_skip(self, files: int = 1, bytes_count: int = 0) -> None:
        """Track a skipped item separately and shrink remaining progress totals."""
        self._skipped_count += files
        self._total_files = max(self._files_copied, self._total_files - files)
        self._total_bytes = max(self._bytes_copied, self._total_bytes - max(0, bytes_count))

    def _scan_local_recursive(self, path: str) -> tuple[int, int]:
        total_files = 0
        total_bytes = 0
        if not os.path.exists(path) and not os.path.islink(path):
            return 0, 0
        if os.path.islink(path):
            total_files += 1
            try:
                total_bytes += os.lstat(path).st_size
            except OSError as e:
                self._errors.append(f"Stat error {path}: {e}")
        elif os.path.isdir(path):
            for root, _, files in os.walk(path):
                for file in files:
                    filepath = os.path.join(root, file)
                    if os.path.islink(filepath):
                        total_files += 1
                        try:
                            total_bytes += os.lstat(filepath).st_size
                        except OSError as e:
                            self._errors.append(f"Stat error {filepath}: {e}")
                    else:
                        total_files += 1
                        try:
                            total_bytes += os.path.getsize(filepath)
                        except OSError as e:
                            self._errors.append(f"Stat error {filepath}: {e}")
        else:
            total_files += 1
            try:
                total_bytes += os.path.getsize(path)
            except OSError as e:
                self._errors.append(f"Stat error {path}: {e}")
        return total_files, total_bytes

    def _scan_vfs_recursive(self, vfs: BaseNetworkVFS, path: str) -> tuple[int, int]:
        total_files = 0
        total_bytes = 0
        try:
            stat_info = vfs.stat(path)
            if not stat_info:
                return 0, 0
            if stat_info.is_dir and not stat_info.is_link:
                entries = vfs.listdir(path)
                for entry in entries:
                    if not is_safe_remote_name(entry.name):
                        continue
                    child_path = path.rstrip('/') + '/' + entry.name
                    if entry.is_dir and not entry.is_link:
                        f, b = self._scan_vfs_recursive(vfs, child_path)
                        total_files += f
                        total_bytes += b
                    else:
                        total_files += 1
                        total_bytes += max(0, entry.size)
            else:
                total_files += 1
                total_bytes += max(0, stat_info.size)
        except Exception as e:
            self._errors.append(f"VFS stat error {path}: {e}")
        return total_files, total_bytes

    def _handle_conflict(
        self,
        src: str,
        dest: str,
        *,
        src_vfs: BaseNetworkVFS | None = None,
        dest_vfs: BaseNetworkVFS | None = None,
    ) -> tuple[str, str]:
        """Decide what to do with an existing target.

        ``src_vfs``/``dest_vfs`` are the VFS that ``src``/``dest`` live on, or
        ``None`` for a local path. Returns ``(action, path)`` where ``action`` is
        ``cancel``, ``skip``, ``overwrite`` (replace ``dest``) or ``new`` (write
        to ``path``, which is free: the copy was renamed or the old target was
        moved aside). Any answer that is not understood means skip.
        """
        if self._always_overwrite:
            return "overwrite", dest
        if self._always_skip:
            return "skip", dest

        mode = self._options.conflict_file
        if mode == ConflictMode.OVERWRITE:
            return "overwrite", dest
        if mode == ConflictMode.SKIP:
            return "skip", dest
        if mode == ConflictMode.OVERWRITE_OLDER:
            return ("overwrite" if self._source_is_newer(src, src_vfs, dest, dest_vfs) else "skip"), dest
        if mode == ConflictMode.RENAME_COPIED:
            return "new", self._free_name(dest, dest_vfs)
        if mode == ConflictMode.AUTO_RENAME_TARGET:
            return self._move_target_aside(dest, dest_vfs)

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
            return "cancel", dest

        resolution = self._resolution
        if resolution == "overwrite_all":
            self._always_overwrite = True
            return "overwrite", dest
        if resolution == "overwrite":
            return "overwrite", dest
        if resolution == "skip_all":
            self._always_skip = True
            return "skip", dest
        if resolution == "rename_copied":
            return "new", self._free_name(dest, dest_vfs)
        if resolution == "auto_rename":
            return self._move_target_aside(dest, dest_vfs)
        if isinstance(resolution, str) and resolution.startswith(RENAME_ANSWER_PREFIX):
            name = rename_answer_name(resolution)
            if name is None:
                return "new", self._free_name(dest, dest_vfs)
            if dest_vfs is None:
                candidate = os.path.join(os.path.dirname(dest), name)
            else:
                candidate = posixpath.join(posixpath.dirname(dest), name)
            if self._path_exists(candidate, dest_vfs):
                candidate = self._free_name(candidate, dest_vfs)
            return "new", candidate
        return "skip", dest

    def _path_exists(self, path: str, vfs: BaseNetworkVFS | None) -> bool:
        if vfs is None:
            return os.path.lexists(path)
        return self._vfs_exists(vfs, path)

    def _free_name(self, path: str, vfs: BaseNetworkVFS | None) -> str:
        """Next free ``name (N).ext`` beside ``path``."""
        if vfs is None:
            return auto_rename_target(path)
        parent = posixpath.dirname(path)
        base, ext = posixpath.splitext(posixpath.basename(path))
        idx = 1
        while True:
            candidate = posixpath.join(parent, f"{base} ({idx}){ext}")
            if not self._vfs_exists(vfs, candidate) or idx > 99999:
                return candidate
            idx += 1

    def _move_target_aside(self, dest: str, vfs: BaseNetworkVFS | None) -> tuple[str, str]:
        """Rename the existing target so the copy can take its name.

        On failure the target is left untouched and the file is skipped.
        """
        aside = self._free_name(dest, vfs)
        try:
            if vfs is None:
                os.rename(dest, aside)
                moved = True
            else:
                moved = bool(vfs.rename(dest, aside))
        except Exception as exc:
            self._errors.append(safe_tr("Cannot rename existing target '%s': %s", dest, exc))
            return "skip", dest
        if not moved:
            self._errors.append(safe_tr("Cannot rename existing target '%s': %s", dest, tr("rename failed")))
            return "skip", dest
        return "new", dest

    def _source_is_newer(
        self, src: str, src_vfs: BaseNetworkVFS | None, dest: str, dest_vfs: BaseNetworkVFS | None,
    ) -> bool:
        """True when the source is newer than the target, or the dates cannot be compared."""
        def _mtime(path: str, vfs: BaseNetworkVFS | None) -> float | None:
            try:
                if vfs is None:
                    try:
                        return os.path.getmtime(path)
                    except OSError:  # an unreadable timestamp counts as unknown
                        return os.lstat(path).st_mtime
                entry = vfs.stat(path)
                return entry.mtime if entry and entry.mtime else None
            except Exception:  # an unreadable timestamp counts as unknown
                return None

        src_mtime = _mtime(src, src_vfs)
        dest_mtime = _mtime(dest, dest_vfs)
        if src_mtime is None or dest_mtime is None:
            return True
        return src_mtime > dest_mtime

    @staticmethod
    def _is_valid_rename_name(name: str) -> bool:
        return is_safe_remote_name(name) and "\\" not in name

    @staticmethod
    def _is_local_self_or_descendant(src_path: str, target_path: str) -> bool:
        """True if *target_path* is *src_path* itself or lies inside it on local FS."""
        src = os.path.normcase(os.path.realpath(src_path))
        tgt = os.path.normcase(os.path.realpath(target_path))
        try:
            if os.path.commonpath([src, tgt]) == src:
                return True
        except ValueError:
            return False
        if os.path.exists(src_path):
            cur = os.path.abspath(target_path)
            while True:
                if os.path.exists(cur):
                    try:
                        if os.path.samefile(src_path, cur):
                            return True
                    except OSError:  # identity check is unanswerable; fall through to the normal path
                        pass
                parent = os.path.dirname(cur)
                if parent == cur:
                    break
                cur = parent
        return False

    def _resolve_dest_and_rename(
        self,
        dest_is_vfs: bool,
        dest_vfs: BaseNetworkVFS | None,
        dest_path: str,
    ) -> tuple[str, str, bool]:
        """Resolve effective target directory and optional single-source rename target."""
        effective_rename_to = self._rename_to
        if effective_rename_to:
            if not self._is_valid_rename_name(effective_rename_to):
                self._report_unsafe_name(self._dest_dir, effective_rename_to)
                return dest_path, "", False
            return dest_path, effective_rename_to, True

        if self._dest_may_be_file and len(self._sources) == 1:
            if dest_is_vfs:
                stripped = dest_path.rstrip("/")
                if stripped:
                    try:
                        dest_stat = dest_vfs.stat(dest_path) if dest_vfs else None
                    except Exception:
                        dest_stat = None
                    if not (dest_stat and dest_stat.is_dir):
                        parent = posixpath.dirname(stripped)
                        leaf = posixpath.basename(stripped)
                        if leaf and leaf not in (".", ".."):
                            dest_path = parent or "/"
                            effective_rename_to = leaf
            else:
                if not os.path.isdir(dest_path):
                    stripped = dest_path.rstrip("/\\")
                    parent = os.path.dirname(stripped)
                    leaf = os.path.basename(stripped)
                    if leaf and leaf not in (".", ".."):
                        dest_path = parent or "."
                        effective_rename_to = leaf

        if effective_rename_to and not self._is_valid_rename_name(effective_rename_to):
            self._report_unsafe_name(self._dest_dir, effective_rename_to)
            return dest_path, "", False

        return dest_path, effective_rename_to, True

    def run(self) -> None:
        # _paused is not reset: a pause requested before start must hold.
        self._bytes_copied = 0
        self._files_copied = 0
        self._skipped_count = 0
        self._source_scan_cache = {}
        self._total_paused_time = 0.0
        self._start_time = time.time()

        self._always_overwrite = (
            self._overwrite or self._options.conflict_file == ConflictMode.OVERWRITE
        )
        self._always_skip = self._options.conflict_file == ConflictMode.SKIP
        self._errors = []

        self._total_files, self._total_bytes = self._scan_sources()

        dest_is_vfs = self._is_vfs(self._dest_dir)
        dest_vfs, dest_path = self._get_vfs_and_path(self._dest_dir)

        if dest_is_vfs and not dest_vfs:
            message = tr("Failed to connect to destination VFS")
            log_operation(
                message,
                [LogCategory.FILESYSTEM_PLUGINS],
                LogStatus.ERROR,
            )
            self.finished.emit(False, message)
            return

        dest_path, effective_rename_to, dest_ok = self._resolve_dest_and_rename(
            dest_is_vfs, dest_vfs, dest_path,
        )
        if not dest_ok:
            msg = "\n".join(self._errors[:10])
            self.finished.emit(False, msg)
            return

        rename_kwargs = {"rename_to": effective_rename_to} if (effective_rename_to and len(self._sources) == 1) else {}

        for src in self._sources:
            if self._check_pause_and_cancel():
                self.finished.emit(False, "Cancelled")
                return

            try:
                previous_error_count = len(self._errors)
                src_is_vfs = self._is_vfs(src)
                src_vfs, src_path = self._get_vfs_and_path(src)

                if src_is_vfs and not src_vfs:
                    self._errors.append(f"Failed to connect to source VFS for {src}")
                    continue

                if not src_is_vfs and not dest_is_vfs:
                    self._transfer_local_to_local(src_path, dest_path, **rename_kwargs)
                elif src_is_vfs and not dest_is_vfs:
                    self._transfer_vfs_to_local(src_vfs, src_path, dest_path, **rename_kwargs)
                elif not src_is_vfs and dest_is_vfs:
                    self._transfer_local_to_vfs(src_path, dest_vfs, dest_path, **rename_kwargs)
                else:
                    self._transfer_vfs_to_vfs(src_vfs, src_path, dest_vfs, dest_path, **rename_kwargs)
                action = "Move file" if self._move else "Copy file"
                new_errors = self._errors[previous_error_count:]
                if new_errors:
                    log_operation(
                        f"{action} {src} -> {self._dest_dir}: {'; '.join(new_errors)}",
                        [LogCategory.FILESYSTEM_PLUGINS],
                        LogStatus.ERROR,
                    )
                else:
                    log_operation(
                        f"{action} {src} -> {self._dest_dir}",
                        [LogCategory.FILESYSTEM_PLUGINS],
                        LogStatus.SUCCESS,
                    )
            except Exception as e:
                self._errors.append(f"{os.path.basename(src)}: {e}")
                action = "Move file" if self._move else "Copy file"
                log_operation(
                    f"{action} {src} -> {self._dest_dir}: {e}",
                    [LogCategory.FILESYSTEM_PLUGINS],
                    LogStatus.ERROR,
                )

        if self._cancelled:
            self.finished.emit(False, "Cancelled")
            return

        if self._errors:
            msg = "\n".join(self._errors[:10])
            if len(self._errors) > 10:
                msg += f"\n... and {len(self._errors) - 10} more errors"
            self.finished.emit(False, msg)
        else:
            op = tr("Moved") if self._move else tr("Copied")
            self.finished.emit(True, safe_tr("%s %d item(s)", op, self._files_copied))

    def _copy_file_chunked(self, src: str, dest: str) -> bool:
        dest_parent = os.path.dirname(dest)
        if dest_parent:
            try:
                os.makedirs(dest_parent, exist_ok=True)
            except OSError as e:
                self._errors.append(f"Failed to create directory for {dest}: {e}")
                return False
            
        bytes_this_file = 0
        # Overwrites go to a sibling temp file that replaces the destination only
        # after the whole copy succeeded, so a failure never destroys the original.
        write_path = self._local_temp_path(dest) if os.path.lexists(dest) else dest
        replacing = write_path != dest
        try:
            with open(src, "rb") as fsrc:
                with open(write_path, "xb" if replacing else "wb") as fdst:
                    while True:
                        if self._check_pause_and_cancel():
                            fdst.close()
                            self._discard_temp(write_path)
                            self._bytes_copied -= bytes_this_file
                            return False

                        chunk = fsrc.read(self._buffer_size)
                        if not chunk:
                            break
                        fdst.write(chunk)

                        self._bytes_copied += len(chunk)
                        bytes_this_file += len(chunk)
                        self._emit_detailed_progress(src)
            if replacing:
                os.replace(write_path, dest)
            try:
                shutil.copystat(src, dest)
            except OSError:  # metadata/preallocation is best-effort; the data itself was written
                pass
            return True
        except OSError as e:
            self._bytes_copied -= bytes_this_file
            self._discard_temp(write_path)
            self._errors.append(safe_tr("Failed to copy '%s': %s", src, e))
            return False

    def _transfer_local_to_local(self, src: str, dest_dir: str, rename_to: str = ""):
        raw_name = os.path.basename(src.rstrip("/\\"))
        name = rename_to or raw_name
        dest = safe_local_child(dest_dir, name) if name else None
        if not name or dest is None:
            self._report_unsafe_name(src, name or src)
            return
        if os.path.isdir(src) and not os.path.islink(src):
            if self._is_local_self_or_descendant(src, dest):
                self._errors.append(
                    safe_tr("Cannot copy directory '%s' into itself or a subdirectory of itself", src)
                )
                return
        self._copy_or_move_local_recursive(src, dest, self._move)

    def _copy_or_move_local_recursive(self, src: str, dest: str, is_move: bool) -> bool:
        """Copy or move one local entry; True only when it transferred completely."""
        if self._check_pause_and_cancel():
            return False

        if os.path.islink(src):
            if os.path.lexists(dest):
                res, new_dest = self._handle_conflict(src, dest)
                if res == "cancel":
                    self.cancel()
                    return False
                if res == "skip":
                    try:
                        sz = os.lstat(src).st_size
                    except OSError:
                        sz = 0
                    self._record_skip(1, sz)
                    return False
                if res == "new":
                    dest = new_dest
                # overwrite: never delete a real directory to make room for a link.
                elif os.path.isdir(dest) and not os.path.islink(dest):
                    self._errors.append(safe_tr("Cannot replace directory '%s' with a symbolic link", dest))
                    return False
                else:
                    try:
                        os.unlink(dest)
                    except OSError as e:
                        self._errors.append(f"{dest}: {e}")
                        return False

            try:
                link_target = os.readlink(src)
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
                    return True
                return False
            except OSError as e:
                self._errors.append(f"{src}: {e}")
                return False

        elif os.path.isdir(src):
            try:
                os.makedirs(dest, exist_ok=True)
            except OSError as e:
                self._errors.append(f"{dest}: {e}")
                return False

            try:
                entries = list(os.scandir(src))
            except OSError as e:
                self._errors.append(f"{src}: {e}")
                return False

            complete = True
            for entry in entries:
                if self._check_pause_and_cancel():
                    return False
                child_dest = os.path.join(dest, entry.name)
                if not self._copy_or_move_local_recursive(entry.path, child_dest, is_move):
                    complete = False

            if self._cancelled:
                return False
            if is_move and complete:
                try:
                    os.rmdir(src)
                except OSError as e:
                    self._errors.append(safe_tr("Cannot remove directory '%s': %s", src, e))
                    return False
            return complete
        else:
            try:
                st = os.lstat(src)
            except OSError as e:
                self._errors.append(f"{src}: {e}")
                return False
            if not stat.S_ISREG(st.st_mode):
                self._errors.append(safe_tr("Skipped special file: %s", src))
                return False
            if os.path.lexists(dest):
                try:
                    same_file = os.path.samefile(src, dest)
                except OSError:
                    same_file = False
                if same_file:
                    self._errors.append(safe_tr("Cannot copy file '%s' onto itself", src))
                    return False
                if os.path.isdir(dest) and not os.path.islink(dest):
                    self._errors.append(
                        safe_tr("Cannot overwrite directory '%s' with non-directory '%s'", dest, src)
                    )
                    return False
                res, new_dest = self._handle_conflict(src, dest)
                if res == "cancel":
                    self.cancel()
                    return False
                if res == "skip":
                    self._record_skip(1, st.st_size)
                    return False
                dest = new_dest
                # overwrite: os.rename() and the staged chunked copy below both
                # replace the destination atomically, so it is not deleted up front.

            self._emit_detailed_progress(src)
            if is_move:
                try:
                    os.rename(src, dest)
                    if not self._cancelled:
                        self._files_copied += 1
                        try:
                            self._bytes_copied += os.path.getsize(dest)
                        except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                            pass
                        self._emit_detailed_progress(src)
                        return True
                    return False
                except OSError:
                    pass  # fallback to chunked copy and unlink

            success = self._copy_file_chunked(src, dest)
            if success and not self._cancelled:
                self._files_copied += 1
                self._emit_detailed_progress(src)
                if is_move:
                    try:
                        os.unlink(src)
                    except OSError as e:
                        self._errors.append(f"{src}: {e}")
                        return False
                return True
            return False

    def _transfer_vfs_to_local(
        self,
        vfs: BaseNetworkVFS,
        src_path: str,
        dest_dir: str,
        rename_to: str = "",
    ):
        raw_name = src_path.rstrip("/").split("/")[-1]
        if raw_name in (".", ".."):
            self._report_unsafe_name(src_path, raw_name)
            return
        name = rename_to or raw_name
        dest = safe_local_child(dest_dir, name) if name else None
        if not name or dest is None:
            self._report_unsafe_name(src_path, name or src_path)
            return
        self._copy_or_move_vfs_to_local_recursive(vfs, src_path, dest, self._move)

    def _copy_or_move_vfs_to_local_recursive(
        self, vfs: BaseNetworkVFS, src_path: str, dest: str, is_move: bool
    ) -> bool:
        """Copy or move one remote entry; True only when it transferred completely."""
        if self._check_pause_and_cancel():
            return False

        stat_info = vfs.stat(src_path)
        if not stat_info:
            self._errors.append(f"Cannot stat VFS path: {src_path}")
            return False

        if stat_info.is_dir and stat_info.is_link:
            self._report_dir_link(src_path)
            return False

        if stat_info.is_dir:
            try:
                os.makedirs(dest, exist_ok=True)
            except OSError as e:
                self._errors.append(f"Failed to create directory {dest}: {e}")
                return False

            entries = self._list_vfs_dir(vfs, src_path)
            if entries is None:
                return False
            complete = True
            for entry in entries:
                if entry.name in ('.', '..'):
                    continue
                child_dest = safe_local_child(dest, entry.name)
                if child_dest is None:
                    self._report_unsafe_name(src_path, entry.name)
                    complete = False
                    continue
                child_src = src_path.rstrip('/') + '/' + entry.name
                if not self._copy_or_move_vfs_to_local_recursive(vfs, child_src, child_dest, is_move):
                    complete = False
            if self._cancelled:
                return False
            # A move removes the source folder only when every child arrived.
            if is_move and complete and not vfs.rmdir(src_path):
                self._errors.append(f"Failed to rmdir: {src_path}")
                return False
            return complete

        if os.path.lexists(dest):
            if os.path.isdir(dest) and not os.path.islink(dest):
                self._report_type_mismatch(dest, src_path)
                return False
            res, new_dest = self._handle_conflict(src_path, dest, src_vfs=vfs)
            if res == "cancel":
                self.cancel()
                return False
            if res == "skip":
                self._record_skip(1, max(0, stat_info.size))
                return False
            if res == "new":
                dest = new_dest
            # overwrite: the file is replaced atomically after a successful download.

        initial_bytes = self._bytes_copied

        def _dl_cb(transferred: int, total: int) -> None:
            if self._check_pause_and_cancel():
                raise VFSTransferCancelledError("Transfer cancelled")
            self._bytes_copied = initial_bytes + transferred
            self._emit_detailed_progress(src_path)

        self._emit_detailed_progress(src_path)
        # Download to a sibling temp file so an existing destination survives failure.
        final_dest = dest
        dest = os.path.join(
            os.path.dirname(final_dest) or ".",
            f".{os.path.basename(final_dest)}.{uuid.uuid4().hex[:8]}.atbtmp",
        )
        try:
            success = vfs.download(src_path, dest, progress_callback=_dl_cb)
        except VFSTransferCancelledError:
            success = False
        except TypeError:
            success = vfs.download(src_path, dest)
        except Exception:
            self._discard_temp(dest)
            raise
        if success and not self._cancelled:
            try:
                os.replace(dest, final_dest)
            except OSError as e:
                self._errors.append(f"Failed to overwrite {final_dest}: {e}")
                success = False
        self._discard_temp(dest)
        if success and not self._cancelled:
            self._files_copied += 1
            self._bytes_copied = initial_bytes + max(0, stat_info.size)
            self._emit_detailed_progress(src_path)
            # A remote link is downloaded as its content; remove() drops the link itself.
            if is_move and not vfs.remove(src_path):
                self._errors.append(f"Failed to remove source: {src_path}")
                return False
            return True
        if not success and not self._cancelled:
            self._errors.append(safe_tr("Failed to download remote file: %s", src_path))
        return False

    def _report_unsafe_name(self, parent: str, name: str) -> None:
        """Record a remote entry skipped because its name would escape the destination."""
        self._errors.append(safe_tr("Skipped unsafe remote name: %s", f"{parent.rstrip('/')}/{name!r}"))

    def _report_dir_link(self, path: str) -> None:
        """Record a symbolic link to a folder that was skipped instead of followed."""
        self._errors.append(safe_tr("Skipped symbolic link to a folder: %s", path))

    def _report_type_mismatch(self, dest: str, src: str) -> None:
        """Record a non-directory that would have replaced an existing directory."""
        self._errors.append(safe_tr("Cannot overwrite directory '%s' with non-directory '%s'", dest, src))

    def _list_vfs_dir(self, vfs: BaseNetworkVFS, path: str) -> list[RemoteEntry] | None:
        """List a remote folder, or record an error and return None when listing failed.

        Backends return ``[]`` on failure and set ``last_error``; a failed listing
        must never look like an empty folder that is then removed.
        """
        vfs.last_error = ""
        try:
            entries = vfs.listdir(path)
        except Exception as e:
            self._errors.append(safe_tr("Cannot list remote folder '%s': %s", path, e))
            return None
        error = getattr(vfs, "last_error", "")
        if error:
            self._errors.append(safe_tr("Cannot list remote folder '%s': %s", path, error))
            return None
        return entries

    @staticmethod
    def _discard_temp(path: str) -> None:
        try:
            os.unlink(path)
        except OSError:  # best-effort cleanup; the operation's own result is already reported
            pass

    @staticmethod
    def _local_temp_path(dest: str) -> str:
        return os.path.join(
            os.path.dirname(dest) or ".",
            f".{os.path.basename(dest)}.{uuid.uuid4().hex[:8]}.atbtmp",
        )

    def _call_upload(self, vfs: BaseNetworkVFS, local_path: str, remote_path: str, callback) -> bool:
        """Upload with progress when the backend supports it; a cancel returns False."""
        try:
            return bool(vfs.upload(local_path, remote_path, progress_callback=callback))
        except VFSTransferCancelledError:
            return False
        except TypeError:
            return bool(vfs.upload(local_path, remote_path))

    def _upload_replacing(
        self, vfs: BaseNetworkVFS, local_path: str, dest_path: str, callback, replace_existing: bool
    ) -> tuple[bool, str | None]:
        """Upload *local_path* to *dest_path*, keeping an existing remote file until
        the new one is complete.

        The data goes to a hidden sibling ``.atbtmp`` path first; only after it
        arrived intact is the old file removed and the temp renamed into place
        (remove-then-rename works both where rename refuses an existing target and
        where names may repeat). Returns ``(ok, error)``; ``error`` is a specific
        message for failures after the upload itself succeeded.
        """
        if not replace_existing:
            return self._call_upload(vfs, local_path, dest_path, callback), None

        parent, _, name = dest_path.rstrip("/").rpartition("/")
        temp_path = f"{parent}/.{name}.{uuid.uuid4().hex[:8]}.atbtmp"
        try:
            ok = self._call_upload(vfs, local_path, temp_path, callback)
        except BaseException:
            self._remove_remote_quietly(vfs, temp_path)
            raise
        if not ok or self._cancelled:
            self._remove_remote_quietly(vfs, temp_path)
            return False, None
        if not vfs.remove(dest_path):
            self._remove_remote_quietly(vfs, temp_path)
            return False, safe_tr("Cannot replace '%s': the existing file could not be removed", dest_path)
        try:
            renamed = vfs.rename(temp_path, dest_path)
        except Exception:
            renamed = False
        if not renamed:
            return False, safe_tr(
                "The new copy was uploaded as '%s' but could not be renamed to '%s'", temp_path, dest_path
            )
        return True, None

    @staticmethod
    def _remove_remote_quietly(vfs: BaseNetworkVFS, path: str) -> None:
        try:
            if vfs.stat(path):
                vfs.remove(path)
        except Exception:  # best-effort cleanup; the operation's own result is already reported
            logger.debug("Could not remove partial remote file %s", path, exc_info=True)

    def _vfs_exists(self, vfs: BaseNetworkVFS, path: str) -> bool:
        return vfs.stat(path) is not None

    def _transfer_local_to_vfs(
        self, src: str, vfs: BaseNetworkVFS, dest_dir: str, rename_to: str = "",
    ):
        name = rename_to or os.path.basename(src.rstrip("/\\"))
        if not is_safe_remote_name(name):
            self._report_unsafe_name(src, name or src)
            return
        dest_path = dest_dir.rstrip("/") + "/" + name
        self._copy_or_move_local_to_vfs_recursive(src, vfs, dest_path, self._move)

    def _remove_vfs_recursive(self, vfs: BaseNetworkVFS, path: str) -> bool:
        """Remove a remote entry; a symbolic link is removed itself, never its target."""
        stat_info = vfs.stat(path)
        if not stat_info:
            return False
        if stat_info.is_dir and not stat_info.is_link:
            entries = self._list_vfs_dir(vfs, path)
            if entries is None:
                return False
            ok = True
            for entry in entries:
                if entry.name in ('.', '..'):
                    continue
                if not is_safe_remote_name(entry.name):
                    ok = False
                    continue
                child_path = path.rstrip('/') + '/' + entry.name
                if not self._remove_vfs_recursive(vfs, child_path):
                    ok = False
            return ok and bool(vfs.rmdir(path))
        return bool(vfs.remove(path))

    def _copy_or_move_local_to_vfs_recursive(
        self, src: str, vfs: BaseNetworkVFS, dest_path: str, is_move: bool
    ) -> bool:
        """Copy or move one local entry; True only when it transferred completely."""
        if self._check_pause_and_cancel():
            return False
        replace_existing = False

        if os.path.islink(src):
            # Remote servers cannot store links: a link to a file is uploaded as its
            # content (a move unlinks only the link); anything else is never followed.
            if os.path.isdir(src) or not os.path.isfile(src):
                self._errors.append(safe_tr("Skipped symbolic link: %s", src))
                return False
        elif os.path.isdir(src):
            dest_stat = vfs.stat(dest_path)
            if dest_stat is None:
                if not vfs.mkdir(dest_path):
                    self._errors.append(f"Failed to create VFS directory: {dest_path}")
                    return False
            elif not dest_stat.is_dir:
                self._errors.append(
                    safe_tr("Cannot overwrite non-directory '%s' with directory '%s'", dest_path, src)
                )
                return False

            try:
                entries = list(os.scandir(src))
            except OSError as e:
                self._errors.append(f"{src}: {e}")
                return False

            complete = True
            for entry in entries:
                if self._check_pause_and_cancel():
                    return False
                child_dest = dest_path.rstrip('/') + '/' + entry.name
                if not self._copy_or_move_local_to_vfs_recursive(entry.path, vfs, child_dest, is_move):
                    complete = False
            if self._cancelled:
                return False
            # A move removes the source folder only when every child arrived.
            if is_move and complete:
                try:
                    os.rmdir(src)
                except OSError as e:
                    self._errors.append(f"Failed to rmdir local {src}: {e}")
                    return False
            return complete
        elif not os.path.isfile(src):
            self._errors.append(safe_tr("Skipped special file: %s", src))
            return False

        dest_stat = vfs.stat(dest_path)
        if dest_stat is not None:
            if dest_stat.is_dir and not dest_stat.is_link:
                self._report_type_mismatch(dest_path, src)
                return False
            res, new_dest = self._handle_conflict(src, dest_path, dest_vfs=vfs)
            if res == "cancel":
                self.cancel()
                return False
            if res == "skip":
                try:
                    sz = os.path.getsize(src)
                except OSError:
                    sz = 0
                self._record_skip(1, sz)
                return False
            if res == "new":
                dest_path = new_dest
            else:
                # overwrite: the remote file (or link) is only replaced once the
                # new upload is complete (see _upload_replacing).
                replace_existing = True

        initial_bytes = self._bytes_copied
        src_size = 0
        try:
            src_size = os.path.getsize(src)
        except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
            pass

        def _ul_cb(transferred: int, total: int) -> None:
            if self._check_pause_and_cancel():
                raise VFSTransferCancelledError("Transfer cancelled")
            self._bytes_copied = initial_bytes + transferred
            self._emit_detailed_progress(src)

        self._emit_detailed_progress(src)
        success, upload_error = self._upload_replacing(vfs, src, dest_path, _ul_cb, replace_existing)
        if success and not self._cancelled:
            self._files_copied += 1
            self._bytes_copied = initial_bytes + src_size
            self._emit_detailed_progress(src)

            if is_move:
                try:
                    os.unlink(src)
                except OSError as e:
                    self._errors.append(f"Failed to unlink {src}: {e}")
                    return False
            return True
        if not success and not self._cancelled:
            self._errors.append(upload_error or safe_tr("Failed to upload file to remote server: %s", dest_path))
        return False

    def _transfer_vfs_to_vfs(
        self,
        src_vfs: BaseNetworkVFS,
        src_path: str,
        dest_vfs: BaseNetworkVFS,
        dest_dir: str,
        rename_to: str = "",
    ):
        raw_name = src_path.rstrip("/").split("/")[-1]
        if raw_name in (".", ".."):
            self._report_unsafe_name(src_path, raw_name)
            return
        name = rename_to or raw_name
        if not is_safe_remote_name(name):
            self._report_unsafe_name(src_path, name or src_path)
            return
        dest_path = dest_dir.rstrip("/") + "/" + name

        if src_vfs is dest_vfs:
            src_norm = posixpath.normpath("/" + src_path.strip("/"))
            dest_norm = posixpath.normpath("/" + dest_path.strip("/"))
            if src_norm == dest_norm:
                # The "existing destination" is the source itself: overwriting it
                # would delete the very file being transferred.
                if self._move:
                    self._errors.append(safe_tr("Cannot move '%s' onto itself", src_path))
                else:
                    self._errors.append(safe_tr("Cannot copy file '%s' onto itself", src_path))
                return
            if dest_norm.startswith(src_norm.rstrip("/") + "/"):
                self._errors.append(
                    safe_tr("Cannot copy directory '%s' into itself or a subdirectory of itself", src_path)
                )
                return

        if src_vfs is dest_vfs and self._move:
            self._move_within_vfs(src_vfs, src_path, dest_path)
        else:
            self._copy_or_move_vfs_to_vfs_recursive(src_vfs, src_path, dest_vfs, dest_path, self._move)

    def _move_within_vfs(self, vfs: BaseNetworkVFS, src_path: str, dest_path: str) -> None:
        """Move by server-side rename; an overwritten target is deleted only afterwards."""
        aside: str | None = None
        src_stat: RemoteEntry | None = None
        dst_stat = vfs.stat(dest_path)
        if dst_stat is not None:
            src_stat = vfs.stat(src_path)
            if src_stat is None:
                self._errors.append(f"Cannot stat source VFS path: {src_path}")
                return
            src_is_dir = src_stat.is_dir and not src_stat.is_link
            dst_is_dir = dst_stat.is_dir and not dst_stat.is_link
            if dst_is_dir and not src_is_dir:
                self._report_type_mismatch(dest_path, src_path)
                return
            if src_is_dir and not dst_is_dir:
                self._errors.append(
                    safe_tr("Cannot overwrite non-directory '%s' with directory '%s'", dest_path, src_path)
                )
                return
            res, new_dest = self._handle_conflict(src_path, dest_path, src_vfs=vfs, dest_vfs=vfs)
            if res == "cancel":
                self.cancel()
                return
            if res == "skip":
                cached = self._source_scan_cache.get((id(vfs), src_path))
                if cached is not None:
                    f, b = cached
                elif not src_is_dir:
                    f, b = 1, max(0, src_stat.size)
                else:
                    f, b = self._scan_vfs_recursive(vfs, src_path)
                self._record_skip(f, b)
                return
            if res == "new":
                dest_path = new_dest
            else:
                # overwrite: park the target under a hidden name until the rename succeeded.
                parent, _, base = dest_path.rstrip('/').rpartition('/')
                aside = f"{parent}/.{base}.{uuid.uuid4().hex[:8]}.atbold"
                try:
                    parked = bool(vfs.rename(dest_path, aside))
                except Exception:
                    parked = False
                if not parked:
                    self._errors.append(
                        safe_tr("Cannot replace '%s': the existing item could not be moved aside", dest_path)
                    )
                    return

        self._emit_detailed_progress(src_path)
        try:
            success = bool(vfs.rename(src_path, dest_path))
        except Exception:
            success = False
        if not success:
            self._errors.append(f"Failed to rename {src_path} to {dest_path}")
            if aside is not None:
                try:
                    restored = bool(vfs.rename(aside, dest_path))
                except Exception:
                    restored = False
                if not restored:
                    self._errors.append(safe_tr("The existing item '%s' was kept as '%s'", dest_path, aside))
            return
        if aside is not None and not self._remove_vfs_recursive(vfs, aside):
            self._errors.append(safe_tr("The replaced item '%s' could not be removed and was kept as '%s'", dest_path, aside))
        if not self._cancelled:
            cached = self._source_scan_cache.get((id(vfs), src_path))
            if cached is not None:
                f, b = cached
            elif src_stat is not None:
                f = 1
                b = 0 if (src_stat.is_dir and not src_stat.is_link) else max(0, src_stat.size)
            else:
                st = vfs.stat(dest_path)
                f = 1
                b = max(0, st.size) if (st and not st.is_dir) else 0
            self._files_copied += f
            self._bytes_copied += b
            self._emit_detailed_progress(src_path)

    def _copy_or_move_vfs_to_vfs_recursive(
        self,
        src_vfs: BaseNetworkVFS,
        src_path: str,
        dest_vfs: BaseNetworkVFS,
        dest_path: str,
        is_move: bool,
    ) -> bool:
        """Copy or move one remote entry to another VFS; True only when complete."""
        if self._check_pause_and_cancel():
            return False
        replace_existing = False

        stat_info = src_vfs.stat(src_path)
        if not stat_info:
            self._errors.append(f"Cannot stat source VFS path: {src_path}")
            return False

        if stat_info.is_dir and stat_info.is_link:
            self._report_dir_link(src_path)
            return False

        if stat_info.is_dir:
            dest_stat = dest_vfs.stat(dest_path)
            if dest_stat is None:
                if not dest_vfs.mkdir(dest_path):
                    self._errors.append(f"Failed to create VFS directory: {dest_path}")
                    return False
            elif not dest_stat.is_dir:
                self._errors.append(
                    safe_tr("Cannot overwrite non-directory '%s' with directory '%s'", dest_path, src_path)
                )
                return False
            entries = self._list_vfs_dir(src_vfs, src_path)
            if entries is None:
                return False
            complete = True
            for entry in entries:
                if entry.name in ('.', '..'):
                    continue
                if not is_safe_remote_name(entry.name):
                    self._report_unsafe_name(src_path, entry.name)
                    complete = False
                    continue
                child_src = src_path.rstrip('/') + '/' + entry.name
                child_dest = dest_path.rstrip('/') + '/' + entry.name
                if not self._copy_or_move_vfs_to_vfs_recursive(src_vfs, child_src, dest_vfs, child_dest, is_move):
                    complete = False
            if self._cancelled:
                return False
            # A move removes the source folder only when every child arrived.
            if is_move and complete and not src_vfs.rmdir(src_path):
                self._errors.append(f"Failed to rmdir source VFS path: {src_path}")
                return False
            return complete

        dst_stat = dest_vfs.stat(dest_path)
        if dst_stat is not None:
            if dst_stat.is_dir and not dst_stat.is_link:
                self._report_type_mismatch(dest_path, src_path)
                return False
            res, new_dest = self._handle_conflict(src_path, dest_path, src_vfs=src_vfs, dest_vfs=dest_vfs)
            if res == "cancel":
                self.cancel()
                return False
            if res == "skip":
                self._record_skip(1, max(0, stat_info.size))
                return False
            if res == "new":
                dest_path = new_dest
            else:
                # overwrite: the remote file (or link) is only replaced once the
                # new upload is complete (see _upload_replacing).
                replace_existing = True

        # Download to temp, upload to dest
        self._emit_detailed_progress(src_path)
        tmp_dir = Config().get("network", "temp_dir", default=None)
        if not tmp_dir:
            tmp_dir = tempfile.gettempdir()
        try:
            os.makedirs(tmp_dir, exist_ok=True)
        except OSError as e:
            self._errors.append(f"Failed to create temp dir {tmp_dir}: {e}")
            return False

        with tempfile.NamedTemporaryFile(delete=False, dir=tmp_dir) as tmp_file:
            tmp_path = tmp_file.name

        initial_bytes = self._bytes_copied
        file_size = max(0, stat_info.size)

        def _dl_cb(transferred: int, total: int) -> None:
            if self._check_pause_and_cancel():
                raise VFSTransferCancelledError("Transfer cancelled")
            self._bytes_copied = initial_bytes + (transferred // 2)
            self._emit_detailed_progress(src_path)

        def _ul_cb(transferred: int, total: int) -> None:
            if self._check_pause_and_cancel():
                raise VFSTransferCancelledError("Transfer cancelled")
            self._bytes_copied = initial_bytes + (file_size // 2) + (transferred // 2)
            self._emit_detailed_progress(src_path)

        try:
            try:
                dl_ok = src_vfs.download(src_path, tmp_path, progress_callback=_dl_cb)
            except VFSTransferCancelledError:
                dl_ok = False
            except TypeError:
                dl_ok = src_vfs.download(src_path, tmp_path)

            if not dl_ok:
                if not self._cancelled:
                    self._errors.append(safe_tr("Failed to download remote file: %s", src_path))
                return False
            if self._check_pause_and_cancel():
                return False
            ul_ok, upload_error = self._upload_replacing(
                dest_vfs, tmp_path, dest_path, _ul_cb, replace_existing
            )
            if not ul_ok:
                if not self._cancelled:
                    self._errors.append(
                        upload_error or safe_tr("Failed to upload file to remote server: %s", dest_path)
                    )
                return False
            if self._cancelled:
                return False
            self._files_copied += 1
            self._bytes_copied = initial_bytes + file_size
            self._emit_detailed_progress(src_path)
            if is_move and not src_vfs.remove(src_path):
                self._errors.append(f"Failed to remove source: {src_path}")
                return False
            return True
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass
