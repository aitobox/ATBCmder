"""Pure file-row states shared by table and thumbnail painters."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from ..core.theme_tokens import ThemeTokens, ensure_contrast


@dataclass(frozen=True, slots=True)
class RowState:
    current: bool = False
    marked: bool = False
    hovered: bool = False
    focused: bool = False
    active_window: bool = True
    drop_target: bool = False
    # Appended after the positional six so ``RowState(*six_bools)`` keeps working.
    odd_row: bool = False
    marked_prev: bool = False
    marked_next: bool = False


@dataclass(frozen=True, slots=True)
class RowStyle:
    background: str
    foreground: str
    outline: str | None
    show_mark: bool
    outline_width: float = 1.0
    group_top: bool = False
    group_bottom: bool = False
    cursor_outline: str | None = None
    cursor_outline_width: float = 0.0


@lru_cache(maxsize=256)
def resolve_row_style(tokens: ThemeTokens, state: RowState) -> RowStyle:
    high_contrast = tokens.hairline == tokens.border
    active = state.focused and state.active_window
    outline: str | None = None
    outline_width = 1.0
    group_top = group_bottom = False
    cursor_outline: str | None = None
    cursor_outline_width = 0.0
    if state.marked:
        # Warm amber group; the blue cursor layers on top instead of replacing it.
        background, foreground = tokens.marked, tokens.marked_text
        outline = tokens.marked_border
        outline_width = 2.0 if high_contrast else 1.0
        group_top, group_bottom = state.marked_prev, state.marked_next
        if state.current:
            if active:
                cursor_outline = ensure_contrast(tokens.focus, background, 3)
                cursor_outline_width = 2.0 if high_contrast else 1.5
            else:
                cursor_outline = tokens.file_inactive_border
                cursor_outline_width = 1.0
    elif state.current:
        if active:
            background, foreground = tokens.file_current, tokens.file_current_text
            outline = ensure_contrast(tokens.focus, background, 3)
            outline_width = 2.0 if high_contrast else 1.0
        else:
            background, foreground = tokens.file_inactive, tokens.file_inactive_text
            outline = tokens.file_inactive_border
    elif state.hovered:
        background, foreground = tokens.hover, tokens.text
    else:
        background, foreground = (tokens.zebra if state.odd_row else tokens.surface), tokens.text
    if state.drop_target:
        outline, outline_width = ensure_contrast(tokens.focus, background, 3), 2.0
    return RowStyle(
        background,
        ensure_contrast(foreground, background),
        outline,
        state.marked,
        outline_width,
        group_top,
        group_bottom,
        cursor_outline,
        cursor_outline_width,
    )
