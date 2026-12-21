"""Issue #206: repair split PO escapes and merge template msgids without losing translations."""
from __future__ import annotations

from pathlib import Path

from scripts.mine_translations import PoEntry, parse_po
from scripts.sync_catalogs import (
    add_missing_entries,
    drop_duplicate_headers,
    obsolete_stale_entries,
    repair_split_escapes,
    revive_obsolete_entries,
    sync_catalog,
)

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


STALE = (
    'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
    '#: src/a.py:1\nmsgid "Kept"\nmsgstr "Behalten"\n\n'
    '#: src/old.py:9\n#, python-format\nmsgid ""\n"Gone %s "\n"long"\nmsgstr "Weg %s lang"\n\n'
    'msgid "file"\nmsgid_plural "files"\nmsgstr[0] "Datei"\nmsgstr[1] "Dateien"\n'
)
TEMPLATE = {"Kept": PoEntry(msgid="Kept", locations=["src/a.py:1"])}


def test_obsolete_stale_entries_marks_missing_msgids(tmp_path: Path) -> None:
    text, marked = obsolete_stale_entries(STALE, TEMPLATE)
    assert marked == 2
    assert '#, python-format\n#~ msgid ""\n#~ "Gone %s "\n#~ "long"\n#~ msgstr "Weg %s lang"' in text
    assert "src/old.py" not in text
    assert '#~ msgid_plural "files"\n#~ msgstr[0] "Datei"' in text
    assert set(_parse(tmp_path, text)) == {"", "Kept"}
    # Idempotent: already-obsolete blocks are left alone.
    assert obsolete_stale_entries(text, TEMPLATE) == (text, 0)


def test_revive_obsolete_entries_restores_translation(tmp_path: Path) -> None:
    text, _ = obsolete_stale_entries(STALE, TEMPLATE)
    template = dict(TEMPLATE, **{"Gone %s long": PoEntry(msgid="Gone %s long", locations=["src/new.py:4"])})
    revived, count = revive_obsolete_entries(text, template)
    assert count == 1
    assert "#: src/new.py:4\n#, python-format\nmsgid" in revived
    assert _parse(tmp_path, revived)["Gone %s long"].msgstr == "Weg %s lang"
    # An active entry with the same msgid wins over the obsolete copy.
    assert revive_obsolete_entries(revived, template) == (revived, 0)


def test_sync_catalog_drops_stale_entries_from_mo(tmp_path: Path) -> None:
    import gettext

    po = tmp_path / "atbcmder.po"
    po.write_text(STALE, encoding="utf-8")
    sync_catalog(po, TEMPLATE)
    with po.with_suffix(".mo").open("rb") as fh:
        catalog = gettext.GNUTranslations(fh)
    assert catalog.gettext("Kept") == "Behalten"
    assert catalog.gettext("Gone %s long") == "Gone %s long"


def test_sync_catalog_roundtrips_msgctxt_entries(tmp_path: Path) -> None:
    import gettext

    initial = (
        'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
        '#: src/a.py:1\nmsgid "View"\nmsgstr "视图"\n\n'
        '#: src/b.py:2\nmsgctxt "old"\nmsgid "Share"\nmsgstr "共享"\n'
    )
    template = {
        "View": PoEntry(msgid="View", locations=["src/a.py:1"]),
        "action\x04View": PoEntry(msgid="View", msgctxt="action", locations=["src/c.py:3"]),
    }
    obsoleted, marked = obsolete_stale_entries(initial, template)
    assert marked == 1
    assert '#~ msgctxt "old"\n#~ msgid "Share"\n#~ msgstr "共享"' in obsoleted

    # Revive works for contextual entries too.
    revive_tpl = dict(template, **{"old\x04Share": PoEntry(msgid="Share", msgctxt="old", locations=["src/d.py:4"])})
    revived, count = revive_obsolete_entries(obsoleted, revive_tpl)
    assert count == 1
    parsed_revived = _parse(tmp_path, revived)
    assert parsed_revived["old\x04Share"].msgstr == "共享"

    # add_missing_entries appends contextual entry and keeps plain entry untouched.
    added_text, added = add_missing_entries(obsoleted, template, {"action\x04View": "查看"})
    assert added == 1
    assert 'msgctxt "action"\nmsgid "View"\nmsgstr "查看"' in added_text

    po = tmp_path / "atbcmder.po"
    po.write_text(added_text, encoding="utf-8")
    sync_catalog(po, template)
    with po.with_suffix(".mo").open("rb") as fh:
        catalog = gettext.GNUTranslations(fh)
    assert catalog.gettext("View") == "视图"
    assert catalog.pgettext("action", "View") == "查看"

