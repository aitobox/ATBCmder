"""Media playback helper modules: subtitle parsing (SRT/VTT), directory playlists, and playback position history."""
from __future__ import annotations

import bisect
from dataclasses import dataclass
import hashlib
import json
import logging
import os
import re
import stat
from typing import Optional, Set

from atbcmder.utils.atomic_write import atomic_write_bytes

from .config import resolve_config_directory

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SubtitleItem:
    """Represents a single subtitle cue with millisecond timestamps and text."""
    start_ms: int
    end_ms: int
    text: str


def parse_timestamp_ms(time_str: str) -> Optional[int]:
    """Parse timestamp string (HH:MM:SS,mmm or HH:MM:SS.mmm or MM:SS.mmm) into milliseconds."""
    time_str = time_str.strip().replace(",", ".")
    parts = time_str.split(":")
    try:
        if len(parts) == 3:
            h = int(parts[0])
            m = int(parts[1])
            return int(round(h * 3600000 + m * 60000 + float(parts[2]) * 1000))
        elif len(parts) == 2:
            m = int(parts[0])
            return int(round(m * 60000 + float(parts[1]) * 1000))
    except (ValueError, IndexError, OverflowError):
        return None
    return None


def parse_ass_timestamp_ms(time_str: str) -> Optional[int]:
    """Parse an ASS/SSA timestamp (``H:MM:SS.cc`` or ``H:MM:SS.mmm``) into milliseconds."""
    cleaned = time_str.strip().replace(",", ".")
    parts = cleaned.split(":")
    if len(parts) != 3:
        return None
    try:
        hours = int(parts[0])
        minutes = int(parts[1])
        sec_str = parts[2]
        if "." in sec_str:
            whole_s, frac = sec_str.split(".", 1)
            seconds = int(whole_s)
            frac_digits = re.sub(r"\D", "", frac)
            if len(frac_digits) == 2:
                ms = int(frac_digits) * 10
            elif len(frac_digits) == 1:
                ms = int(frac_digits) * 100
            elif len(frac_digits) >= 3:
                ms = int(frac_digits[:3])
            else:
                ms = 0
            return hours * 3600000 + minutes * 60000 + seconds * 1000 + ms
        return int(round(hours * 3600000 + minutes * 60000 + float(sec_str) * 1000))
    except (ValueError, IndexError, OverflowError):
        return None


_ASS_DRAWING_RE = re.compile(r"\{[^}]*\\p([1-9]\d*)[^}]*\}")


def clean_subtitle_text(text: str) -> str:
    """Remove HTML/formatting tags, decode ASS line breaks, and clean up whitespace."""
    # Convert ASS/SSA explicit line breaks & hard spaces before stripping tags
    cleaned = text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
    # Remove HTML tags like <i>, </b>, <font color="...">
    cleaned = re.sub(r"<[^>]+>", "", cleaned)
    # Remove SSA/ASS style override tags like {\an8} or {\pos(100,200)}
    cleaned = re.sub(r"\{[^}]*\}", "", cleaned)
    lines = [line.strip() for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line).strip()


