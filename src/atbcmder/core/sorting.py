"""
Sorting utilities for ATBCmder file panel.

Provides ``ColorTagSortKey`` — a total-ordered comparison key for macOS Finder
color tags, matching Finder's native sidebar order:
  Red → Orange → Yellow → Green → Blue → Purple → Gray → (custom) → (no tag)
"""
from __future__ import annotations

from functools import total_ordering

# Finder sidebar order (index = priority, lower = sorts first)
_FINDER_ORDER: list[str] = [
    "Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Gray"
]
_FINDER_RANK: dict[str, int] = {name: i for i, name in enumerate(_FINDER_ORDER)}
_NO_TAG_RANK = len(_FINDER_ORDER) + 1   # untagged files sort after custom tags
_CUSTOM_TAG_RANK = len(_FINDER_ORDER)   # custom tags sort after color tags but before no-tag


@total_ordering
class ColorTagSortKey:
    """Comparison key for sorting files by their primary Finder color tag.

    Sort order (ascending, i.e. "Finder native"):
      Red → Orange → Yellow → Green → Blue → Purple → Gray → custom_tags → no_tag

    Usage::

        entries.sort(key=lambda e: ColorTagSortKey(tags_for(e)))
    """

    def __init__(self, tags: list[str]) -> None:
        if tags:
            primary = tags[0]
            try:
                from atbcmder.platform.macos_color_tags import TAG_COLOR_CANONICAL
                canon = TAG_COLOR_CANONICAL.get(primary.strip()) or TAG_COLOR_CANONICAL.get(primary.strip().lower(), primary)
            except ImportError:
                canon = primary
            self._rank = _FINDER_RANK.get(canon, _CUSTOM_TAG_RANK)
            self._name = primary
        else:
            self._rank = _NO_TAG_RANK
            self._name = ""

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ColorTagSortKey):
            return NotImplemented
        return self._rank == other._rank

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, ColorTagSortKey):
            return NotImplemented
        return self._rank < other._rank
