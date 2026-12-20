"""A spin box that stores bytes but shows readable units (issue #456)."""
from __future__ import annotations

import re

from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QSpinBox

_UNITS = (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024), ("B", 1))
_PARSE = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*([KMG]?B?|bytes?)?\s*$", re.IGNORECASE)


def format_bytes(value: int) -> str:
    """'512 KB' for 524288; whole numbers where the size divides evenly."""
    for unit, size in _UNITS:
        if value >= size and (value % size == 0 or unit != "B"):
            amount = value / size
            text = f"{amount:.0f}" if value % size == 0 else f"{amount:.1f}"
            return f"{text} {unit}"
    return f"{value} B"


def parse_bytes(text: str) -> int | None:
    match = _PARSE.match(text or "")
    if not match:
        return None
    number = float(match.group(1).replace(",", "."))
    unit = (match.group(2) or "").upper()
    factor = {"K": 1024, "KB": 1024, "M": 1024 ** 2, "MB": 1024 ** 2, "G": 1024 ** 3, "GB": 1024 ** 3}.get(unit, 1)
    return int(round(number * factor))


class ByteSizeSpinBox(QSpinBox):
    """Shows "512 KB" while :meth:`value` stays the number of bytes in the setting."""

    def textFromValue(self, value: int) -> str:
        return format_bytes(value)

    def valueFromText(self, text: str) -> int:
        parsed = parse_bytes(text)
        return self.value() if parsed is None else parsed

    def validate(self, text: str, pos: int):
        stripped = text.strip()
        if not stripped:
            return QValidator.State.Intermediate, text, pos
        parsed = parse_bytes(stripped)
        if parsed is None:
            partial = re.match(r"^\s*[0-9]+(?:[.,][0-9]*)?\s*[KMGkmg]?\s*$", stripped)
            return (QValidator.State.Intermediate if partial else QValidator.State.Invalid), text, pos
        if self.minimum() <= parsed <= self.maximum():
            return QValidator.State.Acceptable, text, pos
        return QValidator.State.Intermediate, text, pos
