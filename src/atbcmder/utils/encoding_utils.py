"""Text encoding detection, codec resolution, and display name normalization utilities."""
from __future__ import annotations

import logging
import re
from typing import Any

#: Bytes checked for ASCII and UTF-8, which costs next to nothing.
SAMPLE_BYTES = 64 * 1024
#: Bytes handed to the statistical detector, starting near the first non-ASCII byte.
DETECT_BYTES = 16 * 1024

_log = logging.getLogger(__name__)

# Mapping from UI display encoding names (and common aliases) to Python codec names
ENCODING_CODEC_MAP: dict[str, str] = {
    "UTF-8": "utf-8",
    "UTF-8 with BOM": "utf-8-sig",
    "GB18030": "gb18030",
    "GBK": "gbk",
    "GB2312": "gb18030",
    "Big5": "big5",
    "Big5-HKSCS": "big5hkscs",
    "Shift-JIS": "cp932",
    "CP932": "cp932",
    "EUC-JP": "euc_jp",
    "EUC-KR": "cp949",
    "CP949": "cp949",
    "Windows-1251": "cp1251",
    "Windows-1252": "cp1252",
    "ISO-8859-1": "latin1",
    "KOI8-R": "koi8-r",
    "ASCII": "ascii",
    "UTF-16 LE": "utf-16-le",
    "UTF-16 BE": "utf-16-be",
    "UTF-16": "utf-16",
    "UTF-32 LE": "utf-32-le",
    "UTF-32 BE": "utf-32-be",
}

# Mapping from lowercased codec/alias names to canonical UI display names
_CODEC_TO_DISPLAY: dict[str, str] = {
    "utf-8": "UTF-8",
    "utf8": "UTF-8",
    "utf_8": "UTF-8",
    "utf-8-sig": "UTF-8 with BOM",
    "utf_8_sig": "UTF-8 with BOM",
    "utf-8 with bom": "UTF-8 with BOM",
    "ascii": "UTF-8",
    "us-ascii": "UTF-8",
    "gb18030": "GB18030",
    "gb2312": "GB18030",
    "gbk": "GBK",
    "cp936": "GB18030",
    "big5": "Big5",
    "big5hkscs": "Big5",
    "big5-hkscs": "Big5",
    "cp950": "Big5",
    "shift_jis": "Shift-JIS",
    "shift-jis": "Shift-JIS",
    "shift_jis_2004": "Shift-JIS",
    "cp932": "Shift-JIS",
    "euc_jp": "EUC-JP",
    "euc-jp": "EUC-JP",
    "euc_jis_2004": "EUC-JP",
    "euc_kr": "EUC-KR",
    "euc-kr": "EUC-KR",
    "cp949": "EUC-KR",
    "windows-1252": "Windows-1252",
    "cp1252": "Windows-1252",
    "windows-1251": "Windows-1251",
    "cp1251": "Windows-1251",
    "iso-8859-1": "ISO-8859-1",
    "iso8859-1": "ISO-8859-1",
    "latin1": "ISO-8859-1",
    "latin-1": "ISO-8859-1",
    "utf-16-le": "UTF-16 LE",
    "utf_16_le": "UTF-16 LE",
    "utf-16 le": "UTF-16 LE",
    "utf-16-be": "UTF-16 BE",
    "utf_16_be": "UTF-16 BE",
    "utf-16 be": "UTF-16 BE",
    "utf-16": "UTF-16 LE",
    "utf-32-le": "UTF-32 LE",
    "utf-32-be": "UTF-32 BE",
}

