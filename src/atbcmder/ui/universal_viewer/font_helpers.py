"""Pure-Python SFNT/OpenType/TTC metadata, cmap, fvar parser and optional WOFF2 decoder for FontPanel."""
from __future__ import annotations

from dataclasses import dataclass, field
import io
import logging
import struct
from typing import Optional
import unicodedata

from .font_woff import WOFF2_SIGNATURE, WOFF_SIGNATURE, woff_to_sfnt

_log = logging.getLogger(__name__)

_SFNT_SIGNATURES = frozenset({b"\x00\x01\x00\x00", b"OTTO", b"true", b"typ1"})
_TTC_SIGNATURE = b"ttcf"

# Standard OpenType variable axis display names (fallback when name table ID is missing).
KNOWN_AXIS_NAMES: dict[str, str] = {
    "wght": "Weight",
    "wdth": "Width",
    "ital": "Italic",
    "slnt": "Slant",
    "opsz": "Optical Size",
    "GRAD": "Grade",
    "CASL": "Casual",
    "CRSV": "Cursive",
    "MONO": "Monospace",
}

# Standard OpenType features exposed as toggles in FontPanel.
OPENTYPE_FEATURES: tuple[tuple[str, str, bool], ...] = (
    ("liga", "Standard Ligatures (liga)", True),
    ("dlig", "Discretionary Ligatures (dlig)", False),
    ("smcp", "Small Caps (smcp)", False),
    ("tnum", "Tabular Figures (tnum)", False),
    ("zero", "Slashed Zero (zero)", False),
    ("kern", "Kerning (kern)", True),
)


class Woff2Error(ValueError):
    """Raised when WOFF 2.0 data is corrupt or invalid."""


class Woff2UnavailableError(RuntimeError):
    """Raised when optional WOFF 2.0 decoding dependencies (fontTools/brotli) are not installed."""


@dataclass(frozen=True)
class VariableAxisInfo:
    """Metadata for a single OpenType ``fvar`` variation axis."""

    tag: str
    name: str
    min_value: float
    default_value: float
    max_value: float


@dataclass
class FontMetadata:
    """Structured OpenType/TrueType metadata parsed from SFNT binary tables."""

    sfnt_format: str = ""
    num_faces: int = 1
    num_glyphs: int = 0
    units_per_em: int = 0
    font_revision: str = ""
    bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
    ascent: int = 0
    descent: int = 0
    line_gap: int = 0
    advance_width_max: int = 0
    family: str = ""
    subfamily: str = ""
    full_name: str = ""
    postscript_name: str = ""
    version: str = ""
    copyright: str = ""
    designer: str = ""
    manufacturer: str = ""
    license: str = ""
    description: str = ""
    axes: list[VariableAxisInfo] = field(default_factory=list)
    codepoints: list[int] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)


def format_size(size_bytes: int) -> str:
    size = float(max(0, size_bytes))
    if size < 1024:
        return f"{int(size)} B"
    for unit in ("KB", "MB", "GB"):
        size /= 1024.0
        if size < 1024.0 or unit == "GB":
            return f"{size:.1f} {unit}"
    return f"{size:.1f} TB"


def decode_woff2_to_sfnt(data: bytes) -> bytes:
    """Decode WOFF 2.0 bytes into SFNT bytes using optional ``fontTools`` + ``brotli``.

    Raises:
        Woff2Error: If *data* does not start with ``wOF2`` or fails decompression.
        Woff2UnavailableError: If ``fontTools`` or ``brotli`` is not installed.
    """
    if len(data) < 48 or data[:4] != WOFF2_SIGNATURE:
        raise Woff2Error("not a valid WOFF 2.0 file")
    try:
        import brotli  # noqa: F401
        from fontTools.ttLib import woff2 as ft_woff2
    except ImportError as exc:
        raise Woff2UnavailableError(
            "WOFF2 decoding requires optional 'fonttools' and 'brotli' packages."
        ) from exc

    in_buf = io.BytesIO(data)
    out_buf = io.BytesIO()
    try:
        ft_woff2.decompress(in_buf, out_buf)
    except Exception as exc:
        raise Woff2Error(f"failed to decode WOFF2 font: {exc}") from exc
    result = out_buf.getvalue()
    if len(result) < 12:
        raise Woff2Error("decoded WOFF2 produced empty SFNT output")
    return result


