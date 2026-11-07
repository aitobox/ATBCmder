"""
File system model - represents files and directories.
Provides a QAbstractTableModel backed by os.scandir for speed.
"""
from __future__ import annotations

import sys
import functools
import logging
import os
import stat
import time
import datetime
import unicodedata
import weakref
from collections import OrderedDict
from pathlib import Path
from typing import Optional

from PySide6.QtCore import (
    Qt, QAbstractTableModel, QModelIndex, QFileSystemWatcher,
    Signal, QThread, QObject, QMutex, QMutexLocker, QTimer
)
from PySide6.QtGui import QIcon, QColor
from PySide6.QtWidgets import QApplication

from .config import Config
from .quick_search import QuickSearchOptions, item_type_matches, matches_name, prepare_filter_patterns, matches_prepared_patterns
from .navigation_history import NavigationHistory
from .i18n import safe_tr, tr
from .theme_manager import ThemeManager
from .io_worker_pool import get_io_pool, do_isdir
from atbcmder.utils.path_utils import expand_path
from atbcmder.utils.qt_utils import delete_thread_when_finished, is_thread_running, safe_qthread_cleanup

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Column definitions
# ---------------------------------------------------------------------------
COLUMNS = {
    "name":        (0, "Name"),
    "ext":         (1, "Ext"),
    "size":        (2, "Size"),
    "modified":    (3, "Modified"),
    "permissions": (4, "Permissions"),
    "owner":       (5, "Owner"),
    "path":        (6, "Path"),
    "color_tag":   (7, "Tag"),
}
COL_IDX = {name: info[0] for name, info in COLUMNS.items()}
_COL_KEYS = [info[1] for info in sorted(COLUMNS.values(), key=lambda x: x[0])]  # untranslated source keys
NUM_COLS = len(COLUMNS)
_MACOS_DATA_PREFIX = os.path.normpath("/System/Volumes/Data")


def _path_match_key(path: str) -> str:
    normalized = os.path.normpath(path)
    data_prefix = _MACOS_DATA_PREFIX + os.sep
    if normalized.startswith(data_prefix):
        normalized = normalized[len(_MACOS_DATA_PREFIX):]
    normalized = os.path.realpath(normalized)
    return unicodedata.normalize("NFC", os.path.normcase(normalized))


def _fold_accents(text: str) -> str:
    """Strip combining marks (``é`` → ``e``) for locale-like name collation."""
    if text.isascii():
        return text
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _col_names() -> list[str]:
    """Return translatable column header labels for the current language."""
    from .i18n import tr
    # Translate each column header explicitly (literal msgids) so the
    # extractor can collect them and live re-translation picks them up.
    return [
        tr("Name"),
        tr("Ext"),
        tr("Size"),
        tr("Modified"),
        tr("Permissions"),
        tr("Owner"),
        tr("Path"),
        tr("Tag"),
    ]


class FileEntry:
    """Lightweight representation of a single filesystem entry."""

    __slots__ = (
        "name", "path", "is_dir", "is_link", "is_hidden",
        "size", "mtime", "mode", "owner", "_pinyin", "_pinyin_full",
        "rel_dir",
    )

    def __init__(self, entry: os.DirEntry | None = None, filepath: str | None = None,
                 display_name: str | None = None, *, root: str | None = None) -> None:
        self._pinyin = None
        self._pinyin_full = None
        if entry is not None:
            self.name = entry.name
            self.path = entry.path
            self.is_link = entry.is_symlink()
            self.is_hidden = entry.name.startswith(".")
            try:
                self.is_dir = entry.is_dir(follow_symlinks=True)
                st = entry.stat(follow_symlinks=False)
                self.size = -1 if self.is_dir else st.st_size
                self.mtime = st.st_mtime
                self.mode = st.st_mode
                self.owner = _get_owner(st.st_uid)
            except OSError:
                self.is_dir = entry.is_dir(follow_symlinks=False)
                self.size = -1 if self.is_dir else 0
                self.mtime = 0.0
                self.mode = 0
                self.owner = ""
            if root:
                self.rel_dir = os.path.relpath(os.path.dirname(entry.path), root)
            else:
                self.rel_dir = ""
        else:
            assert filepath is not None
            self.path = filepath
            self.name = display_name if display_name is not None else os.path.basename(filepath)
            self.is_hidden = os.path.basename(filepath).startswith(".")
            try:
                self.is_link = os.path.islink(filepath)
                self.is_dir = os.path.isdir(filepath)
                st = os.lstat(filepath)
                self.size = -1 if self.is_dir else st.st_size
                self.mtime = st.st_mtime
                self.mode = st.st_mode
                self.owner = _get_owner(st.st_uid)
            except OSError:
                self.is_link = False
                self.is_dir = os.path.isdir(filepath)
                self.size = -1 if self.is_dir else 0
                self.mtime = 0.0
                self.mode = 0
                self.owner = ""
            if root:
                self.rel_dir = os.path.relpath(os.path.dirname(filepath), root)
            else:
                self.rel_dir = ""

    @classmethod
    def virtual(cls, name: str, is_dir: bool = False, size: int = 0,
                mtime: float = 0.0, path: str = "") -> FileEntry:
        entry = cls.__new__(cls)
        entry.name = name
        entry.path = path or name
        entry.is_dir = is_dir
        entry.is_link = False
        entry.is_hidden = name.startswith(".")
        entry.size = size
        entry.mtime = mtime
        entry.mode = 0
        entry.owner = ""
        entry.rel_dir = ""
        entry._pinyin = None
        entry._pinyin_full = None
        return entry

    @property
    def ext(self) -> str:
        if self.is_dir:
            return ""
        _, ext = os.path.splitext(self.name)
        return ext.lstrip(".").lower()

    @property
    def size_str(self) -> str:
        if self.is_dir and self.size == -1:
            return tr("<DIR>")
        if self.size == -2:
            return tr("⏳...")
        return _format_size(self.size)

    @property
    def mtime_str(self) -> str:
        if self.mtime == 0:
            return ""
        # Prefer the user-configurable long format; fall back to the short date_format.
        fmt = (
            Config().get("view", "datetime_format_long", default="")
            or Config().get("view", "date_format", default="%Y-%m-%d %H:%M")
        )
        try:
            return datetime.datetime.fromtimestamp(self.mtime).strftime(fmt)
        except (OverflowError, OSError, ValueError):
            return ""

    @property
    def pinyin_initials(self) -> str:
        if self._pinyin is None:
            if self.name.isascii():
                self._pinyin = self.name.lower()
            else:
                try:
                    from pypinyin import lazy_pinyin, Style
                    self._pinyin = "".join(lazy_pinyin(self.name, style=Style.FIRST_LETTER)).lower()
                except ImportError:
                    self._pinyin = self.name.lower()
        return self._pinyin

    @property
    def pinyin_full(self) -> str:
        if self._pinyin_full is None:
            if self.name.isascii():
                self._pinyin_full = self.name.lower()
            else:
                try:
                    from pypinyin import lazy_pinyin
                    self._pinyin_full = "".join(lazy_pinyin(self.name)).lower()
                except ImportError:
                    self._pinyin_full = self.name.lower()
        return self._pinyin_full

    @property
    def perm_str(self) -> str:

        return stat.filemode(self.mode) if self.mode else "----------"


# C4-4 fix: removed dead _active_isdir_checkers set — it was declared but
# never written to or read anywhere in the codebase.

