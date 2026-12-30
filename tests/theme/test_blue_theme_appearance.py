"""Colored actions, blue panel layers and visible function-key bezels."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QPushButton, QWidget

from atbcmder.core.config import Config
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_tokens import AppearanceState, contrast_ratio, resolve_tokens
from atbcmder.ui.file_row_style import RowState, resolve_row_style


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("high_contrast", [False, True])
def test_blue_chrome_has_readable_distinct_panel_layers(dark: bool, high_contrast: bool) -> None:
    # A neutral native window color must not erase the approved blue framing.
    tokens = resolve_tokens(AppearanceState(dark=dark, high_contrast=high_contrast,
                                           system_colors={"window": "#28282B" if dark else "#ECECEC"}))
    window = QColor(tokens.window)
    assert window.blue() - window.red() >= 6
    assert tokens.header != tokens.window
    for surface in (tokens.surface, tokens.window, tokens.header):
        assert contrast_ratio(tokens.secondary, surface) >= (7 if high_contrast else 4.5)
        assert contrast_ratio(tokens.text, surface) >= 4.5
    assert contrast_ratio(tokens.border, tokens.window) >= 3
    assert contrast_ratio(tokens.border, tokens.surface) >= 3
    border_min = 4.5 if high_contrast else 3.0
    text_min = 7.0 if high_contrast else 4.5
    assert contrast_ratio(tokens.active_panel_border, tokens.window) >= border_min
    assert contrast_ratio(tokens.marked_border, tokens.surface) >= border_min
    assert contrast_ratio(tokens.marked_border, tokens.marked) >= border_min
    assert contrast_ratio(tokens.marked_text, tokens.marked) >= text_min
    assert contrast_ratio(tokens.pill_fg, tokens.pill_bg) >= text_min


@pytest.mark.parametrize("dark,want", [(False, "#E3EEFD"), (True, "#213659")])
def test_current_file_uses_blue_tint_without_changing_menu_highlight(dark: bool, want: str) -> None:
    tokens = resolve_tokens(AppearanceState(dark=dark))
    row = resolve_row_style(tokens, RowState(current=True, focused=True))
    marked = resolve_row_style(tokens, RowState(marked=True))
    both = resolve_row_style(tokens, RowState(current=True, focused=True, marked=True))
    assert row.background == want
    assert row.background != tokens.selection
    assert row.background != marked.background
    assert marked.background == tokens.marked
    assert both.background == marked.background
    assert both.foreground == tokens.marked_text
    assert both.cursor_outline is not None
    assert contrast_ratio(row.foreground, row.background) >= 4.5
    assert contrast_ratio(marked.foreground, marked.background) >= 4.5
    assert contrast_ratio(tokens.selection_text, tokens.selection) >= 4.5


def _pixel(image: QImage, x: int, y: int) -> QColor:
    scale = image.devicePixelRatio()
    return image.pixelColor(round(x * scale), round(y * scale))


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("font_size", [14, 28])
@pytest.mark.parametrize("high_contrast", [False, True])
def test_fkey_surface_and_outline_are_visible(qapp, qtbot, monkeypatch, fake_appearance_provider,
                                             dark: bool, font_size: int, high_contrast: bool) -> None:
    Config().set("ui", "font_size", font_size)
    fake_appearance_provider.current = AppearanceState(dark=dark, high_contrast=high_contrast)
    manager = ThemeManager(appearance_provider=fake_appearance_provider)
    monkeypatch.setattr(ThemeManager, "_instance", manager)
    manager.apply("stylish")
    host = QWidget()
    qtbot.addWidget(host)
    host.setAutoFillBackground(True)
    host.resize(340, 110)
    button = QPushButton("F5 Copy", host)
    button.setObjectName("FKeyButton")
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setGeometry(30, 20, 280, 76)
    host.show()
    qtbot.mouseMove(host, QPoint(5, 5))
    qapp.processEvents()
    image = button.grab().toImage()
    frame = _pixel(host.grab().toImage(), 5, 5)
    surface = _pixel(image, 140, 5)
    outline = _pixel(image, 140, 0)
    assert surface != frame
    if high_contrast:
        assert contrast_ratio(outline.name(), surface.name()) >= 4.5
        assert contrast_ratio(outline.name(), frame.name()) >= 4.5
    else:
        assert outline.name().upper() == manager.tokens().hairline
        assert outline != surface
        assert outline != frame


def test_classic_tokens_keep_their_neutral_palette(qapp, fake_appearance_provider) -> None:
    manager = ThemeManager(appearance_provider=fake_appearance_provider)
    manager.apply("classic")
    assert manager.tokens().window == "#F5F5F7"
    assert manager.tokens().surface == "#FFFFFF"
