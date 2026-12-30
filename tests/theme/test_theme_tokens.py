"""Semantic colors must remain legible under system and fallback appearances."""
from __future__ import annotations

import importlib

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st


def api():
    assert importlib.util.find_spec("atbcmder.core.theme_tokens") is not None
    return importlib.import_module("atbcmder.core.theme_tokens")


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("high_contrast", [False, True])
def test_fallback_tokens_meet_spec_contrast(dark: bool, high_contrast: bool) -> None:
    module = api()
    tokens = module.resolve_tokens(module.AppearanceState(dark=dark, high_contrast=high_contrast))
    assert module.contrast_ratio(tokens.text, tokens.surface) >= 4.5
    assert module.contrast_ratio(tokens.secondary, tokens.surface) >= 4.5
    assert module.contrast_ratio(tokens.text, tokens.sidebar) >= (7 if high_contrast else 4.5)
    assert module.contrast_ratio(tokens.secondary, tokens.sidebar) >= (7 if high_contrast else 4.5)
    assert module.contrast_ratio(tokens.selection_text, tokens.selection) >= 4.5
    assert module.contrast_ratio(tokens.focus, tokens.surface) >= 3
    if high_contrast:
        assert tokens.hairline == tokens.border
    else:
        assert tokens.hairline != tokens.border
        assert tokens.selection.upper() == ("#006BD6" if dark else "#0062CC")


def test_invalid_native_colors_fall_back() -> None:
    module = api()
    tokens = module.resolve_tokens(module.AppearanceState(accent="invalid", system_colors={"surface": "#XX0000"}))
    assert tokens.surface.upper() == "#FFFFFF"
    assert module.contrast_ratio(tokens.selection_text, tokens.selection) >= 4.5


def test_appearance_state_copies_color_mapping() -> None:
    module = api()
    colors = {"surface": "#FFFFFF"}
    state = module.AppearanceState(system_colors=colors)
    colors["surface"] = "#000000"
    assert state.system_colors["surface"] == "#FFFFFF"
    with pytest.raises(TypeError):
        state.system_colors["surface"] = "#000000"


@pytest.mark.parametrize("accent", ["#ffff00", "#eeeeee", "#008800", "#ff88bb", "#000000"])
def test_system_accent_is_corrected_for_readability(accent: str) -> None:
    module = api()
    for dark in (False, True):
        tokens = module.resolve_tokens(module.AppearanceState(dark=dark, accent=accent))
        assert module.contrast_ratio(tokens.accent, tokens.surface) >= 4.5
        assert module.contrast_ratio(tokens.selection_text, tokens.selection) >= 4.5


def test_native_secondary_text_is_readable_on_chrome_and_content():
    from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens, contrast_ratio
    tokens = resolve_tokens(AppearanceState(system_colors={"window": "#ECECEC", "surface": "#FFFFFF", "secondary": "#767676"}))
    assert contrast_ratio(tokens.secondary, tokens.window) >= 4.5
    assert contrast_ratio(tokens.secondary, tokens.surface) >= 4.5


def _reference_ensure_contrast(color: str, against: str, minimum: float) -> str:
    """The original brute-force search, kept as the oracle for the faster one."""
    import colorsys

    module = api()
    rgb = module._rgb(color)
    if module.contrast_ratio(color, against) >= minimum:
        return color.upper()
    hue, lightness, saturation = colorsys.rgb_to_hls(*rgb)
    candidates = []
    for step in range(256):
        value = step / 255
        adjusted = "#" + "".join(f"{round(v * 255):02X}" for v in colorsys.hls_to_rgb(hue, value, saturation))
        if module.contrast_ratio(adjusted, against) >= minimum:
            candidates.append((abs(value - lightness), adjusted))
    if candidates:
        return min(candidates)[1]
    return max(("#000000", "#FFFFFF"), key=lambda c: module.contrast_ratio(c, against))


hex_color = st.integers(0, 0xFFFFFF).map(lambda n: f"#{n:06x}")


@settings(max_examples=400, deadline=None)
@given(color=hex_color, against=hex_color, minimum=st.sampled_from([1.0, 3.0, 4.5, 7.0, 21.0]))
@example(color="#0a84ff", against="#ffffff", minimum=4.5)
@example(color="#808080", against="#808080", minimum=21.0)
def test_ensure_contrast_matches_the_exhaustive_search(color: str, against: str, minimum: float) -> None:
    """Same answer as the brute-force search it replaced, and legible whenever any lightness is."""
    module = api()
    result = module.ensure_contrast(color, against, minimum)
    assert result == _reference_ensure_contrast(color, against, minimum)
    assert result == result.upper()


