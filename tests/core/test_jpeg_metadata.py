"""EXIF transplanting must not leak the original embedded thumbnail."""
from __future__ import annotations

import struct

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage

from atbcmder.core.jpeg_metadata import transplant_metadata

SECRET = b"THUMBNAIL-OF-THE-UNCROPPED-PHOTO"


def _jpeg(width: int, height: int) -> bytes:
    img = QImage(width, height, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG")
    buf.close()
    return bytes(data)


def _exif_app1(width: int, height: int) -> bytes:
    """Little-endian EXIF with orientation 6, an Exif IFD with the pixel size, and an IFD1 thumbnail."""
    def ifd(entries: list[tuple[int, int, int, int]], next_ifd: int) -> bytes:
        out = struct.pack("<H", len(entries))
        for tag, typ, count, value in entries:
            out += struct.pack("<HHII", tag, typ, count, value)
        return out + struct.pack("<I", next_ifd)

    ifd0_off = 8
    ifd0_len = 2 + 2 * 12 + 4
    exif_off = ifd0_off + ifd0_len
    exif_len = 2 + 2 * 12 + 4
    ifd1_off = exif_off + exif_len
    ifd1_len = 2 + 2 * 12 + 4
    thumb_off = ifd1_off + ifd1_len
    tiff = b"II*\x00" + struct.pack("<I", ifd0_off)
    tiff += ifd([(0x0112, 3, 1, 6), (0x8769, 4, 1, exif_off)], ifd1_off)
    tiff += ifd([(0xA002, 4, 1, width), (0xA003, 4, 1, height)], 0)
    tiff += ifd([(0x0201, 4, 1, thumb_off), (0x0202, 4, 1, len(SECRET))], 0)
    tiff += SECRET
    payload = b"Exif\x00\x00" + tiff
    return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload


def _with_app1(jpeg: bytes, app1: bytes) -> bytes:
    return jpeg[:2] + app1 + jpeg[2:]


def _exif_values(jpeg: bytes) -> dict[int, int]:
    start = jpeg.index(b"Exif\x00\x00") + 6
    tiff = jpeg[start:]
    values: dict[int, int] = {}

    def walk(offset: int) -> int:
        (n,) = struct.unpack("<H", tiff[offset:offset + 2])
        for i in range(n):
            tag, typ, _count, value = struct.unpack("<HHII", tiff[offset + 2 + i * 12:offset + 14 + i * 12])
            values[tag] = value & 0xFFFF if typ == 3 else value
        (nxt,) = struct.unpack("<I", tiff[offset + 2 + n * 12:offset + 6 + n * 12])
        return nxt

    next_ifd = walk(struct.unpack("<I", tiff[4:8])[0])
    values["next_ifd"] = next_ifd  # type: ignore[index]
    walk(values[0x8769])
    return values


def test_thumbnail_is_removed_and_size_updated() -> None:
    original = _with_app1(_jpeg(80, 60), _exif_app1(80, 60))
    assert SECRET in original
    cropped = _jpeg(30, 20)

    out = transplant_metadata(original, cropped)

    assert SECRET not in out  # the uncropped thumbnail is gone
    values = _exif_values(out)
    assert values["next_ifd"] == 0  # no IFD1 any more
    assert values[0x0112] == 1  # pixels are saved upright
    assert (values[0xA002], values[0xA003]) == (30, 20)
    decoded = QImage.fromData(out)
    assert (decoded.width(), decoded.height()) == (30, 20)


def test_jpeg_without_exif_is_unchanged() -> None:
    encoded = _jpeg(10, 10)
    assert transplant_metadata(_jpeg(20, 20), encoded) == encoded
