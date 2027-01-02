"""Sample texts, Unicode block jump, WOFF2 guidance and comparison of two fonts."""
from __future__ import annotations

import struct
from pathlib import Path

import pytest
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer import font_helpers, font_loader, font_panel
from atbcmder.ui.universal_viewer.font_helpers import build_sfnt, parse_sfnt_metadata, rename_family
from atbcmder.ui.universal_viewer.font_panel import WOFF2_INSTALL_COMMAND, FontPanel
from atbcmder.ui.universal_viewer.font_specimens import KERNING, SPECIMENS
from atbcmder.ui.universal_viewer.unicode_blocks import _STARTS, block_name, blocks_of
from tests.viewer._fonts import system_ttf
from tests.viewer._loading import wait_loaded


@pytest.fixture
def ttf() -> str:
    path = system_ttf()
    if path is None:
        pytest.skip("no system TrueType font")
    return path


@pytest.fixture
def panel(qtbot) -> FontPanel:
    widget = FontPanel()
    qtbot.addWidget(widget)
    return widget


# -- Unicode blocks ---------------------------------------------------------

def test_block_table_is_sorted() -> None:
    assert _STARTS == sorted(set(_STARTS)) and _STARTS[0] == 0
    assert [block_name(ord(c)) for c in "aé中한😀"] == [
        "Basic Latin", "Latin-1 Supplement", "CJK Unified Ideographs", "Hangul Syllables", "Emoticons"]


def test_runs_cover_every_codepoint_once() -> None:
    codepoints = sorted({0x20, 0x41, 0x7F, 0x80, 0x3B1, 0x4E00, 0x9FFF, 0x1F600, 0x10FFFF})
    runs = blocks_of(codepoints)
    assert [name for name, _first, _count in runs][:3] == ["Basic Latin", "Latin-1 Supplement", "Greek and Coptic"]
    position = 0
    for _name, first, count in runs:
        assert first == position and count > 0
        position += count
    assert position == len(codepoints) and blocks_of([]) == []


def test_jump_to_a_block_selects_its_first_glyph(panel, ttf) -> None:
    panel.load(ttf)
    wait_loaded(panel)
    assert panel.block_combo.count() > 1 and panel.block_combo.currentIndex() == -1
    panel.glyph_filter_input.setText("A")
    clipboard = QApplication.clipboard()
    clipboard.setText("untouched")
    last = panel.block_combo.count() - 1
    panel.block_combo.setCurrentIndex(last)
    panel.block_combo.activated.emit(last)
    first = panel.block_combo.itemData(last)
    assert panel._selected_codepoint == panel._all_codepoints[first]
    assert panel.glyph_list.currentItem().text() == chr(panel._all_codepoints[first])
    assert panel.glyph_filter_input.text() == "" and clipboard.text() == "untouched"


# -- sample texts -----------------------------------------------------------

def test_sample_texts_reach_the_waterfall(panel, ttf) -> None:
    panel.load(ttf)
    wait_loaded(panel)
    panel.specimen_combo.activated.emit(0)
    assert all(label.text() == KERNING.text for _size, label in panel._waterfall_labels)
    panel.specimen_combo.setCurrentIndex(0)
    panel.preview_input.setText("own text")
    assert panel.specimen_combo.currentIndex() == -1


def test_languages_without_letters_in_the_font_are_disabled(panel) -> None:
    panel._all_codepoints = list(range(0x20, 0x250))
    panel._mark_supported_specimens()
    enabled = {
        panel.specimen_combo.itemText(i) for i in range(panel.specimen_combo.count())
        if panel.specimen_combo.model().item(i).isEnabled()}
    assert {"English", "Deutsch", "Polski"} <= enabled
    assert not {"日本語", "Русский", "العربية"} & enabled


def test_names_are_unique() -> None:
    assert len({s.name for s in SPECIMENS}) == len(SPECIMENS) and all(s.text for s in SPECIMENS)


# -- WOFF2 ------------------------------------------------------------------

def _unavailable(_raw: bytes) -> bytes:
    raise font_helpers.Woff2UnavailableError("missing")


