"""Issue #206: repair split PO escapes and merge template msgids without losing translations."""
from __future__ import annotations

from pathlib import Path

from scripts.mine_translations import PoEntry, parse_po
from scripts.sync_catalogs import add_missing_entries, drop_duplicate_headers, repair_split_escapes

BROKEN = (
    'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
    'msgid "Hello"\nmsgstr ""\n"Erste Zeile.\\"\n"n2. Zweite \\\\"\n"\\\\ Pfad"\n\n'
    'msgid "Kept"\nmsgstr "Behalten"\n'
)


def _parse(tmp_path: Path, text: str) -> dict[str, PoEntry]:
    path = tmp_path / "x.po"
    path.write_text(text, encoding="utf-8")
    return parse_po(path)


def test_repair_joins_split_escape_and_preserves_values(tmp_path: Path) -> None:
    repaired = repair_split_escapes(BROKEN)
    assert '"Erste Zeile.\\n2. Zweite \\\\"' in repaired
    # An even run of backslashes before the quote is a complete escape: untouched.
    assert '"\\\\ Pfad"' in repaired
    before = {k: v.msgstr for k, v in _parse(tmp_path, BROKEN).items()}
    after = {k: v.msgstr for k, v in _parse(tmp_path, repaired).items()}
    assert before == after
    assert after["Hello"] == "Erste Zeile.\n2. Zweite \\\\ Pfad"
    assert repair_split_escapes(repaired) == repaired


def test_add_missing_entries_appends_only_absent_msgids(tmp_path: Path) -> None:
    template = {
        "Kept": PoEntry(msgid="Kept", locations=["src/a.py:1"]),
        "New \"one\"\n": PoEntry(msgid="New \"one\"\n", locations=["src/b.py:2"]),
        "New two": PoEntry(msgid="New two", locations=["src/c.py:3"]),
    }
    text, added = add_missing_entries(BROKEN, template, {"New two": "Neu zwei"})
    assert added == 2
    parsed = _parse(tmp_path, text)
    assert parsed["Kept"].msgstr == "Behalten"
    assert parsed["Hello"].msgstr.startswith("Erste Zeile.")  # extra entry kept
    assert parsed["New \"one\"\n"].msgstr == ""
    assert parsed["New two"].msgstr == "Neu zwei"
    assert parsed["New two"].locations == ["src/c.py:3"]
    again, added_again = add_missing_entries(text, template, {})
    assert (again, added_again) == (text, 0)


def test_add_missing_entries_fills_empty_existing_translation(tmp_path: Path) -> None:
    text = ('msgid ""\nmsgstr ""\n\nmsgid "Top"\nmsgstr ""\n\n'
            'msgid "Log"\nmsgstr "Log"\n\nmsgid "Save"\nmsgstr "Speichern"\n')
    template = {k: PoEntry(msgid=k) for k in ("Top", "Log", "Save")}
    out, changed = add_missing_entries(text, template, {"Top": "Oben", "Log": "Protokoll", "Save": "X"})
    assert changed == 2
    parsed = _parse(tmp_path, out)
    assert parsed["Top"].msgstr == "Oben"
    assert parsed["Log"].msgstr == "Protokoll"  # identical to msgid counts as untranslated
    assert parsed["Save"].msgstr == "Speichern"  # a real translation is never overwritten


def test_drop_duplicate_headers_keeps_first_header_only(tmp_path: Path) -> None:
    text = BROKEN + '\n# \nmsgid ""\nmsgstr ""\n"Language: xx\\n"\n\nmsgid ""\n"multi-line id"\nmsgstr "kept"\n'
    out = drop_duplicate_headers(text)
    assert out.count('msgid ""\nmsgstr ""') == 1
    assert '"Language: xx\\n"' not in out
    parsed = _parse(tmp_path, out)
    assert parsed["multi-line id"].msgstr == "kept"
    assert parsed["Kept"].msgstr == "Behalten"
    assert drop_duplicate_headers(out) == out
