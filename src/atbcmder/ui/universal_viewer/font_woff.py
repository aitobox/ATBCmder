"""WOFF 1.0 → SFNT (TrueType/OpenType) conversion with the standard library.

Core Text cannot load ``.woff`` files directly.  A WOFF 1.0 file is an SFNT
whose tables are individually zlib-compressed, so it can be rebuilt in memory
and handed to ``QFontDatabase.addApplicationFontFromData``.  WOFF 2.0 uses
Brotli and a transformed glyf table, which needs third-party code.
"""
from __future__ import annotations

import struct
import zlib

WOFF_SIGNATURE = b"wOFF"
WOFF2_SIGNATURE = b"wOF2"
_HEADER = struct.Struct(">4sIIHHIHHIIIII")
_DIR_ENTRY = struct.Struct(">4sIIII")
#: Refuse absurd table sizes (a font table above this is not a real font).
MAX_TABLE_BYTES = 64 * 1024 * 1024


class WoffError(ValueError):
    """The data is not a valid WOFF 1.0 font."""


def woff_to_sfnt(data: bytes) -> bytes:
    """Return the SFNT bytes encoded in the WOFF 1.0 *data*."""
    if len(data) < _HEADER.size or data[:4] != WOFF_SIGNATURE:
        raise WoffError("not a WOFF 1.0 file")
    (_sig, flavor, length, num_tables, _reserved, _total_sfnt, _major, _minor,
     _meta_off, _meta_len, _meta_orig, _priv_off, _priv_len) = _HEADER.unpack_from(data)
    if length != len(data) or num_tables == 0:
        raise WoffError("corrupt WOFF header")

    tables: list[tuple[bytes, int, bytes]] = []
    pos = _HEADER.size
    for _ in range(num_tables):
        if pos + _DIR_ENTRY.size > len(data):
            raise WoffError("truncated WOFF table directory")
        tag, offset, comp_len, orig_len, checksum = _DIR_ENTRY.unpack_from(data, pos)
        pos += _DIR_ENTRY.size
        if orig_len > MAX_TABLE_BYTES or comp_len > orig_len or offset + comp_len > len(data):
            raise WoffError(f"corrupt WOFF table {tag!r}")
        chunk = data[offset:offset + comp_len]
        if comp_len < orig_len:
            try:
                chunk = zlib.decompress(chunk)
            except zlib.error as exc:
                raise WoffError(f"cannot decompress table {tag!r}: {exc}") from exc
        if len(chunk) != orig_len:
            raise WoffError(f"table {tag!r} has the wrong length")
        tables.append((tag, checksum, chunk))

    # SFNT offset table + table records, then 4-byte aligned table data.
    entry_selector = max(0, num_tables.bit_length() - 1)
    search_range = (1 << entry_selector) * 16
    out = bytearray(struct.pack(">IHHHH", flavor, num_tables, search_range,
                                entry_selector, num_tables * 16 - search_range))
    data_offset = 12 + 16 * num_tables
    records = bytearray()
    body = bytearray()
    for tag, checksum, chunk in sorted(tables, key=lambda t: t[0]):
        records += struct.pack(">4sIII", tag, checksum, data_offset + len(body), len(chunk))
        body += chunk
        body += b"\0" * (-len(chunk) % 4)
    out += records
    out += body
    return bytes(out)
