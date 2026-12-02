"""Archive manifest listing for ArchiveInspectorPanel (Qt-free, cancellable).

``list_archive`` reads the member table of zip/jar/whl/apk, tar (plain or
gz/bz2/xz compressed), single-stream .gz/.bz2/.xz/.lzma, 7z and rar files.  It
checks a cancellation callback between members, stops after ``max_entries``
and reports the true uncompressed size of single-stream files (bz2/xz/lzma
have no size trailer, so they are streamed through the decompressor).
"""
from __future__ import annotations

import bz2
import datetime
import gzip
import lzma
import os
import struct
import tarfile
import zipfile
from dataclasses import dataclass, field
from typing import BinaryIO, Callable

from atbcmder.core.archive_drivers import decode_tar_filename, decode_zip_filename, get_driver

#: (name, size, packed, modified, crc_or_mode, is_dir)
Entry = tuple[str, int, int, str, str, bool]
Cancelled = Callable[[], bool]

ZIP_EXTENSIONS = frozenset({".zip", ".whl", ".jar", ".apk"})
TAR_EXTENSIONS = frozenset({".tar", ".tgz", ".tbz2", ".txz"})
SINGLE_STREAM_EXTENSIONS = frozenset({".gz", ".bz2", ".xz", ".lzma"})
TAR_COMPOUND_SUFFIXES = (".tar.gz", ".tar.bz2", ".tar.xz")
SUPPORTED_EXTENSIONS = ZIP_EXTENSIONS | TAR_EXTENSIONS | SINGLE_STREAM_EXTENSIONS | {".7z", ".rar"}

MAX_ENTRIES = 200_000
_STREAM_CHUNK = 1024 * 1024


class ListingCancelled(Exception):
    """Raised inside a listing when the caller cancelled it."""


@dataclass
class ArchiveListing:
    entries: list[Entry] = field(default_factory=list)
    truncated: bool = False


def _stamp(ts: float) -> str:
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts > 0 else "-"
    except (OverflowError, OSError, ValueError):  # Out-of-range archive timestamp.
        return "-"


class _Collector:
    def __init__(self, cancelled: Cancelled, max_entries: int) -> None:
        self.cancelled = cancelled
        self.max_entries = max_entries
        self.listing = ArchiveListing()

    def add(self, entry: Entry) -> bool:
        """Append *entry*; return False once the cap is reached."""
        if self.cancelled():
            raise ListingCancelled
        if len(self.listing.entries) >= self.max_entries:
            self.listing.truncated = True
            return False
        self.listing.entries.append(entry)
        return True


def _list_zip(path: str, out: _Collector) -> None:
    with zipfile.ZipFile(path, "r") as zf:
        for info in zf.infolist():
            try:
                dt = datetime.datetime(*info.date_time).strftime("%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError):
                dt = "-"
            crc = f"{info.CRC:08X}" if info.CRC else "-"
            if not out.add((decode_zip_filename(info), info.file_size, info.compress_size,
                            dt, crc, info.is_dir())):
                return


def _list_tar(path: str, out: _Collector) -> None:
    with tarfile.open(path, "r:*", encoding="utf-8", errors="surrogateescape") as tf:
        # Iterate lazily: getmembers() would decompress the whole stream first.
        for member in tf:
            if not out.add((decode_tar_filename(member.name), member.size, member.size,
                            _stamp(member.mtime), oct(member.mode)[-4:], member.isdir())):
                return


def _stream_size(fh: BinaryIO, cancelled: Cancelled) -> int:
    """Uncompressed size of an open decompressing stream, read in chunks."""
    total = 0
    while True:
        if cancelled():
            raise ListingCancelled
        chunk = fh.read(_STREAM_CHUNK)
        if not chunk:
            return total
        total += len(chunk)


def _list_single(path: str, ext: str, out: _Collector) -> None:
    packed = os.path.getsize(path)
    inner = os.path.basename(path)
    if inner.lower().endswith(ext):
        inner = inner[: -len(ext)]
    if ext == ".gz":
        with gzip.open(path, "rb") as gf:
            gf.read(1)  # validates the header
        size = packed
        with open(path, "rb") as raw:
            if packed >= 4:
                raw.seek(-4, os.SEEK_END)
                size = struct.unpack("<I", raw.read(4))[0]  # ISIZE (mod 2**32)
    elif ext == ".bz2":
        with bz2.open(path, "rb") as fh:
            size = _stream_size(fh, out.cancelled)
    elif ext in (".xz", ".lzma"):
        with lzma.open(path, "rb") as fh:  # FORMAT_AUTO reads .xz and legacy .lzma
            size = _stream_size(fh, out.cancelled)
    else:
        raise ValueError(f"Unsupported single-stream format: {ext}")
    out.add((inner, size, packed, _stamp(os.path.getmtime(path)), "-", False))


def _list_7z(path: str, out: _Collector) -> None:
    import py7zr
    with py7zr.SevenZipFile(path, "r") as sz:
        for f in sz.list():
            dt = f.creationtime.strftime("%Y-%m-%d %H:%M:%S") if f.creationtime else "-"
            crc = f"{f.crc32:08X}" if f.crc32 else "-"
            if not out.add((f.filename, f.uncompressed or 0, f.compressed or 0, dt, crc, f.is_directory)):
                return


def _list_rar(path: str, out: _Collector) -> None:
    from atbcmder.core.archive_drivers import RarDriver
    driver = RarDriver(path, "r")
    try:
        for member in driver.get_members():
            packed, crc, encrypted = driver.member_details(member)
            crc_str = f"{crc:08X}" if crc and not member.is_dir else "-"
            if encrypted:
                crc_str = f"🔒 {crc_str}"
            if not out.add((member.name.rstrip("/"), member.size, 0 if member.is_dir else packed,
                            _stamp(member.mtime), crc_str, member.is_dir)):
                return
    finally:
        driver.close()


def _list_via_driver(path: str, ext: str, out: _Collector) -> None:
    try:
        driver_cls = get_driver(path)
    except ValueError as exc:
        raise ValueError(f"{exc} ({ext or os.path.basename(path)})") from exc
    driver = driver_cls(path, "r")
    try:
        for member in driver.get_members():
            if not out.add((member.name, member.size, member.size, _stamp(member.mtime), "-", member.is_dir)):
                return
    finally:
        driver.close()


def list_archive(path: str, *, cancelled: Cancelled = lambda: False,
                 max_entries: int = MAX_ENTRIES) -> ArchiveListing:
    """List the members of the archive at *path*.

    Raises ListingCancelled when *cancelled* returns True, or the format's own
    error for corrupt / unsupported files.
    """
    ext = os.path.splitext(path)[1].lower()
    lower = os.path.basename(path).lower()
    out = _Collector(cancelled, max_entries)
    if ext in ZIP_EXTENSIONS:
        _list_zip(path, out)
    elif ext == ".7z":
        _list_7z(path, out)
    elif ext == ".rar":
        _list_rar(path, out)
    elif ext in TAR_EXTENSIONS or lower.endswith(TAR_COMPOUND_SUFFIXES):
        _list_tar(path, out)
    elif ext in SINGLE_STREAM_EXTENSIONS:
        if ext == ".lzma":
            _list_single(path, ext, out)
        else:
            try:
                _list_tar(path, out)  # e.g. a .gz that is really a tarball
            except (tarfile.ReadError, tarfile.CompressionError):
                out.listing = ArchiveListing()
                _list_single(path, ext, out)
    else:
        _list_via_driver(path, ext, out)
    return out.listing
