"""Immutable semantic appearance values and sRGB contrast correction."""
from __future__ import annotations

import colorsys
import re
from dataclasses import dataclass, field
from functools import lru_cache
from types import MappingProxyType
from typing import Mapping


def _rgb(color: str) -> tuple[float, float, float]:
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError(f"Invalid opaque sRGB color: {color!r}")
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _luminance(rgb: tuple[float, ...]) -> float:
    values = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
    return sum(v * w for v, w in zip(values, (.2126, .7152, .0722), strict=True))


def _ratio(a: float, b: float) -> float:
    low, high = sorted((a, b))
    return (high + .05) / (low + .05)


def contrast_ratio(foreground: str, background: str) -> float:
    """Return the WCAG sRGB luminance contrast of two opaque colors."""
    return _ratio(_luminance(_rgb(foreground)), _luminance(_rgb(background)))


@lru_cache(maxsize=1024)
def ensure_contrast(color: str, against: str, minimum: float = 4.5) -> str:
    """Keep hue and saturation, choosing the closest legible lightness."""
    rgb = _rgb(color)
    against_luminance = _luminance(_rgb(against))
    if _ratio(_luminance(rgb), against_luminance) >= minimum:
        return color.upper()
    hue, lightness, saturation = colorsys.rgb_to_hls(*rgb)
    best: tuple[float, str] | None = None
    for step in range(256):
        value = step / 255
        channels = [round(v * 255) for v in colorsys.hls_to_rgb(hue, value, saturation)]
        if _ratio(_luminance(tuple(c / 255 for c in channels)), against_luminance) >= minimum:
            candidate = (abs(value - lightness), "#" + "".join(f"{c:02X}" for c in channels))
            if best is None or candidate < best:
                best = candidate
    if best is not None:
        return best[1]
    return max(("#000000", "#FFFFFF"), key=lambda c: contrast_ratio(c, against))


@dataclass(frozen=True, slots=True)
class AppearanceState:
    dark: bool = False
    accent: str | None = None
    high_contrast: bool = False
    reduce_motion: bool = False
    reduce_transparency: bool = False
    system_colors: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "system_colors", MappingProxyType(dict(self.system_colors)))


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    window: str
    surface: str
    text: str
    secondary: str
    accent: str
    selection: str
    selection_text: str
    separator: str
    border: str
    focus: str
    hover: str
    marked: str
    marked_text: str
    inactive: str
    inactive_text: str
    danger: str
    success: str
    warning: str
    disabled_text: str
    header: str
    file_current: str
    file_current_text: str
    file_inactive: str
    file_inactive_text: str
    hairline: str
    sidebar: str
    chrome_hover: str
    zebra: str
    active_panel_border: str
    inactive_panel_border: str
    tab_divider: str
    file_inactive_border: str
    marked_border: str
    size_bar_dir: str
    size_bar_file: str
    size_bar_current: str
    size_bar_marked: str
    pill_bg: str
    pill_fg: str


