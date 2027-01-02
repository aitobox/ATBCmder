"""Debian packages: an ``ar`` archive holding ``control.tar.*`` and ``data.tar.*``. Qt-free."""
from __future__ import annotations

import io
import os
import tarfile
from contextlib import contextmanager
from typing import BinaryIO, Iterator, NamedTuple, Optional, cast

_MAGIC = b"!<arch>\n"
_HEADER_BYTES = 60
_MAX_AR_MEMBERS = 64
_MAX_CONTROL_BYTES = 1024 * 1024


class ArMember(NamedTuple):
    name: str
    offset: int
    size: int


def read_ar_members(stream: BinaryIO) -> list[ArMember]:
    """Names and positions of the members of an ``ar`` archive."""
    stream.seek(0, os.SEEK_END)
    end = stream.tell()
    stream.seek(0)
    if stream.read(len(_MAGIC)) != _MAGIC:
        raise ValueError("not an ar archive")
    members: list[ArMember] = []
    position = len(_MAGIC)
    while position + _HEADER_BYTES <= end and len(members) < _MAX_AR_MEMBERS:
        stream.seek(position)
        header = stream.read(_HEADER_BYTES)
        digits = header[48:58].strip()
        if header[58:60] != b"`\n" or not digits.decode("latin-1").isdecimal():
            raise ValueError("damaged ar header")
        size = int(digits)
        offset = position + _HEADER_BYTES
        if offset + size > end:
            raise ValueError("truncated ar archive")
        members.append(ArMember(header[:16].decode("latin-1").strip().rstrip("/"), offset, size))
        position = offset + size + (size & 1)
    return members


class _Window(io.RawIOBase):
    """The bytes of one ``ar`` member as a file of their own."""

    def __init__(self, stream: BinaryIO, member: ArMember) -> None:
        super().__init__()
        self._stream = stream
        self._member = member
        self._position = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        base = {os.SEEK_SET: 0, os.SEEK_CUR: self._position, os.SEEK_END: self._member.size}[whence]
        self._position = max(0, base + offset)
        return self._position

    def tell(self) -> int:
        return self._position

    def readinto(self, buffer: memoryview) -> int:  # type: ignore[override]
        count = min(len(buffer), max(0, self._member.size - self._position))
        self._stream.seek(self._member.offset + self._position)
        data = self._stream.read(count)
        buffer[:len(data)] = data
        self._position += len(data)
        return len(data)


@contextmanager
def open_deb_tar(path: str, part: str = "data") -> Iterator[tarfile.TarFile]:
    """Open ``data.tar.*`` or ``control.tar.*`` of the package at *path*."""
    with open(path, "rb") as stream:
        prefix = f"{part}.tar"
        member = next((m for m in read_ar_members(stream) if m.name.startswith(prefix)), None)
        if member is None:
            raise ValueError(f"{prefix} is missing")
        source = cast(BinaryIO, io.BufferedReader(_Window(stream, member), 256 * 1024))
        if member.name.endswith(".zst"):
            with _unzstd(source) as plain, tarfile.open(
                    fileobj=plain, mode="r|", errors="surrogateescape") as archive:
                yield archive
        else:
            with tarfile.open(fileobj=source, mode="r:*", errors="surrogateescape") as archive:
                yield archive


def _unzstd(source: BinaryIO) -> BinaryIO:
    try:
        import zstandard
    except ImportError as exc:
        raise ValueError("zstandard is not installed") from exc
    return cast(BinaryIO, zstandard.ZstdDecompressor().stream_reader(source, read_across_frames=True))


def parse_control(text: str) -> dict[str, str]:
    """Fields of a ``control`` file; continuation lines are joined with line breaks."""
    fields: dict[str, str] = {}
    name: Optional[str] = None
    for line in text.splitlines():
        if line[:1] in (" ", "\t"):
            if name is not None:
                extra = line.strip()
                fields[name] += "\n" + ("" if extra == "." else extra)
        elif ":" in line:
            name, _, value = line.partition(":")
            fields[name] = value.strip()
        elif not line.strip() and fields:
            break  # only the first paragraph describes the package
    return fields


def read_control(path: str) -> dict[str, str]:
    """The ``control`` fields of the package at *path*."""
    with open_deb_tar(path, "control") as archive:
        for member in archive:
            if member.isfile() and member.name.rsplit("/", 1)[-1] == "control":
                with cast(BinaryIO, archive.extractfile(member)) as source:
                    return parse_control(source.read(_MAX_CONTROL_BYTES).decode("utf-8", "replace"))
    return {}
