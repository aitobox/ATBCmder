"""Read video size and duration from container headers without a decoder.

Supports ISO BMFF (MP4/MOV/M4V/3GP), Matroska/WebM and AVI in pure Python.
``ffprobe`` is used for other containers, and only when it is installed.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import struct
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import BinaryIO

logger = logging.getLogger(__name__)

EBML_READ_CAP = 512 * 1024
FFPROBE_TIMEOUT = 0.8  # seconds
_MAX_BOXES = 4096  # per level; stops a damaged file from being walked forever
_MAX_AVI_HEADER = 256 * 1024

_BMFF_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".m4v", ".mov", ".3gp"})
_EBML_EXTENSIONS: frozenset[str] = frozenset({".mkv", ".webm"})


@dataclass(frozen=True)
class VideoInfo:
    """Display size in pixels and duration in seconds; zero means unknown."""

    width: int = 0
    height: int = 0
    duration: float = 0.0
    codec: str = field(default="", compare=False)  # display name, empty when unknown

    def __bool__(self) -> bool:
        return bool((self.width and self.height) or self.duration)


_CODEC_NAMES: dict[str, str] = {
    "avc1": "H.264", "avc3": "H.264", "h264": "H.264", "x264": "H.264", "v_mpeg4/iso/avc": "H.264",
    "hvc1": "HEVC", "hev1": "HEVC", "hevc": "HEVC", "dvh1": "HEVC", "v_mpegh/iso/hevc": "HEVC",
    "av01": "AV1", "av1": "AV1", "v_av1": "AV1",
    "vp08": "VP8", "vp8": "VP8", "v_vp8": "VP8", "vp09": "VP9", "vp9": "VP9", "v_vp9": "VP9",
    "mp4v": "MPEG-4", "mpeg4": "MPEG-4", "xvid": "MPEG-4", "divx": "MPEG-4", "dx50": "MPEG-4",
    "v_mpeg4/iso/asp": "MPEG-4", "mpeg2video": "MPEG-2", "v_mpeg2": "MPEG-2",
    "mjpg": "Motion JPEG", "jpeg": "Motion JPEG", "mjpeg": "Motion JPEG",
    "apch": "ProRes", "apcn": "ProRes", "apcs": "ProRes", "apco": "ProRes", "ap4h": "ProRes", "prores": "ProRes",
    "wmv3": "WMV", "wmv2": "WMV", "wmv1": "WMV", "vc1": "VC-1", "flv1": "Sorenson Spark",
}


def _codec_name(raw: bytes | str) -> str:
    """Display name for a FourCC, Matroska codec id or ffprobe codec name."""
    text = raw.decode("latin-1") if isinstance(raw, bytes) else raw
    text = text.strip("\0 ")
    return _CODEC_NAMES.get(text.lower(), text if text.isprintable() else "")


def read_video_info(path: str) -> VideoInfo:
    """Return size and duration of the video at *path*, empty when unknown."""
    ext = os.path.splitext(path)[1].lower()
    info = VideoInfo()
    try:
        with open(path, "rb") as fh:
            if ext in _BMFF_EXTENSIONS:
                info = parse_bmff(fh)
            elif ext in _EBML_EXTENSIONS:
                info = parse_ebml(fh.read(EBML_READ_CAP))
            elif ext == ".avi":
                info = parse_avi(fh)
    except (OSError, struct.error, ValueError, IndexError, OverflowError) as exc:
        logger.debug("Unreadable video header in %s: %s", path, exc)
    return info or _run_ffprobe(path)


# ---------------------------------------------------------------------------
# ISO BMFF
# ---------------------------------------------------------------------------

def iter_boxes(fh: BinaryIO, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    """Yield ``(type, body start, body end)`` for the boxes in ``[start, end)``."""
    pos = start
    for _ in range(_MAX_BOXES):
        if pos + 8 > end:
            return
        fh.seek(pos)
        size, kind = struct.unpack(">I4s", fh.read(8))
        header = 8
        if size == 1:
            size = struct.unpack(">Q", fh.read(8))[0]
            header = 16
        elif size == 0:  # box runs to the end of its container
            size = end - pos
        if size < header:
            return
        yield kind, pos + header, min(pos + size, end)
        pos += size


def _read_mvhd(fh: BinaryIO, start: int) -> float:
    fh.seek(start)
    data = fh.read(32)
    if data[0] == 1:
        timescale, duration = struct.unpack_from(">IQ", data, 20)
        unknown = 0xFFFFFFFFFFFFFFFF
    else:
        timescale, duration = struct.unpack_from(">II", data, 12)
        unknown = 0xFFFFFFFF
    return duration / timescale if timescale and duration != unknown else 0.0


def _read_tkhd(fh: BinaryIO, start: int) -> tuple[int, int]:
    fh.seek(start)
    data = fh.read(96)
    matrix = 52 if data[0] == 1 else 40
    a, b, _u, c, d = struct.unpack_from(">5i", data, matrix)
    width, height = (v >> 16 for v in struct.unpack_from(">II", data, matrix + 36))
    if a == 0 and d == 0 and b and c:  # rotated by 90 or 270 degrees
        width, height = height, width
    return width, height


def _read_sample_codec(fh: BinaryIO, start: int, end: int) -> str:
    """Name the codec of the first sample description below an ``mdia`` box."""
    for path in (b"minf", b"stbl", b"stsd"):
        found = next(((body, stop) for kind, body, stop in iter_boxes(fh, start, end) if kind == path), None)
        if found is None:
            return ""
        start, end = found
    fh.seek(start + 12)  # version, flags, entry count and the entry's size
    return _codec_name(fh.read(4)) if start + 16 <= end else ""


def _read_track(fh: BinaryIO, start: int, end: int) -> tuple[int, int, str] | None:
    """Return the display size and codec of a video track, ``None`` for other tracks."""
    width = height = 0
    is_video = False
    codec = ""
    for kind, body, body_end in iter_boxes(fh, start, end):
        if kind == b"tkhd":
            width, height = _read_tkhd(fh, body)
        elif kind == b"mdia":
            for sub, sub_body, _sub_end in iter_boxes(fh, body, body_end):
                if sub == b"hdlr":
                    fh.seek(sub_body + 8)
                    is_video = fh.read(4) == b"vide"
                    break
            if is_video:
                codec = _read_sample_codec(fh, body, body_end)
    return (width, height, codec) if is_video else None


def parse_bmff(fh: BinaryIO) -> VideoInfo:
    """Parse MP4/MOV headers; media data is skipped by seeking."""
    file_end = fh.seek(0, os.SEEK_END)
    for kind, body, end in iter_boxes(fh, 0, file_end):
        if kind != b"moov":
            continue
        width = height = 0
        duration = 0.0
        codec = ""
        for sub, sub_body, sub_end in iter_boxes(fh, body, end):
            if sub == b"mvhd":
                duration = _read_mvhd(fh, sub_body)
            elif sub == b"trak" and not width:
                width, height, codec = _read_track(fh, sub_body, sub_end) or (0, 0, "")
        return VideoInfo(width, height, duration, codec)
    return VideoInfo()


# ---------------------------------------------------------------------------
# Matroska / WebM
# ---------------------------------------------------------------------------

_SEGMENT = 0x18538067
_INFO = 0x1549A966
_TIMECODE_SCALE = 0x2AD7B1
_DURATION = 0x4489
_TRACKS = 0x1654AE6B
_TRACK_ENTRY = 0xAE
_TRACK_TYPE = 0x83
_CODEC_ID = 0x86
_VIDEO = 0xE0
_PIXEL_WIDTH = 0xB0
_PIXEL_HEIGHT = 0xBA


def read_vint(data: bytes, pos: int, *, keep_marker: bool) -> tuple[int, int, bool]:
    """Decode a VINT; return ``(value, next position, all value bits set)``."""
    first = data[pos]
    length = 9 - first.bit_length()
    if length > 8 or pos + length > len(data):
        raise ValueError("invalid EBML integer")
    raw = int.from_bytes(data[pos:pos + length], "big")
    mask = (1 << (7 * length)) - 1
    value = raw & mask
    return (raw if keep_marker else value), pos + length, value == mask


def iter_elements(data: bytes, start: int, end: int) -> Iterator[tuple[int, int, int]]:
    """Yield ``(id, body start, body end)``, clipped to the bytes that were read."""
    pos = start
    while pos < end:
        try:
            element_id, pos, _ = read_vint(data, pos, keep_marker=True)
            size, pos, unknown = read_vint(data, pos, keep_marker=False)
        except (ValueError, IndexError):
            return  # the read cap cut the element header off
        body_end = end if unknown else min(pos + size, end)
        yield element_id, pos, body_end
        pos = end if unknown else pos + size


def read_uint(data: bytes, start: int, end: int) -> int:
    return int.from_bytes(data[start:end], "big")


def _float(data: bytes, start: int, end: int) -> float:
    formats = {4: ">f", 8: ">d"}
    fmt = formats.get(end - start)
    return struct.unpack(fmt, data[start:end])[0] if fmt else 0.0


def _read_track_entry(data: bytes, start: int, end: int) -> tuple[int, int, str]:
    track_type = width = height = 0
    codec = ""
    for element, body, body_end in iter_elements(data, start, end):
        if element == _TRACK_TYPE:
            track_type = read_uint(data, body, body_end)
        elif element == _CODEC_ID:
            codec = _codec_name(data[body:body_end])
        elif element == _VIDEO:
            for sub, sub_body, sub_end in iter_elements(data, body, body_end):
                if sub == _PIXEL_WIDTH:
                    width = read_uint(data, sub_body, sub_end)
                elif sub == _PIXEL_HEIGHT:
                    height = read_uint(data, sub_body, sub_end)
    return (width, height, codec) if track_type == 1 else (0, 0, "")


def parse_ebml(data: bytes) -> VideoInfo:
    """Parse the leading bytes of a Matroska or WebM file."""
    width = height = 0
    codec = ""
    ticks = 0.0
    scale = 1_000_000  # nanoseconds per tick
    for top, seg_start, seg_end in iter_elements(data, 0, len(data)):
        if top != _SEGMENT:
            continue
        for element, body, body_end in iter_elements(data, seg_start, seg_end):
            if element == _INFO:
                for sub, sub_body, sub_end in iter_elements(data, body, body_end):
                    if sub == _TIMECODE_SCALE:
                        scale = read_uint(data, sub_body, sub_end) or scale
                    elif sub == _DURATION:
                        ticks = _float(data, sub_body, sub_end)
            elif element == _TRACKS:
                for sub, sub_body, sub_end in iter_elements(data, body, body_end):
                    if sub == _TRACK_ENTRY and not width:
                        width, height, codec = _read_track_entry(data, sub_body, sub_end)
        break
    duration = ticks * scale / 1e9
    return VideoInfo(width, height, duration if 0 < duration < 1e9 else 0.0, codec)


# ---------------------------------------------------------------------------
# AVI
# ---------------------------------------------------------------------------

def parse_avi(fh: BinaryIO) -> VideoInfo:
    """Parse the RIFF ``hdrl/avih`` main header."""
    head = fh.read(24)
    if head[:4] != b"RIFF" or head[8:12] != b"AVI " or head[12:16] != b"LIST" or head[20:24] != b"hdrl":
        return VideoInfo()
    header = fh.read(min(struct.unpack_from("<I", head, 16)[0], _MAX_AVI_HEADER))
    if header[:4] != b"avih":
        return VideoInfo()
    frame_us = struct.unpack_from("<I", header, 8)[0]
    frames = struct.unpack_from("<I", header, 8 + 16)[0]
    width, height = struct.unpack_from("<II", header, 8 + 32)
    # avih counts only the first RIFF chunk of files over 1 GB; the OpenDML
    # header holds the total.
    odml = header.find(b"dmlh")
    if odml >= 0 and odml + 12 <= len(header):
        frames = max(frames, struct.unpack_from("<I", header, odml + 8)[0])
    stream = header.find(b"vids")
    codec = _codec_name(header[stream + 4:stream + 8]) if stream >= 0 else ""
    return VideoInfo(width, height, frames * frame_us / 1e6, codec)


# ---------------------------------------------------------------------------
# ffprobe fallback
# ---------------------------------------------------------------------------

def _run_ffprobe(path: str) -> VideoInfo:
    executable = shutil.which("ffprobe")
    if not executable:
        return VideoInfo()
    command = [
        executable, "-v", "error",
        # A playlist disguised as a video must not make ffprobe open URLs.
        "-protocol_whitelist", "file",
        "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height:stream_side_data=rotation:format=duration",
        "-of", "json", path,
    ]
    try:
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, timeout=FFPROBE_TIMEOUT, check=False)
        return _parse_ffprobe(json.loads(result.stdout or b"{}"))
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError) as exc:
        logger.debug("ffprobe failed for %s: %s", path, exc)
        return VideoInfo()


def _parse_ffprobe(report: dict) -> VideoInfo:
    stream = (report.get("streams") or [{}])[0]
    width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
    for side_data in stream.get("side_data_list") or []:
        if int(side_data.get("rotation") or 0) % 180:
            width, height = height, width
            break
    try:
        duration = float((report.get("format") or {}).get("duration") or 0)
    except ValueError:  # ffprobe prints "N/A" for streams without an end
        duration = 0.0
    return VideoInfo(width, height, duration, _codec_name(str(stream.get("codec_name") or "")))
