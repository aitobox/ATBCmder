"""Probe content details of the file under the cursor for the panel footer.

:func:`probe_cursor_detail` reads metadata that the file list does not show
(image size, media duration, folder item count, ...) and returns raw typed
values. :func:`format_cursor_detail` turns them into localized text, so cached
results survive a language switch without touching the disk again.

Probing runs on a background thread. It only reads local regular files and
folders: no FIFOs or devices, no network mounts, and no cloud placeholders
whose content macOS would have to download first.
"""
from __future__ import annotations

import logging
import os
import stat
import sys
import zipfile
from dataclasses import dataclass
from enum import Enum

from ..utils.drive_utils import is_network_path
from .file_type_registry import (
    AUDIO_EXTENSIONS,
    EXTENSION_TO_PANEL,
    IMAGE_EXTENSIONS,
    KNOWN_BINARY_EXTENSIONS,
    SNIFF_SIZE,
    TEXT_EXTENSIONS,
    TEXT_FILENAMES,
    VIDEO_EXTENSIONS,
    ContentKind,
    sniff_bytes,
    sniff_file,
)
from .fs_entry import _format_size
from .i18n import safe_ntr, safe_tr, tr
from .video_header import read_video_info

logger = logging.getLogger(__name__)

MAX_DIR_SCAN = 1000
MAX_AUDIO_SIZE = 1024 ** 3
MAX_ZIP_SIZE = 512 * 1024 ** 2
MAX_TEXT_SIZE = 512 * 1024
# Counting GIF frames walks the whole file, so large animations skip it.
MAX_ANIMATION_SIZE = 32 * 1024 ** 2

ZIP_EXTENSIONS: frozenset[str] = frozenset({".zip", ".cbz", ".jar", ".apk", ".epub"})
# ``.ts`` is absent: it is TypeScript unless the content is an MPEG stream.
_VIDEO_EXTENSIONS: frozenset[str] = VIDEO_EXTENSIONS | {".ogv", ".3gp", ".mpg", ".mpeg"}
_ANIMATED_EXTENSIONS: frozenset[str] = frozenset({".gif", ".webp", ".png"})
# The first image in a camera RAW file is often a small embedded preview, so
# its header would report the wrong size.
_RAW_IMAGE_EXTENSIONS: frozenset[str] = frozenset({
    ".cr2", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2",
})

_EXIF_ORIENTATION = 0x0112
_EXIF_IFD = 0x8769
_EXIF_F_NUMBER = 0x829D
_EXIF_ISO = 0x8827

_SF_DATALESS = 0x40000000  # macOS st_flags: content is only in the cloud

_ENCODING_LABELS: dict[str, str] = {
    "utf-8": "UTF-8",
    "utf-8-sig": "UTF-8 BOM",
    "utf-16": "UTF-16",
    "utf-16-le": "UTF-16 LE",
    "utf-16-be": "UTF-16 BE",
    "utf-32": "UTF-32",
}


class DetailKind(str, Enum):
    """Which group of :class:`CursorDetailData` fields is meaningful."""

    NONE = "none"
    SYMLINK = "symlink"
    DIRECTORY = "directory"
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    ARCHIVE = "archive"
    TEXT = "text"


@dataclass(frozen=True)
class CursorDetailData:
    """Raw, locale-independent probe result. Zero or empty means unknown."""

    kind: DetailKind = DetailKind.NONE
    link_target: str = ""
    link_broken: bool = False
    item_count: int = 0  # direct folder entries, or files in an archive
    count_capped: bool = False
    access_denied: bool = False
    width: int = 0
    height: int = 0
    frame_count: int = 0
    f_number: float = 0.0
    iso: int = 0
    duration: float = 0.0  # seconds
    bitrate: int = 0  # bits per second
    sample_rate: int = 0  # Hz
    uncompressed_size: int = 0
    encoding: str = ""
    line_count: int = 0


NO_DETAIL = CursorDetailData()


# ---------------------------------------------------------------------------
# Probing
# ---------------------------------------------------------------------------

def is_probeable_path(path: str) -> bool:
    """Cheap check without disk access: False for virtual and remote URIs."""
    return bool(path) and os.path.basename(path) != ".." and not path.startswith(("vfs://", "search://"))


def probe_cursor_detail(path: str, *, is_dir: bool, is_link: bool, size: int) -> CursorDetailData:
    """Read the content details of *path*; :data:`NO_DETAIL` when there are none.

    Never raises: unreadable, damaged and unsupported files have no details.
    """
    if not is_probeable_path(path):
        return NO_DETAIL
    try:
        if is_link:
            return _probe_symlink(path)
        if is_network_path(path):
            return NO_DETAIL
        if is_dir:
            return _probe_directory(path)
        return _probe_file(path, size)
    except Exception as exc:  # damaged media can make any decoder fail in its own way
        logger.debug("Cursor detail probe failed for %s: %s", path, exc)
        return NO_DETAIL


