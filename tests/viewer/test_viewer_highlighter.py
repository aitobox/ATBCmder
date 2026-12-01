"""
Tests for PygmentsHighlighter (syntax highlighting with fallback).
"""
from __future__ import annotations

import pytest
from unittest.mock import patch
from PySide6.QtGui import QTextDocument, QTextCharFormat, QColor, QFont
from PySide6.QtWidgets import QPlainTextEdit

from atbcmder.ui.universal_viewer.highlighter_pygments import PygmentsHighlighter


def test_pygments_highlighter_detection():
    doc = QTextDocument()
    doc.setPlainText("def hello_world():\n    return 42\n")

    highlighter = PygmentsHighlighter(doc)
    highlighter.set_language("sample.py")
    assert highlighter.current_language in ("python", "Python", "py")

    # Switch to JSON
    highlighter.set_language("data.json")
    assert highlighter.current_language in ("json", "JSON")


def test_pygments_highlighter_various_languages():
    doc = QTextDocument()
    doc.setPlainText("fn main() { println!(\"Hello\"); }")

    highlighter = PygmentsHighlighter(doc)
    
    # By extension
    highlighter.set_language(".rs")
    assert highlighter.current_language in ("rust", "Rust", "rs")

    # By filename
    highlighter.set_language("Dockerfile")
    assert highlighter.current_language in ("docker", "Docker", "dockerfile")

    # By language name directly
    highlighter.set_language("cpp")
    assert highlighter.current_language in ("cpp", "c++", "C++")


def test_pygments_highlighter_set_theme():
    doc = QTextDocument()
    doc.setPlainText("def test_func():\n    return 'hello'\n")

    highlighter = PygmentsHighlighter(doc)
    highlighter.set_language("sample.py")

    # Set light theme
    highlighter.set_theme(is_dark=False)
    assert highlighter.is_dark is False

    # Set dark theme
    highlighter.set_theme(is_dark=True)
    assert highlighter.is_dark is True


def test_pygments_highlighter_highlighting_block(qtbot):
    editor = QPlainTextEdit()
    qtbot.addWidget(editor)
    editor.setPlainText("def hello():\n    # Comment\n    return 'world'")
    
    highlighter = PygmentsHighlighter(editor.document())
    highlighter.set_language("sample.py")
    highlighter.set_theme(is_dark=False)
    
    # Rehighlight to apply formatting
    highlighter.rehighlight()
    
    # Verify current language is Python
    assert highlighter.current_language in ("python", "Python", "py")
    assert highlighter.is_using_pygments is True


def test_pygments_highlighter_fallback_unrecognized():
    doc = QTextDocument()
    doc.setPlainText("some generic text without known extension")

    highlighter = PygmentsHighlighter(doc)
    highlighter.set_language("file.unknown_xyz_ext_123")
    
    # When unrecognized, should fallback gracefully without error
    assert highlighter.current_language in ("text", "fallback", "unknown", "file.unknown_xyz_ext_123", "unknown_xyz_ext_123")
    
    # Highlighting should execute without crashing
    highlighter.rehighlight()


def test_pygments_highlighter_fallback_when_pygments_missing(monkeypatch):
    import atbcmder.ui.universal_viewer.highlighter_pygments as hl_mod

    # Simulate pygments not installed
    monkeypatch.setattr(hl_mod, "PYGMENTS_AVAILABLE", False)

    doc = QTextDocument()
    doc.setPlainText("def foo():\n    return 10")

    highlighter = PygmentsHighlighter(doc)
    highlighter.set_language("test.py")
    highlighter.rehighlight()

    assert highlighter.is_using_pygments is False


def test_pygments_highlighter_empty_and_edge_cases():
    doc = QTextDocument()
    highlighter = PygmentsHighlighter(doc)

    # Empty string
    highlighter.set_language("")
    assert highlighter.current_language in ("text", "fallback", "none", "")

    # Highlight empty text
    highlighter.highlightBlock("")


def test_pygments_highlighter_case_and_paths():
    doc = QTextDocument()
    highlighter = PygmentsHighlighter(doc)

    # Full filepath with directory separators
    highlighter.set_language("/Users/user/project/sub/sample.py")
    assert highlighter.current_language in ("python", "Python", "py")

    # Mixed-case extension
    highlighter.set_language("config.JSON")
    assert highlighter.current_language in ("json", "JSON")


def test_pygments_highlighter_multiline_fallback(monkeypatch):
    import atbcmder.ui.universal_viewer.highlighter_pygments as hl_mod

    monkeypatch.setattr(hl_mod, "PYGMENTS_AVAILABLE", False)

    doc = QTextDocument()
    doc.setPlainText("/* Start comment\n Middle comment\n End comment */\ndef finish():\n    pass")

    highlighter = PygmentsHighlighter(doc)
    highlighter.set_theme(is_dark=True)
    highlighter.set_language("test.c")
    highlighter.rehighlight()

    assert highlighter.is_dark is True
    assert highlighter.is_using_pygments is False


def test_pygments_highlighter_theme_toggle_retains_language():
    doc = QTextDocument()
    highlighter = PygmentsHighlighter(doc)
    highlighter.set_language("sample.rs")
    lang_before = highlighter.current_language

    highlighter.set_theme(True)
    assert highlighter.is_dark is True
    assert highlighter.current_language == lang_before

    highlighter.set_theme(False)
    assert highlighter.is_dark is False
    assert highlighter.current_language == lang_before


