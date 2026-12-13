"""
StreamCopyWorker: Streaming file transfer worker based on fsspec Virtual File System.
Supports chunked reading/writing for large files across local and network VFS implementations.
"""

from __future__ import annotations

import logging
import errno
import ftplib
import os
import posixpath
import tempfile
import time
import uuid
from typing import Any, Callable, Iterator, Optional, TYPE_CHECKING

from PySide6.QtCore import QObject, Signal
from fsspec.implementations.zip import ZipFileSystem

from atbcmder.vfs.ftp_fsspec import ATBFTPFileSystem
from atbcmder.vfs.remote_names import is_safe_remote_name
from atbcmder.vfs.vfs_manager import VFSManager
from atbcmder.core.base_transfer_worker import BaseTransferWorker
from atbcmder.core.config import Config
from atbcmder.core.copy_options import RENAME_ANSWER_PREFIX, CopyOptions, ConflictMode, from_config, rename_answer_name
from atbcmder.core.i18n import safe_tr, tr

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from fsspec.spec import AbstractFileSystem

class CancelledError(Exception):
    pass


def _walk_reporting(
    fs: AbstractFileSystem,
    root: str,
    on_error: Callable[[str, Exception], None],
) -> Iterator[tuple[str, list[str], dict[str, dict]]]:
    """Walk ``root`` top-down like ``fs.walk`` but report every unlistable directory.

    fsspec's ``walk`` drops unreadable subdirectories silently: ``on_error`` is not forwarded to
    its recursive calls, so a callable only sees a failure on the root. Yields
    ``(dir_path, subdir_names, files)`` where ``files`` maps entry names to their info dicts.
    """
    path = fs._strip_protocol(root).rstrip("/") or fs._strip_protocol(root)
    try:
        listing = fs.ls(path, detail=True)
    except Exception as exc:  # backends raise arbitrary types; all mean "not listed"
        on_error(path, exc)
        return
    sub_dirs: dict[str, str] = {}
    files: dict[str, dict] = {}
    for info in listing:
        pathname = str(info.get("name", "")).rstrip("/")
        if not pathname or pathname == path:
            continue
        name = pathname.rsplit("/", 1)[-1]
        if not is_safe_remote_name(name):
            on_error(pathname, ValueError(f"Skipped unsafe remote name: {name!r}"))
            continue
        if info.get("type") == "directory":
            sub_dirs[name] = pathname
        else:
            files[name] = info
    yield path, list(sub_dirs), files
    for full in sub_dirs.values():
        yield from _walk_reporting(fs, full, on_error)


def _copyable_file_info(fs: AbstractFileSystem, path: str, info: dict) -> bool:
    """True when ``path`` can be streamed: a regular file, or a link that resolves to one.

    FIFOs, sockets, devices, dangling links and links to directories report a type other than
    ``"file"``; opening a FIFO blocks forever, so such entries must never reach ``open()``.
    """
    if info.get("type") == "file" and not info.get("islink"):
        return True
    if "type" not in info:
        # Backend that does not report entry types: ask it directly rather than refuse the file.
        try:
            return bool(fs.isfile(path))
        except Exception:  # an unanswerable type check means 'not a copyable file'
            return False
    if info.get("islink") or info.get("type") == "link":
        try:
            target = fs.info(path)  # follows the link
        except Exception:  # a dangling link is just "not copyable"
            return False
        return target.get("type") == "file"
    return False


def _is_local_fs(fs: Any) -> bool:
    """Check if filesystem represents a local OS filesystem."""
    proto = getattr(fs, "protocol", None)
    if proto == "file":
        return True
    if isinstance(proto, (list, tuple)) and "file" in proto:
        return True
    return fs.__class__.__name__ == "LocalFileSystem"


def _same_backend(a: Any, b: Any) -> bool:
    """Whether two filesystems address the same backend (same instance or same cloud driver)."""
    if a is None or b is None:
        return False
    if a is b:
        return True
    driver = getattr(a, "driver", None)
    return driver is not None and driver is getattr(b, "driver", None)


def _staging_path(dst_path: str) -> str:
    """Sibling temporary path used to stage a local destination before atomic replace."""
    return os.path.join(
        os.path.dirname(dst_path) or ".",
        f".{os.path.basename(dst_path)}.{uuid.uuid4().hex[:8]}.atbtmp",
    )


def _replace_staged(write_path: str, dst_path: str) -> None:
    """Carry over the existing target's permissions, then atomically swap the staged file in."""
    try:
        os.chmod(write_path, os.stat(dst_path).st_mode & 0o7777)
    except OSError:  # metadata/preallocation is best-effort; the data itself was written
        pass
    os.replace(write_path, dst_path)


def _remote_exists(fs: AbstractFileSystem, path: str) -> bool:
    """Whether a remote path exists; an unanswerable check counts as "exists"."""
    try:
        return bool(fs.exists(path))
    except Exception:  # unanswerable: assume it exists so nothing is overwritten
        return True


