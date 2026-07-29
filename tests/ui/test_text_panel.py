"""
Tests for TextPanel and BaseViewerPanel (atbcmder/ui/universal_viewer/).
"""
from __future__ import annotations

import os

import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.base_panel import BaseViewerPanel
from atbcmder.ui.universal_viewer.text_panel import (
    MAX_TEXT_SIZE,
    TextPanel,
    _build_hex_dump,
    _decode_bytes,
)

# ---------------------------------------------------------------------------
# Ensure a QApplication exists for every test in this module.
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def qapp():
    """Provide (or reuse) a QApplication for the module."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


# ===========================================================================
# BaseViewerPanel
# ===========================================================================

class TestBaseViewerPanel:
    """BaseViewerPanel is abstract — verify its contract."""

    def test_load_raises_not_implemented(self, qapp):
        panel = BaseViewerPanel()
        with pytest.raises(NotImplementedError):
            panel.load("/tmp/anything.txt")

    def test_get_search_widget_returns_none(self, qapp):
        panel = BaseViewerPanel()
        assert panel.get_search_widget() is None

    def test_cleanup_is_no_op(self, qapp):
        panel = BaseViewerPanel()
        panel.cleanup()  # Should not raise

    def test_supported_extensions_is_empty_frozenset(self, qapp):
        assert BaseViewerPanel.SUPPORTED_EXTENSIONS == frozenset()

    def test_required_packages_is_empty_list(self, qapp):
        assert BaseViewerPanel.REQUIRED_PACKAGES == []


# ===========================================================================
# TextPanel — construction
# ===========================================================================

class TestTextPanelConstruction:
    def test_has_text_edit_attribute(self, qapp):
        panel = TextPanel()
        assert hasattr(panel, "text_edit")

    def test_has_highlighter_attribute(self, qapp):
        panel = TextPanel()
        assert hasattr(panel, "highlighter")

    def test_text_edit_is_read_only(self, qapp):
        panel = TextPanel()
        assert panel.text_edit.isReadOnly()

    def test_is_base_viewer_panel_subclass(self, qapp):
        assert issubclass(TextPanel, BaseViewerPanel)

    def test_supported_extensions_is_frozenset(self, qapp):
        assert isinstance(TextPanel.SUPPORTED_EXTENSIONS, frozenset)


# ===========================================================================
# TextPanel — load (plain text)
# ===========================================================================

class TestTextPanelLoad:
    def test_load_simple_text(self, qtbot, tmp_path):
        """Basic smoke test — from the task brief."""
        test_file = tmp_path / "test.txt"
        test_file.write_text("hello world", encoding="utf-8")
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(test_file))
        qtbot.waitUntil(lambda: "hello world" in panel.text_edit.toPlainText(), timeout=2000)

    def test_load_utf8_file(self, qtbot, tmp_path):
        content = "日本語テキスト\nLine 2"
        f = tmp_path / "utf8.txt"
        f.write_text(content, encoding="utf-8")
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(f))
        qtbot.waitUntil(lambda: "Line 2" in panel.text_edit.toPlainText(), timeout=2000)

    def test_load_empty_file(self, qtbot, tmp_path):
        f = tmp_path / "empty.txt"
        f.write_bytes(b"")
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(f))
        # Worker emits empty chunk_ready
        qtbot.waitUntil(lambda: panel.overlay_label.isHidden(), timeout=2000)
        assert panel.text_edit.toPlainText() == ""
        panel.cleanup()

    def test_load_nonexistent_file_shows_error(self, qtbot, tmp_path):
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(tmp_path / "does_not_exist.txt"))
        qtbot.waitUntil(lambda: "error" in panel.text_edit.toPlainText().lower(), timeout=2000)

    def test_load_replaces_previous_content(self, qtbot, tmp_path):
        f1 = tmp_path / "first.txt"
        f2 = tmp_path / "second.txt"
        f1.write_text("first content", encoding="utf-8")
        f2.write_text("second content", encoding="utf-8")
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(f1))
        qtbot.waitUntil(lambda: "first content" in panel.text_edit.toPlainText(), timeout=2000)
        panel.load(str(f2))
        qtbot.waitUntil(lambda: "second content" in panel.text_edit.toPlainText(), timeout=2000)
        assert "first content" not in panel.text_edit.toPlainText()
        panel.cleanup()

    def test_load_large_file_shows_truncation_notice(self, qtbot, tmp_path):
        big = tmp_path / "big.bin"
        # Write slightly more than MAX_TEXT_SIZE bytes.
        big.write_bytes(b"x" * (MAX_TEXT_SIZE + 1))
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(big))
        qtbot.waitUntil(lambda: "chunk preview" in panel.text_edit.toPlainText().lower(), timeout=2000)


# ===========================================================================
# TextPanel — hex mode
# ===========================================================================

class TestTextPanelHexMode:
    def test_hex_mode_shows_offset(self, qtbot, tmp_path):
        f = tmp_path / "data.bin"
        f.write_bytes(b"\x00\x01\x02\x03" * 4)
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(f), hex_mode=True)
        qtbot.waitUntil(lambda: panel.text_edit.toPlainText().startswith("00000000"), timeout=2000)
        panel.cleanup()

    def test_hex_mode_shows_ascii_column(self, qtbot, tmp_path):
        f = tmp_path / "ascii.bin"
        f.write_bytes(b"hello")
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(f), hex_mode=True)
        qtbot.waitUntil(lambda: "hello" in panel.text_edit.toPlainText(), timeout=2000)
        panel.cleanup()

    def test_hex_mode_non_printable_replaced_by_dot(self, qtbot, tmp_path):
        f = tmp_path / "nonprint.bin"
        f.write_bytes(b"\x00\x01\x02")
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(f), hex_mode=True)
        qtbot.waitUntil(lambda: "..." in panel.text_edit.toPlainText(), timeout=2000)
        panel.cleanup()

    def test_hex_mode_empty_file(self, qtbot, tmp_path):
        f = tmp_path / "empty.bin"
        f.write_bytes(b"")
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(f), hex_mode=True)
        qtbot.waitUntil(lambda: panel.overlay_label.isHidden(), timeout=2000)
        assert panel.text_edit.toPlainText() == ""
        panel.cleanup()


# ===========================================================================
# TextPanel — cleanup
# ===========================================================================

class TestTextPanelCleanup:
    def test_cleanup_clears_text_edit(self, qtbot, tmp_path):
        f = tmp_path / "file.txt"
        f.write_text("some content", encoding="utf-8")
        panel = TextPanel()
        qtbot.addWidget(panel)
        panel.load(str(f))
        qtbot.waitUntil(lambda: panel.text_edit.toPlainText() != "", timeout=2000)
        panel.cleanup()
        assert panel.text_edit.toPlainText() == ""
        panel.cleanup()


# ===========================================================================
# Helper functions
# ===========================================================================

class TestBuildHexDump:
    def test_empty_bytes(self):
        assert _build_hex_dump(b"") == ""

    def test_single_byte(self):
        result = _build_hex_dump(b"\x41")  # 'A'
        assert "00000000" in result
        assert "41" in result
        assert "A" in result

    def test_exactly_16_bytes(self):
        data = b"0123456789abcdef"
        result = _build_hex_dump(data)
        lines = result.splitlines()
        assert len(lines) == 1
        assert lines[0].startswith("00000000")

    def test_17_bytes_produces_two_lines(self):
        data = b"A" * 17
        result = _build_hex_dump(data)
        lines = result.splitlines()
        assert len(lines) == 2
        assert lines[1].startswith("00000010")

    def test_non_printable_shown_as_dot(self):
        result = _build_hex_dump(b"\x00")
        assert "." in result


class TestDecodeBytes:
    def test_empty_returns_empty_string(self):
        assert _decode_bytes(b"") == ""

    def test_utf8_decoded_correctly(self):
        text = "hello"
        assert _decode_bytes(text.encode("utf-8")) == text

    def test_latin1_decoded(self):
        raw = b"\xe9\xe0\xfc"  # é à ü in latin-1
        result = _decode_bytes(raw)
        assert isinstance(result, str)
        assert len(result) > 0

    def test_does_not_raise_on_invalid_bytes(self):
        # Should fall back gracefully, not raise
        result = _decode_bytes(b"\xff\xfe\x00\x01\x02\x03")
        assert isinstance(result, str)
