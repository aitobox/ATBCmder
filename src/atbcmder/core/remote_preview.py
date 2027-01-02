"""Downloads of files on servers and in cloud storage for previews (Qt-free).

Uses the file systems of :class:`VFSManager`, which may be used from several threads. An FTP
server gets a second login, so listing folders never waits for a preview.
"""
from __future__ import annotations

import ftplib
import logging
import os
import shutil
from typing import Callable

from atbcmder.core.file_type_registry import EXTENSION_TO_PANEL, TEXT_EXTENSIONS
from atbcmder.core.vfs_temp import make_archive_temp_dir

logger = logging.getLogger(__name__)

#: Quick View downloads files up to this size by itself; larger ones only on request.
AUTO_PREVIEW_BYTES = 16 * 1024 * 1024
#: The viewer asks before it downloads more than this.
CONFIRM_BYTES = 100 * 1024 * 1024


class RemoteFileTooLargeError(Exception):
    """The file is larger than allowed; only found out while downloading when the size was unknown."""


def _limit(key: str, default: int) -> int:
    """A limit from the configuration (in MB) as bytes."""
    from atbcmder.core.config import Config
    try:
        return max(0, int(Config().get("viewer", key, default=default // (1024 * 1024)))) * 1024 * 1024
    except (TypeError, ValueError):
        return default


def auto_preview_limit() -> int:
    return _limit("remote_preview_mb", AUTO_PREVIEW_BYTES)


def confirm_limit() -> int:
    return _limit("remote_confirm_mb", CONFIRM_BYTES)


def has_preview(uri: str) -> bool:
    """True when the name alone promises something the viewer can show."""
    extension = os.path.splitext(uri.rstrip("/"))[1].lower()
    return extension in EXTENSION_TO_PANEL or extension in TEXT_EXTENSIONS


def fetch(
    uri: str,
    *,
    progress: Callable[[int], None],
    cancelled: Callable[[], bool],
    max_bytes: int = 0,
) -> tuple[str, str]:
    """Download *uri*; returns the local file and the folder to delete afterwards.

    A mounted share is used in place, and the folder is then empty text. *progress* gets the
    number of bytes so far. *max_bytes* stops a download whose size was not known before.
    Raises ``CancelledError`` after *cancelled* turned true, and any error of the connection.
    """
    from atbcmder.core.stream_copy_worker import CancelledError, stream_copy_file
    from atbcmder.vfs.ftp_fsspec import ATBFTPFileSystem
    from atbcmder.vfs.vfs_manager import VFSManager

    manager = VFSManager.get_instance()
    fs, path = manager.get_fs(uri)
    if fs is manager._local_fs:
        return path, ""
    if cancelled():
        raise CancelledError
    own = None
    if isinstance(fs, ATBFTPFileSystem):
        try:
            fs = own = fs.open_background_connection()
        except (ftplib.Error, OSError, EOFError) as exc:
            logger.info("No second FTP connection for a preview (%s); using the panel's one", exc)
    done = 0

    def count(delta: int) -> None:
        nonlocal done
        if cancelled():
            raise CancelledError
        done += delta
        if max_bytes and done > max_bytes:
            raise RemoteFileTooLargeError
        progress(done)

    folder = make_archive_temp_dir()
    try:
        target = os.path.join(folder, os.path.basename(path.rstrip("/")) or "file")
        stream_copy_file(fs, path, manager._local_fs, target, chunk_size=256 * 1024, progress_callback=count)
        if cancelled():
            raise CancelledError
        return target, folder
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        if own is not None:
            own.logout()
