"""Issue #206: keep the .pot in step with the source and every catalog in step with the .pot."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts.extract_strings import extract
from scripts.mine_translations import parse_po
from tests._paths import REPO_ROOT

REPO = REPO_ROOT
LOCALE = REPO / "src" / "atbcmder" / "locale"
POT = LOCALE / "atbcmder.pot"
CATALOGS = sorted(LOCALE.glob("*/LC_MESSAGES/atbcmder.po"))
_SPLIT_ESCAPE = re.compile(r'(?<!\\)(?:\\\\)*\\"$')


def _template() -> dict:
    entries = parse_po(POT)
    entries.pop("", None)
    return entries


def test_catalogs_discovered() -> None:
    assert len(CATALOGS) >= 30


def test_template_covers_every_source_string() -> None:
    source = extract(REPO / "src" / "atbcmder", skip_dirs=("scripts", "tests", "locale"))
    missing = sorted(set(source) - set(_template()))
    assert missing == [], f"run scripts.sync_catalogs; missing from atbcmder.pot: {missing[:10]}"


@pytest.mark.parametrize("po_path", CATALOGS, ids=lambda p: p.parts[-3])
def test_catalog_contains_every_template_msgid(po_path: Path) -> None:
    missing = sorted(set(_template()) - set(parse_po(po_path)))
    assert missing == [], f"run scripts.sync_catalogs; missing: {missing[:10]}"


@pytest.mark.parametrize("po_path", CATALOGS, ids=lambda p: p.parts[-3])
def test_catalog_is_valid_gettext(po_path: Path) -> None:
    text = po_path.read_text(encoding="utf-8")
    split = [n for n, line in enumerate(text.splitlines(), 1) if _SPLIT_ESCAPE.search(line)]
    assert split == [], f"escape sequence split across lines at {split[:5]}"
    headers = re.findall(r'^msgid ""\nmsgstr ', text, flags=re.M)
    assert len(headers) == 1, "duplicate header entries"
    msgfmt = shutil.which("msgfmt")
    if msgfmt:
        result = subprocess.run([msgfmt, "-c", "-o", "/dev/null", str(po_path)],
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr[:500]
