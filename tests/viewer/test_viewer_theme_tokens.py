"""#458: viewer chrome reads its colours from theme tokens."""
from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import AppearanceState, contrast_ratio, resolve_tokens
from atbcmder.ui.universal_viewer.data_panel import DataPanel
from atbcmder.ui.universal_viewer.email_panel import EmailPanel
from atbcmder.ui.universal_viewer.font_panel import FontPanel
from atbcmder.ui.universal_viewer.notebook_panel import NotebookPanel
from atbcmder.ui.universal_viewer.presentation_panel import PresentationPanel
from atbcmder.ui.universal_viewer.viewer_palette import mix, palette_from_tokens, viewer_palette
from tests.viewer._palettes import create_dark_palette, create_light_palette


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("high_contrast", [False, True])
@pytest.mark.parametrize("stylish", [False, True])
def test_viewer_text_roles_meet_contrast(dark: bool, high_contrast: bool, stylish: bool) -> None:
    tokens = resolve_tokens(AppearanceState(dark=dark, high_contrast=high_contrast), stylish=stylish)
    pal = palette_from_tokens(tokens, dark=dark, high_contrast=high_contrast)
    minimum = 7.0 if high_contrast else 4.5
    pairs = [
        (pal.title_fg, pal.canvas_bg), (pal.title_fg, pal.header_bg), (pal.title_fg, pal.card_bg),
        (pal.body_fg, pal.canvas_bg), (pal.body_fg, pal.btn_hover), (pal.body_fg, pal.table_alt),
        (pal.secondary_fg, pal.canvas_bg), (pal.secondary_fg, pal.header_bg), (pal.secondary_fg, pal.card_bg),
        (pal.link_fg, pal.canvas_bg), (pal.link_fg, pal.header_bg),
        (pal.selected_fg, pal.selected_bg),
        (pal.err_fg, pal.err_bg), (pal.warn_fg, pal.warn_bg),
    ]
    for foreground, background in pairs:
        assert contrast_ratio(foreground, background) >= minimum, (foreground, background)
    assert contrast_ratio(pal.on_accent, pal.accent) >= 4.5


def test_mix_blends_channels() -> None:
    assert mix("#FF0000", "#0000FF", 1.0) == "#FF0000"
    assert mix("#FF0000", "#0000FF", 0.0) == "#0000FF"
    assert mix("#FFFFFF", "#000000", 0.5) == "#808080"


def _chrome(panel: object) -> str:
    if isinstance(panel, FontPanel):
        return panel.header_frame.styleSheet()
    if isinstance(panel, (EmailPanel, NotebookPanel)):
        return panel.header_card.styleSheet()
    if isinstance(panel, DataPanel):
        return panel.top_bar.styleSheet()
    assert isinstance(panel, PresentationPanel)
    return panel.info_lbl.styleSheet()


def _expected(panel: object) -> str:
    pal = viewer_palette()
    return pal.secondary_fg if isinstance(panel, PresentationPanel) else pal.header_bg


def test_viewers_follow_appearance_switch_immediately(qapp: QApplication) -> None:
    tm = ThemeManager.instance()
    original = qapp.palette()
    panels: list = []
    try:
        qapp.setPalette(create_light_palette())
        tm.apply("light")
        panels = [FontPanel(), EmailPanel(), NotebookPanel(), PresentationPanel(), DataPanel()]
        light = {type(p).__name__: _expected(p) for p in panels}
        for panel in panels:
            assert light[type(panel).__name__] in _chrome(panel)

        qapp.setPalette(create_dark_palette())
        tm.apply("dark")
        for panel in panels:
            expected = _expected(panel)
            assert expected != light[type(panel).__name__]
            assert expected in _chrome(panel), type(panel).__name__
    finally:
        qapp.setPalette(original)
        tm.apply("stylish")
        for panel in panels:
            panel.cleanup()
            panel.deleteLater()


def test_email_body_keeps_document_colours(qapp: QApplication) -> None:
    tm = ThemeManager.instance()
    original = qapp.palette()
    panel = None
    try:
        qapp.setPalette(create_light_palette())
        tm.apply("light")
        panel = EmailPanel()
        assert "#ffffff" in panel.browser.styleSheet().lower()
        qapp.setPalette(create_dark_palette())
        tm.apply("dark")
        assert "#1e1e20" in panel.browser.styleSheet().lower()
    finally:
        qapp.setPalette(original)
        tm.apply("stylish")
        if panel is not None:
            panel.cleanup()
            panel.deleteLater()
