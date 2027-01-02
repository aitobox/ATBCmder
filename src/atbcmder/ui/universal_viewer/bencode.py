"""Strict, bounded decoder for bencoded data and the metadata of ``.torrent`` files."""
from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass, field
from typing import Any, Optional

MAX_DEPTH = 64
MAX_INTEGER_DIGITS = 20


class BencodeError(ValueError):
    """The data is not valid bencode."""


class _Decoder:
    """Decodes one value and remembers where the top-level ``info`` value lies."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.position = 0
        self.info_span: Optional[tuple[int, int]] = None

    def decode(self) -> Any:
        value = self._value(0)
        if self.position != len(self.data):
            raise BencodeError(f"unexpected data after offset {self.position}")
        return value

    def _value(self, depth: int) -> Any:
        if depth > MAX_DEPTH:
            raise BencodeError("nested too deeply")
        if self.position >= len(self.data):
            raise BencodeError("unexpected end of data")
        token = self.data[self.position]
        if token == 0x69:  # i
            return self._integer()
        if 0x30 <= token <= 0x39:
            return self._string()
        if token == 0x6C:  # l
            return self._list(depth)
        if token == 0x64:  # d
            return self._dict(depth)
        raise BencodeError(f"invalid token at offset {self.position}")

    def _integer(self) -> int:
        start = self.position + 1
        end = self.data.find(b"e", start, start + MAX_INTEGER_DIGITS + 2)
        digits = self.data[start:end] if end > 0 else b""
        unsigned = digits[1:] if digits.startswith(b"-") else digits
        if not unsigned.decode("latin-1").isdecimal() or (unsigned[0] == 0x30 and digits != b"0"):
            raise BencodeError(f"invalid integer at offset {self.position}")
        self.position = end + 1
        return int(digits)

    def _string(self) -> bytes:
        start = self.position
        colon = self.data.find(b":", start, start + 12)
        digits = self.data[start:colon] if colon > 0 else b""
        if not digits.decode("latin-1").isdecimal() or (digits[0] == 0x30 and digits != b"0"):
            raise BencodeError(f"invalid string length at offset {start}")
        end = colon + 1 + int(digits)
        if end > len(self.data):
            raise BencodeError("string runs past the end of data")
        self.position = end
        return self.data[colon + 1:end]

    def _list(self, depth: int) -> list[Any]:
        self.position += 1
        items: list[Any] = []
        while self._peek() != 0x65:  # e
            items.append(self._value(depth + 1))
        self.position += 1
        return items

    def _dict(self, depth: int) -> dict[bytes, Any]:
        self.position += 1
        result: dict[bytes, Any] = {}
        while self._peek() != 0x65:
            if not 0x30 <= self._peek() <= 0x39:
                raise BencodeError(f"dictionary key is not a string at offset {self.position}")
            key = self._string()
            if key in result:
                raise BencodeError("duplicate dictionary key")
            start = self.position
            result[key] = self._value(depth + 1)
            if depth == 0 and key == b"info":
                self.info_span = (start, self.position)
        self.position += 1
        return result

    def _peek(self) -> int:
        if self.position >= len(self.data):
            raise BencodeError("unexpected end of data")
        return self.data[self.position]


def decode(data: bytes) -> Any:
    """Decode *data*; raises :class:`BencodeError`."""
    return _Decoder(data).decode()


@dataclass
class TorrentInfo:
    """What a ``.torrent`` file says about its content."""

    name: str = ""
    info_hash: str = ""
    info_hash_v2: str = ""
    total_size: int = 0
    piece_length: int = 0
    piece_count: int = 0
    created: Optional[dt.datetime] = None
    created_by: str = ""
    comment: str = ""
    publisher: str = ""
    source: str = ""
    private: bool = False
    #: Tracker URLs by tier.
    trackers: list[list[str]] = field(default_factory=list)
    web_seeds: list[str] = field(default_factory=list)
    #: Path parts and size of every file.
    files: list[tuple[tuple[str, ...], int]] = field(default_factory=list)


def read_torrent(data: bytes) -> TorrentInfo:
    """Parse a ``.torrent`` file; raises :class:`BencodeError`."""
    decoder = _Decoder(data)
    root = decoder.decode()
    info = root.get(b"info") if isinstance(root, dict) else None
    if not isinstance(info, dict) or decoder.info_span is None:
        raise BencodeError("no info dictionary")
    start, end = decoder.info_span
    pieces = info.get(b"pieces")
    version = info.get(b"meta version")
    result = TorrentInfo(
        name=_text(info.get(b"name.utf-8") or info.get(b"name")),
        info_hash=hashlib.sha1(data[start:end], usedforsecurity=False).hexdigest() if pieces is not None else "",
        info_hash_v2=hashlib.sha256(data[start:end]).hexdigest() if version == 2 else "",
        piece_length=_size(info.get(b"piece length")),
        created=_date(root.get(b"creation date")),
        created_by=_text(root.get(b"created by")),
        comment=_text(root.get(b"comment.utf-8") or root.get(b"comment")),
        publisher=_text(info.get(b"publisher.utf-8") or info.get(b"publisher") or root.get(b"publisher")),
        source=_text(info.get(b"source")),
        private=info.get(b"private") == 1,
        trackers=_trackers(root),
        web_seeds=_texts(root.get(b"url-list")),
    )
    result.files = _files(info, result.name)
    result.total_size = sum(size for _path, size in result.files)
    if isinstance(pieces, bytes):
        result.piece_count = len(pieces) // 20
    elif result.piece_length:
        result.piece_count = sum(-(-size // result.piece_length) for _path, size in result.files)
    return result


def _text(value: Any) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else ""


def _texts(value: Any) -> list[str]:
    items = value if isinstance(value, list) else [value]
    return [text for text in map(_text, items) if text]


def _size(value: Any) -> int:
    return value if isinstance(value, int) and value >= 0 else 0


def _date(value: Any) -> Optional[dt.datetime]:
    if not isinstance(value, int) or value <= 0:
        return None
    try:
        return dt.datetime.fromtimestamp(value, dt.timezone.utc)
    except (OverflowError, OSError, ValueError):  # a date that cannot be shown is left out
        return None


def _trackers(root: dict[bytes, Any]) -> list[list[str]]:
    announce = root.get(b"announce-list")
    tiers = [_texts(tier) for tier in announce] if isinstance(announce, list) else []
    tiers = [tier for tier in tiers if tier]
    single = _text(root.get(b"announce"))
    if single and not any(single in tier for tier in tiers):
        tiers.insert(0, [single])
    return tiers


def _files(info: dict[bytes, Any], name: str) -> list[tuple[tuple[str, ...], int]]:
    listed = info.get(b"files")
    if isinstance(listed, list):
        files = []
        for item in listed:
            if not isinstance(item, dict) or b"p" in _raw(item.get(b"attr")):  # BEP 47 padding
                continue
            path = item.get(b"path.utf-8") or item.get(b"path")
            parts = tuple(_texts(path)) if isinstance(path, list) else ()
            files.append((parts or ("?",), _size(item.get(b"length"))))
        return files
    if isinstance(info.get(b"length"), int):
        return [((name or "?",), _size(info.get(b"length")))]
    tree = info.get(b"file tree")
    files = []
    if isinstance(tree, dict):
        _walk_tree(tree, (), files)
    return files


def _raw(value: Any) -> bytes:
    return value if isinstance(value, bytes) else b""


def _walk_tree(node: dict[bytes, Any], path: tuple[str, ...], files: list[tuple[tuple[str, ...], int]]) -> None:
    """Flatten the BitTorrent v2 tree; its depth is bounded by the decoder."""
    for key, child in node.items():
        if not isinstance(child, dict):
            continue
        if key == b"":
            files.append((path or ("?",), _size(child.get(b"length"))))
        else:
            _walk_tree(child, (*path, _text(key)), files)
