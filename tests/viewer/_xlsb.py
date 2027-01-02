"""Writes a minimal .xlsb workbook; no library in the test environment can create one."""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

_BOOK_END, _BUNDLE_BEGIN, _BUNDLE_END, _BUNDLE_SHEET = 0x84, 0x8F, 0x90, 0x9C
_DATA_BEGIN, _DATA_END, _DIMENSION = 0x91, 0x92, 0x94
_ROW, _CELL_REAL, _CELL_TEXT = 0x00, 0x05, 0x06


def _varint(value: int) -> bytes:
    out = bytearray()
    while value >= 0x80:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _record(kind: int, data: bytes = b"") -> bytes:
    return _varint(kind) + _varint(len(data)) + data


def _text(value: str) -> bytes:
    return struct.pack("<I", len(value)) + value.encode("utf-16-le")


def write_xlsb(path: Path, sheets: dict[str, list[list[str | float]]]) -> None:
    """Write *sheets* (name to rows) to *path*."""
    relations = []
    bundle = _record(_BUNDLE_BEGIN)
    with zipfile.ZipFile(path, "w") as archive:
        for number, (name, rows) in enumerate(sheets.items(), start=1):
            bundle += _record(
                _BUNDLE_SHEET, struct.pack("<II", 0, number) + _text(f"rId{number}") + _text(name))
            relations.append(
                f'<Relationship Id="rId{number}" Target="worksheets/sheet{number}.bin" Type="http://'
                'schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>')
            width = max(map(len, rows))
            data = _record(_DIMENSION, struct.pack("<IIII", 0, len(rows) - 1, 0, width - 1))
            data += _record(_DATA_BEGIN)
            for row_index, row in enumerate(rows):
                data += _record(_ROW, struct.pack("<I", row_index) + bytes(13))
                for column, cell in enumerate(row):
                    position = struct.pack("<II", column, 0)
                    if isinstance(cell, str):
                        data += _record(_CELL_TEXT, position + _text(cell))
                    else:
                        data += _record(_CELL_REAL, position + struct.pack("<d", cell))
            archive.writestr(f"xl/worksheets/sheet{number}.bin", data + _record(_DATA_END))
        archive.writestr("xl/workbook.bin", bundle + _record(_BUNDLE_END) + _record(_BOOK_END))
        archive.writestr(
            "xl/_rels/workbook.bin.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/'
            f'2006/relationships">{"".join(relations)}</Relationships>')
