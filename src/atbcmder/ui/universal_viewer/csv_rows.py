"""Rows of a CSV file of any size, found through an index of byte offsets. Qt-free."""
from __future__ import annotations

import csv
import io
import time
from array import array
from dataclasses import dataclass
from itertools import accumulate
from typing import BinaryIO, Callable, Iterator, Optional, Sequence

from .data_records import BLOCK_LINES, CHUNK_BYTES, Check, LineRecords

#: Rows parsed together while all rows are read.
WALK_ROWS = 1024
#: A quoted field longer than this is taken for a stray quote.
MAX_ROW_BYTES = 1024 * 1024
#: After so many stray quotes, every line is a row.
MAX_STRAY_QUOTES = 20
MAX_ROWS = 50_000_000


@dataclass(frozen=True)
class CsvFormat:
    """How the bytes of a file become rows."""

    encoding: str = "utf-8"
    delimiter: str = ","

    def rows(self, raw: bytes) -> list[list[str]]:
        text = raw.decode(self.encoding, "replace")
        return list(csv.reader(io.StringIO(text, newline=""), delimiter=self.delimiter))

    def row(self, raw: bytes) -> list[str]:
        """The cells of one row, whatever its quotes look like."""
        return [cell for row in self.rows(raw.rstrip(b"\r\n")) for cell in row]


def ends_in_quotes(line: bytes, inside: bool, delimiter: bytes) -> bool:
    """Whether a quoted field is still open after *line*; *inside* says so for its start.

    Only a quote at the start of a field opens one: ``5" pipe`` holds an ordinary character.
    """
    opening = delimiter + b'"'
    if inside:
        at = 0
    elif line.startswith(b'"'):
        at = 1
    else:
        found = line.find(opening)
        if found < 0:
            return False
        at = found + 2
    while True:
        quote = line.find(b'"', at)
        if quote < 0:
            return True
        if line[quote + 1:quote + 2] == b'"':
            at = quote + 2
            continue
        found = line.find(opening, quote + 1)
        if found < 0:
            return False
        at = found + 2


def index_rows(stream: BinaryIO, delimiter: str, check: Check, publish: Callable[[array, int], None]) -> int:
    """Find the offsets of all rows of *stream* and return how many there are.

    *publish* gets the offsets of more rows and the end of the last of them.
    """
    separator = delimiter.encode("ascii")
    position = 3 if stream.read(3) == b"\xef\xbb\xbf" else 0
    stream.seek(position)
    row_start = first_line_end = position  # of the row being read
    inside, strays, count = False, 0, 0
    pending: list[bytes] = []  # the start of a line that the next chunk continues
    while count < MAX_ROWS:
        check()
        chunk = stream.read(CHUNK_BYTES)
        if chunk and b"\n" not in chunk:
            pending.append(chunk)
            continue
        data = b"".join([*pending, chunk])
        lines = data.split(b"\n")
        tail = lines.pop()
        if not chunk and tail:  # the last line has no line end
            lines.append(tail)
            tail = b""
        starts = array("Q")
        end = position
        restart = -1
        if not inside and (b'"' not in data or strays >= MAX_STRAY_QUOTES):
            offsets = array("Q", accumulate((len(line) + 1 for line in lines), initial=position))
            end = row_start = offsets.pop()
            starts = offsets
        else:
            for line in lines:
                if b'"' in line and (inside or line.count(b'"') & 1):
                    was_inside, inside = inside, ends_in_quotes(line, inside, separator)
                    if inside and not was_inside:
                        first_line_end = end + len(line) + 1
                end += len(line) + 1
                if not inside:
                    starts.append(row_start)
                    row_start = end
                elif end - row_start > MAX_ROW_BYTES:
                    restart = first_line_end
                    break
        if not chunk and inside and restart < 0:
            restart = first_line_end
        if restart >= 0:  # the quote was never closed: its line is a row like any other
            starts.append(row_start)
            strays += 1
            inside = False
            row_start = end = restart
            pending = []
            position = restart
            stream.seek(restart)
        else:
            position = end
            pending = [tail] if tail else []
        if starts:
            count += len(starts)
            publish(starts, row_start)
        if not chunk and restart < 0:
            break
        time.sleep(0.001)  # lets the window paint; counting lines never gives way by itself
    return count


class CsvRows(LineRecords):
    """Rows of a CSV file, read and parsed when they are needed."""

    def __init__(self, open_file: Callable[[], BinaryIO], csv_format: CsvFormat) -> None:
        super().__init__(open_file)
        self._format = csv_format

    def add(self, starts: array, end: int) -> None:
        """Add the offsets of more rows, which reach up to *end*."""
        self.finish(end)
        self.extend(starts)

    def load(self, rows: Sequence[int], check: Check) -> dict[int, list[list[str]]]:
        found: dict[int, list[list[str]]] = {}
        with self._open() as stream:
            for block in sorted({row // BLOCK_LINES for row in rows}):
                check()
                found[block] = self._span(stream, block * BLOCK_LINES, BLOCK_LINES)
        return found

    def walk(self, rows: Optional[Sequence[int]], check: Check) -> Iterator[tuple[int, list[str]]]:
        with self._open() as stream:
            if rows is not None:
                for number, raw in self._raw(rows, check):
                    yield number, self._format.row(raw)
                return
            for first in range(0, len(self), WALK_ROWS):
                check()
                yield from enumerate(self._span(stream, first, WALK_ROWS), first)

    def _span(self, stream: BinaryIO, first: int, count: int) -> list[list[str]]:
        """Parse *count* rows together, which is much faster than one by one."""
        bounds = self._starts[first:first + count + 1]
        if not bounds:
            return []
        if len(bounds) <= count:
            bounds.append(self._end or 0)
        stream.seek(bounds[0])
        raw = stream.read(bounds[-1] - bounds[0])
        rows = self._format.rows(raw)
        if len(rows) == len(bounds) - 1:
            return rows
        origin = bounds[0]  # stray quotes or line ends: keep to the index
        return [self._format.row(raw[start - origin:end - origin])
                for start, end in zip(bounds, bounds[1:], strict=False)]
