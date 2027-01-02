"""Read the chapter list of MP4, MOV, M4A, Matroska and WebM files from their headers, without a decoder."""
from __future__ import annotations

import logging
import os
import struct
from dataclasses import dataclass
from typing import BinaryIO

from atbcmder.core.video_header import iter_boxes, iter_elements, read_uint, read_vint

logger = logging.getLogger(__name__)

_BMFF_EXTENSIONS = frozenset({".mp4", ".m4v", ".mov", ".3gp", ".m4a", ".m4b"})
_EBML_EXTENSIONS = frozenset({".mkv", ".webm", ".mka"})

#: More chapters than this, or a larger table, can only come from a damaged file.
MAX_CHAPTERS = 2000
_MAX_TABLE = 4 * 1024 * 1024
_MAX_TITLE = 400


@dataclass(frozen=True)
class Chapter:
    """Start in milliseconds, and a title that may be empty."""

    start_ms: int
    title: str = ""


def read_chapters(path: str) -> list[Chapter]:
    """Chapters of *path* in order of time; empty if there are none or the file cannot be read."""
    ext = os.path.splitext(path)[1].lower()
    chapters: list[Chapter] = []
    try:
        if ext in _BMFF_EXTENSIONS:
            with open(path, "rb") as fh:
                chapters = _bmff_chapters(fh)
        elif ext in _EBML_EXTENSIONS:
            with open(path, "rb") as fh:
                chapters = _matroska_chapters(fh)
    except (OSError, struct.error, ValueError, IndexError, OverflowError) as exc:
        logger.debug("Unreadable chapters in %s: %s", path, exc)
    return sorted(chapters, key=lambda chapter: chapter.start_ms)


def chapter_index_at(chapters: list[Chapter], position_ms: int) -> int:
    """Index of the chapter that plays at *position_ms*, or -1."""
    found = -1
    for index, chapter in enumerate(chapters):
        if chapter.start_ms > position_ms:
            break
        found = index
    return found


def _title(raw: bytes) -> str:
    encoding = "utf-16" if raw[:2] in (b"\xfe\xff", b"\xff\xfe") else "utf-8"
    return " ".join(raw.decode(encoding, "replace").replace("\0", " ").split())[:_MAX_TITLE]


# ---------------------------------------------------------------------------
# ISO BMFF: the Nero list, or a QuickTime text track
# ---------------------------------------------------------------------------

def _find(fh: BinaryIO, start: int, end: int, *path: bytes) -> tuple[int, int] | None:
    for name in path:
        found = next(((body, stop) for kind, body, stop in iter_boxes(fh, start, end) if kind == name), None)
        if found is None:
            return None
        start, end = found
    return start, end


def _read(fh: BinaryIO, start: int, end: int) -> bytes:
    if end - start > _MAX_TABLE:
        raise ValueError("table too large")
    fh.seek(start)
    return fh.read(max(0, end - start))


def _bmff_chapters(fh: BinaryIO) -> list[Chapter]:
    moov = _find(fh, 0, fh.seek(0, os.SEEK_END), b"moov")
    if moov is None:
        return []
    listed: list[Chapter] = []
    nero = _find(fh, *moov, b"udta", b"chpl")
    if nero is not None:
        listed = _nero_list(_read(fh, *nero))
    if listed and len(listed) < 255:  # The list cannot hold more, the track can.
        return listed
    return _text_track(fh, *moov) or listed


