"""Modular helpers for SpreadsheetPanel: numeric selection statistics, sort/filter, CSV/JSON/MD export, and async workbook loading."""
from __future__ import annotations

import csv
import json
import logging
import math
import re
import threading
from dataclasses import dataclass
from typing import Any, Iterable, Optional, Sequence

from PySide6.QtCore import QObject, QRunnable, Signal

from .office_odf import OdsSheetData, parse_ods_workbook

_log = logging.getLogger(__name__)
_NUM_CLEAN_RE = re.compile(r"[\s,$€£¥%]")


# ---------------------------------------------------------------------------
# Selection statistics
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SelectionStats:
    """Live aggregate statistics for a spreadsheet cell selection."""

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
    non_empty = 0
    nums: list[float] = []
    for raw in values:
        s = str(raw or "").strip()
        if not s:
            continue
        non_empty += 1
        num = parse_numeric_cell(s)
        if num is not None:
            nums.append(num)
    if not nums:
        return SelectionStats(count=non_empty, numeric_count=0)
    total = sum(nums)
    return SelectionStats(
        count=non_empty,
        numeric_count=len(nums),
        total=total,
        avg=total / len(nums),
        min_val=min(nums),
        max_val=max(nums),
    )


def format_stat_number(val: float) -> str:
    """Format an aggregate statistic cleanly without trailing noise."""
    if abs(val - round(val)) < 1e-9 and abs(val) < 1e15:
        return str(int(round(val)))
    return f"{val:.4g}"


# ---------------------------------------------------------------------------
# Sorting & filtering helpers
# ---------------------------------------------------------------------------

def sort_rows(
    rows: list[list[str]],
    col: int,
    *,
    ascending: bool = True,
    keep_header_row: bool = True,
) -> list[list[str]]:
    """Sort *rows* by column *col* using numeric order when possible, else case-insensitive text."""
    if not rows or col < 0:
        return list(rows)
    header: list[list[str]] = rows[:1] if (keep_header_row and len(rows) > 1) else []
    body = rows[1:] if header else list(rows)

    def _key(row: list[str]) -> tuple[int, float, str]:
        val = row[col] if col < len(row) else ""
        stripped = val.strip()
        if not stripped:
            return (2, 0.0, "")
        num = parse_numeric_cell(stripped)
        if num is not None:
            return (0, num, stripped.lower())
        return (1, 0.0, stripped.lower())

    body.sort(key=_key, reverse=not ascending)
    return header + body


def filter_rows(
    rows: list[list[str]],
    query: str,
    *,
    col: int = -1,
    keep_header_row: bool = True,
) -> list[list[str]]:
    """Filter *rows* keeping those where *query* matches (case-insensitive) in *col* or any column."""
    q = query.strip().lower()
    if not q or not rows:
        return list(rows)
    header: list[list[str]] = rows[:1] if keep_header_row else []
    body = rows[1:] if keep_header_row else rows
    matched: list[list[str]] = []
    for row in body:
        if col >= 0:
            cell = row[col] if col < len(row) else ""
            if q in cell.lower():
                matched.append(row)
        else:
            if any(q in cell.lower() for cell in row):
                matched.append(row)
    return header + matched


# ---------------------------------------------------------------------------
# Export helpers (CSV / JSON / Markdown)
# ---------------------------------------------------------------------------

