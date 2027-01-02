"""Streams the formulas of one worksheet out of an .xlsx file.

Only the first rows are needed, so this reads the sheet's XML directly: loading the
workbook with openpyxl scans every sheet in full before returning the first cell.
"""
from __future__ import annotations

import posixpath
import re
import zipfile
from typing import IO, Any, Callable, Iterator, Optional

import defusedxml.ElementTree as ET

Formulas = dict[tuple[int, int], str]

#: Limit for the small index parts read whole (workbook.xml and its relationships).
MAX_INDEX_BYTES = 8 * 1024 * 1024


_CELL_REFERENCE_RE = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _read_index(archive: zipfile.ZipFile, name: str) -> Any:
    with archive.open(name) as part:
        data = part.read(MAX_INDEX_BYTES + 1)
    if len(data) > MAX_INDEX_BYTES:
        raise ValueError(f"{name} is too large")
    return ET.fromstring(data)


def _relationships(archive: zipfile.ZipFile, part: str) -> dict[str, tuple[str, str]]:
    """Relationship id -> (kind, target path) for *part* ("" for the package itself)."""
    folder, name = posixpath.split(part)
    root = _read_index(archive, posixpath.join(folder, "_rels", f"{name}.rels"))
    found: dict[str, tuple[str, str]] = {}
    for node in root:
        target = node.get("Target", "")
        path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(
            posixpath.join(folder, target))
        found[node.get("Id", "")] = (node.get("Type", "").rsplit("/", 1)[-1], path)
    return found


def _sheet_part(archive: zipfile.ZipFile, sheet_name: str) -> Optional[str]:
    book = next((path for kind, path in _relationships(archive, "").values()
                 if kind == "officeDocument"), "xl/workbook.xml")
    targets = _relationships(archive, book)
    for node in _read_index(archive, book).iter():
        if _local(node.tag) == "sheet" and node.get("name") == sheet_name:
            for key, value in node.attrib.items():
                if _local(key) == "id" and key.startswith("{"):
                    return targets.get(value, ("", ""))[1] or None
    return None


def parse_cell_reference(reference: str) -> Optional[tuple[int, int]]:
    """Turn ``B3`` into zero-based ``(2, 1)``."""
    match = _CELL_REFERENCE_RE.fullmatch(reference)
    if match is None:
        return None
    column = 0
    for char in match.group(1):
        column = column * 26 + ord(char) - 64
    return int(match.group(2)) - 1, column - 1


def _formula_nodes(stream: IO[bytes], max_rows: int, check: Callable[[], None]) -> Iterator[Any]:
    """Yield the ``<f>`` elements of the first *max_rows* rows.

    lxml filters the elements in C. A Python loop over every cell would keep the
    interpreter lock busy and make the table on show stutter.
    """
    from lxml import etree

    rows = etree.iterparse(
        stream, events=("end",), tag="{*}row", resolve_entities=False, no_network=True,
        load_dtd=False, huge_tree=False)
    for count, (_event, row) in enumerate(rows, start=1):
        if count % 32 == 1:
            check()
        yield from row.iterfind("{*}c/{*}f")
        row.clear()
        while row.getprevious() is not None:
            del row.getparent()[0]
        if count >= max_rows:
            return


def _shift_shared_formula(formula: str, origin: str, reference: str) -> str:
    """Move a shared formula from its first cell *origin* to *reference*."""
    try:
        from openpyxl.formula.translate import Translator

        return Translator(formula, origin=origin).translate_formula(reference)
    except Exception:  # openpyxl is missing or cannot parse it; show the master formula
        return formula


def read_ooxml_formulas(
    filepath: str, sheet_name: str, *, max_rows: int, check: Callable[[], None]
) -> Formulas:
    """Formulas in the first *max_rows* rows by zero-based (row, column).

    *check* is called regularly and may raise to stop early.
    """
    formulas: Formulas = {}
    shared: dict[str, tuple[str, str]] = {}
    with zipfile.ZipFile(filepath) as archive:
        part = _sheet_part(archive, sheet_name)
        if part is None:
            return formulas
        with archive.open(part) as stream:
            for node in _formula_nodes(stream, max_rows, check):
                reference = node.getparent().get("r", "")
                position = parse_cell_reference(reference)
                if position is None or position[0] >= max_rows:
                    continue
                formula = f"={node.text}" if node.text else ""
                if node.get("t") == "shared":
                    group = node.get("si", "")
                    if formula:
                        shared[group] = (formula, reference)
                    elif group in shared:
                        formula = _shift_shared_formula(*shared[group], reference)
                if formula:
                    formulas[position] = formula
    return formulas
