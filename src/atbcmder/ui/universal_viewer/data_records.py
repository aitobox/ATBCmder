"""Lists of records for the table of the data panel, in memory or in a JSONL file. Qt-free."""
from __future__ import annotations

import json
import time
from array import array
from collections import OrderedDict
from itertools import accumulate
from typing import Any, BinaryIO, Callable, Iterator, Optional, Sequence

from atbcmder.utils import fast_json

CHUNK_BYTES = 1024 * 1024
#: Lines read and parsed together.
BLOCK_LINES = 64
MAX_BLOCKS = 64
#: Records looked at to find the columns, and the most columns shown.
SAMPLE_RECORDS = 200
MAX_COLUMNS = 200
MAX_CELL_CHARS = 300

Check = Callable[[], None]


def index_lines(stream: BinaryIO, check: Check, publish: Callable[[array], None]) -> array:
    """Offsets of the lines of *stream* that are not empty, and then the end of the file.

    *publish* gets new offsets after each chunk; only whole lines are published.
    """
    starts = array("Q")
    position, line_start = 0, 0
    begun = b""  # the first bytes of the line that the next chunk continues
    if stream.read(3) != b"\xef\xbb\xbf":
        stream.seek(0)
    else:
        position = line_start = 3
    while chunk := stream.read(CHUNK_BYTES):
        check()
        parts = chunk.split(b"\n")
        if len(parts) > 1:
            lengths = [len(part) + 1 for part in parts[:-1]]
            lines = array("Q", accumulate(lengths, initial=position))
            lines[0], line_start = line_start, lines[-1]
            del lines[-1]
            parts[0] = begun + parts[0][:2]
            if b"" in parts or b"\r" in parts:
                blank = {at for at, part in zip(lines, parts, strict=False) if part in (b"", b"\r")}
                lines = array("Q", (at for at in lines if at not in blank))
            starts.extend(lines)
            publish(lines)
            begun = parts[-1][:2]
        else:
            begun = (begun + chunk)[:2]
        position += len(chunk)
        time.sleep(0.001)  # lets the window paint; counting lines never gives way by itself
    if begun not in (b"", b"\r"):
        publish(array("Q", [line_start]))
        starts.append(line_start)
    starts.append(position)
    return starts


def parse_line(raw: bytes) -> Any:
    """The record of one line; text that is not JSON stays text."""
    try:
        return fast_json.loads(raw.strip())
    except (ValueError, RecursionError):
        return raw.decode("utf-8", "replace").rstrip("\r\n")


class ListRecords:
    """Records already in memory."""

    def __init__(self, records: Sequence[Any]) -> None:
        self._records = records

    def __len__(self) -> int:
        return len(self._records)

    def cached(self, row: int) -> tuple[bool, Any]:
        """Whether the record is in memory, and the record."""
        return True, self._records[row]

    def load(self, rows: Sequence[int], check: Check) -> dict[int, list[Any]]:
        return {}

    def store(self, blocks: dict[int, list[Any]]) -> None:
        pass

    def walk(self, rows: Optional[Sequence[int]], check: Check) -> Iterator[tuple[int, Any]]:
        """Numbered records, all of them or *rows*, for a worker."""
        for count, row in enumerate(range(len(self._records)) if rows is None else rows):
            if count % 1024 == 0:
                check()
            yield row, self._records[row]

    def search(self, needle: str, check: Check) -> array:
        """Rows with *needle* (lower case) in a name or value."""
        return array("Q", (row for row, record in self.walk(None, check)
                           if needle in json.dumps(record, ensure_ascii=False, default=str).lower()))


