"""MessagePack, CBOR and BSON files as plain JSON-like values. Qt-free.

A file may hold several documents after each other, as logs and database dumps do; they
become one list. Values without a JSON form, such as bytes and dates, become text.
"""
from __future__ import annotations

import datetime as dt
import io
import struct
import uuid
from typing import Any, Callable

from .optional_package import require

BINARY_DATA_EXTENSIONS = frozenset({".msgpack", ".mpk", ".cbor", ".bson"})
MAX_DEPTH = 200
#: CBOR can refer to a value many times; this many values are shown at most.
MAX_VALUES = 5_000_000
_SHOWN_BYTES = 64
_EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def decode_binary_data(raw: bytes, extension: str) -> Any:
    """Decode *raw*; raises ``ValueError`` with the reason when it is damaged."""
    decode = {".cbor": _cbor, ".bson": _bson}.get(extension, _msgpack)
    try:
        documents = decode(raw)
    except (ImportError, ValueError):
        raise
    except Exception as exc:  # each library has errors of its own
        raise ValueError(str(exc) or type(exc).__name__) from exc
    return _Plain()(documents[0] if len(documents) == 1 else documents)


def _msgpack(raw: bytes) -> list[Any]:
    msgpack = require("msgpack")
    unpacker = msgpack.Unpacker(
        raw=False, strict_map_key=False, timestamp=3, unicode_errors="backslashreplace", max_buffer_size=len(raw) or 1)
    unpacker.feed(raw)
    documents: list[Any] = []
    complete = 0
    while complete < len(raw):
        try:
            documents.append(unpacker.unpack())
        except msgpack.OutOfData as exc:
            raise ValueError(f"truncated MessagePack data after byte {complete}") from exc
        complete = unpacker.tell()
    return documents


def _cbor(raw: bytes) -> list[Any]:
    cbor2 = require("cbor2")
    stream = io.BytesIO(raw)
    documents = []
    while stream.tell() < len(raw):
        # One reader for each value, as a reader may take more bytes than the value has.
        documents.append(cbor2.load(stream))
    return documents


# -- BSON ------------------------------------------------------------------


def _bson(raw: bytes) -> list[Any]:
    documents, position = [], 0
    while position < len(raw):
        document, position = _bson_document(raw, position, len(raw), 0)
        documents.append(document)
    return documents


def _bson_text(raw: bytes, position: int, end: int) -> tuple[str, int]:
    size = struct.unpack_from("<i", raw, position)[0]
    stop = position + 4 + size
    if size < 1 or stop > end:
        raise ValueError(f"damaged BSON text at byte {position}")
    return raw[position + 4:stop - 1].decode("utf-8", "backslashreplace"), stop


def _bson_name(raw: bytes, position: int, end: int) -> tuple[str, int]:
    stop = raw.find(b"\0", position, end)
    if stop < 0:
        raise ValueError(f"damaged BSON name at byte {position}")
    return raw[position:stop].decode("utf-8", "backslashreplace"), stop + 1


def _bson_binary(raw: bytes, position: int, end: int) -> tuple[Any, int]:
    size, kind = struct.unpack_from("<iB", raw, position)
    start = position + 5
    if size < 0 or start + size > end:
        raise ValueError(f"damaged BSON data at byte {position}")
    data = raw[start:start + size]
    return (uuid.UUID(bytes=data) if kind == 4 and size == 16 else data), start + size


def _decimal128(data: bytes) -> str:
    low, high = struct.unpack("<QQ", data)
    sign = "-" if high >> 63 else ""
    top = high >> 58 & 0x1F
    if top == 0x1F:
        return "NaN"
    if top == 0x1E:
        return f"{sign}Infinity"
    if high >> 61 & 3 == 3:
        return f"{sign}0"  # a coefficient that large is not a valid one
    exponent = (high >> 49 & 0x3FFF) - 6176
    digits = (high & 0x1FFFFFFFFFFFF) << 64 | low
    from decimal import Decimal
    return str(Decimal((1 if sign else 0, tuple(map(int, str(digits))), exponent)))


