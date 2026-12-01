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


_IMAGE_WIDTH, _IMAGE_LENGTH = 0x0100, 0x0101
_EXIF_IFD_POINTER = 0x8769
_PIXEL_X_DIMENSION, _PIXEL_Y_DIMENSION = 0xA002, 0xA003
# Embedded thumbnail: JPEG (offset/length) or uncompressed strips.
_THUMB_JPEG_OFFSET, _THUMB_JPEG_LENGTH = 0x0201, 0x0202
_STRIP_OFFSETS, _STRIP_BYTE_COUNTS = 0x0111, 0x0117
_SHORT, _LONG = 3, 4
# SOF markers carry the frame size (all SOFn except DHT/JPG/DAC).
_SOF_MARKERS = {*range(0xC0, 0xC4), *range(0xC5, 0xC8), *range(0xC9, 0xCC), *range(0xCD, 0xD0)}


def _entries(tiff: bytes | bytearray, order: str, ifd: int) -> list[tuple[int, int, int, int]]:
    """``(entry offset, tag, type, count)`` for each entry of the IFD at *ifd*."""
    if ifd <= 0 or ifd + 2 > len(tiff):
        return []
    (count,) = struct.unpack(order + "H", tiff[ifd:ifd + 2])
    result = []
    for i in range(count):
        entry = ifd + 2 + i * 12
        if entry + 12 > len(tiff):
            break
        tag, typ, n = struct.unpack(order + "HHI", tiff[entry:entry + 8])
        result.append((entry, tag, typ, n))
    return result


def _values(tiff: bytes | bytearray, order: str, entry: int, typ: int, count: int) -> list[int]:
    """SHORT/LONG values of an entry, inline or behind its offset."""
    size = {_SHORT: 2, _LONG: 4}.get(typ)
    if size is None:
        return []
    fmt = order + ("H" if typ == _SHORT else "I")
    if size * count <= 4:
        start = entry + 8
    else:
        (start,) = struct.unpack(order + "I", tiff[entry + 8:entry + 12])
    end = start + size * count
    if end > len(tiff):
        return []
    return [struct.unpack(fmt, tiff[start + i * size:start + (i + 1) * size])[0] for i in range(count)]


def _set_value(tiff: bytearray, order: str, entry: int, typ: int, value: int) -> None:
    if typ == _SHORT and value <= 0xFFFF:
        tiff[entry + 8:entry + 10] = struct.pack(order + "H", value)
    elif typ == _LONG:
        tiff[entry + 8:entry + 12] = struct.pack(order + "I", value)


def _frame_size(jpeg: bytes) -> tuple[int, int] | None:
    """``(width, height)`` from the SOF segment of a JPEG."""
    parsed = _segments(jpeg)
    if parsed is None:
        return None
    for marker, segment in parsed[0]:
        if marker in _SOF_MARKERS and len(segment) >= 9:
            height, width = struct.unpack(">HH", segment[5:9])
            return width, height
    return None


def _scrub_exif(segment: bytes, size: tuple[int, int] | None) -> bytes:
    """Return the EXIF APP1 *segment* made consistent with the re-encoded pixels.

    Sets the orientation to 1 (the editor saves upright pixels), records the new
    pixel size, and removes the embedded IFD1 thumbnail: it shows the original
    picture, so after a crop or a mosaic it would leak what was cut or hidden.
    """
    tiff_start = 4 + len(_EXIF_HEADER)
    tiff = bytearray(segment[tiff_start:])
    if len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        return segment
    order = "<" if tiff[:2] == b"II" else ">"
    (ifd0,) = struct.unpack(order + "I", tiff[4:8])
    entries0 = _entries(tiff, order, ifd0)
    if not entries0 and ifd0:
        return segment

    exif_ifd = 0
    for entry, tag, typ, count in entries0:
        if tag == _ORIENTATION_TAG and typ == _SHORT:
            _set_value(tiff, order, entry, typ, 1)
        elif tag in (_IMAGE_WIDTH, _IMAGE_LENGTH) and size is not None and count == 1:
            _set_value(tiff, order, entry, typ, size[0] if tag == _IMAGE_WIDTH else size[1])
        elif tag == _EXIF_IFD_POINTER and typ == _LONG:
            (exif_ifd,) = struct.unpack(order + "I", tiff[entry + 8:entry + 12])

    if size is not None:
        for entry, tag, typ, count in _entries(tiff, order, exif_ifd):
            if tag in (_PIXEL_X_DIMENSION, _PIXEL_Y_DIMENSION) and count == 1:
                _set_value(tiff, order, entry, typ, size[0] if tag == _PIXEL_X_DIMENSION else size[1])

    # IFD0's "next IFD" pointer leads to IFD1, the thumbnail directory.
    next_ptr = ifd0 + 2 + len(entries0) * 12
    if next_ptr + 4 <= len(tiff):
        (ifd1,) = struct.unpack(order + "I", tiff[next_ptr:next_ptr + 4])
        tiff[next_ptr:next_ptr + 4] = b"\x00\x00\x00\x00"
        entries1 = _entries(tiff, order, ifd1)
        ranges: list[tuple[int, int]] = []
        found = {tag: (entry, typ, count) for entry, tag, typ, count in entries1}
        if _THUMB_JPEG_OFFSET in found and _THUMB_JPEG_LENGTH in found:
            offsets = _values(tiff, order, found[_THUMB_JPEG_OFFSET][0], *found[_THUMB_JPEG_OFFSET][1:])
            lengths = _values(tiff, order, found[_THUMB_JPEG_LENGTH][0], *found[_THUMB_JPEG_LENGTH][1:])
            ranges += list(zip(offsets, lengths, strict=False))
        if _STRIP_OFFSETS in found and _STRIP_BYTE_COUNTS in found:
            offsets = _values(tiff, order, found[_STRIP_OFFSETS][0], *found[_STRIP_OFFSETS][1:])
            lengths = _values(tiff, order, found[_STRIP_BYTE_COUNTS][0], *found[_STRIP_BYTE_COUNTS][1:])
            ranges += list(zip(offsets, lengths, strict=False))
        if entries1:
            ranges.append((ifd1, 2 + len(entries1) * 12 + 4))
        for start, length in ranges:
            end = min(len(tiff), start + length)
            if 0 < start < end:
                tiff[start:end] = bytes(end - start)
    return segment[:tiff_start] + bytes(tiff)


def transplant_metadata(original: bytes, encoded: bytes) -> bytes:
    """Copy the EXIF and ICC segments of *original* into *encoded*.

    The EXIF orientation is reset to 1 because the pixels being saved are
    already upright (the editor loads images with auto-transform); the pixel
    size is updated and the embedded thumbnail removed (see ``_scrub_exif``). Returns
    *encoded* unchanged when either input is not a parseable JPEG or the
    original has no such metadata.
    """
    src = _segments(original)
    dst = _segments(encoded)
    if src is None or dst is None:
        return encoded
    size = _frame_size(encoded)
    carried = [
        _scrub_exif(seg, size) if marker == 0xE1 else seg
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