def _probe_symlink(path: str) -> CursorDetailData:
    # The link itself sits in a listed folder; only its target may be remote.
    if is_network_path(os.path.dirname(path)):
        return NO_DETAIL
    target = os.readlink(path)
    resolved = os.path.join(os.path.dirname(path), target)
    # Do not stat a target on a network mount: a stale share would block.
    broken = not is_network_path(resolved) and not os.path.exists(path)
    return CursorDetailData(kind=DetailKind.SYMLINK, link_target=target, link_broken=broken)


def _needs_privacy_consent(path: str) -> bool:
    """True when listing *path* could raise a macOS privacy prompt.

    Resting the cursor on a folder is not a request to open it, so it must not
    make the system ask for access.
    """
    if sys.platform != "darwin":
        return False
    from ..platform.macos_sandbox import has_full_disk_access
    from ..utils.path_utils import real_home

    home = real_home()
    parent, name = os.path.split(os.path.normpath(path))
    guarded = (
        (parent == home and name in {"Desktop", "Documents", "Downloads"})
        or parent in {
            os.path.join(home, "Library", "Containers"),
            os.path.join(home, "Library", "Group Containers"),
            os.path.join(home, "Library", "Mobile Documents"),
            os.path.join(home, "Library", "CloudStorage"),
            "/Volumes",
        }
    )
    return guarded and not has_full_disk_access()


