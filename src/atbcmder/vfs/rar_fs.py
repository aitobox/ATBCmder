"""Read-only fsspec filesystem for RAR archives backed by :class:`RarDriver`."""
from __future__ import annotations

import logging
import os
import posixpath
import shutil
import sys
import tempfile
import threading
from typing import Any

import fsspec
from fsspec.spec import AbstractFileSystem

from atbcmder.core.archive_drivers import RarDriver

logger = logging.getLogger(__name__)

_SPOOL_MAX_SIZE = 8 * 1024 * 1024  # 8 MiB in memory before spilling to disk


def parse_panel_rar_path(path: str) -> tuple[str, str] | None:
    """Split a local ``/dir/a.rar/inner`` panel path into ``(archive, inner)``."""
    parts = path.split("/")
    for index in range(1, len(parts) + 1):
        candidate = "/".join(parts[:index])
        if candidate.lower().endswith(".rar") and os.path.isfile(candidate):
            inner = posixpath.normpath("/".join(parts[index:]))
            return os.path.abspath(candidate), "" if inner == "." else inner
    return None


class RarFileSystem(AbstractFileSystem):
    """Read-only fsspec filesystem for ``.rar`` archives (local or on another fsspec FS).

    A remote archive is first downloaded to a temporary file, since RAR decoding needs
    a seekable local file. Only the first volume of a remote multi-volume set is fetched.
    """

    protocol = "rar"
    root_marker = "/"
    cachable = False

    def __init__(
        self,
        fo: str = "",
        target_protocol: str | None = None,
        target_options: dict[str, Any] | None = None,
        password: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._lock = threading.RLock()
        self._closed = False
        self._temp_path: str | None = None
        self.fo = fo
        self.target_protocol = target_protocol
        self.target_options = target_options or {}
        local_path = fo
        if target_protocol and target_protocol != "file":
            local_path = self._download(fo, target_protocol, self.target_options)
        try:
            self._driver = RarDriver(local_path, "r", password=password)
            self._index(self._driver.get_members())
        except BaseException:
            self._remove_temp()
            raise

    def _download(self, fo: str, protocol: str, options: dict[str, Any]) -> str:
        remote = fsspec.filesystem(protocol, **options)
        handle, temp_path = tempfile.mkstemp(prefix="atb_rar_", suffix=".rar")
        self._temp_path = temp_path
        with os.fdopen(handle, "wb") as out, remote.open(fo, "rb") as src:
            shutil.copyfileobj(src, out, 1024 * 1024)
        return temp_path

    def _remove_temp(self) -> None:
        if self._temp_path:
            try:
                os.remove(self._temp_path)
            except OSError as exc:
                logger.debug("Could not remove RAR temp copy %s: %s", self._temp_path, exc)
            self._temp_path = None

    @classmethod
    def _normalize_path(cls, path: str) -> str:
        if path.startswith(("rar://", "rar::")):
            path = str(cls._strip_protocol(path))
        parts = [p for p in path.replace("\\", "/").split("/") if p and p != "."]
        return "/" + "/".join(parts) if parts else "/"

    def _index(self, members: list) -> None:
        entries: dict[str, dict[str, Any]] = {}
        self._members: dict[str, Any] = {}
        for member in members:
            raw = member.name.replace("\\", "/")
            if raw.startswith("/") or ".." in raw.split("/"):
                logger.warning("Skipped unsafe RAR member name %r", member.name)
                continue
            norm = self._normalize_path(raw)
            if norm == "/":
                continue
            entries[norm] = {
                "name": norm,
                "size": 0 if member.is_dir else member.size,
                "type": "directory" if member.is_dir else "file",
                "mtime": member.mtime,
            }
            if not member.is_dir:
                self._members[norm] = member
            parent = posixpath.dirname(norm)
            while parent != "/" and parent not in entries:
                entries[parent] = {"name": parent, "size": 0, "type": "directory"}
                parent = posixpath.dirname(parent)
        children: dict[str, list[dict[str, Any]]] = {"/": []}
        for path, entry in entries.items():
            if entry["type"] == "directory":
                children.setdefault(path, [])
            children.setdefault(posixpath.dirname(path), []).append(entry)
        self._entries = entries
        self._children = children
        self.dir_cache = list(entries.values())

    def ls(self, path: str, detail: bool = True, **kwargs: Any) -> list:
        norm = self._normalize_path(path)
        if norm != "/" and norm not in self._entries:
            raise FileNotFoundError(norm)
        if norm in self._members:
            out = [self._entries[norm]]
        else:
            out = list(self._children.get(norm, []))
        return out if detail else [e["name"] for e in out]

    def info(self, path: str, **kwargs: Any) -> dict[str, Any]:
        norm = self._normalize_path(path)
        if norm == "/":
            return {"name": "/", "size": 0, "type": "directory"}
        entry = self._entries.get(norm)
        if entry is None:
            raise FileNotFoundError(norm)
        return entry

    def _open(self, path: str, mode: str = "rb", block_size: int | None = None,
              autocommit: bool = True, cache_options: dict[str, Any] | None = None,
              **kwargs: Any) -> Any:
        if mode != "rb":
            raise NotImplementedError("RAR archives are read-only")
        norm = self._normalize_path(path)
        entry = self._entries.get(norm)
        if entry is None:
            raise FileNotFoundError(norm)
        if entry["type"] == "directory":
            raise IsADirectoryError(norm)
        spool = tempfile.SpooledTemporaryFile(max_size=_SPOOL_MAX_SIZE, mode="w+b")  # noqa: SIM115  # caller closes the returned handle
        try:
            with self._lock:
                if self._closed:
                    raise ValueError("I/O operation on closed archive.")
                self._driver.copy_member(self._members[norm], spool)
        except BaseException:
            spool.close()
            raise
        spool.seek(0)
        return spool

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._driver.close()
            finally:
                self._remove_temp()

    def __del__(self) -> None:
        if sys.is_finalizing() or not hasattr(self, "_lock"):
            return
        try:
            self.close()
        except Exception as exc:  # best-effort teardown
            logger.debug("RarFileSystem.__del__ close skipped: %s", exc)


fsspec.register_implementation("rar", RarFileSystem, clobber=True)
