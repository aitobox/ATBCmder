from unittest.mock import patch
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from atbcmder.ui.editor.window import EditorWindow
from atbcmder.ui.universal_viewer.text_panel import TextPanel


@pytest.fixture(autouse=True)
def auto_discard_editor_changes():
    with patch(
        "atbcmder.ui.editor.window.QMessageBox.warning",
        return_value=QMessageBox.StandardButton.Discard,
    ):
        yield



def test_editor_single_replace_with_emoji(qapp):
    window = EditorWindow()
    # Initial text contains emoji 🚀 (code point U+1F680, 2 UTF-16 code units)
    window.code_editor.setPlainText("🚀abc")

    # Configure search for "b" and replace with "X"
    window.replace_bar.search_input.setText("b")
    window.replace_bar.replace_input.setText("X")

    # Find the match
    found = window.perform_find(True)
    assert found is True

    # Perform replace
    replaced = window.perform_replace()
    assert replaced is True

    # Critical assertion: The result MUST be '🚀aXc', NOT '🚀Xbc'
    res_text = window.code_editor.toPlainText()
    assert res_text == "🚀aXc", f"Emoji offset error! Result was: {repr(res_text)}"
    window.close()


def test_editor_replace_all_with_multiple_emojis(qapp):
    window = EditorWindow()
    # Initial text has multiple emojis preceding the search target
    window.code_editor.setPlainText("🚀alpha 🌍beta 🎉gamma")

    window.replace_bar.search_input.setText("beta")
    window.replace_bar.replace_input.setText("DELTA")

    count = window.perform_replace_all()
    assert count == 1

    res_text = window.code_editor.toPlainText()
    assert res_text == "🚀alpha 🌍DELTA 🎉gamma", f"Expected replaced beta, got: {repr(res_text)}"
    window.close()


def test_universal_viewer_search_matches_utf16_with_emoji(qapp):
    panel = TextPanel()
    panel.code_viewer.setPlainText("🚀abc")
    panel.search_bar.search_input.setText("b")
    panel._perform_search()

    assert len(panel._search_matches) == 1
    start, length = panel._search_matches[0]
    # '🚀' is length 2 in UTF-16, 'a' is at index 2, 'b' is at index 3
    assert start == 3, f"Expected Qt UTF-16 start offset 3, got {start}"
    assert length == 1
    panel.close()


def test_editor_single_replace_multiline_regex_expands_groups(qapp):
    window = EditorWindow()
    window.code_editor.setPlainText("foo\nbar")
    window.replace_bar.regex_checkbox.setChecked(True)
    window.replace_bar.search_input.setText(r"(foo)\n(bar)")
    window.replace_bar.replace_input.setText(r"\2-\1")
    assert window.perform_find(True)
    assert window.perform_replace()
    assert window.code_editor.toPlainText() == "bar-foo"
    window.close()


def test_editor_replace_after_manual_text_edit_recomputes_offsets(qapp):
    window = EditorWindow()
    window.code_editor.setPlainText("🚀abc")
    window.replace_bar.search_input.setText("b")
    window.replace_bar.replace_input.setText("X")
    assert window.perform_find(True)

    # User manually modifies document before clicking Replace
    window.code_editor.setPlainText("PREFIX_🚀abc")
    assert window.perform_replace() is True
    assert window.code_editor.toPlainText() == "PREFIX_🚀aXc"
    window.close()