def normalize_font_bytes(raw: bytes, ext_lower: str) -> bytes:
    """Unpack WOFF / WOFF2 containers to raw SFNT bytes, or return *raw* as-is for TTF/OTF/TTC."""
    if ext_lower == ".woff" or raw[:4] == WOFF_SIGNATURE:
        return woff_to_sfnt(raw)
    if ext_lower == ".woff2" or raw[:4] == WOFF2_SIGNATURE:
        return decode_woff2_to_sfnt(raw)
    return raw


def _read_fixed(data: bytes, offset: int) -> float:
    raw_val = struct.unpack_from(">i", data, offset)[0]
    return raw_val / 65536.0


def _locate_sfnt_tables(data: bytes, face_index: int = 0) -> tuple[str, int, dict[str, tuple[int, int]]]:
    """Return ``(format_label, num_faces, {tag: (offset, length)})`` for SFNT or TTC data."""
    if len(data) < 12:
        return "", 0, {}

    sig = data[:4]
    num_faces = 1
    sfnt_offset = 0

    if sig == _TTC_SIGNATURE:
        if len(data) < 16:
            return "TTC", 0, {}
        num_faces = struct.unpack_from(">I", data, 8)[0]
        if num_faces == 0 or 12 + num_faces * 4 > len(data):
            return "TTC", 0, {}
        clamped_idx = max(0, min(face_index, num_faces - 1))
        sfnt_offset = struct.unpack_from(">I", data, 12 + clamped_idx * 4)[0]
        if sfnt_offset + 12 > len(data):
            return "TTC", num_faces, {}
        sig = data[sfnt_offset : sfnt_offset + 4]
        fmt_label = "TTC (OpenType CFF)" if sig == b"OTTO" else "TTC (TrueType)"
    elif sig in _SFNT_SIGNATURES:
        fmt_label = "OpenType (CFF)" if sig == b"OTTO" else "TrueType (SFNT)"
    else:
        return "", 0, {}

    num_tables = struct.unpack_from(">H", data, sfnt_offset + 4)[0]
    dir_start = sfnt_offset + 12
    if num_tables == 0 or dir_start + num_tables * 16 > len(data):
        return fmt_label, num_faces, {}

    tables: dict[str, tuple[int, int]] = {}
    for i in range(num_tables):
        rec_off = dir_start + i * 16
        tag_bytes, _checksum, tbl_off, tbl_len = struct.unpack_from(">4sIII", data, rec_off)
        if tbl_off + tbl_len <= len(data):
            tag = tag_bytes.decode("latin-1", errors="replace")
            tables[tag] = (tbl_off, tbl_len)
    return fmt_label, num_faces, tables


def _parse_name_table(data: bytes, offset: int, length: int) -> dict[int, str]:
    """Parse SFNT ``name`` table preferring Unicode/Windows English entries."""
    if length < 6:
        return {}
    _fmt, count, str_offset = struct.unpack_from(">HHH", data, offset)
    storage_base = offset + str_offset
    if storage_base > offset + length:
        return {}

    # Track best (priority, text) per nameID; higher priority wins.
    best: dict[int, tuple[int, str]] = {}
    rec_base = offset + 6
    for i in range(count):
        rec_off = rec_base + i * 12
        if rec_off + 12 > offset + length:
            break
        platform_id, encoding_id, language_id, name_id, str_len, str_pos = struct.unpack_from(
            ">HHHHHH", data, rec_off
        )
        start = storage_base + str_pos
        end = start + str_len
        if end > offset + length or str_len == 0:
            continue
        raw_str = data[start:end]

        text = ""
        priority = 0
        if platform_id == 3 and encoding_id in (0, 1, 10):
            text = raw_str.decode("utf-16-be", errors="replace").strip("\x00 ")
            priority = 30 if language_id == 0x0409 else 20
        elif platform_id == 0:
            text = raw_str.decode("utf-16-be", errors="replace").strip("\x00 ")
            priority = 25
        elif platform_id == 1 and encoding_id == 0:
            text = raw_str.decode("mac_roman", errors="replace").strip("\x00 ")
            priority = 15 if language_id == 0 else 10
        else:
            continue

        if not text:
            continue
        prev = best.get(name_id)
        if prev is None or priority > prev[0]:
            best[name_id] = (priority, text)

    return {nid: val for nid, (_prio, val) in best.items()}