def _is_dataless(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_flags", 0) & _SF_DATALESS)


def _probe_directory(path: str) -> CursorDetailData:
    if _is_dataless(os.stat(path)) or _needs_privacy_consent(path):
        return NO_DETAIL
    count = 0
    try:
        with os.scandir(path) as entries:
            for _entry in entries:
                if count >= MAX_DIR_SCAN:
                    return CursorDetailData(kind=DetailKind.DIRECTORY, item_count=count, count_capped=True)
                count += 1
    except PermissionError:
        return CursorDetailData(kind=DetailKind.DIRECTORY, access_denied=True)
    return CursorDetailData(kind=DetailKind.DIRECTORY, item_count=count)


def _probe_file(path: str, size: int) -> CursorDetailData:
    st = os.stat(path)
    if not stat.S_ISREG(st.st_mode) or _is_dataless(st):
        return NO_DETAIL
    size = st.st_size if size < 0 else size
    if size == 0:
        return NO_DETAIL
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    if ext in IMAGE_EXTENSIONS:
        return _probe_image(path, ext, size)
    if ext in AUDIO_EXTENSIONS:
        return _probe_audio(path) if size <= MAX_AUDIO_SIZE else NO_DETAIL
    if ext in ZIP_EXTENSIONS:
        return _probe_zip(path) if size <= MAX_ZIP_SIZE else NO_DETAIL
    if ext in _VIDEO_EXTENSIONS or (ext == ".ts" and _is_mpeg_stream(path)):
        return _probe_video(path)
    is_text_name = ext in TEXT_EXTENSIONS or name in TEXT_FILENAMES
    if not is_text_name and (ext in EXTENSION_TO_PANEL or ext in KNOWN_BINARY_EXTENSIONS):
        return NO_DETAIL
    return _probe_text(path) if size <= MAX_TEXT_SIZE else NO_DETAIL


def _probe_image(path: str, ext: str, size: int) -> CursorDetailData:
    if ext in _RAW_IMAGE_EXTENSIONS:
        return NO_DETAIL
    if ext not in {".svg", ".svgz"}:
        try:
            return _probe_image_pillow(path, ext, size)
        except Exception as exc:  # Pillow lacks the codec (HEIC) or rejects the file; Qt may read it
            logger.debug("Pillow cannot read %s: %s", path, exc)
    return _probe_image_qt(path)


def _probe_image_pillow(path: str, ext: str, size: int) -> CursorDetailData:
    from PIL import Image

    with Image.open(path) as image:  # reads the header only
        width, height = image.size
        frames = 0
        if ext in _ANIMATED_EXTENSIONS and size <= MAX_ANIMATION_SIZE:
            frames = int(getattr(image, "n_frames", 1))
        f_number, iso = 0.0, 0
        try:
            exif = image.getexif()
            if exif.get(_EXIF_ORIENTATION) in (5, 6, 7, 8):
                width, height = height, width
            camera = exif.get_ifd(_EXIF_IFD)
            f_number = float(camera.get(_EXIF_F_NUMBER) or 0)
            raw_iso = camera.get(_EXIF_ISO) or 0
            iso = int(raw_iso[0] if isinstance(raw_iso, tuple) else raw_iso)
        except Exception as exc:  # damaged EXIF must not hide the image size
            logger.debug("Ignoring unreadable EXIF in %s: %s", path, exc)
    return CursorDetailData(
        kind=DetailKind.IMAGE, width=width, height=height,
        frame_count=frames if frames > 1 else 0,
        f_number=f_number if 0 < f_number < 1000 else 0.0, iso=max(0, iso),
    )


def _probe_image_qt(path: str) -> CursorDetailData:
    from PySide6.QtGui import QImageIOHandler, QImageReader

    reader = QImageReader(path)
    size = reader.size()
    if not size.isValid() or size.isEmpty():
        return NO_DETAIL
    width, height = size.width(), size.height()
    if reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90:
        width, height = height, width
    return CursorDetailData(kind=DetailKind.IMAGE, width=width, height=height)


def _probe_audio(path: str) -> CursorDetailData:
    import mutagen

    media = mutagen.File(path)  # type: ignore[attr-defined]
    info = getattr(media, "info", None)
    duration = float(getattr(info, "length", 0) or 0)
    if duration <= 0:
        return NO_DETAIL
    return CursorDetailData(
        kind=DetailKind.AUDIO, duration=duration,
        bitrate=int(getattr(info, "bitrate", 0) or 0),
        sample_rate=int(getattr(info, "sample_rate", 0) or 0),
    )


def _is_mpeg_stream(path: str) -> bool:
    sniff = sniff_file(path)
    return sniff is not None and sniff.kind is ContentKind.MPEG_TS


def _probe_video(path: str) -> CursorDetailData:
    info = read_video_info(path)
    if not info:
        return NO_DETAIL
    return CursorDetailData(
        kind=DetailKind.VIDEO, width=info.width, height=info.height, duration=info.duration)


def _probe_zip(path: str) -> CursorDetailData:
    with zipfile.ZipFile(path) as archive:  # reads the central directory only
        files = [info for info in archive.infolist() if not info.is_dir()]
    return CursorDetailData(
        kind=DetailKind.ARCHIVE, item_count=len(files),
        uncompressed_size=sum(info.file_size for info in files),
    )


def _probe_text(path: str) -> CursorDetailData:
    with open(path, "rb") as fh:
        head = fh.read(SNIFF_SIZE)
        sniff = sniff_bytes(head)
        if not sniff.is_text:
            return NO_DETAIL
        # The file may have grown since it was listed; keep the read bounded.
        data = head + fh.read(MAX_TEXT_SIZE)
    encoding = sniff.encoding or _detect_encoding(data)
    if encoding.startswith(("utf-16", "utf-32")):
        text = data.decode(encoding, errors="replace")
        lines = text.count("\n") + (not text.endswith("\n"))
    else:
        lines = data.count(b"\n") + (not data.endswith(b"\n"))
    return CursorDetailData(kind=DetailKind.TEXT, encoding=encoding, line_count=int(lines))


def _detect_encoding(data: bytes) -> str:
    try:
        data.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass
    import chardet

    guess = chardet.detect(data[:64 * 1024])
    return (guess.get("encoding") or "").lower()


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def format_duration(seconds: float) -> str:
    """Format *seconds* as ``MM:SS`` or ``H:MM:SS``."""
    minutes, secs = divmod(int(round(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _join(*parts: str) -> str:
    return " · ".join(part for part in parts if part)


def _format_symlink(data: CursorDetailData) -> tuple[str, str]:
    return f"→ {data.link_target}", tr("Broken link") if data.link_broken else ""


def _format_directory(data: CursorDetailData) -> tuple[str, str]:
    if data.access_denied:
        return tr("Permission denied"), ""
    if data.count_capped:
        return safe_tr("More than %d items", data.item_count), ""
    if data.item_count == 0:
        return tr("Empty folder"), ""
    return safe_ntr("%d item", "%d items", data.item_count), ""


def _format_visual(data: CursorDetailData) -> tuple[str, str]:
    dimensions = f"{data.width}×{data.height}" if data.width and data.height else ""
    primary = _join(dimensions, format_duration(data.duration) if data.duration else "")
    if data.frame_count:
        return primary, safe_ntr("%d frame", "%d frames", data.frame_count)
    aperture = f"f/{data.f_number:g}" if data.f_number else ""
    return primary, _join(aperture, f"ISO {data.iso}" if data.iso else "")


def _format_audio(data: CursorDetailData) -> tuple[str, str]:
    bitrate = f"{round(data.bitrate / 1000)} kbps" if data.bitrate else ""
    sample_rate = f"{data.sample_rate / 1000:g} kHz" if data.sample_rate else ""
    return format_duration(data.duration), _join(bitrate, sample_rate)


def _format_archive(data: CursorDetailData) -> tuple[str, str]:
    primary = safe_ntr("%d file", "%d files", data.item_count)
    return primary, safe_tr("%s uncompressed", _format_size(data.uncompressed_size))


def _format_text(data: CursorDetailData) -> tuple[str, str]:
    primary = safe_ntr("%d line", "%d lines", data.line_count)
    return primary, _ENCODING_LABELS.get(data.encoding, data.encoding.upper())


_FORMATTERS = {
    DetailKind.SYMLINK: _format_symlink,
    DetailKind.DIRECTORY: _format_directory,
    DetailKind.IMAGE: _format_visual,
    DetailKind.VIDEO: _format_visual,
    DetailKind.AUDIO: _format_audio,
    DetailKind.ARCHIVE: _format_archive,
    DetailKind.TEXT: _format_text,
}


def format_cursor_detail(data: CursorDetailData) -> tuple[str, str, bool]:
    """Return localized ``(primary, secondary, is_warning)`` text for *data*."""
    formatter = _FORMATTERS.get(data.kind)
    if formatter is None:
        return "", "", False
    primary, secondary = formatter(data)
    return primary, secondary, data.link_broken
