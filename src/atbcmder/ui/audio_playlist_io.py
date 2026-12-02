"""M3U / M3U8 playlist import/export and drag-and-drop audio path collection helpers."""
from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from typing import Iterable, Optional
from urllib.parse import unquote, urlparse

from atbcmder.core.file_type_registry import is_audio_player_eligible
from atbcmder.utils.atomic_write import atomic_write_bytes

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PlaylistEntry:
    """Single entry in an M3U / M3U8 playlist."""

    path: str
    title: str = ""
    duration_sec: int = -1


def _decode_file_uri(raw: str) -> str:
    """Convert ``file://...`` URIs to local filesystem paths; return other strings unchanged."""
    if raw.lower().startswith("file://"):
        parsed = urlparse(raw)
        return unquote(parsed.path)
    return raw


def parse_m3u(filepath: str) -> list[PlaylistEntry]:
    """Parse an ``.m3u`` or ``.m3u8`` playlist, resolving relative paths against its directory."""
    if not filepath or not os.path.isfile(filepath):
        return []

    content: Optional[str] = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin1"):
        try:
            with open(filepath, "r", encoding=enc) as fh:
                content = fh.read()
            break
        except (UnicodeDecodeError, OSError):  # try next fallback encoding for M3U playlist
            continue

    if not content:
        return []

    base_dir = os.path.dirname(os.path.abspath(filepath))
    entries: list[PlaylistEntry] = []
    pending_title = ""
    pending_dur = -1

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line.upper().startswith("#EXTINF:"):
                payload = line[8:].strip()
                if "," in payload:
                    dur_part, title_part = payload.split(",", 1)
                    pending_title = title_part.strip()
                else:
                    dur_part = payload
                    pending_title = ""
                try:
                    pending_dur = int(float(dur_part.strip()))
                except ValueError:
                    pending_dur = -1
            continue

        resolved = _decode_file_uri(line)
        if not os.path.isabs(resolved):
            resolved = os.path.normpath(os.path.join(base_dir, resolved))
        else:
            resolved = os.path.normpath(resolved)

        entries.append(PlaylistEntry(path=resolved, title=pending_title, duration_sec=pending_dur))
        pending_title = ""
        pending_dur = -1

    return entries


def write_m3u8(
    filepath: str,
    entries: Iterable[PlaylistEntry],
    *,
    relative_to: Optional[str] = None,
) -> None:
    """Write *entries* atomically in Extended M3U8 format (``#EXTM3U`` + ``#EXTINF``)."""
    lines: list[str] = ["#EXTM3U"]
    base_dir = os.path.abspath(relative_to) if relative_to else None

    for entry in entries:
        if not entry.path:
            continue
        title = entry.title or os.path.splitext(os.path.basename(entry.path))[0]
        dur = int(entry.duration_sec) if entry.duration_sec is not None else -1
        lines.append(f"#EXTINF:{dur},{title}")
        out_path = entry.path
        if base_dir is not None:
            try:
                out_path = os.path.relpath(os.path.abspath(entry.path), base_dir)
            except ValueError:
                out_path = entry.path
        lines.append(out_path)

    payload = ("\n".join(lines) + "\n").encode("utf-8")
    os.makedirs(os.path.dirname(os.path.abspath(filepath)) or ".", exist_ok=True)
    atomic_write_bytes(filepath, payload)


def collect_audio_files_from_paths(paths: Iterable[str]) -> list[str]:
    """Expand dropped local files and folders into eligible audio file paths (deduplicated)."""
    collected: list[str] = []
    seen: set[str] = set()

    def _add(p: str) -> None:
        norm = os.path.abspath(p)
        if norm not in seen and is_audio_player_eligible(norm):
            seen.add(norm)
            collected.append(norm)

    for raw in paths:
        if not raw:
            continue
        if os.path.isfile(raw):
            _add(raw)
        elif os.path.isdir(raw):
            for root, dirs, files in os.walk(raw):
                dirs.sort(key=str.lower)
                files.sort(key=str.lower)
                for fname in files:
                    _add(os.path.join(root, fname))

    return collected
