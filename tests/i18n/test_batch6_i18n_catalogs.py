"""Batch 6 localization catalog integrity, parity, placeholder, and quality gates."""
from __future__ import annotations

import gettext
import re
from collections import Counter
from pathlib import Path

import polib
import pytest

from atbcmder.core import i18n
from tests._paths import REPO_ROOT
from tests.i18n.pending import TRANSLATION_PENDING

LOCALE_DIR = REPO_ROOT / "src" / "atbcmder" / "locale"
PO_FILES = sorted(LOCALE_DIR.glob("*/LC_MESSAGES/atbcmder.po"))

PRINTF_RE = re.compile(r"%(?:\([A-Za-z0-9_]+\))?[-+0#]*\d*(?:\.\d+)?[diouxXeEfFgGcrs]")
POS_RE = re.compile(r"%\d+(?:\$[a-zA-Z])?")
BRACE_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*|\d+)\}")
HTML_RE = re.compile(
    r"</?(?:a|b|i|u|em|strong|code|br|p|span|div)(?:\s+[^>]*)?>",
    re.IGNORECASE,
)


def _extract_placeholders(text: str) -> dict[str, Counter[str]]:
    return {
        "printf": Counter(PRINTF_RE.findall(text)),
        "pos": Counter(POS_RE.findall(text)),
        "brace": Counter(BRACE_RE.findall(text)),
        "html": Counter(HTML_RE.findall(text)),
    }


def _catalog_key(entry: polib.POEntry) -> str:
    return f"{entry.msgctxt}\x04{entry.msgid}" if entry.msgctxt else entry.msgid


@pytest.fixture
def restore_i18n_language():
    """Restore module-level i18n language and translation state after runtime checks."""
    prev_lang = i18n._current_language
    prev_translation = i18n._translation
    prev_qt = i18n._qt_translator
    prev_app_id = i18n._qt_translator_app_id
    yield
    i18n.setup(language=prev_lang or "en")
    i18n._current_language = prev_lang
    i18n._translation = prev_translation
    i18n._qt_translator = prev_qt
    i18n._qt_translator_app_id = prev_app_id


def test_all_31_locales_discovered() -> None:
    assert len(PO_FILES) == 31


@pytest.mark.parametrize("po_path", PO_FILES, ids=lambda p: p.parts[-3])
def test_locale_complete_no_fuzzy_and_mo_matches_po(po_path: Path) -> None:
    locale = po_path.parts[-3]
    po = polib.pofile(str(po_path))
    mo_path = po_path.with_suffix(".mo")
    assert mo_path.is_file(), f"Missing compiled .mo for {locale}"

    with open(mo_path, "rb") as fh:
        mo_catalog = gettext.GNUTranslations(fh)._catalog

    empty_singular: list[str] = []
    empty_plural: list[tuple[str, int]] = []
    fuzzy_entries: list[str] = []
    mo_mismatches: list[str] = []
    placeholder_errors: list[tuple[str, str, str]] = []
    dollar_positional: list[str] = []

    for entry in po:
        if entry.obsolete or entry.msgid == "":
            continue
        if "fuzzy" in entry.flags:
            fuzzy_entries.append(entry.msgid)

        key = _catalog_key(entry)
        if not entry.msgid_plural:
            if not entry.msgstr:
                # Untranslated: not compiled, so English shows at runtime.
                empty_singular.append(entry.msgid)
                assert key not in mo_catalog, f"{locale} compiled an empty msgstr: {entry.msgid!r}"
                continue
            if mo_catalog.get(key) != entry.msgstr:
                mo_mismatches.append(entry.msgid)
            if "%2$" in entry.msgstr:
                dollar_positional.append(entry.msgid)
            if _extract_placeholders(entry.msgid) != _extract_placeholders(entry.msgstr):
                placeholder_errors.append((entry.msgid, entry.msgstr, "singular"))
        else:
            for slot in (0, 1):
                val = entry.msgstr_plural.get(slot, "")
                if not val:
                    empty_plural.append((entry.msgid, slot))
                if mo_catalog.get((key, slot)) != val:
                    mo_mismatches.append(f"{entry.msgid}[{slot}]")
                if "%2$" in val:
                    dollar_positional.append(f"{entry.msgid}[{slot}]")
                if _extract_placeholders(entry.msgid_plural) != _extract_placeholders(val):
                    placeholder_errors.append((entry.msgid_plural, val, f"plural[{slot}]"))

            if entry.msgid == "%d item in %s":
                for slot in (0, 1):
                    val = entry.msgstr_plural.get(slot, "")
                    assert PRINTF_RE.findall(val) == ["%d", "%s"], (
                        f"{locale} slot {slot} bad printf order: {val!r}"
                    )

    if locale not in TRANSLATION_PENDING:
        assert empty_singular == [], f"{locale} empty singular: {empty_singular[:5]}"
    assert empty_plural == [], f"{locale} empty plural: {empty_plural[:5]}"
    assert fuzzy_entries == [], f"{locale} fuzzy entries: {fuzzy_entries[:5]}"
    assert mo_mismatches == [], f"{locale} .mo/.po mismatch: {mo_mismatches[:5]}"
    assert dollar_positional == [], f"{locale} uses %2$: {dollar_positional[:5]}"
    assert placeholder_errors == [], f"{locale} placeholder mismatch: {placeholder_errors[:5]}"


def test_zh_cn_and_zh_tw_batch6_translations(restore_i18n_language: None) -> None:
    i18n.setup(language="zh_CN")
    assert i18n.tr("Tab size:") == "制表符宽度:"
    assert i18n.tr("Tab size:") != "标签页大小:"
    assert i18n.tr("Activate Tab By Index") == "按索引切换标签页"
    assert i18n.tr("DO NOT COPY") == "严禁复制"
    assert i18n.tr("Step:") == "步长:"
    for count in (1, 2):
        fmt = i18n.ntr("%d item in %s", "%d items in %s", count)
        assert fmt == "%d 个项目 (%s)"
        assert "在 %s 中" not in fmt

    i18n.setup(language="zh_TW")
    assert i18n.tr("Tab size:") == "定位字元寬度:"
    assert i18n.tr("DO NOT COPY") == "嚴禁複製"
    for count in (1, 2):
        assert i18n.ntr("%d item in %s", "%d items in %s", count) == "%d 個項目 (%s)"