# Mapping from chardet CJK encoding names to preferred Python superset codecs
_CJK_CANDIDATE_MAP: dict[str, tuple[str, str]] = {
    "gb18030": ("gb18030", "GB18030"),
    "gbk": ("gb18030", "GB18030"),
    "gb2312": ("gb18030", "GB18030"),
    "cp936": ("gb18030", "GB18030"),
    "big5": ("big5", "Big5"),
    "big5hkscs": ("big5", "Big5"),
    "cp950": ("big5", "Big5"),
    "shift_jis": ("cp932", "Shift-JIS"),
    "shift-jis": ("cp932", "Shift-JIS"),
    "shift_jis_2004": ("cp932", "Shift-JIS"),
    "cp932": ("cp932", "Shift-JIS"),
    "euc-jp": ("euc_jp", "EUC-JP"),
    "euc_jp": ("euc_jp", "EUC-JP"),
    "euc_jis_2004": ("euc_jp", "EUC-JP"),
    "euc-kr": ("cp949", "EUC-KR"),
    "euc_kr": ("cp949", "EUC-KR"),
    "cp949": ("cp949", "EUC-KR"),
}

_LATIN_MOJIBAKE_RE = re.compile(
    r"[A-Za-z][^\x00-\x7F][A-Za-z]|[A-Za-z][^\x00-\x7F]|[^\x00-\x7F][A-Za-z]"
)
_NON_ASCII_BYTE_RE = re.compile(rb"[\x80-\xff]")
_NON_ASCII_RUN_RE = re.compile(r"[^\x00-\x7F]{2,}")


def resolve_codec_name(encoding: str | None) -> str:
    """Resolve a UI display encoding name or alias to a Python codec name."""
    if not encoding:
        return "utf-8"
    clean = encoding.replace(" ▾", "").strip()
    if clean in ENCODING_CODEC_MAP:
        return ENCODING_CODEC_MAP[clean]
    lower = clean.lower()
    for disp, codec in ENCODING_CODEC_MAP.items():
        if disp.lower() == lower:
            return codec
    if lower in ("ascii", "us-ascii"):
        return "utf-8"
    return lower


def format_display_encoding(encoding: str | None, preserve_bom: bool = True) -> str:
    """Normalize a codec or encoding name to its canonical UI display label."""
    if not encoding:
        return "UTF-8"
    clean = encoding.replace(" ▾", "").strip()
    if clean in ENCODING_CODEC_MAP:
        if not preserve_bom and clean == "UTF-8 with BOM":
            return "UTF-8"
        return clean
    lower = clean.lower()
    mapped = _CODEC_TO_DISPLAY.get(lower)
    if mapped:
        if not preserve_bom and mapped == "UTF-8 with BOM":
            return "UTF-8"
        return mapped
    return clean.upper()


def _try_strict_decode(data: bytes, codec: str) -> str | None:
    """Attempt strict decoding, tolerating an incomplete multi-byte char at the very end."""
    try:
        return data.decode(codec)
    except UnicodeDecodeError as err:
        if err.end == len(data) and err.start >= 4 and (len(data) - err.start) <= 3:
            try:
                return data[: err.start].decode(codec)
            except UnicodeDecodeError:
                return None
        return None
    except LookupError:
        return None


def _analyze_gb18030_bytes(data: bytes) -> tuple[bool, int, int, int]:
    """Analyze byte structure under GB18030/GBK.

    Returns (is_valid, high_high_pairs, high_ascii_pairs, primary_gb_pairs).
    """
    i = 0
    n = len(data)
    hh = 0
    ha = 0
    primary = 0
    while i < n:
        b = data[i]
        if b < 0x80:
            i += 1
            continue
        # 4-byte GB18030 sequence
        if (
            i + 3 < n
            and 0x81 <= b <= 0xFE
            and 0x30 <= data[i + 1] <= 0x39
            and 0x81 <= data[i + 2] <= 0xFE
            and 0x30 <= data[i + 3] <= 0x39
        ):
            hh += 1
            primary += 1
            i += 4
            continue
        # 2-byte GBK sequence
        if i + 1 < n and 0x81 <= b <= 0xFE:
            t = data[i + 1]
            if 0x80 <= t <= 0xFE:
                hh += 1
                if 0x81 <= b <= 0xD7:
                    primary += 1
                i += 2
                continue
            if 0x40 <= t <= 0x7E:
                ha += 1
                if 0x81 <= b <= 0xD7:
                    primary += 1
                i += 2
                continue
        # Tolerate 1 trailing lead byte at the end of a larger sample slice
        if i == n - 1 and n >= 8 and 0x81 <= b <= 0xFE:
            break
        return False, 0, 0, 0
    return True, hh, ha, primary


