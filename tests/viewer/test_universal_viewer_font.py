"""Unit tests for FontPanel, font_helpers, and font_woff in Universal Viewer."""
from __future__ import annotations

import glob
import os
import struct
import sys
import types
import zlib

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from atbcmder.core.i18n import change_language
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.font_helpers import (
    Woff2UnavailableError,
    decode_woff2_to_sfnt,
    filter_codepoints,
    format_codepoint,
    parse_sfnt_metadata,
)
from atbcmder.ui.universal_viewer.font_panel import FontPanel
from atbcmder.ui.universal_viewer.font_woff import WoffError, woff_to_sfnt
from tests.viewer._loading import wait_loaded


def _system_ttf() -> str | None:
    found = (
        glob.glob("/System/Library/Fonts/**/*.ttf", recursive=True)
        + glob.glob("/Library/Fonts/**/*.ttf", recursive=True)
        + glob.glob("/usr/share/fonts/**/*.ttf", recursive=True)
    )
    return sorted(found)[0] if found else None


def _sfnt_to_woff(sfnt: bytes) -> bytes:
    """Minimal WOFF 1.0 encoder for test fixtures (zlib per table)."""
    flavor, num_tables = struct.unpack_from(">IH", sfnt, 0)
    records = [struct.unpack_from(">4sIII", sfnt, 12 + 16 * i) for i in range(num_tables)]
    directory = bytearray()
    body = bytearray()
    offset = 44 + 20 * num_tables
    for tag, checksum, tbl_off, length in records:
        raw = sfnt[tbl_off : tbl_off + length]
        packed = zlib.compress(raw)
        data = packed if len(packed) < len(raw) else raw
        directory += struct.pack(">4sIIII", tag, offset + len(body), len(data), length, checksum)
        body += data + b"\0" * (-len(data) % 4)
    total = 44 + len(directory) + len(body)
    header = struct.pack(
        ">4sIIHHIHHIIIII", b"wOFF", flavor, total, num_tables, 0, len(sfnt), 1, 0, 0, 0, 0, 0, 0
    )
    return header + bytes(directory) + bytes(body)


def test_font_panel_load(qapp: QApplication):
    font_path = _system_ttf()
    if not font_path:
        pytest.skip("No TTF font found on system.")

    panel = FontPanel()
    panel.load(font_path)
    wait_loaded(panel)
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
    wait_loaded(panel)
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


def test_woff_round_trips_to_sfnt():
    ttf = _system_ttf()
    if ttf is None:
        pytest.skip("no system TrueType font")
    sfnt = open(ttf, "rb").read()
    rebuilt = woff_to_sfnt(_sfnt_to_woff(sfnt))
    assert rebuilt[:4] == sfnt[:4]
    with pytest.raises(WoffError):
        woff_to_sfnt(b"wOFF" + b"\0" * 10)
    with pytest.raises(WoffError):
        woff_to_sfnt(b"not a font at all, definitely not")


def test_font_panel_loads_woff_in_memory(tmp_path, qtbot):
    ttf = _system_ttf()
    if ttf is None:
        pytest.skip("no system TrueType font")
    woff = tmp_path / "web.woff"
    woff.write_bytes(_sfnt_to_woff(open(ttf, "rb").read()))
    panel = FontPanel()
    qtbot.addWidget(panel)
    panel.load(str(woff))
    wait_loaded(panel)
    assert panel.error_banner.isHidden(), panel.error_label.text()
    assert panel._font_family
    panel.cleanup()


def test_font_zoom_keeps_point_labels_in_sync(qtbot):
    panel = FontPanel()
    qtbot.addWidget(panel)
    first_tag = panel._waterfall_tags[0]
    first_label = panel._waterfall_labels[0][1]
    panel.zoom_in()
    assert first_tag.text() == f"{first_label.font().pointSize()} pt"
    panel.zoom_out()
    panel.zoom_out()
    assert first_tag.text() == f"{first_label.font().pointSize()} pt"


def test_font_panel_placeholder_and_cleanup_release_family(qtbot):
    panel = FontPanel()
    qtbot.addWidget(panel)
    assert panel.preview_input.placeholderText()
    ttf = _system_ttf()
    if ttf is None:
        pytest.skip("no system TrueType font")
    panel.load(ttf)
    wait_loaded(panel)
    family = panel._font_family
    assert panel.alpha_upper.font().family() == family
    panel.cleanup()
    assert panel._font_id == -1
    assert all(lbl.font().family() != family for _s, lbl in panel._waterfall_labels)


def test_font_woff2_friendly_fallback_and_mocked_decode(tmp_path, qtbot, monkeypatch):
    woff2_file = tmp_path / "sample.woff2"
    woff2_file.write_bytes(b"wOF2" + b"\x00" * 60)

    # 1. Friendly non-blocking fallback when fontTools/brotli is unavailable
    def _raise_unavail(_raw: bytes) -> bytes:
        raise Woff2UnavailableError("missing fonttools")

    monkeypatch.setattr("atbcmder.ui.universal_viewer.font_helpers.decode_woff2_to_sfnt", _raise_unavail)
    panel = FontPanel()
    qtbot.addWidget(panel)
    panel.load(str(woff2_file))
    wait_loaded(panel)
    assert not panel.error_banner.isHidden()
    assert "fonttools" in panel.error_label.text().lower()
    panel.cleanup()

    # 2. Verify decode_woff2_to_sfnt succeeds when fontTools.ttLib.woff2 is available
    ttf = _system_ttf()
    if ttf is not None:
        real_sfnt = open(ttf, "rb").read()
        fake_woff2_mod = types.ModuleType("fontTools.ttLib.woff2")
        fake_woff2_mod.decompress = lambda src, dst: dst.write(real_sfnt)
        fake_ttlib = types.ModuleType("fontTools.ttLib")
        fake_ttlib.woff2 = fake_woff2_mod
        fake_ft = types.ModuleType("fontTools")
        fake_ft.ttLib = fake_ttlib
        fake_brotli = types.ModuleType("brotli")

        monkeypatch.setitem(sys.modules, "brotli", fake_brotli)
        monkeypatch.setitem(sys.modules, "fontTools", fake_ft)
        monkeypatch.setitem(sys.modules, "fontTools.ttLib", fake_ttlib)
        monkeypatch.setitem(sys.modules, "fontTools.ttLib.woff2", fake_woff2_mod)

        decoded = decode_woff2_to_sfnt(b"wOF2" + b"\x00" * 60)
        assert decoded[:4] == real_sfnt[:4]