def test_theme_tokens_appends_twelve_new_fields_and_all_are_opaque_hex() -> None:
    import dataclasses
    import re

    module = api()
    field_names = [f.name for f in dataclasses.fields(module.ThemeTokens)]
    expected_tail = [
        "zebra",
        "active_panel_border",
        "inactive_panel_border",
        "tab_divider",
        "file_inactive_border",
        "marked_border",
        "size_bar_dir",
        "size_bar_file",
        "size_bar_current",
        "size_bar_marked",
        "pill_bg",
        "pill_fg",
    ]
    assert field_names[-12:] == expected_tail

    for stylish in (True, False):
        for dark in (False, True):
            for high_contrast in (False, True):
                tokens = module.resolve_tokens(
                    module.AppearanceState(dark=dark, high_contrast=high_contrast),
                    stylish=stylish,
                )
                for f in dataclasses.fields(module.ThemeTokens):
                    value = getattr(tokens, f.name)
                    assert re.fullmatch(r"#[0-9A-F]{6}", value), (
                        f"{f.name}={value!r} (stylish={stylish}, dark={dark}, hc={high_contrast})"
                    )


@pytest.mark.parametrize(
    ("dark", "expected"),
    [
        (
            False,
            {
                "window": "#EAEEF5",
                "surface": "#FFFFFF",
                "zebra": "#F6F8FC",
                "header": "#FAFCFF",
                "sidebar": "#E5EAF2",
                "text": "#1B2232",
                "accent": "#2B6EEB",
                "active_panel_border": "#2B6EEB",
                "inactive_panel_border": "#CFD7E4",
                "hairline": "#E4E9F2",
                "separator": "#CBD4E3",
                "tab_divider": "#D4DCE8",
                "hover": "#F1F5FC",
                "chrome_hover": "#E3EAF6",
                "file_current": "#E3EEFD",
                "size_bar_current": "#CFE1FB",
                "file_current_text": "#112446",
                "file_inactive": "#EEF2F7",
                "file_inactive_border": "#C3CDD9",
                "marked": "#FFF5E4",
                "size_bar_marked": "#F5E2BE",
                "size_bar_dir": "#DAE7FC",
                "size_bar_file": "#E8ECF3",
                "pill_bg": "#EEF2F8",
                "selection": "#0062CC",
            },
        ),
        (
            True,
            {
                "window": "#101218",
                "surface": "#161923",
                "zebra": "#1A1E2B",
                "header": "#181C27",
                "sidebar": "#131620",
                "text": "#E5E9F5",
                "accent": "#5592FF",
                "active_panel_border": "#4D8EFF",
                "inactive_panel_border": "#2A3042",
                "hairline": "#232838",
                "separator": "#343C52",
                "tab_divider": "#272D3E",
                "hover": "#1F2535",
                "chrome_hover": "#232A3C",
                "file_current": "#213659",
                "size_bar_current": "#2D4A78",
                "file_current_text": "#F2F6FF",
                "file_inactive": "#222634",
                "file_inactive_border": "#3B4358",
                "marked": "#2F271E",
                "size_bar_marked": "#4A3924",
                "size_bar_dir": "#243B64",
                "size_bar_file": "#282E3F",
                "pill_bg": "#222736",
                "selection": "#006BD6",
            },
        ),
    ],
)
def test_stylish_porcelain_and_slate_indigo_palette_values(dark: bool, expected: dict[str, str]) -> None:
    module = api()
    tokens = module.resolve_tokens(module.AppearanceState(dark=dark), stylish=True)
    for name, want in expected.items():
        assert getattr(tokens, name) == want, f"dark={dark} token {name}"
    r = int(tokens.window[1:3], 16)
    b = int(tokens.window[5:7], 16)
    assert b - r >= 6
    assert tokens.header != tokens.window


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("high_contrast", [False, True])
def test_stylish_extended_wcag_contrast_invariants(dark: bool, high_contrast: bool) -> None:
    module = api()
    tokens = module.resolve_tokens(module.AppearanceState(dark=dark, high_contrast=high_contrast), stylish=True)
    text_min = 7.0 if high_contrast else 4.5
    border_min = 4.5 if high_contrast else 3.0

    for bg in (
        tokens.surface,
        tokens.window,
        tokens.header,
        tokens.sidebar,
        tokens.zebra,
        tokens.size_bar_dir,
        tokens.size_bar_file,
    ):
        assert module.contrast_ratio(tokens.text, bg) >= text_min
        assert module.contrast_ratio(tokens.secondary, bg) >= text_min

    assert module.contrast_ratio(tokens.file_current_text, tokens.file_current) >= text_min
    assert module.contrast_ratio(tokens.file_current_text, tokens.size_bar_current) >= text_min
    assert module.contrast_ratio(tokens.file_inactive_text, tokens.file_inactive) >= text_min
    assert module.contrast_ratio(tokens.marked_text, tokens.marked) >= text_min
    assert module.contrast_ratio(tokens.marked_text, tokens.size_bar_marked) >= text_min
    assert module.contrast_ratio(tokens.pill_fg, tokens.pill_bg) >= text_min

    assert module.contrast_ratio(tokens.marked_border, tokens.surface) >= border_min
    assert module.contrast_ratio(tokens.marked_border, tokens.marked) >= border_min
    assert module.contrast_ratio(tokens.active_panel_border, tokens.window) >= border_min
    assert module.contrast_ratio(tokens.active_panel_border, tokens.surface) >= border_min
    assert module.contrast_ratio(tokens.border, tokens.surface) >= border_min
    assert module.contrast_ratio(tokens.border, tokens.window) >= border_min
    if high_contrast:
        assert tokens.inactive_panel_border == tokens.border
        assert tokens.hairline == tokens.border


