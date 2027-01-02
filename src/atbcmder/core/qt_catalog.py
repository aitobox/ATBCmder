"""Translations for Qt's own texts, handed over as Qt message data instead of a Python translator.

Qt asks its translators from any thread, and some image plugins do so while they hold an internal
lock.  A translator written in Python needs the interpreter lock at that moment; when another
thread has that one and waits for the plugin, both wait forever.  Data that Qt reads itself
cannot cause this.
"""
from __future__ import annotations

import gettext
import struct
from typing import Iterable

_MAGIC = bytes.fromhex("3cb86418caef9c95cd211cbf60a1bddd")
_HASHES, _MESSAGES = 0x42, 0x69
_TAG_END, _TAG_TRANSLATION, _TAG_SOURCE = 1, 3, 6

#: Longer catalogue entries are sentences of this program that Qt never asks for.
_MAX_SOURCE_LENGTH = 40

#: Texts of Qt with a keyboard mnemonic; the catalogue has them without one.
_WITH_MNEMONIC = (
    "&Close", "&Copy", "&Delete", "&Finish", "&Help", "&Move", "&New Folder", "&No", "&OK", "&Open", "&Paste",
    "&Redo", "&Rename", "&Save", "&Select All", "&Size", "&Underline", "&Undo", "&Yes", "&Cancel", "&Apply",
    "&Abort", "&Discard", "&Don't Save", "&Ignore", "&Reset", "&Retry", "Cu&t", "N&o to All", "No to &All",
    "Save &All", "Yes to &All",
)


def _hash(source: bytes) -> int:
    """The hash that QTranslator looks messages up by."""
    value = 0
    for byte in source:
        value = (value << 4) + byte
        high = value & 0xF0000000
        if high:
            value = (value ^ (high >> 24)) & ~high
    return value or 1


def build_message_data(messages: Iterable[tuple[str, str]]) -> bytes:
    """Qt message (``.qm``) data that answers each source text in every context."""
    records = bytearray()
    index: list[tuple[int, int]] = []
    for source, translation in messages:
        raw_source, raw_translation = source.encode(), translation.encode("utf-16-be")
        index.append((_hash(raw_source), len(records)))
        records += struct.pack(">BI", _TAG_TRANSLATION, len(raw_translation)) + raw_translation
        records += struct.pack(">BI", _TAG_SOURCE, len(raw_source)) + raw_source
        records.append(_TAG_END)
    index.sort()
    hashes = b"".join(struct.pack(">II", *entry) for entry in index)
    return b"".join((
        _MAGIC, struct.pack(">BI", _HASHES, len(hashes)), hashes,
        struct.pack(">BI", _MESSAGES, len(records)), bytes(records)))


def qt_messages(translation: gettext.NullTranslations, *, right_to_left: bool) -> bytes:
    """Message data with the entries of *translation* that Qt may ask for."""
    messages = {"QT_LAYOUT_DIRECTION": "RTL" if right_to_left else "LTR"}
    catalog: dict[object, str] = getattr(translation, "_catalog", {})
    for source, text in catalog.items():
        if isinstance(source, str) and 0 < len(source) <= _MAX_SOURCE_LENGTH and "\x04" not in source:
            if text and text != source:
                messages[source] = text
    for source in _WITH_MNEMONIC:
        text = messages.get(source.replace("&", ""))
        if text is not None:
            messages.setdefault(source, text)
    return build_message_data(messages.items())