def resolve_tokens(state: AppearanceState, *, stylish: bool = True) -> ThemeTokens:
    """Resolve Deep Slate Indigo / Cool Porcelain tokens (or Classic neutral fallback)."""
    dark = state.dark

    def native(role: str, fallback: str) -> str:
        value = state.system_colors.get(role, fallback)
        try:
            _rgb(value)
            return value.upper()
        except (ValueError, TypeError):
            return fallback

    minimum = 7 if state.high_contrast else 4.5
    border_minimum = 4.5 if state.high_contrast else 3.0

    custom_accent: str | None = None
    if state.accent is not None:
        try:
            _rgb(state.accent)
            custom_accent = state.accent.upper()
        except (ValueError, TypeError):
            custom_accent = None

    if stylish:
        window = "#101218" if dark else "#EAEEF5"
        surface = "#161923" if dark else "#FFFFFF"
        zebra = "#1A1E2B" if dark else "#F6F8FC"
        header = "#181C27" if dark else "#FAFCFF"
        sidebar = "#131620" if dark else "#E5EAF2"
        size_bar_dir = "#243B64" if dark else "#DAE7FC"
        size_bar_file = "#282E3F" if dark else "#E8ECF3"
        size_bar_current = "#2D4A78" if dark else "#CFE1FB"
        size_bar_marked = "#4A3924" if dark else "#F5E2BE"

        text = "#E5E9F5" if dark else "#1B2232"
        secondary = "#8E97AE" if dark else "#58637A"
        for background in (surface, window, header, sidebar, zebra, size_bar_dir, size_bar_file):
            text = ensure_contrast(text, background, minimum)
            secondary = ensure_contrast(secondary, background, minimum)

        accent = custom_accent or ("#5592FF" if dark else "#2B6EEB")
        selection_text = native("selection_text", "#FFFFFF")
        selection = native("selection", custom_accent if custom_accent else ("#006BD6" if dark else "#0062CC"))
        selection = ensure_contrast(selection, selection_text)
        if contrast_ratio(selection, selection_text) < 4.5:
            selection, selection_text = "#0062CC", "#FFFFFF"

        border = "#7489A4" if dark else "#7C8EA6"
        for background in (surface, window):
            border = ensure_contrast(border, background, border_minimum)

        active_panel_border = custom_accent or ("#4D8EFF" if dark else "#2B6EEB")
        for background in (window, surface):
            active_panel_border = ensure_contrast(active_panel_border, background, border_minimum)

        inactive_panel_border = border if state.high_contrast else ("#2A3042" if dark else "#CFD7E4")
        hairline = border if state.high_contrast else ("#232838" if dark else "#E4E9F2")
        separator = "#343C52" if dark else "#CBD4E3"
        tab_divider = "#272D3E" if dark else "#D4DCE8"
        hover = "#1F2535" if dark else "#F1F5FC"
        chrome_hover = "#232A3C" if dark else "#E3EAF6"
        inactive = "#293445" if dark else "#E7EDF5"

        file_current = "#213659" if dark else "#E3EEFD"
        file_current_text = "#F2F6FF" if dark else "#112446"
        for background in (file_current, size_bar_current):
            file_current_text = ensure_contrast(file_current_text, background, minimum)

        file_inactive = "#222634" if dark else "#EEF2F7"
        file_inactive_text = ensure_contrast(text, file_inactive, minimum)
        file_inactive_border = "#3B4358" if dark else "#C3CDD9"

        marked = "#2F271E" if dark else "#FFF5E4"
        marked_border = "#9A713C" if dark else "#C48320"
        for background in (surface, marked):
            marked_border = ensure_contrast(marked_border, background, border_minimum)
        marked_text = "#E9AE63" if dark else "#965700"
        for background in (marked, size_bar_marked):
            marked_text = ensure_contrast(marked_text, background, minimum)

        pill_bg = "#222736" if dark else "#EEF2F8"
        pill_fg = ensure_contrast("#D5DCEB" if dark else "#2C364D", pill_bg, minimum)
    else:
        surface = native("surface", "#1E1E20" if dark else "#FFFFFF")
        window = native("window", "#28282B" if dark else "#F5F5F7")
        zebra = "#232326" if dark else "#F7F7F9"
        header = window
        sidebar = "#252528" if dark else "#F0F0F3"
        size_bar_dir = "#2B3545" if dark else "#E2ECF8"
        size_bar_file = "#2A2A2E" if dark else "#ECECF0"
        size_bar_current = "#1F4B7A" if dark else "#CCE0F5"
        size_bar_marked = "#2B4666" if dark else "#D6E5F5"

        text = native("text", "#F2F2F7" if dark else "#1D1D1F")
        secondary = native("secondary", "#A7A7AD" if dark else "#5F6368")
        for background in (surface, window, header, sidebar):
            text = ensure_contrast(text, background, minimum)
            secondary = ensure_contrast(secondary, background, minimum)

        accent = custom_accent or ("#62A8FF" if dark else "#0062CC")
        selection_text = native("selection_text", "#FFFFFF")
        selection = native("selection", custom_accent if custom_accent else ("#006BD6" if dark else "#0062CC"))
        selection = ensure_contrast(selection, selection_text)
        if contrast_ratio(selection, selection_text) < 4.5:
            selection, selection_text = "#0062CC", "#FFFFFF"

        border = "#787880" if dark else "#8A8A90"
        for background in (surface, window):
            border = ensure_contrast(border, background, border_minimum)

        active_panel_border = accent
        for background in (window, surface):
            active_panel_border = ensure_contrast(active_panel_border, background, border_minimum)

        separator = native("separator", "#48484E" if dark else "#D9D9DF")
        hairline = border if state.high_contrast else separator
        inactive_panel_border = border if state.high_contrast else separator
        tab_divider = separator
        hover = "#2A2A2E" if dark else "#F2F2F5"
        chrome_hover = hover
        marked = "#20354C" if dark else "#E5EEF8"
        marked_border = border
        for background in (surface, marked):
            marked_border = ensure_contrast(marked_border, background, border_minimum)
        marked_text = ensure_contrast(text, marked, minimum)
        inactive = "#38383E" if dark else "#E8E8ED"
        file_current, file_current_text = selection, selection_text
        # Inactive-panel cursor rows stay neutral grey so they never read as the active (blue) row.
        file_inactive = "#3A3A3E" if dark else "#E3E3E6"
        file_inactive_text = ensure_contrast(text, file_inactive, minimum)
        file_inactive_border = border if state.high_contrast else separator
        pill_bg = "#2C2C30" if dark else "#EBEBF0"
        pill_fg = ensure_contrast(text, pill_bg, minimum)

    return ThemeTokens(
        window=window, surface=surface, text=text, secondary=secondary,
        accent=ensure_contrast(accent, surface), selection=selection, selection_text=selection_text,
        separator=separator, border=border,
        focus=ensure_contrast(ensure_contrast(accent, surface, 3), window, 3),
        hover=hover, marked=marked, marked_text=marked_text,
        inactive=inactive, inactive_text=ensure_contrast(text, inactive, minimum),
        danger="#FF8A80" if dark else "#B42318",
        success=ensure_contrast("#30D158" if dark else "#248A3D", surface),
        warning=ensure_contrast("#FF9F0A" if dark else "#B25000", surface),
        disabled_text="#85858B" if dark else "#797980",
        header=header, file_current=file_current, file_current_text=file_current_text,
        file_inactive=file_inactive, file_inactive_text=file_inactive_text,
        hairline=hairline, sidebar=sidebar, chrome_hover=chrome_hover,
        zebra=zebra, active_panel_border=active_panel_border,
        inactive_panel_border=inactive_panel_border, tab_divider=tab_divider,
        file_inactive_border=file_inactive_border, marked_border=marked_border,
        size_bar_dir=size_bar_dir, size_bar_file=size_bar_file,
        size_bar_current=size_bar_current, size_bar_marked=size_bar_marked,
        pill_bg=pill_bg, pill_fg=pill_fg,
    )