def _remote_staging_path(dst_path: str) -> str:
    """Sibling temporary path on the remote side of a staged overwrite."""
    return posixpath.join(
        posixpath.dirname(dst_path),
        f".{posixpath.basename(dst_path)}.{uuid.uuid4().hex[:8]}.atbtmp",
    )


def _remove_remote_quietly(fs: AbstractFileSystem, path: str) -> None:
    try:
        if fs.exists(path):
            fs.rm(path)
    except Exception:  # best-effort cleanup; the operation's own result is already reported
        logger.debug("Could not remove remote temp file %s", path, exc_info=True)


def _replace_staged_remote(fs: AbstractFileSystem, staged: str, dst_path: str) -> None:
    """Swap a fully written remote temp file in place of an existing target.

    Many remote backends refuse to rename onto an existing file, so the original
    is moved to a backup name first and restored if the final rename fails.
    """
    backup = _remote_staging_path(dst_path)
    fs.mv(dst_path, backup)
    try:
        fs.mv(staged, dst_path)
    except BaseException:
        try:
            fs.mv(backup, dst_path)
        except Exception:
            logger.error("Could not restore %s from backup %s", dst_path, backup, exc_info=True)
        raise
    _remove_remote_quietly(fs, backup)
    if hasattr(fs, "invalidate_cache"):
        try:
            fs.invalidate_cache(posixpath.dirname(dst_path))
        except Exception as exc:
            logger.debug("Cache invalidation failed for %s: %s", dst_path, exc)  # cache invalidation is best-effort


def _is_zip_to_local(src_fs: AbstractFileSystem, dst_fs: AbstractFileSystem) -> bool:
    """Whether copying uses a temporary local file to protect the destination."""
    return isinstance(src_fs, ZipFileSystem) and _is_local_fs(dst_fs)


def _copy_zip_to_local(
    src_fs: AbstractFileSystem,
    src_path: str,
    dst_path: str,
    chunk_size: int,
    progress_callback: Optional[Callable[[int], None]],
) -> None:
    """Replace the target only after the complete ZIP member is read successfully."""
    with tempfile.TemporaryDirectory(
        prefix=".atbcmder-", dir=os.path.dirname(dst_path) or ".",
    ) as staging_dir:
        temporary_path = os.path.join(staging_dir, "payload")
        # The private directory protects partial content; wb retains normal umask.
        with src_fs.open(src_path, "rb") as sf, open(temporary_path, "wb") as df:
            while True:
                chunk = sf.read(chunk_size)
                if not chunk:
                    break
                df.write(chunk)
                if progress_callback:
                    progress_callback(len(chunk))
        try:
            existing_mode = os.stat(dst_path).st_mode & 0o777
        except FileNotFoundError:
            pass
        else:
            os.chmod(temporary_path, existing_mode)
        if progress_callback:
            progress_callback(0)
        os.replace(temporary_path, dst_path)


