#!/usr/bin/env python3
"""
Write the ``sr@latin`` catalog in Latin script.

Serbian has a one-to-one mapping between its Cyrillic and Latin alphabets, so
every ``msgstr`` in ``sr@latin`` that was written in Cyrillic is transliterated
in place. msgids, comments and placeholders are left alone. Letters outside the
Serbian alphabet (for example Russian ``ы``) are reported, not guessed.

Usage (from repo root)::

    PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sr_latin
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
from scripts.sync_catalogs import LOCALE_DIR

_LOWER = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ђ": "đ", "е": "e", "ж": "ž",
    "з": "z", "и": "i", "ј": "j", "к": "k", "л": "l", "љ": "lj", "м": "m", "н": "n",
    "њ": "nj", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "ћ": "ć", "у": "u",
    "ф": "f", "х": "h", "ц": "c", "ч": "č", "џ": "dž", "ш": "š",
}
_CYRILLIC_RE = re.compile("[Ѐ-ӿ]")
_STRING_LINE_RE = re.compile(r'^(msgstr(?:\[\d+\])? |)(".*")$')


def to_latin(text: str) -> str:
    """Transliterate Serbian Cyrillic in *text* to Latin script."""
    out: list[str] = []
    for i, ch in enumerate(text):
        low = ch.lower()
        latin = _LOWER.get(low)
        if latin is None:
            out.append(ch)
        elif ch == low:
            out.append(latin)
        else:
            # Digraphs: "Lj" before lower case, "LJ" in an all-caps word.
            nxt = text[i + 1] if i + 1 < len(text) else ""
            out.append(latin.upper() if len(latin) == 1 or nxt.isupper() else latin.capitalize())
    return "".join(out)


def latinize_catalog(po_text: str) -> tuple[str, int, set[str]]:
    """Transliterate every active msgstr; return text, lines changed, unknown letters."""
    lines = po_text.split("\n")
    in_msgstr = False
    changed = 0
    unknown: set[str] = set()
    for idx, line in enumerate(lines):
        if line.startswith("msgstr"):
            in_msgstr = True
        elif not line.startswith('"'):
            in_msgstr = False
        match = _STRING_LINE_RE.match(line)
        if not (in_msgstr and match and _CYRILLIC_RE.search(line)):
            continue
        new = match.group(1) + to_latin(match.group(2))
        unknown |= set(_CYRILLIC_RE.findall(new))
        if new != line:
            lines[idx] = new
            changed += 1
    return "\n".join(lines), changed, unknown


def main() -> int:
    po_path = LOCALE_DIR / "sr@latin" / "LC_MESSAGES" / "atbcmder.po"
    text, changed, unknown = latinize_catalog(po_path.read_text(encoding="utf-8"))
    po_path.write_text(text, encoding="utf-8")
    compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
    print(f"[sr@latin] transliterated {changed} lines")
    if unknown:
        print(f"[sr@latin] letters outside the Serbian alphabet left as is: {''.join(sorted(unknown))}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