def _nero_list(data: bytes) -> list[Chapter]:
    pos = 8 if data[0] else 4
    count, pos = data[pos], pos + 1
    chapters = []
    for _ in range(count):
        start, length = struct.unpack_from(">QB", data, pos)
        pos += 9
        chapters.append(Chapter(start // 10_000, _title(data[pos:pos + length])))
        pos += length
    return chapters


def _numbers(fh: BinaryIO, start: int, end: int, code: str = "I") -> list[int]:
    """The 32 or 64 bit numbers of a table after its version and flags."""
    data = _read(fh, start + 4, end)
    return [value for value, in struct.iter_unpack(">" + code, data[:len(data) // struct.calcsize(code) * struct.calcsize(code)])]


def _text_track(fh: BinaryIO, start: int, end: int) -> list[Chapter]:
    tracks = [(body, stop) for kind, body, stop in iter_boxes(fh, start, end) if kind == b"trak"]
    wanted: set[int] = set()
    numbers: dict[int, tuple[int, int]] = {}
    for track in tracks:
        header = _find(fh, *track, b"tkhd")
        if header is not None:
            data = _read(fh, *header)
            numbers[struct.unpack_from(">I", data, 20 if data[0] else 12)[0]] = track
        reference = _find(fh, *track, b"tref", b"chap")
        if reference is not None:
            data = _read(fh, *reference)
            wanted.update(struct.unpack(f">{len(data) // 4}I", data[:len(data) // 4 * 4]))
    for number in sorted(wanted & numbers.keys()):
        chapters = _track_samples(fh, *numbers[number])
        if chapters:
            return chapters
    return []


def _track_samples(fh: BinaryIO, start: int, end: int) -> list[Chapter]:
    header, handler = _find(fh, start, end, b"mdia", b"mdhd"), _find(fh, start, end, b"mdia", b"hdlr")
    table = _find(fh, start, end, b"mdia", b"minf", b"stbl")
    if header is None or handler is None or table is None or _read(fh, *handler)[8:12] not in (b"text", b"sbtl"):
        return []  # A chapter track of pictures has no titles.
    data = _read(fh, *header)
    scale = struct.unpack_from(">I", data, 20 if data[0] else 12)[0]
    boxes = {kind: (body, stop) for kind, body, stop in iter_boxes(fh, *table)}
    if not scale or not {b"stts", b"stsz", b"stsc"} <= boxes.keys():
        return []
    offsets = (_numbers(fh, boxes[b"co64"][0] + 4, boxes[b"co64"][1], "Q") if b"co64" in boxes
               else _numbers(fh, *boxes[b"stco"])[1:] if b"stco" in boxes else [])
    fixed, count, *sizes = _numbers(fh, *boxes[b"stsz"])
    count = min(count, MAX_CHAPTERS)
    if fixed:
        sizes = [fixed] * count
    runs = _numbers(fh, *boxes[b"stsc"])[1:]
    times = _numbers(fh, *boxes[b"stts"])[1:]
    durations = [step for repeat, step in zip(times[::2], times[1::2], strict=False) for _ in range(min(repeat, count))]

    chapters: list[Chapter] = []
    clock = sample = 0
    for chunk, offset in enumerate(offsets, 1):
        per_chunk = next((runs[row + 1] for row in range(len(runs) // 3 * 3 - 3, -1, -3) if runs[row] <= chunk), 0)
        for _ in range(per_chunk):
            if sample >= min(count, len(sizes), len(durations)):
                return chapters
            raw = _read(fh, offset, offset + min(sizes[sample], 2 + 4 * _MAX_TITLE))
            length = int.from_bytes(raw[:2], "big")
            chapters.append(Chapter(clock * 1000 // scale, _title(raw[2:2 + length])))
            clock += durations[sample]
            offset += sizes[sample]
            sample += 1
    return chapters


# ---------------------------------------------------------------------------
# Matroska
# ---------------------------------------------------------------------------

_SEGMENT, _CLUSTER, _CHAPTERS = 0x18538067, 0x1F43B675, 0x1043A770
_SEEK_HEAD, _SEEK, _SEEK_ID, _SEEK_POSITION = 0x114D9B74, 0x4DBB, 0x53AB, 0x53AC
_EDITION, _ATOM, _HIDDEN, _ENABLED, _START = 0x45B9, 0xB6, 0x98, 0x4598, 0x91
_DISPLAY, _STRING = 0x80, 0x85


def _element_at(fh: BinaryIO, pos: int, end: int) -> tuple[int, int, int]:
    """``(id, body start, body end)`` of the element at *pos* in the file."""
    fh.seek(pos)
    head = fh.read(12)
    element, body, _ = read_vint(head, 0, keep_marker=True)
    size, body, unknown = read_vint(head, body, keep_marker=False)
    return element, pos + body, end if unknown else min(end, pos + body + size)


def _matroska_chapters(fh: BinaryIO) -> list[Chapter]:
    pos, end = 0, fh.seek(0, os.SEEK_END)
    while pos < end:
        element, body, stop = _element_at(fh, pos, end)
        if element == _SEGMENT:
            return _segment_chapters(fh, body, stop)
        pos = stop
    return []


def _segment_chapters(fh: BinaryIO, start: int, end: int) -> list[Chapter]:
    pos, elsewhere = start, None
    while pos < end:
        element, body, stop = _element_at(fh, pos, end)
        if element == _CHAPTERS:
            return _chapter_atoms(_read(fh, body, stop))
        if element == _SEEK_HEAD:
            elsewhere = _listed_position(_read(fh, body, stop)) or elsewhere
        if element == _CLUSTER:
            break  # The media begins; whatever follows is listed in the seek head.
        pos = stop
    if elsewhere is None or not start + elsewhere < end:
        return []
    element, body, stop = _element_at(fh, start + elsewhere, end)
    return _chapter_atoms(_read(fh, body, stop)) if element == _CHAPTERS else []


def _listed_position(data: bytes) -> int | None:
    for element, body, stop in iter_elements(data, 0, len(data)):
        if element == _SEEK:
            entry = {kind: read_uint(data, first, last) for kind, first, last in iter_elements(data, body, stop)}
            if entry.get(_SEEK_ID) == _CHAPTERS:
                return entry.get(_SEEK_POSITION)
    return None


def _chapter_atoms(data: bytes) -> list[Chapter]:
    """Chapters of the first edition; others are alternative cuts of the film."""
    for edition, start, end in iter_elements(data, 0, len(data)):
        if edition != _EDITION:
            continue
        chapters = []
        for kind, body, stop in iter_elements(data, start, end):
            if kind != _ATOM or len(chapters) >= MAX_CHAPTERS:
                continue
            values: dict[int, int] = {}
            title = ""
            for sub, first, last in iter_elements(data, body, stop):
                if sub in (_START, _HIDDEN, _ENABLED):
                    values[sub] = read_uint(data, first, last)
                elif sub == _DISPLAY and not title:
                    title = next((_title(data[a:b]) for key, a, b in iter_elements(data, first, last)
                                  if key == _STRING), "")
            if _START in values and not values.get(_HIDDEN) and values.get(_ENABLED, 1):
                chapters.append(Chapter(values[_START] // 1_000_000, title))
        return chapters
    return []
