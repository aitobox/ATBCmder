"""JSON reading and pretty-printing with msgspec, falling back to the standard library.

msgspec is stricter than :mod:`json` (no ``NaN``/``Infinity``, no lone surrogates).
Such input goes to the standard library, so the result never depends on whether msgspec
is installed.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Optional


@lru_cache(maxsize=1)
def _msgspec_json() -> Optional[Any]:
    try:
        import msgspec.json
    except ImportError:
        return None
    return msgspec.json


def loads(payload: str | bytes) -> Any:
    """Parse JSON like :func:`json.loads`."""
    fast = _msgspec_json()
    if fast is not None:
        try:
            return fast.decode(payload)
        except (ValueError, RecursionError):
            pass  # the standard library accepts more, and words its errors better
    return json.loads(payload)


def reformat(payload: str) -> str:
    """Pretty-print a JSON document; raises :class:`ValueError` if it is invalid."""
    fast = _msgspec_json()
    if fast is not None:
        try:
            if "\\" in payload:  # show escaped characters, as the tree does
                payload = json.dumps(fast.decode(payload), ensure_ascii=False)
            return fast.format(payload, indent=2)
        except (ValueError, RecursionError):
            pass
    return json.dumps(json.loads(payload), indent=2, ensure_ascii=False, default=str)
