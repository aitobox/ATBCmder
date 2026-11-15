"""Carry EXIF and ICC metadata from an original JPEG into a re-encoded one.

Qt's JPEG writer drops the source file's EXIF (camera, date, GPS) block and
the embedded ICC profile. These helpers splice them back in at the byte level.
"""
from __future__ import annotations

import struct

_SOI = b"\xff\xd8"
_SOS = 0xDA
_EXIF_HEADER = b"Exif\x00\x00"
_ICC_HEADER = b"ICC_PROFILE\x00"
_ORIENTATION_TAG = 0x0112
# Markers that stand alone, with no length field.
_STANDALONE = {0x01, *range(0xD0, 0xD8)}


def _segments(data: bytes) -> tuple[list[tuple[int, bytes]], int] | None:
    """Split the header of a JPEG into ``(marker, segment bytes)`` pairs.

    Returns the segments before the first SOS and the offset where the SOS
    starts, or ``None`` if *data* is not a well-formed JPEG header.
    """
    if not data.startswith(_SOI):
        return None
    pos = 2
    segments: list[tuple[int, bytes]] = []
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        if marker == 0xFF:  # fill byte
            pos += 1
            continue
        if marker == _SOS:
            return segments, pos
        if marker in _STANDALONE:
            segments.append((marker, data[pos:pos + 2]))
            pos += 2
            continue
        (length,) = struct.unpack(">H", data[pos + 2:pos + 4])
        end = pos + 2 + length
        if length < 2 or end > len(data):
            return None
        segments.append((marker, data[pos:end]))
        pos = end
    return None


def _is_metadata(marker: int, segment: bytes) -> bool:
    payload = segment[4:]
    return (marker == 0xE1 and payload.startswith(_EXIF_HEADER)) or (
        marker == 0xE2 and payload.startswith(_ICC_HEADER)
    )


def _reset_orientation(segment: bytes) -> bytes:
    """Return the EXIF APP1 *segment* with its IFD0 orientation set to 1 (upright)."""
    tiff_start = 4 + len(_EXIF_HEADER)
    tiff = bytearray(segment[tiff_start:])
    if len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        return segment
    order = "<" if tiff[:2] == b"II" else ">"
    (ifd0,) = struct.unpack(order + "I", tiff[4:8])
    if ifd0 + 2 > len(tiff):
        return segment
    (count,) = struct.unpack(order + "H", tiff[ifd0:ifd0 + 2])
    for i in range(count):
        entry = ifd0 + 2 + i * 12
        if entry + 12 > len(tiff):
            break
        tag, typ = struct.unpack(order + "HH", tiff[entry:entry + 4])
        if tag == _ORIENTATION_TAG and typ == 3:  # SHORT
            tiff[entry + 8:entry + 10] = struct.pack(order + "H", 1)
            return segment[:tiff_start] + bytes(tiff)
    return segment


def transplant_metadata(original: bytes, encoded: bytes) -> bytes:
    """Copy the EXIF and ICC segments of *original* into *encoded*.

    The EXIF orientation is reset to 1 because the pixels being saved are
    already upright (the editor loads images with auto-transform). Returns
    *encoded* unchanged when either input is not a parseable JPEG or the
    original has no such metadata.
    """
    src = _segments(original)
    dst = _segments(encoded)
    if src is None or dst is None:
        return encoded
    carried = [
        _reset_orientation(seg) if marker == 0xE1 else seg
        for marker, seg in src[0]
        if _is_metadata(marker, seg)
    ]
    if not carried:
        return encoded
    dst_segments, sos = dst
    kept = [(m, seg) for m, seg in dst_segments if not _is_metadata(m, seg)]
    # Keep a leading JFIF APP0 first, as readers expect, then the metadata.
    head = [seg for m, seg in kept[:1] if m == 0xE0]
    rest = [seg for _, seg in kept[len(head):]]
    return _SOI + b"".join(head + carried + rest) + encoded[sos:]
