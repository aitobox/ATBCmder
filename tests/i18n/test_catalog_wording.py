"""Catalogs must not carry the tell-tale marks of literal machine translation."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from scripts.mine_translations import parse_po
from tests._paths import REPO_ROOT

LOCALE = REPO_ROOT / "src" / "atbcmder" / "locale"
CATALOGS = sorted(LOCALE.glob("*/LC_MESSAGES/atbcmder.po"))

_CJK = re.compile(r"[一-鿿]")
# Simplified forms that Big5 also encodes (as rare or archaic characters), so the
# cp950 check alone lets them through. Taiwan writes 與麼於優體後聽復並異據機構確網適範.
_SIMPLIFIED_IN_BIG5 = frozenset("与么于优体后听复并异据机构确网适范")
# Command IDs such as "CancelCopy" or "MarkMarkAll plus" (see core/commands/dummy_i18n.py).
_COMMAND_ID = re.compile(r"[A-Z][A-Za-z]*[a-z][A-Z][A-Za-z]*( [A-Za-z0-9]+)*")
_GLUED_WORDS = re.compile(r"\w*[a-zà-ÿа-яёіїєґўα-ω][A-ZÀ-ÞА-ЯЁІЇЄҐЎΑ-Ω]\w*")
_COMMAND_ID_EXCEPTIONS = frozenset({"CocoaPods Caches", "StoreKit unavailable in this environment", "WebDAV VFS", "WebDAV"})


def _texts(entry) -> list[str]:
    return [entry.msgstr, *entry.msgstr_plural]


def _simplified_chars(msgid: str, msgstr: str) -> list[str]:
    found = []
    for ch in _CJK.findall(msgstr):
        if ch in msgid:  # Chinese sample text quoted from the English source
            continue
        try:
            ch.encode("cp950")
        except UnicodeEncodeError:
            found.append(ch)
            continue
        if ch in _SIMPLIFIED_IN_BIG5:
            found.append(ch)
    return found


def test_zh_tw_catalog_uses_traditional_characters() -> None:
    entries = parse_po(LOCALE / "zh_TW" / "LC_MESSAGES" / "atbcmder.po")
    bad = {
        msgid: "".join(chars)
        for msgid, entry in entries.items()
        if msgid and (chars := [c for text in _texts(entry) for c in _simplified_chars(msgid, text)])
    }
    assert bad == {}, f"{len(bad)} zh_TW msgstr values contain Simplified characters: {list(bad.items())[:10]}"


def test_simplified_character_check_catches_big5_lookalikes() -> None:
    assert _simplified_chars("Close Tab", "關閉標籤页") == ["页"]
    assert _simplified_chars("Background", "后台") == ["后"]
    assert _simplified_chars("Background", "後臺") == []
    assert _simplified_chars("e.g. '工资'", "例如「工资」") == []


@pytest.mark.parametrize("po_path", CATALOGS, ids=lambda p: p.parts[-3])
def test_command_ids_are_translated_as_words(po_path: Path) -> None:
    glued = sorted(
        (msgid, text)
        for msgid, entry in parse_po(po_path).items()
        if _COMMAND_ID.fullmatch(msgid) and msgid not in _COMMAND_ID_EXCEPTIONS
        for text in _texts(entry)
        if any(tok not in msgid for tok in _GLUED_WORDS.findall(text))
    )
    assert glued == [], f"command IDs translated as glued words (e.g. 'AnnulerCopier'): {glued[:10]}"


# Names that stay as written in every locale (Apple keeps "Spotlight" and "Finder"
# untranslated, except for the official Simplified Chinese name of Finder).
_KEPT_NAMES = ("ATBCmder", "Spotlight", "Finder", "Dropbox", "WebDAV", "macOS")
_OFFICIAL_LOCAL_NAMES = {("zh_CN", "Finder"): "访达"}


@pytest.mark.parametrize("po_path", CATALOGS, ids=lambda p: p.parts[-3])
def test_product_names_are_not_translated(po_path: Path) -> None:
    locale = po_path.parts[-3]
    lost = sorted(
        (msgid, name)
        for msgid, entry in parse_po(po_path).items()
        for name in _KEPT_NAMES
        if re.search(rf"\b{name}\b", msgid)
        for text in _texts(entry)
        if text and name not in text and _OFFICIAL_LOCAL_NAMES.get((locale, name), name) not in text
    )
    assert lost == [], f"product names translated or misspelled (e.g. Spotlight -> 'centre of attention'): {lost[:10]}"


def test_serbian_keeps_product_names_in_latin_script() -> None:
    """sr@latin is generated from sr, so checking the Cyrillic catalog covers both."""
    from scripts.sr_latin import to_latin

    names = re.compile(r"\b(?:[A-Za-z]*[a-z][A-Z]\w*|[A-Z][A-Za-z]*\d\w*)")
    cyrillic_word = re.compile(r"[Ѐ-ӿ][Ѐ-ӿ0-9]*")
    bad = []
    for msgid, entry in parse_po(LOCALE / "sr" / "LC_MESSAGES" / "atbcmder.po").items():
        wanted = set(names.findall(msgid))
        for text in _texts(entry):
            spelled = {w for w in cyrillic_word.findall(text) if to_latin(w) in wanted}
            if spelled:
                bad.append((msgid, sorted(spelled)))
    assert bad == [], f"product names spelled in Cyrillic (e.g. 'мацОС'): {bad[:10]}"