def test_guidance_offers_the_install_command(panel, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(font_helpers, "decode_woff2_to_sfnt", _unavailable)
    path = tmp_path / "a.woff2"
    path.write_bytes(b"wOF2" + b"\0" * 60)
    panel.load(str(path))
    wait_loaded(panel)
    assert "fonttools" in panel.error_label.text() and not panel.btn_copy_install.isHidden()
    panel.btn_copy_install.click()
    assert QApplication.clipboard().text() == WOFF2_INSTALL_COMMAND
    panel.load(str(tmp_path / "missing.ttf"))
    assert panel.btn_copy_install.isHidden()


def test_font_unpacked_by_the_system_has_metadata(panel, ttf, tmp_path, monkeypatch) -> None:
    """macOS reads WOFF2 itself; the test hands it the bytes of an ordinary font."""
    path = tmp_path / "a.woff2"
    path.write_bytes(b"wOF2" + b"\0" * 60)
    data = font_loader.FontData(b"", Path(ttf).read_bytes())
    monkeypatch.setattr(font_panel, "read_font", lambda *_args: data)
    panel.load(str(path))
    wait_loaded(panel)
    assert panel._error_state is None
    assert panel._metadata is not None and len(panel._metadata.codepoints) > 100
    assert panel._metadata.family


# -- comparison -------------------------------------------------------------

def _compare(panel: FontPanel, first: str, qtbot):
    panel.load(first)
    wait_loaded(panel)
    assert panel._compare is None  # built on demand
    panel.view_tabs.setCurrentWidget(panel.compare_tab)
    assert panel._compare is not None
    return panel._compare


def test_two_files_with_the_same_name_stay_apart(panel, ttf, qtbot) -> None:
    view = _compare(panel, ttf, qtbot)
    view.load_second(ttf)
    qtbot.waitUntil(lambda: not view.is_loading, timeout=10_000)
    _size, first, second = view._samples[0]
    assert first.font().family() == panel._font_family
    assert second.font().family() == "ATBCmder Comparison"
    assert panel._font_family in view.second_title.text()
    assert view._metrics[0].text() == view._metrics[1].text() != ""
    panel.preview_input.setText("Same text")
    assert first.text() == second.text() == "Same text"


def test_choosing_an_installed_font_releases_the_file(panel, ttf, qtbot) -> None:
    view = _compare(panel, ttf, qtbot)
    view.load_second(ttf)
    qtbot.waitUntil(lambda: not view.is_loading, timeout=10_000)
    assert view._file_font_id >= 0
    view.font_combo.currentFontChanged.emit(view.font_combo.currentFont())
    assert view._file_font_id == -1 and view.second_title.text() == ""
    assert "ATBCmder Comparison" not in QFontDatabase.families()


def test_damaged_second_font_is_reported(panel, ttf, tmp_path, qtbot) -> None:
    view = _compare(panel, ttf, qtbot)
    bad = tmp_path / "bad.ttf"
    bad.write_bytes(b"not a font")
    view.load_second(str(bad))
    qtbot.waitUntil(lambda: not view.is_loading, timeout=10_000)
    assert view.second_title.text()
    panel.cleanup()
    assert view.first_title.text() == "" and view._file_font_id == -1
    panel.retranslate_ui()


# -- font files -------------------------------------------------------------

def test_renamed_font_keeps_its_other_tables(ttf) -> None:
    original = Path(ttf).read_bytes()
    renamed = rename_family(original, "Other Name")
    if renamed is None:
        pytest.skip("font collection")
    before, after = parse_sfnt_metadata(original), parse_sfnt_metadata(renamed)
    assert after.family == "Other Name"
    assert after.codepoints == before.codepoints and after.num_glyphs == before.num_glyphs


@pytest.mark.parametrize("data", [
    b"", b"ttcf" + b"\0" * 40, b"\0\1\0\0", struct.pack(">I4H", 0x00010000, 0, 0, 0, 0),
    struct.pack(">I4H", 0x00010000, 900, 0, 0, 0) + b"name"])
def test_fonts_that_cannot_be_renamed(data: bytes) -> None:
    assert rename_family(data, "X") is None


def test_built_font_can_be_read_back() -> None:
    renamed = rename_family(build_sfnt({"name": b"\0" * 6}), "Built")
    assert renamed is not None and parse_sfnt_metadata(renamed).family == "Built"
