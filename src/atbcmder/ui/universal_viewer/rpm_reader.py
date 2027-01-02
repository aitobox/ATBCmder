"""RPM packages: what the header says about the package, and the files of its payload. Qt-free.

The header lists every file, so showing the contents does not unpack anything.
"""
from __future__ import annotations

import bz2
import gzip
import io
import lzma
import os
import struct
import tarfile
from contextlib import contextmanager
from typing import Any, BinaryIO, Iterator, NamedTuple, Optional, cast

from .compressed_stream import unzstd

_LEAD_MAGIC = b"\xed\xab\xee\xdb"
_LEAD_BYTES = 96
_HEADER_MAGIC = b"\x8e\xad\xe8"
_MAX_INDEX = 100_000
_MAX_STORE = 256 * 1024 * 1024
_MAX_NAME = 64 * 1024
_MAX_LINK = 16 * 1024

NAME, VERSION, RELEASE, SUMMARY, DESCRIPTION, SIZE = 1000, 1001, 1002, 1004, 1005, 1009
VENDOR, LICENSE, PACKAGER, URL, ARCH = 1011, 1014, 1015, 1020, 1022
FILE_SIZES, FILE_MODES, FILE_TIMES, REQUIRES = 1028, 1030, 1034, 1049
DIR_INDEXES, BASE_NAMES, DIR_NAMES, PAYLOAD_COMPRESSOR = 1116, 1117, 1118, 1125
LONG_FILE_SIZES, LONG_SIZE = 5008, 5009

_NUMBERS = {2: "B", 3: "H", 4: "I", 5: "Q"}
_TEXT, _TEXT_ARRAY, _TRANSLATED_TEXT = 6, 8, 9


class RpmFile(NamedTuple):
    name: str
    size: int
    modified: int
    mode: int


class RpmHeader:
    """Tags of a package header, decoded when asked for."""

    def __init__(self, index: bytes, store: bytes) -> None:
        self._entries = {tag: (kind, offset, count) for tag, kind, offset, count in struct.iter_unpack(">IIII", index)}
        self._store = store

    def values(self, tag: int) -> list[Any]:
        kind, offset, count = self._entries.get(tag, (0, 0, 0))
        if kind in _NUMBERS:
            code = f">{min(count, len(self._store))}{_NUMBERS[kind]}"
            if offset + struct.calcsize(code) > len(self._store):
                raise ValueError("damaged RPM header")
            return list(struct.unpack_from(code, self._store, offset))
        if kind not in (_TEXT, _TEXT_ARRAY, _TRANSLATED_TEXT):
            return []
        texts: list[Any] = []
        for _number in range(count):
            end = self._store.find(b"\0", offset)
            if end < 0:
                raise ValueError("damaged RPM header")
            texts.append(self._store[offset:end].decode("utf-8", "surrogateescape"))
            offset = end + 1
        return texts

    def text(self, tag: int) -> str:
        values = self.values(tag)
        return str(values[0]) if values else ""

    def files(self) -> list[RpmFile]:
        folders, places, names = self.values(DIR_NAMES), self.values(DIR_INDEXES), self.values(BASE_NAMES)
        sizes = self.values(LONG_FILE_SIZES) or self.values(FILE_SIZES)
        modes, times = self.values(FILE_MODES), self.values(FILE_TIMES)
        if not len(names) == len(places) == len(sizes) == len(modes) == len(times) or any(
                place >= len(folders) for place in places):
            raise ValueError("damaged RPM header")
        return [
            RpmFile((folders[place] + name).lstrip("/"), size, modified, mode)
            for name, place, size, mode, modified in zip(names, places, sizes, modes, times, strict=True)]

    def package(self) -> dict[str, str]:
        """The facts with the field names that Debian packages use."""
        size = (self.values(LONG_SIZE) or self.values(SIZE) or [0])[0]
        # Requirements on file names and on features of rpm itself say little to a reader.
        needs = [name for name in self.values(REQUIRES) if not name.startswith(("/", "rpmlib("))]
        version, release = self.text(VERSION), self.text(RELEASE)
        return {
            "Package": self.text(NAME),
            "Version": f"{version}-{release}" if release else version,
            "Architecture": self.text(ARCH),
            "Maintainer": self.text(PACKAGER) or self.text(VENDOR),
            "License": self.text(LICENSE),
            "Homepage": self.text(URL),
            "Installed-Size": str(size // 1024) if size else "",
            "Depends": ", ".join(dict.fromkeys(needs)),
            "Description": "\n".join(filter(None, (self.text(SUMMARY), self.text(DESCRIPTION)))),
        }


def _read_exactly(stream: BinaryIO, count: int) -> bytes:
    data = stream.read(count)
    if len(data) != count:
        raise ValueError("truncated RPM package")
    return data


def _read_header_block(stream: BinaryIO) -> RpmHeader:
    intro = _read_exactly(stream, 16)
    count, size = struct.unpack(">II", intro[8:])
    if intro[:3] != _HEADER_MAGIC or count > _MAX_INDEX or size > _MAX_STORE:
        raise ValueError("damaged RPM header")
    return RpmHeader(_read_exactly(stream, count * 16), _read_exactly(stream, size))


def _read_to_payload(stream: BinaryIO) -> RpmHeader:
    if _read_exactly(stream, _LEAD_BYTES)[:4] != _LEAD_MAGIC:
        raise ValueError("not an RPM package")
    _read_header_block(stream)  # signatures
    stream.seek(-stream.tell() % 8, os.SEEK_CUR)
    return _read_header_block(stream)


def read_rpm_header(path: str) -> RpmHeader:
    with open(path, "rb") as stream:
        return _read_to_payload(stream)


class _PayloadFile(io.RawIOBase):
    """The next *size* bytes of the payload as a file of their own."""

    def __init__(self, stream: BinaryIO, size: int) -> None:
        super().__init__()
        self._stream = stream
        self.left = size

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: memoryview) -> int:  # type: ignore[override]
        data = self._stream.read(min(len(buffer), self.left))
        if not data and self.left and len(buffer):
            raise ValueError("truncated RPM package")
        buffer[:len(data)] = data
        self.left -= len(data)
        return len(data)


