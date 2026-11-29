"""Font-size and spacing tokens shared by style sheets and layouts.

Font sizes are named roles (after the macOS text styles) whose pixel sizes scale with the
``ui/font_size`` setting. The sizes below are for the default base size; a larger or
smaller base scales every role proportionally, so ``font_px("caption")`` follows the
user's setting instead of being a fixed ``11px``.

The spacing scale is a fixed 4-point grid for margins and layout spacing: ``space(step)``
for ``setSpacing`` and ``insets(...)`` for ``setContentsMargins``. It adds ``window`` (20),
the standard macOS window content margin, for dialog edges.
"""
from __future__ import annotations

from typing import Literal

FontRole = Literal[
    "caption2", "caption", "footnote", "body", "callout", "subhead", "title3", "title2", "title1",
]

# The default ``ui/font_size``; the role sizes below are what it renders.
REFERENCE_BASE = 14
MIN_FONT_PX = 8

FONT_ROLES: dict[str, int] = {
    "caption2": 10,
    "caption": 11,
    "footnote": 12,
    "body": 13,
    "callout": 14,
    "subhead": 15,
    "title3": 16,
    "title2": 18,
    "title1": 20,
}

SpacingStep = Literal["none", "xxs", "xs", "sm", "md", "lg", "xl", "window", "xxl"]

SPACING: dict[str, int] = {
    "none": 0,
    "xxs": 2,
    "xs": 4,
    "sm": 6,
    "md": 8,
    "lg": 12,
    "xl": 16,
    # The standard macOS window content margin: dialog edges.
    "window": 20,
    "xxl": 24,
}


def base_font_size() -> int:
    """The configured ``ui/font_size`` (default 14), clamped to the Options range."""
    from .config import Config

    try:
        size = int(Config().get("ui", "font_size", default=REFERENCE_BASE))
    except (TypeError, ValueError):
        size = REFERENCE_BASE
    return max(8, min(32, size))


def font_px(role: FontRole, base: int | None = None) -> int:
    """Pixel size of a font role, scaled by *base* (defaults to ``ui/font_size``)."""
    if role not in FONT_ROLES:
        raise KeyError(f"unknown font role {role!r}")
    base = base_font_size() if base is None else base
    return max(MIN_FONT_PX, round(FONT_ROLES[role] * base / REFERENCE_BASE))


def space(step: SpacingStep) -> int:
    """Pixel value of a spacing step on the 4-point grid."""
    return SPACING[step]


# Longer name used by ThemeManager.spacing(); layout code uses the short ``space``.
spacing = space


def insets(*steps: SpacingStep) -> tuple[int, int, int, int]:
    """Margins in Qt order (left, top, right, bottom) from spacing steps.

    One step applies to all sides; two are (horizontal, vertical); four are
    (left, top, right, bottom). Use as ``layout.setContentsMargins(*insets("lg"))``.
    """
    if len(steps) == 1:
        left = top = right = bottom = steps[0]
    elif len(steps) == 2:
        left = right = steps[0]
        top = bottom = steps[1]
    elif len(steps) == 4:
        left, top, right, bottom = steps
    else:
        raise TypeError(f"insets() takes 1, 2 or 4 steps, got {len(steps)}")
    return SPACING[left], SPACING[top], SPACING[right], SPACING[bottom]
