"""Raw messages out of ``.eml``, ``.emlx``, ``.msg`` and ``.mbox`` files. Qt-free.

Everything becomes RFC 822 bytes, so one parser shows all of them.
"""
from __future__ import annotations

import mmap
import os
import re
from dataclasses import dataclass
from email.header import decode_header, make_header
from email.utils import mktime_tz, parsedate_tz
from typing import Callable, Iterator, NamedTuple, Optional

#: The envelope line that starts a message: ``From someone@host Mon Jan  1 10:00:00 2024``.
_ENVELOPE = re.compile(rb"From .*\d\d:\d\d")
_MAX_ENVELOPE_BYTES = 1000
_MAX_HEADER_BYTES = 64 * 1024
MAX_MESSAGES = 500_000
FIRST_MESSAGES = 200


class MessageSpan(NamedTuple):
    """Byte range of one message in a mailbox."""

    offset: int
    length: int


@dataclass(frozen=True, slots=True)
class MailboxEntry:
    span: MessageSpan
    sender: str
    subject: str
    #: Seconds since 1970, or ``None`` without a readable date.
    timestamp: Optional[float]


def read_message(filepath: str, span: Optional[MessageSpan] = None) -> bytes:
    """RFC 822 bytes of the message in *filepath*, or of the one at *span* in a mailbox."""
    extension = os.path.splitext(filepath)[1].lower()
    if span is None and extension == ".msg":
        from .outlook_msg import msg_to_rfc822
        return msg_to_rfc822(filepath)
    with open(filepath, "rb") as stream:
        if span is not None:
            stream.seek(span.offset)
            return re.sub(rb"(?m)^>(>*From )", rb"\1", stream.read(span.length))
        data = stream.read()
    return strip_emlx(data) if extension == ".emlx" else data


def strip_emlx(data: bytes) -> bytes:
    """Remove Apple Mail's byte count before the message and property list after it."""
    first, separator, rest = data.partition(b"\n")
    count = first.strip()
    if separator and count.decode("latin-1").isdecimal():
        return rest[:int(count)]
    return data


def _envelopes(data: mmap.mmap) -> Iterator[tuple[int, int]]:
    """Start of every envelope line and of the message after it."""
    at = 0 if data[:5] == b"From " else data.find(b"\nFrom ") + 1
    first = at == 0
    while first or at > 0:
        first = False
        end = data.find(b"\n", at, at + _MAX_ENVELOPE_BYTES)
        if end < 0:
            end = at + 5
        elif _ENVELOPE.match(data[at:end]) and (at < 2 or data[at - 2:at] == b"\n\n" or data[at - 3:at] == b"\n\r\n"):
            yield at, end + 1
        at = data.find(b"\nFrom ", end) + 1


def index_mailbox(
    filepath: str,
    check: Callable[[], None] = lambda: None,
    publish: Callable[[list[MailboxEntry]], None] = lambda _entries: None,
) -> list[MailboxEntry]:
    """Find every message of an mbox file; only the headers are parsed.

    *publish* gets the first messages while the rest of a long mailbox is read.
    """
    entries: list[MailboxEntry] = []
    with open(filepath, "rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        previous = -1
        for envelope, message in _envelopes(data):
            check()
            if previous >= 0:
                entries.append(_entry(data, previous, envelope))
                if len(entries) == FIRST_MESSAGES:
                    publish(list(entries))
                if len(entries) >= MAX_MESSAGES:
                    return entries
            previous = message
        if previous >= 0:
            entries.append(_entry(data, previous, len(data)))
    return entries


def _header(headers: bytes, name: bytes) -> str:
    match = re.search(rb"(?im)^" + name + rb":((?:.|\r?\n[ \t])*)", headers)
    return _decode(re.sub(rb"\r?\n[ \t]+", b" ", match.group(1)).strip()) if match else ""


def _entry(data: mmap.mmap, start: int, end: int) -> MailboxEntry:
    limit = min(end, start + _MAX_HEADER_BYTES)
    for blank_line in (b"\n\n", b"\n\r\n"):
        stop = data.find(blank_line, start, limit)
        limit = stop if stop >= 0 else limit
    headers = data[start:limit]
    moment = parsedate_tz(_header(headers, b"date"))
    try:
        timestamp = float(mktime_tz(moment)) if moment else None
    except (ValueError, OverflowError):
        timestamp = None
    return MailboxEntry(MessageSpan(start, end - start), _header(headers, b"from"), _header(headers, b"subject"),
                        timestamp)


def _decode(value: bytes) -> str:
    text = value.decode("utf-8", "replace")
    if "=?" not in text:
        return text
    try:
        return str(make_header(decode_header(text)))
    except (ValueError, LookupError):  # unknown charset or damaged encoding
        return text
