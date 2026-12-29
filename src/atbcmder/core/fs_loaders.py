"""Background QThread workers that feed :class:`FileSystemModel`.

Directory listing (local, flat, archive VFS and network VFS), is-dir probing,
macOS color-tag reading and attribute polling.  Split out of
:mod:`atbcmder.core.fs_model` (issue #130); ``fs_model`` re-exports these names.
"""
from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable

from PySide6.QtCore import QObject, QThread, Signal

from .dir_listing import list_directory
from .fs_entry import FileEntry, _stat_mtime
from .i18n import safe_tr
from .io_worker_pool import do_isdir
from atbcmder.utils.qt_utils import safe_qthread_cleanup

logger = logging.getLogger(__name__)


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
                 excludes: set[str] | None = None, batch_size: int = 400,
                 flat_roots: list[str] | None = None) -> None:
        super().__init__()
        self._path = path
        self._show_hidden = show_hidden
        self._flat_view = flat_view
        self._excludes = excludes if excludes is not None else set(self._DEFAULT_EXCLUDES)
        self._batch_size = batch_size
        self._flat_roots = list(flat_roots) if flat_roots else None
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
                listed = list_directory(self._path, self._show_hidden, lambda: self._cancelled)
                if listed is None:
                    return
                entries = listed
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

        # No sort here: FileSystemModel._on_loaded() applies the user's sort
        # order on the GUI thread, so sorting twice only burns worker CPU.
        if not self._flat_view:
            parent = os.path.dirname(self._path)
            if parent != self._path:
                try:
                    fe = FileEntry(filepath=parent, display_name="..")
                    entries.insert(0, fe)
                except Exception as exc:
                    logger.debug("Could not insert '..' entry for %s: %s", self._path, exc)  # the '..' entry is optional; skip it on failure

        if not self._cancelled:
            self.loaded.emit(entries, self._path)

    # ------------------------------------------------------------------
    # Flat (branch) view: recursive os.scandir with streaming + exclusions
    # ------------------------------------------------------------------

    def _flush_flat_batch(self, buffer: list[FileEntry], sink: list[FileEntry]) -> None:
        """Emit a streamed batch of flat-view entries and append them to *sink*."""
        if buffer:
            self.batch.emit(list(buffer), self._path)
            sink.extend(buffer)
            buffer.clear()

    def _scan_flat_subtree(
        self,
        start_dir: str,
        root: str,
        buffer: list[FileEntry],
        sink: list[FileEntry],
        counts: list[int],
        progress_every: int = 25,
    ) -> None:
        """Iteratively walk *start_dir*, collecting entries relative to *root*."""
        # Stack of (dirpath, iterator). Iterative to avoid Python recursion
        # limits on very deep trees. Resuming an os.scandir iterator after
        # a child is pushed/resumed is safe: the iterator object pauses in
        # place and the for-loop resumes from the current position.
        stack: list[tuple[str, object]] = [(start_dir, os.scandir(start_dir))]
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
                            counts[0] += 1
                            if counts[0] % progress_every == 0:
                                self.progress.emit(counts[0], counts[1], dirpath)
                            stack.append((entry.path, os.scandir(entry.path)))
                            break  # descend into the child on the next while iteration
                        else:
                            if not self._show_hidden and name.startswith("."):
                                continue
                            fe = FileEntry(entry=entry, root=root)
                            buffer.append(fe)
                            counts[1] += 1
                            if len(buffer) >= self._batch_size:
                                self._flush_flat_batch(buffer, sink)
                    except OSError:
                        # symlink broken / permission denied on a single entry - skip
                        continue
                else:
                    # iterator exhausted: close and pop this directory
                    stack.pop()[1].close()
                    if counts[0] % progress_every == 0:
                        self.progress.emit(counts[0], counts[1], dirpath)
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

    def _scan_flat(self, root: str, sink: list[FileEntry]) -> None:
        """Recursively walk *root* (or ``_flat_roots``) collecting files into *sink*.

        Emits ``batch`` every ``_batch_size`` files and ``progress`` every
        ``_PROGRESS_EVERY`` directories. Prunes excluded / hidden dirs.
        Cancels mid-traversal if ``cancel()`` was called.
        """
        _PROGRESS_EVERY = 25
        buffer: list[FileEntry] = []
        counts = [0, 0]  # [ndirs, nfiles]
        if self._flat_roots:
            for target in self._flat_roots:
                if self._cancelled:
                    return
                if os.path.isdir(target) and not os.path.islink(target):
                    try:
                        self._scan_flat_subtree(
                            target, root, buffer, sink, counts, _PROGRESS_EVERY
                        )
                    except OSError:
                        continue
                elif os.path.exists(target) or os.path.islink(target):
                    if not self._show_hidden and os.path.basename(target).startswith("."):
                        continue
                    try:
                        fe = FileEntry(filepath=target, root=root)
                    except OSError:
                        continue
                    buffer.append(fe)
                    counts[1] += 1
                    if len(buffer) >= self._batch_size:
                        self._flush_flat_batch(buffer, sink)
        else:
            self._scan_flat_subtree(
                root, root, buffer, sink, counts, _PROGRESS_EVERY
            )
        if self._cancelled:
            return
        self._flush_flat_batch(buffer, sink)
        self.progress.emit(counts[0], counts[1], root)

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
                except Exception as exc:
                    logger.debug("VFS cache invalidation failed for %s: %s", clean_path, exc)  # cache invalidation is best-effort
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

            listed_url = parse_vfs_url(vfs_uri)

            def entry_uri(item_path: str, basename: str) -> str:
                if listed_url is not None and listed_url.scheme.lower() == "smb":
                    # SMB is listed through its local mount, so item_path is a path
                    # on this machine. Rebuild the remote path from the listed folder.
                    remote_dir = listed_url.path.rstrip("/")
                    return dataclasses.replace(listed_url, path=f"{remote_dir}/{basename}").uri
                return make_vfs_uri(vfs_uri, item_path)

            entries: list[FileEntry] = []
            norm_path = clean_path.rstrip("/")
            for item in details:
                if isinstance(item, str):
                    item_path = item
                    basename = item_path.rstrip("/").split("/")[-1] or item_path
                    vfs_full = entry_uri(item_path, basename)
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

                    vfs_full = entry_uri(item_path, basename)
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

        archive_path, internal_path = split_archive_vfs_path(self._path)

        if not archive_path:
            self.error.emit(safe_tr("Invalid VFS path: %s", self._path), self._path)
            return

        try:
            driver_class = get_driver(archive_path)
            driver = driver_class(archive_path, 'r')
            try:
                members = driver.get_members()
            finally:
                driver.close()

            entries: list[FileEntry] = []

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
            clean_inner = internal_path.strip("/")
            if "/" in clean_inner:
                parent_uri = f"vfs://{archive_path}/{clean_inner.rsplit('/', 1)[0]}/"
            else:
                parent_uri = f"vfs://{archive_path}/"
            entries.insert(0, FileEntry.virtual("..", is_dir=True, path=parent_uri))
            self.loaded.emit(entries, self._path)
        except Exception as e:
            if not self._cancelled:
                self.error.emit(str(e), self._path)


