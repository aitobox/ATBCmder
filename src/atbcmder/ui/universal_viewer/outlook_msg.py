"""Convert an Outlook ``.msg`` file to an RFC 822 message. Qt-free.

The file is an OLE container with one stream per MAPI property; see MS-OXMSG and, for the
compressed RTF body, MS-OXRTFCP.
"""
from __future__ import annotations

import datetime as dt
import re
import struct
from email.message import EmailMessage
from email.parser import HeaderParser
from email.policy import SMTP, compat32
from email.utils import formataddr, format_datetime
from typing import Any, Optional

_SUBJECT, _SENDER_NAME, _SENDER_ADDRESS, _SENDER_SMTP = 0x0037, 0x0C1A, 0x0C1F, 0x5D01
_DISPLAY_CC, _DISPLAY_TO, _MESSAGE_ID = 0x0E03, 0x0E04, 0x1035
_BODY, _RTF, _HTML = 0x1000, 0x1009, 0x1013
_SUBMITTED, _DELIVERED = 0x0039, 0x0E06
_CODE_PAGE, _INTERNET_CODE_PAGE = 0x3FFD, 0x3FDE
_TRANSPORT_HEADERS = 0x007D
_NAME, _SMTP_ADDRESS, _ADDRESS, _RECIPIENT_TYPE = 0x3001, 0x39FE, 0x3003, 0x0C15
_DATA, _SHORT_FILE_NAME, _FILE_NAME, _MIME_TYPE, _CONTENT_ID = 0x3701, 0x3704, 0x3707, 0x370E, 0x3712

_UNICODE, _ANSI, _BINARY = 0x001F, 0x001E, 0x0102
MAX_STREAM_BYTES = 200 * 1024 * 1024
_MAX_PARTS = 2000
_FILETIME_EPOCH = dt.datetime(1601, 1, 1, tzinfo=dt.timezone.utc)