def test_font_features_no_fallback_glyph_grid_and_metadata(qtbot):
    ttf = _system_ttf()
    if ttf is None:
        pytest.skip("no system TrueType font")

    panel = FontPanel()
    qtbot.addWidget(panel)
    panel.load(ttf)
    wait_loaded(panel)

    # Metadata table populated from pure-Python SFNT parser
    assert panel.metadata_table.rowCount() >= 5
    props = {panel.metadata_table.item(r, 0).text() for r in range(panel.metadata_table.rowCount())}
    assert "SFNT Format" in props
    assert "Glyph Count" in props
    assert "Units per EM" in props

    # Real Unicode glyph grid populated and filterable
    assert len(panel._all_codepoints) > 0
    assert panel.glyph_list.count() > 0

    first_item = panel.glyph_list.item(0)
    assert first_item is not None
    copied: list[tuple[int, str]] = []
    panel.glyph_copied.connect(lambda cp, txt: copied.append((cp, txt)))

    # Click-to-copy glyph & metrics inspection
    panel._on_glyph_item_clicked(first_item)
    cp = first_item.data(Qt.ItemDataRole.UserRole)
    assert copied == [(cp, chr(cp))]
    assert format_codepoint(cp) in panel.glyph_meta_label.text()
    assert "Advance:" in panel.glyph_meta_label.text()

    # Copy codepoint button
    panel._copy_selected_codepoint()
    assert copied[-1] == (cp, format_codepoint(cp))

    # OpenType feature toggles apply to QFont
    panel.set_opentype_feature("smcp", True)
    panel.set_opentype_feature("liga", False)
    applied = panel.alpha_upper.font()
    assert applied.featureValue(QFont.Tag("smcp")) == 1
    assert applied.featureValue(QFont.Tag("liga")) == 0

    # NoFontMerging toggle applies QFont.StyleStrategy.NoFontMerging
    panel.set_no_font_merging(True)
    assert panel.alpha_upper.font().styleStrategy() == QFont.StyleStrategy.NoFontMerging
    panel.set_no_font_merging(False)
    assert panel.alpha_upper.font().styleStrategy() != QFont.StyleStrategy.NoFontMerging

    # Variable axis programmatic API applies QFont.setVariableAxis
    panel.set_variable_axis("wght", 700.0)
    assert panel.alpha_upper.font().variableAxisValue(QFont.Tag("wght")) == pytest.approx(700.0)

    # Glyph filter helper
    filtered = filter_codepoints([0x0041, 0x0042, 0x0030], "U+0041")
    assert filtered == [0x0041]
    filtered_name = filter_codepoints([0x0041, 0x0042, 0x0030], "DIGIT ZERO")
    assert filtered_name == [0x0030]

    panel.cleanup()


def test_font_panel_variable_font_and_ttc_and_i18n(qtbot):
    panel = FontPanel()
    qtbot.addWidget(panel)

    # Test real variable font on macOS if present
    var_font = "/System/Library/Fonts/SFNS.ttf"
    if os.path.isfile(var_font):
        meta = parse_sfnt_metadata(open(var_font, "rb").read())
        assert len(meta.axes) >= 1
        panel.load(var_font)
        wait_loaded(panel)
        assert not panel.variable_axes_frame.isHidden()
        assert len(panel._axis_controls) >= 1
        first_tag = next(iter(panel._axis_controls))
        slider, _lbl, info = panel._axis_controls[first_tag]
        slider.setValue(int(round(info.max_value * 10)))
        assert panel.alpha_upper.font().variableAxisValue(QFont.Tag(first_tag)) == pytest.approx(
            info.max_value, abs=0.2
        )
        panel.reset_variable_axes()
        assert panel.alpha_upper.font().variableAxisValue(QFont.Tag(first_tag)) == pytest.approx(
            info.default_value, abs=0.2
        )

    # Test real TTC collection on macOS if present
    ttc_font = "/System/Library/Fonts/Helvetica.ttc"
    if os.path.isfile(ttc_font):
        meta = parse_sfnt_metadata(open(ttc_font, "rb").read())
        assert meta.num_faces >= 2
        panel.load(ttc_font)
        wait_loaded(panel)
        assert panel.family_combo.count() >= 1
        assert panel.style_combo.count() >= 1
        if panel.style_combo.count() > 1:
            panel.style_combo.setCurrentIndex(1)
            assert panel._font_style == panel.style_combo.currentText()

    # Dynamic i18n
    try:
        change_language("zh_CN")
        panel.retranslate_ui()
        assert panel.btn_no_fallback.text() == "禁用回退"
        assert panel.view_tabs.tabText(0) == "字号瀑布流"
        assert panel.view_tabs.tabText(1) == "字形表"
        assert panel.view_tabs.tabText(2) == "元数据"
        assert panel.btn_copy_char.text() == "复制字符"
        assert panel.btn_copy_codepoint.text() == "复制码点"
    finally:
        change_language("en")
        panel.cleanup()