def test_pygments_highlighter_multiline_fallback_with_empty_lines(monkeypatch):
    import atbcmder.ui.universal_viewer.highlighter_pygments as hl_mod

    monkeypatch.setattr(hl_mod, "PYGMENTS_AVAILABLE", False)

    doc = QTextDocument()
    # Multiline comment with empty lines in the middle
    doc.setPlainText("/* Start comment\n\n\n Still in comment */\ndef finish():\n    pass")

    highlighter = PygmentsHighlighter(doc)
    highlighter.set_theme(is_dark=False)
    highlighter.set_language("test.c")
    highlighter.rehighlight()

    # Block 0: "/* Start comment" -> state should be 1
    block0 = doc.findBlockByNumber(0)
    assert block0.userState() == 1

    # Block 1: "" -> state should be preserved as 1
    block1 = doc.findBlockByNumber(1)
    assert block1.userState() == 1

    # Block 2: "" -> state should be preserved as 1
    block2 = doc.findBlockByNumber(2)
    assert block2.userState() == 1

    # Block 3: " Still in comment */" -> state should be 0 (comment closes)
    block3 = doc.findBlockByNumber(3)
    assert block3.userState() == 0

    # Block 4: "def finish():" -> state should be 0
    block4 = doc.findBlockByNumber(4)
    assert block4.userState() == 0



# --- Multi-line state, UTF-16 offsets, long lines, shebangs -----------------

def _formats(doc: QTextDocument, line: int) -> list:
    return doc.findBlockByNumber(line).layout().formats()


def _color_at(doc: QTextDocument, line: int, utf16_pos: int):
    for rng in _formats(doc, line):
        if rng.start <= utf16_pos < rng.start + rng.length:
            return rng.format.foreground().color().name()
    return None


def test_python_docstring_continues_across_lines():
    doc = QTextDocument()
    doc.setPlainText('x = 1\n"""start\nmiddle line\n\nend"""\ny = 2\n')
    hl = PygmentsHighlighter(doc)
    hl.set_language("sample.py")
    string_color = _color_at(doc, 1, 0)
    assert string_color is not None
    assert _color_at(doc, 2, 0) == string_color  # inside the docstring
    assert _color_at(doc, 4, 0) == string_color  # after a blank line
    assert _color_at(doc, 5, 0) != string_color  # closed again


@pytest.mark.parametrize("name,text", [
    ("a.c", "int a;\n/* first\nsecond */\nint b;\n"),
    ("a.html", "<p>\n<!-- first\nsecond -->\n<p>\n"),
])
def test_block_comments_continue_across_lines(name, text):
    doc = QTextDocument()
    doc.setPlainText(text)
    hl = PygmentsHighlighter(doc)
    hl.set_language(name)
    assert _color_at(doc, 2, 0) is not None
    assert _color_at(doc, 2, 0) == _color_at(doc, 1, 0)


def test_emoji_does_not_shift_token_colors():
    doc = QTextDocument()
    doc.setPlainText('s = "😀"; return 42\n')
    hl = PygmentsHighlighter(doc)
    hl.set_language("sample.py")
    line = doc.findBlockByNumber(0).text()
    keyword_pos = line.index("return")
    utf16_pos = len(line[:keyword_pos].encode("utf-16-le")) // 2
    keyword_color = _color_at(doc, 0, utf16_pos)
    assert keyword_color is not None
    assert _color_at(doc, 0, utf16_pos + len("return") - 1) == keyword_color
    # The space before "return" is not part of the keyword run.
    assert _color_at(doc, 0, utf16_pos - 1) != keyword_color


def test_very_long_line_is_left_unhighlighted():
    from atbcmder.ui.universal_viewer.highlighter_pygments import MAX_HIGHLIGHT_LINE_LENGTH
    import time
    doc = QTextDocument()
    doc.setPlainText('{"k": 1, ' * (MAX_HIGHLIGHT_LINE_LENGTH // 4) + "}\n")
    hl = PygmentsHighlighter(doc)
    started = time.perf_counter()
    hl.set_language("data.json")
    assert time.perf_counter() - started < 2.0
    assert _formats(doc, 0) == []


def test_shebang_selects_lexer_for_extensionless_script(tmp_path):
    script = tmp_path / "deploy"
    script.write_text("#!/usr/bin/env python3\nprint('hi')\n", encoding="utf-8")
    doc = QTextDocument()
    hl = PygmentsHighlighter(doc)
    hl.set_language(str(script))
    assert hl.current_language in ("python", "python3", "py")


def test_plain_text_gets_no_fallback_keywords(monkeypatch):
    import atbcmder.ui.universal_viewer.highlighter_pygments as mod
    monkeypatch.setattr(mod, "PYGMENTS_AVAILABLE", False)
    doc = QTextDocument()
    doc.setPlainText("if this is not for the class we import\n")
    hl = PygmentsHighlighter(doc)
    hl.set_language("notes.txt")
    assert _formats(doc, 0) == []


def test_fallback_hash_inside_string_stays_string(monkeypatch):
    import atbcmder.ui.universal_viewer.highlighter_pygments as mod
    monkeypatch.setattr(mod, "PYGMENTS_AVAILABLE", False)
    doc = QTextDocument()
    doc.setPlainText('x = "a # b"\n')
    hl = PygmentsHighlighter(doc)
    hl.set_language("unknownlang")
    line = doc.findBlockByNumber(0).text()
    assert _color_at(doc, 0, line.index("#")) == _color_at(doc, 0, line.index('"'))


def test_style_backgrounds_are_not_applied():
    doc = QTextDocument()
    doc.setPlainText("x = 1 $ 2\n")
    hl = PygmentsHighlighter(doc)
    hl.set_theme(True)
    hl.set_language("sample.py")
    for rng in _formats(doc, 0):
        assert rng.format.background().style() == rng.format.background().style().NoBrush
