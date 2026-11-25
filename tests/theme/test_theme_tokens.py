"""Semantic colors must remain legible under system and fallback appearances."""
from __future__ import annotations

import importlib

import pytest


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
    assert module.contrast_ratio(tokens.selection_text, tokens.selection) >= 4.5
    assert module.contrast_ratio(tokens.focus, tokens.surface) >= 3
    if not high_contrast:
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
