"""Resolve panel ZIP paths and expose their decoded names to stream transfers."""
from __future__ import annotations

import errno
import ntpath
import os
import posixpath
from copy import copy
from zipfile import ZipInfo

from fsspec.implementations.zip import ZipFileSystem

from atbcmder.core.archive_drivers import decode_zip_filename


def parse_panel_zip_path(path: str) -> tuple[str, str] | None:
    """Split a local archive/member path without URL-decoding literal names."""
    parts = path.split("/")
    for index in range(1, len(parts) + 1):
        candidate = "/".join(parts[:index])
        if candidate.lower().endswith(".zip") and os.path.isfile(candidate):
            inner = posixpath.normpath("/".join(parts[index:]))
            return os.path.abspath(candidate), "" if inner == "." else inner
    return None


def prepare_zip_filesystem(fs: ZipFileSystem) -> None:
    """Use the panel's filename decoding while retaining original ZIP headers."""
    if fs.mode != "r":
        return
    indexed: dict[str, ZipInfo] = {}
    original_names: dict[str, str] = {}
    for info in fs.zip.infolist():
        name = decode_zip_filename(info)
        if (name.startswith(("/", "\\")) or ntpath.splitdrive(name)[0]
                or ".." in name.replace("\\", "/").split("/")):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), name)
        normalized = posixpath.normpath(name)
        if normalized in ("", "."):
            continue
        if name.endswith("/"):
            normalized += "/"
        key = normalized.rstrip("/")
        if key in original_names and original_names[key] != name:
            # Distinct panel entries must never silently resolve to one header.
            raise OSError(errno.EINVAL, os.strerror(errno.EINVAL), name)
        decoded = copy(info)
        decoded.filename = normalized
        # Match the panel, which displays the first entry for a given name.
        indexed.setdefault(key, decoded)
        original_names[key] = name
    for name in indexed:
        parent = posixpath.dirname(name)
        while parent:
            ancestor = indexed.get(parent)
            if ancestor is not None and not ancestor.is_dir():
                raise OSError(errno.EINVAL, os.strerror(errno.EINVAL), name)
            parent = posixpath.dirname(parent)
    fs.zip.filelist = list(indexed.values())
    fs.zip.NameToInfo = {info.filename: info for info in indexed.values()}
    fs.dir_cache = None