_ARCHIVE_VFS_SCHEMES = {
    ".zip": "zip", ".tar": "tar", ".gz": "tar", ".tgz": "tar",
    ".bz2": "tar", ".xz": "tar", ".7z": "7zip", ".rar": "rar",
}


def archive_vfs_uri(path: str) -> str | None:
    """Return the VFS URI that lists the archive at *path*, or ``None`` if it is not one.

    Local archives map to ``vfs://<path>/`` (only when an archive driver accepts
    them); archives inside a VFS map to the chained ``vfs://<scheme>://::<target>/``.
    """
    ext = os.path.splitext(path)[1].lower()
    scheme = _ARCHIVE_VFS_SCHEMES.get(ext)
    if scheme is None:
        return None
    if path.startswith("vfs://"):
        return f"vfs://{scheme}://::{path[6:]}/"
    from atbcmder.core.archive_drivers import get_driver
    try:
        get_driver(path)
    except ValueError:
        return None
    return f"vfs://{path}/"


def is_archive_vfs_path(path: str) -> bool:
    """True for a local-archive VFS path such as ``vfs:///abs/a.zip/inner.txt``.

    Network VFS paths carry a second scheme (``vfs://sftp://host/...``).
    """
    return path.startswith("vfs://") and "://" not in path[6:]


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
            import objc  # pyright: ignore[reportMissingImports]  # PyObjC, macOS only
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
            except Exception as exc:
                logger.debug("Color tag lookup failed for %s: %s", path, exc)
                result[path] = []

        if self.isInterruptionRequested():
            return
        self.tags_ready.emit(result)


def _attr_key(is_dir: bool, size: int, mtime: float) -> tuple[int, float]:
    """Comparable attribute key: directory sizes are never compared."""
    return (-1 if is_dir else size, mtime)


def scan_attr_snapshot(path: str, show_hidden: bool,
                       should_stop: Callable[[], bool] = lambda: False) -> dict[str, tuple[int, float]] | None:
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
                    result[entry.name] = _attr_key(is_dir, st.st_size, _stat_mtime(st))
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
