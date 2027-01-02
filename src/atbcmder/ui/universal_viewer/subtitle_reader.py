"""Subtitle files (SubRip, WebVTT, SubStation Alpha) as a list of timed lines. Qt-free."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Callable, Optional

_TIMING_RE = re.compile(
    r"^[ \t]*((?:\d+:)?\d{1,2}:\d{1,2}[.,]\d{1,3})[ \t]*-->[ \t]*((?:\d+:)?\d{1,2}:\d{1,2}[.,]\d{1,3})[^\n]*$",
    re.MULTILINE)
#: Formatting of SubRip and WebVTT; other text in angle brackets is kept.
_TAG_RE = re.compile(r"</?(?:b|i|u|s|font|c|v|lang|ruby|rt)(?:[ \t.][^<>]*)?>|<\d[\d:.]*>", re.IGNORECASE)
_VOICE_RE = re.compile(r"<v(?:\.[^\s>]*)?[ \t]+([^<>]+)>", re.IGNORECASE)
_OVERRIDE_RE = re.compile(r"\{[^{}]*\}")
_POSITION_RE = re.compile(r"\{\\[^{}]*\}")
_DRAWING_RE = re.compile(r"\\p[1-9]")


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    #: The speaker, or the style when the format has no speakers.
    speaker: str
    text: str
    #: *text* without formatting.
    plain: str


def parse_time(value: str) -> float:
    """``01:02:03,450`` -> ``3723.45``."""
    clock, _, fraction = value.strip().replace(",", ".").partition(".")
    seconds = 0
    for part in clock.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds + (int(fraction) / 10 ** len(fraction) if fraction else 0.0)


def format_time(seconds: float) -> str:
    """``3723.45`` -> ``01:02:03.450``."""
    milliseconds = round(abs(seconds) * 1000)
    minutes, rest = divmod(milliseconds, 60_000)
    sign = "-" if seconds < 0 and milliseconds else ""
    return f"{sign}{minutes // 60:02d}:{minutes % 60:02d}:{rest // 1000:02d}.{rest % 1000:03d}"


def _without_next_number(block: str, number: int) -> str:
    """*block* without its last line when that is the number of the next cue."""
    lines = block.rstrip().split("\n")
    last = lines[-1].strip()
    if last == str(number) or last.isdecimal() and (len(lines) == 1 or not lines[-2].strip()):
        lines.pop()
    return "\n".join(lines)


def _read_blocks(text: str, check: Callable[[], None]) -> list[Cue]:
    """SubRip and WebVTT: a timing line, then text up to a blank line."""
    cues = []
    timings = list(_TIMING_RE.finditer(text))
    is_vtt = text.startswith("WEBVTT")
    for number, timing in enumerate(timings):
        if number % 1024 == 0:
            check()
        following = timings[number + 1].start() if number + 1 < len(timings) else len(text)
        block = text[timing.end() + 1:following]
        if is_vtt:
            block = block.partition("\n\n")[0]  # notes may follow
        elif number + 1 < len(timings):
            block = _without_next_number(block, number + 2)
        content = block.strip("\n").rstrip()
        voice = _VOICE_RE.search(content)
        plain = _POSITION_RE.sub("", _TAG_RE.sub("", content)).strip()
        cues.append(Cue(
            parse_time(timing[1]), parse_time(timing[2]), html.unescape(voice[1]).strip() if voice else "",
            content, html.unescape(plain) if is_vtt else plain))
    return cues


def _plain_event(text: str) -> str:
    if any(_DRAWING_RE.search(tags) for tags in _OVERRIDE_RE.findall(text)):
        return ""  # drawing commands, not words
    plain = _OVERRIDE_RE.sub("", text)
    return plain.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ").strip()


def _read_events(text: str, check: Callable[[], None]) -> list[Cue]:
    """SubStation Alpha: the ``Dialogue`` lines of the ``[Events]`` section."""
    cues = []
    fields: Optional[list[str]] = None
    in_events = False
    for number, line in enumerate(text.split("\n")):
        if number % 4096 == 0:
            check()
        kind, _, value = line.partition(":")
        kind = kind.strip().lower()
        if kind.startswith("["):
            in_events = kind == "[events]"
        elif in_events and kind == "format":
            fields = [name.strip().lower() for name in value.split(",")]
        elif in_events and kind == "dialogue" and fields:
            values = dict(zip(fields, value.lstrip().split(",", len(fields) - 1), strict=False))
            try:
                start, end = parse_time(values["start"]), parse_time(values["end"])
            except (KeyError, ValueError):
                continue
            content = values.get("text", "")
            speaker = (values.get("name") or values.get("actor") or "").strip() or values.get("style", "").strip()
            cues.append(Cue(start, end, speaker, content, _plain_event(content)))
    return sorted(cues, key=lambda cue: (cue.start, cue.end))


def read_subtitles(text: str, *, check: Callable[[], None] = lambda: None) -> list[Cue]:
    """The timed lines of *text*; the format follows from the content."""
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if re.search(r"^\s*\[(?:script info|events)\]", text, re.IGNORECASE | re.MULTILINE):
        return _read_events(text, check)
    return _read_blocks(text, check)
