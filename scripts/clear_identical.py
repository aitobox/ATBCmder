#!/usr/bin/env python3
"""
Empty every ``msgstr`` that only repeats its English msgid.

A copied msgid makes a catalog look complete while the user still sees English.
An empty ``msgstr`` shows the same English text at runtime but is counted as
untranslated, so coverage numbers stay honest. Serbian entries that spell the
English msgid in Cyrillic count as copies too (see
:func:`scripts.i18n_identical.copies_msgid`). Entries accepted by
:func:`scripts.i18n_identical.is_identical_ok` are kept. Plural entries are
not touched.

Usage (from repo root)::

    PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.clear_identical
"""
from __future__ import annotations

import sys
from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
from scripts.i18n_identical import copies_msgid, is_identical_ok
from scripts.sync_catalogs import LOCALE_DIR, _singular_entries


def clear_identical(po_text: str, locale: str) -> tuple[str, int]:
    """Return *po_text* with copied-English msgstrs emptied, and the count."""
    lines = po_text.split("\n")
    spans = [
        (start, end)
        for msgid, (start, end, msgstr) in _singular_entries(lines).items()
        if msgid and copies_msgid(msgid, msgstr, locale) and not is_identical_ok(msgid, locale)
    ]
    for start, end in sorted(spans, reverse=True):
        lines[start:end] = ['msgstr ""']
    return "\n".join(lines), len(spans)


def main() -> int:
    for po_path in sorted(LOCALE_DIR.glob("*/LC_MESSAGES/atbcmder.po")):
        locale = po_path.parts[-3]
        text, cleared = clear_identical(po_path.read_text(encoding="utf-8"), locale)
        po_path.write_text(text, encoding="utf-8")
        compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{locale:8}] cleared {cleared}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
