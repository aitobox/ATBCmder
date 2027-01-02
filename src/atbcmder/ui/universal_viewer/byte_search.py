"""Find text or byte sequences in files of any size. Qt-free."""
from __future__ import annotations

import re
from typing import BinaryIO, Callable, Optional

CHUNK_BYTES = 1024 * 1024
#: Longest match found across the border of two chunks.
OVERLAP_BYTES = 4096

Match = tuple[int, int]


def byte_pattern(
    query: str, *, case_sensitive: bool = False, whole_word: bool = False, is_regex: bool = False
) -> re.Pattern[bytes]:
    """Compile *query*: ``0x4D5A`` and ``4D 5A`` are bytes, anything else is UTF-8 text.

    Raises :class:`re.error` for an invalid regular expression.
    """
    flags = 0 if case_sensitive else re.IGNORECASE
    number = None if is_regex else _hex_bytes(query)
    if number is not None:
        return re.compile(re.escape(number), re.DOTALL)
    source = query.encode("utf-8") if is_regex else re.escape(query.encode("utf-8"))
    if whole_word:
        source = rb"\b(?:" + source + rb")\b"
    return re.compile(source, flags)


def _hex_bytes(query: str) -> Optional[bytes]:
    digits = query.strip()
    if not re.fullmatch(r"0[xX](?:[0-9a-fA-F]{2})+|[0-9a-fA-F]{2}(?: +[0-9a-fA-F]{2})+", digits):
        return None
    return bytes.fromhex(digits[2:] if digits[:2].lower() == "0x" else digits)


def quick_needle(query: str, *, is_regex: bool = False) -> bytes:
    """Lower-case bytes that every match of :func:`byte_pattern` contains, if they are known."""
    return b"" if is_regex else (_hex_bytes(query) or query.encode("utf-8")).lower()


def find_bytes(
    stream: BinaryIO,
    pattern: re.Pattern[bytes],
    *,
    limit: int,
    needle: bytes = b"",
    check: Callable[[], None] = lambda: None,
    publish: Callable[[list[Match]], None] = lambda _matches: None,
) -> list[Match]:
    """Offsets and lengths of up to *limit* matches.

    *needle* from :func:`quick_needle` makes the search several times faster.

    *publish* gets the matches so far when the first one is found, and then while many
    megabytes are still being read.
    """
    matches: list[Match] = []
    published = 0
    position, scanned, data = 0, 0, b""  # offset of data[0], and end of the last match
    begin = 0  # where the search goes on in data; the byte before it stays for "\\b"
    while True:
        check()
        chunk = stream.read(CHUNK_BYTES)
        data += chunk
        # Matches that start in the overlap are found again, whole, with the next chunk.
        stop = len(data) if not chunk else max(begin, len(data) - OVERLAP_BYTES)
        possible = needle in data.lower() if needle else True
        for match in pattern.finditer(data, max(begin, scanned - position)) if possible else ():
            if match.start() >= stop:
                break
            if match.end() > match.start():
                matches.append((position + match.start(), match.end() - match.start()))
                scanned = position + match.end()
                if len(matches) >= limit:
                    return matches
        if not chunk:
            return matches
        if matches and (not published or len(matches) > 2 * published):
            published = len(matches)
            publish(list(matches))
        keep = max(0, stop - 1)
        data, position, begin = data[keep:], position + keep, stop - keep
