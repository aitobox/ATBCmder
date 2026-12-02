# tests/test_file_type_detector.py
import os
import tempfile
import pytest
from atbcmder.core.file_type_detector import (
    is_viewer_supported,
    is_known_binary_extension,
    is_known_text_extension,
)

def test_panel_extensions_supported():
    assert is_viewer_supported("test.png") is True
    assert is_viewer_supported("test.jpg") is True
    assert is_viewer_supported("test.mp4") is True
    assert is_viewer_supported("test.mp3") is True
    assert is_viewer_supported("test.epub") is True
    assert is_viewer_supported("test.json") is True

def test_binary_blacklist_rejected():
    assert is_known_binary_extension(".dmg") is True
    assert is_known_binary_extension(".pkg") is True
    assert is_known_binary_extension(".exe") is True
    assert is_known_binary_extension(".iso") is True
    assert is_known_binary_extension(".sketch") is True
    assert is_viewer_supported("installer.dmg") is False
    assert is_viewer_supported("archive.iso") is False
    assert is_viewer_supported("program.exe") is False
    assert is_viewer_supported("design.sketch") is False
    # Apple iWork and ODF/macro formats are routed to built-in Office panels
    assert is_viewer_supported("document.pages") is True
    assert is_viewer_supported("sheet.numbers") is True
    assert is_viewer_supported("deck.key") is True
    assert is_viewer_supported("macro.xlsm") is True
    assert is_viewer_supported("calc.ods") is True
    assert is_viewer_supported("slides.odp") is True

def test_code_and_text_extensions_supported():
    assert is_known_text_extension(".py") is True
    assert is_known_text_extension(".txt") is True
    assert is_known_text_extension(".md") is True
    assert is_known_text_extension(".rs") is True
    assert is_known_text_extension(".yml") is True
    assert is_viewer_supported("main.py") is True
    assert is_viewer_supported("notes.txt") is True
    assert is_viewer_supported("README.md") is True
    assert is_viewer_supported("config.yaml") is True

def test_content_sniffing_for_unknown_extensions(tmp_path):
    # Extensionless text file
    txt_file = tmp_path / "LICENSE"
    txt_file.write_text("MIT License\nCopyright 2026", encoding="utf-8")
    assert is_viewer_supported(str(txt_file)) is True

    # Empty file
    empty_file = tmp_path / "empty_file"
    empty_file.write_bytes(b"")
    assert is_viewer_supported(str(empty_file)) is True

    # Extensionless binary file with null byte
    bin_file = tmp_path / "custom_binary"
    bin_file.write_bytes(b"\x7fELF\x02\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00")
    assert is_viewer_supported(str(bin_file)) is False

    # Unknown extension with binary content
    dat_bin = tmp_path / "sample.dat"
    dat_bin.write_bytes(b"DATA\x00\x01\x02\x03\xff")
    assert is_viewer_supported(str(dat_bin)) is False

    # Unknown extension with plain text content
    dat_txt = tmp_path / "sample_text.dat"
    dat_txt.write_text("key1=value1\nkey2=value2", encoding="utf-8")
    assert is_viewer_supported(str(dat_txt)) is True
