"""New safety and partial-result messages work in every supported catalog."""
from __future__ import annotations

import gettext
import re
from pathlib import Path

from scripts.mine_translations import parse_po

MESSAGES = (
    "Cleanup was incomplete: %1",
    "Cleanup was incomplete. Scan again before retrying.",
    "Kept",
    "%1 accounts for %2% of scanned space",
    "Files larger than %1: %2",
    "Scanned %1 items, using %2 on disk",
    "File: %1 (%2 on disk)",
    "Analysis is incomplete. Some folders could not be read.",
    "Scan again before continuing.",
    "Uninstallation was incomplete: %1",
    "Completed Homebrew downloads; API data and locks are kept",
)


def test_safety_messages_translate_and_preserve_qt_placeholders() -> None:
    root = Path(__file__).resolve().parents[3]
    locale = root / "src/atbcmder/locale"
    catalogs = sorted(locale.glob("*/LC_MESSAGES/atbcmder.po"))
    assert len(catalogs) == 31
    pot = parse_po(locale / "atbcmder.pot")
    for source in MESSAGES:
        assert source in pot, source
    for po_path in catalogs:
        language = po_path.parents[1].name
        entries = parse_po(po_path)
        with po_path.with_suffix(".mo").open("rb") as stream:
            runtime = gettext.GNUTranslations(stream)
        for source in MESSAGES:
            assert source in entries, (language, source)
            actual = entries[source].msgstr
            assert actual and actual != source, (language, source)
            assert sorted(re.findall(r"%\d+", actual)) == sorted(re.findall(r"%\d+", source)), (language, source, actual)
            assert runtime.gettext(source) == actual, (language, source)
