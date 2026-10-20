"""Immutable semantic appearance values and sRGB contrast correction."""
from __future__ import annotations

import colorsys
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping


def _rgb(color: str) -> tuple[float, float, float]:
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError(f"Invalid opaque sRGB color: {color!r}")
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def contrast_ratio(foreground: str, background: str) -> float:
    """Return the WCAG sRGB luminance contrast of two opaque colors."""
    def luminance(color: str) -> float:
        values = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in _rgb(color)]
        return sum(v * w for v, w in zip(values, (.2126, .7152, .0722)))
    low, high = sorted((luminance(foreground), luminance(background)))
    return (high + .05) / (low + .05)


def ensure_contrast(color: str, against: str, minimum: float = 4.5) -> str:
    """Keep hue and saturation, choosing the closest legible lightness."""
    rgb = _rgb(color)
    _rgb(against)
    if contrast_ratio(color, against) >= minimum:
        return color.upper()
    hue, lightness, saturation = colorsys.rgb_to_hls(*rgb)
    candidates: list[tuple[float, str]] = []
    for step in range(256):
        value = step / 255
        adjusted = "#" + "".join(f"{round(v * 255):02X}" for v in colorsys.hls_to_rgb(hue, value, saturation))
        if contrast_ratio(adjusted, against) >= minimum:
            candidates.append((abs(value - lightness), adjusted))
    if candidates:
        return min(candidates)[1]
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
    disabled_text: str


def resolve_tokens(state: AppearanceState) -> ThemeTokens:
    """Resolve native semantics with deterministic, accessible fallbacks."""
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
    text = ensure_contrast(native("text", "#F2F2F7" if dark else "#1D1D1F"), surface)
    secondary = ensure_contrast(native("secondary", "#A7A7AD" if dark else "#5F6368"), surface)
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
    return ThemeTokens(
        window, surface, text,
        ensure_contrast(ensure_contrast(secondary, surface, 7 if state.high_contrast else 4.5), window, 7 if state.high_contrast else 4.5),
        ensure_contrast(accent, surface), selection, selection_text,
        native("separator", "#48484E" if dark else "#D9D9DF"),
        ensure_contrast(border, surface, 3), ensure_contrast(accent, surface, 3),
        "#2A2A2E" if dark else "#F2F2F5",
        "#20354C" if dark else "#E5EEF8", text,
        "#38383E" if dark else "#E8E8ED", text,
        "#FF8A80" if dark else "#B42318",
        "#85858B" if dark else "#797980",
    )