class RpmPayload:
    """The files of a package, read in order with the interface of ``tarfile.TarFile``."""

    def __init__(self, stream: BinaryIO, files: list[RpmFile]) -> None:
        self._stream = stream
        self._files = files
        self._current: Optional[_PayloadFile] = None

    def _skip(self, count: int) -> None:
        while count > 0:
            count -= len(_read_exactly(self._stream, min(count, 1024 * 1024)))

    def __iter__(self) -> Iterator[tarfile.TarInfo]:
        while (member := self._next_member()) is not None:
            padding = -member.size % 4
            self._current = _PayloadFile(self._stream, member.size)
            if member.issym():
                link = self._current.read(_MAX_LINK) or b""
                member.linkname, member.size = link.decode("utf-8", "surrogateescape"), 0
            current = self._current
            yield member
            self._skip(current.left + padding)

    def _next_member(self) -> Optional[tarfile.TarInfo]:
        magic = _read_exactly(self._stream, 6)
        if magic == b"07070X":  # files over 4 GB: only the place in the header's list
            number = int(_read_exactly(self._stream, 8), 16)
            self._skip(2)
            if number >= len(self._files):
                raise ValueError("damaged RPM payload")
            return self._member(*self._files[number])
        if magic not in (b"070701", b"070702"):
            raise ValueError("damaged RPM payload")
        fields = _read_exactly(self._stream, 104)
        _inode, mode, _uid, _gid, _links, modified, size, *_device, name_bytes, _check = (
            int(fields[start:start + 8], 16) for start in range(0, 104, 8))
        if not 0 < name_bytes <= _MAX_NAME:
            raise ValueError("damaged RPM payload")
        name = _read_exactly(self._stream, name_bytes).rstrip(b"\0").decode("utf-8", "surrogateescape")
        self._skip(-(110 + name_bytes) % 4)
        if name == "TRAILER!!!":
            return None
        return self._member(name.removeprefix(".").lstrip("/"), size, modified, mode)

    @staticmethod
    def _member(name: str, size: int, modified: int, mode: int) -> tarfile.TarInfo:
        member = tarfile.TarInfo(name)
        member.size, member.mtime, member.mode = size, modified, mode & 0o7777
        member.type = {0o100000: tarfile.REGTYPE, 0o040000: tarfile.DIRTYPE, 0o120000: tarfile.SYMTYPE}.get(
            mode & 0o170000, tarfile.CHRTYPE)
        return member

    def extractfile(self, _member: tarfile.TarInfo) -> BinaryIO:
        """Content of the member that iteration has just returned."""
        assert self._current is not None
        return cast(BinaryIO, self._current)


@contextmanager
def open_rpm_payload(path: str) -> Iterator[RpmPayload]:
    with open(path, "rb") as stream:
        header = _read_to_payload(stream)
        with _decompressed(stream, header.text(PAYLOAD_COMPRESSOR) or "gzip") as plain:
            yield RpmPayload(plain, header.files())


def _decompressed(stream: BinaryIO, compressor: str) -> BinaryIO:
    if compressor == "zstd":
        return unzstd(stream)
    opener = {"gzip": gzip.open, "bzip2": bz2.open, "xz": lzma.open, "lzma": lzma.open}.get(compressor)
    if opener is None:
        raise ValueError(f"unknown payload compression: {compressor}")
    return cast(BinaryIO, opener(stream))
