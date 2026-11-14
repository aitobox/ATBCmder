"""Issue #206: PO writers must never split an escape sequence across continuation lines."""
from __future__ import annotations

import re
from pathlib import Path

from scripts.mine_translations import PoEntry, _wrap_row, parse_po, render_po

_ODD_BACKSLASH_BEFORE_QUOTE = re.compile(r'(?<!\\)(?:\\\\)*\\"$')


def _broken_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if _ODD_BACKSLASH_BEFORE_QUOTE.search(line)]


def test_wrap_row_keeps_escapes_whole_at_every_chunk_boundary() -> None:
    for offset in range(70):
        value = "x" * offset + "\n" + 'y"z\\' * 40
        rendered = _wrap_row("msgstr", value)
        assert _broken_lines(rendered) == [], offset


def test_render_po_round_trips_values_with_escapes(tmp_path: Path) -> None:
    values = ["a" * n + "\n\"\\\t" * 30 for n in range(64)]
    entries = [PoEntry(msgid=""), *(PoEntry(msgid=f"id{n}", msgstr=v) for n, v in enumerate(values))]
    path = tmp_path / "t.po"
    path.write_text(render_po(entries, language="de"), encoding="utf-8")
    assert _broken_lines(path.read_text(encoding="utf-8")) == []
    parsed = parse_po(path)
    for n, v in enumerate(values):
        assert parsed[f"id{n}"].msgstr == v
