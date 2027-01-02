"""Find the JPEG pictures that cameras store in their RAW files. Qt-free, reads only what it needs.

Most RAW formats are TIFF files with unusual tags: CR2, NEF, ARW and DNG, and with another
signature ORF and RW2. RAF is a small header in front of an ordinary JPEG picture.
"""
from __future__ import annotations

import io
import os
import struct
from dataclasses import dataclass, field
from typing import BinaryIO, Iterator, Optional

RAW_EXTENSIONS: frozenset[str] = frozenset({".cr2", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2"})

_MAX_IFDS = 64
_MAX_ENTRIES = 1000
_MAX_JPEG_BYTES = 64 * 1024 * 1024
_SCAN_BYTES = 8 * 1024 * 1024
_MAX_SCANNED = 32
#: Value types: format and size. Undefined bytes count as an offset for the tags read here.
_TYPES = {3: ("H", 2), 4: ("I", 4), 7: ("I", 4), 9: ("i", 4), 13: ("I", 4)}

_WIDTH, _HEIGHT, _COMPRESSION, _ORIENTATION = 0x100, 0x101, 0x103, 0x112
_STRIP_OFFSETS, _STRIP_SIZES, _SUB_IFDS, _EXIF_IFD = 0x111, 0x117, 0x14A, 0x8769
_JPEG_OFFSET, _JPEG_SIZE, _PANASONIC_JPEG, _MAKER_NOTE = 0x201, 0x202, 0x2E, 0x927C
_OLYMPUS_SETTINGS, _OLYMPUS_OFFSET, _OLYMPUS_SIZE = 0x2020, 0x101, 0x102
_WANTED = frozenset({
    _WIDTH, _HEIGHT, _COMPRESSION, _ORIENTATION, _STRIP_OFFSETS, _STRIP_SIZES, _SUB_IFDS, _EXIF_IFD,
    _JPEG_OFFSET, _JPEG_SIZE, _PANASONIC_JPEG, _MAKER_NOTE, _OLYMPUS_SETTINGS,
})


@dataclass(frozen=True)
class EmbeddedJpeg:
    """Position and size of a JPEG picture within a file."""

    offset: int
    length: int
    width: int
    height: int

    @property
    def pixels(self) -> int:
        return self.width * self.height


@dataclass
class RawPreviews:
    """The JPEG pictures of a RAW file, smallest first, and how the camera was held."""

    pictures: list[EmbeddedJpeg] = field(default_factory=list)
    #: EXIF orientation from the RAW file itself; None if only the JPEG picture knows it.
    orientation: Optional[int] = None

    @property
    def best(self) -> Optional[EmbeddedJpeg]:
        return self.pictures[-1] if self.pictures else None

    def quick(self, max_pixels: int) -> Optional[EmbeddedJpeg]:
        """The largest picture that decodes at once."""
        return next((item for item in reversed(self.pictures) if item.pixels <= max_pixels), None)


def jpeg_size(stream: BinaryIO, offset: int, limit: int) -> Optional[tuple[int, int]]:
    """Width and height of the JPEG at *offset*, or None if a viewer cannot show it.

    RAW data itself is often stored as *lossless* JPEG, which is not a picture.
    """
    stream.seek(offset)
    if stream.read(2) != b"\xff\xd8":
        return None
    position = offset + 2
    for _ in range(200):
        if position + 4 > limit:
            return None
        stream.seek(position)
        head = stream.read(9)
        if len(head) < 9 or head[0] != 0xFF:
            return None
        marker = head[1]
        if marker == 0xFF:  # padding
            position += 1
            continue
        if marker in (0xC0, 0xC1, 0xC2):
            precision, height, width = struct.unpack(">BHH", head[4:9])
            return (width, height) if precision == 8 and width and height else None
        if 0xC3 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC) or marker in (0xD9, 0xDA):
            return None
        position += 2 + struct.unpack(">H", head[2:4])[0]
    return None


class _Tiff:
    """The parts of a TIFF structure that lead to pictures. Offsets count from *base*."""

    def __init__(self, stream: BinaryIO, base: int, size: int) -> None:
        self.stream = stream
        self.base = base
        self.size = size
        self.order = "<"
        self.spans: list[tuple[int, int]] = []
        self.orientation: Optional[int] = None
        self._seen: set[int] = set()

    def read(self) -> bool:
        head = self._bytes(self.base, 8)
        if head[:2] not in (b"II", b"MM") or len(head) < 8:
            return False
        self.order = "<" if head[:2] == b"II" else ">"
        self._walk(struct.unpack(self.order + "I", head[4:])[0], self.base)
        return True

    def _bytes(self, offset: int, count: int) -> bytes:
        if not 0 <= offset < self.size:
            return b""
        self.stream.seek(offset)
        return self.stream.read(count)

    def _ifd(self, position: int) -> tuple[dict[int, tuple[int, int, bytes]], int]:
        """Entries at *position* as tag -> (type, count, value field), and the offset of the next IFD."""
        head = self._bytes(position, 2)
        count = struct.unpack(self.order + "H", head)[0] if len(head) == 2 else 0
        if not 0 < count <= _MAX_ENTRIES:
            return {}, 0
        raw = self._bytes(position + 2, count * 12 + 4)
        entries = {}
        for start in range(0, min(len(raw) - 11, count * 12), 12):
            tag, kind, amount = struct.unpack_from(self.order + "HHI", raw, start)
            if tag in _WANTED or tag in (_OLYMPUS_OFFSET, _OLYMPUS_SIZE):
                entries[tag] = (kind, amount, raw[start + 8:start + 12])
        following = struct.unpack(self.order + "I", raw[count * 12:])[0] if len(raw) == count * 12 + 4 else 0
        return entries, following

    def _values(self, entry: Optional[tuple[int, int, bytes]], base: int, limit: int = 32) -> list[int]:
        if entry is None or entry[0] not in _TYPES:
            return []
        kind, count, value = entry
        code, size = _TYPES[kind]
        if kind == 7:  # a block of bytes: what matters is where it is
            return list(struct.unpack(self.order + "I", value))
        count = min(count, limit)
        if count * size > 4:
            value = self._bytes(base + struct.unpack(self.order + "I", value)[0], count * size)
        count = min(count, len(value) // size)
        return list(struct.unpack_from(f"{self.order}{count}{code}", value))

    def _walk(self, offset: int, base: int) -> None:
        pending = [offset]
        while pending and len(self._seen) < _MAX_IFDS:
            offset = pending.pop(0)
            if not offset or offset in self._seen:
                continue
            self._seen.add(offset)
            entries, following = self._ifd(base + offset)
            first = len(self._seen) == 1

            def value(tag: int, entries: dict[int, tuple[int, int, bytes]] = entries) -> int:
                return next(iter(self._values(entries.get(tag), base, 1)), 0)

            if first and 1 <= value(_ORIENTATION) <= 8:
                self.orientation = value(_ORIENTATION)
            if value(_JPEG_OFFSET):
                self.spans.append((base + value(_JPEG_OFFSET), value(_JPEG_SIZE)))
            strips = self._values(entries.get(_STRIP_OFFSETS), base, 2)
            if len(strips) == 1 and value(_COMPRESSION) in (6, 7, 34892):
                self.spans.append((base + strips[0], value(_STRIP_SIZES)))
            if (packed := entries.get(_PANASONIC_JPEG)) and packed[0] == 7:
                self.spans.append((base + value(_PANASONIC_JPEG), packed[1]))
            if value(_EXIF_IFD):
                exif, _ = self._ifd(base + value(_EXIF_IFD))
                if (note := exif.get(_MAKER_NOTE)) and note[0] == 7:
                    self._olympus(base + self._values(note, base)[0])
            pending += [*self._values(entries.get(_SUB_IFDS), base), following]

    def _olympus(self, start: int) -> None:
        """Olympus keeps the place of its preview in the maker's own data."""
        head = self._bytes(start, 16)
        skip = 12 if head.startswith(b"OLYMPUS\0") else 16 if head.startswith(b"OM SYSTEM\0") else 0
        if not skip:
            return
        note, _ = self._ifd(start + skip)
        settings = note.get(_OLYMPUS_SETTINGS)
        if settings is None:
            return
        entries, _ = self._ifd(start + struct.unpack(self.order + "I", settings[2])[0])
        offset = self._values(entries.get(_OLYMPUS_OFFSET), start, 1)
        length = self._values(entries.get(_OLYMPUS_SIZE), start, 1)
        if offset and length:
            self.spans.append((start + offset[0], length[0]))


def _raf_spans(stream: BinaryIO, size: int) -> list[tuple[int, int]]:
    """Fujifilm: one picture, and the thumbnail in the EXIF data of that picture."""
    stream.seek(84)
    raw = stream.read(8)
    if len(raw) < 8:
        return []
    offset, length = struct.unpack(">II", raw)
    spans = [(offset, length)]
    stream.seek(offset)
    head = stream.read(12)
    if head[:4] == b"\xff\xd8\xff\xe1" and head[6:12] == b"Exif\0\0":
        exif = _Tiff(stream, offset + 12, size)
        exif.read()
        spans += exif.spans
    return spans


def _scan(stream: BinaryIO) -> Iterator[tuple[int, int]]:
    """Pictures at the start of a file whose structure says nothing about them."""
    stream.seek(0)
    data = stream.read(_SCAN_BYTES)
    position = -1
    for _ in range(_MAX_SCANNED):
        position = data.find(b"\xff\xd8\xff", position + 1)
        if position < 0:
            return
        yield position, _MAX_JPEG_BYTES


def find_raw_previews(filepath: str) -> RawPreviews:
    """All pictures in a RAW file. Raises OSError if the file cannot be read."""
    result = RawPreviews()
    with open(filepath, "rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        if stream.read(15) == b"FUJIFILMCCD-RAW":
            spans = _raf_spans(stream, size)
        else:
            tiff = _Tiff(stream, 0, size)
            if not tiff.read():
                return result
            spans, result.orientation = tiff.spans, tiff.orientation
        pictures: dict[int, EmbeddedJpeg] = {}
        for attempt in (spans, _scan(stream)):
            for offset, length in attempt:
                length = min(length, size - offset, _MAX_JPEG_BYTES)
                if offset <= 0 or length < 100 or offset in pictures:
                    continue
                if (shape := jpeg_size(stream, offset, offset + length)) is not None:
                    pictures[offset] = EmbeddedJpeg(offset, length, *shape)
            if pictures:
                break
    result.pictures = sorted(pictures.values(), key=lambda item: item.pixels)
    return result


def read_jpeg(filepath: str, picture: EmbeddedJpeg) -> bytes:
    with open(filepath, "rb") as stream:
        stream.seek(picture.offset)
        return stream.read(picture.length)


def open_jpeg(filepath: str, picture: EmbeddedJpeg) -> BinaryIO:
    return io.BytesIO(read_jpeg(filepath, picture))
