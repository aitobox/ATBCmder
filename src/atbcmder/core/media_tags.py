"""Title, artist, cover art and stream facts of media files, read with mutagen."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger(__name__)

try:
    import mutagen
    MUTAGEN_AVAILABLE = True
except ImportError:
    MUTAGEN_AVAILABLE = False


@dataclass(frozen=True)
class MediaTags:
    """Tag values; empty strings and zeros mean unknown."""

    title: str = ""
    artist: str = ""
    album: str = ""
    year: str = ""
    genre: str = ""
    duration: float = 0.0  # seconds
    bitrate: int = 0  # bits per second
    sample_rate: int = 0  # Hz
    channels: int = 0
    cover: bytes = b""

    def album_line(self) -> str:
        """Album, year and genre on one line."""
        parts = [self.album, f"({self.year[:4]})" if self.year else "", f"• {self.genre}" if self.genre else ""]
        return " ".join(part for part in parts if part)

    def technical_parts(self) -> list[str]:
        """Bit rate, sample rate and channel layout, as far as known."""
        parts: list[str] = []
        if self.bitrate > 0:
            parts.append(f"{self.bitrate // 1000} kbps")
        if self.sample_rate > 0:
            parts.append(f"{self.sample_rate / 1000:.1f} kHz")
        if self.channels > 0:
            parts.append({1: "Mono", 2: "Stereo"}.get(self.channels, f"{self.channels} ch"))
        return parts


def _text(tags: Any, *keys: str) -> str:
    for key in keys:
        value = tags.get(key)
        if value:
            return str(value[0] if isinstance(value, (list, tuple)) else value).strip()
    return ""


def _cover(media: Any) -> bytes:
    for key, tag in (getattr(media, "tags", None) or {}).items():
        if key.startswith("APIC:"):
            return bytes(tag.data)
        if key == "covr" and tag:
            return bytes(tag[0] if isinstance(tag, (list, tuple)) else tag)
    pictures = getattr(media, "pictures", None)
    return bytes(pictures[0].data) if pictures else b""


def read_media_tags(filepath: str) -> MediaTags:
    """Read the tags of *filepath*; an empty result for unreadable or untagged files."""
    if not MUTAGEN_AVAILABLE:
        return MediaTags()
    try:
        media = mutagen.File(filepath)
        if media is None:
            return MediaTags()
        info = getattr(media, "info", None)
        return MediaTags(
            title=_text(media, "TIT2", "title", "©nam"),
            artist=_text(media, "TPE1", "artist", "©ART"),
            album=_text(media, "TALB", "album", "©alb"),
            year=_text(media, "TDRC", "TYER", "date", "©day"),
            genre=_text(media, "TCON", "genre", "©gen"),
            duration=float(getattr(info, "length", 0) or 0),
            bitrate=int(getattr(info, "bitrate", 0) or 0),
            sample_rate=int(getattr(info, "sample_rate", 0) or 0),
            channels=int(getattr(info, "channels", 0) or 0),
            cover=_cover(media),
        )
    except Exception as exc:  # mutagen raises many types for damaged files; tags are optional.
        logger.debug("Could not read media tags of %s: %s", os.path.basename(filepath), exc)
        return MediaTags()


def file_format_name(filepath: str) -> Optional[str]:
    """``MP3`` for ``song.mp3``."""
    return os.path.splitext(filepath)[1].lstrip(".").upper() or None