def _is_plausible_cjk_text(text: str) -> bool:
    """Return True if decoded text has genuine CJK/multibyte content rather than Latin mojibake."""
    cjk_count = 0
    for ch in text:
        cp = ord(ch)
        if (
            0x4E00 <= cp <= 0x9FFF       # CJK Unified Ideographs
            or 0x3400 <= cp <= 0x4DBF    # CJK Ext A
            or 0x20000 <= cp <= 0x2FA1F  # CJK Ext B-F
            or 0x3000 <= cp <= 0x30FF    # CJK Punctuation, Hiragana, Katakana
            or 0xAC00 <= cp <= 0xD7AF    # Hangul Syllables
            or 0xFF00 <= cp <= 0xFFEF    # Halfwidth and Fullwidth Forms
            or 0x2500 <= cp <= 0x259F    # Box Drawing and Block Elements (e.g. ▓)
        ):
            cjk_count += 1

    if cjk_count == 0:
        return False

    latin_mojibake = len(_LATIN_MOJIBAKE_RE.findall(text))
    multichar_runs = len(_NON_ASCII_RUN_RE.findall(text))
    if multichar_runs == 0 and latin_mojibake > 0:
        return False
    if latin_mojibake > cjk_count * 0.5:
        return False
    return True


def _guess_utf16_without_bom(sample: bytes) -> tuple[str, str] | None:
    """Recognize UTF-16 text by its zero bytes, which sit on one side of each pair."""
    head = sample[:4096]
    head = head[:len(head) - len(head) % 2]
    pairs = len(head) // 2
    if pairs < 4 or b"\0" not in head:
        return None
    high_le, high_be = head[1::2].count(0), head[0::2].count(0)
    for codec, display, zeros, others in (
        ("utf-16-le", "UTF-16 LE", high_le, high_be),
        ("utf-16-be", "UTF-16 BE", high_be, high_le),
    ):
        if zeros >= pairs * 0.4 and others <= pairs * 0.02:
            text = _try_strict_decode(head, codec)
            if text is not None and all(ch.isprintable() or ch in "\t\r\n\f" for ch in text):
                return codec, display
    return None


def _detection_window(sample: bytes) -> bytes:
    """The DETECT_BYTES of *sample* that start on the line of its first non-ASCII byte."""
    if len(sample) <= DETECT_BYTES:
        return sample
    match = _NON_ASCII_BYTE_RE.search(sample)
    first = match.start() if match else 0
    # A line feed is never part of a multi-byte character in the encodings handled here.
    start = sample.rfind(b"\n", 0, first) + 1
    if first - start > DETECT_BYTES // 2:
        start = first
    return sample[start:start + DETECT_BYTES]


def _detector_candidates(sample: bytes) -> list[dict[str, Any]]:
    """Ranked guesses of chardet, limited to encodings in use on the web when possible.

    Obscure mainframe and DOS code pages otherwise win on short samples.
    """
    try:
        import chardet
    except ImportError:
        return []
    try:
        try:
            from chardet.enums import EncodingEra
        except ImportError:
            return list(chardet.detect_all(sample, ignore_threshold=True))
        return list(chardet.detect_all(
            sample, ignore_threshold=True, encoding_era=EncodingEra.MODERN_WEB))
    except Exception:  # the detector must never stop a file from opening
        _log.debug("Encoding detection failed", exc_info=True)
        return []


