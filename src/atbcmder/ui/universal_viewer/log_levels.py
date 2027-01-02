"""Recognise log files and the severity of their lines. Qt-free."""
from __future__ import annotations

import re
from typing import Iterable, Optional

LEVELS: tuple[str, ...] = ("ERROR", "WARN", "INFO", "DEBUG")

_NAMES = {
    **dict.fromkeys(("fatal", "critical", "crit", "emerg", "emergency", "alert", "panic", "severe", "error", "err"),
                    "ERROR"),
    **dict.fromkeys(("warn", "warning"), "WARN"),
    **dict.fromkeys(("info", "notice", "information"), "INFO"),
    **dict.fromkeys(("debug", "trace", "verbose", "fine"), "DEBUG"),
}
# "level": "warn", level=warn, severity: 3 ...
_FIELD = re.compile(
    r"""["']?\b(?:log\.)?(?:level|lvl|severity|levelname|loglevel)["']?\s*[:=]\s*["']?(\w+)""", re.IGNORECASE)
_WORD = re.compile(
    r"\b(FATAL|CRITICAL|CRIT|EMERG|PANIC|SEVERE|ERROR|ERR|WARN(?:ING)?|INFO|NOTICE|DEBUG|TRACE|VERBOSE)\b"
    r"|\[(emerg|alert|crit|error|warn|warning|notice|info|debug|trace)\]")
_TIMESTAMP = re.compile(
    r"^\W{0,2}(?:\d{4}[-/]\d\d[-/]\d\d[T ]\d\d:\d\d|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) +\d{1,2} "
    r"\d\d:\d\d:\d\d|\d\d:\d\d:\d\d[.,]\d)")
#: The severity is near the start of a line; the rest can be a long payload.
_SCANNED_CHARS = 1000
_SAMPLE_LINES = 80


def line_level(text: str) -> Optional[str]:
    """One of :data:`LEVELS`, or ``None`` when the line names no severity."""
    head = text[:_SCANNED_CHARS]
    match = _FIELD.search(head)
    if match:
        value = match.group(1).lower()
        if value.isdecimal() and int(value) >= 10:  # Bunyan and pino: 30 info, 40 warn, 50 error
            number = int(value)
            return "ERROR" if number >= 50 else "WARN" if number >= 40 else "INFO" if number >= 30 else "DEBUG"
        if value in _NAMES:
            return _NAMES[value]
    match = _WORD.search(head)
    return _NAMES[(match.group(1) or match.group(2)).lower()] if match else None


def looks_like_log(lines: Iterable[str]) -> bool:
    """True when most of the first lines have a time or a severity, and some have a severity."""
    total = marked = leveled = 0
    for line in lines:
        if not line.strip():
            continue
        level = line_level(line) is not None
        total += 1
        leveled += level
        marked += bool(_TIMESTAMP.match(line)) or (level and line.lstrip()[:1] in "[{")
        if total >= _SAMPLE_LINES:
            break
    return leveled >= 2 and marked >= total * 0.5
