"""
Double Commander style ``key=value`` command parameters (``uformcommands.pas``).

Commands such as ``cm_SetSortMode`` or ``cm_UniversalSingleDirectSort`` take a list of
``key=value`` strings, as DC passes them from toolbar buttons, hotkeys and scripts.
"""

from __future__ import annotations

from collections.abc import Iterable

_TRUE = frozenset({"TRUE", "YES", "ON", "1"})
_FALSE = frozenset({"FALSE", "NO", "OFF", "0"})


def param_value(params: Iterable[str], key: str) -> str | None:
    """Return the value of the first ``key=value`` parameter, or ``None`` if absent."""
    prefix = f"{key}="
    for param in params:
        if isinstance(param, str) and param.startswith(prefix):
            return param[len(prefix):]
    return None


def bool_value(value: str | None) -> bool | None:
    """Parse DC's boolean spellings (true/yes/on/1, false/no/off/0); ``None`` if unknown."""
    if value is None:
        return None
    upper = value.strip().upper()
    if upper in _TRUE:
        return True
    if upper in _FALSE:
        return False
    return None