def detect_text_encoding(raw: bytes) -> tuple[str, str]:
    """Detect text encoding from a raw byte sample.

    Returns:
        Tuple of ``(codec_name, display_name)``, e.g. ``('gb18030', 'GB18030')``
        or ``('utf-8', 'UTF-8')``.
    """
    if not raw:
        return "utf-8", "UTF-8"

    # 1. Explicit BOM headers
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", "UTF-8 with BOM"
    if raw.startswith(b"\xff\xfe\x00\x00"):
        return "utf-32-le", "UTF-32 LE"
    if raw.startswith(b"\x00\x00\xfe\xff"):
        return "utf-32-be", "UTF-32 BE"
    if raw.startswith(b"\xff\xfe"):
        return "utf-16-le", "UTF-16 LE"
    if raw.startswith(b"\xfe\xff"):
        return "utf-16-be", "UTF-16 BE"

    sample = raw[:SAMPLE_BYTES]
    utf16 = _guess_utf16_without_bom(sample)
    if utf16 is not None:
        return utf16

    # 2. Pure ASCII -> promote to UTF-8
    if sample.isascii():
        return "utf-8", "UTF-8"

    # 3. Strict UTF-8 validation (tolerating a cut character at end of sample)
    if _try_strict_decode(sample, "utf-8") is not None:
        return "utf-8", "UTF-8"

    # 4. Ask the statistical detector about a bounded window
    sample = _detection_window(sample)
    candidates = _detector_candidates(sample)

    gb_ok, gb_hh, gb_ha, gb_primary = _analyze_gb18030_bytes(sample)
    gb_total = gb_hh + gb_ha

    # Check if top chardet candidate is strongly Cyrillic while GB18030 lacks Level-1/Symbol lead bytes
    top_enc_lower = str(candidates[0].get("encoding") or "").lower() if candidates else ""
    top_conf = float(candidates[0].get("confidence") or 0.0) if candidates else 0.0
    is_likely_cyrillic = (
        top_enc_lower in ("windows-1251", "cp1251", "koi8-r", "koi8-u", "ibm866", "cp866")
        and top_conf >= 0.10
        and (gb_total == 0 or (gb_primary / gb_total) < 0.35)
    )

    # 5. Evaluate CJK candidates ranked by chardet
    if not is_likely_cyrillic:
        for cand in candidates:
            enc_raw = str(cand.get("encoding") or "").lower()
            cjk_entry = _CJK_CANDIDATE_MAP.get(enc_raw)
            if not cjk_entry:
                continue
            cjk_codec, cjk_display = cjk_entry
            if cjk_codec == "gb18030":
                if not gb_ok or gb_total == 0:
                    continue
                if (gb_hh / gb_total) < 0.50 or (gb_primary / gb_total) < 0.35:
                    continue
            decoded = _try_strict_decode(sample, cjk_codec)
            if decoded is not None and _is_plausible_cjk_text(decoded):
                return cjk_codec, cjk_display

        # 6. Fallback for GBK/GB18030 files with box-drawing or rare GBK chars
        #    that chardet's strict GB2312 structural gate missed
        if gb_ok and gb_total > 0 and (gb_hh / gb_total) >= 0.50 and (gb_primary / gb_total) >= 0.40:
            decoded_gb = _try_strict_decode(sample, "gb18030")
            if decoded_gb is not None and _is_plausible_cjk_text(decoded_gb):
                return "gb18030", "GB18030"

    # 7. Fall back to top chardet candidate
    if candidates and candidates[0].get("encoding"):
        detected_enc = str(candidates[0]["encoding"])
        codec = resolve_codec_name(detected_enc)
        display = format_display_encoding(detected_enc)
        return codec, display

    return "utf-8", "UTF-8"


def trim_incomplete_multibyte_tail(raw: bytes, codec: str) -> tuple[bytes, int]:
    """Trim 1-3 trailing incomplete multi-byte bytes at a chunk boundary.

    Returns ``(trimmed_bytes, bytes_trimmed)``.
    """
    if not raw:
        return raw, 0
    try:
        raw.decode(codec)
        return raw, 0
    except UnicodeDecodeError as err:
        if err.end == len(raw) and err.start > 0 and (len(raw) - err.start) <= 3:
            trimmed = len(raw) - err.start
            return raw[: err.start], trimmed
        return raw, 0
    except LookupError:
        return raw, 0