_FIXED: dict[int, tuple[str, Callable[[Any], Any]]] = {
    0x01: ("<d", float), 0x08: ("<B", bool), 0x10: ("<i", int), 0x12: ("<q", int),
    0x09: ("<q", lambda value: _EPOCH + dt.timedelta(milliseconds=value)),
    0x11: ("<Q", lambda value: f"Timestamp({value >> 32}, {value & 0xFFFFFFFF})"),
    0x07: ("<12s", lambda value: f"ObjectId({value.hex()})"),
    0x13: ("<16s", _decimal128),
}
_CONSTANTS = {0x06: None, 0x0A: None, 0xFF: "MinKey", 0x7F: "MaxKey"}


def _bson_value(raw: bytes, kind: int, position: int, end: int, depth: int) -> tuple[Any, int]:
    if kind in _FIXED:
        code, convert = _FIXED[kind]
        value = struct.unpack_from(code, raw, position)[0]
        position += struct.calcsize(code)
        try:
            return convert(value), position
        except OverflowError:  # a date beyond the year 9999
            return value, position
    if kind in _CONSTANTS:
        return _CONSTANTS[kind], position
    if kind in (0x02, 0x0D, 0x0E):  # text, JavaScript, symbol
        return _bson_text(raw, position, end)
    if kind in (0x03, 0x04):
        document, position = _bson_document(raw, position, end, depth + 1)
        return (list(document.values()) if kind == 0x04 else document), position
    if kind == 0x05:
        return _bson_binary(raw, position, end)
    if kind == 0x0B:
        pattern, position = _bson_name(raw, position, end)
        options, position = _bson_name(raw, position, end)
        return f"/{pattern}/{options}", position
    if kind == 0x0F:  # JavaScript with its variables
        code_text, position = _bson_text(raw, position + 4, end)
        scope, position = _bson_document(raw, position, end, depth + 1)
        return {"$code": code_text, "$scope": scope}, position
    raise ValueError(f"unknown BSON type 0x{kind:02x} at byte {position}")


def _bson_document(raw: bytes, position: int, end: int, depth: int) -> tuple[dict[str, Any], int]:
    if depth > MAX_DEPTH:
        raise ValueError("BSON data is nested too deeply")
    if position + 5 > end:
        raise ValueError(f"truncated BSON data at byte {position}")
    stop = position + struct.unpack_from("<i", raw, position)[0]
    if not position + 5 <= stop <= end or raw[stop - 1] != 0:
        raise ValueError(f"damaged BSON document at byte {position}")
    document: dict[str, Any] = {}
    position += 4
    while position < stop - 1:
        kind = raw[position]
        name, position = _bson_name(raw, position + 1, stop)
        try:
            document[name], position = _bson_value(raw, kind, position, stop, depth)
        except struct.error as exc:
            raise ValueError(f"truncated BSON data at byte {position}") from exc
    return document, stop


# -- values ----------------------------------------------------------------


def _bytes_text(data: bytes) -> str:
    """``0x0a0b (2 bytes)``, shortened when long."""
    shown = bytes(data[:_SHOWN_BYTES]).hex()
    return f"0x{shown}{'…' if len(data) > _SHOWN_BYTES else ''} ({len(data)} bytes)"


class _Plain:
    """Turns decoded values into dictionaries, lists, text and numbers."""

    def __init__(self) -> None:
        self._left = MAX_VALUES

    def __call__(self, value: Any, depth: int = 0) -> Any:
        self._left -= 1
        if self._left < 0:
            raise ValueError("the data holds too many values")
        if value is None or isinstance(value, (bool, int, float, str)):
            return value
        if isinstance(value, (bytes, bytearray, memoryview)):
            return _bytes_text(bytes(value))
        if depth >= MAX_DEPTH:
            return "…"
        if isinstance(value, dict) or hasattr(value, "items"):
            return {self._key(key, depth): self(item, depth + 1) for key, item in value.items()}
        if isinstance(value, (list, tuple, set, frozenset)) and not hasattr(value, "_fields"):
            return [self(item, depth + 1) for item in value]
        if isinstance(value, (dt.datetime, dt.date)):
            return value.isoformat()
        if type(value).__name__ == "CBORTag":
            return {f"tag {value.tag}": self(value.value, depth + 1)}
        if type(value).__name__ == "ExtType":
            return {f"ext {value.code}": _bytes_text(value.data)}
        return str(value)

    def _key(self, key: Any, depth: int) -> str:
        return key if isinstance(key, str) else str(self(key, depth + 1))
