"""Media playback helper modules: subtitle parsing (SRT/VTT), directory playlists, and playback position history."""
from __future__ import annotations

import logging
import bisect
from dataclasses import dataclass
import hashlib
import json
import os
import re
from typing import Optional, Set

from .config import Config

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
            return int(h * 3600000 + m * 60000 + float(parts[2]) * 1000)
        elif len(parts) == 2:
            m = int(parts[0])
            return int(m * 60000 + float(parts[1]) * 1000)
    except (ValueError, IndexError):
        return None
    return None


def clean_subtitle_text(text: str) -> str:
    """Remove HTML/formatting tags and clean up whitespace."""
    # Remove HTML tags like <i>, </b>, <font color="...">
    cleaned = re.sub(r"<[^>]+>", "", text)
    # Remove SSA/ASS style override tags like {\an8}
    cleaned = re.sub(r"\{[^\}]+\}", "", cleaned)
    return cleaned.strip()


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
        """Parse subtitle file (.srt or .vtt) with multiple encoding fallback."""
        if not os.path.exists(filepath):
            return None
        ext = os.path.splitext(filepath)[1].lower()
        if ext not in {".srt", ".vtt"}:
            return None

        content = None
        for enc in ("utf-8", "utf-8-sig", "gb18030", "latin1", "cp1252"):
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
        else:
            items = cls.parse_srt(content)

        name = os.path.basename(filepath)
        return cls(items, name=name, filepath=filepath)

    @staticmethod
    def parse_srt(content: str) -> list[SubtitleItem]:
        """Parse SubRip (.srt) content."""
        items: list[SubtitleItem] = []
        blocks = re.split(r"\r?\n\r?\n+", content.strip())
        for block in blocks:
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            if not lines:
                continue
            # Look for line with '-->'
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
            # End time might have positioning info, take first token
            end_token = time_parts[1].strip().split()[0]
            end_ms = parse_timestamp_ms(end_token)
            if start_ms is None or end_ms is None or start_ms > end_ms:
                continue

            text_lines = lines[time_line_idx + 1:]
            text = clean_subtitle_text("\n".join(text_lines))
            if text:
                items.append(SubtitleItem(start_ms=start_ms, end_ms=end_ms, text=text))
        return items

    @staticmethod
    def parse_vtt(content: str) -> list[SubtitleItem]:
        """Parse WebVTT (.vtt) content."""
        items: list[SubtitleItem] = []
        # Strip header
        content = re.sub(r"^WEBVTT[^\n]*\n", "", content.strip())
        blocks = re.split(r"\r?\n\r?\n+", content.strip())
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
            end_token = time_parts[1].strip().split()[0]
            end_ms = parse_timestamp_ms(end_token)
            if start_ms is None or end_ms is None or start_ms > end_ms:
                continue

            text_lines = lines[time_line_idx + 1:]
            text = clean_subtitle_text("\n".join(text_lines))
            if text:
                items.append(SubtitleItem(start_ms=start_ms, end_ms=end_ms, text=text))
        return items


def find_subtitles_for_video(video_path: str) -> list[str]:
    """Find subtitle files in the same directory matching the video name or available in dir."""
    if not video_path or not os.path.exists(video_path):
        return []

    parent_dir = os.path.dirname(video_path)
    base_stem = os.path.splitext(os.path.basename(video_path))[0].lower()
    
    exact_matches: list[str] = []
    other_matches: list[str] = []

    try:
        for entry in os.scandir(parent_dir):
            if not entry.is_file():
                continue
            ext = os.path.splitext(entry.name)[1].lower()
            if ext in {".srt", ".vtt"}:
                stem = os.path.splitext(entry.name)[0].lower()
                full_path = os.path.abspath(entry.path)
                if stem == base_stem or stem.startswith(base_stem + ".") or stem.startswith(base_stem + "_") or stem.startswith(base_stem + "-"):
                    exact_matches.append(full_path)
                else:
                    other_matches.append(full_path)
    except OSError:
        pass

    exact_matches.sort()
    other_matches.sort()
    return exact_matches + other_matches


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

    def __init__(self, config_dir: Optional[str] = None) -> None:
        if config_dir is None:
            cfg = Config()
            config_dir = cfg.config_dir if hasattr(cfg, "config_dir") and cfg.config_dir else os.path.expanduser("~/.atbcmder")
        self.history_file = os.path.join(config_dir, "video_history.json")
        self._history: dict[str, dict] = {}
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, "r", encoding="utf-8") as f:
                    self._history = json.load(f)
            except Exception:
                self._history = {}

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.history_file), exist_ok=True)
            with open(self.history_file, "w", encoding="utf-8") as f:
                json.dump(self._history, f, indent=2, ensure_ascii=False)
        except Exception:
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
