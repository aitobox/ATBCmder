"""Helpers of SpreadsheetPanel: selection statistics, CSV/JSON/Markdown export, and loading workbooks on a worker."""
from __future__ import annotations

import csv
import json
import logging
import math
import os
import re
import threading
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from json.encoder import encode_basestring
from itertools import chain, islice, repeat
from typing import Any, Iterable, Iterator, Optional, Sequence, TextIO

from PySide6.QtCore import QObject, QRunnable, Signal

from .workbook_reader import WorkbookReader, open_workbook

_log = logging.getLogger(__name__)
_NUM_CLEAN_RE = re.compile(r"[\s,$€£¥%]")


# ---------------------------------------------------------------------------
# Selection statistics
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SelectionStats:
    """Aggregates of the selected cells; *count* leaves out empty ones."""

    count: int = 0
    numeric_count: int = 0
    total: float = 0.0
    avg: float = 0.0
    min_val: float = 0.0
    max_val: float = 0.0


def parse_numeric_cell(raw: str) -> Optional[float]:
    """Parse a cell's display text as a finite float, or ``None`` if non-numeric."""
    s = raw.strip()
    if not s:
        return None
    is_percent = s.endswith("%")
    cleaned = _NUM_CLEAN_RE.sub("", s)
    if not cleaned or cleaned in ("+", "-", ".", "+.", "-."):
        return None
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(val):
        return None
    if is_percent:
        val /= 100.0
    return val


def compute_selection_stats(values: Iterable[str]) -> SelectionStats:
    """Compute Count, Sum, Avg, Min, Max across selected cell display values."""
    non_empty = numeric = 0
    total, low, high = 0.0, math.inf, -math.inf
    for raw in values:
        text = str(raw or "").strip()
        if not text:
            continue
        non_empty += 1
        number = parse_numeric_cell(text)
        if number is not None:
            numeric += 1
            total += number
            low, high = min(low, number), max(high, number)
    if not numeric:
        return SelectionStats(count=non_empty)
    return SelectionStats(non_empty, numeric, total, total / numeric, low, high)


def format_stat_number(val: float) -> str:
    """Format an aggregate statistic cleanly without trailing noise."""
    if abs(val - round(val)) < 1e-9 and abs(val) < 1e15:
        return str(int(round(val)))
    return f"{val:.10g}"


# ---------------------------------------------------------------------------
# Export (CSV / JSON / Markdown), one row at a time
# ---------------------------------------------------------------------------

@contextmanager
def export_file(dest_path: str) -> Iterator[TextIO]:
    """Open *dest_path* for writing; an export that fails or is cancelled leaves no partial file."""
    with open(dest_path, "w", encoding="utf-8", newline="") as stream:
        try:
            yield stream
        except BaseException:
            stream.close()
            with suppress(OSError):
                os.unlink(dest_path)
            raise


def write_json_array(stream: TextIO, records: Iterable[dict[str, Any] | list[Any]]) -> int:
    """Write flat *records* as an indented JSON array without holding them in memory."""
    count = 0
    other = json.JSONEncoder(ensure_ascii=False).encode  # with an indent it would be ten times slower
    names: dict[str, str] = {}

    def encode(value: Any) -> str:
        return encode_basestring(value) if type(value) is str else other(value)

    for count, record in enumerate(records, start=1):
        if isinstance(record, dict):
            lines = ",\n    ".join([f"{names.get(name) or names.setdefault(name, encode(name))}: {encode(value)}"
                                   for name, value in record.items()])
            text = f"{{\n    {lines}\n  }}" if lines else "{}"
        else:
            lines = ",\n    ".join(map(encode, record))
            text = f"[\n    {lines}\n  ]" if lines else "[]"
        stream.write(("[\n  " if count == 1 else ",\n  ") + text)
    stream.write("\n]" if count else "[]")
    return count


def _unique_names(header: Sequence[str]) -> list[str]:
    seen: dict[str, int] = {}
    names = []
    for index, cell in enumerate(header):
        name = cell.strip() or f"col_{index + 1}"
        seen[name] = seen.get(name, 0) + 1
        names.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    return names


def _json_records(rows: Iterable[Sequence[str]]) -> Iterator[dict[str, Any] | list[Any]]:
    """Objects named after the first row, or lists when that row has no names or is alone."""
    remaining = iter(rows)
    head = list(islice(remaining, 2))
    if len(head) < 2 or not any(cell.strip() for cell in head[0]):
        yield from map(list, chain(head, remaining))
        return
    names = _unique_names(head[0])
    for row in chain(head[1:], remaining):
        yield {name: row[index] if index < len(row) else "" for index, name in enumerate(names)}


def _markdown_line(row: Sequence[str], columns: int) -> str:
    cells = (
        cell.replace("\\", "\\\\").replace("|", "\\|").replace("\r\n", "<br>").replace("\n", "<br>")
        for cell in row)
    return "| " + " | ".join(islice(chain(cells, repeat("")), columns)) + " |\n"


def export_sheet(fmt: str, rows: Iterable[Sequence[str]], columns: int, dest_path: str) -> None:
    """Write *rows* of up to *columns* cells as ``csv``, ``json``, or ``markdown``."""
    with export_file(dest_path) as stream:
        if fmt == "csv":
            csv.writer(stream).writerows(rows)
        elif fmt == "json":
            write_json_array(stream, _json_records(rows))
        else:
            for index, row in enumerate(rows):
                stream.write(_markdown_line(row, columns))
                if index == 0:
                    stream.write("| " + " | ".join(["---"] * columns) + " |\n")


# ---------------------------------------------------------------------------
# Async workbook loader runnable
# ---------------------------------------------------------------------------

def close_reader(reader: Optional[WorkbookReader]) -> None:
    """Release *reader*; failures only matter to the log."""
    if reader is None:
        return
    try:
        reader.close()
    except Exception as exc:  # best-effort teardown; the stream may already be closed
        _log.debug("Failed to close workbook: %s", exc)


class WorkbookLoadSignals(QObject):
    #: (generation, filepath, WorkbookReader_or_None, error_or_None)
    finished = Signal(int, str, object, object)


class WorkbookLoadRunnable(QRunnable):
    """Open a workbook and parse its first sheet on a thread pool worker."""

    def __init__(
        self,
        filepath: str,
        ext: str,
        generation: int,
        *,
        cancel: Optional[threading.Event] = None,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self.signals = WorkbookLoadSignals()
        self._filepath = filepath
        self._ext = ext
        self._generation = generation
        self._cancel = cancel

    def _is_cancelled(self) -> bool:
        return self._cancel is not None and self._cancel.is_set()

    def run(self) -> None:
        if self._is_cancelled():
            return
        reader: Optional[WorkbookReader] = None
        try:
            reader = open_workbook(self._filepath, self._ext)
            if self._is_cancelled():
                close_reader(reader)
                return
            self.signals.finished.emit(self._generation, self._filepath, reader, None)
        except Exception as exc:
            close_reader(reader)
            self._report(exc)

    def _report(self, error: Exception) -> None:
        if self._is_cancelled():
            return
        try:
            self.signals.finished.emit(self._generation, self._filepath, None, error)
        except RuntimeError:  # the panel was deleted meanwhile
            _log.debug("Workbook load finished after its panel was deleted")
