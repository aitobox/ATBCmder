"""Archive manifest listing for ArchiveInspectorPanel (Qt-free, cancellable).

``list_archive`` reads the member table of zip/jar/whl/apk, tar (plain or
gz/bz2/xz/zst/lz4 compressed), single streams in these formats, 7z and rar files and
Debian and RPM packages, and disc images if the optional package for them is installed.  It
checks a cancellation callback between members, stops after ``max_entries``,
detects encrypted members (ZIP, 7z, RAR), supports optional passwords for
encrypted headers, and reports the true uncompressed size of single-stream files.
"""
from __future__ import annotations

import datetime
import gzip
import lzma
import os
import stat
import struct
import tarfile
import zipfile
from dataclasses import dataclass, field
from typing import BinaryIO, Callable, Optional

from atbcmder.core.archive_drivers import (
    ArchivePasswordRequired,
    ArchiveWrongPassword,
    decode_tar_filename,
    decode_zip_filename,
    get_driver,
)

from .compressed_stream import SHORT_TAR_EXTENSIONS, SINGLE_STREAM_EXTENSIONS, open_compressed, open_tar
from .deb_reader import open_deb_tar, read_control
from .iso_reader import open_iso
from .rpm_reader import read_rpm_header

#: (name, size, packed, modified, crc_or_mode, is_dir)
Entry = tuple[str, int, int, str, str, bool]
Cancelled = Callable[[], bool]
#: Receives (entries, encrypted names) for each run of newly listed members.
BatchSink = Callable[[list[Entry], set[str]], None]

ZIP_EXTENSIONS = frozenset({".zip", ".whl", ".jar", ".apk"})
TAR_EXTENSIONS = frozenset({".tar", ".tgz", ".tbz2", ".txz"}) | SHORT_TAR_EXTENSIONS.keys()
TAR_COMPOUND_SUFFIXES = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst", ".tar.lz4")
SUPPORTED_EXTENSIONS = ZIP_EXTENSIONS | TAR_EXTENSIONS | SINGLE_STREAM_EXTENSIONS | {
    ".7z", ".rar", ".deb", ".rpm", ".iso"}

MAX_ENTRIES = 200_000
_STREAM_CHUNK = 1024 * 1024
#: Members per batch; the first batch is smaller so something shows at once.
FIRST_BATCH = 200
BATCH = 500


class ListingCancelled(Exception):
    """Raised inside a listing when the caller cancelled it."""


@dataclass
class ArchiveListing:
    entries: list[Entry] = field(default_factory=list)
    truncated: bool = False
    encrypted_names: set[str] = field(default_factory=set)
    #: What a package says about itself, by field name.
    package: dict[str, str] = field(default_factory=dict)


def is_archive_name(name: str) -> bool:
    """True when the extension of *name* marks a file that :func:`list_archive` reads."""
    return os.path.splitext(name)[1].lower() in SUPPORTED_EXTENSIONS


def _stamp(ts: float) -> str:
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts > 0 else "-"
    except (OverflowError, OSError, ValueError):  # Out-of-range archive timestamp.
        return "-"


class _Collector:
    def __init__(
        self, cancelled: Cancelled, max_entries: int, on_batch: Optional[BatchSink] = None
    ) -> None:
        self.cancelled = cancelled
        self.max_entries = max_entries
        self.listing = ArchiveListing()
        self._on_batch = on_batch
        self._sent = 0

    def _send_batch(self) -> None:
        entries = self.listing.entries[self._sent:]
        if self._on_batch is not None and entries:
            names = {entry[0] for entry in entries} & self.listing.encrypted_names
            self._sent += len(entries)
            self._on_batch(entries, names)

    def add(self, entry: Entry, *, encrypted: bool = False) -> bool:
        """Append *entry*; return False once the cap is reached."""
        if self.cancelled():
            raise ListingCancelled
        if len(self.listing.entries) >= self.max_entries:
            self.listing.truncated = True
            return False
        self.listing.entries.append(entry)
        if encrypted:
            self.listing.encrypted_names.add(entry[0])
        if len(self.listing.entries) - self._sent >= (BATCH if self._sent else FIRST_BATCH):
            self._send_batch()
        return True


