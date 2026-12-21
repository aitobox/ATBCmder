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