def stream_copy_file(
    src_fs: AbstractFileSystem,
    src_path: str,
    dst_fs: AbstractFileSystem,
    dst_path: str,
    chunk_size: int = 1024 * 1024,
    progress_callback: Optional[Callable[[int], None]] = None,
) -> None:
    """
    Copy a single file from src_fs at src_path to dst_fs at dst_path in streaming chunks.
    Optimizes with direct driver upload/download when one side is local and the other is a Cloud VFS.
    """
    dst_dir = posixpath.dirname(dst_path)
    if dst_dir and not dst_fs.exists(dst_dir):
        dst_fs.makedirs(dst_dir, exist_ok=True)

    is_src_local = _is_local_fs(src_fs)
    is_dst_local = _is_local_fs(dst_fs)

    if _is_zip_to_local(src_fs, dst_fs):
        _copy_zip_to_local(src_fs, src_path, dst_path, chunk_size, progress_callback)
        return

    # Fast-path 1: Direct upload from local filesystem to Cloud VFS driver
    if is_src_local and hasattr(dst_fs, "driver") and hasattr(dst_fs.driver, "upload"):
        last_offset = 0
        cancelled = False

        def upload_progress(current_bytes: int, total_bytes: int) -> None:
            nonlocal last_offset, cancelled
            delta = current_bytes - last_offset
            if delta > 0:
                last_offset = current_bytes
                if progress_callback:
                    try:
                        progress_callback(delta)
                    except CancelledError:
                        cancelled = True
                        raise

        ok = dst_fs.driver.upload(src_path, dst_path, progress_callback=upload_progress if progress_callback else None)
        if cancelled:
            raise CancelledError()
        if not ok:
            err = getattr(dst_fs.driver, "last_error", "") or tr("upload failed")
            raise OSError(f"{tr('Failed to upload file:')} {src_path} -> {dst_path}: {err}")
        if hasattr(dst_fs, "invalidate_cache"):
            dst_fs.invalidate_cache(posixpath.dirname(dst_path))
        return

    # Fast-path 2: Direct download from Cloud VFS driver to local filesystem
    if is_dst_local and hasattr(src_fs, "driver") and hasattr(src_fs.driver, "download"):
        last_offset = 0
        cancelled = False

        def download_progress(current_bytes: int, total_bytes: int) -> None:
            nonlocal last_offset, cancelled
            delta = current_bytes - last_offset
            if delta > 0:
                last_offset = current_bytes
                if progress_callback:
                    try:
                        progress_callback(delta)
                    except CancelledError:
                        cancelled = True
                        raise

        # Download into a sibling temp file so a failed or cancelled download
        # never corrupts a pre-existing local target.
        write_path = _staging_path(dst_path)
        try:
            ok = src_fs.driver.download(
                src_path, write_path, progress_callback=download_progress if progress_callback else None,
            )
            if cancelled:
                raise CancelledError()
            if not ok:
                err = getattr(src_fs.driver, "last_error", "") or tr("download failed")
                raise OSError(f"{tr('Failed to download file:')} {src_path} -> {dst_path}: {err}")
            _replace_staged(write_path, dst_path)
        except BaseException:
            try:
                os.unlink(write_path)
            except OSError:  # best-effort cleanup; the operation's own result is already reported
                pass
            raise
        return

    # Guard against copying file onto itself (opening dst with "wb" would truncate src).
    # The decision is made as a boolean so it never depends on translated message text.
    is_same_file = False
    if is_src_local and is_dst_local:
        try:
            is_same_file = (
                os.path.exists(src_path)
                and os.path.exists(dst_path)
                and os.path.samefile(src_path, dst_path)
            )
        except OSError:
            is_same_file = False
    elif _same_backend(src_fs, dst_fs) and posixpath.normpath(src_path.strip("/")) == posixpath.normpath(dst_path.strip("/")):
        is_same_file = True
    if is_same_file:
        raise OSError(safe_tr("Cannot copy file '%s' onto itself", src_path))

    # Destinations are written to a sibling temp file and swapped in, so a
    # mid-copy failure never destroys an existing target. A new remote target
    # is written in place; the worker removes it if the copy fails.
    if is_dst_local:
        write_path = _staging_path(dst_path)
    elif _remote_exists(dst_fs, dst_path):
        write_path = _remote_staging_path(dst_path)
    else:
        write_path = dst_path
    try:
        # FTP <-> local: one plain RETR/STOR per file, so servers without REST work (#411).
        if is_dst_local and isinstance(src_fs, ATBFTPFileSystem):
            src_fs.download_file(src_path, write_path, progress_callback)
        elif is_src_local and isinstance(dst_fs, ATBFTPFileSystem):
            dst_fs.upload_file(src_path, write_path, progress_callback)
        else:
            with src_fs.open(src_path, "rb") as sf, dst_fs.open(write_path, "wb") as df:
                while True:
                    chunk = sf.read(chunk_size)
                    if not chunk:
                        break
                    df.write(chunk)
                    if progress_callback:
                        progress_callback(len(chunk))
        if is_dst_local:
            _replace_staged(write_path, dst_path)
        elif write_path != dst_path:
            _replace_staged_remote(dst_fs, write_path, dst_path)
    except BaseException:
        if write_path != dst_path:
            if is_dst_local:
                try:
                    os.unlink(write_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass
            else:
                _remove_remote_quietly(dst_fs, write_path)
        raise



class StreamCopyWorker(BaseTransferWorker):
    """
    Background worker thread performing streaming file/directory copies or moves across VFS backends.
    Supports conflict detection (overwrite/skip/auto-rename) via Qt signals.
    """

    progress_updated = Signal(object, object, str)  # Legacy support for calculating phase
    operation_completed = Signal(bool, str)   # (success, message)
    operation_failed = Signal(str)            # (error_msg)

    def __init__(
        self,
        sources: list[str],
        dest_dir: str,
        is_move: bool = False,
        chunk_size: int = 1024 * 1024,
        options: Optional[CopyOptions] = None,
        parent: Optional[QObject] = None,
        rename_to: str = "",
        dest_may_be_file: bool = False,
    ) -> None:
        super().__init__(parent)
        self.sources = sources
        self.dest_dir = dest_dir
        self.is_move = is_move
        self.chunk_size = chunk_size or Config().get("operations", "copy_buffer_size", default=1048576)
        self.options = options or from_config()
        self.rename_to = rename_to
        self.dest_may_be_file = dest_may_be_file
        self._always_overwrite = False
        self._always_skip = False
        self._copy_errors = 0
        # Targets that already existed and are being overwritten in place; never
        # delete these on failure, since that would destroy the user's original file.
        self._overwritten_targets: set[str] = set()
        
        # Caches to drastically reduce network overhead for VFS during batch copies
        self._dir_ls_cache: dict[str, set[str]] = {}
        self._created_dirs: set[str] = set()
        # This copy's own connection to each FTP server, by id() of the panels' shared instance.
        self._ftp_connections: dict[int, tuple[ATBFTPFileSystem, ATBFTPFileSystem]] = {}

    def resolve_conflict(self, resolution: str) -> None:
        """Called by UI thread to resolve a file conflict."""
        self.wake_for_conflict(resolution)

    @staticmethod
    def _is_same_target(
        src_fs: AbstractFileSystem | None,
        src_path: str,
        dst_fs: AbstractFileSystem,
        target_path: str,
    ) -> bool:
        is_dst_local = _is_local_fs(dst_fs)
        is_src_local = _is_local_fs(src_fs) if src_fs is not None else is_dst_local
        if is_src_local and is_dst_local:
            try:
                return (
                    os.path.exists(src_path)
                    and os.path.exists(target_path)
                    and os.path.samefile(src_path, target_path)
                )
            except OSError:  # identity check is unanswerable; fall through to the normal path
                return False
        if (src_fs is None or _same_backend(src_fs, dst_fs)) and not is_src_local and not is_dst_local:
            return posixpath.normpath(src_path.strip("/")) == posixpath.normpath(target_path.strip("/"))
        return False

    @staticmethod
    def _is_self_or_descendant(
        src_fs: AbstractFileSystem,
        src_path: str,
        dst_fs: AbstractFileSystem,
        target_path: str,
    ) -> bool:
        """True if *target_path* is *src_path* itself or lies inside it (same backend only)."""
        if _is_local_fs(src_fs) and _is_local_fs(dst_fs):
            src = os.path.normcase(os.path.realpath(src_path))
            tgt = os.path.normcase(os.path.realpath(target_path))
            try:
                if os.path.commonpath([src, tgt]) == src:
                    return True
            except ValueError:  # different drives on Windows
                return False
            # On macOS APFS (case-insensitive), os.path.normcase is a no-op and realpath
            # preserves input casing; walk existing ancestors and check os.path.samefile.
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
        if not _same_backend(src_fs, dst_fs):
            return False
        src = posixpath.normpath("/" + src_path.strip("/"))
        tgt = posixpath.normpath("/" + target_path.strip("/"))
        return tgt == src or tgt.startswith(src.rstrip("/") + "/")

    def _remove_moved_sources(
        self,
        src_fs: AbstractFileSystem,
        moved_files: list[str],
        walked_dirs: list[str],
    ) -> None:
        """Delete only successfully moved source files, then prune empty source dirs deepest-first."""
        for path in moved_files:
            try:
                src_fs.rm(path)
            except Exception as e:
                self.operation_failed.emit(tr("Error deleting file: ") + str(e))
        for d in sorted(set(walked_dirs), key=lambda p: p.rstrip("/").count("/"), reverse=True):
            try:
                if src_fs.isdir(d) and not src_fs.ls(d, detail=False):
                    src_fs.rmdir(d)
            except Exception as exc:
                logger.debug("Skipping directory prune for %s: %s", d, exc)  # Non-empty or backend without real directories: leave in place

    def _remove_incomplete_copy(
        self,
        src_fs: AbstractFileSystem,
        dst_fs: AbstractFileSystem,
        dst_path: str,
        src_path: str | None = None,
    ) -> None:
        """Remove a partial target created by this transfer.

        Local destinations are staged in a temp file that cleans up after itself, and
        targets that existed before the transfer are never deleted.
        """
        if _is_local_fs(dst_fs) or dst_path in self._overwritten_targets:
            return
        if src_path is not None and self._is_same_target(src_fs, src_path, dst_fs, dst_path):
            return
        try:
            if dst_fs.exists(dst_path):
                dst_fs.rm(dst_path)
        except Exception:  # best-effort cleanup; the operation's own result is already reported
            logger.debug("Could not remove partial destination %s", dst_path, exc_info=True)

    @staticmethod
    def _target_exists(dst_fs: AbstractFileSystem, path: str) -> bool:
        if _is_local_fs(dst_fs):
            return os.path.lexists(path)
        return bool(dst_fs.exists(path))

    def _auto_rename_vfs_path(self, dst_fs: AbstractFileSystem, path: str) -> str:
        dir_name = posixpath.dirname(path)
        base_name = posixpath.basename(path)
        name, ext = posixpath.splitext(base_name)
        counter = 1
        new_path = f"{dir_name.rstrip('/')}/{name} ({counter}){ext}"
        while self._target_exists(dst_fs, new_path):
            counter += 1
            new_path = f"{dir_name.rstrip('/')}/{name} ({counter}){ext}"
        return new_path

    def _rename_answer_vfs_path(self, dst_fs: AbstractFileSystem, target_path: str, answer: str) -> str:
        """Target for a ``rename:<name>`` answer: the new name in the target's folder, never an existing file."""
        name = rename_answer_name(answer)
        if name is None:
            return self._auto_rename_vfs_path(dst_fs, target_path)
        candidate = posixpath.join(posixpath.dirname(target_path), name)
        if self._target_exists(dst_fs, candidate):
            return self._auto_rename_vfs_path(dst_fs, candidate)
        return candidate

    def _should_copy_file(
        self,
        src_path: str,
        dst_fs: AbstractFileSystem,
        target_path: str,
        src_fs: AbstractFileSystem | None = None,
    ) -> tuple[bool, str]:
        """Check if destination file exists and handle conflict resolution. Returns (should_copy, final_dst_path)."""
        def _safe_exists(fs: AbstractFileSystem, path: str) -> bool:
            if _is_local_fs(fs):
                return os.path.lexists(path)

            parent = fs._parent(path)
            target_norm = path.strip("/")
            
            # Use cached ls if available to avoid O(N) network calls per file
            if parent not in self._dir_ls_cache:
                if hasattr(fs, "invalidate_cache"):
                    try:
                        fs.invalidate_cache(parent)
                    except Exception as exc:
                        logger.debug("Cache invalidation failed for %s: %s", parent, exc)  # cache invalidation is best-effort
                try:
                    entries = fs.ls(parent, detail=False)
                except Exception:
                    # A failed listing says nothing about the target: ask directly,
                    # and assume it exists if even that fails (never "absent").
                    logger.debug("Listing %s failed; checking %s directly", parent, path, exc_info=True)
                    try:
                        return bool(fs.exists(path))
                    except Exception:  # unanswerable: assume it exists so nothing is overwritten
                        return True
                self._dir_ls_cache[parent] = {e.strip("/") for e in entries}

            return target_norm in self._dir_ls_cache[parent]

        if not _safe_exists(dst_fs, target_path):
            return True, target_path

        should_copy, final_path = self._resolve_existing_target(src_path, dst_fs, target_path, src_fs)
        target_exists = (
            os.path.lexists(target_path) if _is_local_fs(dst_fs) else _remote_exists(dst_fs, target_path)
        )
        if should_copy and final_path == target_path and target_exists:
            self._overwritten_targets.add(target_path)
        return should_copy, final_path

    def _rename_existing_target(self, dst_fs: AbstractFileSystem, target_path: str) -> tuple[bool, str]:
        """Move the existing target aside so the incoming file can take its name."""
        try:
            new_dest = self._auto_rename_vfs_path(dst_fs, target_path)
            dst_fs.rename(target_path, new_dest)
        except Exception as e:
            self.operation_failed.emit(tr("Auto-rename existing file failed: ") + str(e))
            return False, target_path
        parent = dst_fs._parent(target_path)
        if parent in self._dir_ls_cache:
            self._dir_ls_cache[parent].discard(target_path.strip("/"))
            self._dir_ls_cache[parent].add(new_dest.strip("/"))
        return True, target_path

    @staticmethod
    def _get_mtime(fs: AbstractFileSystem | None, path: str) -> float | None:
        """Return a numeric modification timestamp for *path* on *fs*, or None."""
        if fs is None or _is_local_fs(fs):
            try:
                return os.path.getmtime(path)
            except OSError:
                try:
                    return os.lstat(path).st_mtime
                except OSError:  # an unreadable timestamp counts as unknown
                    return None
        try:
            info = fs.info(path)
        except Exception:
            info = None
        raw: Any = None
        if isinstance(info, dict):
            for key in ("mtime", "modified", "created"):
                val = info.get(key)
                if val is not None:
                    raw = val
                    break
        if raw is None and hasattr(fs, "modified"):
            try:
                raw = fs.modified(path)
            except Exception:
                raw = None
        if raw is None:
            return None
        if hasattr(raw, "timestamp"):
            return float(raw.timestamp())
        try:
            val_f = float(raw)
        except (TypeError, ValueError):
            return None
        return val_f if val_f > 0 else None

    def _resolve_existing_target(
        self,
        src_path: str,
        dst_fs: AbstractFileSystem,
        target_path: str,
        src_fs: AbstractFileSystem | None,
    ) -> tuple[bool, str]:
        """Apply the conflict policy to an existing target. Returns (should_copy, final_dst_path)."""
        # Guard against copying file onto itself
        if self._is_same_target(src_fs, src_path, dst_fs, target_path):
            conflict_mode = self.options.conflict_file if self.options else ConflictMode.ASK
            if conflict_mode == ConflictMode.RENAME_COPIED:
                return True, self._auto_rename_vfs_path(dst_fs, target_path)
            return False, target_path

        if self._cancelled:
            return False, target_path

        if self._always_skip:
            return False, target_path

        if self._always_overwrite:
            return True, target_path

        conflict_mode = self.options.conflict_file if self.options else ConflictMode.ASK
        if conflict_mode == ConflictMode.OVERWRITE:
            return True, target_path
        elif conflict_mode == ConflictMode.SKIP:
            return False, target_path
        elif conflict_mode == ConflictMode.OVERWRITE_OLDER:
            src_mtime = self._get_mtime(src_fs, src_path)
            dest_mtime = self._get_mtime(dst_fs, target_path)
            if src_mtime is None or dest_mtime is None:
                return True, target_path
            return (src_mtime > dest_mtime), target_path
        elif conflict_mode == ConflictMode.RENAME_COPIED:
            return True, self._auto_rename_vfs_path(dst_fs, target_path)
        elif conflict_mode == ConflictMode.AUTO_RENAME_TARGET:
            return self._rename_existing_target(dst_fs, target_path)

        # ConflictMode.ASK -> Emit conflict_detected and wait for UI resolution
        self._mutex.lock()
        self._resolution = None
        self._mutex.unlock()

        self.conflict_detected.emit(src_path, target_path)

        self._mutex.lock()
        try:
            while self._resolution is None and not self._cancelled:
                self._wait_cond.wait(self._mutex)
        finally:
            self._mutex.unlock()

        if self._cancelled or self._resolution == "cancel":
            self._cancelled = True
            return False, target_path

        res = self._resolution
        if res == "overwrite_all":
            self._always_overwrite = True
            return True, target_path
        elif res == "skip_all":
            self._always_skip = True
            return False, target_path
        elif res in ("skip", "ignore"):
            return False, target_path
        elif res == "rename_copied":
            return True, self._auto_rename_vfs_path(dst_fs, target_path)
        elif res == "auto_rename":
            return self._rename_existing_target(dst_fs, target_path)
        elif isinstance(res, str) and res.startswith(RENAME_ANSWER_PREFIX):
            return True, self._rename_answer_vfs_path(dst_fs, target_path, res)
        elif res == "overwrite":
            return True, target_path

        # Unknown answer: never overwrite by default.
        return False, target_path

    def _get_fs(self, url: str) -> tuple[AbstractFileSystem, str]:
        """``VFSManager.get_fs``, but FTP servers are reached over this copy's own connection.

        The panels share one connection per FTP server, and only one thread can use it at a
        time. Like Double Commander's background transfers, the copy logs in once more, so
        browsing the server never waits behind a long download. A server that refuses a second
        login (a per-client connection limit) gets the copy on the shared connection, as in DC.
        """
        fs, clean_path = VFSManager.get_instance().get_fs(url)
        if not isinstance(fs, ATBFTPFileSystem):
            return fs, clean_path
        entry = self._ftp_connections.get(id(fs))
        if entry is None:
            own: ATBFTPFileSystem = fs
            try:
                own = fs.open_background_connection()
            except (ftplib.Error, OSError, EOFError) as exc:
                logger.info("No second FTP connection to %s (%s); copying over the panel's one", fs.host, exc)
            entry = self._ftp_connections[id(fs)] = (fs, own)
        return entry[1], clean_path

    def _close_ftp_connections(self) -> None:
        for shared, own in self._ftp_connections.values():
            if own is not shared:
                own.logout()
        self._ftp_connections.clear()

    def _calculate_totals(self) -> tuple[int, int]:
        """Calculate total byte count and file count across all source files and directories."""
        t_bytes = 0
        t_files = 0

        for src_url in self.sources:
            try:
                src_fs, clean_src = self._get_fs(src_url)
                if src_fs.isfile(clean_src):
                    t_bytes += src_fs.size(clean_src)
                    t_files += 1
                elif src_fs.isdir(clean_src):
                    files_info = src_fs.find(clean_src, detail=True)
                    if isinstance(files_info, dict):
                        for f_path, info in files_info.items():
                            if isinstance(info, dict) and info.get("type") == "file":
                                t_bytes += info.get("size", 0)
                                t_files += 1
                            elif src_fs.isfile(f_path):
                                t_bytes += src_fs.size(f_path)
                                t_files += 1
                    elif isinstance(files_info, list):
                        for f_path in files_info:
                            if src_fs.isfile(f_path):
                                t_bytes += src_fs.size(f_path)
                                t_files += 1
            except Exception:  # totals only drive the progress bar; the copy reports real errors
                logger.debug("Could not size source %s; progress total is approximate", src_url, exc_info=True)

        return t_bytes, t_files

    def _safe_makedirs(self, fs: AbstractFileSystem, path: str) -> None:
        norm_path = path.rstrip("/")
        if not norm_path or norm_path in self._created_dirs:
            return
        fs.makedirs(norm_path, exist_ok=True)
        self._created_dirs.add(norm_path)

    def run(self) -> None:
        """Execute the streaming copy/move operation."""
        try:
            self._run()
        finally:
            self._close_ftp_connections()

    def _run(self) -> None:
        try:
            # Emit early progress to prevent UI hanging on "Initializing..."
            self.progress_updated.emit(0, 0, tr("Calculating files..."))

            vm = VFSManager.get_instance()
            
            # Release locks on any archives we are about to copy or overwrite
            # This is critical for network filesystems (e.g., SMB) that lock files
            for src_url in self.sources:
                vm.close_archives_backed_by(src_url)
            vm.close_archives_backed_by(self.dest_dir)

            effective_rename_to = self.rename_to
            if effective_rename_to and (
                effective_rename_to in (".", "..")
                or "/" in effective_rename_to
                or "\\" in effective_rename_to
                or "\x00" in effective_rename_to
            ):
                msg = safe_tr("Invalid path component in %s", effective_rename_to)
                self.operation_failed.emit(msg)
                self.operation_completed.emit(False, msg)
                self.finished.emit(False, msg)
                return

            dst_fs, clean_dest_dir = self._get_fs(self.dest_dir)

            if not effective_rename_to and self.dest_may_be_file and len(self.sources) == 1:
                try:
                    is_existing_dir = bool(dst_fs.isdir(clean_dest_dir))
                except FileNotFoundError:
                    is_existing_dir = False
                if not is_existing_dir:
                    stripped_dest = clean_dest_dir.rstrip("/")
                    parent = posixpath.dirname(stripped_dest)
                    leaf = posixpath.basename(stripped_dest)
                    if leaf and leaf not in (".", "..") and "\\" not in leaf and "\x00" not in leaf:
                        clean_dest_dir = parent
                        effective_rename_to = leaf

            single_rename = effective_rename_to if len(self.sources) == 1 else ""

            # Reject copying/moving a folder onto itself or into its own subfolder before touching
            # anything: a copy would recurse into its own output, and for a move every file would be
            # a same-target skip and the final source removal would destroy the only copy.
            for src_url in self.sources:
                src_fs, clean_src = self._get_fs(src_url)
                raw_name = posixpath.basename(clean_src.rstrip("/"))
                if not single_rename and not is_safe_remote_name(raw_name):
                    msg = safe_tr("Skipped unsafe remote name: %s", raw_name or clean_src)
                    self._copy_errors += 1
                    self.operation_failed.emit(msg)
                    self.operation_completed.emit(False, msg)
                    self.finished.emit(False, msg)
                    return
                item_name = raw_name or "item"
                target_item_path = posixpath.join(clean_dest_dir, (single_rename or item_name).lstrip("/"))
                if src_fs.isdir(clean_src) and self._is_self_or_descendant(
                    src_fs, clean_src, dst_fs, target_item_path,
                ):
                    if self.is_move:
                        msg = safe_tr('Cannot move folder "%s" into itself.', item_name)
                    else:
                        msg = safe_tr('Cannot copy folder "%s" into itself.', item_name)
                    self.operation_failed.emit(msg)
                    self.operation_completed.emit(False, msg)
                    self.finished.emit(False, msg)
                    return

            if clean_dest_dir:
                self._safe_makedirs(dst_fs, clean_dest_dir)

            self._bytes_total, self._files_total = self._calculate_totals()
            self._start_time = time.time()

            for src_url in self.sources:
                if self._cancelled:
                    break

                src_fs, clean_src = self._get_fs(src_url)
                item_name = posixpath.basename(clean_src.rstrip("/")) or "item"
                # VFS endpoints always use POSIX paths internally
                target_item_path = posixpath.join(clean_dest_dir, (single_rename or item_name).lstrip("/"))

                if src_fs.isfile(clean_src):
                    should_copy, final_dest_path = self._should_copy_file(
                        clean_src, dst_fs, target_item_path, src_fs=src_fs,
                    )
                    if self._cancelled:
                        break
                    if not should_copy:
                        continue

                    def on_progress(chunk_len: int, name: str = item_name) -> None:
                        self._check_paused()
                        if self._cancelled:
                            raise CancelledError()
                        self._bytes_copied += chunk_len
                        self._emit_detailed_progress(name)

                    self._emit_detailed_progress(item_name)
                    try:
                        stream_copy_file(
                            src_fs,
                            clean_src,
                            dst_fs,
                            final_dest_path,
                            chunk_size=self.chunk_size,
                            progress_callback=on_progress,
                        )
                        # Invalidate cache for parent dir H5
                        dst_parent = dst_fs._parent(final_dest_path)
                        if dst_parent in self._dir_ls_cache:
                            self._dir_ls_cache[dst_parent].add(final_dest_path.strip("/"))
                    except CancelledError:
                        self._remove_incomplete_copy(src_fs, dst_fs, final_dest_path, src_path=clean_src)
                        self.operation_failed.emit(tr("Operation cancelled"))
                        self.operation_completed.emit(False, tr("Operation cancelled"))
                        self.finished.emit(False, tr("Operation cancelled"))
                        return
                    except Exception as e:
                        self._remove_incomplete_copy(src_fs, dst_fs, final_dest_path, src_path=clean_src)
                        self.operation_failed.emit(str(e))
                        self.operation_completed.emit(False, str(e))
                        self.finished.emit(False, str(e))
                        return

                    if self.is_move and not self._cancelled:
                        src_fs.rm(clean_src)
                    
                    self._files_copied += 1
                    self._emit_detailed_progress(item_name)

                elif src_fs.isdir(clean_src):
                    target_base_dir = target_item_path
                    self._safe_makedirs(dst_fs, target_base_dir)
                    
                    _copy_errors = 0
                    _skipped = 0
                    moved_files: list[str] = []
                    walked_dirs: list[str] = []

                    def on_walk_error(dir_path: str, exc: Exception) -> None:
                        nonlocal _copy_errors
                        _copy_errors += 1
                        self._copy_errors += 1
                        self.operation_failed.emit(
                            safe_tr('Cannot read folder "%s": %s', dir_path, str(exc))
                        )

                    for root, dirs, files in _walk_reporting(src_fs, clean_src, on_walk_error):
                        if self._cancelled:
                            break
                        walked_dirs.append(root)

                        rel_path = posixpath.relpath(root, clean_src)
                        if rel_path == ".":
                            curr_dst_dir = target_base_dir
                        else:
                            rel_parts = [seg for seg in rel_path.split("/") if seg]
                            if any(not is_safe_remote_name(seg) for seg in rel_parts):
                                _copy_errors += 1
                                self._copy_errors += 1
                                self.operation_failed.emit(
                                    safe_tr("Skipped unsafe remote name: %s", rel_path)
                                )
                                continue
                            curr_dst_dir = posixpath.join(target_base_dir, rel_path.lstrip("/"))

                        for d in dirs:
                            if not is_safe_remote_name(d):
                                _copy_errors += 1
                                self._copy_errors += 1
                                self.operation_failed.emit(
                                    safe_tr("Skipped unsafe remote name: %s", d)
                                )
                                continue
                            self._safe_makedirs(dst_fs, posixpath.join(curr_dst_dir, d.lstrip("/")))

                        for f, f_info in files.items():
                            if self._cancelled:
                                break

                            if not is_safe_remote_name(f):
                                _copy_errors += 1
                                self._copy_errors += 1
                                self.operation_failed.emit(
                                    safe_tr("Skipped unsafe remote name: %s", f)
                                )
                                continue

                            s_file = posixpath.join(root, f.lstrip("/"))
                            d_file = posixpath.join(curr_dst_dir, f.lstrip("/"))
                            display_name = posixpath.join(item_name, posixpath.relpath(s_file, clean_src))

                            if not _copyable_file_info(src_fs, s_file, f_info):
                                _copy_errors += 1
                                self._copy_errors += 1
                                self.operation_failed.emit(
                                    safe_tr('Skipped "%s": not a regular file.', display_name)
                                )
                                continue

                            should_copy, final_d_file = self._should_copy_file(
                                s_file, dst_fs, d_file, src_fs=src_fs,
                            )
                            if self._cancelled:
                                break
                            if not should_copy:
                                _skipped += 1
                                continue

                            def on_progress(chunk_len: int, d_name: str = display_name) -> None:
                                self._check_paused()
                                if self._cancelled:
                                    raise CancelledError()
                                self._bytes_copied += chunk_len
                                self._emit_detailed_progress(d_name)

                            self._emit_detailed_progress(display_name)
                            try:
                                stream_copy_file(
                                    src_fs,
                                    s_file,
                                    dst_fs,
                                    final_d_file,
                                    chunk_size=self.chunk_size,
                                    progress_callback=on_progress,
                                )
                                # Invalidate cache for parent dir H5
                                dst_parent = dst_fs._parent(final_d_file)
                                if dst_parent in self._dir_ls_cache:
                                    self._dir_ls_cache[dst_parent].add(final_d_file.strip("/"))
                                self._files_copied += 1
                                moved_files.append(s_file)
                                self._emit_detailed_progress(display_name)
                            except CancelledError:
                                self._remove_incomplete_copy(src_fs, dst_fs, final_d_file, src_path=s_file)
                                break
                            except Exception as e:
                                self._remove_incomplete_copy(src_fs, dst_fs, final_d_file, src_path=s_file)
                                _copy_errors += 1
                                self._copy_errors += 1
                                self.operation_failed.emit(tr("Error copying file: ") + str(e))

                    if self.is_move and not self._cancelled:
                        if _copy_errors == 0 and _skipped == 0:
                            src_fs.rm(clean_src, recursive=True)
                        else:
                            # Only remove what was really moved; skipped/failed files stay in the source.
                            self._remove_moved_sources(src_fs, moved_files, walked_dirs)
                            if _copy_errors:
                                self.operation_failed.emit(
                                    safe_tr("%d file(s) could not be moved and remain in the source folder.", _copy_errors)
                                )
                elif src_fs.exists(clean_src):
                    # A FIFO, socket, device or dangling link selected directly: opening it could
                    # block forever, so report and skip it instead.
                    self._copy_errors += 1
                    self.operation_failed.emit(safe_tr('Skipped "%s": not a regular file.', item_name))
                else:
                    raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), clean_src)

            if self._cancelled:
                self.operation_failed.emit(tr("Operation cancelled"))
                self.operation_completed.emit(False, tr("Operation cancelled"))
                self.finished.emit(False, tr("Operation cancelled"))
            elif self._copy_errors:
                msg = safe_tr("%d file(s) could not be copied.", self._copy_errors)
                self.operation_completed.emit(False, msg)
                self.finished.emit(False, msg)
            else:
                self.operation_completed.emit(True, tr("Transfer completed successfully"))
                self.finished.emit(True, tr("Transfer completed successfully"))

        except Exception as e:
            self.operation_failed.emit(str(e))
            self.operation_completed.emit(False, str(e))
            self.finished.emit(False, str(e))