def _list_zip(path: str, out: _Collector) -> None:
    with zipfile.ZipFile(path, "r") as zf:
        for info in zf.infolist():
            try:
                dt = datetime.datetime(*info.date_time).strftime("%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError):
                dt = "-"
            crc = f"{info.CRC:08X}" if info.CRC else "-"
            is_dir = info.is_dir()
            encrypted = bool(info.flag_bits & 0x1) and not is_dir
            if encrypted:
                crc = f"🔒 {crc}"
            name = decode_zip_filename(info)
            if not out.add((name, info.file_size, info.compress_size, dt, crc, is_dir), encrypted=encrypted):
                return


def _list_tar(path: str, out: _Collector) -> None:
    with open_tar(path) as tf:
        _add_tar_members(tf, out)


def _add_tar_members(tf: tarfile.TarFile, out: _Collector) -> None:
    # Iterate lazily: getmembers() would decompress the whole stream first.
    for member in tf:
        if not out.add((decode_tar_filename(member.name), member.size, member.size,
                        _stamp(member.mtime), oct(member.mode)[-4:], member.isdir())):
            return


def _list_deb(path: str, out: _Collector) -> None:
    out.listing.package = read_control(path)
    with open_deb_tar(path) as tf:
        _add_tar_members(tf, out)


def _list_rpm(path: str, out: _Collector) -> None:
    header = read_rpm_header(path)
    out.listing.package = header.package()
    for file in header.files():
        is_dir = stat.S_ISDIR(file.mode)
        size = 0 if is_dir else file.size
        if not out.add((file.name, size, size, _stamp(file.modified), oct(file.mode)[-4:], is_dir)):
            return


def _list_iso(path: str, out: _Collector) -> None:
    with open_iso(path) as image:
        for member in image:
            if not out.add((member.name, member.size, member.size, _stamp(member.mtime), "-", member.isdir())):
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
    else:
        with open_compressed(path, ext) as fh:
            size = _stream_size(fh, out.cancelled)
    out.add((inner, size, packed, _stamp(os.path.getmtime(path)), "-", False))


def _list_7z(path: str, out: _Collector, password: Optional[str] = None) -> None:
    import py7zr
    try:
        sz = py7zr.SevenZipFile(path, "r", password=password)
    except py7zr.exceptions.PasswordRequired as exc:
        raise ArchivePasswordRequired(
            "This 7z archive is password-protected. Enter the password to open it."
        ) from exc
    except (py7zr.exceptions.Bad7zFile, lzma.LZMAError, TypeError, ValueError) as exc:
        if password:
            raise ArchiveWrongPassword("Wrong password for this 7z archive.") from exc
        raise
    with sz:
        try:
            archive_encrypted = bool(sz.needs_password())
            file_infos = sz.list()
        except py7zr.exceptions.PasswordRequired as exc:
            raise ArchivePasswordRequired(
                "This 7z archive is password-protected. Enter the password to open it."
            ) from exc
        except (py7zr.exceptions.Bad7zFile, lzma.LZMAError, TypeError, ValueError) as exc:
            if password:
                raise ArchiveWrongPassword("Wrong password for this 7z archive.") from exc
            raise
        for f in file_infos:
            dt = f.creationtime.strftime("%Y-%m-%d %H:%M:%S") if f.creationtime else "-"
            crc = f"{f.crc32:08X}" if f.crc32 else "-"
            encrypted = (archive_encrypted or bool(getattr(f, "encrypted", False))) and not f.is_directory
            if encrypted:
                crc = f"🔒 {crc}"
            if not out.add(
                (f.filename, f.uncompressed or 0, f.compressed or 0, dt, crc, f.is_directory),
                encrypted=encrypted,
            ):
                return


def _list_rar(path: str, out: _Collector, password: Optional[str] = None) -> None:
    from atbcmder.core.archive_drivers import RarDriver
    driver = RarDriver(path, "r", password=password)
    try:
        for member in driver.get_members():
            packed, crc, encrypted = driver.member_details(member)
            crc_str = f"{crc:08X}" if crc and not member.is_dir else "-"
            if encrypted:
                crc_str = f"🔒 {crc_str}"
            clean_name = member.name.rstrip("/")
            if not out.add(
                (clean_name, member.size, 0 if member.is_dir else packed,
                 _stamp(member.mtime), crc_str, member.is_dir),
                encrypted=encrypted,
            ):
                return
    finally:
        driver.close()


def _list_via_driver(path: str, ext: str, out: _Collector, password: Optional[str] = None) -> None:
    try:
        driver_cls = get_driver(path)
    except ValueError as exc:
        raise ValueError(f"{exc} ({ext or os.path.basename(path)})") from exc
    driver = driver_cls(path, "r", password=password) if password is not None else driver_cls(path, "r")
    try:
        for member in driver.get_members():
            if not out.add((member.name, member.size, member.size, _stamp(member.mtime), "-", member.is_dir)):
                return
    finally:
        driver.close()


def list_archive(
    path: str,
    *,
    cancelled: Cancelled = lambda: False,
    max_entries: int = MAX_ENTRIES,
    password: Optional[str] = None,
    on_batch: Optional[BatchSink] = None,
) -> ArchiveListing:
    """List the members of the archive at *path*.

    *on_batch* sees members while the listing is still running; the returned listing is
    authoritative and may differ when a file turns out not to be the tarball it looked like.

    Raises ``ListingCancelled`` when *cancelled* returns True,
    ``ArchivePasswordRequired`` / ``ArchiveWrongPassword`` for encrypted headers,
    or the format's own error for corrupt / unsupported files.
    """
    ext = os.path.splitext(path)[1].lower()
    lower = os.path.basename(path).lower()
    out = _Collector(cancelled, max_entries, on_batch)
    if ext in ZIP_EXTENSIONS:
        _list_zip(path, out)
    elif ext == ".7z":
        _list_7z(path, out, password=password)
    elif ext == ".rar":
        _list_rar(path, out, password=password)
    elif ext == ".deb":
        _list_deb(path, out)
    elif ext == ".rpm":
        _list_rpm(path, out)
    elif ext == ".iso":
        _list_iso(path, out)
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
        _list_via_driver(path, ext, out, password=password)
    return out.listing