def test_stylish_overrides_native_text_while_classic_honors_it() -> None:
    module = api()
    native_colors = {
        "text": "#003322",
        "secondary": "#224433",
        "window": "#ECECEC",
        "surface": "#FFFFFF",
    }
    stylish_tokens = module.resolve_tokens(
        module.AppearanceState(dark=False, system_colors=native_colors),
        stylish=True,
    )
    assert stylish_tokens.text == "#1B2232"
    assert stylish_tokens.secondary == "#58637A"
    assert stylish_tokens.window == "#EAEEF5"

    classic_tokens = module.resolve_tokens(
        module.AppearanceState(dark=False, system_colors=native_colors),
        stylish=False,
    )
    assert classic_tokens.text == "#003322"
    assert classic_tokens.secondary == "#224433"
    assert classic_tokens.window == "#ECECEC"


def test_classic_default_neutral_palette_unchanged() -> None:
    module = api()
    light = module.resolve_tokens(module.AppearanceState(dark=False), stylish=False)
    assert light.window == "#F5F5F7"
    assert light.surface == "#FFFFFF"
    assert light.file_inactive == "#E3E3E6"
    assert light.marked == "#E5EEF8"
    assert light.selection == "#0062CC"

    dark = module.resolve_tokens(module.AppearanceState(dark=True), stylish=False)
    assert dark.window == "#28282B"
    assert dark.surface == "#1E1E20"
    assert dark.file_inactive == "#3A3A3E"
    assert dark.marked == "#20354C"
    assert dark.selection == "#006BD6"


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("high_contrast", [False, True])
@pytest.mark.parametrize("accent", ["#D93870", "#22AA66", "#FFCC00", "#111111"])
def test_active_panel_border_follows_custom_accent_with_contrast(
    dark: bool, high_contrast: bool, accent: str
) -> None:
    module = api()
    default_tokens = module.resolve_tokens(
        module.AppearanceState(dark=dark, high_contrast=high_contrast),
        stylish=True,
    )
    custom_tokens = module.resolve_tokens(
        module.AppearanceState(dark=dark, high_contrast=high_contrast, accent=accent),
        stylish=True,
    )
    border_min = 4.5 if high_contrast else 3.0
    assert custom_tokens.active_panel_border != default_tokens.active_panel_border
    assert module.contrast_ratio(custom_tokens.active_panel_border, custom_tokens.window) >= border_min
    assert module.contrast_ratio(custom_tokens.active_panel_border, custom_tokens.surface) >= border_min
    # Marked palette stays warm amber even with a custom system accent.
    assert custom_tokens.marked == default_tokens.marked
    assert custom_tokens.marked_text == default_tokens.marked_text
    assert custom_tokens.marked_border == default_tokens.marked_border
