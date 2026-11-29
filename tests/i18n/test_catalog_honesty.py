"""Issue #306: catalogs must not hide untranslated strings behind copied English."""
from __future__ import annotations

from pathlib import Path

import pytest

from scripts.clear_identical import clear_identical
from scripts.i18n_identical import is_identical_ok
from scripts.mine_translations import parse_po
from tests._paths import REPO_ROOT

LOCALE = REPO_ROOT / "src" / "atbcmder" / "locale"
CATALOGS = sorted(LOCALE.glob("*/LC_MESSAGES/atbcmder.po"))


def _template() -> set[str]:
    return set(parse_po(LOCALE / "atbcmder.pot")) - {""}


@pytest.mark.parametrize("po_path", CATALOGS, ids=lambda p: p.parts[-3])
def test_no_copied_english_outside_allow_list(po_path: Path) -> None:
    locale = po_path.parts[-3]
    copied = sorted(
        msgid for msgid, entry in parse_po(po_path).items()
        if msgid and entry.msgstr == msgid and not is_identical_ok(msgid, locale)
    )
    assert copied == [], (
        f"{len(copied)} msgstr values repeat the English msgid: {copied[:10]}. Translate "
        "them, or add a word that really is spelled the same to "
        "scripts/i18n_identical.IDENTICAL_OK"
    )


@pytest.mark.parametrize("po_path", CATALOGS, ids=lambda p: p.parts[-3])
def test_no_active_entries_missing_from_template(po_path: Path) -> None:
    stale = sorted(set(parse_po(po_path)) - _template() - {""})
    assert stale == [], f"run scripts.sync_catalogs to mark these obsolete: {stale[:10]}"


def test_clear_identical_empties_only_copied_words() -> None:
    text = (
        'msgid ""\nmsgstr ""\n\n'
        'msgid "Name"\nmsgstr "Name"\n\n'
        'msgid "PDF"\nmsgstr "PDF"\n\n'
        'msgid "Open"\nmsgstr "Ouvrir"\n\n'
        'msgid "file"\nmsgid_plural "files"\nmsgstr[0] "file"\nmsgstr[1] "files"\n'
    )
    cleared, count = clear_identical(text, "fr")
    assert count == 1
    assert 'msgid "Name"\nmsgstr ""' in cleared
    assert 'msgid "PDF"\nmsgstr "PDF"' in cleared
    assert 'msgstr "Ouvrir"' in cleared
    assert 'msgstr[0] "file"' in cleared