def export_rows_csv(rows: Sequence[Sequence[str]], dest_path: str) -> None:
    """Write *rows* as UTF-8 CSV to *dest_path*."""
    with open(dest_path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        for row in rows:
            writer.writerow(row)


def export_rows_json(rows: Sequence[Sequence[str]], dest_path: str) -> None:
    """Write *rows* as pretty-printed JSON (list of dicts when header row exists, else list of lists)."""
    if not rows:
        payload: Any = []
    elif len(rows) >= 2 and rows[0] and any(h.strip() for h in rows[0]):
        raw_headers = [h.strip() or f"col_{i + 1}" for i, h in enumerate(rows[0])]
        # Disambiguate duplicate headers cleanly
        seen: dict[str, int] = {}
        headers: list[str] = []
        for h in raw_headers:
            cnt = seen.get(h, 0)
            seen[h] = cnt + 1
            headers.append(h if cnt == 0 else f"{h}_{cnt + 1}")
        records: list[dict[str, str]] = []
        for row in rows[1:]:
            rec: dict[str, str] = {}
            for i, key in enumerate(headers):
                rec[key] = row[i] if i < len(row) else ""
            records.append(rec)
        payload = records
    else:
        payload = [list(r) for r in rows]

    with open(dest_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)


def _escape_md_cell(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\r\n", "<br>").replace("\n", "<br>")


def export_rows_markdown(rows: Sequence[Sequence[str]], dest_path: str) -> None:
    """Write *rows* as a GitHub-Flavored Markdown pipe table to *dest_path*."""
    if not rows:
        with open(dest_path, "w", encoding="utf-8") as fh:
            fh.write("")
        return
    col_count = max((len(r) for r in rows), default=0)
    if col_count == 0:
        with open(dest_path, "w", encoding="utf-8") as fh:
            fh.write("")
        return

    def _pad(row: Sequence[str]) -> list[str]:
        return [_escape_md_cell(row[i] if i < len(row) else "") for i in range(col_count)]

    lines: list[str] = []
    header = _pad(rows[0])
    lines.append("| " + " | ".join(header) + " |")
    lines.append("| " + " | ".join(["---"] * col_count) + " |")
    for row in rows[1:]:
        lines.append("| " + " | ".join(_pad(row)) + " |")

    with open(dest_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# Async workbook loader runnable
# ---------------------------------------------------------------------------

@dataclass
class WorkbookLoadPayload:
    """Background workbook open result passed back to the GUI thread."""

    kind: str  # "xlsx" | "xls" | "ods"
    wb: Any = None
    formula_wb: Any = None
    xls_book: Any = None
    ods_sheets: Optional[list[OdsSheetData]] = None


def close_workbook_payload(payload: Optional[WorkbookLoadPayload]) -> None:
    """Safely release file handles owned by an unused/stale :class:`WorkbookLoadPayload`."""
    if payload is None:
        return
    for wb in (payload.wb, payload.formula_wb):
        if wb is not None:
            try:
                wb.close()
            except Exception as exc:  # best-effort teardown of stale openpyxl workbook handle
                _log.debug("Failed to close stale workbook handle: %s", exc)
    if payload.xls_book is not None:
        try:
            payload.xls_book.release_resources()
        except Exception as exc:  # best-effort teardown of stale xlrd workbook handle
            _log.debug("Failed to release stale XLS workbook handle: %s", exc)


class WorkbookLoadSignals(QObject):
    #: (generation, filepath, WorkbookLoadPayload_or_None, error_or_None)
    finished = Signal(int, str, object, object)


class WorkbookLoadRunnable(QRunnable):
    """Open an XLSX/XLSM/XLS/ODS workbook on a background thread pool worker."""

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
        payload: Optional[WorkbookLoadPayload] = None
        try:
            if self._ext in (".xlsx", ".xlsm", ".xltx", ".xltm"):
                import openpyxl
                wb = openpyxl.load_workbook(self._filepath, read_only=True, data_only=True)
                formula_wb = None
                try:
                    formula_wb = openpyxl.load_workbook(self._filepath, read_only=True, data_only=False)
                except Exception:
                    formula_wb = None
                payload = WorkbookLoadPayload(kind="xlsx", wb=wb, formula_wb=formula_wb)
            elif self._ext in (".xls", ".xlt"):
                import xlrd
                book = xlrd.open_workbook(self._filepath)
                payload = WorkbookLoadPayload(kind="xls", xls_book=book)
            elif self._ext == ".ods":
                sheets = parse_ods_workbook(self._filepath)
                payload = WorkbookLoadPayload(kind="ods", ods_sheets=sheets)
            else:
                if not self._is_cancelled():
                    self.signals.finished.emit(self._generation, self._filepath, None, f"Unsupported workbook: {self._ext}")
                return
            if self._is_cancelled():
                close_workbook_payload(payload)
                return
            try:
                self.signals.finished.emit(self._generation, self._filepath, payload, None)
            except RuntimeError:
                close_workbook_payload(payload)
        except Exception as exc:
            close_workbook_payload(payload)
            if not self._is_cancelled():
                self.signals.finished.emit(self._generation, self._filepath, None, exc)
