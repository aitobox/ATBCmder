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


def resolve_tokens(state: AppearanceState, *, stylish: bool = True) -> ThemeTokens:
    """Resolve blue default-theme surfaces and readable native action colors."""
    dark = state.dark

    def native(role: str, fallback: str) -> str:
        value = state.system_colors.get(role, fallback)
        try:
            _rgb(value)
            return value.upper()
        except (ValueError, TypeError):
            return fallback

    surface = native("surface", "#1E1E20" if dark else "#FFFFFF")
    window = native("window", "#28282B" if dark else "#F5F5F7")
    header = window
    sidebar = "#252528" if dark else "#F0F0F3"
    if stylish:
        surface = "#1C222B" if dark else "#FFFFFF"
        window = "#202733" if dark else "#F2F5F9"
        header = "#222B38" if dark else "#F7F9FC"
        sidebar = "#171D26" if dark else "#EDF2F8"
    minimum = 7 if state.high_contrast else 4.5
    text = native("text", "#F2F2F7" if dark else "#1D1D1F")
    secondary = native("secondary", "#A7A7AD" if dark else "#5F6368")
    for background in (surface, window, header, sidebar):
        text = ensure_contrast(text, background, minimum)
        secondary = ensure_contrast(secondary, background, minimum)
    accent = state.accent or ("#62A8FF" if dark else "#0062CC")
    try:
        _rgb(accent)
    except (ValueError, TypeError):
        accent = "#62A8FF" if dark else "#0062CC"
    selection_text = native("selection_text", "#FFFFFF")
    selection = native("selection", accent if state.accent else ("#006BD6" if dark else "#0062CC"))
    selection = ensure_contrast(selection, selection_text)
    if contrast_ratio(selection, selection_text) < 4.5:
        selection, selection_text = "#0062CC", "#FFFFFF"
    border = "#787880" if dark else "#8A8A90"
    separator = native("separator", "#48484E" if dark else "#D9D9DF")
    hover = "#2A2A2E" if dark else "#F2F2F5"
    chrome_hover = hover
    marked = "#20354C" if dark else "#E5EEF8"
    inactive = "#38383E" if dark else "#E8E8ED"
    file_current, file_current_text = selection, selection_text
    # Inactive-panel cursor rows stay neutral grey so they never read as the active (blue) row.
    file_inactive = "#3A3A3E" if dark else "#E3E3E6"
    if stylish:
        border = "#7489A4" if dark else "#7C8EA6"
        separator = "#3D4B60" if dark else "#D0DCEB"
        hover = "#25354A" if dark else "#F1F6FC"
        chrome_hover = "#2B394F" if dark else "#E6EEF8"
        marked = "#213C5C" if dark else "#EAF2FC"
        inactive = "#293445" if dark else "#E7EDF5"
        file_current = "#284467" if dark else "#DCEBFC"
        file_current_text = ensure_contrast(text, file_current, minimum)
    for background in (surface, window):
        border = ensure_contrast(border, background, 4.5 if state.high_contrast else 3)
    hairline = border if state.high_contrast else (
        ("#2E394A" if dark else "#DCE3EE") if stylish else separator
    )
    return ThemeTokens(
        window=window, surface=surface, text=text, secondary=secondary,
        accent=ensure_contrast(accent, surface), selection=selection, selection_text=selection_text,
        separator=separator, border=border,
        focus=ensure_contrast(ensure_contrast(accent, surface, 3), window, 3),
        hover=hover, marked=marked, marked_text=ensure_contrast(text, marked, minimum),
        inactive=inactive, inactive_text=ensure_contrast(text, inactive, minimum),
        danger="#FF8A80" if dark else "#B42318",
        success=ensure_contrast("#30D158" if dark else "#248A3D", surface),
        warning=ensure_contrast("#FF9F0A" if dark else "#B25000", surface),
        disabled_text="#85858B" if dark else "#797980",
        header=header, file_current=file_current, file_current_text=file_current_text,
        file_inactive=file_inactive, file_inactive_text=ensure_contrast(text, file_inactive, minimum),
        hairline=hairline, sidebar=sidebar, chrome_hover=chrome_hover,
    )