def _parse_cmap_format4(data: bytes, sub_off: int, limit: int) -> list[int]:
    if sub_off + 14 > limit:
        return []
    _fmt, sub_len, _lang, seg_count_x2 = struct.unpack_from(">HHHH", data, sub_off)
    seg_count = seg_count_x2 // 2
    if seg_count <= 0 or sub_off + sub_len > limit:
        return []

    end_codes_off = sub_off + 14
    start_codes_off = end_codes_off + seg_count_x2 + 2  # +2 for reservedPad
    id_delta_off = start_codes_off + seg_count_x2
    id_range_off = id_delta_off + seg_count_x2
    if id_range_off + seg_count_x2 > sub_off + sub_len:
        return []

    end_codes = struct.unpack_from(f">{seg_count}H", data, end_codes_off)
    start_codes = struct.unpack_from(f">{seg_count}H", data, start_codes_off)
    id_deltas = struct.unpack_from(f">{seg_count}h", data, id_delta_off)
    id_range_offsets = struct.unpack_from(f">{seg_count}H", data, id_range_off)

    codepoints: list[int] = []
    for i in range(seg_count):
        start_c = start_codes[i]
        end_c = end_codes[i]
        if start_c == 0xFFFF and end_c == 0xFFFF:
            break
        if end_c < start_c:
            continue
        delta = id_deltas[i]
        ro = id_range_offsets[i]
        if ro == 0:
            for cp in range(start_c, end_c + 1):
                if (cp + delta) & 0xFFFF != 0:
                    codepoints.append(cp)
        else:
            ro_pos = id_range_off + i * 2
            for cp in range(start_c, end_c + 1):
                gid_off = ro_pos + ro + (cp - start_c) * 2
                if gid_off + 2 <= sub_off + sub_len:
                    gid = struct.unpack_from(">H", data, gid_off)[0]
                    if gid != 0 and ((gid + delta) & 0xFFFF) != 0:
                        codepoints.append(cp)
    return codepoints


