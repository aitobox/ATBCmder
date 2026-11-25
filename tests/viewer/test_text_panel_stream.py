"""
Tests for seamless streaming, infinite scroll, and line snapping in TextPanel.
"""
from __future__ import annotations

import os
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor

from atbcmder.ui.universal_viewer.text_panel import (
    CHUNK_SIZE,
    AUTO_STREAM_THRESHOLD,
    TextPanel,
)


def test_auto_stream_under_10mb(qtbot, tmp_path):
    """Files <= 10MB automatically stream full content in background without nav widget."""
    test_file = tmp_path / "stream_small.txt"
    # Create ~2.2 MB text file (exceeds 1MB chunk size, but under 10MB auto-stream threshold)
    line = "Line: " + "A" * 100 + "\n"
    total_lines = 22000
    expected_content = line * total_lines
    test_file.write_text(expected_content, encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(test_file))

    # nav_widget must NOT be visible for files <= 10MB
    assert not panel.nav_widget.isVisible()

    # The background streamer will automatically stream until full file is in viewer
    qtbot.waitUntil(
        lambda: len(panel.code_viewer.toPlainText()) == len(expected_content),
        timeout=5000,
    )

    # Must not have any chunk preview banners
    assert "chunk preview" not in panel.code_viewer.toPlainText().lower()
    panel.cleanup()


def test_utf8_chinese_line_snapping(qtbot, tmp_path):
    """Multi-byte UTF-8 Chinese characters do not produce replacement chars across chunks."""
    test_file = tmp_path / "chinese_stream.txt"
    # Create ~1.5 MB of Chinese text
    chinese_line = "测试中文长行：深度思考无缝加载，消除割裂感与按钮手工切页体验！\n"
    line_bytes = chinese_line.encode("utf-8")
    repeat_count = (CHUNK_SIZE + 200000) // len(line_bytes) + 10
    full_text = chinese_line * repeat_count
    test_file.write_text(full_text, encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(test_file))

    qtbot.waitUntil(
        lambda: len(panel.code_viewer.toPlainText()) == len(full_text),
        timeout=5000,
    )

    loaded_text = panel.code_viewer.toPlainText()
    # No Unicode replacement character (\ufffd) should be generated
    assert "\ufffd" not in loaded_text
    assert loaded_text == full_text
    panel.cleanup()


def test_infinite_scroll_lazy_loading(qtbot, tmp_path):
    """Files > 10MB lazily load and append next chunk on vertical scroll near bottom."""
    test_file = tmp_path / "stream_large.txt"
    # Create ~12 MB text file
    line = "LogEntry: " + "X" * 100 + "\n"
    repeat_count = int(12 * 1024 * 1024 / len(line.encode("utf-8")))
    test_file.write_text(line * repeat_count, encoding="utf-8")

    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.resize(800, 600)
    panel.show()
    panel.load(str(test_file))

    # First chunk loaded
    qtbot.waitUntil(lambda: len(panel.code_viewer.toPlainText()) > 0, timeout=3000)
    initial_length = len(panel.code_viewer.toPlainText())

    # nav_widget is visible for > 10MB file
    assert panel.nav_widget.isVisible()

    scrollbar = panel.code_viewer.verticalScrollBar()
    qtbot.waitUntil(lambda: scrollbar.maximum() > 0, timeout=2000)

    # Scroll near bottom (>= 85%) to trigger infinite scroll
    scrollbar.setValue(int(scrollbar.maximum() * 0.9))

    # Verify that next chunk is automatically appended without clicking any button
    qtbot.waitUntil(
        lambda: len(panel.code_viewer.toPlainText()) > initial_length + 500000,
        timeout=4000,
    )

    panel.cleanup()


def test_arbitrary_slider_jump_line_snapping(qtbot, tmp_path):
    """Jumping slider to arbitrary non-zero byte offset snaps to a clean line without replacement characters."""
    test_file = tmp_path / "jump_test.txt"
    lines = [f"Line {i:06d}: 这是一段包含中文字符的测试数据内容，用于验证偏移对齐。\n" for i in range(50000)]
    content = "".join(lines)
    test_file.write_text(content, encoding="utf-8")

    panel = TextPanel()
    panel.auto_stream_threshold = 1024 * 1024
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(test_file))

    qtbot.waitUntil(lambda: len(panel.code_viewer.toPlainText()) > 0, timeout=3000)

    # Move slider to an arbitrary offset in the middle of a line / multi-byte character
    panel.slider.setValue(1_500_123)
    panel._load_current_chunk()

    qtbot.waitUntil(
        lambda: len(panel.code_viewer.toPlainText()) > 0 and panel._current_offset == 1_500_123,
        timeout=3000,
    )

    loaded_text = panel.code_viewer.toPlainText()
    # No Unicode replacement character (\ufffd)
    assert "\ufffd" not in loaded_text
    # Should cleanly start at the beginning of a line ("Line ")
    assert loaded_text.startswith("Line ")
    assert panel.slider.value() >= 1_500_123
    panel.cleanup()

