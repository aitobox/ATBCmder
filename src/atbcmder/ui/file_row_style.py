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


@dataclass(frozen=True, slots=True)
class RowStyle:
    background: str
    foreground: str
    outline: str | None
    show_mark: bool


@lru_cache(maxsize=256)
def resolve_row_style(tokens: ThemeTokens, state: RowState) -> RowStyle:
    if state.current:
        if state.focused and state.active_window:
            background, foreground = tokens.file_current, tokens.file_current_text
        else:
            background, foreground = tokens.inactive, tokens.inactive_text
    elif state.marked:
        background, foreground = tokens.marked, tokens.marked_text
    else:
        background, foreground = (tokens.hover if state.hovered else tokens.surface), tokens.text
    outline = None
    if state.drop_target:
        outline = ensure_contrast(tokens.focus, background, 3)
    elif state.current and state.focused and state.active_window:
        outline = ensure_contrast(tokens.focus, background, 3)
    elif state.hovered and (state.current or state.marked):
        outline = ensure_contrast(tokens.border, background, 3)
    return RowStyle(background, ensure_contrast(foreground, background), outline, state.marked)