class SubtitleTrack:
    """A collection of sorted subtitle cues with fast binary-search lookup."""

    def __init__(self, items: list[SubtitleItem], name: str = "", filepath: str = "") -> None:
        self.items: list[SubtitleItem] = sorted(items, key=lambda x: x.start_ms)
        self.name: str = name
        self.filepath: str = filepath
        self._starts: list[int] = [item.start_ms for item in self.items]

    def __len__(self) -> int:
        return len(self.items)

    def get_text_at(self, pos_ms: int) -> Optional[str]:
        """Find subtitle text for the given timestamp in milliseconds."""
        if not self.items:
            return None
        # Binary search for the rightmost start_ms <= pos_ms
        idx = bisect.bisect_right(self._starts, pos_ms) - 1
        if idx < 0:
            return None
        item = self.items[idx]
        if item.start_ms <= pos_ms <= item.end_ms:
            return item.text
        # In case cues overlap slightly, inspect backward a couple items
        for back_idx in range(idx - 1, max(-1, idx - 4), -1):
            cand = self.items[back_idx]
            if cand.start_ms <= pos_ms <= cand.end_ms:
                return cand.text
        return None

    @classmethod
    def from_file(cls, filepath: str) -> Optional[SubtitleTrack]:
        """Parse subtitle file (.srt, .vtt, .ass, or .ssa) with encoding fallback."""
        try:
            st = os.stat(filepath)
        except OSError:
            return None
        if not stat.S_ISREG(st.st_mode):
            return None
        ext = os.path.splitext(filepath)[1].lower()
        if ext not in {".srt", ".vtt", ".ass", ".ssa"}:
            return None

        content = None
        for enc in ("utf-8-sig", "utf-8", "utf-16", "gb18030", "latin1", "cp1252"):
            try:
                with open(filepath, "r", encoding=enc) as f:
                    content = f.read()
                break
            except (UnicodeDecodeError, OSError):
                continue

        if not content:
            return None

        if ext == ".vtt":
            items = cls.parse_vtt(content)
        elif ext in {".ass", ".ssa"}:
            items = cls.parse_ass(content)
        else:
            items = cls.parse_srt(content)

        name = os.path.basename(filepath)
        return cls(items, name=name, filepath=filepath)

    @staticmethod
    def _parse_cue_blocks(blocks: list[str]) -> list[SubtitleItem]:
        """Parse SRT/VTT cue blocks, skipping malformed timestamp lines."""
        items: list[SubtitleItem] = []
        for block in blocks:
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            if not lines:
                continue
            time_line_idx = -1
            for i, line in enumerate(lines):
                if "-->" in line:
                    time_line_idx = i
                    break
            if time_line_idx == -1:
                continue

            time_parts = lines[time_line_idx].split("-->")
            if len(time_parts) != 2:
                continue

            start_ms = parse_timestamp_ms(time_parts[0])
            # End time might have positioning info, take first token.
            parts_after = time_parts[1].strip().split()
            if not parts_after:
                continue
            end_ms = parse_timestamp_ms(parts_after[0])
            if start_ms is None or end_ms is None or start_ms > end_ms:
                continue

            text_lines = lines[time_line_idx + 1:]
            text = clean_subtitle_text("\n".join(text_lines))
            if text:
                items.append(SubtitleItem(start_ms=start_ms, end_ms=end_ms, text=text))
        return items

    @classmethod
    def parse_srt(cls, content: str) -> list[SubtitleItem]:
        """Parse SubRip (.srt) content."""
        blocks = re.split(r"\r?\n\r?\n+", content.strip())
        return cls._parse_cue_blocks(blocks)

    @classmethod
    def parse_vtt(cls, content: str) -> list[SubtitleItem]:
        """Parse WebVTT (.vtt) content."""
        # Strip header
        stripped = re.sub(r"^WEBVTT[^\n]*\n", "", content.strip())
        blocks = re.split(r"\r?\n\r?\n+", stripped.strip())
        return cls._parse_cue_blocks(blocks)

    @classmethod
    def parse_ass(cls, content: str) -> list[SubtitleItem]:
        """Parse SubStation Alpha (.ass / .ssa) ``[Events]`` ``Dialogue:`` lines."""
        items: list[SubtitleItem] = []
        in_events = False
        has_events_header = "[events]" in content.lower()
        start_idx = 1
        end_idx = 2
        text_idx = 9
        col_count = 10

        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line or line.startswith(";"):
                continue
            if line.startswith("[") and line.endswith("]"):
                in_events = line.lower() == "[events]"
                continue
            if has_events_header and not in_events:
                continue

            lower = line.lower()
            if lower.startswith("format:"):
                cols = [c.strip().lower() for c in line.split(":", 1)[1].split(",")]
                col_count = len(cols)
                if "start" in cols:
                    start_idx = cols.index("start")
                if "end" in cols:
                    end_idx = cols.index("end")
                if "text" in cols:
                    text_idx = cols.index("text")
                continue

            if not lower.startswith("dialogue:"):
                continue

            payload = line.split(":", 1)[1].lstrip()
            parts = payload.split(",", max(col_count - 1, text_idx))
            if len(parts) <= max(start_idx, end_idx, text_idx):
                continue

            start_ms = parse_ass_timestamp_ms(parts[start_idx])
            end_ms = parse_ass_timestamp_ms(parts[end_idx])
            if start_ms is None or end_ms is None or start_ms > end_ms:
                continue

            raw_text = parts[text_idx]
            if _ASS_DRAWING_RE.search(raw_text):
                continue
            cleaned = clean_subtitle_text(raw_text)
            if cleaned:
                items.append(SubtitleItem(start_ms=start_ms, end_ms=end_ms, text=cleaned))

        return items


SUBTITLE_EXTENSIONS: frozenset[str] = frozenset({".srt", ".vtt", ".ass", ".ssa"})


