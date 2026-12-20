"""Interface colours for viewer chrome, derived from the current theme tokens.

Viewer toolbars, headers, cards and sidebars read their colours from :func:`viewer_palette`
so they follow light/dark mode, the system accent and Increase Contrast like the rest of
the app. Document content (an e-mail body, a slide, a notebook's output) keeps its own
colours and does not use this palette.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import ThemeTokens, ensure_contrast, resolve_tokens


def mix(color: str, other: str, amount: float) -> str:
    """Blend *amount* (0..1) of *color* into *other* and return ``#RRGGBB``."""
    amount = max(0.0, min(1.0, amount))
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * amount + y * (1 - amount)):02X}" for x, y in zip(a, b, strict=True))


@dataclass(frozen=True, slots=True)
class ViewerPalette:
    """Named roles for viewer chrome. Every text colour meets the theme's contrast minimum."""

    dark: bool
    # Surfaces
    canvas_bg: str
    header_bg: str
    header_border: str
    card_bg: str
    card_border: str
    row_border: str
    table_alt: str
    # Text
    title_fg: str
    body_fg: str
    secondary_fg: str
    tag_fg: str
    link_fg: str
    # Controls
    btn_bg: str
    btn_border: str
    btn_hover: str
    accent: str
    on_accent: str
    selected_bg: str
    selected_fg: str
    # Status
    err_bg: str
    err_border: str
    err_fg: str
    warn_bg: str
    warn_border: str
    warn_fg: str
    success_fg: str


def palette_from_tokens(tokens: ThemeTokens, *, dark: bool, high_contrast: bool = False) -> ViewerPalette:
    """Build the viewer palette from *tokens*."""
    minimum = 7.0 if high_contrast else 4.5
    canvas, window = tokens.surface, tokens.window
    err_bg = mix(tokens.danger, canvas, 0.16)
    warn_bg = mix(tokens.warning, canvas, 0.16)
    selected_bg = mix(tokens.selection, canvas, 0.22)

    def text_on(color: str, *backgrounds: str) -> str:
        for background in backgrounds:
            color = ensure_contrast(color, background, minimum)
        return color

    secondary = text_on(tokens.secondary, canvas, window, tokens.hover)
    return ViewerPalette(
        dark=dark,
        canvas_bg=canvas,
        header_bg=window,
        header_border=tokens.separator,
        card_bg=window,
        card_border=tokens.separator,
        row_border=tokens.separator,
        table_alt=tokens.hover,
        title_fg=text_on(tokens.text, canvas, window, tokens.hover),
        body_fg=text_on(tokens.text, canvas, window, tokens.hover),
        secondary_fg=secondary,
        tag_fg=secondary,
        link_fg=text_on(tokens.accent, canvas, window),
        btn_bg=canvas,
        btn_border=tokens.border,
        btn_hover=tokens.hover,
        accent=tokens.selection,
        on_accent=tokens.selection_text,
        selected_bg=selected_bg,
        selected_fg=text_on(tokens.text, selected_bg),
        err_bg=err_bg,
        err_border=mix(tokens.danger, canvas, 0.55),
        err_fg=text_on(tokens.danger, err_bg),
        warn_bg=warn_bg,
        warn_border=mix(tokens.warning, canvas, 0.55),
        warn_fg=text_on(tokens.warning, warn_bg),
        success_fg=text_on(tokens.success, canvas, window),
    )


def viewer_palette() -> ViewerPalette:
    """The viewer palette for the current appearance."""
    manager = ThemeManager.instance()
    state = manager.appearance()
    tokens = manager.tokens()
    dark = manager.is_dark()
    if not dark and _app_palette_is_dark():
        # The theme is light but the window palette is dark (Classic theme in system Dark
        # Mode, or a palette change the theme manager has not seen yet): use the dark
        # token set so viewer chrome matches the widgets around it.
        tokens = resolve_tokens(
            replace(state, dark=True, system_colors={}),
            stylish=manager.get_theme() == "stylish",
        )
        dark = True
    return palette_from_tokens(tokens, dark=dark, high_contrast=state.high_contrast)


def _app_palette_is_dark() -> bool:
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return False
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128