class IsDirChecker(QThread):
    """
    Background worker that checks if a path is a directory.
    Emits the result when done.
    """
    result_ready = Signal(str, bool)  # path, is_dir

    def __init__(self, path: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.path = path

    def run(self) -> None:
        try:
            is_dir = do_isdir(self.path)
            self.result_ready.emit(self.path, is_dir)
        except Exception:
            # On exception, assume false (or handle safely)
            self.result_ready.emit(self.path, False)

    def __del__(self) -> None:
        if sys.is_finalizing():
            return
        safe_qthread_cleanup(self, wait_ms=100)


class DirectoryLoader(QThread):
    """Background thread for loading directory contents.

    In flat view, recursively scans all subdirectories and yields a flat
    list of files. Emits ``batch`` signals during the scan for live UI
    fill and ``progress`` for status-bar updates. Honors ``excludes`` to
    prune heavy directories.
    """

    loaded  = Signal(list, str)   # final entries, path
    error   = Signal(str, str)    # message, path
    batch   = Signal(list, str)   # partial FileEntry list, path  (streaming)
    progress = Signal(int, int, str)  # scanned_dirs, found_files, current_dir

    _DEFAULT_EXCLUDES = frozenset({
        ".git", "node_modules", "__pycache__", ".venv", "venv",
        ".tox", ".mypy_cache", ".pytest_cache",
        "build", "dist", ".next", "target",
    })

    def __init__(self, path: str, show_hidden: bool, flat_view: bool = False,
                 excludes: set[str] | None = None, batch_size: int = 400) -> None:
        super().__init__()
        self._path = path
        self._show_hidden = show_hidden
        self._flat_view = flat_view
        self._excludes = excludes if excludes is not None else set(self._DEFAULT_EXCLUDES)
        self._batch_size = batch_size
        self._cancelled = False
        self._has_error = False

    def cancel(self) -> None:
        self._cancelled = True

    def __del__(self) -> None:
        if sys.is_finalizing():
            return
        self._cancelled = True
        safe_qthread_cleanup(self, wait_ms=100)

    def run(self) -> None:
        if self._cancelled:
            return
        if self._path.startswith("vfs://"):
            self._load_vfs()
            return
        if self._is_network_vfs_uri(self._path) or self._path.startswith("smb://"):
            entries = self._load_network_vfs()
            if self._cancelled or self._has_error:
                return
            if entries is not None:
                self.loaded.emit(entries, self._path)
            return
        entries: list[FileEntry] = []
        try:
            if self._flat_view:
                self._scan_flat(self._path, entries)
            else:
                for entry in os.scandir(self._path):
                    if self._cancelled:
                        return
                    fe = FileEntry(entry)
                    if not self._show_hidden and fe.is_hidden:
                        continue
                    entries.append(fe)
        except PermissionError as e:
            if not self._cancelled:
                self.error.emit(str(e), self._path)
            return
        except OSError as e:
            if not self._cancelled:
                self.error.emit(str(e), self._path)
            return
        except Exception as e:
            import traceback
            traceback.print_exc()
            if not self._cancelled:
                self.error.emit(str(e), self._path)
            return

        if self._cancelled:
            return

        try:
            entries.sort(key=lambda e: (not e.is_dir, e.name.lower()))
        except Exception:
            pass

        if not self._flat_view:
            parent = os.path.dirname(self._path)
            if parent != self._path:
                try:
                    fe = FileEntry(filepath=parent, display_name="..")
                    entries.insert(0, fe)
                except Exception:
                    pass

        if not self._cancelled:
            self.loaded.emit(entries, self._path)

    # ------------------------------------------------------------------
    # Flat (branch) view: recursive os.scandir with streaming + exclusions
    # ------------------------------------------------------------------

    def _scan_flat(self, root: str, sink: list[FileEntry]) -> None:
        """Recursively walk *root* collecting files into *sink*.

        Emits ``batch`` every ``_batch_size`` files and ``progress`` every
        ``_PROGRESS_EVERY`` directories. Prunes excluded / hidden dirs.
        Cancels mid-traversal if ``cancel()`` was called.
        """
        _PROGRESS_EVERY = 25
        buffer: list[FileEntry] = []
        nfiles = 0
        ndirs = 0
        # Stack of (dirpath, iterator). Iterative to avoid Python recursion
        # limits on very deep trees. Resuming an os.scandir iterator after
        # a child is pushed/resumed is safe: the iterator object pauses in
        # place and the for-loop resumes from the current position.
        stack: list[tuple[str, object]] = [(root, os.scandir(root))]
        try:
            while stack:
                if self._cancelled:
                    return
                dirpath, it = stack[-1]
                for entry in it:
                    if self._cancelled:
                        return
                    name = entry.name
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if name in self._excludes:
                                continue
                            if not self._show_hidden and name.startswith("."):
                                continue
                            ndirs += 1
                            if ndirs % _PROGRESS_EVERY == 0:
                                self.progress.emit(ndirs, nfiles, dirpath)
                            stack.append((entry.path, os.scandir(entry.path)))
                            break  # descend into the child on the next while iteration
                        else:
                            if not self._show_hidden and name.startswith("."):
                                continue
                            fe = FileEntry(entry=entry, root=root)
                            buffer.append(fe)
                            nfiles += 1
                            if len(buffer) >= self._batch_size:
                                self.batch.emit(list(buffer), self._path)
                                sink.extend(buffer)
                                buffer.clear()
                    except OSError:
                        # symlink broken / permission denied on a single entry - skip
                        continue
                else:
                    # iterator exhausted: close and pop this directory
                    stack.pop()[1].close()
                    if ndirs % _PROGRESS_EVERY == 0:
                        self.progress.emit(ndirs, nfiles, dirpath)
                    continue
                # If we broke out of the for-loop, continue the while-loop to descend
                continue
        finally:
            # Cancel / error: release every directory handle still open.
            for _dirpath, open_it in stack:
                try:
                    open_it.close()
                except OSError:
                    pass
        if self._cancelled:
            return
        if buffer:
            self.batch.emit(list(buffer), self._path)
            sink.extend(buffer)
        self.progress.emit(ndirs, nfiles, root)

    # ---------------------------------------------------------------------------
    # Network VFS helpers
    # ---------------------------------------------------------------------------

    @classmethod
    def _is_network_vfs_uri(cls, path: str) -> bool:
        """Return True if *path* is a vfs:// URI whose embedded scheme is a network protocol.

        A network VFS URI looks like ``vfs://<scheme>://<host>/...`` where
        <scheme> is NOT a local archive path.  We detect this by checking
        whether the part after the outer ``vfs://`` contains another ``://``
        (i.e. an embedded scheme), in which case we consult the VFS driver
        registry rather than the archive driver layer.
        """
        if not path.startswith("vfs://"):
            return False
        rest = path[6:]  # strip leading "vfs://"
        return "://" in rest

    def _load_network_vfs(self) -> list[FileEntry]:
        """List a network VFS path; returns a (possibly empty) list of FileEntry.

        Handles both:
        - ``vfs://<scheme>://...`` paths (all network protocols)
        - ``smb://...`` paths (bare SMB without outer vfs:// wrapper)
        """
        from atbcmder.vfs.session_cache import VFSSessionCache
        from atbcmder.vfs.base_network import parse_vfs_url

        path = self._path
        # Normalise bare smb:// → vfs://smb://
        if path.startswith("smb://"):
            vfs_uri = "vfs://" + path
        else:
            vfs_uri = path

        import dataclasses
        import logging
        from atbcmder.vfs.vfs_manager import VFSManager, make_vfs_uri
        from atbcmder.vfs.registry import get_driver

        logger = logging.getLogger(__name__)

        # First attempt via VFSManager fsspec singleton
        try:
            vm = VFSManager.get_instance()
            fs, clean_path = vm.get_fs(vfs_uri)
            try:
                try:
                    fs.invalidate_cache(clean_path)
                except Exception:
                    pass
                raw_details = fs.ls(clean_path, detail=True)
            except Exception as inner_ex:
                # Connection might be stale/dropped. Clear from cache and retry once.
                logger.debug("fs.ls failed on %s: %s. Retrying...", vfs_uri, inner_ex)
                vm.remove_from_cache(vfs_uri)
                fs, clean_path = vm.get_fs(vfs_uri)
                raw_details = fs.ls(clean_path, detail=True)
                
            if isinstance(raw_details, dict):
                details = list(raw_details.values())
            elif isinstance(raw_details, list):
                details = raw_details
            else:
                details = []

            driver = getattr(fs, "driver", None)
            if not details and driver and getattr(driver, "last_error", None):
                raise OSError(driver.last_error)

            # Fix encoding for protocols using byte-transparent decoding
            # (FTP uses latin-1, SFTP may fall back to latin-1 for non-UTF-8).
            # SMB is safe (native UTF-16LE), WebDAV is safe (HTTP/XML).
            from atbcmder.vfs.vfs_manager import fix_vfs_details
            needs_encoding_fix = hasattr(fs, 'ftp') or hasattr(fs, 'ftp_host') or \
                                 type(fs).__name__ in ('SFTPFileSystem', 'FTPFileSystem')
            if needs_encoding_fix:
                details = fix_vfs_details(details)

            entries: list[FileEntry] = []
            norm_path = clean_path.rstrip("/")
            for item in details:
                if isinstance(item, str):
                    item_path = item
                    basename = item_path.rstrip("/").split("/")[-1] or item_path
                    vfs_full = make_vfs_uri(vfs_uri, item_path)
                    fe = FileEntry.virtual(name=basename, is_dir=False, size=0, mtime=0.0, path=vfs_full)
                else:
                    item_path = str(item.get("name", ""))
                    basename = item_path.rstrip("/").split("/")[-1] or item_path
                    if not basename or basename == ".":
                        continue
                    if norm_path and item_path.rstrip("/") == norm_path:
                        continue
                    is_dir = item.get("type", "file") in ("directory", "dir") or bool(item.get("is_dir", False))
                    raw_size = item.get("size", 0)
                    try:
                        size = -1 if is_dir else int(raw_size if raw_size is not None else 0)
                    except (ValueError, TypeError):
                        size = 0
                    raw_mtime = item.get("mtime", item.get("created", item.get("modified", 0.0)))
                    if hasattr(raw_mtime, "timestamp"):
                        mtime = float(raw_mtime.timestamp())
                    elif raw_mtime is not None:
                        try:
                            mtime = float(raw_mtime)
                        except (ValueError, TypeError):
                            mtime = 0.0
                    else:
                        mtime = 0.0

                    vfs_full = make_vfs_uri(vfs_uri, item_path)
                    fe = FileEntry.virtual(name=basename, is_dir=is_dir, size=size, mtime=mtime, path=vfs_full)

                if not self._show_hidden and fe.is_hidden:
                    continue
                entries.append(fe)

            entries.sort(key=lambda e: (not e.is_dir, e.name.lower()))
            
            from atbcmder.vfs.base_network import parse_vfs_url
            import dataclasses
            url_obj = parse_vfs_url(vfs_uri)
            if url_obj:
                remote_path = url_obj.path.rstrip("/")
                if remote_path and remote_path != "/":
                    parent_dir = remote_path.rsplit("/", 1)[0]
                    target_path = "/" if not parent_dir or parent_dir == "/" else f"{parent_dir}/"
                    new_url = dataclasses.replace(url_obj, path=target_path)
                    parent_uri = new_url.uri
                    entries.insert(0, FileEntry.virtual(name='..', is_dir=True, path=parent_uri, size=-1, mtime=0.0))

            return entries
        except Exception as ex:
            logger.debug("VFSManager load failed, trying VFSSessionCache fallback: %s", ex)

        url_obj = parse_vfs_url(vfs_uri)
        scheme = url_obj.scheme if url_obj else ""

        if scheme and get_driver(scheme) is None:
            self._has_error = True
            self.error.emit(safe_tr("DirectoryLoader: no driver registered for scheme '%s'", scheme), vfs_uri)
            return []

        driver = VFSSessionCache.get_or_connect(vfs_uri)
        if not driver:
            self._has_error = True
            err = getattr(VFSSessionCache, "last_error", "")
            if scheme == "smb" and (not url_obj or url_obj.path in ("/", "//", "")):
                host_str = url_obj.host if url_obj else "host"
                msg = safe_tr("SMB connection requires a share name in path (e.g. smb://%s/ShareName)", host_str)
            elif err:
                msg = f"{safe_tr('Could not connect to network server \'%s\'. Check host, credentials, or path.', vfs_uri)} ({err})"
            else:
                msg = safe_tr("Could not connect to network server '%s'. Check host, credentials, or path.", vfs_uri)
            self.error.emit(msg, vfs_uri)
            return []


        remote_path = url_obj.path if url_obj else ""

        try:
            remote_entries = driver.listdir(remote_path)
            if not remote_entries and getattr(driver, "last_error", None):
                self._has_error = True
                self.error.emit(safe_tr("Could not load directory: %s", driver.last_error), vfs_uri)
                return []
        except Exception as exc:
            self._has_error = True
            logger.error("DirectoryLoader: listdir(%r) failed: %s", remote_path, exc)
            self.error.emit(safe_tr("Could not load directory: %s", str(exc)), vfs_uri)
            return []

        entries: list[FileEntry] = []
        for rentry in remote_entries:
            if not self._show_hidden and rentry.is_hidden:
                continue

            # Fix encoding for filenames from legacy VFS drivers that may
            # have garbled non-UTF-8 names (e.g. FTP servers with GBK).
            from atbcmder.vfs.vfs_manager import fix_vfs_filename
            entry_name = fix_vfs_filename(rentry.name)

            if url_obj:
                new_url = dataclasses.replace(url_obj, path=rentry.path)
                full_path = new_url.uri
            else:
                full_path = rentry.path

            size = -1 if rentry.is_dir else (rentry.size if rentry.size is not None and rentry.size >= 0 else 0)
            fe = FileEntry.virtual(
                name=entry_name,
                path=full_path,
                is_dir=rentry.is_dir,
                size=size,
                mtime=rentry.mtime or 0.0,
            )
            fe.mode = getattr(rentry, "mode", 0) or 0
            fe.is_link = getattr(rentry, "is_link", False)
            entries.append(fe)

        entries.sort(key=lambda e: (not e.is_dir, e.name.lower()))

        from atbcmder.vfs.base_network import parse_vfs_url
        import dataclasses
        if url_obj:
            remote_path = url_obj.path.rstrip("/")
            if remote_path and remote_path != "/":
                parent_dir = remote_path.rsplit("/", 1)[0]
                target_path = "/" if not parent_dir or parent_dir == "/" else f"{parent_dir}/"
                new_url = dataclasses.replace(url_obj, path=target_path)
                parent_uri = new_url.uri
                entries.insert(0, FileEntry.virtual(name='..', is_dir=True, path=parent_uri, size=-1, mtime=0.0))

        return entries

    # ---------------------------------------------------------------------------
    # Archive VFS
    # ---------------------------------------------------------------------------

    def _load_vfs(self) -> None:
        if self._cancelled:
            return
        # If the URI embeds another scheme (network VFS), delegate before
        # attempting archive-file discovery.
        if self._is_network_vfs_uri(self._path):
            entries = self._load_network_vfs()
            if self._cancelled or self._has_error:
                return
            if entries is not None:
                self.loaded.emit(entries, self._path)
            return

        from atbcmder.core.archive_drivers import get_driver
        import os

        archive_path, internal_path = split_archive_vfs_path(self._path)

        if not archive_path:
            self.error.emit(safe_tr("Invalid VFS path: %s", self._path), self._path)
            return

        try:
            driver_class = get_driver(archive_path)
            driver = driver_class(archive_path, 'r')
            members = driver.get_members()
            driver.close()

            entries: list[FileEntry] = []

            entries.append(FileEntry.virtual("..", is_dir=True,
                path=f"vfs://{archive_path}/"))

            prefix = internal_path.lstrip('/')
            if prefix and not prefix.endswith('/'):
                prefix += '/'

            seen_names = set()
            for m in members:
                if m.name.startswith(prefix) and m.name != prefix:
                    rel_name = m.name[len(prefix):]
                    name_parts = rel_name.split('/')
                    child_name = name_parts[0]
                    is_dir = len(name_parts) > 1 or m.is_dir

                    if child_name not in seen_names and child_name:
                        seen_names.add(child_name)
                        vfs_entry_path = (f"vfs://{archive_path}/{prefix}{child_name}"
                                          if prefix else f"vfs://{archive_path}/{child_name}")
                        entry = FileEntry.virtual(
                            name=child_name,
                            is_dir=is_dir,
                            size=0 if is_dir else m.size,
                            mtime=m.mtime,
                            path=vfs_entry_path,
                        )
                        entries.append(entry)

            if self._cancelled:
                return
            entries.sort(key=lambda e: (not e.is_dir, e.name.lower()))
            self.loaded.emit(entries, self._path)
        except Exception as e:
            if not self._cancelled:
                self.error.emit(str(e), self._path)


def split_archive_vfs_path(uri: str) -> tuple[str, str]:
    """Split ``vfs:///path/to/archive.zip/inner`` into ``(archive_path, inner)``.

    Works with and without a trailing slash after the archive name.  Returns
    ``("", "")`` when no prefix of the path is an existing file.
    """
    parts = uri[len("vfs://"):].split("/")
    for i in range(1, len(parts) + 1):
        candidate = "/".join(parts[:i])
        if candidate and os.path.isfile(candidate):
            return candidate, "/".join(parts[i:])
    return "", ""


def _safe_isdir_result(model_ref, path: str, is_dir: bool, push_history: bool, token: int, flat_view: bool | None = None) -> None:
    try:
        model_ref._on_isdir_result(path, is_dir, push_history, token, flat_view)
    except RuntimeError:
        pass



class ColorTagLoader(QThread):
    """Background worker that reads macOS Finder color tags for a list of FileEntry paths.

    Runs in a QThread to avoid blocking the UI. Emits ``tags_ready`` once all
    entries have been scanned; an interrupted loader emits nothing. Safe on
    non-macOS: emits an empty dict immediately.
    """

    tags_ready = Signal(dict)  # dict[str, list[str]]: path → tag list

    def __init__(self, entries: list, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._entries = list(entries)

    def run(self) -> None:
        result: dict[str, list[str]] = {}
        if sys.platform != "darwin":
            self.tags_ready.emit(result)
            return
        try:
            from atbcmder.platform.macos_color_tags import get_color_tags
        except ImportError:
            self.tags_ready.emit(result)
            return

        try:
            import objc
        except ImportError:
            objc = None

        for entry in self._entries:
            if self.isInterruptionRequested():
                return  # superseded: never deliver a partial tag dict
            path = getattr(entry, "path", None) or getattr(entry, "full_path", None)
            if not path or not isinstance(path, str):
                continue
            if path.startswith("vfs://") or entry.name == "..":
                continue
            try:
                if objc is not None and hasattr(objc, "autorelease_pool"):
                    with objc.autorelease_pool():
                        tags = get_color_tags(path)
                else:
                    tags = get_color_tags(path)
                result[path] = tags
            except Exception:  # noqa: BLE001
                result[path] = []

        if self.isInterruptionRequested():
            return
        self.tags_ready.emit(result)


def _attr_key(is_dir: bool, size: int, mtime: float) -> tuple[int, float]:
    """Comparable attribute key: directory sizes are never compared."""
    return (-1 if is_dir else size, mtime)


def scan_attr_snapshot(path: str, show_hidden: bool,
                       should_stop=lambda: False) -> dict[str, tuple[int, float]] | None:
    """Scan *path* into ``{name: _attr_key(...)}`` mirroring ``FileEntry(entry)``.

    Uses the same ``is_dir(follow_symlinks=True)`` / ``stat(follow_symlinks=False)``
    calls and OSError fallback as :class:`FileEntry`, so an unchanged directory
    always matches the snapshot taken from the loaded entries.  Returns ``None``
    when the directory cannot be read or the scan was stopped.
    """
    result: dict[str, tuple[int, float]] = {}
    try:
        with os.scandir(path) as it:
            for entry in it:
                if should_stop():
                    return None
                if not show_hidden and entry.name.startswith("."):
                    continue
                try:
                    is_dir = entry.is_dir(follow_symlinks=True)
                    st = entry.stat(follow_symlinks=False)
                    result[entry.name] = _attr_key(is_dir, st.st_size, st.st_mtime)
                except OSError:
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        is_dir = False
                    result[entry.name] = _attr_key(is_dir, 0, 0.0)
    except OSError:
        return None
    return result


class AttrPollWorker(QThread):
    """Background scan for the attribute-change poll (keeps ``scandir`` off the GUI thread)."""

    scanned = Signal(int, str, object)  # generation, path, snapshot dict or None

    def __init__(self, generation: int, path: str, show_hidden: bool,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._generation = generation
        self._path = path
        self._show_hidden = show_hidden

    def run(self) -> None:
        snapshot = scan_attr_snapshot(self._path, self._show_hidden, self.isInterruptionRequested)
        if not self.isInterruptionRequested():
            self.scanned.emit(self._generation, self._path, snapshot)


class FileSystemModel(QAbstractTableModel):
    path_changed = Signal(str)
    status_changed = Signal(str)
    load_error = Signal(str)
    model_error = Signal(str)
    loading_changed = Signal(bool)
    selection_changed = Signal(int, int)  # selected_count, total_count
    cursor_restored = Signal(int)         # new_row
    flat_view_changed = Signal(bool)      # emitted whenever _flat_view toggles
    color_tag_column_visibility_changed = Signal(bool)  # True = show, False = hide

    @property
    def _is_loading_flag(self) -> bool:
        return self._internal_is_loading_flag

    @_is_loading_flag.setter
    def _is_loading_flag(self, value: bool) -> None:
        old = self._internal_is_loading_flag
        self._internal_is_loading_flag = value
        if old != value:
            self.loading_changed.emit(value)

    """
    Table model that displays the contents of a single directory.
    Supports sorting, filtering, and background reloading.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.load_error.connect(self.model_error.emit)
        self._cfg = Config()
        self._path: str = ""
        self._all_entries: list[FileEntry] = []
        self._entries: list[FileEntry] = []
        self._filter_text: str = ""
        self._filter_options: QuickSearchOptions | None = None
        self._selected: set[int] = set()   # row indices
        self._hidden_selected: list[FileEntry] = []  # selected but filtered out
        self._loader: DirectoryLoader | None = None
        self._loader_token: int = 0
        self._internal_is_loading_flag = False        # incremented on every new load
        self._loading = False
        self._flat_view = False
        self._isdir_checkers: list[IsDirChecker] = []
        self._orphaned_loaders: list[DirectoryLoader] = []
        self._pending_entries: list[FileEntry] = []
        self._flat_capped = False
        self._flat_soft_cap: int = 0
        self._pending_focus_name: str = ""
        self._active_row = -1
        self._sort_col = 0  # name
        self._sort_order = Qt.SortOrder.AscendingOrder
        self._history: list[str] = []
        self._history_pos: int = -1
        self._nav_history = NavigationHistory(max_size=20)
        # Last committed navigation state while a navigation is in flight (issue #114).
        self._nav_rollback: dict | None = None
        self.last_failed_path: str = ""
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._on_dir_changed)
        self._thumbnail_mode = False
        self._filter_reset_in_progress = False
        self._thumb_mgr = None  # shared ThumbnailManager, connected on first use
        # Coalesce thumbnail_ready bursts into a single column-0 repaint.
        self._thumb_repaint_timer = QTimer(self)
        self._thumb_repaint_timer.setSingleShot(True)
        self._thumb_repaint_timer.setInterval(50)
        self._thumb_repaint_timer.timeout.connect(self._emit_thumbnail_repaint)
        self._calc_in_progress = False  # suppress watcher refreshes during dir-size calc
        self._file_op_in_progress = False  # suppress watcher refreshes during file ops
        self._muted_paths: set[str] = set()  # paths muted from dir_watcher events
        self._is_navigation = True        # True for navigate_to, False for watcher refresh
        self._is_path_navigation = True   # True when navigating to a new path (clears selection)
        self._is_editing = False
        self._semantic_snapshot: tuple[
            list[FileEntry], list[FileEntry], set[int], int, str,
            QuickSearchOptions | None,
        ] | None = None
        self._semantic_query = ""
        # Debounce timer: coalesce rapid watcher events (e.g. while scrolling)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(400)   # ms
        self._refresh_timer.timeout.connect(self._do_refresh)
        
        self._app_is_active = True
        self._is_active_panel = True
        self._attr_poll_timer = QTimer(self)
        self._attr_poll_timer.timeout.connect(self._poll_attributes)
        self._last_attr_snapshot: dict[str, tuple[int, float]] = {}
        self._attr_poll_worker: AttrPollWorker | None = None
        # Bumped on every navigation/retire so stale poll results are dropped.
        self._attr_poll_generation: int = 0
        # We don't store them in self._isdir_checkers anymore to avoid parenting them to the model,
        # but we track them globally or rely on their finished signal.
        self._nav_token: int = 0
        # A checker may still be retiring after it has delivered its result.
        # Only a pending result for the latest navigation keeps loading active.
        self._pending_nav_token: int | None = None
        self.apply_auto_refresh_config()
        # Color tag feature flag — read from config (default OFF)
        self._color_tag_enabled: bool = bool(
            self._cfg.get("view", "show_color_tags", default=False)
        )
        # Color tag cache + background loader (Issues #21/#22)
        self._color_tag_cache: dict[str, list[str]] = {}
        self._tag_loader: ColorTagLoader | None = None
        # Bumped whenever a loader is retired so late results are discarded.
        self._tag_generation: int = 0
        # Live-sync polling timer (Issue #24); only starts if feature is enabled
        self._color_tag_poll_timer = QTimer(self)
        self._color_tag_poll_timer.setSingleShot(False)
        self._color_tag_poll_timer.timeout.connect(self._poll_color_tags)
        if self._color_tag_enabled:
            self._apply_color_tag_poll_config()

    # ------------------------------------------------------------------
    # Qt model interface
    # ------------------------------------------------------------------

    @property
    def filter_reset_in_progress(self) -> bool:
        """True while a quick-filter change is resetting the model."""
        return self._filter_reset_in_progress

    @property
    def file_op_in_progress(self) -> bool:
        return self._file_op_in_progress

    def set_file_op_in_progress(self, in_progress: bool) -> None:
        self._file_op_in_progress = in_progress
        if in_progress:
            self._refresh_timer.stop()
            self._attr_poll_timer.stop()
            watched = self._watcher.directories()
            if watched:
                self._watcher.removePaths(watched)
        else:
            self.apply_auto_refresh_config()

    # ------------------------------------------------------------------
    # Color tag background loading + live-sync polling (Issues #21/#22/#24)
    # ------------------------------------------------------------------

    def _start_tag_loader(self) -> None:
        """Cancel any running ColorTagLoader and start a new one for current entries.

        No-op when the color tag feature is disabled in config.
        """
        # Always re-sync enabled flag with config
        self._color_tag_enabled = bool(
            self._cfg.get("view", "show_color_tags", default=False)
        )
        if not self._color_tag_enabled or sys.platform != "darwin":
            self._retire_tag_loader()
            self._color_tag_cache.clear()
            self._color_tag_poll_timer.stop()
            self.color_tag_column_visibility_changed.emit(False)
            return
        self._retire_tag_loader()
        self._color_tag_cache.clear()
        entries = list(self._entries)
        loader = ColorTagLoader(entries, self)
        loader.tags_ready.connect(
            functools.partial(self._on_tags_ready_for_generation, self._tag_generation)
        )
        self._tag_loader = loader
        loader.start()

    def _retire_tag_loader(self) -> None:
        """Supersede the current tag loader without blocking the GUI thread.

        The old loader is silenced, asked to stop, detached from the model and
        kept alive (via ``delete_thread_when_finished``) until its native thread
        ends.  Bumping the generation discards any result already queued.
        """
        self._tag_generation += 1
        loader = self._tag_loader
        self._tag_loader = None
        if loader is None:
            return
        try:
            loader.blockSignals(True)
            loader.requestInterruption()
            loader.setParent(None)
        except RuntimeError:
            return
        delete_thread_when_finished(loader)

    def _on_tags_ready_for_generation(self, generation: int, tags: dict) -> None:
        """Accept *tags* only if they come from the loader of the current generation."""
        if generation != self._tag_generation:
            return
        self._on_tags_ready(tags)

    def _on_tags_ready(self, tags: dict) -> None:
        """Receive completed tag dict; update cache, auto-show/hide column, control polling.

        - If any file has a tag → show col 7 + start polling
        - If no files have tags  → hide col 7 + stop polling (saves CPU)
        """
        self._color_tag_cache.update(tags)
        col = COL_IDX.get("color_tag", 7)

        # Determine whether any file in the current view has a tag
        has_any_tag = any(
            v for v in self._color_tag_cache.values() if v
        )
        self.color_tag_column_visibility_changed.emit(has_any_tag)

        if self._color_tag_enabled:
            self._apply_color_tag_poll_config()
        else:
            self._color_tag_poll_timer.stop()

        if self._entries:
            top_left = self.index(0, col)
            bottom_right = self.index(len(self._entries) - 1, col)
            self.dataChanged.emit(top_left, bottom_right, [])

    def _apply_color_tag_poll_config(self) -> None:
        """Read config and start/stop the color tag polling timer accordingly."""
        if not self._color_tag_enabled or sys.platform != "darwin":
            self._color_tag_poll_timer.stop()
            return
        cfg = Config()
        interval_ms: int = int(cfg.get("view", "color_tag_sync_interval_ms", default=30000))
        if interval_ms <= 0:
            self._color_tag_poll_timer.stop()
        else:
            self._color_tag_poll_timer.stop()
            self._color_tag_poll_timer.start(interval_ms)

    # Viewport range injected by FilePanel so polling is restricted to visible rows
    _viewport_rows: tuple[int, int] | None = None

    def set_viewport_rows(self, first: int, last: int) -> None:
        """Called by FilePanel after scroll/resize to inform the model of visible rows."""
        self._viewport_rows = (first, last)

    def _poll_color_tags(self) -> None:
        """Polling tick: re-read tags only for currently visible (viewport) rows.

        Skips when app is inactive or feature is disabled.
        """
        if not self._app_is_active or not self._color_tag_enabled:
            return
        if sys.platform != "darwin":
            return
        try:
            from atbcmder.platform.macos_color_tags import get_color_tags
        except ImportError:
            return

        col = COL_IDX.get("color_tag", 7)
        changed_rows: list[int] = []

        # Restrict to viewport rows when available; fall back to full list
        vp = self._viewport_rows
        rows_to_check = range(vp[0], min(vp[1] + 1, len(self._entries))) if vp else range(len(self._entries))

        for row in rows_to_check:
            entry = self._entries[row]
            if entry.name == "..":
                continue
            path = getattr(entry, "path", None) or getattr(entry, "full_path", None)
            if not path or path.startswith("vfs://"):
                continue
            try:
                new_tags = get_color_tags(path)
            except Exception:  # noqa: BLE001
                continue
            old_tags = self._color_tag_cache.get(path)
            if new_tags != old_tags:
                self._color_tag_cache[path] = new_tags
                changed_rows.append(row)

        # Emit per-row dataChanged to minimise unnecessary repaints
        for row in changed_rows:
            idx = self.index(row, col)
            self.dataChanged.emit(idx, idx, [])

        if changed_rows:
            has_any_tag = any(v for v in self._color_tag_cache.values() if v)
            self.color_tag_column_visibility_changed.emit(has_any_tag)

    def apply_auto_refresh_config(self) -> None:
        cfg = Config()
        if cfg.get("auto_refresh", "watch_attributes_change"):
            interval = cfg.get("auto_refresh", "attr_poll_interval", default=30)
            self._attr_poll_timer.stop()
            if self._flat_view or not os.path.isdir(self._path) or self._is_path_excluded(self._path) or self._file_op_in_progress:
                pass
            else:
                self._update_attr_snapshot()
                self._attr_poll_timer.start(interval * 1000)
        else:
            self._attr_poll_timer.stop()
        self._update_watcher_path()

    def apply_color_tag_config(self) -> None:
        """Re-read show_color_tags from config and apply immediately.

        Called by main_window._apply_options_changes() after the user saves
        preferences. Updates _color_tag_enabled, emits the column visibility
        signal so FilePanel shows/hides col 7 without a directory reload, and
        starts or stops the polling timer accordingly.
        """
        cfg = Config()
        enabled = bool(cfg.get("view", "show_color_tags", default=False))
        self._color_tag_enabled = enabled

        if not enabled:
            # Stop polling and tell the panel to hide the column immediately
            self._retire_tag_loader()
            self._color_tag_cache.clear()
            self._color_tag_poll_timer.stop()
            self.color_tag_column_visibility_changed.emit(False)
            return

        # Always re-apply polling interval immediately
        self._apply_color_tag_poll_config()

        # Feature enabled: re-scan or update visibility
        has_tags = any(v for v in self._color_tag_cache.values() if v)
        if has_tags:
            self.color_tag_column_visibility_changed.emit(True)
        else:
            self._start_tag_loader()

    def _update_watcher_path(self) -> None:
        watched = set(self._watcher.directories())
        should_watch = (
            not self._flat_view
            and os.path.isdir(self._path)
            and not self._file_op_in_progress
            and not self._is_path_excluded(self._path)
        )
        cfg = Config()
        if not cfg.get("auto_refresh", "watch_file_name_change"):
            should_watch = False

        if cfg.get("auto_refresh", "watch_only_foreground") and not self._app_is_active:
            should_watch = False

        if should_watch:
            if watched != {self._path}:
                if watched:
                    self._watcher.removePaths(list(watched))
                self._watcher.addPath(self._path)
        else:
            if watched:
                self._watcher.removePaths(list(watched))

    def set_app_active(self, active: bool) -> None:
        self._app_is_active = active
        cfg = Config()
        if cfg.get("auto_refresh", "watch_only_foreground"):
            if active and cfg.get("auto_refresh", "watch_attributes_change"):
                if not self._flat_view and os.path.isdir(self._path) and not self._is_path_excluded(self._path) and not self._file_op_in_progress:
                    self._update_attr_snapshot()
                    self._attr_poll_timer.start()
                    self._do_refresh()
            else:
                self._attr_poll_timer.stop()
        self._update_watcher_path()

    def _update_attr_snapshot(self) -> None:
        self._last_attr_snapshot = {
            e.name: _attr_key(e.is_dir, e.size, e.mtime)
            for e in self._all_entries if e.name != ".."
        }

    def _poll_attributes(self) -> None:
        """Timer tick: start a background scan; the result is compared on the GUI thread."""
        if self._flat_view or self.is_loading or self._calc_in_progress or self._is_editing or self._file_op_in_progress:
            return

        cfg = Config()
        if cfg.get("auto_refresh", "watch_only_foreground") and not self._app_is_active:
            return

        if "://" in self._path or self._is_path_excluded(self._path):
            return
        if self._attr_poll_worker is not None:
            return  # previous scan still running (slow disk): skip this tick

        worker = AttrPollWorker(self._attr_poll_generation, self._path, self.show_hidden, self)
        worker.scanned.connect(self._on_attr_poll_result)
        worker.finished.connect(functools.partial(self._on_attr_poll_finished, worker))
        self._attr_poll_worker = worker
        worker.start()

    def _on_attr_poll_finished(self, worker: AttrPollWorker) -> None:
        if self._attr_poll_worker is worker:
            self._attr_poll_worker = None
        try:
            worker.deleteLater()
        except RuntimeError:
            pass

    def _retire_attr_poll_worker(self) -> None:
        """Supersede a running poll scan without blocking the GUI thread."""
        self._attr_poll_generation += 1
        worker = self._attr_poll_worker
        self._attr_poll_worker = None
        if worker is None:
            return
        try:
            worker.blockSignals(True)
            worker.requestInterruption()
            worker.setParent(None)
        except RuntimeError:
            return
        delete_thread_when_finished(worker)

    def _on_attr_poll_result(self, generation: int, path: str, snapshot: object) -> None:
        if generation != self._attr_poll_generation or path != self._path:
            return
        if snapshot is None:
            return  # unreadable/vanished dir: the watcher/load-error path handles it
        if self._flat_view or self.is_loading or self._calc_in_progress or self._is_editing or self._file_op_in_progress:
            return
        if snapshot != self._last_attr_snapshot:
            self._do_refresh()

    def _is_path_excluded(self, path: str) -> bool:
        cfg = Config()
        if not cfg.get("auto_refresh", "watch_exclude_dirs"):
            return False
        excludes_raw = cfg.get("auto_refresh", "exclude_dirs_list", default="").splitlines()
        excludes = [x.strip() for x in excludes_raw if x.strip()]
        if not excludes:
            return False

        norm_path = os.path.normpath(os.path.abspath(path))
        if sys.platform in ("darwin", "win32"):
            norm_path_cmp = norm_path.lower()
        else:
            norm_path_cmp = norm_path

        for excl in excludes:
            norm_excl = os.path.normpath(os.path.abspath(excl))
            if sys.platform in ("darwin", "win32"):
                norm_excl_cmp = norm_excl.lower()
            else:
                norm_excl_cmp = norm_excl

            if norm_path_cmp == norm_excl_cmp or norm_path_cmp.startswith(norm_excl_cmp + os.sep):
                return True
        return False

    def shutdown(self) -> None:
        """Cancel and wait for all background loaders to prevent QThread destroyed while running."""
        self._nav_token += 1
        try:
            self._attr_poll_timer.stop()
            self._retire_attr_poll_worker()
            self._thumb_repaint_timer.stop()
            if self._thumb_mgr is not None:
                try:
                    self._thumb_mgr.thumbnail_ready.disconnect(self._on_thumbnail_ready)
                except (RuntimeError, TypeError):
                    pass
                self._thumb_mgr = None
            self._refresh_timer.stop()
            self._color_tag_poll_timer.stop()
        except (TypeError, RuntimeError, AttributeError):
            pass

        if getattr(self, "_tag_loader", None) is not None:
            tag_loader = self._tag_loader
            self._tag_loader = None
            try:
                tag_loader.blockSignals(True)
            except Exception:
                pass
            safe_qthread_cleanup(tag_loader, wait_ms=200)

        try:
            self._watcher.blockSignals(True)
            dirs = self._watcher.directories()
            if dirs:
                self._watcher.removePaths(dirs)
        except (TypeError, RuntimeError, AttributeError, Exception):
            pass

        if self._loader is not None:
            loader = self._loader
            self._loader = None
            try:
                loader.blockSignals(True)
                loader.cancel()
            except Exception:
                pass
            safe_qthread_cleanup(loader, wait_ms=200)

        for loader in list(self._orphaned_loaders):
            try:
                loader.blockSignals(True)
                loader.cancel()
            except Exception:
                pass
            safe_qthread_cleanup(loader, wait_ms=200)
        self._orphaned_loaders.clear()

        for checker in list(self._isdir_checkers):
            try:
                checker.blockSignals(True)
            except Exception:
                pass
            safe_qthread_cleanup(checker, wait_ms=100)
        self._isdir_checkers.clear()

        # Clear large data structures and entry lists to free memory immediately
        self._all_entries.clear()
        self._entries.clear()
        self._pending_entries.clear()
        self._last_attr_snapshot.clear()
        self._semantic_snapshot = None
        self._selected.clear()
        self._hidden_selected = []

    def cleanup(self) -> None:
        self.shutdown()

    def __del__(self) -> None:
        if sys.is_finalizing():
            return
        try:
            self.shutdown()
        except (RuntimeError, ReferenceError, TypeError, Exception):
            pass

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0  # flat table: items have no children
        return len(self._entries)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return NUM_COLS

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            names = _col_names()
            if 0 <= section < len(names):
                return names[section]
        return None

    def match(self, start: QModelIndex, role: int, value: object, hits: int = 1, flags: Qt.MatchFlag = Qt.MatchFlag.MatchStartsWith | Qt.MatchFlag.MatchWrap) -> list[QModelIndex]:
        if role == Qt.ItemDataRole.DisplayRole and isinstance(value, str):
            text = value.lower()
            results = []
            start_row = start.row()
            total_rows = self.rowCount()
            if total_rows == 0:
                return []
                
            for i in range(total_rows):
                row = (start_row + i) % total_rows
                if not (flags & Qt.MatchFlag.MatchWrap) and start_row + i >= total_rows:
                    break
                    
                entry = self.entry_at(row)
                if not entry:
                    continue
                
                matched = False
                name_l = entry.name.lower()
                pinyin_l = entry.pinyin_initials
                
                if flags & Qt.MatchFlag.MatchStartsWith:
                    matched = name_l.startswith(text) or pinyin_l.startswith(text)
                elif flags & Qt.MatchFlag.MatchContains:
                    matched = (text in name_l) or (text in pinyin_l)
                elif flags & Qt.MatchFlag.MatchExactly:
                    matched = (name_l == text) or (pinyin_l == text)
                else:
                    # fallback to startsWith if nothing specified
                    matched = name_l.startswith(text) or pinyin_l.startswith(text)
                    
                if matched:
                    results.append(self.index(row, start.column()))
                    if len(results) >= hits and hits != -1:
                        break
                        
            if results:
                return results
                
        return super().match(start, role, value, hits, flags)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        if row >= len(self._entries):
            return None
        entry = self._entries[row]

        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            # Color tag column: return cached tag list (never blocks — loaded in background)
            if col == COL_IDX.get("color_tag", 7):
                path = getattr(entry, "path", None) or getattr(entry, "full_path", None)
                if path:
                    return self._color_tag_cache.get(path, [])
                return []
            return self._cell_text(entry, col)

        if role == Qt.ItemDataRole.ToolTipRole and col == COL_IDX.get("color_tag", 7):
            path = getattr(entry, "path", None) or getattr(entry, "full_path", None)
            tags = self._color_tag_cache.get(path, []) if path else []
            if tags:
                from atbcmder.platform.macos_color_tags import localize_tag_name
                names = [loc for t in tags if t and (loc := localize_tag_name(t))]
                if names:
                    return ", ".join(names)
            return tr("No tag")

        if role == Qt.ItemDataRole.DecorationRole and col == 0:
            # Respect the "show_icons" setting — return None to suppress icons.
            if not self._cfg.get("view", "show_icons", default=True):
                return None
            if self._thumbnail_mode:
                thumb = _thumbnail_for_entry(entry)
                if thumb is not None:
                    return thumb
            return _icon_for_entry(entry)

        if role == Qt.ItemDataRole.ForegroundRole:
            theme = ThemeManager.instance().get_theme()
            is_dark = ThemeManager.instance().is_dark()
            if row in self._selected:
                if theme == "stylish":
                    return QColor("#FFFFFF") if (row == self._active_row and getattr(self, "_is_active_panel", True)) else QColor("#99CCFF" if is_dark else "#004085")
                return QColor("#FFFFFF")
            if entry.is_link:
                if entry.is_dir:
                    return QColor("#E74C3C" if not is_dark else "#F1948A")
                return QColor("#2980B9" if not is_dark else "#5DADE2")
            if entry.is_dir:
                return QColor("#2C3E50" if not is_dark else "#85C1E9")
            return QColor("#555555" if not is_dark else "#D0D3D4")

        if role == Qt.ItemDataRole.BackgroundRole:
            theme = ThemeManager.instance().get_theme()
            if theme == "stylish":
                return None
            is_dark = ThemeManager.instance().is_dark()
            is_sel = row in self._selected
            is_act = (row == self._active_row) and getattr(self, "_is_active_panel", True)
            if is_sel and is_act:
                return QColor("#E67E22" if not is_dark else "#CA6F1E")  # Active selected
            elif is_sel:
                return QColor("#D35400" if not is_dark else "#BA4A00")  # Selected
            elif is_act:
                return QColor("#EAEDED" if not is_dark else "#2C3E50")  # Active focused
            return None

        if role == Qt.ItemDataRole.TextAlignmentRole:
            if col == COL_IDX.get("size", 2):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        if role == Qt.ItemDataRole.UserRole:
            return entry

        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        default_flags = super().flags(index)
        if not index.isValid():
            return default_flags
        row, col = index.row(), index.column()
        if row < len(self._entries):
            entry = self._entries[row]
            if entry.name != "..":
                default_flags |= Qt.ItemFlag.ItemIsDragEnabled
            if col == COL_IDX.get("name", 0) and entry.name != "..":
                default_flags |= Qt.ItemFlag.ItemIsEditable
        return default_flags

    def setData(self, index: QModelIndex, value: object, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if role == Qt.ItemDataRole.EditRole and index.isValid():
            row, col = index.row(), index.column()
            if col == COL_IDX.get("name", 0) and row < len(self._entries):
                entry = self._entries[row]
                if entry.name == "..":
                    return False
                new_name = str(value).strip()
                if new_name and new_name != entry.name:
                    import os
                    from .file_ops import rename_file
                    parent_path = os.path.dirname(entry.path) if self.is_semantic_results else self._path
                    new_path = os.path.join(parent_path, new_name)
                    res = rename_file(entry.path, new_path)
                    if res.success:
                        entry.name = new_name
                        entry.path = new_path
                        self.dataChanged.emit(index, index)
                        return True
                    else:
                        from PySide6.QtWidgets import QMessageBox
                        QMessageBox.critical(None, tr("Error"), res.message)
                        return False
        return False

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_col = column
        self._sort_order = order
        self.layoutAboutToBeChanged.emit()
        old_entries = list(self._entries)
        selected_objs = [old_entries[r] for r in self._selected if 0 <= r < len(old_entries)]
        active_obj = old_entries[self._active_row] if 0 <= self._active_row < len(old_entries) else None
        persistent = self.persistentIndexList()
        persistent_objs = [old_entries[i.row()] if 0 <= i.row() < len(old_entries) else None for i in persistent]
        self._sort_entries()
        # Selection/cursor are row numbers: remap them by entry identity.
        new_row = {id(e): i for i, e in enumerate(self._entries)}
        self._selected = {new_row[id(e)] for e in selected_objs if id(e) in new_row}
        if active_obj is not None and id(active_obj) in new_row:
            self._active_row = new_row[id(active_obj)]
        if persistent:
            self.changePersistentIndexList(persistent, [
                self.index(new_row[id(o)], i.column()) if o is not None and id(o) in new_row else QModelIndex()
                for i, o in zip(persistent, persistent_objs)
            ])
        self.layoutChanged.emit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def current_path(self) -> str:
        return self._path

    @property
    def is_semantic_results(self) -> bool:
        return self._semantic_snapshot is not None

    @property
    def is_search_results(self) -> bool:
        return self._path.startswith("search://")

    @property
    def entries(self) -> list[FileEntry]:
        return self._entries

    @property
    def selected_indices(self) -> set[int]:
        return self._selected

    def is_selected(self, row: int) -> bool:
        """Return True if row is currently selected."""
        return row in self._selected

    def selected_entries(self) -> list[FileEntry]:
        return [self._entries[i] for i in sorted(self._selected) if i < len(self._entries)]

    def entry_at(self, row: int) -> FileEntry | None:
        if 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def index_of_name(self, name: str) -> int:
        for i, e in enumerate(self._entries):
            if e.name == name:
                return i
        return -1

    def request_focus(self, name: str) -> None:
        """Request that the given entry name be focused upon the next load or refresh."""
        self._pending_focus_name = name

    def navigate_to(self, path: str, push_history: bool = True, flat_view: bool | None = None,
                    _history_snapshot: tuple | None = None) -> None:
        """Change the directory. Does nothing if already there.

        The change is committed only once the listing loads; if the target turns
        out not to be a directory or cannot be read, the model rolls back to the
        last directory that was displayed successfully (issue #114).
        """
        if self.is_semantic_results:
            self.exit_semantic_results()
        if path.startswith("search://"):
            return
        is_vfs = path.startswith("vfs://")
        if not is_vfs:
            path = os.path.normpath(expand_path(path))

        if self._path == path and flat_view is None:
            return

        self._begin_navigation(_history_snapshot)
        self._retire_attr_poll_worker()
        if self._thumb_mgr is not None:
            self._thumb_mgr.cancel_pending(os.path.join(self._path, ""))
        self._nav_token += 1
        token = self._nav_token
        self._pending_nav_token = token
        self._is_loading_flag = True

        if is_vfs:
            self._on_isdir_result(path, True, push_history, token, flat_view)
        else:
            checker = IsDirChecker(path)
            checker.result_ready.connect(
                lambda p, is_d, ph=push_history, t=token, fv=flat_view, m=self: _safe_isdir_result(m, p, is_d, ph, t, fv)
            )
            checker.finished.connect(
                lambda ch=checker: self._remove_isdir_checker(ch)
            )
            self._isdir_checkers.append(checker)
            checker.start()

    def _begin_navigation(self, history_snapshot: tuple | None = None) -> None:
        """Remember the last committed state unless a navigation is already pending."""
        if self._nav_rollback is not None:
            return  # keep the state that was actually displayed
        self._nav_rollback = {
            "path": self._path,
            "flat_view": self._flat_view,
            "selected": set(self._selected),
            "hidden_selected": list(self._hidden_selected),
            "history": history_snapshot if history_snapshot is not None else self._nav_history.snapshot(),
        }

    def _rollback_navigation(self, failed_path: str) -> None:
        """Undo an uncommitted navigation to *failed_path* after it could not be loaded."""
        rb = self._nav_rollback
        self._nav_rollback = None
        self.last_failed_path = failed_path
        if rb is None:
            return
        self._nav_history.restore(rb["history"])
        self._nav_history.discard(failed_path)
        flat_changed = rb["flat_view"] != self._flat_view
        if flat_changed:
            self._flat_view = rb["flat_view"]
            self.flat_view_changed.emit(self._flat_view)
        old_path = rb["path"]
        if not old_path:
            # First load failed: never show a listing that does not belong to the path.
            self.beginResetModel()
            self._all_entries = []
            self._entries = []
            self._selected.clear()
            self._hidden_selected = []
            self._active_row = -1
            self.endResetModel()
            self._emit_selection_changed()
            return
        if old_path == self._path:
            # Path unchanged (is-dir check failed, or a flat-view toggle failed):
            # only reload if the flat-view switch already discarded the listing.
            if flat_changed:
                self._is_navigation = True
                self._load_directory()
            return
        self._path = old_path
        self._selected = rb["selected"]
        self._hidden_selected = rb["hidden_selected"]
        self._is_path_navigation = False
        self.path_changed.emit(self._path)
        self._update_watcher_path()
        if self._flat_view or not self._all_entries:
            # Previous entries were discarded while loading (flat view): reload them.
            self._is_navigation = True
            self._load_directory()
        else:
            self._emit_selection_changed()

    def _remove_isdir_checker(self, checker) -> None:
        try:
            self._isdir_checkers.remove(checker)
        except ValueError:
            pass
        checker.deleteLater()

    def _on_isdir_result(self, path: str, is_dir: bool, push_history: bool, token: int, explicit_flat_view: bool | None = None) -> None:
        if token != self._nav_token:
            return
        self._pending_nav_token = None
        if not is_dir:
            self._is_loading_flag = False
            self._rollback_navigation(path)
            self.load_error.emit(safe_tr("Not a directory: %s", path))
            return

        if explicit_flat_view is not None:
            self._flat_view = explicit_flat_view
            self.flat_view_changed.emit(explicit_flat_view)
        elif self._flat_view and self._path != path:
            # Auto-exit flat view when navigating to a different directory.
            self._flat_view = False
            self.flat_view_changed.emit(False)

        if push_history:
            self._nav_history.push(
                path,
                cursor=self.active_entry_name(),
            )
        else:
            self._nav_history.set_current(path)
        self._path = path
        self._selected.clear()
        self._hidden_selected = []
        self._is_navigation = True
        self._is_path_navigation = True
        self.path_changed.emit(self._path)
        self._load_directory()
        self.apply_auto_refresh_config()

    def navigate_parent(self) -> None:
        if self.is_semantic_results:
            self.exit_semantic_results()
            return
        if self.is_search_results:
            active_fe = self.get_active_entry()
            if active_fe and active_fe.path:
                parent_dir = os.path.dirname(active_fe.path)
                if os.path.exists(parent_dir):
                    self._save_cursor_for_path(parent_dir, os.path.basename(active_fe.path))
                    self.navigate_to(parent_dir)
                    return
            if self.history_back():
                return
            return
        if self._path.startswith("vfs://"):
            # Check if this is a network VFS (vfs://scheme://...) or archive VFS (vfs:///path/to/file/...)
            path_without_vfs = self._path[6:]  # strip "vfs://"
            
            if "::" in path_without_vfs:
                # Chained VFS (e.g. zip://inner::sftp://host/file.zip)
                prefix, target_url = path_without_vfs.rsplit("::", 1)
                scheme, inner_path = prefix.split("://", 1) if "://" in prefix else (prefix, "")
                if inner_path.startswith("//"):
                    inner_path = inner_path[2:]
                inner_path = inner_path.rstrip("/")
                clean_target = target_url.rstrip("/")
                
                if not inner_path or inner_path == "/":
                    # Root of zip, return to the folder containing the archive
                    target_parent = clean_target.rsplit("/", 1)[0]
                    self._save_cursor_for_path(f"vfs://{target_parent}/", clean_target.rsplit("/", 1)[-1])
                    self.navigate_to(f"vfs://{target_parent}/")
                else:
                    # Go up one level inside the archive
                    if "/" in inner_path:
                        parent_inner = inner_path.rsplit("/", 1)[0]
                    else:
                        parent_inner = ""
                    parent_url = f"vfs://{scheme}://{parent_inner}::{clean_target}/"
                    self._save_cursor_for_path(parent_url, inner_path.rsplit("/", 1)[-1])
                    self.navigate_to(parent_url)
                return

            is_network_vfs = "://" in path_without_vfs
            
            if is_network_vfs:
                # Network VFS: e.g. vfs://sftp://user@host/path/to/dir/
                from atbcmder.vfs.base_network import parse_vfs_url
                import dataclasses
                url_obj = parse_vfs_url(self._path)
                if url_obj:
                    remote_path = url_obj.path.rstrip("/")
                    if not remote_path or remote_path == "/":
                        # Already at root — cannot go higher within this VFS
                        return
                    parent_dir = remote_path.rsplit("/", 1)[0]
                    target_path = "/" if not parent_dir or parent_dir == "/" else f"{parent_dir}/"
                    new_url = dataclasses.replace(url_obj, path=target_path)
                    parent_uri = new_url.uri
                    self._save_cursor_for_path(parent_uri, self._path.rstrip("/").rsplit("/", 1)[-1])
                    self.navigate_to(parent_uri)
                return
            
            # Archive VFS: vfs:///local/path/to/archive.zip/inner/path
            current_path = self._path.rstrip("/")
            archive_path, internal_path = split_archive_vfs_path(self._path)
            if not archive_path:
                # Archive vanished or URI is malformed: never fall back to dirname("") (= CWD).
                return
            if not internal_path.strip("/"):
                parent = os.path.dirname(archive_path)
                self._save_cursor_for_path(parent, os.path.basename(archive_path))
                self.navigate_to(parent)
            else:
                parent_parts = internal_path.rstrip('/').rsplit('/', 1)
                if len(parent_parts) > 1:
                    parent = f"vfs://{archive_path}/{parent_parts[0]}/"
                else:
                    parent = f"vfs://{archive_path}/"
                self._save_cursor_for_path(parent, current_path.rsplit("/", 1)[-1])
                self.navigate_to(parent)
        else:
            parent = str(Path(self._path).parent)
            if parent != self._path:
                self._save_cursor_for_path(parent, os.path.basename(self._path))
                self.navigate_to(parent)

    def history_back(self) -> bool:
        if self._path:
            active_name = self.active_entry_name()
            if active_name:
                self._nav_history.save_cursor(self._path, active_name)
        snap = self._nav_history.snapshot()
        prev = self._nav_history.back()
        if prev is None:
            return False
        self.navigate_to(prev, push_history=False, _history_snapshot=snap)
        return True

    def history_forward(self) -> bool:
        if self._path:
            active_name = self.active_entry_name()
            if active_name:
                self._nav_history.save_cursor(self._path, active_name)
        snap = self._nav_history.snapshot()
        nxt = self._nav_history.forward()
        if nxt is None:
            return False
        self.navigate_to(nxt, push_history=False, _history_snapshot=snap)
        return True

    def refresh(self) -> None:
        if self.is_semantic_results:
            refreshed = [FileEntry(filepath=entry.path) for entry in self._all_entries
                         if os.path.exists(entry.path)]
            self.set_semantic_results(refreshed, self._semantic_query)
            return
        if self.is_search_results:
            refreshed = [fe.path for fe in self._all_entries if os.path.exists(fe.path) or os.path.islink(fe.path)]
            search_title = self._path[len("search://"):] if self._path.startswith("search://") else "Search Results"
            self.set_search_results(refreshed, search_name=search_title)
            return
        self._is_navigation = False
        self._load_directory()

    def set_semantic_results(
        self,
        entries: list[FileEntry],
        query: str,
        group_by: str = "",
    ) -> None:
        if self._semantic_snapshot is None:
            self._semantic_snapshot = (
                list(self._all_entries),
                list(self._entries),
                set(self._selected),
                self._active_row,
                self._filter_text,
                self._filter_options,
            )
        self._loader_token += 1
        if is_thread_running(self._loader):
            try:
                self._loader.cancel()
            except (TypeError, RuntimeError):
                pass
        watched = self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)

        if group_by == "ext":
            entries.sort(key=lambda entry: (entry.ext or "[no extension]", entry.name.lower()))
        elif group_by == "date":
            entries.sort(key=lambda entry: (-int(entry.mtime // 86400), entry.name.lower()))
        elif group_by == "type":
            entries.sort(key=lambda entry: (not entry.is_dir, entry.ext, entry.name.lower()))
        elif group_by == "size":
            entries.sort(key=lambda entry: (entry.is_dir, entry.size, entry.name.lower()))
        elif group_by == "directory":
            entries.sort(key=lambda entry: (entry.rel_dir, entry.name.lower()))

        self.beginResetModel()
        self._all_entries = list(entries)
        self._entries = list(entries)
        self._selected.clear()
        self._hidden_selected = []
        self._active_row = 0 if entries else -1
        self._filter_text = ""
        self._semantic_query = query
        self._pending_entries = []
        self.endResetModel()
        self._is_loading_flag = False
        self._emit_selection_changed()
        if self._active_row >= 0:
            self.cursor_restored.emit(self._active_row)
        self.status_changed.emit(f"{len(entries)} Semantic Filter results")

    def exit_semantic_results(self) -> bool:
        snapshot = self._semantic_snapshot
        if snapshot is None:
            return False
        all_entries, entries, selected, active_row, filter_text, filter_options = snapshot
        self.beginResetModel()
        self._all_entries = all_entries
        self._entries = entries
        self._selected = selected
        self._active_row = active_row
        self._filter_text = filter_text
        self._filter_options = filter_options
        self._semantic_snapshot = None
        self._semantic_query = ""
        self.endResetModel()
        self._emit_selection_changed()
        if self._active_row >= 0:
            self.cursor_restored.emit(self._active_row)
        self._update_watcher_path()
        self.status_changed.emit(
            f"{len(self._entries)} items in {os.path.basename(self._path) or self._path}"
        )
        return True

    def set_search_results(
        self,
        filepaths: list[str],
        search_name: str = "Search Results",
    ) -> None:
        """Load a list of search result file paths into the model."""
        self._nav_token += 1
        for ch in list(self._isdir_checkers):
            try:
                ch.result_ready.disconnect()
            except (RuntimeError, TypeError):
                pass
            self._remove_isdir_checker(ch)

        entries: list[FileEntry] = []
        for fp in filepaths:
            if not os.path.exists(fp) and not os.path.islink(fp):
                continue
            fe = FileEntry(filepath=fp)
            fe.rel_dir = os.path.dirname(fp)
            entries.append(fe)

        self._loader_token += 1
        if is_thread_running(self._loader):
            try:
                self._loader.cancel()
            except (TypeError, RuntimeError):
                pass
        watched = self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)

        self._nav_rollback = None
        self.beginResetModel()
        self._path = f"search://{search_name}"
        self._all_entries = list(entries)
        self._entries = list(entries)
        self._selected.clear()
        self._hidden_selected = []
        self._active_row = 0 if entries else -1
        self._filter_text = ""
        self._pending_entries = []
        self._pending_nav_token = None
        self.endResetModel()
        self._is_loading_flag = False
        self.path_changed.emit(self._path)
        self._emit_selection_changed()
        if self._active_row >= 0:
            self.cursor_restored.emit(self._active_row)
        self.status_changed.emit(safe_tr("%d search result(s)", len(entries)))

    def toggle_selection(self, row: int) -> None:
        if 0 <= row < len(self._entries):
            if self._entries[row].name == "..":
                return
            if row in self._selected:
                self._selected.discard(row)
            else:
                self._selected.add(row)
            self._emit_row_changed(row)
            self._emit_selection_changed()

    def toggle_range_selection(self, start_row: int, end_row: int) -> None:
        """Toggle selection for all entries between start_row and end_row inclusive."""
        if not self._entries:
            return
        min_row = max(0, min(start_row, end_row))
        max_row = min(len(self._entries) - 1, max(start_row, end_row))
        if min_row > max_row:
            return

        for row in range(min_row, max_row + 1):
            if self._entries[row].name == "..":
                continue
            if row in self._selected:
                self._selected.discard(row)
            else:
                self._selected.add(row)

        self.dataChanged.emit(
            self.index(min_row, 0),
            self.index(max_row, NUM_COLS - 1),
        )
        self._emit_selection_changed()

    def select_range(self, start_row: int, end_row: int, selected: bool = True) -> None:
        """Set selection state for all entries between start_row and end_row inclusive."""
        if not self._entries:
            return
        min_row = max(0, min(start_row, end_row))
        max_row = min(len(self._entries) - 1, max(start_row, end_row))
        if min_row > max_row:
            return

        for row in range(min_row, max_row + 1):
            if self._entries[row].name == "..":
                continue
            if selected:
                self._selected.add(row)
            else:
                self._selected.discard(row)

        self.dataChanged.emit(
            self.index(min_row, 0),
            self.index(max_row, NUM_COLS - 1),
        )
        self._emit_selection_changed()

    def select_indices(self, indices: set[int] | list[int], add: bool = False) -> None:
        """Set selected indices directly or add to existing selection."""
        valid_indices = {
            i for i in indices
            if 0 <= i < len(self._entries) and self._entries[i].name != ".."
        }
        if add:
            self._selected.update(valid_indices)
        else:
            self._selected = valid_indices

        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def select_all(self) -> None:
        self._selected = {
            i for i, entry in enumerate(self._entries)
            if entry.name != ".."
        }
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def set_paths_selected(
        self,
        paths: list[str] | tuple[str, ...],
        *,
        selected: bool = True,
        replace: bool = True,
        target_type: str = "all",
    ) -> int:
        normalized_paths = {
            _path_match_key(path)
            for path in paths
        }
        matched_rows: set[int] = set()
        for row, entry in enumerate(self._entries):
            if entry.name == "..":
                continue
            if target_type == "files" and entry.is_dir:
                continue
            if target_type == "directories" and not entry.is_dir:
                continue
            normalized_entry = _path_match_key(entry.path)
            if normalized_entry in normalized_paths:
                matched_rows.add(row)

        if selected:
            self._selected = matched_rows if replace else self._selected | matched_rows
        else:
            if replace:
                self._selected.clear()
                self._hidden_selected = []
            else:
                self._selected -= matched_rows

        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        if matched_rows:
            self._active_row = min(matched_rows)
            self.cursor_restored.emit(self._active_row)
        self._emit_selection_changed()
        return len(matched_rows)

    def invert_paths_selected(
        self,
        paths: list[str] | tuple[str, ...],
        *,
        target_type: str = "all",
    ) -> int:
        normalized_paths = {_path_match_key(path) for path in paths}
        matched_rows: set[int] = set()
        for row, entry in enumerate(self._entries):
            if entry.name == "..":
                continue
            if target_type == "files" and entry.is_dir:
                continue
            if target_type == "directories" and not entry.is_dir:
                continue
            if _path_match_key(entry.path) in normalized_paths:
                matched_rows.add(row)

        self._selected.symmetric_difference_update(matched_rows)
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        if matched_rows:
            self._active_row = min(matched_rows)
            self.cursor_restored.emit(self._active_row)
        self._emit_selection_changed()
        return len(matched_rows)

    def deselect_all(self) -> None:
        self._selected.clear()
        self._hidden_selected = []
        if hasattr(self, "_nav_history") and self._path:
            self._nav_history.save_selection(self._path, set())
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def invert_selection(self) -> None:
        all_selectable = {
            i for i, entry in enumerate(self._entries)
            if entry.name != ".."
        }
        self._selected = all_selectable - self._selected
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def select_by_pattern(self, pattern: str, select: bool = True) -> None:
        import fnmatch
        for i, entry in enumerate(self._entries):
            if entry.name == "..":
                continue
            if fnmatch.fnmatch(entry.name, pattern):
                if select:
                    self._selected.add(i)
                else:
                    self._selected.discard(i)
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, NUM_COLS - 1),
            )
        self._emit_selection_changed()

    def deselect_by_pattern(self, pattern: str) -> None:
        self.select_by_pattern(pattern, select=False)


    @property
    def show_hidden(self) -> bool:
        return self._cfg.get("view", "show_hidden", default=False)

    def set_show_hidden(self, val: bool) -> None:
        self._cfg.set("view", "show_hidden", val)
        self.refresh()

    @property
    def flat_view(self) -> bool:
        return self._flat_view

    @property
    def is_loading(self) -> bool:
        return self._is_loading_flag or bool(self._pending_entries)

    def set_flat_view(self, val: bool) -> None:
        if self._flat_view != val:
            self._flat_view = val
            self.apply_auto_refresh_config()
            self.flat_view_changed.emit(val)
            if self.is_semantic_results or self.is_search_results:
                self.refresh()
                return
            # refresh() would mark this as a watcher reload (_is_navigation=False)
            # and drop the streamed batches; a view switch is a navigation.
            self._is_navigation = True
            self._load_directory()

    def _on_thumbnail_ready(self, _path: str, _pixmap: object) -> None:
        if self._thumbnail_mode and not self._thumb_repaint_timer.isActive():
            self._thumb_repaint_timer.start()

    def _emit_thumbnail_repaint(self) -> None:
        if self._thumbnail_mode and self._entries:
            self.dataChanged.emit(
                self.index(0, 0), self.index(len(self._entries) - 1, 0),
                [Qt.ItemDataRole.DecorationRole],
            )

    def set_thumbnail_mode(self, enabled: bool) -> None:
        """Toggle thumbnail mode — image files show actual content thumbnails."""
        if self._thumbnail_mode != enabled:
            self._thumbnail_mode = enabled
            if enabled and self._thumb_mgr is None:
                self._thumb_mgr = _get_thumb_mgr()
                self._thumb_mgr.thumbnail_ready.connect(self._on_thumbnail_ready)
            if not enabled and self._thumb_mgr is not None:
                # The manager is shared: only cancel this panel's directory.
                self._thumb_mgr.cancel_pending(os.path.join(self._path, ""))
            if self._entries:
                top_left = self.index(0, 0)
                bottom_right = self.index(len(self._entries) - 1, 0)
                self.dataChanged.emit(top_left, bottom_right, [Qt.ItemDataRole.DecorationRole])

    def set_filter(self, filter_text: str, options: QuickSearchOptions | None = None) -> None:
        new_options = options or QuickSearchOptions.from_config(self._cfg)
        if self._filter_text != filter_text or getattr(self, "_filter_options", None) != new_options:
            active_name = self.active_entry_name()
            # Selection survives filtering by identity: visible rows are
            # remapped, hidden ones are parked and restored when shown again.
            keep_ids = {id(e) for e in self._all_entries}
            selected_objs = [self._entries[r] for r in self._selected if 0 <= r < len(self._entries)]
            selected_objs += [e for e in self._hidden_selected if id(e) in keep_ids]

            self._filter_text = filter_text
            self._filter_options = new_options
            # Views skip column auto-fit for filter resets (one per keystroke).
            self._filter_reset_in_progress = True
            self.beginResetModel()
            self._apply_filter(emit_reset=False)
            self._sort_entries()

            new_active_row = -1
            if self._filter_text:
                # When filter text is non-empty, automatically switch focus to the first matching file/directory
                first_match_row = 0
                if len(self._entries) > 1 and self._entries[0].name == "..":
                    first_match_row = 1
                elif len(self._entries) == 0:
                    first_match_row = -1
                new_active_row = first_match_row
            else:
                # When filter is cleared, restore focus to previous active entry if still present
                if active_name:
                    for i, entry in enumerate(self._entries):
                        if entry.name == active_name:
                            new_active_row = i
                            break
                if new_active_row < 0:
                    new_active_row = 0 if len(self._entries) > 0 else -1

            new_row = {id(e): i for i, e in enumerate(self._entries)}
            self._selected = {new_row[id(e)] for e in selected_objs if id(e) in new_row}
            self._hidden_selected = [e for e in selected_objs if id(e) not in new_row]

            try:
                self.endResetModel()
            finally:
                self._filter_reset_in_progress = False

            self._active_row = new_active_row
            if self._active_row >= 0:
                self.cursor_restored.emit(self._active_row)

    def _apply_filter(self, emit_reset: bool = True) -> None:
        if not self._filter_text:
            self._entries = list(self._all_entries)
        else:
            options = self._filter_options
            if options is None:
                options = QuickSearchOptions.from_config(self._cfg)
            patterns = prepare_filter_patterns(self._filter_text, options, filter_mode=True)
            self._entries = [
                e for e in self._all_entries
                if e.name == ".." or (
                    item_type_matches(e.is_dir, options.items)
                    and matches_prepared_patterns(
                        e.name,
                        patterns,
                        options,
                        pinyin_initials=e.pinyin_initials,
                        pinyin_full=e.pinyin_full,
                    )
                )
            ]
        
        # Deselect items that are no longer visible
        valid_indices = set(range(len(self._entries)))
        self._selected = self._selected.intersection(valid_indices)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _load_directory(self) -> None:
        if is_thread_running(self._loader):
            try:
                self._loader.loaded.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self._loader.batch.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self._loader.progress.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self._loader.error.disconnect()
            except (TypeError, RuntimeError):
                pass
            try:
                self._loader.cancel()
            except (TypeError, RuntimeError):
                pass
            old_loader = self._loader
            self._orphaned_loaders.append(old_loader)
            try:
                old_loader.finished.connect(lambda l=old_loader: self._cleanup_orphaned_loader(l))
            except (TypeError, RuntimeError):
                pass
        else:
            self._loader = None

        self._loader_token += 1
        token = self._loader_token

        excludes_cfg = self._cfg.get("flat_view", "exclude_dirs", default=[])
        excludes = set(DirectoryLoader._DEFAULT_EXCLUDES) | set(excludes_cfg or [])
        batch_size = self._cfg.get("flat_view", "batch_size", default=400)
        self._flat_soft_cap = self._cfg.get("flat_view", "soft_cap", default=50000)
        self._pending_entries = []
        self._flat_capped = False

        if self._flat_view:
            self.beginResetModel()
            self._all_entries = []
            self._entries = []
            self.endResetModel()

        loader = DirectoryLoader(self._path, self.show_hidden, self._flat_view,
                                 excludes=excludes, batch_size=batch_size)
        weak_self = weakref.ref(self)
        def _on_loaded_weakref(entries, path, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_loaded(entries, path, t)
        def _on_batch_weakref(entries, path, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_batch(entries, path, t)
        def _on_progress_weakref(nd, nf, cur, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_progress(nd, nf, cur)
        def _on_error_weakref(msg, path, t=token):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    obj._on_load_error(msg, path, t)
        def _on_loader_finished(l=loader):
            obj = weak_self()
            if obj is not None:
                import shiboken6
                if shiboken6.isValid(obj):
                    if obj._loader is l:
                        obj._loader = None
                    if l in obj._orphaned_loaders:
                        obj._orphaned_loaders.remove(l)

        loader.loaded.connect(_on_loaded_weakref)
        loader.batch.connect(_on_batch_weakref)
        loader.progress.connect(_on_progress_weakref)
        loader.error.connect(_on_error_weakref)
        loader.finished.connect(_on_loader_finished)
        loader.finished.connect(loader.deleteLater)
        self._loader = loader
        self._is_loading_flag = True
        loader.start()

    def _cleanup_orphaned_loader(self, loader: DirectoryLoader) -> None:
        if loader in self._orphaned_loaders:
            self._orphaned_loaders.remove(loader)
        import shiboken6
        if shiboken6.isValid(loader):
            try:
                loader.deleteLater()
            except (TypeError, RuntimeError):
                pass

    def _do_refresh(self) -> None:
        """Actually reload, called by the debounce timer (watcher-triggered)."""
        self._is_navigation = False
        self._load_directory()

    def _on_batch(self, entries: list[FileEntry], path: str, token: int) -> None:
        if token != self._loader_token or path != self._path:
            return
        if self._flat_capped:
            return
        cap = self._flat_soft_cap
        if cap and len(self._pending_entries) + len(entries) > cap:
            entries = entries[: max(0, cap - len(self._pending_entries))]
            self._pending_entries.extend(entries)
            self._flat_capped = True
            self.status_changed.emit(
                safe_tr("Flat view truncated at %d files - narrow scope or raise soft_cap in settings", cap)
            )
            if is_thread_running(self._loader):
                self._loader.cancel()
            # A cancelled loader never emits ``loaded``: finish the load here so
            # the capped results are shown and is_loading clears.
            self._on_loaded(list(self._pending_entries), path, token)
            return
        self._pending_entries.extend(entries)
        if not self._is_navigation:
            return
        # Stream into the live view now
        if entries:
            start = len(self._entries)
            self.beginInsertRows(QModelIndex(), start, start + len(entries) - 1)
            self._all_entries.extend(entries)
            self._entries.extend(entries)  # append, no sort/filter during streaming
            self.endInsertRows()

    def _on_progress(self, ndirs: int, nfiles: int, current: str) -> None:
        self.status_changed.emit(
            safe_tr("Scanning... %d dirs, %d files", ndirs, nfiles)
        )

    def _on_loaded(self, entries: list[FileEntry], path: str, token: int = -1) -> None:
        if token != self._loader_token:
            return
        if path != self._path:
            return
        if entries is None:
            return
        if self._pending_nav_token is None:
            self._nav_rollback = None  # navigation committed
        if self._pending_nav_token != self._nav_token:
            self._is_loading_flag = False
        # pending batches were progressive preview; loaded is authoritative
        self._pending_entries = []
        if self._flat_capped:
            cap = self._flat_soft_cap
            if cap and len(entries) > cap:
                entries = entries[:cap]
        if not self._is_navigation:
            self._apply_watcher_refresh(entries)
            return
        # --- rest unchanged (existing navigation reset path) ---
        active_name = None
        if self._pending_focus_name:
            active_name = self._pending_focus_name
            self._pending_focus_name = ""
        else:
            hist_cursor = self._nav_history.get_cursor(path)
            if hist_cursor:
                active_name = hist_cursor
            elif 0 <= self._active_row < len(self._entries):
                active_name = self._entries[self._active_row].name

        is_path_nav = getattr(self, "_is_path_navigation", False)
        if is_path_nav:
            selected_names = set()
            self._is_path_navigation = False
        else:
            selected_names = {self._entries[r].name for r in self._selected if 0 <= r < len(self._entries)}
        
        old_active_row = self._active_row
        self.beginResetModel()
        self._all_entries = entries
        self._apply_filter(emit_reset=False)
        self._sort_entries()
        
        self._selected.clear()
        self._hidden_selected = []
        new_active_row = -1
        for i, entry in enumerate(self._entries):
            if entry.name in selected_names:
                self._selected.add(i)
            if entry.name == active_name:
                new_active_row = i
                
        self.endResetModel()
        
        if new_active_row >= 0:
            self._active_row = new_active_row
            self.cursor_restored.emit(new_active_row)
        else:
            if not is_path_nav and 0 <= old_active_row < len(self._entries):
                self._active_row = old_active_row
            elif not is_path_nav and len(self._entries) > 0 and old_active_row >= len(self._entries):
                self._active_row = len(self._entries) - 1
            elif self._filter_text and len(self._entries) > 1 and self._entries[0].name == "..":
                self._active_row = 1
            else:
                self._active_row = 0 if len(self._entries) > 0 else -1
            if self._active_row >= 0:
                self.cursor_restored.emit(self._active_row)
        self.path_changed.emit(self._path)
        self._emit_selection_changed()
        self._update_attr_snapshot()
        self._update_watcher_path()
        self.status_changed.emit(
            safe_tr("%d items in %s", len(self._entries), os.path.basename(self._path) or self._path)
        )
        # Start background color tag scan for the newly loaded directory (macOS only)
        self._start_tag_loader()

    def _apply_watcher_refresh(self, entries: list[FileEntry]) -> None:
        """Apply a watcher-triggered refresh without touching scroll position.

        Strategy:
        - Same file set → pure dataChanged (fastest, zero scroll impact);
          respects updated_files_position to relocate changed entries
        - Files added / removed → clean model reset with preserved selection
          and cursor; respects new_files_position for newly appeared entries
        """
        from atbcmder.core.config import Config
        cfg = Config()
        new_pos: str = cfg.get("view", "new_files_position", default="sorted")
        upd_pos: str = cfg.get("view", "updated_files_position", default="no_change")

        new_by_name: dict[str, FileEntry] = {e.name: e for e in entries}

        # PRESERVE calculated directory sizes that would otherwise be overwritten
        # by the fresh uncalculated (-1) sizes from the DirectoryLoader.
        for old_entry in self._all_entries:
            if old_entry.is_dir and old_entry.size != -1:
                new_entry = new_by_name.get(old_entry.name)
                if new_entry:
                    new_entry.size = old_entry.size

        old_name_set: set[str] = {e.name for e in self._all_entries}
        new_name_set: set[str] = set(new_by_name.keys())

        active_name = self.active_entry_name()
        if self._pending_focus_name:
            active_name = self._pending_focus_name
            self._pending_focus_name = ""
        selected_names = self._selected_entry_names()

        if old_name_set == new_name_set:
            # Fast path: same files, only metadata may have changed.
            # Capture the old state before replacing entries: mtimes for
            # updated_files_position, row order for the change notification.
            old_mtimes: dict[str, float] = {e.name: e.mtime for e in self._all_entries}
            old_order: list[str] = [e.name for e in self._entries]
            old_all, old_visible = self._all_entries, self._entries

            self._all_entries = [new_by_name[e.name] for e in old_all]
            self._apply_filter(emit_reset=False)
            self._sort_entries()

            if upd_pos in ("top", "bottom"):
                changed_names: set[str] = {
                    name for name, mt in old_mtimes.items()
                    if name != ".." and new_by_name[name].mtime != mt
                }
                if changed_names:
                    parent = [e for e in self._entries if e.name == ".."]
                    changed = [e for e in self._entries if e.name in changed_names]
                    rest = [e for e in self._entries if e.name not in changed_names and e.name != ".."]
                    if upd_pos == "top":
                        self._entries = parent + changed + rest
                    else:
                        self._entries = parent + rest + changed

            new_all, new_visible = self._all_entries, self._entries
            new_order = [e.name for e in new_visible]
            old_active_row = self._active_row
            if new_order == old_order:
                if self._entries:
                    self.dataChanged.emit(
                        self.index(0, 0),
                        self.index(len(self._entries) - 1, NUM_COLS - 1),
                    )
            elif len(new_order) == len(old_order):
                # Rows moved: views must remap persistent indexes (selection,
                # current index, editors), so dataChanged alone is not enough.
                self._all_entries, self._entries = old_all, old_visible
                self.layoutAboutToBeChanged.emit()
                persistent = self.persistentIndexList()
                persistent_names = [
                    old_order[i.row()] if 0 <= i.row() < len(old_order) else None
                    for i in persistent
                ]
                self._all_entries, self._entries = new_all, new_visible
                new_row = {name: i for i, name in enumerate(new_order)}
                if persistent:
                    self.changePersistentIndexList(persistent, [
                        self.index(new_row[n], i.column()) if n in new_row else QModelIndex()
                        for i, n in zip(persistent, persistent_names)
                    ])
            else:
                # Visible row count changed (filter depends on metadata): reset.
                self._all_entries, self._entries = old_all, old_visible
                self.beginResetModel()
                self._all_entries, self._entries = new_all, new_visible

            self._selected.clear()
            self._hidden_selected = []
            new_active_row = -1
            for i, entry in enumerate(self._entries):
                if entry.name in selected_names:
                    self._selected.add(i)
                if active_name and entry.name == active_name:
                    new_active_row = i
            if new_active_row >= 0:
                self._active_row = new_active_row
            elif self._active_row >= len(self._entries):
                self._active_row = len(self._entries) - 1

            if new_order != old_order:
                was_reset = len(new_order) != len(old_order)
                if was_reset:
                    self.endResetModel()
                else:
                    self.layoutChanged.emit()
                # A reset drops the view's current index; a move may shift it.
                if self._active_row >= 0 and (was_reset or self._active_row != old_active_row):
                    self.cursor_restored.emit(self._active_row)
        else:
            # Files added or removed: cleanly reset model with new entries
            added_names: set[str] = new_name_set - old_name_set
            self.beginResetModel()
            self._all_entries = entries
            self._apply_filter(emit_reset=False)
            self._sort_entries()

            # Apply new_files_position: move newly appeared entries to top/bottom
            if new_pos in ("top", "bottom") and added_names:
                parent = [e for e in self._entries if e.name == ".."]
                new_entries = [e for e in self._entries if e.name in added_names]
                rest = [e for e in self._entries if e.name not in added_names and e.name != ".."]
                if new_pos == "top":
                    self._entries = parent + new_entries + rest
                else:
                    self._entries = parent + rest + new_entries

            old_active_row = self._active_row
            self._selected.clear()
            self._hidden_selected = []
            new_active_row = -1
            for i, entry in enumerate(self._entries):
                if entry.name in selected_names:
                    self._selected.add(i)
                if active_name and entry.name == active_name:
                    new_active_row = i

            if new_active_row >= 0:
                self._active_row = new_active_row
            elif 0 <= old_active_row < len(self._entries):
                self._active_row = old_active_row
            elif len(self._entries) > 0 and old_active_row >= len(self._entries):
                self._active_row = len(self._entries) - 1
            elif self._active_row >= len(self._entries):
                self._active_row = len(self._entries) - 1

            self.endResetModel()

            if self._active_row >= 0:
                self.cursor_restored.emit(self._active_row)

        self._update_attr_snapshot()
        self._emit_selection_changed()
        self.status_changed.emit(
            safe_tr("%d items in %s", len(self._entries), os.path.basename(self._path) or self._path)
        )
        # Refresh color tag cache after directory content changes
        self._start_tag_loader()

    def _on_load_error(self, msg: str, path: str, token: int = -1) -> None:
        if token != -1 and token != self._loader_token:
            return
        self._is_loading_flag = False
        if self._nav_rollback is not None and self._pending_nav_token is None:
            self._rollback_navigation(path)
        else:
            self.last_failed_path = path
        self.load_error.emit(msg)

    def mute_path(self, path: str) -> None:
        """Mute watcher events for a path (e.g. during active Samba background transfers)."""
        self._muted_paths.add(path)

    def unmute_path(self, path: str) -> None:
        """Unmute watcher events for a path."""
        self._muted_paths.discard(path)

    def is_path_muted(self, path: str) -> bool:
        """Return True if watcher events are muted for path."""
        return path in self._muted_paths

    def _on_dir_changed(self, path: str) -> None:
        if self.is_path_muted(path):
            return
        # Flat view is a point-in-time snapshot — don't auto-refresh on
        # filesystem changes.  The user can manually refresh (Ctrl+R).
        if self._flat_view:
            return
        # Ignore watcher events if we are manually loading, sorting, or if the user is editing inline.
        if self.is_loading or self._is_editing:
            return
            
        # Ignore watcher events if a DirSizeCalculator or File Operation is actively working here.
        if self._calc_in_progress or self._file_op_in_progress:
            return

        cfg = Config()
        if not cfg.get("auto_refresh", "watch_file_name_change"):
            return
            
        if cfg.get("auto_refresh", "watch_only_foreground") and not self._app_is_active:
            return
            
        if self._is_path_excluded(self._path):
            return
            
        if path == self._path:
            # Restart the debounce timer — only fire after 400 ms of quiet
            self._refresh_timer.start()
    # ---------------------------------------------------------------------------
    # Helpers
    # ---------------------------------------------------------------------------

    @staticmethod
    def _natural_sort_key(s: str) -> list:
        """Split a string into alternating str/int chunks for natural sort.

        Example: "file10.txt" → ["file", 10, ".txt"]
        """
        import re
        parts: list = []
        for chunk in re.split(r"(\d+)", s):
            parts.append(int(chunk) if chunk.isdigit() else chunk)
        return parts

    def _sort_entries(self) -> None:
        reverse = self._sort_order == Qt.SortOrder.DescendingOrder
        col = self._sort_col

        # Read all sort-related config keys on each call so live changes take
        # effect without requiring a restart or panel reload.
        from atbcmder.core.config import Config
        cfg = Config()
        folder_mode: str = cfg.get("view", "sort_folder_mode", default="folders_first")
        sort_natural: bool = cfg.get("view", "sort_natural", default=False)
        sort_case: bool = cfg.get("view", "sort_case_sensitive", default=False)
        sort_special: bool = cfg.get("view", "sort_special", default=False)

        def _dir_prefix(e: FileEntry) -> int:
            """Return type-grouping prefix based on folder_mode setting.

            folders_first: dirs=0, files=1 (classic behaviour)
            files_first  : files=0, dirs=1
            mixed        : all=0 (no type separation – pure column sort)
            """
            if folder_mode == "mixed":
                return 0
            if folder_mode == "files_first":
                p = 0 if not e.is_dir else 1
            else:
                # default: folders_first
                p = 0 if e.is_dir else 1
            return (1 - p) if reverse else p

        def _primary_text(e: FileEntry) -> str:
            """Collation text for the primary name key.

            Case-insensitive: pinyin (CJK-friendly), accent-folded so ``école``
            sorts beside ``ecole`` instead of after ``z``.
            Case-sensitive: case-preserving text compared ordinally (DC's
            ``cstCharValue``); the lowercased pinyin key would hide case.
            """
            if not sort_case:
                return _fold_accents(e.pinyin_full)
            if e.name.isascii():
                return e.name
            try:
                from pypinyin import lazy_pinyin
                return "".join(lazy_pinyin(e.name))
            except ImportError:
                return e.name

        def _name_key(name: str):
            """Return a sort key for a filename obeying sort_natural, sort_case, sort_special.

            sort_special mirrors DC's SORT_STRINGSORT: punctuation / special characters
            are sorted *before* alphanumeric characters when enabled.  We implement this
            by prepending a tuple of (is_special_char, char) pairs so that any character
            outside [a-z0-9] sorts first in the collation order.
            """
            s = name if sort_case else name.lower()
            if sort_special:
                # Build a key where special chars sort before letters/digits.
                # Encode each char as (0, ch) if it's a special char, (1, ch) otherwise,
                # so special-character names bubble to the top (ascending).
                special_key = tuple(
                    (0, c) if not (c.isalnum() or c == " ") else (1, c)
                    for c in s
                )
                if sort_natural:
                    return (special_key, FileSystemModel._natural_sort_key(s))
                return (special_key, s)
            if sort_natural:
                return FileSystemModel._natural_sort_key(s)
            return s

        def key(e: FileEntry):
            prefix = _dir_prefix(e)
            # pinyin_full is used as the primary Chinese-friendly sort key; for
            # ASCII names it equals name.lower(). Pass it through _name_key so
            # natural-sort and case-sensitivity both apply uniformly.
            if col == COL_IDX.get("name", 0):
                return (prefix, _name_key(_primary_text(e)), _name_key(e.name))
            elif col == COL_IDX.get("ext", 1):
                if folder_mode == "mixed" and e.is_dir:
                    raw_ext = os.path.splitext(e.name)[1].lstrip(".")
                else:
                    raw_ext = e.ext
                ext_val = raw_ext if sort_case else raw_ext.lower()
                return (prefix, ext_val,
                        _name_key(_primary_text(e)), _name_key(e.name))
            elif col == COL_IDX.get("size", 2):
                if e.size >= 0:
                    sz = e.size
                else:
                    sz = 0 if folder_mode == "mixed" else -1
                return (prefix, sz, _name_key(_primary_text(e)), _name_key(e.name))
            elif col == COL_IDX.get("modified", 3):
                return (prefix, e.mtime, _name_key(_primary_text(e)), _name_key(e.name))
            elif col == COL_IDX.get("permissions", 4):
                perm_val = e.perm_str[1:] if folder_mode == "mixed" and len(e.perm_str) > 1 else e.perm_str
                return (prefix, perm_val, _name_key(_primary_text(e)), _name_key(e.name))
            elif col == COL_IDX.get("owner", 5):
                return (prefix, e.owner, _name_key(_primary_text(e)), _name_key(e.name))
            elif col == COL_IDX.get("path", 6):
                return (prefix, e.rel_dir, _name_key(e.name))
            elif col == COL_IDX.get("color_tag", 7):
                from atbcmder.core.sorting import ColorTagSortKey
                path = getattr(e, "path", None) or getattr(e, "full_path", None)
                tags = self._color_tag_cache.get(path, []) if path else []
                return (prefix, ColorTagSortKey(tags), _name_key(e.name))
            return (prefix, _name_key(_primary_text(e)), _name_key(e.name))

        if self._entries and self._entries[0].name == "..":
            parent_entry = self._entries[0]
            rest = self._entries[1:]
        else:
            parent_entry = None
            rest = []
            for e in self._entries:
                if e.name == "..":
                    parent_entry = e
                else:
                    rest.append(e)

        rest.sort(key=key, reverse=reverse)
        if parent_entry:
            self._entries = [parent_entry] + rest
        else:
            self._entries = rest

    def _cell_text(self, entry: FileEntry, col: int) -> str:
        if col == COL_IDX.get("name", 0):
            if self.is_semantic_results and entry.rel_dir and entry.rel_dir != ".":
                return entry.rel_dir + "/" + entry.name
            return entry.name
        if col == COL_IDX.get("ext", 1):
            return entry.ext
        if col == COL_IDX.get("size", 2):
            return entry.size_str
        if col == COL_IDX.get("modified", 3):
            return entry.mtime_str
        if col == COL_IDX.get("permissions", 4):
            return entry.perm_str
        if col == COL_IDX.get("owner", 5):
            return entry.owner
        if col == COL_IDX.get("path", 6):
            if self.is_search_results:
                return entry.path
            if entry.rel_dir and entry.rel_dir != ".":
                return entry.rel_dir + "/" + entry.name
            return entry.name
        return ""

    def set_active_row(self, row: int) -> None:
        old = self._active_row
        if old != row:
            self._active_row = row
            if old >= 0 and old < len(self._entries):
                self._emit_row_changed(old)
            if row >= 0 and row < len(self._entries):
                self._emit_row_changed(row)

    def set_active_panel(self, active: bool) -> None:
        if self._is_active_panel != active:
            self._is_active_panel = active
            if 0 <= self._active_row < len(self._entries):
                self._emit_row_changed(self._active_row)

    def _selected_entry_names(self) -> set[str]:
        return {
        self._entries[r].name
        for r in self._selected
        if 0 <= r < len(self._entries)
    }

    def active_entry_name(self) -> str:
        if 0 <= self._active_row < len(self._entries):
            return self._entries[self._active_row].name
        return ""

    def get_active_entry(self) -> FileEntry | None:
        if 0 <= self._active_row < len(self._entries):
            return self._entries[self._active_row]
        return None

    def _save_cursor_for_path(self, path: str, entry_name: str) -> None:
        if entry_name:
            self._nav_history.save_cursor(path, entry_name)

    def calculate_dir_size(self, row: int) -> None:
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            if entry.is_dir and entry.name != "..":
                from .file_ops import calc_dir_size
                size = calc_dir_size(entry.path)
                entry.size = size
                self._emit_row_changed(row)
                if row in self._selected:
                    self._emit_selection_changed()

    def save_selection(self) -> None:
        self._saved_selection = {self._entries[i].name for i in self._selected if i < len(self._entries)}

    def select_by_paths(self, paths: list[str]) -> None:
        """Select entries whose path is in the given list of paths."""
        path_set = set(paths)
        self._selected.clear()
        self._hidden_selected = []
        for i, entry in enumerate(self._entries):
            if entry.path in path_set:
                self._selected.add(i)
        if self._entries:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._entries) - 1, NUM_COLS - 1))
        self._emit_selection_changed()

    def restore_selection(self) -> None:
        self._selected.clear()
        self._hidden_selected = []
        for i, entry in enumerate(self._entries):
            if entry.name in getattr(self, "_saved_selection", set()):
                self._selected.add(i)
        if self._entries:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._entries) - 1, NUM_COLS - 1))
        self._emit_selection_changed()

    def _emit_row_changed(self, row: int) -> None:
        if 0 <= row < len(self._entries):
            self.dataChanged.emit(
                self.index(row, 0),
                self.index(row, NUM_COLS - 1),
            )

    def _emit_selection_changed(self) -> None:
        self.selection_changed.emit(len(self._selected), len(self._entries))
        self.update_status()

    def update_status(self) -> None:
        """Re-evaluates the status string based on selection and emits status_changed."""
        sel_count = len(self._selected)
        tot_count = len(self._entries)
        
        sel_size = 0
        for r in self._selected:
            if r < len(self._entries):
                s = self._entries[r].size
                if s > 0:
                    sel_size += s
                    
        if sel_count > 0:
            from .i18n import safe_tr
            msg = (
                safe_tr("%d selected", sel_count)
                + (f" ({_format_size(sel_size)})" if sel_size > 0 else "")
                + safe_tr(" / %d items", tot_count)
            )
        else:
            from .i18n import safe_tr
            msg = safe_tr("%d items in %s", tot_count, os.path.basename(self._path) or self._path)
            
        self.status_changed.emit(msg)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
_owner_cache: dict[int, str] = {}


def _get_owner(uid: int) -> str:
    if uid in _owner_cache:
        return _owner_cache[uid]
    try:
        import pwd
        name = pwd.getpwuid(uid).pw_name
    except (KeyError, ImportError):
        name = str(uid)
    _owner_cache[uid] = name
    return name


def _format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 ** 2:
        return f"{size / 1024:.1f} KB"
    if size < 1024 ** 3:
        return f"{size / 1024 ** 2:.1f} MB"
    return f"{size / 1024 ** 3:.2f} GB"


_shared_icon_provider = None
# Two separate LRUs so per-path lookups (extension-less files) can never evict
# the small, hot set of type icons (folder / extension / default file).
_ICON_CACHE_MAX = 512        # type icons; also kept as the historical name
_PATH_ICON_CACHE_MAX = 256   # per-path icons
_type_icon_cache: "OrderedDict[str, QIcon]" = OrderedDict()
_path_icon_cache: "OrderedDict[str, QIcon]" = OrderedDict()


def _lru_get(cache: "OrderedDict[str, QIcon]", key: str) -> "QIcon | None":
    val = cache.get(key)
    if val is not None:
        cache.move_to_end(key)
    return val


def _lru_set(cache: "OrderedDict[str, QIcon]", key: str, icon: "QIcon", cap: int) -> None:
    cache[key] = icon
    cache.move_to_end(key)
    while len(cache) > cap:
        cache.popitem(last=False)


def _icon_cache_clear() -> None:
    """Clear both icon caches (e.g. after a theme switch)."""
    _type_icon_cache.clear()
    _path_icon_cache.clear()


def _get_icon_provider():
    global _shared_icon_provider
    if _shared_icon_provider is None:
        from PySide6.QtWidgets import QFileIconProvider
        _shared_icon_provider = QFileIconProvider()
    return _shared_icon_provider


def _icon_for_entry(entry: FileEntry) -> QIcon:
    """Return a system icon for the entry; type icons and path icons are cached separately."""
    provider = _get_icon_provider()
    from PySide6.QtCore import QFileInfo
    from PySide6.QtWidgets import QFileIconProvider

    if entry.is_dir:
        cached = _lru_get(_type_icon_cache, "__folder__")
        if cached is None:
            cached = provider.icon(QFileIconProvider.IconType.Folder)
            _lru_set(_type_icon_cache, "__folder__", cached, _ICON_CACHE_MAX)
        return cached

    ext = entry.ext
    if ext:
        # Cached by extension to avoid LaunchServices syscalls.  A null result
        # is cached too, so unknown extensions don't re-query on every paint.
        cached = _lru_get(_type_icon_cache, ext)
        if cached is None:
            cached = provider.icon(QFileInfo(f"dummy.{ext}"))
            _lru_set(_type_icon_cache, ext, cached, _ICON_CACHE_MAX)
        if not cached.isNull():
            return cached

    if not entry.path.startswith("vfs://"):
        cached = _lru_get(_path_icon_cache, entry.path)
        if cached is not None:
            return cached
        ic = provider.icon(QFileInfo(entry.path))
        if not ic.isNull():
            _lru_set(_path_icon_cache, entry.path, ic, _PATH_ICON_CACHE_MAX)
            return ic

    cached = _lru_get(_type_icon_cache, "__default_file__")
    if cached is None:
        cached = provider.icon(QFileIconProvider.IconType.File)
        _lru_set(_type_icon_cache, "__default_file__", cached, _ICON_CACHE_MAX)
    return cached


# Module-level thumbnail manager singleton (lazy)
_thumb_mgr_singleton = None

_THUMBNAIL_ICON_SIZE = 96


def _get_thumb_mgr():
    """Return the shared ThumbnailManager (memory cache shared by all panels)."""
    global _thumb_mgr_singleton
    if _thumb_mgr_singleton is None:
        from .thumbnail_manager import ThumbnailManager
        _thumb_mgr_singleton = ThumbnailManager()
    return _thumb_mgr_singleton


def _thumbnail_for_entry(entry: FileEntry) -> QIcon | None:
    """Return a cached thumbnail QIcon, or ``None`` (caller shows the type icon).

    Never stats or decodes on the calling (GUI) thread: a cache miss queues a
    background request keyed by the entry's known mtime; ``thumbnail_ready``
    then triggers a repaint.  Failed decodes are not re-queued.
    """
    if entry.is_dir:
        return None
    from .thumbnail_manager import ThumbnailManager
    if not ThumbnailManager.is_supported(entry.path):
        return None
    mgr = _get_thumb_mgr()
    icon = mgr.cached_icon(entry.path, _THUMBNAIL_ICON_SIZE, entry.mtime)
    if icon is not None:
        return icon
    if not mgr.is_failed(entry.path, _THUMBNAIL_ICON_SIZE, entry.mtime):
        mgr.request_async(entry.path, _THUMBNAIL_ICON_SIZE, entry.mtime)
    return None