class _Storage:
    """Properties of the message, one recipient or one attachment."""

    def __init__(self, ole: Any, prefix: list[str], header_bytes: int, encoding: str = "cp1252") -> None:
        self._ole = ole
        self._prefix = prefix
        self.encoding = encoding
        self._fixed = self._read_fixed(header_bytes)

    def _stream(self, name: str) -> Optional[bytes]:
        path = [*self._prefix, name]
        if not self._ole.exists(path) or self._ole.get_type(path) != 2:
            return None
        if self._ole.get_size(path) > MAX_STREAM_BYTES:
            raise ValueError("a part of this message is too large")
        return self._ole.openstream(path).read()

    def _read_fixed(self, header_bytes: int) -> dict[int, bytes]:
        data = self._stream("__properties_version1.0") or b""
        return {struct.unpack_from("<I", data, at)[0] >> 16: data[at + 8:at + 16]
                for at in range(header_bytes, len(data) - 15, 16)}

    def number(self, tag: int) -> int:
        return struct.unpack("<I", self._fixed.get(tag, bytes(8))[:4])[0]

    def date(self, tag: int) -> Optional[dt.datetime]:
        ticks = struct.unpack("<Q", self._fixed.get(tag, bytes(8)))[0]
        try:
            return _FILETIME_EPOCH + dt.timedelta(microseconds=ticks // 10) if ticks else None
        except OverflowError:
            return None

    def text(self, tag: int) -> str:
        data = self._stream(f"__substg1.0_{tag:04X}{_UNICODE:04X}")
        if data is not None:
            return data.decode("utf-16-le", "replace").rstrip("\0")
        data = self._stream(f"__substg1.0_{tag:04X}{_ANSI:04X}")
        return data.decode(self.encoding, "replace").rstrip("\0") if data is not None else ""

    def binary(self, tag: int) -> Optional[bytes]:
        return self._stream(f"__substg1.0_{tag:04X}{_BINARY:04X}")


def _codec(code_page: int) -> str:
    name = {65001: "utf-8", 1200: "utf-16-le", 20127: "ascii", 28591: "latin-1"}.get(code_page, f"cp{code_page}")
    try:
        "".encode(name)
    except LookupError:
        return "cp1252"
    return name


def _one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _person(name: str, address: str) -> str:
    name, address = _one_line(name), _one_line(address)
    if name and address.isascii() and address and name != address:
        return formataddr((name, address))
    return address or name


def msg_to_rfc822(filepath: str) -> bytes:
    """The message in *filepath* with its bodies and attachments."""
    import olefile
    try:
        ole = olefile.OleFileIO(filepath)
    except (OSError, ValueError, IndexError, struct.error) as exc:
        raise ValueError(str(exc) or "not an Outlook message") from exc
    with ole:
        if not ole.exists("__properties_version1.0"):
            raise ValueError("not an Outlook message")
        return _convert(ole).as_bytes(policy=SMTP)


def _convert(ole: Any) -> EmailMessage:
    root = _Storage(ole, [], 32)
    root.encoding = _codec(root.number(_CODE_PAGE) or 1252)
    storages = sorted({path[0] for path in ole.listdir(streams=True, storages=True)})
    message = EmailMessage()
    headers = {"Subject": root.text(_SUBJECT),
               "From": _person(root.text(_SENDER_NAME), root.text(_SENDER_SMTP) or root.text(_SENDER_ADDRESS)),
               "To": root.text(_DISPLAY_TO), "Cc": root.text(_DISPLAY_CC), "Message-ID": root.text(_MESSAGE_ID)}
    people: dict[int, list[str]] = {}
    for name in [s for s in storages if s.startswith("__recip_version1.0_")][:_MAX_PARTS]:
        person = _Storage(ole, [name], 8, root.encoding)
        address = person.text(_SMTP_ADDRESS) or person.text(_ADDRESS)
        people.setdefault(person.number(_RECIPIENT_TYPE), []).append(_person(person.text(_NAME), address))
    headers["To"] = ", ".join(people.get(1, [])) or headers["To"]
    headers["Cc"] = ", ".join(people.get(2, [])) or headers["Cc"]
    received = HeaderParser(policy=compat32).parsestr(root.text(_TRANSPORT_HEADERS).lstrip())
    for name in ("Authentication-Results", "Received-SPF"):  # the topmost one counts
        headers[name] = str(received.get(name, ""))
    for name, value in headers.items():
        value = _one_line(value)
        if value:
            # Names from Exchange are not always valid addresses, so nothing is parsed here.
            message._headers.append((name, _encoded(value)))  # type: ignore[attr-defined]
    date = root.date(_SUBMITTED) or root.date(_DELIVERED)
    if date is not None:
        message["Date"] = format_datetime(date)
    _add_bodies(message, root)
    for name in [s for s in storages if s.startswith("__attach_version1.0_")][:_MAX_PARTS]:
        _add_attachment(message, _Storage(ole, [name], 8, root.encoding))
    return message


def _encoded(value: str) -> str:
    """RFC 2047 words for anything that is not plain ASCII."""
    if value.isascii():
        return value
    from email.header import Header
    return Header(value, "utf-8", maxlinelen=10_000).encode()


def _add_bodies(message: EmailMessage, root: _Storage) -> None:
    plain = root.text(_BODY)
    rtf = root.binary(_RTF)
    html = root.binary(_HTML)
    html_text = root.text(_HTML) if html is None else html.decode(
        _codec(root.number(_INTERNET_CODE_PAGE) or 65001), "replace")
    if not plain and not html_text and rtf:
        plain = rtf_to_text(decompress_rtf(rtf))
    message.set_content(plain)
    if html_text:
        message.add_alternative(html_text, subtype="html")


def _add_attachment(message: EmailMessage, part: _Storage) -> None:
    data = part.binary(_DATA)
    if data is None:
        return  # an embedded Outlook item or a link to a file
    name = _one_line(part.text(_FILE_NAME) or part.text(_SHORT_FILE_NAME) or part.text(_NAME))
    kind = part.text(_MIME_TYPE).strip().lower()
    if not re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", kind) or kind.startswith(("multipart/", "message/")):
        kind = "application/octet-stream"
    main, _, sub = kind.partition("/")
    content_id = _one_line(part.text(_CONTENT_ID)).strip("<>")
    inline = bool(content_id) and main == "image"
    message.add_attachment(data, maintype=main, subtype=sub, filename=name or None,
                           disposition="inline" if inline else "attachment")
    if content_id:
        message.get_payload()[-1]["Content-ID"] = f"<{content_id}>"  # type: ignore[index]


_RTF_PRESET = (
    rb"{\rtf1\ansi\mac\deff0\deftab720{\fonttbl;}{\f0\fnil \froman \fswiss \fmodern \fscript \fdecor "
    rb"MS Sans SerifSymbolArialTimes New RomanCourier{\colortbl\red0\green0\blue0" + b"\r\n"
    rb"\par \pard\plain\f0\fs20\b\i\u\tab\tx"
)


def decompress_rtf(data: bytes) -> bytes:
    """Undo the LZFu compression of an RTF body."""
    if len(data) < 16:
        return b""
    size, kind = struct.unpack_from("<I4s", data, 4)
    if kind == b"MELA":
        return data[16:16 + size]
    if kind != b"LZFu" or size > MAX_STREAM_BYTES:
        return b""
    window = bytearray(4096)
    window[:len(_RTF_PRESET)] = _RTF_PRESET
    write, at, out = len(_RTF_PRESET), 16, bytearray()
    while at < len(data) and len(out) < size:
        flags = data[at]
        at += 1
        for bit in range(8):
            if flags >> bit & 1:
                if at + 1 >= len(data):
                    return bytes(out)
                token = data[at] << 8 | data[at + 1]
                at += 2
                source, length = token >> 4, (token & 15) + 2
                if source == write:
                    return bytes(out)
                chunk: list[int] = []
                for step in range(length):
                    byte = window[(source + step) % 4096]
                    window[write] = byte
                    write = (write + 1) % 4096
                    chunk.append(byte)
                out += bytes(chunk)
            else:
                if at >= len(data):
                    return bytes(out)
                window[write] = data[at]
                write = (write + 1) % 4096
                out.append(data[at])
                at += 1
    return bytes(out)


_RTF_TOKEN = re.compile(
    rb"\\([a-zA-Z]{1,32})(-?\d{1,10})?[ ]?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z'])|([{}])|[\r\n]+|([^\\{}\r\n]+)")
_RTF_HIDDEN = frozenset({b"fonttbl", b"colortbl", b"stylesheet", b"info", b"pict", b"header", b"footer", b"object"})
_RTF_BREAKS = {b"par": "\n", b"line": "\n", b"tab": "\t", b"emdash": "—", b"endash": "–", b"bullet": "•",
               b"lquote": "‘", b"rquote": "’", b"ldblquote": "“", b"rdblquote": "”"}


def rtf_to_text(rtf: bytes) -> str:
    """The readable text of an RTF document, without its formatting."""
    page = re.search(rb"\\ansicpg(\d{1,5})", rtf[:4096])
    encoding = _codec(int(page.group(1))) if page else "cp1252"
    out: list[str] = []
    pending = bytearray()  # bytes of one multi-byte character can come from several tokens
    stack: list[tuple[bool, int]] = []
    hidden, skip_count, to_skip = False, 1, 0

    def flush() -> None:
        if pending:
            out.append(pending.decode(encoding, "replace"))
            pending.clear()

    for match in _RTF_TOKEN.finditer(rtf):
        word, number, byte, symbol, brace, text = match.groups()
        if brace == b"{":
            stack.append((hidden, skip_count))
        elif brace == b"}":
            if stack:
                hidden, skip_count = stack.pop()
        elif symbol == b"*" or word in _RTF_HIDDEN:
            hidden = True
        elif word == b"htmlrtf":  # RTF written only for readers that ignore the HTML source
            hidden = number != b"0"
        elif hidden:
            continue
        elif word == b"u" and number:
            flush()
            out.append(chr(int(number) & 0xFFFF))
            to_skip = skip_count
        elif word == b"uc" and number:
            skip_count = max(0, int(number))
        elif word in _RTF_BREAKS:
            flush()
            out.append(_RTF_BREAKS[word])
        elif byte:
            if to_skip:
                to_skip -= 1
            else:
                pending += bytes([int(byte, 16)])
        elif symbol:
            flush()
            out.append({b"~": "\u00a0", b"_": "-", b"-": ""}.get(symbol, symbol.decode("latin-1")))
        elif text:
            pending += text[to_skip:]
            to_skip = max(0, to_skip - len(text))
    flush()
    joined = "".join(out).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return joined.strip()
