"""Finds fonts on the computer for tests."""
from __future__ import annotations

import glob


def system_ttf() -> str | None:
    found = (
        glob.glob("/System/Library/Fonts/**/*.ttf", recursive=True)
        + glob.glob("/Library/Fonts/**/*.ttf", recursive=True)
        + glob.glob("/usr/share/fonts/**/*.ttf", recursive=True)
    )
    return sorted(found)[0] if found else None
