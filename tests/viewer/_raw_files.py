"""Camera RAW files for tests: correct structure and embedded pictures, but no RAW data."""
from __future__ import annotations

import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw


def jpeg(width: int, height: int, color: tuple[int, int, int] = (40, 90, 200), **options: object) -> bytes:
    """A picture whose left top quarter is red."""
    image = Image.new("RGB", (width, height), color)
    ImageDraw.Draw(image).rectangle((0, 0, width // 2, height // 2), fill=(220, 30, 30))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92, **options)
    return out.getvalue()


#: A lossless JPEG, as RAW data is stored: start, SOF3, and nothing a viewer could show.
LOSSLESS = b"\xff\xd8\xff\xc3" + struct.pack(">HBHHB", 17, 14, 4000, 6000, 3) + b"\0" * 9 + b"\0" * 400


class Tiff:
    """Writes IFDs and blocks of data, and fills in the offsets."""

    def __init__(self, order: str = "<", magic: bytes = b"*\0") -> None:
        self.order = order
        self.data = bytearray((b"II" if order == "<" else b"MM") + (magic if order == "<" else magic[::-1]) + b"\0" * 4)

    def block(self, raw: bytes) -> int:
        offset = len(self.data)
        self.data += raw + b"\0" * (len(raw) % 2)
        return offset

    def ifd(self, entries: dict[int, object], following: int = 0) -> int:
        """Entries: a number, a list of numbers, or (type, count, offset)."""
        fields = b""
        for tag, value in sorted(entries.items()):
            if isinstance(value, tuple):
                kind, count, number = value
            elif isinstance(value, list):
                kind, count = 4, len(value)
                number = value[0] if count == 1 else self.block(struct.pack(f"{self.order}{count}I", *value))
            else:
                kind, count, number = 4, 1, value
            fields += struct.pack(self.order + "HHII", tag, kind, count, number)
        return self.block(struct.pack(self.order + "H", len(entries)) + fields + struct.pack(self.order + "I", following))

    def save(self, path: Path, first: int) -> str:
        self.data[4:8] = struct.pack(self.order + "I", first)
        path.write_bytes(self.data)
        return str(path)


def nikon(path: Path, small: bytes, large: bytes, orientation: int = 1) -> str:
    """NEF: pictures in sub-directories, next to the lossless RAW data."""
    tiff = Tiff(">")
    subs = [
        tiff.ifd({0x103: 6, 0x201: tiff.block(small), 0x202: len(small)}),
        tiff.ifd({0x103: 7, 0x111: tiff.block(LOSSLESS), 0x117: len(LOSSLESS)}),
        tiff.ifd({0x103: 6, 0x201: tiff.block(large), 0x202: len(large)}),
    ]
    return tiff.save(path, tiff.ifd({0x100: 160, 0x101: 120, 0x103: 1, 0x112: orientation, 0x14A: subs}))


def canon(path: Path, thumbnail: bytes, large: bytes) -> str:
    """CR2: the large picture is a strip of the first directory, the thumbnail follows."""
    tiff = Tiff()
    second = tiff.ifd({0x201: tiff.block(thumbnail), 0x202: len(thumbnail)})
    return tiff.save(path, tiff.ifd({0x103: 6, 0x111: tiff.block(large), 0x112: 1, 0x117: len(large)}, second))


def panasonic(path: Path, picture: bytes) -> str:
    tiff = Tiff(magic=b"U\0")
    return tiff.save(path, tiff.ifd({0x2E: (7, len(picture), tiff.block(picture)), 0x112: 1}))


def olympus(path: Path, picture: bytes) -> str:
    tiff = Tiff(magic=b"RO")
    start = len(tiff.data)
    tiff.data += b"OLYMPUS\0II\x03\0" + b"\0" * 20  # the first directory of the note
    where = tiff.block(picture)
    settings = tiff.ifd({0x101: where - start, 0x102: len(picture)})
    struct.pack_into("<HHHII", tiff.data, start + 12, 1, 0x2020, 13, 1, settings - start)
    exif = tiff.ifd({0x927C: (7, 64, start)})
    return tiff.save(path, tiff.ifd({0x112: 1, 0x8769: exif}))


def fujifilm(path: Path, picture: bytes) -> str:
    head = b"FUJIFILMCCD-RAW 0201FF383501".ljust(84, b"\0") + struct.pack(">II", 160, len(picture))
    path.write_bytes(head.ljust(160, b"\0") + picture + b"raw" * 1000)
    return str(path)