def find_subtitles_for_video(video_path: str) -> list[str]:
    """Find subtitle files next to the video whose name starts with the video's stem.

    ``movie.srt``, ``movie.en.srt``, ``movie.ass`` and ``movie_zh.vtt`` match ``movie.mp4``;
    subtitles of other videos in the same folder are never auto-loaded (they
    remain available through "Load External Subtitle...").
    """
    if not video_path or not os.path.exists(video_path):
        return []

    parent_dir = os.path.dirname(video_path)
    base_stem = os.path.splitext(os.path.basename(video_path))[0].lower()
    
    exact_matches: list[str] = []

    try:
        for entry in os.scandir(parent_dir):
            if not entry.is_file():
                continue
            ext = os.path.splitext(entry.name)[1].lower()
            if ext in SUBTITLE_EXTENSIONS:
                stem = os.path.splitext(entry.name)[0].lower()
                full_path = os.path.abspath(entry.path)
                if stem == base_stem or stem.startswith(base_stem + ".") or stem.startswith(base_stem + "_") or stem.startswith(base_stem + "-"):
                    exact_matches.append(full_path)
    except OSError:
        pass

    exact_matches.sort()
    return exact_matches


def find_sibling_videos(video_path: str, supported_extensions: Set[str]) -> tuple[list[str], int]:
    """Find all supported video files in the same directory, sorted naturally."""
    if not video_path:
        return [], -1
    parent_dir = os.path.dirname(os.path.abspath(video_path))
    video_abs = os.path.abspath(video_path)

    videos: list[str] = []
    try:
        for entry in os.scandir(parent_dir):
            if not entry.is_file():
                continue
            ext = os.path.splitext(entry.name)[1].lower()
            if ext in supported_extensions:
                videos.append(os.path.abspath(entry.path))
    except OSError:
        return [video_abs], 0

    # Natural-like case-insensitive sort
    videos.sort(key=lambda s: s.lower())

    curr_idx = -1
    for i, p in enumerate(videos):
        if os.path.abspath(p) == video_abs:
            curr_idx = i
            break

    if curr_idx == -1 and os.path.exists(video_abs):
        videos.append(video_abs)
        curr_idx = len(videos) - 1

    return videos, curr_idx


class PlaybackHistoryManager:
    """Manages playback resume timestamps for previously played videos."""

    def __init__(self, config_dir: Optional[str | os.PathLike[str]] = None) -> None:
        if not config_dir:
            resolved_dir = str(resolve_config_directory())
        else:
            resolved_dir = os.fspath(config_dir)
        self.history_file = os.path.join(resolved_dir, "video_history.json")
        self._history: dict[str, dict] = {}
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._history = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                self._history = {}

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.history_file) or ".", exist_ok=True)
            payload = json.dumps(self._history, indent=2, ensure_ascii=False)
            atomic_write_bytes(self.history_file, payload.encode("utf-8"))
        except OSError:
            logger.debug("Could not save media history to %s", self.history_file, exc_info=True)

    def _key_for_file(self, filepath: str) -> str:
        norm_path = os.path.abspath(filepath)
        return hashlib.sha256(norm_path.encode("utf-8")).hexdigest()

    def get_position(self, filepath: str) -> Optional[int]:
        """Get saved position in milliseconds if eligible for resume (within 3% to 95% of duration)."""
        self._ensure_loaded()
        key = self._key_for_file(filepath)
        record = self._history.get(key)
        if not record:
            return None
        pos = record.get("pos_ms", 0)
        duration = record.get("duration_ms", 0)
        # Only resume if duration > 30s and pos between 3s and 95% of total
        if duration > 30000:
            if 3000 < pos < int(duration * 0.95):
                return pos
        elif pos > 3000:
            return pos
        return None

    def save_position(self, filepath: str, pos_ms: int, duration_ms: int) -> None:
        """Save current playback position in milliseconds."""
        self._ensure_loaded()
        key = self._key_for_file(filepath)
        self._history[key] = {
            "path": os.path.abspath(filepath),
            "pos_ms": pos_ms,
            "duration_ms": duration_ms,
            "mtime": int(os.path.getmtime(filepath)) if os.path.exists(filepath) else 0,
        }
        # Keep history to max 200 items
        if len(self._history) > 200:
            # Remove oldest entries
            keys_to_remove = list(self._history.keys())[:-200]
            for k in keys_to_remove:
                self._history.pop(k, None)
        self._save()

    def clear(self) -> None:
        """Clear all playback history."""
        self._history.clear()
        self._save()
