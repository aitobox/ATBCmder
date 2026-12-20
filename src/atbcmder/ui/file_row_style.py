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
    outline_width: int = 1


@lru_cache(maxsize=256)
def resolve_row_style(tokens: ThemeTokens, state: RowState) -> RowStyle:
    if state.current:
        if state.focused and state.active_window:
            background, foreground = tokens.file_current, tokens.file_current_text
        else:
            background, foreground = tokens.file_inactive, tokens.file_inactive_text
    elif state.marked:
        background, foreground = tokens.marked, tokens.marked_text
    else:
        background, foreground = (tokens.hover if state.hovered else tokens.surface), tokens.text
    outline = None
    outline_width = 1
    if state.drop_target:
        outline, outline_width = ensure_contrast(tokens.focus, background, 3), 2
    elif state.current and state.focused and state.active_window:
        # A 2 px outline marks the active panel's cursor row without relying on colour alone.
        outline, outline_width = ensure_contrast(tokens.focus, background, 3), 2
    elif state.hovered and (state.current or state.marked):
        outline = ensure_contrast(tokens.border, background, 3)
    return RowStyle(background, ensure_contrast(foreground, background), outline, state.marked, outline_width)