class LineRecords:
    """Records of a JSONL file, read and parsed when they are needed."""

    def __init__(self, open_file: Callable[[], BinaryIO]) -> None:
        self._open = open_file
        self._starts = array("Q")
        self._end: Optional[int] = None
        self._blocks: OrderedDict[int, list[Any]] = OrderedDict()

    def extend(self, starts: array) -> None:
        """Add the offsets of more lines."""
        last = len(self._starts) // BLOCK_LINES
        self._starts.extend(starts)
        self._blocks.pop(last, None)  # it may have been incomplete

    def finish(self, end: int) -> None:
        self._end = end

    def __len__(self) -> int:
        return len(self._starts)

    def cached(self, row: int) -> tuple[bool, Any]:
        block = self._blocks.get(row // BLOCK_LINES)
        if block is None or row % BLOCK_LINES >= len(block):
            return False, None
        self._blocks.move_to_end(row // BLOCK_LINES)
        return True, block[row % BLOCK_LINES]

    def load(self, rows: Sequence[int], check: Check) -> dict[int, list[Any]]:
        """Read the blocks of *rows* on a worker; hand the result to :meth:`store`."""
        found: dict[int, list[Any]] = {}
        with self._open() as stream:
            for block in sorted({row // BLOCK_LINES for row in rows}):
                check()
                found[block] = [parse_line(line) for line in self._lines(stream, block)]
        return found

    def store(self, blocks: dict[int, list[Any]]) -> None:
        self._blocks.update(blocks)
        while len(self._blocks) > MAX_BLOCKS:
            self._blocks.popitem(last=False)

    def _lines(self, stream: BinaryIO, block: int) -> list[bytes]:
        first = block * BLOCK_LINES
        starts = self._starts[first:first + BLOCK_LINES + 1]
        if not starts:
            return []
        stream.seek(starts[0])
        if len(starts) <= BLOCK_LINES:  # the last block, up to the end of the file or of the index
            if self._end is not None:
                starts.append(self._end)
            else:
                lines = [stream.read(end - start) for start, end in zip(starts, starts[1:], strict=False)]
                return [*lines, stream.readline()]
        return [stream.read(end - start) for start, end in zip(starts, starts[1:], strict=False)]

    def _raw(self, rows: Optional[Sequence[int]], check: Check) -> Iterator[tuple[int, bytes]]:
        with self._open() as stream:
            if rows is not None:
                for count, row in enumerate(rows):
                    if count % 256 == 0:
                        check()
                    stream.seek(self._starts[row])
                    end = self._starts[row + 1] if row + 1 < len(self._starts) else self._end
                    yield row, stream.readline() if end is None else stream.read(end - self._starts[row])
                return
            for block in range(-(-len(self._starts) // BLOCK_LINES)):
                check()
                yield from enumerate(self._lines(stream, block), block * BLOCK_LINES)

    def walk(self, rows: Optional[Sequence[int]], check: Check) -> Iterator[tuple[int, Any]]:
        return ((row, parse_line(raw)) for row, raw in self._raw(rows, check))

    def search(self, needle: str, check: Check) -> array:
        plain = needle.encode("utf-8")
        ascii_only = needle.isascii()
        found = array("Q")
        for row, raw in self._raw(None, check):
            if ascii_only and b"\\" not in raw:
                match = plain in raw.lower()
            else:  # escaped characters, or letters that bytes.lower() leaves alone
                match = needle in json.dumps(parse_line(raw), ensure_ascii=False, default=str).lower()
            if match:
                found.append(row)
        return found


Records = ListRecords | LineRecords


def record_columns(records: Iterator[Any]) -> list[str]:
    """Names in the sample, in the order they first appear; empty for records without names."""
    names: dict[str, None] = {}
    for record, _number in zip(records, range(SAMPLE_RECORDS), strict=False):
        if isinstance(record, dict):
            names.update(dict.fromkeys(str(key) for key in record))
    return list(names)[:MAX_COLUMNS]


def is_table(value: Any) -> bool:
    """True for a list of objects, possibly with a few other values in between."""
    return (isinstance(value, list) and bool(value)
            and sum(isinstance(item, dict) for item in value[:SAMPLE_RECORDS]) * 2 > len(value[:SAMPLE_RECORDS]))


def cell_value(record: Any, column: str, *, first: bool) -> Any:
    """Value of *record* under *column*; a record without names goes to the *first* column."""
    if isinstance(record, dict):
        return record.get(column)
    return record if first else None


def cell_text(value: Any, limit: int = MAX_CELL_CHARS) -> str:
    """Text of one cell, shortened to *limit* characters (0 for all of it)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = (json.dumps(value, ensure_ascii=False, default=str) if isinstance(value, (dict, list)) else str(value))
    return text if not limit or len(text) <= limit else text[:limit] + "…"


def sorted_rows(records: Records, rows: Optional[Sequence[int]], column: str, *, first: bool, descending: bool,
                check: Check) -> array:
    """*rows* (or all rows) ordered by a column: numbers, then text, then missing values."""
    keys: list[tuple[int, Any, int]] = []
    empty: list[int] = []
    for row, record in records.walk(rows, check):
        value = cell_value(record, column, first=first)
        if value is None or value != value:
            empty.append(row)
        elif isinstance(value, (int, float)):
            keys.append((0, value, row))
        else:
            keys.append((1, cell_text(value).casefold(), row))
    keys.sort(key=lambda key: key[:2], reverse=descending)
    return array("Q", [*(key[2] for key in keys), *empty])
