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


# ---------------------------------------------------------------------------
# WOFF loading, zoom labels, placeholder and cleanup
# ---------------------------------------------------------------------------

def _system_ttf() -> str | None:
    found = (glob.glob("/System/Library/Fonts/**/*.ttf", recursive=True)
             + glob.glob("/Library/Fonts/**/*.ttf", recursive=True)
             + glob.glob("/usr/share/fonts/**/*.ttf", recursive=True))
    return sorted(found)[0] if found else None


def _sfnt_to_woff(sfnt: bytes) -> bytes:
    """Minimal WOFF 1.0 encoder for test fixtures (zlib per table)."""
    import struct
    import zlib
    flavor, num_tables = struct.unpack_from(">IH", sfnt, 0)
    records = [struct.unpack_from(">4sIII", sfnt, 12 + 16 * i) for i in range(num_tables)]
    directory = bytearray()
    body = bytearray()
    offset = 44 + 20 * num_tables
    for tag, checksum, tbl_off, length in records:
        raw = sfnt[tbl_off:tbl_off + length]
        packed = zlib.compress(raw)
        data = packed if len(packed) < len(raw) else raw
        directory += struct.pack(">4sIIII", tag, offset + len(body), len(data), length, checksum)
        body += data + b"\0" * (-len(data) % 4)
    total = 44 + len(directory) + len(body)
    header = struct.pack(">4sIIHHIHHIIIII", b"wOFF", flavor, total, num_tables, 0, len(sfnt),
                         1, 0, 0, 0, 0, 0, 0)
    return header + bytes(directory) + bytes(body)


def test_woff_round_trips_to_sfnt():
    import pytest
    from atbcmder.ui.universal_viewer.font_woff import WoffError, woff_to_sfnt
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
    import pytest
    ttf = _system_ttf()
    if ttf is None:
        pytest.skip("no system TrueType font")
    woff = tmp_path / "web.woff"
    woff.write_bytes(_sfnt_to_woff(open(ttf, "rb").read()))
    panel = FontPanel()
    qtbot.addWidget(panel)
    panel.load(str(woff))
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
    import pytest
    panel = FontPanel()
    qtbot.addWidget(panel)
    assert panel.preview_input.placeholderText()
    ttf = _system_ttf()
    if ttf is None:
        pytest.skip("no system TrueType font")
    panel.load(ttf)
    family = panel._font_family
    assert panel.alpha_upper.font().family() == family
    panel.cleanup()
    assert panel._font_id == -1
    assert all(lbl.font().family() != family for _s, lbl in panel._waterfall_labels)
