"""Unit tests for FontPanel in Universal Viewer."""
from __future__ import annotations

import glob
import os
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.font_panel import FontPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


def test_font_panel_load(qapp: QApplication):
    # Search for available TTF fonts on system
    fonts = (
        glob.glob("/System/Library/Fonts/**/*.ttf", recursive=True)
        + glob.glob("/Library/Fonts/**/*.ttf", recursive=True)
        + glob.glob("/usr/share/fonts/**/*.ttf", recursive=True)
    )
    if not fonts:
        pytest.skip("No TTF font found on system.")

    font_path = fonts[0]
    panel = FontPanel()
    panel.load(font_path)
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()
    assert panel._font_id >= 0
    assert panel._font_family != ""
    assert panel.font_title_label.text() == panel._font_family

    # Verify custom preview text updates waterfall
    panel.preview_input.setText("Testing Typography 123")
    for _, lbl in panel._waterfall_labels:
        assert lbl.text() == "Testing Typography 123"

    panel.btn_reset_text.click()
    assert panel.preview_input.text() != "Testing Typography 123"

    # Verify zoom methods
    panel.zoom_in()
    panel.zoom_out()
    panel.reset_zoom()

    # Verify search and retranslate
    panel.show_search_bar()
    panel.retranslate_ui()
    assert panel.input_lbl.text() != ""
    assert panel.ac_title.text() != ""

    panel.cleanup()
    assert panel._font_id == -1
    panel.deleteLater()


def test_font_panel_corrupt(tmp_path, qapp: QApplication):
    corrupt_font = tmp_path / "fake.ttf"
    corrupt_font.write_bytes(b"NOT A REAL FONT")

    panel = FontPanel()
    panel.load(str(corrupt_font))
    assert not panel.error_banner.isHidden()
    panel.cleanup()
    panel.deleteLater()


def test_dialog_routes_font(tmp_path, qapp: QApplication):
    fake_font = tmp_path / "custom.otf"
    fake_font.write_bytes(b"OTF FONT")

    dlg = UniversalViewerDialog(str(fake_font))
    assert isinstance(dlg.stack.currentWidget(), FontPanel)
    dlg.close()
    dlg.deleteLater()