def _parse_cmap_format12(data: bytes, sub_off: int, limit: int) -> list[int]:
    if sub_off + 16 > limit:
        return []
    _fmt, _res, sub_len, _lang, num_groups = struct.unpack_from(">HHIII", data, sub_off)
    if sub_off + sub_len > limit:
        return []

    codepoints: list[int] = []
    pos = sub_off + 16
    max_groups = min(num_groups, (sub_off + sub_len - pos) // 12)
    for _ in range(max_groups):
        start_c, end_c, start_gid = struct.unpack_from(">III", data, pos)
        pos += 12
        if end_c < start_c or start_c > 0x10FFFF:
            continue
        clamped_end = min(end_c, 0x10FFFF)
        # Guard against pathological ranges in corrupt fonts.
        if clamped_end - start_c > 65536 and start_gid == 0:
            continue
        for cp in range(start_c, clamped_end + 1):
            if start_gid + (cp - start_c) != 0:
                codepoints.append(cp)
                if len(codepoints) >= 131072:
                    return codepoints
    return codepoints


def _parse_cmap_table(data: bytes, offset: int, length: int) -> list[int]:
    """Extract sorted printable Unicode codepoints from the SFNT ``cmap`` table."""
    if length < 4:
        return []
    _ver, num_tables = struct.unpack_from(">HH", data, offset)
    limit = offset + length

    # Collect candidate subtables with preference scores (format 12 > format 4).
    candidates: list[tuple[int, int, int]] = []
    for i in range(num_tables):
        rec_off = offset + 4 + i * 8
        if rec_off + 8 > limit:
            break
        plat_id, enc_id, sub_rel = struct.unpack_from(">HHI", data, rec_off)
        sub_off = offset + sub_rel
        if sub_off + 2 > limit:
            continue
        sub_fmt = struct.unpack_from(">H", data, sub_off)[0]
        if sub_fmt == 12 and ((plat_id == 3 and enc_id == 10) or (plat_id == 0 and enc_id >= 4)):
            candidates.append((100, sub_fmt, sub_off))
        elif sub_fmt == 4 and ((plat_id == 3 and enc_id == 1) or (plat_id == 0 and enc_id in (3, 4))):
            candidates.append((80, sub_fmt, sub_off))
        elif sub_fmt == 12:
            candidates.append((60, sub_fmt, sub_off))
        elif sub_fmt == 4:
            candidates.append((40, sub_fmt, sub_off))

    candidates.sort(key=lambda item: item[0], reverse=True)
    for _score, sub_fmt, sub_off in candidates:
        raw_cps = (
            _parse_cmap_format12(data, sub_off, limit)
            if sub_fmt == 12
            else _parse_cmap_format4(data, sub_off, limit)
        )
        if raw_cps:
            filtered = sorted(
                {cp for cp in raw_cps if 0x20 <= cp <= 0x10FFFF and not (0xD800 <= cp <= 0xDFFF)}
            )
            if filtered:
                return filtered
    return []


def _parse_fvar_table(
    data: bytes, offset: int, length: int, names: dict[int, str]
) -> list[VariableAxisInfo]:
    """Parse OpenType ``fvar`` variable axes."""
    if length < 16:
        return []
    _major, _minor, axes_off, _res, axis_count, axis_size = struct.unpack_from(">HHHHHH", data, offset)
    if axis_size < 20 or axis_count == 0:
        return []
    axes: list[VariableAxisInfo] = []
    base = offset + axes_off
    for i in range(axis_count):
        pos = base + i * axis_size
        if pos + 20 > offset + length:
            break
        tag_bytes = data[pos : pos + 4]
        tag = tag_bytes.decode("latin-1", errors="replace")
        min_val = _read_fixed(data, pos + 4)
        def_val = _read_fixed(data, pos + 8)
        max_val = _read_fixed(data, pos + 12)
        _flags, name_id = struct.unpack_from(">HH", data, pos + 16)
        axis_name = names.get(name_id) or KNOWN_AXIS_NAMES.get(tag) or tag
        if max_val > min_val:
            axes.append(
                VariableAxisInfo(
                    tag=tag,
                    name=axis_name,
                    min_value=round(min_val, 3),
                    default_value=round(def_val, 3),
                    max_value=round(max_val, 3),
                )
            )
    return axes


def parse_sfnt_metadata(raw_bytes: bytes, face_index: int = 0) -> FontMetadata:
    """Parse OpenType/TrueType metadata, variable axes, and Unicode cmap with zero extra dependencies."""
    fmt_label, num_faces, tables = _locate_sfnt_tables(raw_bytes, face_index=face_index)
    meta = FontMetadata(
        sfnt_format=fmt_label,
        num_faces=num_faces,
        tables=sorted(tables.keys()),
    )
    if not tables:
        return meta

    names: dict[int, str] = {}
    if "name" in tables:
        off, length = tables["name"]
        names = _parse_name_table(raw_bytes, off, length)
        meta.copyright = names.get(0, "")
        meta.family = names.get(16) or names.get(1, "")
        meta.subfamily = names.get(17) or names.get(2, "")
        meta.full_name = names.get(4, "")
        meta.version = names.get(5, "")
        meta.postscript_name = names.get(6, "")
        meta.manufacturer = names.get(8, "")
        meta.designer = names.get(9, "")
        meta.description = names.get(10, "")
        meta.license = names.get(13, "")

    if "head" in tables:
        off, length = tables["head"]
        if length >= 44:
            rev = _read_fixed(raw_bytes, off + 4)
            meta.font_revision = f"{rev:.3f}"
            meta.units_per_em = struct.unpack_from(">H", raw_bytes, off + 18)[0]
            x_min, y_min, x_max, y_max = struct.unpack_from(">hhhh", raw_bytes, off + 36)
            meta.bbox = (x_min, y_min, x_max, y_max)

    if "hhea" in tables:
        off, length = tables["hhea"]
        if length >= 12:
            ascent, descent, line_gap, adv_max = struct.unpack_from(">hhhH", raw_bytes, off + 4)
            meta.ascent = ascent
            meta.descent = descent
            meta.line_gap = line_gap
            meta.advance_width_max = adv_max

    if "maxp" in tables:
        off, length = tables["maxp"]
        if length >= 6:
            meta.num_glyphs = struct.unpack_from(">H", raw_bytes, off + 4)[0]

    if "fvar" in tables:
        off, length = tables["fvar"]
        meta.axes = _parse_fvar_table(raw_bytes, off, length, names)

    if "cmap" in tables:
        off, length = tables["cmap"]
        meta.codepoints = _parse_cmap_table(raw_bytes, off, length)

    return meta


def build_sfnt(tables: dict[str, bytes]) -> bytes:
    """A font file made of *tables*, for reading their metadata."""
    offset = 12 + 16 * len(tables)
    directory, body = struct.pack(">I4H", 0x00010000, len(tables), 0, 0, 0), b""
    for tag, data in tables.items():
        directory += struct.pack(">4s3I", tag.encode("latin-1"), 0, offset + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    return directory + body


def rename_family(sfnt: bytes, family: str) -> Optional[bytes]:
    """A copy of a font in which its only name is *family*; None if that is not possible.

    Two fonts with the same name cannot be told apart by the font system.
    """
    if sfnt[:4] not in _SFNT_SIGNATURES or len(sfnt) < 12:
        return None
    postscript = family.replace(" ", "-")
    records, strings = b"", b""
    values = {1: family, 2: "Regular", 3: postscript, 4: family, 6: postscript}
    for name_id, value in values.items():
        encoded = value.encode("utf-16-be")
        records += struct.pack(">6H", 3, 1, 0x409, name_id, len(encoded), len(strings))
        strings += encoded
    table = struct.pack(">3H", 0, len(values), 6 + len(records)) + records + strings
    table += b"\0" * (-len(table) % 4)

    result = bytearray(sfnt)
    result += b"\0" * (-len(result) % 4)
    for entry in range(12, min(12 + struct.unpack_from(">H", sfnt, 4)[0] * 16, len(sfnt) - 15), 16):
        if result[entry:entry + 4] == b"name":
            checksum = sum(struct.unpack(f">{len(table) // 4}I", table)) & 0xFFFFFFFF
            struct.pack_into(">3I", result, entry + 4, checksum, len(result), len(table))
            return bytes(result + table)
    return None


def format_codepoint(cp: int) -> str:
    """Format a Unicode codepoint as ``U+XXXX``."""
    return f"U+{cp:04X}"


def describe_codepoint(cp: int) -> str:
    """Return the Unicode character name (or category label) for *cp*."""
    try:
        ch = chr(cp)
        return unicodedata.name(ch)
    except ValueError:
        try:
            return unicodedata.category(chr(cp))
        except ValueError:
            return ""


def filter_codepoints(codepoints: list[int], query: str) -> list[int]:
    """Filter *codepoints* by literal character, hex codepoint (``U+0041`` / ``0041``), or Unicode name."""
    q = query.strip()
    if not q:
        return codepoints
    if len(q) == 1:
        cp_val = ord(q)
        return [cp for cp in codepoints if cp == cp_val or q.lower() in describe_codepoint(cp).lower()]

    q_upper = q.upper()
    hex_target: Optional[int] = None
    if q_upper.startswith("U+"):
        try:
            hex_target = int(q_upper[2:], 16)
        except ValueError:
            hex_target = None
    elif all(c in "0123456789ABCDEF" for c in q_upper) and 2 <= len(q_upper) <= 6:
        try:
            hex_target = int(q_upper, 16)
        except ValueError:
            hex_target = None

    matches: list[int] = []
    for cp in codepoints:
        if hex_target is not None and (cp == hex_target or q_upper.removeprefix("U+") in f"{cp:04X}"):
            matches.append(cp)
        elif q_upper in describe_codepoint(cp).upper():
            matches.append(cp)
    return matches
